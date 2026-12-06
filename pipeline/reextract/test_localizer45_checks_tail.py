# -*- coding: utf-8 -*-
u"""Born-test: a run that records a check count taken BEFORE its artifacts were written FAILS.

    python test_localizer45_checks_tail.py

THE GAP THIS EXISTS FOR.  The paid run under lock 07f354144286024d printed `checks 1642 total` on
the console and wrote `"checks_total": 1264` into its own header artifact.  Both numbers were
honest readings of the same counter at different moments: `header["checks_total"] = CHECKS` ran
before `write_artifacts`, and the artifact writer runs 378 checks of its own.  One name sat over
two quantities, and nothing in the run could see it -- the discrepancy was found by reading the
console against the record by hand.

WHY THE FIX IS A SPLIT AND NOT A LATER ASSIGNMENT.  No file can contain the count of the checks
that produced it: writing the number runs checks, and counting those runs more.  Moving the
assignment after `write_artifacts` would only move the error, because the assignment is followed by
the write.  So the quantity is split into three that can each be known at a real moment --
`checks_precall`, `checks_before_artifacts`, `checks_total_final` -- and the last one lives in a
separate tail record written after the artifacts exist.  The residual gap is now ONE named file
write wide and is declared inside that record, instead of 378 checks hiding behind the word
"total".

WHAT IS ASSERTED, AT FOUR LAYERS -- passing one is not passing another:

  (1) THE NAME IS GONE.  No `header["checks_total"]` assignment survives in the module.  This is a
      claim about source text only, and it is listed first so it is not mistaken for the others.
  (2) THE INSTRUMENT MOVES.  `chk` increments `CHECKS`.  Asserted before anything is concluded
      from a counter that did NOT move, because an unchanged dead counter would pass layer (3) on
      nothing at all.
  (3) THE TAIL RUNS NO CHECKS.  `CHECKS` is unchanged across `write_checks_tail`.  That is what
      lets the tail report a number its own writing did not change, and the module's caller
      asserts the same thing with a bare `assert` -- deliberately not `chk`, which would increment
      the counter under measurement.
  (4) THE RUN PRODUCES BOTH NUMBERS AND THEY DIFFER.  A real `--stub-run` is executed through the
      CLI entry point, not by re-deriving behaviour from source: the header must carry
      `checks_before_artifacts` and a null `checks_total_final`, the tail must exist under the name
      the header cited, and `checks_total_final` must be STRICTLY GREATER than
      `checks_before_artifacts`.  That strict inequality is the defect's signature: on the old code
      the two were the same number under one name.

SCOPE.  This asserts that the two counts are separately recorded and that the second is larger.  It
does NOT assert that either count is correct, that the checks themselves are good checks, or that
378 is the right number of them -- a count cannot audit what it counts.  It also says nothing about
--send; the stub run exercises the same writer with no network and no key.
"""
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import localizer45_run as M          # noqa: E402
import write_scope as WS             # noqa: E402

FAIL = []


