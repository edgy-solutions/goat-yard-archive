# -*- coding: utf-8 -*-
u"""Mutation pass over binary_scored_run.py's born-tests.

80 green checks are a claim about the suite, not about the guards. Each
mutation below breaks ONE registered behaviour and must come back red AT A
NAMED CHECK -- a mutation that still passes means the check beside it is
decoration, and a mutation that dies with a traceback somewhere else means the
check I thought covered it does not.

Each row is (label, find, replace, fragment the failing check must contain).
"""
import io
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# Beside me, and this interpreter. A harness pinned to one machine's absolute
# paths cannot reproduce the number it reports.
SRC = os.path.join(HERE, "binary_scored_run.py")
PY = sys.executable

MUTATIONS = [
    # --- the registered thresholds ------------------------------------
    ("FP upper threshold loosened to 0.99",
     "FP_UPPER_PASS = 0.15", "FP_UPPER_PASS = 0.99",
     "2 false positives is INCONCLUSIVE"),
    ("specificity floor dropped to 0",
     "SPEC_FLOOR = 0.80", "SPEC_FLOOR = 0.0",
     "FAIL on the specificity floor"),
    ("balanced-accuracy PASS bar dropped to 0",
     "BAL_ACC_PASS = 0.75", "BAL_ACC_PASS = 0.0",
     "the PASS clause is a conjunction"),
    ("balanced-accuracy FAIL bar dropped to 0",
     "BAL_ACC_FAIL = 0.65", "BAL_ACC_FAIL = 0.0",
     "is a FAIL even with ZERO false positives"),
    ("registered band read as an UNCONDITIONAL pass at 0-1 FPs",
     '        elif bal >= BAL_ACC_PASS:', '        elif True:',
     "does NOT adjudicate that cell"),
    ("UNSCORABLE negatives floor removed",
     "FLOOR_NEGATIVES = 30", "FLOOR_NEGATIVES = 0",
     "UNSCORABLE"),
    ("k-instability floor raised off zero",
     "K_INSTABILITY_FLOOR = 0", "K_INSTABILITY_FLOOR = 5",
     "no majority"),

    # --- Clopper-Pearson ----------------------------------------------
    ("bisection cut to 3 iterations",
     "for _ in range(200):", "for _ in range(3):",
     "registered FP upper bounds"),
    ("x == n returns 0.0 instead of 1.0",
     "    if x == n:\n        return 1.0", "    if x == n:\n        return 0.0",
     "x=n returns 1.0"),
    ("rule of three substituted for the exact bound",
     "        if binom_cdf_le(x, n, mid) > alpha:\n            lo = mid\n        else:\n            hi = mid",
     "        if 3.0 / n > mid:\n            lo = mid\n        else:\n            hi = mid",
     "registered FP upper bounds"),
    ("empty denominator given a bound instead of a refusal",
     '    if n <= 0:\n        raise RunFault("cp_upper needs n > 0',
     '    if n < 0:\n        raise RunFault("cp_upper needs n > 0',
     "empty denominator is refused"),

    # --- McNemar -------------------------------------------------------
    ("one-sided p reported as two-sided",
     "    p = min(1.0, 2.0 * tail)", "    p = min(1.0, 1.0 * tail)",
     "registered modest effect is NOT"),
    ("no discordant pairs reported as p=1.0",
     '        return {"b": b, "c": c, "n_discordant": 0, "p_two_sided": None,',
     '        return {"b": b, "c": c, "n_discordant": 0, "p_two_sided": 1.0,',
     "NO p-value"),
    ("sign direction inverted",
     '    sign = ("this run higher" if b > c else',
     '    sign = ("this run higher" if b < c else',
     "sign is stated, both ways"),

    # --- the frozen prompt --------------------------------------------
    ("frozen-prompt sha gate inverted",
     "    if sha != FROZEN_PROMPT_SHA256:", "    if sha == FROZEN_PROMPT_SHA256:",
     "not the frozen wording is REFUSED"),
    ("prompt read as text instead of bytes",
     '    raw = io.open(path, "rb").read()\n    sha = hashlib',
     '    raw = io.open(path, "r").read().encode("utf-8")\n    sha = hashlib',
     "hashed as BYTES"),

    # --- the dirty-tree refusal ---------------------------------------
    ("dirty-tree refusal disarmed",
     '    if dirty != "clean":', '    if dirty == "impossible-value":',
     "untracked file in that same repo is REFUSED"),

    # --- the inventory hash -------------------------------------------
    ("inventory hash gate disarmed",
     "    if sha[:16] != ITEM_LIST_SHA256_PREFIX:", "    if False:",
     "registered\n        f5b91eac61fe4bda is REFUSED"),

    # --- the census shape gates ---------------------------------------
    ("38-negatives gate disarmed",
     "    if len(negatives) != 38:", "    if len(negatives) < 0:",
     "37 non-attribution items is a FAULT"),
    ("31-census-matches gate disarmed",
     "    if len(in_census) != 31:", "    if len(in_census) < 0:",
     "30 census matches instead of 31"),
    ("exactly-one-V38 gate weakened to at-least-one",
     "    if len(v38) != 1:", "    if len(v38) < 1:",
     "TWO items matching V38"),
    ("V38 identified by row id alone, not by sid",
     '    if v38[0]["sid_key"] != V38_SID:', "    if False:",
     "row id alone does not identify"),

    # --- the comparator ------------------------------------------------
    ("multi-order 'null' arm accepted",
     "    if len(orders) != 1:", "    if len(orders) < 1:",
     "spanning several orders"),
    ("short comparator units accepted",
     "        if len(labs) != BASELINE_K:", "        if len(labs) < 1:",
     "fewer than 8 draws"),
    ("unpaired comparator accepted",
     "    if set(by) != set(positive_sids):", "    if False:",
     "PAIRED"),
    ("attribution -> yes mapping inverted",
     '                              ("yes" if lab == "attribution" else "no")',
     '                              ("yes" if lab != "attribution" else "no")',
     "maps to yes"),
    ("order arm used as the comparator",
     '    null = [c for c in cells if c.get("arm") == BASELINE_ARM]',
     '    null = [c for c in cells if c.get("arm") != BASELINE_ARM]',
     "comparator is the NULL arm"),

    # --- collapsing to text --------------------------------------------
    ("collapse pools a positive with a negative",
     "        if len(expected) != 1:", "        if False:",
     "disagree about the EXPECTED answer"),
    ("collapse counts items, not pooled draws",
     "        for u in group:\n            answers.extend(u[\"answers\"])",
     "        for u in group:\n            answers.extend(u[\"answers\"][:1])",
     "POOLED 24 draws"),

    # --- UNSCORABLE precedence ------------------------------------------
    ("UNSCORABLE branch skipped so a floor breach can wear a verdict",
     "    if unscorable:", "    if False and unscorable:",
     "UNSCORABLE"),

    # --- the argument surface -------------------------------------------
    ("a declared flag removed from READS_FLAGS",
     '               "--num-predict", "--seed", "--min-prompt-rate")',
     '               "--num-predict", "--seed")',
     "exactly the"),
    ("k no longer pinned to 8",
     '             "--k", int, lambda n: n == 8,',
     '             "--k", int, lambda n: n > 0,',
     "pinned to 8 in main()"),

    # --- the sensitivity figures ----------------------------------------
    ("sensitivity path disarmed so a no-verdict figure gets a verdict",
     "    if not verdict:", "    if False:",
     "verdict None"),

    # --- the client/file prompt-sha cross-check -------------------------
    # The gate that had NO check at all until the scored look's own first
    # start refused. Row 1 reinstates the exact defect that shipped.
    ("the shipped defect: 16-char client value compared to the full 64",
     "    if client_sha != file_sha[:CLIENT_SHA_PREFIX]:",
     "    if client_sha != file_sha:",
     "the basis names the prefix match"),
    ("length guard removed, so two different quantities get compared",
     "    if len(client_sha) != CLIENT_SHA_PREFIX:", "    if False:",
     "a client value of the WRONG LENGTH is refused"),
    ("CLIENT_SHA_PREFIX written as 8 instead of what _sha emits",
     "CLIENT_SHA_PREFIX = 16", "CLIENT_SHA_PREFIX = 8",
     "read from that function and not assumed"),
]


