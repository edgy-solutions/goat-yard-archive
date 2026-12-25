# Cold review BF of the second fault pair (30fa39b) and its disposition

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Written 2026-12-22T20:35 CST.

**What was reviewed:** `backend/test_answer_path_faults_bc.py` (F9, F10, F11, F13) and `frontend/test/answerPathFaultsBC.test.mjs` (F12, F14, F15), at 30fa39b.

**Who reviewed:** a fresh agent that had not seen the files written. It was given the code and what each check is for, not Lane A1's conclusions. It ran mutants on scratch copies only. Ruling 20261222b requires one cold review per piece of code, recorded with the commit.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BF-1 | IMPORTANT, confirmed | F9 passed when an expired token was honoured as the signed-in user (mutant: `verify_exp` off). The check tested "not anonymous", not "refused". | Fixed. F9 now passes only when an expired token AND a token signed by another key are each refused with a 4xx before the route runs. The `verify_exp`-off mutant now fails F9. |
| BF-2 | IMPORTANT, confirmed | F10 passed when sign-in stopped working after the first request; the three results were never read. | Fixed. Each of the three requests must also be served as the user. A mutant that caches the client and then drops the user now fails F10. |
| BF-3 | IMPORTANT, confirmed | F13 passed when every unknown spelling mapped to Genesis: it checked only that the code was in the map. | Fixed. F13 asserts each exact reference ("1CH 16:8", "EST 4:16", ...). The all-Genesis mutant now fails F13. |
| BF-4 | NIT | A middleware fix that raises `HTTPException` exits 2, not 1. | Kept. In production that path is a 500, so "could not judge" is the honest label. Stated here. |
| BF-5 | NIT, confirmed | (a) The page PRECONDITION "the F13 spellings are underlined" turned red on an honest F15 fix. (b) node has no "could not judge" exit. (c) A second `${BOOKS}`, or any other `${...}`, was rebuilt wrongly without a word. | Fixed. (a) It is now the test "F13-page ... stay underlined": it passes today and fails if an F15 fix drops the underline. A mutant shows exactly that, with both preconditions still green. (b) The header now says that a red PRECONDITION means the file could not judge. (c) Every `${BOOKS}` is replaced, and any other `${` left in the template refuses the rebuild, which fails the preconditions. |
| BF-6 | NIT, plausible | F12 reads only the regex; a fix made in the component's split code is not seen. | Stated in the page file's header and here. |
| BF-7 | NIT, plausible | The F9 and F10 preconditions rely on `PyJWKClient.fetch_data`; a fix that fetches keys another way exits 2. `importing` was dead code. | Dead code removed. The fetch dependency is stated: exit 2 there is correct, though the message names the precondition, not the cause. |
| BF-8 | NIT | The temporary working folder was never removed. | Fixed: a `TemporaryDirectory`, removed at the end. |

## What held
- The check and precondition counts are enforced, and a mismatch exits 2.
- A failed precondition exits 2. Any raise exits 2.
- The F11 controls hold: the identical quote verifies and a changed letter is caught. F11 cannot pass on today's code.
- The F10 counter is reset after its precondition.
- Under `unshare -rn`, no network was reached and nothing credential-shaped was printed.

## Runs after the disposition
- Backend file, run twice: 7 PRE pass and F9, F10, F11 and F13 fail, exit 1 both times.
- Page file: 2 PRECONDITION pass, F13-page passes, and F12, F14 and F15 fail.
- Honest fixes on scratch copies, each turning only its own check green:
  - middleware answers 401 → F9 PASS;
  - one key client reused → F10 PASS;
  - points kept in the quote match → F11 PASS;
  - eight spellings added to the map → F13 PASS.
- The three review mutants (expired honoured, sign-in dead after one request, all to Genesis) each fail their check.

## Does NOT solve
- **The disposition itself is not cold-reviewed.** Ruling 20261222e: one cold review after a rewrite, not a round per finding.
- **F9 judges one shape of fix:** a 4xx refusal before the route. A fix that lets the page know some other way (say, a header while serving anonymously) reads as not fixed.
- **F11 covers Hebrew points only.** A Greek accent difference in decomposed text is not tested.
- **The page tests read the regex, not a rendered page.** The italics split (see the read-through) has no test.
