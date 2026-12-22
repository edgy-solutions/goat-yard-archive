"""Scripture sentences are marked by content, never by position.

Run directly (no pytest needed):  python -B backend/test_scripture_marks.py

What is under test:
  1. scripture_marks.is_scripture on the shapes the volume 1 text actually prints:
     "Ver. N." with and without the space, a verse range, a byte-order mark, the
     italic lemma, "&c.", a footnote mark, and the KJV lookup's margin notes.
  2. The fixtures the prod report (B3) asked for, run through bot's own context
     builder and checker:
       - a heading at S00 (marked);
       - an introduction whose S00 is Gill (not marked);
       - an inner lemma at S03 (marked);
       - a footnote `]` that made ingest cut the lemma short (the remnant is marked;
         a remnant with Gill's words after it is not).
  3. The checker: a quote of a marked sentence never counts as quoting Gill, a cited
     marked SID carries no Gill-quote obligation, an answer that cites only marked
     SIDs fails as scripture_only_answer, and the structured renderer keeps a marked
     SID out of the citation list.
  4. The context line the model sees, through GroundedGillBot.forward with the model
     call replaced by a stub that records the context (no model is called).
  5. Mutation arms. MUT-POSITION marks S00 by position and nothing else; it must fail
     the introduction and inner-lemma fixtures. MUT-NO-VER-STRIP and MUT-NO-MARGIN-CUT
     each remove one step of the matcher. MUT-OLD-CHECKER credits a marked
     sentence's text as Gill. Each arm must be caught, and the module must be
     restored afterwards.

The check count is asserted: a raise inside a check is recorded as a FAIL, never an
abort, so a missing check cannot pass by not running.

`_try_repair_quote_llm` is replaced by a stub that returns None: a test that reaches a
model endpoint is neither hermetic nor allowed to pick an endpoint on its own.
"""
import asyncio
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import bot  # noqa: E402
from backend import scripture_marks as sm  # noqa: E402
from backend import structured_answer as sa  # noqa: E402
from baml_client.types import GillAnswer, Zone2Phrase  # noqa: E402

EXPECTED_CHECKS = 39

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


# --------------------------------------------------------------------------
# KJV texts, as the lookup holds them (eng-kjv2006 kjv_fast_lookup.json).
# --------------------------------------------------------------------------
KJV = {
    "MATTHEW 3:11": "I indeed baptize you with water unto repentance: but he that cometh after me "
                    "is mightier than I, whose shoes I am not worthy to bear: he shall baptize you "
                    "with the Holy Ghost, and with fire:",
    "MATTHEW 3:1": "In those days came John the Baptist, preaching in the wilderness of Judaea,",
    "GENESIS 1:2": "And the earth was without form, and void; and darkness was upon the face of the "
                   "deep. And the Spirit of God moved upon the face of the waters.",
    "GENESIS 1:4": "And God saw the light, that it was good: and God divided the light from the "
                   "darkness. + 1.4 the light from…: Heb. between the light and between the darkness",
    "GENESIS 7:5": "And Noah did according unto all that the LORD commanded him.",
    "GENESIS 6:22": "Thus did Noah; according to all that God commanded him, so did he.",
}


def sent(sid, text):
    return {"sentence_id": sid, "text": text}


