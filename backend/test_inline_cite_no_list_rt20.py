"""An answer that cites inline but sends an empty citations list is checked, not passed through.

Run directly (no pytest needed):  python -B backend/test_inline_cite_no_list_rt20.py

Read-through 20, finding 1b. GroundedGillBot.forward parses the model's `citations` field. When
that list came out empty, the `if not citations_list:` branch returned the answer at once and never
called _repair_quotes_in_answer, so the Prediction carried no quote_failures and main.py showed
"verified" for a quote nobody had checked. The branch now reads the inline labels out of the answer
and, if it finds any, takes them as the citations and runs the standard checks.

Every test goes through GroundedGillBot.forward with the model call replaced by a stub (no model is
called, no network). `_try_repair_quote_llm` is replaced by a stub that returns None. The text is
invented English; no Gill text is used.

The check count is asserted: a raise inside a check is recorded as a FAIL, never an abort.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import bot  # noqa: E402
from backend import structured_answer as sa  # noqa: E402

EXPECTED_CHECKS = 21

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


SID = "GEN_1_1_S01"
TRUE_WORDS = "the lamp of the keeper burned plainly through the night"
CHUNK = {
    "verse_ref": "GENESIS 1:1",
    "citation": "[Vol 1, p. 1]",
    "sentence_data": [
        {"sentence_id": "GEN_1_1_S00", "text": "An invented opening sentence about a harbour."},
        {"sentence_id": SID, "text": "It is said that " + TRUE_WORDS + ", and the ships came home."},
    ],
}
FALSE_ANSWER = 'He says "mercy is plain" [' + SID + '].'
TRUE_ANSWER = 'He says "' + TRUE_WORDS + '" [' + SID + '].'
REFUSAL = "The commentary does not address this."
LONG_UNCITED = ('He wrote "' + TRUE_WORDS + ' and the ships came home again" in plain terms.')


def no_llm(*_a, **_k):
    return None


def run(answer, citations):
    """GroundedGillBot.forward with the model call stubbed; returns the Prediction."""
    class StubGen:
        async def acall(self, **kw):
            return bot.dspy.Prediction(answer=answer, citations=citations, reasoning="")

    saved = (bot.KJV_DATA, bot._try_repair_quote_llm, bot.answer_deadline.run_bounded)
    bot.KJV_DATA = {}
    bot._try_repair_quote_llm = no_llm
    bot.answer_deadline.run_bounded = lambda make_call, what: asyncio.run(make_call())
    try:
        g = bot.GroundedGillBot()
        g.generate_answer = StubGen()
        return g.forward("q", [CHUNK])
    finally:
        bot.KJV_DATA, bot._try_repair_quote_llm, bot.answer_deadline.run_bounded = saved


def failures(pred):
    return list(getattr(pred, "quote_failures", None) or [])


def names_label(pred, sid):
    return any(sid in str(f.get("sentence_id", "")) for f in failures(pred))


def outcome(pred):
    return (pred.answer, list(pred.citations),
            [(f.get("sentence_id"), f.get("reason")) for f in failures(pred)])


def main():
    flat = sa.FLAT_REFUSAL_TEMPLATE.format(available_books="Genesis, Matthew")

    # N1 invented words, an inline label, citations=[]
    p1 = run(FALSE_ANSWER, [])
    check("N1 inline label + empty list + invented words: quote_failures non-empty",
          lambda: bool(failures(p1)))
    check("N1 the failure names the label", lambda: names_label(p1, SID))
    check("N1 the citations are the inline label", lambda: list(p1.citations) == ["[" + SID + "]"])

    # N2 the true words
    p2 = run(TRUE_ANSWER, [])
    check("N2 true words: quote_failures empty", lambda: failures(p2) == [])
    check("N2 the answer a visitor sees is unchanged", lambda: p2.answer == TRUE_ANSWER)
    check("N2 the citations are the inline label", lambda: list(p2.citations) == ["[" + SID + "]"])
    p2b = run(TRUE_ANSWER, ["[" + SID + "]"])
    check("N2 same as the model listing the label itself", lambda: outcome(p2) == outcome(p2b))

    # N3 refusal, no label, citations=[]
    p3 = run(REFUSAL, [])
    check("N3 plain refusal: answer returned as before", lambda: p3.answer == REFUSAL)
    check("N3 plain refusal: citations empty", lambda: list(p3.citations) == [])
    check("N3 plain refusal: no quote_failures", lambda: failures(p3) == [])

    # N4 the prompt's fixed flat-refusal sentence
    p4 = run(sa.PROMPT_FLAT_REFUSAL_MARK, [])
    check("N4 flat-refusal sentence becomes the reader's template", lambda: p4.answer == flat)
    check("N4 flat refusal: citations empty", lambda: list(p4.citations) == [])
    check("N4 flat refusal: no quote_failures", lambda: failures(p4) == [])

    # N5 uncited 40+ character quote, no label
    p5 = run(LONG_UNCITED, [])
    check("N5 uncited long quote becomes the flat refusal", lambda: p5.answer == flat)
    check("N5 uncited long quote: citations empty", lambda: list(p5.citations) == [])
    check("N5 uncited long quote: no quote_failures", lambda: failures(p5) == [])

    # N6 the citations field holds nothing extract_ids reads
    p6 = run(FALSE_ANSWER, ["none"])
    check("N6 junk list + invented words: quote_failures non-empty", lambda: bool(failures(p6)))
    check("N6 the failure names the label", lambda: names_label(p6, SID))
    check("N6 same outcome as N1", lambda: outcome(p6) == outcome(p1))

    # N7 an inline label that is not in the retrieved context
    ghost = "GEN_1_1_S09"
    ghost_answer = 'He says "mercy is plain" [' + ghost + '].'
    p7a = run(ghost_answer, [])
    p7b = run(ghost_answer, ["[" + ghost + "]"])
    print("N7 outcome, empty list:  ", outcome(p7a))
    print("N7 outcome, listed label:", outcome(p7b))
    check("N7 inline label not in context: same outcome as the label sent in the list",
          lambda: outcome(p7a) == outcome(p7b))
    check("N7 the label is not shown as checked-and-clean",
          lambda: outcome(p7a) != (ghost_answer, ["[" + ghost + "]"], []))

    n = len(RESULTS)
    bad = sum(1 for _, ok in RESULTS if not ok)
    print(f"\n{n - bad} passed, {bad} failed, {n} checks run (expected {EXPECTED_CHECKS})")
    assert n == EXPECTED_CHECKS, f"ran {n} checks, expected {EXPECTED_CHECKS}"
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
