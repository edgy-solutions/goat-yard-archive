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

## Tests

- `backend/test_answer_path_faults.py` (standalone; run it from `backend/`).
  - 13 preconditions must pass, or the file exits 2.
  - 12 checks, 12 fail. Exit 1 means "at least one fault is still there"; exit 2 means a precondition failed or the check count moved.
- `frontend/test/answerPathFaults.test.mjs` (`node --test`, Node 22.18 or later).
  - 3 PRECONDITION tests pass.
  - 6 F tests fail.

**Shown to be able to pass** (each proof run on a scratch copy, never on the branch):
- F5: a case-insensitive `_SID_IN_ANSWER_RE` in main.py makes both F5 checks pass.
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
- **Tests:** backend F2 ×2, on bot's real answer; frontend F2, on the page text. This is one fault, fixable on either side. Both halves turn green if bot stops writing the sentence, or if main.py's `Verification Failed:` block replaces the answer (read from source). The page half also turns green if the page stops showing it.
- **The "['']" detail** comes from the copy of the page render, not from a browser.

### F3. "No relevant commentary found." wears the green Verified badge, and three response fields are never read
- **What a visitor sees:** "No relevant commentary found." (or "Gill's commentary has no entry for …") under a green "✓ Verified Source". A verse range where some verses have no commentary looks complete. Refusals and failed answers all wear the same "⚠️ Unverified".
- **Where:**
  - main.py ~893-905 returns that text with `verified=True` and `evidence=[]`.
  - App.tsx:708-710 shows the green badge whenever `verified` is true.
  - `answer_unavailable` (main.py:1295), `unsupported_query` (:816) and `range_verses_without_commentary` (:904, :1304) are set, but nothing in frontend/src reads them.
- **Tests:** frontend F3 ×4.
  - The three "reads" tests need a property read (`.field`) in code. A type declaration or a comment does not count.
  - The badge test reads `verified` from main.py's return, so a main.py fix turns it green. A page-side fix changes the badge branch; its precondition then fails, and the badge COPY must be updated with that fix.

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
- **Tests:** backend F5 ×2. main.py cannot be imported in the test venv (no fastapi), so the regex line is read from source and run.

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
- **Test:** backend F8, by ast. It passes when the handler uses who was limited or the configured limit, or when it stops giving both lines to everyone.

## Seen but not tested (internal, nothing a visitor sees)
- main.py never reads the bot's `structured_violations`, `payload` or `meta`.
- When the answer deadline is hit, the answer is counted as fine.
- gill_search.py ~393-397 swallows a `json.loads` failure without a word.

## What this does NOT do
- **No fault is fixed here.** Fixes go in 0.4.0 drafts, each one turning its checks green.
- **Many checks copy code instead of calling it.** These are F1, F2 (page half) and the F3 badge on the page side, the main.py regex line in F5, and the label rule in F6. Each copy is marked COPY, and a precondition fails if the copied source is gone or reordered. The badge precondition checks the branch order; the F6 precondition reads ingest.py. A fix that changes the shape of that code fails its precondition and must update the copy.
- **Some checks expect one shape of fix.** A fix of another shape may leave them red until they are updated with it:
  - F4 expects the stored label in the answer;
  - F5 mirrors main.py's `refused` rule;
  - F6 expects `_norm_sid` to keep the "?";
  - F8 accepts any use of the limit context.
- **F6's reach and F7's status are open questions**, as above.
- **Coverage is partial.** It covers what one read-through and eight repros reached. It is not a proof that nothing else is wrong. The sign-in flow, the reader view and the Hebrew and Greek rendering were not read.
