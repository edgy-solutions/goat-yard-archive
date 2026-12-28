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

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Optional DIR argument (script mode only): a tree holding backend/ to judge, for mutants.
if len(sys.argv) > 1 and os.path.isdir(os.path.join(sys.argv[1], "backend")):
    _ROOT = os.path.abspath(sys.argv[1])
sys.path.insert(0, _ROOT)

import ast  # noqa: E402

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


QUESTION = 'Is it true that "the lamb of the hills" was a king?'


def _runq(answer, question, chunks=CHUNKS):
    saved = bot._try_repair_quote_llm
    bot._try_repair_quote_llm = lambda quote_raw, source_text: None
    try:
        return bot._repair_quotes_in_answer(answer, chunks, question=question)
    finally:
        bot._try_repair_quote_llm = saved


def test_k_a_quote_from_the_visitors_own_question_gives_no_uncited_quote_failure():
    ans = 'You asked about "the lamb of the hills" and he says "the old king ruled well" [A_S01].'
    _, _, fail = _runq(ans, QUESTION)
    assert fail == [], fail
    # Case and spacing differences in the echo are normalized like any other quote.
    _, _, fail2 = _runq(ans.replace("the lamb", "The  lamb"), QUESTION)
    assert fail2 == [], fail2


def test_l_a_quote_not_in_the_question_still_fails_when_a_question_is_given():
    ans = 'You asked about "the lamb of the hills" and "words nobody ever wrote" and "the old king ruled well" [A_S01].'
    _, _, fail = _runq(ans, QUESTION)
    assert _reasons(fail) == ["uncited_quote"] and fail[0]["quote"] == "words nobody ever wrote", fail
    # The echo with no question given (or a different one) is not exempt.
    _, _, fail2 = _runq('He said "the lamb of the hills" and "the old king ruled well" [A_S01].', "Who was the king?")
    assert _reasons(fail2) == ["uncited_quote"], fail2
    _, _, fail3 = _run('He said "the lamb of the hills" and "the old king ruled well" [A_S01].')
    assert _reasons(fail3) == ["uncited_quote"], fail3


def test_m_forward_passes_question_to_the_repair_call():
    with open(bot.__file__, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    fwd = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "forward"
           and [a.arg for a in n.args.args][:2] == ["self", "question"]]
    assert fwd, "no forward(self, question, ...) found"
    calls = [c for f in fwd for c in ast.walk(f) if isinstance(c, ast.Call)
             and getattr(c.func, "id", None) == "_repair_quotes_in_answer"]
    assert calls, "forward has no _repair_quotes_in_answer call"
    for c in calls:
        kw = {k.arg: k.value for k in c.keywords}
        assert isinstance(kw.get("question"), ast.Name) and kw["question"].id == "question", ast.dump(c)[:200]


def test_n_quote_spanning_a_newline_is_checked():
    bad = 'He wrote "invented words\nhere" and "the old king ruled well" [A_S01].'
    _, _, fail = _run(bad)
    assert _reasons(fail) == ["uncited_quote"], fail
    assert bot._uncited_quotes(bad) == ["invented words\nhere"], bot._uncited_quotes(bad)
    wrapped = {"[A_S01]": {"gill": "The old king ruled well over the hill\ncountry and the people loved the feast.",
                           "kjv": "", "scripture": False}}
    good = 'He wrote "the hill\ncountry and the people" and "the old king ruled well" [A_S01].'
    _, _, fail2 = _run(good, wrapped)
    assert fail2 == [], fail2
    # Same words, newline in the quote but a plain space in the source.
    _, _, fail3 = _run('He wrote "hill\ncountry and the people" and "the old king ruled well" [A_S01].')
    assert fail3 == [], fail3


def test_o_odd_count_of_quote_marks_gives_exactly_one_unbalanced_quote():
    ans = 'A stray " mark. Then he said "the old king ruled well" and also "the people loved the harvest feast" [A_S01].'
    _, _, fail = _run(ans)
    assert _reasons(fail).count("unbalanced_quote") == 1, fail
    u = [f for f in fail if f["reason"] == "unbalanced_quote"][0]
    assert u == {"quote": "", "sentence_id": "", "reason": "unbalanced_quote"}, u
    # Mixed curly marks count too: one opening curly mark, never closed.
    odd_curly = "He said " + chr(0x201C) + "the old king ruled well" + chr(0x201D) + " [A_S01] and " + chr(0x201C) + "more."
    _, _, fail2 = _run(odd_curly)
    assert _reasons(fail2).count("unbalanced_quote") == 1, fail2


def test_p_even_count_of_quote_marks_gives_no_unbalanced_quote():
    for ans in ('He said "the old king ruled well" [A_S01].',
                'He said "the people loved the harvest feast" and "the old king ruled well" [A_S01].',
                "No marks here at all [A_S01].",
                "He said " + chr(0x201C) + "the old king ruled well" + chr(0x201D) + " [A_S01]."):
        _, _, fail = _run(ans)
        assert "unbalanced_quote" not in _reasons(fail), (ans, fail)


def test_q_existing_positional_callers_still_work():
    saved = bot._try_repair_quote_llm
    bot._try_repair_quote_llm = lambda quote_raw, source_text: None
    try:
        ans = 'He wrote "the old king ruled well" [A_S01].'
        r2 = bot._repair_quotes_in_answer(ans, CHUNKS)
        r3 = bot._repair_quotes_in_answer(ans, CHUNKS, frozenset())
    finally:
        bot._try_repair_quote_llm = saved
    assert r2[2] == [] and r3[2] == [], (r2, r3)
    assert r2[0] == ans and r3[0] == ans


def test_r_doubled_close_on_a_cited_quote_is_not_unbalanced():
    # QUOTE_WITH_CITE_RE accepts a doubled close ("...""  [SID]) on purpose
    # (test_quote_cite_pairing); its marks are counted with the cited quote, not as stray.
    ans = 'He said "the old king ruled well"" [A_S01].'
    assert ans.count('"') % 2 == 1, "precondition: the raw answer has an odd mark count"
    _, _, fail = _run(ans)
    assert "unbalanced_quote" not in _reasons(fail), fail
    # ...but a stray mark outside the cited quote still counts.
    _, _, fail2 = _run('A stray " mark. ' + ans)
    assert _reasons(fail2).count("unbalanced_quote") == 1, fail2


# A hand-rolled suite reports what it happened to collect. Assert the COUNT.
EXPECTED_TESTS = 18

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
