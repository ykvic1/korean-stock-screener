"""Verify the exact operating snapshot served on the public screener."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from io import StringIO
import json
import math
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from v3_operational_research_score import OUTPUT, to_csv

CSV = "v3-operational-research-scores.csv"
PAGES = "https://ykvic1.github.io/korean-stock-screener/"


def download(filename):
    request = Request(PAGES + filename, headers={"Cache-Control": "no-cache"})
    with urlopen(request, timeout=25) as response:
        return response.read()


def verify(score_json, score_csv, expected_asof):
    report = json.loads(score_json)
    if report["asof"] != expected_asof:
        raise ValueError(f"Expected {expected_asof}; JSON is {report['asof']}")
    rows = report["rows"]
    if not rows or len(rows) != report["listed_total"]:
        raise ValueError("JSON roster count differs from listed_total")
    expected_csv = to_csv(report)
    actual_csv = score_csv.decode("utf-8-sig")
    if actual_csv != expected_csv:
        # Compare parsed cells, so equivalent newline or quoting conventions pass.
        actual_rows = list(csv.reader(StringIO(actual_csv, newline="")))
        expected_rows = list(csv.reader(StringIO(expected_csv, newline="")))
        if len(actual_rows) != len(expected_rows):
            raise ValueError(
                f"CSV row count {len(actual_rows) - 1}; expected {len(rows)}"
            )
        for index, (actual, expected) in enumerate(zip(actual_rows, expected_rows), 1):
            if actual != expected:
                raise ValueError(f"CSV and JSON differ at CSV line {index}")
    return {
        "asof": report["asof"],
        "listed_total": len(rows),
        "ranked_total": sum(row["rank"] is not None for row in rows.values()),
        "prior_date_rows": sum(row["asof"] < expected_asof for row in rows.values()),
        "json_sha256": sha256(score_json).hexdigest(),
        "csv_sha256": sha256(score_csv).hexdigest(),
    }



def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key}")
        obj[key] = value
    return obj


def _load(raw):
    return json.loads(raw, object_pairs_hook=_unique_object)


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _day(value):
    return isinstance(value, str) and date.fromisoformat(value).isoformat() == value


def _price(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _count(value):
    return type(value) is int and value >= 0


def _validate_overlay(raw, market, market_bytes):
    """Validate even an old or empty overlay; no promotion of stale quotes."""
    overlay = _load(raw)
    if not isinstance(overlay, dict):
        raise ValueError("Malformed regular-close report")
    schema = overlay.get("schema")
    legacy = schema == "v3-current-corroborated-regular-closes-1"
    next_ref = schema == "v3-current-corroborated-regular-closes-3"
    modern = next_ref or schema == "v3-current-corroborated-regular-closes-2"
    day = overlay.get("asof")
    requested, matched = overlay.get("requested_count"), overlay.get("matched_count")
    states, rows = overlay.get("states"), overlay.get("rows")
    public_hash = overlay.get("public_cache_sha256")
    official = overlay.get("official_source_sha256")
    if not (
        (legacy and overlay.get("source") == "DATED_PUBLIC_FDR_CLOSE_CORROBORATED_WITH_KRX"
         or modern and overlay.get("source") == "PUBLIC_CLOSES_CORROBORATED_WITH_KRX")
        and _day(day) and day <= market["date"]
        and overlay.get("historical_ohlcv_regular_session_verified") is False
        and overlay.get("score_recalculated") is False
        and _digest(overlay.get("source_market_sha256"))
        and (_digest(public_hash) or modern and public_hash is None)
        and isinstance(official, dict) and all(_digest(official.get(m)) for m in ("KOSPI", "KOSDAQ"))
        and _count(requested) and 0 < requested <= 10000
        and _count(matched) and matched <= requested
        and isinstance(states, dict) and states.get("matched") == matched
        and all(_count(n) for n in states.values()) and sum(states.values()) == requested
        and isinstance(rows, dict) and len(rows) == matched
    ):
        raise ValueError("Malformed or future regular-close report")

    source_counts = {"FDR_DATED_LISTING": 0, "PUBLISHED_SCREENER_PRICE": 0}
    next_hash = overlay.get("next_session_cache_sha256")
    next_day = overlay.get("next_session_date")
    if next_ref:
        source_counts["FDR_NEXT_SESSION_REFERENCE"] = 0
        if next_day is not None or next_hash is not None:
            if not (_day(next_day) and 0 < (date.fromisoformat(next_day) -
                     date.fromisoformat(day)).days <= 14 and _digest(next_hash)):
                raise ValueError("Malformed next-session reference")
    current = day == market["date"]
    if current and (overlay["source_market_sha256"] != sha256(market_bytes).hexdigest()
                    or requested != len(market["stocks"])):
        raise ValueError("Current regular-close source digest or roster mismatch")
    stocks = {row["code"]: row for row in market["stocks"]} if current else {}
    for code, quote in rows.items():
        if not (re.fullmatch(r"[0-9A-Z]{6}", code) and isinstance(quote, dict)
                and isinstance(quote.get("name"), str) and quote["name"].strip()
                and quote.get("market") in ("KOSPI", "KOSDAQ")
                and _price(quote.get("analysis_close")) and _price(quote.get("close"))):
            raise ValueError("Malformed regular-close quote")
        if modern:
            source = quote.get("public_source")
            if (source not in source_counts
                    or source == "FDR_DATED_LISTING" and not _digest(public_hash)
                    or source == "FDR_NEXT_SESSION_REFERENCE" and not _digest(next_hash)
                    or source == "PUBLISHED_SCREENER_PRICE" and quote["close"] != quote["analysis_close"]):
                raise ValueError("Regular-close quote source mismatch")
            source_counts[source] += 1
        if current:
            stock = stocks.get(code)
            if not stock or (quote["name"], quote["market"], quote["analysis_close"]) != (
                    stock["name"], stock["market"], stock["price"]):
                raise ValueError("Regular-close issuer or analysis price mismatch")
    if modern:
        counts = overlay.get("matches_by_public_source")
        if not isinstance(counts, dict) or any(
            not _count(counts.get(k)) or counts[k] != n for k, n in source_counts.items()
        ):
            raise ValueError("Regular-close source count mismatch")
    return matched if current else 0


def verify_preopen(score_json, read):
    filenames = ('data.json', 'v3-rank-history.json', 'v3-regular-close-prices.json')
    with ThreadPoolExecutor() as pool:
        pending = {name: pool.submit(read, name) for name in filenames}
        market, history = (pending[name].result() for name in filenames[:2])
        try:
            prices = pending[filenames[2]].result()
        except FileNotFoundError:
            prices = None
        except HTTPError as error:
            if error.code != 404:
                raise
            prices = None

    report = _load(score_json)
    base = _load(market)
    stocks = base["stocks"]
    if (base["date"] != report["asof"] or not stocks
            or any(not _price(row.get("price")) or row.get("price_date") != report["asof"]
                   for row in stocks)):
        raise ValueError("Base market date or positive price integrity failure")
    if not _digest(report.get("source_digest")):
        raise ValueError("Invalid operating score source digest")
    expected_linked = 0 if prices is None else _validate_overlay(prices, base, market)

    # Run the same attachment and validation used by the browser.
    with TemporaryDirectory() as temp:
        path = Path(temp)
        (path / filenames[0]).write_bytes(market)
        (path / OUTPUT).write_bytes(score_json)
        if prices is not None:
            (path / filenames[2]).write_bytes(prices)
        script = Path(__file__).resolve().parent / 'scripts/audit_operational_publication.cjs'
        evidence = json.loads(subprocess.check_output(['node', str(script), temp], text=True))

    published_ranks = _load(history)['days']
    ranked = {code: row['rank'] for code, row in report['rows'].items() if row['rank'] is not None}
    latest = published_ranks[-1] if published_ranks else {}
    rank_current = (latest.get('asof') == report['asof']
                    and latest.get('source_digest') == report['source_digest']
                    and latest.get('ranks') == ranked)
    checked = evidence['regular_close']
    priced = len(stocks)
    if checked['linked'] != expected_linked:
        raise ValueError('Regular-close attachment count mismatch')
    return {
        'preopen_search_ready': rank_current and priced > 0,
        'regular_close_verification_complete': checked['linked'] == priced,
        'rank_history_current': rank_current,
        'regular_close_status': checked['status'],
        'regular_close_asof': checked.get('asof'),
        'regular_close_verified': checked['linked'],
        'regular_close_pending': priced - checked['linked'],
        'unpriced_issuers': evidence['unpriced'],
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asof", required=True, type=date.fromisoformat)
    parser.add_argument("--docs", type=Path, help="Check a local snapshot instead of live Pages")
    parser.add_argument('--expected-docs', type=Path,
                        help='Require served files to match the checked-out snapshot')
    parser.add_argument("--preopen", action="store_true",
                        help="Require coherent current base prices, scores and ranks; report KRX verification separately")
    args = parser.parse_args()
    if args.docs and args.expected_docs:
        parser.error('--docs and --expected-docs are mutually exclusive')
    if args.docs:
        score_json = (args.docs / OUTPUT).read_bytes()
        score_csv = (args.docs / CSV).read_bytes()
    else:
        score_json = download(OUTPUT)
        score_csv = download(CSV)
    result = verify(score_json, score_csv, args.asof.isoformat())
    if args.expected_docs:
        for filename, served_hash in ((OUTPUT, result["json_sha256"]),
                                      (CSV, result["csv_sha256"])):
            expected_hash = sha256((args.expected_docs / filename).read_bytes()).hexdigest()
            if served_hash != expected_hash:
                raise ValueError(f"Public {filename} differs from the checked-out snapshot")
    if args.preopen:
        read = (lambda name: (args.docs / name).read_bytes()) if args.docs else download
        result.update(verify_preopen(score_json, read))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if args.preopen and not result['preopen_search_ready']:
        raise SystemExit('Pre-open base publication is inconsistent: check market, scores and rank history.')


if __name__ == "__main__":
    main()
