# Cold review of the 0.4.0 rehearsal, #35 at d5148af, and the five ports (Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54)

Recorded 2026-12-22 08:41 CST. The reviewer was a fresh agent that had not seen this work written (ruling 20261222b). Its
report follows under "The review", unedited except for two lines: they quoted a sample access-key ID and a
32-character hex string. Those are replaced by descriptions, so this public file carries no credential-shaped string.

## Disposition

| # | finding | disposition |
|---|---|---|
| 1 | IMPORTANT: the stand-in Secret names went on --set-string to every render and hid a name set in a values file | Fixed in #35 at 018291e. A render gets a stand-in only for a key no values file of that render sets. New test: for every stored-Secret key the chart reads, a name from a values file must show as UNDECLARED; at least one key must be read. Mutant (unconditional stand-ins) fails it. Here, with #7, the chart reads both keys; on #35's own base it reads minio only. |
| 2 | NIT: the secretKey exemption passed a capitals-only credential beside existingSecret | Fixed in #7 at a037ba4. An allow-list (TUNNEL_TOKEN, LANGFUSE_USER_ID_KEY) replaces the shape rule. New planted cases v (capitals credential) and w (allow-listed name with no sibling) must be flagged; each mutant misses one. 17/17. |
| 3 | NIT: the YAML parse guard had no test | Fixed in #35 at 018291e. The probe first asserts that the parser's own message carries its sentinel. A long sentinel was cut short by the parser, and that first probe passed on nothing. Mutant (guard appends the parser's message) fails it. |
| 4 | NIT: record R3 mixes per-copy and total limits | Fixed in the rehearsal record: per copy and totals both stated. |
| 5 | PRE-EXISTING: a declared difference allows any value at its path | Kept. A later draft may pin the value for kind limit. Not in 0.4.0. |

Merged into this rehearsal: #35 at 018291e (becdfba) and #7 at a037ba4 (ea02f17). The conflict was the rehearsal's
copy of a58eee8's shape rule; #7's side was taken, and the file equals a037ba4's. Here: credentials 17/17, parity 20/20.

## The review

# Cold review: parity hardening (d5148af), rehearsal branch, five R5/R6/R7 ports

Reviewer: fresh agent, offline, read-only on the repos. All test runs used a network
namespace with no route and a scratch copy for every mutation.

## Findings, most severe first

### 1. IMPORTANT: STORED_SECRET_NAMES masks a Secret-name difference between sites
charts/test_gyatest_parity.py:71-80 (d5148af). `_render_one` adds the stand-in names
with `--set-string` to every render, live and test. `--set-string` beats any values file,
so if values-test.yaml (or values-frontend.yaml) ever sets `postgres.auth.existingSecret`
or `minio.existingSecret` to a different name, both renders still show the stand-in and
the sites look level.
Scenario: someone commits `postgres.auth.existingSecret: some-other-pg` in values-test.yaml.
Verified: on a scratch copy of the rehearsal tree I added exactly that. A plain
`helm template ... -f values-frontend.yaml -f values-test.yaml` renders the other name
into the api Deployment; test_gyatest_parity.py still printed `18/18 passed`, rc=0.
The commit says the real names are a cluster question for the parity script (P0-4).
That is true of the running cluster, but this is a committed values difference the
render gate was built to see, and today no values file sets either key (verified by
grep), so nothing is hidden yet. Fix: pass the stand-in only when the merged values
leave the key empty, or assert that no values file sets the two keys.

### 2. NIT: the scanner exemption passes an upper-case credential beside existingSecret
charts/test_chart_credentials.py (a58eee8), the `secretKey` / SECRET_KEY_NAME branch.
The rule is key named `secretKey`, value matching `^[A-Z][A-Z0-9_]{0,63}$`, and a sibling
key `existingSecret` present (an empty string counts). Probed through
`literal_credentials` on planted files:
- `existingSecret: x` + `secretKey: <a 20-character capitals-and-digits sample access-key ID>` returns `[]` (passes).
- `existingSecret: ''` + `secretKey: <a 32-character upper-case hex string>` returns `[]`.
- lower or mixed case, no sibling, or `accessKey`/`token` instead of `secretKey` are flagged.
- a `secretKey` inside a list element is flagged (the dotted `get` fails, which is the safe direction).
So a hex or key-id style credential in capitals slips through, as the commit admits.
Realistic exposure is small (mixed-case secrets are caught) but the pass is open-ended.
Fix: allow-list the two real names (TUNNEL_TOKEN, LANGFUSE_USER_ID_KEY), or require an
underscore. The mutants claim holds: replacing the regex test with `True` fails 1 check
(`u.secretKey` flagged unexpectedly missing from the expected list), and replacing the
sibling test with `True` fails the same check. Suite is 17/17 unmutated.

