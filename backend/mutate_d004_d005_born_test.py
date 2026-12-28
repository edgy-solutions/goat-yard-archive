"""Prove D-004's and D-005's born-tests are live, by mutation.

A green suite is not evidence that it would notice a cold process ringing the
alarm again, or a designed suppression going back to reading as a fault. Each
row below reintroduces one real way to get this wrong, runs the suite, and
asserts which NAMED check must be the one to fail. Every file is restored and
the restoration verified by sha256.

    python backend/mutate_d004_d005_born_test.py

Modes:

  fail   the suite must fail AND the named check must be among the failures.
         Matched on "FAIL  <name>" -- the suite's own two-space prefix -- not
         on the name anywhere in the output, since an "ok" line carries it too.
  abort  the suite must stop before any check runs, with the given text.

Rows 1-3 are the two defects themselves, put back. Rows 4-8 are the ways a
value could quietly go back to meaning two things. Rows 9-13 attack the BUILD
DECLARATIONS, which are what every bucket's eligibility rests on. Rows 14-16
attack the suite's own guards -- the cold probe's coldness, the test count,
and the placement invariant.

Python caches bytecode in backend/__pycache__, and a stale .pyc corrupted a
row of the D-009 harness once. The child interpreters here are started with
-B so nothing is written, and the suite subprocess inherits a PYTHONDONTWRITE-
BYTECODE environment for the same reason.
"""
import hashlib
import io
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SH = os.path.join(HERE, "stage_health.py")
SUITE = os.path.join(HERE, "test_stage_health.py")
MAIN = os.path.join(HERE, "main.py")
GREEN = "51/51 passed"

MUTATIONS = [
    # ---------------------------------------------------------------- D-004
    (SH,
     '        elif g["observations"] == 0:\n'
     '            buckets["awaiting_first_observation"].append(name)\n',
     '        elif g["observations"] == 0:\n'
     '            stages[name] = False\n',
     "test_a_COLD_process_raises_NO_false_alarm", "fail",
     "D-004 itself, back: zero observations resolves toward the value that "
     "pages someone. The catcher is the SUBPROCESS probe, so this row is also "
     "what says the fresh-interpreter read is doing work"),

    (SH,
     '        elif name not in HEALTH_READABLE:\n',
     '        elif s[name].get("unobservable", 0) > 0:\n',
     "test_not_observable_does_NOT_move_with_the_request_stream", "fail",
     "D-004's second half: not_observable membership read off the request "
     "stream again, so a cold process has an empty list and falls through"),

    # ---------------------------------------------------------------- D-005
    (SH,
     '            if name in DESIGN_SUPPRESSING_STAGES:\n'
     '                buckets["suppressed_by_design"].append(name)\n',
     '            if name in DESIGN_SUPPRESSING_STAGES:\n'
     '                stages[name] = False\n',
     "test_a_DESIGNED_SUPPRESSION_is_NEITHER_true_NOR_false", "fail",
     "D-005 itself, back: a designed suppression reading as a fault"),

    (SH,
     '        "designed": sum(\n'
     '            v for k, v in fb.items() if k in EXPANSION_FALLBACK_FAULTLESS),\n',
     '        "designed": 0,\n',
     "test_a_DESIGNED_SUPPRESSION_is_NEITHER_true_NOR_false", "fail",
     "the opposite overcorrection: a designed suppression ignored entirely, so "
     "it reads GREEN. The wrong direction is as bad as the one being fixed"),

    (SH,
     'EXPANSION_FALLBACK_FAULTS = frozenset()',
     'EXPANSION_FALLBACK_FAULTS = frozenset({"dedup_only"})',
     "test_the_FAULTLESS_and_FAULT_fallback_sets_partition_the_allowlist",
     "fail",
     "a kind in both sets at once. The partition is what makes the split a "
     "classification rather than two overlapping opinions"),

    # ------------------------------------------- the alarm must stay reachable
    (SH,
     '        "faults": exp["errored"] + sum(\n'
     '            v for k, v in fb.items() if k in EXPANSION_FALLBACK_FAULTS),\n',
     '        "faults": sum(\n'
     '            v for k, v in fb.items() if k in EXPANSION_FALLBACK_FAULTS),\n',
     "test_a_GENUINE_expansion_fault_STILL_reads_false", "fail",
     "the real fault channel dropped while the suppression work stays. A gate "
     "must be able to see the failure, and every change above narrows what "
     "false means"),

    (SH,
     '        if g["unclassified"] > 0:\n',
     '        if False and g["unclassified"] > 0:\n',
     "test_an_UNRECOGNISED_fallback_kind_is_UNCLASSIFIED_not_green", "fail",
     "an unclassifiable value resolved toward green. An undeclared suppression "
     "branch is exactly how this would arrive"),

    (SH,
     '            if g["health_claims"] > 0:\n'
     '                buckets["unclassified_signal"].append(name)\n'
     '            else:\n'
     '                buckets["not_observable"].append(name)\n',
     '            buckets["not_observable"].append(name)\n',
     "test_a_HEALTH_CLAIM_for_a_stage_this_build_CANNOT_READ_is_unclassified",
     "fail",
     "a health claim for a stage the build says it cannot read, silently "
     "discarded. The declaration and the code disagree and nothing says so"),

    # ------------------------------------------------- the build declarations
    (SH,
     'DESIGN_SUPPRESSING_STAGES = frozenset({"expansion"})',
     'DESIGN_SUPPRESSING_STAGES = frozenset()',
     "test_the_DESIGN_SUPPRESSING_set_is_NON_EMPTY_and_lives_in_the_MODULE",
     "fail",
     "the declaration emptied. Every suppression then reads unclassified, and "
     "a born-test that passed against an empty set would have tested nothing"),

    (SH,
     'HEALTH_READABLE = frozenset({"expansion", "entity_lookup"})',
     'HEALTH_READABLE = frozenset({"expansion", "entity_lookup", "answer"})',
     "test_the_HEALTH_READABLE_declaration_MATCHES_the_build", "fail",
     "answer declared readable with no backend/degradation.py in the build. "
     "This is the fabricated pass the UNOBSERVABLE state exists to prevent"),

    (SH,
     'EXPANSION_FALLBACK_FAULTLESS = frozenset({\n'
     '    "anchored_manifest_trusted",\n',
     'EXPANSION_FALLBACK_FAULTLESS = frozenset({\n',
     "test_every_DECLARED_fallback_kind_is_ASSIGNED_in_main_and_vice_versa",
     "fail",
     "a kind main.py assigns dropped from the allowlist. It would bucket to "
     "other at runtime and read unclassified on a healthy request"),

    (SH,
     'STAGE_NAMES = ("expansion", "entity_lookup", "answer", "verifier")',
     'STAGE_NAMES = ("expansion", "entity_lookup", "answer")',
     "test_a_COLD_process_names_answer_and_verifier_as_UNOBSERVABLE", "fail",
     "a stage dropped from the payload rather than reported. Silently "
     "vanishing is the one outcome worse than a wrong boolean"),

    (MAIN,
     '        verification_failure=stage_health.UNOBSERVABLE,\n',
     '        verification_failure=None,\n',
     "test_the_HEALTH_READABLE_declaration_MATCHES_the_build", "fail",
     "main.py claiming verifier health on a build that declares it unreadable. "
     "The declaration is checked against the code, not trusted"),

    # ----------------------------------------------- the suite's own guards
    (SUITE,
     'out = {"requests_at_cold_read": sh.snapshot()["requests_recorded"],\n',
     'sh._reset_for_tests()\n'
     'out = {"requests_at_cold_read": sh.snapshot()["requests_recorded"],\n',
     "test_the_cold_probe_is_actually_COLD", "fail",
     "the probe reaching for _reset_for_tests. D-004 says in as many words "
     "that a reset after an import that already served traffic is not cold"),

    (SUITE,
     '    EXPECTED_TEST_COUNT = 51',
     '    EXPECTED_TEST_COUNT = 50',
     "expected 50 tests, collected 51", "abort",
     "the pinned count is the guard on the guard"),

    (SH,
     'STAGE_NAMES = ("expansion", "entity_lookup", "answer", "verifier")\n',
     'STAGE_NAMES = ("expansion", "entity_lookup", "answer", "verifier",\n'
     '               "retrieval")\n',
     "test_the_BUCKETS_are_DISJOINT_and_every_stage_is_placed_EXACTLY_ONCE",
     "fail",
     "a stage added to STAGE_NAMES with no path through the projection. It "
     "must raise rather than quietly drop out of the payload"),
]


