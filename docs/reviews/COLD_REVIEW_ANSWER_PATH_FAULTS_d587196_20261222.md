# Cold review of d587196 (Lane A1, answer-path fault register)

## Method
Ran both halves under unshare -rn on two scratch copies: the branch tree and the 0.4.0 stack tree
(branch test files copied over it). Baselines reproduced exactly: own branch backend rc 1, 12/12 fail,
page 3 pass 6 fail; stack backend rc 1, 10/12 fail (F2 x2 pass), page 5 pass 4 fail. Each finding below
was proved by a mutant applied to a fresh scratch copy (never the worktree). The F2 and F8 claims of the
commit hold: a reworded 429 (single return) no longer exits 2, and a bot-side F2 rewording is judged on bot's
real answer. The findings are what remains.

## IMPORTANT

### I1. False pass: F8 passes on `exc.detail` anywhere in a return, text unchanged
`uses_context` is true if the names `user_id/state/limit/getenv/environ/detail` appear in the handler's
returns, as Name or Attribute. `exc.detail` is the limiter's own attribute, so it counts.
Mutant (own tree): add `"limit": exc.detail,` to the 429 content dict, text untouched.
Result (own): backend rc 1 with 11 fail; F8 PASSES. Every visitor is still told "ten inquiries" and asked to
sign in. A set-membership read on names cannot tell "text depends on who" from "a field names the limit".

### I2. False fail: F8 fails a correct fix that branches with `if` and returns two literal texts
The "varies" read looks only at names inside return statements (plus one assignment step). An `if` test
that reads the caller is not seen.
Mutant (own tree): handler does `if request.headers.get("authorization"): return JSONResponse(... "one
hundred inquiries for today ...")`, else returns the anonymous text ("ten inquiries ... signing in").
Result (own): F8 FAILS ("handler names: ['JSONResponse']"), rc 1 with 12 fail. This is the most natural
fix shape, and the register says it is still broken.

### I3. Exit 2 on a correct F5 fix: the regex precondition pins App.tsx's old text
The F5 docs say the same regex is at App.tsx ~838, so a complete fix edits both. The precondition requires
the old `[A-Z0-9_]+_S` literals in App.tsx, so editing them exits 2.
Mutant (own tree): `[A-Za-z0-9_]+_S` in main.py and in both App.tsx places.
Result (own): backend rc 2 ("PRE-FAIL App.tsx has the reasoning-panel regex"), no check read. The page
precondition 2 fails as well (page pass 2, fail 7). Same mutant, main.py only: rc 1, both F5 checks PASS
(stale page regex not covered; see N1).

### I4. Exit 2 on a correct F6 fix at the source
The F6 comment itself says a source-side fix (ingest or align_verses) needs these checks replaced, but the
code makes it an exit 2, not a note. The precondition requires the exact ingest.py line
`safe_ref = verse_ref.replace(" ", "_").replace(":", "_")`.
Mutant (own tree): `safe_ref = re.sub(r"[^A-Za-z0-9_]", "_", verse_ref)` in pipeline/scripts/ingest.py.
Result (own): backend rc 2 ("PRE-FAIL F6: ingest.py still builds the label as the COPY does"). (A mutant
that only appends `.replace("?","Q")` keeps the substring and stays rc 1, so only a rewrite of the line trips it.)
Stated limit, but exit 2 is the wrong answer for a fix the register itself names.

### I5. False pass: F3 "frontend/src reads X" passes on a dead read
The check is a regex for `.field` in any .ts/.tsx under src after comment stripping. It does not require
the read to reach the badge or the text.
Mutant (own tree): add src/x/probe.ts: `export const probe = (r:any)=>[r.answer_unavailable,
r.unsupported_query, r.range_verses_without_commentary];`
Result (own): page pass 6 fail 3; all three F3 field tests PASS, the visitor sees nothing new.

### I6. False pass (stack): the F3 badge test never reads App.tsx's rendered label
The precondition only needs the BADGE_ORDER strings in order within 1500 characters, and the test uses a
mirrored `badge()` function. Moving the words around defeats it.
Mutant (stack): the first branch (evidence length 0) renders `✓ Verified Source {/* No Passage Quoted */}`.
Result (stack): precondition passes, "F3: No relevant commentary ... does not get Verified Source" PASSES
(page pass 5 fail 4 becomes F3-badge pass, 3 F3 field tests fail), while the real badge is green on no
evidence, the fault itself. The F3 "does not get Verified" test is a copy test, not a render test.

### I7. False pass: F2 (both halves) accepts a no-op assignment in main.py's block
`MAIN_REPLACES` is true if any assignment to the name `answer` appears in the body of the
`if "Verification Failed" ...` block in `search`. The page half uses the same rule line by line.
Mutant (own tree): `answer = answer` added under `verified = False` at main.py's block.
Result (own): backend F2 x2 PASS (rc 1, 10 fail); page F2 PASSES (page pass 4 fail 5). The visitor still
gets bot's sentence. The checks read "an assignment exists", not "its value is a fixed text".

## NIT
- N1. F5 has no page-side check although the register says the page regex at App.tsx ~838 is the same
  fault; a main.py-only fix passes both F5 checks (mutant I3b, own: F5 x2 pass, rc 1).
- N2. A function-scope detail: `_main_replaces_failure_answer` walks nested defs and else-branches' siblings
  loosely; only the `if` body is scanned, which is right, but a `answer` assignment in a nested closure
  inside the body also counts. Not proved by mutant; low reach.
