# Cold review of a81dc2e (Lane A1, answer-path fault register)

Method: every mutant ran on a fresh copy in the reviewer's scratch folder, offline under `unshare -rn`, with the worktree untouched. Baselines reproduced: own tree backend rc 1 with 12/12 failing and page 3 pass / 7 fail; stack backend rc 1 with 10/12 failing and page 5 pass / 5 fail. In the findings below, "base" means the own tree and "fault" means the fault the check is meant to catch.

Already stated, not re-reported: a test on an unknown name is taken as true; a main.py helper or stand-in-built answer fails the check; the failure block is found only by the literal "Verification Failed" (N-1); page F2 defers any non-literal assignment; F8 reads two branches with the same text as varying, and a helper called with the text reads as not composed.

## IMPORTANT

**I-1  FALSE PASS (backend F2): an opaque stand-in iterated or joined yields "", which reads as clean.**
Mutant: in the failure block, `answer = "".join(_scrub(answer))` with `def _scrub(a): return [a]` added to main.py. The fault is still present, because the answer is unchanged in production.
Result: both F2 checks PASS (rc 1 only from the other checks). `_Opaque.__iter__` returns an empty iterator, so the join gives `""`. That is a str with no stand-in text, so the guard `_OPAQUE_TEXT in out` never fires.
`"".join(x)`, `list(x)`, `sorted(x)` and `"".join(c for c in answer if not helper(c))` are the same shape (`not x` is False).
Visitor sees: "Verification Failed: ... Missing: ['']" under Unverified, with a green register.
The same stand-in path gives a false pass on a block that returns "". The disposition names only "an answer BUILT from a stand-in", not "a stand-in consumed and dropped".

**I-2  FALSE PASS (backend F2): enclosing conditions of the block are ignored.**
Mutant: the whole `if "Verification Failed:" in answer: ... answer = "Unavailable."` block nested under `if False:`.
Result: F2 PASSES. `_failure_blocks()` runs the inner `if` unconditionally. A constant-false or env-gated outer `if` gives the same result.
Visitor sees: unchanged failure sentence, since the replacement never executes.

**I-3  FALSE PASS (backend F8): moved phrase text that is not a plain literal is not seen.**
Mutants (the handler returns 429 with the same text to everyone in each case):
- (a) `RATE_MSGS = {"rl": "...ten inquiries... signing in..."}` with `"detail": RATE_MSGS["rl"]`.
- (b) `from .rate_texts import RATE`, where rate_texts.py has `RATE = " ".join([...])`.
Result: F8 PASSES in both, via the "does not say these phrases" arm. `_resolve_str` handles only a str Constant, a str-valued Name, or `module.NAME` with a str literal. A dict subscript, a joined or concatenated or `dedent`ed constant, `import *` and a class attribute all resolve to nothing, so the phrase text is lost.
The 7a671bf I-1 fix ("moving the text out is not a fix") therefore holds only for plain-literal moves. The fault is unchanged for a visitor: a signed-in visitor at 100/day is told "ten inquiries... sign in".

**I-4  FALSE EXIT 2 (backend precondition): a correct F8 fix that delegates the handler gives rc 2.**
Mutant: the handler body becomes `return _rl(request, exc)`, with `_rl` a module function that varies by `request.state.uid`. The handler then holds no string constant.
Result: rc 2, "PRE-FAIL the handler has at least one string constant". No check is read at all.
The code comment says rewording the handler is a fix and must not exit 2. Moving all text into a helper is the same kind of fix and does exit 2.

## NIT

**N-1  FALSE PASS (page F2 alone): a multi-line keyword argument is read as an assignment.**
Mutant: in main.py, `print_it(\n answer=answer,\n v=verified)` inside the failure block, so the answer is not replaced.
Result: the page test "F2" goes from fail to `ok`, with the diagnostic "assigns answer from an expression the page cannot evaluate". The bracket count is per line, so only the one-line form is fixed (7a671bf N-3).
The register as a whole still fails, because backend F2 judges the real answer. Only the page half is wrong.

