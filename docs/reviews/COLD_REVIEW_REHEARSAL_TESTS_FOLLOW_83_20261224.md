# Cold reviews: rehearsal tests that follow Lane B's visitor batch (#83) (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54

Merging #83 into the 0.4.0 rehearsal made three test files fail, though the merged code was correct. The tests had pinned
the shape of the code before #83. This commit updates the tests only; no product code changes.

## 1. Page search timeout, read by two backend tests

Files: backend/test_litellm_call_timeouts.py and backend/test_openrouter_deadline.py (helper `_page_timeout_ms`, the same in
both).

Both tests compare backend time limits with the page's search timeout. They read that timeout from frontend/src/App.tsx as
the second argument of `controller.abort(), X)`, and required exactly one such abort. #83 added a second abort, for the
feedback form (FEEDBACK_TIMEOUT_MS).

Each abort now has a block: from the abort to the first `clearTimeout(` after it, or to the next abort if that comes first.
The test takes the one abort whose block contains `sendSearch(`, and still requires exactly one.

Cold reviewer FX: no blocker, 2 should-fix, both applied.
1. With the search abort removed, the feedback abort could be picked, because its block ran on to the search code. The
   block now ends at its own `clearTimeout(`.
2. The last abort's block ran to the end of the file. It now ends the same way.

Check of the fixes (Lane A1):
- Real tree: 6/6 and 10/10.
- Mutant with the search timeout removed (`const timeoutId = 0;`): each test fails exactly one check (5/6, 9/10).

## 2. The fault register's page checks

File: frontend/test/answerPathFaultsBC.test.mjs (F16, F17, F18 and their preconditions).

#83 made three changes that broke the register's pins:
- TextWithVerses now builds Markdown for the whole text, with #gill-verse: and #gill-footnote: links.
- The gallery's size lines changed.
- The scan-failure handler is now a named function.

The test's copy of the F16 region was re-copied and its digest re-pinned (lines 240-302). The size lines were re-pinned.
F18 now follows a named handler one level into its body. Implementer FY.

Cold reviewer GA: no blocker, 2 should-fix and 4 nits. GA rebuilt the digest on its own and it matched. Applied:
1. The F18 precondition was partly dead: handleError's copy of `if (onLoaded) onLoaded();` satisfied it. The line is now
   required inside handleLoad's own body.
2. The F16 copy hardcodes four values that the component defines outside the pinned region: ENTITY_BANG, ENTITY_SLASH,
   VERSE_HREF and FOOTNOTE_HREF. Their four definition lines are now pinned verbatim.
3. Nit: a commented-out `onLoaded()` counted as settling. Comments are now stripped from handler bodies first.

Check of the fixes (Lane A1):
- Real tree: 16/16.
- GA's mutants that had stayed green, rerun with the new test, each fail exactly one test:
  - m2 (handleLoad no longer settles, onError={handleLoad}): fails 15.
  - m3 (commented-out call): fails 16.
  - m7 (VERSE_HREF changed): fails 7.
  - m8 (ENTITY_BANG changed): fails 7.
- FY's earlier mutants (a) to (e) still fail as before.

No fault was found in either check, so there is no further review (23o).

## Does NOT solve

- The F16 copy is still a copy. It is tied to the component only by the region digest and the four pinned lines.
- The non-markdown `parts.map` path is outside the pinned region. The header states that every call site passes
  renderMarkdown={true}; that claim is not tested.
- F17's null-volume branch now checks a gallery line that no longer exists, so it is dead. It is not fixed here.
- F18 follows a handler written as `const name = (...) => {`. A `function` handler, or one defined in a nested scope, gives
  a false red. A dead branch such as `if (false) onLoaded();` still counts as settling.
- The two backend tests read App.tsx as text. A search sent through a helper other than `sendSearch(` would not be found.
  The test then fails, which is the safe direction.
