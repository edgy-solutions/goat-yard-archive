# -*- coding: utf-8 -*-
u"""Born-test for .githooks/pre-commit on the RELEASE line: three rules, and a transplant.

Chris, 2026-11-22 (overnight ruling, item 4): build 0.3.4 with born-tests, in order, ending
with "hook rule 3 from 958784d".

958784d is Lane B's commit on `apparatus-next`. Its rule-3 block is installed here by copying
the COMMITTED BYTES out of that object, not by retyping them and not by applying its diff. The
sandbox machinery below -- the interpreter stub, the four-branch mutation of the block -- is
Lane B's, copied from pipeline/reextract/test_precommit_span_ratchet.py in the same commit.
Section (4) is this lane's own, and it is the part the ruling actually asks about: that what
landed on the release branch IS 958784d's hook and that Lane A's two rules survived it.

What this file does NOT do is assert that the hook SAYS the right thing. It extracts the bytes
between the block's markers and RUNS them, with a stub standing in for the interpreter, so what
is checked is the behaviour of the installed block and not a copy of what it is supposed to be.

THE MODULE IS NOT HERE. pipeline/reextract/hebrew_span_ceiling.py is Lane B's and lives on
`apparatus-next`; it is not on main and not on this branch. So on this tree the block's
absent-module branch is the LIVE one, and a committer on main gets the notice, not the ratchet.
That is a fact about the branch, not a defect, and both of the checks that depend on it state
their precondition BOTH WAYS: with the module absent they require the loud notice, and the day
the module arrives they require the real module to have run instead. Neither reading is a skip.

Run: python -X utf8 .githooks/test_pre_commit_hook.py
"""
import io
import os
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
HOOK = os.path.join(HERE, "pre-commit")
MODULE_REL = "pipeline/reextract/hebrew_span_ceiling.py"
BEGIN = "# --- BEGIN Lane B: Hebrew span ratchet"
END = "# --- END Lane B: Hebrew span ratchet ---"

# The source of the block, and the base it was transplanted onto. Both are read from git, so
# the claim "rule 3 from 958784d" is scored against the object and never against a copy.
SRC_COMMIT = "958784d"
# The hook 958784d was written against, and the one this branch carried: Lane A's
# two-rule guard. cc6b1af changed this file on the lane branches and is NOT on main,
# which is why the base here is 9a56156 and not that.
BASE_COMMIT = "9a56156"
BASE_RULES = ("#  1) no *.png/*.json/*.jsonl/*.html/*.md staged under the code-only "
              "pipeline/reextract/ tree")

STUB = u"""#!/bin/sh
# Stands in for the interpreter, records what the block asked it to run, and exits as told.
echo "$@" >> "$STUBLOG"
exit ${STUBRC:-0}
"""


def _hook_text():
    return io.open(HOOK, encoding="utf-8", newline="").read()


def _block(text=None):
    u"""The committed bytes of the block, markers included. Fails if it is not exactly one."""
    t = text if text is not None else _hook_text()
    if t.count(BEGIN) != 1 or t.count(END) != 1:
        raise RuntimeError("expected exactly one BEGIN and one END marker, got %d/%d"
                           % (t.count(BEGIN), t.count(END)))
    i, j = t.index(BEGIN), t.index(END) + len(END)
    if j < i:
        raise RuntimeError("END comes before BEGIN")
    return t[i:j] + u"\n"


def _sh():
    return shutil.which("sh") or shutil.which("bash")


def _git(*args):
    u"""Read-only git. A missing object is a FAILURE here, not a skip: this file's whole
    claim is about an object, so a tree that cannot read it cannot make the claim."""
    p = subprocess.Popen(("git",) + args, cwd=REPO, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE)
    out, err = p.communicate()
    if p.returncode != 0:
        raise RuntimeError("git %s failed (%d): %s -- the transplant claim is UNMEASURED, "
                           "which is a failure. %s must be reachable from this tree."
                           % (" ".join(args), p.returncode,
                              err.decode("utf-8", "replace").strip()[:200], SRC_COMMIT))
    return out.decode("utf-8")


def module_present_in_tree():
    return os.path.isfile(os.path.join(REPO, MODULE_REL.replace("/", os.sep)))


