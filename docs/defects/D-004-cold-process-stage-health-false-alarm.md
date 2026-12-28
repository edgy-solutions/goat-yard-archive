# D-004 — `/health/stages` alarms on a cold process

**Status**: fixed on branch `release-0.3.4`, 2026-11-22 (unreleased, not
deployed; the endpoint is still reachable only from inside the cluster -- see
*What this fix does NOT solve*). Originally scheduled for 0.3.4 by ruling
(Chris, 2026-10-18 consolidated, item 5).
**Found**: 2026-10-18, during the 0.3.3 smoke on gya-test.
**Observed on production**: 2026-10-25, during the 0.3.2 acceptance (see below).
**Affects**: 0.3.2 and 0.3.3 identically — `backend/stage_health.py` is
byte-identical across them, so this is **pre-existing, not a 0.3.3 regression**.
It was simply first witnessed on a pod young enough to be read before its first
request.

## What happens

A freshly started api process, before it has served any search request:

```
GET /health/stages
{"stages": {"expansion": false, "entity_lookup": false,
            "answer": false, "verifier": false},
 "not_observable": []}
```

After exactly one request, the same process:

```
{"stages": {"expansion": true, "entity_lookup": true},
 "not_observable": ["answer", "verifier"]}
```

`answer` and `verifier` move from **`false`** to **`not_observable`** — and
`not_observable` is where this build's own docstring says they always belong,
because the 0.3.x line cannot observe them at all. For the window between
process start and first request, a monitor sees **four stages alarming, two of
them about things this build can never report on**, and nothing in the response
distinguishes that from a real fault.

## Cause — the exact branch

`public_snapshot()` reads counters that are all zero on a cold process, and
zero-observation falls through to a fault verdict:

- `stages["expansion"]` requires `(ok + errored) > 0`; zero → `False`.
- `stages["entity_lookup"]` requires `sum(modes.values()) > 0`; zero → `False`.
- for `answer` and `verifier` the chain is
  `faulted → False`, `elif ok > 0 → True`, `elif unobservable > 0 → append to
  not_observable`, **`else → False`**. On a cold process no branch above the
  last one can fire, so the final `else` reports a fault.

`not_observable` is populated **per request**, from
`record_request(..., unobservable=...)`. It is therefore a fact about traffic
that has happened, when what it actually states is a fact about **the build**.
A property of the build is being derived from the request stream, so before the
first request it cannot be known — and the code answers "faulted" instead of
"not known".

This is the inverse shape of the usual failure: there is no channel for "nothing
observed yet", so the absent channel turns into a **confident alarm** rather
than a confident reading. The module's own `_fresh_state()` docstring makes the
same argument for `not_run` being a third state next to `ok`; the public
snapshot then collapses the third state it was given.

## Fix, as ruled

1. **Derive `not_observable` from the build at startup**, not from the request
   stream. Which stages this build can observe is a static property of the
   build; it belongs in a module-level declaration evaluated at import, so the
   answer is the same before the first request as after the millionth.
2. **A stage that is observable but has no observations yet is not `false`.** It
   needs the same third-outcome treatment — omitted from `stages`, or reported
   in its own bucket. `false` must mean "observed and faulted", nothing else,
   because `false` is what pages someone.

## Born-test

**A fresh process, zero requests, must produce no false alarm.** Start the app,
call `/health/stages` before anything else touches it, and assert that no stage
reports `false`, that `answer` and `verifier` appear in `not_observable`, and
that this holds *identically* before and after the first successful request. The
test has to run against a genuinely cold process — a suite that calls
`_reset_for_tests()` after an import that already served traffic is not cold,
and a check that cannot see the cold window has not tested it.

## Observed on production, 2026-10-25

The 0.3.2 acceptance on prod was run twice against the same pod, and the two
runs disagreed:

| run | pod state | `/health/stages` |
|---|---|---|
| 1 | cold -- no request served yet | every stage `false` |
| 2 | after one served request | `{"entity_lookup": true, "expansion": false}`, `not_observable: [answer, verifier]` |

Nothing was fixed between the two runs and nothing was deployed between them.
The only difference is that a request had been served. **This is the defect,
witnessed on production rather than inferred from gya-test** -- and it is worth
recording that the two environments behaved identically, which is what the
`stage_health.py`-is-byte-identical claim above predicted.

Two consequences, both now concrete:

1. **The acceptance has an undocumented precondition.** "Serve one request
   first" was not written down anywhere; a cold run reads as a failed release.
   It is now stated in `docs/releases/RELEASE_0.3.2.md` for 0.3.2, but the
   general fix is this defect, not a line of prose in each release's notes.
