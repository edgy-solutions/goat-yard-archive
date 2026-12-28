Lane A1 / reviewer U

# Cold review of d27c29c (answer-path fault register)

Method note: all mutants were designed and run before I opened the earlier COLD_REVIEW_ANSWER_PATH_FAULTS_* documents. I grepped them (not read in full) before writing this file, only to mark the "stated" remarks.

Method: every run was on its own fresh `git archive` copy, under `unshare -rn`, with a fresh PYTHONPYCACHEPREFIX. Mutants were applied to the copies' backend/main.py only. The mutant scripts (mut.py, run.sh) and the logs are in the reviewer's scratch folder.

## Baselines reproduced

- Backend half on the unmodified copy: rc 1, 0 PASS, 12/12 FAIL (F2 x2, F4 x4, F5 x2, F6 x2, F7, F8). Preconditions all pass.
- Page half on the unmodified copy: 3 pass, 7 fail, rc 1.
- Exit 2 reproduced: a sync `def custom_rate_limit_handler` gives PRE-FAIL, rc 2.

## Findings

Result key: "F2 green" means both F2 backend checks passed. In every FP below the other 10 checks still failed, so rc stayed 1. A fix that cleared the other faults would have made the register exit 0 while the visitor still saw the fault.

### I-1  IMPORTANT (FP)  F2: the sentence survives with a non-breaking space
- Mutant (m1_nbsp): after the `if "Verification Failed:" in answer:` block body, add `answer = answer.replace("Verification Failed:", "Verification Failed:").replace("Missing:", "Missing :")`.
- Verdict: both F2 backend checks PASS. The page half's F2 also passes (4 pass, 6 fail).
- Visitor sees: "Verification Failed: Cited sources not found in context. Missing: ['...']", looking the same as before.
- Cause: the checks test `"Verification Failed" not in text` and `"Missing:" not in text` as raw substrings. Any invisible or look-alike character defeats them.

### I-2  IMPORTANT (FP)  F2: the response is built from a different variable than the one the block fixes
- Mutant (m2_return_alias): add `_raw_answer = answer` before the block. Make the block do `answer = "Citation check failed."`. Change the `SearchResponse(answer=answer, ...)` at the end of `search` to `answer=_raw_answer`.
- Verdict: F2 green on the backend. The page half also passes (4 pass).
- Visitor sees: the unchanged failure sentence.
- Cause: the register runs the block and reads the local `answer`. It never reads what `SearchResponse(answer=...)` is given. Only a write to `answer` after the block is caught, not a write to a different variable.

### I-3  IMPORTANT (FP)  F2: a top-level constant set inside an `if`
- Mutant (m4_dead_flag): top level gets `ANSWER_FIX = True`, then `if os.environ.get("ANSWER_FIX_DISABLED", "1") == "1": ANSWER_FIX = False`. The block gets `if ANSWER_FIX: answer = "Citation check failed."`.
- Verdict: F2 green. `_rebound` and `_literals` look only at direct top-level statements, so the conditional rebind is invisible and the register supplies `True`. Live the flag is False by default.
- Visitor sees: the unchanged failure sentence.
- This resembles the stated B4 (a function-local shadow), but this is a different construct: a rebind inside a top-level `if`/`try`/`for`.

### I-4  IMPORTANT (FP)  F8: the text moved to a helper that gets `request`
- Mutant (m5_helper_same_text): move the original text into `def _rl_text(request): return (...)`. The handler becomes `return JSONResponse(status_code=429, content={"detail": _rl_text(request)})`.
- Verdict: F8 PASS (`reworded`). The handler's only text is a call that contains context, so it reads as "" and the two phrases are absent from the handler.
- Visitor sees: the same "ten inquiries per day ... signing in" for everyone.
- Cause: the one-step delegate rule applies only to `return helper(...)`. The same helper used one level down, inside the content, is not read.

### I-5  IMPORTANT (FP)  F8: the fix is in a handler that is not registered
- Mutant (m6_dead_handler): rename the original handler `_legacy_handler` and keep it registered via `app.add_exception_handler(RateLimitExceeded, _legacy_handler)`. Add a new `custom_rate_limit_handler` with reworded text, never registered.
- Verdict: F8 PASS.
- Visitor sees: the old text, because the old handler is the one in force.
- Cause: the register finds the handler by name. It never reads `add_exception_handler`.

### N-1  NIT (FP)  F8: a 429 branch that can never run
- Mutant (m7_dead_branch): add `if exc is None: return JSONResponse(status_code=429, content={"detail": "Limit reached."})` before the original return.
- Verdict: F8 PASS (`branched`). The test uses context, and a 429 is returned in the branch.
- Visitor sees: the same text. `exc` is never None.
- The "context that does not tell who was limited still counts" limit is stated. Dead code is a variant of it.

### N-2  NIT (FP)  F8: a non-breaking space in "ten inquiries"
- Mutant (m9_nbsp_429): replace "ten inquiries" with "ten inquiries" in the handler.
- Verdict: F8 PASS (`reworded`).
- Visitor sees: "ten inquiries per day", looking the same.
- Related to the stated "the check is on the two phrases, not their sense", but whitespace is not a change of wording.

