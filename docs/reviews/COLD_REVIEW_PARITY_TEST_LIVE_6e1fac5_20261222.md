Lane A1 / reviewer AA

# Cold review of 6e1fac5 (tools/parity_test_live.py and its test)

Method: scratch copy of the commit's archive (the reviewer's scratch folder), baselines reproduced first: 52/52 and 20/20.
Probes call b_findings, credential_leaf_info, the regexes and show/_safe_path directly with made-up values (FAKEPLANT123;
token shapes built by concatenation). 24 mutants of parity_test_live.py were run against the 52-test suite (4 at a time).
Offline only, no kubectl, no cluster, no network, worktree untouched.

## Findings

### F1 (IMPORTANT, detector miss): space-form flags for jwt, cookie, creds, dsn, salt, bearer, signing
CRED_FLAG_RE and _CRED_NEXT_ITEMS know only pass|pwd|secret|token|key|credential|auth|basic. A's LEAF_RE and
_PW_WORDS also know jwt, cookie, creds, dsn, salt, bearer, signing. The `=` form is caught (PW_ASSIGN), the space
form is not.
Probe (b_findings, a Deployment):
- args ["--dsn", V], ["--jwt", V], ["--creds", V]: MISS.
- args ["sh","-c","run --dsn V"], ["sh","-c","run --jwt V"]: MISS.
- the same flags as `--dsn=V`, `--salt=V`, `--cookie=V`, `--creds=V`: FLAG.
Consequence: a Deployment whose args carry such a credential is read (planned, fetched, projected). The value stays
hidden in output, but the "no credential-bearing object is ever read" claim fails for this shape.
Fix: use one word list for CRED_FLAG_RE, _CRED_NEXT_ITEMS and _PW_WORDS.

### F2 (IMPORTANT, test fault): the numeric sentinel for integer leaves is not pinned
Mutant m06 replaces `str(INT_SENTINELS[j] + n) if is_int else ...` with the string sentinel for every leaf.
Result: 52/52 pass. test_zx uses `.Values.bar.authPin | quote`, where the string sentinel shows up directly, so it
cannot tell the two apart.
Consequence probe (a scratch chart with `data.k: {{ add .Values.bar.authPin 1 | quote }}`, authPin: 12345678):
- clean commit: A marks the extra ConfigMap unread.
- m06: A does NOT mark it (a string sentinel gives `add` 0 on both renders, so the renders are equal).
So a regression removing the numeric sentinel silently reopens an integer-through-arithmetic miss and no test fails.
Fix: add a template using `add`, `int` or `mul` to test_zx.

### F3 (NIT, detector miss): names with a whitespace separator
PW_ASSIGN needs `:` or `=` after the name. ConfigMap strings `requirepass V`, `masterauth V`, `password V` (netrc,
redis.conf) and `set $pw "V";` (nginx): MISS. A bare `password: V` or `requirepass=V`: FLAG.
Not in the chart today. Close to, but not within, the stated "bare value" limit, because a name is present.

### F4 (NIT, detector miss): credential-named keys of annotations and labels; env names the list lacks
- Annotations and labels get the value-shape test only. A key such as `x/api-key: V` or `x/token: V` on an object or a
  pod template: MISS (Service and Deployment probes). Env entries and ConfigMap data keys are checked by name, so this is
  inconsistent.
- CRED_NAME_RE lacks BEARER, LOGIN, PIN, OTP. Env `BEARER=V`, `OTP_SEED=V`, `LOGIN=u:V`: MISS. `AUTH_HEADER` also
  misses, because AUTH counts only as a first or last word (`(^|_)AUTH$`). Per the comment this is meant, but it differs
  from A's LEAF_RE, where `auth` counts anywhere.

### F5 (NIT, detector miss): JSON escaped inside a string
`{\"password\": \"V\"}` (backslash before the quote, as in JSON stored inside a JSON or YAML string): MISS. The name
run ends at the backslash. Plain JSON `{"password": "V"}`: FLAG.

### F6 (NIT, A coverage): leaves come from the parent values only
merged_values reads values.yaml and the site files, not the subchart's own defaults (minio 5.3.0 has
`users[0].secretKey: console123`, rootPassword "" and others). Such a default is never set by A.
Checked: `helm template` of the frontend values has no `console123` in a non-Secret object, so there is no reach
today; B is the backstop. A key containing a backslash is emitted as a --set path unescaped (probe: leaf
`my\key`, no gap row). I did not prove the helm behaviour; unproven, NIT.

