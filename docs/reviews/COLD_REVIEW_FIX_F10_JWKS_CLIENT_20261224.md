# Cold review: F10, one sign-in key client per issuer

Lane A1, 2026-12-24. Ruling 23o: one cold review (EB), then one check of the fixes (EC).

## Fault

`backend/auth.py` (`get_current_user_id`) and the `backend/main.py` auth middleware built a new
`PyJWKClient` for every request. Every signed-in search therefore fetched the provider's key set again.

## Change

- `auth.jwks_client(issuer)` keeps one client per issuer for the life of the process.
- Both paths use it.
- Verification is unchanged:
  - RS256;
  - issuer `CLERK_ISSUER`;
  - `verify_aud` False;
  - the key chosen by the token's kid.
- The key set is cached for PyJWT's default 300 s and fetched again when a kid is unknown.
- Single keys are not cached (`cache_keys=False`).
- The middleware's bare `except` (F9) is unchanged.

## Evidence

`backend/test_jwks_client_cache.py` passes 9/9 under `unshare -rn`. It replaces only `urlopen`, so PyJWT's own
fetch and key-set cache run.

What it checks:
- one client per issuer;
- the real middleware: three requests, one fetch;
- the real `get_current_user_id`: three calls, one fetch;
- the URL the key set is fetched from;
- a key change: once the cached set has aged, a token signed with the removed key is refused, and one signed
  with the new key is accepted.

Mutants:

| Implementer EA | Lane A1 |
|---|---|
| a to d, all caught | MR (`cache_keys=True`): fails the key-change check |
| | MS (`cache_jwk_set=False`): fails the fetch count (3) |

EA's run of the fault tests before and after the fix:
- BC fault test: F10 now passes; F9, F11 and F13 still fail, as before; PRE 7/7 both times.
- `test_d006` 23/23, `test_debug_gate` 12/12 and `test_stage_health` 51/51, all unchanged.

## Review EB (cold)

No blocker.
- Should-fix: `cache_keys=True` kept a key the provider had removed verifying until restart. Fixed by
  `cache_keys=False`, with the new key-change check.
- Notes, unchanged by this fix:
  - an unknown kid refetches once per token, with no throttle (as before);
  - two clients can be made once in a race (harmless);
  - the synchronous fetch blocks the event loop on a cache miss only.

## Check EC

- The finding is fixed, and nothing else changed.
- Both new mutants fail.
- The test ages the cache the same way PyJWT measures its age.
- Notes:
  - the clear at test line 98 goes through `getattr` with a default, so a rename would make it do nothing;
  - nothing tests a failed fetch, or a kid that never appears.

## Does NOT solve

- F9: a failed token is still served as anonymous by the middleware's bare `except`.
- A flood of tokens with invented kids still causes one key-set fetch each.
- A key removed by the provider still verifies for up to 300 s.
