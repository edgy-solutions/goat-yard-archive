Lane A1 / reviewer AM
# Cold review of b530b70 (answer-path fault register)

Method: scratch copies of the worktree (own tree) and of the 0.4.0 stack, in the reviewer's scratch folder. Offline only,
under `unshare -rn`, run with the .venv python. The base mutant "M0" is the own tree with the handler reworded and made
context-aware (`who = "signed-in" if request.state.user_id else "anonymous"`; f-string text). On M0 the register exits 1
and prints `PASS  F8` (the control: a correct fix is read as fixed, 11 of 12 fail).

Baselines reproduced
- Own tree: backend rc 1, 12/12 fail; page 3 pass, 7 fail.
- Stack: backend rc 1, 10/12 fail (both F2 pass); page 5 pass, 5 fail.

## Findings

### AM-1 (IMPORTANT, false pass): a walrus in an annotation rebinds the handler name and `_module_bindings` does not see it
`_module_scope` was taught to read parameter annotations in round 15 (AJ-4), but `_module_bindings` (which feeds
`_rebound`, so `_MAIN_REBOUND` and `_MAIN_LITERALS`) still skips them: it walks decorators and defaults of a def, and
for an `AnnAssign` it walks only target and value. A parenthesised walrus in a parameter annotation, a return
annotation or a module-level annotation runs at import time and binds a module-level name.
Mutants (M0 plus, inserted before `app = FastAPI(`, so before the registration line):
```
async def _old_h(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"detail": "ten inquiries per day, signing in"})
def _pad(a: (custom_rate_limit_handler := _old_h)): pass        # w1
def _pad() -> (custom_rate_limit_handler := _old_h): pass       # w2
_pad: (custom_rate_limit_handler := _old_h)                     # w3
```
Result, all three: `rc=1` and `PASS  F8: the 429 text varies with who was limited ...` (no exit 2).
Runtime proof (a plain-python excerpt of the same lines): the registry then holds `_old_h`
(`registered: _old_h`). A visitor who hits the limit would see the old "ten inquiries ... signing in" text while F8 read the
reworded def. The same gap makes a module-level literal that is rebound by an annotation walrus read as its first value.
Fix: walk `n.args` annotations, `n.returns` and the `AnnAssign` annotation in `_module_bindings` (the same list AJ-4
added to `_module_scope`). It is attack-shaped, but it is the same shape as the AJ-4 gap, one function over.

