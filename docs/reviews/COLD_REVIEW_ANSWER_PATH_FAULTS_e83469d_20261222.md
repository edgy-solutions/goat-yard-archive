Lane A1 / reviewer AB
# Cold review of e83469d (answer-path fault register)

Baselines reproduced on the own tree: backend rc 1 (12/12 fail), page 3 pass / 7 fail. Every mutant below was run on a
fresh copy in the reviewer's scratch folder; the worktree was not edited. "Fixed" base = main.py's 429 handler changed to
an f-string with `{exc.detail}` and "Sign in" (F8 passes, rc 1 because F4-F7 remain), unless a row says otherwise.

## Findings

### I-1 IMPORTANT. A route to a second RateLimitExceeded handler that the precondition does not name (false pass, F8)
The first-argument test only flags a non-Name/Attribute, or a Name assigned by `=` at top level (`_assigned_at_top`
does not count imports, `for` targets or `with` targets). Calls through a Name (`_add(...)`) are not seen at all, because
`fname` is then "_add". Each mutant keeps the fixed handler registered once and re-registers the OLD text after it.
- Mutant `partial`: `_add = app.add_exception_handler` then `_add(RateLimitExceeded, _old_h)`. Result: rc 1, F8 PASS.
- Mutant `forloop`: `for _e in (RateLimitExceeded,): app.add_exception_handler(_e, _old_h)`. Result: rc 1, F8 PASS.
- Mutant `alias_import`: `from slowapi.errors import RateLimitExceeded as _RLE` then `app.add_exception_handler(_RLE, _old_h)`.
  Result: rc 1, F8 PASS.
Visitor sees: the second registration wins, so a rate-limited visitor still gets "ten inquiries ... signing in" for everyone.
Same class as I-2 of 94a4783, a different spelling. Suggested fix: flag any call whose `.func` is a Name that was bound
to `<x>.add_exception_handler`, and any first argument that is a Name other than the literal `RateLimitExceeded` (so any
other name, not only assigned ones, exits 2).

### I-2 IMPORTANT. `_def_unsure` is passed while the def read is not what runs (false pass, F8)
`_rebound` skips `from m import *`, and does not see attribute stores on the function object.
- Mutant `star`: handler def is the fixed one, then `from .shadow import *` after the registration, where shadow.py
  defines `custom_rate_limit_handler` with the old text. Result: rc 1, F8 PASS (the name is now the shadow's function).
- Mutant `codeswap`: `custom_rate_limit_handler.__code__ = _old_h.__code__` after the registration. Result: rc 1, F8 PASS.
Visitor sees: the old 429 text. `star` is a plain static form, not a runtime trick; it belongs with the shown rebinding
rules. Fix: a star import in main.py makes every module-level name unsure (exit 2); an attribute store on a read def's
name is a rebinding.
Checked and held: `if True: custom_rate_limit_handler = _old_h` gives F8 FAIL as could-not (exit 2); a decorator-registered
handler (`deco`), a delegate with a helper (`delegate`) and a delegate that builds the text (`delegate_ok_text`) all pass F8 correctly.

### I-3 IMPORTANT. The forked child can report a result the block did not produce (false pass, F2)
The block runs with the real `open` and sees the inherited pipe fd. The child writes its own JSON after the block; if the
block has written a complete result to the write end and its file object has been collected (which closes the fd), the
child's own write raises and is swallowed (`except BaseException: pass`), the child exits 0, and the parent reads only the
block's JSON. No `done` nonce is checked.
- Mutant `forge`: the block adds `open(11, "w").write('{"done": true, "ok": true, "value": ["clean", null]}')` (11 is the
  write fd printed from `_in_child` in this environment; other fd numbers did nothing). Result: both F2 checks PASS
  (rc 1 from the other checks), though bot's answer is unchanged "Verification Failed: ...". Without hardcoding, a block
  needs a try/except to scan, and `_no_swallow` turns that into could-not, so only a hard-coded fd gets through.
Visitor sees: the old sentence. Needs a block written to do it, so it is hostile code, but this commit's stated goal is to
stop exactly that. Fix: the child keeps a random token in a local the block cannot name and the parent requires it in the
JSON; or the child dup2()s the pipe to a high fd and closes the low one after the block, before writing.
Held: `finally: continue` spin is killed at 10 s (exit 2, "overran 10 s"); `raise KeyboardInterrupt` gives could-not
(exit 2); a block that prints JSON to stdout is not read (the pipe is the only channel; stdout is also not flushed on
`os._exit`, so such prints vanish).

### N-1 NIT. A correct fix with `return` inside the failure block exits 2 with a misleading message (false exit 2)
Mutant `blk_ret`: block becomes `verified = False; return SearchResponse(answer="I could not verify ...", ...)`.
Result: backend rc 2, F2 x2 "could not run here: SyntaxError: 'return' outside function"; page F2 not ok. The register
only compiles the block as module code, and `_response_problem` reads returns only after the block's last line.
Visitor sees the fix working; the register never turns green. (Compare the stated "a `return` before the block".)
Control `blk_ok` (`answer = "..."` inside the block): both F2 PASS, page F2 ok. `blk_guard` also passes.

### N-2 NIT. Any `exception_handler(<non-name>)` registration for another class exits 2
`@app.exception_handler(404)` or `add_exception_handler(404, h)` unrelated to the rate limit exits 2 on the "first
argument is not a bare class name" rule (by construction; the doc names the routes, but not that an unrelated handler
blocks the register for good).

