Lane A1 / reviewer AQ

# Cold review of 5e69003 (answer-path fault register)

Method: scratch copy of the worktree; each mutant replaces the 429 handler block of backend/main.py (the F8 target) and
runs the backend register once, offline, under unshare, with the project .venv python. Baselines reproduced: own tree
backend rc 1, 12/12 fail; page 3 pass, 7 fail. (Stack baseline not rerun; the commit does not change the page file.)
All findings are in F8's text reader. Mutant "old text" = the original 429 sentence (ten inquiries / signing in).

## Findings

### AQ-1 IMPORTANT, false pass: a helper's own binding of a module-literal name is read as the module's literal
`_resolve_str` looks a bare Name up in `_MAIN_LITERALS` before anything else, so a name the helper itself binds
(local assign, parameter with no literal bound, `with`/loop target) reads as the MODULE's string.
`_binds_name` is applied to the helper's NAME only, never to the names it reads. Round 17 added the open-helper check
for called names but left this.
- Mutant h1: module `_LIMIT_MSG = "<neutral new text>"`; `def _limit_text(request): _LIMIT_MSG = "<old text>"; return _LIMIT_MSG`;
  handler `content={"detail": _limit_text(request)}`.
  Result: `85: PASS F8 ...` (rc=1 from the other 11). Visitor sees the OLD text.
- Mutant p1: same module literal; `def _limit_text(request, _LIMIT_MSG): return _LIMIT_MSG`, called as
  `_limit_text(request, _old())` where `_old()` returns the old text (unread, so UNREAD, but `_resolve_str` runs before
  the UNREAD test). Result: `PASS F8`. Visitor sees the old text.
- Mutant h2: the same shadow in the handler itself (older than this round, same class). Result: `PASS F8`.
- Mutant g1: `global _LIMIT_MSG` plus store inside the helper: `FAIL F8 ... could not be read`, rc=2. Correct (OK).
Fix shape: in a helper/handler, a Name the scope binds reads as unreadable (or from SUBST only), never from `_MAIN_LITERALS`.

### AQ-2 IMPORTANT, false fail (judged exit 1, not exit 2): the same shadow in the other direction
- Mutant h4: module `_MSG = "<old text>"` (a plausible refactor leaving the old constant in place);
  `def _limit_text(request): _MSG = "<new neutral text>"; return _MSG`.
  Result: `85: FAIL F8 ... 429 text read=True`, rc=1 (not 2). A correct fix is reported as the fault still present,
  with no "could not judge" signal. Same root as AQ-1.

