# Cold review EJ: F4, padded labels written back as stored (2026-12-24)

Lane A1. Reviewer: helper EJ (cold: given the code and the purpose, not the author's conclusions).
Tree reviewed: branch laneA1/fix-f4-padded-label-040-20261224 on 61ca47a, uncommitted, the same files as this commit:
backend/bot.py, backend/test_chapter_end_labels.py, backend/test_padded_labels_f4.py.

## Verdict

The change does what it says. No blocker, no should-fix.

## Runs (offline, unshare -rn, the uv venv)

- test_padded_labels_f4.py: 32 checks, 0 failures.
- test_chapter_end_labels.py: 31 checks, 0 failures.
- test_quote_cite_pairing.py: 14 passed.
- Each mutant target asserts it is found exactly once, and each mutant arm changed its arm's outcome.

## What was checked

- `normalize_id_for_cmp` keeps case and strips zeros only from all-digit parts and `S<digits>` parts. "End" and other
  suffixes pass through. A label that differs in both padding and case misses rule 2 and reaches rule 3, as before.
- Rule 2 adds a rewrite only when exactly one stored label has the same padding-free key; with two, the label is
  accepted and left as written, as before.
- A label that is a prefix of another (S1, S10) is safe: `_write_back_labels` matches whole labels only. Groups are covered.
- A quote passes only if it is found in the one stored chunk its label names. Before the change it always failed with
  `cited_sid_not_in_context`; a quote not in that chunk still fails (arm NOT-GILL).
- The write-back reaches the answer, `pre_sweep_answer`, the citations and the quote records. `raw_answer` keeps the
  model's text; main.py reads it for logging only, and reads neither `case_rewrites` nor `label_write_back`.
- Structured path: `structured_answer._norm_sid` only upper-cases, so a padded label takes the same rule-2 route (arm STRUCTURED).

## Notes (no change made)

- If one answer cites the same label in two spellings, for example `[NUMBERS_10_5_S01]` and `[NUMBERS_10_05_S1]`,
  `citations` lists `[NUMBERS_10_5_S01]` twice. Case rewrites (rule 3) already behave this way. Before the change the
  two spellings were listed separately, so the number of entries is unchanged. Not tested; named in the PR's
  "Does NOT solve".
- A quote of S10's text cited under a padded S1 verifies, because verification is per chunk. Unpadded labels behave
  the same; not a regression.

## Author's runs on the same tree

- Every backend suite, offline: all pass (test_corpus_fingerprint.py and test_printed_pages.py run with -E -s, as the
  rehearsal runner does).
- test_padded_labels_f4.py against the base bot.py (copy): 21 of 32 fail. That includes NOT-GILL and UNQUOTED: before the
  fix, under a padded label, a quote that is not Gill's was never compared with the text, and a padded label with no
  quote was not flagged.

No check of fixes: the review found nothing to fix (ruling 20261223o, precedent R17).
