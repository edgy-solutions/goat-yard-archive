Lane A1 / reviewer AF

# Cold review of 62e2509 (answer-path fault register)

Scope: `backend/test_answer_path_faults.py` at 62e2509 (the page test is unchanged; I only re-ran it).
All runs offline under `unshare -rn`, on scratch copies in the reviewer's scratch folder. The worktree was not edited.

## Baselines (reproduced first)
- Own tree: backend rc 1, 12/12 fail; page 3 pass, 7 fail.
- Stack copy: backend rc 1, 10/12 fail (both F2 pass); page 5 pass, 5 fail.

## Method
Mutants rewrite the stack copy's `main.py` (F2 already fixed, so only F8 is in play). Each one registers a
reworded `fixed_handler` for `RateLimitExceeded`. The control `m0` (only that) gives
`PASS  F8 ...`, rc 1. Each mutant then tries to put the OLD text back at run time by a route that
the register should refuse. A false pass is `PASS F8` with rc 1.

## Findings

### F-1 IMPORTANT (false pass): the bare-reference rule is closed for the NAME `setattr` only
The commit closes `_sa = setattr; _sa(h, "__code__", old.__code__)`. The same swap, spelled so that no
`ast.Name` Load of globals/vars/setattr/exec/eval appears, still passes F8. `_DYNAMIC_CALLS` is matched only on a
Name load, or on an Attribute that is the func of a Call.
- m17: `from builtins import setattr as _sa` then `_sa(fixed_handler, '__code__', custom_rate_limit_handler.__code__)`.
  Result: rc 1, `PASS  F8: the 429 text varies ...`. (An import alias is not a Name load.)
- m1: `import builtins; _sa = builtins.setattr; _sa(...)`. Result: rc 1, F8 PASS. (An Attribute reference that is not called.)
- m18: `import builtins as _b; _sa = _b.setattr; _sa(...)`. Result: rc 1, F8 PASS.
- m2: `_sa = getattr(builtins, 'setattr')`. Result: rc 1, F8 PASS. (`getattr` is not on the list.)
- m3: `object.__setattr__(fixed_handler, '__code__', ...)`. Result: rc 1, F8 PASS.
- m4: `fixed_handler.__setattr__('__code__', ...)`. Result: rc 1, F8 PASS. (`__setattr__` is neither listed nor
  recorded in `_TOUCHED`; only `setattr(Name, ...)` and Attribute stores are.)
Run-time meaning checked with a stand-alone script (m1, m3, m4): after the swap the handler returns the old text
("OLD signing in ten inquiries").
What a visitor would see: the old text, to everyone, while the register says F8 is fixed.
Why IMPORTANT and not "attack code": it is the sibling of the hole this commit says it closed, spelled one step
differently. Fix direction: count an `ast.alias` named like one of the five, any Attribute load of those five
names, `__setattr__`, and `getattr`, or count `import builtins` / `from builtins import` as unsure.

### F-2 NIT (false pass): the builtin-exception-class allowance ignores an edit of `builtins`
The allowance tests "name not in `_all_bindings`". An attribute or item store on the builtins module is not a
binding, so a builtin class name can be made a status code and still pass.
- m5: `import builtins; builtins.ValueError = 429; app.add_exception_handler(ValueError, custom_rate_limit_handler)`.
  Result: rc 1, F8 PASS.
- m6 `__builtins__.ValueError = 429`, m7 `sys.modules['builtins'].ValueError = 429`,
  m20 `builtins.__dict__['ValueError'] = 429`, m22 `builtins.Exception = 429`,
  m23 `import builtins as _bi; _bi.ValueError = 429`: each rc 1, F8 PASS.
Run-time check (stand-alone, real Starlette, `builtins.BufferError = 429; add_exception_handler(BufferError, old_h)`):
a 429 HTTPException is answered with the old text. (With `ValueError` itself, other libraries' `except ValueError`
clauses break, which is why a real fix would never do this; hence NIT.)
Fix direction: exit 2 on any store whose root is `builtins`/`__builtins__`, or on `import builtins`.

