# Cold review: F7, a verbatim KJV phrase beside a Gill sentence's ID (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54

Change: backend/structured_answer.py render(), backend/bot.py _repair_quotes_in_answer() and its one call site, and the new
backend/test_scripture_quote_sid_f7.py (fix branch laneA1/fix-f7-scripture-quote-sid-040-20261224, on #33). The fault
register's F7 check is on #40's branch and is unchanged.

The fault: when the structured answer printed a typed scripture_quote phrase (a KJV phrase) beside a Gill sentence's ID, the
quote check read that ID as a Gill citation with no Gill quote and failed the answer with no_gill_quote_for_citation.

Decision recorded as "taken without Chris" (24c): render() lists the IDs printed beside a quoted phrase that claims no Gill
citation (scripture_quote_sids). The quote check waives the Gill-quote obligation for a listed ID only when every quote
attached to it verified verbatim, with no repair. A repaired or failed quote earns no waiver. Every other caller passes
nothing and behaves as before.

## Review (1 cold review + 1 check of the fixes, per 23o)

Cold reviewer FW, given the code and the intent but not the implementer's conclusions. Result: no blocker, 1 should-fix,
7 nits. FW found these correct: the repair and failure paths both taint; an ID also cited as Gill is refused twice over; no
state is shared between requests; the free-text path is unchanged.

Should-fix, applied:
1. Case b never reached quote_not_verbatim, because difflib "repairs" even an invented quote. Case b now stubs the difflib
   repair too. It asserts no repairs, and S01's failure reasons exactly ["no_gill_quote_for_citation", "quote_not_verbatim"].
   A mutant that moves `sids_quote_tainted.add(sid)` under `if repaired:` (so a failed quote would earn the waiver) makes
   exactly case b fail (checks 13, failures 1).

Nits:
- Exact list in b: applied with the should-fix.
- Scripture-only check: it counts a listed ID as Scripture even when its quote is tainted. That can only add
  scripture_only_answer, never remove a failure. This is now said in a comment in bot.py. Applied.
- A bare cite of an ID that also has a verbatim scripture_quote elsewhere in the answer is waived too. Accepted: that ID
  really is quoted from Scripture. Named below.
- The other nits (no mirror case for verbatim + unrepairable on one ID; case h proves the keyword is passed but not the
  run-time set; a reverted bot.py fails by TypeError) are accepted as they are.

Check of the fixes (Lane A1): I read the diff. The taint is added only after the direct-Gill and direct-KJV returns, so only
a repaired or failed quote taints. The waiver needs the ID to be listed, quoted, not Gill-quoted and untainted. I reran
the test (checks 13, failures 0) and test_answer_status.py (19/19). No fault was found, so there is no further review (23o).

## Runs (offline: unshare -rn with loopback up, uv venv python)

- backend/test_scripture_quote_sid_f7.py: checks 13, failures 0. The born run on a450916 fails.
- Every backend/test_*.py gives the same result on the base copy and on the fix tree. test_corpus_fingerprint.py and
  test_printed_pages.py show ModuleNotFoundError under -I in both; they are run with -E -s -B.
- Register (#40's tree, run under env -i): 11 fail on the base, 10 with the fix overlaid. The one that changes is F7, which
  passes.

## Does NOT solve

- The free-text path: it has no typed phrases, so a KJV phrase there beside a Gill ID still fails as before.
- A KJV phrase that needed any repair keeps the failure, even when the repair was only whitespace or punctuation.
- A bare cite of a waived ID elsewhere in the same answer is waived with it.
- Whether the model should put a KJV phrase beside a Gill sentence's ID at all is a prompt question, not fixed here.
