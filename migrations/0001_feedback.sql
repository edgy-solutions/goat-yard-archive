-- Site reports taken by the Worker's POST /api/feedback (worker/feedback.js).
-- Apply with: wrangler d1 migrations apply <database name> --remote   (Chris; not run by any lane)
-- No network address and no account id are stored.  An email only if the visitor gives one for a reply
-- (column reply_email, added by 0002_feedback_reply_email.sql).
CREATE TABLE IF NOT EXISTS feedback (
    id           TEXT PRIMARY KEY,          -- random UUID, also shown in the Slack message
    received_at  TEXT NOT NULL,             -- ISO 8601, UTC
    issue_type   TEXT NOT NULL,             -- hallucination | bad_citation | formatting | site_problem | other
    comment      TEXT NOT NULL,             -- the visitor's words, as sent (at most 4000 characters)
    query        TEXT,                      -- the search it was about, if any
    trace_id     TEXT,                      -- the answer's trace, if any
    context      TEXT NOT NULL,             -- answer | before_search | after_failure | who_we_are
    slack_status TEXT NOT NULL              -- pending | sent | failed_<code> | failed_network | skipped_no_webhook
);
CREATE INDEX IF NOT EXISTS feedback_received_at ON feedback (received_at);
