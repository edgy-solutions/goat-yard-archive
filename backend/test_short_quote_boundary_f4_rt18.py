"""F4 (read-through 18): word boundary and short quotes in the quote verifier.

`_quote_in_source` used a plain substring test, so a fragment inside a word verified
and a one-word quote earned the SID's Gill-quote obligation. Two properties are
asserted here, each with a check a mutant breaks:

  (a) every match (direct, each ellipsis segment, bracket-stripped) sits on word
      boundaries of the normalized source, scanning every occurrence;
  (b) a cited quote of fewer than MIN_WORDS_FOR_GILL_CREDIT normalized words is
      still verbatim (no new failure) but does not satisfy the Gill-quote
      obligation, in step 1 (direct match) and in step 3 (repair).

Only invented English sentences. The BAML repair is disabled in every case.

Usage: <venv python> -B -I backend/test_short_quote_boundary_f4_rt18.py [DIR]
DIR is a tree holding backend/ (for mutant copies); default is this file's tree.
"""
import os
import sys

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else _HERE
sys.path.insert(0, _ROOT)

from backend import bot  # noqa: E402

NORM = bot._normalize_for_quote_match
SRC = NORM("The ruler ruled in a strange manner, and the people were glad.")


def _run(answer, gill, kjv="", floor_off=False):
    """floor_off: the checks of the step-3 CREDIT gate need a repair to reach it. Where the
    read-through 18 F2 coverage floor (_repair_keeps_quote) is present, it drops these short
    repairs first, so for those checks only it is stubbed to accept. Precondition stated:
    those checks test the credit gate alone, not what the floor lets through."""
    saved = bot._try_repair_quote_llm
    saved_floor = getattr(bot, "_repair_keeps_quote", None)
    bot._try_repair_quote_llm = lambda quote_raw, source_text: None
    if floor_off and saved_floor is not None:
        bot._repair_keeps_quote = lambda quote_raw, repaired: True
    try:
        return bot._repair_quotes_in_answer(answer, {"[A_S01]": {"gill": gill, "kjv": kjv}})
    finally:
        bot._try_repair_quote_llm = saved
        if saved_floor is not None:
            bot._repair_keeps_quote = saved_floor


def _reasons(failures):
    return [f["reason"] for f in failures]


GILL = "The ruler ruled in a strange manner, and the people were glad."
CHECKS = []


def check(name):
    def deco(fn):
        CHECKS.append((name, fn))
        return fn
    return deco


@check("b: a fragment inside a word does not verify")
def _():
    assert not bot._quote_in_source("ann", SRC)
    assert not bot._quote_in_source("ruler rul", SRC)
    assert not bot._quote_in_source("uler ruled", SRC)
    _, repairs, failures = _run('He said "ann" [A_S01]', GILL)
    assert "quote_not_verbatim" in _reasons(failures) or repairs, (repairs, failures)
    assert "no_gill_quote_for_citation" in _reasons(failures), failures


@check("b: a later whole-word occurrence verifies after an earlier in-word one")
def _():
    src = NORM("a manner of the man who ran")
    assert bot._quote_in_source("man", src)
    assert bot._quote_in_source("a ... man", src)
    assert not bot._quote_in_source("manne", src)


@check("b: whole-word quote at the very start and very end verifies")
def _():
    assert bot._quote_in_source("the ruler ruled", SRC)
    assert bot._quote_in_source("people were glad", SRC)
    assert bot._quote_in_source("the ruler ruled in a strange manner and the people were glad", SRC)


@check("b: ellipsis with whole-word segments verifies, in order")
def _():
    assert bot._quote_in_source("the ruler ... were glad", SRC)
    assert bot._quote_in_source("ruler ruled ... strange manner ... people", SRC)
    assert not bot._quote_in_source("were glad ... the ruler", SRC)


@check("b: ellipsis with a mid-word segment does not verify")
def _():
    assert not bot._quote_in_source("the ruler ... ople were glad", SRC)
    assert not bot._quote_in_source("the rul ... were glad", SRC)
    assert not bot._quote_in_source("the ruler ... were gla", SRC)


