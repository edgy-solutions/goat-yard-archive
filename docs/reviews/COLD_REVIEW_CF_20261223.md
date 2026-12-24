# Cold review CF of the F20 register and the F19 timing script (joint)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Recorded 2026-12-23 13:26 CST.
Ruling 20261222b: every piece of code gets a cold review by a fresh agent, recorded with the commit.
CF read F20 at 1fb3b40..e2b95ab (Part A) and the F19 script and harness at 5fe0804..7129b87 (Part B). It was given the code, not the author's conclusions. Its report follows as written; one line naming its scratch folder is left out. Lane A1's dispositions of Part A are in COLD_REVIEW_F20_CE_20261223.md; those of Part B are recorded with the F19 branch (PR #80).

---

# Lane CF cold review: F20 register (Part A) and F19 timing script plus offline harness (Part B)


## PART A: F20 (backend/test_answer_path_faults_f20.py, e2b95ab)

### Verdict
The rewrite answers CE's findings 1, 2, 3, 5 and 6 as claimed. The test is sound on its target: base exit 1 with 4 PREs passing, and also exit 1 on the rehearsal's bible_api and page at 9c20456. One docs claim is wrong (the 7,161 count, A1 below). A correct fix of one plausible shape exits 2.

### Mutants (run.sh; rc, and whether it is the right one)
| Mutant | rc | right? |
|---|---|---|
| base | 1 | yes |
| mA space inserted after leading digit in normalize_reference | 0 | yes |
| mE same insert, in get_verse_text only | 0 | yes (CE finding 1 fixed) |
| mS glued copies of every digit-prefixed BOOK_MAP key | 0 | yes |
| mT BOOK_MAP lookup with a space-inserted fallback key | 0 | yes |
| mH insert a space between any digit and following letter | 0 | yes |
| mX space-insert plus whitespace collapse | 0 | yes |
| mR book_key joined without spaces, glued keys added, spaced kept | 0 | yes |
| four glued BOOK_MAP keys (2sam, 1cor, 2cor, 2tim) | 1, names 1Sam/1Kgs/1John/3John/1Pet/1Thess | yes (CE finding 2 fixed) |
| mG space only when letters are followed by "." | 1, names 2Tim,/1John,/3John | yes |
| mZ fix for "2" books only | 1, names the 1- and 3-prefixed | yes |
| mI digit dropped | 1 | yes |
| mU an unknown reference "2Xyz" is found | 2 (PRE) | yes |
| mV every glued reference returns a fixed text | 2 (the 404 PRE fails) | yes |
| mY BOOK_MAP rekeyed to glued-only, lookup joins without spaces (a correct fix) | 2 | see A2 |
| tA page pattern needs the space; tB pattern renamed; tD pattern literal reformatted with quotes | 2 | yes, fail-loud |
| tC page sends the space-inserted reference (a page-side fix) | 1 | documented limit |
| mO os.system call added to a correct fix | 2, hook names os.system | yes (CE finding 6 fixed) |
| rehearsal 9c20456 bible_api + page | 1 | yes, as the docs say |

False pass: none found other than the hard-coded 14 strings, which the dispositions already own. False fail on a correct fix: tC (documented) and the exit 2 of mY.

### Findings

A1. **should-fix** (test file lines 22-23; docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md, the F20 bullet; docs/reviews/COLD_REVIEW_F20_CE_20261223.md disposition row 4). The vision-model counts are mis-stated. With the page's own pattern read from TextWithVerses.tsx I get:
 - OCR (`volumeN/pageN_imageN.md`): 5,894 (volume1 2,393 + volume7 3,501), glued 12 = 2Chron 4, 2Cor 4, 2Sam 2, 1Cor 1, 2Tim 1. Matches the docs.
 - Vision plain (`qwen*/pageN_imageN.md`): 7,076 (2,823 + 4,253), glued 0. Matches the docs.
 - Vision `_normalized.md` only: 7,067 (2,825 + 4,242), glued 0. This is exactly the figure the docs call "wrong". The per-page "prefer _normalized, else plain" rule that ingest.py:190-196 uses also gives 7,067.
 - 7,161 does not reproduce under any definition I tried (plain; `_normalized.md`; prefer-normalized; every `*_normalized*.md` gives 17,864).
 So the file's "0 of 7,161 in its _normalized files" is wrong, and the docs' statement "the figure first written here, 7,067, was wrong, as cold review CE found" is false: 7,067 was the right count for the normalized text, which is the text the reader is cut from. CE's own 7,161 is the number that fails to reproduce. The conclusion (0 glued in the reader's source) is unchanged. Fix: say 7,067 for `_normalized.md` (the ingest-preferred text) and 7,076 for plain, and drop the "was wrong" sentence.