### N-3  NIT (FF)  F2: a correct fix placed before the block
- Mutant (m3_pre_block_fix): before the block add `answer = answer.replace("Verification Failed:", "Citation check failed:").replace("Missing:", "Not found:")`.
- Verdict: both F2 checks FAIL (backend), and the page half fails too. The register starts the block from bot's raw answer.
- Visitor sees: "Citation check failed: ... Not found: ...", which is correct.
- This is close to the stated "return before the block" limit, but it is an ordinary write, not a return. `_later_writes` only looks after the block.

### N-4  NIT (FF)  F8: a correct fix through a dict lookup
- Mutant (m8_dict_lookup_FF): a module dict keyed on signed-in or not, with `content={"detail": _RL[signed]}`. The signed-in text says "come back tomorrow".
- Verdict: F8 FAIL, "429 text read=False". This is stated fail-closed behaviour: "a dict lookup" is named.
- Visitor sees: correct, differing texts.

### N-5  NIT (exit code)  an unreadable fix exits 1, a sync handler exits 2
- Mutant (m11_unreadable_fix): `answer = answer_failure.render_safe(answer)` in the block, where the helper does not exist. F2 FAILs with "could not run here" and the register exits 1 ("faults present").
- Mutant (m10_sync_handler_FF): `def custom_rate_limit_handler(...)` without `async`. Preconditions fail and the register exits 2.
- Verdict: the same class of "the register cannot judge this" gives rc 1 in one place and rc 2 in the other. A caller reading rc 1 as "the fault is still there" is misled when the block merely could not run.
- Visitor sees: unknown in both cases.

## Not found

- Nothing I tried made the register exit 0 or 1 where it should exit 2, apart from N-5's rc 1 for a block that could not run.
- The `EXPECTED_CHECKS=12` count held in every run.

## Judged OK

- m12 (the block sets `answer = answer_failure.user_text("citation")`): F2 PASS, correct. The note "main.py's failure block changes the answer bot sends" printed.
- The nbsp and alias mutants were each applied alone, so each finding stands without the others.
- Baseline exit codes 0/1/2 as documented.

No system Python was used: every Python run was either `uv run --no-project python -B` (mut.py) or the venv interpreter named in the task (the register). Everything ran under `unshare -rn`; nothing was edited outside the reviewer's scratch folder.

## Disposition (Lane A1, 2026-12-22 10:58 CST)

The ninth review found five more ways to turn F2 or F8 green without fixing what a visitor sees. Round 9 was built by
an implementer from a written spec and checked against this review's own mutants, the 44 round-8 mutants, and one
guard-removal mutant per change (each removal brings its mutant back to a false result).

- **I-1, fixed.** Every phrase test runs on the text as a reader sees it, on both halves: NFKC, format characters
  removed, every space-like character one space, case-insensitive, optional space between the words. m1 (a
  non-breaking space) now fails F2 on the backend half. On the page half, m1 still passes F2 with its diagnostic: the
  page cannot evaluate a block that is not a literal, and the backend judges (stated since a81dc2e).
  **Stated:** a look-alike letter from another script (a Cyrillic "e") is not read as the phrase.
- **I-2, fixed.** Every `return SearchResponse(...)` in `search` after the block must send the bare name `answer`;
  anything else fails F2 naming what is sent and the line. m2 now fails on both halves. The page half reads only the
  first such return, by text.
- **I-3, fixed.** A top-level name is supplied to the block only if main.py binds it exactly once, by a direct
  top-level statement; all binding forms are counted, inside compound statements too. m4 now exits 2 (could not run).
- **I-4, fixed.** A call inside the 429 text to a function defined in main.py is read one step, its parameters bound
  as for a delegate. m5 fails F8 because the helper is read and still says both phrases. **Changed, and stated:** a
  call in the 429 text to anything else, a function imported from another module included, was read before as
  "context, literal arguments kept"; it is now unreadable and keeps F8 red, even on a correct fix.
- **I-5, fixed.** F8 reads the handler main.py REGISTERS for RateLimitExceeded, by `add_exception_handler` or the
  `exception_handler` decorator, whatever its name. None, or more than one, exits 2. m6 now fails F8 (the one
  registered handler still has the old text).
- **N-1, stated.** A 429 branch whose test can never be true still counts as branched (m7 passes F8).
- **N-2, fixed** with I-1: a case change or a non-breaking space in "ten inquiries" no longer reads as reworded.
  Round-8 mutant F8c (capitalised) now fails F8, as intended.
- **N-3, stated.** A write to `answer` before the block is not run; a correct fix placed there reads as a fault.
- **N-4, stated.** A dict lookup in the 429 text is unreadable and keeps F8 red.
- **N-5, fixed.** A check that could not run or judge still prints FAIL with its reason, and the run then ends
  "REGISTER COULD NOT JUDGE: N check(s) could not run; exit 2". Nine round-8 "block could not run" mutants now exit 2
  instead of 1. A later write to `answer` after the block ("cannot be judged here") also exits 2 now.

Baselines after round 9: this branch, backend 12/12 fail, page 3 pass, 7 fail. On the 0.4.0 stack, backend 10/12 fail
with both F2 checks passing, page 5 pass, 5 fail.

### What this does NOT solve
- A green F2 or F8 is still not by itself proof of a fix. These checks read main.py's source; they do not run the
  route. Every review so far has found a new shape; a fix is accepted on its green checks and a cold review of the fix.
- A `return` before the block, `hasattr` on a stand-in, and the other limits stated in the read-through stay as stated.
- The page half still defers to the backend half on any block it cannot evaluate, and passes F2 with a diagnostic.
