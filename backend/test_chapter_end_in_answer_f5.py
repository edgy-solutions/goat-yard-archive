"""F5: an answer citing only a chapter-end label is not taken for a refusal (0.4.0).

Run: python test_chapter_end_in_answer_f5.py   (from backend/; offline, no model call)

THE FAULT
---------
bot.py writes a chapter-end label back in its stored spelling, NUMBERS_10_End_S01
(test_chapter_end_labels.py). main.py decides "refused" by looking for any label in
the answer with _SID_IN_ANSWER_RE, which read upper case only. So a verified answer
citing only a chapter-end label was marked refused: the "What the system reviewed"
panel could appear under a good answer, and the trace recorded retrieval_success=0.
The same regex picks the reasoning's labels for the partial-match pills, so a
chapter-end label there got no pill (register F5, test_answer_path_faults.py; the
page half is frontend/test/reasoningLabelsF5.test.mjs).

THE FIX
-------
The pattern reads mixed case: [A-Za-z0-9_]+_S<digits>, in brackets.

Since F22 the pattern also reads a group ("[A_S01, B_S02]") and a range
("[A_S01-S03]"): findall gives one string per bracket, and _labels_in_brackets()
turns those strings into labels with bot.expand_cite_labels.

main.py cannot be imported here (fastapi is not in this venv), so _SID_LABEL and
_SID_IN_ANSWER_RE are read from its source by ast and exec'd, and so is
_labels_in_brackets, with its import of bot.expand_cite_labels replaced by the real
function. The places that use them are checked to be the ones this test assumes.
The check count is asserted at the end.

DOES NOT SOLVE
--------------
"Refused" counts brackets, not readable labels. A bracket the pattern reads but
expand_cite_labels cannot (a range longer than MAX_CITE_RANGE) keeps an answer from
being marked refused, though it names no label; bot.py records it as
unreadable_citation. Arm UNREADABLE pins that.
"""
import ast
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXPECTED_CHECKS = 15
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


SRC = open(os.path.join(HERE, "main.py"), encoding="utf-8").read()
TREE = ast.parse(SRC)


def module_assign(name):
    return [ast.get_source_segment(SRC, nd) for nd in TREE.body
            if isinstance(nd, ast.Assign) and len(nd.targets) == 1
            and isinstance(nd.targets[0], ast.Name) and nd.targets[0].id == name]


defs = module_assign("_SID_LABEL") + module_assign("_SID_IN_ANSWER_RE")
check("PRECONDITION: main.py defines _SID_LABEL and _SID_IN_ANSWER_RE once each, at module level",
      len(defs) == 2, defs)
ns = {"re": re}
exec("\n".join(defs) if len(defs) == 2 else "_SID_IN_ANSWER_RE = None", ns)
SID_RE = ns["_SID_IN_ANSWER_RE"]

IMP = "from .bot import expand_cite_labels"
fns = [nd for nd in TREE.body if isinstance(nd, ast.FunctionDef) and nd.name == "_labels_in_brackets"]
seg = ast.get_source_segment(SRC, fns[0]) if len(fns) == 1 else ""
check("PRECONDITION: main.py defines _labels_in_brackets once, importing bot.expand_cite_labels once",
      len(fns) == 1 and seg.count(IMP) == 1, len(fns))
sys.path.insert(0, HERE)
import bot  # noqa: E402
lns = {"expand_cite_labels": bot.expand_cite_labels}
exec(seg.replace(IMP, "pass") if seg else "def _labels_in_brackets(t):\n    return []\n", lns)
labels = lns["_labels_in_brackets"]
check("PRECONDITION: answer_sids come from the answer with this pattern, and refused means none",
      SRC.count("answer_sids = _SID_IN_ANSWER_RE.findall(pred.answer or \"\")") == 1
      and SRC.count("refused = len(answer_sids) == 0") == 1, "usage site moved")
check("PRECONDITION: the partial-match pills come from the reasoning with this pattern",
      SRC.count("_labels_in_brackets(_SID_IN_ANSWER_RE.findall(reasoning_text))") == 1, "usage site moved")


def sids(text):
    return SID_RE.findall(text) if SID_RE else []


END_ANSWER = 'Gill writes: "The glory of the latter day is here spoken of." [NUMBERS_10_End_S01]'
check("END: an answer citing only the stored chapter-end label is not refused",
      sids(END_ANSWER) == ["NUMBERS_10_End_S01"], sids(END_ANSWER))
check("UPPER: the upper-case spelling is read", sids("x [NUMBERS_10_END_S01] y") == ["NUMBERS_10_END_S01"])
check("ORDINARY: an ordinary label is read", sids("x [NUMBERS_10_5_S01] y") == ["NUMBERS_10_5_S01"])
check("TWO: two labels are both read, in order",
      sids("[NUMBERS_10_5_S01] and [NUMBERS_10_End_S02]") == ["NUMBERS_10_5_S01", "NUMBERS_10_End_S02"])
check("NONE: an answer with no label is still refused",
      sids("No commentary on this verse was found in the volumes on this site.") == [])
check("BARE: a label outside brackets is not read, as before", sids("see NUMBERS_10_End_S01 here") == [])
check("NOT-A-LABEL: bracketed words without an S-number are not read", sids("[Vol 1, p. 900] [End_note]") == [])
G = "[NUMBERS_10_5_S01, NUMBERS_10_End_S01]"
check("GROUP: a group is one cited bracket, so not refused, and both labels are named (F22)",
      len(sids(G)) == 1 and labels(sids(G)) == ["NUMBERS_10_5_S01", "NUMBERS_10_End_S01"],
      (sids(G), labels(sids(G))))
U = "[NUMBERS_10_End_S01-S99]"
check("UNREADABLE: a range over the cap still counts as a cited bracket, but names no label (Does NOT solve)",
      len(sids(U)) == 1 and labels(sids(U)) == [], (sids(U), labels(sids(U))))

valid = {"NUMBERS_10_End_S01"}
reasoning = "The model considered [NUMBERS_10_End_S01] and [NUMBERS_10_End_S00]."
check("REASONING: the partial-match pill finds the stored chapter-end label",
      {s for s in labels(sids(reasoning)) if s in valid} == valid)

# The pattern before the fix, as a COPY: proves the END arm can see the fault.
OLD = re.compile(r'\[([A-Z0-9_]+_S\d+)\]')
check("OLD COPY: the upper-case-only pattern misses the stored chapter-end label",
      OLD.findall(END_ANSWER) == [], OLD.findall(END_ANSWER))

print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d. A suite that silently stops "
          "running checks reports zero failures." % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
