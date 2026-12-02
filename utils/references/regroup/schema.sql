-- Regroup history. Lets the next regroup start where the last one stopped and skip
-- what was already shown, even when a week is missed.

PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS regroups (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  regroup_date TEXT   NOT NULL,          -- the Wednesday, YYYY-MM-DD
  created_at  TEXT    NOT NULL,          -- ISO8601 with offset
  covers_from TEXT,                      -- previous regroup's covers_to; NULL on the first
  covers_to   TEXT    NOT NULL,          -- cutoff, becomes the next one's covers_from
  body        TEXT    NOT NULL           -- regroup.md as delivered
);

-- Every PR put on the menu. shown=1 once Kevin confirms he demoed it; offered-but-not-shown
-- items stay eligible next week. status is the PR state when offered (merged/open/draft), so a
-- PR shown as work in progress can come back once, after it merges.
CREATE TABLE IF NOT EXISTS items (
  regroup_id INTEGER NOT NULL REFERENCES regroups(id) ON DELETE CASCADE,
  repo       TEXT    NOT NULL,
  number     INTEGER NOT NULL,
  title      TEXT    NOT NULL,
  status     TEXT    NOT NULL,
  shown      INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (regroup_id, repo, number)
);

CREATE INDEX IF NOT EXISTS idx_regroups_date ON regroups(regroup_date DESC);
CREATE INDEX IF NOT EXISTS idx_items_pr ON items(repo, number);
