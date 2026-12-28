# -*- coding: utf-8 -*-
u"""Test for .githooks/pre-commit: the Hebrew span ratchet block and the uv interpreter step.

HISTORY. This file was born on the 0.3.4 release line as a test of a TRANSPLANT: Lane B's
rule-3 block, copied byte for byte out of commit 958784d onto Lane A's hook at 9a56156. Its
section (4) asserted that the hook here WAS 958784d's hook, byte for byte, and its sandbox ran
the block with `python3`/`python` from PATH.

Main then changed the hook on purpose (6e7e8c3: a guard on every lane tree and private data
directory; 4635f7c: --no-renames, and every Python step runs through the project's uv .venv,
never python3 from PATH, refusing the commit if that .venv is missing or not 3.11.1). The
release line carries that hook byte for byte. From then on the transplant claim was false
by design, and its byte-identity checks could only fail. Chris, ruling 2026-12-21 (i), item 2:
"the commit-hook test is brought in line with the hook now on main". This is that test. The
byte-identity claim against 958784d is RETIRED, not weakened: a fixed historical object is
the wrong thing to compare a hook to once that hook is meant to change.

WHAT THIS FILE RUNS. It extracts the hook's own bytes -- the interpreter preamble
(REQUIRED_PY, refuse_env, uv_python) and the block between the ratchet markers -- and RUNS them
in a sandbox, with stubs standing in for `uv` and `git`. So what is checked is the behaviour
of the installed text, not a copy of what it is supposed to be.

WHAT THIS FILE DOES NOT RUN. Lane A's three path rules and real `uv` are tested by
.githooks/test_pre_commit.sh: 34 real commits in a throwaway repo, the same file as on main.
Section (4) here only checks that those rules' text is still in the hook.

THE MODULE IS NOT HERE. pipeline/reextract/hebrew_span_ceiling.py is Lane B's and lives on
`apparatus-next`; it is not on main and not on this branch. So on this tree the block's
absent-module branch is the LIVE one. Section (3) states that precondition BOTH WAYS: with the
module absent it requires the loud notice; the day the module arrives it requires the real
module to have run instead.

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
PRE_BEGIN = "REQUIRED_PY="          # the interpreter preamble runs from this line ...
PRE_END = BEGIN                    # ... up to the block's BEGIN marker
REQUIRED_PY = "3.11.1"

# Stands in for uv. Logs every call; answers the hook's version probe with $STUBPY; for the
# module run, exits as told by $STUBRC. Nothing real is run or installed.
STUB_UV = u"""#!/bin/sh
echo "$@" >> "$STUBLOG"
case "$*" in *"import sys"*) echo "${STUBPY:-3.11.1}"; exit 0;; esac
exit ${STUBRC:-0}
"""
# Stands in for git: the preamble's only git call is `rev-parse --show-toplevel`.
STUB_GIT = u"""#!/bin/sh
echo "$SANDBOX"
"""


def _hook_text():
    return io.open(HOOK, encoding="utf-8", newline="").read()


def _between(t, a, b, what):
    if t.count(a) != 1 or t.count(b) != 1:
        raise RuntimeError("%s: expected exactly one %r and one %r, got %d/%d"
                           % (what, a, b, t.count(a), t.count(b)))
    i, j = t.index(a), t.index(b)
    if j < i:
        raise RuntimeError("%s: end comes before start" % what)
    return i, j


def _block(text=None):
    u"""The committed bytes of the block, markers included. Fails if it is not exactly one."""
    t = text if text is not None else _hook_text()
    i, j = _between(t, BEGIN, END, "block")
    return t[i:j + len(END)] + u"\n"


def _preamble(text=None):
    u"""The committed bytes of the interpreter preamble: REQUIRED_PY= up to the block."""
    t = text if text is not None else _hook_text()
    i, j = _between(t, PRE_BEGIN, PRE_END, "preamble")
    return t[i:j]


def _sh():
    return shutil.which("sh") or shutil.which("bash")


def _exe(path, body):
    io.open(path, "w", encoding="utf-8", newline="\n").write(body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def module_present_in_tree():
    return os.path.isfile(os.path.join(REPO, MODULE_REL.replace("/", os.sep)))


def run_block(rc=0, module_present=True, with_uv=True, with_venv=True, py=REQUIRED_PY,
              script=None):
    u"""Run the hook's preamble + block in a sandbox.
    Returns (rc, stdout+stderr, [each uv call's argv as one string])."""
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
        if with_venv:
            os.makedirs(os.path.join(d, ".venv", "bin"))
            _exe(os.path.join(d, ".venv", "bin", "python"), u"#!/bin/sh\nexit 99\n")
        bin_ = os.path.join(d, "bin")
        os.makedirs(bin_)
        _exe(os.path.join(bin_, "git"), STUB_GIT)
        if with_uv:
            _exe(os.path.join(bin_, "uv"), STUB_UV)
        log = os.path.join(d, "uv.log")
        path = os.path.join(d, "block.sh")
        io.open(path, "w", encoding="utf-8", newline="\n").write(
            script if script is not None else _preamble() + _block())
        env = dict(os.environ)
        # Only the stubs are on PATH, so no real uv, git or python can answer for them.
        env["PATH"] = bin_
        env.update(STUBLOG=log, STUBRC=str(rc), STUBPY=py, SANDBOX=d)
        proc = subprocess.Popen([sh, path], cwd=d, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = proc.communicate()[0].decode("utf-8", "replace")
        seen = io.open(log, encoding="utf-8").read().splitlines() if os.path.exists(log) else []
        return proc.returncode, out, seen
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _module_runs(seen):
    return [s for s in seen if MODULE_REL in s]


def _direct_python_lines(text):
    u"""Non-comment, non-echo hook lines that name python/python3 other than through uv."""
    bad = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("echo"):
            continue
        for ok in ("uv_python", "--no-sync python", "/.venv/bin/python", "python.exe"):
            s = s.replace(ok, "")
        toks = s.replace('"', " ").replace(";", " ").replace("(", " ").split()
        if "python" in toks or "python3" in toks:
            bad.append(ln)
    return bad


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
    ck("the block invokes the module in exactly one place, through uv_python, and guards it "
       "in exactly one place",
       blk.count("uv_python -X utf8 " + MODULE_REL) == 1
       and blk.count("-X utf8 " + MODULE_REL) == 1
       and blk.count("[ ! -f " + MODULE_REL + " ]") == 1,
       (blk.count("uv_python -X utf8 " + MODULE_REL),
        blk.count("[ ! -f " + MODULE_REL + " ]")))
    ck("the block passes NO command argument, since `ratchet` is the module's default",
       "hebrew_span_ceiling.py check" not in blk and "hebrew_span_ceiling.py ratchet" not in blk)
    ck("the block names no bypass -- a refusal names the count and the files (Chris, 2026-11-22)",
       "no-verify" not in blk and "override" not in blk.lower())
    # Two-sided, because "the string is absent from the block" also passes on a hook that lost
    # the text entirely. Lane A's path rules DO name the override, in Lane A's refusal.
    ck("...and the one place that does name it is Lane A's refusal, still intact",
       text.count("no-verify") == 1 and "git commit --no-verify" in text,
       text.count("no-verify"))
    bad = _direct_python_lines(text)
    ck("no python or python3 is invoked directly: every Python step goes through uv",
       bad == [], bad[:3])

    print("")
    print("(2) every branch of the preamble + block, run in a sandbox with stub uv and git")
    rc_pass, out_pass, seen_pass = run_block(rc=0)
    ck("the module exiting 0 lets the commit proceed", rc_pass == 0, (rc_pass, out_pass[:120]))
    runs = _module_runs(seen_pass)
    ck("uv was asked to run the module once, frozen, no sync, in the project, with no "
       "command argument",
       len(runs) == 1 and runs[0].split()[:2] == ["run", "--project"]
       and runs[0].split()[3:] == ["--frozen", "--no-sync", "python", "-X", "utf8",
                                   MODULE_REL],
       seen_pass)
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
    ck("with the module missing, uv was not called at all", seen_abs == [], seen_abs)
    # 0.3.4 asserted the opposite here ("no interpreter does not refuse"). Main's hook refuses:
    # python3 from PATH is never a substitute for the project's .venv (4635f7c).
    rc_nouv, out_nouv, _ = run_block(rc=0, with_uv=False)
    ck("no uv on PATH REFUSES the commit, and says that uv is not on PATH",
       rc_nouv != 0 and "COMMIT REFUSED" in out_nouv and "uv is not on PATH" in out_nouv,
       (rc_nouv, out_nouv[:160]))
    rc_nov, out_nov, seen_nov = run_block(rc=0, with_venv=False)
    ck("no .venv REFUSES the commit before uv is called (uv would create one)",
       rc_nov != 0 and "has no .venv" in out_nov and seen_nov == [],
       (rc_nov, out_nov[:160], seen_nov))
    rc_py, out_py, seen_py = run_block(rc=0, py="3.11.18")
    ck("a .venv on another Python REFUSES the commit, and the module is not run",
       rc_py != 0 and ("not " + REQUIRED_PY) in out_py and _module_runs(seen_py) == [],
       (rc_py, out_py[:160], seen_py))

    print("")
    print("(3) the installed preamble + block against THIS tree -- precondition stated both ways")
    have_module = module_present_in_tree()
    print("      pipeline/reextract/hebrew_span_ceiling.py %s in this tree"
          % ("EXISTS" if have_module else "is ABSENT (Lane B's module is on apparatus-next)"))
    d = tempfile.mkdtemp(prefix="ratchet_hook_real_")
    try:
        script = os.path.join(d, "block.sh")
        io.open(script, "w", encoding="utf-8", newline="\n").write(_preamble(text) + blk)
        proc = subprocess.Popen([_sh(), script], cwd=REPO, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        out_real = proc.communicate()[0].decode("utf-8", "replace")
        rc_real = proc.returncode
    finally:
        shutil.rmtree(d, ignore_errors=True)
    ck("the installed preamble + block, run from the repository root with no staged change, "
       "ADMITS",
       rc_real == 0, (rc_real, out_real[-200:]))
    if have_module:
        ck("the module is here, so the REAL module ran and the notice branch was not taken",
           "did NOT run" not in out_real, out_real[:160])
    else:
        ck("the module is absent, so the LOUD notice fired, naming the module and dr-voluminous",
           "did NOT run" in out_real and MODULE_REL in out_real
           and "dr-voluminous" in out_real, out_real[:200])

    print("")
    print("(4) Lane A's path rules are still in the hook (their behaviour: test_pre_commit.sh)")
    ck("rule 1, rule 2 and rule 3 are each computed and each refuses",
       "d=$(printf '%s\\n' \"$staged\" | grep -E \"$CODE_ONLY_RE\" | grep -E \"$DATA_EXT_RE\")"
       in text
       and "p=$(printf '%s\\n' \"$staged\" | grep -E \"$DATA_DIR_RE\")" in text
       and "awk '$1==\"-\" && $2==\"-\" {print $3}' | grep -vE '^frontend/'" in text
       and 'if [ -n "$d" ] || [ -n "$p" ] || [ -n "$b" ]; then' in text)
    ck("both staged-file scans run with --no-renames, so a rename is seen as an add",
       "git diff --cached --name-only --no-renames" in text
       and "git diff --cached --numstat --no-renames" in text)

    print("")
    ck("check count is pinned, so a raise cannot quietly shorten the suite",
       n[0] == 22, n[0])

    print("")
    print("%s: %d/%d checks" % ("PASS" if not f[0] else "FAIL", n[0] - f[0], n[0]))
    return f[0]


if __name__ == "__main__":
    if not os.path.isfile(HOOK):
        print("UNRUN  no hook at %s -- these checks did not run" % HOOK)
        sys.exit(2)
    sys.exit(selftest())
