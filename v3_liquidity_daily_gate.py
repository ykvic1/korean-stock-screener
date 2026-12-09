"""Daily liquidity shadow adapter; never writes the operational score.
Coverage, rank stability and capital double-tilt are diagnostics, not proof
of returns. Upstream scope/permission verification remains mandatory.
"""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
from zoneinfo import ZoneInfo

from v3_liquidity_overlay import overlay, shadow_scores, VERSION, MARKETS

KST = ZoneInfo("Asia/Seoul")
SCHEMA = "v33-liquidity-daily-shadow-gate-1"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _roster(catalog, report, sessions):
    if (len(sessions) != 5 or sorted(set(sessions)) != list(sessions)
            or any(date.fromisoformat(d).isoformat() != d for d in sessions)
            or catalog["date"] != sessions[-1] or report["asof"] != sessions[-1]):
        raise ValueError("daily_shadow_date_mismatch")
    members = {r["code"]: r for r in catalog["rows"]}
    if (len(members) != len(catalog["rows"]) or len(members) != catalog["listed_total"]
            or set(members) != set(report["rows"])):
        raise ValueError("daily_shadow_roster_mismatch")
    for k, member in members.items():
        if member["market"] not in MARKETS or any(
                member[f] != report["rows"][k][f] for f in ("market", "name")):
            raise ValueError("daily_shadow_identity_mismatch")
    return members


def diagnostics(catalog, report, comparison):
    """Compare only a common scored roster and show missing coverage by market."""
    members = _roster(catalog, report, comparison["sessions"])
    rows = comparison["rows"]
    if comparison["asof"] != report["asof"] or set(rows) != set(members):
        raise ValueError("daily_shadow_comparison_mismatch")
    coverage, capital = {}, {}
    for market in sorted(MARKETS):
        codes = [k for k,m in members.items() if m["market"] == market]
        states = Counter(rows[k]["liquidity"]["status"] for k in codes)
        coverage[market] = {"listed":len(codes), "observed":states["observed"],
            "suspended":states["suspended"], "missing":len(codes)-states["observed"]-states["suspended"]}
    matched = [k for k,r in rows.items() if r["liquidity"]["status"] == "observed"
               and r["legacy_rank"] is not None and r["candidate_rank"] is not None]
    old = sorted(matched,key=lambda k:rows[k]["legacy_rank"])
    new = sorted(matched,key=lambda k:rows[k]["candidate_rank"])
    for label, codes in (("capital_deduction_positive",[k for k in matched
            if report["rows"][k]["capital_deduction"] > 0]),
            ("no_capital_deduction",[k for k in matched
            if report["rows"][k]["capital_deduction"] == 0])):
        points = [rows[k]["liquidity"]["points"] for k in codes]
        capital[label] = {"count":len(codes),
            "mean_liquidity_points":round(sum(points)/len(points),4) if points else None,
            "negative_liquidity_count":sum(x < 0 for x in points),
            "positive_liquidity_count":sum(x > 0 for x in points)}
    baseline = [k for k,r in rows.items() if r["legacy_rank"] is not None]
    candidate = [k for k,r in rows.items() if r["candidate_rank"] is not None]
    old_full = sorted(baseline,key=lambda k:rows[k]["legacy_rank"])
    new_full = sorted(candidate,key=lambda k:rows[k]["candidate_rank"])
    return {"market_coverage":coverage, "matched_ranked_count":len(matched),
        "common_top_overlap":{str(n):len(set(old[:n]) & set(new[:n]))
                              if len(matched)>=n else None for n in (3,10,30,100)},
        "full_top_overlap":{str(n):len(set(old_full[:n]) & set(new_full[:n]))
                           if min(len(old_full),len(new_full))>=n else None for n in (3,10,30,100)},
        "unobserved_candidate_top100":sum(rows[k]["liquidity"]["status"]!="observed"
                                          for k in new_full[:100]),
        "capital_double_tilt":capital, "available_weight_changed_count":sum(
            rows[k]["available"]!=report["rows"][k]["available"] for k in members),
        "performance_validated":False}


def daily_shadow(catalog, report, sessions, *, receipt=None, evidence=None, now):
    """Same date only; pending sources preserve published baseline.
    Evidence is a verified-upstream handoff contract, not a self-verifying
    provider permission or venue proof. Even accepted receipts remain shadow.
    """
    _roster(catalog, report, sessions)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("timezone_required")
    local = now.astimezone(KST)
    if date.fromisoformat(sessions[-1]) >= local.date():
        raise ValueError("expected_completed_previous_session")
    result = {"schema":SCHEMA,"version":VERSION,"asof":sessions[-1],"sessions":list(sessions),
        "baseline_sha256":digest(report),"catalog_sha256":digest(catalog),
        "production_scoring_allowed":False,"public_issuer_output_allowed":False,
        "performance_validated":False,"existing_schedule_changed":False,
        "publication":"preserve_baseline"}
    if receipt is None or evidence is None:
        result["status"] = ("pending_morning" if local.hour < 14
                            else "pending_after_1400")
        return result
    # Reject stale, unbound, research-only or ambiguous receipts; a passing
    # contract is only an input to shadow comparison, never a release approval.
    if (evidence.get("asof") != sessions[-1]
            or evidence.get("sessions") != list(sessions)
            or evidence.get("receipt_sha256") != digest(receipt)
            or evidence.get("independent_scope_verified") is not True
            or evidence.get("issuer_identity_verified") is not True
            or evidence.get("private_use_permitted") is not True):
        result["status"]="blocked_unverified_source"
        return result
    liq = overlay(catalog, receipt, sessions)
    comparison = shadow_scores(report, liq)
    comparison["sessions"] = list(sessions)
    result["status"]="shadow_compared"
    result["observed_count"]=liq["observed_count"]
    result["listed_count"]=liq["listed_count"]
    result["diagnostics"]=diagnostics(catalog,report,comparison)
    result["public_derived_permission_verified"]=evidence.get("public_derived_permission_verified") is True
    return result