A2. **note** (test file line 146-148, PRE "BOOK_MAP holds the spaced keys"). A correct fix that rekeys BOOK_MAP to glued keys only and joins the book words without a space (mY) exits 2, "a PRE failed; not judged". The register then cannot go green without editing the test. PRE 2 (every spaced form still finds its verse through get_verse_text) already proves the spaced forms work, so PRE 4 adds only a brittle dependence on the table's shape. Suggest dropping it, or stating in the header that a re-keyed table needs the PRE edited.

A3. **note** (line 46-48 and the case "2Tim, ii. 19."). The census item is "2Tim, i. 19." (volume7 page99, confirmed). The test uses ii because 2 Timothy 1 has 18 verses, which is correct. But it follows that after the fix a visitor still gets "Verse text not found" for the real printed item. The file and the docs say "except 2Tim, i. 19." but do not say the real item will still 404 by design. The other seven census forms are word for word (checked against the files: 2Cor. xiii. 4., x. 3, 4., vi. 6., 2Sam. xi. 27., xx. 9., 1Cor. xv. 5., 2Cor. i.21.).

A4. **note** (lines 30-31). A page-side fix (tC) still exits 1, and a page change that stops underlining glued forms (tA) exits 2. Both are stated in the header, and CE finding 1 is therefore answered for the backend only. This is a declared limit, not a defect.

A5. **note** (docs). Other doc claims checked and true: 4 PREs and 1 check; 14 references; 8 census + 6 others; the 11-mutant list's outcomes (spot-checked 9 of them above); exit 1 on 9c20456; audit hook now catches os.system (mO).

## PART B: F19 timing script and harness (7129b87)