**N-2  FALSE PASS (backend F2): literal None globals shadow runtime-set ones.**
`search_engine`, `bot`, `lm_auth`, `lm_anon` and `langfuse_client` are `= None` at module level and set later in lifespan, and `_literals` supplies the None.
Mutant: in the block, `if search_engine is None: answer = "Unavailable."`.
Result: F2 PASSES. In production `search_engine` is set, so the sentence still goes out. The reverse (a fix that uses `bot.X`) hits `AttributeError`, so the check fails and reports "could not run".
This differs from the stated "unknown name taken as true": here the name is known but its value is wrong. The `_literals` docstring does not say that first-assignment-wins is also unchecked: a later non-literal rebind of the same name keeps the earlier literal.

**N-3  FALSE FAIL (backend F2): the natural fix fails.**
Mutant: `answer = answer_failure.user_text("generation_error")`. main.py already calls this function at line 1243.
Result: F2 FAILS with "sets answer from something this file cannot run". The plain constant `answer_failure.TEXT_GENERATION` passes.
This is the stated "helper" limit, but it is the nearest idiom in main.py, so it will probably be hit first. A fix that reads a constant works; one that calls the module's own getter does not.

**N-4  FALSE FAIL (page): the `//` rule strips real code.**
`(^|[^:])//.*$` also removes a `//` inside a string, attribute or regex when it is not preceded by a colon.
Mutant: `<b data-u="a//b"></b>✓ Verified Source` on the badge line of App.tsx (the label is still rendered).
Result: the badge-order precondition fails, because the label is cut off. Page rc 1 with 2 pass / 8 fail, so the test "PRECONDITION: App.tsx has ... three badges" and the F3 badge checks fail for a reason unrelated to the fault.
On today's src the old and new rules strip identical text (a diff over every .ts/.tsx under frontend/src is empty), so nothing breaks now. The same rule is used for `ALL_SRC` (F3 field reads) and `APP_CODE` (the F5 regex lines). The opposite case, a comment glued after a colon (`x ://note`), is kept and could hide an order. Neither is likely.

## Checked and OK

