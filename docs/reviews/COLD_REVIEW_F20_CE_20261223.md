# Cold review CE of the F20 register (backend/test_answer_path_faults_f20.py)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Recorded 2026-12-23 12:56 CST.
Ruling 20261222b: every piece of code gets a cold review by a fresh agent, recorded with the commit.
CE read the first, uncommitted version of the file (4 glued references through normalize_reference, 5 PREs). It was
given the code, not the author's conclusions. Its report follows as written; one line naming its scratch folder is left out.

---

# Lane CE cold review: backend/test_answer_path_faults_f20.py


## Verdict
The fault is real and the file is sound on its stated target. On today's code it exits 1 with all five PREs passing. The main weakness is that it pins the fix to normalize_reference, so a fix made elsewhere would fail it, and some partial fixes would pass it.

## Evidence summary
- Page pattern run in node (pat.js demo). "See 2Sam. xvii. 12 here." splits to one underlined part, "2Sam. xvii. 12". "1Cor. xiii. 12", "2Cor. v. 17" and "2Tim. iii. 16" do the same. A glued form is underlined.
- Hover path: VerseHover (TextWithVerses.tsx:108-114) fetches `/api/verse/${encodeURIComponent(part)}` with the part unchanged. App.tsx:808 passes the text through stripSentenceIds (visibleText.ts:14), which only removes sentence ids. get_verse_text (bible_api.py:202-210) does strip(), a direct lookup, then normalize_reference(ref). No page or server code rewrites the reference first. Base result: 404, and the page then shows "Verse text not found" (retry false, data undefined).
- Base run: rc=1. Glued keys are 2SAM 17:12, 1COR 13:12, 2COR 5:17 and 2TIM 3:16. All five PREs pass.

## Mutants (run.sh, under unshare -rn)
| Mutant | Fix shape | rc |
|---|---|---|
| mA | normalize_reference: insert a space after a leading digit (correct) | 0 |
| mB | add 4 glued keys to BOOK_MAP | 0 |
| mC | strip the leading digit (wrong: gives 1SA, 1CO, 1TI) | 1, detail names the wrong codes |
| mD | hard-code the 4 test strings | 0 |
| mE | same space-insert, but in get_verse_text only | 1 |
| mO | space-insert only when letters are followed by "." | 0 |
| mP | breaks spaced forms | 2, all PREs fail |

## Findings

1. **should-fix** (lines 77-94). False fail on a real fix elsewhere. The check calls only normalize_reference. Mutant mE fixes the visitor path: with BIBLE_MAP holding "2SA 17:12", get_verse_text("2Sam. xvii. 12") returns the text (probe2.py). The file still exits 1. A page-side fix (inserting the space in TextWithVerses) would fail it the same way. The ruling says "what a visitor would see", but the check asserts an internal function's return value. Suggestion: also or instead set `bible_api.BIBLE_MAP.update({"2SA 17:12": "x"})` and assert that get_verse_text(glued) returns that text, which works offline. Keep the normalize_reference assert only if the layer is meant to be pinned, and say so.

2. **should-fix** (lines 41-46). False pass on partial fixes. Mutant mB (four BOOK_MAP keys) and mD (hard-coded strings) exit 0 while "1Sam. i. 1", "1Kgs. i. 1", "1Pet. i. 1", "1Thess. v. 1", "1John, iii. 8" and "3John 1:2" still give 1SAM/1KGS/1PET/1THESS/1JOHN/3JOHN (probe.py on mB). Mutant mO passes, yet the real census item "2Tim, i. 19." (volume7 page99) still gives 2TIM 1:19, and mO also leaves "2Chron." broken. The four cases are the same shape ("Book. roman. n"), and none has a comma after the book, no space after the dot ("2Cor. i.21" in volume7 page779), a verse list ("2Cor. x. 3, 4." in volume1 page808), or a trailing period. Suggestion: take the cases verbatim from the census, and add one 1-prefixed book that is not in the census ("1Sam. i. 1").

3. **note** (lines 85-87). The "book code is a BOOK_MAP value" PRE is weak: it is true if the want strings are typed from the map. It does not show that "2SA 17:12" is a real key in kjv_fast_lookup.json. The builder (build_bible_index.py:81) writes `"{book_id} {ch}:{v}"`, which is consistent, but the test does not tie to it.

4. **note** (line 19). Count. OCR 5,894 reproduces exactly (volume1 2,393 plus volume7 3,501; glued 12 = 4 + 8). The vision figure of 7,067 does not reproduce. With the page pattern over `qwen*/pageN_imageN.md` (plain, not `_normalized`), I get 7,076 (volume1 2,823, volume7 4,253), a probable digit transposition. Normalized-only files give 7,161. Glued is 0 in every variant. Also unreproducible and unstated: which vision files count as "the reader's text". Ingest (pipeline/scripts/ingest.py:190-196) prefers `_normalized.md` over the plain file.
   - The count includes every underline the pattern makes, valid or not.
   - It leaves out model-written answers (no count at all), the `_normalized_N` variants and the OCR-only files.
   - The 12 glued OCR hits include 4 "2Chron." hits that the test excludes, so 8 are testable. The census forms are 2Cor 4, 2Sam 2, 1Cor 1 and 2Tim 1.

5. **should-fix** (lines 15-16). The comment overstates. It says that "in Gill's text or in an answer" the glued form is underlined. The next paragraph shows 0 of 7,076 in the vision text, from which the reader's text is cut. For these two volumes a visitor can reach the fault only through a model-written answer, and the file gives no evidence that the model ever prints it. State that the 12 hits are in the OCR files and that the answer-path reach is unmeasured.

