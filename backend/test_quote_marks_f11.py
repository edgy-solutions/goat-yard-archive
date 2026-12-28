"""Born tests for F11: a quote whose combining marks differ from Gill's must not verify unchanged.

`bot._normalize_for_quote_match` turned every character outside [\\w\\s] into a space. Combining marks (Hebrew
points and cantillation, Greek accents in decomposed text) are outside \\w, so a quote with one Hebrew point
changed normalized to the same string as Gill's and verified with no repair and no failure. The fix keeps a mark
that follows a letter or digit, and compares both sides in NFD.

This file tests both directions:
- a changed, dropped or added point or accent no longer matches directly, and with the model repair switched off
  the deterministic repair restores Gill's spelling;
- an identical quote, or one that is only the precomposed or decomposed form of the same text, still matches;
- a mark after a letter or digit is kept, a mark with nothing before it but a space or punctuation is dropped, and
  Hebrew punctuation (maqaf) still counts as punctuation;
- each code point that is not a combining mark, taken alone, is treated exactly as the old pattern treated it.

Every Hebrew and Greek string here is synthetic, not a word, and is built from code points with chr(), so this
file holds no Hebrew or Greek character (it is ASCII only). `_try_repair_quote_llm` is switched off in every
full-function test: it would call a model.
"""
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import bot  # noqa: E402

EXPECTED_TESTS = 9

OLD_NON_WORD_RE = re.compile(r"[^\w\s]", re.UNICODE)


def u(*cps):
    return "".join(chr(cp) for cp in cps)


GIMEL, QOF, TET, KAF, SHIN = 0x05D2, 0x05E7, 0x05D8, 0x05DB, 0x05E9
QAMATS, PATAH, SHEVA, SHIN_DOT, MAQAF = 0x05B8, 0x05B7, 0x05B0, 0x05C1, 0x05BE
SHIN_WITH_SHIN_DOT = 0xFB2A  # a Hebrew presentation form
ALPHA, BETA, ALPHA_TONOS = 0x03B1, 0x03B2, 0x03AC
ACUTE, GRAVE = 0x0301, 0x0300
AE_LIGATURE = 0x00E6  # the ae ligature, a letter (labelled; never typed bare)

HEB = u(GIMEL, QAMATS, QOF, PATAH, TET, SHEVA)
HEB_ONE_POINT = u(GIMEL, PATAH, QOF, PATAH, TET, SHEVA)  # qamats -> patah
HEB_NO_POINTS = u(GIMEL, QOF, TET)
GRK_PRE = u(ALPHA_TONOS, BETA)
GRK_DEC = u(ALPHA, ACUTE, BETA)
GRK_GRAVE = u(ALPHA, GRAVE, BETA)
GRK_BARE = u(ALPHA, BETA)


def _no_llm_repair():
    saved = bot._try_repair_quote_llm
    bot._try_repair_quote_llm = lambda quote_raw, combined: None
    return saved


def _restore(saved):
    bot._try_repair_quote_llm = saved


def _run(source_word, quote_word):
    src = ("The name %s is spoken of in the text, and it signifies the word as it stands in the place."
           % source_word)
    quote = "The name %s is spoken of in the text, and it signifies the word" % quote_word
    by = {"[GENESIS_1_1_S01]": {"gill": src, "kjv": ""}}
    ans = '"%s" [GENESIS_1_1_S01]' % quote
    saved = _no_llm_repair()
    try:
        out, repairs, fails = bot._repair_quotes_in_answer(ans, by)
    finally:
        _restore(saved)
    return out, ans, repairs, fails


def _matches(source_word, quote_word):
    return bot._quote_in_source("x %s y" % quote_word, bot._normalize_for_quote_match("x %s y" % source_word))


def test_identical_pointed_quote_verifies_unchanged():
    out, ans, repairs, fails = _run(HEB, HEB)
    assert out == ans and not repairs and not fails, (repairs, fails)


