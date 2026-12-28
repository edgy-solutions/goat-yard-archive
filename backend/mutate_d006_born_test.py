"""Prove the D-006 born-test's guards are live, by mutation.

A passing suite is not evidence that it would catch the defect. Each mutation
below reintroduces one real failure mode, runs the suite, and asserts it
FAILS -- naming which test must be the one to catch it. Every file is restored
and the restoration is verified by sha256, so this script cannot leave the
tree changed.

Run: python -I -X utf8 -u backend/mutate_d006_born_test.py

It is committed because the born-test's 8/8 mutation result is cited in
the commit message and in docs/defects/D-006. A measurement that is not
persisted is a comment, and a suite proved live only by a green run has
not been proved live at all.
"""
import hashlib
import io
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
SUITE = os.path.join(ROOT, "backend", "test_d006_no_provider_error_in_answer.py")

MAIN = os.path.join(ROOT, "backend", "main.py")
AF = os.path.join(ROOT, "backend", "answer_failure.py")
ACCEPT = os.path.join(ROOT, "evals", "accept_0_3_3.py")


def sha(p):
    return hashlib.sha256(io.open(p, "rb").read()).hexdigest()


def read(p):
    return io.open(p, encoding="utf-8").read()


def write(p, t):
    io.open(p, "w", encoding="utf-8", newline="").write(t)


def run_suite():
    r = subprocess.run([PY, "-I", "-X", "utf8", "-u", SUITE],
                       cwd=ROOT, capture_output=True)
    out = (r.stdout or b"").decode("utf-8", "replace")
    err = (r.stderr or b"").decode("utf-8", "replace")
    fails = [l for l in out.splitlines() if l.startswith("FAIL")]
    if r.returncode != 0 and not fails:
        # The suite never ran. Either the import-time guard in
        # answer_failure.py fired, or the collected-count check tripped.
        if "D-006:" in err:
            fails = ["FAIL import-time-guard:answer_failure.py "
                     + err.strip().splitlines()[-1][:120]]
        elif "collected" in out:
            fails = ["FAIL collected-count-guard"]
        else:
            fails = ["FAIL suite-aborted-before-running "
                     + (err.strip().splitlines() or ["?"])[-1][:120]]
    return r.returncode, fails


# (label, file, old, new, the test that must catch it)
MUTATIONS = [
    ("the leak, reintroduced verbatim in main.py",
     MAIN,
     "            answer = answer_failure.user_text(_answer_failure_kind)",
     '            answer = f"Error generating answer: {e}"',
     "test_main_no_longer_interpolates_the_exception_into_answer"),

    ("a template placeholder left in a user-facing sentence",
     AF,
     '    "commentary is shown, rather than an answer that could not be checked.")',
     '    "commentary is shown. {detail}")',
     "import-time-guard"),

    ("the sentence turned into an f-string, no braces (the import-time "
     "guard CANNOT see this one)",
     AF,
     'TEXT_GENERATION = (\n    "The answer could not be generated',
     'TEXT_GENERATION = (\n    f"The answer could not be generated',
     "test_user_text_assignments_are_not_fstrings"),

    ("the diagnostic dropped instead of routed (loud -> silent)",
     MAIN,
     '                stages_capture["answer_error"] = _answer_failure_detail',
     '                pass  # diagnostic dropped',
     "test_operator_detail_does_not_reach_the_response"),

    ("the declared field removed, pushing consumers back to the text",
     MAIN,
     "    answer_unavailable: bool = False",
     "    pass_placeholder_unused: bool = False",
     "test_main_declares_the_answer_unavailable_field"),

    ("stage_health told UNOBSERVABLE even though the reason is known",
     MAIN,
     "        answer_degraded=(_answer_failure_kind if _answer_failure_kind\n"
     "                         else stage_health.UNOBSERVABLE),",
     "        answer_degraded=stage_health.UNOBSERVABLE,",
     "test_main_passes_the_failure_kind_to_stage_health"),

    ("a product sentence changed without updating the eval harness's "
     "abort (the guard silently stops firing)",
     AF,
     '    "The answer could not be generated for this question. Nothing from the "',
     '    "This question could not be answered right now. Nothing from the "',
     "test_eval_harness_signatures_still_catch_both_sentences"),

    ("the harness's structural check removed",
     ACCEPT,
     '    if doc.get("answer_unavailable"):',
     '    if False and doc.get("answer_unavailable_removed"):',
     "test_eval_harness_prefers_the_declared_field"),
]

before = {p: sha(p) for p in (MAIN, AF, ACCEPT)}

rc, fails = run_suite()
assert rc == 0 and not fails, ("the suite must be green BEFORE mutating", fails)
print("baseline: suite green\n")

results = []
for label, path, old, new, must_catch in MUTATIONS:
    src = read(path)
    assert src.count(old) == 1, ("mutation anchor not unique: %s" % label)
    write(path, src.replace(old, new))
    try:
        rc, fails = run_suite()
    finally:
        write(path, src)
    assert sha(path) == before[path], "restore failed for %s" % path

    caught = rc != 0
    by_named = any(must_catch in f for f in fails)
    results.append((label, caught, by_named, must_catch, fails))
    print("%-5s %s" % ("CAUGHT" if caught else "MISSED", label))
    print("      expected catcher: %s -> %s"
          % (must_catch, "fired" if by_named else "DID NOT FIRE"))
    if fails:
        print("      failing tests: %s"
              % ", ".join(sorted(f.split()[1] for f in fails if len(f.split()) > 1)))
    print()

for p in (MAIN, AF, ACCEPT):
    assert sha(p) == before[p], p
rc, fails = run_suite()
assert rc == 0 and not fails, ("the suite must be green AFTER restoring", fails)
print("all files restored byte-identical; suite green again\n")

missed = [r for r in results if not r[1]]
wrong = [r for r in results if r[1] and not r[2]]
print("%d/%d mutations caught; %d caught by a test other than the named one"
      % (len(results) - len(missed), len(results), len(wrong)))
sys.exit(1 if missed else 0)
