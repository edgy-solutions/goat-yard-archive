Lane A1 / reviewer W

# Cold review of commit 0e77ac3 (tools/parity_test_live.py and its test)

## Baselines reproduced
Copy of the commit made with git archive into the reviewer's scratch folder; the subchart archives copied in from the worktree (Chart.lock does not exist there, so none was copied). Offline, under unshare -rn, venv interpreter with -B -E -s.
- tools/test_parity_test_live.py: 44/44 passed.
- charts/test_gyatest_parity.py: 20/20 passed.
- read_plan on the real chart: live reads 3 Deployments, litellm-config, 6 Services (gya-backend-postgres included); unread ConfigMap/gya-frontend-minio (B), gya-frontend-config (AB), gya-backend-config (AB), Deployment/cloudflared (ABN), litellm (AB), gya-backend-postgres (AB). No changed leaves.

All probes below are synthetic objects or values with the fake text FAKEPLANT123, passed to b_findings, _value_shape or credential_leaves. "READ" means the object would go on the read list (if the role names it).

## IMPORTANT

### I-1. The litellm ConfigMap, which is on the role and IS read, passes B with a plain `master_key`
Probe: ConfigMap data `c: "general_settings:\n  master_key: FAKEPLANT123"` -> b_findings empty. Also read: `pass: x`, `passphrase: x`, `auth: x`, `key: x`, `login: u:x`, JSON `"accessKey"`, JSON `"privateKey"`, "the password is x" (shapes need password|passwd|pwd|secret|api_key|token|credential as the word before the colon; bare pass, key, auth, master_key, private_key, access_key are absent).
Verdict: the value-shape regex PW_ASSIGN is narrower than the name regex CRED_NAME_RE, which does contain KEY and AUTH. The name rule only applies to data KEYS, not to text inside a value.
Consequence: litellm-config is the one non-trivially-structured ConfigMap that is both on the role and read. LiteLLM's own config format puts the credential at general_settings.master_key (and `api_key:` per model, which is caught). Today's render has no such key (A and B both found nothing), so this is a latent hole; the dangerous direction (credential in plain view on the read list) opens the day someone writes it inline. A also does not help unless the leaf is named by LEAF_RE and is a string.

