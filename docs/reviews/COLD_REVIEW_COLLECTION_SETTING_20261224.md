# Cold review DR and check DW: the backend chooses its Weaviate collections by setting

Lane A1, 24 December 2026. Ruling 20261223c: "the setting that lets the backend choose its collection goes into
0.4.0, with a test." Ruling 20261223o: one cold review, then one check of the fixes.

## What the change does

- `backend/collection_names.py` (new) reads `GYA_CHUNK_COLLECTION` and `GYA_ENTITY_COLLECTION`.
  - Unset means the old names, CommentaryChunk and TheologicalEntity.
  - A set value is used exactly as given, or refused with `CollectionSettingError`. A name must match
    `^[A-Z][A-Za-z0-9_]{0,99}$`, and the two names must differ.
- `GillSearchEngine.connect()` reads the names first. When either setting is present, it checks that both
  collections exist in Weaviate.
- Start-up stops on a refused or missing name. `main.py` re-raises `CollectionSettingError` ahead of its broad
  `except`, so the pod does not become Ready. During a rollout the old pod keeps serving.
- In the chart's `configmap.yaml`, the two keys render only when set under `api.env`. An empty, non-string or
  badly formed value fails the render and names the value path.

## Review DR (cold), its findings, and what was done

| # | Severity | Finding | Done |
|---|---|---|---|
| 1 | blocker | `main.py`'s `try/except Exception` swallowed the refusal: the pod started, `/health` said ok, and every search then failed | re-raised; behavioural test drives the real `lifespan` |
| 2 | should-fix | the chart's `{{- if }}` read `""` as unset, so an empty value silently meant the old collection | `hasKey` plus a pattern check and `fail` |
| 3 | should-fix | `corpus_fingerprint.py`, `fingerprint_rest.py`, `pipeline/scripts` and `evals` keep the fixed names | not here: none is on the serving path; see "Does NOT" |
| 4 | note | a valid but nonexistent name started fine, because `collections.get` is lazy | existence check, only when a setting is present |
| 5 | note | `envFrom` carries the ConfigMap to the api container; a change needs a rollout | recorded |
| 6 | note | the default render equals HEAD's byte for byte | kept, and tested |

## Check DW (of the fixes)

DW found all three fixed and no new fault. It ran the backend test in place, 21/21 under `unshare -rn`. It ran
three mutants, each caught: the re-raise removed, the existence check made unconditional, and the check removed.
It used helm to render the chart with an empty value: the render fails. With the `fail` line removed, the same
render succeeds, so the chart test would catch that mutant. A Weaviate outage at start-up behaves as before: it
is printed and swallowed, and the site starts degraded.

DW's two notes:
- the standalone script at the end of `gill_search.py` now also stops on a bad setting;
- when `connect()` raises, the connected client is not closed, but the process exits.

## Tests

- `backend/test_collection_setting.py`: 21/21.
- `charts/test_collection_setting_chart.py`: 7/7. It ran from a copy, because this worktree has no minio
  subchart archive.

## Does NOT

- The fingerprint tools, ingest and evals still use the fixed names. Loading a new collection needs a matching
  ingest option. That is a separate change, and the load itself is Chris's to authorise.
- On the 0.4.0 rehearsal, `gill_search.py` also carries PR #9's two-copy code. The two will clash at merge;
  the merge resolves it.
- No collection is created, renamed or switched by this change. With the settings unset, the site reads
  exactly what it reads today.
