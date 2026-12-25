# Cold review: F6, a passage whose chapter or verse the page metadata cannot give no longer gets a "?" label

Lane A1, 2026-12-24. Ruling 23o: one cold review (helper ES), then one check of the fixes (ES2). Ruling 24c: the
choice of fix (option 1, fix at the source) was taken without Chris; it is offline and can be undone.

## The fault (F6 in the answer-path register, PR #40)

`extract_verses_regex` in `pipeline/scripts/align_verses.py` wrote `?` into a passage's ref when the page
metadata had no usable chapter, or a chapter but no verse: `"<BOOK> ?:<v>"`, `"<BOOK> <c>:?"`. Ingest turns a ref
into the sentence label (`" "` and `":"` become `"_"`), so the label held a `?`. The answer readers (`_ANY_CITE_RE`
in `backend/bot.py`, `_SID_IN_ANSWER_RE` in `backend/main.py`) accept only `[A-Za-z0-9_]` before `_S<n>`, so a
citation of such a passage was refused, and the visitor saw "No passage quoted" for text that is in the archive.
The data census (lane data, not committed): vol.1 88 file pages and vol.7 27 file pages make at least one such ref.

## The change

- `extract_verses_regex` takes a new `page_name` argument; `extract_verses` passes it.
- A ref that would have held a `?` now carries the file page instead, from the file name `page<n>_image<m>`:
  - chapter unknown: `"<BOOK> FILEPAGE<n>"` for text before the first verse marker, `"<BOOK> FILEPAGE<n>:<v>"` per
    marker;
  - chapter known, no verse: `"<BOOK> <c> FILEPAGE<n>"`.
- `IMAGE<m>` is added when m is not 1. The image number is the volume number (the Dagster asset names a page
  `page{page}_image{volume}`; all 959 vol.1 metadata files end `_image1`, all 882 vol.7 files `_image7`), so the
  same file page in two volumes gives two refs.
- A chapter counts as known only when it is ASCII digits (`isascii() and isdigit()`).
- With no usable `page_name` (only a direct call can do this; `process_page` always passes one) the old intro form
  is used and an ERROR is logged.
- Refs where the chapter and verse are known, and the pre-ref `"<BOOK> <c> End"`, are byte-identical to before.

Why the file page: ingest derives a chunk's UUID from its ref alone (`ingest.py:1039`). Round 1 of this fix used the
existing intro forms `"<BOOK>"` and `"<BOOK> <c>"`; ES found that every unplaced passage of a book would then share
one UUID and overwrite the others, and overwrite the book's intro. Round 1 was withdrawn before commit.

How ingest reads the new refs (ES2, from `ingest.py` ~903-931): `"<BOOK> <c> FILEPAGE<n>"` gives chapter c, verse
`""`; `"<BOOK> FILEPAGE<n>"` gives chapter 0, verse `""`; `"<BOOK> FILEPAGE<n>:<v>"` gives chapter 0, verse v.
Chapter 0 is what the old `"?"` refs gave too.

## Tests: `pipeline/scripts/test_align_verse_labels_f6.py` (434 checks, offline)

- The new arm is read from the source with `ast`, not imported; the OLD arm is the same method from
  `git show a617c64` and must show the fault (`?` in its refs).
- Every no-marker, marker, spillover and header-split case, with chapter known, unknown, missing, non-ASCII digit
  and unparsable verse; image 2; zero-padded page numbers.
- Distinctness: refs within a call; two file pages; the same file page in volumes 1 and 7; no new ref equals an
  intro ref.
- Outside witness: `_ANY_CITE_RE` and `_SID_IN_ANSWER_RE`, read from the repo, accept every new label and refuse the
  old `?` labels. Labels ending `_End_S00` are exempt (see "Does NOT solve").
- The check count is pinned.

## Mutants (each on a throwaway copy via ALIGN_SRC; all caught)

| Mutant | Checks failing |
|---|---|
| (ER2) no `:<v>` on chapter-unknown marker refs | 12 |
| (ER2) lower-case `FilePage` token | 62 |
| (ER2) `"<BOOK> <c>:?"` restored | 15 |
| (ES2) `chapter_known = isdigit()` without `isascii()` | 10 of 409 |
| (round 3) no `IMAGE<m>` part | 5 of 434 |

## Review ES (cold) and ES2 (check of fixes)

| Finding | Severity | Disposition |
|---|---|---|
| Round-1 refs `"<BOOK>"` / `"<BOOK> <c>"` collide through the UUID at `ingest.py:1039` | blocker | Fixed: page token (ES2: fixed) |
| Spillover with an unknown chapter merges into the book intro | should-fix | Fixed by the page token; open only on the ERROR path with no page_name (ES2) |
| The test did not check ref distinctness | should-fix | Fixed (ES2: fixed) |
| `isdigit()` accepts non-ASCII digits | nit | Fixed (ES2: fixed, mutant caught) |
| A method name listed in the test's METHODS that the source does not have | nit | Removed |
| Book name unvalidated; a multi-word book breaks ingest's `split()` | nit | Not changed: predates F6 |
| (ES2) "FILEPAGE<n>" can repeat when one book spans two volumes | should-fix | Already closed: the image number is the volume number; docstring now says so and a test pins it (round 3, no behaviour change) |
| (ES2) refs on the ERROR fallback path are not unique | nit | Not changed: unreachable from `process_page`; logged loudly |

## Suites

Every suite on the fix tree, by the lane's runner: identical to the base a617c64, plus this test.

## Does NOT solve

- Live keeps its `?` labels until a re-ingest, which only Chris can authorise.
- The pre-ref `"<BOOK> <c> End"` gives a label with lower-case `End`, refused by both readers on the base already.
  Separate fault, not changed here.
- A chapterless page split by a `# Chapter` header gives the pre-ref `"<BOOK>"`, which can still equal the book
  intro. Unchanged pre-ref logic.
- Front-matter pages give junk book names (a preface's first word, `null`); their refs are now unique but still
  name no book.
- Multi-word book names (`1 JOHN`) still break ingest's parse; predates F6.
- The ValueError fallback in the verse-range parse cannot be reached; left as is.
