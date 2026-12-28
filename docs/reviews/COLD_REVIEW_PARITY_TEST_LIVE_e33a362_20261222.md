Lane A1 / reviewer AG

# Cold review of e33a362 (tools/parity_test_live.py and its test)

Baselines (in the reviewer's scratch folder, a git-archive copy of e33a362): charts test 20/20. Tool test 59/60: only
test_zr failed, on its 1.0 s timing line (1.04 s) while another lane job loaded the machine; that is the stated
load limit. Timed alone, `_value_shape` runs at about 1.3 microseconds per character and doubles when n doubles.
Probes call b_findings / _value_shape on made-up objects (value FAKEPLANT123). Mutants are copies of the tool with
one rule changed, run against the real test functions.

## Findings

### AG-1 IMPORTANT, DETECTOR MISS: a whitespace-separated name and value that is not at a line start, and XML element form
Probe: each object below went through b_findings; every one returned [] (would be read).
- ConfigMap init SQL `CREATE USER app WITH PASSWORD 'V';`, `ALTER ROLE app PASSWORD 'V'`
- container arg `sh -c "echo requirepass V >> /etc/redis.conf"`, `mysqladmin -u root password V`,
  `sentinel auth-pass mymaster V`, `export requirepass V`, one-line netrc `machine h login u password V`
- nginx ConfigMap line `proxy_set_header X-Api-Key V;`
- XML: `<password>V</password>`, and the Hadoop pair `<name>fs.s3a.secret.key</name>` newline `<value>V</value>`
Cause: PW_ASSIGN_RE needs `:` or `=`; WS_ASSIGN_RE is anchored at a line start and its first word must hold the
word. The commit's docstring names "a line of prose that starts with no credential word", but not these shapes,
which are ordinary config (a Postgres init script is the nearest one to this chart).
Consequence: such a ConfigMap or arg is read. Fix: a PASSWORD/IDENTIFIED BY/`<password>` rule, or unread any
ConfigMap whose line holds a CRED word followed by a quote or a bare token.

### AG-2 IMPORTANT, DETECTOR MISS: the new key check and the name rules use only `_` as a word separator
Probe (b_findings on Service, Deployment, ConfigMap): annotation keys `example.com/auth`, `x-auth`, `a.auth`,
`example.com/basic-auth`, `example.com/otp`, `example.com/pin`, `example.com/creds`; template annotation `x/auth`;
ConfigMap data keys `redis.auth`, `app.pin`, `app-otp`; httpHeaders names `X-Auth`, `X-Otp`, `X-Pin`; env name
`SERVICE-AUTH`: all returned [] (MISSED). `example.com/login` and `x-db-password` fire (substring words).
Cause: `(^|_)AUTH...(_|$)`, `(^|_)PIN(_|$)`, `(^|_)OTP(_|$)`, `(^|_)CREDS?(_|$)` do not accept `-`, `.`, `/`, which
are the separators of annotation and label keys, header names and file-like data keys. F4a applies CRED_NAME_RE
to exactly those keys. test_zu tests only underscore names; test_zzc tests `bearer`, `db-password`, `api-token`, and the
bare key `auth` (end of string), so no test sees it.
Consequence: the five words added in this commit never fire on a hyphen, dot or slash key; a value without a shape is read.
Fix: use `(^|[^A-Za-z0-9])` and `([^A-Za-z0-9]|$)` in place of `_` (keep the AUTH_TYPE exemption on the same class).

### AG-3 IMPORTANT, DETECTOR MISS: a dotted credential flag as a separate item, and one-letter flags
Probe: args `["--spring.datasource.password", V]`, `["--tls.key", V]`: [] (MISSED). Same flag inside one string
`run --tls.key V`: _value_shape False. With `=` (`--tls.key=V`) it fires through PW_ASSIGN_RE.
Cause: _FLAG_NAME_RE `--?[\w-]++` and CRED_FLAG_RE `[\w-]*+(=|\s|$)` exclude `.`. The commit's comment says the
bare-flag test is "the rule CRED_FLAG_RE uses", and it is, including this gap. Also NIT: `redis-cli -a V ping` (list
items or one string) is [] (only -u, --user, -p are short-flag rules).
Consequence: Spring/Java style flags carry a literal password past both detectors.

### AG-4 NIT, DETECTOR MISS: abbreviations with no CRED word
Probe: env `PW`, `GITHUB_PAT`, `HMAC`, `PRIVATE`, `TOTP_SEED` (not a whole word OTP), `OTPSEED`, `PINCODE`; flag `--pw`, `--psk`;
env `WEBHOOK_URL` = `https://hooks.example.com/services/T0/B0/V` (a webhook URL is a bearer secret; no userinfo): all [].
Only `set $pw "V"` is a stated limit; these are the same class for names. `-a`, `PAT`, `PW`, `PSK` are the commonest.

### AG-5 NIT, PRINT FAULT: drift manager name is not shape-checked
Probe: managedFields with manager `ghp_` + 36 letters, later than helm's write; drift_rows returned the row and
run() prints `manager=<that string>`. _safe_word accepts `[A-Za-z0-9._:-]{1,64}`, so a token shape (a CI client
that uses its token as field manager) is printed. F7 added the shape test to paths and show(), not to _safe_word.
Fix: also refuse when TOKEN_SHAPE_RE or _value_shape matches.

### AG-6 NIT, EXEMPTION FAULT: META_KEY_EXEMPT is exact in the key but not in value, kind or part
Probe: ConfigMap with annotation `checksum/secret: V`, Service label `checksum/secret: V`: b_findings [].
Exemption holds for any object kind, for labels as well as annotations, and for any value; _comparable (A) requires
64 lowercase hex for the same key. Case variants (`checksum/Secret`), prefix, suffix and a `checksum/secrets-db` key
all fire (mutants keyexempt_prefix and keyexempt_lower are killed by test_zzc). Consequence: a literal credential
under that key is not seen by B's key rule (A still sees one that comes from a values leaf). Fix: exempt only when the
value matches `^[0-9a-f]{64}$`.

### AG-7 NIT, TEST FAULT: a case-fold of A_EXEMPT_LEAVES passes test_zzg
Mutant exempt_lower (`leaf.lower() in A_EXEMPT_LEAVES`): test_zzg PASSED (63 s). The code is exact; the test cases (i-v)
do not include `Postgres.Auth.User` or an escaped-dot key, so a later widening to case-fold or dotted-key forms is
not pinned. Probe on credential_leaf_info: `postgres\.auth\.user`, `postgres.auth\.user`, `Postgres.Auth.User`,
`postgres.auth.user[0]`, `postgres[0].auth.user`, `postgres.auth.user.x` are not in the exempt set (exempt now: exact only).

### AG-8 NIT, REGEX OVERMATCH (safe direction): WS_ASSIGN_RE reads ordinary nginx directives
Probe: `proxy_cache_key "$scheme$host$request_uri";`, `auth_basic off;`, `ssl_session_ticket_key /etc/x/ticket.key;`
all give _value_shape True (first word holds key/auth, next token is not a reference). The comment says prose goes this
way; the same happens for real config. Consequence: a ConfigMap with such a line is unread (gap, exit 3), never read.

## Mutants run (rule removed or widened; test that must fail)
Killed: flagword_old, nextitem_old (zza); ws_off, ws_anchor_off (zzb); keycheck_off, keyexempt_prefix, keyexempt_lower,
no_bearer (zzc/zu); no_login, no_pin, no_otp, auth_old, auth_type_wide (zu); esc_old (zzd); bs_off (zze; zw alone
passes it, zze needed); safepath_shape_off, show_shape_off (zzf); seg_pw_words_add (zzh); exempt_prefix,
exempt_suffix, exempt_name_only, note_off, note_after, note_one_release (zzg); odd_not_gap (zw); pw_assign_login_off (zr).
Survived: exempt_lower (AG-7).

## Found OK
- A_EXEMPT_LEAVES: exact string equality on the full dotted path; dotted/escaped keys, list index, dict under the key,
  case variants, other roots are NOT exempt (probe above). An int or null user leaf is exempt (same exact path); a bool
  or float is not a leaf and not set anyway. NOTE is printed before DIFFERENCES for every release, per path; mutants that
  drop it, move it, or print for one release fail zzg. No code path reads the exemption elsewhere.
- Exit codes: `odd` keys count in the gap total and give 3 (mutant killed); exit 1 outranks 3; no new fault found.
- PW_ASSIGN_RE escaped quotes: `{\"password\": \"V\"}`, `{\'token\'=\'V\'}` fire; empty and reference values stay clean.
  (A double-escaped `\\\"password\\\"` is not read; not realistic chart content.)
- CRED_FLAG_RE: underscores, hyphens, case, `-pw`, `--db-pwd`, `--apikey`, `--secretkey`, `--private-key-pass` fire.
- Timing (run alone, n=100k and 200k, 45 adversarial shapes x 9 entry points including WS_ASSIGN_RE, CRED_FLAG_RE,
  PW_ASSIGN_RE, _cred_next_item, CRED_NAME_RE, _safe_path, show): all linear; ratios on doubling near 2 (bsq, `--k`, login
  rechecked to 800k). test_zr's adversary list has no new-rule shape (`requirepass x\n`*n, `key`+spaces); not a fault.
- Printed values: diff cells go through value_shown allow-list and the new shape test; path cells through _safe_path;
  b_findings output (which holds annotation keys) is never printed, only the set of object names. NOTE lines print only
  committed constants.
- Key checks hold: `AUTH_TYPE`, `x_auth_type`, `MINIO_PROMETHEUS_AUTH_TYPE` clean; `AUTH_TYPE_X`, `SECRET_AUTH_TYPE`, `AUTH_HEADER` fire;
  `SPIN`, `PINNED`, `AUTHOR` clean; `PIN`, `DB_PIN` fire.

No system Python was used (only the repo .venv python, via unshare) and nothing was deleted outside my throwaway folders.


## Disposition (Lane A1, 2026-12-22T21:29Z)

This disposition is recorded with the commit that answers the review. Implementer AI made the fixes from a written
spec; I reviewed its whole diff and reran its checks and mutants on my own copy. Every run was offline.

**Fix per finding**

- **AG-1 (IMPORTANT): fixed, with a wider overmatch.**
  - `WS_ASSIGN_RE` (a credential word as the first word of a line) is replaced by `LINE_CRED_RE`: a credential word
    anywhere in a line, the rest of its name, a run of separators (space, tab, `:`, `=`, `>`, a quote, `(`, `,`), then
    a token that is not a reference. A line that starts with `#` is skipped.
  - `HADOOP_CRED_RE` reads the `<name>...</name>` then `<value>...</value>` pair, whose lines hold no name and token
    together.
  - Every shape in the review is now a finding: `CREATE USER ... PASSWORD 'V'`, `ALTER ROLE`, `echo requirepass V`,
    `mysqladmin ... password V`, `sentinel auth-pass mymaster V`, `export requirepass V`, a one-line netrc,
    `proxy_set_header X-Api-Key V;`, `<password>V</password>` and the Hadoop pair (test_zzi).
  - Overmatch, stated: prose with a credential word followed by any token is a finding, so "the password is V" and
    "my login is bob and the secret is V" moved from the stated limits to the stated overmatches.
  - Does NOT solve: a value on the line after its name with no `:` or `=`; a name with no credential word at all
    (`set $upw "V"`).
- **AG-2 (IMPORTANT): fixed.** AUTH, CRED and CREDS, PIN, OTP and the new whole-token words take any
  non-alphanumeric separator, not only `_`. The AUTH_TYPE exemption uses the same class. Every key, header and name
  in the review is now a finding; `SPIN`, `PINNED`, `AUTHOR`, `PATH`, `x-auth-type` and `auth.type` stay clean
  (test_zzj).
- **AG-3 (IMPORTANT): fixed.** `.` is a name character in `CRED_FLAG_RE` and `_FLAG_NAME_RE`, so
  `--spring.datasource.password V` and `--tls.key V` are findings, as items or inside one string.
  `--web.config.file` and `--storage.tsdb.path` stay clean. `redis-cli -a V`: in a list, the item after `-a` is a
  finding when the list holds an item whose basename is `redis-cli` and the item is not a reference; in a string,
  per line after `redis-cli` (test_zzk). Does NOT solve: `-a` for any other program.
- **AG-4 (NIT): fixed in part.** `pw`, `psk`, `pat`, `pin`, `otp`, `totp` and `webhook` are whole-token words for
  names, flags and lines (`_WHOLE_WORDS`); `hmac` is added to `CRED_WORDS`, `LEAF_RE` and `_PW_WORDS`. test_zzh pins
  that the whole-token words are in none of the three word lists. Does NOT solve: a word glued to another
  (`OTPSEED`, `PINCODE`), a camelCase name (`authPin`) and `PRIVATE` alone; these are stated, and the first and
  last are pinned (test_zzl).
- **AG-5 (NIT): fixed.** `_safe_word` also withholds a manager name with a token shape or a credential value shape.
  An offline end-to-end run with a `ghp_`-shaped manager prints `<manager name withheld>` (test_zzm).
- **AG-6 (NIT): fixed.** `checksum/secret` and `checksum/secrets` are exempt only as annotation keys whose value is
  exactly 64 lowercase hex characters. A label under that key, a credential-looking value, 63 or 65 characters,
  upper case, a trailing newline or a non-string value is a finding (test_zzn).
- **AG-7 (NIT): fixed in the test.** test_zzg now pins `Postgres.Auth.User`, `postgres.auth.USER`, the dotted-key
  spelling and `postgres.auth.user.x`, both as leaf paths and through a rendered chart. The case-fold mutant now
  fails test_zzg. The tool was already exact; it is unchanged here.
- **AG-8 (NIT, safe direction): stated.** The three nginx lines are findings (the object is unread, never read).
  The statement sits next to `LINE_CRED_RE`, and test_zzo checks that it is there.

**Checks on the final tree**

- `tools/test_parity_test_live.py`: 67/67 (EXPECTED_TEST_COUNT 60 -> 67). `charts/test_gyatest_parity.py`: 20/20.
  On the final tree, one run beside a cold review failed only the timing test (1.08 s); run alone, 67/67.
- The regex timing test (test_zr) now gives each entry point its own 1.0 s, and adds the shapes of the new rules
  to its adversary list. Run alone it took about 24 s in all.
- The read plan on the real chart is unchanged. Live: 10 objects read, 6 unread. Test: the same 10 read, 5 unread.
  Checked by an AST compare of the pinned tables `_OLD_LIVE` and `_NEW_LIVE` in e33a362 and in this commit (equal),
  and by test_p, which asserts the chart's unread set per site against them (it passes).
- Mutants: the implementer's 13 mutations, rerun by Lane A1 on its own copy with the FULL suite for each, beside an
  unmutated control (67/67). Every mutant exits 1 and fails one of its target tests (zzb or zzi, zzg, zzh, zzj, zzk,
  zzm, zzn, zzo). The timing test zr also failed in 9 of the 13, at 1.4 s against its 1.0 s, with two suites
  and a cold review running at once. It failed under mutants that touch no regex (ag5_safe, ag3_redis), and the
  control passed it, so this is load, as stated in round 8. Lane A1's first run of its driver left out the role file,
  so most tests failed for that reason alone; it was stopped, fixed, and none of its results are used.
- no-saved-secrets on a copy holding only the changed files: rc 0 ("no saved Secret").
- Whole credential-shaped literals: none in the added test lines. Made-up values use `FAKEPLANT123`, and words and
  token shapes are built from pieces.
- Process: the implementer typed `python3 --version` once (no file was read or run). That breaks the uv-only rule
  and is recorded in Lane A1's daily report.
