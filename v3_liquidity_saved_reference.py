"""Replay liquidity on saved operating catalog references, without provider calls.

Reference amounts are already rounded in eok and venue scope is unverified.
This is diagnostic only: never manufacture a verified daily receipt from them.
No raw daily amounts or issuer-level daily paths are exported. The derived\nmean of already-public rounded reference values is explicitly labelled.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation
from itertools import groupby
from datetime import date
from v3_liquidity_overlay import band, shadow_scores

SCHEMA = "v33-liquidity-saved-reference-diagnostic-v1"


def diagnose(catalogs, expected_sessions):
    days = list(expected_sessions)
    if (len(days) != 5 or days != sorted(set(days))
            or any(date.fromisoformat(d).isoformat() != d for d in days)
            or len(catalogs) != 5):
        raise ValueError("invalid_reference_window")
    maps, day_counts = [], {}
    for d, catalog in zip(days, catalogs):
        if catalog.get("date") != d:
            raise ValueError("unaligned_reference_catalog")
        rows = catalog["rows"]
        index = {r["code"]: r for r in rows}
        if len(index) != len(rows) or len(rows) != catalog["listed_total"]:
            raise ValueError("invalid_reference_catalog")
        maps.append(index)
        day_counts[d] = sum(_amount(r) is not None for r in rows)
    latest = maps[-1]
    sums, statuses = {}, {}
    for code, row in latest.items():
        if row["market"] not in ("KOSPI", "KOSDAQ"):
            continue
        values = []
        for m in maps:
            item = m.get(code)
            if (item is None or item["market"] != row["market"]
                    or item["name"] != row["name"]):
                break
            a = _amount(item)
            if a is None:
                break
            values.append(a)
        if len(values) != 5:
            statuses[code] = "missing"
        elif not any(values):
            # Rounded zero across the window is not proof of suspension or no
            # trades. Exclude it from this reference-only diagnostic.
            statuses[code] = "all_rounded_zero"
        else:
            statuses[code] = "reference_observed"
            sums[code] = sum(values)
    n = len(sums)
    rows = {k: {"status": v, "points": None, "top_percentile": None,
                "average_reference_eok": None}
            for k, v in statuses.items()}
    start = 0
    for _, group in groupby(sorted(sums, key=lambda k: -sums[k]), key=sums.get):
        codes = list(group)
        p = Decimal(100) * (Decimal(start) + Decimal(len(codes))/2) / n
        for k in codes:
            rows[k].update(points=band(p), top_percentile=round(float(p), 6),
                           average_reference_eok=float(sums[k] / 5))
        start += len(codes)
    return {"schema": SCHEMA, "asof": days[-1], "sessions": days,
            "day_reference_counts": day_counts,
            "listed_count": len(rows), "observed_count": n,
            "status_counts": dict(Counter(statuses.values())),
            "source": "saved_catalog_rounded_reference_eok",
            "venue_scope_verified": False, "production_scoring_allowed": False,
            "original_amounts_published": False, "rows": rows}


def _amount(row):
    value = row.get("reference_trading_value_eok")
    if type(value) not in (int, float):
        return None
    try:
        d = Decimal(str(value))
        return d if d.is_finite() and d >= 0 else None
    except InvalidOperation:
        return None


def select_saved_catalogs(expected_sessions, snapshots):
    """Select the latest already-saved catalog for each exact session.

    Snapshots are newest first. An absent date is not replaced with an older
    trading day; a present catalog with missing money remains a missing day.
    """
    days = list(expected_sessions)
    if len(days) != 5 or days != sorted(set(days)):
        raise ValueError("invalid_reference_window")
    selected = {}
    for catalog in snapshots:
        day = catalog.get("date")
        if day in days and day not in selected:
            selected[day] = catalog
        if len(selected) == 5:
            break
    if set(selected) != set(days):
        raise ValueError("missing_saved_catalog_session")
    return [selected[d] for d in days]


def saved_git_catalogs(expected_sessions, *, repo_dir="."):
    """Read existing catalog revisions locally, with no fetch/provider calls."""
    import json
    import subprocess
    path = "docs/v22-market-catalog.json"
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo_dir), *args],
                                       text=True, encoding="utf-8")
    commits = git("log", "-n", "60", "--format=%H", "HEAD", "--", path).splitlines()
    return select_saved_catalogs(expected_sessions,
        (json.loads(git("show", f"{commit}:{path}")) for commit in commits))



def repair_dec03(catalogs, replacement):
    """Fill only missing Dec 3 turnover from an existing same-basis catalog.

    The caller must verify the replacement uses the operating daily data
    basis. No network access, price*volume estimates or other-day replacement.
    Preserve existing valid values and all other sessions.
    """
    day = "2026-12-03"
    if replacement.get("date") != day:
        raise ValueError("replacement_must_be_dec03")
    matches = [i for i, c in enumerate(catalogs) if c.get("date") == day]
    if len(matches) != 1:
        raise ValueError("missing_or_duplicate_dec03_catalog")
    i = matches[0]
    original = catalogs[i]
    source = replacement["rows"]
    index = {r["code"]: r for r in source}
    if len(index) != len(source):
        raise ValueError("duplicate_replacement_code")
    rows = []
    for row in original["rows"]:
        item = index.get(row["code"])
        if (_amount(row) is None and item is not None
                and (item["market"], item["name"]) == (row["market"], row["name"])
                and _amount(item) is not None):
            row = dict(row, reference_trading_value_eok=item["reference_trading_value_eok"])
        rows.append(row)
    output = list(catalogs)
    output[i] = dict(original, rows=rows)
    return output


def compare_reference(report, catalogs, expected_sessions):
    """Same-date shadow comparison; never change production or history."""
    diagnostic = diagnose(catalogs, expected_sessions)
    if report["asof"] != diagnostic["asof"]:
        raise ValueError("unaligned_reference_score")
    catalog_index = {r["code"]: r for r in catalogs[-1]["rows"]}
    if (set(report["rows"]) != set(catalog_index) or any(
            (r["name"], r["market"]) !=
            (catalog_index[k]["name"], catalog_index[k]["market"])
            for k, r in report["rows"].items())):
        raise ValueError("unaligned_reference_score_roster")
    result = shadow_scores(report, diagnostic)
    result.update({k: v for k, v in diagnostic.items() if k != "rows"})
    result["status"] = ("reference_comparison" if diagnostic["observed_count"]
                        else "waiting_for_complete_window")
    if not diagnostic["observed_count"]:
        for row in result["rows"].values():
            row["candidate_rank"] = row["candidate_score"] = None
    return result


def candidate_operational_report(report, catalogs, expected_sessions):
    """Build an operational-format candidate from the saved reference window.

    This is a staging output, not permission to publish or change R1e.
    A missing whole market day must never generate an adjusted ranking.
    """
    from copy import deepcopy
    result = compare_reference(report, catalogs, expected_sessions)
    if (not all(result["day_reference_counts"].values())
            or result["status"] != "reference_comparison"):
        return None
    candidate = deepcopy(report)
    candidate["liquidity_adjustment"] = {
        "status": "staged_reference_only",
        "sessions": result["sessions"],
        "source": result["source"],
        "observed_count": result["observed_count"],
        "listed_count": result["listed_count"],
        "production_applied": False,
    }
    for code, row in candidate["rows"].items():
        v = result["rows"][code]
        liq = v["liquidity"]
        row["baseline_operational_score"] = row["score"]
        row["baseline_operational_rank"] = row["rank"]
        row["liquidity_points"] = liq["points"]
        row["liquidity_status"] = liq["status"]
        row["liquidity_average_reference_eok"] = liq.get("average_reference_eok")
        row["liquidity_top_percentile"] = liq["top_percentile"]
        row["score"] = v["candidate_score"]
        row["rank"] = v["candidate_rank"]
    return candidate


def to_csv(result):
    import csv
    from io import StringIO
    out = StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["기준일", "종목코드", "기존순위", "기존점수", "참고순위",
                     "참고점수", "5일평균거래대금_참고억원", "상위백분위",
                     "거래대금가감점", "상태", "원천", "확보배점"])
    for code, row in sorted(result["rows"].items(), key=lambda pair: (
            pair[1]["candidate_rank"] or 100000, pair[0])):
        item = row["liquidity"]
        writer.writerow([result["asof"], code, row["legacy_rank"], row["legacy_score"],
                         row["candidate_rank"], row["candidate_score"],
                         item.get("average_reference_eok"), item["top_percentile"],
                         item["points"], item["status"], result["source"], row["available"]])
    return out.getvalue()


def main():
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--catalogs", nargs=5, type=Path)
    inputs.add_argument("--from-git", action="store_true", help="Reuse local saved catalog revisions")
    parser.add_argument("--repo-dir", type=Path, default=Path("."))
    parser.add_argument("--sessions", nargs=5, required=True)
    parser.add_argument("--dec03-turnover-catalog", type=Path, help="Existing verified same-basis Dec 3 catalog only")
    parser.add_argument("--score", type=Path, required=True)
    parser.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    catalogs = (saved_git_catalogs(args.sessions, repo_dir=args.repo_dir)
                if args.from_git else [read(p) for p in args.catalogs])
    if args.dec03_turnover_catalog:
        catalogs = repair_dec03(catalogs, read(args.dec03_turnover_catalog))
    result = compare_reference(read(args.score), catalogs, args.sessions)
    args.outdir.mkdir(parents=True, exist_ok=True)
    (args.outdir / "v3-liquidity-reference-comparison.json").write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf-8")
    (args.outdir / "v3-liquidity-reference-comparison.csv").write_text(
        to_csv(result), encoding="utf-8-sig")
    candidate_path = args.outdir / "v3-liquidity-operational-candidate.json"
    candidate = candidate_operational_report(read(args.score), catalogs, args.sessions)
    if candidate is None:
        candidate_path.unlink(missing_ok=True)
    else:
        candidate_path.write_text(json.dumps(candidate, ensure_ascii=False, allow_nan=False)+"\\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k != "rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
