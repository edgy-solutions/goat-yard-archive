"""Passive, in-process per-stage LM health recorder for the RUNNING backend process.

Why this exists: in production the pod logs carry only uvicorn access lines, and
the only current window into per-stage health (expansion, entity lookup, answer
generation, verification) is debug: true on /api/search, which is not something
a production-safe monitor can turn on globally. This module gives a read-only
snapshot of cumulative per-stage counts for the current process, exposed at
GET /health/stages.

Safety is the entire point of this module, not an afterthought:

  * No raw text is ever stored. record_request takes the RAW exception string
    for expansion_error and immediately buckets it to a fixed cause key before
    anything is written to module state -- the raw string itself is discarded
    at the end of the call. Every other field is matched against a fixed
    allowlist derived from the code that produces it; anything unrecognised
    becomes the literal "other". This bounds memory use AND keeps arbitrary
    text (URLs, secrets, user query fragments) out of a response any operator
    can curl.
  * record_request never raises. A telemetry recorder that can 500 a user
    request is worse than no telemetry, so the whole body is wrapped in a
    broad try/except that swallows.

No I/O, no LM calls. A single threading.Lock guards the module-level counters.
"""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime, timezone
from typing import Optional


# ---------------------------------------------------------------------------
# Process identity, fixed once at import time.
# ---------------------------------------------------------------------------

_PID = os.getpid()
_COMMIT_SHA = os.environ.get("COMMIT_SHA", "unknown")
_STARTED_AT = datetime.now(timezone.utc)
_STARTED_MONOTONIC = time.monotonic()


# ---------------------------------------------------------------------------
# Allowlists. Each one is derived from the code that actually produces the
# value, not invented -- see the file:line noted above each set. A value not
# in its allowlist is recorded as "other".
# ---------------------------------------------------------------------------

# backend/main.py -- the fallback_kind / plain-local mirror values set in the
# BAML-expansion except block (ADR-0012 / ADR-0013 Part D dispatch) and the
# ADR-0014 fail-anchored gate. Split by MEANING, because D-005 was that all
# four drove the stage false and only a fault should:
#
#   "anchored_manifest_trusted"        main.py:680  designed RECOVERY -- the
#       punt was a coin-flip, the thesaurus fired, the anchored manifest is
#       kept. The branch exists BECAUSE the punt is unreliable, and taking it
#       successfully is the good outcome.
#   "poisoned_manifest_suppressed"     main.py:689  designed suppression
#       (ADR-0012): punt plus thesaurus drought, so the boost is dropped on
#       purpose.
#   "dedup_only"                       main.py:709  routine normalisation
#       (ADR-0008 step 2d): case-insensitive duplicates stripped.
#   "vector_tier_degraded_suppressed"  main.py:742  ADR-0014. The fault is in
#       ANOTHER stage -- entity_lookup records degraded_no_vector and goes
#       false on its own counter. Reading it as an expansion fault too is how
#       one infrastructure blip read as two unhealthy stages.
#
# The line numbers above drift; the born-test
# test_every_declared_fallback_kind_is_assigned_in_main checks both
# directions against main.py's source, which is the part that cannot drift.
EXPANSION_FALLBACK_FAULTLESS = frozenset({
    "anchored_manifest_trusted",
    "poisoned_manifest_suppressed",
    "dedup_only",
    "vector_tier_degraded_suppressed",
})

# Empty TODAY, and kept as a named set rather than left implicit: a future
# fallback kind that really is an expansion fault has a declared home, and
# adding one to EXPANSION_FALLBACK_FAULTLESS by reflex is then a choice
# somebody made rather than the only slot available.
EXPANSION_FALLBACK_FAULTS = frozenset()

EXPANSION_FALLBACK_KINDS = EXPANSION_FALLBACK_FAULTLESS | EXPANSION_FALLBACK_FAULTS

# backend/gill_search.py:609 -- get_relevant_entities returns exactly one of
# these two modes ("full" when the vector tier executed, "degraded_no_vector"
# when the embedding call failed and the lookup fell back to BM25/substring
# only).
ENTITY_LOOKUP_MODES = frozenset({
    "full",
    "degraded_no_vector",
})

# backend/degradation.py:37,53,54,55 -- the DEGRADED_* constants.
ANSWER_DEGRADED_REASONS = frozenset({
    "llm_timeout",
    "upstream_rate_limit",
    "assertion_failed",
    "generation_error",
})

