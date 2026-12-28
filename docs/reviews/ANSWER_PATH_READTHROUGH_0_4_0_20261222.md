# Answer path read-through for 0.4.0: what a visitor sees when the answer path goes wrong

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Written 2026-12-22T14:48Z (Tue Dec 22 08:48:17 CST 2026).

**Asked for:** Chris asked, in ruling 20261222b, for "a read-through of the whole answer path, from the search request to the text the visitor sees, hunting faults like the chapter-end label. Each finding gets a failing offline test and a note of what a visitor would see. No fixes outside 0.4.0 drafts."

**What this branch is:**
- It holds the findings and their failing tests. It holds no fixes.
- It is based on a852944, the head of #28, which carries the 0.3.5 chapter-end label fix.
- The tests are a fault register. Each test checks for the correct behaviour, so it fails until its fault is fixed. They are not part of the green suite count, and a release rehearsal lists them separately.

**The path read:**
1. `backend/main.py`: the search request, rate limits, the empty-commentary branch, the call to the bot, the refusal flag and the SearchResponse.
2. `backend/bot.py` (GroundedGillBot): the flat path and the structured path. The structured path also uses `backend/structured_answer.py`.
3. `frontend/src/App.tsx`: the answer render (split on bracketed labels, citation pills) and the badge.
4. `frontend/src/visibleText.ts`: label stripping and the error sentences.
5. `pipeline/scripts/align_verses.py` and `ingest.py`, only for how a stored label is spelled.

**How it was checked:**
- A helper with no part in the code read the path and wrote eight repro scripts.
- Lane A1 reran every repro on a852944. Each failed on its asserted line, not on an error. F2, F4, F5 and F7 were rerun through the real `GroundedGillBot.forward`, with the model call stubbed.
- The tests run offline with no network: Python under `unshare -rn`, and `node --test`.

## Correction: on the 0.4.0 stack, #30 already fixes F2 and the F3 badge

Added 2026-12-22T15:12Z (Tue Dec 22 09:12:04 CST 2026), after the release rehearsal (#38) merged this branch into the 0.4.0 stack.

- **What was wrong with this read-through:** it read #28's branch (a852944), not the 0.4.0 stack. #30 was already open when it was written, and two of its fixes overlap these findings. The read-through missed that.
- **F2 is fixed by #30, commit 62a0b5e.** bot.py no longer writes "Verification Failed: ... Missing: ...". It answers with `bot.CITATION_CHECK_FAILED`, and main.py marks the answer unverified from `Prediction.verification_failed`. On the stack, a visitor sees that plain sentence under "⚠️ Unverified".
- **The F3 badge is fixed by #30, commit d8605be.** main.py's "No relevant commentary found." return now has `verified=False, refused=True`. App.tsx checks the evidence count first and shows "No Passage Quoted". The three F3 "reads" tests still fail on the stack: nothing in frontend/src reads `answer_unavailable`, `unsupported_query` or `range_verses_without_commentary`.
- **Still failing on the stack (rehearsal 6f73875):** F1, F4, F5, F6, F7, F8 and the three F3 reads.
  - #33 (a450916) changes how bot.py marks Scripture sentences. F7 still fails on the stack, with the same reason (`no_gill_quote_for_citation`).
- **The register now accepts either shape of code.**
  - The badge: a precondition detects the old badge order or the evidence-first order. Exactly one must be found. Block, JSX and `//` line comments are removed first; a `//` counts as a comment anywhere except after a `:` or inside a double-quoted string on its line, so `https://` and `"a//b"` are kept and a `;//` cannot hide an order (cold review of a81dc2e, N-4). The badge test itself fails when neither order is found (cold reviews of d587196, I6; a2ff9a1, I-3; 7a671bf, N-5).
  - The bot (since the cold review of 7a28918): no shape is required. The backend's F2 precondition reads behaviour (the absent label leaves no citation; the control's present label leaves one), and the F2 checks read bot's real answer, so any fix of the text is judged by what the visitor would be sent. The page renders every text bot.py's code could send. If bot.py's code has neither "Verification Failed" nor `CITATION_CHECK_FAILED`, the page half passes with a diagnostic and leaves the judgement to the backend half.
  - The bot shape is read from code, not comments: by ast in the backend, and with bot.py's full-line comments removed on the page. #30's own comment quotes the old sentence; the cold review of 1a921d4 showed that a raw-text read refuses #30 once that comment is on one line.
  - On #30's shape, page F2 renders the text of `CITATION_CHECK_FAILED` read from bot.py, so it passes on the real text.
  - On this branch alone, F2 and the badge test still fail, because the faults are present. On the stack they pass, and the run says "fixed on this tree by #30".
- **A bug in the F3 badge test, found while making this change:** the test read `verified=` from the first match in 700 characters of main.py, comments included. On the stack, #30's comment in that span says "this exit returned verified=True", so the test read True while the code says False. It passed there only because of the evidence-first badge. Python comments are now stripped before the read. With the stack's main.py and the old badge order, the test now passes on the real `verified=False`.
- **Not changed:** when any precondition fails, the backend file still exits 2 before any check runs. One finding's broken precondition therefore hides the other findings' results. That stops a check from reading code that has moved, but it costs visibility.

## Tests

- `backend/test_answer_path_faults.py` (standalone; run it from `backend/`).
  - 15 preconditions must pass, or the file exits 2. An uncaught exception also exits 2, never 1.
  - 12 checks. On this branch, 12 fail. On the 0.4.0 stack, 10 fail and F2's two pass. Exit 1 means "at least one fault is still there" and every failure is a judged fault; exit 2 means the register could not judge: a precondition failed, the check count moved, or a check could not run or judge main.py's block (the run ends "REGISTER COULD NOT JUDGE: N check(s) could not run; exit 2"; cold review of d27c29c, N-5).
- `frontend/test/answerPathFaults.test.mjs` (`node --test`, Node 22.18 or later).
  - 3 PRECONDITION tests pass.
  - On this branch, 7 F tests fail. On the 0.4.0 stack, F2 and the F3 badge pass and 5 fail (F1, F5 and the three F3 reads).

