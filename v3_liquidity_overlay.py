"""Five-session absolute liquidity overlay, shadow-only until source admission.

No network calls. Input is an independently date/session-validated daily
turnover receipt; never substitute price times volume, rounded display
amounts, stale buckets or missing observations. Raw amounts remain private.
"""
from collections import Counter
from datetime import date
from decimal import Decimal
from itertools import groupby
import json
import argparse
from pathlib import Path
from session_policy import required_volume_session

VERSION = "v33-liquidity-five-session-v1"
MARKETS = {"KOSPI", "KOSDAQ"}
BANDS = ((10, 5), (30, 3), (50, 1), (70, -1), (90, -3), (100, -5))


def _day(value):
    if type(value) is not str or date.fromisoformat(value).isoformat() != value:
        raise ValueError("invalid_session_date")
    return value


def band(percentile):
    if not 0 <= percentile <= 100:
        raise ValueError("invalid_percentile")
    return next(points for upper, points in BANDS
                if percentile < upper or upper == 100)


def overlay(catalog, receipt, expected_sessions):
    """Return points per issuer, using exact calendar sessions newest last.

    expected_sessions must be supplied by the exchange calendar, independently
    of the receipt. KOSPI/KOSDAQ common stock roster is passed by caller.
    Each daily receipt has verified scope, KRW integer amounts, and explicit
    traded/zero/suspended status. Missing rows are not zero. Tie midpoint is
    shared by all equal amounts (no ticker-code tie bias).
    """
    days = [_day(d) for d in expected_sessions]
    if (len(days) != 5 or sorted(set(days)) != days
            or days[-1] != catalog["date"]):
        raise ValueError("invalid_expected_five_sessions")
    members = {}
    for row in catalog["rows"]:
        if row["market"] not in MARKETS:
            continue
        code = row["code"]
        if code in members:
            raise ValueError("duplicate_catalog_code")
        members[code] = row
    if (receipt.get("asof") != days[-1] or receipt.get("unit") != "KRW"
            or receipt.get("sessions") != days):
        raise ValueError("unaligned_turnover_receipt")
    daily = receipt.get("daily")
    if not isinstance(daily, dict) or set(daily) != set(days):
        raise ValueError("incomplete_turnover_receipt")
    for day in days:
        day_receipt = daily[day]
        if (day_receipt.get("asof") != day or day_receipt.get("final") is not True
                or day_receipt.get("session_verified") is not True
                or day_receipt.get("session") != required_volume_session(day)
                or not isinstance(day_receipt.get("rows"), dict)):
            raise ValueError("unverified_turnover_session")
    results, sums = {}, {}
    for code, member in members.items():
        values, suspended = [], False
        for day in days:
            row = daily[day]["rows"].get(code)
            if not isinstance(row, dict) or any(
                    row.get(k) != member[k] for k in ("name", "market")):
                continue
            if row.get("status") == "suspended":
                suspended = True
                continue
            amount = row.get("amount_krw")
            status = row.get("status")
            if (type(amount) is int and
                    ((status == "traded" and amount > 0) or
                     (status == "zero" and amount == 0))):
                values.append(amount)
        status = "suspended" if suspended else (
            "observed" if len(values) == 5 else "missing")
        results[code] = {"status": status, "points": None, "top_percentile": None}
        if status == "observed":
            sums[code] = sum(values)
    # Use exact integer totals (all windows have the same denominator).
    ordered = sorted(sums, key=lambda code: -sums[code])
    n = len(ordered)
    start = 0
    for _, group in groupby(ordered, key=sums.get):
        codes = list(group)
        # Midpoint of the occupied percentile interval; exact boundaries.
        p = Decimal(100) * (Decimal(start) + Decimal(len(codes))/2) / n
        points = band(p)
        for code in codes:
            results[code].update(points=points, top_percentile=round(float(p), 6))
        start += len(codes)
    return {"version": VERSION, "asof": days[-1], "sessions": days,
            "listed_count": len(members), "observed_count": n,
            "status_counts": dict(Counter(r["status"] for r in results.values())),
            "original_amounts_published": False, "performance_validated": False,
            "rows": results}


def shadow_scores(report, liquidity):
    """Recompute comparable candidate ranks without altering the R1e report.

    Missing or suspended overlay remains None and uses unchanged base score
    only for a provisional comparison; no missing issuer gets +/- points.
    """
    if report["asof"] != liquidity["asof"]:
        raise ValueError("unaligned_score_date")
    rows = {}
    for code, row in report["rows"].items():
        item = liquidity["rows"].get(code, {"status": "missing", "points": None,
                                            "top_percentile": None})
        points = item["points"]
        score = row["score"]
        if score is not None and points is not None:
            # Apply to unclipped base-minus-deductions, then clip once.
            raw = row["base"] - row["capital_deduction"] - row["risk_deduction"]
            from v3_personal_score_adjustments import rounded
            score = rounded(max(0, min(100, raw + points)))
        rows[code] = {"legacy_rank": row["rank"], "legacy_score": row["score"],
                      "candidate_score": score, "candidate_rank": None,
                      "available": row["available"], "liquidity": item}
    ordered = sorted((k for k, r in rows.items() if r["candidate_score"] is not None),
                     key=lambda k: (-rows[k]["candidate_score"],
                                    -rows[k]["available"], k))
    for rank, code in enumerate(ordered, 1):
        rows[code]["candidate_rank"] = rank
    return {"version": VERSION, "asof": report["asof"], "shadow_only": True,
            "performance_validated": False, "observed_count": liquidity["observed_count"],
            "listed_count": liquidity["listed_count"], "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--sessions", nargs=5, required=True)
    parser.add_argument("--score", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    def read(path):
        return json.loads(path.read_text())
    output = args.output.resolve()
    if output in {p.resolve() for p in (args.catalog, args.receipt, args.score)}:
        raise ValueError("refuse_input_overwrite")
    if output.name != "v3-liquidity-shadow-comparison.json":
        raise ValueError("shadow_output_only")
    result = shadow_scores(read(args.score),
                           overlay(read(args.catalog), read(args.receipt), args.sessions))
    args.output.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