# A stage can be in a FOURTH state, distinct from ok / degraded / not_run:
# the stage ran, and this build cannot say whether it was healthy. That is the
# case on the 0.3.x production line, which has no backend/degradation.py and no
# verification_failure local at all -- so there is nothing to read, and
# reporting "ok" would be a fabricated pass in the one tool built to detect
# fabricated health. A caller passes this sentinel instead of a reason.
UNOBSERVABLE = "__unobservable__"

# backend/bot.py:1265 -- the only verification_failure= value currently
# emitted by the bot.
VERIFICATION_FAILURE_KINDS = frozenset({
    "cited_sources_not_in_context",
})


# ---------------------------------------------------------------------------
# Build declarations (D-004 / D-005). Which bucket a stage is ELIGIBLE for is
# a property of this build, decided at import. It is never inferred from a
# counter, because that is what both defects were: `not_observable` membership
# came from whether the last request happened to pass the sentinel, and a
# designed suppression had nowhere to go but `false`.
#
# THE ASYMMETRY, stated because it is the whole design: a reported FAULT is
# taken at face value -- somebody observed it, so `false` is earned no matter
# what this build claims to be able to read. A reported HEALTH is not. "No
# fault seen" is not an observation of health when the build has nothing to
# read, which is the UNOBSERVABLE rationale from 0.3.2 carried through. So
# faults need no declaration and health claims are checked against one.
# ---------------------------------------------------------------------------

STAGE_NAMES = ("expansion", "entity_lookup", "answer", "verifier")

# Stages whose HEALTH this build can read, i.e. where a nominal outcome is a
# positive observation rather than an absence:
#
#   expansion      main.py assigns _expansion_error from the real exception in
#                  the BAML except block and leaves it None otherwise, so a
#                  clean expansion is observed.
#   entity_lookup  get_relevant_entities returns the mode on every call
#                  (gill_search.py), so every request observes it.
#
# NOT here, and why -- this is the 0.3.x fact D-004 and the 0.3.2 release
# record both name:
#
#   answer         there is no backend/degradation.py in this build. Its
#                  FAULTS are readable (backend/answer_failure.py, D-006) and
#                  are taken at face value by the asymmetry above; its health
#                  is not, so main.py passes UNOBSERVABLE on the nominal path.
#   verifier       nothing in this build emits verification_failure at all.
#
# Adding a signal source without adding the stage here is a visible omission:
# test_the_health_readable_declaration_matches_the_build fails.
HEALTH_READABLE = frozenset({"expansion", "entity_lookup"})

# Stages that can take a designed-suppression or designed-recovery branch in
# THIS build's code path. Expansion can because ADR-0012, ADR-0013 Part D and
# ADR-0014 are in it. A stage joins by declaration, so adding a suppression
# branch without declaring it here does not silently re-use `false` -- the
# kind lands outside every allowlist and the stage reads
# "unclassified_signal", which is an alarm with a different name.
DESIGN_SUPPRESSING_STAGES = frozenset({"expansion"})

# The buckets public_snapshot() returns alongside "stages". Every stage lands
# in exactly one of these or in "stages", and that is asserted on every call.
#
#   not_observable             this build cannot read the stage's health.
#   awaiting_first_observation observable, and nothing has run yet. D-004: this
#                              is NOT `false`. A cold process must not page
#                              anyone, and `false` is the value that pages.
#   suppressed_by_design       the stage took a designed suppression or a
#                              designed recovery. D-005: NOT `false`, and not
#                              `true` either -- it is neither health nor fault.
#   unclassified_signal        this build recorded something about the stage it
#                              cannot classify: a value outside every
#                              allowlist, a suppression from a stage that does
#                              not declare one, or a health claim for a stage
#                              whose health this build says it cannot read.
#                              Always a bug in the build, never a user-visible
#                              condition, and it alarms rather than defaulting
#                              either way.
PUBLIC_BUCKETS = (
    "not_observable",
    "awaiting_first_observation",
    "suppressed_by_design",
    "unclassified_signal",
)


# ---------------------------------------------------------------------------
# expansion_error cause bucketing. Mirrors evals/expansion_census.py error_class
# on purpose -- that script and this module are two readers of the same raw
# BAML exception text, and a bucket that drifted between them would make the
# two disagree about what "healthy" means.
# ---------------------------------------------------------------------------

