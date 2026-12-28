Lane A1 / reviewer AK

# Cold review of d7c7dfd (tools/parity_test_live.py and its test)

Method: a scratch copy of d7c7dfd (git archive plus the subchart folder) in the reviewer's scratch folder; no worktree edit.
Baselines reproduced: tools/test_parity_test_live.py 67/67, charts/test_gyatest_parity.py 20/20 (under unshare -rn).
Probes used only the made-up value FAKEPLANT123; token shapes were built by concatenation. 55 mutants were run
against 26 string-level tests (the heavy-render ones included); the timing test test_zr was run on its own mutant.

Verdict: no finding blocks the commit. One IMPORTANT (A is blind to the whole-token words), the rest NIT.

## Findings

### AK-1 IMPORTANT, detector miss: A does not sweep a values key named with a whole-token word
Probe: credential_leaf_info on {alerting: {slackWebhook, webhook, pw, pin, otp, psk, pat, totp, hmac, password}} returns
only alerting.hmac and alerting.password. The seven words are in CRED_NAME_RE, flags and LINE_CRED_RE but not in LEAF_RE
(test_zzh pins this as a "stated miss"). B then reads the render: probe2 `ConfigMap data "alert.yaml":
"slack_api_url: https://hooks.slack.com/services/T/B/<v>"` -> no finding (the name has no word, the URL has no userinfo);
`env ALERT_URL=<same url>` -> no finding. `webhook_url:` or env SLACK_WEBHOOK are caught.
Consequence: a chart that renders `.Values.alerting.webhook` (or `.pin`, `.psk`) under a neutral name has its object read.
A is the detector for exactly that renaming. A Slack webhook URL is a credential. The words in the module's
"Does NOT solve" text are names and flags; the A-side blindness is stated only in a comment and the test. Fix: add the
seven words to LEAF_RE as key-anchored whole tokens (an A overmatch costs one unread object, not a leak); or state it
in the module's Does NOT solve block and in the commit's list.

### AK-2 NIT, detector miss: `redis-cli -a V` across a backslash-newline continuation
Probe: `"redis-cli \\\n -a V"` and `"redis-cli \\\n  -h h \\\n  -a V"` as a ConfigMap value -> not a finding; the same on one
line, and `redis-cli -h h && \\\n redis-cli -a V`, -> finding. _redis_cli_a reads one line (matches its comment) but a
shell script in a ConfigMap wraps long commands. Same family, inside the stated limit: `valkey-cli`, `keydb-cli`,
`redis-benchmark` `-a V` (args list probe: all MISS). Consequence: the object is read with a Redis password in it.

### AK-3 NIT, detector miss: a literal default inside a `${...}` reference
Probe: `password=${X:-FAKEPLANT123}` -> not a finding (`${` is always a reference in _REF). `DB_PASSWORD=${DB_PASSWORD:-V}`
is caught only by accident (the second occurrence of the name reads `:-V` as a token). `${REDIS_PASSWORD:-changeme}` is a
common idiom. Related to the stated `$` + capitals limit but not the same: here the default is the literal.

### AK-4 NIT, test faults (a rule removed, tests still pass)
Mutants that survive all 26 tests (KILLED = a test fails):
- remove `(?<!"")` from LINE_CRED_RE: survives. remove `(?<!'')`: survives. Real effect: `{"password": ""}`,
  `password = "";`, `password: '';` are clean only because of those guards (probe4); without them they are findings.
  The comment names `password: ""` (end of string) but the guards only act when a token FOLLOWS the quotes.
- remove `(` from the separator class: survives. remove `,`: survives (`password(V)`, `password,V` unpinned).
- CRED_FLAG_RE without `.` in its name class: survives, but this is an equivalent mutant (LINE_CRED_RE and the dotted
  `_FLAG_NAME_RE` rule, which is pinned, still catch every dotted flag). The `.` in CRED_FLAG_RE is dead weight, not a hole.
- _safe_word without its TOKEN_SHAPE_RE term: survives, equivalent (_value_shape already contains TOKEN_SHAPE_RE).
All other mutants (49) were killed, among them: each of the seven _WHOLE_WORDS in both lists, hmac in each of its three
lists, the `#` skip, closing-tag guard, `re.M`, the _REF term, the other six separators, the Hadoop pair (off, no
empty-value guard, no reference guard), redis -a (off, no reference guard, no redis-cli condition), META_VALUE_RE
(none, `match`, uppercase, wrong length), META annotation-only condition, _safe_word without _value_shape,
A_EXEMPT as prefix / suffix / last-key / case-folded, and both NOTE removals. The lookbehind of LINE_CRED_RE is
killed only by test_zr (linear time), as it should be.

### AK-5 NIT, detector miss (documented structure): dict KEYS in the pod spec's non-container fields
Probe: `volumes[].csi.volumeAttributes: {password: V}` and `volumes[].flexVolume.options: {password: V}` -> no
finding; `StatefulSet.spec.volumeClaimTemplates[].metadata.annotations` with a userinfo URL -> no finding (not walked).
The walk of podSpec and ConfigMap is by value shape; only a {name,value} pair and annotation/label/ConfigMap KEYS are
name-checked. A reaches these only if the value comes from a credential-named values key. The docstring says "value
shape only" for these fields; no regression from d7c7dfd.