- N3. F5's `exec(sid_line[0])` needs the regex on one physical line starting at column 0. A reflowed
  (parenthesised, multi-line) `_SID_IN_ANSWER_RE` would exec a fragment; the uncaught error exits 2 via
  the excepthook, so it is loud, not false-green. Not run.
- N4. F2 page half returns passing with only a diagnostic when bot.py has neither the old literal nor
  CITATION_CHECK_FAILED, i.e. it can pass on nothing there; the commit says this defers to the backend,
  which holds (the backend half reads the real answer). Report only.

## OK as-is
- Baselines on both trees are reproduced; check count guard (12) and the uncaught-exception-to-exit-2
  hook are in place. The F8 unused-local false pass from the prior review is closed (I1 needs a Name or
  Attribute in a return, not a bare local).
- Preconditions on F2 read behaviour (absent label: no citation; control: one), not wording; a reworded bot
  sentence is judged on bot's real answer.
- F4, F5 (backend), F7: could not be made to pass with the fault present, nor fail on a plain correct fix,
  with the mutants tried (regex fix on main.py only passes F5, which is correct for that half).

## Disposition (Lane A1, 2026-12-22 09:36 CST)

Recorded with the commit that fixes it. Each fix was checked by replaying the review's own mutant on a fresh
copy, offline. Baselines after the fix: this branch backend rc 1, 12/12 fail; page 3 pass, 7 fail (the new
page F5 is the seventh). Stack copy: backend rc 1, 10/12 fail (F2 ×2 pass); page 5 pass, 5 fail. Backend
preconditions are now 12 (was 13).

- **I1, fixed.** F8 now reads where the caller's context reaches the text. It walks up from each constant
  that carries the 429 phrase to the enclosing dict entry, list, keyword or statement. Context names
  (user_id, user, state, limit, getenv, environ, detail, headers, authorization, cookies, session) count only
  when they are composed into that expression: an f-string, `+`, a call, `or`, or a conditional. A context
  name one assignment away also counts.
  - I1 (`"limit": exc.detail` beside the text): F8 fails, rc 1, 12 fail (was a pass).
  - Rerun from the last round: unused `limit = 10` fails F8. Three fixes pass F8: `request.state.limit_text or (...)`;
    a local read from `request.state` then used in `msg or (...)`; and both phrases reworded.
  - An f-string that puts `{exc.detail}` into the text passes F8.
  - Stated: F8 reads structure, not words. A text that composes context but still tells every visitor
    "ten inquiries" passes.
- **I2, fixed.** An `if` (or conditional expression) whose test reads context, with a return in a branch, counts as
  varying. I2 (early return under `request.headers.get("authorization")`): F8 passes, 11 fail (was a fail).
  - Found while fixing: a conditional expression on context elsewhere in the handler (`who = 1 if
    request.state.user else 0`, unused) counted at first. Now only an `if` statement counts as a branch;
    a conditional expression counts only when it holds the phrase, through I1's rule. That stray one fails F8.
    A conditional that holds the text passes.
  - Stated: two branches that both return the same phrases read as varying.
- **I3, fixed.** The backend no longer requires App.tsx's old regex text. The page reads the two
  reasoning-panel regexes whatever they are. Its precondition checks that they split out and read a control
  `[NUMBERS_10_5_S01]`.
  - Both App.tsx regexes widened (`[A-Za-z0-9_]`, or the `i` flag): no exit 2; page F5 passes.
  - main.py only widened: backend F5 ×2 pass, page F5 fails.
- **I4, stated, unchanged.** A rewrite of the ingest.py label line still exits 2 ("PRE-FAIL F6"). The F6 comment
  names it: a source-side fix replaces these checks. Rerun: rc 2.
- **I5, stated, unchanged.** "frontend/src reads X" is a text search; a dead read passes. Rerun with the three
  reads in an unused export: all three F3 read tests pass, 12 backend fail. A render test needs a harness the
  page half does not have. What would show the fix is the visitor-facing text, read by the person reviewing
  the fix PR.
- **I6, fixed.** Block and JSX `{/* */}` comments are removed before the badge order is read. The badge
  test now fails when neither badge shape is found, so it cannot pass beside a failed precondition.
  - I6 on the stack (`✓ Verified Source {/* No Passage Quoted */}`): precondition 2 fails and the F3 badge
    test fails (was both pass).
  - Same with a second comment: same result.
  - Control (label kept, whitespace changed): passes.
- **I7, fixed.** An assignment to `answer` in main.py's block counts only when its value does not read
  `answer`. This holds on both halves.
  - `answer = answer`: backend F2 ×2 fail; page F2 fails.
  - `answer = answer.strip()`: same.
  - A fixed text: F2 passes on both halves.
- **N1, fixed.** The page has an F5 check: "the reasoning panel splits out [NUMBERS_10_End_S01] and reads its
  id". A visitor sees a chapter-end label that matched only in part: it gets no amber pill, and
  stripSentenceIds removes it.
- **N2, stated.** An `answer` assignment in a nested closure inside the block counts. Not run; low reach.
- **N3, as reviewed.** A reflowed `_SID_IN_ANSWER_RE` exits 2 via the hook: loud, not green.
- **N4, as reviewed.** The page F2 defers to the backend when bot.py has neither text, with a diagnostic.