# Built from chr(39) rather than a literal apostrophe character so this source
# file contains no apostrophes; functionally identical to matching the quote
# character the exception text actually wraps the variable name in.
_APOS = chr(39)
_ENV_VAR_EXTRACT_RE = re.compile(_APOS + r"([A-Z0-9_]+)" + _APOS)
_ENV_VAR_SHAPE_RE = re.compile(r"^[A-Z0-9_]{1,64}$")


def _bucket_expansion_error(msg: str) -> str:
    m = msg or ""
    if "requires environment variable" in m:
        tail = m[m.index("requires environment variable"):]
        var = _ENV_VAR_EXTRACT_RE.search(tail)
        if var and _ENV_VAR_SHAPE_RE.match(var.group(1)):
            return "missing_env_var:" + var.group(1)
        return "missing_env_var:unknown"
    if "404" in m:
        return "http_404"
    if "429" in m:
        return "http_429"
    if "timeout" in m.lower():
        return "timeout"
    return "other"


def _allow(value, allowed: frozenset) -> str:
    """Map value to itself if it is a string in allowed, else "other".

    isinstance is checked first so an unhashable garbage value (a dict, a
    list) never reaches the "in" test on a frozenset of strings, which would
    raise TypeError instead of just being an unrecognised value.
    """
    if isinstance(value, str) and value in allowed:
        return value
    return "other"


# ---------------------------------------------------------------------------
# Mutable state. One lock guards every read and write.
# ---------------------------------------------------------------------------

_lock = threading.Lock()


def _fresh_state() -> dict:
    return {
        "requests_recorded": 0,
        "expansion": {"ok": 0, "errored": 0, "causes": {}, "fallbacks": {}},
        "entity_lookup": {"modes": {}},
        # "not_run" is a THIRD state, kept separate from "ok" on purpose. A
        # request that exits before generation (no retrieval results, or no bot
        # configured) never exercised these stages, and counting that as "ok"
        # would fold "did not run" into "was healthy" -- the exact silence this
        # whole module exists to remove.
        "answer": {"ok": 0, "not_run": 0, "unobservable": 0, "degraded": {}},
        "verifier": {"ok": 0, "not_run": 0, "unobservable": 0, "failures": {}},
    }


_state = _fresh_state()


def _reset_for_tests() -> None:
    """Test-only reset of module state to a fresh snapshot.

    Not part of the production API. backend/test_stage_health.py imports this
    module directly (without importing backend/main.py, which pulls in
    Weaviate/DSPy) and calls this between tests because the counters are
    module-level and otherwise accumulate across tests in the same process.
    """
    global _state
    with _lock:
        _state = _fresh_state()


def _bump(bucket: dict, key: str) -> None:
    bucket[key] = bucket.get(key, 0) + 1


def record_request(
    *,
    expansion_error: Optional[str],
    expansion_fallback: Optional[str],
    entity_lookup_mode: Optional[str],
    answer_degraded: Optional[str],
    verification_failure: Optional[str],
    answer_ran: bool = True,
    verifier_ran: bool = True,
) -> None:
    """Record the per-stage outcome of one completed /api/search request.

    expansion_error is the RAW exception string and MUST NOT be stored -- it
    is bucketed to a cause key below and the raw text is discarded before
    this function returns. Every other argument is matched against a fixed
    allowlist; an unrecognised value becomes "other". A None value for
    answer_degraded, verification_failure, or expansion_error means that
    stage was healthy for this request.

    answer_ran / verifier_ran say whether the stage was REACHED on this
    request path at all. False counts into "not_run" and never into "ok" or
    "degraded": a request that exits on empty retrieval, or runs with no bot
    configured, did not exercise generation or verification, and reporting it
    as healthy would be a fabricated pass. They do not assert that every
    internal sub-check inside a reached stage executed -- see the residual
    named in docs/releases/RELEASE_0.3.2.md.

    Passing UNOBSERVABLE for answer_degraded or verification_failure says the
    stage RAN and this build cannot read its health. It counts into
    "unobservable" and never into "ok".

    Never raises: the whole body is wrapped in a broad except so a bug in
    telemetry can never turn into a failed response for a real user request.
    """
    try:
        with _lock:
            _state["requests_recorded"] += 1

            if expansion_error is None:
                _bump(_state["expansion"], "ok")
            else:
                _bump(_state["expansion"], "errored")
                msg = expansion_error if isinstance(expansion_error, str) else str(expansion_error)
                cause = _bucket_expansion_error(msg)
                _bump(_state["expansion"]["causes"], cause)

            if expansion_fallback is not None:
                kind = _allow(expansion_fallback, EXPANSION_FALLBACK_KINDS)
                _bump(_state["expansion"]["fallbacks"], kind)

            if entity_lookup_mode is not None:
                mode = _allow(entity_lookup_mode, ENTITY_LOOKUP_MODES)
                _bump(_state["entity_lookup"]["modes"], mode)

            if not answer_ran:
                _bump(_state["answer"], "not_run")
            elif answer_degraded == UNOBSERVABLE:
                _bump(_state["answer"], "unobservable")
            elif answer_degraded is None:
                _bump(_state["answer"], "ok")
            else:
                reason = _allow(answer_degraded, ANSWER_DEGRADED_REASONS)
                _bump(_state["answer"]["degraded"], reason)

            if not verifier_ran:
                _bump(_state["verifier"], "not_run")
            elif verification_failure == UNOBSERVABLE:
                _bump(_state["verifier"], "unobservable")
            elif verification_failure is None:
                _bump(_state["verifier"], "ok")
            else:
                kind = _allow(verification_failure, VERIFICATION_FAILURE_KINDS)
                _bump(_state["verifier"]["failures"], kind)
    except Exception:
        pass