### AK-6 NIT, print fault (structure, not a value): _safe_word lets a trailing newline through
Probe: `_safe_word("abc\n")` returns "abc\n" (`$` matches before a final newline in _WORD_RE.match). The drift row then
breaks onto a second line. Pre-existing in _WORD_RE; AG-5 touched this function. Fix: fullmatch. Also (overmatch, harmless):
a legitimate manager name with `:` and a credential word (`keycloak:operator`) is withheld.

### AK-7 NIT, detector miss: Hadoop pair with an element between name and value
`<name>fs.s3a.secret.key</name>\n<description>x</description>\n<value>V</value>` and a `<!-- -->` between -> no finding.
The standard order is name, value, description, which is caught; the pair is two-line adjacent by design.

### AK-8 NIT, exemption scope: META_KEY_EXEMPT
Probe: `checksum/secret` and `checksum/secrets` with 64 lowercase hex are exempt on ANY object's annotations (a ConfigMap
too), and on a pod template; uppercase hex, 65 chars, a trailing newline, a label, `Checksum/secret`, `checksum/secret-x` are
all findings (good). The rule cannot tell a sha256 from a raw 256-bit hex key stored under that name. Its value is still
walked by B (no shape). Owner decision; stated here only so the NOTE-less exemption is on record.

## Checked and OK
- (7) Read plan, e33a362 vs d7c7dfd on the real chart (live and test): the plan, the unread map with its letters
  (AB / ABN / B / ...) and the changed list are byte-identical (diff of the JSON). Unread: gya-backend-config AB,
  gya-frontend-config AB, gya-frontend-minio B, gya-backend-postgres AB, litellm AB, cloudflared ABN (live only).
  The wider line rule made no object unread that was read before.
- (2) Linear time, run alone: 40 adversarial shapes at 20k and 80k characters (unbroken runs of words, separators,
  `<name>`, `redis-cli`, `-a`, whitespace then reference, many lines, comment lines) against _value_shape, LINE_CRED_RE,
  HADOOP_CRED_RE, _redis_cli_a, CRED_FLAG_RE, CRED_NAME_RE: worst 0.043 s at 20k, 0.130 s at 80k (about 3x for 4x).
  Comments match the rules checked: `#` skip, empty value clean, closing tag, whole-token separators, CRED/AUTH_TYPE.
- (3) exit_code and run() are unchanged by the commit; the NOTE is printed before the results and before any read; if
  A_EXEMPT_LEAVES path is not a credential leaf there is neither exemption nor NOTE (same function feeds both).
- (4) Paths and letters only leave read_plan; the only new print path is _safe_word, which withholds on a credential
  shape (AK-6 aside). No value was printed by any probe.
- (6) A_EXEMPT_LEAVES: exact full-path equality; case, escaped-dot, child-key and prefix forms are leaves of A (test
  and mutants agree). META_KEY_EXEMPT: two exact keys, annotation only, 64 lowercase hex, fullmatch.
