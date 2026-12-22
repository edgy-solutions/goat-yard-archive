Lane A1 / reviewer AN
# Cold review of cab760f (answer-path fault register)

Method: a scratch copy of the worktree (own) and the stack copy, both in the reviewer's scratch folder. A base "fix" (a handler that branches on `request.state.user_id` and says neither phrase) was made by a patch script, plus one mutant per route. Each mutant ran with the brief's command (offline, `unshare -rn`, the .venv python, `-B -E -s`). The worktree was not edited.

Baselines reproduced: own backend rc 1, 12/12 fail; own page 3 pass, 7 fail; stack backend rc 1, 10/12 fail (F2 pair pass); stack page 5 pass, 5 fail. The base fix gives c0: rc 1, "PASS F8".

## Findings

### AN-1 IMPORTANT, false pass: a helper read through a helper is read as the top-level def, though a local binding shadows it
`_helper_text` refuses a helper when the helper's own name is bound inside the handler or a delegate (`_binds_name(x, f.name) for x in FNS`). It does not look inside the helper being read. A name that helper calls, but binds itself (parameter, nested def, assignment, loop target), is read as the main.py top-level def of that name. `UNREAD` is also consulted only for names used as values, never as call targets.
Mutants (main.py has a top-level `_msg` with the NEW text and `_old_msg` with the OLD text; the handler returns `{"detail": _limit_text(request[, _old_msg])}`):
- h_shadow_param: `def _limit_text(request, _msg): return _msg(request)`, called as `_limit_text(request, _old_msg)`. Result rc 1, "PASS F8".
- h_shadow_nested: `_limit_text` has a nested `def _msg(r): return OLD`. Result rc 1, "PASS F8".
- h_shadow_local: `_msg = lambda r: OLD` inside `_limit_text`. Result rc 1, "PASS F8".
- h_shadow_loop: `for _msg in (_old_msg,): pass` inside `_limit_text`. Result rc 1, "PASS F8".
Visitor: a limited visitor sees "...ten inquiries per day... signing in" (the old text, to everyone); F8 says fixed. Control c0 (no shadow) passes for the right reason; the same shapes with the shadow on the handler or a delegate exit 2 (round 14).
This is not new in round 16 (the one-step helper read is round 12/14), but it is the same class that round 16 closes for stores. A plausible careless shape: a helper parameter named like a top-level def.
Fix sketch: in `_helper_text`, refuse (return None) when `_binds_name(f, g)` holds for the open helper f and any main.py def name g called in its returns, and when a call target is in `UNREAD` or `SUBST`. Better: apply `_binds_name` to every def in `_HELPERS_OPEN` as well as FNS.

### AN-2 NIT: reason message for a helper refused by `_TOUCHED` names neither the helper nor the store
Mutant h_store (`_h.m._limit_text = _old_text` on a SimpleNamespace; helper `_limit_text` returns the new text). Result rc 2; the F8 line says only "the 429 text could not be read here; composed=False branched=False 429 text read=False (returns: 1)". `_DEFS_UNSURE` lists only FNS (handler, delegates), so the "stored to" list that appears for the handler never names a helper. Same text for h_touch_root (`_limit_text.cache = 1`, rc 2). The exit code is right (2); the operator is not told which helper or which line.

### AN-3 NIT: a correct fix with an async helper exits 2
Mutant h_await: `async def _limit_text(request)` returning the new text; handler `{"detail": await _limit_text(request)}`. Result rc 2, "429 text could not be read here". `_helper_text` strips an `Await` on the helper's own returns, but `_text_of` does not strip one on the call in the handler's content. The stated limits cover "a call to anything not defined in main.py"; this helper is defined in main.py.

### AN-4 NIT (inside the stated string rule, but worth a line in "does NOT do"): `RATE_LIMIT = os.getenv("RATE_LIMIT", ...)`
Mutant s_env: a module-level `RATE_LIMIT = os.getenv("RATE_LIMIT", "10/day")` anywhere in main.py makes the string equal a module-level name, so F8 exits 2 ("main.py uses the string 'RATE_LIMIT'"). s_env2 (`_RL = os.getenv("RATE_LIMIT", ...)`) passes. The env-name-equals-constant idiom is the commonest way to put "the configured limit" into the text. The message says what happened; nothing is wrong, only likely to be hit.

