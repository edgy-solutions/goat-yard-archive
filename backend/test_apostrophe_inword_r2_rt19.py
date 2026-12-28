"""R2 (read-through 19): an apostrophe inside a word in the quote verifier.

_punctuation_to_space turned every apostrophe into a space, so "the king's word" normalized
to "the king s word" and the fragment "s word went out" sat on word boundaries and verified
as Gill. Now an apostrophe between a kept letter/digit/mark and an alphanumeric is kept as
one ASCII apostrophe, so "king's" is one word and "s" is not a word of it.

Dropping it instead would let "hell go" verify against "he'll go" and show a changed word as
verified; keeping it keeps that a failure. Known limit (B5): "kings word" does not verify
against "king's word" (the safe direction).

Only invented ASCII English sentences; curly forms are built with chr(). The BAML repair is
disabled in every case.

Usage: <venv python> -B -I backend/test_apostrophe_inword_r2_rt19.py [DIR]
DIR is a tree holding backend/ (for mutant copies); default is this file's tree.
"""
import os
import sys

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else _HERE
sys.path.insert(0, _ROOT)

from backend import bot  # noqa: E402

NORM = bot._normalize_for_quote_match
ASCII_APOS = chr(0x27)
RSQUO = chr(0x2019)
MODIFIER = chr(0x2BC)

GILL = "Then the king" + ASCII_APOS + "s word went out to all the land."


def _run(answer, gill, kjv=""):
    saved = bot._try_repair_quote_llm
    bot._try_repair_quote_llm = lambda quote_raw, source_text: None
    try:
        return bot._repair_quotes_in_answer(answer, {"[A_S01]": {"gill": gill, "kjv": kjv}})
    finally:
        bot._try_repair_quote_llm = saved


def _reasons(failures):
    return [f["reason"] for f in failures]


def _verifies(quote, gill):
    """True when the quote passes with no repair and no failure."""
    _, repairs, failures = _run('He said "%s" [A_S01]' % quote, gill)
    return (not repairs) and failures == []


CHECKS = []


def check(name):
    def deco(fn):
        CHECKS.append((name, fn))
        return fn
    return deco


@check("B1: the fragment after the apostrophe does not verify")
def _():
    answer = 'He said "s word went out" [A_S01]'
    _, repairs, failures = _run(answer, GILL)
    # The code's reason for a quote that is not whole-word Gill: no Gill credit for the citation
    # (a difflib span that starts mid-word, or quote_not_verbatim when no repair is found).
    assert "no_gill_quote_for_citation" in _reasons(failures) or "quote_not_verbatim" in _reasons(failures), (repairs, failures)
    assert not _verifies("s word went out", GILL)
    assert not bot._quote_in_source("s word went out", NORM(GILL))


@check("B2: the whole quote with the apostrophe verifies")
def _():
    assert _verifies("the king" + ASCII_APOS + "s word went out", GILL)
    assert bot._quote_in_source("the king" + ASCII_APOS + "s word went out", NORM(GILL))


@check("B3: ASCII, U+2019 and U+02BC apostrophes match each other, both directions")
def _():
    for src_ap in (ASCII_APOS, RSQUO, MODIFIER):
        gill = "Then the king" + src_ap + "s word went out to all the land."
        for q_ap in (ASCII_APOS, RSQUO, MODIFIER):
            q = "the king" + q_ap + "s word went out"
            assert _verifies(q, gill), (hex(ord(src_ap)), hex(ord(q_ap)))


@check("B4: a dropped apostrophe is not a match (hell go / he'll go, were here / we're here)")
def _():
    for q, g in (("hell go", "He" + ASCII_APOS + "ll go to the house."),
                 ("were here", "We" + ASCII_APOS + "re here in the house.")):
        assert not _verifies(q, g), q
        _, _, failures = _run('He said "%s" [A_S01]' % q, g)
        assert "quote_not_verbatim" in _reasons(failures), (q, failures)


@check("B5: known limit, kings word does not verify against king's word")
def _():
    assert not _verifies("kings word", "Then the king" + ASCII_APOS + "s word went out.")
    assert not _verifies("kings word", "Then the king" + RSQUO + "s word went out.")


@check("B6: an apostrophe used as a quotation mark normalizes as before")
def _():
    s = "he said " + ASCII_APOS + "go home" + ASCII_APOS + " to them"
    assert NORM(s) == "he said go home to them", NORM(s)
    s = "he said " + RSQUO + "go home" + RSQUO + " to them"
    assert NORM(s) == "he said go home to them", NORM(s)


@check("B7: a trailing possessive normalizes as before")
def _():
    assert NORM("the kings" + ASCII_APOS + " word") == "the kings word", NORM("the kings" + ASCII_APOS + " word")
    assert NORM("the kings" + RSQUO + " word") == "the kings word"
    assert NORM("the kings" + ASCII_APOS) == "the kings"
    assert NORM(ASCII_APOS + "tis") == "tis"


@check("B8: the answer text the visitor sees is unchanged when the quote verifies")
def _():
    for ap in (ASCII_APOS, RSQUO, MODIFIER):
        answer = 'Gill says "the king' + ap + 's word went out" [A_S01] to the land.'
        out, repairs, failures = _run(answer, GILL)
        assert out == answer, (out, answer)
        assert repairs == [] and failures == [], (repairs, failures)


@check("B9: the apostrophe set is exactly three code points, each kept in a word as ASCII")
def _():
    assert set(bot._APOSTROPHES) == {chr(0x27), chr(0x2019), chr(0x2BC)}, sorted(map(ord, bot._APOSTROPHES))
    assert len(bot._APOSTROPHES) == 3
    for ap in (ASCII_APOS, RSQUO, MODIFIER):
        assert NORM("king" + ap + "s") == "king" + ASCII_APOS + "s", hex(ord(ap))
    assert NORM("king" + chr(0x60) + "s") == "king s"


EXPECTED_CHECKS = 9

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
