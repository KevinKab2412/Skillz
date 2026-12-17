#!/usr/bin/env python3
"""Helpers for sync.sh and install.sh: keep the repo and the installed skills in step.

record   after an install: hash every installed file of the skills this repo manages
pending  before an install: list installed files whose edits the repo does not have yet
collect  before a commit: copy files edited under ~/.agents/skills back to their source in the repo
check    before a commit: every top-level skill still has a name and a description
scan     before a commit: refuse added lines that look like credentials (the repo is public)
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

BASELINE = '.skillz-files'
MANIFEST = '.skillz-manifest'
IGNORED_NAMES = {'.DS_Store', '__pycache__'}
IGNORED_SUFFIXES = ('.pyc',)
SECRET_PATTERNS = {
    'private key block': r'-----BEGIN [A-Z ]*PRIVATE KEY-----',
    'Anthropic key': r'sk-ant-[A-Za-z0-9_-]{20,}',
    'OpenAI-style key': r'\bsk-[A-Za-z0-9]{32,}\b',
    'GitHub token': r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b',
    'Slack token': r'\bxox[abprs]-[A-Za-z0-9-]{10,}\b',
    'AWS access key': r'\bAKIA[0-9A-Z]{16}\b',
}
ENV_FILE = re.compile(r'(^|/)\.env(\.(?!example$|sample$|template$)[^/]+)?$')
MAX_SCAN_BYTES = 2_000_000


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def managed_skills(agents_dir):
    manifest = agents_dir / MANIFEST
    if not manifest.is_file():
        return []
    return [name.strip() for name in manifest.read_text().splitlines() if name.strip()]


def shared_modules(skill_dir, repo):
    """Modules install.sh injected from shared/ into this skill's references/."""
    manifest = skill_dir / 'references' / '.shared'
    if not manifest.is_file():
        return set()
    named = {line.split('#', 1)[0].strip() for line in manifest.read_text().splitlines()} - {''}
    return {module for module in named if (repo / 'shared' / module).is_dir()}


def installed_files(skill_dir):
    for current, dirs, files in os.walk(skill_dir, followlinks=False):
        here = Path(current)
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_NAMES and not (here / d).is_symlink())
        for name in sorted(files):
            path = here / name
            if name in IGNORED_NAMES or name.endswith(IGNORED_SUFFIXES) or path.is_symlink():
                continue
            yield path


def source_for(skill, relative, modules):
    """Repo path an installed file came from: shared/<module>/ for injected modules, else the skill."""
    parts = relative.parts
    if len(parts) > 2 and parts[0] == 'references' and parts[1] in modules:
        return Path('shared', *parts[1:])
    return Path(skill) / relative


def record(agents_dir, repo):
    files = {}
    for skill in managed_skills(agents_dir):
        skill_dir = agents_dir / skill
        if not skill_dir.is_dir():
            continue
        modules = shared_modules(skill_dir, repo)
        for path in installed_files(skill_dir):
            source = source_for(skill, path.relative_to(skill_dir), modules)
            files[path.relative_to(agents_dir).as_posix()] = {
                'sha256': digest(path), 'source': source.as_posix()}
    target = agents_dir / BASELINE
    temporary = target.with_name(target.name + '.tmp')
    temporary.write_text(json.dumps({'version': 1, 'files': files}, indent=1, sort_keys=True) + '\n')
    os.replace(temporary, target)
    print(f'Recorded: {len(files)} installed file(s) in {target}')
    return 0