def main():
    base = io.open(SRC, encoding="utf-8").read()
    # The mutant must sit beside its siblings: it imports binary_dev_run,
    # rung_header and systemone_client from its own directory.
    target = os.path.join(os.path.dirname(SRC), "_mutant_scored.py")
    rows, red, green, wrong = [], 0, 0, 0
    try:
        for i, (label, find, repl, frag) in enumerate(MUTATIONS, 1):
            if base.count(find) != 1:
                rows.append((i, label, "NO-OP", "pattern appears %d times"
                             % base.count(find)))
                wrong += 1
                continue
            mut = base.replace(find, repl)
            # The mutant's own tail check derives the flag surface from its
            # own source, so it must read itself, not the original.
            io.open(target, "w", encoding="utf-8").write(mut)
            out = subprocess.run([PY, "-I", "-B", target, "--self-test"],
                                 capture_output=True, text=True, timeout=300)
            text = (out.stdout or "") + (out.stderr or "")
            if out.returncode == 0:
                rows.append((i, label, "SURVIVED", text.strip()[-160:]))
                green += 1
            elif re.sub(r"\s+", " ", frag) in re.sub(r"\s+", " ", text):
                m = re.search(r"CHECK (\d+) FAILED", text)
                rows.append((i, label, "red at check %s"
                             % (m.group(1) if m else "?"), ""))
                red += 1
            else:
                rows.append((i, label, "RED ELSEWHERE",
                             text.strip().splitlines()[-1][:160]
                             if text.strip() else "(no output)"))
                wrong += 1
    finally:
        if os.path.exists(target):
            os.remove(target)

    for i, label, status, note in rows:
        print("%2d  %-52s %s%s" % (i, label[:52], status,
                                   ("  -- " + note) if note else ""))
    print("\n%d mutations: %d red at the named check, %d SURVIVED, "
          "%d red elsewhere / no-op" % (len(rows), red, green, wrong))
    return 0 if (green == 0 and wrong == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
