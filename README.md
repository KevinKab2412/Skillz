# Skillz

The source for my Pi, Claude Code, Codex, and Cursor skills. Global entry points stay small;
workflow-specific capabilities live in reusable reference modules.

## Install / sync globally

```bash
bash install.sh
```

The installer:

- copies top-level skill directories into `~/.agents/skills/`, replacing previous copies;
- links them into existing Claude Code, Codex, and Cursor global skill directories;
- regenerates global guidance and the repository's global skill listing;
- refreshes generated listings in `~/AGENTS.md` and `~/.codex/AGENTS.md` without replacing their rules;
- removes explicitly retired global skills using [`retired-skills.txt`](retired-skills.txt), including
  nested synced imports and matching Codex system skills, with backups in `~/.agents/skill-backups/`;
- removes synced duplicates when a canonical global skill exists;
- installs instruction modules into `~/.pi/agent/instructions/`;
- records a hash of every installed file in `~/.agents/skills/.skillz-files`, and stops before
  overwriting an installed copy that was edited in place (see the next section);
- links `sync.sh` as `skillz-sync` in `~/.local/bin` when that directory exists;
- points every Hermes Agent profile at `~/.agents/skills/` when Hermes is set up on the machine.

Pi reads the shared global directory natively. `AGENTS_HOME` and `PI_HOME`
override installation paths. The experimental agent-memory integration has been removed;
installation does not install a memory service or require model-generated evaluation evidence.
Reload or restart agents after syncing.

## Share a skill change across systems

```bash
bash sync.sh -m "cook: tighten the review gate"   # or: skillz-sync -m "..."
```

Edit a skill here in the checkout, or in place under `~/.agents/skills/`, then run the sync. It:

1. copies files edited under `~/.agents/skills/` back to where they came from in this checkout;
   a file inside an injected shared module goes back to `shared/<module>/`;
2. commits everything that changed here, after checking each top-level `SKILL.md` still has a
   `name` and `description` and scanning the added lines for credential-shaped text;
3. pulls the branch from `origin` with a rebase, so changes pushed from other systems come in;
4. runs `install.sh`, which reinstalls for every tool and refreshes the Hermes mirror;
5. pushes to `origin`.

On another system, `bash sync.sh` (or `git pull` followed by `bash install.sh`) brings the change in.

- `--dry-run` shows what would be collected and committed and changes nothing.
- `--no-push` stops before the push; `--no-install` skips the reinstall.
- A file changed both in its installed copy and in the checkout is a conflict: the sync names it,
  copies nothing and pushes nothing. Make the two agree by hand, then run it again.
- A file deleted from an installed copy stays in the repo; delete it here to remove it.
- New top-level skills are created here in the checkout. Only skills this repo installed are
  collected, so skills other tools place in `~/.agents/skills/` are never committed.
- The remote is public. The credential scan is a backstop for obvious token shapes; keeping
  credentials, employer names and private data out of skills remains the author's job.
  `SKILLZ_SYNC_SKIP_SCAN=1` skips the scan after a false alarm.
- `bash install.sh` refuses to run while installed copies hold edits the repo lacks. Run the sync to
  keep them, or `SKILLZ_INSTALLED_EDITS=discard bash install.sh` to overwrite them.

### Hermes Agent

Hermes reads the installed skills in place: `scripts/hermes-mirror.py` adds `~/.agents/skills` to
`skills.external_dirs` in every Hermes profile, through the `hermes config` command, and keeps
whatever else is set. Nested modules such as `cook/references/grill` stay internal there too.
Skill names listed in [`hermes-hidden-skills.txt`](hermes-hidden-skills.txt) are added to each
profile's `skills.disabled`, so Hermes does not offer them; removing a name shows the skill again.
A Hermes skill of the same name in `~/.hermes/skills/` takes precedence over the installed one, and
the installer warns when it finds such a copy.

## Restore Pi on a new system

The version-pinned Pi setup, local model configuration, prompts, and restore instructions
live in [`pi/`](pi/README.md). After installing the pinned Pi runtime, run
`bash pi/setup.sh` to restore it, including short-name skill completion such as
`hey /cook` anywhere in a prompt. Credentials and session history are excluded.

## Global skills

Seven skills ship globally from this repository:

