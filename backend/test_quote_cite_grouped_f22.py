"""F22: a quote cited by a GROUP of labels ("[A_S01, B_S02]") or a RANGE ("[A_S01-S03]") is checked.

Before the fix, bot.QUOTE_WITH_CITE_RE and _ANY_CITE_RE read one label only, so a quote cited by a group
or range was never checked: _repair_quotes_in_answer recorded no failure, main.py set verified = True, and
an invented quote showed "Verified Source". main.py's _SID_IN_ANSWER_RE was also one label only, so an answer
cited only by groups was marked refused.

Run as a plain script from backend/ or the tree root, offline:
  unshare -rn <python> -B -E -s backend/test_quote_cite_grouped_f22.py
Exit 0 when every check passes, 1 when one fails. The model-repair path (bot._try_repair_quote_llm) is replaced
by a stub that counts its calls and returns None, and is restored in a finally; no test reaches a model.
The check COUNT is asserted at the end (a raise or a lost check cannot pass as green).

Made-up book names and English text only.
"""
import ast
import os
import re
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECTED_CHECKS = 47

SID1 = "[ZORBA_1_1_S01]"
SID2 = "[ZORBA_1_2_S01]"
SID3 = "[ZORBA_1_1_S02]"
GILL_ONE = ("The tower of the ancient watchers stood upon a hill of white stone, and the keepers of the "
            "gate kept the lamps burning through every night.")
GILL_TWO = ("The harvest of the valley was gathered before the first frost, and the elders of the "
            "village divided the grain among the households.")
KJV = "And the lamp was set in the temple."
REAL_ONE = "the keepers of the gate kept the lamps burning through every night"
REAL_TWO = "the elders of the village divided the grain among the households"
PARAPHRASE_TWO = "the elders of the village divided the grain among all the households"
INVENTED = "A river of silver ran beneath the mountain of glass in the kingdom of nowhere"
GROUP = "[ZORBA_1_1_S01, ZORBA_1_2_S01]"
RANGE = "[ZORBA_1_1_S01-S02]"

results = []
llm_calls = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + str(detail)[:300]))
    results.append(bool(ok))


def chunks():
    return {
        SID1: {"gill": GILL_ONE, "kjv": KJV},
        SID3: {"gill": GILL_ONE, "kjv": KJV},
        SID2: {"gill": GILL_TWO, "kjv": KJV},
    }


def run(bot, answer, ctx=None):
    """(repaired answer, repairs, failures, number of model-repair stub calls)."""
    saved = bot._try_repair_quote_llm
    n0 = len(llm_calls)
    bot._try_repair_quote_llm = lambda quote_raw, source_text: (llm_calls.append(quote_raw[:20]) or None)
    try:
        out = bot._repair_quotes_in_answer(answer, ctx if ctx is not None else chunks())
    finally:
        bot._try_repair_quote_llm = saved
    return out[0], out[1], out[2], len(llm_calls) - n0


def reasons(failures):
    return sorted((f.get("reason", ""), f.get("sentence_id", "")) for f in failures)