def git_ignored(repo, relative):
    result = subprocess.run(['git', '-C', str(repo), 'check-ignore', '-q', relative.as_posix()],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.returncode == 0


def plan_collection(agents_dir, repo):
    """Compare installed files with the install record and the repo.

    Returns (plans, conflicts, notes). plans maps a repo-relative path to the installed file whose
    edit belongs there; conflicts are edits that cannot be placed without a human choice.
    """
    skills = managed_skills(agents_dir)
    baseline_path = agents_dir / BASELINE
    baseline = json.loads(baseline_path.read_text())['files'] if baseline_path.is_file() else None
    plans, conflicts, notes, seen = {}, [], [], set()
    for skill in skills:
        skill_dir = agents_dir / skill
        if not (repo / skill / 'SKILL.md').is_file():
            notes.append(f'no longer in the repo, skipped: {skill}')
            continue
        if not skill_dir.is_dir():
            notes.append(f'not installed, skipped: {skill}')
            continue
        modules = shared_modules(skill_dir, repo)
        for path in installed_files(skill_dir):
            key = path.relative_to(agents_dir).as_posix()
            seen.add(key)
            entry = (baseline or {}).get(key)
            current = digest(path)
            if entry and current == entry['sha256']:
                continue
            relative = Path(entry['source']) if entry else source_for(skill, path.relative_to(skill_dir), modules)
            source = repo / relative
            if source.is_file():
                in_repo = digest(source)
                if in_repo == current:
                    continue
                if baseline is None:
                    conflicts.append((key, relative, 'differs from the repo and no install record says which side changed'))
                    continue
                if entry is None:
                    conflicts.append((key, relative, 'new here, but the repo already has a different file at that path'))
                    continue
                if in_repo != entry['sha256']:
                    conflicts.append((key, relative, 'changed in the installed copy and in the repo'))
                    continue
            elif entry is not None:
                conflicts.append((key, relative, 'edited in the installed copy, removed from the repo'))
                continue
            elif git_ignored(repo, relative):
                notes.append(f'ignored by the repo, left alone: {key}')
                continue
            earlier = plans.get(relative)
            if earlier and earlier[1] != current:
                conflicts.append((key, relative, f'edited differently in {earlier[0].relative_to(agents_dir).as_posix()}'))
                continue
            plans.setdefault(relative, (path, current))
    for key in sorted(baseline or {}):
        skill = key.split('/', 1)[0]
        if skill in skills and key not in seen and (repo / skill / 'SKILL.md').is_file():
            notes.append(f'deleted from the installed copy, kept in the repo: {key}')
    return plans, conflicts, notes


def pending(agents_dir, repo):
    """Exit 4 when an install would overwrite edits the repo does not have."""
    if not (agents_dir / BASELINE).is_file():
        return 0
    plans, conflicts, _ = plan_collection(agents_dir, repo)
    edited = sorted({plans[relative][0].relative_to(agents_dir).as_posix() for relative in plans}
                    | {key for key, _, _ in conflicts})
    for key in edited:
        print(f'EDITED: {key}', file=sys.stderr)
    return 4 if edited else 0


def collect(agents_dir, repo, dry_run=False):
    plans, conflicts, notes = plan_collection(agents_dir, repo)
    for note in notes:
        print(f'Note: {note}')
    if conflicts:
        for key, relative, reason in conflicts:
            print(f'CONFLICT: {key} ({reason}); repo file: {relative.as_posix()}', file=sys.stderr)
        print('Nothing was copied. Settle each conflict by hand, then run the sync again.', file=sys.stderr)
        if not (agents_dir / BASELINE).is_file():
            print('This system has no install record yet. If the installed copies hold no edits worth '
                  'keeping, run install.sh once: it replaces them and writes the record.', file=sys.stderr)
        return 3
    for relative in sorted(plans):
        path = plans[relative][0]
        print(f'{"Would collect" if dry_run else "Collected"}: {path.relative_to(agents_dir).as_posix()} -> {relative.as_posix()}')
        if not dry_run:
            (repo / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, repo / relative)
    if not plans:
        print('Installed copies hold no edits to collect.')
    return 0


def check(repo):
    problems = []
    for skill_md in sorted(repo.glob('*/SKILL.md')):
        text = skill_md.read_text()
        frontmatter = text.split('---', 2)[1] if text.startswith('---\n') and text.count('---') >= 2 else ''
        for field in ('name', 'description'):
            if not re.search(rf'^{field}:\s*\S', frontmatter, re.M):
                problems.append(f'{skill_md.relative_to(repo).as_posix()}: frontmatter has no {field}')
    for problem in problems:
        print(f'INVALID: {problem}', file=sys.stderr)
    return 2 if problems else 0


def git_output(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, stdout=subprocess.PIPE).stdout


def scan(repo):
    """Look only at what this commit would add: added lines of tracked files and whole new files."""
    findings = set()

    def inspect(name, text):
        for kind, pattern in SECRET_PATTERNS.items():
            if re.search(pattern, text):
                findings.add((name, kind))

    changed = git_output(repo, 'diff', 'HEAD', '--name-only', '--diff-filter=d', '-z').decode().split('\0')
    for name in filter(None, changed):
        diff = git_output(repo, 'diff', 'HEAD', '--unified=0', '--no-color', '--no-ext-diff', '--', name)
        for line in diff.decode('utf-8', 'replace').splitlines():
            if line.startswith('+') and not line.startswith('+++ '):
                inspect(name, line[1:])
    untracked = git_output(repo, 'ls-files', '--others', '--exclude-standard', '-z').decode().split('\0')
    added = git_output(repo, 'diff', 'HEAD', '--name-only', '--diff-filter=A', '-z').decode().split('\0')
    for name in sorted({n for n in untracked + added if n}):
        if ENV_FILE.search(name):
            findings.add((name, 'environment file'))
        path = repo / name
        if name in untracked and path.is_file() and path.stat().st_size <= MAX_SCAN_BYTES:
            inspect(name, path.read_bytes().decode('utf-8', 'replace'))
    for name, kind in sorted(findings):
        print(f'SECRET? {name}: looks like a {kind}', file=sys.stderr)
    if findings:
        print('Nothing was committed. Remove these, or set SKILLZ_SYNC_SKIP_SCAN=1 if they are false alarms.',
              file=sys.stderr)
    return 5 if findings else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=('record', 'pending', 'collect', 'check', 'scan'))
    parser.add_argument('--agents-dir', type=Path, default=Path.home() / '.agents/skills')
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if args.command == 'record':
        return record(args.agents_dir, args.repo)
    if args.command == 'pending':
        return pending(args.agents_dir, args.repo)
    if args.command == 'collect':
        return collect(args.agents_dir, args.repo, args.dry_run)
    if args.command == 'check':
        return check(args.repo)
    return scan(args.repo)


if __name__ == '__main__':
    sys.exit(main())
