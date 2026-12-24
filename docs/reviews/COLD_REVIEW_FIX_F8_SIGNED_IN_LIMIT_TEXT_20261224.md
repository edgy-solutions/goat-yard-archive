# Cold review: F8, the daily-limit sentence for a signed-in visitor (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54

Change:
- backend/main.py: custom_rate_limit_handler and two sentence constants.
- frontend/src/visibleText.ts: rateLimitSentence().
- frontend/src/App.tsx: the 429 branch and the banner.
- frontend/test/visibleText.test.mjs.
- New tests: backend/test_rate_limit_text_f8.py and frontend/tests/test_rateLimitSentence.ts.

Fix branch: laneA1/fix-f8-signed-in-limit-text-040-20261224, on #28. The register's F8 subtest is in
frontend/test/answerPathFaults.test.mjs on #40's branch.

The fault: a visitor who was already signed in and reached the daily limit was told they had used "ten inquiries" and
asked to sign in.

Decision recorded as "taken without Chris" (24c): the anonymous sentence is unchanged, byte for byte. A signed-in visitor
gets: "My dear friend, you have reached today's allowance of inquiries. I pray you would return tomorrow, that we may
continue our study of the Scriptures together." The wording is Chris's to change.
- The backend chooses the sentence by request.state.user_id. It returns {"detail", "limit": "signed_in"|"anonymous"}.
- The page shows rateLimitSentence(limit). Anything other than "signed_in" shows the anonymous sentence.

## Review (1 cold review + 1 check of the fixes, per 23o)

Cold reviewer FZ, given the code and the intent. Result: no blocker, 2 should-fix, 5 nits.

FZ found these correct:
- The anonymous sentence is byte-identical.
- A missing, non-JSON, null or unknown "limit" shows the anonymous sentence.
- The backend and page sentences are checked against each other.
- The ast-lifted Python test runs the real handler, and a renamed handler fails loudly.

Should-fix, both applied (implementer FV):
1. The TypeScript test checked App.tsx only by substrings. Three mutants each brought the fault back and still passed:
   - reading `errorJson?.kind`;
   - `setRateLimitKind(null)` on the 429 path;
   - `rateLimitSentence(undefined)`.

   The test now derives the state and setter names from App.tsx's useState line. It then requires:
   - the 429 branch sets that state from the word read from `errorJson?.limit`;
   - the banner renders `{rateLimitSentence(<state>)}`;
   - a reset to null comes before the search.

   Each mutant now fails (4/5).
2. Nothing checked that main.py registers the handler. An ast check now requires exactly one top-level
   `app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler)`. Two mutants fail (9/10): a wrong handler,
   and no registration.

Nits, accepted as they are:
- The JSONResponse stand-in would not notice a different response class.
- The check that the signed-in sentence has no "ten" or "sign" uses substrings, which is over-strict.
- The page never reads "anonymous"; by design, anything not "signed_in" is anonymous.

Check of the fixes (Lane A1): I read the new chain check against App.tsx lines 256, 266, 314 and 631, and reran:
- the TypeScript test: 5/5;
- the Python test: 10/10;
- visibleText.test.mjs: pass 7, fail 0.

No fault was found, so there is no further review (23o).

## Runs (offline: unshare -rn with loopback up, uv venv python, node --experimental-strip-types)

- Born run on a copy of 61ca47a: the Python test fails at 1/9, and the TypeScript test fails on the missing export.
- Every other backend/test_*.py, frontend/tests/*.ts and frontend/test/*.test.mjs gives the same result before and after.
- Register F8: on #40's tree it fails without the fix (3 pass), and passes with the fix overlaid (4 pass). The other subtests
  are unchanged.
- Not run: tsc, vite build, and a DOM test. The App.tsx wiring is covered only by a source check.

## Does NOT solve

- A visitor whose token failed verification (F9) is served as anonymous, so they still see the anonymous sentence.
- The anonymous sentence still says "ten", whatever RATE_LIMIT is set to.
- A 429 whose JSON body was lost on the way shows the anonymous sentence.
