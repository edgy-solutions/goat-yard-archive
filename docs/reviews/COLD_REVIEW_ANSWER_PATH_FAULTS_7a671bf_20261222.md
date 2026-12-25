# Cold review of 7a671bf (Lane A1, answer-path fault register)

Method: scratch copies of the worktree and the stack, offline under `unshare -rn`; mutants are edits to a
copy (the reviewer's scratch folder holds m/*.py and res_<name>.{b,f}.log). Worktree untouched, no rm -rf.
Baselines reproduced: own backend rc 1 (12/12 fail), page 3 pass / 7 fail. Stack backend rc 1 (10/12 fail),
page 5 pass / 5 fail. No mutant produced exit 2 except the hang in N-4.

## Findings

### I-1 IMPORTANT, false pass: F8 judges only the handler body, so moving the text to a module constant passes
Mutant b1: main.py handler returns `{"detail": RATE_TEXT}`, with `RATE_TEXT = "... ten inquiries ... signing in ..."`
defined above it. Nothing else changed.
Result: F8 PASS (own tree; every other check as at baseline). Cause: `handler_text` is built from string constants
inside the handler; with the phrases outside it, the clause `not (signing in and ten inquiries)` is true. The
precondition ("at least one string constant") is met by the "detail" key. Visitor sees: unchanged, a signed-in visitor
at the 100/day limit is still told to sign in and that the limit is ten. Not a stated limit (the stated ones are
about context flow, not where the text lives). Fix: resolve Names in the handler to main.py's top-level literals
before reading phrases and before `_composed`, or assert the phrases appear in no literal reachable from the handler.

### I-2 IMPORTANT, false pass: F2 runs an opaque stand-in and `str()` / f-string turns it into clean text
Mutant a4: block gets `answer = f"{_scrub(answer)}"`, with `def _scrub(a): return a` in main.py (a no-op).
Result: backend F2 x2 PASS. The stand-in `_scrub` returns `<opaque>`, and the f-string makes it the str
"<opaque>", which passes the `isinstance(out, str)` guard and has no "Verification Failed". The answer sent is
still bot's failure sentence. Visitor sees: "Verification Failed: ... Missing: ['']" under Unverified.
The disposition names "an answer set from a helper this file cannot run is not a string, and the check fails", and
that holds only when the helper's result is assigned bare. Wrapped in `str(...)`, `f"{...}"`, `"%s" %`, `.join`, the
read is a pass. Fix: after the run, also reject any answer containing "<opaque>" (cheap), or make `_Opaque.__str__`
and `__format__` raise.

### I-3 IMPORTANT, false fail: F2 cannot run a correct block that names a constant it cannot supply
Mutant a1: top-level `CLEAN_TEXT: str = "I could not confirm that quotation against Gill."` (annotated), block
`answer = CLEAN_TEXT`. Result: F2 x2 FAIL, "main.py's block sets answer from something this file cannot run: <opaque>".
`_MAIN_LITERALS` takes only `ast.Assign`, so `ast.AnnAssign` is skipped. The same fail follows from the likelier
fix `answer = answer_failure.SOME_SENTENCE` (main.py imports `answer_failure`; an imported name is opaque), which
I did not run separately. Visitor would see a clean sentence; the register keeps failing and never reaches 0.
The message names the cause, so it is not silent. It is the stated "cannot run, fails" limit, but the annotated
constant is a cheap gap in what the file does claim to supply. Fix: add AnnAssign with a value; import real
module-level constants of `from .x import NAME`.

### I-4 IMPORTANT, false fail: F2 runs the block in module scope, so a comprehension or generator fails under Python 3.11
Mutant a3: top-level `BAD_WORDS = ("Verification", "Failed:", "Missing:")`, block
`answer = " ".join(w for w in answer.split() if w not in BAD_WORDS)`.
Result: F2 x2 FAIL, "could not run here: NameError: name 'BAD_WORDS' is not defined". The generator body reads
names through the real globals dict (`_BLOCK_GLOBALS`), not the `_BlockNames` locals; same for any lambda or nested
def. Python here is 3.11.1. A correct fix reads as broken. Control a7 (a generator that reads no outer name)
passes. Fix: pass a single mapping as globals (a dict subclass with `__missing__`) rather than globals+locals,
or compile the block inside a function.

### N-1 NIT, false fail: a failure block whose test does not hold the literal "Verification Failed" is never run
Mutant a5: `if answer.startswith(FAIL_PREFIX):` with `FAIL_PREFIX = "Verif" + "ication Failed"`, block sets a clean
string. Result: F2 x2 FAIL with bot's old text (no block found, so `MAIN_SENT = p_f2.answer`). Contrived; the
same blind spot exists for any replacing line outside an `if` that holds the literal.

### N-2 NIT, false fail: F8 counts a branch only when it returns 429 by constant or a name holding "429"
Mutant b2: `if getattr(request.state, "user_id", None): return JSONResponse(status_code=exc.status_code, ...)`
then the old return. Result: F8 FAIL (branched=False, names exc/request). Control b3, same with `status_code=429`:
F8 PASS. A status taken from the exception is a correct fix that reads as none. Rare.

### N-3 NIT, false pass (page half alone): F2 defers on any line with `answer` left of a `=`, keyword arguments too
Mutant p3: block line `log_it("unverified", answer=answer)`; the line's text before the first `=` is
`log_it("unverified", answer`, which holds `answer`. Result: page F2 PASS (diagnostic, no render). The backend half
still FAILs on it (the call leaves answer alone), so the pair fails; the page file alone, run by itself, passes on a tree with
the fault. The disposition states deferral for assignments, not for calls.

### N-4 NIT, no exit code: the block is run with no time limit
Mutant h1: block ends with `while _retry_pending(): answer = answer.strip()`. `_retry_pending()` is opaque, so
always true. Result: the backend file hangs (killed by `timeout`); no exit 1 or 2. Fix: `signal.alarm` around
`exec`, or `sys.settrace` step cap, mapping to the "could not run" failure.

### N-5 NIT, false pass (page): the `//` strip needs a space or line start, so `;//` hides a badge order
Mutant p1: a line `const _x = 1;// {(response.evidence?.length ?? 0) === 0 ? ( No Passage Quoted ) : response.verified ? ( ✓ Verified Source ) : ...`
before the card, and the real badge changed to `response.verified === true ? (`.
Result: preconditions pass, BADGE_SHAPE '#30', page F3 badge test PASS. Real badge is green on evidence=[], so
a visitor sees "No relevant commentary found." under "Verified Source". `ALL_SRC` in the same file uses
`(^|[^:])//`, which would catch it; two rules for one idea. Not found in today's App.tsx (a scan of lines with
a `//` after text found no such shape). Fix: use `(^|[^:])\/\/` for APP_CODE, accepting a `://` loss only.

