#!/usr/bin/env bash
# sync.sh must carry an edit made in an installed copy back to the repo, push it, and reinstall it
# everywhere, while refusing conflicts and credentials. install.sh must not wipe an uncollected edit
# and must point Hermes at the installed skills. Everything runs against a throwaway home, a
# throwaway bare remote, and a stand-in `hermes` command.
set -euo pipefail

repo_root=$(cd "$(dirname "$0")/.." && pwd)
fixture=$(cd "$(mktemp -d)" && pwd -P)
trap 'rm -rf "$fixture"' EXIT

repo="$fixture/repo"
remote="$fixture/remote.git"
other="$fixture/other-system"
home="$fixture/home"
skills_dir="$fixture/agents/skills"
hermes_home="$home/.hermes"

mkdir -p "$repo/scripts" "$home/.claude" "$home/.local/bin" "$hermes_home/profiles/review" "$fixture/bin"
for file in install.sh sync.sh retired-skills.txt hermes-hidden-skills.txt AGENTS.md .gitignore; do
  cp -f "$repo_root/$file" "$repo/$file"
done
for script in prune-retired-skills.py skill-sync.py hermes-mirror.py; do
  cp -f "$repo_root/scripts/$script" "$repo/scripts/$script"
done
cp -rf "$repo_root/shared" "$repo/shared"
for skill in cook explain utils; do
  cp -rf "$repo_root/$skill" "$repo/$skill"
done

# A stand-in for the Hermes CLI: `[-p profile] config get|set skills.<key> [json]` over a config
# file kept as JSON (which is also YAML), with every call logged.
cat > "$fixture/bin/hermes" <<'EOF'
#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
home = Path(os.environ['HERMES_HOME'])
args = sys.argv[1:]
profile = None
if args[:1] == ['-p']:
    profile, args = args[1], args[2:]
path = home / 'config.yaml' if profile is None else home / 'profiles' / profile / 'config.yaml'
config = json.loads(path.read_text())
verb, key = args[1], args[2]
section, name = key.split('.')
with open(home / 'calls.log', 'a') as log:
    log.write(' '.join(sys.argv[1:]) + '\n')
if verb == 'get':
    value = config.get(section, {}).get(name)
    if value is None:
        print(f'Config key not set: {key}')
        sys.exit(1)
    print(json.dumps(value))
elif verb == 'set':
    config.setdefault(section, {})[name] = json.loads(args[3])
    path.write_text(json.dumps(config))
EOF
chmod +x "$fixture/bin/hermes"
printf '{"skills": {"auto_load": ["personal-ops"]}}\n' > "$hermes_home/config.yaml"
printf '{"skills": {"disabled": ["obsidian"], "external_dirs": ["/somewhere/else"]}}\n' \
  > "$hermes_home/profiles/review/config.yaml"

export HOME="$home" HERMES_HOME="$hermes_home" AGENTS_HOME="$fixture/agents" PI_HOME="$fixture/pi"
export PATH="$fixture/bin:$PATH"
export GIT_CONFIG_GLOBAL="$fixture/gitconfig" GIT_CONFIG_NOSYSTEM=1
git config --global user.name "Sync Test"
git config --global user.email "sync-test@example.invalid"
git config --global init.defaultBranch main
git config --global commit.gpgsign false

git init --quiet --bare "$remote"
git -C "$repo" init --quiet
git -C "$repo" add -A
git -C "$repo" commit --quiet -m "initial"
git -C "$repo" remote add origin "$remote"
git -C "$repo" push --quiet -u origin main

sync() { bash "$repo/sync.sh" "$@"; }
remote_head() { git -C "$remote" rev-parse refs/heads/main; }
hermes_list() { python3 -c 'import json, sys; print(" ".join(json.load(open(sys.argv[1]))["skills"].get(sys.argv[2], [])))' "$1" "$2"; }

