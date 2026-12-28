# Cold review: fix F3, three answer fields the page never read (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Implementer EM; cold reviewer EN; check of fixes EN2; cold
review of the badge-test anchor EN3.

## The fault (register F3)

backend/main.py's search response sets three fields that frontend/src never read:
- `answer_unavailable`: the generation stage raised, so `answer` holds a fixed sentence;
- `unsupported_query`: a reference this release does not serve. The kinds are chapter, cross_chapter, descending
  and too_long;
- `range_verses_without_commentary`: verses in the requested range that Gill does not comment on.

What a visitor saw:
- a failed answer that came with passages wore "Unverified";
- a range with a verse Gill skips looked complete when other verses had passages.

## The change

- frontend/src/App.tsx:
  - the response type has the three fields;
  - the badge's first condition is now `answer_unavailable || unsupported_query || no evidence`, and it gives the
    existing "No Passage Quoted" pill. No new badge wording;
  - when passages came back and some verses of the range have none, one small note shows the backend's own
    sentence, "Gill's commentary has no entry for X, Y."
- frontend/src/visibleText.ts: `rangeGapNote(refs)`, a pure function that gives that sentence, or null.
- frontend/tests/test_answerFieldsF3.ts: 8 tests, with the count pinned. They cover:
  - the wording;
  - the source of App.tsx: the guard, the interface, the note's guard, and the badge chain piece by piece in order;
  - the rule over five fixtures;
  - the old rule's fault.
- backend/test_empty_answer_badge.py: its mutation anchor asserted #30's literal guard, and so aborted on this
  change, which running every suite found. It now accepts exactly one of the two guard shapes.

## Review

- **EN (cold): no blocker.** One should-fix: the badge-rule copy in the test was not tied to App.tsx beyond the
  first condition. Notes:
  - the comment stripper;
  - a flat regex for the note's guard;
  - the test-count pattern;
  - no fixture for "" or false.
  EN also confirmed that every kind of `unsupported_query` is a non-empty string, that the note cannot appear twice,
  and that the wording matches main.py. Mutants: the old condition, the dropped evidence guard and the dropped
  unsupported_query were each caught.
- **Fix:** test_app_badge_chain_is_the_copy_in_order. The pieces must be found in order, with no other branch
  between them. The old-fault test also asserts that #30's guard is gone.
- **EN2 (check of fixes): closed.** An extra branch and a changed partial condition were each caught. Notes:
  - a label changed by a suffix ("Verified Sources") passes, because the pieces are substrings;
  - the final `)}` piece matches the first one found.
- **EN3 (cold, badge-test anchor): no blocker.** 8/8 on this tree, and 8/8 with the evidence-only guard on a copy.
  Neither shape, or both, aborts. MUT-BADGE bites on both shapes.

## Runs on this tree

- Every suite, in place and offline: 22 of 22 rc=0 (backend, evals, frontend/test).
- frontend/tests/test_*.ts: 4 of 4 rc=0.
- tsc: 0 errors on work and on head.

## Does NOT solve

- The reasoning panel ("What the system reviewed") keys only on refused and partial labels. A failed answer could
  show "No Passage Quoted" above that panel. Not checked whether the backend can produce both.
- The register's frontend/test/answerPathFaults.test.mjs (on PR #40) recognises the badge by two literal shapes. It
  needs a third, BADGE_ORDER_F3, before its F3 checks can pass on this change (R13: fix the test). That change is made
  on #40, not here.
- No new wording for an `unsupported_query` badge. The answer text already says why.
