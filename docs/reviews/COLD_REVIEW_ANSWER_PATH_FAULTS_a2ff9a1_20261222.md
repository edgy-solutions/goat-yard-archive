# Cold review of a2ff9a1 (Lane A1, answer-path fault register)

Method: scratch copies of the worktree (own) and the stack, offline under `unshare -rn`. Mutants are in
the reviewer's scratch folder, not committed (m/*.txt are the edits, mut.py applies them, res_<name>.{b,f}.log are the results).
Baselines reproduced: own backend rc 1 (12/12 fail), page 3 pass / 7 fail. Stack backend rc 1 (10/12), page 5 pass / 5 fail.

## Findings

### I-1 IMPORTANT, false pass: F8 `branched` counts any context `if` with a return, whatever the return says
Mutant F8a (main.py handler, text untouched):
    if exc.detail is None:
        return JSONResponse(status_code=500, content={"detail": "error"})
    return JSONResponse(... same "ten inquiries ... signing in" text ...)
Result: F8 PASS (own: 11/12 fail; stack: PASS too). Fault remains: every limited visitor still gets the same
"sign in" text, including a signed-in one. Visitor sees: unchanged 429 text. The rule does not ask that the
branch return the PHRASE-bearing text, or that a different text reach a different visitor. Fix: require the
`if` body/orelse to contain a return whose value holds a phrase constant, or two returns with different
constants.

### I-2 IMPORTANT, false pass: page F5 reads the reasoning regexes from comments
Mutant P1: a JSX comment `{/* old: response.reasoning.split(/(\[[A-Za-z0-9_]+_S\d+\])/g).map(... part.match(/^\[([A-Za-z0-9_]+_S\d+)\]$/); */}`
placed before the real line 838 (real regexes unchanged, still upper-case S only).
Result: precondition ok, page F5 PASS (page 4 pass / 6 fail). Cause: R_SPLIT/R_MATCH are read from `APP`,
not `APP_CODE` (the comment-stripped copy added by this same commit for the badge), and `indexOf` takes the
first match. Visitor sees: a chapter-end label still vanishes from "What the system reviewed", yet the register
says F5 page half is fixed. Fix: read from APP_CODE.

### I-3 IMPORTANT, false pass: F3 badge order strips only block comments, not `//` lines
Mutant P3: real badge changed to `response.verified === true ? (` (still green for evidence=[]), and the
evidence-first order put in a `//` line inside a JSX expression `{ // ... null}`.
Result: precondition ok, BADGE_SHAPE='#30', F3 badge test PASS ("fixed on this tree by #30"). Visitor sees:
"No relevant commentary found." under the green "Verified Source". The I6 fix covers `/* */` and `{/* */}`
only; App.tsx's own badge already holds `//` comment lines (App.tsx ~713). Fix: strip `//` comments too (as ALL_SRC does), or
anchor on JSX tags.

### I-4 IMPORTANT, false fail: F8 does not know helper calls, so a real branched fix still fails
Mutants F8b `if anon_limit_key(request) is None: return JSONResponse(429, {"detail": "...fifty inquiries per day..."})`
and F8d `if _is_signed_in(request): return ...`, then the old text. Result: F8 FAIL with composed=False
branched=False, names []. CONTEXT is a closed list (user_id, state, limit, ...); `request`, `exc` and helper
names are not in it, so a correct fix that asks a helper who is limited reads as "no variation". The stated
limit only names "a deeper flow". Fix: treat `request` and `exc` themselves as context (any `if` that tests them).

### I-5 IMPORTANT, false fail: page F5 and its precondition fail when the regexes move to constants
Mutant P2 (correct fix): `const REASON_SPLIT = /(\[[A-Za-z0-9_]+_S\d+\])/g;` and `REASON_MATCH` declared above, then
`response.reasoning.split(REASON_SPLIT).map(... part.match(REASON_MATCH)`. Result: PRECONDITION fails
("reasoning regexes not read: split=undefined match=undefined") and F5 fails: pass 2 / fail 8. The read needs the
literal inline on one line, `.split(/.../g).map` followed by `part.match(/.../);`. The I3 fix removed the
over-specific literal but kept an over-specific shape. (The backend side has no such coupling.)

### I-6 IMPORTANT, false fail: F2 main.py rule, assignment shapes
Mutant F2a: `answer, verified = "The verifier could not confirm the quotation.", False` (tuple target) in the
`if "Verification Failed:"` block. Backend F2 x2 FAIL and page F2 FAIL, both halves, though the visitor gets a clean
sentence. The rule needs `ast.Name` as the target, and the page rule needs `answer =` at line start.
Mutant F2b: `answer = answer.split("Verification Failed:")[0].strip() or "<clean sentence>"` : FAIL both halves. Here the
I7 change ("a new value built from `answer` is no fix") rejects a real fix; it also rejects a regex sub. This is
the price of I7, but it is not named as a limit in the code comment.