- A second, smaller pair holds the faults from the second read-through (sign-in, reader view, Hebrew and Greek):
  - `backend/test_answer_path_faults_bc.py` (standalone; run it from the tree root under `unshare -rn`). 7 preconditions, 4 checks (F9, F10, F11, F13). On this branch all 4 fail, exit 1. Exit 2 when a precondition fails, the count moves, the backend imports make a socket or subprocess call, or anything raises.
  - `frontend/test/answerPathFaultsBC.test.mjs` (`node --test`). 9 PRECONDITION tests and the F13-page guard pass; F12, F14, F15, F16, F17 and F18 fail.
  - `backend/test_answer_path_faults_f20.py` (standalone; tree root, under `unshare -rn`): F20, the glued-number reference. 3 preconditions, 1 check (14 references through `get_verse_text`); it fails on this branch, exit 1.
  - They are kept apart from the first register on purpose: each check is a few plain lines that call the real code.
  - Cold review BF of 30fa39b found three false passes (F9, F10, F13), all fixed in one disposition commit: `docs/reviews/COLD_REVIEW_ANSWER_PATH_FAULTS_BC_30fa39b_20261222.md`.
  - Cold review BI of the uncommitted F16 and F17 found one false pass (F17 green on a fix that leaves the gallery's scroll wrong), one false fail (F16 stays red after a render-time fix) and one fix shape that could not be built (a typed table in `getOriginalDims`). All three were disposed of before the first commit of F16 and F17: `docs/reviews/COLD_REVIEW_ANSWER_PATH_FAULTS_F16_F17_20261222.md`.
  - Cold review BK of the uncommitted F18 found one false pass (F18 green on a do-nothing handler, or on the word "onError" inside another attribute) and two ways the element could be misread (a `/>` inside an attribute; the component found by a comment naming it). All three were fixed before the first commit of F18; one false fail (a spread) and one cost of the plain fix are stated: `docs/reviews/COLD_REVIEW_ANSWER_PATH_FAULTS_F18_20261222.md`.

**Shown to be able to pass** (each proof run on a scratch copy, never on the branch):
- F5: a case-insensitive `_SID_IN_ANSWER_RE` in main.py makes both backend F5 checks pass. Widening App.tsx's two reasoning-panel regexes makes page F5 pass.
- F1: split and match regexes that only split real sentence labels make F1 pass.
- F3 badge: flipping the empty-commentary return to `verified=False` makes the badge test pass.

## Findings

Findings are ranked by what a visitor meets. Line numbers are at a852944.

### F1. Words in square brackets vanish from a verified quote
- **What a visitor sees:** a quoted Gill passage with words missing, under "✓ Verified Source". For example: `"... without the deeds of ; for the  is done"`. "[the law]" and "[work]" are gone.
- **Where:** App.tsx:740 splits each answer line on `\[[A-Za-z0-9_, -]+\]`. App.tsx:744 treats every match as a citation. A match that names no evidence renders as `null` (~797). The verifier accepts brackets the model adds inside a Gill quote, so such an answer still verifies.
- **Test:** frontend F1. The render is inline JSX, so the test reads the two regexes from App.tsx and copies the `null` branch. Non-label text goes through the real `stripSentenceIds`.

### F2. The "Verification Failed" sentence is sent to the visitor as the answer
- **What a visitor sees:** "Verification Failed: Cited sources not found in context. Missing: ['']" under "⚠️ Unverified". The label inside the brackets has been stripped, as in F1.
- **Where:** bot.py:1323 replaces the answer with that sentence. main.py:1260 only sets `verified=False`, and the page has no case for it.
- **Tests:** backend F2 ×2, on bot's real answer; frontend F2, on the page text. This is one fault, fixable on either side. Both halves turn green if bot stops writing the sentence, or if main.py's `Verification Failed:` block replaces the answer. The backend half runs that block on bot's real answer and judges the text it leaves (since the cold review of a2ff9a1). It runs every such block in one namespace. That namespace holds the constants main.py defines, annotated ones included, and those it imports from a sibling module. Any other name is a stand-in. A stand-in fails closed: used as a truth value, a sequence, a number or in a comparison, it stops the run and the check fails, naming it; if one reaches the text the check fails. A name main.py declares `global` in a function, or binds twice at top level, is a stand-in, not its first value. A sibling module that imports only the standard library is really imported. A block inside an `if` runs only when that `if`'s test, read the same way, leads to it; one inside an `except` does not run on the normal path; one inside a `for`, `while`, nested function or `match` cannot be judged here and fails. A block that runs longer than 5 s fails (cold reviews of 7a671bf, I-2 to I-4, N-4; a81dc2e, I-1, I-2, N-2, N-3). The page half renders a plain-text replacement and defers any other assignment to the backend half, with a diagnostic. A keyword argument `answer=` inside a call is not an assignment and is not deferred, also when the call spans several lines (cold reviews of 7a671bf, N-3; a81dc2e, N-1). The page half also turns green if the page stops showing it.
- **The "['']" detail** comes from the copy of the page render, not from a browser.

### F3. "No relevant commentary found." wears the green Verified badge, and three response fields are never read
- **What a visitor sees:** "No relevant commentary found." (or "Gill's commentary has no entry for …") under a green "✓ Verified Source". A verse range where some verses have no commentary looks complete. Refusals and failed answers all wear the same "⚠️ Unverified".
- **Where:**
  - main.py ~893-905 returns that text with `verified=True` and `evidence=[]`.
  - App.tsx:708-710 shows the green badge whenever `verified` is true.
  - `answer_unavailable` (main.py:1295), `unsupported_query` (:816) and `range_verses_without_commentary` (:904, :1304) are set, but nothing in frontend/src reads them.
- **Tests:** frontend F3 ×5.
  - The three "reads" tests need a property read (`.field`) in code. A type declaration or a comment does not count.
  - The badge test reads `verified` from main.py's return, so a main.py fix turns it green. A page-side fix changes the badge branch; its precondition then fails, and the badge COPY must be updated with that fix.
  - The badge precondition knows three orders: before #30, #30 (evidence first), and the F3 fix (#98, 34c5d5b), where a failed answer or an unsupported reference also gives "No Passage Quoted". Exactly one must be found; two or none fail it.
  - The fifth test (added with the third order, after cold review EP) gives passages back with `answer_unavailable` or `unsupported_query` set. Only the F3 rule turns it green; on #30's rule the page shows "Unverified". The badge test above cannot tell #30's rule from F3's, because no evidence alone sends both to "No Passage Quoted".

### F4. A label with zero padding changed makes a correct quote Unverified
- **What a visitor sees:** a correct, word-for-word Gill quote under "⚠️ Unverified", and an empty citation marker.
- **Where:** the model cites `[NUMBERS_10_5_S1]` or `[NUMBERS_10_05_S01]`. The bot's citation matching accepts the padding, but the quote check looks for the label exactly and reports `cited_sid_not_in_context`. The answer also never gets the stored label `[NUMBERS_10_5_S01]`.
- **Note:** the ZERO-PAD arm of `backend/test_chapter_end_labels.py` pins today's behaviour as "unchanged". A fix must revisit that arm.
- **Tests:** backend F4 ×4 (two spellings × verified and label carried).

### F5. An answer that cites only a chapter-end label is flagged refused
- **What a visitor sees:** a good, verified answer that quotes Gill's chapter-end remarks is treated as a refusal. When the reasoning names labels, the "What the system reviewed" panel appears under the good answer. The trace records `retrieval_success=0`.
- **Where:**
  - main.py:15 `_SID_IN_ANSWER_RE` matches upper-case labels only. Since 0.3.5, the bot's answer carries the stored `[NUMBERS_10_End_S01]`.
  - So main.py:1081-1082 finds no label and sets `refused=True`. The reasoning match at :1096-1097 misses too.
  - The page has the same upper-case regex at App.tsx:838-839.
- **Tests:** backend F5 ×2, and page F5 (since the cold review of d587196). main.py cannot be imported in the test venv (no fastapi), so the regex line is read from source and run. The page reads App.tsx's two reasoning-panel regexes whatever they are, so widening them never trips a precondition. Its precondition checks that they split out and read a control `[NUMBERS_10_5_S01]`.

### F6. A stored label holding "?" can be neither cited nor stripped (reach unconfirmed)
- **What a visitor sees:** only if such a label is stored: the quote shows with the raw label text, e.g. `GENESIS_1_?_S00`, and no citation.
- **Where:**
  - align_verses.py:186-196 gives a verse it cannot read the value "?". ingest.py's label rule (~342) replaces only spaces and colons, so a label like `GENESIS_1_?_S00` can be stored.
  - Neither structured_answer's `_SID_RE` nor the page's `stripSentenceIds` accepts it.
- **Not known:** whether any such label exists. There are no local alignment outputs, and the corpus was not queried. This is on the waiting list as `a1-answer-stored-label-census`.
- **Tests:** backend F6 ×2. A precondition reads ingest.py's two label lines, so the copy of the rule is guarded. They assume the fix is on the reader side. A fix at the source (no "?" stored) replaces them; the test file says so.

### F7. A Gill quote beside a quoted KJV phrase makes the whole answer Unverified (ruling needed)
- **What a visitor sees:** "⚠️ Unverified", and an amber pill on the KJV phrase's citation, even though both quotes are exact.
- **Where:** in the structured path, the KJV phrase's label is flagged `no_gill_quote_for_citation`.
- **Open question:** this may be what ADR-0009 means, so it needs a ruling. It is on the waiting list as `a1-answer-scripture-sid-flag`.
- **Test:** backend F7. It checks the behaviour as proposed, and its comment says a ruling is needed.

### F8. A signed-in visitor at the limit is told the limit is ten a day and asked to sign in
- **What a visitor sees:** a signed-in visitor who reaches the 100-a-day limit reads that the limit is ten inquiries a day and is asked to "join our number by signing in".
- **Where:**
  - main.py:453 sets the signed-in limit (`100/day`). main.py:454 sets the anonymous `RATE_LIMIT`.
  - Both limits use `custom_rate_limit_handler`, which has one fixed text.
  - frontend/src/visibleText.ts:39-42 `SEARCH_ERROR_SENTENCE.rate_limit` holds the same text, on purpose, for every 429.
- **Test:** backend F8, by running the handler (ruling 20261222e; it replaced 19 rounds of reading main.py's source). The register imports `backend.main` offline, builds a fake signed-in request (request state `user_id`, a bearer header, `RateLimitExceeded` for 100/day) and an anonymous control, and sends each through the app's own exception layer, so starlette chooses the handler. It reads the bytes sent back. F8 passes when the signed-in text, as a reader sees it, has neither "ten inquiries" nor sign-in/sign-up. It exits 2 when main.py registers no 429 handler of its own, when the import fails, attempts a connection or starts a process, or when either answer is not a 429 with visible text.

## Second read-through: sign-in, reader view, Hebrew and Greek (F9 to F18)

A second helper, with no part in the code, read the three parts the first pass left out. It reported 9 findings. Lane A1 reread the code for each one. Lane A1 also counted the reference spellings across the 7,912 commentary pages, using spelling counts only. An implementer wrote the tests, and Lane A1 reran them. Each F check from F9 to F15 was turned green by a one-line mutant on a scratch copy, never on the branch. F17 was turned green by a table of the measured sizes plus a gallery scroll that uses the image's own height. F16 cannot turn green without its copy being updated (see F16). F18, first listed as read only, got a test later; it was turned green by an `onError={handleLoad}` mutant on a scratch copy.

### F9. A signed-in visitor whose sign-in token fails verification is served as anonymous, without a word
- **What a visitor sees:** the page still shows them signed in. They get the 10-a-day anonymous allowance and the "sign in" wording. Nothing tells them their sign-in was not honoured.
- **Where:** main.py `auth_middleware` (lines 301-321). A bare `except: pass` covers an expired token, a bad signature and a failed key fetch alike.
- **Test:** backend F9. A key pair is made at run time, and the key-set fetch is replaced by one that returns its public key. A valid token reaches a probe route as the user (precondition). An expired token and a token signed by another key must each be refused with a 4xx before the route runs. Served as anonymous (today) fails; served as the signed-in user fails too, since an expired or forged token honoured is not a fix (cold review BF-1). A crash exits 2.
- **Not tested:** a 5-second clock difference (`jwt.decode` has no leeway), and a lower-case or double-spaced `Bearer`. The page always sends exactly `Bearer <token>`.

### F10. Every signed-in request fetches the sign-in key set again
- **What a visitor sees:** every signed-in search first waits on a fetch to the sign-in provider. The fetch blocks inside the async middleware, so every other visitor's request waits too while the provider is slow.
- **Where:** main.py builds a new `PyJWKClient` for each request, so its key cache is thrown away.
- **Test:** backend F10 counts calls to the key-set fetch over three requests with one token. Today it is 3; F10 allows at most 1, and each of the three must be served as the user, so a sign-in that stops working cannot pass it (BF-2).

### F11. A Hebrew word with one vowel point changed still passes as a verified Gill quote
- **What a visitor sees:** a quote with the Verified badge whose Hebrew pointing differs from Gill's printed text.
- **Where:** bot.py `_NON_WORD_RE = [^\w\s]` (line 97). Vowel points are combining marks, not word characters, so both sides turn them into spaces before comparing.
- **Test:** backend F11 uses a made-up three-letter pointed string, written as code-point escapes; it is not a Hebrew word. Two controls run first: the identical quote verifies, and a changed letter is caught. F11 fails because a changed point gives no repair and no failure. No Hebrew or Greek is changed by code.
- **Read, not a fault:** Greek stored decomposed (NFD) against a composed (NFC) quote is repaired back to the stored spelling.

### F12. A reference joined to the next by a comma gives the next one's book number to the first
- **What a visitor sees:** "Matt. v. 3, 2 Cor. iv. 6" is split into "Matt. v. 3, 2" and "Cor. iv. 6". The first hover adds verse 2, and the second shows 1 Corinthians, not 2 Corinthians. 14 such joins in Gill's text.
- **Where:** frontend `TextWithVerses.tsx` `GILL_REF_REGEX`, its verse list `(?:[,\s]*[0-9]+)*`.
- **Test:** page F12 rebuilds the regex from the source text and checks two such strings.

### F13. Eight of Gill's book spellings are underlined, but their hover says "Verse text not found"
- **What a visitor sees:** an underlined reference whose hover finds no verse. By count over Gill's text: "1 Chron."/"2 Chron." 631, "Esth." 82, "Levit." 70, "Hagg." 33, "Eccles." 18, "Nehem." 8, "Philem." 4.
- **Where:** the page's book list accepts any lower-case ending on a known start. backend `bible_api.BOOK_MAP` (lines 121-134) is looked up exactly.
- **Test:** backend F13: each spelling gives its own exact reference (for example "1CH 16:8", "EST 4:16"), so a map to the wrong book fails (BF-3). The page test "F13-page" checks that each one IS underlined. It passes today, and it fails if a fix of F15 stops underlining them (BF-5).

### F14. "1 Kings" is never underlined
- **What a visitor sees:** a plain reference among underlined ones. 577 "1 Kings"/"2 Kings" references in Gill's text. The backend already maps them; the page's book list has "Kgs", not "Kings".
- **Test:** page F14.

### F15. Titles of other works are underlined as Bible verses
- **What a visitor sees:** an underlined citation of a Jewish or classical work, such as "Habbechira, c. 7", "Philocalia, c. 23", "Gentes, l. 1" or "Galba, c. 18" (about 95 in all). Its hover says "Verse text not found". A book start takes any lower-case ending: Hab+bechira, Phil+ocalia, Gen+tes, Gal+ba.
- **Test:** page F15.

### F16. An italic run that holds a reference or a footnote mark shows bare asterisks
- **What a visitor sees:** "*as in Matt. v. 3 and elsewhere*" shows as `*as in` Matt. v. 3 `and elsewhere*`. The words are not in italics, and the asterisk is printed or, where a piece starts with "* ", read as a list bullet (cold review BI-4; the render was not run). The same happens with a footnote mark inside an italic run. Gill's text has at least 120 italic runs holding a reference to one of seven common books.
- **Where:** frontend `TextWithVerses.tsx`. The text is split at each reference and footnote mark (`COMBINED_REGEX`), and each plain piece goes to its own ReactMarkdown after `trim()`. Each piece holds one `*`, so the pair is lost.
- **Test:** page F16 copies the split from the source (marked COPY) and asserts that each piece handed to Markdown holds an even number of `*`. Three preconditions: the component's two split lines are still there word for word, and its whole render region (TextWithVerses.tsx lines 144-225) still has the sha256 pinned in the test; a text with no reference stays one piece; a reference really splits the text.
- **Not run:** the render. What Markdown shows for an unpaired `*` is its rule. There are no npm packages offline.
- **F16 never turns green on its own.** Any change to the render region, a fix included, turns the first precondition red ("cannot judge"): one Markdown pass over the whole text, or stripping odd asterisks, both do (cold review BI-2). Whoever fixes F16 updates the copy and the pinned sha256 in the same commit, and the reviewer judges the copy.
- F16 assumes `renderMarkdown={true}`. Every call site in frontend/src passes it today (App.tsx:808; HighlightedContent.tsx:56, 65, 89); no test ties it (BI-6).

### F17. Highlight boxes on most volumes are drawn off the quoted words
- **What a visitor sees:** the box over the cited lines sits to the right and is too wide. On volume 3, and on 200 pages of volume 4, the error is 6.7%: at x=3000 of the scan, about 200 scan pixels, a word or more. On volumes 2, 5, 6, 9, most of 4 and 3 pages of 8, it is 1.9%. Volumes 1 and 7 are right. Which volumes the live site serves was not checked.
- **Where:** App.tsx `getOriginalDims` (lines 452-464) returns 3584x5400 for volume 1 and 3360x5400 for every other volume. ScanViewer.tsx:46 and ScanGallery.tsx:75 prefer that size to the image's own `naturalWidth`.
- **Measured:** the width and height in the header of every page scan in the nine commentary volumes. Volumes 2, 5, 6 and 9 are 3424x5400. Volume 3 is 3584x5400. Volume 4 is mixed: 496 pages at 3424, 200 at 3584. Volume 8 is 3360, with 3 pages at 3424. No image was viewed.
- **Test:** page F17 runs `getOriginalDims` from the source for each volume, and compares it with the measured table committed in the test. A volume passes if every page of that volume is within 1 pixel of the fixed size, or if the page uses the image's own size (null) and the gallery's scroll no longer falls back to a fixed height of 3800 (ScanGallery.tsx:272; every page is 5400 high; cold review BI-1). Volumes 4 and 8 hold two widths each, so with this table null is their only passing value. Preconditions: the function is found and runs for volumes 1 to 9, and both viewers still prefer the fixed size. A fix in the viewers turns that precondition red, not F17 green.
- **F17 limits.** The function is rebuilt from its text with Node's own TypeScript stripper, so a typed table inside it builds (BI-3). A name it takes from outside itself (a module-level table) cannot be built: the precondition goes red. The 3800 guard is that exact line; a replacement by another fixed number is not seen.

### F18. A page scan that fails to load stops the scroll to the citation
- **What a visitor sees:** the reader opens on the gallery, but it never scrolls to the cited page. If any page at or before the cited one, or any later page with highlight boxes, fails to load (a missing scan, a dropped connection), the view stays at the top of the pages shown, which is the page before the cited one, with no message (BK-5; the render was not run).
- **Where:** frontend `ScanGallery.tsx`. Each page's `<img>` (line 128) has `onLoad={handleLoad}` and no `onError`, so a failed image never reports itself settled. The scroll effect (lines 246-249) asks `pagesBlockingScroll` (src/viewerFocus.ts:281) for pages that are still needed and not loaded, and returns while any remain.
- **Test:** page F18 reads the page's `<img>` element from the source and asserts that it has an `onError` whose expression is `handleLoad`, or calls `handleLoad(` or `onLoaded(`. Two preconditions. The first imports the real `pagesBlockingScroll`, checks that the gallery still calls it and returns on a non-empty result, and checks two controls: all pages loaded blocks nothing; with page 1 not loaded and page 2 cited, page 1 blocks. The second checks that there is exactly one `<img>` in the page component, that it has `onLoad={handleLoad}`, and that `handleLoad` calls `onLoaded`.
- **F18 expects one shape of fix** (cold review BK). An `onError` handler that calls the settle function only on some path still passes; a green F18 is judged by reading the handler. A fix made in `pagesBlockingScroll` or in the scroll effect instead turns the first precondition red ("cannot judge"). A handler passed through a spread (`{...props}`) leaves F18 red although it may be a fix. Both are judged by hand.
- **The plain fix has a cost** (BK-6): with `onError={handleLoad}`, the page marks itself loaded and the canvas effect draws its highlight boxes over a broken image. Whether that is acceptable, or the page should show a "could not load" note, is the fixer's choice; F18 does not tell them apart.
- **Not run:** the render, the browser's image loading and the scroll.

### Read, not tested
- **Found after the tests, confirmed by reading:**
  - **A reference whose number is glued to the book is underlined, but its hover says "Verse text not found".** Examples: "2Chron. xx. 3", "1Cor. ...", "1Sam. xvii. 12.". The page's pattern allows no space between the number and the book (`[1-3]?\s?`). `normalize_reference` (backend/bible_api.py:140-192) then makes the book key "2chron", and `BOOK_MAP` (lines 77-134) has no key with a glued number, so the lookup becomes "2CHRON", which is not a verse key. Reach, by count: 12 of the 5,894 underlines in the OCR markdown of volumes 1 and 7 (2Chron 4, 2Cor 4, 2Sam 2, 1Cor 1, 2Tim 1), and 0 of the 7,067 underlines in the vision-model files of the same volumes that ingest reads (`pageN_imageN_normalized.md`, which ingest prefers over the plain `pageN_imageN.md`; 0 of 7,076 in the plain files). Counting rule: the page's pattern as on release-0.4.0, read from TextWithVerses.tsx, over `qwen_qwen3-vl-235b-a22b-thinking/` in `volume1/` and `volume7/`, file names matched whole. 7,067 is the figure first written here. Cold review CE could not reproduce it and counted the plain files, and this entry was then wrongly changed to 7,076. Cold review CF reproduced 7,067. The 7,161 given then came from a loose `_normalized.md` suffix, which also takes in 40 re-normalized copies such as `page154_image1_normalized_1_normalized.md`. With the rehearsal's newer pattern at 9c20456 (Kings and the full book names added) the same files give 7,189 underlines, still 0 glued. The text stored for the reader is cut from the vision-model markdown, not the OCR markdown (pipeline/scripts/ingest.py:183-200, 787-896, read, not run), so the reader as ingested shows none of the 12. An answer written by the model can still print the glued form; how often one does is not measured. Found by cold reviews BQ-1, BR-2 and BS-3 of the fix PRs for F13, F14 and F15. **Now tested as F20** (`backend/test_answer_path_faults_f20.py`, added 2026-12-23 under ruling 22b; changed after cold review CE). Fourteen glued references go through `get_verse_text`, the function behind the hover, with a made-up verse map: the eight non-"2Chron." census forms word for word (except "2Tim, i. 19.", given as chapter ii), and "1Sam.", "1Kgs.", "1John,", "3John", "1Pet." and "1Thess.". Each must return what its spaced form returns. Three preconditions: the page's pattern, read from TextWithVerses.tsx, underlines every reference whole; every spaced form finds its verse; an unknown reference answers 404. On this branch, and on the rehearsal's bible_api and page at 9c20456, the check fails with exit 1 (each glued form answers 404). Shown by mutation on scratch copies: a fix in normalize_reference, or one in get_verse_text, exits 0; four glued keys added to BOOK_MAP, a space inserted only before a dot, the digit dropped, or Samuel only, each exits 1; a missing spaced key, a page pattern that needs the space or has been renamed, or an unknown reference that is found, each exits 2. "2Chron." is left out, because the spaced "2 Chron." is F13 and fails on release-0.4.0. A fix on the page would end the fault but leave this check red; the file says so. A fix that re-keys BOOK_MAP is judged like any other: the PRE that the spaced keys exist was dropped after cold review CF, because the control that every spaced form finds its verse already covers it. The census form "2Tim, i. 19." itself still answers 404 after a fix, because 2 Timothy 1 has no verse 19; that is the printed or read reference, not this fault. The fix belongs in the backend. Cold review CF of these changes is recorded in docs/reviews/COLD_REVIEW_F20_CE_20261223.md.
- **Plausible, read only:**
  - The three loaded fonts probably lack Hebrew and Greek, and the answer text sets no `lang` or `dir`. Punctuation beside a Hebrew word may show on the wrong side. **No test, and why:** the fonts (Inter, Merriweather, Playfair Display) are served by Google Fonts (frontend/index.html:10-13), so what they cover can be read only by fetching them, which this work does not do; for letters a font lacks, the browser falls back to another font installed on the visitor's machine, so what shows depends on that machine. Where punctuation lands depends on the browser's bidirectional rules, which no offline test here runs. A check for a `dir` attribute would test one shape of fix, not what the visitor sees.

## Seen but not tested (internal, nothing a visitor sees)
- main.py never reads the bot's `structured_violations`, `payload` or `meta`.
- When the answer deadline is hit, the answer is counted as fine.
- gill_search.py ~393-397 swallows a `json.loads` failure without a word.
- `auth.get_current_user_id` repeats the middleware's token check and is not used by it.
- The rate-limit key trusts the `cf-connecting-ip` and `x-forwarded-for` headers as sent. Whether a visitor can set them depends on what stands in front of the API; that was not read.
- Each underlined reference fetches its verse as soon as it renders, not on hover.
- Importing `backend.bible_api` tries to download the verse index when no local copy is present.

## Third read-through: retrieval, the verse lookup and the feedback worker (F19)

**What was read:** a helper with no part in the code (reader BX) read these files on a copy of the rehearsal tree at 2f046ad:
- in full: backend/gill_search.py, query_expansion.py, bible_api.py and printed_pages.py, frontend/src/searchRequest.ts, and worker/feedback.js;
- the call sites only: main.py, App.tsx, TextWithVerses.tsx and visibleText.ts.

Lane A1 reread the code at each finding and reran each repro offline (`unshare -rn`, `requests` stubbed) on that tree. Every repro failed on its asserted line.

### F19. Every question waits for one embedding call per two- or three-word span before retrieval starts
- **What a visitor sees:** a slower answer on nearly every question. When the embedder answers the first call and then fails or stalls, the visitor gets the timeout message.
  - The narrow-vocabulary step embeds the whole question once. Then it embeds every 2- and 3-word span of the question, one call after another. The only early stop is when all five thesaurus keys have matched, which almost never happens.
  - A 24-word question makes 46 calls in a row, so the wait before retrieval is 46 times the time of one call.
  - Each real call can take up to 3 attempts with a 40 s read timeout (gill_search.py:20-27). A failed span call only moves on to the next span. So when the embedder fails after the first call, the spans run past the page's 90 s limit (searchRequest.ts:14).
  - When the embedder is down from the first call, no span call is made: the span tier runs only after the whole question has been embedded (cold review BZ, BZ-1).
- **Where:** backend/query_expansion.py:357-385 (the span loop, `span_vec = await embed_fn(span)`), called from main.py:511.
- **Test:** backend F19 (`backend/test_answer_path_faults_bx.py`). It drives `expand_query` with a fake embedder and counts rounds of calls. A round is a wave: a new round starts when a call starts while none is in flight. One batched call, or spans started together, is one round.
  - **The rule:** the span work of one question costs at most one round, whatever the question's length. The whole question may cost one more, so at most 2 rounds in all.
  - **F19-a:** a 24-word question that matches no key. Today it takes 46 rounds.
  - **F19-b:** the embedder answers the whole question and fails every call that carries a span. The run must take at most 2 rounds and set the degraded flag. Today it takes 44 rounds.
  - **Seven preconditions:**
    - the round counter tells serial, gathered and batched calls apart;
    - the two questions match no key and share no span, so a span cache filled by one cannot answer the other;
    - the span tier still finds a concept in a 2-word span of a short question;
    - the whole question is embedded;
    - the span tier still finds a concept in the last 3-word span of a long question. A "fix" that embeds only the first spans, or only the 2-word ones, therefore exits 2. The order of the span lengths is free, but the order within the 3-word spans is pinned: a fix that reorders them exits 2 (cold review CB, CB-2);
    - F19-b's scenario held: the whole question was sent and answered, or sent in one call with the spans. A fix that changes the text of the whole question (for example by stripping its end punctuation) would otherwise have the whole-question call refused, make no span call, and pass F19-b falsely (CB-1).
  - **Exits 2** on any socket or subprocess event, any raise, a run over 20 s, or a whole process over 60 s. The 60 s watchdog does not cover a C call that never returns, or code that replaces the alarm signal handler (CB-3).
- **Mutants**, each a copy of query_expansion.py, 32 runs in all:

  | Exit | Shapes |
  |---|---|
  | 0 | a batched span list, a gather of the spans, one call carrying everything, a gather with case-folded spans |
  | 1 | today's code, a span cache, a semaphore of 2 or of 8, a circuit breaker, removal of duplicate spans, the other span-length order, stripping "?" from the question, a batch with a serial fallback per span that strips the end punctuation of the whole question (CB-1) |
  | 2 | the span tier deleted, the first 8 or 10 spans only, 2-word spans only, the 3-word spans sorted (CB-2), a hang, a busy loop, a blocking sleep, code that swallows the cancellation |
- **F19 expects one shape of fix.** A bounded-concurrency fix (a semaphore of N) shortens the wait but takes ceil(spans / N) rounds, so it reads as not fixed. A fix that moves the span work out of `expand_query` also reads as not fixed. Both are judged by hand from the printed counts.
- **Cold reviews:**
  - **BZ** found four IMPORTANT faults in the first version, all now dealt with:
    - BZ-1: the wording overstated the fully-down case;
    - BZ-2: a semaphore fix fails; this is now stated in the file;
    - BZ-3: a one-call batch fix was refused;
    - BZ-4: a span cache could pass.
  - **CA** reviewed the revision. Its one IMPORTANT finding, CA-1, was that the other span-length order exited 2; this is fixed. CA-2 found that code swallowing the cancellation ran past the watchdog; the hard 60 s watchdog fixes it. CA-3 (stripping "?") and CA-5 (the count in a comment) are also fixed.
  - **CB** reviewed the next revision. CB-1 (IMPORTANT): a fix that stripped the end punctuation of the whole question passed F19-b falsely: the whole-question call was refused, so no span call was made, although the fix still waits on failing spans one after another; the new precondition PRE-6 fixes it, and that mutant now exits 1. CB-2 (the order within the 3-word spans is pinned) and CB-3 (what the watchdog does not cover) are now stated. CB-4 (an exception in a helper thread is not counted) is left. CB-5 (a long comment line) is fixed. CB found CA-2 fixed.
  - **The changes made after CB are not reviewed.**
- **Not measured:** the real time per embedding call. The test counts rounds of calls with a fake embedder. It does not time the real one.

### Passed to Lane B (their code)
The two findings in worker/feedback.js were sent to Lane B (packet FROM_laneA1_20261222_feedback_worker_two_findings.md). They are not tested here.
- A report is refused whole (413) when the question it carries is over 1,000 characters. The search box and the backend take longer questions, and the page shows the plain failure message.
- On release-0.4.0, the Helpful path forwards the raw request with no check and no limit, and passes the backend's reply through. Lane B's #39 (269d4ca) already fixes this on main.

## Seen but not tested, third read-through (internal, nothing a visitor sees today)
- `expand_query` is annotated and documented as returning 3 values, but it returns 4 (query_expansion.py:259, 392, 396). main.py unpacks 4.
- The direct verse lookup ignores the volume filter. Its filter is the verse filter alone (gill_search.py:258-268), while `volume_filter` (line 185) is used only on the other paths. The page never sends `volume_limit`.
- `/api/verse` cannot answer a range ("Rom. viii. 28-30" → "ROM 8:28-30") or a book with one chapter ("Jude 5" → " 500:5"; normalize_reference, bible_api.py:143-195). The page's underline pattern (TextWithVerses.tsx:15) needs a chapter, then "." or ":", then digits, and takes no "-", so it sends neither shape. Fix needed only if that pattern is widened.
- The verse index is loaded once, at import (bible_api.py:11-50). If both the local file and the MinIO fetch fail, every hover answers "Verse not found" until the process restarts. Nothing marks the index as empty.
- Read only, PLAUSIBLE, not checked: Tier 3 BM25 entity lookup on the whole question may add names when no tier matched (gill_search.py:659-676); `used_hybrid_fallback` is always False (dead code); `extract_potential_entities` swallows every exception (it runs only when no entities are passed).
- Nothing found in printed_pages.py, in searchRequest.ts, or in the worker's Slack path.

## What this does NOT do
- **No fault is fixed here.** Fixes go in 0.4.0 drafts, each one turning its checks green.
- **Many checks copy code instead of calling it.** These are F1, F2 (page half) and the F3 badge on the page side, the main.py regex line in F5, and the label rule in F6. Each copy is marked COPY, and a precondition fails if the copied source is gone or reordered. The badge precondition checks the branch order; the F6 precondition reads ingest.py. A fix that changes the shape of that code fails its precondition and must update the copy.
- **Some checks expect one shape of fix.** A fix of another shape may leave them red until they are updated with it:
  - F4 expects the stored label in the answer;
  - F5 mirrors main.py's `refused` rule;
  - F6 expects `_norm_sid` to keep the "?";
  - F18 expects an `onError` on the page's `<img>` that calls the settle function, and does not run it (see F18);
  - F19 expects the span embeddings in one round; a bounded-concurrency fix, or one that moves the span work out of `expand_query`, reads as not fixed (see F19);
  - F8 runs the handler on a fake request; what it reports is a property of the handler main.py registers, read from the bytes it sends (ruling 20261222e). Stated limits:
    - the fake request carries only the limit inside the exception, the request state the auth step sets and a bearer header. A fix that tells the visitor apart some other way (re-checking the sign-in token, say) reads as not fixed (exit 1). A handler written to tell this fake from a real request can pass falsely.
    - middleware outside the exception layer (CORS, the auth step) is not run. A body in an encoding other than JSON or plain UTF-8 text is read as sent; a content-encoded body exits 2.
    - the import runs with two of the code's own offline switches: `LITELLM_LOCAL_MODEL_COST_MAP=True` (litellm otherwise fetches its cost map at import) and a working folder holding an empty `kjv_fast_lookup.json` (bible_api otherwise downloads it from MinIO at import). Without them the import attempts two connections and falls back; the register refuses and counts them. The register's own `import dspy` attempted the litellm fetch before this change too.
    - two connection detectors. An audit hook records and refuses Python's own socket calls. The kernel's packet counters for the run's network namespace (sent, and refused for want of a route) see the rest: a C library's socket (grpc's core) or a child process. Any move across the imports, the import of main.py or the whole run exits 2 (cold review BA, BA-2). The network must be off: the only interface in the namespace is the loopback (`unshare -rn`). A process started during the import exits 2.
    - the environment is an allow-list: only PATH, HOME, TMPDIR, the locale and shell variables, the Python cache variables, RATE_LIMIT and LITELLM_LOCAL_MODEL_COST_MAP may hold a value; any other variable must be empty or a `.invalid` URL. Only names are printed. Run it under `env -i` (cold review BA, BA-3: a list of name patterns missed LANGFUSE_BASEURL, HTTPS_PROXY and OPENAI_API_BASE).
    - **F8 tests two phrases, not their sense** (cold review BA, BA-1). A shared text reworded to "10 inquiries" or "log in" passes F8 while a signed-in visitor is still told the anonymous limit. A green F8 is accepted only with a reading of the new text. Whether to make F8 stricter is on the waiting list (`a1-040-f8-lexical`).
    - a fix that calls slowapi's `_inject_headers(resp, request.state.view_rate_limit)` exits 2: the fake request has no `view_rate_limit` (cold review BA, BA-4). A single handler registered for HTTPException that routes 429 exits 2 too: a base-class handler is not read (BA-5).
    - **a green F8 does not change what a visitor on the page reads.** The page never shows the server's text; for every 429 it shows its own copy of the same sentence (`SEARCH_ERROR_SENTENCE.rate_limit`, frontend/src/visibleText.ts:36-42, shown at App.tsx:622-624). F8 judges the API's text only, and the page half has no F8 test. Whether it gets one, and what the page should say to a signed-in visitor, is on the waiting list (`a1-040-f8-page-sentence`).
  - the page half of F2 passes, with a diagnostic, on any main.py assignment to `answer` it cannot evaluate (`answer = answer` included); the backend half runs the block and fails it, so read the two together;
  - the three F3 "reads" checks are a text search in frontend/src, so a read that reaches nothing a visitor sees still passes them (cold review of d587196, I5).
  - the backend half of F2 runs only blocks whose `if` test holds the literal "Verification Failed", so a block keyed on a built-up prefix is not run and F2 stays red; a `return` inside the block cannot run outside its function and fails (cold review of 7a671bf, N-1).
  - the backend half of F2 fails closed: a fix that tests runtime state, or builds the text with a helper this file cannot run, fails and names the stand-in. Truth, iteration, comparison, arithmetic, `with`, `await` and `isinstance` on a stand-in all stop the run, and an `except` inside the block that catches anything in this run fails it, so the block cannot swallow the stop (cold review of 3803d8e, I-3). Three decisions on a stand-in are still not seen: an identity test (`x is None` reads a stand-in as not None), `hasattr` (always true), and one on its printed form (cold review of a81dc2e; 3803d8e, I-3).
  - the backend half of F2 runs only the failure block(s). A later write to `answer` in `search` now fails F2 as "cannot be judged" (cold review of 3803d8e, I-2). A `return` placed BEFORE the block, which makes the block unreachable, is not seen; F2 then passes on the block alone. A fix outside the `if` (an unconditional `re.sub`, a conditional expression) is not run, and F2 stays red; its message says only the block was read (3803d8e, N-2).
  - the phrases are looked for in the text as a reader sees it, on both halves: NFKC, format characters removed, every space-like character one space, case-insensitive, optional space between the words (cold review of d27c29c, I-1, N-2). A look-alike letter from another script (a Cyrillic "e") is NOT read as the phrase.
  - F2 fails when a `return SearchResponse(...)` in `search` after the block sends anything but the bare name `answer` (cold review of d27c29c, I-2). The page half reads only the first such return, by text. A write to `answer` BEFORE the block is not run, so a correct fix placed there reads as a fault (d27c29c, N-3).
  - a top-level name is supplied to the block only if main.py binds it exactly once, by a direct top-level statement; a name bound inside a top-level `if`/`try`/`for`/`with`/`match`, or more than once, is not (cold review of d27c29c, I-3).
  - a name `search` binds itself is its local, so main.py's top-level value of that name is not used for it; a name imported and then rebound is not a constant (cold review of 3803d8e, N-1).
  - the backend register really imports main.py's sibling modules that use only the standard library, so their top-level code runs. It runs under the 5 s timer; a `SystemExit` or a timeout there exits 2, never 0 or 1 (cold review of 3803d8e, I-4).
  - the page's `//` rule masks double-quoted and template strings, and single-quoted strings in a code position, before it looks for a comment (cold review of 3803d8e, N-7). A `//` inside a single-quoted string elsewhere, or inside a template string over several lines, is still cut.
  - the page half of F2 counts brackets on the code alone, without Python strings or `#` comments, so a `#` or a bracket in a log string no longer fails a correct fix (cold review of 3803d8e, N-5, a regression of 3803d8e). A literal inside an open bracket is a keyword argument, not a replacement (N-6). A triple-quoted string over several lines is not seen as a string.
  - main.py's failure block runs in a forked child; a block that ends the process (`SystemExit`, `exit()`, `os._exit`), raises `KeyboardInterrupt` or runs past 10 s is "could not run" and the register exits 2, never 0 (cold review of 94a4783, I-1).
  - the text as a reader sees it also drops combining marks, default-ignorable characters and the blank letters (Hangul fillers, braille blank, Khmer inherent vowels); each half holds the other to the same list, and the phrase patterns have word edges (94a4783, I-4, N-4).
  - every `return` in `search` after the block must be `return SearchResponse(...)`; a returned variable, `**kwargs` or `.model_copy(...)` exits 2, beside a clean return too (94a4783, I-5). On the page half, which has no exit 2, it fails with "COULD NOT JUDGE:", and `return (SearchResponse(...))` in brackets reads as unreadable.
  - the page half finds the block in either quote, with or without the colon, and reads returns in code only, not in strings or comments (94a4783, I-6, N-1). It still stops at the first plain literal in the block (N-2); the backend half reads the whole block.
  - the forked child cannot forge its result through the pipe (e83469d, I-3). Before the block runs, the child moves the pipe to a random fd and checks its inode afterwards, and the parent requires exactly one JSON object holding a random nonce. The block cannot call `open`, `compile`, `exec`, `eval`, `globals`, `vars`, `breakpoint`, `input` or `setattr`. These checks defend against the shapes of a fix, not against code written to attack the register: a block that reaches the register's own objects (for example through a stand-in's `__globals__`) can still forge a result.
  - a `return` inside the failure block exits 2, with a message that says the block runs as module code (e83469d, N-1).
- **A green F2 is not by itself proof of a fix; nor is a green F8.** Every cold review of the source-reading F8 found a shape that turned it green without fixing what a visitor sees, which is why F8 now runs the handler (ruling 20261222e). F2 still reads main.py's source and runs only its failure block, not the route. A fix is accepted on its green checks AND a cold review of the fix itself.
- **Two page-side false fails are known.** A docstring or log string in bot.py that holds "Verification Failed", or a `#` comment inside `CITATION_CHECK_FAILED`'s parentheses that quotes a word, fails page F2 on a correct tree. The backend half reads by ast and is not affected.
- **F6's reach and F7's status are open questions**, as above.
- **Coverage is partial.** It covers what one read-through and eight repros reached. It is not a proof that nothing else is wrong. The second read-through covered the sign-in flow, the reader view and Hebrew and Greek, by reading code and running functions. The third covered retrieval, query expansion, the verse lookup, printed pages, the page's request client and the feedback worker. Nothing was viewed in a browser.