### AQ-3 IMPORTANT, false pass: a helper with no `return` reads as the empty text
`_helper_text` joins the texts of the helper's `return`s; a helper that delivers its text by `yield` has none, so it
reads "" and counts as "does not say it".
- Mutant y1: `def _limit_text(request): yield "<old text>"`; handler `content={"detail": "".join(_limit_text(request))}`.
  Result: `85: PASS F8`, rc=1. At run time `"".join(generator)` gives the OLD text to the visitor.
  (The `"".join` is read as a method on readable text "" with the helper's "" as its argument.)
- Mutant n1: `async def _limit_text(request): yield "<old text>"` awaited in the handler. Result: `PASS F8`. At run time this
  is a TypeError (500), so the visitor sees an error, not the old text; a broken fix passes. NIT by itself.
Fix shape: a helper with a `yield` (or with no `return` of a value) is refused ("it yields" / "it returns nothing").

### AQ-4 IMPORTANT, false pass: a delegate used AS the response is read by its call arguments only
At `top=True` a call to a main.py function (not a method) takes `parts = args`. The delegate's own body is not read as
text (its return carries no 429 constant, so it is not in `rets_429`).
- Mutant d1: `def _limited(status, why=None): return JSONResponse(status_code=status, content={"detail": "<old text>"})`;
  handler `return _limited(429, "<neutral new text>")`. Result: `85: PASS F8`. Visitor sees the OLD text under the new
  argument (the argument is read, the body ignored).
- Mutant d2: `return _resp(request).init_headers(status_code=429)` with `_resp` returning the old text response.
  Result: `PASS F8` (the receiver is probed, reads None, then `top` falls back to args). Contrived name, same cause.
Pre-dates round 17 (the `top` rule), but it is a live false pass in the helper-reading code this round extends.
Fix shape: at top, a call whose function is a main.py def reads that def's own returns (or exits 2).

### AQ-5 NIT, exit 2 beyond the stated over-match: a sync helper that returns an awaitable
- Mutant s1: `def _limit_text(r): return _limit_async(r)` with `async def _limit_async`, handler `await _limit_text(request)`.
  Valid at run time. Result: `FAIL F8 ... (main.py helper not read: _limit_text, it is awaited and not async)`, rc=2.
  The message is true to the rule; the rule is stricter than Python. Rare shape.

## Checked and OK
- Correct fix, async helper awaited inside an f-string (`f"Note: {await _limit_text(request)}"`): `PASS F8` (mutant c1).
- Param default shadowing a module literal (`def _limit_text(request, _LIMIT_MSG="<new>")`, module holds old text):
  `PASS F8`, correct (mutant h3; SUBST wins).
- Sync-awaited, async-not-awaited: refused with the right helper and the right reason (s1 line above; the reason
  line names only helpers actually refused). Async-not-awaited reads None, so exit 2.
- `_REFUSED` is filled only during the one F8 read (the only `_text_of` callers are lines 1791, 1842 and its own probe),
  so no stale entry from another path; a swallowed probe (`_helper(x).meth(...)`) records a refusal that is never printed
  because the read still succeeds, not a wrong message. A refusal is printed only while the text is unread.
- `global` store of a literal name inside a helper exits 2 (g1). Helper through dict/class attribute/`partial`/`asyncio.run`
  reads None (fail closed, by reading the code: Attribute/Subscript/foreign Call paths return None).
- Helper defined after use, `_HELPERS_OPEN` pop on exception (try/finally), four-deep limit: read, no fault found.
- Over-match of an outer open helper's binding: only fires when a local name equals the CALLED helper's name; I found no
  plausible correct main.py beyond what the commit states.

Not re-reported: every limit named in the brief's list.

No system Python was used (only the project .venv python and `uv run --no-project python -B` for the splice script), and nothing was deleted outside my throwaway folders.

## Disposition (Lane A1, 2026-12-22 17:40 CST)

The eighteenth review found four ways the register misjudges F8, all in its reader of the 429 text.
- **AQ-1, a false pass.** A name that main.py binds to a module-level string was read as that string even when the
  handler or the helper being read binds the same name itself: a local assignment, a parameter, a loop target. A
  helper that sets its own `_LIMIT_MSG` to the old text and returns it was read as the module's new text (h1, p1,
  and h2 in the handler itself).
- **AQ-2, a false fail.** The same cause in the other direction. A module constant left holding the old text, beside
  a helper whose own `_MSG` holds the new text, was judged a fault (exit 1) when it should not have been judged at
  all (h4).
- **AQ-3, a false pass.** A helper that yields its text has no `return`, so it read as "" (y1, and n1 as an async
  generator).
- **AQ-4, a false pass, older than round 17.** At the top of the 429 response, a call was read by its arguments
  only. So `return _limited(429, "<new text>")` passed while `_limited`'s own body sent the old text (d1). The same
  happened for a method on a call's result, `_resp(request).init_headers(...)` (d2).

There was also a NIT, AQ-5: a sync helper that returns an awaitable, awaited, exits 2. Round 18 was written by Lane
A1 and gets its own cold review.

