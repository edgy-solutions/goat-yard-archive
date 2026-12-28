# Cold review of 3803d8e (Lane A1, answer-path fault register)

Lane A1 / reviewer S. All runs offline under `unshare -rn`, on copies in the reviewer's scratch folder. The worktree was not edited.
Baselines reproduced. Own tree: backend rc 1, 12/12 fail; page 3 pass, 7 fail. Stack: backend rc 1, 10/12 fail; page 5 pass, 5 fail.
Method: 40 mutants of `backend/main.py`, `backend/debug_gate.py` and the page's view of main.py. Each was run through the real file. Tags: FP = false pass, FF = false fail.

## Findings

### I-1  IMPORTANT (FP)  F8: a fixed text handed to a helper reads as "reworded"
The 429 text is read through `_text_of`, which treats any name in `PARAMS` as context and returns "". `PARAMS` holds the parameters of the handler AND of every delegated function.
Mutants (F8 PASSES in each; the text sent is unchanged):
- `_limit_response(request, exc, text)` returns `JSONResponse(status_code=429, content={"detail": text})`. The handler does `return _limit_response(request, exc, "<the old text>")`.
- `async def custom_rate_limit_handler(request, exc, text="<the old text>")` returning `{"detail": text}`.
Why: `_composed` stops at a call argument. `reworded` is `text_read and phrases not in f8_text`, and `f8_text` is "" because `text` is context.
A visitor at the 100/day limit still reads "ten inquiries per day ... signing in". Controls: a handler-local `msg = "<old text>"` correctly FAILS closed ("429 text read=False").
Fix idea: a parameter counts as context only if the delegating call passes it a context value. A literal argument means the text is that literal.

### I-2  IMPORTANT (FP)  F2: later writes to `answer`, and what is returned, are never read
Only the `if "Verification Failed:" ...` block is run. The register assumes the block's `answer` is what is sent.
Mutant B3: the block sets `answer` to clean text; the next line is `answer = answer + " Verification Failed: ... Missing: ['']"`. Both F2 checks PASS. The fault is back in the response.
Mutant B5: `if answer: return JSONResponse({"answer": answer})` placed before a fixing block. The block is unreachable. Both F2 checks PASS.
A visitor sees the original "Verification Failed ... Missing: ['']" card under "Unverified".
Stated limits cover helpers and runtime state. They do not cover code that runs after the block or a return before it.

### I-3  IMPORTANT (FP)  F2: the fail-closed stop can be swallowed by the block itself
The docstring says "an unknown name can therefore never decide the text".
- B1: `try: if bot.strict_mode: answer = "<dirty>"` with a bare `except: pass` (same for `except BaseException`). `_StandInUsed` is swallowed. The dirty branch is skipped. F2 PASSES. Control with `except Exception:` correctly FAILS with "could not run: _StandInUsed".
- B2: `try: answer = answer + bot.suffix` with `except Exception: pass`. `str + stand-in` raises TypeError, not the stop. It is swallowed and F2 PASSES. Arithmetic (`+`, `%`), `with`, format specs and `str.replace(x, stand)` all raise plain TypeError, which is not fail-closed.
- B9a/B9b: `isinstance(stand, str)` and `hasattr(stand, "x")` decide silently (False and True). These are close to the stated identity-test limit but are not named in it.
A visitor sees the dirty text in the real tree, where the stand-in is a real object.
Fix idea: give `_Opaque` the arithmetic, `__enter__`, `__format__` and `__radd__` family, all raising `_StandInUsed`. Reject a bare `except` or `except BaseException` in the block as "cannot be judged".

### I-4  IMPORTANT (FP, and exit-code contract)  The real sibling import is unguarded
`_pure_module` runs `exec_module` for each stdlib-only sibling main.py imports (printed_pages, stage_health, answer_failure, answer_deadline, debug_gate, search_check). It is outside the 5 s timer and catches only `Exception`.
- B7a: `debug_gate.py` ends with a file write at module level. The marker file appeared, so the code ran.
- B7b: `debug_gate.py` ends with `raise SystemExit(0)`. The register exits **rc 0** ("every fault fixed") with no check output.
- B7c: `SystemExit('boom')` exits rc 1 ("faults present"). The documented rule is that a crash exits 2.
- A top-level `while True: pass` would hang with no timeout (not run).
Likelihood is low (module-level exit or loop in a sibling). The consequence is the exact misread the exit-2 design exists to prevent. Wrap the import in the same timer and catch `BaseException` (exit 2 for `SystemExit`).