def _stage_signals(s: dict) -> dict:
    """Fold the counters into four numbers per stage. Pure arithmetic.

    Every allowlist membership test is done HERE, in one place, so a value
    this build does not recognise cannot reach a bucket decision as if it
    had been understood:

      observations   the stage ran and something was recorded about it.
                     "not_run" is deliberately NOT an observation -- a stage
                     that was never reached has not been observed, which is
                     the third state this module already kept.
      faults         a recorded, allowlisted fault.
      designed       a recorded, allowlisted designed suppression or recovery.
      health_claims  a recorded claim that the stage was HEALTHY.
      unclassified   a recorded value outside every allowlist for the stage.
    """
    out = {}

    exp = s["expansion"]
    fb = exp["fallbacks"]
    out["expansion"] = {
        "observations": exp["ok"] + exp["errored"],
        "faults": exp["errored"] + sum(
            v for k, v in fb.items() if k in EXPANSION_FALLBACK_FAULTS),
        "designed": sum(
            v for k, v in fb.items() if k in EXPANSION_FALLBACK_FAULTLESS),
        "health_claims": exp["ok"],
        "unclassified": sum(
            v for k, v in fb.items() if k not in EXPANSION_FALLBACK_KINDS),
    }

    modes = s["entity_lookup"]["modes"]
    out["entity_lookup"] = {
        "observations": sum(modes.values()),
        # "degraded_no_vector" is a real fault: the embedding call failed and
        # the lookup served BM25/substring only.
        "faults": modes.get("degraded_no_vector", 0),
        "designed": 0,
        "health_claims": modes.get("full", 0),
        "unclassified": sum(
            v for k, v in modes.items() if k not in ENTITY_LOOKUP_MODES),
    }

    for name, fault_key, allowed in (
            ("answer", "degraded", ANSWER_DEGRADED_REASONS),
            ("verifier", "failures", VERIFICATION_FAILURE_KINDS)):
        st = s[name]
        bad = st[fault_key]
        out[name] = {
            "observations": st["ok"] + st["unobservable"] + sum(bad.values()),
            "faults": sum(v for k, v in bad.items() if k in allowed),
            "designed": 0,
            "health_claims": st["ok"],
            "unclassified": sum(v for k, v in bad.items() if k not in allowed),
        }

    return out


