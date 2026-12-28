# Implementers GG, GH and GJ, cold review GI, check of fixes GL: F27 and F28 in ingest (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Each fault is fixed on its own branch on a617c64 (release-0.4.0)
and changes only pipeline/scripts/ingest.py plus one new test. This file is committed with both, so that each commit
points to the same record:

- F27: laneA1/fix-f27-ingest-verse-across-pages-040-20261224, test pipeline/scripts/test_ingest_verse_across_pages_f27.py.
- F28: laneA1/fix-f28-ingest-chunk-identity-040-20261224, test pipeline/scripts/test_ingest_chunk_identity_f28.py.

Process: the implementers worked from written specs. The cold reviewer was given the code and its purpose, not the
authors' conclusions. Ruling 20261223o allows one cold review, then one check of the fixes. The check found no blocker
and no fault in the code, so no further review was run.

## The faults (found in read-through 5, how ingest stores a verse that spans pages)

- **F27:** for the last verse record on page P, process_page looked ahead to page P+1 only. Where a verse's commentary
  runs on across pages with no verse head of their own, the text on P+2 and later was in no chunk. The fix walks on
  page by page (plan_continuation) while a page holds only a continuation of the same verse, up to
  MAX_CONTINUATION_PAGES (8). The stop phrase, the end fallback, the scan boxes and the footnotes follow the walk.
  Footnote marks are looked up on their own page (footnotes_across_pages), because note numbers restart on each page.
  A verse that ends on P or P+1 is stored exactly as before.
- **F28:** the chunk id was generate_uuid5 of the verse label alone, so a second record with the same label replaced
  the first (ingest's 422 path calls replace()). The id is now made from label, volume, page and the record's position
  on the page (chunk_uuid_key). A replace now logs a WARNING.

## Cold review GI (findings and what was done)

- F27 blocker: a footnote mark on P+2 or later was looked up on P or P+1. Fixed by GJ (per-page lookup); GL: FIXED.
- F27 should-fix: reaching the page limit lost text with only a warning. GJ: ERROR log naming the verse and the first
  page not stored, and "truncated" in the plan. GL: PARTLY. The run still ends as a success (open, below).
- F27 should-fix: the test did not cover the wiring in process_page. GJ moved the wiring into module functions with
  tests and ast checks. GL: PARTLY. Its mutants mA, mB, mD, mE and mF (context not extended; wrong page's text;
  footnotes all looked up on page 0; plan forced short; old two-page context) stay green, because the test does not
  run process_page itself (open, below).
- F28 should-fix: the test guarded the record index by a string match only. GJ added ast checks; GL: FIXED. The other
  three parts of the key are still guarded by a string match.
- F28 should-fix: code that relies on one chunk per label. Recorded, not changed (below).

## Tests

- F27: checks 63, failures 0. The unfixed file is refused by the test's loader (exit 1), not failed check by check.
- F28: checks 16, failures 0. On the unfixed file: 14 failures, exit 1.
- GJ's mutants m1 to m5 and n1 to n3 each turn the test red.

## Does NOT solve

- Nothing is re-ingested. Live keeps what it has until Chris authorizes a re-ingest.
- F27 depends on the labels. Ingest walks on only while the next page's record carries the same verse label. In the
  prod alignment files a page with no verse head is labelled from its page metadata, which at 5 of the 12 vol.7 places
  is the NEXT verse. There the walk is expected to stop, and (without F28) the later page's piece replaces the earlier
  chunk. A run of ingest's own code on that data (helper GK, offline) measures it. Those labels are align_verses
  faults (read-through 6), not fixed here.
- F27 open from the check: a truncated walk does not fail the run; the test does not run process_page end to end.
- F28: every chunk gets a new id. A re-ingest without first clearing the old objects leaves them beside the new ones.
- F28: code that assumes one chunk per label: verse_entity_map and page_entity_cache in ingest.py (a second chunk
  shares or overwrites the first's entities), the direct limit in backend/gill_search.py (a range query can drop tail
  chunks), clear_spanning_cache.py (clears both entries; costs a re-extraction only), and pipeline/assets.py
  assert_body_untouched (any added chunk moves the pinned baseline until it is re-pinned on purpose).
- F27 with F25: both change how footnotes are found (F25: per page and number). Joining them in the rehearsal needs a
  merge by hand and every suite run again.
