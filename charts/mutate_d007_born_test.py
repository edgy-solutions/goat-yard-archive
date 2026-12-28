"""Prove D-007's chart checks are live, by mutation.

A green chart suite is not evidence that it would catch a config-only upgrade
going nowhere. Each row below reintroduces one real way to get this wrong, runs
the suite, and asserts which named check must be the one to fail. Every file is
restored and the restoration verified by sha256.

    python charts/mutate_d007_born_test.py

Modes:

  fail   the suite must fail AND the named check must be among the failures.
         Matched on "FAIL  <name>" -- the suite's own two-space prefix -- not
         on the name anywhere in the output, since an "ok" line carries it too.
  abort  the suite must stop before any check runs, with the given text.
  unrun  the suite must exit 2 without claiming a pass.

Rows 1-3 and 8 are the fix's own shape; 4-6 are the three ways to hash the
wrong thing, each of which still looks like a fix in a render; 7 is the
annotation in the one place where it changes an object and rolls nothing.
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "goat-yard-archive", "templates")
API = os.path.join(TPL, "api-deployment.yaml")
UI = os.path.join(TPL, "frontend-deployment.yaml")
SUITE = os.path.join(HERE, "test_image_helper.py")
# Derived from the suite, never typed: a typed "31/31" went stale when the
# suite grew to 33, and this script then refused to run at all ("not green
# BEFORE mutating") while the suite itself was green.
with open(SUITE, encoding="utf-8") as _f:
    _m = re.search(r"^    EXPECTED_TEST_COUNT = (\d+)$", _f.read(), re.M)
if not _m:
    raise SystemExit("cannot find EXPECTED_TEST_COUNT in %s" % SUITE)
N_TESTS = int(_m.group(1))
GREEN = "%d/%d passed" % (N_TESTS, N_TESTS)

CFG_LINE = ('        checksum/config: {{ include (print $.Template.BasePath '
            '"/configmap.yaml") . | sha256sum }}\n')
SEC_LINE = ('        checksum/secret: {{ include (print $.Template.BasePath '
            '"/secret.yaml") . | sha256sum }}\n')

MUTATIONS = [
    (API, CFG_LINE, "",
     "test_every_shared_config_consumer_carries_both_checksums", "fail",
     "the api deployment loses checksum/config -- the defect itself, back"),
    (API, SEC_LINE, "",
     "test_every_shared_config_consumer_carries_both_checksums", "fail",
     "the api deployment loses checksum/secret -- the half that fixes the case "
     "that just bit and keeps the case with teeth"),
    (UI, CFG_LINE + SEC_LINE, "",
     "test_every_shared_config_consumer_carries_both_checksums", "fail",
     "the ui deployment is left out. D-007's entry named it as uncovered by "
     "its evidence; it reads the same two objects the same way"),

    (API, CFG_LINE,
     "        checksum/config: {{ toYaml .Values | sha256sum }}\n",
     "test_an_unrelated_change_moves_neither_checksum", "fail",
     "hashing the VALUES. It fixes the defect and makes every upgrade a "
     "restart, so the annotation stops being a signal about either object"),
    (API, SEC_LINE,
     '        checksum/secret: {{ include (print $.Template.BasePath '
     '"/configmap.yaml") . | sha256sum }}\n',
     "test_a_secret_only_change_moves_the_secret_checksum", "fail",
     "the secret annotation hashing the ConfigMap -- the copy-paste. A "
     "rotation still restarts nothing, and the render looks right"),
    (API, CFG_LINE,
     '        checksum/config: {{ include (print $.Template.BasePath '
     '"/secret.yaml") . | sha256sum }}\n',
     "test_a_config_only_change_moves_the_pod_template", "fail",
     "both annotations hashing the Secret: a config-only upgrade moves neither, "
     "which is the original defect with two annotations in place"),

    (API, '  labels:\n    app.kubernetes.io/name: {{ include '
          '"goat-yard-archive.name" . }}-api\n',
     '  annotations:\n' + CFG_LINE.replace("        ", "    ") +
     '  labels:\n    app.kubernetes.io/name: {{ include '
     '"goat-yard-archive.name" . }}-api\n',
     "test_the_checksums_are_on_the_pod_template_not_the_deployment", "fail",
     "the annotation on the Deployment's OWN metadata as well. It changes the "
     "Deployment object, leaves the pod template alone, rolls nothing, and "
     "reads in a render as though the fix were in"),

    (UI, '          envFrom:\n            - configMapRef:\n                name: '
         '{{ include "goat-yard-archive.fullname" . }}-config\n'
         '            - secretRef:\n                name: '
         '{{ include "goat-yard-archive.fullname" . }}-secrets\n', "",
     "test_the_shared_config_is_read_by_exactly_the_two_known_deployments",
     "fail",
     "the population changes under the check that asserts a property of every "
     "member. A set that quietly shrinks would let the every-consumer check "
     "pass on one deployment"),

    (SUITE, '    cfg = full + "-config"\n',
     '    cfg = full + "-configz"\n',
     "test_the_shared_config_is_read_by_exactly_the_two_known_deployments",
     "fail",
     "the derivation that supplies every check's population. If it stops "
     "naming the real ConfigMap the population empties, and a check over an "
     "empty set passes on nothing -- this row is what says it would not"),

    (SUITE, "EXPECTED_TEST_COUNT = %d" % N_TESTS,
     "EXPECTED_TEST_COUNT = %d" % (N_TESTS - 1),
     "expected %d tests, collected %d" % (N_TESTS - 1, N_TESTS), "abort",
     "the pinned count is the guard on the guard"),
]


def sha(p):
    return hashlib.sha256(io.open(p, "rb").read()).hexdigest()


def read(p):
    return io.open(p, encoding="utf-8", newline="").read()


def write(p, t):
    io.open(p, "w", encoding="utf-8", newline="").write(t)


def run_suite():
    p = subprocess.run([sys.executable, "test_image_helper.py"], cwd=HERE,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    if shutil.which("helm") is None:
        print("UNRUN  helm is not on PATH -- no mutation was scored")
        return 2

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
            elif mode == "abort":
                ok = rc == 1 and catcher in out and not fails
            else:
                ok = rc == 2
            print("%02d %-5s %-6s %-24s %-52s rc=%d"
                  % (i, "OK" if ok else "MISS", mode, name, catcher[:52], rc))
            if not ok:
                problems.append("%02d %s [%s] %s\n   rc=%d fails=%s\n%s"
                                % (i, name, mode, why, rc, fails, out[-1500:]))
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
