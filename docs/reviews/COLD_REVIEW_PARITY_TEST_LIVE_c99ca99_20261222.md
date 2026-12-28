Lane A1 / reviewer AR
# Cold review of c99ca99 (tools/parity_test_live.py and its test)

Method: scratch copies of c99ca99, of d7c7dfd, of the 0.4.0 stack with each tool file; probes and mutants run
offline (unshare -rn for tests; timing probes alone). Only made-up values (FAKEPLANT123). Nothing in any repo edited.

Baselines reproduced: 75/75 and 20/20 on c99ca99, 75/75 on the stack copy.

## Findings

### AR-1 IMPORTANT (test fault): the 64-hex value requirement of the checksum exemption is untested since AK-8
- Mutant: in b_findings, delete `and isinstance(kv, str) and META_VALUE_RE.fullmatch(kv))` -> `and isinstance(kv, str))`
  (the exemption then holds for ANY value on a pod template's checksum/secret(s)).
- Result: all 75 tests pass (full suite on the mutant; zzn, zzw, zzc alone also pass).
- Cause: test_zzn's "the value must fullmatch" loop (63, 65, upper case, trailing newline, 7, None, "g"*64) builds a
  ConfigMap with the annotation on the object's OWN metadata. After AK-8 that place is never exempt, so every bad
  value is a finding whatever the value rule is. The template-side tests (zzn first assert, zzc, zzw) use only
  `_DIGEST`. No test puts a non-hex value on a pod template's checksum/secret.
- Consequence: `checksum/secret: <anything>` on a pod template could regress to exempt (a raw key under that name
  passes the key check; the value still gets the shape test only). The AG-6 rule is unguarded.
- Fix: run the bad-value loop on the Deployment/StatefulSet template shape (tm(key, bad)), expect
  `template.metadata.annotations.checksum/secret (key)`.

### AR-2 NIT (test fault): the capitals-word left guard `(?<![A-Z])` of _LEAF_WHOLE is untested
- Mutant: `"(?-i:(?<![A-Z])(?:"` -> `"(?-i:(?:"`. Full suite: 75/75 pass.
- Consequence: only overmatch (SPIN, ADMINPIN would become leaves of A, unread objects); no miss. The "no" list of
  test_zzp has no capitals word that ends in a whole-token word (SPIN, UPPIN). The stated limit pins ADMINPINCODE and
  WEBHOOKURL only (those fail on the right guard, not the left).

### AR-3 NIT (detector miss, A): an acronym followed by a Capitalized word, or capitals plus a digit, is not a token
- Probe on LEAF_RE: PINCode, OTPCode, TOTPSeed, PWHash, WEBHOOKUrl, PW2, PIN1 -> 0 (not leaves). pinCode, otpCode,
  pwHash, pw2, pin2 -> 1. So `webhook`/`pin` behave differently from their capitals form for the usual camelCase
  acronym split (`PINCode`) and for numbered keys (`WEBHOOK1`).
- This is the comment's own rule (a capitals word ends at a non-alphanumeric or the end) but it is not in the stated
  limits (the stated ones are "glued, no case change" and "capitals word with lower-case plural"). PINCode does have
  a case change (N to C is not one, but N,C,o is the usual acronym boundary).
- Consequence: a webhook URL under `WEBHOOKUrl:` reaches a ConfigMap under a neutral rendered key; A does not set it,
  B cannot see the shape. Low likelihood in a values file (camelCase keys). Fix: either add to the stated limits or end a
  capitals word before `[A-Z][a-z]` and a digit.

### AR-4 NIT (detector miss, B): `${1:-V}` and `${@:-V}` (positional default) are read as references
- Probe: `redis-cli -a ${1:-FAKEPLANT123} ping` -> shape 0; `${@:-V}` -> 0. The new default rule requires a name that
  starts with [A-Za-z_]. Same class as AK-3, not in the stated limits. `${NAME:word}` (Spring style) is NOT a miss: the
  inner `NAME:word` is caught by LINE_CRED_RE (probe: `password: ${DB_PASSWORD:V}` -> 1).
- Consequence: a script default for a positional parameter that is a password stays clean. Rare in a chart.

### AR-5 NIT (detector miss, B): the Hadoop pair with <value> BEFORE <name>
- Probe: `<property><value>V</value><name>fs.s3a.secret.key</name></property>` -> 0. Hadoop's schema allows either
  order (convention is name first). The stated limit covers a value after </property> or another <name>, not before.
- A `<value>` or `<name>` that carries an attribute or inner whitespace (`<value  >`) is also not read (probe: 0).
- Consequence: a Hadoop XML written value-first in a ConfigMap is read.

### AR-6 NIT (stated-limit family, not a re-report; listed for the record): other positional credential flags
- `ldapsearch -w V` and `mc alias set m URL admin V` -> 0. Same class as "-a is a credential only beside redis-cli"
  and "bare value with no name"; noted so the doc names `-w` if the owner wants it.

## Checked and OK

1. Linear time (item 2): 80 000 and 320 000 characters of: `password=${X:-` repeated, `password=${`+A*n,
   `password ${aaa` lines, `<name>password</name>` repeated, name + n spaces + `<value>`, `<value>` + n spaces,
   `redis-cli \<nl>` repeated, `redis-cli -a ` repeated, `-a "` repeated, `PIN`*n, `a`*n+Pin, `pin`+`s`*n, `WEBHOOK`+`S`*n,
   through _value_shape, LEAF_RE, CRED_NAME_RE, _safe_word. Worst: 0.186 s at 320 000 (redis `-a "` run), 4x the length
   gave about 4x the time; nothing near the 1.0 s limit. Run alone.
2. Regex vs comment: _REF default rule matches its comment for `:-`, `-`, `:=`, `=`, `:+`, `+` with a non-empty
   word; `${X:-}`, `${X:?m}`, `${X:0:5}`, `${#X}` stay references (probe). `${db-password}` reads as a literal (overmatch,
   unread, the safe direction). Redis: valkey-cli, keydb-cli, redis-benchmark, backslash-LF and backslash-CRLF joins, tab
   after -a, quoted values, `--no-auth-warning -a '...'`, `sh -c 'redis-cli -a V'`, `redis-cli -3 -a V` all found; `-a`
   before the command, `-a $REF` clean. Whole-token keys: slack_webhook_url, webhookURLs, wgPsk, WG_PSK, githubPat,
   userPW, adminPin, OTP_SEED, totpSeed, pinCode, PINS, webhooks -> leaves; spindle, pinned, path, pattern, patch, spin, SPIN,
   PATHS, pwa -> not.
3. Hadoop pair: description, final, comment, blank lines between name and value found; empty, reference, next-property
   value, CDATA behave as stated.
4. Read plan (item 7): `read_plan` and `not_compared` for live and test, d7c7dfd vs c99ca99, are byte-identical (cmp) on this
   branch's chart and on the stack copy. No object became unread.
5. Mutants killed by the new tests (23 of 25 distinct): leaf alt 2 and 3 and the capitals plural; backslash-newline join;
   keydb-cli and redis-benchmark in the string rule; redis-benchmark and exact-name in the list rule; each of the four
   _REF default pieces (whole lookahead, `+`, `:?`, non-empty); both Hadoop stop tokens and the empty-value guard;
   flexVolume, csi, claim-template key check, claim-template walk, claim-template kind; exemption-anywhere and
   exemption-on-labels (zzw/zzn); fullmatch to match in _safe_word; the doubled single-quote guard.
   Survivors: AR-1 and AR-2.
6. Item 8: test_o keeps its one-row, "letters N" and unread=11 checks on both charts; the new cloudflared
   NOT-COMPARED-KIND count compares the row to `not_compared`, which on this branch is zero rows (0 == 0, vacuous
   there, real on the stack; the tool and the row come from the same function, so it is a count check, not an
   independent one). test_zy now asserts a NOTE for every Secret entry of the spec (stronger than the old `any`) plus a
   scratch Secret entry that works on any chart. test_zzg (iii) is unchanged on the old shape (marked) and a refusal
   check on the stack. No weakening on this branch's chart.
7. Exemptions (item 6): A_EXEMPT_LEAVES is matched by `leaf in dict` on the full escaped dotted path, so a key named
   `auth.user`, a list item, a child of `user`, or a case variant is not exempt. The NOTE comes from
   exempt_leaf_notes over the same merged values, per release, printed first in run() before any fault can occur;
   main has no other entry point. META_KEY_EXEMPT: exact key, annotations only, now pod template only, 64 lowercase hex
   fullmatch (the value rule is the untested part, AR-1). A's _comparable skips any `checksum/*` 64-hex template
   annotation (it uses `^...$`, so hex plus a trailing newline also); `carries` still tests the raw sentinel, and a
   hash cannot hold the value, so no object becomes read that carries a value. Not new.
8. Print (item 4): no new path prints a value. b_findings paths (which hold key names) never leave detect_b (a set of
   Kind/name). _safe_word now fullmatch; a trailing-newline manager is withheld. A manager name that is a plain
   alphanumeric word still prints (not new, stated by design: "looks like a name").
9. Exit codes and rows (item 3): the tool's exit logic is untouched by this commit; the x/zh/zi/zj tests pass on both charts.
   A malformed render (csi given as a string) would crash b_findings, which main turns into exit 2, not a false level.

No system Python was used (only the named .venv python) and nothing was deleted outside my throwaway folders.

## Disposition (Lane A1, 2026-12-22 18:07 CST)

This disposition is recorded with the commit that answers the review. Implementer AT made the fixes from a written
spec. I reviewed its whole diff, added one change of my own (two stated limits, each pinned in a test), and reran
the suite on a fresh copy of the worktree and of the 0.4.0 stack. Every run was offline.

**Fix per finding**

- **AR-1 (IMPORTANT): fixed.** test_zzn now runs its seven bad values (63 and 65 characters, upper case, a trailing
  newline, `g` x 64, a number, None) on a Deployment pod template's `checksum/secret`. Each one must give exactly
  `template.metadata.annotations.checksum/secret (key)`. A StatefulSet with `checksum/secrets` and 63 hex gives the
  `checksum/secrets` path. Deleting the 64-hex rule from `b_findings` now fails test_zzn.
- **AR-2 (NIT): fixed.** test_zzp's `no` list holds `SPIN`, `UPPIN` and `ADMINPIN`, and a comment says the
  left guard `(?<![A-Z])` is what keeps out the first two. Dropping the guard now fails test_zzp.
- **AR-3 (NIT): fixed.** A capitals word now ends before a digit or a Capitalized word, as well as before a
  non-alphanumeric character or the end. `PINCode`, `OTPCode`, `TOTPSeed`, `PWHash`, `WEBHOOKUrl`, `PW2`, `PIN1` and
  `WEBHOOK1` are leaves. `WEBHOOKURL`, `ADMINPINCODE`, `PATCH`, `PATHS`, `PINNED` and `PINE` are not. Does NOT solve,
  now stated in the code and pinned: a capitals word with a lower-case plural (`PINs`) is not a token.
- **AR-4 (NIT): fixed.** A positional or special parameter has a default too: `${1:-V}`, `${10:-V}`, `${@:-V}` and
  `${*:=V}` are literals, including after `redis-cli -a`. `${1}`, `${1:-}`, `${@}`, `${@:1}` and `${#}` stay
  references. Lane A1 added a stated limit, pinned in test_zzr: the other special parameters (`${?:-V}`,
  `${$:-V}`, `${!:-V}`, `${-:-V}`) are still read as references.
- **AR-5 (NIT): fixed.** A `<name>` or `<value>` tag may carry whitespace or attributes. A value may come before
  its name in the same property, and is then paired by one forward search from each `<value>` tag. Does NOT solve:
  a value before a `</property>` whose name is in another property, and a credential name in an element other than
  `<name>`. Lane A1 added a stated overmatch, pinned in test_zzv: with no `<property>` wrapper, a value is paired
  with the credential `<name>` that follows it, even when another `<name>` came before the value. That is the safe
  direction (a finding, not a miss). Timing: 320 000 characters of `<value>x</value>` runs, unclosed `<name ` tags
  and unclosed `<value ` tags each finish under 1 s.
- **AR-6 (NIT): stated.** The docstring names the other positional credential flags that are not read
  (`ldapsearch -w V`, `mc alias set NAME URL USER V`) beside the `-a` limit. test_zzw asserts the text.

**Checks (all offline, network namespace with no route)**
- The read plan (live and test, on this chart and on the stack chart) is byte-identical to round 10's (AT, cmp).
  Lane A1's addendum changes only comments in the tool (checked: the tool diff has no non-comment line), so the plan
  holds for it too.
- tools/test_parity_test_live.py: 75/75 on the worktree copy and 75/75 on the stack copy, both with the addendum.
  EXPECTED_TEST_COUNT stays 75 (no new test function). charts/test_gyatest_parity.py: 20/20.
- Mutants (AT, each on a scratch copy): the 64-hex value rule dropped, the left guard dropped, the AR-3 end reverted,
  the digit default piece dropped, the value-first search dropped, and the tag-attribute part dropped. Each fails
  74/75, in the test named for it. Lane A1's mutant, reading `?`, `$`, `!` and `-` as defaults, fails 74/75 in
  test_zzr.

**Rule slip (implementer AT, recorded):** one suite run was started with a trailing `&` (its own single run; it
finished by itself, and nothing else was affected). It did not change a result. No system Python was used and
nothing was deleted.

**no-saved-secrets** on a copy of the changed files: rc 0, no finding.
