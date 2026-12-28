# Release 0.4.0 rehearsal: every draft merged together (Lane A1, 2026-12-22)

Ruling 2026-12-22b asks for all of release 0.4.0 as draft PRs, rehearsed
together by helm template. This branch is that rehearsal. **It is not for
merging.** It shows what the drafts make together, where they conflict, and
what each one needs so that any merge order ends green.

## What was merged

Base: `origin/release-0.4.0` at a617c64. Merged in this order, with merge
commits and no rebase:

| PR | branch head | result |
|---|---|---|
| #28 release-0.4.0 takes release-0.3.5 | a852944 | clean |
| #7 credentials only from stored Secrets | 2ca2117 | clean |
| #9 ADR 0016 Weaviate two copies (doc) | 4bdb46f | clean |
| #10 drop transformers-inference | 32f1987 | clean |
| #15 API, pages, tunnel two copies | 052f85c | **conflict**, resolved here |
| #4 LiteLLM two copies, pin health | 6cf411d | **conflict**, resolved here |
| #20 anon key for structured answers | 420f120 | clean |
| #29 keyed Langfuse user id | 9cc9db2 | clean |
| #30 prod-report items | 3ea9192 | clean |
| #31 tunnel token from a stored Secret | 372e871 | clean |
| #32 Weaviate option 1 | 4aa0eb9 | clean |
| #33 KJV Scripture marks | a450916 | clean |
| #37 chart version 0.4.0 (carries #35, #36) | f267bde | clean |
| #40 answer-path fault register | e02606b, then 7a28918, d587196, a2ff9a1, 7a671bf, a81dc2e, 3803d8e, d27c29c, 94a4783, e83469d, a9b43cd, 62e2509, 5aa4b1d, f3b809c, b530b70, cab760f, 5e69003, f482ea4, 50192c6, 68b7b21 (docs), then c237f5e (F8 runs the handler, ruling 20261222e, with cold review BA), then d8195d9 (F9 to F15, the second read-through, with cold review BF), then dd5e0ec (F16 and F17, with cold review BI; merge 94d10fa), then 28e513b (F18, with cold review BK; merge f496b19), then 13379ca (read-through: the glued-number reference fault, docs only; merge de9f998) | clean |
| #41 P0-4 read-only parity check against live | 077869c, then 6ebfe84, 0e77ac3, 6e1fac5, e33a362, d7c7dfd, c99ca99, f473f13, b3feaef (docs), then e76ce45 (fixed field list, ruling 20261222e), then cfa0c24 (cold review BB disposition) | clean |
| #51 fix F18: a failed page scan no longer stops the scroll | 8348093 | clean (merge 1a28f71) |
| #52 fix F17: boxes scaled by the scan's own size | 71acd3c | clean (merge 8b24650) |
| #53 fix F13: the verse lookup knows Gill's book spellings | 755f575 | clean (merge fff9140) |
| #54 fix F14: underline 1 and 2 Kings | fd27811 | clean (merge 1bb3b9f) |
| #55 fix F15: book names match exactly | 75def0b | **conflict** with #54, resolved here (merge bef8d62) |
| #56 fix F12: a verse list stops before the next reference | 63ea7ae | **conflict** with #55, resolved here (merge 4c1d366) |
| #59 fix F16: italics around a reference keep their pair | 7a40932 | clean; #40's F16 test copy updated in the merge (2fc91b6) |
| #28 R13: the gallery check looks for a read of the scan field | 7af48d8, then 6cf4f87 (carries 4567da8) | clean (merges 2f046ad, 4287d3b) |
| #51, #55, #56, #59: joint cold review BV recorded (docs) | b7e2907, 6679b9e, 151a0a1, df26c79 | clean (merges 4df6934, b72502c, dc73096, d163ecc) |
| #40 F19, third read-through | 278ef1c | clean (merge 4a149ff) |
| #40 F19-b checks its scenario held (cold review CB) | 1fb3b40 | clean (merge 39a2b8f) |

**#51 and #59 were closed on 2026-12-23** under ruling 20261223a: page fixes reach visitors from main, so Lane
B's #57 and #49 are the base. Their merges are still in this tree. When Lane B's batch PR from main lands, the
rehearsal takes it in their place, and every suite is run again.

#15 and #4 were merged after the others, so their conflicts are resolved
against the whole stack.

## Conflicts and how they were resolved

- **#15 × #7 and #31, values-frontend.yaml.** #15 removes the chart-wide
  `&dmzNode` / `&dmzTol` anchors (ruling 20261220k), while #7's MinIO block and
  #31's tunnel block still refer to them. Resolution: keep #7's
  `minio.existingSecret` and #31's `cloudflared.tunnelToken`, and take #15's
  explicit MinIO placement lines and its tunnel comment. No `*dmz` alias is
  left.
- **#15 × #29, values.yaml.** The two add neighbouring blocks under `api:`.
  Both are kept: #29's `langfuseUserIdKey` and #15's `dailyLimits`.
- **#15 × #7, then #4, test_image_helper.py.** The expected-object list keeps
  #7's note that there is no `Secret/gya-frontend-minio`, #15's three PDBs and
  #4's litellm PDB.
- **#55 × #54, the BOOKS list in TextWithVerses.tsx.** Both edit the same
  line. Resolution: the union. #55's exact list, with #54's "Kings" after
  "Kgs"; #54's comment kept.
- **#56 × #55, GILL_REF_REGEX.** Both edit the pattern. Resolution: the
  union. #56's verse-list rule, with #55's `(?![a-z])` in place of `[a-z]*`
  after the book name, both in the main pattern and inside #56's lookahead.

## Integration findings (each one breaks only when two drafts meet)