def main_reader():
    """The regex main.py uses in `answer_sids = X.findall(`, built from main.py's own source by ast."""
    with open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    name = None
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "answer_sids" and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "findall"
                and isinstance(node.value.func.value, ast.Name)):
            name = node.value.func.value.id
            break
    assert name, "answer_sids = X.findall( not found in main.py"
    env = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            env[node.targets[0].id] = node.value

    def ev(node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return ev(env[node.id])
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return ev(node.left) + ev(node.right)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "compile":
            return re.compile(*[ev(a) for a in node.args])
        raise ValueError(ast.dump(node)[:100])

    return ev(env[name])


def main():
    from backend import bot

    # --- expand_cite_labels -------------------------------------------------------------------------
    ex = bot.expand_cite_labels
    check("expand: a plain label comes back exactly as written", ex("ZORBA_1_1_S3") == ["ZORBA_1_1_S3"]
          and ex("ZORBA_1_1_S01") == ["ZORBA_1_1_S01"], ex("ZORBA_1_1_S3"))
    check("expand: a group keeps its order", ex("ZORBA_1_1_S01, ZORBA_1_2_S01") == ["ZORBA_1_1_S01", "ZORBA_1_2_S01"])
    check("expand: a range runs ascending over the same prefix, two digits as run_eval",
          ex("ZORBA_1_1_S02-S04") == ["ZORBA_1_1_S02", "ZORBA_1_1_S03", "ZORBA_1_1_S04"]
          and ex("ZORBA_1_1_S02-04") == ["ZORBA_1_1_S02", "ZORBA_1_1_S03", "ZORBA_1_1_S04"], ex("ZORBA_1_1_S02-S04"))
    check("expand: reversed, oversized, malformed and empty-part readings are None",
          ex("ZORBA_1_1_S04-S02") is None and ex("ZORBA_1_1_S01-S99") is None
          and ex("ZORBA_1_1_S") is None and ex("ZORBA_1_1_S01,") is None and ex("") is None,
          [ex("ZORBA_1_1_S04-S02"), ex("ZORBA_1_1_S01-S99"), ex("ZORBA_1_1_S")])
    check("expand: a range of exactly the bound is read, one past it is not",
          ex("ZORBA_1_1_S01-S%02d" % bot.MAX_CITE_RANGE) is not None
          and ex("ZORBA_1_1_S01-S%02d" % (bot.MAX_CITE_RANGE + 1)) is None)

    # --- single label: unchanged --------------------------------------------------------------------
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_ONE, SID1))
    check("single: a verbatim quote passes with no failure and no repair", not f and not rp and n == 0, reasons(f))
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (INVENTED, SID1))
    check("single: an invented quote records quote_not_verbatim (and, as before, no_gill_quote_for_citation)",
          reasons(f) == [("no_gill_quote_for_citation", SID1), ("quote_not_verbatim", SID1)] and n == 1, (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." [ZORBA_9_9_S01]' % INVENTED)
    check("single: a label not in the context records cited_sid_not_in_context only",
          reasons(f) == [("cited_sid_not_in_context", "[ZORBA_9_9_S01]")] and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (KJV.rstrip("."), SID1))
    check("single: a KJV-only quote gives no_gill_quote_for_citation", reasons(f) == [("no_gill_quote_for_citation", SID1)]
          and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, "Gill speaks of the tower %s." % SID1)
    check("single: a bare citation gives no_gill_quote_for_citation", reasons(f) == [("no_gill_quote_for_citation", SID1)]
          and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "the keepers of the gate kept all the lamps burning through every night" %s.' % SID1)
    check("single: a near-verbatim quote is repaired by difflib, no failure, no model call",
          not f and len(rp) == 1 and rp[0]["source"] == "difflib" and n == 0, (reasons(f), rp, n))

    # --- group and range: invented quotes fail --------------------------------------------------------
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (INVENTED, GROUP))
    check("group: an invented quote records quote_not_verbatim for each label of the group",
          [x for x in reasons(f) if x[0] == "quote_not_verbatim"] == [("quote_not_verbatim", SID1),
                                                                      ("quote_not_verbatim", SID2)], reasons(f))
    check("group: the model-repair stub was tried once per distinct passage text (two), then the quote failed", n == 2, n)
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (INVENTED, RANGE))
    check("range: an invented quote records quote_not_verbatim for each label of the range",
          [x for x in reasons(f) if x[0] == "quote_not_verbatim"] == [("quote_not_verbatim", SID1),
                                                                      ("quote_not_verbatim", SID3)], reasons(f))
    check("range: the two labels share one passage text, so the model-repair stub was tried once", n == 1, n)
    a, rp, f, n = run(bot, 'Gill writes "%s" %s and "%s" %s.' % (REAL_ONE, SID1, INVENTED, GROUP))
    check("group: a real single-label quote does not hide an invented grouped one",
          ("quote_not_verbatim", SID2) in reasons(f), reasons(f))

    # --- group and range: real quotes pass ------------------------------------------------------------
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_ONE, GROUP))
    check("group: a quote verbatim in the first label's Gill text passes (no failure, no repair, no model call)",
          not f and not rp and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_TWO, GROUP))
    check("group: a quote verbatim in the second label's Gill text passes (no failure, no repair, no model call)",
          not f and not rp and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_ONE, RANGE))
    check("range: a verbatim quote passes (no failure, no repair, no model call)", not f and not rp and n == 0,
          (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (PARAPHRASE_TWO, GROUP))
    check("group: a near-verbatim quote is repaired against the second label, no failure",
          not f and len(rp) == 1 and rp[0]["sentence_id"] == SID2 and rp[0]["source"] == "difflib", (reasons(f), rp, n))
    check("group: that repair tried the first label first (one model-repair stub call), then the second", n == 1, n)
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_ONE, "[ZORBA_1_1_S01, ZORBA_9_9_S01]"))
    check("group: a label not in the context fails as one, the verbatim quote still passes for the other",
          reasons(f) == [("cited_sid_not_in_context", "[ZORBA_9_9_S01]")] and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s" %s.' % (KJV.rstrip("."), GROUP))
    check("group: a KJV-only quote gives no_gill_quote_for_citation for both labels",
          reasons(f) == [("no_gill_quote_for_citation", SID1), ("no_gill_quote_for_citation", SID2)] and n == 0,
          (reasons(f), n))
    a, rp, f, n = run(bot, "Gill speaks of the tower and of the harvest %s." % GROUP)
    check("group: a bare group gives no_gill_quote_for_citation for each label",
          reasons(f) == [("no_gill_quote_for_citation", SID1), ("no_gill_quote_for_citation", SID2)] and n == 0,
          (reasons(f), n))

    # --- unreadable citations fail safe ---------------------------------------------------------------
    for label, text in (("reversed range", "[ZORBA_1_1_S02-S01]"), ("oversized range", "[ZORBA_1_1_S01-S99]"),
                        ("group with an empty part", "[ZORBA_1_1_S01, ]"), ("group with a bad part",
                                                                             "[ZORBA_1_1_S01, ZORBA_1_2_S01-S]")):
        a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_ONE, text))
        check("unreadable: a quote cited by a %s records unreadable_citation" % label,
              any(x["reason"] == "unreadable_citation" for x in f) and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, "Gill speaks of the tower [ZORBA_1_1_S02-S01].")
    check("unreadable: a bare reversed range records unreadable_citation once, and no repair is tried",
          [x["reason"] for x in f].count("unreadable_citation") == 1 and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." %s and then [Vol. 2, p. 5] and a note[^1].' % (REAL_ONE, SID1))
    check("unreadable: a bracket with no label (a volume and page, a footnote mark) is not a citation", not f and n == 0,
          (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." [ZORBA_1_1_S01] and [Zorba_1_1_End_S01 ZORBA_1_2_S01].' % REAL_ONE)
    check("unreadable: a mixed-case unreadable bracket records unreadable_citation",
          any(x["reason"] == "unreadable_citation" for x in f), (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." [ZORBA_1_1_S01] and [ZORBA_1_1_S1 ZORBA_1_2_S1].' % REAL_ONE)
    check("unreadable: an unreadable bracket with one-digit S-numbers records unreadable_citation",
          any(x["reason"] == "unreadable_citation" for x in f), (reasons(f), n))

    # --- main.py's _labels_in_brackets, from main.py's own source by ast ---------------------------------
    with open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8") as fh:
        main_src = fh.read()
    fns = [nd for nd in ast.parse(main_src).body if isinstance(nd, ast.FunctionDef) and nd.name == "_labels_in_brackets"]
    assert len(fns) == 1, "_labels_in_brackets must be defined exactly once in main.py, found %d" % len(fns)
    seg = ast.get_source_segment(main_src, fns[0])
    imp = "from .bot import expand_cite_labels"
    assert seg.count(imp) == 1, "%r must occur exactly once in _labels_in_brackets" % imp
    ns = {"expand_cite_labels": bot.expand_cite_labels}
    exec(compile(seg.replace(imp, "pass"), "main._labels_in_brackets", "exec"), ns)
    lib = ns["_labels_in_brackets"]
    check("main: _labels_in_brackets gives no label for an unreadable bracket (reversed range)",
          lib(["ZORBA_1_1_S02-S01"]) == [], lib(["ZORBA_1_1_S02-S01"]))
    check("main: _labels_in_brackets expands a range and a group in order",
          lib(["ZORBA_1_1_S01-S02, ZORBA_1_2_S01"]) == ["ZORBA_1_1_S01", "ZORBA_1_1_S02", "ZORBA_1_2_S01"],
          lib(["ZORBA_1_1_S01-S02, ZORBA_1_2_S01"]))

    # --- main.py's reader ------------------------------------------------------------------------------
    reader = main_reader()
    check("main: a single label is found as before", reader.findall("see [ZORBA_1_1_S01] and [ZORBA_1_2_S03]")
          == ["ZORBA_1_1_S01", "ZORBA_1_2_S03"], reader.findall("see [ZORBA_1_1_S01] and [ZORBA_1_2_S03]"))
    check("main: a group-only answer is not refused", len(reader.findall("Gill writes of both %s." % GROUP)) == 1)
    check("main: a range-only answer is not refused", len(reader.findall("Gill writes of both %s." % RANGE)) == 1)
    labels = [lab for raw in reader.findall("[ZORBA_1_1_S01-S02, ZORBA_1_2_S01] and [ZORBA_1_1_S05]")
              for lab in (ex(raw) or [])]
    check("main: the partial-match reader's labels are the group and range expanded",
          labels == ["ZORBA_1_1_S01", "ZORBA_1_1_S02", "ZORBA_1_2_S01", "ZORBA_1_1_S05"], labels)

    # --- mixed-case label (a stored chapter-end spelling) ----------------------------------------------
    mc1, mc2 = "[BOOKX_10_End_S01]", "[BOOKX_10_1_S01]"
    mctx = {mc1: {"gill": GILL_ONE, "kjv": KJV}, mc2: {"gill": GILL_TWO, "kjv": KJV}}
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (INVENTED, mc1), mctx)
    check("mixed case: an invented quote cited by [BOOKX_10_End_S01] fails quote_not_verbatim",
          ("quote_not_verbatim", mc1) in reasons(f), reasons(f))
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_ONE, mc1), mctx)
    check("mixed case: a real quote cited by [BOOKX_10_End_S01] passes, no failure, no repair, no model call",
          not f and not rp and n == 0, (reasons(f), n))
    a, rp, f, n = run(bot, 'Gill writes "%s." [BOOKX_10_End_S01, BOOKX_10_1_S01]' % INVENTED, mctx)
    check("mixed case: an invented quote cited by a group with a mixed-case label fails for both labels",
          [x for x in reasons(f) if x[0] == "quote_not_verbatim"] == sorted([("quote_not_verbatim", mc1),
                                                                             ("quote_not_verbatim", mc2)]), reasons(f))
    mixed = ["BOOKX_10_End_S01", "BOOKX_10_End_S02", "BOOKX_10_End_S03", "BOOKX_10_1_S01"]
    got = [lab for raw in reader.findall("[BOOKX_10_End_S01] and [BOOKX_10_End_S02-S03, BOOKX_10_1_S01]")
           for lab in (ex(raw) or [])]
    check("main: a mixed-case label is found, and a mixed-case group and range expand",
          got == ["BOOKX_10_End_S01"] + mixed[1:], got)

    # --- padded bracket ------------------------------------------------------------------------------------
    padded = "[ ZORBA_1_1_S01 ]"
    a, rp, f, n = run(bot, 'Gill: "%s" %s. And "%s" %s.' % (REAL_ONE, SID1, INVENTED, padded))
    check("padded: the reviewer's case, a real quote then an invented one after [ ZORBA_1_1_S01 ], records a failure",
          ("quote_not_verbatim", SID1) in reasons(f), reasons(f))
    a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_ONE, padded))
    check("padded: a real quote after a padded bracket passes, no failure, no repair, no model call",
          not f and not rp and n == 0, (reasons(f), n))
    m = bot.QUOTE_WITH_CITE_RE.search('x "%s" [ ZORBA_1_1_S01 ] and "%s" %s' % (REAL_ONE, REAL_TWO, SID2))
    m2 = bot.QUOTE_WITH_CITE_RE.search('x "%s" %s' % (REAL_ONE, SID1))
    padded_in = ["ZORBA_S01", "ZORBA_S01, ZORBA_S02"]
    pgot = reader.findall("see [ ZORBA_S01 ] and [ ZORBA_S01 , ZORBA_S02 ]")
    check("main: a padded bracket is found, its text reads as labels, and a plain label stays exact",
          m is not None and m.group(2) == "ZORBA_1_1_S01" and m2.group(2) == "ZORBA_1_1_S01"
          and [lab for raw in pgot for lab in (ex(raw) or [])] == ["ZORBA_S01", "ZORBA_S01", "ZORBA_S02"],
          (m and m.group(2), pgot))

    # --- huge numbers never raise ------------------------------------------------------------------------------
    huge = "[ZORBA_1_1_S01-S" + "9" * 5000 + "]"
    try:
        a, rp, f, n = run(bot, 'Gill writes "%s." %s' % (REAL_ONE, huge))
        err = None
    except BaseException as exc:
        f, n, err = [], 0, repr(exc)[:100]
    check("huge: a range with a 5000-digit end raises nothing and records unreadable_citation",
          err is None and any(x["reason"] == "unreadable_citation" for x in f) and n == 0, (err, reasons(f)))
    try:
        got = (ex(huge[1:-1]), ex("ZORBA_1_1_S" + "9" * 5000), ex("ZORBA_1_1_S01-S1234567890"))
        err = None
    except BaseException as exc:
        got, err = None, repr(exc)[:100]
    check("huge: expand_cite_labels returns None, not an exception, for a number of more than 9 digits",
          err is None and got == (None, None, None), (err, got))

    if len(results) != EXPECTED_CHECKS:
        print("wrong count: %d checks (expected %d)" % (len(results), EXPECTED_CHECKS))
        return 2
    print("%d pass-lines, %d fail-lines" % (sum(results), len(results) - sum(results)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    try:
        code = main()
    except BaseException:
        traceback.print_exc()
        print("unexpected exception; not judged")
        code = 2
    sys.exit(code)
