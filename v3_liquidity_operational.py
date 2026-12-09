"""Apply the approved five-session liquidity adjustment to the existing R1e score.
Only points and coverage are published; no recovered vendor amounts are exported.
A missing whole session or stale ledger leaves the ordinary score unchanged.
"""
import argparse
from datetime import date, timedelta
import json
import subprocess
from pathlib import Path

from v3_liquidity_saved_reference import diagnose, saved_git_catalogs
from v3_personal_score_adjustments import rounded

FILE = "v3-liquidity-points.json"
SCHEMA = "v33-liquidity-points-1"
SOURCE = "saved_operating_catalog"
LEGACY_MIXED_SOURCE = "saved_catalog_plus_dec03_KRX_reference"
SOURCES = (SOURCE,)
POINTS = (-5, -3, -1, 1, 3, 5)
STATES = ("reference_observed", "missing", "all_rounded_zero")


def validate(ledger, report):
    if (ledger.get("schema") != SCHEMA or ledger.get("asof") != report["asof"]
            or ledger.get("source") not in SOURCES
            or ledger.get("venue_scope_verified") is not False
            or ledger.get("listed_count") != len(report["rows"])):
        raise ValueError("invalid_liquidity_ledger")
    days = ledger.get("sessions")
    if (not isinstance(days, list) or len(days) != 5 or days != sorted(set(days))
            or days[-1] != report["asof"]
            or any(date.fromisoformat(d).isoformat() != d for d in days)):
        raise ValueError("invalid_liquidity_sessions")
    rows = ledger.get("rows")
    if not isinstance(rows, dict) or set(rows) != set(report["rows"]):
        raise ValueError("invalid_liquidity_roster")
    observed = 0
    for code, row in rows.items():
        item = report["rows"][code]
        if (set(row) != {"name","market","points","status"}
                or (row["name"], row["market"]) != (item["name"],item["market"])
                or row["status"] not in STATES):
            raise ValueError("invalid_liquidity_identity")
        p = row["points"]
        if row["status"] == "reference_observed":
            if type(p) is not int or p not in POINTS:
                raise ValueError("invalid_liquidity_points")
            observed += 1
        elif p is not None:
            raise ValueError("invalid_missing_liquidity_points")
    if observed != ledger.get("observed_count") or observed == 0:
        raise ValueError("invalid_liquidity_coverage")


def apply_points(report, ledger):
    """Modify a newly built operating report, never a previously adjusted score."""
    # Previously published mixed-source points are evidence, not admissible input.
    # A pending or stale ledger must never alter a newly built baseline.
    applied = (ledger is not None and ledger.get("asof") == report["asof"]
               and ledger.get("status") != "pending"
               and ledger.get("source") != LEGACY_MIXED_SOURCE)
    if applied:
        validate(ledger, report)
    meta = {"status":"applied" if applied else "pending",
            "asof":report["asof"], "venue_scope_verified":False,
            "sessions":ledger["sessions"] if applied else [],
            "source":ledger["source"] if applied else None,
            "observed_count":ledger["observed_count"] if applied else 0,
            "listed_count":len(report["rows"])}
    report["liquidity_adjustment"] = meta
    for code,r in report["rows"].items():
        item = ledger["rows"][code] if applied else {"points":None,"status":"missing"}
        r["baseline_operational_score"] = r["score"]
        r["baseline_operational_rank"] = r["rank"]
        r["liquidity_points"] = item["points"]
        r["liquidity_status"] = item["status"]
        if r["score"] is not None and item["points"] is not None:
            r["score"] = rounded(max(0,min(100,r["base"]-r["capital_deduction"]-r["risk_deduction"]+item["points"])))
    if applied:
        eligible = sorted((k for k,r in report["rows"].items() if r["score"] is not None),
                          key=lambda k:(-report["rows"][k]["score"],-report["rows"][k]["available"],k))
        for rank,k in enumerate(eligible,1):
            report["rows"][k]["rank"] = rank
    return applied


def make_ledger(catalogs, days, *, repaired=False):
    if repaired:
        raise ValueError("mixed_source_liquidity_not_admitted")
    result = diagnose(catalogs, days)
    if not all(result["day_reference_counts"].values()) or not result["observed_count"]:
        return None
    roster = {r["code"]:r for r in catalogs[-1]["rows"]}
    return {"schema":SCHEMA,"asof":days[-1],"sessions":days,
            "source":SOURCE,
            "venue_scope_verified":False,"observed_count":result["observed_count"],
            "listed_count":result["listed_count"],
            "rows":{k:{"name":roster[k]["name"],"market":roster[k]["market"],
                       "points":v["points"],"status":v["status"]}
                    for k,v in result["rows"].items()}}


def pending_ledger(day, reason):
    """Replace unusable current points without removing the tracked output path."""
    return {"schema": SCHEMA, "asof": day, "status": "pending",
            "source": None, "sessions": [], "reason": reason,
            "venue_scope_verified": False, "observed_count": 0, "rows": {}}


def refresh_ledger(catalog, days, *, repo_dir):
    """Use only existing FDR catalog revisions; never fetch a substitute source."""
    day = catalog["date"]
    try:
        catalogs = saved_git_catalogs(days, repo_dir=repo_dir)
        catalogs[-1] = catalog
        ledger = make_ledger(catalogs, days)
    except (ValueError, OSError, subprocess.CalledProcessError, KeyError, TypeError):
        return pending_ledger(day, "missing_or_invalid_saved_sessions")
    if ledger is None:
        return pending_ledger(day, "incomplete_same_source_window")
    return ledger


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs",type=Path,default=Path("docs"))
    args=parser.parse_args()
    root=args.docs
    catalog=json.loads((root/"v22-market-catalog.json").read_text())
    day=catalog["date"]
    import exchange_calendars as xc
    from v3_krx_session_candidates import CONFIRMED_KRX_2026_CLOSURES
    end=date.fromisoformat(day)
    days=[str(d.date()) for d in xc.get_calendar("XKRX").sessions_in_range(end-timedelta(days=21),end)
          if str(d.date()) not in CONFIRMED_KRX_2026_CLOSURES][-5:]
    if len(days)!=5 or days[-1]!=day:
        raise ValueError("invalid_saved_session_window")
    path=root/FILE
    ledger = refresh_ledger(catalog, days, repo_dir=root.resolve().parent)
    # Always replace a same-date stale/mixed ledger, even when data are missing.
    # Keep the file tracked so the existing single publisher can stage it.
    path.write_text(json.dumps(ledger, ensure_ascii=False, allow_nan=False,
                               separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps({"status": "pending" if ledger.get("status") == "pending" else "points_saved",
                      "asof": day, "observed": ledger["observed_count"],
                      "source": ledger["source"], "reason": ledger.get("reason"),
                      "provider_calls": 0}))


if __name__=="__main__":
    main()
