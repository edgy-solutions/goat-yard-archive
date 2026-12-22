-- The site check's flapping window (worker/health.js; Lane B, from a cold review of #19, 2026-12-22). Apply with:
--   wrangler d1 migrations apply gya-feedback --remote   (Chris; not run by any lane)
-- before the code that uses it goes live. Nothing here holds a visitor's data.
-- 0006 is not edited: it may already be applied. 0005 belongs to another PR; the gap is left.
ALTER TABLE health_state ADD COLUMN ok_streak INTEGER NOT NULL DEFAULT 0;   -- good rounds in a row, 0 after a failed one
ALTER TABLE health_state ADD COLUMN recent TEXT NOT NULL DEFAULT '';        -- last 12 rounds, 1 good / 0 failed, newest last