def test_changed_or_dropped_hebrew_points_no_longer_match_directly():
    assert len(HEB) == len(HEB_ONE_POINT)
    assert sum(a != b for a, b in zip(HEB, HEB_ONE_POINT)) == 1
    assert _matches(HEB, HEB)
    assert not _matches(HEB, HEB_ONE_POINT)
    assert not _matches(HEB, HEB_NO_POINTS)
    assert not _matches(HEB_NO_POINTS, HEB)


def test_one_changed_hebrew_point_is_repaired_to_gills_spelling():
    out, ans, repairs, fails = _run(HEB, HEB_ONE_POINT)
    assert repairs and not fails, (repairs, fails)
    assert HEB in out and HEB_ONE_POINT not in out, out


def test_changed_or_dropped_greek_accent_in_decomposed_text_no_longer_matches():
    assert _matches(GRK_DEC, GRK_DEC)
    assert not _matches(GRK_DEC, GRK_GRAVE)
    assert not _matches(GRK_DEC, GRK_BARE)
    assert not _matches(GRK_BARE, GRK_DEC)


def test_precomposed_and_decomposed_forms_still_match():
    assert bot._normalize_for_quote_match(GRK_PRE) == bot._normalize_for_quote_match(GRK_DEC)
    out, ans, repairs, fails = _run(GRK_DEC, GRK_PRE)
    assert out == ans and not repairs and not fails, (repairs, fails)
    assert (bot._normalize_for_quote_match(u(SHIN_WITH_SHIN_DOT))
            == bot._normalize_for_quote_match(u(SHIN, SHIN_DOT)))


def test_a_mark_is_kept_after_a_letter_or_digit_and_dropped_after_space_or_punctuation():
    assert bot._normalize_for_quote_match(u(ALPHA, ACUTE)) == u(ALPHA, ACUTE)
    assert bot._normalize_for_quote_match("1" + u(ACUTE)) == "1" + u(ACUTE)
    assert bot._normalize_for_quote_match("x " + u(QAMATS) + " y") == "x y"
    assert bot._normalize_for_quote_match("x, " + u(ACUTE) + "y") == "x y"


def test_hebrew_maqaf_still_counts_as_punctuation():
    joined = u(GIMEL, MAQAF, QOF)
    assert bot._normalize_for_quote_match(joined) == u(GIMEL) + " " + u(QOF)


def test_each_non_mark_code_point_alone_is_treated_as_before():
    # Scope: each code point on its own, through the helper only (not NFD, not marks in context).
    changed = []
    for cp in range(0x110000):
        if 0xD800 <= cp <= 0xDFFF:
            continue
        ch = chr(cp)
        if unicodedata.category(ch).startswith("M"):
            continue
        if bot._punctuation_to_space(ch) != OLD_NON_WORD_RE.sub(" ", ch):
            changed.append(hex(cp))
    assert not changed, changed[:20]


def test_plain_english_quote_normalizes_as_before():
    # No combining marks and nothing NFD changes: the result must equal the old pipeline step for step,
    # plus the R1 letter fold (read-through 19): the ae ligature now folds to "ae" after lowercasing.
    s = 'He said: "the scape-goat; [work] (sic) ' + u(0x201C) + "curly" + u(0x201D) + " 12 " + u(AE_LIGATURE) + 'on_x"'
    old = re.sub(r"\s+", " ", OLD_NON_WORD_RE.sub(" ", s.replace("_", " ").lower().replace(u(AE_LIGATURE), "ae"))).strip()
    assert unicodedata.normalize("NFD", s) == s
    assert bot._normalize_for_quote_match(s) == old, (bot._normalize_for_quote_match(s), old)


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
    if len(fns) != EXPECTED_TESTS:
        print("FAIL suite: collected %d tests, expected %d - a test was lost or added "
              "without updating EXPECTED_TESTS" % (len(fns), EXPECTED_TESTS))
        f += 1
    raise SystemExit(1 if f else 0)
