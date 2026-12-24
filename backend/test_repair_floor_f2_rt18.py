"""Born tests for the repair coverage floor (read-through 18, F2).

`_repair_quotes_in_answer` step 3 used to accept any repair from difflib or the
LLM fallback. A repair that cut the quote short was spliced into the answer and
earned Gill credit, so a visitor saw a shortened quote in quote marks with the
Verified Source badge. `_repair_keeps_quote` now demands that the repaired span
carry REPAIR_MIN_WORD_COVERAGE of the quote's words (multiset). A repair that
fails is discarded, the other repairer gets its turn, and if none survives the
outcome is quote_not_verbatim.

Both directions are tested: truncations are refused, and a small spelling slip
is still repaired and credited. All sentences below are invented.

`_try_repair_quote_llm` is replaced with a stub in every test; nothing here
reaches a model host.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import bot  # noqa: E402

SID = "[GENESIS_2_8_S01]"


def _run(answer, gill, llm_stub=None, difflib_stub=None):
    """Run the repair pass with the LLM (and optionally difflib) replaced."""
    saved_llm = bot._try_repair_quote_llm
    saved_dl = bot._try_repair_quote_difflib
    bot._try_repair_quote_llm = llm_stub or (lambda quote_raw, source_text: None)
    if difflib_stub is not None:
        bot._try_repair_quote_difflib = difflib_stub
    try:
        return bot._repair_quotes_in_answer(answer, {SID: {"gill": gill, "kjv": ""}})
    finally:
        bot._try_repair_quote_llm = saved_llm
        bot._try_repair_quote_difflib = saved_dl


def _reasons(failures):
    return [f["reason"] for f in failures]


def test_truncation_is_rejected_with_quote_not_verbatim():
    gill = "the king reigned over all the land in great peace"
    quote = "the king reigned over the people long"
    # Precondition: difflib on its own proposes the short span, so the floor is what refuses it.
    short = bot._try_repair_quote_difflib(quote, gill)
    assert short is not None and len(short.split()) < len(quote.split()), short
    out, repairs, failures = _run('"%s" %s' % (quote, SID), gill)
    assert repairs == [], repairs
    assert _reasons(failures) == ["quote_not_verbatim", "no_gill_quote_for_citation"], failures
    assert quote in out, out


def test_one_word_slip_in_seven_is_still_repaired_and_credited():
    gill = "the king reigned over the people long"
    quote = "the king reigned over the peple long"
    out, repairs, failures = _run('"%s" %s' % (quote, SID), gill)
    assert len(repairs) == 1 and repairs[0]["source"] == "difflib", repairs
    assert gill in out and "peple" not in out, out
    assert failures == [], failures


def test_exactly_at_threshold_passes():
    quote = "w01 w02 w03 w04 w05 w06 w07 w08 w09 w10"
    repaired = "w01 w02 w03 w04 w05 w06 w07 w08 zz1 zz2"
    assert bot.REPAIR_MIN_WORD_COVERAGE == 0.8
    assert bot._repair_keeps_quote(quote, repaired) is True


def test_just_below_threshold_fails():
    quote = "w01 w02 w03 w04 w05 w06 w07 w08 w09 w10"
    repaired = "w01 w02 w03 w04 w05 w06 w07 zz1 zz2 zz3"
    assert bot._repair_keeps_quote(quote, repaired) is False


def test_llm_short_repair_is_rejected():
    gill = "a messenger announced that the dawn approaches the hill"
    quote = "the messenger announced that dawn approaches the hill slowly"
    calls = []

    def stub(quote_raw, source_text):
        calls.append(quote_raw)
        return "a messenger announced"  # a verbatim source span, but short

    out, repairs, failures = _run('"%s" %s' % (quote, SID), gill,
                                  llm_stub=stub, difflib_stub=lambda q, s, *a: None)
    assert calls, "the LLM stub was never reached"
    assert repairs == [], repairs
    assert _reasons(failures) == ["quote_not_verbatim", "no_gill_quote_for_citation"], failures
    assert quote in out, out


def test_llm_full_repair_is_accepted_and_credited():
    gill = "the prophet spoke of the coming day"
    quote = "the prophet spoke of the comming day"
    out, repairs, failures = _run('"%s" %s' % (quote, SID), gill,
                                  llm_stub=lambda q, s: gill,
                                  difflib_stub=lambda q, s, *a: None)
    assert len(repairs) == 1 and repairs[0]["source"] == "llm", repairs
    assert gill in out, out
    assert failures == [], failures


def test_difflib_short_repair_falls_to_llm_which_is_floored_too():
    gill = "the king reigned over all the land in great peace"
    quote = "the king reigned over the people long"
    full = gill
    out, repairs, failures = _run('"%s" %s' % (quote, SID), gill,
                                  llm_stub=lambda q, s: full)
    # difflib proposes the short span; the floor discards it; the LLM repair then
    # has to clear the same floor on its own words: 4 of 7 are present, so it fails.
    assert repairs == [], repairs
    assert _reasons(failures) == ["quote_not_verbatim", "no_gill_quote_for_citation"], failures


def test_empty_inputs_are_false():
    assert bot._repair_keeps_quote("", "some words here") is False
    assert bot._repair_keeps_quote("some words here", "") is False
    assert bot._repair_keeps_quote("", "") is False
    assert bot._repair_keeps_quote("   ", "some words") is False
    assert bot._repair_keeps_quote("some words", "...") is False


def test_repeated_word_counts_once_per_repaired_occurrence():
    quote = "the cat saw the dog and the bird"  # 8 words, "the" x3
    one_the = "the cat saw dog and bird"  # 6 of 8 = 0.75 with multiset counting
    three_the = "the cat saw the dog and the bird"
    assert bot._repair_keeps_quote(quote, one_the) is False
    assert bot._repair_keeps_quote(quote, three_the) is True
    two_the = "the cat saw the dog and bird"  # 7 of 8 = 0.875
    assert bot._repair_keeps_quote(quote, two_the) is True


def test_bracketed_insertion_is_not_counted_as_a_quote_word():
    # Cold review JS: "[the first]" is the answerer's insertion; _quote_in_source strips it, so must the floor.
    gill = "the king reigned over all the land in great peace"
    quote = "the king [the first] reignd over all the land"
    out, repairs, failures = _run('"%s" %s' % (quote, SID), gill)
    assert len(repairs) == 1, repairs
    assert failures == [], failures
    assert "the king reigned over all the land" in out, out
    assert bot._repair_keeps_quote("[only an insertion] (and another)", "only an insertion and another") is False


# A hand-rolled suite reports what it happened to collect. Assert the COUNT.
EXPECTED_TEST_COUNT = 10

if __name__ == "__main__":
    import traceback
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    p = f = 0
    for fn in fns:
        try:
            fn()
            p += 1
            print("  PASS %s" % fn.__name__)
        except Exception:
            f += 1
            print("  FAIL %s" % fn.__name__)
            traceback.print_exc()
    print("")
    print("%d passed, %d failed" % (p, f))
    if len(fns) != EXPECTED_TEST_COUNT:
        print("FAIL suite: collected %d tests, expected %d - a test was lost or added "
              "without updating EXPECTED_TEST_COUNT" % (len(fns), EXPECTED_TEST_COUNT))
        f += 1
    raise SystemExit(1 if f else 0)
