# -*- coding: utf-8 -*-
u"""Born-test: the Anthropic key file is named by ONE environment variable, and a refusal never
carries the path.

    uv run --frozen --extra pipeline python -X utf8 test_localizer45_keyfile.py

THE RULE (Chris, 2026-12-13, item 2).  No default path.  The path comes from one environment
variable that Chris sets.  Unset or missing file -> refuse loudly before any call.  Never print or
record the path; the run record says only that a key file was read and names the variable.

WHAT IS ASSERTED:
  (1) read_anthropic_key refuses when the variable is unset, names a missing file, or names an
      empty file -- and each refusal names the VARIABLE and does not contain the path.
  (2) It admits: a file holding a key returns the key, stripped.  (A refusal test alone would pass
      on a reader that refused everything.)
  (3) It reads only the variable it is given: a key placed in ANTHROPIC_API_KEY, the old second
      source, is not used.
  (4) The source holds no second route to a key file: no --anthropic-key-file option, no
      ANTHROPIC_API_KEY fallback, no key-file literal.  The scan is proved live first, on a planted
      line, because a scan for an absent literal passes on nothing.
WHAT IS NOT ASSERTED: the --send branch itself.  It runs only after the pre-call gates, which
cannot pass on this machine until the data root is re-rooted (job 1).  The header field
`anthropic_key` is likewise only written by a run.

THE COUNT IS ASSERTED: a raise outside `check` aborts; the final count must equal EXPECTED.
"""
import io
import os
import re
import sys
import tempfile

import localizer45_run as L

EXPECTED = 12
N = 0
FAILS = []


def check(name, cond, detail=""):
    global N
    N += 1
    print("%s  %s%s" % ("ok  " if cond else "FAIL", name, ("  -- " + detail) if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def attempt(env):
    try:
        return "key", L.read_anthropic_key(env)
    except L.KeyFileError as e:
        return "refused", str(e)


V = L.ANTHROPIC_KEY_FILE_ENV
check("the variable is GYA_ANTHROPIC_KEY_FILE", V == "GYA_ANTHROPIC_KEY_FILE", V)

with tempfile.TemporaryDirectory(prefix="laneB_keyfile_test_") as d:
    missing = os.path.join(d, "no_such_file_marker_7f3a")
    empty = os.path.join(d, "empty_marker_9c1d")
    good = os.path.join(d, "good_marker_2b8e")
    io.open(empty, "w").close()
    with io.open(good, "w", encoding="utf-8") as f:
        f.write("  not-a-real-key-for-test  \n")

    # (1) refuse, naming the variable, never the path
    k, msg = attempt({})
    check("unset variable is refused", k == "refused", msg)
    check("the unset refusal names the variable", V in msg, msg)
    for label, path in (("a missing file", missing), ("an empty file", empty)):
        k, msg = attempt({V: path})
        check("%s is refused" % label, k == "refused", msg)
        check("%s: the refusal does not carry the path" % label,
              path not in msg and os.path.basename(path) not in msg and d not in msg, msg)

    # (2) admit
    k, val = attempt({V: good})
    check("a key file is read and stripped", k == "key" and val == "not-a-real-key-for-test",
          "%s %r" % (k, val if k == "refused" else len(val)))

    # (3) only the one variable
    k, msg = attempt({"ANTHROPIC_API_KEY": "not-a-real-key-for-test"})
    check("a key in ANTHROPIC_API_KEY is not used", k == "refused", msg)

# (4) no second route, in the source.  Comments and docstrings may name the old option to say it is
# gone, so the scan is over CODE lines only: comment lines are dropped first.
SRC = io.open(L.__file__, encoding="utf-8").read()
FORBIDDEN = re.compile(r"--anthropic-key-file|ANTHROPIC_API_KEY|\.key[\"']|claud_gya")


def code_hits(text):
    return [ln for ln in text.splitlines()
            if not ln.lstrip().startswith("#") and FORBIDDEN.search(ln)]


check("LIVENESS: the scan finds a planted option line",
      len(code_hits('    ap.add_argument("--anthropic-key-file", default=X)\n# --anthropic-key-file\n')) == 1)
hits = code_hits(SRC)
check("no code line names a second route to a key file", hits == [], repr(hits[:3]))
check("argparse has no key-file option", "--anthropic-key-file" not in SRC, "")

print("")
if N != EXPECTED:
    print("CHECK COUNT %d != %d" % (N, EXPECTED))
    sys.exit(1)
if FAILS:
    print("FAIL: %d of %d" % (len(FAILS), N))
    sys.exit(1)
print("%d checks, all ok" % N)
