Lane A1 / reviewer AH
# Cold review of 5aa4b1d (answer-path fault register)

Baselines reproduced. Own tree: backend rc 1, 12/12 fail; page 3 pass, 7 fail. Stack: backend rc 1, 10/12 fail, F2 pair passing; page 5 pass, 5 fail.
Method: each mutant is a scratch copy of backend/ (other top-level entries symlinked) with a fixed (reworded) handler plus the edit named. "F8 PASS, rc 1" means F8 passed and the other 11 checks still fail, so the file exits 1. Runtime effect of the swap routes was proved on a stand-alone module, run with the .venv python.

## Findings

### AH-1 IMPORTANT, false pass: module-namespace writes by routes the scan does not list
The scan lists `globals`/`vars` but not their siblings. Each mutant keeps a fixed `custom_rate_limit_handler` def, defines an unregistered `_old_h` with the old text, and writes `_old_h` over the handler name just before `app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler)`:
- L1: `locals()['custom_rate_limit_handler'] = _old_h` (at module level `locals()` is the module dict).
- G1: `sys._getframe().f_globals['custom_rate_limit_handler'] = _old_h`.
- G3: `inspect.currentframe().f_globals[...] = _old_h`.
- G2: `sys.modules[__name__].custom_rate_limit_handler = _old_h` (an attribute store whose root is `sys`, so `_TOUCHED` gets `sys`, not the handler's name).
- D1: `mock.patch.object(sys.modules[__name__], 'custom_rate_limit_handler', _old_h).start()`.
Result for all five: `PASS  F8: the 429 text varies ...`, rc 1, 11 fail. Stand-alone proof (same five lines on a plain module): each prints `-> OLD text: ten inquiries per day, signing in` for what the registration receives.
Visitor sees: the old "ten inquiries ... signing in" text on the 429 page while the register says F8 is fixed.
Why it matters: the commit's claim is that every route to the swap is unsure. None of these names a listed call, dunder, import or string. Not in the stated limits: they need no piece-building and no `__import__`.
Suggested shape: treat `locals`, `delattr`, `f_globals`, `f_locals`, `f_builtins`, `gi_frame`, and a Subscript of `sys.modules` (or `__name__` used as an index) as dynamic; and treat any attribute store whose attr equals a read def's name as touching that def.

### AH-2 IMPORTANT, false pass: attribute store on a backend module whose literal F8 reads
S1: handler returns `ratetext.RATE_TEXT` (`from . import ratetext`, scratch sibling `ratetext.py` holds a fixed literal); main.py then does `ratetext.RATE_TEXT = '...ten inquiries per day ... signing in'` before the registration. `_MAIN_LITERALS` is built from the sibling's source, `_TOUCHED` gets `ratetext` but `_def_unsure` only compares def names.
Result: `PASS  F8`, rc 1, 11 fail. Visitor sees the old text (the handler reads the module attribute at call time).
Same family as AH-1: a store on a name the register reads as a literal is not looked at, only a store on a def name is. `from .m import NAME` then `NAME = ...` is caught (rebound); the `m.NAME = ...` form is not.

### AH-3 NIT, false pass: a dotted registration root rebound by a route `_all_bindings` cannot record
A registration `app.add_exception_handler(codes.TooMany, _old_h)` (codes: plain `import codes`, shape module.Class) is accepted when `codes` is rebound without a Name store:
- RB13: `locals()['codes'] = types.SimpleNamespace(TooMany=429)` -> F8 PASS, rc 1.
- RB10 (same with the fixed handler) and RB11 (`sys.modules[__name__].codes = ...`) -> F8 PASS.
- RB14: `codes.TooMany = 429` (attribute store on the imported module) with `_old_h` -> F8 PASS, rc 1.
Visitor sees: the old handler registered for status 429, which starlette consults before the class handler, so the old text. Close to the stated limit "a class-shaped name that main.py imports but holds a status code is read as a class", but here the cause is an unrecorded rebinding, which the round-13 text says is checked. Every recorded form is caught (rc 2, "root not bound only by plain `import` statements"): for target RB1, with RB2, walrus RB3, match capture RB4, except-as RB5, class body RB6, `global` RB7, `del` RB8.
Also: RB9, a plain `import codes` only inside a function, is accepted (F8 PASS). At run time the module-level `codes.TooMany` is a NameError, so the visitor sees an outage, not the old text. `_all_bindings` counts a function-local import as a binding of the module-level name.
Also: the `_is_rle` branch comes before the Attribute branch, so `x.RateLimitExceeded` never has its root read at all (Name form requires a single plain `from`). Not proved to give a visitor-visible fault; noted for consistency.

### AH-4 NIT, false exit 2 with a wrong reason: an f-string prefix
E1: `_log = f'eval{1}'` (also `f'vars{n}'`). The AST holds a Constant piece 'eval', so F8 exits 2 and the message says `main.py uses the string 'eval'`. No string 'eval' is in the source. Visitor: a correct fix with a log f-string such as `f"eval{run_id}"` cannot reach exit 0, and the message names a route that is not there.

### AH-5 NIT, false exit 2 with a wrong reason: a sibling module named `builtins`
E5: `from .builtins import zzz` (level 1, a backend sibling). `_dynamic_scan` ignores `n.level`, so the message is `main.py uses from builtins import`. Not the stdlib module. Unlikely name; fix is one `n.level == 0` test.

## Checked and OK (no finding)
- Rebinding routes all read as unsure (rc 2, F8 FAIL + COULD NOT JUDGE): T1 `copy.copy`, T2 `types.FunctionType`, T3 `functools.partial`, C2 class with `__call__` assigned to the handler name, N1 `for` target, N2 walrus, N3 `@functools.wraps` decorator.
- No false exit: K2 module-level `def __getattr__`, N4 `operator.attrgetter` / `methodcaller('__call__')` (read-only), E6 `dict(eval=1, exec=2)` (keywords are not attributes), E8 comments and a prose docstring naming eval/globals/__code__/builtins (rc 1, F8 PASS).
- Covered by the rule's words, so not new: E9 `import builtins as _b`, E10 `from builtins import`, E11 a parameter named `__builtins__`, E12 `'builtins'` string, E2 `Literal['eval', ...]`, E3 dict key `'vars'`, E7 `__all__ = [..., 'vars']`, O1 an unrelated `app.__dict__` with the old text still there (F8 exits 2, not 1; the words say so).
- Reason messages: correct for `.__dict__`, the string route, `from builtins import`; they list every route found (sorted, de-duplicated). The only wrong ones are AH-4 and AH-5.
- Old-text-only runs and the stack copy are unchanged (rc 1).
- Stated limits not re-reported: pieces built at run time (also `b'...'.decode()`, which the scan does not see, same family), attack-shaped access to the register's own objects, import-time effects in another module.

## Counts
Mutants run: 44 across 4 batches (B0, L1, G1-G3, D1, T1-T3, S1, E1-E12, K1-K2, O1, RB0-RB14, C2, N1-N4). All runs offline under `unshare -rn`, at most 2 at a time.

No system Python was used (only the .venv python and `uv run --no-project python -B`), and nothing was deleted outside the reviewer's scratch folder (nothing was deleted at all; the worktree and the stack copy were not edited).

## Disposition (Lane A1, 2026-12-22 14:11 CST)

The fourteenth review found two ways the register passes F8 when it should not (AH-1, AH-2). Main.py's handler can be
swapped by writing to its own namespace through routes the round-13 scan did not list, or the literal F8 reads can
be swapped by a store on the backend module that holds it. A visitor would see the old "ten inquiries ... signing in"
text while the register says F8 is fixed. The review also found a smaller false pass on a registration's class root
(AH-3) and two false exits 2 with a wrong reason (AH-4, AH-5). Lane A1 reran all 44 of the reviewer's mutants on a
round-14 copy, with eleven of its own (n1-n9, n3a-n3c). Round 14 was written by Lane A1; this commit gets its own
cold review.

- **AH-1, fixed.** Every def the register reads is now marked unsure (F8 exits 2) when main.py has any of these, on
  top of the round-13 list:
  - the name `locals` at module level (outside a def, a lambda or a class body);
  - `delattr`, called or not;
  - an attribute or name that reaches a frame or the module table: `f_globals`, `f_locals`, `f_builtins`, `f_back`,
    `gi_frame`, `cr_frame`, `ag_frame`, `tb_frame`, `_getframe`, `currentframe`, `modules`, `import_module`,
    `get_referrers`, `get_objects` or `getmodule`;
  - an import of `importlib`, `gc`, `inspect`, `ctypes`, `unittest` or `mock`;
  - an attribute store or delete whose attribute is the name of a def the register reads (`x.handler = ...`);
  - a string equal to any of those names, or to a name main.py binds at module level other than by a plain `import`.

  All five of the reviewer's mutants exit 2: L1 (`locals` at module level, and the string 'custom_rate_limit_handler'),
  G1 and G3 (`f_globals`, `_getframe`, `currentframe`), G2 (`.modules`, and the attribute store named after the
  handler) and D1 (`mock`, `modules`). The F8 message names each reason.
- **AH-2, fixed.** A store on a root that main.py imports from a backend sibling (`from . import ratetext`, or an
  import of a sibling .py or package) marks every read def unsure. So does any store through a call
  (`f().x = ...`), since the register cannot tell what the call returns. S1 exits 2 ("a store on ratetext").
- **AH-3, fixed.** A registration's class root, dotted or bare, is now a route not read (the precondition; exit 2,
  0 checks failing) when main.py stores to it or to an attribute or item of it, stores an attribute named after it,
  names it in a string (unless it is bound only by a plain `import`), or imports it only inside a function.
  `x.RateLimitExceeded` now goes through the same root checks as any dotted class. RB9, RB11, RB12, RB14 exit 2 on the
  precondition; RB10 and RB13 exit 2 through F8 (`locals` at module level).
