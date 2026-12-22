# Cold review of 7a28918 (Lane A1, answer-path fault register)

Method: scratch copies of this branch and of the 0.4.0 stack at 6f73875 (this branch's two test
files overlaid), mutated only in the copies. Backend run offline with `unshare -rn`; page run with
`node --test`. Each mutant was applied to a pristine copy of the source, run, then restored.

Baselines reproduced exactly as the commit message states:
- This branch: backend rc 1, 12/12 fail; page 3 pass, 6 fail.
- Stack: backend rc 1, 10/12 fail (F2 x2 pass); page 5 pass, 4 fail (F1, three F3 reads).

## IMPORTANT

### I1. F8's "reworded" fix is unreachable: a correct fix exits 2
The F8 check passes if the text "does not say 'signing in' and 'ten inquiries' to everyone". The
preconditions, run first, require the handler text to contain both phrases.
- Proof: mutant M6 rewords the handler text (`"You reached the limit. "`, "waiting" for "signing in").
  Result: `rc=2`, `PRE-FAIL the handler's text contains 'ten inquiries'` and `... 'signing in'`.
- Effect: only the `uses_context` route can turn F8 green. A text-only fix makes the register
  refuse, which is the opposite of the claim in the comment ("or does not say ...").
- Suggested fix: drop those two preconditions, or assert only that the handler exists and has a
  string constant.

