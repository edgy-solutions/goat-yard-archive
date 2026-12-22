"""Prove the build-context born-tests are live, by mutation.

16 green checks say nothing on their own about whether they would notice
`docs/` coming back into the api context, or `.s2i/bin/run` leaving it. Each
row below reintroduces one real way to get this wrong, runs the suite, and
asserts which NAMED check must be the one to fail. Every file is restored and
the restoration verified by sha256.

    python mutate_dockerignore_born_test.py

Modes:

  fail   the suite must fail AND the named check must be among the failures.
         Matched on "FAIL  <name>" -- the suite's own two-space prefix.
  abort  the suite must stop before any check runs, with the given text.

Rows 1-5 put back the exclusions that would break the image or the ruling.
Rows 6-9 attack the file's own discipline: a reason per group, no exception
lines, the ui context named, the harness group. Rows 10-13 attack the
AUTHORITY -- check_api_build_context.py -- because every assertion here is
scored against its two lists and its refusal path; row 11 (added 2026-12-22,
Chris's ruling 2026-12-21 (i), item 2) is the refusal when there is no docker
PROGRAM. Rows 14-16 attack the suite's own instruments: the matcher in both
directions, and the pinned count.

Two rows are worth naming. Row 5 (`pipeline/` excluded) is the mistake this
work actually made and caught by reading: the project in pyproject.toml is
named `pipeline`, `.s2i/bin/run` starts the app with `uv run`, and `uv run`
installs the project -- so excluding it breaks container START, not api
behaviour. Row 10 (the checker returning 0 when no daemon answers) is live on
this machine, where no daemon is running.
"""
import hashlib
import io
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
IGNORE = os.path.join(HERE, ".dockerignore")
SUITE = os.path.join(HERE, "test_build_context.py")
CHECKER = os.path.join(HERE, "check_api_build_context.py")
GREEN = "16/16 passed"

