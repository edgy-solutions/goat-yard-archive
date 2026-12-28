-- The report form's optional field "Your email, if you would like a reply" (Chris, 2026-12-20, choice 4).
-- Stored with the report and shown in Slack, used only to answer that person, never added to the email list.
-- NULL when the visitor leaves the field empty.
ALTER TABLE feedback ADD COLUMN reply_email TEXT;