def check(ok, label, detail=""):
    print(("  ok   " if ok else "  FAIL ") + label + (("  -- " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


print(__doc__.strip().splitlines()[0])
print("")

# ---------------------------------------------------------------- (1) the name is gone
src = io.open(str(HERE / "localizer45_run.py"), encoding="utf-8").read()
# Comments mention the old name on purpose, to say what was wrong.  Strip them, so the assertion is
# about code and not about prose -- a printed rule satisfies a liveness check too.
code = "\n".join(l.split("#")[0] for l in src.splitlines())
check('header["checks_total"]' not in code,
      'no header["checks_total"] assignment survives in code',
      "found: " + repr([l.strip() for l in code.splitlines()
                        if 'header["checks_total"]' in l][:2]))
check('"checks_before_artifacts"' in code and '"checks_total_final"' in code,
      "the three-way split names are present in code")

# ---------------------------------------------------------------- (2) the instrument moves
_b = M.CHECKS
M.chk(True, "instrument-sensitivity probe: this check is supposed to be counted")
check(M.CHECKS - _b == 1, "chk() increments CHECKS, so an unchanged counter is informative",
      "delta %d" % (M.CHECKS - _b))

# ---------------------------------------------------------------- (3) the tail runs no checks
have = hasattr(M, "write_checks_tail")
check(have, "write_checks_tail exists")
if have:
    out = Path(WS.AUDITS) / "_laneB_checkstail_unit"
    if out.exists():
        shutil.rmtree(str(out))
    out.mkdir(parents=True)
    try:
        hdr = {"mode": "stub:unit", "run_sha16": "0" * 16, "checks_precall": 7,
               "checks_before_artifacts": 11,
               "checks_total_final_cite": "LOCALIZER45_stub-unit_%s.checks.json" % ("0" * 16)}
        before = M.CHECKS
        p = M.write_checks_tail(out, hdr, {"report": out / "x.md"}, 19)
        after = M.CHECKS
        check(after == before, "CHECKS unchanged across write_checks_tail",
              "ran %d check(s)" % (after - before))
        rec = json.load(io.open(str(p), encoding="utf-8"))
        check(rec["checks_during_artifact_write"] == 8,
              "the tail computes the delta it was given (19 - 11)",
              repr(rec.get("checks_during_artifact_write")))
        check(rec["checks_total_final"] == 19, "the tail records the post-artifact count")
        check(rec.get("self_sha16") and "excluded_from_every_count_here" in rec,
              "the tail is content-addressed and declares what it cannot count")
        # The citation guard: a header naming a different file must be refused, not written past.
        bad = dict(hdr, checks_total_final_cite="LOCALIZER45_somethingelse.checks.json")
        try:
            M.write_checks_tail(out, bad, {}, 19)
            check(False, "a header citing the wrong tail filename is refused")
        except AssertionError:
            check(True, "a header citing the wrong tail filename is refused")
    finally:
        shutil.rmtree(str(out), ignore_errors=True)

# ---------------------------------------------------------------- (4) through the entry point
out = Path(WS.AUDITS) / "_laneB_checkstail_stub"
if out.exists():
    shutil.rmtree(str(out))
cmd = [sys.executable, "-X", "utf8", str(HERE / "localizer45_run.py"),
       "--stub-run", "--out-dir", str(out), "--keep"]
print("")
print("  running: %s" % " ".join(cmd[3:]))
r = subprocess.run(cmd, cwd=str(HERE), capture_output=True, text=True, encoding="utf-8",
                   errors="replace")
log = (r.stdout or "") + (r.stderr or "")
io.open(str(HERE / "_checkstail_stub.log"), "w", encoding="utf-8").write(log)
check(r.returncode == 0, "the stub run exits 0",
      "exit %d; tail of log: %s" % (r.returncode, log.strip().splitlines()[-1:]))
try:
    hdrs = sorted(out.glob("LOCALIZER45_*_*.json"))
    hdrs = [p for p in hdrs if not p.name.endswith(".checks.json")]
    tails = sorted(out.glob("*.checks.json"))
    check(len(hdrs) == 1, "exactly one header artifact", repr([p.name for p in hdrs]))
    check(len(tails) == 1, "exactly one tail record", repr([p.name for p in tails]))
    if hdrs and tails:
        h = json.load(io.open(str(hdrs[0]), encoding="utf-8"))
        t = json.load(io.open(str(tails[0]), encoding="utf-8"))
        check("checks_total" not in h, "the header has no `checks_total` key")
        check(h.get("checks_total_final") is None,
              "the header declares checks_total_final as null, not as a guess")
        check(h.get("checks_total_final_cite") == tails[0].name,
              "the header cites the tail by the name on disk",
              "%r vs %r" % (h.get("checks_total_final_cite"), tails[0].name))
        check(isinstance(h.get("checks_before_artifacts"), int)
              and h["checks_before_artifacts"] > 0,
              "the header carries a positive checks_before_artifacts",
              repr(h.get("checks_before_artifacts")))
        check(t["checks_before_artifacts"] == h["checks_before_artifacts"],
              "header and tail agree on the pre-artifact count")
        check(t["checks_total_final"] > t["checks_before_artifacts"],
              "THE BORN ASSERTION: the run total is strictly greater than the pre-artifact count",
              "%s vs %s -- equal means the defect is back"
              % (t.get("checks_total_final"), t.get("checks_before_artifacts")))
        check(t["checks_during_artifact_write"]
              == t["checks_total_final"] - t["checks_before_artifacts"],
              "the recorded delta is the difference of the two recorded counts")
        print("")
        print("  measured: pre-call %s, before artifacts %s, during the artifact write %s, "
              "final %s" % (t["checks_precall"], t["checks_before_artifacts"],
                            t["checks_during_artifact_write"], t["checks_total_final"]))
finally:
    shutil.rmtree(str(out), ignore_errors=True)
    try:
        os.unlink(str(HERE / "_checkstail_stub.log"))
    except OSError:
        pass

print("")
if FAIL:
    print("FAILED %d of the assertions above: %s" % (len(FAIL), "; ".join(FAIL)))
    sys.exit(1)
print("all green")
