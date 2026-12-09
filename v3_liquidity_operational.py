"""Apply the approved five-session liquidity adjustment to the existing R1e score.
Only points and coverage are published; no recovered vendor amounts are exported.
A missing whole session or stale ledger leaves the ordinary score unchanged.
"""
import argparse
from datetime import date, timedelta
import gzip
import json
import os
from hashlib import sha1, sha256
import subprocess
from pathlib import Path

from v3_liquidity_saved_reference import diagnose, repair_dec03, saved_git_catalogs
from v3_personal_score_adjustments import rounded

FILE = "v3-liquidity-points.json"
SCHEMA = "v33-liquidity-points-1"
SOURCE = "saved_operating_catalog"
DEC03_SOURCE = "saved_catalog_plus_dec03_KRX_reference"
DEC03_DAY = "2026-12-03"
# User-approved one-time repair, already stored by #1217. No provider retry.
DEC03_BLOB_SHA = "c8ab5407b2a57322b4ebcc5e6f3cb61d7f019480"
SOURCES = (SOURCE, DEC03_SOURCE)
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
    if ledger["source"] == DEC03_SOURCE and (
            DEC03_DAY not in days or ledger.get("repair_blob_sha") != DEC03_BLOB_SHA):
        raise ValueError("unapproved_dec03_repair")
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
    # Accept only the newly verified, pinned Dec03 exception, not an old mixed ledger.
    # A pending or stale ledger must never alter a newly built baseline.
    applied = (ledger is not None and ledger.get("asof") == report["asof"]
               and ledger.get("status") != "pending"
               and (ledger.get("source") != DEC03_SOURCE
                    or ledger.get("repair_blob_sha") == DEC03_BLOB_SHA))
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
    if repaired and DEC03_DAY not in days:
        raise ValueError("repair_outside_dec03_window")
    result = diagnose(catalogs, days)
    if not all(result["day_reference_counts"].values()) or not result["observed_count"]:
        return None
    roster = {r["code"]:r for r in catalogs[-1]["rows"]}
    return {"schema":SCHEMA,"asof":days[-1],"sessions":list(days),
            "source":DEC03_SOURCE if repaired else SOURCE,
            **({"repair_blob_sha": DEC03_BLOB_SHA} if repaired else {}),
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


def private_dec03():
    """Read only the immutable, previously saved rounded KRX reference."""
    from v3_krx_private_github_backfill import PrivateGitStorage
    repo = os.environ.get("V3_PRIVATE_ARCHIVE_REPO")
    token = os.environ.get("V3_PRIVATE_ARCHIVE_TOKEN")
    if repo != "ykvic1/korean-stock-private-data" or not token:
        return None
    storage = PrivateGitStorage(repo, token)
    storage.verify_private()
    raw, blob_sha = storage.get_content("derived/liquidity-dec03-repair/2026-12-03.json.gz")
    if raw is None:
        return None
    if (blob_sha != DEC03_BLOB_SHA
            or sha1(b"blob " + str(len(raw)).encode("ascii") + bytes([0]) + raw).hexdigest() != DEC03_BLOB_SHA):
        raise ValueError("unapproved_dec03_blob")
    data = json.loads(gzip.decompress(raw))
    if (data.get("schema") != "v33-private-dec03-rounded-reference-1"
            or data.get("source") != "KRX_ACC_TRDVAL_reference"
            or data.get("venue_scope_verified") is not False):
        raise ValueError("invalid_private_dec03_reference")
    replacement = data["catalog"]
    if replacement.get("date") != DEC03_DAY:
        raise ValueError("replacement_must_be_dec03")
    return replacement


def refresh_ledger(catalog, days, *, repo_dir):
    """Prefer the normal saved window; permit only the approved Dec03 repair."""
    day = catalog["date"]
    try:
        catalogs = saved_git_catalogs(days, repo_dir=repo_dir)
        catalogs[-1] = catalog
        ledger = make_ledger(catalogs, days)
        if ledger is None and DEC03_DAY in days:
            counts = diagnose(catalogs, days)["day_reference_counts"]
            # Do not replace any normal day or silently excuse another missing day.
            if counts[DEC03_DAY] == 0 and all(counts[d] for d in days if d != DEC03_DAY):
                try:
                    replacement = private_dec03()
                    if replacement is not None:
                        ledger = make_ledger(repair_dec03(catalogs, replacement), days, repaired=True)
                except Exception:
                    # A private storage failure must not block ordinary publication.
                    return pending_ledger(day, "approved_dec03_reference_unavailable")
                if ledger is None:
                    return pending_ledger(day, "approved_dec03_reference_unavailable")
    except (ValueError, OSError, subprocess.CalledProcessError, KeyError, TypeError):
        return pending_ledger(day, "missing_or_invalid_saved_sessions")
    if ledger is None:
        return pending_ledger(day, "incomplete_same_source_window")
    return ledger


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             allow_nan=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def input_digest(catalog, days, *, repo_dir):
    """Bind cache to the exact history search, working catalog and calculator.

    A commit SHA list is cheap to read and binds all historical catalog blobs
    that saved_git_catalogs could select. Do not rely on date or HEAD alone.
    """
    try:
        revisions = subprocess.check_output(
            ["git", "-C", str(repo_dir), "log", "-n", "60", "--format=%H",
             "HEAD", "--", "docs/v22-market-catalog.json"],
            text=True, encoding="utf-8").splitlines()
        if not revisions:
            return None
        modules = ("v3_liquidity_operational.py", "v3_liquidity_saved_reference.py",
                   "v3_liquidity_overlay.py", "v3_personal_score_adjustments.py")
        implementation = {name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                          for name in modules}
        return _digest({"sessions": days, "catalog": catalog,
                        "catalog_revisions": revisions, "implementation": implementation})
    except (ValueError, OSError, subprocess.CalledProcessError):
        return None


def _cache_valid(ledger, catalog, key):
    if not key or not isinstance(ledger, dict):
        return False
    try:
        cache = ledger.get("input_cache")
        body = {k: v for k, v in ledger.items() if k != "input_cache"}
        if (not isinstance(cache, dict) or cache.get("input_sha256") != key
                or cache.get("ledger_sha256") != _digest(body)):
            return False
        if body.get("status") == "pending":
            return body == pending_ledger(catalog["date"], "incomplete_same_source_window")
        roster = {r["code"]: r for r in catalog["rows"]}
        if len(roster) != len(catalog["rows"]) or len(roster) != catalog["listed_total"]:
            return False
        validate(body, {"asof": catalog["date"], "rows": roster})
        return True
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def refresh_if_changed(catalog, days, *, repo_dir, previous=None):
    """Reuse exact results; a transient Dec03 repair failure must retry."""
    key = input_digest(catalog, days, repo_dir=repo_dir)
    retry_pending = (DEC03_DAY in days and isinstance(previous, dict)
                     and previous.get("status") == "pending")
    if not retry_pending and _cache_valid(previous, catalog, key):
        return previous, True
    ledger = refresh_ledger(catalog, days, repo_dir=repo_dir)
    if (key and ledger.get("reason") != "missing_or_invalid_saved_sessions"
            and not (DEC03_DAY in days and ledger.get("status") == "pending")):
        ledger["input_cache"] = {"input_sha256": key, "ledger_sha256": _digest(ledger)}
    return ledger, False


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
    previous = None
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    ledger, hit = refresh_if_changed(catalog, days, repo_dir=root.resolve().parent,
                                     previous=previous)
    # Retain the tracked path; do not rewrite an unchanged, validated result.
    if not hit or not path.is_file():
        path.write_text(json.dumps(ledger, ensure_ascii=False, allow_nan=False,
                                   separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps({"status": "pending" if ledger.get("status") == "pending" else "points_saved",
                      "input_cache_hit": hit,
                      "asof": day, "observed": ledger["observed_count"],
                      "source": ledger["source"], "reason": ledger.get("reason"),
                      "provider_calls": 0}))


if __name__=="__main__":
    main()
