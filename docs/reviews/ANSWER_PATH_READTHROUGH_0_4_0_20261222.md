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
  - 12 preconditions must pass, or the file exits 2. An uncaught exception also exits 2, never 1.
  - 12 checks. On this branch, 12 fail. On the 0.4.0 stack, 10 fail and F2's two pass. Exit 1 means "at least one fault is still there" and every failure is a judged fault; exit 2 means the register could not judge: a precondition failed, the check count moved, or a check could not run or judge main.py's block (the run ends "REGISTER COULD NOT JUDGE: N check(s) could not run; exit 2"; cold review of d27c29c, N-5).
- `frontend/test/answerPathFaults.test.mjs` (`node --test`, Node 22.18 or later).
  - 3 PRECONDITION tests pass.
  - On this branch, 7 F tests fail. On the 0.4.0 stack, F2 and the F3 badge pass and 5 fail (F1, F5 and the three F3 reads).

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
- **Test:** backend F8, by ast. It passes when the handler stops giving both lines to everyone, or when context reaches the text. Context is anything read from the handler's own parameters (`request`, `exc`), or getenv, environ or settings. The phrase may be a string in the handler or a constant main.py defines or imports; a 429 may be the number or `<parameter>.status_code` (cold review of 7a671bf, I-1, N-2). A handler that returns a call to another main.py function is read together with that function, one step deep. The text of each 429 return is also read as text where it can be: a literal, a constant main.py binds once, or an attribute of a module main.py imports. When every 429 return's text is readable and the two phrases are not both in it, the text has been reworded and F8 passes (cold review of a81dc2e, I-3, I-4). It reaches the text in one of two ways. It is composed into the expression that holds the phrase (an f-string, `+`, a method on the text, `or`, a conditional), directly or one assignment back. Or an `if` tested on context returns a 429. A context field beside the text, such as `"limit": exc.detail`, does not count, and neither does an early return of another status.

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
  - F8 reads structure, not words: a text that composes context but still tells every visitor "ten inquiries" passes;
  - F8 counts every 429 return in the handler, an unreachable one too, so a dead return that keeps the old text keeps F8 red; a text built by a helper function it cannot read keeps F8 red too (cold review of a81dc2e);
  - the page half of F2 passes, with a diagnostic, on any main.py assignment to `answer` it cannot evaluate (`answer = answer` included); the backend half runs the block and fails it, so read the two together;
  - the three F3 "reads" checks are a text search in frontend/src, so a read that reaches nothing a visitor sees still passes them (cold review of d587196, I5).
  - the backend half of F2 runs only blocks whose `if` test holds the literal "Verification Failed", so a block keyed on a built-up prefix is not run and F2 stays red; a `return` inside the block cannot run outside its function and fails (cold review of 7a671bf, N-1).
  - the backend half of F2 fails closed: a fix that tests runtime state, or builds the text with a helper this file cannot run, fails and names the stand-in. Truth, iteration, comparison, arithmetic, `with`, `await` and `isinstance` on a stand-in all stop the run, and an `except` inside the block that catches anything in this run fails it, so the block cannot swallow the stop (cold review of 3803d8e, I-3). Three decisions on a stand-in are still not seen: an identity test (`x is None` reads a stand-in as not None), `hasattr` (always true), and one on its printed form (cold review of a81dc2e; 3803d8e, I-3).
  - the backend half of F2 runs only the failure block(s). A later write to `answer` in `search` now fails F2 as "cannot be judged" (cold review of 3803d8e, I-2). A `return` placed BEFORE the block, which makes the block unreachable, is not seen; F2 then passes on the block alone. A fix outside the `if` (an unconditional `re.sub`, a conditional expression) is not run, and F2 stays red; its message says only the block was read (3803d8e, N-2).
  - the phrases are looked for in the text as a reader sees it, on both halves: NFKC, format characters removed, every space-like character one space, case-insensitive, optional space between the words (cold review of d27c29c, I-1, N-2). A look-alike letter from another script (a Cyrillic "e") is NOT read as the phrase.
  - F2 fails when a `return SearchResponse(...)` in `search` after the block sends anything but the bare name `answer` (cold review of d27c29c, I-2). The page half reads only the first such return, by text. A write to `answer` BEFORE the block is not run, so a correct fix placed there reads as a fault (d27c29c, N-3).
  - a top-level name is supplied to the block only if main.py binds it exactly once, by a direct top-level statement; a name bound inside a top-level `if`/`try`/`for`/`with`/`match`, or more than once, is not (cold review of d27c29c, I-3).
  - F8 reads the handler main.py REGISTERS for RateLimitExceeded, whatever its name; none or more than one registration exits 2 (cold review of d27c29c, I-5). A call in the 429 text to a function defined in main.py is read one step; a call to anything else (a function imported from another module included) is unreadable and keeps F8 red, even on a correct fix (I-4). A 429 branch whose test can never be true still counts as branched (N-1); a dict lookup is unreadable and keeps F8 red (N-4); a helper whose own text varies with context and still says the phrases reads as not varying.
  - a name `search` binds itself is its local, so main.py's top-level value of that name is not used for it; a name imported and then rebound is not a constant (cold review of 3803d8e, N-1).
  - the backend register really imports main.py's sibling modules that use only the standard library, so their top-level code runs. It runs under the 5 s timer; a `SystemExit` or a timeout there exits 2, never 0 or 1 (cold review of 3803d8e, I-4).
  - F8 reads a delegate's parameter as the text its call passes (a literal), or as context when the call passes context; a handler parameter with a literal default is that text (cold review of 3803d8e, I-1). `dict(...)` and `json.dumps`/`loads` are read; joined parts are joined without a space (3803d8e, N-3, N-4).
  - the page's `//` rule masks double-quoted and template strings, and single-quoted strings in a code position, before it looks for a comment (cold review of 3803d8e, N-7). A `//` inside a single-quoted string elsewhere, or inside a template string over several lines, is still cut.
  - the page half of F2 counts brackets on the code alone, without Python strings or `#` comments, so a `#` or a bracket in a log string no longer fails a correct fix (cold review of 3803d8e, N-5, a regression of 3803d8e). A literal inside an open bracket is a keyword argument, not a replacement (N-6). A triple-quoted string over several lines is not seen as a string.
  - main.py's failure block runs in a forked child; a block that ends the process (`SystemExit`, `exit()`, `os._exit`), raises `KeyboardInterrupt` or runs past 10 s is "could not run" and the register exits 2, never 0 (cold review of 94a4783, I-1).
  - any route that sets an exception handler other than one `add_exception_handler(RateLimitExceeded, h)` or one `@app.exception_handler(RateLimitExceeded)` exits 2: a store to `exception_handlers`, a `getattr` route, a status-code registration, an alias, a constructor `exception_handlers=` (94a4783, I-2, N-3). A correct fix in one of those styles exits 2 too.
  - F8 reads the handler, its delegate and a helper in the 429 text by their def only when the def is what the name is at run time: not rebound at module level, not decorated (beyond the handler's own registration), not bound inside the handler. Otherwise F8 could not judge, exit 2 (94a4783, I-3). Since round 11, a def is also unsure when main.py stores an attribute on its name (`name.__code__ = ...`), deletes it or passes it to `setattr`, and every read def is unsure when main.py calls `globals`, `vars`, `setattr`, `exec` or `eval` at all, so a fix that uses one of these exits 2 (e83469d, I-2).
  - the text as a reader sees it also drops combining marks, default-ignorable characters and the blank letters (Hangul fillers, braille blank, Khmer inherent vowels); each half holds the other to the same list, and the phrase patterns have word edges (94a4783, I-4, N-4).
  - every `return` in `search` after the block must be `return SearchResponse(...)`; a returned variable, `**kwargs` or `.model_copy(...)` exits 2, beside a clean return too (94a4783, I-5). On the page half, which has no exit 2, it fails with "COULD NOT JUDGE:", and `return (SearchResponse(...))` in brackets reads as unreadable.
  - the page half finds the block in either quote, with or without the colon, and reads returns in code only, not in strings or comments (94a4783, I-6, N-1). It still stops at the first plain literal in the block (N-2); the backend half reads the whole block.
  - exception-handler registration is an allow-list (cold review of e83469d, I-1, N-2). Counted: a top-level call statement `X.add_exception_handler(...)` and a decorator `@X.exception_handler(...)` on a top-level def. Any other mention of those names (a stored alias, a `functools.partial`, a registration in a loop, `if` or function), a star import, or RateLimitExceeded bound any way but one plain `from M import RateLimitExceeded`, exits 2. An int status code other than 429 is ignored. The int 429, or a constant-shaped name such as `HTTP_429_TOO_MANY_REQUESTS`, exits 2, because Starlette looks up a status-code handler before the class handler for an HTTPException, and this file cannot check offline whether slowapi's RateLimitExceeded is one.
  - the forked child cannot forge its result through the pipe (e83469d, I-3). Before the block runs, the child moves the pipe to a random fd and checks its inode afterwards, and the parent requires exactly one JSON object holding a random nonce. The block cannot call `open`, `compile`, `exec`, `eval`, `globals`, `vars`, `breakpoint`, `input` or `setattr`. These checks defend against the shapes of a fix, not against code written to attack the register: a block that reaches the register's own objects (for example through a stand-in's `__globals__`) can still forge a result.
  - a `return` inside the failure block exits 2, with a message that says the block runs as module code (e83469d, N-1).
  - round 12 (cold review of a9b43cd). The first argument of a counted registration must have one of these shapes: the class; an int other than 429; a CapWords class name imported once by a plain `from M import Name`; a builtin exception class that main.py never rebinds; or `module.Class` under a plain `import`. Anything else exits 2. That includes an enum value such as `http.HTTPStatus.TOO_MANY_REQUESTS.value`, which passed F8 before (I-2, N-5). The child picks its pipe's fd below the open-file limit and retries. Before this, a machine with `ulimit -n 256` exited 2 on most runs whatever main.py held (I-1). A bare reference to `setattr`, `eval` and the like now counts as well as a call (N-4).
  - stated limits, round 12. A 429 text read from app state or the request (`request.app.state.msg`) reads as reworded, so F8 passes while the visitor may see the old text (N-3). Code written to attack the register can reach the child's nonce and fd through a traceback's frames (N-6). A class-shaped name that holds a status code is read as a class (I-2).
  - round 13 (cold review of 62e2509). The code swap that round 12 refused for the bare name `setattr` passed F8 when spelled `builtins.setattr`, `from builtins import setattr`, `getattr(builtins, 'setattr')`, `object.__setattr__` or `h.__setattr__`. F8 now exits 2 when main.py has an attribute named after a dynamic name or after a function's or module's inside (`__code__`, `__dict__`, `__globals__` and so on), an import of `builtins` or of a dynamic name, the names `__builtins__` or `__import__`, or a string equal to any of these (F-1). The same rule refuses an edit of the builtins module (F-2). Two plain imports of one package are accepted as a dotted root (F-3). Stated: a dynamic name built from pieces at run time and reached without `__import__`, a string lookup or a listed attribute is not seen.
  - round 14 (cold review of 5aa4b1d). Five writes to main.py's own namespace still passed F8 with the old text: `locals()[...]` at module level, `sys._getframe().f_globals[...]`, `inspect.currentframe().f_globals[...]`, `sys.modules[__name__].handler = old` and `mock.patch.object(...)` (AH-1). So did a store on a backend module whose literal F8 reads (`ratetext.RATE_TEXT = old`, AH-2). F8 now also exits 2 on `locals` at module level, `delattr`, a frame or module-table route (`f_globals`, `f_locals`, `_getframe`, `currentframe`, `modules` and the like), an import of `importlib`, `gc`, `inspect`, `ctypes`, `unittest` or `mock` or a use of `import_module`, `get_referrers`, `get_objects` or `getmodule`, a string equal to a name main.py binds at module level other than by a plain `import` (so the string `"http"` in `@app.middleware("http")` beside an `import http` is not a route), an attribute store named after a read def, and a store on an imported backend module or through a call. A registration's class root that is stored to, named in a string (unless it is bound only by a plain `import`), or imported only inside a function is a route not read (AH-3). A piece of an f-string with a `{...}` part is no longer read as a string (AH-4), and `from .builtins import` is not the builtins module (AH-5). Stated: a name built from pieces at run time is still not seen; a store through any call (`logging.getLogger(...).propagate = False`) and a read-only `operator.attrgetter` on `sys.modules` exit 2 (over-matches, the safe direction).
  - round 15 (cold review of f3b809c). A store on main.py's own module object, reached by a spelling the round-14 list did not hold (`pkgutil.resolve_name(__name__)`, `import backend.main as m`, `from backend import main`, `import __main__`), still swapped the constant the handler returns and passed F8 (AJ-1). So did a store on a sibling module through an alias, a loop variable, `from backend import x` or `import backend.x` (AJ-2). A store is now judged by the name it stores, not by how its object is reached: F8 exits 2 on a store or delete, at any depth and in any scope, of an attribute named like a literal F8 reads, a sibling module main.py imports or anything that sibling defines, a name main.py imports, or a class main.py defines; and on a store of an attribute named like any other module-level name of main.py when its object is a bare name or a chain from an imported name. `app.state.limiter = limiter` stores into `app.state` and is still read. A dotted registration `m.sub.Cls` is a route not read when any store names `Cls` (AJ-3). Parameter annotations are read as module level (AJ-4). The reason for a second binding of RateLimitExceeded names its line (AJ-5). Stated: a store on a third-party class or on `app` itself (`JSONResponse.render = ...`, `app.__class__ = ...`) is not a route this file reads; over-matches (exit 2, the safe direction): a store on any bare name of an attribute named like a module-level name of main.py, a store of an attribute that shares a name with anything a sibling defines, a store inside a function that may never run, and an annotation under `from __future__ import annotations`.
  - round 16 (cold review of b530b70). A walrus in a parameter, return or module-level annotation (`def _pad(a: (custom_rate_limit_handler := _old_h)): pass`) rebound the handler name before the registration, and F8 passed while the old text was registered (AM-1, IMPORTANT): round 15 read annotations as module level but did not count the names they bind. They are counted now. A helper the 429 text calls was read even when main.py stored an attribute named like it (`_holder.m._limit_text = old`, AM-2); it is now unread, as the handler and a delegate already were. A store of the middle part of a dotted registration (`_s = slowapi; _s.errors = ...`) is now a route not read, like a store of its class (AM-3); a rate-limited visitor would have got a 500. Stated (AM-4): the string rule counts a name taken by `from M import Y`, so a forward-reference annotation such as `request: "Request"` exits 2 (the safe direction); only names bound solely by plain `import X` are left out.
- **A green F2 or F8 is not by itself proof of a fix.** Every cold review of this register so far has found a shape that turns one of them green without fixing what a visitor sees. Each shape found is now closed or stated above, but these two checks read main.py's source; they do not run the route. A fix is accepted on its green checks AND a cold review of the fix itself.
- **Two page-side false fails are known.** A docstring or log string in bot.py that holds "Verification Failed", or a `#` comment inside `CITATION_CHECK_FAILED`'s parentheses that quotes a word, fails page F2 on a correct tree. The backend half reads by ast and is not affected.
- **F6's reach and F7's status are open questions**, as above.
- **Coverage is partial.** It covers what one read-through and eight repros reached. It is not a proof that nothing else is wrong. The sign-in flow, the reader view and the Hebrew and Greek rendering were not read.