### F7 (NIT, print): the printed path and value filters admit token-shaped text
- _safe_path allows `[A-Za-z0-9._:/\[\]-]`, so a cluster-only ConfigMap data key shaped like a token passes
  (probe: `.data.` plus a ghp_ shape: passes unchanged, TOKEN_SHAPE_RE matches it). Cluster keys are not the
  render, so B cannot have vetted them.
- show() prints an image value raw (probe: `u:FAKEPLANT123@r/i:1` printed as is). Env values and data values
  print only for FLAG_KEYS, so these are the only open ones.
Both need a credential placed in a key or image string on the cluster; unlikely, and a cheap fix: run the
_value_shape test on any printed value and on any path.

## Mutation result (test faults, item 5)
All of these were killed (at least one test failed or aborted): m01 URL user-only branch removed, m02 binaryData,
m03 os.environ/ reference, m04 flag-with-next-item list, m05 widened leaf names, m07 NOT-COMPARED not counted as a
gap, m08 NOTE line, m09 schemeless userinfo, m10 Basic, m11 names carried down, m12 unaddressable not in the gap sum,
m13 login branch, m14 glpat, m15 pod-template annotations, m16 ephemeralContainers, m17 URL with password branch,
m18 bare -p, m19 ConfigMap key rule, m20 authorization word, m21 NOT-COMPARED rows, m22 bare -u pair, m23 unplaced
list leaf, m24 unaddressable keys not reported. Only m06 survived (F2).
(m15, m19, m20, m22, m23 are killed by an AssertionError that aborts the run, as the memory note on raises in tests
predicts; the failure is still visible. m19 fails 4 tests.)

## Looked at and OK
- Timing: URL_USERINFO_RE, AUTH_WORD_RE, PW_ASSIGN_RE, CRED_FLAG_RE, CRED_SHORT_RE, TOKEN_SHAPE_RE,
  _schemeless_userinfo and _value_shape on 20k vs 80k repeats of 38 units (a, -, a:, a@, a=, a://, a:b@, " --a",
  "key=", "login:", "pass=pass=", "bearer ", "basic ", "-u ", "h://u:", ... ): all ratios about 4x for 4x the length
  (linear); the slowest, a 1 MB run of the PEM header start, takes 0.26 s.
- Regex behaviour matches the comments: references skipped in PW_ASSIGN (`$(x)`, `${X}`, `os.environ/NAME` with the
  boundary), empty values not matched, `password:\n  V` matched across the newline, `u:pw@h` after a quote or inside
  JSON matched, image digests `@sha256:` not matched, `-p 5432` not matched, `--oauth.token=V` matched via PW_ASSIGN.
- Exit codes: 1 outranks 3; the gap sum includes unread, not-compared, unplaced, moved and unaddressable; drift as a
  list is truthy; faults print fixed text and exit 2; a crash prints type and line only.
- Print: values print only for the anchored shapes in _SHOWN_RE, the FLAG_KEYS env and data keys; everything else
  prints (hidden). Manager names are filtered. kubectl text is never echoed. Row object keys come from the render.
- The A walk: lists of lists, None, big and negative ints are set; floats and booleans are skipped on purpose; scheduling
  keys are skipped; keys with `,` `=` `[` `]` become gap rows; `.` is escaped.
- Declared `differences` for an object that is read and has no actual diff give no row (same as before this commit;
  not new, not scored).

## Summary
Two IMPORTANT (F1 detector miss, F2 test fault), five NIT (F3 to F7).

No system Python was used: every run was the named .venv python with -B -E -s, and probes and mutant scripts were
written with the Write tool.

---

## Disposition (Lane A1, 2026-12-22 12:47 CST)

This disposition is recorded with the commit that answers the review. An implementer helper made the fixes from a written spec. In a second pass it applied the decisions below, which I took as owner of this PR. I reviewed both diffs. Every run was offline.

**Fix per finding**

