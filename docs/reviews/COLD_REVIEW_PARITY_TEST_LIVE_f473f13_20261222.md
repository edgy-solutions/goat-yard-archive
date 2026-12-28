Lane A1 / reviewer AW
# Cold review of f473f13 (tools/parity_test_live.py and its test)

Method: scratch copy of f473f13 (plus subchart archives) and a copy of the 0.4.0 stack; offline; the
reviewer's scratch folder holds all probes and mutants. Probes use only made-up values (FAKEPLANT123).

## Baselines
- f473f13 copy: tools tests 75/75, charts/test_gyatest_parity.py 20/20. Stack copy: 75/75. The stack
  copy's two tool files are byte-identical to f473f13's (cmp).

## Item 7: read plan, c99ca99 vs f473f13
Ran read_plan and not_compared for live and test (names, unread letters, changed leaves) on this chart and
on the stack chart, once with the c99ca99 tool file and once with f473f13's. All four JSON dumps pair up
byte-identical (this chart: old==new; stack: old==new). No object became read or unread. OK.

## Findings

### AW-1 IMPORTANT (detector miss, Hadoop pair): newline inside the `<name>` text, and a spaced close tag
Probe (`_hadoop_pair` and `_value_shape`, name `fs.s3a.secret.key`, value FAKEPLANT123):
- `<property>\n <name>\n    NAME\n </name>\n <value>V</value>\n</property>` -> pair=False, shape=False.
- the same with the value BEFORE the name (the new value-first pass) -> False, False.
- `<name>NAME</name >` (close tag with a space, valid XML) with a value either side -> False, False.
- Controls: one-line `<name>NAME</name><value>V</value>` and CRLF-between-elements forms -> True.
Cause: `_HNAME_RE` is `<name TAGEND [ \t]*+ NAME_WORD [ \t]*+</name>`; `[ \t]` excludes a newline and the
close tag has no TAGEND-like tolerance. The `<value>` side uses `\s*+`, so the two sides are not alike, and
round 11 added whitespace/attribute tolerance to the OPEN tags only. LINE_CRED_RE does not rescue it: the
name sits alone on its line with no token after it, and the value line has no credential word.
Consequence: a hand-formatted Hadoop/Hive XML ConfigMap with the name on its own lines would be read.
Pre-existing in c99ca99 (same `[ \t]`), but round 11 states it reads "whitespace" in tags, so it is a new
claim that the code does not meet. Fix: `\s*+` around the name and `</name\s*>`; add a test with a
newline form on both passes.

### AW-2 NIT (overmatch, safe direction): `<value />` read as non-empty
`<name>pw</name><value /></property>` -> pair=True. `_TAGEND` accepts ` />` as an open tag, so the empty
self-closing value (` />` with a space) is treated as an open tag and the next `<` as its text. `<value/>`
(no space) is clean. Result: an object with an empty password in that form is unread (a gap), never read.
Not pinned in a test or stated.

### AW-3 NIT (miss, same class as the stated PINs limit): lower-case continuation after a capitals word
`LEAF_RE` on `myPINcode`, `adminPINcode` -> not a leaf (the capitals word PIN is followed by `c`). The
stated limit names only a lower-case plural (`PINs`); `PINcode`/`dbPINcode` is the same rule with another
suffix. `PINS`, `PINCode`, `PIN1`, `PW2` are leaves (OK). Unusual in values keys; B and the line rule
still see a rendered credential name.

### AW-4 NIT (overmatch, safe): a capitals word before a Capitalized word that is not a suffix
The new end `(?![a-z]|[A-Z](?![a-z]))` makes `PATHs` a leaf (PAT + `Hs`), and `PINTo`, `PINXy`, `PWAd`,
`PINAb` too. An overmatch makes A set a sentinel on more leaves and can only mark more objects unread; on
this chart and the stack the plan is unchanged. Not stated in the comment.

## Regex and timing checks (alone, no other test process running)
- `_hadoop_pair` / `_value_shape` at n=20000..80000 repeats (up to 3.1 MB): value tags, unclosed
  `<value `, `<name `, `<value a="`, credential names with and without values, value-first runs, long
  names, long whitespace. Worst case: `_hadoop_pair` 0.12 s, `_value_shape` 1.26 s at 3.1 MB;
  doubling the input doubled the time at every size (linear). The new `_TAGEND` is possessive and stops
  at `<`/`>`; no quadratic path found. OK.
- `_REF` positional/special defaults: `${1:-V}`, `${10:-V}`, `${@:-V}`, `${*:=V}`, `${1-V}`, `${1:+V}`,
  `${0:-V}` are literals; `${1}`, `${1:-}`, `${#}`, `${@:1}`, `${1:?V}`, `${1#V}`, `${1/a/V}`,
  `${12abc:-V}` are references, as the comment says. OK. (`${PW:?}` shows True only because the name PW
  with `:` is read by the line rule: probe artefact, not a fault.)
- Value-first pass: `</property>` between, a reference, an empty value, a non-credential name, `<title>`
  instead of `<name>`, `<namespace>`, `<values>` are clean; attributes, CDATA, `<description>`/`<final>`
  between, uppercase tags, a newline in the open tag are hits. As the comment says.

## Mutants (scratch copies; each ran the five tests zzn, zzp, zzr, zzv, zzw)
All killed by exactly the named test: positional alt removed (zzr), `[@*]` alt removed (zzr), value-first
loop disabled (zzv), `_TAGEND` reduced to `>` (zzv), old capitals end `(?![A-Za-z0-9])` (zzp), left guard
`(?<![A-Z])` removed (zzp), `META_VALUE_RE` check removed from the exemption (zzn, now on the pod template
too), value-first pass ignoring `</property>` (zzv). No test passes with its rule removed. OK.

## Other items
- Print faults: no change in this commit touches printing; probes printed only booleans and paths. OK.
- Exit codes and rows: untouched by the diff; plan equality above covers the rows that depend on it. OK.
- Exemptions: A_EXEMPT_LEAVES matches the exact path (`leaf in A_EXEMPT_LEAVES`) and the NOTE is built
  from the same set intersected with the credential leaves per release; META_KEY_EXEMPT applies only to the
  two exact keys on a pod template's annotations with a 64-hex value (mutant m6 proves the value rule is
  now tested). The widened `_LEAF_WHOLE` makes more leaves, so a NOTE can only be added, never dropped.
  No wider exemption found. OK.

No system Python was used (only the .venv python and uv-less paths named in the brief) and nothing was
deleted outside my throwaway folders (no rm was run at all).

## Disposition (Lane A1, 2026-12-22 18:28 CST)

**Not patched. There will be no round 12.** Chris's ruling of 22 December asks, before any round 12, what the parity reader is for, why reviews keep finding false passes, and whether a simpler design would close the whole class. If one would, the ruling says to propose it and stop patching.

This review is the evidence for that answer:
- **AW-1:** detector B misses a Hadoop password when there is a newline inside `<name>` or a spaced `</name >`. It is one more credential shape a deny-list does not know. It stays open.
- **AW-2 to AW-4:** nits, also left open.

Lane A1 has proposed to Chris a design with no credential detection. The tool would fetch only a fixed, reviewed list of fields, each with a rule for what its value may be, and would take everything else as structure from managedFields.

Until Chris decides, the read plan is unchanged. AW-1 matters only if a hand-formatted Hadoop-style ConfigMap is added to a chart the tool renders. None is today: no `<name>` or `<property>` appears in the chart, its MinIO subchart, or the 0.4.0 stack's charts.

**Process.** AW used only the .venv Python and deleted nothing outside its throwaway folders.
