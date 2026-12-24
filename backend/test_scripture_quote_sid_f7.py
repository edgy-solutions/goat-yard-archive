"""F7: the SID beside a verbatim scripture_quote phrase carries no Gill-quote obligation.

Run directly (no pytest needed):  python -B backend/test_scripture_quote_sid_f7.py

The fault: structured_answer.render() prints a scripture_quote phrase as `"<phrase>" [SID]`
but keeps the SID out of `citations`. bot._repair_quotes_in_answer then scanned the
rendered text for every [SID], and a SID with no Gill-side quote (often a Gill sentence of
the same verse) got no_gill_quote_for_citation, so a verbatim KJV phrase marked the
answer Unverified.

The fix under test: render() puts those SIDs in meta["scripture_quote_sids"] (a SID that
is also in `citations` is left out), and _repair_quotes_in_answer(..., scripture_quote_sids=)
exempts such a SID only when it had a quote and every quote on it verified verbatim with
no repair. Default empty, so the free-form path is unchanged.

All text here is invented English. `_try_repair_quote_llm` is stubbed (returns None): the
test never reaches a model. The check count is asserted; a raise in a check is a FAIL.
"""
import ast
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from backend import bot  # noqa: E402
from backend import structured_answer as sa  # noqa: E402
from baml_client.types import GillAnswer, GillRefusal, Zone2Phrase  # noqa: E402

EXPECTED_CHECKS = 13

RESULTS = []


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


KJV = {
    "ISAIAH 53:5": "But the keeper was wounded for the sins of the field, and bruised for the "
                   "lanterns of the hill: the rod of peace was upon him; and with his mending "
                   "we are made whole.",
}
CHUNK = {
    "verse_ref": "ISAIAH 53:5",
    "sentence_data": [
        {"sentence_id": "ISAIAH_53_5_S00",
         "text": "The prophet speaks of the keeper as wounded in the place of the flock."},
        {"sentence_id": "ISAIAH_53_5_S01",
         "text": "The mending here spoken of is the binding of what was torn."},
    ],
}
S00, S01 = "[ISAIAH_53_5_S00]", "[ISAIAH_53_5_S01]"
GILL_Q = "wounded in the place of the flock"
K = "bruised for the lanterns of the hill"
K_ONE_WORD = "bruised for the lanterns of the valley"  # one word changed: in neither text
K_REPAIRABLE = "bruised for the very lanterns of the hill"  # an extra word: difflib repairs it


def no_llm(*_a, **_k):
    return None


def gill(sid, quote, framing=""):
    return Zone2Phrase(framing=framing, gill_quote=quote, scripture_quote=None, sentence_id=sid)


def scr(sid, quote, framing=""):
    return Zone2Phrase(framing=framing, gill_quote=None, scripture_quote=quote, sentence_id=sid)


def answer_of(phrases):
    return GillAnswer(reasoning="r", zone1_interpretation=None, refusal=None,
                      zone3_notes=None, phrases=phrases)


def run(phrases, use_meta=True, difflib_off=False):
    """render() then _repair_quotes_in_answer(); returns (citations, meta, repairs, failures).
    difflib_off stubs the difflib repair too, so a non-verbatim quote cannot be repaired."""
    prose, citations, meta = sa.render(answer_of(phrases), "Isaiah")
    saved = (bot.KJV_DATA, bot._try_repair_quote_llm, bot._try_repair_quote_difflib)
    bot.KJV_DATA = KJV
    bot._try_repair_quote_llm = no_llm
    if difflib_off:
        bot._try_repair_quote_difflib = no_llm
    try:
        by_sid = bot._build_chunks_by_sid([CHUNK])
        if use_meta:
            _r, repairs, failures = bot._repair_quotes_in_answer(
                prose, by_sid, scripture_quote_sids=frozenset(meta["scripture_quote_sids"]))
        else:
            _r, repairs, failures = bot._repair_quotes_in_answer(prose, by_sid)
    finally:
        bot.KJV_DATA, bot._try_repair_quote_llm, bot._try_repair_quote_difflib = saved
    return citations, meta, repairs, failures


def reasons(failures, sid=None):
    return sorted(f["reason"] for f in failures if sid is None or f["sentence_id"] == sid)


