# Cold review of 1a921d4 (Lane A1 / cold reviewer K)

Method: scratch copies under helpers/K/ (A = this branch, R = rehearsal 6f73875 with the commit's two test files overlaid, M1-M4 = mutants of R). Offline, unshare -rn.

## IMPORTANT
1. Shape detectors read bot.py as raw text, so comments count (both halves).
   - Backend: `_BOT_OLD = "Verification Failed: Cited sources not found in context" in bot.py source`. Frontend: `BOT_PY.includes(...)` for the old literal and `includes('CITATION_CHECK_FAILED')`.
   - It works on the stack only because #30's comment wraps the phrase across a line ("not found in\n# context."). Mutant M1 = R with that comment reflowed to one line, code unchanged (CITATION_CHECK_FAILED still the answer):
     - backend rc=2, "bot.py has exactly one failure shape ... F2: bot's real answer..." (_BOT_OLD true and _BOT_NEW true gives None). A correct tree is refused.
     - page: `not ok 5 - F2: the visible text has no "Verification Failed"...` (botOld true via the comment, no main.py block, so it asserts on the synthetic old string). A false FAIL on a fixed tree.
   - The commit message fixes "comments read as code" for main.py's verified= only; the same bug class stays in bot.py. Fix: strip comments (or use `ast`/the real `bot.CITATION_CHECK_FAILED` value and the actual answer text) for both shape reads. Backend already has the real answer (p_f2); the page could key on that rather than source substrings.

## NIT
2. Page F2 on the #30 shape "passes on nothing": it returns early on `includes('CITATION_CHECK_FAILED')` (substring, so a comment or an unused constant counts) and never renders the constant's text through visibleText. A tree that defines the constant but still emits a "Missing: [..]" answer built another way passes the page half. The backend half (real answer) would still catch it; the page half alone proves nothing on the stack. Rendering the real constant text would make it a real check.
3. NO_COMMENTARY_TAIL strips `#.*$` per line, so a `#` inside a string literal cuts the rest of that line (the commit admits this). Worst case a `verified=` after such a `#` is hidden: the precondition fails loudly, or a later `verified=` in the 700-char window is read instead. Also the anchor `answer=("No relevant commentary found."` and the 700-char slice are taken before stripping, so long comments shrink the window. Loud-failing, low risk.
4. F3 badge test on the #30 shape passes whatever verified= is, because the COPY gives "No Passage Quoted" for empty evidence first (M3: stack with verified=True in main.py: test still ok 9). That is the correct visitor outcome, but a main.py regression to verified=True is then invisible to this register on the stack. The diagnostic line does print the value.
5. Doc says "release rehearsal (#38) merged this branch"; the rehearsal commit says "merge #40 (answer-path fault register, e02606b)". Possibly different PRs (rehearsal vs register); I could not tell from the tree. Worth confirming.
6. Both shape detectors refuse any third shape (exit 2 / failed precondition). This is intended and stated, but it means any further fix that renames CITATION_CHECK_FAILED or reorders the badge blocks the whole register, as the doc says ("Not changed").

## OK-as-is (verified by running)
- A (this branch): backend rc=1, 13 PRE-PASS, "12 checks, 12 fail"; page pass 3 / fail 6. Matches commit message and doc.
- R + overlay: backend rc=1, 13 PRE-PASS, 10 fail, F2 x2 pass, NOTE "fixed on this tree by #30 (62a0b5e)"; page pass 5 / fail 4 (F1 + three F3 reads), F2 and F3 badge ok with the #30 diagnostics. Matches doc.
- Unmodified rehearsal files (e02606b version) rc=2 on the stack, as the commit message says.
- `hasattr(bot, "CITATION_CHECK_FAILED")` is a real import read, not text. F2 precondition `p_f2.answer == bot.CITATION_CHECK_FAILED` can fail (a changed constant text still flows to the F2 checks, which test the real answer).
- F3 badge: M2 (stack App.tsx with d8605be's App hunk reverse-applied, old badge order, main.py verified=False): precondition picks pre-#30, test passes on the real verified=False, as the doc claims. M4 (old order + verified=True): `not ok 9`, fails for the right reason. The comment-stripping bug fix is real: #30's comment "this exit returned verified=True" is in the slice and is now ignored.
- Doc facts supported: 62a0b5e (CITATION_CHECK_FAILED, verification_failed in main.py), d8605be (verified=False, refused=True, evidence-first "No Passage Quoted"), a450916 exists in the stack and F7 still fails with `no_gill_quote_for_citation`; the three F3 field names are unread in R/frontend/src (grep empty); 13 preconditions and the 12/10 counts hold.
- BADGE_ORDER_OLD and _NEW do not both match on either tree (exactly-one rule works: A gives pre-#30, R gives #30).

## Disposition (Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54, 2026-12-22T15:17Z, Tue Dec 22 09:17:51 CST 2026)

- **IMPORTANT 1, fixed.**
  - The backend reads the old sentence from bot.py's string constants, by ast. Docstrings and comments are not code.
  - The page drops bot.py's full-line comments before reading. Its #30 test is now a definition at line start (`CITATION_CHECK_FAILED = `), not a bare substring.
  - Mutant M1, #30's comment reflowed onto one line on the stack: backend rc 1 with F2 ×2 passing; page 5 pass, 4 fail. It was rc 2 and a false page fail.
  - The old sentence added to the stack as a code string: backend rc 2, and page F2 fails. Both shapes found is still refused.
  - Remaining limit, page only: an inline trailing comment or a docstring that quotes the old sentence still counts there. The backend half does not have this limit.
- **NIT 2, fixed.** On the #30 shape, page F2 now reads CITATION_CHECK_FAILED's text from bot.py and renders it through the page copy.
  - It asserts that no "Verification Failed", no "Missing:" and no "['']" remain, and that the text is unchanged. If the text cannot be read, the test fails.
  - Mutant: the constant's text made to carry "Missing: [x]". Page F2 fails, and backend F2 'Missing:' fails.
- **NIT 3, accepted as stated.** The `#` strip in the main.py read can cut a `#` inside a string in that span. The test comment says so, and a cut fails loudly at the precondition.
- **NIT 4, kept by design.** On the #30 badge, the visitor-facing result is "No Passage Quoted" whatever `verified=` is, so the test passes. A main.py regression to `verified=True` there would not reach the visitor through this badge. The diagnostic line prints the value read.
- **NIT 5, OK as written.** #38 is the rehearsal PR, and its local commit 6f73875 merged this branch (#40). Both names are right.
- **NIT 6, as stated** in the commit and the doc: a third code shape exits 2.
