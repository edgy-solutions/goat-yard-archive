# Cold review: register check F21, a one-chapter book searched without its chapter

Lane A1, 2026-12-24. Ruling 23o: one cold review (helper EG). It found no blocker and no should-fix, so no
helper check of fixes was needed. The three notes taken are proved by the mutants below.

## The fault

Obadiah, Philemon, 2 John, 3 John and Jude each have one chapter. `parse_verse_query`
(backend/verse_ref_query.py) reads a search such as "Jude 3" as chapter 3, with no verse, and refuses it as a
whole chapter. The refusal message becomes the search answer (`SearchResponse.answer`, `refused=True`, in
backend/main.py). The visitor reads: "A whole chapter is not supported yet: Jude 3. Ask for a verse (Jude 3:1) or a
range inside the chapter (Jude 3:1-5)." Jude has no chapter 3.

The fault was found from the note in #88's test, `backend/test_bible_api_glued_number.py`, which said "3 John 4" was
not tested. Probing showed two related things that are not registered:
- The hover on the reader's page never sends "Jude 3", because the page's pattern needs a chapter. There is no
  underline and no wrong text.
- A code with the chapter glued on, "1SA1:1", goes to ordinary search. That gives no wrong answer.

## The check (backend/test_answer_path_faults_f21.py)

- PRE: each verse written with chapter 1 ("Jude 1:3") is served as that verse.
- PRE: a whole chapter of a book with many chapters ("John 3") is still refused as a chapter.
- F21: each of the five searches is either served as chapter 1, or refused with advice that names chapter 1 and
  not the missing chapter. Which of the two 0.4.0 should do is left to the fix.
- On the register branch at 8e609f2 the run exits 1. Both PREs pass, and F21 fails on all five cases.

## Mutants (each on a throwaway copy of the tree)

| Mutant | Expected | Got |
|---|---|---|
| MS: served as chapter 1 | pass | rc 0 |
| MR: refused, naming chapter 1 | pass | rc 0 |
| MU: refused, naming chapter 1 in capitals | pass | rc 0 |
| MW: the old advice plus chapter 1 | fail | rc 1 |
| MX: served as the missing chapter, verse 1 | fail | rc 1 |
| M0: refused, naming 1:30 for 3 | fail | rc 1 |
| MC: every whole chapter served as chapter 1 | not judged | rc 2 (PRE fails) |

## Review EG and its disposition

EG confirmed the header against the code. It also confirmed that each book is in the parser's map under the
names used, and that each verse exists.

| Finding | Disposition |
|---|---|
| 1. The pointer to #88's test names a file that is not in this tree. | Fixed. The header names the branch. |
| 2. The F check cannot pass while the fault is present. | No change. |
| 3. The refusal test was case-sensitive, so a correct "JUDE 1:3" would have failed. | Fixed. The match ignores case and needs a boundary after the verse. Mutants MU and M0 prove it. |
| 4. Any refusal kind counts. | No change. That is intended. |
| 5. "Jude 3:4", "Jude 3:4-5" and "Jude 3-5" are not listed. | Fixed. They are added to "Not tested here". |
| 6. The counts and the audit hook match F20. | No change. |

## Does NOT

- It does not fix the fault. A fix goes in its own 0.4.0 draft.
- It does not measure how often visitors make such a search. No search log is read (ruling 20t).
- It does not cover a chapter that a one-chapter book does not have, given with a verse ("Jude 3:4").
- It does not cover the odd keys `normalize_reference` gives for these forms. Nothing on the page sends it them.