- **AQ-1 and AQ-2, fixed.** A bare name is read as main.py's module-level string only when no code on the read
  binds it: not the handler, not a delegate, not a helper open on the read. The same holds for the module root of
  `m.NAME`. Otherwise the name is unreadable, so F8 cannot judge (exit 2), and the reason names it: "the 429 text
  could not be read here (a name main.py binds to a string is bound again in the code read: _LIMIT_MSG)". h1, p1,
  h2 and h4 now exit 2 with that reason. h3, a parameter whose default holds the new text, still passes, because a
  name bound by the call or its default is read from that binding first.
  Stated over-match: every scope on the read is checked, not only the one that holds the name. So a helper that
  binds the name to the new text, beside a module that holds the new text, also exits 2 (r18_shadow_both_new).
  The controls r18_mod_ok and r18_mod_old (a module string the code does not rebind) exit 1, with F8 PASS and F8
  FAIL respectively.
- **AQ-3, fixed.** A helper is declined when it yields ("it yields"), or when it has no `return` of a value ("it
  returns no value"). y1 and n1 now exit 2 with "main.py helper not read: _limit_text, it yields". r18_noreturn
  (`pass`) and r18_bare_return (`return`) exit 2 with "it returns no value".
- **AQ-4, fixed.** At the top of the 429 response, a call's arguments are read only when it is called by a plain
  name or dotted path (`JSONResponse`, `_fr.JSONResponse`) whose root is not a function defined at the top of
  main.py. Otherwise the call is declined and named. d1 and d2 now exit 2: "main.py helper not read: _limited, the
  429 response is built by a main.py function or by a method on a call's result, and only a response class's
  arguments are read".
  Stated over-match: a correct fix that builds its response in a main.py function exits 2 (r18_resp_helper_new).
  The controls r18_dotted_ok and r18_dotted_old (a response class by a dotted path) exit 1, with F8 PASS and F8
  FAIL respectively.
  Not solved: a module-level name bound to something else that builds the response (`make = partial(...)`) is read
  by its arguments, as before.
- **AQ-5, stated, not changed.** s1 exits 2 with the reason "it is awaited and not async". The rule is stricter
  than Python; the shape is rare.

**Reruns on a round-18 copy.**
- Own tree: rc 1, 12 checks, 12 fail; page 3 pass, 7 fail. Stack copy: rc 1, 10 of 12 fail; page 5 pass, 5 fail.
  Unchanged.
- AQ's 12 mutants: h1, p1, h2, h4, y1, n1, d1 and d2 exit 2, each with the reason above. c1 and h3 exit 1 with F8
  PASS. g1 and s1 exit 2, as before. Lane A1's 8 controls: r18_mod_ok and r18_dotted_ok exit 1 with F8 PASS;
  r18_mod_old and r18_dotted_old exit 1 with F8 FAIL; r18_shadow_both_new, r18_noreturn, r18_bare_return and
  r18_resp_helper_new exit 2, each with the reason quoted above.
- AN's 71 mutants and Lane A1's 10 from round 17, on both the own and the stack copy: all 81 give the same exit
  code, F8 verdict and reason line (its first 420 characters, as recorded) as on round 17, and own and stack agree.
- All 16 of AM's mutants, on both copies, give the same output as on round 17 (exit code and F8 verdict, the run
  summaries are identical), and on the own copy the same first F8 line.
- All 46 of AJ's mutants and the nine probes give the same output as on round 17 (both run summaries identical; 55 compared, no reason differs).
- Implementer AS reran the earlier sets that AP ran on round 17 (AH's 55; AF's 34 on the own and the stack copy; the round-12 regression set of 36; m7's 7; X's 49; U's 13; the round-8 set of 44): no exit code, F8 verdict or reason line changed, one test process at a time. I checked three of these myself: the m7 output and the round-8 log are byte-identical to round 17's, and the F8 lines of AH's first 16 logs match one for one. These sets do not reach the three round-18 changes, so they show only that nothing older moved.

**Stated over-matches (exit 2, the safe direction):** as in round 17, plus two more: a name bound both in main.py
and anywhere in the code read, and a 429 response built by a main.py function.

**Stated limits:** as in round 17, plus a module-level alias that builds the response.

**Process.** AQ used only the .venv Python and `uv run --no-project python -B`, and deleted nothing outside its
throwaway folders.

**no-saved-secrets** on a copy of the changed files: rc 0, no finding.