### I2. F2: a bot-side fix other than CITATION_CHECK_FAILED exits 2 on both halves
Comments say F2 "passes if bot stops writing the sentence", but the preconditions demand
exactly one of the old literal or `bot.CITATION_CHECK_FAILED`.
- Proof: mutant B5 (bot.py's answer reworded as a plain literal, no constant). Backend: `rc=2`,
  two PRE-FAILs (exactly-one-shape; "failure text"). Page: F2 fails through
  `bot.py must have exactly one citation-failure shape`, which cannot be told from a fault.
- Mutant B4 (answer changed, old sentence kept in a log string): backend `rc=2`.
- The #30 fix itself is recognised (verified on the stack copy), so this does not affect the
  stack as it stands. It matters for any other fix of F2 on a branch.

## NIT

### N1. Page F2: single-quoted or one-line `CITATION_CHECK_FAILED` makes a correct tree fail
`CCF_DEF` needs `CITATION_CHECK_FAILED = (` ... `\n)` with the close at column 0, and only
double-quoted pieces are collected.
- Mutants on the stack copy (backend unchanged at 10/12 fail, so the backend is right):
  - S1 one-line `CITATION_CHECK_FAILED = "..."`: page F2 fails.
  - S2 `CITATION_CHECK_FAILED: str = (`: page F2 fails (the page's `^CITATION_CHECK_FAILED = `
    does not match, though the backend's `hasattr` does).
  - S8 closing paren on the last string's line: page F2 fails.
  - S4 a trailing comment inside the definition with a quoted word (`# was "Missing: x"`): page F2
    fails, since the extraction picks the quote up from the comment.
- No mutant here moves the backend; the page and backend disagree on a correct tree.

### N2. Page F2 can pass on a truncated read of the text
Single-quoted pieces are skipped silently.
- Mutant S3: the first piece is `'Verification Failed: Missing: [X]. ... Gill\'s '` (single-quoted).
  Backend: 12/12 fail (F2 caught). Page: F2 PASSES (4 fails, the other three are F1 and F3).
- The text is joined from the remaining pieces; the length guard (> 40) is met, so the page
  half reads the shortened text as clean. The backend catches it, so the register as a whole
  is not fooled, but the page half alone is.
- Fix: require that the number of extracted pieces equals the number of string tokens, or
  drop the extraction and let the page test the backend's text via a shared fixture.

### N3. Page F2 is fooled by docstrings and inline comments (stated in the file)
- Mutant S5 (a class docstring quoting the old sentence) and S6 (a trailing `#` comment
  quoting it): page F2 fails (old and new both present). Backend ignores both (10/12 fail).
  The file's own comment concedes this; the failure message ("exactly one shape") is the same
  one a precondition would give but arrives as a test failure.

### N4. Backend precondition reads only `ast.Constant` nodes
- B1 `"Verification Failed: " + "Cited sources ..."` (BinOp): rc 2, PRE-FAIL exactly-one-shape.
- B3 an f-string with a placeholder inside the sentence: rc 2, same PRE-FAIL.
- B2 implicit concatenation with an f-string piece: recognised (rc 1). Good.
- Both are refusals of a tree whose behaviour is unchanged. Unlikely in practice.

### N5. F8's detector can be moved by things that do not change the text
- M1: a docstring that keeps both phrases, with the text reworded: F8 stays failing (12/12), a
  false fail, because docstrings are in `handler_text`. (Also hidden behind I1: the
  text-reworded route exits 2 first when the docstring is absent.)
- M2: adding an unused local `limit = 10` with the text unchanged: F8 PASSES (12 checks, 11
  fail). `uses_context` is satisfied by any Name or Attribute called `state`, `limit`,
  `detail`, `user_id`, `environ`, `getenv`.
- Proposed: require that a name feeds the returned content.

### N6. F2's main.py route (`MAIN_REPLACES`) matches any `if` in main.py
- M3: an unrelated function `if "Verification Failed" in answer: answer = "x"` appended to
  main.py: both F2 backend checks PASS (10/12 fail).
- Scope the walk to the request handler that builds the response.

### N7. A crash after the preconditions exits 1, which reads as "faults present"
- M5: splitting the `_SID_IN_ANSWER_RE` assignment over two lines. All preconditions pass
  (`sid_line` is one line), then `exec(sid_line[0])` raises `SyntaxError: '(' was never closed`;
  traceback, exit 1. Same for any import or real-run error before the preconditions.
- Wrap the top level in try/except and exit 2.

## OK as-is
- ast docstring exclusion: a docstring or comment quoting the old sentence does not move the
  backend (S5, S6: backend unchanged at 10/12 on the stack copy).
- Escapes in the stack's constant text (`\"`, `’`, S7) and a triple-quoted constant (S9):
  page F2 still passes. Equality is on the same raw string, so this is consistent.
- A bracketed word in the constant's text (S10): the page F2 fails (rendered text differs
  from the constant), which is the right catch; the backend does not see it (10/12 fail).
- "Missing:" in the constant's text (S11): backend 11 fail and page F2 fails. Right.
- Implicit concatenation of plain literals merges in ast, so a wrapped old sentence is read.
- Check count guard (12) is in place; the F-check count is asserted.
- Both trees give the expected results (above); the stack's apostrophe in `Gill's` inside a
  double-quoted piece is handled.

---

## Disposition (Lane A1, 2026-12-22 09:27 CST)

Recorded with the commit that fixes it. Each fix was checked by replaying the review's own mutant on a
fresh copy, offline. Baselines after the fix are unchanged: this branch backend rc 1, 12/12 fail, page
3 pass, 6 fail; stack copy backend rc 1, 10/12 fail (F2 ×2 pass), page 5 pass, 4 fail.

- **I1, fixed.** The two wording preconditions are gone; the handler must only still have a string constant.
  Mutant: both phrases reworded. Backend rc 1, F8 passes, 11 fail (was rc 2).
- **I2, fixed.** The backend no longer requires a shape. Its F2 precondition reads behaviour instead: the
  absent label leaves no citation, and the control's present label leaves one. The shape is printed as INFO.
  The page renders every text bot.py's code could send and requires none.
  - B5 (plain reworded literal, no constant): backend F2 ×2 pass, rc 1; page F2 passes with a diagnostic that
    the backend half judges the real answer (was rc 2 and a page fail).
  - B4 (answer reworded, old sentence kept in a log string): backend F2 ×2 pass; page F2 fails. Stated in
    the file: a non-answer string with "Verification Failed" fails the page half falsely.
  - B1 (`+` concatenation keeping the old text): backend F2 ×2 fail, rc 1 (was rc 2).
- **N1, fixed.** The page reads an annotated, one-line, or close-on-last-line definition. Mutants S1, S2, S8
  on the stack: page F2 passes. A `#` comment inside the parentheses that quotes a word is still read (stated).
- **N2, fixed.** Single-quoted pieces are read. S3 (bad single-quoted first piece): page F2 fails, backend
  F2 fails. S3b (clean single-quoted first piece): page F2 passes.
- **N3, as stated.** Same false fail as B4, stated in the file.
- **N4, fixed by I2.** The backend no longer refuses on a shape it cannot read.
- **N5, fixed.** F8 reads the names in the handler's return statements, plus the names assigned into a local
  that a return uses (one step). M2 (unused `limit = 10`): F8 fails. A local fed by `request.state` that the
  return uses: F8 passes. A deeper flow reads as not varying (stated).
- **N6, fixed.** F2's main.py route is read only inside the top-level `search` function (new precondition:
  exactly one). M3 (the same `if` in an unrelated function): F2 ×2 fail.
  The page half's main.py read is still file-wide, so M3 would pass the page half alone; the backend half is scoped, so
  the register as a whole is not fooled.
- **N7, fixed.** An uncaught exception exits 2, never 1. M5 (the `_SID_IN_ANSWER_RE` line split): rc 2 with
  "REGISTER CRASHED".