def run_block(rc=0, module_present=True, with_python=True, block=None):
    u"""Run the committed block in a sandbox. Returns (rc, stdout+stderr, [argv the stub saw])."""
    sh = _sh()
    if not sh:
        raise RuntimeError("no sh on PATH: the block cannot be executed here, so these checks "
                           "are UNMEASURED -- which is a failure, not a skip")
    d = tempfile.mkdtemp(prefix="ratchet_hook_")
    try:
        os.makedirs(os.path.join(d, "pipeline", "reextract"))
        if module_present:
            io.open(os.path.join(d, MODULE_REL.replace("/", os.sep)), "w",
                    encoding="utf-8").write(u"# placeholder; the stub is what runs\n")
        bin_ = os.path.join(d, "bin")
        os.makedirs(bin_)
        log = os.path.join(d, "stub.log")
        if with_python:
            # BOTH names, so whichever `command -v` resolves first is the stub and not a real one.
            for name in ("python", "python3"):
                p = os.path.join(bin_, name)
                io.open(p, "w", encoding="utf-8", newline="\n").write(STUB)
                os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        script = os.path.join(d, "block.sh")
        io.open(script, "w", encoding="utf-8", newline="\n").write(
            block if block is not None else _block())
        env = dict(os.environ)
        # An EMPTY PATH would also make `command -v` fail, but then nothing in the block's own
        # `if` could run either. Keep a real PATH and simply withhold the interpreter.
        env["PATH"] = bin_ if with_python else os.path.join(d, "empty")
        env["STUBLOG"] = log
        env["STUBRC"] = str(rc)
        proc = subprocess.Popen([sh, script], cwd=d, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = proc.communicate()[0].decode("utf-8", "replace")
        seen = io.open(log, encoding="utf-8").read().splitlines() if os.path.exists(log) else []
        return proc.returncode, out, seen
    finally:
        shutil.rmtree(d, ignore_errors=True)


def selftest():
    n, f = [0], [0]

    def ck(name, cond, extra=""):
        n[0] += 1
        if cond:
            print("  ok    %s" % name)
        else:
            f[0] += 1
            print("  FAIL  %s   %s" % (name, extra))

    print("(1) the block is installed, once, and the hook still parses")
    text = _hook_text()
    ck("the hook exists and carries exactly one copy of the block",
       text.count(BEGIN) == 1 and text.count(END) == 1, (text.count(BEGIN), text.count(END)))
    blk = _block(text)
    sh = _sh()
    ck("`sh -n` parses the WHOLE hook, not just the block",
       sh is not None and subprocess.call([sh, "-n", HOOK]) == 0, sh)
    ck("the block comes BEFORE the hook's final `exit 0`, so it is reached",
       text.index(BEGIN) < text.rindex("exit 0") and text.rstrip().endswith("exit 0"))
    ck("the hook names three rules now, and the third is this one",
       "# Three rules:" in text and "may not rise" in text)
    ck("the block invokes the module in exactly one place, and guards it in exactly one place",
       blk.count('"$py" -X utf8 ' + MODULE_REL) == 1
       and blk.count('[ ! -f ' + MODULE_REL + ' ]') == 1,
       (blk.count('"$py" -X utf8 ' + MODULE_REL), blk.count('[ ! -f ' + MODULE_REL + ' ]')))
    ck("the block passes NO command argument, since `ratchet` is the module's default",
       "hebrew_span_ceiling.py check" not in blk and "hebrew_span_ceiling.py ratchet" not in blk)
    ck("the block names no bypass -- a refusal names the count and the files (Chris, 2026-11-22)",
       "no-verify" not in blk and "override" not in blk.lower())
    # Two-sided, because "the string is absent from the block" also passes on a hook that lost
    # the text entirely. Lane A's own two rules DO name the override; that is Lane A's text in
    # Lane A's file and 958784d left it alone, so it must still be there.
    ck("...and the one place that does name it is Lane A's refusal, still intact",
       text.count("no-verify") == 1 and "git commit --no-verify" in text,
       text.count("no-verify"))

    print("")
    print("(2) every branch of the block, driven by mutation (machinery from 958784d)")
    rc_pass, out_pass, seen_pass = run_block(rc=0)
    ck("the module exiting 0 lets the commit proceed", rc_pass == 0, (rc_pass, out_pass[:80]))
    ck("the stub was really the thing invoked, with the module and no command argument",
       len(seen_pass) == 1 and seen_pass[0].split() == ["-X", "utf8", MODULE_REL], seen_pass)
    rc_ref, out_ref, _ = run_block(rc=1)
    ck("the module REFUSING fails the commit -- the whole point, proved by mutation",
       rc_ref != 0, (rc_ref, out_ref[:80]))
    rc_odd, _, _ = run_block(rc=7)
    ck("any non-zero exit fails the commit, not only 1", rc_odd != 0, rc_odd)
    rc_abs, out_abs, seen_abs = run_block(rc=1, module_present=False)
    ck("a MISSING module does not refuse: branches that predate it stay committable",
       rc_abs == 0, (rc_abs, out_abs[:80]))
    ck("...but it is LOUD: the notice says the ratchet did not run, and where the tree is "
       "measured instead",
       "did NOT run" in out_abs and "dr-voluminous" in out_abs, out_abs[:120])
    ck("with the module missing, nothing was invoked at all", seen_abs == [], seen_abs)
    rc_nopy, out_nopy, _ = run_block(rc=1, with_python=False)
    ck("no interpreter on PATH does not refuse either, and says so",
       rc_nopy == 0 and "did NOT run" in out_nopy, (rc_nopy, out_nopy[:100]))

    print("")
    print("(3) the installed block against THIS tree -- precondition stated both ways")
    have_module = module_present_in_tree()
    print("      pipeline/reextract/hebrew_span_ceiling.py %s in this tree"
          % ("EXISTS" if have_module else "is ABSENT (Lane B's module is on apparatus-next)"))
    d = tempfile.mkdtemp(prefix="ratchet_hook_real_")
    try:
        script = os.path.join(d, "block.sh")
        io.open(script, "w", encoding="utf-8", newline="\n").write(blk)
        proc = subprocess.Popen([_sh(), script], cwd=REPO, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        out_real = proc.communicate()[0].decode("utf-8", "replace")
        rc_real = proc.returncode
    finally:
        shutil.rmtree(d, ignore_errors=True)
    ck("the installed block, run from the repository root with no staged change, ADMITS",
       rc_real == 0, (rc_real, out_real[-200:]))
    if have_module:
        ck("the module is here, so the REAL module ran and neither notice branch was taken",
           "did NOT run" not in out_real, out_real[:160])
    else:
        # The live reading on main and on this release branch. It is asserted, not skipped:
        # what a committer here actually gets is the notice, and it must name the module and
        # where the tree is measured instead.
        ck("the module is absent, so the LOUD notice fired, naming the module and dr-voluminous",
           "did NOT run" in out_real and MODULE_REL in out_real
           and "dr-voluminous" in out_real, out_real[:200])

    print("")
    print("(4) the transplant: what landed here IS 958784d's hook, and rules 1-2 survived")
    src = _git("show", "%s:.githooks/pre-commit" % SRC_COMMIT)
    base = _git("show", "%s^:.githooks/pre-commit" % SRC_COMMIT)
    ck("the hook is byte-identical to %s's committed hook" % SRC_COMMIT, text == src,
       "lengths %d vs %d" % (len(text), len(src)))
    ck("the block in this file is byte-identical to the block in that commit",
       blk == _block(src))
    # The base matters as much as the source. 958784d was written against a hook this branch
    # happens to carry byte for byte, which is why a transplant was possible at all; if the
    # base ever diverges, whole-file identity above would be the wrong claim to make and this
    # check is what says so.
    ck("the hook %s was written against is Lane A's own hook from %s, byte for byte"
       % (SRC_COMMIT, BASE_COMMIT),
       base == _git("show", "%s:.githooks/pre-commit" % BASE_COMMIT),
       "a diverged base would make whole-file identity the wrong claim to make")
    added = [l for l in src.splitlines() if l not in base.splitlines()]
    removed = [l for l in base.splitlines() if l not in src.splitlines()]
    ck("the only line that LEFT Lane A's hook is the two-rules header",
       removed == ["# Two rules:"], removed)
    ck("Lane A's rule 1 and rule 2 lines are untouched",
       BASE_RULES in text and BASE_RULES in base
       and "#  2) no new BINARY file staged anywhere outside frontend/" in text)
    ck("every added line is inside the block or is the three-rules header",
       all(l in blk or l.startswith("# Three rules") or l.startswith("#  3)")
           for l in added), [l for l in added if l not in blk][:4])
    ck("Lane A's two rules still refuse on their own: the data-shaped grep and the binary scan "
       "are both still in the hook",
       "^pipeline/reextract/.*\\.(png|json|jsonl|html|md)$" in text
       and 'awk \'$1=="-" && $2=="-" {print $3}\'' in text)

    print("")
    ck("born-test check count is pinned, so a raise cannot quietly shorten the suite",
       n[0] == 25, n[0])

    print("")
    print("%s: %d/%d checks" % ("PASS" if not f[0] else "FAIL", n[0] - f[0], n[0]))
    return f[0]


if __name__ == "__main__":
    if not os.path.isfile(HOOK):
        print("UNRUN  no hook at %s -- these checks did not run" % HOOK)
        sys.exit(2)
    sys.exit(selftest())