- **AH-4, fixed.** A piece of an f-string that has a `{...}` part is no longer read as a string. An f-string with no
  `{...}` part is read as its joined value. E1 (`f'eval{1}'`) passes F8, as a correct fix should.
  **Stated:** an f-string piece is not read, so `f"eval{''}"` does not count as the string 'eval'. Building a name
  that way is the stated limit of round 13.
- **AH-5, fixed.** `from .builtins import` (a relative import) is not the builtins module. E5 passes F8.
- **Amendment before commit (14b).** The first round-14 text counted a string equal to any module-level name. The
  reviewer AF's round-13 mutants then exited 2 on two correct fixes: m26 (`import http` plus an `http.HTTPStatus`
  registration, because the stack's main.py has `@app.middleware("http")`) and m13 (main.py's logger name
  "slowapi"). A correct fix that adds `import http` could never reach exit 0. So names bound only by a plain
  `import` are left out of the string rule and of the root string check. The routes that reach a module by its name
  (`importlib`, `gc`, `inspect`, `ctypes`, `unittest`, `mock` and the four functions) were added in the same
  amendment, so leaving those names out does not reopen a route. Neither main.py imports any of those six modules
  or uses any of the four functions.
- **Over-matches, stated (the safe direction: exit 2, not a false pass).**
  - A store through any call: `logging.getLogger("x").propagate = False` exits 2 (n1).
  - A read-only `operator.attrgetter` on `sys.modules` exits 2 (N4); the round-13 text let it pass.
  - Any string equal to a module-level name that is not a plain import, such as a dict key that happens to equal a
    def's name (n8).