### I-2. Credential-bearing URL and header shapes B misses
Probes, each READ:
- env `REDIS_URL=redis://:FAKEPLANT123@h:6379` (empty user: URL_USERINFO_RE needs one or more user characters).
- env `REMOTE=https://FAKEPLANT123@github.com/x` (token as the user, no colon).
- env `AUTH_HEADER=Basic FAKEPLANT123` (CRED_NAME_RE's AUTH is last-word only; AUTH_WORD_RE has authorization and bearer but not basic).
- env names `DB_CREDS`, `JWT`, `SALT`, `SIGNING`, `COOKIE` with a literal value.
- args `["-p", "FAKEPLANT123"]` (the -p rule needs the password in the same item); args `["--basic", "FAKEPLANT123"]`; args `["--db=u:FAKEPLANT123@h"]`, `["u:FAKEPLANT123@h:5432/db"]` (no scheme).
- value text with known token shapes (ghp_ + 36 chars, AKIA...) and a PEM private key in a ConfigMap data value under a key like tls.pem.
- ConfigMap `binaryData` is never looked at.
- `password=$ECRET1` and `https://u:$ECRET1@h` are treated as references (the `$NAME` exemption), so a literal password that begins with `$` and capitals is not seen.
Verdict: B is names plus a few shapes; everything here is outside its stated shapes, but the header comment calls the gap "a value name A does not match, reached by a route B does not match" without giving the list. Whether these are acceptable is Chris's call, but the redis-empty-user and token-as-user URLs are ordinary shapes, not exotic.
Consequence: an object carrying one of these is read, and its path is hidden but the value is held in memory; it is not printed unless the path is on the allow-list (the print guard does hold). The hole is therefore "credential read into memory", not "credential printed".

### I-3. A never sets many credential-named leaves
Probe: credential_leaves over a values tree. Set: keys[0], passwords[0], dbPassword, privateKey, x\.y\.token. NOT set: `creds`, `auth`, `pwd`, `dsn`, `salt`, `jwt`, `bearer`; a string under a credential-named PARENT map (`credentials.admin`, `secrets.db`, `token.a.b`); `apiTokens[0].v` (a list of maps: the list's key is not carried to a map item's fields); an integer or boolean (`password: 12345678`); any key with `,` or `=` in it (skipped silently, no gap counted).
Verdict: LEAF_RE reads only the leaf's own key (a list passes its key down, a map does not). `pwd` is not matched although B treats PWD as a credential name; DSN is a B name but not an A name.
Consequence: such a value reaches an object by a route with a harmless name and neither detector fires. The skipped leaves are not counted as gaps, so exit 3 says nothing about them. A numeric password in YAML is the quiet case: not set, rendered as text.

### I-4. The exit code claims level while rendered kinds are not read at all
The plan keeps only Deployment, StatefulSet, ConfigMap and Service (COMPARED_KINDS). The chart also renders Ingress (two PVCs and a Secret). They appear in no row and no count: not UNREAD, not a gap.
Consequence: exit 0 ("every planned object was read and nothing differs") and "LEVEL WITH GAPS" both omit Ingress and PersistentVolumeClaim. The spec holds declared differences for Ingress/gya-frontend (a `differences` entry; a `differences` entry that matches no diff is never reported, only `cluster` entries go STALE), so the Ingress half of the declared-difference list is never exercised and nothing says so. The docstring "Does NOT see" names objects the chart does not render, not rendered kinds left out. Suggest: count each rendered object of an unplanned kind (except Secret) as a gap row.

## NIT

### N-1. Object keys have no namespace
read_plan, detect_a, detect_b and the skip set use Kind/name. ns_of is a dict, so a same-named object in two namespaces of one site collapses to the last one; the "emits twice" ReadFault in that function can therefore never fire for cross-namespace duplicates (the render-time duplicate check lives in the chart test). A detector hit on one of the pair marks both unread (safe), but R/named is judged against only the last namespace.

### N-2. The headline run ends with exit 1 for a standing STALE cluster entry
test_a asserts exit 1 and STALE:test-minio-memory-request is expected. A run that is otherwise level cannot reach 3 until the spec entry is changed, so exit 3 is only tested by deleting STALE entries in test_x.

### N-3. Tests: fixtures are the render itself
test_a, test_x and the exit tests serve a "cluster" built from the same render the plan is built from. "Level" is therefore tautological for what is read; the tests prove the plumbing and the row text, not that the planned set is the right set. The only end-to-end test of exit 3 (test_x) passes by deleting spec entries; exit 0 is covered only by calling exit_code(0,...) directly, never by a run (it cannot be reached on this chart: unread is always above 0).
No test asserts the negative side of the shape detectors for the cases in I-1 to I-3, so the stated limits are not pinned (a future widening would not be noticed, and a narrowing of CRED_NAME_RE would only be seen where a fixture happens to hold it).

### N-4. api_key: os.environ/NAME is flagged
`api_key: os.environ/OPENAI_API_KEY` matches PW_ASSIGN (os.environ/ is not a `$` reference). Safe direction (more unread), but it will mark the litellm ConfigMap unread the day the chart uses LiteLLM's own reference form, which is the form that should stay readable.

## Checked OK
- build_argv is the single argv builder; refuses off-list resources and "secret"/"cloudflared" in any case; every call has --context and -n.
- Role cap: only names in both render and role are planned; live reads exactly the role (test_zq), test reads by name in its own context.
- Printing: value_shown is anchored; env value shown only for FLAG_KEYS; paths pass _safe_path; manager names pass _safe_word; kubectl text never echoed; crash line carries type and line only.
- Value in volumes/hostAliases/pod-volume nfs path/lifecycle exec/sh -c export, PGPASSWORD, mysql -p, curl -u user:pw, annotations on Service/object, -H Authorization, --header=x-api-key, postgres key=value strings: CAUGHT.
- A: render failure for any leaf is a fault, not a pass; unplaced list leaf and render-set change are gaps; Secret references are stripped before the sentinel search.
- Exit-code ordering: undeclared/missing/stale/drift (1) above gaps (3); an empty plan on either site is exit 2.
- Detector fires on one site hides the object on both (skip is by key).

No system Python was used: every run was the venv interpreter (or uv-managed) under unshare -rn, offline; no kubectl, no cluster, no network.

## After reading the earlier cold reviews (written after the findings above)
The two earlier reviews (077869c, 6ebfe84) cover: env/ConfigMap name shapes, userinfo URLs with a user, Bearer, `\b` in PW_ASSIGN, Forbidden/NotFound classification. They do not state as limits: the empty-user and token-as-user URL (I-2), bare `key:/pass:/auth:/master_key:` text (I-1), A's leaf-key coverage (I-3), or the unplanned kinds Ingress and PVC (I-4). I-1 to I-4 are new as far as those documents go; N-1 to N-4 are not mentioned either.

## Disposition (Lane A1, 2026-12-22 11:33 CST)

Recorded with the commit that answers it. The fixes were made by an implementer helper from a written spec. I
reviewed its diff and split five whole credential-shaped test literals (a PEM header, a Basic token, a schemeless
userinfo) into concatenated parts, as the file already does with its other made-up tokens. Every run was offline.
tools/test_parity_test_live.py: 52/52 (was 44). charts/test_gyatest_parity.py: 20/20. 21 guard-removal mutants,
one or more per rule, each make a new test fail; the unmutated tool fails none. The read plan on the real chart is
unchanged: live 10 readable / 6 unread, test 10 / 5.

- **I-1, fixed.** The assignment shape in B now uses the same words as the name rule, and more: a name ending in
  `key` (master_key, accessKey, privateKey), `pass`, `passphrase`, `auth`, `creds`, `dsn`, `jwt`, `salt`, `cookie`,
  `signing`, in YAML or JSON; and a `login` name whose value holds user:password. The litellm ConfigMap holds none of
  these today (its keys were read by name only), so nothing on the real chart changed status. Rewritten to run in
  linear time; a test feeds 200 000-character adversarial strings through it under a 20 s alarm.
- **I-2, fixed.** B now also finds: userinfo with an empty user or a token as the user; userinfo with no scheme
  (`--db=u:pw@h`, `u:pw@h:5432/db`), but not an image digest (`repo:tag@sha256:...`); `Basic` and 8 or more
  base64 characters; env names CREDS, JWT, SALT, SIGNING, COOKIE; `-p` followed by an item that is not a number,
  and `--password`, `--pass`, `--token`, `--basic`, `--auth` followed by any item; six known token shapes (a PEM
  private key header, GitHub, AWS access key, `sk-`, Slack, GitLab); any ConfigMap `binaryData` key.
  **Stated:** a literal that starts with `$` and capitals is still read as a reference (`$ECRETNAME`, like
  `$(NAME)` and `${NAME}`); the full list of what B does not see is in the tool's docstring.
- **I-3, fixed.** A's leaf names now hold the name rule's words plus pwd, dsn, creds, auth, jwt, salt, bearer,
  cookie, signing and passphrase, anywhere in the key. A map's credential name is carried to everything beneath it,
  and a list's to the fields of its map items. An integer leaf (never a boolean or float) under such a name is set
  to two distinct numeric sentinels of one digit count. A key that `--set` cannot address (`,` `=` `[` `]`) on the
  way to such a leaf is a gap. On the real chart, A sets 27 leaves per site (was 20); no integer leaf and no
  unaddressable key.
- **I-4, fixed.** Every rendered object of a kind that is not compared is a NOT-COMPARED-KIND row and a gap: exit 3,
  never 0, and the count is in the LEVEL WITH GAPS line. On the real chart that is four per site: the Ingress, two
  PersistentVolumeClaims, and the ServiceAccount minio-sa, which the review did not name. A declared difference
  about an object that is read on neither site is printed as a NOTE "is not checked".
- **N-1, stated.** Object keys are Kind/name with no namespace; the render-time duplicate check is in
  charts/test_gyatest_parity.py.
- **N-2, stated.** The headline run exits 1 for as long as the spec holds the STALE entry
  test-minio-memory-request. Exit 3 is tested with that entry dropped.
- **N-3, stated in part, fixed in part.** The fixtures are still the render, so "level" on what is read holds by
  construction, and exit 0 cannot be reached on this chart. The negative side of each detector is now pinned:
  tests assert what B and A must NOT flag (an image digest, `$(NAME)`, `-p 5432`, a 19-character `sk-`, a
  certificate header) beside what they must.
- **N-4, fixed.** `os.environ/NAME` (capitals, digits and `_`, then an end, a space, a quote or a comma) is a
  reference, not a literal.

Also changed, safe direction: `password=$abc` (lower case after `$`) is now a finding, and `AUTH_TYPE=basic` is
flagged by the `auth` word (an overmatch, pinned by a test).

### What this does NOT solve
- B is still names plus shapes. A credential that is a bare value with no name, URL, flag or known shape around it,
  prose that names one, a secret split across two strings, or a Basic token under 8 characters is read.
- An object read by mistake holds its values in memory; the print guard, not the detectors, keeps them off the
  screen.
- The fixtures are the render; only a run against the clusters, by Chris, shows what the sites hold.