- Baselines reproduce on both trees.
- Timer: a catastrophic regex inside the block (`(a+)+$` on 60 a's) is interrupted. F2 FAILS with "block ran past 5 s", rc 1, and no hang. `finally` restores both the handler and the timer. No later check runs after the block, and the real runs are made before it, so nothing leaks. `_BlockTimeout` is an Exception and is caught. Unlike a crash, it exits 1, not 2. (A block that swallows it with a bare `except` in a loop would hang, but that is contrived.)
- Correct fix `answer = answer_failure.TEXT_GENERATION` (the module literal): F2 PASSES. The module stand-in works.
- F8 fix with a branch returning `status_code=exc.status_code`, on `request.state.uid`: PASS. `exc.status_code` is always 429 for `RateLimitExceeded`, so accepting it is sound.
- The opaque text reaching `str()`, an f-string or `%` is caught through `__repr__` (`_OPAQUE_TEXT in out`).
- `str + opaque` raises TypeError and is reported as "could not run", not a pass.
- A `return` or `await` in the block gives a compile error, reported as a fail with a message, and never exit 2.
- The page `inBracket` fix passes the one-line `log_it(x, answer=answer)` form.
- `https://` is kept by the new `//` rule.

## Disposition (Lane A1, 2026-12-22 10:23 CST)

Recorded with the commit that fixes it. Each mutant above was rebuilt from its description and replayed offline
with the new test files, together with my own variants of each and with each new guard removed in turn (50
mutants). The earlier rounds' sets were replayed as well. The four round-4 sets give byte-identical outcome lines.
In round 6's set, four lines moved, all as intended:
- a timed-out block and a block using a constant now fail on a stand-in, earlier and with the same verdict;
- one guard-removal mutant could not be set up in either round;
- one guard removal no longer brings back its false pass, because the new text-reading rule fails it independently.

That last guard is proven in the honest direction instead: with name resolution off, a correct reworded text in a
constant fails F8.

Baselines are unchanged. This branch: backend rc 1, 12/12 fail; page 3 pass, 7 fail. Stack copy: backend rc 1,
10/12 fail; page 5 pass, 5 fail.

The round's design: rather than close each mutant on its own, the backend's stand-in now fails closed. Any use
that would let it decide something stops the run, and the check fails with "could not run", naming the stand-in:
- truth (`if`, `not`, `and`/`or`, a conditional);
- iteration, `len` and `in`;
- comparison and hashing;
- use as an index or a number.

Its attributes, items and calls are new stand-ins. Setting an attribute or item on it does nothing. Its printed
form is a fixed marker, which still fails the check if it reaches the text. The stop signal and the 5 s timer are
not `Exception`s, so an `except Exception` in the block cannot swallow them.

- **I-1, fixed.** `"".join(_scrub(answer))` now fails F2, naming `_scrub(...)`. So do a generator with `not
  _ok(c)`, `{...}.get(_k(), answer)`, `answer[:_n()]`, `"x" if _ready() else answer`, and a `try` that swallows
  an `Exception` around a stand-in test (were, or would be, passes). Control: a block that only logs the answer
  in an f-string still passes. With the stand-in reverted to the old truthy, empty-iterating one, I-1 passes again.
  With the stop signal made an `Exception`, the swallowing `try` passes again.
- **I-2, fixed.** Each `if` around the block, inside `search`, is evaluated the same way. The block runs only if
  its test leads to it, and a stand-in in the test stops the run as above. `if False:` and the `else` of `if True:`
  fail F2. A block in an `except` handler does not run on the normal path and fails. A block in a `for`, `while`,
  nested function or `match` cannot be judged and fails, saying so. An env-gated `if os.getenv(...)` fails on the
  stand-in. Controls: `if True:` and a `try` around the block pass. With the enclosing-`if` reading removed, I-2
  passes again.
- **I-3, fixed.** F8 now also reads the text of each 429 return. It counts as reworded only when every such text
  is readable (a literal, a once-bound constant, or a module attribute) and the two phrases are not both in it.
  The dict subscript (a) and the joined module constant (b) are unreadable, so F8 fails (was a pass). A helper
  that returns the text, and a response first bound to a name, fail too.
  Controls: a reworded literal, a reworded constant and a reworded attribute of a standard-library-only module
  pass. With the readable-text condition removed, (a) passes again.
- **I-4, fixed.** A handler that returns a call to a top-level main.py function is read together with that
  function, one step deep; the precondition asks only that the handler returns something. The delegating fix
  that varies by `request.state.uid` passes F8 with rc 1 (was rc 2). A delegate with the old text fails, and a
  delegate with reworded text passes. With delegation off, both the varying fix and the reworded delegate fail.
- **N-1, fixed.** The page half carries a bracket depth across the block's lines, so a keyword `answer=` on a
  continuation line is not an assignment. The multi-line `print_it(...)` mutant: page F2 fails (was `ok`). With
  the depth removed, it is `ok` again.
- **N-2, fixed.** A name declared `global` in any function (main.py sets `search_engine`, `bot`, `lm_auth` and
  `lm_anon` this way), or bound twice at top level, is a stand-in rather than its first value. A stand-in is not
  None, as the value set in production is not, so the replacement under `if search_engine is None:` does not run
  and F2 fails (was a pass). A replacement under `if bot is not None:` runs and passes (was a false fail). With the
  rebound rule removed, the mutant passes again.
  **Stated:** an identity test on any other stand-in, such as a helper's result, is read as "not None" whatever
  the helper would return.
- **N-3, fixed.** A sibling module that imports only the standard library is really imported (answer_failure.py
  imports only `typing`). So `answer_failure.user_text("generation_error")` runs and F2 passes (was a fail). A
  sibling that imports anything else stays a stand-in. With the real import removed, N-3 fails again.
- **N-4, fixed.** A `//` is a comment only where it is not after a `:` and has an even count of `"` before it
  on its line. `data-u="a//b"` keeps the badge, and the badge precondition passes (was a fail). On today's
  frontend/src no line differs under the new rule, here or on the stack (23 and 24 files). With the old rule back,
  N-4 fails again.
  **Stated:** a `//` inside a single-quoted or template string is still cut. JSX text holds apostrophes, so `'`
  is not counted.
- **Timer (OK above):** a bare `except:` in the block would still catch the timer. A block that does that inside
  a loop would hang, as the review says; this is not addressed.

New limits, named in the read-through:
- An identity test on a stand-in, or a decision on its printed form, is not seen.
- A fix that tests runtime state, or that builds the text with a helper this file cannot run, fails and names the
  stand-in.
- F8 counts every 429 return in the handler, unreachable ones too, so a dead return that keeps the old text keeps
  F8 red.
