# Cold review: F21, a search for "Jude 3" is served as Jude 1:3, not refused as a whole chapter

Lane A1, 2026-12-24. Ruling 23o: one cold review (helper EH). EH found no blocker and nothing to fix before
commit, so by the R17 precedent no helper checks the fixes; the note that was taken is proved by the test count
and by a mutant run, recorded below.

## The fault (F21 in the answer-path register, PR #40)

Obadiah, Philemon, 2 John, 3 John and Jude have one chapter, and are cited by verse alone: "Jude 3".
`parse_verse_query` in `backend/verse_ref_query.py` read "Jude 3" as chapter 3 with no verse and refused it:
"A whole chapter is not supported yet: Jude 3. Ask for a verse (Jude 3:1) ...". The advice names a verse that
does not exist. A visitor who typed the usual citation got a refusal and wrong advice. The register's F21 check
fails on release-0.4.0 at a617c64 for all five books.

## The change

- `ONE_CHAPTER_BOOKS`: the five book names, spelled as `BIBLE_BOOK_MAP` gives them.
- One clause, before the whole-chapter refusal: if there is no verse, the chapter number is above 1, and the book
  is in the set, the number is the verse. The result is `VerseQuery(book, 1, [N], ["BOOK 1:N"], "verse")`, shaped
  like every other single-verse result. `gill_search` reads only `refs`.
- "Jude 1" stays refused as a chapter, with "Jude 1:1" as the advice, which is a real verse. Whether "Jude 1"
  means the chapter or verse 1 is not settled here.
- Every other book and shape is unchanged.

## Tests: `backend/test_one_chapter_books_f21.py` (20, run offline under `unshare -rn`; the count is asserted)

1. The clause is in the source exactly once. The five names are in the map, and the set is exactly those five.
2. The five fault cases are served as 1:N. Every alias of the five books ("jd 3", "3 jn 3", "phm 3" ...) is
   served as 1:3, and the check that follows requires every alias, not one per book, to have been served.
3. "Jude 1" is refused as a chapter with "Jude 1:1" advice. "John 3" and "1 John 3" are refused. "Jude 1:3" is
   served. Over every alias and 8 shapes, the old and new parsers differ only on the no-verse one-chapter cases.
4. Mutation arms: without `chapter > 1`; with JOHN added to the set; a ref built the wrong way round. Each is seen.

Results: 20/20 in place. `test_verse_ref_query.py` 40/40. The register's F21 check on this tree: both
preconditions and the F check pass. With the clause removed from a copy (the set kept), 11 of the 20 fail.
On the unfixed base the test aborts on the missing set name, which is not evidence; the clause-removed copy
is the evidence.

## Cold review EH and what was done

- No blocker. EH confirmed: all aliases are served as chapter 1; John and 1 John are still refused; "phil" is
  Philippians and is not caught; ranges and second-chapter shapes are unchanged; "Jude 3-5" and "Jude 1-3" still
  return None (the regex needs ":" or "." after the chapter); `gill_search` uses only `refs`; "Jude 03" is 1:3;
  "Jude 0" is still refused.
- Note 1 (verses past the end, "Jude 30"): not changed. It goes in "Does NOT" below.
- Note 2 (the alias loop skipped an alias that returned None, and the next check needed only one alias per
  book): fixed. Every alias must now give the served result, and the coverage check requires the served list to
  equal the full alias list. Re-run: 20/20; the clause-removed copy still fails 11.
- Note 3 (the wrong-way-round ref arm asserts only that the mutant differs): kept. It is weak but sufficient,
  since the served-result checks above pin the exact ref.

## What this does NOT do

- A verse past the end of the book ("Jude 30"; Jude has 25 verses) is served as JUDE 1:30. The lookup finds
  nothing and the visitor gets the honest "no Gill commentary" message. There is no verse-count table; the module
  says guessing lengths is out of scope.
- "Jude 1" stays a refused chapter, as above.
- "Jude 3:4" is still read as chapter 3 verse 4, which does not exist, and finds nothing. It is not validated.
- "Jude 3-5" (a range without a chapter) is still not parsed as a verse query and goes to ordinary search.
- The page's own reference links (GILL_REF_REGEX needs chapter, ":" or ".", verse) still do not underline "Jude 3"
  in Gill's text, and the Bible-text fetch (`normalize_reference`) still makes odd keys for these books. Neither is
  touched here.
- Whether the volumes that hold these five books are loaded on live is not checked. If they are not, the visitor
  now gets "no Gill commentary" in place of a refusal.