2. **`expansion: false` in run 2 is NOT an instance of this defect**, and the
   distinction matters for anyone triaging from the same output. That flag was
   false because the structural sentinel at `backend/main.py:518` raised on a
   legitimate model outcome (`entities_given_none_returned`) and
   `record_request` counted an `expansion_error`. Expansion ran and succeeded.
   D-004 is the zero-observation window; that is a boolean conflating "the
   stage faulted" with "a designed suppression fired". Two different problems
   producing the same `false`, which is itself the argument for giving this
   endpoint more than two states. **Filed separately as
   [D-005](D-005-stage-health-conflates-suppression-with-fault.md)** by ruling
   (Chris, 2026-10-25): a designed suppression and a stage fault must not share
   a value, and both entries' buckets are to be derived from the build rather
   than from the last request, in one pass.

## What this does NOT cover

- The real fault verdicts are unaffected: a faulted stage still reports `false`
  correctly. This is only about the zero-observation window.
- It does not make `answer` or `verifier` observable. That is a separate piece
  of work on the 0.3.x line's generation path, and this defect must not be
  closed by pretending otherwise.
- **Nothing alerts on `/health/stages` until this and D-005 are both fixed.**
  That is a standing rule, stated in `docs/releases/0.3.3.md` and in
  `docs/releases/RELEASE_0.3.2.md` on `release-0.3.2`, because an operator
  wiring a monitor does not read defect files. It lifts when both born-tests
  are green against a genuinely cold process, not when one of them is.
- No monitor is known to be polling `/health/stages` today, so the live impact
  is a latent one. That is a reason to fix it before something starts polling,
  not a reason to downgrade it. **Amended 2026-10-25: it is no longer purely
  latent.** It did not page a monitor, but it misinformed a human reading the
  endpoint during a production acceptance, which is the consumer this release
  built the endpoint for. A false alarm that only a person reads is still a
  false alarm.
## Fixed in 0.3.4 — what was decided

Fixed with [D-005](D-005-stage-health-conflates-suppression-with-fault.md) in
one pass, as ruled. They are the same defect in the data model — a boolean
asked to carry more than two outcomes — and fixing one alone would have left
the endpoint with a value that means two things.

`GET /health/stages` now returns one value per outcome:

```json
{"stages": {"expansion": true, "entity_lookup": true},
 "not_observable": ["answer", "verifier"],
 "awaiting_first_observation": [],
 "suppressed_by_design": [],
 "unclassified_signal": []}
```

**`false` means "observed and faulted" and nothing else.** That is the whole
fix. `false` is the value that pages someone, so a cold process, a designed
suppression and a build that cannot read a stage all had to leave it.

**`not_observable` is a build fact now, decided at import.** It was derived
from the request stream — membership came from whether the last request
happened to pass the `UNOBSERVABLE` sentinel — so on a cold process the list
was empty and all four stages fell through to the `else: False` arm. The
module declares `HEALTH_READABLE = {"expansion", "entity_lookup"}` and that
answer is the same before the first request and after the thousandth.

**A build declaration is checked against the build, not trusted.**
`test_the_HEALTH_READABLE_declaration_MATCHES_the_build` asserts `answer` is
declared unreadable *exactly while* there is no `backend/degradation.py`, that
`verifier` is declared unreadable *exactly while* no runtime module under
`backend/` emits a `verification_failure=` value, and that `main.py` records
the sentinel for every stage declared unreadable and for none declared
readable. Adding a signal source without declaring it fails the suite rather
than silently reporting a stage healthy.

**The fault/health asymmetry, stated because it is the design.** A reported
FAULT is taken at face value — somebody observed it, so `false` is earned
regardless of what the build claims it can read. A reported HEALTH is not:
"no fault seen" is not an observation of health when there is nothing to
read, which is the 0.3.2 `UNOBSERVABLE` rationale carried through. So faults
need no declaration and health claims are checked against one — a health claim
for a stage declared unreadable reports `unclassified_signal` instead of being
discarded.

**`awaiting_first_observation` is its own name.** A stage that is observable
and has not run yet is not healthy and is not faulted. `not_run` stays out of
the observation count for the same reason it was kept out of `ok` in 0.3.2: a
stage that was never reached has not been observed.

**The placement invariant is asserted on every call.** Every stage lands in
`stages` or in exactly one bucket, and `public_snapshot` raises if it does
not. That is deliberately unlike `record_request`, which never raises because
it sits on the user's request path; this one is an operator endpoint, and a
500 saying the module cannot produce a consistent answer beats a payload with
a stage quietly missing from it.

**Born-tests: the cold read happens in a fresh interpreter.** D-004's
acceptance says a suite calling `_reset_for_tests()` after an import that
already served traffic is not cold, and `backend/test_stage_health.py` is
exactly such a suite — by the time any test runs, the module has been
imported and other tests have recorded into it. So the cold tests spawn a
child interpreter that imports `stage_health` and calls `public_snapshot()`
before anything touches it. The child prints `requests_recorded` alongside
the cold read as the witness that it really was zero, because a cold claim
with no count behind it is prose, and
`test_the_cold_probe_is_actually_COLD` asserts the probe's own source
contains no `_reset_for_tests` — the guard on the guard.

