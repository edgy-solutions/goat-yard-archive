# Implementers FM, FN, FO and FQ, cold review FP, check of fixes FS: F24, F25 and F26 in ingest (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Each fault is fixed on its own branch on a617c64 (release-0.4.0)
and changes only pipeline/scripts/ingest.py plus one new test. This file is committed with all three, so that each
commit points to the same record:

- F24: laneA1/fix-f24-ingest-hyphen-join-040-20261224, test pipeline/scripts/test_ingest_hyphen_join_f24.py.
- F25: laneA1/fix-f25-ingest-footnotes-per-page-040-20261224, test pipeline/scripts/test_ingest_footnotes_f25.py.
- F26: laneA1/fix-f26-ingest-lemma-at-mark-040-20261224, test pipeline/scripts/test_ingest_lemma_f26.py.

Process: the implementers worked from written specs. The cold reviewer was given the code and its purpose, not the
authors' conclusions. Ruling 20261223o allows one cold review, then one check of the fixes. The check found no blocker,
so no further review was run.

## The faults (found in read-through 4, ingest's stored text)

- **F24:** clean_text joined a line-end hyphen to the next line with a space ("after- wards"). It now closes the break
  up and keeps the hyphen ("after-wards"), because a printed hyphen at a line end may be part of the word. Ingest never
  picks the joined spelling. Each place is logged at WARNING. On volumes 1 and 7 this changes 51 places on 5 file
  pages; nothing else in the stored text differs.
- **F25:** note numbers restart on every page, but extract_footnotes kept one note per number across the two pages it
  joins. When a verse crosses a page break and uses the same number on both pages, one note was lost. A definition
  that runs over several lines also lost its later lines to the body. Notes are now parsed one page at a time and kept
  per (page, number). Notes kept on volumes 1 and 7 went from 5,275 / 3,779 (release-0.4.0) to 7,640 / 5,082. Removals
  of the next page's first line (that line sits directly under the last definition on 1,480 of 1,704 page files) are 0
  and 0.
- **F26:** split_lemma cut the verse heading's lemma at the first "]" on the line, which can be the end of a footnote
  mark "[^N]". This happens in 2 places (vol.1 page635). It now cuts at the heading's own "]" and keeps the old cut
  when that bracket is the only one. The 20 lines whose only "]" is a mark's are unchanged.

## Cold review FP

None of the three changes has a blocker. F24 and F26 have no should-fix.

- **F25 should-fix 1, taken.** Printed furniture became note text: `<!-- retry -->` comment lines, a "[*]:" line, and
  potentially a verse or "#" heading under a definition. A continuation now stops at each of these, and inline
  comments are stripped from note text.
- **F25 should-fix 2, taken.** When one page lacked a definition, the fallback took the same number from the other
  page. With numbers restarting per page, that is a different note. There is now no fallback when the other page has
  its own reference of that number; one warning is logged instead.
- **F25 nit 3, taken.** Empty notes are not emitted.
- **F24 nit 1, taken.** The verse-heading guard is now case-insensitive.
- **Named limits, not fixed:**
  - F24: the join crosses a blank line. There is one real place, vol.1 page148: "harm-" at the end of a paragraph
    is closed up with the next one.
  - F25: a printer's signature ("F f") or a running head under a note can still join it.
  - F25: notes now come in reading order, not number order.
  - F26: if the heading wraps onto line 2, the lemma is still cut early.

## Implementer FQ (fixes)

- **F25:** 46 checks pass. Against the F25 file as it was before FQ's edit, 21 fail.
  - Continuation definitions went from 20 to 17 in vol.1 and from 10 to 8 in vol.7.
  - The fallback warning fires 15 times in vol.1 and 7 times in vol.7.
- **F24:** 24 checks pass. With the old case-sensitive guard, exactly the two new checks fail. The data check is
  unchanged: 51 places, 5 pages, other differences 0.

## Check of the fixes FS

All four items are fixed, and there is no blocker.

- **Mutants:** removing the case-insensitive flag fails 3 F24 checks and 5 F25 checks.
- **Volumes 1 and 7 (7,534 definitions):**
  - 5 continuation runs hit a stop, and all 5 are correct: 4 comments and 1 "[*]:" line.
  - No real continuation is cut by a "ver" or "#" line, and "very" and "verily" are not matched.
  - 16 empty notes are dropped.
- **Nits, left as named limits:**
  - the blank-line join above (2 places; the second is protected by the verse guard);
  - "Vers. 5" is not a heading to either rule (no such heading in volumes 1 and 7);
  - an unclosed "<!--" in a note stays as text;
  - a next-page first line that exactly equals a continuation line of the same number would be removed (none seen).

## Tests

Every test file was run under `unshare -rn` with the uv-built venv, and each fails against the base ingest.py:

| Test | Passing | Failing against the base |
|------|---------|--------------------------|
| F24  | 24/24   | 12                       |
| F25  | 46/46   | 32                       |
| F26  | 14/14   | 3 with the old rule      |

F24 and F25 edit clean_text in different hunks. After both are merged into the rehearsal, both tests are run again.
