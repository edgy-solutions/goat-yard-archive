-- Test reports are marked, not deleted (Chris, 2026-12-20).  The Worker sets is_test = 1 when the message text
-- starts with the word TEST (any case); the weekly export, when built, reads only rows with is_test = 0.
-- Apply with:
--   wrangler d1 migrations apply gya-feedback --remote   (Chris; not run by any lane)
-- The column is added with a default, so the code already live keeps working; apply this before the code that
-- writes it, or every new report is refused as not_stored.
-- Rows sent before this existed are 0 until marked by hand:
--   UPDATE feedback SET is_test = 1 WHERE id IN ('<id from Slack>', ...);
ALTER TABLE feedback ADD COLUMN is_test INTEGER NOT NULL DEFAULT 0;  -- 1 = a test report, 0 = a real one
