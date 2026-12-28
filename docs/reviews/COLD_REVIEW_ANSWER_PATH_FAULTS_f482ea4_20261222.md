Lane A1 / reviewer AU
# Cold review of f482ea4 (answer-path fault register)

Method: scratch copies of the worktree and of the stack copy (the reviewer's scratch folder); main.py edited only there. Backend file run one process at a time under `unshare -rn`, the .venv python with -B -E -s. Every mutant replaces the F8 handler (`custom_rate_limit_handler`) in main.py. "NEW" below is a reworded text with neither phrase; "OLD" is the shipped text.
Baselines reproduced: own tree backend rc 1, "12 checks, 12 fail", page 3 pass / 7 fail; stack backend rc 1, "12 checks, 10 fail" (F8 fails there).

## Findings

### AU-1 (IMPORTANT, false pass): a response builder that is not a top-level def of main.py is read by its arguments
`_plain_callee` declines only when the callee's root name is a top-level `def` of main.py (`f.id not in _TOP_FNS`). Every other plain-name or dotted callee is read by its arguments, whatever its body sends. The text says "only a response class's arguments are read", but a class defined in main.py is read too.
Mutants (own tree, all rc=1, F8 `PASS`, and the visitor still reads OLD in the 429 body):
- m1_class: `class _Limited(JSONResponse)` whose `__init__` calls `super().__init__(..., content={'detail': OLD})`; handler `return _Limited(status_code=429, content={'detail': NEW})`. Log line: `PASS  F8: the 429 text varies ...`.
- m5_render: subclass whose `render` returns OLD bytes; same call. F8 PASS.
- m2_static: `class _B` with `@staticmethod def build(code, msg)` sending OLD; `return _B.build(429, NEW)`. F8 PASS.
- m19_nested_def: a `def build(c, m)` nested in the handler sending OLD; `return build(429, NEW)`. F8 PASS.
- m15_localalias: `build = _limited` inside the handler, `return build(429, NEW)` with top-level `_limited` sending OLD. F8 PASS (the root `build` is not in `_TOP_FNS`).
- m18_classattr: `class _Holder: mk = staticmethod(lambda ...)`, `return _Holder.mk(429, NEW)`. F8 PASS.
Contrast: `_B().build(429, NEW)` (m14) exits 2 with the new reason, because its root is a Call; `_B.build(...)` and `_inst.build(...)` slip through. The stated limit covers only a module-level alias, not these shapes.
Stack copy: m1_class and m19_nested_def give rc 1 with "12 checks, 9 fail", so F8 flips from FAIL (baseline) to PASS while the fault stays.
Visitor sees: the old "ten inquiries ... signing in" text for everyone.
Suggested rule: read by arguments only a callee whose root is an import binding of a response class (from `_MAIN_LITERALS`/imports), and decline any root bound by a def, class, assignment or parameter in main.py or in the code read.

### AU-2 (IMPORTANT, false pass): a function imported from another backend module builds the response
m4_import: new `backend/_lim.py` with `def limited(code, msg)` returning `JSONResponse(..., content={'detail': OLD})`; main.py `from ._lim import limited`; handler `return limited(429, NEW)`. Result rc=1, F8 PASS. Same root cause as AU-1 (only main.py defs are declined); listed apart because the fix differs (the import is bound to a module, not a class). The visitor sees OLD.

### AU-3 (IMPORTANT, false pass): the response class name rebound at module level to a main.py function
m16_rebindcls: `def _limited(c, m)` sends OLD; `JSONResponse = _limited` after the import; handler `return JSONResponse(429, NEW)`. rc=1, F8 PASS. The root `JSONResponse` is not in `_TOP_FNS`, so it reads as the class. Visitor sees OLD. (Near the stated "module-level alias" limit, but here the alias hides under the class's own name and nothing flags it.)

### AU-4 (NIT, reason): `_SHADOWED` can name a name that did not cause the exit 2
t1_stale: module `_A = 'old stale text'`; handler sets `_A = f'limit {exc.detail}'` (read as context, fine) and has a second 429 return `_lim(429)` (a main.py function, refused). rc=2. Reason ends: `(main.py helper not read: _lim, ...) (a name main.py binds to a string is bound again in the code read: _A)`. `_A` was met but read successfully; only `_lim` caused it. `_SHADOWED` is cleared before the 429 read (good) and nothing after it calls `_resolve_str`, so no stale name from the earlier handler/param reads leaks.

### AU-5 (NIT, reason missing): some exit-2 shapes carry no named reason
- m11_chain `JSONResponse(...).headers` (an Attribute on a Call, not a Call): rc=2, message is only "the 429 text could not be read here;".
- s1_global_other (another function does `global _MSG; _MSG = OLD`) and h1_handler_global (`global _MSG` in the handler): rc=2 through the earlier rebound rule, no "bound again" text. Exit code right; the operator gets no hint.

### AU-6 (NIT, reads as a fix): a helper with `return None` is not "returns no value"
y3_none: `def _t(r): return None`, handler puts `_t(request)` in the detail. rc=1, F8 PASS (text reads ""). y2_branch (returns NEW in one branch, falls off the other) reads NEW and PASSes. Visitor sees `"detail": null`, not the old text, so it is not a false pass of the fault; but the new rule's wording "no `return` with a value" is not what is tested (`return None` counts as a value).

## Checked and OK
- "Bound again" test, handler/helper side: local assignment in an open helper (s2, reason named), `with ... as` (s3), lambda parameter (s5), decorator/default binding inside the handler (s8), `except ... as` (h2), all exit 2 with the reason. A handler default `_MSG=(OLD)` is read as OLD and FAILs (s7, correct).
- Module-level rebinding by for, with, walrus, match capture, an `if`, `global` in a function, annotated assignment (g1-g5, g7, g9): rc=2 (earlier rule). Class-body binding (g6), `import json as _MSGJ` (g8), a binding only in an unrelated function (h3) or in a function called but not read (h4): rc=1 PASS, as they should (no over-match beyond the stated one).
- Fix control (s6, module string read by the handler): PASS. Control c0: PASS.
- Response-builder rule reads, as it should: `fastapi.responses.JSONResponse` (m8), `PlainTextResponse` (m9), a class imported under an alias (m10), `Response(...)` (m12): all PASS with NEW. Declines with the new reason: conditional callee (m6, root named "a call"), subscripted callee (m13), `_B().build(...)` (m14). `getattr(__import__(...))` (m7) exits 2 by the dynamic-name rule.
- Yield rule: `''.join(_t(request))` over a generator (y4) exits 2, reason "it yields". A `yield` only inside a lambda (y7) and a generator expression (y5) are not counted; PASS. Control y6 PASS. A helper whose only return is in a nested def is declined (y1 exit 2).
- Exit codes: every case above is 1 (judged) or 2 (could not judge); none returned 0 with a fault present or 2 where a rule says 1.

I used no system Python (only the .venv python) and deleted nothing outside my throwaway folders; no repo was changed, no commit.

## Disposition (Lane A1, 2026-12-22 18:19 CST)

The nineteenth review found three false passes, all from one rule of round 18. That rule read a call at the top of
the 429 response by its arguments unless the callee was a function defined at the top of main.py. It was a
deny-list, so every other builder slipped through:
- **AU-1:** a JSONResponse subclass in main.py (`__init__` or `render` sends the old text), a staticmethod
  `_B.build`, a class attribute holding a lambda, a def nested in the handler, and a handler-local alias
  `build = _limited`. On the stack copy, m1_class and m19_nested_def turned F8 from FAIL to PASS while the fault stayed.
- **AU-2:** a builder imported from another backend module (`from ._lim import limited`).
- **AU-3:** `JSONResponse = _limited` at module level, after the import.
It also found three NITs: AU-4, a reason naming a name that was read fine; AU-5, some exit-2 shapes with no named
reason; AU-6, `return None` not counted as "returns no value". Round 19 was written by Lane A1 and gets its own
cold review.

- **AU-1, AU-2 and AU-3, fixed with an allow-list.** A call at the top of the 429 response is read by its arguments
  only when all of these hold. Its callee is a plain name or a dotted path whose root name is imported, and every
  import of that name is from `fastapi` or `starlette`. The class it names ends in `Response`. And nothing in
  main.py, the handler, a delegate or a helper open on the read binds that name any other way (an assignment, a
  def, a class, a parameter, a loop target). Anything else is declined, and the reason says: "the 429 response is
  not built by a response class imported from fastapi or starlette and bound by nothing else, and only such a
  class's arguments are read". All ten mutants that passed through this rule now exit 2 with that reason:
  m1_class, m2_static, m3_lambda, m4_import, m5_render, m15_localalias, m16_rebindcls, m18_classattr,
  m19_nested_def, and y3_none (AU-6 below). On the stack copy, m1_class and m19_nested_def exit 2.
  Stated over-match: a correct fix that imports its response class through another backend module (a re-export)
  exits 2 (r19_reexport_new), as does a correct fix that builds its response in a main.py function
  (r18_resp_helper_new, as in round 18).
  Closed: round 18's stated limit, a module-level alias that builds the response, is now declined (m3_lambda,
  m16_rebindcls).
- **AU-4, stated, not changed.** When F8 exits 2 for another reason, the "bound again" note can also name a name
  that was read fine. The exit code is right, and the reason that caused it is also named.
- **AU-5, stated, not changed.** Three shapes exit 2 with no named reason: a `JSONResponse(...).headers` chain;
  `global _MSG` in another function or in the handler; and a top-level return with no 429 status in it
  (r19_not_a_response, `return jsonable_encoder({...})`, whose message ends "(returns: 0)"). In each the exit code
  is right.
- **AU-6, fixed.** A helper whose only returns are `return None` now "returns no value" and is declined (y3_none,
  exit 2). Stated, not changed: a helper that returns a text on one branch and falls off the end of another is read
  by its text (y2_branch); the visitor would see that text or `null`, never a different text.

- **Also in round 19 (Lane A1, from implementer AV's rerun): one order made fixed.** The reason for an
  exception-handler route this file does not read lists its clauses sorted by line only. Two clauses on one line
  kept the order of a set, which follows the per-process string hash, so their order could change between runs.
  The verdict never did. They are now sorted by line and then by text. On the round-12 set's mutant `namedexpr_dec`, run
  four times each, the order changed once before the change and not at all after it; every run exited 2.

**Reruns on a round-19 copy.**
- Own tree: rc 1, 12 checks, 12 fail; page 3 pass, 7 fail. Stack copy: rc 1, 10 of 12 fail; page 5 pass, 5 fail.
  Unchanged.
- AU's 51 mutants on the own copy: exactly the ten named above changed, from F8 PASS (rc 1) to rc 2 with the new
  reason. All others give the same exit code, F8 verdict and reason as on round 18. On the stack copy, m1_class and
  m19_nested_def exit 2, and the controls c0 and m8_fqn exit 1 with F8 PASS.
- Lane A1's eight round-19 controls. These exit 1: r19_local_import_ok (a response class imported inside the
  handler, F8 PASS), r19_local_import_old (the same, sending the old text, F8 FAIL), r19_starlette_dotted_ok
  (`starlette.responses.JSONResponse`, F8 PASS), and r19_none_old_elsewhere (a helper that returns None on one
  branch and the old text on the other, F8 FAIL). These exit 2: r19_handler_rebind (the handler binds
  `JSONResponse`, named), r19_reexport_new (named, the stated over-match), r19_mixed_import (`from ._lim import
  limited as JSONResponse`, named), and r19_not_a_response (AU-5, above).
- AQ's 12 mutants and Lane A1's eight round-18 controls: the same exit code and F8 verdict as on round 18. The
  reason wording changed only for d1, d2 and r18_resp_helper_new, which now carry the new reason.
- AN's 71 mutants and Lane A1's 10 from round 17, on both the own and the stack copy: all 81 give the same exit
  code, F8 verdict and reason line as on round 18.
- All 16 of AM's mutants, on both copies, give the same output as on round 18.
- All 46 of AJ's mutants and the nine probes give the same output as on round 18 (both run summaries identical;
  55 compared, no reason differs).
- Implementer AV reran the earlier sets that AS ran on round 18 (AH's 55; AF's 34 on the own and the stack copy;
  the round-12 set of 36; m7's 7; X's 49; U's 13; the round-8 set of 44), one test process at a time. No exit
  code or F8 verdict changed. Two reason lines (r12_namedexpr_dec and x_m1) listed the same two clauses in the
  other order, which led to the order fix above. The m7 output and the round-8 log are byte-identical to AS's.
  These sets do not reach the round-19 changes, so they show only that nothing older moved.
- After the order fix, on a fresh copy: own tree rc 1, 12 of 12 fail, page 3 pass, 7 fail; stack copy rc 1, 10
  of 12 fail, page 5 pass, 5 fail. AU's 51 rerun on the final copy (after the order fix): 51 results, the same exit codes and F8 verdicts, and the same full output, as on the copy before it.

**Stated over-matches (exit 2, the safe direction):** as in round 18, plus a response class imported through
another backend module.

**Stated limits:** as in round 18, less the module-level alias, which is now declined.

**Process.** AU used only the .venv Python and deleted nothing outside its throwaway folders.

**no-saved-secrets** on a copy of the changed files: rc 0, no finding.
