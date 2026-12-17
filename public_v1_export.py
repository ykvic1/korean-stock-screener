"""Public V1: read-only projection of a verified personal ranking. No provider calls."""
import argparse
import json
import math
import os
import re
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError

MODEL = "v3-stable-r1e-operational-research"
AREAS = {"volume": 25, "technical": 30, "financial": 12.5, "valuation": 12.5, "momentum": 20}
FIELDS = {"code", "name", "market", "rank", "score", "areas", "history"}
REQUIRED = {"code", "name", "market", "rank", "score"}
KST = timezone(timedelta(hours=9))
RANK_HISTORY = "v3-rank-history.json"
REGULAR_CLOSES = "v3-regular-close-prices.json"
SNAPSHOT_FILES = (
    "v3-operational-research-scores.json",
    "v3-operational-research-scores.csv",
    "data.json",
    RANK_HISTORY,
    REGULAR_CLOSES,
)

def require(condition, message):
    if not condition:
        raise ValueError(message)

def day(value):
    require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value, "invalid date")
    return value

def number(value, lo, hi):
    require(type(value) in (int, float) and math.isfinite(value) and lo <= value <= hi, "invalid score")
    return value

def rank(value):
    require(type(value) is int and 0 < value <= 10000, "invalid rank")
    return value

def project(report, history, expected, fields):
    fields = set(fields)
    require(REQUIRED <= fields <= FIELDS, "unapproved or missing fields")
    day(expected)
    require(report["asof"] == expected and report["version"] == MODEL, "wrong source date/model")
    require(history["schema"] == "v3-rank-history-1" and history["version"] == MODEL, "wrong history model")
    source = report["rows"]
    require(isinstance(source, dict) and 0 < len(source) == report["listed_total"] <= 10000, "roster mismatch")
    ranked = {code: rank(row["rank"]) for code, row in source.items() if row["rank"] is not None}
    require(ranked and len(set(ranked.values())) == len(ranked), "duplicate or empty ranks")
    days = history["days"]
    dates = [day(d["asof"]) for d in days]
    require(dates and dates == sorted(set(dates)) and dates[-1] == expected, "stale or unordered history")
    require(days[-1]["source_digest"] == report["source_digest"] and days[-1]["ranks"] == ranked, "rank source mismatch")
    cutoff = (date.fromisoformat(expected) - timedelta(days=30)).isoformat()
    recent = [d for d in days if d["asof"] >= cutoff]
    output = []
    for code, position in sorted(ranked.items(), key=lambda item: item[1]):
        row = source[code]
        require(re.fullmatch(r"[0-9A-Z]{6}", code) is not None, "invalid issuer code")
        name = row["name"]
        require(isinstance(name, str) and 0 < len(name.strip()) <= 100 and not any(ord(c) < 32 for c in name), "invalid name")
        require(row["market"] in ("KOSPI", "KOSDAQ"), "unknown market")
        require(day(row["asof"]) <= expected, "future row")
        item = {"code": code, "name": name, "market": row["market"], "rank": position,
                "score": number(row["score"], 0, 100)}
        if "areas" in fields:
            item["areas"] = {key: number(row["areas"][key]["points"], 0, budget) for key, budget in AREAS.items()}
        if "history" in fields:
            item["history"] = [rank(d["ranks"][code]) if code in d["ranks"] else None for d in recent]
        output.append(item)
    result = {"schema": "public-screener-1", "asof": expected,
              "status": "provisional", "ranked_total": len(output), "rows": output}
    if "history" in fields:
        result["history_dates"] = [d["asof"] for d in recent]
    return result

def preopen_window(today, calendar):
    prior_day = today - timedelta(days=1)
    session = calendar.date_to_session(prior_day.isoformat(), direction="previous")
    next_session = calendar.next_session(session).date()
    deadline = datetime.combine(next_session + timedelta(days=1), time(8), tzinfo=KST)
    return session.date().isoformat(), deadline.isoformat(timespec="seconds")


def atomic_write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))
        require(previous["asof"] <= payload["asof"], "older snapshot refused")
        if {k: v for k, v in previous.items() if k != "updated_kst"} == payload:
            return False
    payload = dict(payload, updated_kst=datetime.now(KST).isoformat(timespec="seconds"))
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ranks-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return True

def snapshot_file(read, filename):
    try:
        return read(filename)
    except (FileNotFoundError, HTTPError) as error:
        if filename == REGULAR_CLOSES and (
            isinstance(error, FileNotFoundError) or error.code == 404
        ):
            return None
        raise


def verified_projection(docs, expected, fields, served=None):
    from verify_public_operating_scores import verify, verify_preopen, _load, CSV, OUTPUT

    snapshot = {
        filename: snapshot_file(lambda name: (docs / name).read_bytes(), filename)
        for filename in SNAPSHOT_FILES
    }
    raw = snapshot[OUTPUT]
    verify(raw, snapshot[CSV], expected)

    def read(name):
        if snapshot[name] is None:
            raise FileNotFoundError(name)
        return snapshot[name]

    require(verify_preopen(raw, read)["preopen_search_ready"], "personal verification incomplete")
    if served is not None:
        for filename, contents in snapshot.items():
            require(
                snapshot_file(served, filename) == contents,
                f"Personal Pages differs from the verified checkout: {filename}",
            )
    return project(_load(raw), _load(read(RANK_HISTORY)), expected, fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, required=True)
    parser.add_argument("--asof", help="Fixed transaction date for a pinned snapshot; defaults to the preopen KRX date")
    parser.add_argument("--approval", type=Path, required=True, help="Private reviewed rights record")
    parser.add_argument("--out", type=Path, required=True, help="Separate staging directory/ranks.json")
    parser.add_argument("--verify-served", action="store_true", help="Match the verified checkout to personal Pages")
    args = parser.parse_args()
    # Rights record is deliberately not supplied in this repository. Never commit it or production exports.
    approval = json.loads(args.approval.read_text(encoding="utf-8"))
    require(approval.get("approved") is True and isinstance(approval.get("reference"), str)
            and approval["reference"].strip(), "data rights not approved")
    require(args.out.name == "ranks.json" and not args.out.resolve().is_relative_to(args.docs.resolve()),
            "must stage outside personal docs")
    from verify_public_operating_scores import download

    served = download if args.verify_served else None
    expected, deadline = args.asof, None
    if expected is None:
        import exchange_calendars

        expected, deadline = preopen_window(datetime.now(KST).date(), exchange_calendars.get_calendar("XKRX"))
    result = verified_projection(args.docs, expected, approval["fields"], served=served)
    if deadline is not None:
        result["next_refresh_due_kst"] = deadline
    atomic_write(args.out, result)
    print("Validated projection; ranked rows:", result["ranked_total"])

if __name__ == "__main__":
    main()