@check("b: bracket-stripped quote verifies on whole words")
def _():
    assert bot._quote_in_source("the ruler [of all] ruled", SRC)
    assert bot._quote_in_source("the ruler (so called) ruled in", SRC)
    assert not bot._quote_in_source("the rule [of all] r", SRC)
    assert not bot._quote_in_source("the ruler [of all] rule", SRC)


@check("b: punctuation in the source counts as a boundary")
def _():
    src = NORM("The ruler, ruled; in a well-known (strange) manner.")
    assert bot._quote_in_source("ruler ruled", src)
    assert bot._quote_in_source("well known strange", src)
    assert bot._quote_in_source("manner", src)
    assert not bot._quote_in_source("ruler rule", src)


@check("c: a one-word quote cited alone gives no_gill_quote_for_citation only")
def _():
    _, _, failures = _run('It "ruled" [A_S01]', GILL)
    assert _reasons(failures) == ["no_gill_quote_for_citation"], failures


@check("c: a one-word quote plus a two-word quote for the same SID gives no failure")
def _():
    _, _, failures = _run('It "ruled" [A_S01] and "strange manner" [A_S01]', GILL)
    assert failures == [], failures


@check("c: a two-word quote earns the credit")
def _():
    _, _, failures = _run('It "ruler ruled" [A_S01]', GILL)
    assert failures == [], failures


@check("c: an ellipsis quote counts all segments together")
def _():
    _, _, failures = _run('It "ruler ... glad" [A_S01]', GILL)
    assert failures == [], failures


@check("c: a one-word REPAIRED span earns no credit")
def _():
    g = "The extraordinarily wise king sat."
    _, repairs, failures = _run('He "extraordinarilyy" [A_S01]', g, floor_off=True)
    assert repairs and repairs[0]["repaired"] == "extraordinarily", repairs
    assert _reasons(failures) == ["no_gill_quote_for_citation"], failures


@check("c: a two-word REPAIRED span earns the credit")
def _():
    g = "The extraordinarily wise king sat."
    _, repairs, failures = _run('He "extraordinarily wisee" [A_S01]', g, floor_off=True)
    assert repairs and repairs[0]["repaired"] == "extraordinarily wise", repairs
    assert failures == [], failures


@check("c: a one-word quote found only in the KJV text stays verbatim with no new failure")
def _():
    _, _, failures = _run('It "ruled" [A_S01] and "strange manner" [A_S01]', "Nothing here, strange manner.", "He ruled.")
    assert failures == [], failures


@check("c: the minimum is 2")
def _():
    assert bot.MIN_WORDS_FOR_GILL_CREDIT == 2


@check("c: a repair that starts or ends inside a word earns no Gill credit")
def _():
    gill = "The king overruled the court and the people were glad."
    # difflib repairs these to spans that end / start mid-word ("overr", "verruled").
    for answer in ('Gill says "xx the king overr" [A_S01]', 'Gill says "zzzz verruled the court zzzz" [A_S01]'):
        _, repairs, failures = _run(answer, gill, floor_off=True)
        assert repairs, (answer, repairs)
        assert "no_gill_quote_for_citation" in _reasons(failures), (answer, repairs, failures)


@check("c: a whole-word repair still earns Gill credit")
def _():
    gill = "The king overruled the court and the people were glad."
    _, repairs, failures = _run('Gill says "the king overrulled the court and" [A_S01]', gill)
    assert repairs, repairs
    assert failures == [], failures


EXPECTED_CHECKS = 17

if __name__ == "__main__":
    import traceback
    p = f = 0
    for name, fn in CHECKS:
        try:
            fn()
            p += 1
            print("  PASS %s" % name)
        except Exception:
            f += 1
            print("  FAIL %s" % name)
            traceback.print_exc()
    print("")
    print("%d passed, %d failed (tree %s)" % (p, f, _ROOT))
    if len(CHECKS) != EXPECTED_CHECKS:
        print("FAIL suite: collected %d checks, expected %d" % (len(CHECKS), EXPECTED_CHECKS))
        f += 1
    raise SystemExit(1 if f else 0)