MUTATIONS = [
    # --------------------------------------- the ruling and the running image
    (IGNORE,
     "docs/\nfeatures/\n",
     "features/\n",
     "test_the_RULED_exclusions_all_MATCH", "fail",
     "the ruled reason this file exists, removed: a docs commit is back in "
     "the context of any api rebuild"),

    (IGNORE,
     "evals/\ntest/\n",
     "evals/\ntest/\n.s2i/\n",
     "test_the_REQUIRED_set_is_DERIVED_from_the_DOCKERFILE", "fail",
     "the entrypoint's own directory excluded. A dot directory is exactly "
     "the accident the must-keep list exists for, since .git and .githooks "
     "are excluded by name two groups below"),

    (IGNORE,
     "**/*.jsonl\n",
     "**/*.jsonl\n**/*.json\n",
     "test_everything_the_RUNTIME_opens_by_RELATIVE_PATH_survives", "fail",
     "*.json excluded, which takes backend/data/printed_page_readings.json "
     "with it -- D-009's printed page mapping, gone from the image"),

    (IGNORE,
     "**/.env\n**/.env.*\n",
     "**/.env.*\n",
     "test_SECRETS_cannot_be_baked_in_by_COPY", "fail",
     "the .env pattern removed, so COPY . /app/ bakes a working tree's "
     "secrets into the image"),

    (IGNORE,
     "evals/\ntest/\nfrontend/\n",
     "evals/\ntest/\nfrontend/\npipeline/\n",
     "test_the_REQUIRED_set_covers_the_package_the_PROJECT_IS_NAMED_AFTER",
     "fail",
     "the mistake this work made and caught by reading: pipeline/ looks "
     "unused by the api and is the package `uv run` installs at container "
     "start"),

    # ------------------------------------------------- the file's discipline
    (IGNORE,
     "# ---- deployment description and CI.",
     "node_modules_stray/\n\n# ---- deployment description and CI.",
     "test_every_PATTERN_GROUP_carries_a_REASON", "fail",
     "a pattern arriving with no stated reason. Every entry in this file "
     "costs something from the image; an unexplained one cannot be judged"),

    (IGNORE,
     "charts/\n.github/\n",
     "charts/\n.github/\n!charts/goat-yard-archive/Chart.yaml\n",
     "test_the_dockerignore_EXISTS_and_uses_NO_exception_lines", "fail",
     "an exception line, which the matcher in the suite does not implement. "
     "A matcher that silently mis-scores precedence is worse than one that "
     "refuses the file"),

    (IGNORE,
     "`frontend/.dockerignore` does not\n# exist",
     "the ui image is also covered\n# here",
     "test_the_UI_context_is_NAMED_as_unprotected", "fail",
     "the one-image scope erased. Believing a root file covers the ui "
     "context is how node_modules gets called clean"),

    (IGNORE,
     "**/test_*.py\n**/mutate_*.py\n",
     "",
     "test_the_HARNESSES_are_excluded_and_NONE_is_imported_by_the_app",
     "fail",
     "the harness group removed. Not a break -- a claim this release makes "
     "about what is product and what is a repo artifact"),

    # ------------------------------------------------------- the AUTHORITY
    (CHECKER,
     '    print("REFUSED  the api build context was NOT read. This is not a '
     'pass.")\n    return 3\n',
     '    print("REFUSED  the api build context was NOT read. This is not a '
     'pass.")\n    return 0\n',
     "test_the_REAL_checker_REFUSES_instead_of_passing_when_it_cannot_run",
     "fail",
     "the authority exiting 0 when it could not read the context at all. "
     "This row is LIVE on a machine with no daemon, which is this one"),

    (CHECKER,
     "    except OSError as e:\n",
     "    except ZeroDivisionError as e:\n",
     "test_the_REAL_checker_REFUSES_when_there_is_NO_docker_program",
     "fail",
     "the no-program guard disarmed, so a machine without docker gets a "
     "FileNotFoundError traceback and exit 1 -- which reads as an assertion "
     "failing, a verdict the checker never reached. The new test drives this "
     "branch on every machine, docker or not"),

    (CHECKER,
     '    "docs/": "the ruled reason this file exists -- a docs commit must '
     'not be "\n             "able to change an image",\n',
     "",
     "test_the_AUTHORITY_scores_the_RULED_prefixes", "fail",
     "docs/ dropped from the list the BUILDER is scored against. The "
     "dockerignore still excludes it, so every file-scoped check stays green "
     "while the only check that sees the builder stops asking"),

    (CHECKER,
     '    ".s2i/bin/run": "RUN chmod +x and CMD -- and a dot directory",\n',
     "",
     "test_the_REQUIRED_set_is_DERIVED_from_the_DOCKERFILE", "fail",
     "the must-keep list falling behind the Dockerfile. The list is derived "
     "from the build on purpose; a pinned list rots"),

    # --------------------------------------------- the suite's own instruments
    (SUITE,
     '    path = path.replace("\\\\", "/").strip("/")\n',
     '    path = path.replace("\\\\", "/").strip("/")\n    return "mutated"\n',
     "test_the_MATCHER_is_exercised_in_BOTH_directions", "fail",
     "a matcher that says everything is excluded. It would pass every "
     "exclusion assertion in the file"),

    (SUITE,
     '    for pat, rx in _REGEXES:\n',
     '    return None\n    for pat, rx in _REGEXES:\n',
     "test_the_MATCHER_is_exercised_in_BOTH_directions", "fail",
     "a matcher that says nothing is excluded -- the other direction, and "
     "the one that reports a secret as safe"),

    (SUITE,
     "    EXPECTED_TEST_COUNT = 16",
     "    EXPECTED_TEST_COUNT = 15",
     "expected 15 tests, collected 16", "abort",
     "the pinned count is the guard on the guard"),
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
    p = subprocess.run([sys.executable, "-B", "test_build_context.py"],
                       cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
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
            print("%02d %-5s %-6s %-26s %-52s rc=%d"
                  % (i, "OK" if ok else "MISS", mode, name, catcher[:52], rc))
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
        print("\n=== %d MUTATION(S) DID NOT BEHAVE AS DECLARED ==="
              % len(problems))
        for r in problems:
            print(r)
        return 1
    print("\nall %d mutations behaved as declared" % len(MUTATIONS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
