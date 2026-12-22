# Cold review, commit 077869c (parity_test_live.py, parity-reader-rbac.yaml, test_parity_test_live.py)
Lane A1 cold reviewer. Work dir: the reviewer's scratch folder (w/ = copy; m/ = 16 mutants; probe*.py).
Baseline: tools/test_parity_test_live.py 20/20 offline (t1.log). charts/test_gyatest_parity.py 19/20 in my copy: the one FAIL
(test_app_env_is_read_only_where_the_list_says) reads backend/, which I did not copy; not attributed to the commit.
No cluster contact; only the tests' fake kubectl and a one-line fake kubectl in L/fk.

## IMPORTANT

### I-1. Detector A skips lists; a credential in a list value reaches a READ ConfigMap
credential_leaves() walks dicts only (docstring says lists are "walked or skipped": code never walks them).
Proof (probe4.py): with --set-string minio.users[0].accessKey/secretKey/policy on the live frontend render, the sentinel
lands in ConfigMap/gya-frontend-minio, which is on the read list AND in the RBAC role. credential_leaves() on that values
tree yields no minio.users path. Also litellm.ollamaNodes[0].url (a URL with userinfo) lands in ConfigMap/litellm-config,
also read-listed (probe3.py). Today minio.users is [] and no list holds a credential (probe2.py, paths only), so there is
no current leak; the safety claim holds only while that stays true, and nothing fails when it changes.
Fix: walk lists in credential_leaves (set `path[i].key`), or add a test that asserts no values list holds a credential-named leaf.

### I-2. Both detectors are name-regex only; ConfigMap VALUES and many shapes are never scanned
probe7.py, detect_b on synthetic renders: MISSED env DB_PWD, inline MINIO_ROOT_USER, DATABASE_URL with userinfo,
AUTHORIZATION, args `-u admin:pw`, `--header=Authorization: ...`, `-phunter2`, `sh -c "curl -u ..."`,
ConfigMap key `db_pwd`, and ConfigMap value `config.yaml: "password: hunter2"`. CAUGHT: --password=, --api-key.
A and B share the same word list (PASS|SECRET|TOKEN|KEY|CREDENTIAL), so "two independent detectors" is weaker than it reads.
litellm-config (free-text config.yaml) is on the read list; its values are never inspected. Partly hedged in the docstring
("a value name A does not match"), but "never reads an object whose render carries a credential in plain view" overclaims.
Today's render is clean (probe1.py: read-listed objects have no inline credential env; minio envs are valueFrom).
Fix: add a value scan on ConfigMap data (userinfo `://x:y@`, `password:`/`api_key:` lines), add PWD/AUTH/USER/DSN, short flags.

### I-3. Exit 0 does not mean "everything compared"
Exit 0 is returned with unread=N objects (tunnel, litellm, postgres, both configs, per site) and any UNCHECKABLE rows;
only SUMMARY shows the counts. Docstring "Exit: 0 level" and the task's "Exit 0 must mean level" are stronger than what is checked.
Not a fault-to-pass (faults exit 2), but a reader of $? alone gets "level" with the most config-heavy objects never read.
Fix: say so in the docstring Exit line, or exit a distinct code (e.g. 0 only when unread==0, else 3) / require --accept-unread.

## NIT

### N-1. A kubectl stderr line is echoed to stderr; docstring says ReadFault "never carries a payload"
probe6.py with a fake kubectl whose stderr is `error: exec plugin: token=PLANTEDTOKEN123 rejected`:
FAULT MSG: live/ns/configmaps/x: kubectl failed: error: exec plugin: token=PLANTEDTOKEN123 rejected
_first_line(err)[:200] is printed. test_g checks only SECOND-line leakage. Print only Forbidden/Unauthorized/other class.

### N-2. value_shown is substring/suffix based; a hostile path can open it
probe5.py: `.spec...env[X.resources.Y].value` -> True (env names may hold dots, ".resources." matches);
`.spec.selector.matchLabels.type`, `.spec.template.metadata.labels.app.type` -> True (endswith ".type"), so label values print.
Needs a hand-edit or odd name, and credential-shaped names are not reachable, but "printed only when its path is on an allow-list"
is looser than stated. Fix: match on full path shapes (regex over the env/containers/ports/resources forms).

### N-3. Unhandled exceptions exit 1, not 2, and can print a cluster value
main() catches only ReadFault. _when() on a malformed managedFields time:
`ValueError: time data 'garbage-time+0000' does not match format ...` (traceback, rc 1, value in the message, off allow-list).
build_argv ValueError, KeyError in classify, helm AssertionError (sentinel path is wrapped, plain render in read_plan is not) all traceback with rc 1.
Not a pass (rc 1), but exit 1 is documented as "undeclared difference". Catch Exception in main -> print type name only, rc 2.
Also subprocess.run has no timeout (a hung kubectl hangs, not passes).

### N-4. DRIFT rows print manager and operation strings straight from managedFields (free text, any client can set a field manager). Time is parsed, not printed raw only on the happy path.

