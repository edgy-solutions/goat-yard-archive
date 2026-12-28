-- After a failed search, the error text the page received goes with the report and is never shown to the
-- visitor (Chris, 2026-12-20).  Apply with:
--   wrangler d1 migrations apply gya-feedback --remote   (Chris; not run by any lane)
-- The column is added empty, so the code already live keeps working; apply this before the code that writes
-- it, or every new report is refused as not_stored.
ALTER TABLE feedback ADD COLUMN error_detail TEXT;  -- one line, at most 500 characters; only after_failure