### N-3 NIT. Word edges and `_visible`
Backend and page ranges agree (page uses Default_Ignorable_Code_Point plus the 5 blank letters and U+2800; the
precondition holds). `\b` cannot hide a real phrase in text a fix would write (a phrase glued to a letter or digit,
such as "XVerification Failed", reads as not found; in a browser it would still contain the words). Cc controls other
than whitespace (for example U+0000, U+007F) are not dropped on either side; a fix that splits the phrase with one is
not proven to display invisibly, so not claimed.

## OK (tried, held)
- Block exit/quit/import stand-ins; SystemExit, KeyboardInterrupt, spin, SIGKILL after 10 s: all exit 2 with the cause named.
- A deliberate write of a bad result to stdout, or a close of the pipe with no write, gives could-not (not a pass).
- Registration count: second `add_exception_handler(RateLimitExceeded, ...)` by keyword gives exit 2 (2 handlers);
  `.exception_handlers.update(...)` gives exit 2 (named).
- Decorator registration (`@app.exception_handler(RateLimitExceeded)`) now reads: F8 PASS on the fixed text, rc 1.
- Rebinding by an `if`-nested assignment gives exit 2 with the "may not be what runs" message.
- Exit-code table in the final block: count moved, could-not, failures, success all map as documented.
- Page F2: single or double quote, with or without the colon, masked strings; `blk_ok` page PASS.

## Already stated, not re-reported
A return-site fix (`return SearchResponse(answer=_clean(answer), ...)`) reads as a judged fault by design (read-through
line 137).

No system Python was used: every run used the named .venv python, and node for the page.

## Disposition (Lane A1, 2026-12-22 12:15 CST)

The eleventh review found three more ways for the register to report a fault as fixed when it is not, and three
smaller faults. In one of them (I-3) code placed in main.py's failure block wrote a forged "clean" result into the
register's own pipe, and both F2 checks passed. Lane A1 reproduced that forge on a clean copy before acting on it.
Round 11 was built by an implementer from a written spec. Lane A1 reviewed the diff and decided the one open
question (R7, below). It then reran the baselines, the forge and the 429 mutants on its own copies.

- **I-1, fixed.** Registration is now an allow-list. Two forms are counted: a top-level call statement
  `X.add_exception_handler(...)`, and a decorator `@X.exception_handler(...)` on a top-level def. Any other mention of
  those attribute names exits 2: a stored alias, a `functools.partial`, a registration inside a loop or an `if`.
  So does a star import, and so does RateLimitExceeded bound any way but one plain `from M import RateLimitExceeded`.
  The first argument of a counted form may be the class, an int status code, a name bound exactly once by a plain
  `from M import Name`, or an attribute whose root is a plain import; anything else exits 2. The `partial`, `forloop`
  and `alias_import` mutants now exit 2.
- **I-2, fixed.** A def is also unsure (F8 could not judge, exit 2) when main.py stores an attribute on its name, deletes
  it, or passes it to `setattr`. Every read def is unsure when main.py calls `globals`, `vars`, `setattr`, `exec` or
  `eval` at all. The `star` mutant now exits 2 through I-1, and `codeswap` exits 2 here. So do two more mutants built
  for this round, `setattr_swap` and `globals_swap`.
- **I-3, fixed and bounded.** The child moves the pipe's write end to a random fd in 200..999 before the block runs. It
  keeps that number in a local, and ends with status 3 if the pipe's inode changed or its own write failed. The parent
  keeps a random nonce in a local. It accepts only a child that ends with status 0 and leaves exactly one JSON object on
  the pipe, holding the nonce and `done: true`. The block can no longer call `open`, `compile`, `exec`, `eval`,
  `globals`, `vars`, `breakpoint`, `input` or `setattr`. The forge and two variants now exit 2 with F2 not passing.
  One variant wrote to the fd the debug copy printed; the other added a second write with a guessed nonce.
  **Stated:** the register defends against the shapes of a fix, not against code written to attack it. A block that
  reaches the register's own objects, for example through a stand-in's `__globals__`, can still forge a result. A green
  F2 or F8 still needs a review of the fix.
- **R7, decided by Lane A1 (new in this round).** Under the N-2 rule below, an int registration was ignored, so
  `add_exception_handler(429, <old handler>)` after the fixed class handler made F8 pass. Starlette looks up a
  status-code handler before a class handler when the exception is an HTTPException. Whether slowapi 0.1.9's
  RateLimitExceeded is one cannot be checked offline here. So these all exit 2: the int 429; a name or attribute whose
  last part has no lower-case letter (a constant such as `HTTP_429_TOO_MANY_REQUESTS`, imported or by attribute); and
  `@app.exception_handler(429)`. Four mutants (s429, s429name, s429attr, s429deco) exit 2.
- **N-1, stated with a better message.** A `return` inside the failure block still exits 2, because the block runs as
  module code. The message now says so.
- **N-2, fixed.** An int status code other than 429 (for example 404) is ignored. The `status404` control gives the
  same result as the fixed tree.
- **N-3, no change.** Word edges are as intended. Cc controls are not dropped: this is stated, not changed.

Checks run on round 11:
- Baselines: own tree backend rc 1, 12/12 fail, page 3 pass / 7 fail. Stack: backend rc 1, 10 fail with both F2
  passing, page 5 / 5.
- Guards: removing each new guard brings its mutant back.
- Regression: 20 of 20 round-10 comparison files identical by verdict lines (X's m1-m6, U's 13 trees, the 44 round-8 mutants); the 7 m7 mutants keep their verdicts. R7 is back to exit 2.
- no-saved-secrets on the changed file: rc 0.