## Checked and OK (each with a mutant)
AM-1 (annotation walruses): a walrus `(custom_rate_limit_handler := _old_h)` in a positional, positional-only, keyword-only, `*args`, `**kwargs` annotation, a return annotation, an `async def`, a module-level `AnnAssign`, an `AnnAssign` under a top-level `if`, a def under a top-level `try`, a decorated def, a subscript in an annotation, an f-string annotation, a comprehension in an annotation, a lambda default, a class-base expression, `AnnAssign` whose own target is the walrus name: all rc 2 with "read by a def that may not be what runs". Other rebinds also rc 2: `match` capture, a mapping-pattern capture, `with ... as`, `except* ... as`, `global` in a class body. A literal rebound by an annotation walrus (`_RL_TEXT := ...`, l_walrus) gives rc 2; the unrebound literal control (l_ok) passes.
Controls that are NOT swaps pass, as they should: a walrus in a method annotation inside a class body, in a class-body `AnnAssign`, in a def nested in a function, in a lambda body or a comprehension inside a lambda, in a class-method default (a_clsbody, a_clsann, a_nested, a_gen, a_lamann, a_default_cls: rc 1, PASS).
AM-2 (helper in `_TOUCHED`): the store `_h.m._limit_text = ...` and `_limit_text.cache = 1` both rc 2; a store of another name (`_h.m.other = 1`, h_store_ok) passes.
AM-3 (dotted parts): with `import slowapi.errors` and the registration `slowapi.errors.RateLimitExceeded`: control d_ok passes; `_s = slowapi; _s.errors = None`, `_s.errors.RateLimitExceeded = None`, `_c = slowapi.errors; _c.RateLimitExceeded = X`, and `app.state.errors = 1` all rc 2, and the reason names the stored attribute (`errors`). The last is the stated middle-part limit. A string "errors" or "slowapi" passes for a plain-import root (d_str, d_strroot); `slowapi = None` as well turns the root into a non-plain binding and gives rc 2 with "root not bound only by plain `import` statements" (d_strroot_rebound): right in both directions.
AM-4 (comment): `def _t(request: "Request")` gives rc 2 with "main.py uses the string 'Request'". As worded. A string equal to a plain-import name (`{"os": 1}`) passes; `{"app": 1}` and `__all__ = ["app"]` exit 2 (stated); `__all__ = ["os"]` passes.
Plausible correct main.py that still exits 1 with F8 PASS: `app.state.search_engine = None`, `app.state.x = 1`, a logger variable then `_lg.propagate = False`, `@app.middleware("http")`, annotations with `Dict[str, int]`. A store through a call (`logging.getLogger("uvicorn").propagate = False`) rc 2 (stated).
Routes named in the brief, each as a mutant: `contextlib.suppress`, `atexit.register`, `runpy.run_module`, a `match` statement, `_old_h.__class__ = int`, `import main as _self; _self.custom_rate_limit_handler = ...` (rc 2, "a store on _self"), `_K.custom_rate_limit_handler = ...` on a class (rc 2), `custom_rate_limit_handler.foo = 1` (rc 2), `compile("1", "x", "eval")` (rc 2 only because of the string 'eval'; a bare `compile` call is not read, but it swaps nothing alone), a syntax error in main.py (rc 2, "REGISTER CRASHED"). The ones that pass (`contextlib`, `atexit`, `runpy.run_module('json')`, `getattr(app, "state")`) swap nothing without a name, a dunder, a frame or a module-table word, all of which the scan reads. I found no swap of the handler, its literal or the class that passes F8 apart from AN-1 (which swaps the text through a helper, not the handler).
Exit codes: precondition failures, unreadable text and a crash give 2; a read text with the old wording gives a judged F8 fail (rc 1); no run that should be 1 gave 0 or 2 apart from AN-3 and AN-4 (correct fixes that exit 2).

No system Python was used (only the .venv python and shell/node); nothing was deleted outside my throwaway folder, and `rm` was never used.


## Disposition (Lane A1, 2026-12-22 16:59 CST)

The seventeenth review found one way the register passes F8 when it should not (AN-1). A helper the 429 text calls
was read even when a name it calls was bound inside that helper: a parameter (`def _limit_text(request, _msg):
return _msg(request)`), a nested def, a lambda assigned to the name, or a loop target. The register read the
top-level `_msg`, which holds the new text, while the visitor was served the old "ten inquiries ... signing in"
text that the local binding returns. This was not new in round 16; it has been there since helpers were first read.
The review also found three NITs: a helper declined because of a store gave a reason that named neither the helper
nor why (AN-2), a correct fix that awaits an async helper exited 2 (AN-3), and the env-name idiom
`RATE_LIMIT = os.getenv("RATE_LIMIT", ...)` exits 2 under the string rule without a line saying so (AN-4).
Round 17 was written by Lane A1 and gets its own cold review.

