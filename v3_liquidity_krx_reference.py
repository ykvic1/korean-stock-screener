"""Bounded rolling-window audit of existing KRX actual-money research.
No production ranking, raw issuer amount, or private source row publication.
A KRX-only bucketed reference is NOT the approved combined-venue overlay.
"""
from collections import Counter
from decimal import Decimal
from itertools import groupby
import re

from v3_liquidity_overlay import band, shadow_scores
from v3_krx_derived_5day import _check_days
from v3_krx_money_5day import MARKETS, SCHEMA, MONEY_BUCKET_KRW, derive


def _inputs(catalog, report, sessions):
    days = _check_days(sessions)
    if catalog.get("date") != days[-1] or report.get("asof") != days[-1]:
        raise ValueError("unaligned_rolling_audit_date")
    rows = catalog["rows"]
    members = {r["code"]: r for r in rows}
    if (len(members) != len(rows) or len(rows) != catalog["listed_total"]
            or set(members) != set(report["rows"])):
        raise ValueError("unaligned_rolling_audit_roster")
    for code, row in members.items():
        if (not re.fullmatch(r"[0-9A-Z]{6}", code)
                or row["market"] not in MARKETS
                or any(row[k] != report["rows"][code][k] for k in ("name", "market"))):
            raise ValueError("unaligned_rolling_audit_identity")
    return days, members


def compare_krx_reference(catalog, report, sessions, cohort):
    """Use only an exact existing cohort; do not interpolate disjoint buckets."""
    days, members = _inputs(catalog, report, sessions)
    coverage = cohort.get("market_date_coverage", {})
    expected = {f"{d}/{m}" for d in days for m in MARKETS}
    if (cohort.get("schema") != SCHEMA or cohort.get("window_start") != days[0]
            or cohort.get("window_end") != days[-1] or set(coverage) != expected
            or cohort.get("source") != "KRX_OPEN_API_ACC_TRDVAL_AGGREGATE_UNVERIFIED"
            or cohort.get("source_api_calls") != 10
            or cohort.get("amount_bucket_krw") != MONEY_BUCKET_KRW
            or cohort.get("daily_amount_or_price_bars_retained") is not False
            or cohort.get("raw_vendor_source_retained") is not False
            or cohort.get("publicly_published") is not False
            or cohort.get("investment_scoring_allowed") is not False):
        raise ValueError("untrusted_or_nonrolling_krx_cohort")
    for c in coverage.values():
        n, good, bad = (c.get(k) for k in ("source_rows", "amount_usable",
                                         "amount_missing_or_invalid"))
        if (any(type(x) is not int for x in (n, good, bad))
                or good <= 0 or bad < 0 or n != good + bad):
            raise ValueError("missing_or_invalid_krx_market_day")
    factors = cohort["derived_issuer_money_factors"]
    if len(factors) != cohort["complete_five_session_issuer_market_pairs"]:
        raise ValueError("invalid_krx_cohort_count")
    values, rows = {}, {}
    for code, row in members.items():
        f = factors.get(f"{row['market']}:{code}")
        status = "missing"
        if f is not None:
            amount, positive = f.get("total_actual_amount_100k_krw"), f.get("positive_amount_days")
            if (f.get("issuer_code") != code or f.get("market") != row["market"]
                    or f.get("observed_sessions") != 5
                    or f.get("money_amount_is_explicit_acc_trdval") is not True
                    or f.get("score_authorized") is not False
                    or type(amount) is not int or amount < 0
                    or type(positive) is not int or not 0 <= positive <= 5
                    or (positive == 0 and amount != 0)):
                raise ValueError("invalid_krx_reference_factor")
            # Zero amount does not certify suspension. Exclude these references
            # rather than classify them as the lowest liquidity tier.
            if amount > 0 and positive > 0:
                status = "krx_reference_observed"
                values[code] = amount
            else:
                status = "zero_or_rounded_zero_reference"
        rows[code] = {"status": status, "points": None, "top_percentile": None}
    start = 0
    for _, group in groupby(sorted(values, key=lambda k: -values[k]), key=values.get):
        codes = list(group)
        p = Decimal(100) * (Decimal(start) + Decimal(len(codes))/2) / len(values)
        for code in codes:
            rows[code].update(points=band(p), top_percentile=round(float(p), 6))
        start += len(codes)
    comparison = shadow_scores(report, {"asof": days[-1], "rows": rows,
        "listed_count": len(rows), "observed_count": len(values)})
    ranked = comparison["rows"]
    # Compare the same observed, score-ranked universe, not missing rows.
    matched = [k for k in values if ranked[k]["legacy_rank"] is not None
               and ranked[k]["candidate_rank"] is not None]
    old = sorted(matched, key=lambda k: ranked[k]["legacy_rank"])
    new = sorted(matched, key=lambda k: ranked[k]["candidate_rank"])
    return {"asof": days[-1], "sessions": days, "listed_count": len(rows),
            "observed_count": len(values), "matched_ranked_count": len(matched),
            "status_counts": dict(Counter(r["status"] for r in rows.values())),
            "tier_counts": dict(Counter(str(rows[k]["points"]) for k in values)),
            "top_overlap": {str(n): len(set(old[:n]) & set(new[:n]))
                            if len(matched) >= n else None for n in (3,10,30,100)},
            "day_market_usable_counts": {k: v["amount_usable"] for k,v in coverage.items()},
            "source": "private_krx_bucketed_actual_money_reference",
            "source_scope_verified": False, "historical_identity_verified": False,
            "production_scoring_allowed": False, "performance_validated": False,
            "issuer_amounts_or_ranks_published": False}