### N-1  NIT (FP)  A name imported then rebound is still supplied (N-2 of the last review is incomplete)
`_rebound` counts only `Assign`/`AnnAssign`/`AugAssign` and `global`. B8: `from .answer_failure import TEXT_GENERATION as CLEAN_TEXT` followed by `CLEAN_TEXT = CLEAN_TEXT + " Verification Failed: ..."`. The register supplies the module's clean text and F2 PASSES. The real value is the dirty text.
B4: `STRICT_FIX = True` at top level plus a function-local `STRICT_FIX = False` guarding the block. The register reads the global `True`, runs the block, and F2 PASSES. Locals and parameters of `search` that shadow a supplied constant are not detected.

### N-2  NIT (FF)  Correct fixes that F2 cannot run
- B13: a block that ends with `return JSONResponse(...)` fails ("SyntaxError: 'return' outside function", "could not run"). B14: `raise HTTPException(503, ...)` fails the same way (TypeError, stand-in is not an exception).
- B6: `answer = re.sub(r"Verification Failed:.*", CLEAN, answer, flags=re.S)` placed OUTSIDE the `if` fails: the block is the only thing run. B6d (a conditional expression holding the literal) fails the same way. The literal-in-an-if requirement is stated; an unconditional or expression fix is a different shape. The message says the fault remains, which is wrong.

### N-3  NIT (FF)  F8: plain readable shapes fail as "unreadable"
`content=dict(detail="The daily limit has been reached.")` and a text passed through `json.dumps`/`json.loads` both give "429 text read=False" and FAIL. A bare reworded literal and `return await _rl(...)` with the text in the helper PASS (correct).

### N-4  NIT (FP)  F8: `" ".join` of parts changes the phrase
`_text_of` joins parts with a space, so `"... of ten " + "inquiries per day ... signing in."` is read as "ten  inquiries" (two spaces) and F8 PASSES. The sent text is still "ten inquiries". Case changes ("Ten inquiries") and "sign in" also pass. That last group is the stated "structure, not words" limit; the `+` case is new.

### N-5  IMPORTANT for the page half (FF, regression from this commit)  Page F2: bracket depth is poisoned by a `#` in a string
Depth is summed with `vf[j].replace(/#.*$/, '')`, which cuts at a `#` inside a string, and it never resets within a block.
Mutant P2e: `print("ANSWER STAGE FAILED #1 (%s)" % answer)` followed by `answer = answer_failure.TEXT_ASSERTION`. The backend half PASSES (correct fix). The page F2 FAILS: it counts one unclosed `(`, treats the `answer =` line as a keyword argument, and renders the old text.
Same with an unbalanced `(` in a log string (P2: `":("`).
Controls: without the paren the page defers with its diagnostic (correct). Replaying a81dc2e's page file on the P2e tree gives PASS, so this is new in 3803d8e.
main.py's own log lines use `(%s)` in strings, so this shape is plausible.

### N-6  NIT (FP, page only)  Page F2: the literal match ignores depth
P1: `log_it(\n    answer="clean"\n)` inside the block. The page takes `answer=` as a literal replacement and PASSES. The backend half correctly FAILS on the same tree, so the register is not fooled; only the page test alone is.

### N-7  NIT  `stripSlashComments` parity counts a `"` inside a single-quoted string
`const q = '"'; // {response.verified ? ( ✓ Verified Source` keeps the whole comment (checked in node). A badge order or a `.field` read hidden in such a comment would count. The reverse limit (a `//` in a single-quoted string is cut) is already stated.

## Judged OK
- Fail-closed for truth, iteration, `len`, `in`, `==`, hash, index, `int`, `float`: a block that uses a stand-in that way under `except Exception` fails with "could not run" (B1c).
- Enclosing ifs: an `if False:` wrapper, a `for`, `while`, nested def, `match` and `except` all fail or skip as documented. B5 shows only unreachability by an earlier `return` is missed.
- Delegation: `return _rl(request, exc)` and `return await _rl(...)` with the reworded text in the helper pass. A two-hop helper fails as the stated one-step limit. A handler-local text variable fails closed.
- `_rebound` catches double top-level assignment, `+=` and `global` declarations.
- The impure sibling (answer_status, a nested `import httpx`) falls back to literals, and the real-import path resolves `answer_failure.TEXT_*`.
- `EXPECTED_CHECKS` and the exit-2 paths work on both baselines.

No system Python was used: every Python run was the `.venv` interpreter or `uv run --no-project python`.

## Disposition (Lane A1, 2026-12-22 10:43 CST)

