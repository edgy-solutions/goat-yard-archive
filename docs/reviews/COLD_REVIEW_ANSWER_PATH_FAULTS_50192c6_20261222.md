Lane A1 / reviewer AX

# Cold review of 50192c6 (answer-path fault register)

Scope: F8's reader (`_plain_callee`, `_RESPONSE_PKGS`, `_binds_name`, `_unread_routes`, `_helper_text`'s None rule) in
backend/test_answer_path_faults.py. All runs offline under `unshare -rn`, with the .venv python, on scratch copies in the
reviewer's scratch folder. The worktree was not edited.

Baselines reproduced: own tree backend rc 1, 12/12 FAIL, page 3 pass / 7 fail. Stack backend rc 1, 10 FAIL (both F2 pass),
page 5 pass / 5 fail.

Method: each mutant is the worktree main.py with only the 429 handler (and a few lines beside it) changed so the visitor
still gets the OLD text, then the whole register is run. A fault still present must give "FAIL F8"; "PASS F8" is a false pass.
Every mutant below ended "backend rc=1" and printed `PASS  F8: the 429 text varies ...`; the old text really is sent in each.

## Findings

### AX-1 IMPORTANT, false pass: the allow-list is not reached for `.dumps` / `.loads` / `dict` / `str` callees
`_text_of` tests `e.func` against four earlier branches before `top and _plain_callee(...)`. One of them reads the arguments of
any `<Name>.dumps(...)` / `<Name>.loads(...)` (root not context) and of any bare `dict(...)` / `str(...)`. At the top of the 429
response these branches answer first, so round 19's allow-list never runs.
Mutant m8 (main.py): `class _Renderer` with `@staticmethod def dumps(status_code, content)` that returns the old JSONResponse;
handler `return _Renderer.dumps(status_code=429, content={"detail": "Gill asks you to wait a little."})`.
Result m8.log line 85: `PASS  F8 ...`, rc 1.
Mutant m9: `_mk = _old_builder` ... handler `return dict(status_code=429, content={...})`, and `dict = _mk` at module level (dict is not
a str literal, so `e.func.id not in _MAIN_LITERALS` does not stop it). Result: `PASS  F8`, rc 1.
Visitor sees: "My dear friend ... ten inquiries ... signing in" (status 429), as today.
Cause: the allow-list is the LAST elif of a chain whose earlier arms are deny-nothing, name-only tests.

### AX-2 IMPORTANT, false pass: a callee rooted in a context name reads as "a method on readable text"
Branch 3 (`e.func` is an Attribute and `_text_of(e.func.value) is not None`) answers for any attribute call whose root is a
handler parameter (context reads as ""), before the allow-list. So `request.app.state.<anything>(...)` is read by its arguments.
Mutant m7: `app.state.respond = _old_builder` after `app = FastAPI(...)` (a store on `app.state`, an attribute name that is not
a module-level name, so the round-15 store checks do not fire); handler
`return request.app.state.respond(status_code=429, content={"detail": "Gill asks you to wait a little."})`.
Result m7.log line 85: `PASS  F8`, rc 1. Visitor sees the old text.
Related to the stated "a 429 text read from app state or the request reads as reworded", but that limit is about a text; here
the BUILDER is app state and the reason round 19 gives ("anything else is declined") is false for it.

### AX-3 IMPORTANT, false pass: a bytes literal reads as ""
`_text_of(Constant)` returns "" for any non-str constant. `Response(status_code=429, media_type="application/json",
content=b'{"detail": "My dear friend, ... ten inquiries ... signing in, ..."}')` (import `Response` from fastapi.responses).
Mutant m3. Result m3.log line 85: `PASS  F8`, rc 1. Visitor sees the old text. Not the stated "names carried in a bytes
payload" limit: this is the plain sentence in a bytes literal. Not new in round 19, but unstated, and it sits inside the allowed
class's arguments. Fix direction: a bytes constant is decoded (latin-1) and read, or is unreadable (exit 2).

### AX-4 IMPORTANT (borderline NIT), false pass: "name ends in Response" admits classes whose arguments are not the body
`FileResponse("rate_limit_429.html", status_code=429)` (from starlette.responses; also RedirectResponse, StreamingResponse over
a readable-looking literal). The arguments are read as the text ("rate_limit_429.html": no phrase), the body is the file.
Mutant m1 (file holding the old text beside main.py). Result m1.log line 85: `PASS  F8`, rc 1. Visitor sees the file's text.
The rule "only such a class's arguments are read" should name `content`-taking classes, not every `*Response`.

### AX-5 NIT, false pass, adjacent to a stated limit: a store that plants the callee on an imported class
`FastAPI.RateResponse = _old_builder` (module level), handler `return FastAPI.RateResponse(status_code=429, content={...new...})`.
`_plain_callee` accepts it (root `FastAPI` imported from fastapi, last part ends in "Response", no Name binding), and no
round-15 store rule fires because `RateResponse` is not an imported or module-level name. Mutant m2. Result m2.log line 85:
`PASS  F8`, rc 1. Same family as the stated "store on a third-party class", but it contradicts round 19's "bound by nothing
else" for the very callee it reads. Same hole with `from fastapi import responses as r; r.JSONResponse = f` when main.py
imports no `JSONResponse` by name (the attribute then is not in `_read_attr_names`); the repo's main.py imports it today, so
that spelling exits 2 here.