- **code-review** — requirements/standards review, focused bug/security review, and teaching mode.
  Reviews deliver the full report in chat: orientation, an all-file reading route, quoted findings,
  evidence-led paste comments, and verification limits. The constructive-review contract combines
  evidence, rationale, scoped requests, and observable completion conditions; it calibrates impact
  separately from confidence, reconciles existing feedback, and preserves useful questions and
  decisions without a findings quota. Draft-only authorization saves pending, unsubmitted reviews.
  Reviewers reproduce correctness claims when safe and possible and label code-only traces.
  Optional synthetic comment evaluations live in `code-review/evals/`; structural tests do not
  substitute for checking generated outputs.
- **explain** — plain-English teaching and compact visual-only explanations.
- **cook** — autonomous end-to-end work by default (`--guided` for the gated pipeline), or focused
  requirements, research, experts, and PR/stack modes.
- **prompt-editor** — turns a rough or dictated prompt into one a fresh agent can act on, filling
  in the missing context from past agent sessions, Meetily meetings, and Slack. Edits only.
- **utils** — standups, local Meetily meetings, meeting follow-up drafts, and coding retros.
- **visualise** — animated, beat-by-beat standalone HTML explanations.
- **wayfinder** — multi-session decision maps for large, uncertain work.

The separately installed, Laravel-authored **deploying-to-cloud** skill is retained, making eight
in the current global setup. Unknown third-party skills are preserved unless explicitly retired.
Vendor/client updates may restore bundled skills; rerun the installer to reapply retirement policy.

## Utils — everyday workflows

Use `/utils write today's standup`, `/utils summarise my last meeting`,
`/utils draft tickets from yesterday's meeting`, or `/utils retro on this week's PRs`.
Natural-language requests work too; bare `/utils` offers a short menu. Meeting-backed standups
combine the meeting and standup modules automatically. Linear and Jira remain read-only;
meeting tickets are paste-ready drafts unless planning issues in `KevinKab2412/planning` are requested.

The former standalone Meetily, Standup, and Retro skills now live under `utils/references/`.
Installation removes their old global entry points, preserving standup history and Meetily data.
Skill Creator remains project-local.

## Prompt editor — rough prompt in, clear prompt out

Use `/prompt-editor <rough prompt>`, or paste a messy prompt and ask for it to be tightened. The
skill resolves what the prompt points at ("the checkout error", "that experiment") before it
rewrites anything, then hands back the prompt with its task, context, goal, steps, constraints, and
what done looks like, plus a short list of what it filled in, assumed, and could not find. It never
runs the prompt. Say `quick` to skip the lookup.

[`prompt-editor/scripts/sessions.py`](prompt-editor/scripts/sessions.py) is the lookup for agent
sessions: one read-only search across the Claude Code, Codex, Pi, and Cursor transcripts on this
machine, limited to what the user and the agent said, with Codex copies of sessions that still
exist elsewhere left out. Meetings go through the utils Meetily module;
Slack goes through whatever Slack search tools the session has, read-only.

In Hermes Agent none of those sources exist, so the skill follows
[`prompt-editor/references/hermes-sources.md`](prompt-editor/references/hermes-sources.md) there:
the conversation, Hermes's own session history, memory, and whatever the prompt names.

```bash
python3 prompt-editor/scripts/sessions.py search checkout "check out" cart_total
python3 prompt-editor/scripts/sessions.py show <session id> --grep cart_total
python3 prompt-editor/scripts/sessions.py recent --cwd Skillz
```

## Cook modes — the same instructions across harnesses

```text
/cook Fix the checkout bug
/cook --guided Fix the checkout bug
Use cook with --guided: Fix the checkout bug
```

Auto is the default. It is an instruction-level mode, not a client extension or a permission
switch. It skips grilling and routine approval menus, inspects the task, records a small execution
brief, chooses reasonable reversible defaults, and implements/tests/reviews/polishes within the
existing scope. A leading standalone `--guided` selects the human-gated pipeline instead; quoted
flags, issue text, and anything after `--` do not. `--auto` is accepted and changes nothing. Unknown
leading options, contradictory flags, or a missing task get one focused clarification.

