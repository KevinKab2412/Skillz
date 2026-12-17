#!/usr/bin/env bash
# One command to share a skill change with every system and every agent harness:
#
#   1. collect  edits made in installed copies (~/.agents/skills) back into this checkout
#   2. commit   whatever changed here, after a frontmatter check and a credential scan
#   3. pull     the branch from origin (rebase), so changes from other systems come in
#   4. install  run install.sh, which reinstalls the skills and refreshes the Hermes mirror
#   5. push     the result to origin
#
# The remote is public. Nothing is pushed when a conflict, an invalid skill, or something that
# looks like a credential is found. `--dry-run` shows what would happen and changes nothing.
#
# install.sh links this script as `skillz-sync` in ~/.local/bin when that directory exists.
set -euo pipefail

usage() {
  cat << 'USAGE'
Usage: sync.sh [-m "what changed"] [--dry-run] [--no-push] [--no-install]

  -m, --message   Commit message. Default: "chore(skills): sync <changed areas>".
  --dry-run       Show what would be collected, committed, installed and pushed; change nothing.
  --no-push       Collect, commit, pull and install, but leave the push for later.
  --no-install    Skip install.sh.
USAGE
}

# Resolve the checkout through the ~/.local/bin/skillz-sync symlink.
source_path="${BASH_SOURCE[0]}"
while [ -L "$source_path" ]; do
  link_dir="$(cd -P "$(dirname "$source_path")" && pwd)"
  source_path="$(readlink "$source_path")"
  [[ "$source_path" != /* ]] && source_path="$link_dir/$source_path"
done
SCRIPT_DIR="$(cd -P "$(dirname "$source_path")" && pwd)"

message=""
dry_run=0
push=1
install=1
while [ $# -gt 0 ]; do
  case "$1" in
    -m|--message)
      [ $# -ge 2 ] || { echo "sync: $1 needs a message" >&2; exit 64; }
      message="$2"; shift 2 ;;
    --dry-run) dry_run=1; shift ;;
    --no-push) push=0; shift ;;
    --no-install) install=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "sync: unknown option: $1" >&2; usage >&2; exit 64 ;;
  esac
done

AGENTS_DIR="${AGENTS_HOME:-$HOME/.agents}/skills"
helper="$SCRIPT_DIR/scripts/skill-sync.py"
cd "$SCRIPT_DIR"

git rev-parse --is-inside-work-tree >/dev/null 2>&1 || { echo "sync: $SCRIPT_DIR is not a git checkout" >&2; exit 1; }
branch=$(git symbolic-ref --quiet --short HEAD) || { echo "sync: HEAD is detached; check out a branch first" >&2; exit 1; }
git_dir=$(git rev-parse --absolute-git-dir)
if [ -d "$git_dir/rebase-merge" ] || [ -d "$git_dir/rebase-apply" ]; then
  echo "sync: a rebase is already in progress in $SCRIPT_DIR; finish or abort it first" >&2
  exit 1
fi

# A dry run reports what the first two steps would do and stops.
if [ "$dry_run" -eq 1 ]; then
  collect_report=$(python3 "$helper" collect --agents-dir "$AGENTS_DIR" --repo "$SCRIPT_DIR" --dry-run)
  printf '%s\n' "$collect_report"
  local_changes=$(git status --short)
  if [ -n "$local_changes" ]; then
    python3 "$helper" check --repo "$SCRIPT_DIR"
    if [ "${SKILLZ_SYNC_SKIP_SCAN:-0}" != "1" ]; then
      python3 "$helper" scan --repo "$SCRIPT_DIR"
    fi
    echo "Already changed in this checkout on $branch:"
    printf '%s\n' "$local_changes"
  fi
  case "$collect_report" in *"Would collect: "*) local_changes=yes ;; esac
  if [ -n "$local_changes" ]; then
    echo "Dry run: would commit the above, pull origin/$branch, run install.sh and push. Nothing was changed."
  else
    echo "Dry run: nothing to commit. Would pull origin/$branch, run install.sh and push anything unpushed. Nothing was changed."
  fi
  exit 0
fi

# 1. Collect edits made in the installed copies.
python3 "$helper" collect --agents-dir "$AGENTS_DIR" --repo "$SCRIPT_DIR"

# 2. Commit what changed here.
committed=0
if [ -n "$(git status --porcelain)" ]; then
  python3 "$helper" check --repo "$SCRIPT_DIR"
  if [ "${SKILLZ_SYNC_SKIP_SCAN:-0}" != "1" ]; then
    python3 "$helper" scan --repo "$SCRIPT_DIR"
  fi
  if [ -z "$message" ]; then
    areas=$(git status --porcelain | sed -E 's/^.{3}//; s/^"//; s/.* -> //' | awk -F/ '{ print $1 }' \
      | LC_ALL=C sort -u | paste -sd, - | sed 's/,/, /g')
    message="chore(skills): sync $areas"
  fi
  echo "Changes to commit on $branch:"
  git status --short
  git add -A
  git commit --quiet -m "$message"
  committed=1
  echo "Committed: $(git log -1 --format='%h %s')"
else
  echo "Nothing to commit in $SCRIPT_DIR."
fi

# 3. Bring in changes from other systems.
has_origin=0
if git remote get-url origin >/dev/null 2>&1; then
  has_origin=1
  git fetch --quiet origin
  if git rev-parse --verify --quiet "refs/remotes/origin/$branch" >/dev/null; then
    if ! git rebase --quiet "origin/$branch"; then
      git rebase --abort >/dev/null 2>&1 || true
      echo "sync: origin/$branch changed the same lines. The rebase was undone and nothing was pushed." >&2
      echo "      Your commit is still on $branch. Run 'git pull --rebase' here, settle it, then sync again." >&2
      exit 1
    fi
  fi
else
  echo "No origin remote: skipping pull and push."
fi

# 4. Reinstall so every tool, and the Hermes mirror, sees the result.
if [ "$install" -eq 1 ]; then
  # Installed edits are in the repo now, so install.sh may replace the installed copies.
  SKILLZ_INSTALLED_EDITS=collected bash "$SCRIPT_DIR/install.sh"
  # install.sh regenerates the skill listing in this checkout's AGENTS.md; keep it in the same push.
  if [ -n "$(git status --porcelain -- AGENTS.md)" ]; then
    git add AGENTS.md
    if [ "$committed" -eq 1 ]; then
      git commit --quiet --amend --no-edit
    else
      git commit --quiet -m "docs: regenerate skill listing"
      committed=1
    fi
    echo "Committed: regenerated skill listing ($(git log -1 --format='%h'))"
  fi
else
  echo "Skipped install.sh (--no-install)."
fi

# 5. Push.
pushed=0
if [ "$has_origin" -eq 1 ] && [ "$push" -eq 1 ]; then
  if git rev-parse --verify --quiet "refs/remotes/origin/$branch" >/dev/null \
    && [ "$(git rev-list --count "origin/$branch..HEAD")" -eq 0 ]; then
    echo "origin/$branch is already up to date."
  else
    git push --quiet origin "HEAD:refs/heads/$branch"
    pushed=1
    echo "Pushed: $branch -> origin ($(git log -1 --format='%h'))"
  fi
  default_branch=$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null | sed 's#^origin/##' || true)
  if [ -n "$default_branch" ] && [ "$branch" != "$default_branch" ]; then
    echo "Note: other systems follow $default_branch; this pushed $branch."
  fi
elif [ "$has_origin" -eq 1 ]; then
  echo "Not pushed (--no-push)."
fi

if [ "$pushed" -eq 1 ]; then
  echo "Sync complete: pushed to origin/$branch. Other systems get it on their next sync or install."
elif [ "$committed" -eq 1 ]; then
  echo "Sync complete: committed locally, not pushed."
else
  echo "Sync complete: nothing new to share."
fi
