# Cold review: register F6 now checks the source rule, one check in place of two

Lane A1, 2026-12-24. Ruling 23o: one cold review (helper EW). It found no blocker and no should-fix, so there is no
check of fixes (R17).

## The change (`backend/test_answer_path_faults.py`, F6 section)

F6 is fixed at the source (draft PR #101): `align_verses.py` no longer writes `?` into a ref. The register's two
reader-side F6 checks assumed the other fix (readers that admit `?`). Their own comment said to replace them with
one check on the source rule if the fix went to the source. This change does that.

- `_f6_refs()` reads `VerseAligner.extract_verses_regex` and `_create_verse_chunk` from
  `pipeline/scripts/align_verses.py` with `ast`. It does not import the module, which imports baml_client and loads
  .env. It runs the method on four fault cases: a chapter with no verse, no metadata keys, markers with no chapter,
  and spillover with no chapter.
- `page_name` is passed only where the method's signature takes it, so the same check runs on a tree with the fault
  and fails there.
- The check: at least one ref, no ref holds `?`, and `bot._ANY_CITE_RE` reads every label made from the refs by
  ingest's rule (the register's `make_label` copy).
- Any raise becomes a FAIL that names the error. The register never aborts.
- The root logger's level is restored in a `finally`.
- `EXPECTED_CHECKS` goes from 12 to 11.

## Results

| Tree | F6 check | Register |
|---|---|---|
| #40's own tree (fault present) | FAIL: 6 refused labels, all with `?` | 11 checks, 11 fail |
| the same with #101's `align_verses.py` | PASS | 11 checks, 10 fail |
| (EW mutant) #101's file with `?` back in the no-marker case only | FAIL: 2 refused labels | |

All three ran offline, under `env -i` and `unshare -rn`.

## Review EW (cold) and its disposition

| Finding | Severity | Disposition |
|---|---|---|
| `p_f6` (and its setup) is now unused; `GEN_LABEL` is still used by the make_label precondition | nit | Left: harmless setup; this change is kept to the F6 checks |
| The `exec` of dedented method source is fragile if the file is reformatted | nit | Left: a failure there is a loud FAIL ("raised ..."), never a silent pass |
| No case combines a known chapter, an unknown verse and markers | nit | Left: #101's own test covers that case |

## Does NOT solve

- It checks four cases, not every page. The page-level count belongs to the whole-volume release check, on the
  stored labels.
- A fix that writes a harmless word in place of `?` would pass. The check asks that the readers accept the label,
  not that the label is unique; #101's own test checks uniqueness.
- It reads `bot._ANY_CITE_RE` only, not `main._SID_IN_ANSWER_RE`. Both patterns are checked by #101's test.
