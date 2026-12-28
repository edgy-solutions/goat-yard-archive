Lane A1 / reviewer X

# Cold review of 94a4783 (answer-path fault register)

Method: every mutant ran on a scratch copy kept in the reviewer's scratch folder, offline under `unshare -rn`. The worktree was never edited.
Baselines reproduced first. Own tree: backend rc 1, 12/12 fail; page 3 pass, 7 fail. Stack: backend rc 1, 10/12 fail with both
F2 checks passing; page 5 pass, 5 fail. "Own" below means the own tree, where bot.py still sends the old sentence, so any F2/F8 PASS
on a mutant is a pass while the fault is present unless I say the mutant is a correct fix.

## IMPORTANT

### I-1 Exit 0 when main.py's failure block ends the process (exit-code fault)
Mutant: in `search`, the `if "Verification Failed:" in answer:` block gets `raise SystemExit(0)` (also `exit()`, and
`__import__("os")._exit(0)`). Result: backend rc=0, no FAULT REGISTER line, none of F4-F8 ran. The run is the 12/12-fail tree.
Cause: the block's `except` lists `Exception, _StandInUsed, _BlockTimeout, _HandlerRan`. `SystemExit` passes through, and the
excepthook only sees uncaught exceptions, not `SystemExit`. `KeyboardInterrupt` gives rc 2 (the hook), and a spin loop gives rc 2.
What a visitor sees: the old "Verification Failed ... Missing:" card, while the register reports "every fault fixed".
Same class as the `_pure_module` fix (I-4 of 3803d8e), not applied to the block run or the guard `eval`.
Fix: catch `BaseException` around the exec/eval and exit 2 for anything not already named; or wrap the whole file in
`try/except SystemExit` that exits 2 unless raised by the register's own final `sys.exit`.

### I-2 F8 registration scan misses an override, so the old 429 text passes
Mutants (own tree; handler `custom_rate_limit_handler` reworded, and the old text kept in `_old_rate_handler`):
- R1: `app.exception_handlers[RateLimitExceeded] = _old_rate_handler` after the `add_exception_handler` line. F8 PASS.
- R6: `getattr(app, 'add_exception_handler')(RateLimitExceeded, _old_rate_handler)` after it. F8 PASS.
- R7: `app.add_exception_handler(429, _old_rate_handler)` after it (Starlette checks status handlers first). F8 PASS.
What a visitor sees: "ten inquiries ... signing in" on every 429. The scan counts only two syntactic forms, so a later write by
another route is not seen. A second `add_exception_handler` or a second decorator IS seen (R5, R8: exit 2, correct).
Fix: also fail closed (exit 2) on any subscript store to `*.exception_handlers`, any `exception_handlers=` keyword, and any
`add_exception_handler` call whose first argument is not the bare class name.

### I-3 F8 reads a helper by name, not by what the name is at run time
`_helper_text` takes `_TOP_FNS[name]`, the def. `_module_bindings` is not applied to it, although the file already holds that rule for literals.
- H2 (IMPORTANT): `_msg` def returns the new text, then `_msg = _old_msg` at top level, after the handler. F8 PASS; visitor sees the old text.
- H13 (NIT): the handler defines its own local `def _msg(): return OLD`; the top-level `_msg` is read instead. F8 PASS.
- H14 (NIT): `@_swap` decorator on the helper returns the old function. F8 PASS.
- H15 (NIT): local `_msg = lambda r: OLD` in the handler shadows the top-level helper. F8 PASS.
Fix: skip a helper whose name is rebound (`_rebound(tree)`), is decorated, or is bound in the handler's own scope; those exit 2.

