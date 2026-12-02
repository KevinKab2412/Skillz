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

Everything goes under `~/Documents/Regroup/`, never a code repo or Desktop:

- `regroup.db` — authoritative SQLite history ([schema.sql](schema.sql)): each regroup's
  watermark, the PRs it offered, and which ones Kevin actually showed
- `YYYY-MM-DD/` — one folder per regroup Wednesday holding `candidates.json`, `regroup.md`,
  `start-demo.sh`, and `snapshots/<pr-number>-<slug>.png`

## History (do this first, and last)

The history works like Standup's. It means each thing gets shown once, and a skipped week
loses nothing:

- **Watermark:** gather covers everything merged since the last recorded regroup's `covers_to`.
  With no history, it falls back to the previous Wednesday.
- **Shown once:** a PR marked shown is left out from then on. A PR shown as work in progress
  comes back once after it merges, with a note saying so. It does not come back while still open.
- **Offered but not shown:** stays eligible every week until shown or closed, so nothing on a menu
  Kevin did not get to is lost.

## Step 1 — Gather candidates

Run from the code repo's main checkout (default Signal Lift: `~/Documents/Signal-lift-Dev/V1/signal-lift-dev`):

```bash
DIR=~/Documents/Regroup/<wednesday>; mkdir -p "$DIR/snapshots"
python3 <module-dir>/scripts/regroup.py gather [--repo owner/repo ...] > "$DIR/candidates.json"
```

It returns Kevin's PRs merged since the watermark, his open ones, and earlier unshown offers. Each
has the areas it touched, suggested compose services, a `backstage_only` flag, and its regroup
`history`. `already_shown` lists what was left out; mention the count, not the items. Pass
`--repo` once per repo he names. If Standup history at `~/Documents/Standup/standups.db` covers the
same week, use it to recall work that has no PR.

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

Mark carried-over items ("offered last week") and items with a `note` in their header line.
Demo steps are concrete clicks and URLs, three to six per item, with any data the demo depends on
(which tenant, which campaign). Write in the plain, flat register of the Standup house style: no
ticket ids, no selling. Deliver the menu in chat as a table (item, PR, services, snapshot path) and
link `regroup.md`; open the folder when done.

## Step 6 — Record (after delivering, and after the meeting)

Once Kevin accepts the menu, record it with the gather output it was built from, so the next
watermark is the moment gather ran:

```bash
python3 <module-dir>/scripts/regroup.py record --candidates "$DIR/candidates.json" \
  --body "$DIR/regroup.md" --offered <pr numbers on the menu>
```

Then ask which items he showed (on Wednesday, or in the next session if he comes back) and mark
only those. Never mark an item shown on his behalf:

```bash
python3 <module-dir>/scripts/regroup.py shown <pr numbers> [--date YYYY-MM-DD]
```

If he edits `regroup.md` before the meeting, re-record isn't needed; the PR list is what matters.