def sha(p):
    return hashlib.sha256(io.open(p, "rb").read()).hexdigest()


def read(p):
    return io.open(p, encoding="utf-8", newline="").read()


def write(p, t):
    io.open(p, "w", encoding="utf-8", newline="").write(t)


def run_suite():
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run([sys.executable, "-B", "test_stage_health.py"], cwd=HERE,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    rc, out = run_suite()
    if rc != 0 or GREEN not in out:
        print("suite is not green BEFORE mutating:\n" + out[-3000:])
        return 1
    print("green before: " + GREEN)

    baseline = {p: sha(p) for p in {m[0] for m in MUTATIONS}}
    problems = []

    for i, (path, old, new, catcher, mode, why) in enumerate(MUTATIONS, 1):
        name = os.path.basename(path)
        src = read(path)
        n = src.count(old)
        if n != 1:
            problems.append("%02d anchor matched %d times in %s" % (i, n, name))
            print("%02d ANCHOR-FAIL  %s (%d matches)" % (i, name, n))
            continue
        write(path, src.replace(old, new, 1))
        try:
            rc, out = run_suite()
            fails = sorted(set(re.findall(r"FAIL  (test_\w+)", out)))
            if mode == "fail":
                ok = rc == 1 and ("FAIL  " + catcher) in out
            else:
                ok = rc == 1 and catcher in out and not fails
            print("%02d %-5s %-6s %-22s %-56s rc=%d"
                  % (i, "OK" if ok else "MISS", mode, name, catcher[:56], rc))
            if not ok:
                problems.append("%02d %s [%s] %s\n   rc=%d fails=%s\n%s"
                                % (i, name, mode, why, rc, fails, out[-1800:]))
        finally:
            write(path, src)
            if sha(path) != baseline[path]:
                print("RESTORE FAILED on %s" % path)
                return 2

    for p, h in baseline.items():
        if sha(p) != h:
            print("file not restored: %s" % p)
            return 2
    print("all %d touched files restored (sha256 verified)" % len(baseline))

    rc, out = run_suite()
    if rc != 0 or GREEN not in out:
        print("suite is not green AFTER mutating:\n" + out[-3000:])
        return 1
    print("green after: " + GREEN)

    if problems:
        print("\n=== %d MUTATION(S) DID NOT BEHAVE AS DECLARED ===" % len(problems))
        for r in problems:
            print(r)
        return 1
    print("\nall %d mutations behaved as declared" % len(MUTATIONS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
