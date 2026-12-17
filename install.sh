#!/usr/bin/env bash
# Installs all skills to ~/.agents/skills/ (the source-of-truth),
# regenerates ~/.agents/AGENTS.md and ~/.claude/CLAUDE.md (symlink) so Claude
# Code and Pi always reflect the current skill set,
# installs orchestrator-only instruction modules to ~/.pi/agent/instructions/,
# installs Pi extensions to ~/.pi/agent/extensions/, and symlinks skills into
# ~/.claude/skills/ and ~/.codex/skills/ so those CLIs pick them up. Tool dirs
# that don't exist on this machine are skipped silently. Where Hermes Agent is
# set up, its profiles are pointed at the same installed skills.
#
# This script only installs. To share a skill change with other systems, run
# sync.sh: it collects edits made in installed copies, commits, pushes, and then
# runs this script.
#
# Override the source-of-truth location with AGENTS_HOME if needed.
set -euo pipefail

AGENTS_HOME_DIR="${AGENTS_HOME:-$HOME/.agents}"
AGENTS_DIR="$AGENTS_HOME_DIR/skills"
PI_INSTRUCTIONS_DIR="${PI_HOME:-$HOME/.pi/agent}/instructions"
PI_EXTENSIONS_DIR="${PI_HOME:-$HOME/.pi/agent}/extensions"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# Repo-root home of shared, cross-skill reference modules (pedagogy, etc.). A skill
# opts into a module by listing its name in the skill's own references/.shared file;
# install then copies shared/<module>/ into that skill's references/<module>/, so the
# canonical copy lives in one place here but every installed skill stays self-contained.
SHARED_DIR="$SCRIPT_DIR/shared"
mkdir -p "$AGENTS_DIR" "$PI_INSTRUCTIONS_DIR" "$PI_EXTENSIONS_DIR"

# Preserve private concept cards when renaming the visual skill. Never overwrite an existing overlay.
if [ -d "$AGENTS_HOME_DIR/to-visual" ]; then
  if [ ! -e "$AGENTS_HOME_DIR/visualise" ]; then
    mv -n "$AGENTS_HOME_DIR/to-visual" "$AGENTS_HOME_DIR/visualise"
    echo "Migrated private visual library: $AGENTS_HOME_DIR/visualise"
  else
    echo "WARN: both visual overlay directories exist; retained both for a manual merge." >&2
  fi
fi

# Pull the `description:` out of a SKILL.md frontmatter block. Handles plain
# scalars, quoted scalars, and folded/literal blocks (`description: >`), which
# a naive one-line grab renders as a bare ">".
skill_description() {
  awk '
    NR == 1 && $0 !~ /^---[[:space:]]*$/ { in_fm = 1 }
    NR == 1 && $0 ~ /^---[[:space:]]*$/  { in_fm = 1; next }
    in_fm && !collecting && $0 ~ /^---[[:space:]]*$/ { exit }
    !in_fm { next }
    !collecting && $0 ~ /^description:/ {
      v = $0
      sub(/^description:[[:space:]]*/, "", v)
      # Folded (>) or literal (|) block scalar: body is on the following lines.
      if (v ~ /^[>|][0-9]*[+-]?[[:space:]]*$/) { collecting = 1; next }
      gsub(/^["\047]|["\047]$/, "", v)
      buf = v
      exit
    }
    collecting {
      # Any unindented line ends the block scalar.
      if ($0 ~ /^[^[:space:]]/) exit
      l = $0
      sub(/^[[:space:]]+/, "", l)
      sub(/[[:space:]]+$/, "", l)
      if (l == "") next
      buf = (buf == "" ? l : buf " " l)
    }
    END { print buf }
  ' "$1"
}

# Trim a description down to a listing-sized blurb: prefer the first sentence,
# and if that is still long, cut on a word boundary rather than mid-word.
summarize_description() {
  local text="$1" limit="${2:-150}" first cut
  first="${text%%. *}"
  [ "$first" != "$text" ] && first="$first."
  [ "${#first}" -le "$limit" ] && { printf '%s' "$first"; return; }
  cut="${first:0:$limit}"
  cut="${cut% *}"
  printf '%s…' "${cut%%[,;:] }"
}