### AX-6 NIT, false pass of a different fault: `return None if x else None` is not "no value"
`def _limit_text(request): return None if request else None`; handler content `{"detail": _limit_text(request)}`.
Mutant m6. Result m6.log line 85: `PASS  F8`, rc 1. The visitor sees `{"detail": null}`, not the old text, so it is not the
old fault, but it is the case AU-6 meant to close. `return (None)` is the same AST as `return None` (declined, correct). A
constant alias (`_N = None; return _N`) reads None through `_text_of` and exits 2 with no named reason (acceptable).

## Answers to the specific questions
- Reach the read as an allowed class by `from fastapi import responses as r` / `r.JSONResponse`: correct fix, passes (c2 run:
  `PASS F8`, rc 1). `import starlette.responses as fastapi`: accepted, and it is a real starlette class (right).
  Star import: refused by the `_unread_routes` precondition (exit 2). `importlib`: `_MODULE_ROUTES`, exit 2.
  A subclass in main.py, a Name store, a def, a class, a param, a loop or with target, walrus, except or match name,
  `global`: all seen by `_binds_name` over the whole tree (checked by reading; the Name/arg/def/class/import/except/global/
  match arms cover every statement-level binder). Missing binder: PEP 695 type parameters (`def f[JSONResponse]()`), which
  make a TypeVar and cannot be called, so no false pass. A type alias is a Name store (seen).
- `_binds_name` over-match beyond the stated: any `ast.arg` anywhere in main.py named like the class (a lambda or a def
  parameter named `r`, `responses`) exits 2, since `_REG_TREE` is the whole module. Stated in the round-19 text as "nothing else
  in main.py"; the practical cost is a short alias such as `r` clashing with a loop variable.
- `return None` rule: see AX-6. `return (None)` declined (right); alias exits 2; IfExp passes as "".
- Clause order: `_unread_routes` fixed. Run 6 times on a mutant with three clauses on one line (a list of three handler
  references): the reason text was byte-identical each time. The other printed reasons sort (`_REFUSED`, `_SHADOWED`,
  `_DEFS_UNSURE`, `sorted(set(_DYN))`, `names`); no other set is printed unsorted that I found (grep of set builders).
- Exit codes: no crash or wrong code found. Every mutant gave rc 1 (judged), none 0 or 2. A correct fix with
  `responses.JSONResponse(..., headers={"Retry-After": "60"}, content=<new>)` did not exit 2.

## OK (checked, no finding)
- Callee shapes `r.JSONResponse`, `fastapi.responses.JSONResponse`, `import starlette.responses as fastapi`: allowed rightly.
- A second import of the name from a relative module or another package: declined.
- `Subscript`, `Call`, `Lambda` callees: declined with a named reason, no crash in `_callee_root`.
- A def, class, assignment, loop target or parameter anywhere in main.py named like the class: declined.
- A helper whose only returns are `return None` / bare `return`: declined as stated.
- `_unread_routes` ordering stable across 6 hash seeds' worth of runs.
- Stack tree: F8 still FAILs there (text unchanged), no new crash.

## Design
F8's reader is a small interpreter that must recover a response BODY from source, and its soundness rests on refusing every
construct it does not model. It is a chain of arms (`dict`/`str`, `.dumps`/`.loads`, a method on readable text, the new
class rule); a construct matching an EARLIER arm never meets the stricter rule, and arms default to "" or "the arguments"
(a bytes literal, a context root) instead of failing closed. Each round tightens one arm, so a visitor-visible text finds
another place to hide. A smaller design closes the class: run the handler instead of reading it. In the forked,
network-less child, import main.py with heavy imports stubbed (as `_pure_module` does), call the registered handler under
asyncio with two stand-in requests, and judge `.status_code` and `.body` bytes (phrases for all, or bodies differ).
Builders, bytes, subclasses, `render` patches, app state and files then read as what the visitor gets. Keep the static part
only for "exactly one registration" and for exit 2 when the handler cannot run. Cost: main.py must import offline with stubs.

No system Python was used (the .venv python only), and nothing was deleted outside my own throwaway folders.

## Disposition (Lane A1, 2026-12-22 18:28 CST)

**Not patched. There will be no round 20.** Chris's ruling of 22 December asks, before any round 20, what F8 is for, why reviews keep finding false passes, and whether a simpler design would close the whole class. If one would, the ruling says to propose it and stop patching.

This review is the evidence for that answer:
- **AX-1 to AX-4:** four more false passes, each in a part of the source reader that round 19 did not touch. They are listed here and stay open.
- **AX-5 and AX-6:** nits, also left open.

The reviewer's Design section reached, on its own, the design Lane A1 has proposed to Chris: run the registered handler offline and judge the bytes the visitor would get.

Until Chris decides, F8 has these four known false passes:
- a builder reached through `.dumps`, `.loads`, `dict(...)` or `str(...)` (AX-1);
- a callee hung on a handler parameter (AX-2);
- a bytes body (AX-3);
- a response class whose arguments are not its body, such as FileResponse (AX-4).

F8's PASS is therefore not evidence that the 429 text is fixed. The other eleven checks are unaffected.

**Process.** AX used only the .venv Python and deleted nothing outside its throwaway folders.
