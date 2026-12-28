"""Born tests for caret marks in Gill text (read-through 19, R3).

Rebuilt Gill text carries caret marks such as `^t^` (a letter) and `^1^` (a digit).
Quote matching stripped `[^N]` but not these, so a short quote without the mark failed
as quote_not_verbatim, and a long one was "repaired" by splicing the source span, mark
included, into the visible answer. The frontend renders only `[^digits]`, so the visitor
saw a raw "^1^". `_normalize_for_quote_match` now strips caret marks, and a repaired span
has them removed (but keeps `[^N]`, which the frontend renders as a note).

All sentences below are invented. `_try_repair_quote_llm` is stubbed in every test;
nothing here reaches a model host.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import bot  # noqa: E402

SID = "[GENESIS_2_8_S01]"

GILL_DIGIT = "the elders of the city^1^ were gathered together^1^ in the gate to judge the matter"
GILL_LETTER = "the elders of the city were gath^t^ered together in the gate to judge the matter"
GILL_FOOT = "the elders of the city[^6] were gathered together in the gate to judge the matter"
GILL_PARA = "the elders of the city^1^ were gathered together in the gate to judge the matter"


def _run(answer, gill):
    """Run the repair pass with the LLM repairer replaced by a stub that returns None."""
    saved_llm = bot._try_repair_quote_llm
    bot._try_repair_quote_llm = lambda quote_raw, source_text: None
    try:
        return bot._repair_quotes_in_answer(answer, {SID: {"gill": gill, "kjv": ""}})
    finally:
        bot._try_repair_quote_llm = saved_llm


def _reasons(failures):
    return [f["reason"] for f in failures]


def test_t1_short_quote_over_digit_mark_verifies():
    answer = '"city were" %s' % SID
    out, repairs, failures = _run(answer, GILL_DIGIT)
    assert failures == [], failures
    assert repairs == [], repairs
    assert out == answer, out
    assert "no_gill_quote_for_citation" not in _reasons(failures)


def test_t2_short_quote_over_letter_mark_inside_a_word_verifies():
    answer = '"were gathered" %s' % SID
    out, repairs, failures = _run(answer, GILL_LETTER)
    assert failures == [], failures
    assert repairs == [], repairs
    assert out == answer, out


def test_t3_long_quote_without_mark_needs_no_repair():
    answer = '"the elders were gathered together in the gate" %s' % SID
    gill = "the elders were gathered together^1^ in the gate to judge the matter"
    out, repairs, failures = _run(answer, gill)
    assert failures == [], failures
    assert repairs == [], repairs
    assert out == answer, out
    assert "^" not in out


def test_t4_repaired_span_holds_no_caret_and_keeps_gill_credit():
    quote = "the elders of the city were assembled together in the gate to judge the matter"
    out, repairs, failures = _run('"%s" %s' % (quote, SID), GILL_PARA)
    assert len(repairs) == 1 and repairs[0]["source"] == "difflib", repairs
    assert "^" not in out, out
    assert "^" not in repairs[0]["repaired"], repairs
    assert "gathered together in the gate" in out, out
    assert "assembled" not in out, out
    assert failures == [], failures


def test_t5_control_footnote_ref_survives_repair():
    quote = "the elders of the city were assembled together in the gate to judge the matter"
    out, repairs, failures = _run('"%s" %s' % (quote, SID), GILL_FOOT)
    assert len(repairs) == 1 and repairs[0]["source"] == "difflib", repairs
    assert "[^6]" in out, out
    assert "[^6]" in repairs[0]["repaired"], repairs
    assert failures == [], failures


def test_t6_control_quote_not_in_source_still_fails():
    answer = '"the harvest was brought into the barn before winter" %s' % SID
    out, repairs, failures = _run(answer, GILL_DIGIT)
    assert "quote_not_verbatim" in _reasons(failures), failures
    assert repairs == [], repairs
    assert out == answer, out


def test_t7_quote_that_includes_the_mark_still_verifies():
    answer = '"gathered together^1^ in the gate" %s' % SID
    out, repairs, failures = _run(answer, GILL_DIGIT)
    assert failures == [], failures
    assert repairs == [], repairs
    assert out == answer, out


def test_t8_lone_caret_is_not_a_mark():
    # A lone caret is not the mark form; it is punctuation and becomes a space as before.
    assert bot._normalize_for_quote_match("2^10 is large") == "2 10 is large"
    # A mark-shaped token is stripped, whether at a word end or inside a word.
    assert bot._normalize_for_quote_match("city^1^ were") == "city were"
    assert bot._normalize_for_quote_match("gath^t^ered") == "gathered"
    # Four characters between carets is not the mark form.
    assert bot._normalize_for_quote_match("a^abcd^b") == "a abcd b"
    # Two or more letters, or a capital, is not the mark form either.
    assert bot._normalize_for_quote_match("a^ab^b") == "a ab b"
    assert bot._normalize_for_quote_match("a^T^b") == "a t b"


def test_t9_word_added_in_carets_still_fails():
    # Cold review: a word the model adds between carets must not be ignored by the match.
    answer = '"city were ^not^ gathered" %s' % SID
    out, repairs, failures = _run(answer, GILL_DIGIT)
    assert "quote_not_verbatim" in _reasons(failures), failures


_EXPECTED_TESTS = 9


def _all_tests():
    return [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]


if __name__ == "__main__":
    tests = _all_tests()
    passed = failed = 0
    for name, fn in tests:
        try:
            fn()
            passed += 1
            print("PASS", name)
        except Exception as e:  # AssertionError or anything else
            failed += 1
            print("FAIL", name, type(e).__name__, str(e)[:300])
    # T9: the count run must equal the count written, so a short run cannot look like a pass.
    print("test_ functions run: %d (expected %d)" % (len(tests), _EXPECTED_TESTS))
    if len(tests) != _EXPECTED_TESTS:
        failed += 1
        print("FAIL count mismatch")
    print("%d passed, %d failed" % (passed, failed))
    sys.exit(1 if failed else 0)
