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
| #40 answer-path fault register | e02606b, then 7a28918, d587196, a2ff9a1, 7a671bf, a81dc2e, 3803d8e, d27c29c, 94a4783, e83469d, a9b43cd, 62e2509, 5aa4b1d, f3b809c, b530b70, cab760f, 5e69003, f482ea4, 50192c6, 68b7b21 (docs), then c237f5e (F8 runs the handler, ruling 20261222e, with cold review BA), then d8195d9 (F9 to F15, the second read-through, with cold review BF), then dd5e0ec (F16 and F17, with cold review BI; merge 94d10fa), then 28e513b (F18, with cold review BK; merge f496b19) | clean |
| #41 P0-4 read-only parity check against live | 077869c, then 6ebfe84, 0e77ac3, 6e1fac5, e33a362, d7c7dfd, c99ca99, f473f13, b3feaef (docs), then e76ce45 (fixed field list, ruling 20261222e), then cfa0c24 (cold review BB disposition) | clean |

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

Still open on the stack: F1, F4, F5, F6, F7, F8, the three F3 reads, and F9 to F18.

## Does NOT show

- Anything about the cluster. The rehearsal is a render. Whether the stored
  Secrets exist with the names an install will give is the operator's
  install step and the parity script's check (P0-4).
- That the images built from this tree behave as the tests say. No image was
  built and nothing was deployed.
- A merge order. Any order works once R5–R7 are in their own PRs. The list
  edits R2–R4 are made by whichever PR of each pair merges second.