def collect_reference(client, catalog, report, sessions):
    """Explicit bounded read-only audit; caller supplies already-authorized client.
    No schedule, private archive write, or source requests before date/roster checks.
    """
    days, _ = _inputs(catalog, report, sessions)
    cohort, _, _ = derive(client, days)
    result = compare_krx_reference(catalog, report, days, cohort)
    result["new_provider_calls"] = 10
    return result


def main(argv=None):
    import argparse
    import json
    import os
    from datetime import date, datetime, timedelta, timezone
    from pathlib import Path
    from v3_forward_daily_prices import completed_sessions, official_publish_time
    from official_probe.clients import KRXClient

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("dry-run", "live"), default="dry-run")
    p.add_argument("--docs", type=Path, default=Path("docs"))
    p.add_argument("--asof", required=True, help="Explicit completed market date")
    args = p.parse_args(argv)
    now = datetime.now(timezone.utc)
    end = date.fromisoformat(args.asof)
    if now < official_publish_time(end):
        raise ValueError("official_market_day_not_yet_available")
    days = list(completed_sessions(end-timedelta(days=21), end, now))[-5:]
    if len(days) != 5 or days[-1] != args.asof:
        raise ValueError("invalid_calendar_window")
    def read(name):
        return json.loads((args.docs/name).read_bytes())
    catalog = read("v22-market-catalog.json")
    report = read("v3-operational-research-scores.json")
    _inputs(catalog, report, days)
    if args.mode == "dry-run":
        result = {"status":"ready_for_bounded_reference_audit", "asof":args.asof,
                  "sessions":days, "listed_count":catalog["listed_total"],
                  "new_provider_calls":0, "production_scoring_allowed":False}
    else:
        key = os.getenv("KRX_API_KEY", "").strip()
        if not key:
            raise ValueError("krx_api_key_not_configured")
        result = collect_reference(KRXClient(key), catalog, report, days)
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never log private response contents, credentials, or individual amounts.
        from v3_krx_money_backfill import _safe_source_failure_diagnostics
        print(__import__("json").dumps({"status":"blocked",
            "reason": "rolling_reference_audit_failed",
            **_safe_source_failure_diagnostics(exc),
            "production_scoring_allowed":False}, sort_keys=True))
        raise SystemExit(1) from None
