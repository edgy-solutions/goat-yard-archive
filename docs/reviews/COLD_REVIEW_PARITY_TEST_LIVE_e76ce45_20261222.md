# Cold review BB of the field-list parity tool (e76ce45) and its disposition

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Written 2026-12-22T20:39 CST.

**What was reviewed:** `tools/parity_test_live.py` at e76ce45, the field-list redesign accepted in ruling 20261222e, with its tests, `tools/PARITY_FIELD_LIST.md` and `tools/parity-reader-rbac.yaml`.

**Who reviewed:** a fresh agent that had not seen the code written. It was given the code and what the tool is for, not Lane A1's conclusions. It worked on a copy in a throwaway folder and ran every probe offline under `unshare -rn`, using the tests' own fixture builder. Ruling 20261222e allows one cold review after the rewrite, not a round per finding.

**Who disposed:** a separate implementer, working from a written list (D1 to D7). Lane A1 checked its diff and reran the suite.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BB-1 | IMPORTANT, confirmed | A field added on one site only, outside `.spec`, `.data`, `.binaryData` and `.metadata.labels`, gave a false level (exit 3, no row). Fixture: an annotation on a Service and a Deployment, and `immutable: true` on a ConfigMap, on live only. | **Fixed (D1).** Structure now keeps every field path except `.status`, any `.metadata` path other than labels and annotations, and the server-set paths already dropped. Annotation keys are read as names only, like labels. Tests s1 and s2. A mutant that restores the old prefixes fails s1. |
| BB-2 | NIT, confirmed | A list item keyed by anything other than the four named kinds printed its key values, for example a `hostAliases` ip. | **Fixed (D2).** Such an item, and a set member, is named `(member D)`, where D is 12 hex digits of an HMAC keyed with a salt made fresh each run. The same member gets the same name on both sites within one run. Test s3; a mutant that prints the raw key fails s3. |
| BB-3 | NIT, confirmed | A value that obeys its rule prints in full even if it looks like a credential (the INADDR path, a 63-character label value). | **Stated (D6).** The field-list page now says an INADDR host and a LABEL value that obey their rule are shown in full, whatever their letters, as an image tag is. Not changed in code. |
| BB-4 | NIT, confirmed | An honest pair with a duplicate env name, or a duplicate port/protocol, exited 2 with "template output malformed". | **Fixed (D3).** It is still exit 2 and is not compared, but the message now names the cause: "the object repeats one listed field (a duplicate env name or port); not compared". Test s4. |
| BB-5 | NIT, confirmed | A name that broke the name rule withheld the path but still printed the value. | **Fixed (D4).** The value at that path is withheld too, and the pair is counted as one gap. Test s5. |
| BB-6 | NIT, confirmed | An image from a registry not on the list is withheld on both sites, so a tag difference there cannot be read. | **Stated (D6)** on the field-list page. The current chart uses no such registry. |
| BB-7 | NIT, plausible | The role file's header still said "two detectors". | **Fixed (D5).** Comment only; no test pins it, so there is no mutant. |
| BB-8 | NIT, by design | A declared difference is matched by path only, so any value at that path passes. | **Stated (D6)** on the field-list page. |

**D7 (not a BB finding):** the 0.4.0 rehearsal showed that `test_x` pinned the counts of the base chart (8 objects not compared), but the release stack renders 15. `test_x` now takes its counts from the tool's own read plan, and a mutant that breaks the count fails it.

The pinned help text (`LOSSES`, test t7) and the docstring head were changed together, so the losses at the top of `--help` still match the tests.

## What held (from the review)
- Unlisted ConfigMap keys show only `(present)`. Unlisted env values, args, command and a Secret volume source never print.
- Out-of-rule values in listed fields print as withheld. Quote and newline injection in names and values cannot forge a line.
- Each listed-field difference gives a row, and honest shapes give no false alarm.
- Malformed managedFields exit 2.
- The only subprocess is the kubectl call, with two argument shapes, always by name. It refuses `secret` and `cloudflared`. Nothing is written to disk.

## Runs after the disposition
- Suite: 38/38, rc 0, run by the implementer and again by Lane A1 under `unshare -rn`.
- Chart tests: 20/20, rc 0.
- The same suite on a copy of the 0.4.0 stack: 38/38.
- Mutants D1, D2, D3, D4 and D7 each fail exactly one test (s1, s3, s4, s5 and test_x), giving 37/38.
- No `-o json` anywhere in the tool. The one match is in a test that lists forms the tool must refuse.
- The saved-secrets check on the four changed files found no saved Secret.

## Does NOT solve
- **The disposition is not cold-reviewed.** Ruling 20261222e: one cold review after the rewrite, not a round per finding.
- **A changed value outside the field list is still not seen.** That is accepted loss 1. D1 widens which paths are seen to appear or disappear; it does not read their values.
- **A block present on one site only is reported as its parent path.** If only live has annotations at all, the row is `.metadata.annotations`, not each key under it.
- **BB-3, BB-6 and BB-8 are stated, not changed.** A credential-shaped value that obeys its rule would print.
- **The field list has not been used on live.** Chris asked to see the list first (ruling 20261222e); it changed in this commit and goes back to him.