# Fixture chunks. Gill's sentences here are written in his manner for the test; the
# lemma lines use the notation counted in the volume 1 text.
HEADING = {  # a heading at S00
    "verse_ref": "MATTHEW 3:11",
    "sentence_data": [
        sent("MATTHEW_3_11_S00", "Ver. 11. *I indeed baptize you with water unto repentance*, &c."),
        sent("MATTHEW_3_11_S01", "John here owns the inferiority of his baptism to that of Christ."),
    ],
}
INTRO = {  # an introduction: S00 is Gill
    "verse_ref": "MATTHEW 3:1",
    "sentence_data": [
        sent("MATTHEW_3_1_S00", "This chapter gives an account of the ministry of John the Baptist."),
        sent("MATTHEW_3_1_S01", "He is said to come preaching in the wilderness of Judea."),
    ],
}
INNER = {  # an inner lemma at S03
    "verse_ref": "GENESIS 1:2",
    "sentence_data": [
        sent("GENESIS_1_2_S00", "It was not in the form it now is, otherwise it was not without form."),
        sent("GENESIS_1_2_S01", "It was a rude and indigested heap of matter."),
        sent("GENESIS_1_2_S02", "So the Targum of Jonathan paraphrases it, desolate and empty."),
        sent("GENESIS_1_2_S03", "*And the Spirit of God moved upon the face of the waters.*"),
        sent("GENESIS_1_2_S04", "Not the wind, as some interpret it, but the Holy Spirit."),
    ],
}
FOOTNOTE_CUT = {  # ingest cut at the `]` of "[^1]"; S00 is the rest of the lemma
    "verse_ref": "GENESIS 7:5",
    "sentence_data": [
        sent("GENESIS_7_5_S00", "*according unto all that the Lord commanded him.*]"),
        sent("GENESIS_7_5_S01", "Not only in building the ark, but in going into it."),
    ],
}
FOOTNOTE_CUT_MIXED = {  # the same cut, with Gill's words in the same sentence
    "verse_ref": "GENESIS 7:5",
    "sentence_data": [
        sent("GENESIS_7_5_S00", "*according unto all that the Lord commanded him.*] Not only in building the ark."),
    ],
}

GILL_S01 = "John here owns the inferiority of his baptism to that of Christ"


def no_llm(*_a, **_k):
    return None


def run_checker(chunks, answer):
    saved = (bot.KJV_DATA, bot._try_repair_quote_llm)
    bot.KJV_DATA = KJV
    bot._try_repair_quote_llm = no_llm
    try:
        by_sid = bot._build_chunks_by_sid(chunks)
        _repaired, _repairs, failures = bot._repair_quotes_in_answer(answer, by_sid)
        return by_sid, failures
    finally:
        bot.KJV_DATA, bot._try_repair_quote_llm = saved


def reasons(failures):
    return sorted((f.get("reason"), f.get("sentence_id")) for f in failures)


def marked_set(chunks):
    saved = bot.KJV_DATA
    bot.KJV_DATA = KJV
    try:
        return {sid for sid, v in bot._build_chunks_by_sid(chunks).items() if v.get("scripture")}
    finally:
        bot.KJV_DATA = saved


# --------------------------------------------------------------------------
# The fixture checks. Collected as a function so the mutation arms can rerun them.
# --------------------------------------------------------------------------
def fixture_checks(prefix=""):
    """Returns the list of (name, ok) for the fixture checks, without printing."""
    out = []

    def c(name, fn):
        try:
            ok = bool(fn())
        except Exception:
            ok = False
        out.append((prefix + name, ok))

    c("heading at S00 is marked", lambda: marked_set([HEADING]) == {"[MATTHEW_3_11_S00]"})
    c("introduction S00 (Gill) is not marked", lambda: marked_set([INTRO]) == set())
    c("inner lemma at S03 is marked, S00-S02 and S04 are not",
      lambda: marked_set([INNER]) == {"[GENESIS_1_2_S03]"})
    c("footnote-cut lemma remnant at S00 is marked", lambda: marked_set([FOOTNOTE_CUT]) == {"[GENESIS_7_5_S00]"})
    c("footnote-cut lemma with Gill's words after it is not marked",
      lambda: marked_set([FOOTNOTE_CUT_MIXED]) == set())
    c("Ver.N. without the space is stripped",
      lambda: sm.is_scripture("Ver.4. And God saw the light, &c.", KJV["GENESIS 1:4"]))
    c("verse range prefix is stripped",
      lambda: sm.is_scripture("Ver. 4-5. *And God saw the light*", KJV["GENESIS 1:4"]))
    c("byte-order mark before Ver. is stripped",
      lambda: sm.is_scripture("﻿Ver. 22. *Thus did Noah, &c.*", KJV["GENESIS 6:22"]))
    c("margin note text is not the verse",
      lambda: not sm.is_scripture("Heb. between the light and between the darkness.", KJV["GENESIS 1:4"]))
    # the checker, on the heading fixture
    c("KJV continuation quoted on marked S00 + Gill quote on S01: no failure",
      lambda: run_checker([HEADING],
                          f'"I indeed baptize you with water unto repentance" [MATTHEW_3_11_S00] '
                          f'and Gill: "{GILL_S01}" [MATTHEW_3_11_S01]')[1] == [])
    c("heading text quoted on unmarked S01 does not count as Gill",
      lambda: reasons(run_checker([HEADING],
                                  '"I indeed baptize you with water unto repentance" [MATTHEW_3_11_S01]')[1])
      == [("no_gill_quote_for_citation", "[MATTHEW_3_11_S01]")])
    c("an answer citing only marked SIDs fails as scripture_only_answer",
      lambda: reasons(run_checker([HEADING],
                                  '"I indeed baptize you with water unto repentance" [MATTHEW_3_11_S00]')[1])
      == [("scripture_only_answer", "")])
    c("introduction S00 quoted on S00 counts as Gill (no failure)",
      lambda: run_checker([INTRO],
                          '"gives an account of the ministry of John the Baptist" [MATTHEW_3_1_S00]')[1] == [])
    c("inner lemma quoted on S03 + Gill on S04: no failure",
      lambda: run_checker([INNER],
                          '"the Spirit of God moved upon the face of the waters" [GENESIS_1_2_S03] '
                          'and "Not the wind, as some interpret it, but the Holy Spirit" [GENESIS_1_2_S04]')[1] == [])
    return out


