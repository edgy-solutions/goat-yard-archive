# Cold review: the register learns the F3 badge order (20261224)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54

**What was reviewed:** `frontend/test/answerPathFaults.test.mjs` on this branch at 269a2fa, with uncommitted changes. The F3 fix (#98, 34c5d5b) changes App.tsx's badge to `answer_unavailable || unsupported_query || no evidence`. The register knew only two badge orders, so on the rehearsal its badge precondition and its F3 badge check failed (rehearsal clash R20). The change adds `BADGE_ORDER_F3`, requires exactly one of the three orders, and adds an 'F3' badge COPY.

**Reviewer:** EP, cold, given the code and the three trees, not my conclusions.

## Findings

- **Blocker:** none.
- **Should-fix (fixed):** the F3 badge check judged only `evidence: []`. Both the '#30' COPY and the 'F3' COPY send that to "No Passage Quoted", so no input exercised F3's own terms. A new check now gives passages back with `answer_unavailable` set, and with `unsupported_query: 'cross_chapter'`. It passes on the F3 rule. On the #30 rule the page shows "Unverified" and the check fails, which a mutant of the rehearsal copy confirms.
- **Note (fixed):** the old check's diagnostic credited F3, although #30's evidence-first rule alone meets it. Its diagnostic now names #30 for both shapes. The new check names F3.
- **Note (checked by Lane A1, not by EP):** #98 is the F3 PR, and 34c5d5b is its head (GitHub API, 20261224).

## What EP confirmed

- The third order matches the F3 App.tsx piece by piece, and no order's first piece is a substring of another's.
- Two badge blocks in one App.tsx give a null shape, and both checks fail.
- When a field is dropped, the order is swapped, `||` becomes `&&` or a field is added, the order is not found, and the checks fail loudly.
- When the F3 condition appears only in a comment or a string, the shape is read as #30, which is the real rule.

## Runs after the fix (node --test, offline)

- **This branch:** 11 tests. The preconditions pass, and every F check fails while its fault is present (F1, F2, F5, F3 ×5).
- **F3 fix tree:** check 11 passes. Precondition 1 fails with ENOENT because the register's Python half is not on that branch. F1 and F5 fail; they are not fixed there.
- **Rehearsal 12383f1 copy:** 10 of 11 pass. F1 fails, as expected: Lane B's #50 is not in the rehearsal.
- **Mutant** (the rehearsal's badge set back to #30's first condition): the shape is read as #30, and checks 7, 8 and 11 fail (F1 fails too, as on the rehearsal).

## Does NOT solve

- The badge is still judged by a COPY of App.tsx's rule, not by rendering the page.
- The new check uses a made-up response. It does not run `/search`.

## Check of fixes (EP2)

No blocker and no should-fix. Test 11 closes the should-fix: each of its two cases alone separates F3 from #30, and every run above reproduced on fresh copies. Note: nothing asserts the case count, so emptying the two-item list would make the loop vacuous; the list is a literal directly above the loop. Reports: REPORT EP and REPORT EP2, kept in Lane A1's private data.