- **Unchanged and expected.** The reviewer's controls B0, E1, E5, E6, E8, K2 and RB0 give exit 1 with F8
  passing, as a correct fix should. E2, E3, E7, E9-E12 and O1 exit 2, by the round-13 words. T1-T3, C2 and N1-N3 exit
  2, as before. RB1-RB8 exit 2 on the precondition, as before. Of Lane A1's own: n2 (an attribute store named after
  the handler), n3b (a store on a dotted root), n4 (an all-constant f-string `f'eval'`), n6 (`from sys import
  modules`) and n9 (`.f_locals`) exit 2. n3a and n3c (a dotted `slowapi.errors.RateLimitExceeded` registration
  after `import slowapi.errors`, with and without main.py's "slowapi" logger name), n5 (`locals()` inside a
  function) and n7 (a fixed literal read from a backend sibling, with no store) give exit 1 with F8 passing.
- **Baselines on round 14.** The register's own tree: backend rc 1 with 12 of 12 fail; page 3 pass, 7 fail. The
  0.4.0 stack: rc 1 with 10 of 12 fail; page 5 pass, 5 fail. Neither changed from round 13. F8 is still judged on
  both (no "may not be what runs").
- **Regression.** All 55 mutants were run on the 14b file and compared with the first round-14 text:
  only RB10, RB13 and n3a changed (RB10 and RB13 still exit 2, now through F8 instead of the precondition; n3a now
  passes F8). The reviewer AF's 34 round-13 mutants give the same exit code as on round 13. Helper X's six mutant
  sets, helper U's 13 mutant trees and the round-8 suite (20 logs) were compared with round 13's recorded run:
  `files compared: 20 differing: 1`. The one difference is the round-8 log's `marker=` field. It reports whether a
  file exists in an output folder that the first round-14 run had already used. With that field set aside, all 44
  entries match. The 36 mutants of the round-12 script: with the F8 reason set aside, `files compared: 36 differing:
  0`. With reasons, one differs: r12_globals_swap now also names "a store through a call" and the string
  'custom_rate_limit_handler'. Its exit code is 2 both times. The m7 delegate set gives D0 and D6 exit 1, D1-D5 exit
  2, as before.
- **no-saved-secrets** on a copy of the changed files: rc 0 ("no saved Secret").