def public_snapshot() -> dict:
    """One value per outcome, for a production monitor. No counters.

    This is what GET /health/stages returns. `snapshot()` keeps every counter
    and stays the internal API; nothing exposes it over HTTP.

    `stages[name]` is a boolean and carries TWO outcomes and no others:

        False  observed and faulted.
        True   observed at least once, this build can read its health, and
               nothing non-nominal was recorded.

    Everything else is a NAMED bucket (see PUBLIC_BUCKETS above), because a
    boolean asked to carry a third meaning is D-004 and D-005 -- a cold
    process and a designed suppression both read as the alarm value. A stage
    in a bucket gets NO boolean: a consumer that reads `stages["answer"]`
    without checking gets a KeyError rather than a wrong answer, which is the
    error it should make.

    Ordering, highest precedence first, and each step is a claim:

      1. unclassified_signal -- a value this build cannot classify is never
         resolved toward either answer.
      2. False -- a reported fault is taken at face value (the asymmetry above)
         and outweighs any number of clean runs. Cumulative since process
         start, so a stage that faulted once stays false until restart; a rate
         belongs in a counter and this response has none.
      3. suppressed_by_design -- outweighs a clean run for the same reason a
         fault does: the alternative is that one clean request afterwards hides
         it. Also sticky, and also a counter's job if a rate is wanted.
      4. not_observable -- a build fact, so it outranks "nothing yet": on a
         cold process `answer` and `verifier` belong here, not in
         awaiting_first_observation, and they stay here afterwards.
      5. awaiting_first_observation -- observable, zero observations.
      6. True.

    The placement invariant is asserted on every call, so a future stage added
    to STAGE_NAMES without a path through this function 500s the operator
    endpoint instead of silently vanishing from the payload. That is
    deliberately unlike `record_request`, which never raises because it is on
    the user's request path; this one is not.
    """
    s = snapshot()
    sig = _stage_signals(s)

    stages = {}
    buckets = {name: [] for name in PUBLIC_BUCKETS}

    for name in STAGE_NAMES:
        g = sig[name]
        if g["unclassified"] > 0:
            buckets["unclassified_signal"].append(name)
        elif g["faults"] > 0:
            stages[name] = False
        elif g["designed"] > 0:
            # A suppression recorded for a stage that does not declare one is
            # the "wired without declaring" case: it is not health, it is not
            # a fault, and it must not pick either.
            if name in DESIGN_SUPPRESSING_STAGES:
                buckets["suppressed_by_design"].append(name)
            else:
                buckets["unclassified_signal"].append(name)
        elif name not in HEALTH_READABLE:
            # The build says this stage's health cannot be read. If a caller
            # claimed health anyway, the declaration and the code disagree --
            # report the disagreement rather than discarding the claim.
            if g["health_claims"] > 0:
                buckets["unclassified_signal"].append(name)
            else:
                buckets["not_observable"].append(name)
        elif g["observations"] == 0:
            buckets["awaiting_first_observation"].append(name)
        else:
            stages[name] = True

    placed = sorted(list(stages) + [n for b in buckets.values() for n in b])
    assert placed == sorted(STAGE_NAMES), (
        "every stage must land in stages or in exactly one bucket: placed %r "
        "for stages %r" % (placed, list(STAGE_NAMES)))

    out = {"stages": stages}
    for name in PUBLIC_BUCKETS:
        out[name] = sorted(buckets[name])
    return out


def snapshot() -> dict:
    """Return the current cumulative per-stage health snapshot.

    Returns a plain, JSON-serialisable dict. A fresh copy of every nested
    dict is taken under the lock so the caller cannot mutate module state
    through the returned object, and so a concurrent record_request cannot be
    observed mid-update.
    """
    with _lock:
        expansion = {
            "ok": _state["expansion"]["ok"],
            "errored": _state["expansion"]["errored"],
            "causes": dict(_state["expansion"]["causes"]),
            "fallbacks": dict(_state["expansion"]["fallbacks"]),
        }
        entity_lookup = {"modes": dict(_state["entity_lookup"]["modes"])}
        answer = {
            "ok": _state["answer"]["ok"],
            "not_run": _state["answer"]["not_run"],
            "unobservable": _state["answer"]["unobservable"],
            "degraded": dict(_state["answer"]["degraded"]),
        }
        verifier = {
            "ok": _state["verifier"]["ok"],
            "not_run": _state["verifier"]["not_run"],
            "unobservable": _state["verifier"]["unobservable"],
            "failures": dict(_state["verifier"]["failures"]),
        }
        requests_recorded = _state["requests_recorded"]

    return {
        "process": {
            "pid": _PID,
            "commit_sha": _COMMIT_SHA,
            "started_at": _STARTED_AT.isoformat(),
            "uptime_s": time.monotonic() - _STARTED_MONOTONIC,
        },
        "requests_recorded": requests_recorded,
        "expansion": expansion,
        "entity_lookup": entity_lookup,
        "answer": answer,
        "verifier": verifier,
    }