### N-5. Test gap: initContainers branch of detect_b is untested
Mutant m09 (drop initContainers from detect_b) survives: 20/20 pass (m/m09_b_skips_init). The docstring claims B covers it.
No test of a credential in an initContainer env/args.

## OK-as-is
- RBAC resourceNames equal the live read plan exactly (probe1.py live plan vs yaml): frontend deployments api/minio/ui; configmaps
  gya-frontend-minio, litellm-config; services api/minio/minio-console/ui/litellm-service; backend service gya-backend-postgres.
  test_m asserts equality; test_i asserts get-only, no secrets/list/wildcard. kube-root-ca.crt excluded in both. Role has no list, pods, secrets, logs.
- build_argv is the only argv builder; refuses Secret/cloudflared case-insensitively and unknown resources; context and namespace always passed.
- Read faults are not passes: Forbidden/garbage/non-object/exec failure -> ReadFault rc 2; NotFound -> MISSING rc 1; spec load failure rc 2.
- Mutation proofs are live. 16 script mutants run (L/m/, results in L/mres.txt): all killed except m09:
  no-secret-refusal, no-cloudflared-refusal, secrets in RESOURCES, classify-all-missing, forbidden->missing, bad JSON->None,
  ReadFault->rc0, rc always 0, MISSING uncounted, drift off, value_shown all-True, detect_b empty, B skips args, B skips CM keys, A never hits
  each fail 1 to 9 tests.
- Anti-vacuity guards present: planted-value probe checks it exists in fixtures (test_e); want_n>10 argv count (test_h);
  sentinel-reach probe (test_s); EXPECTED_TEST_COUNT = 20 matches the 20 tests.
- test_e/test_s: planted value and sentinel text do not reach stdout/stderr (hidden path rows print "(hidden)").
- Current chart render: no inline credential env/arg/ConfigMap key in any read-listed object (probe1.py); read-listed minio ConfigMap
  holds scripts with credential WORDS but no values; minio Deployment env uses valueFrom.

---

## Disposition (Lane A1, round 5, on 9502308)

A helper wrote round 5 from this review; Lane A1 reviewed the diff, added three changes (marked *own*), and
ran both trees: tools/test_parity_test_live.py 31/31 and charts/test_gyatest_parity.py 20/20, on this branch
and on the 0.4.0 stack copy.

- **I-1, fixed.** `credential_leaves` walks lists and sets a list leaf by index path (`key[0].leaf`); test v.
  *own:* helm's `--set` on `key[i].leaf` replaces the whole list, so in that sentinel render the item's other
  fields are absent and a template that needs them may not emit the sentinel. A list leaf whose sentinel lands
  in no rendered object is reported and counted as a gap (exit 3), never a pass; test zd builds that case and
  shows it. Today no credential-named leaf sits in a list (12 leaves per frontend release, 8 per backend, no
  list path).
- **I-2, fixed.** B reads more names (PWD, DSN, AUTHORIZATION, AUTH as the last word of a name; a USER name
  beside a password-shaped name), short flags (`-u user:pw`, `-p<text>`), initContainers, and value shapes in
  env values, args and ConfigMap data values (userinfo in a URL, Authorization or Bearer, `password=` or
  `password:` text). A finding is a path, never a value; tests w and zc. The docstring now says what A and B
  each read, not "two independent detectors". *own:* DSN added.
  Stated: a value that is a reference (`$(NAME)` or `$(command)`, `${NAME}`, `$NAME` in capitals) is not
  tested as a literal, so a literal credential of exactly that shape is missed (*own:* narrowed from "anything
  that starts with `$`"; a lower-case `$word` or `$!x` is tested). A skips the scheduling keys tolerations,
  affinity, nodeSelector and topologySpreadConstraints (a toleration has a `key`).
  Effect on the stack: the backend Postgres Deployment is now unread by B (an inline POSTGRES_USER beside a
  password name), so no committed object is R; test u still proves the role cap.
- **I-3, fixed.** Exit 0 only when every planned object was read and nothing differs; exit 3 with
  "LEVEL WITH GAPS: n unread, m uncheckable, k list leaves unplaced" when nothing differs in what was read but
  gaps exist; exit 1 outranks it; test x.
- **N-1, fixed.** A kubectl error prints its exit code and a fixed class (Forbidden or other), never its text;
  tests y and g.
- **N-2, fixed.** `value_shown` matches anchored whole-path shapes; test z.
- **N-3, fixed.** Any crash exits 2 printing the exception type and line only; kubectl has a 60 s timeout
  (exit 2); `sys.excepthook` exits 2; test za.
- **N-4, fixed.** A DRIFT manager or operation prints only if it looks like a name, otherwise
  "<manager name withheld>"; the time prints normalised; test zb.
- **N-5, fixed.** A credential in an initContainer's env, args and URL; test zc.

Mutation proofs: the helper's ten mutants (one per fix) each fail that fix's test on the final code, two of
them also the new test zd; Lane A1's three (unplaced list leaf not counted, `$` rule widened back, DSN
removed) each fail only their test.

