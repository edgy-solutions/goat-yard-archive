# -*- coding: utf-8 -*-
u"""Prove the pre-commit born-test is live, by mutation.

26 green checks say nothing on their own about whether they would notice rule 3 leaving the
hook, or `|| exit 1` becoming `|| true`. Each row below reintroduces one real way to get the
transplant wrong, runs the suite, and names the check that must be the one to fail. Files are
restored and the restoration verified by sha256.

    python -X utf8 .githooks/mutate_pre_commit_born_test.py

The suite's own check names are prose, so a row names a distinctive SUBSTRING of the name and
the harness matches it against the suite's "FAIL  ..." lines.

Rows 1-3 remove or alter the transplant. Rows 4-6 attack the block's behaviour, which only the
sandbox branches can see. Rows 7-8 attack Lane A's two rules, which this transplant must not
have touched. Rows 9-10 attack the suite's own instruments.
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
GREEN = "PASS: 26/26 checks"

BLOCK_START = "# --- BEGIN Lane B: Hebrew span ratchet"

MUTATIONS = [
    (HOOK,
     "py=$(command -v python3 || command -v python)\n",
     "",
     "stub was really the thing invoked", "fail",
     "the interpreter resolution removed, so `$py` is empty forever and the block takes its "
     "no-python notice branch on every commit. The markers survive, so a file-scoped look "
     "still sees rule 3 installed -- only running it sees that nothing is invoked"),

    (HOOK,
     "# Three rules:\n",
     "# Two rules:\n",
     "names three rules now", "fail",
     "the header saying two rules again. An operator reading the hook is told what guards "
     "this repo; a stale header is a wrong answer to that"),

    (HOOK,
     '"$py" -X utf8 pipeline/reextract/hebrew_span_ceiling.py || exit 1\n',
     '"$py" -X utf8 pipeline/reextract/hebrew_span_ceiling.py check || exit 1\n',
     "byte-identical to 958784d's committed hook", "fail",
     "a command argument added to the invocation. `ratchet` is the module's default and the "
     "ceiling over the signed set is a different number -- and the point of this row is that "
     "ANY edit to the block breaks the identity claim, which is what 'from 958784d' means"),

    (HOOK,
     " || exit 1\n",
     " || true\n",
     "REFUSING fails the commit", "fail",
     "the wall turned into a warning. No file-scoped check can see this; only running the "
     "block with a refusing stub can"),

    (HOOK,
     "elif [ ! -f pipeline/reextract/hebrew_span_ceiling.py ]; then\n",
     "elif false; then\n",
     "MISSING module does not refuse", "fail",
     "the absent-module guard disabled, so a branch that predates Lane B's module -- main, "
     "today -- would refuse every commit"),

    (HOOK,
     "#       the dr-voluminous side before every push.\" >&2\n",
     "#       the other side before every push.\" >&2\n",
     "LOUD notice fired", "fail",
     "the notice stops naming where the tree IS measured. A skip nobody can act on is the "
     "hole the loud-not-fatal design exists to avoid"),

    # ------------------------------------------------------- Lane A's two rules
    (HOOK,
     "     | grep -E '^pipeline/reextract/.*\\.(png|json|jsonl|html|md)$')\n",
     "     | cat)\n",
     "two rules still refuse on their own", "fail",
     "rule 1's filter removed. A transplant that quietly widens or breaks the rules it was "
     "appended to is the risk of editing another lane's file"),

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
     "       n[0] == 25, n[0])",
     "       n[0] == 24, n[0])",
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
