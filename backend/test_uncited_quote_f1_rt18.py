"""F1 (read-through 18): a quoted span with no [SID] of its own must still be verbatim.

QUOTE_WITH_CITE_RE pairs a quote only with a [SID] within 80 characters after it. A quote
with no such SID was never checked, so an answer such as

    He wrote "words nobody wrote" and "the king ruled well" [A_S01].

gave failures == [] and the page showed the verified badge over invented words. The fix
checks every uncited multi-word quote against the Gill and KJV text of every chunk in
context and reports uncited_quote (sentence_id "") when none holds it.

Limits, stated: a single-word quote is exempt (a scare-quoted term), and single-quote
marks are not read as quotes. All sentences here are invented English; no Gill text.

`_try_repair_quote_llm` is disabled in every test (it would call BAML on a model host).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import bot  # noqa: E402

GILL = "The old king ruled well over the hill country and the people loved the harvest feast."
KJV = "And the river ran down through the green valley toward the sea."
CHUNKS = {"[A_S01]": {"gill": GILL, "kjv": KJV, "scripture": False}}
OTHER = {
    "[A_S01]": {"gill": GILL, "kjv": "", "scripture": False},
    "[B_S02]": {"gill": "A lamp stood on the low table beside the door.",
                "kjv": "Bread and salt were set before the guests.", "scripture": False},
}


def _run(answer, chunks=CHUNKS):
    saved = bot._try_repair_quote_llm
    bot._try_repair_quote_llm = lambda quote_raw, source_text: None
    try:
        return bot._repair_quotes_in_answer(answer, chunks)
    finally:
        bot._try_repair_quote_llm = saved


def _reasons(failures):
    return [f["reason"] for f in failures]


def test_a_invented_quote_before_true_cited_quote():
    ans = 'He wrote "words nobody ever wrote" and "the old king ruled well" [A_S01].'
    _, _, fail = _run(ans)
    assert _reasons(fail) == ["uncited_quote"], fail
    assert fail[0]["sentence_id"] == "" and fail[0]["quote"] == "words nobody ever wrote", fail


def test_b_invented_quote_after_true_cited_quote_far_from_sid():
    ans = ('He wrote "the old king ruled well" [A_S01]. ' + "Then the account turns to other matters " * 4
           + 'and says "words nobody ever wrote" at the end.')
    _, _, fail = _run(ans)
    assert _reasons(fail) == ["uncited_quote"], fail


def test_c_uncited_quote_verbatim_in_gill_text():
    ans = 'He said "the people loved the harvest feast" and then "the old king ruled well" [A_S01].'
    _, _, fail = _run(ans)
    assert fail == [], fail


def test_d_uncited_quote_verbatim_in_kjv_text():
    ans = 'It says "the river ran down through the green valley" and "the old king ruled well" [A_S01].'
    _, _, fail = _run(ans)
    assert fail == [], fail
    # Found in ANOTHER chunk's text, not the cited one: also fine.
    ans2 = 'It says "a lamp stood on the low table" and "the old king ruled well" [A_S01].'
    _, _, fail2 = _run(ans2, OTHER)
    assert fail2 == [], fail2
    ans3 = 'It says "bread and salt were set" and "the old king ruled well" [A_S01].'
    _, _, fail3 = _run(ans3, OTHER)
    assert fail3 == [], fail3


def test_e_single_word_scare_quote_exempt():
    ans = 'He called it a "zorblax" and "the old king ruled well" [A_S01].'
    _, _, fail = _run(ans)
    assert fail == [], fail


def test_f_two_word_invented_quote_fails():
    ans = 'He called it "zorblax gloom" and "the old king ruled well" [A_S01].'
    _, _, fail = _run(ans)
    assert _reasons(fail) == ["uncited_quote"], fail


def test_g_curly_quotes_behave_like_straight():
    ans = 'He wrote “words nobody ever wrote” and “the old king ruled well” [A_S01].'
    _, _, fail = _run(ans)
    assert _reasons(fail) == ["uncited_quote"], fail
    ok = 'He said “the people loved the harvest feast” and “the old king ruled well” [A_S01].'
    _, _, fail_ok = _run(ok)
    assert fail_ok == [], fail_ok


def test_h_cited_quote_never_also_reported_uncited():
    _, _, fail = _run('He wrote "the old king ruled well" [A_S01].')
    assert fail == [], fail
    # A cited quote that is NOT verbatim fails once, as before, and is not also uncited.
    _, _, fail2 = _run('He wrote "the old queen ruled badly indeed" [A_S01].')
    assert _reasons(fail2) == ["quote_not_verbatim", "no_gill_quote_for_citation"], fail2


def test_i_uncited_quotes_helper_returns_only_the_uncited():
    ans = ('First "the old king ruled well" [A_S01] then "invented words here" and '
           'later "the people loved the harvest feast" [A_S01].')
    got = bot._uncited_quotes(ans)
    assert got == ["invented words here"], got
    assert bot._uncited_quotes("") == [] and bot._uncited_quotes(None) == []


def test_j_answer_text_unchanged():
    ans = 'He wrote "words nobody ever wrote" and "the old king ruled well" [A_S01].'
    out, repairs, fail = _run(ans)
    assert out == ans, out
    assert repairs == [], repairs
    assert _reasons(fail) == ["uncited_quote"], fail


# A hand-rolled suite reports what it happened to collect. Assert the COUNT.
EXPECTED_TESTS = 10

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
        print("FAIL suite: collected %d tests, expected %d" % (len(fns), EXPECTED_TESTS))
        f += 1
    raise SystemExit(1 if f else 0)
