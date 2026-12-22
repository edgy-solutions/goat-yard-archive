# Cold review: Lane A1 parity_test_live.py, 077869c..6ebfe84

Lane A1 / session cold-review Q. All work was on copies in the reviewer's scratch folder; the worktree was not touched.
Baseline on the copy: tools/test_parity_test_live.py 31/31, charts/test_gyatest_parity.py 20/20.
Probes used planted values and scratch chart copies only. No value was printed by the tool in any probe; the false passes are about what ends up on the read list.

## Findings

### 1. IMPORTANT. Detector B does not read probes, lifecycle hooks or httpHeaders: a credential there is on the read list (false pass)
Probe: scratch chart copy, one block inserted after `imagePullPolicy` in templates/frontend-deployment.yaml (the ui Deployment, which is on the role), then `read_plan(chart, "live")`:
- `readinessProbe.exec.command: ["curl","-u","admin:PLANTED...","http://x"]`
- `livenessProbe.httpGet.httpHeaders: [{name: Authorization, value: Basic PLANTED...}]`
- `lifecycle.preStop.exec.command: ["sh","-c","mysql -pPLANTED..."]`
Observed: for all three, `Deployment/gya-frontend-ui` is NOT in unread and `gya-frontend-ui` IS in the live read list (control without the block: same, so the block changed nothing). A does not see it either, because the literal is not fed by a credential-named value.
Meaning: b_findings scans only `env`, `args` and `command` of containers and initContainers. The same literals in `args` are caught (test_w), so the docstring claim "a credential-shaped flag ... in container or initContainer args or command" is true, but "Any rendered object that shows a credential in plain view must be unread" is not. The operator sees a clean object and a `get` is issued.
Fix: walk every string in the container and pod spec (all of `c`, not just env/args/command), and run the same flag and value-shape tests on it; for httpHeaders test the header `name` with CRED_NAME_RE plus `Authorization`. Add a test per field.

### 2. IMPORTANT. Detector B's password-assignment shape is missed when the word is part of a larger name (DB_PASSWORD=x, client_secret: x, secret_key=, access_token=, AWS_SECRET_ACCESS_KEY=, dbpassword=)
Probe (direct call to `b_findings`, planted value):
- ConfigMap `data: {a.env: "DB_PASSWORD=PLANTED"}` -> no finding
- ConfigMap `data: {a: "MINIO_ROOT_PASSWORD: PLANTED"}` -> no finding
- ConfigMap `data: {a: "client_secret: PLANTED"}` -> no finding
- Deployment `args: ["sh","-c","DB_PASSWORD=PLANTED run"]` -> no finding
- env `OPTS=-DdbPassword=PLANTED` -> no finding
Control: `password: PLANTED` and `PASSWORD=PLANTED` -> found.
Cause: PW_ASSIGN_RE starts with `\b`; an underscore or a letter before the word is not a word boundary, so only a bare `password` or `token` word matches. A config file in a ConfigMap, or a shell line in args, with an ordinary prefixed name (the usual form) is read.
Meaning: the ConfigMap data-value scan and the arg scan give a clean row for the most common credential line shape.
Fix: drop the leading `\b` (use `(?<![A-Za-z])` is not enough either; use `[A-Za-z0-9_.-]*` before the word) or reuse CRED_NAME_RE for the name side of `NAME[:=]value`: `\b[\w.-]*(pass|pwd|secret|token|key|credential|auth)[\w.-]*\s*[:=]\s*<not a reference>\S`. Add the cases above to test_w.

### 3. IMPORTANT. Detector B misses a JSON-quoted assignment and `--user` / `--user=` flags
Probe (direct call): ConfigMap value `{"password": "PLANTED"}` -> no finding (the quote between the word and the colon breaks `\s*[:=]`). Args `["--user","a:PLANTED"]` and `["--user=a:PLANTED"]` -> no finding (CRED_FLAG_RE has no `user`; CRED_SHORT_RE covers only `-u`). `curl --user` is the long form of the `-u` the docstring says it covers.
Meaning: JSON config in a ConfigMap and curl long-form basic auth are read. Fix: allow `["']?` between the name and the separator; add `--user` followed by an item with `:` and `--user=x:y`.

