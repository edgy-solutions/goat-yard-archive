# Cold review R16: the collection-setting chart test and the stored-Secret names

Lane A1, 2026-12-24. Ruling 23o: one cold review (helper EC), no check of fixes needed (no fault found).

## The clash

Found by the full suite run on the 0.4.0 rehearsal at 487afdc (ruling 22h). On that tree #7's chart guard
refuses any render that does not name the stored MinIO and Postgres Secrets.
`charts/test_collection_setting_chart.py` (this PR) rendered without them, so it gave 2/7 there and 7/7 here.

One of the two checks that passed on the merged tree passed for the wrong reason.
`test_non_string_value_fails_the_render` asserted only a non-zero exit, and the credentials refusal supplied
one. A mutant chart that lets a number through gave 2/7 with this check still passing.

## The change (test only)

- Every helm call passes `STORED_SECRET_ARGS`: the stand-in names `test_weaviate_copies_chart.py` already
  uses. A chart without #7 never reads them, so this branch renders as before.
- The non-string check also requires the refusal to name `api.env.<KEY>`.
- `GYA_CHART_HEAD_GIT` names the checkout whose HEAD the default render is compared to. The default is
  this file's own checkout, so behaviour there is unchanged. A git-archive copy, which has no .git, must
  set it.

## Evidence

- This branch: 7/7.
- Merged tree (an archive of the rehearsal HEAD, with `GYA_CHART_HEAD_GIT` set): 7/7.
  - Without `GYA_CHART_HEAD_GIT`: 5/7, failing loudly ("not a git repository").
  - Names removed from `_helm`: 2/7.
  - Chart mutant that lets a number through:
    - this test: 6/7, the non-string check fails;
    - the original test: 2/7, the non-string check still passing.

## Review EC

No blocker and no should-fix. Notes:
1. On a committed tree, or an archive of HEAD, the two `equals_head` checks compare a file with itself,
   so they prove only that neither key renders when unset. This was true before this change.
2. The non-string check matches the key name, not the rule text.
3. A wrong `GYA_CHART_HEAD_GIT` fails loudly only when that checkout's configmap differs.

## Does NOT solve

- The `equals_head` comparison proves something only for an uncommitted template edit (note 1).
- Whichever of #9 and #87 merges second into release-0.4.0 still needs the R15 resolution in
  `backend/gill_search.py`. That resolution is on the rehearsal only.