### AM-2 (NIT, false pass): a helper the handler calls is not checked against `_TOUCHED`
`_def_unsure` consults `_TOUCHED` only for the handler and for `return helper(...)` delegates (`FNS`). `_helper_text`
(a main.py def called inside the 429 text, read one step) checks `_MAIN_REBOUND`, decorators and local binds, not
`_TOUCHED`. The new name rule flags a store of `.helper` only when its object is a bare name or a chain from an imported
name, so an object with another root passes.
Mutant h1 (M0 with `_limit_text(request)` helper returning the new text; appended at the end of main.py):
```
import types
from . import main as _self
def _old_text(request): return "ten inquiries per day, signing in"
_holder = types.SimpleNamespace(m=_self)
_holder.m._limit_text = _old_text
```
Result: `rc=1`, `PASS  F8`. Control h0 (same without the last four lines): rc 1, PASS (as it should).
Runtime proof (a two-file package in the reviewer's scratch folder with the same shape): the handler returns
`{'detail': 'OLD ten inquiries per day, signing in'}`. Fix: refuse a helper that is in `_TOUCHED`, like a delegate.

### AM-3 (NIT, false pass): a dotted registration's middle part is not checked
`_class_root_unsafe(tree, root, cls)` checks a store on the root and on the last part `Cls`, not on the parts in
between. With `import slowapi.errors` and registration `slowapi.errors.RateLimitExceeded`:
Mutant a1 (P): `import types; _s = slowapi; _s.errors = types.SimpleNamespace(RateLimitExceeded=KeyError)`.
Result: `rc=1`, `PASS  F8`. Controls: a0 (no store) rc 1 PASS; a2 (`_e = slowapi.errors; _e.RateLimitExceeded = KeyError`)
rc 2 with `... stores an attribute named RateLimitExceeded (round 15, AJ-3) (round 14, AH-3), line 295` (correct).
Effect for a visitor: the handler is registered for `KeyError`, so a rate-limited visitor gets a 500, not the old text.
So the fix is dead, not the fault kept; I rate it NIT. Fix: also refuse a store of an attribute named like each middle part.

### AM-4 (NIT, wording, stricter than stated): a string equal to a FROM-imported name exits 2
The brief and the read-through say a string equal to a module-level "non-import" name exits 2. The code
(`module_names`) drops only names bound by a plain `import X`; a name bound by `from M import Y` still counts.
Mutant s1 (M0 plus `RL_ANNOT = {"request": "Request"}`): `rc=2`, F8 reason `main.py uses the string 'Request'`.
Mutant s2 (`RL_KEYS = ("os", "json")`, plain imports): rc 1, PASS (as stated). A forward-reference annotation
(`request: "Request"`), `"Any"`, `"List"`, `"Limiter"`, `"b"` therefore exit 2. This is a round-14 rule, not new in round 15;
state it in the words (exit 2, safe direction).

## Checked and found OK
- Baselines (above). A correct reworded and context-aware fix passes F8 (M0, rc 1).
- A correct fix with plausible stores exits 1, not 2 (mutant f1): `logging.getLogger("gill.ratelimit")` held in a name with
  `_rl_logger.propagate = False`; `litellm.set_verbose = False`; `app.state.rate_limit_text = ...`; `app.title = ...`;
  `app.openapi_url = None`. Existing `app.state.limiter = limiter`, `request.state.user_id = ...` and
  `app.state.available_books = ...` do not exit 2.
- A match capture that rebinds the handler name (`case custom_rate_limit_handler:`) is read: F8 exit 2 ("rebound ...").
- Reason lines (AJ-5): a second plain `from slowapi.errors import RateLimitExceeded` is named at its own line (51, the
  duplicate, not line 1); a parameter default `def _k(RateLimitExceeded=None)` is named at line 289. Both lines are right.
- `_unread_routes` reasons: I found no case that names a route that is not there. The `(and N more)` count is right.
- Plain-import test, both directions: a plain-import root rebound by an assignment, loop target, `del`, `global`, an alias
  import, a walrus (`_all_bindings` sees it) or a star import all leave the root not "only import" and are refused.
  A correct `import slowapi.errors` plus `import slowapi.util` and `from slowapi.errors import RateLimitExceeded` is
  accepted (a0). `from slowapi import errors` as a root is refused by design.
- Routes named in the brief, by reading the code against the name rule (every effective target is a def name, a literal
  name, a sibling attribute, `RateLimitExceeded` or an import name, and all of these are judged by the stored name):
  `contextlib` / `atexit` / `weakref` / `runpy` / `site` need a store or a dynamic name to swap anything and those are
  flagged; `pkgutil.resolve_name(__name__)` plus a store of the handler or literal name is flagged (touched / read
  names); a `types.ModuleType` swap needs `__dict__` or `sys.modules` (both flagged); `__class__` on a function
  does not work, on a module it does not change a registered function; a store on a backend module by an absolute
  name (`import backend.x as m`) is judged by the attribute name, not by `sib`; class-attribute stores on a main.py class
  do not reach the handler. `pickle` / `copyreg` with a bytes payload (`b"cbuiltins\nsetattr..."`) carries the names in
  bytes, which `_checked_strings` does not read. I did not run it: it is code written to attack the file.
- Exit codes: the new scan raises nothing on the shapes I ran; a precondition failure plus F8 gives rc 2 as before.

## Not re-reported (already stated)
Stores on third-party classes (`JSONResponse.render`, `json.dumps = ...`, same family), on `app` itself, stores through a
call, a bare name or an attribute that shares a name with a sibling definition, strings equal to a module-level name
(`"limiter"`, `"search"`), a call in the 429 text to something outside main.py (my first M0 draft used
`os.getenv(...)` inside the f-string and exited 2 for that stated reason; I changed it).

No system Python was used (only the .venv python) and nothing was deleted outside my throwaway folders.

## Disposition (Lane A1, 2026-12-22T22:12Z)

The sixteenth review found one way the register passes F8 when it should not (AM-1). A parenthesised walrus in a
parameter annotation, a return annotation or a module-level annotation runs at import time and rebinds the handler
name; `_module_bindings` did not walk annotations, so the register read the reworded def while the old one was
registered. A visitor who hits the limit would see the old "ten inquiries ... signing in" text while F8 says fixed.
The review also found three NITs: a helper called in the 429 text was not checked against the stores the register
scans (AM-2), a middle part of a dotted registration was not checked (AM-3), and the words "non-import name" were
wider than the code (AM-4). Round 16 was written by Lane A1 and gets its own cold review.

- **AM-1, fixed.** `_module_bindings` walks every parameter annotation (positional-only, positional, keyword-only,
  `*args`, `**kwargs`), the return annotation, and the annotation of a module-level `AnnAssign`, the same list round
  15 added to `_module_scope`. w1, w2 and w3 exit 2 ("a def that may not be what runs ... custom_rate_limit_handler").
- **AM-2, fixed.** `_helper_text` refuses a helper whose name is in the scanned stores (`_TOUCHED`), as a delegate
  already was. h1 exits 2 ("the 429 text could not be read here"); the control h0 still exits 1 with F8 PASS.
- **AM-3, fixed.** `_class_root_unsafe` checks every part after the root, not only the last: a store of an attribute
  named like any of them makes the route not read. a1 now fails its precondition ("... stores an attribute named
  errors (round 15, AJ-3; round 16, AM-3)") and exits 2; a2 still exits 2; the control a0 exits 1 with F8 PASS.
- **AM-4, stated, not changed.** The comment above `module_names` and the read-through now say it: a string equal to
  a name bound by `from M import Y` counts, so a forward-reference annotation such as `request: "Request"` exits 2
  (the safe direction). Only names bound by a plain `import X` are dropped. s1 exits 2 and s2 exits 1, as stated.

**Reruns on a round-16 copy.**
- Own tree: rc 1, 12 checks, 12 fail; page 3 pass, 7 fail. Stack copy: rc 1, 10 of 12 fail; page 5 pass, 5 fail.
  Unchanged.
- All 16 of AM's mutants, on both the own and the stack copy, give the same codes: a0, f1, h0, m0 and s2 exit 1 with
  F8 PASS; m1 exits 1 with F8 FAIL (the unfixed text); a1, a2, h1, mt, r1, r2, s1, w1, w2 and w3 exit 2.
- AJ's 46 mutants (the previous review's) give the same exit codes and F8 verdicts as on round 15: 29 exit 2 and
  17 exit 1. One reason line differs, DOT_ALIAS: same exit code and line, now tagged "(round 15, AJ-3; round 16,
  AM-3)". Lane A1's nine round-15 probes give the same codes, F8 verdicts and reason lines.
- Earlier sets (AH's 55, AF's 34 on both copies, the round-12, D, X, U and round-8 sets), rerun on round 16 by
  implementer AL from Lane A1's drivers, one process at a time: no exit code, F8 verdict or reason line differs from
  round 15. Lane A1 checked the AH set directly: the summary files are identical and all 55 exit codes match.

**Stated over-matches (exit 2, the safe direction):** unchanged from round 15, plus a store of an attribute named
like any middle part of a dotted registration (`_x.errors = ...` with `slowapi.errors.RateLimitExceeded`
registered), and a string equal to a from-imported name.

**Stated limits:** unchanged from round 15: a store on a third-party class or on `app` itself; `locals()` inside a
def, a class body or a lambda; a name built from pieces at run time; names carried in a bytes payload (AM's pickle
note, not run).

**Process.** AM used only the .venv Python and deleted nothing outside its throwaway folders. Lane A1's first
rerun of AJ's mutants on round 16 was stopped part-way to keep within four test processes, and rerun whole.

**no-saved-secrets** on a copy of the changed files: rc 0 ("no saved Secret").
