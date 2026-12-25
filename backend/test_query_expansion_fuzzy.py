"""Tier-2 fuzzy thesaurus match keeps each term's first letter exact (F46).

Fault: `\\b(imputation){e<=1}\\b` accepted a substitution anywhere, so
"what did gill say about amputation" matched "imputation" and appended the
righteousness / imputation-of-sin anchors to a question about a limb.

No server and no embedding: the vector tier is empty unless
init_vector_thesaurus has run, so expand_query is driven on tiers 1 and 2 only.

    python backend/test_query_expansion_fuzzy.py
"""
import asyncio
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import query_expansion as qe  # noqa: E402

EXPECTED_CHECKS = 12


def _fuzzy(term, query):
    m = qe._FUZZY_COMPILED[term].search(query)
    return m.group(0) if m else None


def _expand(query):
    assert not qe._KEY_EMBEDDINGS, "vector tier must be empty for these tests"
    return asyncio.run(qe.expand_query(query))


def _methods(query):
    matches = _expand(query)[1]
    return {m["term"]: m for m in matches}


def test_amputation_does_not_match_imputation_pattern():
    assert _fuzzy("imputation", "what did gill say about amputation") is None


def test_amputation_adds_no_anchors_through_expand_query():
    q = "what did gill say about amputation"
    expanded, matches = _expand(q)[:2]
    assert matches == [], matches
    assert expanded == q, expanded


def test_computation_does_not_match_imputation():
    assert _fuzzy("imputation", "on computation") is None


def test_deputation_does_not_match_imputation():
    assert _fuzzy("imputation", "deputation of the elders") is None


def test_deletion_typo_still_matches_imputation():
    assert _fuzzy("imputation", "is imputaton taught here") == "imputaton"
    got = _methods("is imputaton taught here")
    assert got["imputation"]["method"] == "fuzzy", got
    assert got["imputation"]["distance"] == 1.0, got
    assert got["imputation"]["matched_span"] == "imputaton", got


def test_plural_is_whole_word_match_or_none():
    got = _fuzzy("imputation", "imputations of sin")
    assert got in (None, "imputations"), got


def test_incident_exlusive_psalmody_still_matches():
    q = "what was gill's opinion on the exlusive psalmody debate?"
    assert _fuzzy("exclusive psalmody", q) == "exlusive psalmody"
    got = _methods(q)
    assert got["exclusive psalmody"]["method"] == "fuzzy", got
    assert got["exclusive psalmody"]["distance"] == 1.0, got


def test_substitution_after_first_letter_still_matches():
    assert _fuzzy("monergism", "what is monergusm") == "monergusm"


def test_first_letter_slip_does_not_match():
    # The trade-off, on purpose: tier 3 may still catch this one.
    assert _fuzzy("monergism", "what is lonergism") is None


def test_exact_tier_unaffected():
    got = _methods("what is imputation")
    assert got["imputation"]["method"] == "exact", got
    assert got["imputation"]["distance"] == 0.0, got


def test_pattern_is_first_letter_plus_budgeted_rest_for_every_term():
    for term in qe.THEOLOGICAL_THESAURUS:
        pat = qe._FUZZY_COMPILED[term].pattern
        assert pat.startswith("\\b" + qe.regex.escape(term[0]) + "("), (term, pat)


def test_every_term_still_matches_itself_exactly_by_fuzzy_pattern():
    for term in qe.THEOLOGICAL_THESAURUS:
        assert _fuzzy(term, "about " + term + " here") == term, term


if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("  ok    %s" % name)
        except Exception:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    print("")
    print("%d passed, %d failed" % (len(tests) - failed, failed))
    if len(tests) != EXPECTED_CHECKS:
        print("FAIL: ran %d checks, expected %d" % (len(tests), EXPECTED_CHECKS))
        sys.exit(1)
    sys.exit(1 if failed else 0)