- **F1 (IMPORTANT): fixed.**
  - There is now one list of credential words, `CRED_WORDS`. The flag rule `CRED_FLAG_RE`, the bare-flag test `_cred_next_item` (it replaces the fixed `_CRED_NEXT_ITEMS`) and the new line rule are built from it.
  - `LEAF_RE` and `_PW_WORDS` keep their own spelling because they are anchored differently. A test (`test_zzh`) pins the only words they miss: `basic` for `LEAF_RE`, and `bearer` and `basic` for `_PW_WORDS`. A comment by `CRED_WORDS` gives the reasons. A new word therefore has to be placed in both lists, or added to the stated misses.
- **F2 (IMPORTANT): fixed.** `test_zx` adds a template that does arithmetic on the integer leaf (`.Values.bar.authPin | add 1`). Mutant m06 (a string sentinel for every leaf) now fails it.
- **F3: fixed, with an overmatch.**
  - `WS_ASSIGN_RE` reads a line whose first word holds a credential word, followed by a value that is not a reference: `requirepass V`, `masterauth V`, netrc `password V`, `set $pwd "V";`.
  - The overmatch: prose that starts with such a word is a finding, so `Basic short` and `--token abc` are now findings too.
  - Does NOT solve: `set $pw "V"`, because `pw` is not a credential word.
- **F4: fixed (owner decision, round 8).**
  - Annotation and label KEYS are always checked by name.
  - Only the two exact strings `checksum/secret` and `checksum/secrets` are exempt (`META_KEY_EXEMPT`). A checksum's value is a hash, and B still walks it. A prefix or a case variant is not exempt, and a test pins this.
  - `CRED_NAME_RE` adds BEARER and LOGIN anywhere, and PIN and OTP as whole words. AUTH now counts as any underscore-separated word, except in a name that ENDS in AUTH_TYPE: that names a mode, not a credential. So `Deployment/gya-frontend-minio` (`MINIO_PROMETHEUS_AUTH_TYPE`) stays readable. `AUTH_TYPE_X`, `AUTH_HEADER`, `BASIC_AUTH` and `SECRET_AUTH_TYPE` still fire.
  - The read plan on the real chart is unchanged: 11 objects unread, 10 readable.
- **F5: fixed.** A quote escaped with a backslash (JSON inside a string) now ends the name. The value start is possessive, so the backslash cannot itself be taken as the value.
- **F6: fixed in part.**
  - (a) A backslash in a values key is now an unaddressable gap, never set.
  - (b) A subchart's own defaults are still not swept by A. This is stated in the docstring and in the "Does NOT see" list, and B is the backstop. On 6e1fac5 no subchart default reaches an object that is not a Secret.
- **F7: fixed.**
  - `_safe_path` withholds a path that has a credential's shape.
  - `show()` prints `(hidden: credential shape)` for a value on the shown list that has a credential's shape, such as an image string.

**Ruling 20261222c (Chris)**

`A_EXEMPT_LEAVES` holds exactly the paths `postgres.auth.user` and `postgres.auth.database`. They are matched by equality on the full dotted path, not by key name. Every run prints one NOTE line per release for each of them before the results, so the exemption is never silent. A key-name mutant and a suffix mutant each fail `test_zzg`. Does NOT solve: if either path later becomes a credential, only B sees it.

**Checks on the final tree**

- `tools/test_parity_test_live.py`: 60/60 (was 52). `charts/test_gyatest_parity.py`: 20/20.
- Guard-removal mutants:
  - The helper's mutants: one per finding, plus the round-8 decisions.
  - My own reruns: ten mutants, each failing at least one test. They are: AUTH_TYPE exception removed; AUTH_TYPE exception without its end anchor; checksum keys exempt by prefix; by case-fold; key check off; `pw` added to CRED_WORDS; A exemption by key name; by suffix; the NOTE line silenced; the line rule off.
  - Stated: the regex timing test's 1.0 s limit is not met under load. Three of those mutants, run four at a time, also failed it (1.02 to 1.14 s for a 200,000-character value). Each of the three also failed its own test. The unmutated suite, run alone, passes it.
  - The unmutated tool fails no test.
- Regex timing at 20k vs 80k repeats: ratios 3.9 to 4.2, so linear.
- no-saved-secrets on a copy holding only the changed files: rc 0.
- Whole credential-shaped literals: none in the added test lines. Made-up values use `FAKEPLANT123`, and token shapes are concatenated.