# Emit the `- **`/name`** — description` bullets for every installed skill.
# Both the global AGENTS.md and the repo's own listing render from this, so the
# two cannot drift apart.
emit_skill_bullets() {
  local skill_dir sname desc
  for skill_dir in "$AGENTS_DIR"/*/; do
    [ -f "$skill_dir/SKILL.md" ] || continue
    sname=$(awk '/^name:/ { sub(/^name:[[:space:]]*/, ""); print; exit }' "$skill_dir/SKILL.md")
    [ -n "$sname" ] || sname=$(basename "$skill_dir")
    desc=$(skill_description "$skill_dir/SKILL.md")
    printf -- '- **`/%s`** — %s\n' "$sname" "$(summarize_description "$desc")"
  done
}

# Tool dirs to symlink into, if present. Add more as new CLIs adopt skills.
TOOL_DIRS=(
  "$HOME/.claude/skills"
  "$HOME/.codex/skills"
  "$HOME/.cursor/skills"
)

# Manifest of the skills THIS installer manages, so a later run can prune ones
# that have since left the repo (e.g. folded into another skill) without ever
# touching skills other tools install into the same shared ~/.agents/skills.
MANIFEST="$AGENTS_DIR/.skillz-manifest"

# Installing replaces every installed copy, so an edit made in place under
# $AGENTS_DIR that the repo does not have yet would be lost. Stop and point at
# sync.sh, which collects such edits first (and then sets this variable to
# "collected"). Set it to "discard" to overwrite them on purpose.
SYNC_HELPER="$SCRIPT_DIR/scripts/skill-sync.py"
if [ -z "${SKILLZ_INSTALLED_EDITS:-}" ] && [ -f "$SYNC_HELPER" ]; then
  if ! python3 "$SYNC_HELPER" pending --agents-dir "$AGENTS_DIR" --repo "$SCRIPT_DIR"; then
    echo "install: the files above were edited in $AGENTS_DIR and the repo does not have those edits." >&2
    echo "         Run $SCRIPT_DIR/sync.sh to keep them, or rerun with SKILLZ_INSTALLED_EDITS=discard to overwrite them." >&2
    exit 1
  fi
fi

