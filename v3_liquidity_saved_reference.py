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
    rows = {k: {"status": v, "points": None, "top_percentile": None,\n                "average_reference_eok": None}
            for k, v in statuses.items()}
    start = 0
    for _, group in groupby(sorted(sums, key=lambda k: -sums[k]), key=sums.get):
        codes = list(group)
        p = Decimal(100) * (Decimal(start) + Decimal(len(codes))/2) / n
        for k in codes:
            rows[k].update(points=band(p), top_percentile=round(float(p), 6),\n                           average_reference_eok=float(sums[k] / 5))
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
    parser.add_argument("--catalogs", nargs=5, type=Path, required=True)
    parser.add_argument("--sessions", nargs=5, required=True)
    parser.add_argument("--score", type=Path, required=True)
    parser.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    result = compare_reference(read(args.score), [read(p) for p in args.catalogs], args.sessions)
    args.outdir.mkdir(parents=True, exist_ok=True)
    (args.outdir / "v3-liquidity-reference-comparison.json").write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf-8")
    (args.outdir / "v3-liquidity-reference-comparison.csv").write_text(
        to_csv(result), encoding="utf-8-sig")
    print(json.dumps({k:v for k,v in result.items() if k != "rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