### F-3 NIT (false exit 2): two plain dotted imports of one root refuse a dotted class registration
m11: `import starlette.exceptions` and `import starlette.status`, then
`app.add_exception_handler(starlette.exceptions.HTTPException, fixed_handler)`. Result: rc 2,
`PRECONDITION FAILED: main.py sets exception handlers only by the two routes this file reads`.
`_all_bindings` records the root `starlette` twice (["import","import"]), so "exactly once" fails.
Covered by the words "bound exactly once", but a second submodule import of the same package is common. The single
dotted import (m10) is accepted. A visitor sees nothing; a correct fix would be told to rewrite its imports.

## Looked at and OK
- fd choice, stack copy, `ulimit -n` sweep: 12 -> rc 2 with the new message ("no free file descriptor in 3..11 below the
  open-file soft limit (12) ... raise `ulimit -n`", F2 x2 only, rc 2); 16, 24, 32, 48, 64, 100, 128, 200, 256, 263, 264, 265,
  300, 512, 999, 1000, 1001, 1024, 4096 all rc 1 with 10 fails (the baseline). 3, 5, 8 exit 2 with a crash (the interpreter
  or the unshare shell cannot start: not the register's fault). 1048576 could not be set here (hard limit).
- RLIM_INFINITY: read by the code path (-1 -> 200..999); not run (no hard-unlimited here). A hard limit below the soft one cannot
  exist (setrlimit refuses). With many fds open in 200..999 the 200 tries could miss; only a machine holding about 800
  open fds would see status 4, and that ends in exit 2 with the named range, never a pass.
- Status 3 / 4: both are read only on "exited with status N"; a result needs the nonce JSON AND status 0. A block that ends the
  child with 3 or 4 gives exit 2, never 0 or a changed judged verdict. (The status-4 text is checked before the nonce, so a
  block that reaches `os._exit(4)` gets the fd message; attack code only, exit 2 either way.)
- Shape allow-list, controls: `http.HTTPStatus.TOO_MANY_REQUESTS.value` (m19) refused rc 2; a locally defined class (m14) rc 2
  (by the stated rule); `class ValueError` (m8) rc 2.
- Shape allow-list, accepted correct fixes: `HTTPException` already imported once (m21b), `Exception` (m24), keyword
  `exc_class_or_status_code=KeyError, handler=...` (m25), `from fastapi.exceptions import RequestValidationError` (m12),
  `import starlette.exceptions` + dotted class (m10), `slowapi.errors.RateLimitExceeded` as the registered class (m13),
  `http.HTTPStatus` (the enum CLASS, not a member; m26), `@app.exception_handler(ValueError)` (m27): all rc 1, F8 PASS.
- I found no plausible fix SHAPE whose first argument is allowed by the allow-list and is 429 at run time: Name needs a
  CapWords plain from-import (stated limit), Attribute needs a CapWords last part; the usual spellings of 429 all
  contain `_` or capitals only, or are lower-case or calls, and exit 2.
- Rebind of a builtin class name by assignment, import-as, parameter, class, global, `del`, `with`/`for` target, walrus,
  except or match name: all land in `_all_bindings` as "other", so refused. A star import is refused by its own route.
  `from M import ValueError` (m9) passes F8 as the stated "class-shaped name imported" limit.
- Bare-reference rule, false exit 2: a parameter or local read named `vars` (m15) exits 2 with the F8 message "main.py
  uses vars (this file reads names, not what they are bound to ...)". That is the rule's words ("a bare Name load"), so
  not a new fault; the message is accurate. A keyword argument `eval=`, a Store of such a name, a string, and a non-call
  attribute `x.vars` do not count (which is F-1's gap, in the other direction).

## Not re-reported
The stated limits in the brief (attack through `__globals__` or frames, a class-shaped name holding 429, alias exits 2,
status-429 registration exits 2, and the rest of that list).

No system Python was used (the worktree's .venv python and `uv`-managed paths only) and nothing was deleted outside the
reviewer's own throwaway folders; no `rm` was run.

## Disposition (Lane A1, 2026-12-22 13:16 CST)

The thirteenth review found one way the register passes F8 when it should not (F-1). The round-12 rule against
swapping a handler's code was closed only for the bare name `setattr`; the same swap spelled another way passed. It
also found a smaller false pass (F-2) and a false exit 2 (F-3). Lane A1 reran all of the reviewer's mutants on a
round-13 copy, together with six of its own (n1-n6). Round 13 was written by Lane A1; this commit gets its own cold
review.

- **F-1, fixed.** The reviewer listed six routes to the swap. Lane A1 did not add them one at a time. Every def the
  register reads is now marked unsure (F8 exits 2) when main.py contains any of these:
  - an attribute named `setattr`, `eval`, `exec`, `globals` or `vars`, called or not;
  - an attribute that reaches the inside of a function or module: `__setattr__`, `__delattr__`, `__getattribute__`,
    `__code__`, `__dict__`, `__globals__`, `__builtins__`, `__closure__`, `__defaults__` or `__kwdefaults__`;
  - `import builtins`, `from builtins import ...`, or an import of one of the five dynamic names;
  - the names `__builtins__` or `__import__`;
  - a string equal to one of those names or to "builtins".

  The F8 message names each reason. All six of the reviewer's mutants (m1, m2, m3, m4, m17, m18) now exit 2. So
  does `importlib.import_module('builtins')` (n1, through the string). So does a run-time name built from pieces
  passed to `__import__` (n3, through the name `__import__`). A bare read of `__code__` with no swap (n2) also exits
  2. That is stricter than it needs to be; no fix needs to touch `__code__`.
  **Stated:** a name built from pieces and reached without `__import__`, `getattr` on a string, or any of the
  attributes above is not seen. For example, `"set" + "attr"` looked up through a dict that main.py was handed by
  another module. That is code written to attack this file.
- **F-2, fixed** by the same rule. Each of the reviewer's edits of the builtins module (m5, m6, m7, m20, m22, m23)
  now exits 2. The reason is `import builtins`, the name `__builtins__`, the string 'builtins' or `.__dict__`.
- **F-3, fixed.** A dotted root is now accepted when every binding of it is a plain `import` statement, not only
  when there is exactly one. m11 (`import starlette.exceptions` plus `import starlette.status`) now passes F8. A
  root that is also bound some other way still exits 2 (n5: `starlette = 429` before the import). An `import a.b as
  c` binds `c`, not `a`, so it does not count for `a` (n4 passes F8; that is also what Python does at run time).
- **Unchanged and expected.** m9 (the round-12 stated limit, a class-shaped name holding a status code) still passes
  F8. m21 (a second `from M import HTTPException` under another name) still exits 2, by the round-12 rule. m8, m14,
  m15 and m19 exit 2 as before. m0, m10, m12, m13, m21b, m24, m25, m26, m27, n4 and n6 pass F8, as a correct fix
  should.
- **Baselines on round 13.** The register's own tree: backend rc 1 with 12 of 12 fail; page 3 pass, 7 fail. The
  0.4.0 stack: rc 1 with 10 of 12 fail; page 5 pass, 5 fail. Neither changed from round 12.
- **Regression.** Helper X's six mutant sets, helper U's 13 mutant trees and the round-8 suite (20 logs) were rerun on round 13 and compared with the earlier recorded run: `files compared: 20 differing: 1`. The one difference is X's X5, whose block calls `__import__`. Its F8 is now also unsure, so the summary says 3 checks could not run instead of 2. The exit code is 2 both times. This is the new rule working as written.
- **Mutants from earlier rounds.** The 36 mutants of the round-12 mutant script were rerun on round 13. The 20 that have a round-12 log were compared line by line: with the F8 reason text set aside, `files compared: 20 differing: 0`. Five F8 reasons now name more routes (codeswap, m_ref and setattr_swap add `.__code__`), or say "attribute" where they said "method". The other 16 have no round-12 log to compare with; on round 13 they gave exit 1: blk_guard, blk_ok, deco, deco_before_app, delegate, delegate_ok_text, middleware; exit 2: alias_import, blk_ret, forloop, kbint, kwhandler, namedexpr_dec, rebind_after, spin, star. Among the 20, fixed and status404 exit 1 with F8 passing, as a correct fix should. The m7 delegate set gives D0 and D6 exit 1, D1-D5 exit 2, as before. The open-file code did not change in round 13, so the ulimit runs were not repeated.
- **no-saved-secrets** on a copy of the changed files: rc 0 ("no saved Secret").
