---
name: regroup
description: >
  Prepare the Wednesday company regroup (show and tell): list what shipped since last Wednesday
  that is worth showing, take a screenshot of each, write a bash script that starts only the
  local-dev containers the demo needs, and give click-by-click steps to show each item. Use for
  "prep my regroup", "what can I show on Wednesday", "show and tell prep", or "demo script".
---

# Regroup — internal utils module

The regroup is a weekly show and tell. The output is a short, ranked menu of things Kevin *could*
show, each with a screenshot and a demo walkthrough, plus one script that brings up the demo stack.
He picks what to show; never decide for him.

Scripts live under [`scripts/`](scripts/), resolved relative to this module.

## Storage

Everything goes in `~/Documents/Regroup/YYYY-MM-DD/`, dated for the regroup's Wednesday:

- `regroup.md` — the candidate menu and demo steps
- `start-demo.sh` — the stack script for this week
- `snapshots/<pr-number>-<slug>.png` — one or more screenshots per candidate

Never write these into a code repo or Desktop. Last week's folder is the previous regroup; read
its `regroup.md` first so nothing already shown is offered again as new.

## Step 1 — Gather candidates

Run from the code repo's main checkout (default Signal Lift: `~/Documents/Signal-lift-Dev/V1/signal-lift-dev`):

```bash
python3 <module-dir>/scripts/candidates.py [--repo owner/repo] [--since YYYY-MM-DD]
```

It returns Kevin's PRs merged since the previous Wednesday plus open ones, each with the areas it
touched, suggested compose services, and a `backstage_only` flag. Repeat with `--repo` for every
repo he names. If Standup history at `~/Documents/Standup/standups.db` covers the same week, use it
to recall work that has no PR.

## Step 2 — Rank what is showable

Keep a candidate when a teammate can *see* the change: a new screen, a changed flow, an email
landing in Mailpit, a pipeline run in Dagster, a report or export. Merge PRs that make up one
feature into one item. `backstage_only` work (refactors, infra, tests) can still be one line
under "Also shipped" with no demo. Order by audience interest, then by demo risk: merged and
running beats open and half-done. Aim for 3–6 items.

## Step 3 — Write the stack script

Copy [`scripts/demo-up.sh`](scripts/demo-up.sh) to the week folder as `start-demo.sh`, replace its
`SERVICES=(dashboard)` line with the union of the kept items' services, and `chmod +x` it.

| Signal Lift area | Services |
|---|---|
| `api/` (dashboard, Reflex, Chainlit) | `dashboard` |
| `admin/` (Django) | `admin`, `mailpit` |
| `core/` (send path, shared logic) | `admin`, `worker`, `beat`, `mailpit`, `dashboard` |
| `orchestration/`, `transform/`, `ingest/` | `dagster`, `dagster-daemon` |

Compose starts dependencies (`redis`, `localstack`, `admin`) on its own. The script starts
`postgres-18` if needed, never migrates the shared database, and `--down` stops the stack. For
another repo, write the equivalent from its own compose file and README rather than this template.

## Step 4 — Take the snapshots

Ask before starting containers. Run `start-demo.sh`, then for each item open the page that shows
it with `agent-browser` and save a screenshot to `snapshots/`:

```bash
agent-browser open http://localhost:7778/dashboard/<page>
agent-browser screenshot ~/Documents/Regroup/<date>/snapshots/<pr>-<slug>.png
```

Log in with a saved `agent-browser` auth state when there is one; otherwise ask Kevin to log in
once in the opened browser. Use the screenshot to check the page really shows the change. If a page
errors or the data is empty, say so on that item instead of shipping a misleading snapshot. When
the stack cannot start, fall back to screenshots attached to the PR and mark them as such.
Stop the stack with `start-demo.sh --down` unless Kevin wants it left up for the meeting.

## Step 5 — Write `regroup.md`

```markdown
# Regroup — <Wednesday date>

Start the stack: `~/Documents/Regroup/<date>/start-demo.sh`  (about N min on a cold build)

## 1. <What the audience sees, in plain words>
PR #123 · merged · services: dashboard
![](snapshots/123-slug.png)
**Show it**
1. Open http://localhost:7778/dashboard/...
2. Click ...; point out ...
3. ...
**One-line pitch:** <what changed for the user>

## Also shipped
- <backstage item, one line>
```

Demo steps are concrete clicks and URLs, three to six per item, with any data the demo depends on
(which tenant, which campaign). Write in the plain, flat register of the Standup house style: no
ticket ids, no selling. Deliver the menu in chat as a table (item, PR, services, snapshot path) and
link `regroup.md`; open the folder when done.
