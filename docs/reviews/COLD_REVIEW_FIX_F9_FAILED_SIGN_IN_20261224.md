# Cold review: F9, a sign-in token that fails verification (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54

Change: backend/main.py auth_middleware, the new backend/sign_in_status.py and backend/test_sign_in_failures_f9.py
(fix branch laneA1/fix-f9-failed-sign-in-040-20261224, on #28). The fault register's F9 check is in
backend/test_answer_path_faults_bc.py on #40's branch.

Decision recorded as "taken without Chris" (24c): a token that fails verification is still served as anonymous (no new
refusal), but never silently. It gets one WARNING on logger "gya.sign_in" with a reason word and the exception's class name,
and a count per word under "sign_in" in GET /api/health/search.

## Review (1 cold review + 1 check of the fixes, per 23o)

Cold reviewer FT, given the code and the intent but not the implementer's conclusions. Result: no blocker, 2 should-fix, 4 nits.
It tried three mutants (bare `pass` restored; count removed; "expired" labelled "invalid"). Each one failed both the fix's own
test and the register.

Should-fix, both applied:
1. A failure of class "other" could not be diagnosed. The WARNING now reads "sign-in token not honoured (<word>: <ClassName>);
   served as anonymous", for every word. It carries the class name only: no exception text, args, token, claims or user id.
2. There was one WARNING per failing request, with no throttle. Now at most one WARNING per word per 60 s, using an injectable
   monotonic clock. A WARNING let through after suppression ends with " (+N not logged)". Every failure is still counted.

Nits:
- The silent path with CLERK_ISSUER unset is now named as a limit in sign_in_status.py's docstring. Applied.
- The register's F9 check is tied to this repo's design: logger "gya.sign_in", backend.sign_in_status.status, and "(word"
  in the line. It is accepted as a register for this repo, not as fix-agnostic. Its line test now accepts "(word)" or
  "(word:".
- A leftover duplicate field and a dead getattr in the test are harmless and kept.
- F10 (a new PyJWKClient on each request) is untouched and out of scope.

Check of the fixes (Lane A1): I read the diff and sign_in_status.py. The throttle state and the counts share the lock. The
count is never throttled. main.py logs only when record() says so. No private value reaches the log line or the health body.
No fault was found, so no further review (23o).

## Runs (offline: unshare -rn with loopback up, uv venv python)

- backend/test_sign_in_failures_f9.py: 50/50. The born run against 61ca47a fails.
- Mutants on copies: with the throttle removed, the test fails at "burst of 5 failures with one word: exactly 1 WARNING";
  with the class name dropped, it fails at "expired token: the WARNING carries the exception's class name".
- Every other backend/test_*.py on the fix tree passes (17 suites).
- Register F9: passes on a copy of #40's tree with the fix overlaid, and fails on #40's tree alone, as it should.

## Does NOT solve

- A visitor whose token failed still gets the anonymous allowance, and the page shows no reason. The count tells the
  operator, not the visitor.
- Counts are per API process: they reset on restart and are not summed across replicas.
- With CLERK_ISSUER unset, Bearer requests are served as anonymous with no log and no count.
- Log volume under abuse is bounded to one line per word per minute, but the requests themselves are not limited here.