# First sync: nothing to collect; installs, records the installed files, mirrors into Hermes.
sync > "$fixture/out-1.txt"
test -f "$skills_dir/.skillz-files"
test -f "$skills_dir/cook/SKILL.md"
test -L "$home/.local/bin/skillz-sync"
test -z "$(git -C "$repo" status --porcelain)"
test "$(git -C "$repo" rev-parse HEAD)" = "$(remote_head)"
grep -q 'After changing a skill, run the sync' "$fixture/agents/AGENTS.md"
grep -qF "$repo/sync.sh" "$fixture/agents/AGENTS.md"

# Hermes: both profiles gain the folder and the hidden name, and keep what they had.
test "$(hermes_list "$hermes_home/config.yaml" external_dirs)" = "$skills_dir"
test "$(hermes_list "$hermes_home/config.yaml" disabled)" = "utils"
test "$(hermes_list "$hermes_home/config.yaml" auto_load)" = "personal-ops"
test "$(hermes_list "$hermes_home/profiles/review/config.yaml" external_dirs)" = "/somewhere/else $skills_dir"
test "$(hermes_list "$hermes_home/profiles/review/config.yaml" disabled)" = "obsidian utils"

# A second sync changes nothing: no commit, no push, no Hermes write.
before=$(remote_head)
: > "$hermes_home/calls.log"
sync > "$fixture/out-2.txt"
test "$(remote_head)" = "$before"
! grep -q ' set ' "$hermes_home/calls.log"
grep -q 'nothing new to share' "$fixture/out-2.txt"

# Edits in installed copies: a skill file, a shared module injected into a skill, and a new file.
printf '\nInstalled edit to cook.\n' >> "$skills_dir/cook/SKILL.md"
printf '\nInstalled edit to shared brevity.\n' >> "$skills_dir/cook/references/brevity/output-discipline.md"
printf 'A new note.\n' > "$skills_dir/explain/references/new-note.md"

# A dry run reports them and changes nothing.
sync --dry-run > "$fixture/out-dry.txt"
grep -q 'Would collect: cook/SKILL.md -> cook/SKILL.md' "$fixture/out-dry.txt"
grep -q 'Would collect: cook/references/brevity/output-discipline.md -> shared/brevity/output-discipline.md' "$fixture/out-dry.txt"
grep -q 'Would collect: explain/references/new-note.md -> explain/references/new-note.md' "$fixture/out-dry.txt"
test -z "$(git -C "$repo" status --porcelain)"
test "$(remote_head)" = "$before"

# A plain install refuses to overwrite them.
if bash "$repo/install.sh" > "$fixture/out-install.txt" 2>&1; then
  echo "install.sh overwrote uncollected edits" >&2; exit 1
fi
grep -q 'EDITED: cook/SKILL.md' "$fixture/out-install.txt"
grep -q 'Installed edit to cook.' "$skills_dir/cook/SKILL.md"

# The real sync collects, commits with the given message, pushes, and reinstalls everywhere.
sync -m "test: installed edits" > "$fixture/out-3.txt"
grep -q 'Installed edit to cook.' "$repo/cook/SKILL.md"
grep -q 'Installed edit to shared brevity.' "$repo/shared/brevity/output-discipline.md"
test ! -e "$repo/cook/references/brevity"
grep -qx 'A new note.' "$repo/explain/references/new-note.md"
test "$(git -C "$remote" log -1 --format=%s main)" = "test: installed edits"
test "$(git -C "$repo" rev-parse HEAD)" = "$(remote_head)"
test -z "$(git -C "$repo" status --porcelain)"
# The shared edit reached the other skills that inject the same module.
grep -q 'Installed edit to shared brevity.' "$skills_dir/explain/references/brevity/output-discipline.md"
grep -q 'Installed edit to shared brevity.' "$skills_dir/utils/references/brevity/output-discipline.md"

# The same file changed in the installed copy and in the repo: stop, copy nothing, push nothing.
before=$(remote_head)
printf '\nInstalled side.\n' >> "$skills_dir/cook/SKILL.md"
printf '\nRepo side.\n' >> "$repo/cook/SKILL.md"
if sync > "$fixture/out-conflict.txt" 2>&1; then
  echo "sync ignored a conflict" >&2; exit 1
