"""Verify the exact operating snapshot served on the public screener."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from io import StringIO
import json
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

    # Run the same attachment and validation used by the browser.
    with TemporaryDirectory() as temp:
        path = Path(temp)
        (path / filenames[0]).write_bytes(market)
        (path / OUTPUT).write_bytes(score_json)
        if prices is not None:
            (path / filenames[2]).write_bytes(prices)
        script = Path(__file__).resolve().parent / 'scripts/audit_operational_publication.cjs'
        evidence = json.loads(subprocess.check_output(['node', str(script), temp], text=True))

    report = json.loads(score_json)
    published_ranks = json.loads(history)['days']
    ranked = {code: row['rank'] for code, row in report['rows'].items() if row['rank'] is not None}
    latest = published_ranks[-1] if published_ranks else {}
    rank_current = (latest.get('asof') == report['asof']
                    and latest.get('source_digest') == report['source_digest']
                    and latest.get('ranks') == ranked)
    checked = evidence['regular_close']
    priced = len(json.loads(market)['stocks'])
    return {
        'preopen_search_ready': rank_current and priced > 0 and checked['linked'] == priced,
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
                        help="Require current public display prices and ranking as well as scores")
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
        raise SystemExit('Pre-open search is incomplete: check displayed closes and rank history.')


if __name__ == "__main__":
    main()
