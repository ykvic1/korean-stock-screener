"""Apply the approved five-session liquidity adjustment to the existing R1e score.
Only points and coverage are published; no recovered vendor amounts are exported.
A missing whole session or stale ledger leaves the ordinary score unchanged.
"""
import argparse
from datetime import date, timedelta
import gzip
import json
import os
import subprocess
from pathlib import Path

from v3_liquidity_saved_reference import diagnose, saved_git_catalogs, repair_dec03
from v3_personal_score_adjustments import rounded

FILE = "v3-liquidity-points.json"
SCHEMA = "v33-liquidity-points-1"
SOURCES = ("saved_operating_catalog", "saved_catalog_plus_dec03_KRX_reference")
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
    applied = ledger is not None and ledger.get("asof") == report["asof"]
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
    result = diagnose(catalogs, days)
    if not all(result["day_reference_counts"].values()) or not result["observed_count"]:
        return None
    roster = {r["code"]:r for r in catalogs[-1]["rows"]}
    return {"schema":SCHEMA,"asof":days[-1],"sessions":days,
            "source":SOURCES[1] if repaired else SOURCES[0],
            "venue_scope_verified":False,"observed_count":result["observed_count"],
            "listed_count":result["listed_count"],
            "rows":{k:{"name":roster[k]["name"],"market":roster[k]["market"],
                       "points":v["points"],"status":v["status"]}
                    for k,v in result["rows"].items()}}


def private_dec03():
    """Reuse the one-time privately saved rounded repair; no market API call."""
    from v3_krx_private_github_backfill import PrivateGitStorage
    repo = os.environ.get("V3_PRIVATE_ARCHIVE_REPO")
    token = os.environ.get("V3_PRIVATE_ARCHIVE_TOKEN")
    if repo != "ykvic1/korean-stock-private-data" or not token:
        return None
    storage=PrivateGitStorage(repo,token)
    storage.verify_private()
    raw,_=storage.get_content("derived/liquidity-dec03-repair/2026-12-03.json.gz")
    if raw is None:
        return None
    data=json.loads(gzip.decompress(raw))
    if (data.get("schema")!="v33-private-dec03-rounded-reference-1"
            or data.get("source")!="KRX_ACC_TRDVAL_reference"
            or data.get("venue_scope_verified") is not False):
        raise ValueError("invalid_private_dec03_reference")
    return data["catalog"]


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
    try:
        catalogs=saved_git_catalogs(days,repo_dir=root.resolve().parent)
    except (ValueError, OSError, subprocess.CalledProcessError):
        print(json.dumps({"status":"pending_missing_saved_sessions","asof":day}))
        return
    # The current working catalog may have been refreshed in this run.
    catalogs[-1]=catalog
    ledger=make_ledger(catalogs,days)
    if ledger is None and "2026-12-03" in days:
        try:
            replacement=private_dec03()
            if replacement is not None:
                ledger=make_ledger(repair_dec03(catalogs,replacement),days,repaired=True)
        except Exception:
            # Private read failure must never block ordinary operational publication.
            print(json.dumps({"status":"pending_private_dec03_read","asof":day}))
    if ledger is None:
        # Retain the existing same-date derived-point ledger, if present;
        # a stale date is ignored by apply_points.
        print(json.dumps({"status":"pending_missing_day_or_existing_points","asof":day}))
        return
    path.write_text(json.dumps(ledger,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n",encoding="utf-8")
    print(json.dumps({"status":"points_saved","asof":day,"observed":ledger["observed_count"],"source":ledger["source"],"provider_calls":0}))


if __name__=="__main__":
    main()
