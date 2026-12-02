#!/usr/bin/env python3
"""Regroup history and show-and-tell candidates.

  gather  List PRs worth offering since the last recorded regroup, minus what was already shown.
  record  Save the delivered regroup and the PRs it offered.
  shown   Mark which offered PRs Kevin actually demoed.

State lives in ~/Documents/Regroup/regroup.db (schema in ../schema.sql).
gather only reads GitHub and the database; it never starts containers.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

DB = Path.home() / 'Documents/Regroup/regroup.db'
SCHEMA = Path(__file__).resolve().parent.parent / 'schema.sql'

# Signal Lift: top-level directory -> local-dev compose services that demo it.
# Compose starts each service's dependencies, so list only the ones you browse or watch.
SIGNAL_LIFT_SERVICES = {
    'api': ['dashboard'],
    'admin': ['admin', 'mailpit'],
    'core': ['admin', 'worker', 'beat', 'mailpit', 'dashboard'],
    'orchestration': ['dagster', 'dagster-daemon'],
    'transform': ['dagster', 'dagster-daemon'],
    'ingest': ['dagster', 'dagster-daemon'],
}
# Areas with nothing to show on screen.
BACKSTAGE = {'docs', 'adr', 'tests', 'experiments', 'deploy', 'scripts', '.github', 'tasks',
             'explanations'}
PR_FIELDS = 'number,title,url,state,mergedAt,isDraft,files,body,headRefName'


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec='seconds')


def parse_time(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    return parsed if parsed.tzinfo else parsed.astimezone()


def previous_wednesday(today: dt.date) -> dt.date:
    """The most recent Wednesday strictly before today."""
    return today - dt.timedelta(days=(today.weekday() - 2) % 7 or 7)


def next_wednesday(today: dt.date) -> dt.date:
    """Today if it is Wednesday, else the coming one."""
    return today + dt.timedelta(days=(2 - today.weekday()) % 7)


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.executescript(SCHEMA.read_text())
    return conn


def gh(*args: str) -> object:
    out = subprocess.run(['gh', *args], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def current_repo() -> str:
    return gh('repo', 'view', '--json', 'nameWithOwner')['nameWithOwner']


def status_of(pr: dict) -> str:
    if pr.get('mergedAt'):
        return 'merged'
    if pr.get('state') == 'CLOSED':
        return 'closed'
    return 'draft' if pr.get('isDraft') else 'open'


def describe(repo: str, pr: dict) -> dict:
    paths = [f['path'] for f in pr.get('files') or []]
    areas = sorted({p.split('/', 1)[0] if '/' in p else '(root)' for p in paths})
    services = sorted({s for a in areas for s in SIGNAL_LIFT_SERVICES.get(a, [])})
    on_screen = [a for a in areas if a not in BACKSTAGE and a != '(root)']
    return {
        'repo': repo,
        'number': pr['number'],
        'title': pr['title'],
        'url': pr['url'],
        'branch': pr.get('headRefName'),
        'status': status_of(pr),
        'merged_at': pr.get('mergedAt'),
        'areas': areas,
        'suggested_services': services,
        'backstage_only': not on_screen,
        'files_changed': len(paths),
        'body': (pr.get('body') or '')[:1500],
    }


def history(conn: sqlite3.Connection, repo: str, number: int) -> dict:
    rows = conn.execute(
        'SELECT r.regroup_date, i.status, i.shown FROM items i JOIN regroups r ON r.id = i.regroup_id '
        'WHERE i.repo = ? AND i.number = ? ORDER BY r.regroup_date', (repo, number)).fetchall()
    shown = [r for r in rows if r['shown']]
    return {
        'offered_on': [r['regroup_date'] for r in rows],
        'shown_on': [r['regroup_date'] for r in shown],
        'shown_as': [r['status'] for r in shown],
    }


def cmd_gather(args: argparse.Namespace) -> int:
    conn = connect(args.db)
    last = conn.execute('SELECT regroup_date, covers_to FROM regroups '
                        'ORDER BY regroup_date DESC, id DESC LIMIT 1').fetchone()
    if args.since:
        since = args.since
    elif last:
        since = last['covers_to']
    else:
        since = previous_wednesday(dt.date.today()).isoformat()
    since_time = parse_time(since if 'T' in since else since + 'T00:00:00')
    generated_at = now()

    candidates, skipped = [], []
    for repo in args.repo or [current_repo()]:
        prs = gh('pr', 'list', '--repo', repo, '--author', args.author, '--state', 'merged',
                 '--limit', '100', '--search', f'merged:>={since_time.date().isoformat()}',
                 '--json', PR_FIELDS)
        prs = [p for p in prs if parse_time(p['mergedAt']) > since_time]
        prs += gh('pr', 'list', '--repo', repo, '--author', args.author, '--state', 'open',
                  '--limit', '100', '--json', PR_FIELDS)
        seen = {p['number'] for p in prs}
        # Offered before but never shown: still eligible, whatever their merge date.
        for row in conn.execute('SELECT DISTINCT number FROM items WHERE repo = ? AND number NOT IN '
                                '(SELECT number FROM items WHERE repo = ? AND shown = 1)',
                                (repo, repo)):
            if row['number'] not in seen:
                pr = gh('pr', 'view', str(row['number']), '--repo', repo, '--json', PR_FIELDS)
                if status_of(pr) != 'closed':
                    prs.append(pr)
                    seen.add(pr['number'])

        for pr in prs:
            item = describe(repo, pr)
            item['history'] = history(conn, repo, pr['number'])
            shown_as = item['history']['shown_as']
            if shown_as and ('merged' in shown_as or item['status'] != 'merged'):
                # Already demoed, and nothing new since: merged and shown, or still in progress.
                skipped.append({'repo': repo, 'number': pr['number'], 'title': pr['title'],
                                'shown_on': item['history']['shown_on']})
                continue
            if shown_as:
                item['note'] = f"shown as work in progress on {item['history']['shown_on'][-1]}; merged since"
            candidates.append(item)

    json.dump({'since': since, 'generated_at': generated_at,
               'regroup_date': next_wednesday(dt.date.today()).isoformat(),
               'candidates': candidates, 'already_shown': skipped}, sys.stdout, indent=2)
    print()
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    data = json.loads(Path(args.candidates).read_text())
    by_number = {}
    for c in data['candidates']:
        by_number.setdefault(c['number'], []).append(c)
    conn = connect(args.db)
    prev = conn.execute('SELECT covers_to FROM regroups ORDER BY regroup_date DESC, id DESC '
                        'LIMIT 1').fetchone()
    with conn:
        cur = conn.execute(
            'INSERT INTO regroups (regroup_date, created_at, covers_from, covers_to, body) '
            'VALUES (?, ?, ?, ?, ?)',
            (args.date or data['regroup_date'], now(), prev['covers_to'] if prev else None,
             data['generated_at'], Path(args.body).read_text()))
        for number in args.offered:
            matches = by_number.get(number)
            if not matches:
                print(f'PR #{number} is not in {args.candidates}', file=sys.stderr)
                return 1
            for c in matches:
                conn.execute('INSERT INTO items (regroup_id, repo, number, title, status) '
                             'VALUES (?, ?, ?, ?, ?)',
                             (cur.lastrowid, c['repo'], number, c['title'], c['status']))
    print(f'recorded regroup {cur.lastrowid} with {len(args.offered)} offered PRs')
    return 0


def cmd_shown(args: argparse.Namespace) -> int:
    conn = connect(args.db)
    row = conn.execute('SELECT id FROM regroups WHERE regroup_date = ? ORDER BY id DESC LIMIT 1',
                       (args.date,)).fetchone() if args.date else conn.execute(
        'SELECT id FROM regroups ORDER BY regroup_date DESC, id DESC LIMIT 1').fetchone()
    if not row:
        print('no recorded regroup to mark', file=sys.stderr)
        return 1
    with conn:
        for number in args.numbers:
            sql = 'UPDATE items SET shown = 1 WHERE regroup_id = ? AND number = ?'
            params = [row['id'], number]
            if args.repo:
                sql += ' AND repo = ?'
                params.append(args.repo)
            if conn.execute(sql, params).rowcount == 0:
                print(f'PR #{number} was not offered in that regroup', file=sys.stderr)
                return 1
    print(f'marked {len(args.numbers)} PRs as shown')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', type=Path, default=DB)
    sub = parser.add_subparsers(dest='command', required=True)

    gather = sub.add_parser('gather', help='list candidates as JSON')
    gather.add_argument('--repo', action='append', help='owner/repo; repeat for several')
    gather.add_argument('--author', default='@me')
    gather.add_argument('--since', help='override the watermark (YYYY-MM-DD or ISO8601)')
    gather.set_defaults(func=cmd_gather)

    record = sub.add_parser('record', help='save the delivered regroup')
    record.add_argument('--candidates', required=True, help='the gather JSON this regroup used')
    record.add_argument('--body', required=True, help='regroup.md as delivered')
    record.add_argument('--date', help='regroup Wednesday (default: from the gather JSON)')
    record.add_argument('--offered', type=int, nargs='+', required=True, help='PR numbers on the menu')
    record.set_defaults(func=cmd_record)

    shown = sub.add_parser('shown', help='mark PRs as demoed')
    shown.add_argument('numbers', type=int, nargs='+')
    shown.add_argument('--date', help='regroup Wednesday (default: the latest)')
    shown.add_argument('--repo', help='owner/repo when numbers collide across repos')
    shown.set_defaults(func=cmd_shown)

    args = parser.parse_args()
    try:
        return args.func(args)
    except subprocess.CalledProcessError as err:
        print(err.stderr or str(err), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
