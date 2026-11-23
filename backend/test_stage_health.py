"""Born-tests for backend/stage_health.py (the per-stage LM health recorder for
GET /health/stages).

    python backend/test_stage_health.py

This file imports backend/stage_health.py directly, by inserting backend/ onto
sys.path and importing the bare module name -- NOT by importing backend/main.py,
which pulls in Weaviate/DSPy and would make this file unusable as a fast unit
check. The source-assertion tests near the bottom read backend/main.py as plain
text instead (the style backend/test_typed_channels.py already uses for the
same reason).

stage_health keeps module-level counters, so tests call the private
stage_health._reset_for_tests() helper (documented in that module, not part of
its production API) at the start of every test to avoid cross-test leakage in
this one process.
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import subprocess
import sys
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import stage_health as sh  # noqa: E402

_MAIN = io.open(os.path.join(_HERE, "main.py"), encoding="utf-8").read()


# --------------------------------------------------------------------------
# 1. Fresh snapshot: shape and zero counters.
# --------------------------------------------------------------------------

def test_fresh_snapshot_shape_and_zero_counters():
    sh._reset_for_tests()
    snap = sh.snapshot()

    assert set(snap.keys()) == {
        "process", "requests_recorded", "expansion", "entity_lookup",
        "answer", "verifier",
    }
    assert set(snap["process"].keys()) == {"pid", "commit_sha", "started_at", "uptime_s"}
    assert set(snap["expansion"].keys()) == {"ok", "errored", "causes", "fallbacks"}
    assert set(snap["entity_lookup"].keys()) == {"modes"}
    assert set(snap["answer"].keys()) == {"ok", "not_run", "unobservable", "degraded"}
    assert set(snap["verifier"].keys()) == {"ok", "not_run", "unobservable", "failures"}

    assert snap["requests_recorded"] == 0
    assert snap["expansion"]["ok"] == 0
    assert snap["expansion"]["errored"] == 0
    assert snap["expansion"]["causes"] == {}
    assert snap["expansion"]["fallbacks"] == {}
    assert snap["entity_lookup"]["modes"] == {}
    assert snap["answer"]["ok"] == 0
    assert snap["answer"]["not_run"] == 0
    assert snap["answer"]["unobservable"] == 0
    assert snap["answer"]["degraded"] == {}
    assert snap["verifier"]["ok"] == 0
    assert snap["verifier"]["not_run"] == 0
    assert snap["verifier"]["unobservable"] == 0
    assert snap["verifier"]["failures"] == {}


# --------------------------------------------------------------------------
# 2. The safety property: a secret + a URL in the raw exception text must
#    never reach the snapshot, only the bucketed cause key.
# --------------------------------------------------------------------------

def test_missing_env_var_bucketing_hides_secret_and_url():
    sh._reset_for_tests()
    apos = chr(39)
    msg = (
        "LLM client " + apos + "LocalRouter" + apos +
        " requires environment variable " + apos + "LITELLM_PROXY_URL" + apos +
        " to be set but it is not (tried http://user:sk-SECRET123@proxy.internal:4000/v1)"
    )
    sh.record_request(
        expansion_error=msg, expansion_fallback=None, entity_lookup_mode=None,
        answer_degraded=None, verification_failure=None,
    )
    snap = sh.snapshot()
    assert snap["expansion"]["causes"] == {"missing_env_var:LITELLM_PROXY_URL": 1}

    dumped = json.dumps(snap)
    assert "sk-SECRET123" not in dumped
    assert "proxy.internal" not in dumped
    assert "http" not in dumped


# --------------------------------------------------------------------------
# 3. An unrecognised expansion error buckets to "other" and is not echoed.
# --------------------------------------------------------------------------

def test_unrecognised_expansion_error_buckets_to_other_and_hides_text():
    sh._reset_for_tests()
    secret_text = "CompletelyUnrecognisedFailureMode_xyz_secret_token_qqq"
    sh.record_request(
        expansion_error=secret_text, expansion_fallback=None, entity_lookup_mode=None,
        answer_degraded=None, verification_failure=None,
    )
    snap = sh.snapshot()
    assert snap["expansion"]["causes"] == {"other": 1}
    assert secret_text not in json.dumps(snap)


# --------------------------------------------------------------------------
# 4. Unrecognised values for every other allowlisted field bucket to "other"
#    and their text is not echoed either. One field per test.
# --------------------------------------------------------------------------

def test_unrecognised_expansion_fallback_buckets_to_other():
    sh._reset_for_tests()
    junk = "totally_unknown_fallback_kind_secret"
    sh.record_request(
        expansion_error=None, expansion_fallback=junk, entity_lookup_mode=None,
        answer_degraded=None, verification_failure=None,
    )
    snap = sh.snapshot()
    assert snap["expansion"]["fallbacks"] == {"other": 1}
    assert junk not in json.dumps(snap)


def test_unrecognised_entity_lookup_mode_buckets_to_other():
    sh._reset_for_tests()
    junk = "totally_unknown_mode_secret"
    sh.record_request(
        expansion_error=None, expansion_fallback=None, entity_lookup_mode=junk,
        answer_degraded=None, verification_failure=None,
    )
    snap = sh.snapshot()
    assert snap["entity_lookup"]["modes"] == {"other": 1}
    assert junk not in json.dumps(snap)


def test_unrecognised_answer_degraded_buckets_to_other():
    sh._reset_for_tests()
    junk = "totally_unknown_degraded_reason_secret"
    sh.record_request(
        expansion_error=None, expansion_fallback=None, entity_lookup_mode=None,
        answer_degraded=junk, verification_failure=None,
    )
    snap = sh.snapshot()
    assert snap["answer"]["degraded"] == {"other": 1}
    assert junk not in json.dumps(snap)


def test_unrecognised_verification_failure_buckets_to_other():
    sh._reset_for_tests()
    junk = "totally_unknown_verification_failure_secret"
    sh.record_request(
        expansion_error=None, expansion_fallback=None, entity_lookup_mode=None,
        answer_degraded=None, verification_failure=junk,
    )
    snap = sh.snapshot()
    assert snap["verifier"]["failures"] == {"other": 1}
    assert junk not in json.dumps(snap)


# --------------------------------------------------------------------------
# 5. Boundedness: 500 distinct junk expansion-error strings (none matching a
#    known bucket pattern) must all collapse to "other", keeping the whole
#    snapshot small regardless of how much distinct raw text is thrown at it.
# --------------------------------------------------------------------------

def _letters_only_junk(i: int) -> str:
    # Base-26, letters only -- no digits anywhere, so this can never
    # accidentally contain "404" or "429" the way a decimal index could
    # (e.g. i=404 or i=429 would otherwise self-sabotage the "other" bucket).
    digits = "abcdefghijklmnopqrstuvwxyz"
    out = []
    n = i
    for _ in range(4):
        out.append(digits[n % 26])
        n //= 26
    return "junk cause " + "".join(out) + " does not match any known bucket"


def test_boundedness_under_500_distinct_junk_causes():
    sh._reset_for_tests()
    for i in range(500):
        sh.record_request(
            expansion_error=_letters_only_junk(i),
            expansion_fallback=None, entity_lookup_mode=None,
            answer_degraded=None, verification_failure=None,
        )
    snap = sh.snapshot()
    total_keys = 0
    for section in ("expansion", "entity_lookup", "answer", "verifier"):
        for sub in snap[section].values():
            if isinstance(sub, dict):
                total_keys += len(sub)
    assert total_keys < 40, total_keys
    assert snap["expansion"]["causes"] == {"other": 500}


# --------------------------------------------------------------------------
# 6. Counts accumulate correctly across a known mixed sequence.
# --------------------------------------------------------------------------

def test_counts_accumulate_correctly_across_mixed_sequence():
    sh._reset_for_tests()
    apos = chr(39)
    env_msg = "requires environment variable " + apos + "LITELLM_PROXY_URL" + apos

    sh.record_request(
        expansion_error=None, expansion_fallback=None,
        entity_lookup_mode="full", answer_degraded=None,
        verification_failure=None,
    )
    sh.record_request(
        expansion_error=env_msg, expansion_fallback="vector_tier_degraded_suppressed",
        entity_lookup_mode="degraded_no_vector", answer_degraded="llm_timeout",
        verification_failure="cited_sources_not_in_context",
    )
    sh.record_request(
        expansion_error=env_msg, expansion_fallback="vector_tier_degraded_suppressed",
        entity_lookup_mode="degraded_no_vector", answer_degraded="llm_timeout",
        verification_failure="cited_sources_not_in_context",
    )
    sh.record_request(
        expansion_error=None, expansion_fallback="dedup_only",
        entity_lookup_mode="full", answer_degraded="upstream_rate_limit",
        verification_failure=None,
    )

    snap = sh.snapshot()
    assert snap["requests_recorded"] == 4
    assert snap["expansion"]["ok"] == 2
    assert snap["expansion"]["errored"] == 2
    assert snap["expansion"]["causes"] == {"missing_env_var:LITELLM_PROXY_URL": 2}
    assert snap["expansion"]["fallbacks"] == {
        "vector_tier_degraded_suppressed": 2, "dedup_only": 1,
    }
    assert snap["entity_lookup"]["modes"] == {"full": 2, "degraded_no_vector": 2}
    assert snap["answer"]["ok"] == 1
    assert snap["answer"]["degraded"] == {"llm_timeout": 2, "upstream_rate_limit": 1}
    assert snap["verifier"]["ok"] == 2
    assert snap["verifier"]["failures"] == {"cited_sources_not_in_context": 2}


# --------------------------------------------------------------------------
# 7. A fully healthy request increments every ok counter and the full mode.
# --------------------------------------------------------------------------

def test_fully_healthy_request_increments_ok_and_full_mode():
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=None, expansion_fallback=None,
        entity_lookup_mode="full", answer_degraded=None,
        verification_failure=None,
    )
    snap = sh.snapshot()
    assert snap["expansion"]["ok"] == 1
    assert snap["answer"]["ok"] == 1
    assert snap["verifier"]["ok"] == 1
    assert snap["entity_lookup"]["modes"]["full"] == 1


# --------------------------------------------------------------------------
# 8. record_request must never raise, even on garbage (non-string) input.
# --------------------------------------------------------------------------

def test_record_request_does_not_raise_on_garbage_input():
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=object(), expansion_fallback={"a": 1},
        entity_lookup_mode=12345, answer_degraded=["x"],
        verification_failure=3.14,
    )
    snap = sh.snapshot()
    json.dumps(snap)  # must not raise


# --------------------------------------------------------------------------
# 9. snapshot() is JSON-serialisable and process.commit_sha is a string.
# --------------------------------------------------------------------------

def test_snapshot_is_json_serializable_and_commit_sha_is_str():
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=None, expansion_fallback=None,
        entity_lookup_mode="full", answer_degraded=None,
        verification_failure=None,
    )
    snap = sh.snapshot()
    dumped = json.dumps(snap)
    assert isinstance(dumped, str)
    assert isinstance(snap["process"]["commit_sha"], str)


# --------------------------------------------------------------------------
# 10. Source assertions over backend/main.py, read as text (the style
#     backend/test_typed_channels.py uses for the same Weaviate/DSPy reason).
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# 7. not_run is a third state. A request that never reached generation must
#    not be counted as a healthy generation.
# --------------------------------------------------------------------------

def test_not_run_is_a_third_state_and_never_counts_as_ok():
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=None, expansion_fallback=None,
        entity_lookup_mode="full", answer_degraded=None,
        verification_failure=None, answer_ran=False, verifier_ran=False,
    )
    snap = sh.snapshot()
    assert snap["requests_recorded"] == 1, snap
    assert snap["answer"]["not_run"] == 1, snap["answer"]
    assert snap["answer"]["ok"] == 0, snap["answer"]
    assert snap["answer"]["degraded"] == {}, snap["answer"]
    assert snap["verifier"]["not_run"] == 1, snap["verifier"]
    assert snap["verifier"]["ok"] == 0, snap["verifier"]
    assert snap["verifier"]["failures"] == {}, snap["verifier"]
    # the stages that DID run on that path are still recorded
    assert snap["entity_lookup"]["modes"] == {"full": 1}, snap["entity_lookup"]
    assert snap["expansion"]["ok"] == 1, snap["expansion"]


def test_not_run_wins_over_a_degraded_reason_passed_alongside_it():
    # Defensive: if a caller ever passes both, "the stage did not run" is the
    # stronger statement and must not be overwritten by a reason the stage
    # could not have produced.
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=None, expansion_fallback=None, entity_lookup_mode=None,
        answer_degraded="llm_timeout", verification_failure="cited_sources_not_in_context",
        answer_ran=False, verifier_ran=False,
    )
    snap = sh.snapshot()
    assert snap["answer"]["degraded"] == {}, snap["answer"]
    assert snap["answer"]["not_run"] == 1, snap["answer"]
    assert snap["verifier"]["failures"] == {}, snap["verifier"]
    assert snap["verifier"]["not_run"] == 1, snap["verifier"]


def test_an_empty_retrieval_exit_still_reports_its_expansion_cause():
    # The shape of the empty-retrieval call site in main.py: expansion failed,
    # nothing was retrieved, generation never ran. The cause must still be
    # visible -- that exit is how a dead expansion stage would hide.
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=(
            "LLM client (LocalRouter) requires environment variable "
            "'LITELLM_PROXY_URL' to be set but it is not"),
        expansion_fallback="dedup_only", entity_lookup_mode="full",
        answer_degraded=None, verification_failure=None,
        answer_ran=False, verifier_ran=False,
    )
    snap = sh.snapshot()
    assert snap["expansion"]["errored"] == 1, snap["expansion"]
    assert snap["expansion"]["causes"] == {"missing_env_var:LITELLM_PROXY_URL": 1}, snap["expansion"]
    assert snap["expansion"]["fallbacks"] == {"dedup_only": 1}, snap["expansion"]
    assert snap["answer"]["not_run"] == 1, snap["answer"]


def test_unobservable_is_a_fourth_state_and_never_counts_as_ok():
    # The 0.3.x production line has no degradation.py and no
    # verification_failure local, so those two stages RAN and cannot be read.
    # "ok" would be a fabricated pass; "not_run" would be a false statement
    # about what happened.
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=None, expansion_fallback="dedup_only",
        entity_lookup_mode="full",
        answer_degraded=sh.UNOBSERVABLE,
        verification_failure=sh.UNOBSERVABLE,
    )
    snap = sh.snapshot()
    assert snap["answer"]["unobservable"] == 1, snap["answer"]
    assert snap["answer"]["ok"] == 0, snap["answer"]
    assert snap["answer"]["not_run"] == 0, snap["answer"]
    assert snap["answer"]["degraded"] == {}, snap["answer"]
    assert snap["verifier"]["unobservable"] == 1, snap["verifier"]
    assert snap["verifier"]["ok"] == 0, snap["verifier"]
    assert snap["verifier"]["failures"] == {}, snap["verifier"]
    # the observable stages are unaffected
    assert snap["expansion"]["ok"] == 1, snap["expansion"]
    assert snap["entity_lookup"]["modes"] == {"full": 1}, snap["entity_lookup"]


def test_the_unobservable_sentinel_never_appears_in_the_snapshot_json():
    # It is a wire sentinel, not a bucket label. If it leaked into a degraded
    # reason key it would read as a real degradation reason to an operator.
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=None, expansion_fallback=None, entity_lookup_mode=None,
        answer_degraded=sh.UNOBSERVABLE, verification_failure=sh.UNOBSERVABLE,
    )
    blob = json.dumps(sh.snapshot())
    assert sh.UNOBSERVABLE not in blob, blob
    assert "__" not in blob, blob


def test_not_run_wins_over_unobservable():
    # Both say "no health reading", but "did not run" is the stronger and more
    # specific statement and must not be masked.
    sh._reset_for_tests()
    sh.record_request(
        expansion_error=None, expansion_fallback=None, entity_lookup_mode=None,
        answer_degraded=sh.UNOBSERVABLE, verification_failure=sh.UNOBSERVABLE,
        answer_ran=False, verifier_ran=False,
    )
    snap = sh.snapshot()
    assert snap["answer"]["not_run"] == 1 and snap["answer"]["unobservable"] == 0, snap["answer"]
    assert snap["verifier"]["not_run"] == 1 and snap["verifier"]["unobservable"] == 0, snap["verifier"]


def test_source_has_health_stages_route():
    assert '@app.get("/health/stages")' in _MAIN


def test_source_health_route_unchanged():
    assert 'return {"status": "ok", "service": "goat-yard-archive"}' in _MAIN


def test_source_records_on_every_search_response_exit():
    # Derived, not a pinned snapshot: a search request that returns without
    # recording is invisible in the snapshot, so the number of call sites has
    # to equal the number of SearchResponse exits. Add a third exit without a
    # record call and this fails. It was 1-to-2 when this route was first
    # written -- the empty-retrieval exit returned unrecorded.
    exits = _MAIN.count("return SearchResponse(")
    calls = _MAIN.count("stage_health.record_request(")
    assert exits >= 2, exits
    assert calls == exits, (calls, exits)


def test_source_expansion_error_assigned_outside_stages_capture_guard():
    marker = "_expansion_error = str(e)"
    assert _MAIN.count(marker) == 1

    idx = _MAIN.index(marker)
    line_start = _MAIN.rfind("\n", 0, idx) + 1
    line_end = _MAIN.index("\n", idx)
    assign_line = _MAIN[line_start:line_end]
    assign_indent = len(assign_line) - len(assign_line.lstrip(" "))

    guard_marker = "if stages_capture is not None:"
    guard_idx = _MAIN.rfind(guard_marker, 0, idx)
    assert guard_idx != -1, "no preceding stages_capture guard found"
    guard_line_start = _MAIN.rfind("\n", 0, guard_idx) + 1
    guard_line_end = _MAIN.index("\n", guard_idx)
    guard_line = _MAIN[guard_line_start:guard_line_end]
    guard_indent = len(guard_line) - len(guard_line.lstrip(" "))

    # Same indentation as the guard line itself means a SIBLING statement,
    # not a statement inside the guard's body (which would be indented
    # four spaces deeper).
    assert assign_indent == guard_indent, (assign_indent, guard_indent)


# --------------------------------------------------------------------------
# 13. The PUBLIC projection: GET /health/stages returns name + boolean only.
# --------------------------------------------------------------------------

_COUNTER_WORDS = ("requests_recorded", "errored", "causes", "fallbacks",
                  "modes", "unobservable", "not_run", "degraded", "failures",
                  "pid", "commit_sha", "started_at", "uptime_s")


def test_public_snapshot_is_NAME_and_BOOLEAN_only():
    # UNOBSERVABLE for answer/verifier because that is what main.py records on
    # this build. Passing None would be a HEALTH CLAIM for a stage whose
    # health this build declares it cannot read, which now reports as
    # unclassified_signal -- see the test for that case below.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback=None,
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    assert set(pub) == {"stages"} | set(sh.PUBLIC_BUCKETS), pub
    assert pub["stages"] == {"expansion": True, "entity_lookup": True}, pub
    for k, v in pub["stages"].items():
        assert isinstance(v, bool), (k, type(v).__name__)
    blob = json.dumps(pub)
    # Not "no counters by inspection": the counter NAMES must not appear at
    # all, so a future field that carries one has to fail here first.
    for word in _COUNTER_WORDS:
        assert word not in blob, (word, blob)
    assert not any(ch.isdigit() for ch in blob), blob


def test_a_stage_that_NEVER_RAN_is_AWAITING_and_is_NOT_false():
    # D-004. This test previously asserted every stage reads `false` on a cold
    # process, on the reasoning that a green light meaning "nothing has
    # happened yet" is the silence this module exists to remove. The first
    # half of that still holds -- a stage that never ran must not read `true`.
    # The second half was wrong: `false` is the value that PAGES someone, so
    # a cold process rang the alarm on every stage. It gets its own name now.
    sh._reset_for_tests()
    pub = sh.public_snapshot()
    assert pub["stages"] == {}, pub
    assert False not in pub["stages"].values(), pub
    assert pub["awaiting_first_observation"] == ["entity_lookup", "expansion"], pub
    # A build fact outranks "nothing yet": these two are unreadable on this
    # build whether or not anything has run.
    assert pub["not_observable"] == ["answer", "verifier"], pub
    assert pub["suppressed_by_design"] == [], pub
    assert pub["unclassified_signal"] == [], pub


def test_ONE_fault_outweighs_many_clean_runs_in_this_process():
    sh._reset_for_tests()
    sh.record_request(expansion_error="boom 429", expansion_fallback="dedup_only",
                      entity_lookup_mode="full", answer_degraded="llm_timeout",
                      verification_failure="cited_sources_not_in_context")
    for _ in range(50):
        sh.record_request(expansion_error=None, expansion_fallback=None,
                          entity_lookup_mode="full", answer_degraded=None,
                          verification_failure=None)
    pub = sh.public_snapshot()
    assert pub["stages"] == {"expansion": False, "entity_lookup": True,
                             "answer": False, "verifier": False}, pub
    # The counters are still there for whoever needs the rate.
    assert sh.snapshot()["answer"]["ok"] == 50, sh.snapshot()["answer"]


def test_a_stage_this_BUILD_CANNOT_OBSERVE_gets_no_boolean_and_is_NAMED():
    # What main.py actually records on the 0.3.x line: no degradation.py and no
    # verification_failure to read, so every request reports UNOBSERVABLE. false
    # would be an alarm that can never clear; true would be a fabricated pass in
    # the one tool built to detect fabricated health.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback=None,
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    assert pub["stages"] == {"expansion": True, "entity_lookup": True}, pub
    assert pub["not_observable"] == ["answer", "verifier"], pub
    for name in ("answer", "verifier"):
        try:
            pub["stages"][name]
        except KeyError:
            pass
        else:
            raise AssertionError("%s got a boolean it did not earn" % name)


def test_a_FAULT_wins_over_UNOBSERVABLE_so_the_stage_reads_FALSE():
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback=None,
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    sh.record_request(expansion_error=None, expansion_fallback=None,
                      entity_lookup_mode="full", answer_degraded="llm_timeout",
                      verification_failure="cited_sources_not_in_context")
    pub = sh.public_snapshot()
    assert pub["stages"]["answer"] is False, pub
    assert pub["stages"]["verifier"] is False, pub
    assert pub["not_observable"] == [], pub


def test_a_DEGRADED_entity_lookup_mode_is_not_healthy_even_mixed_with_full():
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback=None,
                      entity_lookup_mode="degraded_no_vector",
                      answer_degraded=None, verification_failure=None)
    assert sh.public_snapshot()["stages"]["entity_lookup"] is False
    for _ in range(10):
        sh.record_request(expansion_error=None, expansion_fallback=None,
                          entity_lookup_mode="full", answer_degraded=None,
                          verification_failure=None)
    assert sh.public_snapshot()["stages"]["entity_lookup"] is False


def test_an_expansion_FALLBACK_with_no_recorded_ERROR_is_not_a_FAULT():
    # D-005. This test asserted `false` and said the state should be
    # unreachable because a fallback is only ever recorded in the except
    # block. That reason was wrong: vector_tier_degraded_suppressed is
    # assigned OUTSIDE the except, on the BAML-SUCCESS path, and main.py says
    # so at its own assignment. So fallback-without-error is a documented
    # path, and the honest reading is neither health nor fault.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback="dedup_only",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    snap = sh.snapshot()
    assert snap["expansion"]["errored"] == 0 and snap["expansion"]["fallbacks"], snap
    pub = sh.public_snapshot()
    assert "expansion" not in pub["stages"], pub
    assert pub["suppressed_by_design"] == ["expansion"], pub


def test_public_snapshot_is_json_serialisable_and_has_no_sentinel():
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback=None,
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    blob = json.dumps(sh.public_snapshot())
    assert sh.UNOBSERVABLE not in blob, blob
    assert "__" not in blob, blob


def test_source_health_stages_route_returns_the_PUBLIC_projection():
    # Matched with the "return " prefix on purpose: the route's docstring names
    # stage_health.snapshot() to say where the counters went, and a bare
    # substring probe would be satisfied by that sentence -- the hazard that
    # bit twice on 2026-10-11 in evals/.
    assert "return stage_health.public_snapshot()" in _MAIN
    assert _MAIN.count("return stage_health.snapshot()") == 0, \
        "the route still returns the full counter snapshot"

# --------------------------------------------------------------------------
# 9. D-004 and D-005: one value per outcome.
#
# Every test below asserts something the old boolean could not say. The cold
# ones run in a FRESH INTERPRETER on purpose -- see the comment on
# _COLD_PROBE.
# --------------------------------------------------------------------------

# D-004's acceptance says the test has to run against a genuinely cold
# process, and that a suite calling _reset_for_tests() after an import that
# already served traffic is not cold. This file is exactly such a suite: by
# the time any test runs, stage_health has been imported and other tests have
# recorded requests into it. _reset_for_tests() restores the COUNTERS and
# cannot restore import-time state, so it cannot witness the cold window.
#
# So the cold read happens in a child interpreter that imports the module and
# calls public_snapshot() before anything touches it. The child prints
# requests_recorded alongside the cold read as the witness that it really was
# zero -- a cold claim with no count behind it is prose.
_COLD_PROBE = r"""
import json, sys
sys.path.insert(0, %r)
import stage_health as sh

