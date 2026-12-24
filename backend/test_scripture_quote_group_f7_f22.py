"""F7 x F22: a scripture_quote exemption and its taint reach EVERY label of a grouped citation.

Run directly (no pytest needed):  python -B backend/test_scripture_quote_group_f7_f22.py

F22 lets one quote cite a group of labels, `"..." [A, B]`, and checks it against each label.
F7 lets a label whose quote is a verbatim KJV phrase skip the Gill-quote check (the label is in
scripture_quote_sids), and takes that back ("taints" the label) once a quote on it has to be
repaired or fails. The rehearsal merge joined the two by hand in bot._repair_quotes_in_answer.
This file checks the joined code for a group, which neither side's tests build (cold review GC):
- a verbatim KJV quote on [A, B], both exempt: no failure for either label;
- the same group with a quote that is repaired, or that fails: a failure for BOTH labels;
- a verbatim Gill quote on [A, B]: no failure (F22 credits the whole group);
- a verbatim KJV quote on [A], then a failing quote on [A, B]: a failure for both;
- a verbatim KJV quote on [A, B] where only A is exempt: B keeps its failure, A has none.

The fixtures are test_scripture_quote_sid_f7.py's (invented English). `_try_repair_quote_llm` is
stubbed (returns None): no model is reached. The check count is asserted; a raise is a FAIL.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from backend import bot  # noqa: E402
from backend import test_scripture_quote_sid_f7 as f7  # noqa: E402

EXPECTED_CHECKS = 7
RESULTS = []
A, B = "ISAIAH_53_5_S00", "ISAIAH_53_5_S01"
BOTH = frozenset({"[%s]" % A, "[%s]" % B})
NO_GILL = "no_gill_quote_for_citation"


def check(name, fn):
    try:
        ok = bool(fn())
        detail = ""
    except Exception as e:  # a raise is a FAIL, never an abort
        ok = False
        detail = f" (raised {type(e).__name__}: {e})"
    RESULTS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}{detail}")
    return ok


def go(text, exempt):
    """_repair_quotes_in_answer on free text; returns {label: sorted reasons} for A and B, and the repair count."""
    saved = (bot.KJV_DATA, bot._try_repair_quote_llm)
    bot.KJV_DATA = f7.KJV
    bot._try_repair_quote_llm = f7.no_llm
    try:
        by_sid = bot._build_chunks_by_sid([f7.CHUNK])
        _r, repairs, failures = bot._repair_quotes_in_answer(text, by_sid, scripture_quote_sids=frozenset(exempt))
    finally:
        bot.KJV_DATA, bot._try_repair_quote_llm = saved
    got = {}
    for sid in (A, B):
        got[sid] = sorted(f["reason"] for f in failures if f["sentence_id"].strip("[]") == sid)
    return got, len(repairs)


def main():
    # Controls: the failure records name the labels this file reads, and a single label is tainted as F7 says.
    check("control: a failing KJV quote on [A] alone gives A a failure, and B none",
          lambda: (lambda g: NO_GILL in g[0][A] and g[0][B] == [])(go(f'"{f7.K_ONE_WORD}" [{A}]', BOTH)))
    check("a verbatim KJV quote on [A, B], both exempt: no failure for either",
          lambda: go(f'"{f7.K}" [{A}, {B}]', BOTH)[0] == {A: [], B: []})
    check("a repaired quote on [A, B], both exempt: a failure for BOTH labels",
          lambda: (lambda g: g[1] >= 1 and NO_GILL in g[0][A] and NO_GILL in g[0][B])(
              go(f'"{f7.K_REPAIRABLE}" [{A}, {B}]', BOTH)))
    check("a failing quote on [A, B], both exempt: a failure for BOTH labels",
          lambda: (lambda g: NO_GILL in g[0][A] and NO_GILL in g[0][B])(go(f'"{f7.K_ONE_WORD}" [{A}, {B}]', BOTH)))
    check("a verbatim Gill quote on [A, B]: no failure (F22 credits the group)",
          lambda: go(f'"{f7.GILL_Q}" [{A}, {B}]', BOTH)[0] == {A: [], B: []})
    check("a verbatim KJV quote on [A], then a failing quote on [A, B]: a failure for both",
          lambda: (lambda g: NO_GILL in g[0][A] and NO_GILL in g[0][B])(
              go(f'"{f7.K}" [{A}] and "{f7.K_ONE_WORD}" [{A}, {B}]', BOTH)))
    check("a verbatim KJV quote on [A, B] with only A exempt: B keeps its failure, A has none",
          lambda: (lambda g: g[0][A] == [] and NO_GILL in g[0][B])(go(f'"{f7.K}" [{A}, {B}]', {"[%s]" % A})))

    n = len(RESULTS)
    failed = [name for name, ok in RESULTS if not ok]
    print(f"\n{n - len(failed)}/{n} passed")
    if n != EXPECTED_CHECKS:
        print(f"CHECK COUNT {n} != EXPECTED {EXPECTED_CHECKS}")
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