| id | drafts | what breaks | fix | where the fix belongs |
|---|---|---|---|---|
| R1 | #7 + #35 | #7 refuses to render without the stored-Secret names, so every parity render fails | the parity renders pass stand-in names, the same on both sites | #35 (done, d5148af) |
| R2 | #7 + #35 | DATABASE_URL leaves the Secret and becomes an api env value whose password part is a `$(VAR)` reference; the declared entry goes STALE and the new path is UNDECLARED | move the `address` entry to the env path | list edit, applied by whichever of #7/#35 merges second |
| R3 | #15 + #35 | test's anonymous daily limit now renders (RATE_LIMIT per copy: 10/day on test, 5/day on live; with two copies each, 20/day and 10/day in all) | declare it as kind `limit` (decision 3) and drop the `cluster` placeholder that said it would move | list edit, applied by whichever of #15/#35 merges second |
| R4 | #15 + #35 | #15's cloudflared PDB renders on live only | declare it `only_in: live`, kind `ingress` (decision 1) | as R3 |
| R5 | #7 + #15, #29, #31, #32 | five chart tests render with no stored-Secret names and are refused | each test passes the stand-in names; before #7 they are unread | each test's own PR |
| R6 | #7 + #29, #31 | #7's literal-credential scanner flags `secretKey: TUNNEL_TOKEN` and `secretKey: LANGFUSE_USER_ID_KEY`, which name a key inside a Secret | the scanner passes a `secretKey` that sits beside `existingSecret` and holds an env-style key name; langfuse.secretKey stays a credential slot; the planted fixture shows both directions | #7 |
| R7 | #15 + #31 | #15's placement test turns the tunnel on from values.yaml, and #31 refuses it without the token Secret name | that one render passes the name | #15 |
| R8 | #30 + #40 | #30 already fixes F2 (62a0b5e) and the F3 badge (d8605be). #40's preconditions looked for the pre-#30 code, so the register refused (exit 2). | the register reads either shape of code (exactly one must be found) and names the #30 commit; F2 and the F3 badge pass on the stack | #40 (done, 1a921d4 and 7a28918) |
| R9 | #41 + #7, #31 | detector A takes a Secret reference (the existingSecret name, the secretKey) for a credential, so on the stack the api, minio and postgres Deployments go unread; the tunnel probe expects a --token the stack no longer renders. 10/20 tests pass. The plan also comes from this commit's render, while live still runs the pre-#7 chart. | A ignores Secret reference fields; the tunnel is never read, by name; the script reads only names in both the plan and the role, and the role stays the list that is safe on both shapes | #41 (done, 6ebfe84: tools/test_parity_test_live.py 31/31 on this tree at 704acac) |
| R10 | #41 + #7 | #41's round 7 (6e1fac5, a cold-review fix) makes detector A count every leaf under a map whose name says auth. #7 builds the api's DATABASE_URL in plain view from postgres.auth.user and postgres.auth.database, with the password as a `$(VAR)` reference. So detector A marks the api Deployment, and the script never reads it. This fails closed: nothing is exposed, but parity cannot check the api. tools/test_parity_test_live.py: 41/52 at ecbfd77; the 11 failures are tests that expect to read the api. | **resolved** by Chris's ruling of 22 December (c): exempt exactly those two value paths, not by key name. #41 round 8 (e33a362) does so: postgres.auth.user and postgres.auth.database, by full path; a near name (postgres.auth.username, other.postgres.auth.user) is still marked, as tools/test_parity_test_live.py checks. | #41 (done, e33a362) |
| R11 | #41 + #7, #15 | three tool tests failed on the stack only, each assuming #41's own chart: test_o did not expect the cloudflared PodDisruptionBudget #15 renders; test_zy took a Secret entry from the committed differences list, which has none on the stack (R2); test_zzg set postgres.auth.password, which #7's chart refuses to render. | test_o expects one not-compared-kind row for the PDB, with no field printed; test_zy adds one Secret entry to a scratch copy of the list; on #7's chart test_zzg's third part checks the refusal. The tool is unchanged. | #41 (done, c99ca99) |
| R12 | #41 + #15, #4 | the rewritten #41 (e76ce45) pins its own chart's gap counts in test_x ("3 uncheckable, 8 objects of kinds not compared"). The stack renders more objects of kinds not compared (PodDisruptionBudgets) and one entry fewer is uncheckable, so the run prints "1 unread, 2 uncheckable, 15 objects of kinds not compared, 0 values or names withheld" and exits 3 as it should, but the test expects the branch's numbers. tools/test_parity_test_live.py: 32/33 at 1f28e77. This is the R11 kind again: a test assumes #41's own chart. The tool is right. | test_x derives the expected counts from the plan and the spec instead of pinning them | #41 (done, cfa0c24: tools/test_parity_test_live.py 38/38 on this tree at 6cd4d2d) |
| R13 | #51 + #28 | #28 brings 0.3.5's frontend/tests/test_highlightBoxes.ts. Its test_the_gallery_draws_and_scrolls_from_page_boxes_only asserts that ScanGallery.tsx, with comments removed, has no word `scan`, as a stand-in for "the gallery does not read the raw scan field". #51 adds the note a visitor sees, "This page scan could not be loaded.", which is page text, not a field read. The suite is 9/10 from 1a28f71 on (checked at de9f998); release-0.4.0 has no such test, so #51 alone passes. Found late: the green suites were not rerun after the fix merges until de9f998. | the check looks for a read of the field (such as `.scan` or a `scan` key), not the word. The note's wording is not changed to suit the test. | done in #28 (ruling 20261222h): 7af48d8, 4567da8, 6cf4f87, with cold reviews BV (part E) and BW; merged here at 2f046ad and 4287d3b; highlightBoxes 10/10 |

