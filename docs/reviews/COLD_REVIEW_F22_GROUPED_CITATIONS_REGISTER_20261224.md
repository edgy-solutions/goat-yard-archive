# Cold review EY, fixes EZ, check FA: the F22 register test (2026-12-24)

Lane A1. The register test backend/test_answer_path_faults_f22.py was reviewed with the F22 fix, in one cold
review (helper EY). The fixes were made by helper EZ, and their check was done by helper FA (ruling 20261223o). The
fix and its full record are on branch laneA1/fix-f22-grouped-citations-040-20261224, in
docs/reviews/COLD_REVIEW_FIX_F22_GROUPED_CITATIONS_20261224.md.

## The register, as reviewed

- **Controls:** three PREs guard the checks. One invented quote with one label must be caught, one real quote with
  one label must pass, and main.py's reader must find one label.
- **Exit 2:** a changed `answer_sids` shape, a pattern that cannot be evaluated, a count mismatch, a failed PRE or
  an audit event each end the run with exit 2. The file has the same shape as F21's.
- **EY (cold):** no fault in the register.
- **EZ:** added F22c, an invented quote after a padded bracket, because EY found that case in the fix (should-fix 2).

## Runs (offline, unshare -rn, the uv venv)

- **On this branch:** exit 1. The 3 PREs pass, and the six F checks fail: F22a ×3, F22b ×2 and F22c.
- **On a copy of the fix tree:** exit 0 (EZ).
- **On a hand-merged rehearsal copy:** 9/9 (FA).

## Does NOT

- It does not fix the fault.
- It does not measure how often the model writes a group or a range. Reach is unconfirmed: no stored answer with a
  grouped citation has been seen.