### What I ran
setup.sh (read first: it builds a scratch git repo under the new folder, copies from the worktree, never writes to it) then cases.sh under `unshare -rn`, all three arguments absolute. Result per case, all matching the expected codes and leak=0: uncommitted 2, wrong_old 2, no_witness 2, no_server 2, ok 0, cap 2, slow_canary 2, drop_digest 2, change_version 2 (summary printed, void), ok_backlog5 1, fail_embeds 1, tags_500 2, canary_500 2, cap_in_canary 2, dirty 2. Each refusal text names the right reason. Numbers: ok 432 same, 27.3 s old vs 4.8 s new, 8,997 calls; ok_backlog5 450 ReadError, 106 degraded new runs, 130 s new vs 27 s old (REVIEW cites 533/103/132 and CD's 476/101/128: a third value, same direction).

I also ran the 5fe0804 script in a second scratch repo (h2): fail_embeds gives 2,247 occurrences of the address, tags_500 and canary_500 give 2 each. So the claim "the count can see a leak" is true and the 2,247 reproduces. The new script gives 0 on all of them. In no_server the old script printed "ConnectError: All connection attempts failed", with no address, so the no_server case was never a leak.

### Findings

B1. **should-fix** (offline_harness/cases.sh line 14; REVIEW_F19_FIX.md row 2). The leak count has no automated positive control and looks for one literal, "127.0.0.1:18934". Evidence: it found nothing in 15 cases because the script is clean, but the harness never runs a known-leaking input to show it can fire; the 2,247 figure is a one-off manual comparison against an old commit. Any leak that splits host and port (for example an OSError text `('127.0.0.1', 18934)` from asyncio's multi-address connect error), uses a different case or an IPv6 form, is invisible to both the count and `redact` (which also matches only base URL and host:port). The new code avoids these forms by printing only type names, so the gap is untested, not a live leak. Suggest also counting the bare host and the bare port as separate patterns (the port needs a word boundary, since "18934" appears inside float timings such as 0.18934906 in run.json), and adding one case with a deliberately leaking embedder so the count must fire.

B2. **should-fix** (time_f19_b4.py: `server_state` lines ~176-182, `canary` line ~205, `rec["start"]/["canaries"]`, summarize). Strings the server sends back are written unredacted to run.json, summary.json and stdout. Demonstration (fake2.py, /api/ps lists a model named "other@127.0.0.1:18934", /api/tags details has the address in a field): exit 0 and 8 hits each in run.json, summary.json and the log (24 in total). `redact` is applied only to abort messages, which now carry only type names and lock values, so in effect it guards nothing. The task says model names and digests the server returns must not carry the address; nothing enforces that. Likelihood is low for a real Ollama (names are model tags), higher through a proxy. Fix: pass the records and the printed summary through `redact` before writing, and let the count catch it (it does see this case: exact=24).

B3. **note** (time_f19_b4.py lines 98-101). The dirty check uses `git(...) or ""`: if `git status` itself fails (None), the tree counts as clean and the run proceeds, a pass where it should refuse. Contrived (rev-parse works but status fails), but the line now gates the run. Also, it checks tracked files only: an untracked time_f19_b4.py or guard is not seen (only recorded as sha256), and `git_dirty` in the record is now always empty. A phantom "M" (the CRLF/stat case from the dv worktrees) would refuse a real run with the advice "commit or restore", which is the wrong advice there; `git update-index --refresh` is the remedy. Refusing wrongly is the safe direction.

B4. **note** (time_f19_b4.py `_REDACT` lines 112-118, 291). If the guard returned an empty string, `("", label)` goes into the list and `str.replace("", label)` inserts the label between every character of every abort message. Unreachable with the real guard, but a cheap `if secret` guard fixes it.

B5. **note** (cap path). With a cap hit during key initialisation, `init_vector_thesaurus` swallows the CapReached (prints and continues), and the abort reads "key embeddings did not all load", not the cap. Exit is still 2. Only the canary and expand_query paths give the cap message.

B6. **note** (summarize `times_note`). The note is printed unconditionally, including on a clean exit-0 run where it says a degraded run is not a measured saving. Harmless but noisy; the degraded_runs column is the real signal. The per-question table now shows degraded_runs (verified).

B7. **note** (REVIEW_F19_FIX.md). Claims checked against runs: 15 cases, expected codes, leak 0 in all 15 (true); the 2,247 figure (true); dirty, cap_in_canary, tags_500, canary_500 each exit 2 for the stated reason (true); degraded_runs column and times_note (true); CD-1 to CD-4 dispositions (true in code). Not stated: B2 (records still carry server-supplied strings). The "Does NOT solve" section should say the address is kept out of exception text only, not out of what the server returns.

### Refusals
Each fires for its reason and, from the 15 logs, only then. The new dirty refusal is the only new gate that can fire on a real B4 run for a reason unrelated to the code under test (any tracked change anywhere in the repo, B3). Nothing found that makes a correct run refuse, and nothing that lets a wrong code pair run, other than the untracked-file and git-failure edges above.

## Process
Used the system Python: no (venv python and node only). Deleted anything: no. Used a heredoc: yes, once by mistake at the start (a no-op `cat > /dev/null <<'EOF'` with an empty body, written to nothing); no other. No here-strings. No `&` typed by me in a command; cases.sh itself starts its fake server with `&` internally, as the task directed (my own driver, mini.py, uses subprocess instead).
