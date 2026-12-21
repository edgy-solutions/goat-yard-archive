-- Where the visitor was when they wrote (Chris, 2026-12-20).  Apply with:
--   wrangler d1 migrations apply gya-feedback --remote   (Chris; not run by any lane)
-- The columns are added empty, so the code already live keeps working; apply this before the code that
-- writes them, or every new report is refused as not_stored.
-- issue_type now also takes: gill_text | answer_problem | question_or_hello (worker/feedback.js ISSUE_LABELS).
-- No network address and no account id: page_url keeps only the site address and its `view` parameter.
ALTER TABLE feedback ADD COLUMN page_url TEXT;   -- origin + path (+ ?view=...), nothing else
ALTER TABLE feedback ADD COLUMN page_view TEXT;  -- which part of the site was showing
ALTER TABLE feedback ADD COLUMN passage TEXT;    -- the passage in the scan panel, as the page labels it