6. **note** (line 50). The audit hook watches socket.connect, getaddrinfo, sendto and subprocess.Popen only. It misses os.system, os.exec*, socket.bind and gethostbyname, so exit 2 is not complete. The real guarantee is unshare -rn. The import is offline: kjv_fast_lookup.json is written to a temp cwd before the import, so `import requests` is never reached. If the file were unreadable, the fetch attempt would be recorded and give exit 2.

7. **note** (lines 96-106). The PRE and count gates work. Mutant mP gives exit 2 with the PRE failures printed. A raise gives exit 2. The check count (1) and PRE count (5) are hard-coded constants; adding a case without updating EXPECTED_PRES gives exit 2, which is the intended fail-loud. A pass that depends on a key missing from the empty BIBLE_MAP is not possible, since no lookup is made.

## Not run
No mutant for a fix that raises on glued input, because it is trivially exit 2.

Used the system Python: no (uv venv python and node only). Deleted anything: no. Used a heredoc: no.

---

## Dispositions (Lane A1)

| CE item | Disposition |
|---|---|
| 1 should-fix: false fail on a fix in get_verse_text | Taken. The check now goes through `get_verse_text`, the function behind the hover, with a made-up verse map. Mutant: the same space-insert in get_verse_text exits 0. A fix on the page would still leave the check red; the file now says so. |
| 2 should-fix: partial fixes pass | Taken. 14 cases: the 8 non-"2Chron." census forms word for word (comma after the book, "i.21", a verse list, trailing periods), except "2Tim, i. 19.", given as chapter ii because 2 Timothy 1 has 18 verses; and 1Sam., 1Kgs., 1John, (comma), 3John, 1Pet., 1Thess. Mutants: four glued BOOK_MAP keys, dot-only space-insert, Samuel only, digit dropped each exit 1. A fix that hard-codes all 14 strings would still pass; no example-based check can rule that out. |
| 3 note: book-code PRE is weak | Replaced. The PREs are now: the page's pattern (read from TextWithVerses.tsx) underlines every reference whole; every spaced form finds its verse through get_verse_text; an unknown reference answers 404; BOOK_MAP holds the spaced keys. The key format ("2SA 11:27") is the one bible_api's own comment names for kjv_fast_lookup.json; the real index is not read here. |
| 4 note: 7,067 does not reproduce | First taken wrongly; corrected after cold review CF (see below). 7,067 is right for the files ingest reads. |
| 5 should-fix: comment overstates | Taken. The comment now says the 12 glued hits are in the OCR markdown, the reader's text has none in volumes 1 and 7, and a visitor meets the fault only through a model-written answer, whose rate is not measured. |
| 6 note: audit hook incomplete | Taken. The hook also records socket.bind, socket.gethostbyname, os.system, os.exec, os.posix_spawn, os.spawn and os.fork, and any event now exits 2. unshare -rn stays the real guarantee. |
| 7 note: hard-coded counts | Kept on purpose. A wrong count exits 2, which is the intent: a case added without updating the counts is not judged. |

Checks on the changed file, run by Lane A1 under `unshare -rn` on scratch copies:
- Branch: exit 1, 4 PREs pass, every glued form answers 404.
- The rehearsal's bible_api and page (9c20456): exit 1, 4 PREs pass.
- 11 mutants, all as intended. Exit 0: fix in normalize_reference; fix in get_verse_text. Exit 1: base; four BOOK_MAP keys; dot-only; digit dropped; Samuel only. Exit 2: a spaced key removed; a page pattern that needs the space; the pattern renamed; an unknown reference found.

The changes made after CE were cold-reviewed jointly with the F19 changes, as cold review CF (2026-12-23).

## After cold review CF (Lane A1)

| CF Part A item | Disposition |
|---|---|
| 1 should-fix: the vision count is wrong | Taken. Recounted by Lane A1 with the page's pattern as on release-0.4.0, file names matched whole: `pageN_imageN_normalized.md` 1,704 files, 7,067 underlines; plain `pageN_imageN.md` 1,726 files, 7,076; a loose `_normalized.md` suffix 1,744 files, 7,161 (it also takes 40 re-normalized copies). Ingest reads the normalized file first (pipeline/scripts/ingest.py:186-200), so 7,067 is the reader's figure, and the first figure was right. The disposition of item 4 above called it wrong; that was a mistake. The test comment and the read-through now say 7,067 and state the rule. With the rehearsal's pattern at 9c20456 the same three rules give 7,189, 7,198 and 7,278. Glued is 0 in every count. |
| 2 note: a glued-only BOOK_MAP rekey exits 2 | Taken: the PRE "BOOK_MAP holds the spaced keys" is dropped (EXPECTED_PRES 4 to 3). The PRE that every spaced form finds its verse through get_verse_text already proves what it stood for. A correct fix that re-keys the table is now judged. |
| 3 note: "2Tim, i. 19." still 404s after a fix | Stated in the test comment and the read-through: the census form names a verse that does not exist. |
| 4 note: a page-side fix exits 1 | Already declared; unchanged. |

Code change after CF: one PRE removed and the PRE count lowered. It goes to the next cold review.

Checks after CF, run by Lane A1 under `unshare -rn` on scratch copies: branch exit 1, 3 PREs pass; the rehearsal's bible_api and page (9c20456) exit 1, 3 PREs pass; 12 mutants, all as intended. Exit 0: fix in normalize_reference; fix in get_verse_text; BOOK_MAP re-keyed to glued keys only with the lookup joined without spaces (CF's mY, which exited 2 before). Exit 1: base; four BOOK_MAP keys; dot-only; digit dropped; Samuel only. Exit 2: a spaced key removed (now caught by the spaced-form control); a page pattern that needs the space; the pattern renamed; an unknown reference found.