- **AN-1, fixed.** `_helper_text` also refuses a helper whose name is bound inside any helper already open on the
  read, as it did for the handler and a delegate. h_shadow_param, h_shadow_nested, h_shadow_local and h_shadow_loop
  now exit 2 ("main.py helper not read: _msg, its name is bound inside the helper _limit_text"). Stated over-match:
  a binding in an OUTER open helper is refused too, though it cannot reach a top-level def's own lookup
  (r17_shadow_outer, exit 2). The control r17_plain_ok (a helper calling a top-level helper) exits 1 with F8 PASS,
  and r17_plain_old (the same with the old text) exits 1 with F8 FAIL.
- **AN-2, fixed.** Each helper the register declines is recorded with its reason, and the F8 reason names them:
  "the 429 text could not be read here (main.py helper not read: _limit_text, main.py stores an attribute named
  like it)" for h_store and h_touch_root. The other reasons are: rebound in main.py, decorated, bound inside the
  handler or a delegate, bound inside an open helper, calls itself or nests past four, async and not awaited,
  awaited and not async.
- **AN-3, fixed.** An awaited call to a main.py helper is read when the helper is async; an async helper called
  without `await`, or a sync helper awaited, is declined, since neither gives text at run time. A helper's own
  `return await _inner(x)` keeps the same rule for `_inner`. h_await now exits 1 with F8 PASS; r17_await_old (the
  old text, awaited) exits 1 with F8 FAIL; r17_ret_await_ok passes and r17_ret_await_old fails; r17_async_unawaited,
  r17_sync_awaited, r17_ret_await_sync and r17_ret_noawait_async exit 2 with the reason naming the helper.
- **AN-4, stated, not changed.** The read-through's round-17 bullet says it: a module-level name assigned from the
  environment, with the env name as the same string, exits 2; a fix should take a variable name that differs from
  the env name. s_env exits 2 and s_env2 exits 1 with F8 PASS, as stated.

**Reruns on a round-17 copy.**
- Own tree: rc 1, 12 checks, 12 fail; page 3 pass, 7 fail. Stack copy: rc 1, 10 of 12 fail; page 5 pass, 5 fail.
  Unchanged.
- AN's 71 mutants and Lane A1's 10 new ones, on both the own and the stack copy: own and stack agree on all 81.
  Against AN's results on cab760f, exactly five differ, all as intended: the four AN-1 mutants (1 with F8 PASS
  becomes 2) and h_await (2 becomes 1 with F8 PASS). The other 66 give the same exit code and F8 verdict.
- All 16 of AM's mutants (the previous review's), on both copies, give the same exit codes and F8 verdicts as on
  round 16: a0, f1, h0, m0 and s2 exit 1 with F8 PASS; m1 exits 1 with F8 FAIL; the other ten exit 2. h1's reason
  now names the helper (AN-2).
- AJ's 46 mutants and Lane A1's nine round-15 probes give the same exit codes, F8 verdicts and reason lines as on
  round 16 (the F8, precondition and could-not-judge lines of all 55 logs are identical).
- The earlier sets, rerun one process at a time by implementer AP on round-17 copies of the round-16 trees (they differ only in the test file): 55, 34 on the own and 34 on the stack copy, 36, 7, 49, 13 and 44 mutants. No exit code and no F8 verdict changed. Reason lines changed in six: two list the same clauses in another
  order (namedexpr_dec, R1_subscript_override), and four that already exited 2 with F8 FAIL now name the declined helper and why (H2_helper_rebound_after, H13_local_shadow, H14_decorated, H15_param_shadow).

**Stated over-matches (exit 2, the safe direction):** unchanged from round 16, plus a name bound in an outer open
helper.

**Stated limits:** unchanged from round 16. A delegate (a function the handler returns the call of) is not checked
for await against its def; a mismatch there is a 500 at run time, which F8 does not read.

**Process.** AN used only the .venv Python and deleted nothing outside its throwaway folder.

**no-saved-secrets** on a copy of the changed files: rc 0 ("no saved Secret").