fi
grep -q 'CONFLICT: cook/SKILL.md' "$fixture/out-conflict.txt"
test "$(remote_head)" = "$before"
grep -q 'Installed side.' "$skills_dir/cook/SKILL.md"
! grep -q 'Installed side.' "$repo/cook/SKILL.md"
# Settled by hand (the repo takes the installed text), the sync goes through.
cp -f "$skills_dir/cook/SKILL.md" "$repo/cook/SKILL.md"
sync -m "test: settle conflict" > /dev/null
test "$(git -C "$repo" rev-parse HEAD)" = "$(remote_head)"

# Something shaped like a credential is never committed. The token is assembled here so that no
# credential-shaped literal sits in this file.
before=$(remote_head)
fake_token="ghp_$(printf 'a%.0s' $(seq 1 36))"
printf '\ntoken: %s\n' "$fake_token" >> "$repo/explain/SKILL.md"
if sync > "$fixture/out-secret.txt" 2>&1; then
  echo "sync committed a credential-shaped line" >&2; exit 1
fi
grep -q 'SECRET? explain/SKILL.md' "$fixture/out-secret.txt"
test "$(remote_head)" = "$before"
test "$(git -C "$repo" rev-parse HEAD)" = "$before"
git -C "$repo" checkout --quiet -- explain/SKILL.md

# A skill whose frontmatter lost its name is never committed either.
printf 'no frontmatter\n' > "$repo/utils/SKILL.md"
if sync > "$fixture/out-invalid.txt" 2>&1; then
  echo "sync committed an invalid skill" >&2; exit 1
fi
grep -q 'INVALID: utils/SKILL.md' "$fixture/out-invalid.txt"
test "$(remote_head)" = "$before"
git -C "$repo" checkout --quiet -- utils/SKILL.md

# Another system pushed first: its change is pulled in, ours goes on top, both get installed.
git clone --quiet "$remote" "$other"
printf '\nFrom the other system.\n' >> "$other/explain/SKILL.md"
git -C "$other" commit --quiet -am "other: explain"
git -C "$other" push --quiet origin main
printf '\nLocal installed edit.\n' >> "$skills_dir/cook/SKILL.md"
sync -m "test: local after remote" > /dev/null
test "$(git -C "$repo" rev-parse HEAD)" = "$(remote_head)"
grep -qx 'other: explain' <<< "$(git -C "$remote" log --format=%s main)"
grep -q 'From the other system.' "$skills_dir/explain/SKILL.md"
grep -q 'Local installed edit.' "$skills_dir/cook/SKILL.md"
grep -q 'Local installed edit.' "$repo/cook/SKILL.md"

# --no-push keeps the commit local.
before=$(remote_head)
printf '\nHeld back.\n' >> "$skills_dir/cook/SKILL.md"
sync --no-push -m "test: held back" > /dev/null
test "$(remote_head)" = "$before"
test "$(git -C "$repo" log -1 --format=%s)" = "test: held back"
sync > /dev/null
test "$(git -C "$repo" rev-parse HEAD)" = "$(remote_head)"

# Taking a name off the hidden list shows the skill in Hermes again and keeps unrelated entries.
printf '# nothing hidden\n' > "$repo/hermes-hidden-skills.txt"
sync -m "test: unhide utils" > /dev/null
test "$(hermes_list "$hermes_home/config.yaml" disabled)" = ""
test "$(hermes_list "$hermes_home/profiles/review/config.yaml" disabled)" = "obsidian"
test "$(hermes_list "$hermes_home/profiles/review/config.yaml" external_dirs)" = "/somewhere/else $skills_dir"

# A machine without Hermes installs cleanly.
rm -rf "$hermes_home"
bash "$repo/install.sh" > "$fixture/out-no-hermes.txt"
grep -q 'Hermes: not set up on this machine' "$fixture/out-no-hermes.txt"

echo "SYNC TEST PASSED"
