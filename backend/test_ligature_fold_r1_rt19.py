"""Born tests for R1 (read-through 19): quote matching must fold the ae/oe ligatures and long s.

`bot._normalize_for_quote_match` lowercased and applied NFD but did not fold the ae ligature (U+00E6), the oe
ligature (U+0153) or long s (U+017F), so a short quote spelled with plain letters failed quote_not_verbatim against
a source spelled with the ligature (and the reverse); a long quote was rescued only by difflib. The fix folds the
three lowercase code points after lowercasing (so the capitals U+00C6 and U+0152 fold too).

Every special character here is built with chr(); this file is ASCII only and holds no Greek or Hebrew character.
`_try_repair_quote_llm` is switched off in every full-function test: it would call a model.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import bot  # noqa: E402

_EXPECTED_TESTS = 9

AE = chr(0xE6)       # ae ligature
OE = chr(0x153)      # oe ligature
LONG_S = chr(0x17F)  # long s
CAP_AE = chr(0xC6)   # capital ae ligature
CAP_OE = chr(0x152)  # capital oe ligature

TAIL = " and the whole matter was set down plainly in the old book by the writer"


def _run(source_text, quote_text):
    src = source_text + TAIL
    by = {"[GENESIS_1_1_S01]": {"gill": src, "kjv": ""}}
    ans = '"%s" [GENESIS_1_1_S01]' % quote_text
    saved = bot._try_repair_quote_llm
    bot._try_repair_quote_llm = lambda quote_raw, combined: None
    try:
        out, repairs, fails = bot._repair_quotes_in_answer(ans, by)
    finally:
        bot._try_repair_quote_llm = saved
    return out, ans, repairs, fails


def _verifies(source_text, quote_text):
    out, ans, repairs, fails = _run(source_text, quote_text)
    assert not fails, fails
    assert not repairs, repairs
    assert out == ans, (out, ans)


def test_l1_short_plain_quote_over_ligature_source():
    assert len(("C" + AE + "sar came" + TAIL).split()) >= 9
    # No failures means the Gill obligation (no_gill_quote_for_citation) was satisfied: the quote earned credit.
    _verifies("C" + AE + "sar came", "Caesar came")


def test_l2_ligature_quote_over_plain_source():
    _verifies("Caesar came", "C" + AE + "sar came")


def test_l3_long_s_both_directions():
    _verifies("The mi" + LONG_S + "ery grew", "misery grew")
    _verifies("The misery grew", "mi" + LONG_S + "ery grew")


def test_l4_oe_ligature_both_directions():
    _verifies("The f" + OE + "tus lay still", "foetus lay still")
    _verifies("The foetus lay still", "f" + OE + "tus lay still")


def test_l5_capital_ligature_at_sentence_start():
    _verifies(CAP_AE + "neas came home", "Aeneas came home")
    _verifies("Aeneas came home", CAP_AE + "neas came home")
    _verifies(CAP_OE + "dipus came home", "Oedipus came home")


def test_l6_control_different_word_still_fails():
    out, ans, repairs, fails = _run("C" + AE + "sar came", "Caesar went")
    assert fails, (repairs, fails)
    assert any("quote_not_verbatim" in str(f) for f in fails), fails


def test_l7_answer_text_unchanged():
    cases = [("C" + AE + "sar came", "Caesar came"), ("Caesar came", "C" + AE + "sar came"),
             ("The mi" + LONG_S + "ery grew", "misery grew"), ("The f" + OE + "tus lay still", "foetus lay still"),
             (CAP_AE + "neas came home", "Aeneas came home")]
    for s, q in cases:
        out, ans, repairs, fails = _run(s, q)
        assert out == ans, (out, ans)
        assert q in out


def test_l8_greek_word_unchanged_by_the_fold():
    # A made-up run of Greek letters (not a real word): alpha, alpha with tonos, beta, final sigma.
    word = chr(0x3B1) + chr(0x3AC) + chr(0x3B2) + chr(0x3C2)
    got = [ord(c) for c in bot._normalize_for_quote_match(word)]
    # Pinned from the base function: lowercase, NFD (the accented alpha splits), final sigma kept.
    assert got == [0x3B1, 0x3B1, 0x301, 0x3B2, 0x3C2], [hex(c) for c in got]


def test_l9_fold_table_is_exactly_three_code_points_and_capitals_lowercase_to_them():
    assert sorted(bot._QUOTE_LETTER_FOLD) == [AE, OE, LONG_S]
    assert CAP_AE.lower() == AE and CAP_OE.lower() == OE
    assert bot._normalize_for_quote_match(CAP_AE + CAP_OE + LONG_S) == "aeoes"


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
    print("tests run: %d, expected: %d" % (len(fns), _EXPECTED_TESTS))
    if len(fns) != _EXPECTED_TESTS:
        print("FAIL suite: collected %d tests, expected %d" % (len(fns), _EXPECTED_TESTS))
        f += 1
    raise SystemExit(1 if f else 0)
