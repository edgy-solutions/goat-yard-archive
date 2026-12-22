# -*- coding: utf-8 -*-
u"""Prove the pre-commit hook test is live, by mutation.

23 green checks say nothing on their own about whether they would notice the ratchet block
leaving the hook, `|| exit 1` becoming `|| true`, or a Python step going back to python3 from
PATH. Each row below reintroduces one real way to get the hook wrong, runs the suite, and names
the check that must be the one to fail. Files are restored and the restoration verified by
sha256.

    python -X utf8 .githooks/mutate_pre_commit_born_test.py

The suite's own check names are prose, so a row names a distinctive SUBSTRING of the name and
the harness matches it against the suite's "FAIL  ..." lines.

The rows were rewritten with the suite (Chris, ruling 2026-12-21 (i), item 2: the commit-hook
test brought in line with the hook now on main). The 0.3.4 rows were aimed at the transplant
from 958784d and at text main's hook no longer has (`"$py" -X utf8 ...`), so they could only
report anchor failures.

Rows 1-5 attack the ratchet block. Rows 6-7 attack the uv interpreter step. Rows 8-9 attack
Lane A's path rules. Rows 10-12 attack the suite's own instruments.
"""
import hashlib
import io
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, "pre-commit")
SUITE = os.path.join(HERE, "test_pre_commit_hook.py")
GREEN = "PASS: 23/23 checks"

MUTATIONS = [
    # ---------------------------------------------------------- the ratchet block
    (HOOK,
     "  uv_python -X utf8 pipeline/reextract/hebrew_span_ceiling.py || exit 1\n",
     "  python3 -X utf8 pipeline/reextract/hebrew_span_ceiling.py || exit 1\n",
     "invokes the module in exactly one place, through", "fail",
     "the module run from python3 on PATH again, the 0.3.4 way. On the server that is the "
     "system Python, not the project's"),

    (HOOK,
     "  uv_python -X utf8 pipeline/reextract/hebrew_span_ceiling.py || exit 1\n",
     "  uv_python -X utf8 pipeline/reextract/hebrew_span_ceiling.py check || exit 1\n",
     "passes NO command argument", "fail",
     "a command argument added to the invocation. `ratchet` is the module's default and the "
     "ceiling over the signed set is a different number"),

    (HOOK,
     "hebrew_span_ceiling.py || exit 1\n",
     "hebrew_span_ceiling.py || true\n",
     "REFUSING fails the commit", "fail",
     "the wall turned into a warning. No file-scoped check can see this; only running the "
     "block with a refusing stub can"),

    (HOOK,
     "if [ ! -f pipeline/reextract/hebrew_span_ceiling.py ]; then\n",
     "if false; then\n",
     "MISSING module does not refuse", "fail",
     "the absent-module guard disabled, so a branch that predates Lane B's module -- main, "
     "today -- would refuse every commit"),

    (HOOK,
     "#       the dr-voluminous side before every push.\" >&2\n",
     "#       the other side before every push.\" >&2\n",
     "LOUD notice fired", "fail",
     "the notice stops naming where the tree IS measured. A skip nobody can act on is the "
     "hole the loud-not-fatal design exists to avoid"),

    # ---------------------------------------------------- the uv interpreter step
    (HOOK,
     "  command -v uv >/dev/null 2>&1 || refuse_env \"uv is not on PATH.\"\n",
     "",
     "no uv on PATH REFUSES", "fail",
     "the uv check removed. The commit is still refused, by the version probe failing, but "
     "the refusal no longer says why -- a committer is told the .venv did not start"),

    (HOOK,
     "  uv run --project \"$top\" --frozen --no-sync python \"$@\"\n",
     "  uv run --project \"$top\" --no-sync python \"$@\"\n",
     "uv was asked to run the module once", "fail",
     "--frozen dropped, so uv may rewrite uv.lock during a commit"),

    # ------------------------------------------------------- Lane A's path rules
    (HOOK,
     "d=$(printf '%s\\n' \"$staged\" | grep -E \"$CODE_ONLY_RE\" | grep -E \"$DATA_EXT_RE\")\n",
     "d=\"\"\n",
     "rule 1, rule 2 and rule 3", "fail",
     "rule 1's scan removed. Its behaviour is test_pre_commit.sh's to prove; this row proves "
     "the text check here notices it is gone"),

    (HOOK,
     '  echo "# Deliberate override (know why): git commit --no-verify"\n',
     "",
     "one place that does name it is Lane A's refusal", "fail",
     "Lane A's override line deleted. The block must name no bypass; that is Lane B's rule "
     "for Lane B's text, and it is not a licence to edit Lane A's refusal"),

    # -------------------------------------------------- the suite's instruments
    (SUITE,
     '    rc_ref, out_ref, _ = run_block(rc=1)\n',
     '    rc_ref, out_ref, _ = run_block(rc=0)\n',
     "REFUSING fails the commit", "fail",
     "the refusing stub told to exit 0, i.e. the mutation that is supposed to drive the "
     "refusal branch never happens. The check then passes on nothing, so it must fail here"),

    (SUITE,
     'echo "$@" >> "$STUBLOG"\n',
     ': "$@"\n',
     "uv was asked to run the module once", "fail",
     "the stub uv stops logging. Every 'uv was / was not called' check then reads an empty "
     "log; the positive check must notice that nothing was recorded"),

    (SUITE,
     "       n[0] == 22, n[0])",
     "       n[0] == 21, n[0])",
     "check count is pinned", "fail",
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
    p = subprocess.run([sys.executable, "-B", "-X", "utf8",
                        os.path.join(".githooks", "test_pre_commit_hook.py")],
                       cwd=os.path.dirname(HERE), capture_output=True, text=True,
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
            fails = re.findall(r"  FAIL  (.{0,60})", out)
            ok = rc != 0 and any(catcher in ln for ln in fails)
            print("%02d %-5s %-20s %-44s rc=%d  (%d fail line(s))"
                  % (i, "OK" if ok else "MISS", name, catcher[:44], rc, len(fails)))
            if not ok:
                problems.append("%02d %s %s\n   rc=%d\n   fails=%r\n%s"
                                % (i, name, why, rc, fails[:6], out[-1200:]))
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