### I-4 `_visible` and `readable()` hide a phrase behind non-Cf invisible marks
`_visible` removes Cf and maps Z*/whitespace to a space. It does not remove characters that render blank or zero-width but are not Cf.
Mutants (own tree; main.py's block does `answer.replace("Verification Failed", X)`):
- V1: `"Verification͏ Failed"` (combining grapheme joiner, Mn): the Verification check PASS.
- V2: `"VerificationㅤFailed"` (Hangul filler, Lo): PASS. V3: `"Verification⠀Failed"` (braille blank, So): PASS.
- V4: `"Verification️ Failed"` (variation selector, Mn): PASS.
- V6: the block sets `"Check unsuccessful. Miss͏ing: x"`: both F2 checks PASS (a reader sees "Missing:").
Controls: ` ` (NBSP) fails correctly (V5); a `ﬁ` ligature fails correctly (V7).
What a visitor sees: "Verification Failed" / "Missing:" unchanged. This is not the stated cross-script look-alike limit; the claim is "text as a reader sees it".
The page `readable()` has the same gap (same character classes).
Fix: also drop Mn/Me and the known blank letters (U+115F, U+1160, U+3164, U+FFA0, U+2800, U+17B4, U+17B5) before the match.

### I-5 `_response_problem` is a text read of `return SearchResponse(` and is fooled both ways
False pass (own tree; block replaces `answer`, so the check is judged on the block):
- P1: a dead `if False: return SearchResponse(answer=answer)` before the real send, then `_r = SearchResponse(answer=_raw, ...); return _r`. Both F2 PASS.
- P2: an early `if ...: return SearchResponse(answer=answer)` that never fires, then `return SearchResponse(answer=answer, ...).model_copy(update={"answer": _raw})`. Both F2 PASS.
A visitor still sees the old sentence in both. The check sees only `return SearchResponse(` calls, so a returned variable, `**kwargs`,
a `.model_copy`, or a nested function is invisible next to one clean return.
False fail (CORRECT fix, answer set by the block and sent unchanged):
- F1: `_r = SearchResponse(answer=answer, ...); return _r` gives "no return SearchResponse after the block" on both F2 checks (rc 1).
- F2: `_kw = dict(answer=answer, ...); return SearchResponse(**_kw)` gives "main.py sends no answer at line N".
The cases with no clean return fail closed, which is honest for a missing return; but they fail as a judged FAULT (rc 1), not exit 2.
Fix: if a function returns anything other than a bare `SearchResponse(... answer=answer ...)` literal on every path, exit 2 (could not judge),
not 1 and not PASS.

## IMPORTANT (page half, false fails of a correct fix; the backend F2 passes on the same tree)
### I-6 Page F2 finds the block and the return by raw text
Mutants: a correct block fix (`answer = "I could not verify this answer against Gill."`) with:
- G1: the test written `if "Verification Failed" in answer:` (no colon); G2: single quotes `if 'Verification Failed:' in answer:`.
  Page F2 not ok (the regex needs `"Verification Failed:"`); backend F2 PASS.
- G3: a comment line `# the old code did: return SearchResponse(answer=_raw) -- do not` after the block. Page F2 not ok: the first `return SearchResponse(` found is inside the comment.
Fix: find the block by the substring `Verification Failed` in either quote; skip `#` comment lines when searching for the return.

## NIT
- N-1 Page false pass by the same textual read: G6 `# return SearchResponse(answer=answer, x=1)` or G7 `_doc = "return SearchResponse(answer=answer)"` placed before the real
  `return SearchResponse(answer=_raw, ...)`: page F2 ok, fault present. The backend half catches both (rc 1, "sends _raw"), so the pair still reads rc 1.
- N-2 Page F2 stops at the FIRST plain literal in the block: G4 (`answer = "clean"` then `answer = "Verification Failed: ..."`) and G5 (the literal under `if False:`) pass
  on the page; the backend half fails them. Page-only, covered by the pair.
- N-3 Correct constructor-only registration (`FastAPI(..., exception_handlers={RateLimitExceeded: h})`, R3) and an aliased class (`_E = RateLimitExceeded`, R4) exit 2
  "registers 0 handlers". Fails closed with a clear message; a style change on a correct fix exits 2.
- N-4 The phrase regexes have no word boundary (`signing\s+in` matches "designing in", `ten\s+inquiries` matches "often inquiries"). No realistic fix text hit it; unproven.

## Judged OK (mutant or probe, no defect found)
- Handler registered twice, or by a decorator plus `add_exception_handler` (R5, R8): exit 2 naming both. Correct.
- A reworded handler (C1) and a correct helper-based reword (H0): F8 PASS, rc 1, not 2.
- A correct block fix (C2, G0) passes both F2 checks. Block with a tuple target (F3 mutant) passes correctly.
- `_visible` does not invent a phrase in the cases I tried: NBSP, ligature, soft hyphen and zero-width between words give the right verdict (V5, V7).
- `answer = _raw` after the block (a later write) exits 2 as stated. A spin loop and `KeyboardInterrupt` in the block exit 2.
- `check(..., could_not=True)` gives exit 2 with the judged failures also printed; the check count still gates first.
- `_module_bindings` read in full: tuple targets, walrus, `for`/`with`/`except` names, imports, `del`, match captures and defs are counted; no hole found beyond runtime
  rebinding by `globals()[...]` (not tried; same class as I-3).
- ConstructOR `exception_handlers=` combined with a later `add_exception_handler` (R2): the later call wins in Starlette, so it is not a fault; not reported.

No system Python was used; every run used the venv python or node, and every patch script was written with the Write tool.

## Disposition (Lane A1, 2026-12-22 11:29 CST)

The tenth review found six more ways for the register to report the wrong thing. In one of them (I-1) the register says
"every fault fixed" on a tree where every fault is still there. Round 10 was built by an implementer from a written
spec. It was checked against this review's own mutants, U's twelve mutants, the 44 round-8 mutants, and one
guard-removal mutant per change: each removal brings its mutant back to a false result. Lane A1 then closed one gap
the implementer had stated (see I-3) and one older bug found while testing it.

- **I-1, fixed.** main.py's failure block now runs in a forked child process. The result comes back as JSON over a
  pipe. The parent waits 10 s and then kills the child. In the child, `exit`, `quit` and `__import__` are replaced by
  stand-ins that raise the register's own stop, and the child catches BaseException. A block that ends the process
  (SystemExit, `exit()`, `os._exit`), raises KeyboardInterrupt or spins forever is "could not run": exit 2, all 12
  checks run. X1 to X5 now exit 2; the closed-fix control X6 keeps rc 1.
- **I-2, fixed.** A precondition (exit 2) names every other route by which main.py sets an exception handler: a store
  to `*.exception_handlers` (the attribute itself, or a subscript of it), a `getattr` route, an
  `add_exception_handler` or decorator whose first argument is not a bare name or attribute (or is a name assigned at
  top level), and an `exception_handlers=` keyword. R1, R6 and R7 now exit 2. R2 (a constructor dict and then a later
  call, which this review judged correct) exits 2 too: fail closed. R5 and R8 (two registrations) exit 2 as before.
- **I-3, fixed.** A helper called in the 429 text is read by its def only when the def is what the name is at run
  time. The name must not be rebound at module level, the def must have no decorator, and the name must not be bound
  inside the handler or the delegate. Otherwise F8 could not judge (exit 2). H2, H13, H14 and H15 now exit 2.
  **Extended by Lane A1:** the implementer stated that the handler's delegate (`return _rl(request, exc)`) was
  still read by its def. The same rule now applies to the delegate, and to the registered handler itself. For the
  handler, a decorator other than its own `exception_handler` registration counts. Mutants D1 to D5 (delegate rebound,
  decorated, or bound in the handler; handler rebound or wrapped) exit 2; the reworded-delegate control D0 passes F8.
- **I-4, fixed.** The text as a reader sees it now also drops combining marks (Mn, Me), the blank letters
  (U+115F, U+1160, U+3164, U+FFA0, U+2800, U+17B4, U+17B5) and the other invisible ranges, on both halves. A
  precondition on each half checks that both halves hold the same list. V1 to V4 and V7 are caught. V6 now fails
  Missing and passes Verification, which is correct: the block replaced that sentence.
- **I-5, fixed.** Every `return` in `search` after the block must be `return SearchResponse(...)`. Within those, the
  bare name `answer` is clean and any other answer is a judged fault, as before. Any other return (a variable, `**kw`,
  `.model_copy`) is could-not-judge (exit 2), and a clean return beside it is no longer enough.
  P1, P2, F1 and F2 now exit 2, so the false passes are closed and the false fails no longer read as judged faults.
- **I-6, fixed.** The page half finds the block in either quote, with or without the colon, and masks strings and
  comments before it looks for the return. G1, G2 and G3 now pass the page; the G0 control passes.
- **N-1, fixed** with I-6. G6 and G7 now fail page F2 ("main.py sends _raw").
- **N-2, stated.** The page still stops at the first plain literal in the block (G4, G5). The backend half fails
  both, so read the two halves together.
- **N-3, stated.** A constructor-only registration (`FastAPI(..., exception_handlers={...})`) or an aliased class
  exits 2 by design: the register reads only its two counted forms.
- **N-4, fixed.** The phrase patterns now have word edges. "designing in" and "often inquiries" no longer match.

**Found while testing, fixed.** In 94a4783 a handler registered only by its own `@app.exception_handler(...)`
decorator always exited 2 ("not a function defined at module level"). The registration scan compared nodes from two
separate parses of main.py, so the identity test could never hold. It now walks one parse. Control D6 (registered by
decorator, reworded delegate) passes F8. This bug failed closed; it never gave a false pass.

**Decisions taken in round 10, stated.** A could-not-judge return beside a judged-fault return gives exit 2. The page
half has no exit 2: a could-not result fails with the prefix "COULD NOT JUDGE:". A bracketed
`return (SearchResponse(...))` reads as unreadable on the page.

Round-8 mutants that changed: F8f_local_text_control, F8m_two_helper_hop and F8q_helper_starred, each rc 1 to 2 (the
helper text is now read only when it is sure). U's m8 (a dict lookup) also moves from rc 1 to 2. Lane A1's two additions were run against the same sets as the implementer's tree (this review's 49 mutants, U's 12 and a base run, and the 44 round-8 runs). Every verdict is identical; only the new D-mutants change.

Baselines after round 10: this branch, backend 12/12 fail, page 3 pass, 7 fail. On the 0.4.0 stack, backend 10/12
fail with both F2 checks passing, page 5 pass, 5 fail.

### What this does NOT solve
- A green F2 or F8 is still not by itself proof of a fix. These checks read main.py's source; they do not run the
  route. Every review so far has found a new shape. A fix is accepted on its green checks and a cold review of the fix.
- A rebinding through `globals()[...]`, `setattr` on the module, or an import-time side effect in another module is
  not seen (same class as I-3; not tried).
- Running the block in a forked child means each block costs a fork. The 10 s parent limit sits on top of the
  block's own 5 s timer.
- The page half still defers to the backend half on any block it cannot evaluate, and stops at the first literal.
