# Cold review R17: the register's F10 check fakes the network call, not fetch_data

Lane A1, 2026-12-24. Ruling 23o: one cold review (helper ED). It found no fault, so no check of fixes was needed.

## The clash

The full suite run on the 0.4.0 rehearsal at 308d69f (ruling 22h) holds the F10 fix (#90). There the
register's F10 check still failed: "fetch_data called 3 times".

The check replaced `PyJWKClient.fetch_data` with a fake. In PyJWT 2.8.0, `fetch_data`'s own `finally` puts the
key set into the client's cache. The fake skipped that, so a fix that keeps one client and relies on its key-set
cache could never pass. The check could not see the fix. Ruling 22h (R13): fix the test, not the wording.

## The change (test only)

- The fake now replaces `urllib.request.urlopen` as PyJWT calls it. It returns an object with `read()` that
  works as a context manager. `fetch_data`, and its cache put, run unchanged.
- The failure detail reads "key set fetched N times".
- No other check changes.

## Evidence (each run under `unshare -rn`)

- Register branch (no F10 fix): exit 1, every pre passes. F10 fails, with the key set fetched 3 times.
- Rehearsal archive at 308d69f, with this file copied in: F10 passes. F9 and F11 fail as expected; their fixes
  are not in.
- Mutant on the rehearsal copy, `cache_jwk_set=False` in `backend/auth.py`: F10 fails, with 3 fetches.

## Review ED

No blocker and no should-fix. The fake matches the installed PyJWT: `urlopen(r, timeout=, context=)` is used as
a context manager and read with `json.load`. The F10 check cannot pass on nothing:
- if the fake is never called, the pre fails and the run exits 2;
- if every request were served as anonymous, `all_signed_in` fails.

The F9 pres still need a key that verifies, so a broken fake would fail them.

Notes:
1. The replacement is global and is never restored. Declined: nothing else in the run calls `urlopen`, and the
   process ends when `main` returns.
2. The fake counts every `urlopen` call, not only the key-set URL. An extra call would add to the count and
   fail the check, so the error is loud, not a false pass.
3. A fix that fetched through another HTTP client would bypass the fake. The pre then fails, so the error is
   loud.

## What this does NOT settle

- It shows only that the fetch count is now visible. Whether F10's fix is right is reviewed on #90 (review EC).
- F9, F11 and F13 still fail here. They are register checks waiting on their own fixes.