`backend/test_stage_health.py` 31 → 51. Three existing tests were rewritten
rather than deleted, each keeping its original reasoning as the thing being
corrected: the cold-process test asserted every stage reads `false` (that IS
this defect), the fallback-without-error test asserted `false` on a reason
D-005 shows to be wrong, and the name-and-boolean test passed `None` for
`answer`/`verifier`, which on this build is a health claim for a stage whose
health it cannot read.

**Mutation run**: `backend/mutate_d004_d005_born_test.py`, 16 mutations, all
behaving as declared. Both defects put back; the two overcorrections (a
suppression reading green, the real fault channel dropped); an unclassifiable
value resolved toward green; a health claim silently discarded; the
declarations emptied, widened and narrowed; `main.py` claiming verifier
health; a stage dropped from `STAGE_NAMES` and a stage added with no path
through the projection; the cold probe reaching for `_reset_for_tests`; and
the pinned test count.

**One of those found a hole in a check rather than in the fix**, before any
mutation ran. The verifier-producer scan excluded `test_*.py` and then read
the new mutation harness, which quotes
`verification_failure=stage_health.UNOBSERVABLE` as mutation text — so it
called a harness a producer and failed the suite. The scan's population was
wrong: it asked "does any `.py` under `backend/` emit this?" when the question
is "does anything in this BUILD emit it?" The fix is to the check: exclusions
are named with a reason, each harness is asserted absent from `main.py`'s
imports so a module cannot escape the real question by being named like one,
and the scanned population is counted (`> 5`) because a scan over an empty set
reports no producers and passes on nothing.

## What this fix does NOT solve

- **Nothing is deployed, and the born-test is not a request.** The cold window
  is exercised at the module in a fresh interpreter; nothing here started
  uvicorn or served an HTTP request. The route is tied to the module by a
  source assertion (`return stage_health.public_snapshot()`), which is a
  statement about source text. The 0.3.4 gate run has to `curl
  /health/stages` on a **freshly rolled pod before any request reaches it**,
  then again after one served request, and compare — and the probe must not
  itself be what warms the process.
- **The standing rule does not lift in production.** "Nothing alerts on
  `/health/stages` until this and D-005 are both fixed" lifts when both
  born-tests are green against a genuinely cold process. They are green in
  this repo as of 2026-11-22. Production is still running 0.3.2/0.3.3 code,
  where the defect is intact, so the rule stays in force there until 0.3.4 is
  deployed and the gate run reads a cold pod.
- **The endpoint this fix unblocks still has no route from outside the
  cluster.** The route is registered at `/health/stages` (`backend/main.py`
  line 1238), and the chart's default values route `/api` to the api service
  and `/` to the UI, so an external monitor asking for `/health/stages` is
  answered by the frontend. `docs/releases/0.3.2.md:40` found this at the
  time; the production values are in Chris's `~/.gya` and are operator-only,
  so the chart default and that record are what this rests on. Line 48 of
  the same record says **0.3.3 adds `/api/health/stages` additively** -- there
  is no such route in this build and 0.3.3's own record does not claim it
  landed, so it is a planned item that did not land, with nothing falsely
  claiming it did. Not
  in 0.3.4's scope, not added here, and named so the gap is not rediscovered
  as a surprise during the gate run.
- **Both `false` and `suppressed_by_design` are sticky.** They are cumulative
  since process start, so a stage that faulted or suppressed once never
  returns to `true` without a restart. A monitor reads "ever happened", not a
  rate. Deliberate at this granularity — a rate belongs in a counter, and this
  payload has none — but it means a single transient keeps a stage out of
  `stages` for the life of the pod.
- **Five keys where there were two.** Every added key is another thing a
  consumer can read wrongly, and the specific hazard is a cold pod: `stages`
  is now `{}` there, which a naive consumer could read as "no stages exist"
  rather than "nothing has run yet". The KeyError-over-wrong-answer property
  is what guards it, and that is a guard against reading the wrong key, not
  against misreading an empty dict.
- **`not_run` is still invisible in the public projection.** A process whose
  every request exited on empty retrieval has `answer`/`verifier` in
  `not_observable` by build, and the fact that they were never *reached* on
  any request path is not expressible in the payload. That distinction lives
  in `snapshot()` and is one import away in-process.
- **It does not fix [D-003](D-003-retry-bound-declared-not-observed.md).** A
  stage that succeeded after retries is still indistinguishable from one that
  succeeded first time; flaky transport versus broken transport is a third
  conflation with its own entry.
- **No retrieval or answer behaviour changed.** Whether a sentinel punt should
  be recorded as an expansion error at all is the answer-quality question
  D-005 carries into the paired gate run, and no branch was touched.