Recorded with the commit that answers it. Every mutant above was rebuilt from its description and replayed offline
on the new test files: 43 backend mutants (the reviewer's set, plus my variants and controls), 7 page mutants and
5 guard removals. The three round-7 sets were replayed as well. Their verdict lines match round 7, apart from the
two guard removals that a second layer now covers (see I-3 and N-7). Baselines are unchanged. This branch: backend
rc 1, 12/12 fail; page 3 pass, 7 fail. Stack copy: backend rc 1, 10/12 fail; page 5 pass, 5 fail.

- **I-1, fixed.** F8 now reads helper parameters by what is passed to them. A handler parameter with a literal
  default is that literal. A helper parameter is context only if the call passes it a context value. One literal
  makes it that literal. Anything else (a starred argument, an expression) makes the text unreadable, and F8
  fails. Both of the reviewer's mutants now fail F8, as do the same with the old text as a keyword argument or a
  helper default. Controls that pass: a reworded literal handed to a helper, a context value handed through, and a
  reworded default.
- **I-2, fixed in part.** A write to `answer` anywhere in `search` after the first block and outside the blocks now
  fails F2, naming the line ("main.py writes answer again at line(s) ..."). B3 fails. A write inside the block
  passes (control). **Stated, not fixed:** a `return` before the block (B5) still passes. F2 reads only the block
  and what comes after it. The check's detail now says so on every run: "bot's real answer after main.py's `if
  "Verification Failed"` block(s); a change elsewhere in search is not read here".
- **I-3, fixed except `hasattr`.** Every `except` handler in the block now first raises a stop that is not an
  `Exception`. So a bare `except`, `except BaseException` and an `except Exception` around a `TypeError` all fail
  with "could not run" (B1, B2). The stand-in also raises the stop on arithmetic and bitwise operators, `with` and
  `async with`, `await`, `next`, `complex`, `round`, and reading `__class__`, so `isinstance` stops the run
  (B9a, B11). `__format__` is left alone on purpose: a log f-string must still run, and the stand-in's printed
  marker still fails the check if it reaches the text. **Stated:** `hasattr(stand, "x")` is True and decides
  silently (B9b). Guard proof: with the stop made an `Exception` AND the handler rewrite removed, the swallowing
  `try` passes F2 again. With either one removed alone, it still fails.
- **I-4, fixed.** The sibling import runs under the same 5 s timer. Any `BaseException` that is not an `Exception`
  (including `SystemExit(0)` and the timeout) prints "REGISTER CANNOT RUN" and exits 2 (B7b, B7c, and a top-level
  loop, B7d). **Stated:** sibling module code does run (B7a's marker file appears). The import is real by design.
- **N-1, fixed.** An import alias counts as a binding, so a name imported and then rebound is not supplied (B8).
  Parameters and locals of `search` that share a supplied name are removed from what is supplied (B4). Controls
  pass: a plain import alias, and no shadow.
- **N-2, stated.** A `return` or `raise` in the block, and a fix outside the `if`, still fail. They fail with "could
  not run" or with the detail above, which now says what F2 reads. They no longer read as "the fault remains".
- **N-3, fixed.** `dict(...)`, `str(...)` and any `X.dumps(...)`/`X.loads(...)` read their arguments.
  `content=dict(detail=...)` and a `json.dumps` round trip with a reworded text now pass F8.
- **N-4, fixed.** Parts of `+` and of an f-string are joined with no separator, so the split old text fails F8.
  **Stated:** a case change ("Ten inquiries") and "sign in" still pass. F8 reads the two phrases, not their sense.
- **N-5, fixed.** The page strips Python strings and `#` comments before it counts brackets or matches `answer =`.
  P2, P2d and P2e now defer to the backend with the diagnostic, as the reviewer's control does.
- **N-6, fixed.** The page takes a literal replacement only at bracket depth 0. P1 (`answer="clean"` inside
  `log_it(...)`) fails on the page as it does on the backend.
- **N-7, fixed.** Double-quoted and template strings, and single-quoted strings in a code position, are masked before
  `//` is looked for. `const q = '"'; // ...` is cut at its comment. Across all of `frontend/src` on both trees,
  the new stripper changes no line the old one kept. Guard proof: with the masking AND the old quote-parity rule
  both removed, the reasoning-panel precondition fails again, as in round 7. With the masking alone removed, the
  old rule still holds.

**What this does NOT solve.** Every cold review of this register so far has found a shape that turns F2 or F8 green
without fixing what a visitor sees. This round closes the ones above and states the rest (a `return` before the
block, `hasattr`, the phrases' sense, two-hop helpers, sibling module code). A green F2 or F8 is therefore not, by
itself, proof of a fix. A fix is accepted on its green checks AND a cold review of the fix itself. The read-through
doc says so.