- Old rules not lost: WS_ASSIGN_RE cases are a subset of LINE_CRED_RE cases (first-word names, tab/space separators).
- 109 string probes: the stated limits behave as stated; separators `\`, `;`, `/`, `@`, `?`, nbsp, CR are not
  separators (unreachable shapes, not realistic config syntax).

## Rules
One slip: I typed `python3 -V` once (output discarded, no script, nothing run through it) while checking the plan diff,
against the uv-only rule. Every probe, mutant and test ran under the named .venv python with -B -E -s. Nothing was
deleted anywhere (no rm); only my own scratch folders were created; no kubectl, cluster, network, Docker or model call;
the worktree and branches were not touched.

## Disposition (Lane A1, 2026-12-22 17:03 CST)

This disposition is recorded with the commit that answers the review. Implementer AO made the fixes from a written
spec. I reviewed its whole diff, reran the suite on the worktree and on a fresh copy of the 0.4.0 stack, and probed
the new rules myself. I added one change of my own (plural keys, under AK-1). Every run was offline.

**Fix per finding**

- **AK-1 (IMPORTANT): fixed.** `LEAF_RE` now holds the seven whole-token words (pw, psk, pat, pin, otp, totp,
  webhook) as whole tokens of a values KEY (`_LEAF_WHOLE`). A token boundary is the start or end of the key, a
  non-alphanumeric character, or a case change. `webhook`, `slackWebhook`, `webhook_url`, `webhookURL`, `adminPin`,
  `PIN`, `ADMIN_PIN`, `otpSeed` and `gitPat` are leaves. `spindle`, `pinned`, `spinDown`, `path`, `pattern`,
  `patch`, `upward`, `output`, `topology` and `SPIN` are not. Lane A1 added a plural with one `s` (`webhooks`,
  `slackWebhooks`, `PINS`, `gitPats`), since a `webhooks:` map is a usual values shape; `spins`, `paths`,
  `patches` and `outputs` stay clean. test_zzp holds both lists. It also renders a scratch chart in which
  `.Values.alerting.webhook` reaches a ConfigMap under `slack_api_url`: detector A marks the ConfigMap, and B alone
  cannot see it. Does NOT solve: a glued name with no case change (`adminpin`, `webhookurl`, `ADMINPINCODE`,
  `WEBHOOKURL`), and a capitals word with a lower-case plural (`OTPs`). The first is pinned in the test.
- **AK-2 (NIT): fixed.** A backslash-newline (or backslash, CR, newline) joins two lines before the `-a` scan, and
  the command names are `redis-cli`, `valkey-cli`, `keydb-cli` and `redis-benchmark`. The args-list rule
  (`_has_redis_cli`) takes the same four names; this goes beyond the spec, and Lane A1 accepts it. Does NOT solve: a
  command split any other way (a here-document, a variable that holds `-a`).
- **AK-3 (NIT): fixed.** `${NAME:-word}`, `${NAME-word}`, `${NAME:=word}`, `${NAME=word}`, `${NAME:+word}` and
  `${NAME+word}` with a non-empty word are tested as literals. An empty default and the error forms (`${NAME:?msg}`)
  stay references, and so do `${#X}`, `${!X}`, `${X%w}`, `${X#w}` and `${X/a/b}`. Overmatch accepted: `${X:-$Y}` is
  read as a literal (test_zzr).
- **AK-4 (NIT): fixed.** test_zzs pins the two doubled-quote lookbehinds and the `(` and `,` separators, each
  with its own assertion. The two equivalent mutants are stated in the code: the `.` in `CRED_FLAG_RE`'s name class
  (a dotted flag is still found by `LINE_CRED_RE` and the dotted-flag rule) and the `TOKEN_SHAPE_RE` term in
  `_safe_word` (`_value_shape` already holds it). The test runs the first one in-process and shows dotted flags are
  still found.
- **AK-5 (NIT): fixed.** The keys under any volume's `csi.volumeAttributes` and `flexVolume.options` are
  name-checked like an env name; a match is a finding, path only. A StatefulSet's
  `volumeClaimTemplates[].metadata` annotations and labels get the value shape and the key check, with no
  exemption (test_zzt). Does NOT solve: the keys of the pod spec's other free-form maps; their values still get the
  shape test.
- **AK-6 (NIT): fixed.** `_safe_word` uses `fullmatch`, so a manager name with a trailing newline is withheld
  (test_zzu).
- **AK-7 (NIT): fixed.** `HADOOP_CRED_RE` is replaced by `_hadoop_pair`, a single pass. It pairs a credential
  `<name>` with the next `<value>` of the same `<property>`, whatever sits between (a `<description>`, a comment,
  blank lines). At about 80k characters of adversarial input the worst case is 0.048 s (test_zzv asserts under 1 s).
  Does NOT solve: a `<value>` after a `</property>` or another `<name>`.
- **AK-8 (NIT): fixed as decided.** `META_KEY_EXEMPT` holds only on a pod template's annotations
  (`template.metadata.annotations` of a Deployment or StatefulSet). It no longer holds on an object's own
  `metadata.annotations` (test_zzw; test_zzn's ConfigMap line removed). Stated: the exemption cannot tell a sha256
  from a raw 64-hex key stored under those two exact names.

**Also in this commit (R11 of the 0.4.0 rehearsal).** Three tests failed on the stack only: test_o, test_zy and
test_zzg. Each assumed the chart on this branch:
- test_o did not expect the cloudflared PodDisruptionBudget that #15 renders with two tunnel copies. It now
  expects one not-compared-kind row for it on each site that renders it, and that row prints no field.
- test_zy took a Secret entry from the committed differences list, which on the stack has none (R2 moved
  DATABASE_URL to the api env path). It now adds one Secret entry to a scratch copy of the list and checks that it
  is named once.
- test_zzg's third part set postgres.auth.password, which #7's chart refuses to render. On that chart the check is
  now the refusal.
The tool itself is unchanged by this part.

**Checks (all offline, network namespace with no route)**
- The read plan (the JSON files, names, unread keys with their letters, the changed list and the not-compared list)
  is byte-identical before and after, for live and test, on the worktree chart and on the 0.4.0 stack chart. No
  object moved between read and unread.
- tools/test_parity_test_live.py: 75/75 on the worktree and 75/75 on a fresh copy of the stack, both after the
  plural change. test_s and test_e (no value printed) pass. charts/test_gyatest_parity.py: 20/20.
- Each item's code change, reverted alone on a scratch copy, is caught by its new test. That covers the three AK-2
  variants, the four AK-4 guards and the two AK-5 parts. The old tool (d7c7dfd) beside the new tests fails 11 of
  12. The plural change, reverted, drops `webhooks`, `PINS` and `gitPats` from the leaves, which test_zzp's list
  asserts.
- No new print; new findings are paths only.

**Rule slips (implementer AO, recorded):** one test run was started in a background call with a trailing `&` (one
run, it finished by itself), and one patch script was written with a heredoc instead of the Write tool (its output
was checked in the diff). Neither changed a result. No system Python was used and nothing was deleted.

**no-saved-secrets** on a copy of the changed files: rc 0 ("no saved Secret").
