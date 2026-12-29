"""Publish a compact display-only index of the latest actually published R1e ranks.

Historical days are resolved by walking the versioned comparison file on main,
not by choosing an arbitrary digest, file mtime, or today's reconstructed score.
"""
import argparse
from contextlib import closing
from datetime import date
import json
import math
from pathlib import Path
import re
import subprocess

VERSION = 'v3-stable-r1e-operational-research'
SCHEMA = 'v3-rank-history-1'
COMPARISON = 'docs/v3-operational-research-comparison.json'
OUTPUT = 'v3-rank-history.json'
DIGEST = re.compile(r'[a-f0-9]{64}')
CODE = re.compile(r'[0-9A-Z]{6}')
ARCHIVE_NAME = re.compile(r'(\d{4}-\d{2}-\d{2})-[a-f0-9]{12}\.json')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def valid_date(value):
    try:
        return type(value) is str and date.fromisoformat(value).isoformat() == value
    except (ValueError, TypeError):
        return False


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def resolve(root, comparison):
    day = comparison.get('asof')
    coverage = comparison.get('operational_coverage', {})
    digest = coverage.get('source_digest')
    if (comparison.get('version') != VERSION or not valid_date(day)
            or not isinstance(digest, str) or not DIGEST.fullmatch(digest)):
        raise ValueError('unrecognized_rank_snapshot')
    snapshot = read(root / 'score-history' / VERSION / f'{day}-{digest[:12]}.json')
    rows = snapshot.get('rows')
    if (snapshot.get('version') != VERSION or snapshot.get('asof') != day
            or snapshot.get('source_digest') != digest or not isinstance(rows, dict)
            or len(rows) != coverage.get('listed_total')):
        raise ValueError('rank_snapshot_identity_mismatch')
    for code, row in rows.items():
        if (not CODE.fullmatch(code) or not isinstance(row, list) or len(row) != 6
                or (row[2] is not None and not finite(row[2]))
                or not finite(row[3])):
            raise ValueError('invalid_rank_snapshot_row')
    ordered = sorted((code for code, row in rows.items() if row[2] is not None),
                     key=lambda code: (-rows[code][2], -rows[code][3], code))
    if len(ordered) != coverage.get('ranked_count'):
        raise ValueError('rank_snapshot_count_mismatch')
    return {'asof': day, 'source_digest': digest,
            'ranks': {code: rank for rank, code in enumerate(ordered, 1)}}


def target_dates(root, current):
    day = current['asof']
    paths = (root / 'score-history' / VERSION).glob('*.json')
    dates = {m.group(1) for p in paths if (m := ARCHIVE_NAME.fullmatch(p.name))
             and valid_date(m.group(1)) and m.group(1) <= day}
    return sorted(dates | {day})[-21:]


def prior_days(root):
    path = root / OUTPUT
    if not path.exists():
        return {}
    data = read(path)
    if data.get('schema') != SCHEMA or data.get('version') != VERSION:
        raise ValueError('invalid_rank_history_schema')
    return {d['asof']: d for d in data['days']}


def needs_history(dates, prior):
    # Backfill on first publication, date rollover, or an newly discovered archived date.
    if not prior or dates[-1] != max(prior):
        return True
    return any(day not in prior for day in dates[:-1])


def historical_comparisons(repo_dir=None):
    commits = subprocess.check_output(
        ['git', 'log', '--first-parent', '--format=%H', '--', COMPARISON],
        text=True, cwd=repo_dir).splitlines()
    if not commits:
        return

    # Keep exactly the original newest-first first-parent order, but use one
    # Git process for the object reads instead of starting git show per commit.
    # Send only one request at a time so stopping after the wanted dates does
    # not read the older history or leave a pipe blocked on unwritten output.
    command = ['git', 'cat-file', '--batch']
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          cwd=repo_dir) as process:
        for commit in commits:
            process.stdin.write(f'{commit}:{COMPARISON}\n'.encode('ascii'))
            process.stdin.flush()
            header = process.stdout.readline().split()
            if (len(header) != 3 or header[1] != b'blob'
                    or not re.fullmatch(rb'[0-9a-f]{40}|[0-9a-f]{64}', header[0])
                    or not header[2].isdigit()):
                raise ValueError('rank_history_comparison_blob_unavailable')
            size = int(header[2])
            raw = process.stdout.read(size)
            if len(raw) != size or process.stdout.read(1) != b'\n':
                raise ValueError('rank_history_comparison_blob_truncated')
            yield json.loads(raw)
        process.stdin.close()
        if process.wait() != 0:
            raise subprocess.CalledProcessError(process.returncode, command)


def build(root, comparisons=()):
    current = read(root / Path(COMPARISON).name)
    dates = target_dates(root, current)
    prior = prior_days(root)
    latest = resolve(root, current)
    # Cross-check the exact operational published ranks rather than trusting a new sort.
    score = read(root / 'v3-operational-research-scores.json')
    if (score.get('asof') != latest['asof'] or score.get('version') != VERSION
            or score.get('source_digest') != latest['source_digest']
            or {code: row['rank'] for code, row in score['rows'].items()
                if row['rank'] is not None} != latest['ranks']):
        raise ValueError('current_rank_reconciliation_failed')
    out = {day: prior[day] for day in dates[:-1] if day in prior}
    if needs_history(dates, prior):
        wanted = set(dates[:-1])
        for comparison in comparisons:
            day = comparison.get('asof')
            if comparison.get('version') != VERSION or day not in wanted:
                continue
            # Newest main publication first. Do not silently fall back to an older
            # snapshot if the newest has inconsistent source evidence.
            out[day] = resolve(root, comparison)
            wanted.remove(day)
            if not wanted:
                break
    out[dates[-1]] = latest
    days = [out.get(day, {'asof': day, 'source_digest': None, 'ranks': {}}) for day in dates]
    return {'schema': SCHEMA, 'version': VERSION, 'days': days}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docs', type=Path, default=Path('docs'))
    parser.add_argument('--needs-history', action='store_true')
    args = parser.parse_args()
    current = read(args.docs / Path(COMPARISON).name)
    needed = needs_history(target_dates(args.docs, current), prior_days(args.docs))
    if args.needs_history:
        print('yes' if needed else 'no')
        return
    if needed:
        with closing(historical_comparisons()) as comparisons:
            data = build(args.docs, comparisons)
    else:
        data = build(args.docs)
    path = args.docs / OUTPUT
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False)+'\n',
                   encoding='utf-8')
    tmp.replace(path)
    print('rank_history_days', len(data['days']), 'observed',
          sum(d['source_digest'] is not None for d in data['days']))


if __name__ == '__main__':
    main()
