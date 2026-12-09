"""Replay liquidity on saved operating catalog references, without provider calls.

Reference amounts are already rounded in eok and venue scope is unverified.
This is diagnostic only: never manufacture a verified daily receipt from them.
No source amounts or issuer-level daily paths are exported.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation
from itertools import groupby
from datetime import date
from v3_liquidity_overlay import band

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
    rows = {k: {"status": v, "points": None, "top_percentile": None}
            for k, v in statuses.items()}
    start = 0
    for _, group in groupby(sorted(sums, key=lambda k: -sums[k]), key=sums.get):
        codes = list(group)
        p = Decimal(100) * (Decimal(start) + Decimal(len(codes))/2) / n
        for k in codes:
            rows[k].update(points=band(p), top_percentile=round(float(p), 6))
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