def call_site_passes_keyword():
    """The call to _repair_quotes_in_answer in the answer path passes scripture_quote_sids,
    and takes it from structured_meta."""
    with open(os.path.join(HERE, "bot.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "_repair_quotes_in_answer"]
    if len(calls) != 1:
        return False
    kws = {k.arg: k.value for k in calls[0].keywords}
    if "scripture_quote_sids" not in kws:
        return False
    return "structured_meta" in ast.dump(kws["scripture_quote_sids"])


def main():
    mixed = [gill(S00, GILL_Q), scr(S01, K)]

    # a. verbatim KJV phrase on a Gill sentence's SID: no failure.
    def a():
        cites, meta, repairs, failures = run(mixed)
        return failures == [] and repairs == [] and cites == [S00] and meta["scripture_quote_sids"] == [S01]
    check("a. verbatim scripture_quote on a Gill SID: quote_failures == []", a)

    # b. one word changed: a failure remains for S01.
    def b():
        # No repair is possible (difflib and the model are both stubbed), so the quote
        # fails outright; the failed quote taints S01, so the Gill obligation stays too.
        _c, _m, repairs, failures = run([gill(S00, GILL_Q), scr(S01, K_ONE_WORD)], difflib_off=True)
        print("      b reasons:", reasons(failures, S01))
        return repairs == [] and reasons(failures, S01) == [
            "no_gill_quote_for_citation", "quote_not_verbatim"]
    check("b. unrepairable changed word: quote_not_verbatim AND no_gill_quote_for_citation for S01", b)

    # c. an extra word: difflib (no model) repairs it; the repair earns no exemption.
    def c():
        _c, _m, repairs, failures = run([gill(S00, GILL_Q), scr(S01, K_REPAIRABLE)])
        print("      c repairs:", len(repairs), "reasons:", reasons(failures, S01))
        return len(repairs) == 1 and reasons(failures, S01) == ["no_gill_quote_for_citation"]
    check("c. repairable quote: repaired, no_gill_quote_for_citation remains for S01", c)

    # d. only scripture_quote phrases, verbatim: scripture_only_answer, nothing else.
    def d():
        _c, _m, _rp, failures = run([scr(S00, "the rod of peace was upon him"), scr(S01, K)])
        print("      d reasons:", reasons(failures))
        return reasons(failures) == ["scripture_only_answer"]
    check("d. only verbatim scripture_quote phrases: scripture_only_answer, no other failure", d)

    # e. free-form path: same rendered text, no keyword.
    def e():
        _c, _m, _rp, failures = run(mixed, use_meta=False)
        return reasons(failures) == ["no_gill_quote_for_citation"] and failures[0]["sentence_id"] == S01
    check("e. same text without the keyword: no_gill_quote_for_citation for S01 (as today)", e)

    # f. a gill_quote phrase on S01 whose quote is KJV only.
    def f():
        cites, meta, _rp, failures = run([gill(S00, GILL_Q), gill(S01, K)])
        return (S01 in cites and S01 not in meta["scripture_quote_sids"]
                and reasons(failures, S01) == ["no_gill_quote_for_citation"])
    check("f. gill_quote with a KJV-only quote: S01 cited, not listed, failure remains", f)

    # g. meta for a mixed answer: S00 is cited, so it is left out.
    def g():
        _p, cites, meta = sa.render(answer_of([gill(S00, GILL_Q), scr(S01, K), scr(S00, "the rod of peace")]), "Isaiah")
        return cites == [S00] and meta["scripture_quote_sids"] == [S01]
    check("g. render meta: list is exactly [S01]; cited S00 left out", g)

    # h. the call site passes the keyword.
    check("h. bot call site passes scripture_quote_sids from structured_meta (ast)", call_site_passes_keyword)

    # i. flat refusal: key present, empty.
    def i():
        ans = GillAnswer(reasoning="r", zone1_interpretation=None, zone3_notes=None, phrases=[],
                         refusal=GillRefusal(mode="flat", gap_statement="gap", adjacent_phrases=[]))
        return sa.render(ans, "Isaiah")[2].get("scripture_quote_sids") == []
    check("i. flat refusal sets scripture_quote_sids == []", i)

    # j. informative refusal: rendered adjacent phrases count; a gill_quote on a marked SID counts.
    def j():
        ans = GillAnswer(reasoning="r", zone1_interpretation=None, zone3_notes=None, phrases=[],
                         refusal=GillRefusal(mode="informative", gap_statement="gap", adjacent_phrases=[
                             gill(S00, GILL_Q), scr(S01, K)]))
        meta = sa.render(ans, "Isaiah", scripture_sids={S00})[2]
        return meta["scripture_quote_sids"] == [S00, S01]
    check("j. informative refusal: adjacent scripture_quote and marked gill_quote SIDs listed", j)

    # k. a phrase with no quote prints no SID: not listed.
    def k():
        ans = answer_of([scr(S01, "  "), gill(S00, GILL_Q)])
        return sa.render(ans, "Isaiah")[2]["scripture_quote_sids"] == []
    check("k. a phrase with an empty quote prints no SID and is not listed", k)

    # l. two quotes on one SID, one verbatim, one repaired: the repair taints the SID.
    def l():
        _c, _m, repairs, failures = run([gill(S00, GILL_Q), scr(S01, K), scr(S01, K_REPAIRABLE)])
        return len(repairs) == 1 and reasons(failures, S01) == ["no_gill_quote_for_citation"]
    check("l. one verbatim and one repaired quote on S01: no exemption", l)

    # m. a SID listed but with no attached quote in the text gets no exemption.
    def m():
        saved = (bot.KJV_DATA, bot._try_repair_quote_llm)
        bot.KJV_DATA = KJV
        bot._try_repair_quote_llm = no_llm
        try:
            by_sid = bot._build_chunks_by_sid([CHUNK])
            text = f'"{GILL_Q}" {S00} and a bare cite {S01}.'
            _r, _rp, failures = bot._repair_quotes_in_answer(
                text, by_sid, scripture_quote_sids=frozenset({S01}))
        finally:
            bot.KJV_DATA, bot._try_repair_quote_llm = saved
        return reasons(failures, S01) == ["no_gill_quote_for_citation"]
    check("m. listed SID with no attached quote: no exemption", m)

    n = len(RESULTS)
    failed = [nm for nm, ok in RESULTS if not ok]
    print(f"\nchecks {n}, failures {len(failed)}")
    if n != EXPECTED_CHECKS:
        print(f"CHECK COUNT {n} != EXPECTED {EXPECTED_CHECKS}")
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception:
        traceback.print_exc()
        rc = 1
    sys.exit(rc)