### 4. IMPORTANT (chart-conditional). Detector A is blind to any transform that does not keep the sentinel as a substring
Probe: scratch ui env `FOO_CONF` fed by `.Values.foo.password` through a filter, then `_a_keys(LIVE)`:
- plain -> flagged (control)
- `| b64enc` -> NOT flagged
- `| sha256sum` -> NOT flagged
- `| trunc 8` -> NOT flagged
- `| replace "PARITY" ""` -> NOT flagged
(`| upper` is flagged only because the sentinel is already upper case.)
Meaning: a credential-named value that reaches a non-Secret object base64-encoded (for example into a ConfigMap, or an env value) is read. The current chart does b64enc only inside secret.yaml (a Secret, skipped by design), so today this is latent. The docstring says A "sees where a credential-named value flows"; it does not say it cannot see through a filter, and the "stated limits" given for this review do not include it.
Fix: also probe with the encoded forms of each sentinel (b64enc of the sentinel, and its first 8 characters), or state the limit in the docstring.

### 5. NIT. Tests that pass for the wrong reason (mutants that survive 31/31)
Each was applied to a copy of tools/parity_test_live.py and the whole file run:
- `drift_ignored`: in `run()`, `exit_code(undeclared, missing, stale, drift, ...)` -> `exit_code(undeclared, missing, stale, 0, ...)`: 31/31 passed. A run with drift and no other difference could exit 0 or 3 and no test would notice (test_c checks the DRIFT rows, not the code).
- `missing_ignored`: same line, `missing` -> `0`: 31/31 passed. A MISSING object exiting 3 or 0 is untested end to end.
- `changed_not_unplaced`: `unplaced = [c for c in lchanged + tchanged if c.endswith(UNPLACED)]` -> `unplaced = []`: 31/31 passed. test_zd calls `exit_code` by hand with `len(hits)`, so the real wiring in `run()` (the thing that makes an unplaced list leaf exit 3) has no test. A real chart that produced an unplaced leaf and nothing else unread would print the NOTE and exit 0 under this mutant.
- `sentinelfail_swallow`: `raise ReadFault(...)` for a failing sentinel render -> `continue`: 31/31 passed. Nothing tests that an unrenderable sentinel is a fault (exit 2). With the mutant, the detector silently skips that leaf: a false pass path.
- `secret_kind_skip_off` (remove `d["kind"] != "Secret"`) also passes, but this one is equivalent: Secrets are not in `ns_of`, so the hit is never used.
Caught as designed (test fails): A off, B off, exit-3 off, R off, unplaced check off, classify-all-missing, value_shown always true, crash->1, fault->1, timeout->None, secret and cloudflared refusal removed, strip_secret_refs no-op, short-flag off, userinfo off, safe_word off, N off, kubectl text echoed, status-subresource filter off, role cap off, initContainers off, paired-USER off, non-JSON -> None.
Fix: add run()-level tests for drift-only (exit 1), missing-only (exit 1), unplaced-leaf-only (exit 3), and a sentinel render that `fail`s (exit 2).

### 6. NIT. A non-list leaf whose sentinel changes which objects render is only a NOTE, exit stays 0
In `detect_a`, `keys != plain` appends to `changed`; only entries ending in UNPLACED reach the exit code. The NOTE line prints, but a run that otherwise reads everything exits 0. An object that exists only under that value (not in the plain render) is not read anyway, so this is not a credential leak; it is a gap the exit code does not count. Fix: count them as gaps (exit 3) or say in the docstring that they are not gaps.

### 7. NIT. NotFound wins over Forbidden when both words appear
`_classify("Error from server (Forbidden): configmaps \"NotFoundCfg\" is forbidden ...")` returns "missing" (the error text names an object containing the word). A Forbidden would then print as MISSING and exit 1 rather than 2. Also `namespaces "x" not found` (a wrong namespace or a test site not deployed) is MISSING, exit 1, not a fault. Fix: test `Forbidden` first, and match `(NotFound)` with the parentheses; consider treating a namespace NotFound as a fault.

### 8. NIT. Paths come from the cluster object and are printed
`show()` hides values, but the row path (env name, ConfigMap data key, label key) is printed from the live object. A hand-added key whose NAME is a credential would print. Contrived; the stated limit covers hand-edits for values. Fix: print a path only if it is made of the same safe-word pattern as `_safe_word`.

### 9. NIT. Role file with no matching Role, or an empty render, exits 3 or 0 with nothing read
A role file holding only a ClusterRole loads as {} and every object becomes R (exit 3, "n unread"); that is correct, but the line does not say that zero objects were read. If the render produced no compared kind at all the run would exit 0 on nothing. Fix: exit 2 when the planned read count is 0.

