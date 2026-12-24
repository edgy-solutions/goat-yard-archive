# Cold review DV and check DX: fix for F20 (a book number glued to the book finds no verse)

Lane A1, 24 December 2026. Fault F20 is registered by `backend/test_answer_path_faults_f20.py` on PR #40
(head d55816c). Ruling 20261224b item 5: "The next read-through pass, with a fix PR for each fault."

## What a visitor sees

The page underlines a reference such as "2Sam. xi. 27." (GILL_REF_REGEX allows no space after the number).
- Before: the hover says the verse text was not found. `normalize_reference` made the book key "2sam", and
  BOOK_MAP has only "2 sam".
- After: the hover shows the verse, the same as for "2 Sam. xi. 27.".

## Change

In `normalize_reference`, after the book key is joined: if the key is not in BOOK_MAP, and it is a leading
1, 2 or 3 glued to letters whose spaced form IS in BOOK_MAP, the spaced key is used. Nothing else changes.

## Review DV (cold) and what was done

DV reviewed a first form of the fix, which put a space after any leading 1-3 before the split.
- BLOCKER: that form broke book codes that worked before, when they reach `normalize_reference`. For example,
  "1SA 1:1,2" became ["1 SA 1:1", "1 SA 1:2"], "1co 13:4" became ["1 CO 13:4"], and "2TI 3:16,17" broke the same
  way. Done: the fix was rewritten as above, so a code is never re-spaced unless the spaced key is a known
  book. The test gained four "unchanged" checks on book codes.
- Notes: there are no other callers of `normalize_reference`. The page's pattern emits only "N Book" and
  "NBook" forms.

## Check DX (of the fix)

DX compared 5,070 inputs through the base file and the fixed file. The inputs covered:
- every numbered BOOK_MAP key, in three cases, glued, spaced and with a no-break space;
- roman and arabic chapters, and verse lists;
- book codes, and the forms the page's pattern can emit.

1,684 outputs changed. Every one is a glued form whose spaced key is known, and each now gives the same
valid code as its spaced form. No input that gave a valid result before changed. The test fails on the
base file (3 of 16 checks) and on the first form of the fix (4 of 16), and passes on this one (16 of 16).

## Tests (offline, in copies under `unshare -rn`)

- The new `backend/test_bible_api_glued_number.py`: 16/16. Its check count is asserted.
- `test_answer_path_faults_f20.py` from d55816c: exit 1 on the base, exit 0 with the fix.
- `test_answer_path_faults_bc.py` from d55816c: the same PASS and FAIL list before and after. F9, F10, F11
  and F13 fail both times; they are other faults.

## Found on the way, not fixed here

- A one-chapter book cited by verse alone, such as "3 John 4", gives the key "3 0:4", whether spaced or glued,
  so its hover finds no verse. This is a new candidate fault for the read-through register.
- "2Chron." still fails while "2 Chron." does (fault F13, fixed by #53). Once #53 merges, the glued form
  follows it.

## Does NOT

- Change BOOK_MAP or the page.
- Fix a glued form whose spaced form is itself unknown.