out = {"requests_at_cold_read": sh.snapshot()["requests_recorded"],
       "cold": sh.public_snapshot()}

sh.record_request(expansion_error=None, expansion_fallback=None,
                  entity_lookup_mode="full",
                  answer_degraded=sh.UNOBSERVABLE,
                  verification_failure=sh.UNOBSERVABLE)

out["requests_at_warm_read"] = sh.snapshot()["requests_recorded"]
out["warm"] = sh.public_snapshot()
print(json.dumps(out))
"""


def _cold_probe():
    p = subprocess.run([sys.executable, "-c", _COLD_PROBE % _HERE],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)
    return json.loads(p.stdout.strip().splitlines()[-1])


def test_the_cold_probe_is_actually_COLD():
    # The guard on the guard. If the probe ever grows a _reset_for_tests()
    # call it is no longer testing the cold window, and a probe that cannot
    # see the failure passes on nothing.
    assert "_reset_for_tests" not in _COLD_PROBE, _COLD_PROBE
    assert "public_snapshot()" in _COLD_PROBE
    got = _cold_probe()
    assert got["requests_at_cold_read"] == 0, got
    assert got["requests_at_warm_read"] == 1, got


def test_a_COLD_process_raises_NO_false_alarm():
    # D-004, witnessed on production 2026-10-25: a freshly rolled pod served
    # {"expansion": false, "entity_lookup": false, "answer": false,
    #  "verifier": false} with nothing wrong with it.
    cold = _cold_probe()["cold"]
    assert False not in cold["stages"].values(), cold
    assert cold["unclassified_signal"] == [], cold


def test_a_COLD_process_names_answer_and_verifier_as_UNOBSERVABLE():
    cold = _cold_probe()["cold"]
    assert cold["not_observable"] == ["answer", "verifier"], cold
    for name in ("answer", "verifier"):
        assert name not in cold["stages"], cold


def test_the_no_false_alarm_property_is_IDENTICAL_before_and_after_request_one():
    # The two properties D-004's acceptance names must hold on both sides, and
    # the only thing allowed to move is the two observable stages leaving
    # awaiting_first_observation for a boolean.
    got = _cold_probe()
    cold, warm = got["cold"], got["warm"]

    for side in (cold, warm):
        assert False not in side["stages"].values(), side
        assert side["not_observable"] == ["answer", "verifier"], side
        assert side["unclassified_signal"] == [], side
        assert side["suppressed_by_design"] == [], side

    assert cold["awaiting_first_observation"] == ["entity_lookup", "expansion"], cold
    assert warm["awaiting_first_observation"] == [], warm
    assert cold["stages"] == {}, cold
    assert warm["stages"] == {"expansion": True, "entity_lookup": True}, warm


def test_a_DESIGNED_SUPPRESSION_is_NEITHER_true_NOR_false():
    # D-005's first case, verbatim: the only non-nominal signal is
    # poisoned_manifest_suppressed and there is no expansion error.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None,
                      expansion_fallback="poisoned_manifest_suppressed",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    assert "expansion" not in pub["stages"], pub
    assert pub["suppressed_by_design"] == ["expansion"], pub


def test_a_DESIGNED_RECOVERY_is_not_a_FAULT():
    # The sharpest case in the entry: anchored_manifest_trusted is the branch
    # that exists BECAUSE the punt is unreliable, so taking it successfully is
    # the good outcome. It reported the stage unhealthy.
    sh._reset_for_tests()
    sh.record_request(expansion_error="entities_given_none_returned",
                      expansion_fallback="anchored_manifest_trusted",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    # The sentinel punt IS recorded as an expansion error by main.py today, so
    # this request still reads false -- on the error, not on the recovery.
    # Named here rather than smoothed over: see the residual in D-005.
    assert pub["stages"]["expansion"] is False, pub

    # With no error recorded, the recovery alone is not a fault.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None,
                      expansion_fallback="anchored_manifest_trusted",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    assert "expansion" not in pub["stages"], pub
    assert pub["suppressed_by_design"] == ["expansion"], pub


def test_a_GENUINE_expansion_fault_STILL_reads_false():
    # The other direction, and the one that matters: nothing above may have
    # made the alarm unreachable. A gate must be able to see the failure.
    sh._reset_for_tests()
    sh.record_request(expansion_error="HTTP 429 from the provider",
                      expansion_fallback=None,
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    assert pub["stages"]["expansion"] is False, pub
    assert pub["suppressed_by_design"] == [], pub
    assert sh.snapshot()["expansion"]["causes"] == {"http_429": 1}


def test_a_FAULT_outweighs_a_DESIGNED_SUPPRESSION_on_the_same_stage():
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback="dedup_only",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    assert sh.public_snapshot()["suppressed_by_design"] == ["expansion"]
    sh.record_request(expansion_error="boom timeout", expansion_fallback=None,
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    assert pub["stages"]["expansion"] is False, pub
    assert pub["suppressed_by_design"] == [], pub


def test_a_DESIGNED_SUPPRESSION_outweighs_a_LATER_CLEAN_run():
    # Same stickiness a fault has, and for the same reason: one clean request
    # afterwards must not hide it. A rate belongs in a counter, and this
    # response has none.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback="dedup_only",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    for _ in range(25):
        sh.record_request(expansion_error=None, expansion_fallback=None,
                          entity_lookup_mode="full",
                          answer_degraded=sh.UNOBSERVABLE,
                          verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    assert "expansion" not in pub["stages"], pub
    assert pub["suppressed_by_design"] == ["expansion"], pub
    assert sh.snapshot()["expansion"]["ok"] == 26


def test_ONE_infrastructure_blip_no_longer_reads_as_TWO_unhealthy_stages():
    # D-005 consequence 2. ADR-0014: when the entity tier's embedding call
    # degrades, entity_lookup goes false on its own mode counter AND the gate
    # drives expansion false through vector_tier_degraded_suppressed. A
    # consumer counting unhealthy stages double-counted one blip.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None,
                      expansion_fallback="vector_tier_degraded_suppressed",
                      entity_lookup_mode="degraded_no_vector",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    faulted = [k for k, v in pub["stages"].items() if v is False]
    assert faulted == ["entity_lookup"], pub
    assert pub["suppressed_by_design"] == ["expansion"], pub


def test_an_UNRECOGNISED_fallback_kind_is_UNCLASSIFIED_not_green():
    # The visible-omission property. A suppression branch added without being
    # declared buckets to "other", which is in no allowlist, so the stage
    # cannot read healthy and cannot quietly re-use `false` either.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None,
                      expansion_fallback="some_future_branch_nobody_declared",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    pub = sh.public_snapshot()
    assert "expansion" not in pub["stages"], pub
    assert pub["unclassified_signal"] == ["expansion"], pub
    assert pub["suppressed_by_design"] == [], pub


def test_a_HEALTH_CLAIM_for_a_stage_this_build_CANNOT_READ_is_unclassified():
    # The asymmetry, in the direction that is easy to miss. A reported FAULT
    # is taken at face value -- somebody observed it. A reported HEALTH for a
    # stage whose health this build says it cannot read means the declaration
    # and the code disagree, and discarding the claim silently is how a
    # fabricated pass would arrive.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback=None,
                      entity_lookup_mode="full",
                      answer_degraded=None, verification_failure=None)
    pub = sh.public_snapshot()
    assert pub["unclassified_signal"] == ["answer", "verifier"], pub
    assert pub["not_observable"] == [], pub
    for name in ("answer", "verifier"):
        assert name not in pub["stages"], pub


def test_a_reported_FAULT_is_taken_at_FACE_VALUE_even_when_unreadable():
    # The other half of the asymmetry: verifier health is unreadable on this
    # build, and a reported verifier failure still reads false rather than
    # being filed as a declaration disagreement.
    sh._reset_for_tests()
    sh.record_request(expansion_error=None, expansion_fallback=None,
                      entity_lookup_mode="full",
                      answer_degraded="llm_timeout",
                      verification_failure="cited_sources_not_in_context")
    pub = sh.public_snapshot()
    assert pub["stages"]["answer"] is False, pub
    assert pub["stages"]["verifier"] is False, pub
    assert pub["unclassified_signal"] == [], pub


def test_the_DESIGN_SUPPRESSING_set_is_NON_EMPTY_and_lives_in_the_MODULE():
    # D-005's acceptance: a born-test that passes against an empty set has
    # tested nothing, which is the same failure as a probe that misses and
    # therefore passes on nothing.
    assert sh.DESIGN_SUPPRESSING_STAGES, sh.DESIGN_SUPPRESSING_STAGES
    assert "expansion" in sh.DESIGN_SUPPRESSING_STAGES
    assert sh.DESIGN_SUPPRESSING_STAGES <= set(sh.STAGE_NAMES)
    # And it is a module constant, not a function of the counters: recording
    # nothing at all, and then recording a suppression, must not move it.
    before = set(sh.DESIGN_SUPPRESSING_STAGES)
    sh._reset_for_tests()
    assert set(sh.DESIGN_SUPPRESSING_STAGES) == before
    sh.record_request(expansion_error=None, expansion_fallback="dedup_only",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    assert set(sh.DESIGN_SUPPRESSING_STAGES) == before


def test_not_observable_does_NOT_move_with_the_request_stream():
    # D-004's second half. Membership used to come from whether the last
    # request happened to pass the sentinel, so a cold process had an empty
    # list and four false stages. It is a build fact now.
    sh._reset_for_tests()
    first = sh.public_snapshot()["not_observable"]
    for kwargs in (
        dict(answer_degraded=sh.UNOBSERVABLE, verification_failure=sh.UNOBSERVABLE),
        dict(answer_degraded=sh.UNOBSERVABLE, verification_failure=sh.UNOBSERVABLE,
             answer_ran=False, verifier_ran=False),
    ):
        sh.record_request(expansion_error=None, expansion_fallback=None,
                          entity_lookup_mode="full", **kwargs)
        assert sh.public_snapshot()["not_observable"] == first, kwargs
    assert first == ["answer", "verifier"], first


def test_the_BUCKETS_are_DISJOINT_and_every_stage_is_placed_EXACTLY_ONCE():
    # The KeyError-over-wrong-answer property, generalised from
    # not_observable to every bucket. Exercised over a spread of states
    # rather than one, because the invariant is about the function and not
    # about a particular payload.
    cases = [
        dict(expansion_error=None, expansion_fallback=None,
             entity_lookup_mode=None, answer_degraded=None,
             verification_failure=None),
        dict(expansion_error="boom 404", expansion_fallback="dedup_only",
             entity_lookup_mode="degraded_no_vector",
             answer_degraded="generation_error",
             verification_failure="cited_sources_not_in_context"),
        dict(expansion_error=None, expansion_fallback="junk_kind",
             entity_lookup_mode="junk_mode", answer_degraded=sh.UNOBSERVABLE,
             verification_failure=sh.UNOBSERVABLE),
        dict(expansion_error=None, expansion_fallback=None,
             entity_lookup_mode="full", answer_degraded=sh.UNOBSERVABLE,
             verification_failure=sh.UNOBSERVABLE),
    ]
    for i, kwargs in enumerate(cases):
        sh._reset_for_tests()
        pub = sh.public_snapshot()          # cold, before this case
        for payload in (pub, None):
            if payload is None:
                sh.record_request(**kwargs)
                payload = sh.public_snapshot()
            seen = list(payload["stages"])
            for b in sh.PUBLIC_BUCKETS:
                seen.extend(payload[b])
            assert sorted(seen) == sorted(sh.STAGE_NAMES), (i, payload)
            assert len(seen) == len(set(seen)), (i, payload)


def test_the_FAULTLESS_and_FAULT_fallback_sets_partition_the_allowlist():
    assert not (sh.EXPANSION_FALLBACK_FAULTLESS & sh.EXPANSION_FALLBACK_FAULTS)
    assert (sh.EXPANSION_FALLBACK_FAULTLESS | sh.EXPANSION_FALLBACK_FAULTS) \
        == sh.EXPANSION_FALLBACK_KINDS
    # Every kind this build can assign is faultless today. Asserted so that
    # moving one into the fault set is a deliberate edit here, not a silent
    # change of what `false` means.
    assert sh.EXPANSION_FALLBACK_FAULTS == frozenset(), sh.EXPANSION_FALLBACK_FAULTS
    assert len(sh.EXPANSION_FALLBACK_FAULTLESS) == 4


def test_every_DECLARED_fallback_kind_is_ASSIGNED_in_main_and_vice_versa():
    # Both directions. A declared kind nobody assigns is a comment, and an
    # assigned kind nobody declared would bucket to "other" at runtime.
    assigned = set(re.findall(r'fallback_kind = "([a-z_]+)"', _MAIN))
    assigned |= set(re.findall(
        r'stages_capture\["baml_fallback"\] = "([a-z_]+)"', _MAIN))
    assert assigned, "the regex found no fallback_kind assignment in main.py"
    assert assigned == set(sh.EXPANSION_FALLBACK_KINDS), (
        sorted(assigned), sorted(sh.EXPANSION_FALLBACK_KINDS))


def test_the_HEALTH_READABLE_declaration_MATCHES_the_build():
    # The declaration is the thing every bucket's eligibility rests on, so it
    # is checked against the build rather than trusted.
    assert set(sh.HEALTH_READABLE) <= set(sh.STAGE_NAMES)

    # answer: unreadable exactly while this build has no degradation module.
    has_degradation = os.path.exists(os.path.join(_HERE, "degradation.py"))
    assert ("answer" in sh.HEALTH_READABLE) == has_degradation, (
        "HEALTH_READABLE says answer is %sreadable but degradation.py is %s"
        % ("" if "answer" in sh.HEALTH_READABLE else "un",
           "present" if has_degradation else "absent"))

    # verifier: unreadable exactly while nothing in THIS BUILD emits a
    # verification_failure value.
    #
    # The population is the backend modules that run in the image, and the
    # exclusions are named with a reason rather than filtered by prefix:
    #
    #   main.py, stage_health.py   mention the parameter -- one passes the
    #                              sentinel, one declares it -- and neither
    #                              produces a value. Both are read directly
    #                              elsewhere in this test.
    #   test_*.py, mutate_*.py     harnesses. They are repo artifacts, not
    #                              part of the running backend, and the
    #                              mutation harness quotes the very string
    #                              this scan looks for. Each one is asserted
    #                              below to be absent from main.py's imports,
    #                              so a module cannot escape the real
    #                              question just by being named like a
    #                              harness.
    MENTIONS_NOT_PRODUCES = ("main.py", "stage_health.py")
    producers, scanned, harnesses = [], [], []
    for path in sorted(glob.glob(os.path.join(_HERE, "*.py"))):
        base = os.path.basename(path)
        if base in MENTIONS_NOT_PRODUCES:
            continue
        if base.startswith("test_") or base.startswith("mutate_"):
            harnesses.append(base)
            continue
        scanned.append(base)
        if "verification_failure=" in io.open(path, encoding="utf-8").read():
            producers.append(base)

    # A scan over an empty or near-empty set reports no producers and passes
    # on nothing. The backend has well over five runtime modules.
    assert len(scanned) > 5, scanned
    for base in harnesses:
        stem = base[:-3]
        assert ("from . import %s" % stem) not in _MAIN, base
        assert ("from .%s import" % stem) not in _MAIN, base
        assert ("import %s" % stem) not in _MAIN, base

    assert ("verifier" in sh.HEALTH_READABLE) == bool(producers), (
        "HEALTH_READABLE says verifier is %sreadable; producers found: %r "
        "(scanned %d runtime modules, excluded %d harnesses)"
        % ("" if "verifier" in sh.HEALTH_READABLE else "un", producers,
           len(scanned), len(harnesses)))

    # main.py must pass the sentinel for every stage declared unreadable, and
    # must NOT pass it for a stage declared readable.
    param = {"answer": "answer_degraded", "verifier": "verification_failure",
             "expansion": "expansion_error",
             "entity_lookup": "entity_lookup_mode"}
    for name in sh.STAGE_NAMES:
        sentinel = "%s=stage_health.UNOBSERVABLE" % param[name]
        if name in sh.HEALTH_READABLE:
            assert sentinel not in _MAIN, (
                "%s is declared readable but main.py records it as "
                "UNOBSERVABLE" % name)
        else:
            assert sentinel in _MAIN or (
                "%s=(_answer_failure_kind if _answer_failure_kind" % param[name]
                in _MAIN), (
                "%s is declared unreadable but main.py never records the "
                "sentinel for it" % name)


def test_the_PUBLIC_payload_still_carries_NO_counters_and_NO_sentinel():
    # Re-asserted over the new buckets: four more keys is four more chances to
    # leak a count or the sentinel into a response any operator can curl.
    sh._reset_for_tests()
    sh.record_request(expansion_error="boom 429",
                      expansion_fallback="junk_kind_nobody_declared",
                      entity_lookup_mode="full",
                      answer_degraded=sh.UNOBSERVABLE,
                      verification_failure=sh.UNOBSERVABLE)
    blob = json.dumps(sh.public_snapshot())
    assert sh.UNOBSERVABLE not in blob, blob
    assert "__" not in blob, blob
    assert "429" not in blob and "junk_kind" not in blob, blob
    for word in _COUNTER_WORDS:
        assert word not in blob, (word, blob)
    assert not any(ch.isdigit() for ch in blob), blob


if __name__ == "__main__":
    EXPECTED_TEST_COUNT = 51
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if len(tests) != EXPECTED_TEST_COUNT:
        print(
            "FAIL  expected %d tests, collected %d -- a test silently disappeared"
            % (EXPECTED_TEST_COUNT, len(tests))
        )
        sys.exit(1)

    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("  ok    %s" % name)
        except Exception:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    print("")
    print("%d/%d passed" % (len(tests) - failed, len(tests)))
    sys.exit(1 if failed else 0)
