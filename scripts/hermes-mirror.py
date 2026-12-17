#!/usr/bin/env python3
"""Show Hermes Agent the installed skills, through Hermes's own settings.

Hermes reads extra skill folders from `skills.external_dirs` and hides the skill names in
`skills.disabled`. For every Hermes profile this adds the installed-skills folder to the first and
the names in hermes-hidden-skills.txt to the second, keeps whatever else is set, and writes nothing
when the profile is already right. Hermes then reads the installed copies in place, so there is no
second copy to drift. A machine without Hermes is left alone.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

MANIFEST = '.skillz-manifest'
HIDDEN_STATE = '.skillz-hermes-hidden'
SKIPPED_DIRS = {'.git', 'node_modules', 'references', 'templates', 'assets', 'scripts'}


def policy_names(path):
    if not path or not path.is_file():
        return []
    names = (line.split('#', 1)[0].strip() for line in path.read_text().splitlines())
    return [name for name in names if name]


def profiles(hermes_home):
    """None is the default profile; the rest are the named ones."""
    named = sorted(p.parent.name for p in (hermes_home / 'profiles').glob('*/config.yaml'))
    return [None, *named]


def config_path(hermes_home, profile):
    return hermes_home / 'config.yaml' if profile is None else hermes_home / 'profiles' / profile / 'config.yaml'


def hermes(profile, *args):
    command = ['hermes', *(['-p', profile] if profile else []), 'config', *args]
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def read_list(hermes_home, profile, key):
    """Current value of skills.<key> as a list. Reads the file when PyYAML is here, else asks Hermes."""
    try:
        import yaml
    except ImportError:
        yaml = None
    if yaml is not None:
        loaded = yaml.safe_load(config_path(hermes_home, profile).read_text()) or {}
        value = (loaded.get('skills') or {}).get(key)
    else:
        result = hermes(profile, 'get', f'skills.{key}', '--json')
        if result.returncode != 0:
            if 'not set' in result.stdout:
                return []
            raise RuntimeError(result.stdout.strip() or f'hermes config get skills.{key} failed')
        value = json.loads(result.stdout)
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return value
    raise RuntimeError(f'skills.{key} is not a list of names: {value!r}')


def same_folder(entry, folder):
    return Path(os.path.expandvars(os.path.expanduser(entry))).resolve() == folder.resolve()


def portable(folder):
    """Write the folder the way Hermes's own example does (~/...), so configs survive a home move."""
    try:
        return '~/' + folder.resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return str(folder.resolve())


def skill_name(skill_md):
    match = re.search(r'^name:\s*["\']?([^"\'\n]+)', skill_md.read_text(errors='replace'), re.M)
    return match.group(1).strip() if match else skill_md.parent.name


def local_copies(hermes_home, names):
    """Hermes prefers its own copy of a skill over an external one of the same name."""
    roots = [hermes_home / 'skills', *sorted((hermes_home / 'profiles').glob('*/skills'))]
    for root in roots:
        for current, dirs, files in os.walk(root):
            if 'SKILL.md' in files:
                dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS]
                if skill_name(Path(current) / 'SKILL.md') in names:
                    yield Path(current)
            dirs[:] = [d for d in dirs if not d.startswith('.')]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--agents-dir', type=Path, default=Path.home() / '.agents/skills')
    parser.add_argument('--hidden', type=Path, help='file of skill names Hermes should not see')
    parser.add_argument('--hermes-home', type=Path,
                        default=Path(os.environ.get('HERMES_HOME') or Path.home() / '.hermes'))
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    if not (args.hermes_home / 'config.yaml').is_file():
        print('Hermes: not set up on this machine; mirror skipped.')
        return 0
    if shutil.which('hermes') is None:
        print(f'Hermes: {args.hermes_home} exists but the hermes command is not on PATH; mirror skipped.')
        return 0

    manifest = args.agents_dir / MANIFEST
    managed = set(manifest.read_text().split()) if manifest.is_file() else set()
    hidden = [name for name in policy_names(args.hidden)]
    state = args.agents_dir / HIDDEN_STATE
    previously_hidden = set(state.read_text().split()) if state.is_file() else set()
    no_longer_hidden = previously_hidden - set(hidden)

    changed = 0
    failed = 0
    for profile in profiles(args.hermes_home):
        label = profile or 'default'
        try:
            folders = read_list(args.hermes_home, profile, 'external_dirs')
            disabled = read_list(args.hermes_home, profile, 'disabled')
        except (OSError, RuntimeError, ValueError) as error:
            print(f'Hermes: {label}: could not read the skills settings ({error}); left alone.', file=sys.stderr)
            failed += 1
            continue
        updates = {}
        if not any(same_folder(entry, args.agents_dir) for entry in folders):
            updates['external_dirs'] = [*folders, portable(args.agents_dir)]
        wanted = [name for name in disabled if name not in no_longer_hidden]
        wanted += [name for name in hidden if name not in wanted]
        if wanted != disabled:
            updates['disabled'] = wanted
        if not updates:
            print(f'Hermes: {label}: already mirrors {portable(args.agents_dir)}.')
            continue
        for key, value in updates.items():
            if args.dry_run:
                print(f'Hermes: {label}: would set skills.{key} = {json.dumps(value)}')
                continue
            result = hermes(profile, 'set', f'skills.{key}', json.dumps(value))
            if result.returncode != 0:
                print(f'Hermes: {label}: setting skills.{key} failed: {result.stdout.strip()}', file=sys.stderr)
                failed += 1
                break
            print(f'Hermes: {label}: set skills.{key} = {json.dumps(value)}')
        else:
            changed += 1

    if not args.dry_run and not failed:
        if hidden:
            state.write_text('\n'.join(hidden) + '\n')
        elif state.is_file():
            state.unlink()
    for copy in local_copies(args.hermes_home, managed):
        print(f'Hermes: WARN: {copy} is a local copy of an installed skill and hides it in Hermes; '
              'remove it there to use the installed one.', file=sys.stderr)
    if changed and not args.dry_run:
        print(f'Hermes: {changed} profile(s) updated. New sessions see the change; a profile that runs '
              'in a Docker sandbox starts a fresh container on its next use.')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