### N-1 NIT, false pass: F2 I7 laundering and dead code
F2c `_old = answer; answer = _old` in the block: backend and page both PASS (fault remains). F2d
`if False: answer = "x"` inside the block: both PASS (ast.walk reads nested dead branches). Both are contrived.

### N-2 NIT, false pass: F8 `composed` accepts any call/IfExp that holds a phrase and a context name
E.g. `print("signing in ... ten inquiries", exc.detail)` as a statement ends the walk at the stmt, so it does not
count (F8c: FAIL, correct). But `_pick("...signing in...", exc.detail)` or `"..." if exc.detail else "..."` with
equal arms passes. Same class as the stated limit "two branches that return the same phrases". Not proven with a
run; read from code (Call/IfExp are in _COMPOSE, tested by names only).

## Checked OK
- Baselines reproduce on both trees (own 12/12 and 3/7; stack 10/12 and 5/5).
- F8c: a context name used only in a `print(...)` statement is not a fix (FAIL). F8 "beside" field in a dict
  is stopped by _STOP (I1 held in the prior review's mutant; not rerun).
- Exit codes: none of the nine mutants produced exit 2; all rc=1. The 12-check count held in every run.
- Page F2 and backend F2 agree on each F2 mutant (a, b FAIL; c, d PASS), so the halves are consistent.
- The I6 badge fail-on-null assert works for a missing shape (precondition and F3 both fail when labels move).
- The control inside the reasoning precondition (split/match of a normal label) is sound.
- No `rm -rf`, no network, worktree untouched.

## Disposition (Lane A1, 2026-12-22 09:47 CST)

Recorded with the commit that fixes it. Every mutant above was replayed from the review's own copies, with
the new test files put on top, offline. The rounds before this one were replayed too, and none changed
except where stated below. Baselines are unchanged: this branch backend rc 1, 12/12 fail; page 3 pass, 7 fail.
Stack copy: backend rc 1, 10/12 fail; page 5 pass, 5 fail.

- **I-1, fixed.** A branch counts only when it returns a 429: a 429 constant, or a name holding "429", in the
  returned expression. F8a (`return JSONResponse(status_code=500, ...)` under `if exc.detail is None`): F8 fails
  (was a pass). The I2 early return of the last round, which returns a 429, still passes.
- **I-4, fixed.** Context is anything read from the handler's own parameters (`request`, `exc`), or
  getenv, environ and settings, not a closed list of words. F8b (`anon_limit_key(request)`) and F8d
  (`_is_signed_in(request)`): F8 passes (was a fail). F8c (the text and context in a `print` statement): F8 still
  fails. A call is composing now only when the text is its receiver (`.format`). Text passed as an argument
  sits beside the call's other arguments, as in a dict.
- **I-2, fixed.** The reasoning regexes are read from the comment-stripped code. P1 (a widened regex in a JSX
  comment, real regex unchanged): page F5 fails (was a pass).
- **I-3, fixed.** `//` line comments are stripped too: a `//` at line start or after whitespace, so `https://`
  and `\/\/` in a regex are kept. P3 (the order in a `//` comment, real badge green on no evidence): the badge
  precondition and the F3 badge test both fail (were both a pass).
- **I-5, fixed.** A regex argument that is a name is followed to its `const NAME = /.../flags`. P2 (both
  regexes widened and moved into constants): precondition passes, page F5 passes (were both a fail).
- **I-6 and N-1, fixed on the backend by running the block.** main.py's `if "Verification Failed" ...` blocks in
  `search` are executed with `answer` set to bot's real answer. F2 judges the text they leave.
  - Unknown names are stand-ins. main.py's top-level literal constants are supplied. `re` and `json` are real.
  - A block that cannot run here fails F2 and says why. It never passes.
  - F2a (tuple target), F2b (a split with a clean fallback) and F2e: backend F2 ×2 pass (F2a and F2b were fails).
  - F2c (`_old = answer; answer = _old`) and F2d (`if False:`): backend F2 ×2 fail (were passes).
  - The last round's `answer = answer` and `answer = answer.strip()` still fail. A fixed text still passes.
- **I-6 on the page: deferred, stated.** The page renders a plain string put in `answer` and judges it.
  Any other assignment with `answer` left of the `=` (a tuple target included) passes the page half with a
  diagnostic: the backend half runs the block.
  - So F2a, F2b and F2c pass the page half. The page half alone passes the alias and the no-op; the backend
    half fails them. Read the two together.
  - F2d (`if False: answer = "x"`) also passes the page half, which reads lines, not control flow.
- **N-2, stated.** Two arms of a conditional, or two branches, that give the same phrases read as varying.
  The F8 comment names it, with three more limits:
  - context that does not tell who was limited (`request.url`) still counts;
  - a helper called with the text as an argument reads as not composed;
  - a test on an unknown name in main.py's failure block is taken as true.