## Checked OK
- Exit codes: exit_code mapping; fault (Forbidden, non-JSON, hang, crash line, spec fails to load) all exit 2 and print a fixed class only; killing each of crash/fault/timeout mapping makes a test fail.
- kubectl text never echoed (mutant echoing stderr fails test_g and test_y); no value printed in any probe above.
- Secret and cloudflared refusal in build_argv; allow-list of four resources; every argv carries --context and -n.
- Role cap: removing it makes a test fail; the role file loader raises a fault on an unknown group/resource or a rule without resourceNames (a Secret rule is a fault, not a pass).
- RBAC file: get only, by name, no secret, no list, no pods; the diff adds only comments.
- A: Secret references (secretKeyRef, secretRef, volume secrets, imagePullSecrets) are stripped; the no-op mutant fails test_t. List-leaf sentinels are set by index path; an unplaced one is reported (the exit wiring is finding 5).
- B: env name shapes, USER beside a password name, `-u`, `-pSECRET`, userinfo, Bearer, initContainers, references ($(X), ${X}, $X) not flagged, AUTH_TYPE and -p8080 not flagged.
- Drift: manager and operation words are printed only if name-shaped; the status-subresource filter is tested.
- value_shown is anchored; "always true" mutant fails.

## Disposition (Lane A1, 2026-12-22 10:44 CST)

Recorded with the commit that answers it. The fixes were made by an implementer helper from a written spec. I
reviewed its diff line by line, then added the annotation and label reading and the narrower role myself. Every run
was offline. tools/test_parity_test_live.py: 44/44 (was 31). charts/test_gyatest_parity.py: 20/20. The old tool
beside the new tests passes 30 of the implementer's 42. Each wiring mutant the reviewer listed, and one per new
rule, fails its named test. The unmutated tool passes. My two additions were proved the same way. With the
annotation and label walk off, or the pod template's off, the new annotations test fails. With the MinIO
ConfigMap put back in the role, the new role test fails.

- **1, fixed.** Detector B walks every field of containers, initContainers and ephemeralContainers: probes,
  lifecycle hooks, httpHeaders, workingDir and env `valueFrom`. It reads the rest of the pod spec by value shape.
  The object's own annotations and labels, and the pod template's, are read by value shape too. A name/value
  pair (an httpHeader) is read by its name as env is.
- **2, fixed.** The assignment shape matches the word inside a larger name (`DB_PASSWORD=`, `client_secret:`,
  `access_token=` and the like). An optional quote may precede the separator. The leading `[\w.-]*` the reviewer
  proposed is left out: for a search it matches the same strings, and it is quadratic on a long ConfigMap value.
- **3, fixed.** A JSON-quoted assignment, `--user=a:b` and `--user a:b` are flagged.
- **4, fixed.** Detector A renders each leaf twice, with two sentinels of equal length. An object is a hit if it
  carries the first sentinel, if it differs between the two renders, or if it renders for one value only. So
  b64enc, sha256sum, trunc and replace are seen. The one exception is a pod-template `checksum/*` annotation
  whose value is 64 lowercase hex, and the docstring says so.
- **5, fixed.** There are now run()-level tests for drift only (exit 1), missing only (exit 1), an unplaced leaf
  only (exit 3) and a sentinel render that fails (exit 2). Each of the reviewer's four surviving mutants now fails
  one of them.
- **6, fixed.** A leaf whose sentinel changes which objects render is counted as a gap (exit 3), and the LEVEL WITH
  GAPS line names it. The current chart has none on either site.
- **7, fixed.** `(Forbidden)` is a fault first. `(NotFound)` on a namespace is a fault, not MISSING.
- **8, fixed.** A diff path is printed only if every part is a safe word. Otherwise it is withheld. Detector B's
  finding paths are used only to decide read or unread and are never printed.
- **9, fixed.** A site that plans zero reads is a fault (exit 2).

**One object moved from read to unread, on both sites:** ConfigMap/gya-frontend-minio, by detector B, at two
script keys of the MinIO subchart. By hand, this is a false positive. The matched assignment sets a file path, not
a key. I keep it unread, which is the safe direction, and I have removed it from the parity role. The role now
names only objects the tool reads on live. A new test asserts that, so the role cannot again grant a get the tool
never makes. Counts on the committed chart: live 10 read, 6 unread; test 10 read, 5 unread. Before this change
both sites read 11.

**What this does NOT solve.** Detectors A and B are still shape readers. A credential whose name and value
both look ordinary, in an object the chart renders the same either way, is read. The MinIO ConfigMap is now not
compared at all. A difference in it between test and live will not be seen until the detector can tell a path
from a key. Nothing here has run against a cluster. The role is not applied. That is Chris's step (ruling
20261222a).