def main():
    # 1. matcher units
    check("fold: case and punctuation", lambda: sm.fold("I indeed, *baptize*!") == "i indeed baptize")
    check("fold: ligature a-e and long s by code point",
          lambda: sm.fold("Præpar. Evangel. Jeſus") == "praepar evangel jesus")
    check("sentence_body strips Ver. N. and &c.",
          lambda: sm.fold(sm.sentence_body("Ver. 22. *Thus did Noah, &c.*]")) == "thus did noah")
    check("sentence_body strips footnote marks",
          lambda: sm.fold(sm.sentence_body("*And Noah did*[^1] *according*")) == "and noah did according")
    check("kjv_body cuts the margin notes",
          lambda: "heb" not in sm.fold(sm.kjv_body(KJV["GENESIS 1:4"])))
    check("containment is on word boundaries",
          lambda: not sm.is_scripture("out form and void", KJV["GENESIS 1:2"]))
    check("fewer than MIN_WORDS words is never marked",
          lambda: sm.MIN_WORDS == 3 and not sm.is_scripture("the light.", KJV["GENESIS 1:4"]))
    check("exactly MIN_WORDS words inside the verse is marked",
          lambda: sm.is_scripture("God saw the", KJV["GENESIS 1:4"]))
    check("no KJV text: never marked", lambda: not sm.is_scripture("And God saw the light", None))
    check("Verily is not a Ver. prefix",
          lambda: sm.fold(sm.sentence_body("Verily I say unto you")) == "verily i say unto you")
    check("context_line, marked", lambda: sm.context_line("X_S00", "t", True) == "[X_S00] (Scripture) t")
    check("context_line, unmarked", lambda: sm.context_line("X_S01", "t", False) == "[X_S01] t")
    check("scripture_sids agrees with the chunk map",
          lambda: sm.scripture_sids([HEADING, INTRO, INNER], KJV)
          == marked_set([HEADING, INTRO, INNER]))

    # 2/3. fixtures and checker
    for name, ok in fixture_checks():
        check(name, lambda ok=ok: ok)

    # the marked sentence's text moves to the KJV side of the source map
    def moved():
        by_sid, _ = run_checker([HEADING], "")
        s00 = by_sid["[MATTHEW_3_11_S00]"]
        return ("I indeed baptize" not in s00["gill"] and "Ver. 11." in s00["kjv"]
                and GILL_S01 in s00["gill"])
    check("marked text is on the kjv side, not the gill side", moved)

    # structured renderer
    def rendered_citations(scripture_sids):
        ans = GillAnswer(reasoning="r", zone1_interpretation=None, refusal=None, zone3_notes=None, phrases=[
            Zone2Phrase(framing="The verse:", gill_quote="I indeed baptize you with water",
                        scripture_quote=None, sentence_id="[MATTHEW_3_11_S00]"),
            Zone2Phrase(framing="Gill:", gill_quote=GILL_S01,
                        scripture_quote=None, sentence_id="[MATTHEW_3_11_S01]"),
        ])
        return sa.render(ans, "Genesis, Matthew", scripture_sids=scripture_sids)[1]
    check("structured render: gill_quote on a marked SID stays out of citations",
          lambda: rendered_citations({"[MATTHEW_3_11_S00]"}) == ["[MATTHEW_3_11_S01]"])
    check("structured render: without marks both enter (old behaviour kept)",
          lambda: rendered_citations(None) == ["[MATTHEW_3_11_S00]", "[MATTHEW_3_11_S01]"])

    # 4. the context line through forward, the model call stubbed
    captured = {}

    class StubGen:
        async def acall(self, **kw):
            captured.update(kw)
            return bot.dspy.Prediction(answer="No relevant commentary.", citations=[], reasoning="")

    def forward_context():
        saved = (bot.KJV_DATA, bot.answer_deadline.run_bounded)
        bot.KJV_DATA = KJV
        bot.answer_deadline.run_bounded = lambda make_call, what: asyncio.run(make_call())
        try:
            g = bot.GroundedGillBot()
            g.generate_answer = StubGen()
            g.forward("q", [dict(HEADING, citation="[Vol 7, p. 1]"), dict(INTRO, citation="[Vol 7, p. 1]")])
            return captured.get("context", "")
        finally:
            bot.KJV_DATA, bot.answer_deadline.run_bounded = saved
    ctx = {}

    def get_ctx():
        if "v" not in ctx:
            ctx["v"] = forward_context()
        return ctx["v"]
    check("forward: marked heading line carries (Scripture)",
          lambda: "[MATTHEW_3_11_S00] (Scripture) Ver. 11." in get_ctx())
    check("forward: Gill line at S01 is unmarked",
          lambda: f"[MATTHEW_3_11_S01] {GILL_S01}" in get_ctx())
    check("forward: introduction S00 is unmarked",
          lambda: "[MATTHEW_3_1_S00] This chapter" in get_ctx())
    check("forward: exactly one (Scripture) mark in this context",
          lambda: get_ctx().count(sm.SCRIPTURE_LABEL) == 1)

    # 5. mutation arms
    original = {k: getattr(sm, k) for k in ("is_scripture", "sentence_body", "kjv_body")}
    orig_build = bot._build_chunks_by_sid

    def arm(name, apply, must_fail):
        apply()
        try:
            res = dict(fixture_checks())
        finally:
            for k, v in original.items():
                setattr(sm, k, v)
            bot._build_chunks_by_sid = orig_build
        failed = {n for n, ok in res.items() if not ok}
        check(f"{name} is caught (fails: {sorted(failed & set(must_fail))})",
              lambda: set(must_fail) <= failed)

    # MUT-POSITION: S00 is Scripture, nothing else is.
    def position_build(chunks):
        out = orig_build(chunks)
        for sid, v in out.items():
            v["scripture"] = sid.endswith("_S00]")
        return out

    def mut_position():
        sm.is_scripture = lambda text, kjv: False  # content plays no part
        bot._build_chunks_by_sid = position_build

    # the fixture's marked_set reads bot._build_chunks_by_sid, so the arm is seen there
    arm("MUT-POSITION", mut_position,
        ["introduction S00 (Gill) is not marked",
         "inner lemma at S03 is marked, S00-S02 and S04 are not"])

    def mut_no_ver():
        sm.sentence_body = lambda t: sm._ETC_RE.sub(" ", sm._FOOTNOTE_MARK_RE.sub(" ", t))
    arm("MUT-NO-VER-STRIP", mut_no_ver, ["heading at S00 is marked", "Ver.N. without the space is stripped"])

    def mut_no_margin():
        sm.kjv_body = lambda k: k or ""
    arm("MUT-NO-MARGIN-CUT", mut_no_margin, ["margin note text is not the verse"])

    def old_checker_build(chunks):
        out = orig_build(chunks)
        for v in out.values():  # marked text credited as Gill again
            v["gill"] = (v["gill"] + " " + v["kjv"]).strip()
        return out

    def mut_old_checker():
        bot._build_chunks_by_sid = old_checker_build
    arm("MUT-OLD-CHECKER", mut_old_checker,
        ["heading text quoted on unmarked S01 does not count as Gill"])

    check("module restored after the arms",
          lambda: all(getattr(sm, k) is v for k, v in original.items())
          and bot._build_chunks_by_sid is orig_build
          and all(ok for _n, ok in fixture_checks()))

    n = len(RESULTS)
    failed = [nm for nm, ok in RESULTS if not ok]
    print(f"\n{n - len(failed)}/{n} passed")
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