## Checked OK
- Baselines (own and stack) reproduce; check count held at 12 in every run; none of the above gives exit 2.
- Executing the block: F2 a1-a7 above; an in-block `return` (a2) fails with the message "'return' outside function",
  never passes; F2 on the stack passes both checks (no block there; bot sends CITATION_CHECK_FAILED).
- Control: a correct block with a plain string and no outer names passes (a7).
- Stand-ins in the opposite direction: a test on an unknown name is taken as true (stated), `not <unknown>` is
  false; I did not find a clean answer read as broken by these beyond I-3/I-4.
- F8: `status_code=429` branch on `request.state` passes (b3); a 500 return does not count; text in a module
  constant is the gap (I-1).
- Page reasoning regexes: comments stripped first; named constants followed (disposition's P1 and P2 not rerun).
- Comment stripping does not damage today's App.tsx: no code line loses text to the `//` rule (node scan), and no
  `/*` appears outside comments. A string containing ` //` or `/*` would still be cut; none exists.

## Already stated, not re-reported
Unknown names in a block are taken as true; a helper called with text as an argument reads as not composed;
`request.url` counts as context; two branches giving the same phrases read as varying; page F2 passes any
non-literal assignment (backend judges it); `if False:` passes the page half; unrunnable block fails F2.

## Disposition (Lane A1, 2026-12-22 10:04 CST)

Recorded with the commit that fixes it. Each mutant above was rebuilt from its description and replayed
offline with the new test files, together with my own variants of each and with each new guard removed in turn.
The earlier rounds' mutant sets were replayed too: their outcome lines are byte-identical to the round before.
Baselines are unchanged. This branch: backend rc 1, 12/12 fail; page 3 pass, 7 fail. Stack copy: backend rc 1, 10/12
fail (F2 passes there, with its note); page 5 pass, 5 fail.

- **I-1, fixed.** F8 reads a phrase from a string in the handler, from a constant main.py defines (plain or
  annotated), or from one it imports from a sibling module (`from .m import NAME` or `m.NAME`). b1 (the text
  moved to a module constant): F8 fails (was a pass). The same text moved to a constant of an imported module: F8 fails.
- **I-2, fixed.** A stand-in prints as a fixed marker, and an answer that holds the marker fails F2 with "a
  stand-in reached the text". a4 (`f"{_scrub(answer)}"`) and the same through `"%s" %`: F2 x2 fail (were a pass).
  With this guard removed, a4 passes again.
- **I-3, fixed.** Annotated constants are supplied, and so are constants imported from a sibling module. a1
  (`CLEAN_TEXT: str = ...`): F2 x2 pass (was a fail). `answer = answer_failure.X` and `from .answer_failure
  import X`: F2 x2 pass.
- **I-4, fixed.** The blocks run in one plain globals dict, so a generator, lambda or nested def reads the same
  names. a3 (generator reading BAD_WORDS): F2 x2 pass (was a fail); a6 and a7: pass. With main.py's constants left
  out of that dict, a3 fails again.
- **N-1, stated.** A block is found only by the literal "Verification Failed" in its `if` test. a5 still fails
  F2, and the read-through names the limit. An in-block `return` (a2) fails with "'return' outside function",
  and the read-through names that too.
- **N-2, fixed.** A 429 may be `<parameter>.status_code`. b2: F8 passes (was a fail); b3: pass. With the rule
  removed, b2 fails again.
- **N-3, fixed.** The page half's deferral skips a `=` inside an open bracket, so a keyword argument is not an
  assignment. p3: page F2 fails (was a pass). With the bracket rule removed, p3 passes again.
- **N-4, fixed.** Each block runs under a 5 s timer, and a block that runs longer fails F2 with "could not run".
  h1: F2 fails in about 5 s, exit 1, no hang. The page half still passes h1 alone (deferral), as stated.
- **N-5, fixed.** The page's code-only text strips `//` by the same rule as the full source (`(^|[^:])//`). No
  line of today's App.tsx differs under the new rule, here or on the stack. p1: precondition 2 and the badge
  test fail (were a pass). With the old rule back, p1 passes again.
