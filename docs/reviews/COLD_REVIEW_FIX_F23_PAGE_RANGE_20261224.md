# Implementer FF, cold review FG, check of fixes FH: F23, the page's range citations (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Implementer: helper FF, working from a written spec.
Cold reviewer: helper FG, given the code and its purpose but not the author's conclusions. Check of the fixes:
helper FH (ruling 20261223o: one cold review, then one check of the fixes). Tree: branch
laneA1/fix-f23-page-range-040-20261224 on a617c64, uncommitted, the same files as this commit:
frontend/src/App.tsx, frontend/src/citationRange.ts, frontend/tests/test_citationRange.ts.

## The fault

The page expands a range citation, `[MATTHEW_24_45_S02-S04]`, into the labels it matches against the evidence
(`expandSentenceIdRange`, frontend/src/App.tsx). Three faults:

- **No cap.** `X_S01-S999999999` built one string per number, up to 999,999,999, on every render. The visitor's
  tab hangs. A copy of the old loop, capped at 2,000,000 labels for the probe, took 213 ms to get there. The reach is the
  asking visitor's own tab: there are no share links and no answer cache.
- **Wrong width.** It padded to the first number's own width. `X_S1-S3` gave `X_S1..X_S3`. Stored labels are
  always at least two digits (`pipeline/scripts/ingest.py`, `_S{i:02d}`), so no stored label matched and the
  citation was hidden.
- **`-S` required.** `X_S01-03` was not expanded.

The backend's rule for the same text is `expand_cite_labels` in backend/bot.py (F22, PR #103): width
max(2, len(first)), `S01-03` accepted, at most 9 digits a number, at most 50 labels a range, and a prefix of
`[A-Za-z0-9_]+`. The page now follows the same rule, in its own module so a test can import it.

## Implementer FF

FF stopped before its first edit, because the spec named test files and a third caller that are not on this base
(they come from later PRs). Lane A1 changed the spec: the test goes in frontend/tests/ in the style of
test_viewerFocus.ts, and the caller check requires no local definition, one import, and every other use in the
form `.flatMap(expandSentenceIdRange)`, with at least one. FF's 4 mutants were all caught: the old width, the cap
dropped (a timeout counts as caught), `-S` required, and a local copy kept in App.tsx.

## Cold review FG

No blocker. One should-fix and four notes.

- **Should-fix (test only):** changing `\d{1,9}` to `\d+` was not caught, because the cap already refused every
  range the test used. Taken: two cases inside the cap, `X_S1234567890-S1234567891` and
  `X_S1-S12345678901234567890`.
- **Note, taken:** the page's prefix was `.+` and the backend's is `[A-Za-z0-9_]+`. The page's bracket class also
  admits a space and a hyphen. No stored label has those characters, so nothing matched, but the rule is now the same.
  A test covers a space and a hyphen.
- **Note, declined:** pin the number of wired callers at 2. This base has 2; the 0.4.0 rehearsal, with later
  PRs merged, has 3. The test requires at least one and says in a comment what that misses.
- **Notes, no change:** the backend refuses a whole group when one part is bad, while the page drops only that part
  (`[A_S01, B_S09-S02]` still shows A_S01). Python's `\d` accepts digits from other scripts and JS's does not, but
  the page's bracket class excludes them. tsc settings were checked by reading them; there is no tsc here.
- **Mutants:** 7, of which 6 were caught. The one that got through is the should-fix above.

## Check of fixes FH

Both fixes hold. `\d+` now fails the new ten-digit test, and a `.+` prefix fails the space and hyphen test. No new
fault. Note: a stored reference containing `-`, `.` or `'` would expand on neither the page nor the backend. FH found
none in the scripts and did not read stored data.

## Tests

`node --experimental-strip-types frontend/tests/test_citationRange.ts`: 17/17. test_viewerFocus.ts: 28/28 both
before and after the change. Both were run offline (`unshare -rn`).

## Does NOT solve

- The test is executed but not typechecked: it lives in frontend/tests/, outside tsconfig's `include`, like
  test_viewerFocus.ts.
- A caller that stops using the function altogether is not caught by the caller check.
- The page drops a bad part of a group and keeps the rest; the backend refuses the whole bracket. This is unchanged.
- Labels already shown to visitors are not revisited.