installed=0
linked=0
pruned=0
current_skills=""
for skill_dir in "$SCRIPT_DIR"/*/; do
  name=$(basename "$skill_dir")
  [[ -f "$skill_dir/SKILL.md" ]] || continue
  current_skills="${current_skills}${name}"$'\n'

  # Replace any prior copy so removed files don't linger.
  if [ -e "$AGENTS_DIR/$name" ]; then
    find "$AGENTS_DIR/$name" -depth -delete
  fi
  cp -r "$skill_dir" "$AGENTS_DIR/$name"
  echo "Installed: $name"
  installed=$((installed + 1))

  # Inject any shared reference modules this skill opted into. The manifest was
  # just copied in as part of the skill dir; each named module is copied from
  # shared/<module>/ into the installed skill's references/<module>/.
  shared_manifest="$AGENTS_DIR/$name/references/.shared"
  if [ -f "$shared_manifest" ]; then
    while IFS= read -r module || [ -n "$module" ]; do
      module="${module%%#*}"                       # strip trailing comments
      module="$(printf '%s' "$module" | xargs)"    # trim surrounding whitespace
      [ -z "$module" ] && continue
      if [ -d "$SHARED_DIR/$module" ]; then
        dest="$AGENTS_DIR/$name/references/$module"
        rm -rf "$dest"
        cp -r "$SHARED_DIR/$module" "$dest"
        echo "          shared: $module -> $name/references/$module"
      else
        echo "          WARN: shared module '$module' requested by $name not found in $SHARED_DIR"
      fi
    done < "$shared_manifest"
  fi

  # Create a symlink in each tool dir that exists on this machine.
  for tool_dir in "${TOOL_DIRS[@]}"; do
    [ -d "$tool_dir" ] || continue
    # Skip tool dirs that are really the source-of-truth dir itself (e.g.
    # ~/.claude/skills symlinked to ~/.agents/skills). Symlinking into it
    # would delete the real copy just made and leave a self-referential link.
    if [ "$(cd "$tool_dir" && pwd -P)" = "$(cd "$AGENTS_DIR" && pwd -P)" ]; then
      continue
    fi
    link="$tool_dir/$name"
    # `ln -sfn` overwrites an existing symlink in place. If a real
    # directory is sitting there from an older install, take it down
    # first so the link can be created cleanly.
    if [ -d "$link" ] && [ ! -L "$link" ]; then
      find "$link" -depth -delete
    fi
    ln -sfn "$AGENTS_DIR/$name" "$link"
    echo "          linked: $link -> $AGENTS_DIR/$name"
    linked=$((linked + 1))
  done
done

# Prune skills we installed on a previous run that no longer ship in the repo.
# Only names recorded in our own manifest are eligible, so skills other tools
# (Codex, etc.) place in the shared ~/.agents/skills are never removed.
if [ -f "$MANIFEST" ]; then
  while IFS= read -r prev || [ -n "$prev" ]; do
    [ -z "$prev" ] && continue
    # Still shipped by the repo this run? Then keep it.
    printf '%s' "$current_skills" | grep -qxF "$prev" && continue
    if [ -e "$AGENTS_DIR/$prev" ]; then
      find "$AGENTS_DIR/$prev" -depth -delete
      echo "Pruned: $prev (no longer in repo)"
      pruned=$((pruned + 1))
    fi
    # Take down the symlinks we created for it in each tool dir.
    for tool_dir in "${TOOL_DIRS[@]}"; do
      [ -d "$tool_dir" ] || continue
      if [ "$(cd "$tool_dir" && pwd -P)" = "$(cd "$AGENTS_DIR" && pwd -P)" ]; then
        continue
      fi
      [ -L "$tool_dir/$prev" ] && rm -f "$tool_dir/$prev"
    done
  done < "$MANIFEST"
fi

# Explicit retirements also cover externally installed and synced skills. Keep backups outside
# discovery; retained skills own their nested reference modules (e.g. cook's worktree module).
if [ -f "$SCRIPT_DIR/retired-skills.txt" ]; then
  python3 "$SCRIPT_DIR/scripts/prune-retired-skills.py" \
    --policy "$SCRIPT_DIR/retired-skills.txt" --home "$HOME" \
    --agents-dir "$AGENTS_DIR" --pi-home "${PI_HOME:-$HOME/.pi/agent}"
fi

# Record the skills we manage this run for the next run's prune pass.
printf '%s' "$current_skills" | LC_ALL=C sort > "$MANIFEST"

# Record what was installed, file by file, so sync.sh can later tell an edit made
# in an installed copy from a change that arrived through the repo.
if [ -f "$SYNC_HELPER" ]; then
  python3 "$SYNC_HELPER" record --agents-dir "$AGENTS_DIR" --repo "$SCRIPT_DIR"
fi

instruction_count=0
if [ -d "$SCRIPT_DIR/instructions" ]; then
  for instruction_file in "$SCRIPT_DIR"/instructions/*.md; do
    [ -f "$instruction_file" ] || continue
    cp "$instruction_file" "$PI_INSTRUCTIONS_DIR/$(basename "$instruction_file")"
    echo "Instruction: $(basename "$instruction_file") -> $PI_INSTRUCTIONS_DIR"
    instruction_count=$((instruction_count + 1))
  done
fi

extension_count=0
if [ -d "$SCRIPT_DIR/pi-extensions" ]; then
  for extension_file in "$SCRIPT_DIR"/pi-extensions/*.ts; do
    [ -f "$extension_file" ] || continue
    cp "$extension_file" "$PI_EXTENSIONS_DIR/$(basename "$extension_file")"
    echo "Pi extension: $(basename "$extension_file") -> $PI_EXTENSIONS_DIR"
    extension_count=$((extension_count + 1))
  done
fi

# Regenerate ~/.agents/AGENTS.md with current skill listing
AGENTS_MD="$AGENTS_HOME_DIR/AGENTS.md"
# The checkout that the standing rules and the `skillz-sync` command point at. Run
# from a linked git worktree, that is the main working tree (once it has sync.sh),
# so neither names a directory that disappears with the branch.
SKILLZ_HOME="$SCRIPT_DIR"
if common_dir=$(git -C "$SCRIPT_DIR" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) \
  && [ "$(basename "$common_dir")" = ".git" ] && [ -f "$(dirname "$common_dir")/sync.sh" ]; then
  SKILLZ_HOME="$(dirname "$common_dir")"
fi
# Written as ~/… when it sits under the home directory.
case "$SKILLZ_HOME" in
  "$HOME"/*) SKILLZ_CHECKOUT="~${SKILLZ_HOME#"$HOME"}" ;;
  *) SKILLZ_CHECKOUT="$SKILLZ_HOME" ;;
esac
{
  cat << 'HEADER'
# Global Agent Instructions

## Standing Rules

- **Always do repository work in a dedicated git worktree.** Follow the internal module at
  `~/.agents/skills/cook/references/worktree/SKILL.md`; `cook` runs it at the start, and
  `code-review` reuses it for isolated branch reviews.
- **Planning always lives in [`KevinKab2412/planning`](https://github.com/KevinKab2412/planning)** (private).
  Every spec epic, task sub-issue and wayfinder map goes there — never in a code repo, and never in
  the tracker the work came from. Pass `-R KevinKab2412/planning` on every `gh issue` / `gh label` /
  `gh api repos/...` call; `gh` otherwise targets the repo you're standing in.
- **Planning files live in that repo's clone at `~/Documents/planning`**: Kevin's standards under
  `_global/standards/` and `<owner>-<repo>/standards/`, and one cycle folder per effort under
  `<owner>-<repo>/cycles/YYYY-MM-DD-<slug>/` with a `summary.md` handoff log. Read a cycle's
  `summary.md` before resuming its work. The shared `planning-repo` module has the rules and the
  standards resolver.
- **Never write to a shared team tracker** (Linear, Jira) — read tickets, but don't comment, edit or
  change status. What appears there is the user's to write.
- **Prototypes are throwaway**: never branch and never commit one. The artifact goes to a gitignored
  directory in the repo; only the verdict, its numbers, and the settings it depends on carry forward.
- **Interactive visual explainers must be standalone HTML** that opens directly in a browser;
  a `.tsx` or `.canvas.tsx` file alone is not a deliverable.
- **Retired skills are listed in the Skillz repo's `retired-skills.txt`.** Do not reinstall them
  without explicit user approval; use the retained parent skill for merged functionality.
HEADER
  cat << SYNC_RULE
- **After changing a skill, run the sync.** Edit a skill in the Skillz checkout (\`$SKILLZ_CHECKOUT\`)
  or in place under \`~/.agents/skills/\`; an in-place edit needs no worktree. Then run
  \`bash $SKILLZ_CHECKOUT/sync.sh -m "<what changed>"\`: it copies installed edits back into the
  checkout, commits, pulls, pushes to the remote, reinstalls for every tool, and refreshes the Hermes
  mirror. \`--dry-run\` previews it. The remote is public, so keep credentials, employer names and
  private data out of skills. \`install.sh\` alone never pushes.
SYNC_RULE
  cat << 'HEADER'

## Writing Style

- **Never use the "corrective reframe" tic.** Do not write the "not X — it's Y" (or "isn't X, it's Y")
  construction that demotes a modest framing and then overwrites it with a grander one for rhetorical
  punch. Banned shapes include: "That's not a tuning detail — it's the two things the system sells",
  "This isn't a rename, it's the whole public API", "Call it X if you want, but it's really Y", and
  "X? No. Y." The em-dash pivot, the comma pivot, and the question-then-answer pivot are all the same
  move and all banned.
  - **Instead, just state the claim directly.** Say what the thing *is* and why it matters, without
    first knocking down a smaller reading. "These are the two things the system sells" beats "That's
    not a tuning detail — it's the two things the system sells." Drop the setup; keep the substance.
  - **Allowed:** a plain factual correction where a contrast is literally the point ("This isn't the
    prod config, it's the staging one"). What's banned is the contrast used as *emphasis* — inventing
    a weak frame just to dramatically overrule it.

## Available Skills

Skills load automatically from `~/.agents/skills/`. Use `/skill-name` or describe what you need.

HEADER
  emit_skill_bullets
  echo ""
  echo "> Source of truth: \`~/.agents/skills/\` — managed via [KevinKab2412/Skillz](https://github.com/KevinKab2412/Skillz). Run \`install.sh\` to sync."
} > "$AGENTS_MD"
echo "Generated: $AGENTS_MD"

# Regenerate the repo's own skill listing from the same bullets, so the
# checked-in docs can't drift from what is actually installed.
REPO_AGENTS_MD="$SCRIPT_DIR/AGENTS.md"
BEGIN_MARKER="<!-- skillz:available-skills -->"
END_MARKER="<!-- /skillz:available-skills -->"
if [ -f "$REPO_AGENTS_MD" ] \
  && grep -qF "$BEGIN_MARKER" "$REPO_AGENTS_MD" \
  && grep -qF "$END_MARKER" "$REPO_AGENTS_MD"; then
  repo_tmp=$(mktemp)
  {
    awk -v m="$BEGIN_MARKER" 'index($0, m) { exit } { print }' "$REPO_AGENTS_MD"
    echo "$BEGIN_MARKER"
    echo "## Available Skills"
    echo ""
    echo "Skills load automatically from \`~/.agents/skills/\` (shared across Pi, Claude Code, Codex, and Cursor). Invoke with \`/skill-name\` or just describe what you need:"
    echo ""
    emit_skill_bullets
    echo ""
    echo "> Skill source of truth: \`~/.agents/skills/\` — managed via the Skillz repo. Run its \`install.sh\` to sync."
    echo "$END_MARKER"
    awk -v m="$END_MARKER" 'found { print } index($0, m) { found = 1 }' "$REPO_AGENTS_MD"
  } > "$repo_tmp"
  mv -f "$repo_tmp" "$REPO_AGENTS_MD"
  echo "Regenerated: $REPO_AGENTS_MD (skill listing)"
else
  echo "Skipped: $REPO_AGENTS_MD (missing skillz:available-skills markers)"
fi

# Refresh an existing home-level generated listing without overwriting its standing rules.
for HOME_AGENTS_MD in "$HOME/AGENTS.md" "$HOME/.codex/AGENTS.md"; do
if [ -f "$HOME_AGENTS_MD" ] && [ ! -L "$HOME_AGENTS_MD" ] \
  && grep -q '^## Available Skills$' "$HOME_AGENTS_MD" \
  && grep -qi 'managed via .*Skillz' "$HOME_AGENTS_MD"; then
  home_tmp=$(mktemp)
  {
    awk '/^## Available Skills$/ { exit } { print }' "$HOME_AGENTS_MD" \
      | python3 -c 'import sys; print(sys.stdin.read().replace("Use `/worktree` when creating one", "Use the internal module at `~/.agents/skills/cook/references/worktree/SKILL.md` when creating one").replace("skills/pair/references/worktree", "skills/cook/references/worktree"), end="")'
    echo '## Available Skills'
    echo ''
    echo 'Skills load from `~/.agents/skills/`; nested modules are reached through their parent skill.'
    echo ''
    emit_skill_bullets
    echo ''
    echo '> Managed via Skillz; run `install.sh` to sync. Retirements: `retired-skills.txt`.'
  } > "$home_tmp"
  mv -f "$home_tmp" "$HOME_AGENTS_MD"
  echo "Regenerated: $HOME_AGENTS_MD (skill listing only)"
fi
done

# Symlink ~/.claude/CLAUDE.md -> ~/.agents/AGENTS.md for Claude Code global context
CLAUDE_MD="$HOME/.claude/CLAUDE.md"
ln -sf "$AGENTS_MD" "$CLAUDE_MD"
echo "Symlinked: $CLAUDE_MD -> $AGENTS_MD"

# Put the sync on PATH as `skillz-sync` where the user keeps personal commands.
if [ -d "$HOME/.local/bin" ] && [ -f "$SKILLZ_HOME/sync.sh" ]; then
  ln -sfn "$SKILLZ_HOME/sync.sh" "$HOME/.local/bin/skillz-sync"
  echo "Symlinked: $HOME/.local/bin/skillz-sync -> $SKILLZ_HOME/sync.sh"
fi

# Point Hermes Agent, where it is set up, at the installed skills. A failure here
# leaves the install itself intact.
if [ -f "$SCRIPT_DIR/scripts/hermes-mirror.py" ]; then
  python3 "$SCRIPT_DIR/scripts/hermes-mirror.py" --agents-dir "$AGENTS_DIR" \
    --hidden "$SCRIPT_DIR/hermes-hidden-skills.txt" \
    || echo "WARN: the Hermes mirror step reported a problem; the skills above are installed." >&2
fi

echo ""
echo "Done. $installed skill(s) installed to $AGENTS_DIR."
if [ "$pruned" -gt 0 ]; then
  echo "      $pruned stale skill(s) pruned."
fi
echo "      $instruction_count instruction module(s) installed to $PI_INSTRUCTIONS_DIR."
echo "      $extension_count Pi extension(s) installed to $PI_EXTENSIONS_DIR."
if [ "$linked" -gt 0 ]; then
  echo "      $linked symlink(s) created across tool dirs."
else
  echo "      No tool dirs found (~/.claude/skills, ~/.codex/skills)."
fi
echo "Reload or restart your agents to pick up skill changes."
