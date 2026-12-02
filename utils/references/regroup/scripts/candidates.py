#!/usr/bin/env python3
"""List show-and-tell candidates for the Wednesday regroup.

Reads the author's PRs merged since the last regroup (plus open ones, flagged as in progress),
groups each PR's changed files into areas, and suggests the local-dev services needed to demo it.
Prints JSON for the agent to rank; it never starts containers or writes anywhere.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys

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


def last_regroup(today: dt.date) -> dt.date:
    """The most recent Wednesday strictly before today."""
    days_back = (today.weekday() - 2) % 7 or 7
    return today - dt.timedelta(days=days_back)


def gh_prs(repo: str | None, author: str, state: str, search: str) -> list[dict]:
    cmd = ['gh', 'pr', 'list', '--author', author, '--state', state, '--limit', '100',
           '--json', 'number,title,url,mergedAt,updatedAt,isDraft,files,body,headRefName']
    if search:
        cmd += ['--search', search]
    if repo:
        cmd += ['--repo', repo]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def describe(pr: dict, status: str) -> dict:
    paths = [f['path'] for f in pr.get('files') or []]
    areas = sorted({p.split('/', 1)[0] if '/' in p else '(root)' for p in paths})
    services = sorted({s for a in areas for s in SIGNAL_LIFT_SERVICES.get(a, [])})
    on_screen = [a for a in areas if a not in BACKSTAGE and a != '(root)']
    return {
        'number': pr['number'],
        'title': pr['title'],
        'url': pr['url'],
        'branch': pr.get('headRefName'),
        'status': status,
        'merged_at': pr.get('mergedAt'),
        'areas': areas,
        'suggested_services': services,
        'backstage_only': not on_screen,
        'files_changed': len(paths),
        'body': (pr.get('body') or '')[:1500],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', help='owner/repo (default: the current directory\'s repo)')
    parser.add_argument('--author', default='@me')
    parser.add_argument('--since', help='YYYY-MM-DD (default: the previous Wednesday)')
    parser.add_argument('--no-open', action='store_true', help='skip open PRs')
    args = parser.parse_args()

    since = args.since or last_regroup(dt.date.today()).isoformat()
    try:
        merged = gh_prs(args.repo, args.author, 'merged', f'merged:>={since}')
        open_prs = [] if args.no_open else gh_prs(args.repo, args.author, 'open', '')
    except subprocess.CalledProcessError as err:
        print(err.stderr or str(err), file=sys.stderr)
        return 1

    candidates = [describe(p, 'merged') for p in merged]
    candidates += [describe(p, 'draft' if p.get('isDraft') else 'open') for p in open_prs]
    json.dump({'since': since, 'candidates': candidates}, sys.stdout, indent=2)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