### 3. NIT: the new YAML parse-error guard has no test
charts/test_gyatest_parity.py, the `except yaml.YAMLError` branch in `_render_one`.
No test feeds unparseable helm output, so removing `from None`, or printing `str(e)`,
would pass 18/18. Not verified by mutation; verified by reading that no test references
"does not parse".

### 4. NIT: rehearsal record R3 wording
docs/releases/REHEARSAL_0_4_0_laneA1_20261222.md says "RATE_LIMIT 10/day a copy on test
against 5/day on live". Rendered: live `5/day`, test `10/day` (per copy; the totals are
10 and 20). The test-differences.yaml reason says totals. Both are true; the record just
mixes units.

### 5. PRE-EXISTING: a declared difference is path-only
A declared entry such as `ConfigMap/gya-frontend-config .data.RATE_LIMIT` allows any
value at that path (for example test at 5000/day). The list records the reason, not the
value. Not introduced here.

## Answers to the two questions
- Do stand-in names hide anything a test was meant to see? In the five ports, no.
  Each test that expects a refusal asserts a specific message (`secretKey must be set`,
  `cloudflared.tunnelToken.existingSecret must name the Secret`, `api.dailyLimits.anonymous`),
  so the stand-ins make those refusals the tested reason instead of the credential
  refusal. I removed the stand-ins from each of the five files on the rehearsal tree:
  tunnel 11/14 checks fail, langfuse 6/9, weaviate 6/6, public_placement 0/9,
  daily_limits 6/7 fail. So the names are needed and not decorative. No test asserts that
  the chart refuses without the names; that is credentials-required.yaml's job, and it
  does refuse: all four releases fail without names (minio line 14 for the frontend
  pair, postgres line 22 for the backend pair) and render with them (rc 0). The only
  masking is finding 1, in the parity test.
- Can the exemption pass a real credential? Yes, an all-capitals one beside
  existingSecret (finding 2).

## Checked and sound
- d5148af: 18/18. Removing the new "may be declared only as kind candidate" check fails
  exactly test_relabelling_half_the_candidate_pair_is_refused, so that test can fail.
  The half-promoted arm's path filter, the STALE-prefix assertions in the cloudflared
  and reversed-order tests, and the removed vacuous Weaviate filter all pass and are
  tighter. The `limit` kind and the entry edits in cad8f18 keep the suite green.
- Rehearsal conflict resolutions: values-frontend.yaml keeps `minio.existingSecret` and
  `cloudflared.tunnelToken.existingSecret`, no `*dmz` alias remains (grep), minio still
  renders nodeSelector and tolerations (network=dmz); cloudflared keeps enabled and
  replicaCount 2, with the old `token` key dropped as #31 intends. values.yaml has both
  `api.langfuseUserIdKey` and `api.dailyLimits`. test_image_helper's expected list holds
  the three PDBs and the litellm PDB with no Secret/gya-frontend-minio; 36/36.
- Record claims reproduced: charts tests 17/17, 7/7, 18/18, 36/36, 9/9, 9/9, 14/14, 6/6,
  8/8; mutate_d007_born_test green 36/36, 10 mutations as declared, files restored;
  helm lint 0 failed for the three overlays; four renders refused without names and
  render with them.
- Each port passes on its own branch: creds 17/17, item6 7/7 and 9/9, keyed-hash 9/9,
  tunnel 14/14, weaviate 6/6.
- test-differences.yaml integration edits (DATABASE_URL to the api env path, RATE_LIMIT as
  kind limit, cloudflared PDB only_in live, placeholder dropped) match what the render
  produces: the committed list is level at 18/18.

## Not checked
- Backend and frontend test suites listed in the record (backend 22 files, evals 66/66,
  frontend node tests).
- The merge order claim ("any order works") beyond the one merged stack.
- Rehearsal merge commits other than the listed conflict files; prose of the earlier review record.
- Anything on a cluster. An untracked Chart.lock sits in the creds worktree; I did not create it and did not investigate.