Also found during the rehearsal, in #35 alone: the half-promoted arm removed
every entry on the api Deployment, so once R2 moves DATABASE_URL there, the arm
fails for the wrong reason. It now removes only the api image entry (fixed in
#35, d5148af, together with its cold review).

## Results on the rehearsal tree (offline, network namespace with no route)

- helm v3.22.2 lint: values-frontend, values-frontend + values-test, and
  values-backend each give 0 failed.
- helm template of the four releases as deployed, with stand-in Secret names:
  all render. Without the names all four are refused by #7, as designed.
- charts/: test_chart_credentials 17/17, test_daily_limits 7/7,
  test_gyatest_parity 18/18, test_image_helper 36/36,
  test_langfuse_user_id_key 9/9, test_public_placement 9/9,
  test_tunnel_token_secret 14/14, test_weaviate_copies_chart 6/6,
  test_weaviate_modules 8/8. mutate_d007_born_test: green 36/36, and all
  10 mutations behaved as declared, with files restored.
- backend/: all 22 test files pass. evals/test_accept_0_3_3.py: 66/66.
- frontend/: searchRequest 9/9, visibleText 7/7, answerFootnotes 8/8,
  highlightBoxes 10/10, viewerFocus 28/28.

## After the cold review

docs/reviews/COLD_REVIEW_REHEARSAL_AND_PORTS_20261222.md records the review and what was done.
- #35 at 018291e is merged here: a stand-in Secret name only where no values file names one, plus two new tests.
  Parity is now 20/20, and the chart reads both stored-Secret keys.
- #7 at a037ba4 is merged here: the secretKey exemption is an allow-list. Credentials 17/17.
- The merge order is unverified beyond this one stack (the reviewer did not check it).

## The fault register (#40), listed apart from the green suites

Each check asserts the correct behaviour, so it fails while its fault is present. On this tree, at 6182b10 (#40 at 50192c6, #41 at f473f13), the same as at 8cb9905, ecbfd77 and 0ed80df:
- `backend/test_answer_path_faults.py`: rc 1, 12 preconditions pass, 12 checks. F2 ×2 pass (fixed by #30), and 10 fail: F4 ×4, F5 ×2, F6 ×2, F7 and F8.
- `frontend/test/answerPathFaults.test.mjs`: 5 pass (3 preconditions, F2, the F3 badge) and 5 fail (F1, F5 on the page, and the three F3 field reads). Page F5 is new in a2ff9a1.
- The a2ff9a1, 7a671bf, a81dc2e, 3803d8e, d27c29c, 94a4783 and e83469d merges change only #40's two test files and its review documents. The 6ebfe84, 0e77ac3 and 6e1fac5 merges change only tools/ (the tool, its test, and the parity role) and review documents. The green suites and the helm render are not rerun for these merges. For them, charts/test_gyatest_parity is 20/20 and tools/test_parity_test_live 44/44, both offline at 0ed80df. At ecbfd77, charts/test_gyatest_parity is 20/20 and tools/test_parity_test_live is 41/52 (R10). The later merges (#40 a9b43cd to 5e69003, #41 e33a362 to c99ca99) change only #40's test file, its read-through and its review documents, and #41's tools/ files and its review documents. At 8cb9905, tools/test_parity_test_live is 75/75 (R10 and R11 resolved), and the fault register and page are as above.

- At 6182b10: tools/test_parity_test_live 75/75 and charts/test_gyatest_parity 20/20, offline. The merges after it (68b7b21, b3feaef) add review documents only and are not rerun.
- Ruling 20261222d stopped the patching of #40's F8 and #41's detectors. The cold review of 50192c6 found four false passes in F8's source reader that stay open, so a PASS of F8 on a later tree is not evidence that the 429 text is fixed until F8 is redesigned. F8 fails here, which is the expected state.

- **After ruling 20261222e (merges 7ad4a0c and 1f28e77, tree 1f28e77).** #40's F8 no longer reads source: it imports main.py offline and runs the registered 429 handler on a fake signed-in request. #41 reads only its fixed field list. The two merges change only #40's register, its read-through and review documents, and #41's tools/ files; the green suites and the helm render are not rerun for them. The register uses the #40 worktree's environment, built with `uv sync --frozen --python 3.11.1 --extra pipeline --extra backend`; uv.lock and pyproject.toml are identical on this tree and on #40.
  - `backend/test_answer_path_faults.py`: rc 1, 17 preconditions pass, 12 checks. F2 ×2 pass (#30), and 10 fail: F4 ×4, F5 ×2, F6 ×2, F7 and F8. F8 is a judged fault on the stack's main.py ("status 429; phrases found: ten inquiries, sign-in"), so the stack's handler still sends the old text.
  - `frontend/test/answerPathFaults.test.mjs`: 5 pass and 5 fail, as before.
  - `charts/test_gyatest_parity.py`: 20/20. `tools/test_parity_test_live.py`: 32/33; the one failure is R12.

- **After the second read-through and the two cold-review dispositions (merges 028ece6 and 6cd4d2d, tree 6cd4d2d).** #40 adds a second pair of fault files, F9 to F15, kept apart from the first register. #41 takes the disposition of cold review BB. The two merges change only those test files, #41's tools/ files and review documents; no chart, backend or frontend source file. The green suites and the helm render are not rerun for them. Same environments as above; uv.lock and pyproject.toml are still identical on this tree and on #40.
  - `backend/test_answer_path_faults.py`: unchanged result. rc 1, 17 preconditions pass, 10 of 12 checks fail as listed above, F8 included.
  - `frontend/test/answerPathFaults.test.mjs`: 5 pass and 5 fail, as before.
  - `backend/test_answer_path_faults_bc.py`: rc 1, 7 preconditions pass, 4 checks, all fail: F9 (an expired or wrongly signed token is served as anonymous, not refused), F10 (the key set is fetched again on each request), F11 (a one-point Hebrew variant is neither repaired nor reported), F13 (eight underlined book spellings map to no reference).
  - `frontend/test/answerPathFaultsBC.test.mjs`: 2 preconditions and F13-page pass; F12, F14 and F15 fail.
  - `charts/test_gyatest_parity.py`: 20/20. `tools/test_parity_test_live.py`: 38/38. R12 is resolved.
- **After F16 and F17 (merge 94d10fa).** #40 adds two page checks to `frontend/test/answerPathFaultsBC.test.mjs`, with the disposition of cold review BI. The merge changes only that test file and two review documents. On this tree the page file gives rc 1: 7 preconditions and F13-page pass; F12, F14, F15, F16 (an italic run cut at a reference) and F17 (highlight boxes scaled by a fixed page size that most volumes do not have) fail. The F16 render-region digest and the F17 rebuild of `getOriginalDims` both hold on the stack's frontend source. Nothing else was rerun for this merge.
- **After F18 (merge f496b19).** #40 adds one page check and two preconditions to `frontend/test/answerPathFaultsBC.test.mjs`, with the disposition of cold review BK. The merge changes only that test file and two review documents. On this tree the page file gives rc 1: 9 preconditions and F13-page pass; F12, F14, F15, F16, F17 and F18 (a page scan that fails to load stops the scroll to the citation) fail. The F18 preconditions hold on the stack's frontend source: the real `pagesBlockingScroll` is imported and its two controls pass, and the page component has one `<img>` with `onLoad={handleLoad}`. Nothing else was rerun for this merge.
- **After the fix PRs (merges 1a28f71 to 2fc91b6).** #51 to #56 and #59 each fix one of F12 to F18, each with a cold review by a fresh agent (F18 BN, F17 BO, F12 BP, F13 BQ, F14 BR, F15 BS, F16 BT and BU); the F16 merge also updates #40's pinned copy of the render region (sha256 565f10ab..., lines 144-293). On this tree at 2fc91b6 the page file gives rc 0: all 16 tests pass. The backend file gives rc 1: F13 passes, and F9, F10 and F11 fail, as they should (not in the F12 to F18 list). The reference pattern underlines 5894 → 5998 matches over the 1841 Tesseract pages and 7067 → 7189 over the 1704 vision pages (39 and 40 lost, 143 and 162 gained). de9f998 adds one document only.

Still open on the stack: F1, F4, F5, F6, F7, F8, the three F3 reads, and F9 to F11.

## Rerun after the fix PRs (de9f998, offline)

The fix merges change frontend/src (App.tsx, ScanGallery.tsx, TextWithVerses.tsx) and backend/bible_api.py, so these were rerun:
- backend/: all 22 test files pass. evals/test_accept_0_3_3.py: 66/66.
- frontend/: viewerFocus 28/28, answerFootnotes 8/8, searchRequest and visibleText 16/16, **highlightBoxes 9/10 (R13)**.
- tsc: 0 errors.
- Not rerun: charts/, tools/ and the helm render. No fix merge touches them.

## Every suite after each merge (ruling 20261222h, offline)

Since ruling 20261222h, every suite is rerun after every merge, passing ones included: the helm lint and render, charts/, tools/, backend/, evals/, frontend/ with tsc, and the fault files. The runs are at 2f046ad, 4287d3b, 4df6934, b72502c, dc73096, d163ecc, 4a149ff and 39a2b8f.
- **Green suites, the same on all eight trees.**
  - helm lint: 0 failed, three times.
  - helm template: 1238, 168, 1160 and 168 lines. All four are refused without the Secret names.
  - charts/: all nine tests pass, and mutate_d007 behaves as declared, 10 of 10.
  - tools/test_parity_test_live: 38/38.
  - backend/: 22 of 22 files pass.
  - evals: 66/66, 35/35 and 10/10.
  - frontend: answerFootnotes 8/8, highlightBoxes 10/10 (R13 resolved), viewerFocus 28/28, `node --test` 44 pass, tsc 0 errors.
- **Fault files.**
  - The backend register gives rc 1, with F2 ×2 passing and 10 failing.
  - `_bc` gives rc 1, with F13 passing (#53) and F9, F10 and F11 failing.
  - The page register fails 5 tests: F1, page F5 and the three F3 reads.
  - The BC page file passes 16 of 16.
  - From 4a149ff, `_bx` gives rc 1, with 6 preconditions passing and F19-a and F19-b failing. The run script counts 0 pass-lines for it, because its preconditions print `PRE-PASS`; the log shows all six. From 39a2b8f it has 7 preconditions (PRE-6 from cold review CB), all passing, and F19-a and F19-b still fail.
- **A fault in my run script, found at 2f046ad and fixed there.** The script ran backend/test_answer_path_faults.py without `env -i`. The file's environment allow-list refused (rc 2, no result), as designed. Every run since uses `env -i`.
- **Lane B's browser check of the seven fix PRs**, at 1440x900 and at 390x844 with touch, offline, with the answer text and verse text mocked (Lane B, 2026-12-22 23:13). Six look as described at both widths. #53 is right offline only. Lane B saw nothing worse than the base, and no interaction between the fixes. The base faults Lane B saw are in release-0.4.0 too: on a phone the gallery does not scroll to the cited page (Lane B's #58 on main), and Sign In is clipped at 390 px (#48). Lane B's third base fault, a search that never sends when the sign-in script cannot load, is fixed on this stack by #28 (26e4d53, the four-second wait). Bare release-0.4.0 lacks that fix.

## One branch with every 0.4.0 draft (ruling 20261224b item 3, offline)

On 2026-12-24 the eight 0.4.0 draft heads the stack did not yet hold were merged, with merge commits:

| PR | head | merge | result |
|---|---|---|---|
| #15 api pages two copies | ccb2871 | edfa5e5 | clean |
| #28 release-0.4.0 takes release-0.3.5 (B4-first setting test) | 61ca47a | 9e0640b | conflict, R14 |
| #29 Langfuse keyed hash | 3fcb443 | 278981d | clean |
| #31 tunnel token Secret | 653d0c4 | d959914 | clean |
| #32 Weaviate two namespaces | 52b6430 | d68c420 | clean |
| #40 answer-path fault register (F20) | d55816c | 22ea55d | clean |
| #80 F19 span gather | 753dc32 | 30f098a | clean |
| #85 punkt_tab | d069a30 | ecc3e65 | clean |

Every open draft whose base is release-0.4.0, or a branch stacked on it, is now in this tree: #4, #7, #9,
#10, #15, #20, #28–#33, #35–#37, #40, #41, #52–#56, #80 and #85. #23 (rc2) is the 0.3.5 release and
comes in through #28.

**R14 (#28 + the stack), resolved here as the union.** charts/test_image_helper.py: the stack's `_render`
passes the stored-Secret names, and #28's adds `extra_values` and `show_only`; the merge keeps both. Each
side added 3 tests to a base of 33, so the file's count is 39. It is 39/39 on this tree. The fix belongs to
whichever of #28 and the PR carrying the stored-Secret names merges second.

**Every suite on ecc3e65** (run_all_040_r2.sh, which adds F20 and pipeline/scripts/test_sentence_splitter.py
to the earlier run script):
- helm lint ×3, 0 failed; the four renders (1238/168/1160/168 lines), each refused without the Secret names;
- charts: 9 suites green (test_image_helper 39/39) and mutate_d007 10/10;
- tools parity 38/38;
- backend 22/22; evals 66/66, 35/35 and 10/10;
- frontend answerFootnotes 8/8, highlightBoxes 10/10, viewerFocus 28/28, node --test 44 pass, tsc 0;
- pipeline sentence splitter 15/15, 1 skipped (the real-data test needs a local punkt_tab.zip).

**Fault files on ecc3e65:**
- the register: rc 1, 10 of 12 fail, as before;
- `_bc`: F9, F10 and F11 fail, as before (they have no fix PR);
- the page file: F1, F3 ×3 and F5 fail, as before; BC page 16/16;
- `_bx`: **F19-a and F19-b now pass**, with all 7 preconditions passing. That is #80's fix;
- `_f20`: rc 1. Its 3 preconditions pass and F20 fails: a reference with its number glued to the book
  ("2Cor.") finds no verse. F20 has no fix PR yet.

**What still clashes:** nothing in the merge. R14 is resolved here and must be carried by whichever PR
merges second; R2–R7 stand as recorded above. The open faults are F9, F10, F11, F20 and the page file's
F1, F3 and F5. Each is a fault with no fix in any draft, not a clash between drafts.

## Later merges on 2026-12-24 (ruling 20261222h: every suite after each merge)

| PR | head | merge | result |
|---|---|---|---|
| #87 collection setting | 2caeed9 | 819b738 | conflict with #9, R15 |
| #88 F20 glued book number | 27cc38c | 487afdc | clean |
| #87 again, after the R16 fix | 8d212ab | 7e42c9d | clean |
| #90 F10 one sign-in key client per issuer | 7f16e92 | 308d69f | clean |
| #40 the register, after the R17 fix | 8e609f2 | d05eb69 | clean |
| #92 F11 quote marks | 36c8104 | 69961bf | clean |
| #40 the register, with F21 | 269a2fa | 7660403 | clean |
| #93 F21 one-chapter books | 75ca929 | 3c2cd03 | clean (verse_ref_query.py auto-merged with cd8b85c) |

**R15 (#9 + #87, backend/gill_search.py `connect()`), resolved here.** #9 connects through two Weaviate
copies, and #87 checks once, on one client, that the named collections exist. The merge does three things:
- it reads the collection names first;
- it builds the collection handles on the copies before `copies.connect()`;
- it runs the existence check on every connected copy, bounded by the copies' deadline, raising
  `CollectionSettingError`. `weaviate_copies.py` gains `connected_clients()`.
`backend/test_collection_setting.py` is 25/25 here. Whichever of #9 and #87 merges second must carry this.

**R16 (#87's chart test + #7's credentials guard), fixed at source in 8d212ab.** On 487afdc the chart test
gave 2/7. One of the two checks that passed did so on the credentials refusal, not on the value it tests. The test now
passes stand-in Secret names and requires the refusal to name the key. 7/7 from 7e42c9d on (cold review EC).

**R17 (#40's F10 check + #90), fixed at source in 8e609f2.** The register faked `PyJWKClient.fetch_data`,
which skips PyJWT's own cache put, so on 308d69f F10 still failed with the fix in. It now fakes the network
call. F10 passes from d05eb69 on; on the register branch alone it still fails, as it should (cold review ED).

**Every suite on d05eb69:** 55 lines rc 0, the same as on 308d69f, except that the register's F10 check now
passes. Those lines include:
- the chart test 7/7;
- test_jwks_client_cache 9/9;
- test_collection_setting 25/25;
- evals 66/66, 35/35 and 10/10;
- node --test 44 pass;
- tsc 0.

The non-zero lines are the expected ones:
- the four renders refused without the Secret names;
- the register, 10 of 12 failing, as before;
- `_bc`: F9 and F11 fail;
- the page file: F1, F3 ×3 and F5 fail.

`_f20` passes from 487afdc on (#88).

**What still clashes, as of d05eb69:**
- R15 must be carried by the second of #9 and #87.
- R14 must be carried by the second of #28 and the stored-Secret PR.
- R2–R7 stand as recorded above.

R16 and R17 are fixed in their own PRs. The open faults are F9 (waiting on Chris's choice of A, B or C on the
waiting list), F11 (fix in progress) and the page file's F1, F3 and F5.

**Every suite after #92, #40 and #93** (runner r3 = r2 plus the F21 register file; offline):
- 69961bf: 56 rc 0. The new test_quote_marks_f11 is 9/9. The `_bc` register goes from 2 pass / 2 fail to
  3 / 1: F10 and F11 pass, and F9 still fails.
- 7660403: the same, plus the new F21 register at rc 1, as it should be with no fix in.
- 3c2cd03: 58 rc 0. test_one_chapter_books_f21 is 20/20, test_verse_ref_query is 46/46 on the merged
  file, and the F21 register now passes. 7 lines are not rc 0:
  - the 4 helm renders WITHOUT Secret names, which must refuse, and do;
  - `backend/test_answer_path_faults.py`: F2 x2 pass, 10 fail (F4 x4, F5 x2, F6 x2, F7, F8), as before;
  - `_bc`: F9 fails;
  - the page file: F1, F3 x3 and F5 fail.

F11 and F21 are fixed in #92 and #93. Still failing in the registers on this tree: F4 to F9, and the page
file's F1, F3 and F5. Nothing new clashes; R14, R15 and R2-R7 stand as above.

## Merges of F4, F5 and F3, 2026-12-24 (every suite after each, offline)

| PR | head | merge | result |
|---|---|---|---|
| #96 F4 padded labels | 938841f | 7a9ec82 | clean; suites show R18 |
| #97 F5 eval label pattern | 3230285 | ad1daad | clean; suites show R19 |
| #96 follow-up, R18 | c58c8b8 | 36c77c1 | clean |
| #97 follow-up, R19 | 33d3d78 | 3a4bc3a | clean |
| #98 F3 the page reads the answer fields | 34c5d5b | 12383f1 | clean; suites show R20 |
| #40 the register, R20 | 4bc5ab3 | 2fdaa8f | clean |

**R18 (#96 + #30), fixed in #96 at c58c8b8.** On ad1daad, backend/test_padded_labels_f4.py failed its
ABSENT check: the check matched the refusal by #96's own wording, and this tree has #30's
`bot.CITATION_CHECK_FAILED`. The check now reads that constant where the base has it. 32/32 from 36c77c1 on.

**R19 (#97 + main.py's mixed-case label pattern), fixed in #97 at 33d3d78.** On ad1daad,
evals/test_accept_0_3_3.py was 65/66: its copy of the label pattern was upper case, so it refused a label
main.py accepts. The copy now follows main.py. 68/68 from 3a4bc3a on. Not solved: run_eval.py:93
(SID_FORMAT_RE) is still upper case and drops chapter-end labels; it is listed in #97.

**R20 (#40's page register + #98), fixed in #40 at 4bc5ab3.** On 12383f1 the register's badge
precondition knew only two orders of the badge condition (before #30 and #30's), so with #98 in, checks 2
and 10 failed on a shape they could not recognise. The precondition now knows F3's order, and a new check 11
passes only under F3's rule (cold review EP, check of fixes EP2). On 2fdaa8f the page register is 10 of 11,
with only F1 failing (Lane B's #50, not merged here).

**Every suite on 2fdaa8f:** 71 lines, 61 rc 0. Against 12383f1 the only change is the page register
(checks 2, 10 and 11 now pass). Since ad1daad: test_padded_labels_f4 32/32, evals/test_accept_0_3_3
68/68, frontend/tests/test_answerFieldsF3 8/8. The non-zero lines are the expected ones:
- the four renders refused without the Secret names;
- `backend/test_answer_path_faults.py`: F6 x2, F7 and F8 fail (F4 and F5 now pass);
- `_bc`: F9 fails;
- the page file: F1 fails (F3 and F5 now pass).

Pushed: the rehearsal branch is at 2fdaa8f on origin.

**What still clashes, as of 2fdaa8f:** R14, R15 and R2-R7 stand as above. R18, R19 and R20 are fixed in
their own PRs (#96, #97, #40). Open faults on this tree: F6 (fix in progress), F7, F8, F9 and the
page's F1.

## Merges of F6 and its register check, 2026-12-24 (every suite after each, offline)

| PR | head | merge | result |
|---|---|---|---|
| #101 F6 an unknown chapter or verse gives a page-unique ref | 27f0e55 | a989c6d | clean |
| #40 the register: F6 is one check on the source rule | f9acf3c | 7b61c6a | clean |

**A gap in this rehearsal's own runner, found on a989c6d.** Until then the runner's pipeline section ran
only pipeline/scripts/test_sentence_splitter.py. The pipeline/reextract and pipeline/common tests, and
from #101 on pipeline/scripts/test_align_verse_labels_f6.py, were never run. Every "every suite" line
above, up to 2fdaa8f, leaves them out. The runner now runs every test_*.py in pipeline/scripts,
pipeline/reextract and pipeline/common. It runs them with -B -E -s, because the reextract tests import
their own folder, and with GIT_DIR set, because the F6 test reads the base file from git.

**Every suite on 7b61c6a:** 91 lines, 78 rc 0. Against a989c6d (rerun with the fixed runner) the only
change is the register: 9 pass-lines and 2 fail-lines, against 8 and 4. F6's one check now passes. The
non-zero lines are:
- the four renders refused without the Secret names (expected);
- `backend/test_answer_path_faults.py`: F7 and F8 fail;
- `_bc`: F9 fails;
- the page file: F1 fails (Lane B's #50, not merged here);
- three that fail on this machine only:
  - pipeline/reextract/test_audit_record.py, 11 of 12: test_real_exports_guarded reads
    audits/chris_sitting_b_20260823.jsonl;
  - pipeline/reextract/test_sitting_export.py reads audits/sitting_a_console.html;
  - pipeline/common/test_endpoint_guard.py, 32 of 33, needs a key file that is not on this machine.

  The first two files are ignored by pipeline/reextract/.gitignore (`*.jsonl`, `*.html`), so a fresh
  tree never has them. None of the three failures comes from a merge.

test_align_verse_labels_f6 434 checks, 0 failures. The other 15 reextract tests and test_baml_endpoints
pass (test_ollama_endpoint 20/20, test_baml_endpoints 6/6).

Pushed: the rehearsal branch was at 7b61c6a on origin.

**What still clashes, as of 7b61c6a:** R14, R15 and R2-R7 stand as above. Open faults on this tree: F7,
F8, F9 and the page's F1. A new fault, F22 (a quote cited by a group or a range of labels is never
checked), is confirmed offline on the base and on this tree. Its fix is in progress and is not merged here.

## Merges of F22, F23 and the pattern readers, 2026-12-24 (every suite after the last, offline)

| PR | head | merge | result |
|---|---|---|---|
| #103 F22 a quote cited by a group or a range is checked | e8ac136 | 22cec64 | 4 files conflicted, resolved as the message says; the 0.3.3 acceptance eval 98/98 |
| #40 the register: F22 | 8b5508e | 912af3e | clean |
| (rehearsal only) the chapter-end tests read F22's citations | | 8959e5b | a commit, not a merge |
| #40 655522c and #101 416a0a7, main.py's pattern read by ast | | de575bb | clean |
| #106 F23 the page's range citations | a4ba912 | dac3056 | the imports conflicted in App.tsx; both kept |

**What F22 broke, and where it is fixed.** After 22cec64, four tests failed.
- Two read main.py's `_SID_IN_ANSWER_RE` from one source line, and F22 builds it from `_SID_LABEL`:
  - the register test_answer_path_faults.py crashed (exit 2);
  - test_align_verse_labels_f6 raised NameError.

  Both now read the pattern by ast on their own branches (#40 655522c, #101 416a0a7), so the real merges
  will not break. Cold review FJ: 2 should-fix items, taken. Check FK: both fixed.
- Two pin behaviour that F22 changes:
  - test_chapter_end_labels (from 125ecaf and #96);
  - test_chapter_end_in_answer_f5 (from #97).

  They are changed here (8959e5b, cold review FI, no should-fix), because only the rehearsal holds both
  sides. **Whichever of #96, #97 and #103 merges last into release-0.4.0 needs the same change.**

**Every suite on dac3056:** 91 lines, 81 rc 0. Against 7b61c6a:
- now passing: the two chapter-end tests, the register, which runs to the end again, and the F6 test (434/0);
- new and passing: test_answer_path_faults_f22 (6 pass-lines) and test_citationRange.ts (17/17).

The 10 non-zero lines are the same set as on 7b61c6a:
- the four renders without Secret names;
- the register's F7 and F8;
- `_bc` F9;
- the page's F1;
- the three failures that happen only on this machine.

**What still clashes, as of dac3056:**
- R14, R15 and R2-R7 stand as above.
- The chapter-end tests, as above.
- Open faults on this tree: F7, F8, F9 and the page's F1.
- FI's notes:
  - nothing pins `_QUOTE_AFTER_MATCH_RE` to upper case; a mixed-case mutant of it passes every suite;
  - `_ANY_CITE_RE` made upper case only is caught by test_quote_cite_grouped_f22, but not by the
    chapter-end tests.

## Lane B's batch, F24-F26, F7, F8 and F9, 2026-12-24 (every suite on the last head, offline)

| PR | head | merge | result |
|---|---|---|---|
| #83 Lane B's visitor-fault batch | bd003fe | 7834d38 | App.tsx, ScanGallery.tsx and TextWithVerses.tsx resolved by hand, as the message says |
| #109 F24 no "after- wards" | daa974e | c97e15c | clean |
| #110 F25 a note per page and number | 4f17a32 | 3371dc4 | clean |
| #111 F26 the lemma ends at its own "]" | d6cd47b | f66fc6d | clean |
| (rehearsal only) the page-timeout and register tests follow #83 | | df13958 | a commit |
| #110 c76ffff, the F25 test's loader | c76ffff | 99c9110 | clean |
| #115 F7 a verbatim KJV phrase beside a Gill ID | 67899e9 | ec91c24 | clean |
| #40 the register: F9 and F8 | | 06cba98 | clean |
| #117 F8 a signed-in visitor at the daily limit | c0616a6 | fa1f546 | App.tsx and visibleText.ts conflicted; both sides kept |
| (rehearsal only) the register copy follows the underscore rule | | e8311ef | a commit |
| #114 F9 a failed sign-in token is served as anonymous | 53ed5b3 | b1ba788 | clean; F10's jwks_client stays inside F9's except |
| (rehearsal only) test_answer_key counts the decision in the caller | | 151fe3f | a commit |
| (rehearsal only) cold review GC's fixes | | 25c6ba5 | a commit |
| (rehearsal only) cold review GD's fixes | | 4490863 | a commit |

**The F1 register failure was a stale copy, not a page fault.** Since Lane B's b615cbd (in #83), App.tsx
leaves an unresolved bracket group as prose unless one of its items has an underscore, so "[the law]" stays
on the page. The register's copy of that render kept the old rule. e8311ef makes the copy follow the source
and ties it to it: the register fails if the rule's code is missing, doubled or out of place. The same file
is on #40 as 78550eb.

**test_answer_key and F8.** F8's custom_rate_limit_handler uses the same line as the visitor-key decision,
so the file-wide count went from 1 to 2 and the test failed (8/9). 151fe3f now finds, by ast, the function that
calls the bot. It requires the decision there exactly once, and allows the handler's copy. Any third function
with the decision still fails it. Whichever of #117 and the anon-key PR merges second needs this change.

**Cold reviews.**
- GC (F7, F8, F9 merges): 0 blockers and 3 should-fixes, taken in 25c6ba5. One of them is the F7 x F22
  grouped-citation test, test_scripture_quote_group_f7_f22.py, 7/7, and its three mutants fail. Whichever of
  #115 and #103 merges second needs it. Record: docs/reviews/COLD_REVIEW_REHEARSAL_MERGES_F7_F8_F9_20261224.md.
- GD (#83's hand resolution): 1 blocker, taken in 4490863. #83 records a loaded scan by URL, and the
  rehearsal's scroll gate reads by page, so the viewer never scrolled to the cited leaf. A should-fix (a
  duplicate reset effect) was also taken. Check of the fixes: GE found no blocker and no should-fix. Both faults are fixed, and three mutants each
fail the suite (28/29). The call-site mutant is caught by the source check only, not by behaviour. Record:
  docs/reviews/COLD_REVIEW_REHEARSAL_MERGE_83_20261224.md. **The same change is needed wherever #83 meets
  D-008's pagesBlockingScroll: #83 is aimed at main, and release-0.4.0 already holds D-008 (be5d916), so the
merge that brings #83 into release-0.4.0 needs it.**

**Every suite on 4490863:** 99 suite lines, 92 at rc 0.
- helm lint ×3 0 failed; charts test_gyatest_parity 20/20; tools parity 38/38; evals 98/98, 35/35 and 10/10.
- Frontend: viewerFocus 29/29, highlightBoxes 10/10, node --test 49 pass, tsc 0 errors.
- **Every fault register passes:** the register 11 pass-lines and 0 fail-lines; `_bc`, `_bx`, `_f20`,
  `_f21` and `_f22`; the page register 12/12 and the BC page 16/16.
- New lines: test_scripture_quote_group_f7_f22 7/7, test_answer_key 9/9, the F24, F25 and F26 tests 24/0,
  46/0 and 14/0.
- The 7 non-zero lines: the four renders without Secret names (correct refusals), and three that fail on
  this machine only: test_audit_record 11/12, test_sitting_export (a missing local file) and
  test_endpoint_guard 32/33 (needs the key file).

**What still clashes, as of 4490863:**
- R14, R15 and R2-R7 stand as above. The chapter-end tests (8959e5b) stand as above.
- The machine-only failures: pipeline/reextract/test_audit_record.py (1 of 12),
  pipeline/reextract/test_sitting_export.py (a missing local file) and pipeline/common/test_endpoint_guard.py
  (1). They fail on this machine alone, as before.
- Carried by whichever PR merges second:
  - test_answer_key (151fe3f): #117 and the anon-key PR;
  - the F7 x F22 group test: #115 and #103;
- loadedByPage (4490863) is carried by the merge that brings #83 into release-0.4.0.
- The register's render copy (#40, 78550eb) follows whichever bracket rule App.tsx holds, so #40 and #83
  can merge in either order. On #40 without #83 it gives 3 pass and 9 fail, the open faults.
- Not in this tree:
  - Lane B's second batch (#102, #104, #105, #107, #108, #112, #113, #116, #118, #119), still being
    assembled;
  - the PRs aimed at main or 0.3.5.
- #83's scan-load test in Lane B's browser suite must keep D-009: no file page number shown. Lane B's
  browser tests have not run on this head.

## F27 and F28, 2026-12-24 (every suite after each, offline)

| Fault | PR | Merge | Kind |
|---|---|---|---|
| F27, ingest walks a verse on past the next page | #121 | 2b26cdc | a merge |
| F28, a chunk's id is label, volume, page and position | #120 | 3ad4173 | a merge |
| F27's test loader follows names (748e740 on #121) | #121 | c58428c | a merge |

Both code merges were clean. After F25, extract_footnotes keeps its signature `(self, text, current_md, next_md="")`.

**Every suite on 3ad4173 (run 11):** 101 lines, 93 at rc 0. One new failure: F27's test crashed with NameError on F25's page_footnote_blocks. The test execs a fixed list of ingest functions taken by ast, and after F25, extract_footnotes calls a helper that the list did not hold. The fault was in the test, not in ingest. R13 applies: the test was fixed on the F27 branch (748e740). Its loader now follows names, and a name it cannot safely run stops the test with a FAIL that names it. Cold review GP: 0 blockers and 2 should-fixes, both taken. The check of the fixes, GP2, found nothing.

**Every suite on c58428c (run 12):** 101 lines, 94 at rc 0. F27 63/0, F28 16/0. The 7 non-zero lines are the four renders without Secret names (correct refusals) and the three machine-only failures recorded at 4490863: test_audit_record 11/12, test_sitting_export and test_endpoint_guard 32/33.

**What still clashes, as of c58428c:** as at 4490863. Whichever of #121 and the F25 PR merges second needs 748e740, which is already on #121.

## F29, F34 and F35, 2026-12-24 (every suite after F29 and after the last, offline)

| Fault | PR | Merge | Kind |
|---|---|---|---|
| F29, a verse takes the chapter of the heading in force | #123 | 9465633 | a merge |
| The F6 test loads the helpers F29 calls (1fc220f on #123) | #123 | af4f50c | a merge |
| The register's F6 check loads the same helpers (3a7018b on #40) | #40 | 88848f0 | a merge |
| F34, the KJV lookup keeps footnotes, subscriptions and Psalm 119 heads in verse text | #124 | 7f493b8 | a merge |
| F35, the KJV lookup has full-name keys for only 32 books | #125 | 3bd91dc | a merge |

All merges were clean. 88848f0 also brings 78550eb, whose register file is already here, identical, as e8311ef.

**Every suite on 9465633 (run 13):** 102 lines, 93 at rc 0. Two new failures, both F29 against a test loader: test_align_verse_labels_f6.py stopped with NameError: chapter_heads, and the register's F6 check failed with the same error. Both tests exec the labelling methods without the module, and after F29 those methods call module-level helpers. The fault was in the tests. R13 applies: each loader now follows the names the methods use (1fc220f, 3a7018b; cold review GT, no blocker, no should-fix). F29's own test passed because it lists the helpers by name.

**Every suite on 3bd91dc (run 14):** 104 lines, 97 at rc 0. F6 test 434/0, register 11 pass-lines and 0 fail-lines, F34 33/0, F35 4/0. The 7 non-zero lines are the four renders without Secret names (correct refusals) and the three machine-only failures recorded at 4490863: test_audit_record 11/12, test_sitting_export and test_endpoint_guard 32/33.

**What still clashes, as of 3bd91dc:** as at c58428c. #123 is stacked on #101 (F6); whichever of #40 and #123 merges second carries no extra edit, since the two loaders are in different files. The F30-F32 fix (in review) changes fixture strings in the F6 and F29 tests, so it must merge after #123.

## F30-F32, and Lane B's browser suite, 2026-12-24

| Fault | PR | Merge | Kind |
|---|---|---|---|
| F30 grouped heads, F31 notes between verses, F32 a cross-reference read as a head | #126 (cfa6160, base #123) | 25166d0 | a merge |

The merge was clean.

**Every suite on 25166d0 (run 15):** 105 lines, 98 at rc 0. F30-F32 52/0, F29 204/0, F6 434/0. The 7 non-zero lines are the same as run 14: the four renders without Secret names (correct refusals) and the three machine-only failures.

**Lane B's browser suite on eb46859 (an ancestor of this head): 16 checks fail in 5 files**, twice each: highlight-page-width, scan-load-fail, scan-load-stale, scan-old-boxes and scan-stale-boxes. All five pass on a64c975, which has #83 without the 0.4.0 base. So the failures came with the merge into the rehearsal. It is not yet known whether a visitor of 0.4.0 would see them, or whether the tests were written before D-008 and D-009. It is being diagnosed. **Until this is settled, this branch is not "all suites passing".** Every-suite runs up to run 15 had no browser section.

**What still clashes, as of 25166d0:** as at 3bd91dc. #126 must merge after #123.

## F37-F41, 2026-12-24 (every suite after each merge, offline)

| Fault | PR | Merge | Kind |
|---|---|---|---|
| F37 book change mid-page, with the F36 empty-read log; F38 chapter introduction after a mid-page heading; F39 heading numbers from the raw read; F40 column order after a mid-page heading | #127, #128, #129, #130 (80744dd, stacked on #126) | 626301b | a merge |
| F41, a chapter carried over from the page before when the metadata is one chapter ahead | #131 (4c0de8c, base #130) | 9498833 | a merge |

Both merges were clean. 626301b changes align_verses.py, adds the F37-F40 tests, and changes 10 lines of the F29 test. 9498833 changes align_verses.py and adds the F41 test.

**Every suite on 626301b (run 16):** 154 lines, 138 at rc 0. F37 70/0, F38 34/0, F39 47/0, F40 45/0, F30-F32 52/0, F29 204/0, F6 434/0. This is the first every-suite run with a browser section: 41 browser files at the time, run one at a time. The 12 non-zero lines are the four renders without Secret names (correct refusals), the three machine-only failures (test_audit_record 11/12, test_sitting_export, test_endpoint_guard 32/33), and the five browser files Lane B found failing: highlight-page-width 0/5, scan-load-fail 0/2, scan-load-stale 1/4, scan-old-boxes 0/4, scan-stale-boxes 1/1.

**Every suite on 9498833 (run 17):** 155 lines, 139 at rc 0. The one new line is F41, 62/0. The 12 non-zero lines are the same as run 16, file for file and count for count.

**The browser failures:** diagnosed on a separate branch from af8e6aa (laneA1/fix-browser-suite-040-20261224). One is a visitor fault: coming back to a passage whose scans must load again, the gallery scrolled before a leaf at or above the cited page had its picture, and the highlight was pushed out of view. The rest are tests written before D-008 (pictures served at an eighth of their size, below the 1024 floor) and D-009 (no page_mappings). The fix and its tests are in review. **Until it is merged here and every suite passes, this branch is not "all suites passing".**

**What still clashes, as of 9498833:**
- #127-#131 are one stack on #126, which is on #123, which is on #101 (F6). They must merge in that order; each was merged here as its stack top, so no other order has been tried.
- 626301b edits fixture lines of the F29 test (#123), so the F37-F40 stack merges after #123.
- The browser fix is based on af8e6aa and touches only frontend/; it has not met F37-F41, which touch only pipeline/scripts/.
- Everything else is as at 25166d0 (the list at 4490863, plus 748e740 for whichever of #121 and the F25 PR merges second).
- The three machine-only failures stay: they fail on this machine alone, as recorded at 4490863, the same on every run since.

## Browser fix and F42, 2026-12-24 (every suite after each merge, offline)

| Merge | What | Files |
|---|---|---|
| 9593a20 | browser fix, draft PR #132 (4288778, based on af8e6aa) | 7, frontend/ only |
| dc6888b | F42, draft PR #133 (7e022cf, on #131): verses before a new book's first heading take the page before's book (vol.1 p794, LEVITICUS 27:32-34) | 2, pipeline/scripts/ only |

Both merged clean.

**Every suite on 9593a20 (run 18):** 156 lines, 145 at rc 0. All 41 browser files pass, including the 5 that failed in runs 16 and 17 and the new scan-label-offset.

**Every suite on dc6888b (run 19):** 157 lines, 146 at rc 0. The one new line is F42, 50/0. Every other line has the same rc as run 18.

**All suites pass on dc6888b**, with "pass" meaning what it has meant since 4490863. The 7 non-zero lines are the expected ones:
- 4 helm renders without Secret names. These must be non-zero: they are correct refusals.
- 3 tests that fail on this machine alone, as recorded at 4490863: test_audit_record 11/1, test_sitting_export (a missing local file) and test_endpoint_guard 1 failing.

**What still clashes, as of dc6888b:**
- #133 is on #131, which tops the stack #127-#131 on #126, on #123, on #101 (F6). They must merge in that order.
- #132 (browser fix) is based on af8e6aa and touches only frontend/. Draft #100 (seo, base main) also edits ScanGallery.tsx (alt text, one line), away from the fix's lines; no trial merge has been run.
- Everything else is as listed at 9498833 above.

## Does NOT show

- That pipeline/reextract, pipeline/common and the F6 test passed on any tree before
  a989c6d. They were not run there (see the F6 merges above).
- Anything about the cluster. The rehearsal is a render. Whether the stored
  Secrets exist with the names an install will give is the operator's
  install step and the parity script's check (P0-4).
- That the images built from this tree behave as the tests say. No image was
  built and nothing was deployed.
- A merge order. Any order works once R5–R7 are in their own PRs. The list
  edits R2–R4 are made by whichever PR of each pair merges second.
- That the fix PRs behave with real answers. Lane B's browser check used a
  mocked answer and mocked verse text, and its own highlight boxes. The F12,
  F14 and F15 unions are checked only in this merge order.
