-- The site check's state (worker/health.js; Chris, 2026-12-20). Apply with:
--   wrangler d1 migrations apply gya-feedback --remote   (Chris; not run by any lane)
-- before the code that uses it goes live. Nothing here holds a visitor's data.
CREATE TABLE IF NOT EXISTS health_state (
    part          TEXT PRIMARY KEY,   -- search | scans
    status        TEXT NOT NULL,      -- up | down (down after 2 failed rounds in a row)
    fail_streak   INTEGER NOT NULL,   -- failed rounds in a row, 0 after a good one
    failing_since TEXT,               -- ISO 8601 UTC: the first failed round of the current run of failures
    last_detail   TEXT,               -- the last failure, in plain words
    told          TEXT NOT NULL,      -- what Slack was last told: up | down
    told_at       TEXT,               -- when Slack was last told about this part (down notice or reminder)
    told_since    TEXT                -- the "since" Slack was given in the down notice
);
CREATE TABLE IF NOT EXISTS health_rounds (
    at     TEXT NOT NULL,             -- ISO 8601 UTC, the round's scheduled time
    part   TEXT NOT NULL,             -- search | scans
    ok     INTEGER NOT NULL,          -- 1 passed, 0 failed
    detail TEXT                       -- the failure in plain words, or null
);
CREATE INDEX IF NOT EXISTS health_rounds_at ON health_rounds (at);
CREATE TABLE IF NOT EXISTS health_meta (
    k TEXT PRIMARY KEY,               -- daily_sent
    v TEXT NOT NULL                   -- the Central date of the last daily line sent
);