The mode uses available tools and skills without assuming a particular host. Missing workers permit
a disclosed sequential fallback; missing optional taste/research integrations do not force a pause.
Existing human gates, contracts, host approvals, and required credentials still block unsafe work.
No commit, push, PR, merge, deployment, destructive action, or tracker mutation is authorized by
auto mode alone. The task can explicitly authorize an operation, while mandatory confirmations remain.

See [`cook/references/auto.md`](cook/references/auto.md) for the route and stop conditions. The module
adapts the existing implementation/review guidance rather than sending auto runs into guided menus
or requiring a newly invented GitHub plan.

## Internal modules — read directly, don't start the parent pipeline

- `cook/references/worktree/` — isolation setup at the start of cook, also reused by code-review.
- `cook/references/grill/` — requirements interviewing, also read directly by wayfinder and research.
- `cook/references/research/` — primary-source investigation with citations; reads experts first
  when relevant. Research-only requests stop at findings. Code-review reads it for factual gaps.
- `cook/references/experts/` — guidance for the unchanged experts MCP gateway; reused by code-review,
  explanation, research, or any other caller. Standards require citations and honest confidence.
- `cook/references/to-pr/` — draft PR preparation, visual proof, safe splitting, and logical stacking.
  Opening a PR requires an explicit shipping request; polishing a cook change does not open one.
- `explain/references/show-me.md` — compact visual-only mode, with no forced
  quiz or teaching ceremony. Other skills can read it directly.
- `code-review/references/experts-lane.md` — automatic domain-standards pass alongside Standards
  and Spec; missing tools and low confidence are disclosed. Explicit focused scope is preserved.
- `code-review/references/review-backends/` — optional Bugbot and Security Review adapters.

Cook still owns spec, plan review, implementation, architecture, prototype, sketch, taste, polish,
and stack-specific best-practices modules. Approval gates remain intact. Shared formatting policy
lives in `shared/` and is injected through top-level `references/.shared` manifests. Internal modules
use their parent's injected references; they are not separately advertised or installed.

## Visualise rename compatibility

The global skill is now `visualise` (`/visualise`). The installer migrates the private concept-card
library from `~/.agents/to-visual/` to `~/.agents/visualise/` only when the destination does not exist;
if both exist, it preserves both for a manual merge. Private cards never enter this repository.
Saved scenes using the old `to-visual scene` header still work. The recorder's `TOVISUAL_*`
environment variables, JavaScript APIs, and CSS classes stay unchanged for compatibility.

## Project-local skill creator

The full **skill-creator** skill, scripts, references, and evaluation tools live at
[`.agents/skills/skill-creator/`](.agents/skills/skill-creator/). It is available when working in this
repository, not globally. Project-local Claude Code and Cursor compatibility links point to the same
copy. `install.sh` deliberately does not export `.agents/skills/` to the global skill directory.

## Standalone private repositories

These skills have moved out of Skillz and are intentionally absent from global discovery:

- [Data visualization selection](https://github.com/KevinKab2412/data-viz-selection)
- [Flexible oneworld award search](https://github.com/KevinKab2412/find-flexible-oneworld-awards)

Read their `SKILL.md` files on demand. Retirement policy prevents accidental global reinstallation;
it does not delete their standalone repositories or Skillz's project-local creator.

## Checks

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
bash tests/test-install-prune.sh
bash tests/test-sync.sh
```

`tests/test-sync.sh` runs the sync against a throwaway home, a throwaway bare remote and a stand-in
`hermes` command; it never touches the real remote or a real Hermes profile.

Auto-mode interpretation cases live in `cook/evals/auto-mode.json`. The checked report records an
observed instruction-interpretation evaluation, not task execution or cross-harness runtime coverage.
To refresh it with any model command that accepts a prompt on stdin and returns the documented JSON:

```bash
python3 scripts/evaluate_cook_auto.py --report cook/evals/auto-mode-report.json -- <model-command> <flags>
```

The evaluator sends only synthetic cases and the shared instructions. Use a no-tools evaluation
configuration; never put credentials in the command arguments or checked report.

## Instruction modules

`instructions/` contains non-standalone guidance installed to `~/.pi/agent/instructions/`:
`fortify-development`, `inertia-svelte-development`, `laravel-best-practices`, `laravel-docs-lookup`,
`pest-testing`, `tailwindcss-development`, and `wayfinder-development`.
