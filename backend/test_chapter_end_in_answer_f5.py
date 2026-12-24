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

main.py cannot be imported here (fastapi is not in this venv), so the definition is
read from its source line and exec'd, and the two places that use it are checked to
be the ones this test assumes. The check count is asserted at the end.

DOES NOT SOLVE
--------------
A label inside a group, "[A_S01, B_S02]", is not read by this pattern, before or
after the fix. An answer whose only citations are grouped is still marked refused.
Arm GROUP pins that; it is a separate fault.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXPECTED_CHECKS = 13
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


SRC = open(os.path.join(HERE, "main.py"), encoding="utf-8").read()
defs = [ln for ln in SRC.splitlines() if ln.startswith("_SID_IN_ANSWER_RE = ")]
check("PRECONDITION: main.py defines _SID_IN_ANSWER_RE on exactly one line", len(defs) == 1, defs)
ns = {"re": re}
exec(defs[0] if defs else "_SID_IN_ANSWER_RE = None", ns)
SID_RE = ns["_SID_IN_ANSWER_RE"]
check("PRECONDITION: answer_sids come from the answer with this pattern, and refused means none",
      SRC.count("answer_sids = _SID_IN_ANSWER_RE.findall(pred.answer or \"\")") == 1
      and SRC.count("refused = len(answer_sids) == 0") == 1, "usage site moved")
check("PRECONDITION: the partial-match pills come from the reasoning with this pattern",
      SRC.count("_SID_IN_ANSWER_RE.findall(reasoning_text)") == 1, "usage site moved")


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
      sids("Gill's commentary has no entry for this verse.") == [])
check("BARE: a label outside brackets is not read, as before", sids("see NUMBERS_10_End_S01 here") == [])
check("NOT-A-LABEL: bracketed words without an S-number are not read", sids("[Vol 1, p. 900] [End_note]") == [])
check("GROUP: a grouped label is not read, as before (Does NOT solve)",
      sids("[NUMBERS_10_5_S01, NUMBERS_10_End_S01]") == [])

valid = {"NUMBERS_10_End_S01"}
reasoning = "The model considered [NUMBERS_10_End_S01] and [NUMBERS_10_End_S00]."
check("REASONING: the partial-match pill finds the stored chapter-end label",
      {s for s in sids(reasoning) if s in valid} == valid)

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
