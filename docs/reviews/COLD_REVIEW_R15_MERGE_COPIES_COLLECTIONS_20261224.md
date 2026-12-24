# Cold review DY: rehearsal clash R15, Weaviate copies (#9) with the collection setting (#87)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Rehearsal branch only; neither PR changes.

## The clash

`backend/gill_search.py` conflicted. #9 routes every query through `weaviate_copies.CollectionOnCopies`
on an ordered set of copies. #87 reads the two collection names from `GYA_CHUNK_COLLECTION` and
`GYA_ENTITY_COLLECTION`, and checks that they exist when either is set.

## Resolution

- `connect()` reads the names first, so a refused value stops start-up before any connection.
- It then rebuilds both handles on the copies with those names, before `copies.connect()`. A copy that
  comes up after a failed start therefore serves the configured names.
- When a setting is present, it checks existence on every copy that connected, each call under the
  copies' deadline.
- `weaviate_copies.CopySet` gains `connected_clients()`, so gill_search reads no private field.
- `backend/test_collection_setting.py` drives `connect()` through a `CopySet` of fakes. It gains tests
  for two copies, a backup without the collection, a hung check and every copy down at start.
  It now has 25 tests.

## Review DY (cold) and what was done

- No blocker. Both suites passed: 23/23 and 27/27.
- S1, should-fix: the time bound was untested; mutant M5, with the bound removed, passed. **Fixed.** A
  test was added. Its first form also passed M5, because the test's own 2 s guard raised the same
  error. It now requires the 0.05 s deadline to be what fired. M5 now fails it.
- S2, should-fix: nothing tested a copy that comes up after a failed start. **Fixed.** A test was
  added. A mutant that rebuilds the handles after `copies.connect()` now fails it.
- N1, note: a copy that is down at start is never checked. Not fixed; see below.
- N2, note: offline tools keep the literal names. Out of scope.

The check of the fixes (ruling 23o) was the two mutants above, run by Lane A1 on copies. Results:
25/25 on the resolution, 24/25 on each mutant.

## Does NOT solve

- A backup copy that was down at start and lacks the collection is not found until a switch-over.
  Every search then fails with an error that is not "unreachable", so there is no further retry.
- corpus_fingerprint.py and fingerprint_rest.py still name the collections literally.
