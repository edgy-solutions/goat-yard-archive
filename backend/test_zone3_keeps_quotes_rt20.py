"""Zone-3 sweep keeps every quote (read-through 20, 0.4.0 rehearsal).

Run: python test_zone3_keeps_quotes_rt20.py   (from backend/; offline, no model call)

THE FAULT
---------
bot._suppress_zone3 runs AFTER the quotes are checked and the verified flag is
not recomputed. It cut or replaced sentences that matched a Zone-3 pattern even
when the sentence was half a quote (the sentence splitter cuts at ". " inside a
quote), and the quote-adjacent exemption (_QUOTE_AFTER_MATCH_RE) did not read
curly marks, so a curly-quoted lead-in was not exempted. The visitor then saw an
altered quote under a badge the unaltered quote had earned.

THE FIX
-------
1. _quoted_spans(text): offsets of every quoted span (plain marks pair in order;
   curly opener closes at the next curly closer; an opener with no closer runs
   to the end).
2. A tripped, non-exempted sentence that overlaps a quoted span is kept
   ("kept_overlaps_quote").
3. _QUOTE_AFTER_MATCH_RE reads the plain mark and both curly marks.
4. Final guard: every quoted span of the input must occur verbatim in the output,
   else the input comes back unchanged with "sweep_reverted_quote_changed".

DOES NOT SOLVE
--------------
The label part of _QUOTE_AFTER_MATCH_RE still reads upper case only. A tripped
sentence that overlaps a quote is kept, so Zone-3 prose that shares a sentence
with a quote is not swept (the quote is the priority). Text with an odd number of
plain marks is paired in order; a stray mark can make a span longer than the
writer meant (it only ever keeps more text, never changes any).

Invented English only. ASCII only: curly marks are written with chr().
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop("GILL_STRUCTURED_ANSWER", None)

import bot  # noqa: E402

EXPECTED_CHECKS = 75
checks, failures = 0, []

PQ = '"'
LQ = chr(0x201C)
RQ = chr(0x201D)
L = "[ABC_1_1_S01]"


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + repr(detail)[:300]))
    if not ok:
        failures.append(name)


def sweep(answer):
    """Both steps, in the order bot.py runs them. Returns (text, actions)."""
    a, r1 = bot._suppress_zone3(answer)
    b, r2 = bot._strip_trailing_prose(a)
    return b, [r["action"] for r in list(r1) + list(r2)]


_SPAN_RE = re.compile(
    '"[^"]*(?:"|$)' + "|" + LQ + "[^" + RQ + "]*(?:" + RQ + "|$)")


def spans_kept(inp, out):
    """Every quoted span of the input occurs verbatim in the output. The spans
    are found here by a separate regex, not by bot._quoted_spans, so the test
    does not trust the helper it checks (and runs on a bot.py without it)."""
    spans = [m.group(0) for m in _SPAN_RE.finditer(inp)]
    return bool(spans) and all(s in out for s in spans)


# --- Z1: input (a), a sentence that is half a quote -------------------------
print("Z1")
Z1 = ("Here is the material. " + PQ + "First part of it. Gill argues the thing. "
      "Last part of it." + PQ + " " + L)
out, acts = sweep(Z1)
check("Z1 half-quote sentence kept: output == input", out == Z1, out)

# --- Z2 / Z3: input (b), curly and plain marks -------------------------------
print("Z2 / Z3")
Z2 = ("Gill teaches that " + LQ + "the sign points to the thing. It is not the thing itself."
      + RQ + " " + L)
out, acts = sweep(Z2)
check("Z2 curly lead-in: output == input", out == Z2, out)
check("Z2 curly lead-in: record is exempted_quote_adjacent", "exempted_quote_adjacent" in acts, acts)
Z3 = Z2.replace(LQ, PQ).replace(RQ, PQ)
out, acts = sweep(Z3)
check("Z3 plain marks: output == input", out == Z3, out)

# --- Z4: quote opened mid-sentence, label beyond the 120-char window ---------
print("Z4")
X = "The first long part of the quoted words goes on for a while."
Y = "The second long part of the quoted words goes on for a while."
Z = "The third long part of the quoted words goes on for a while."
Z4 = "Gill argues the thing, as he says " + PQ + X + " " + Y + " " + Z + PQ + " " + L
out, acts = sweep(Z4)
check("Z4 every quoted span of the input is in the output", spans_kept(Z4, out), out)
check("Z4 the label is kept", L in out, out)
check("Z4 the sentence was kept as overlapping the quote", "kept_overlaps_quote" in acts, acts)

# --- Z5: property over patterns x position x marks x tail --------------------
print("Z5")
PATTERNS = [
    ("assertive", "Gill argues the thing"),
    ("possessive", "Gill's view of the sign"),
    ("negation", "Gill does not treat the sign as the thing"),
]
QBODY = "Alpha part of it. Beta part of it."
MARKS = [("plain", PQ, PQ), ("curly", LQ, RQ)]
z5_inputs = []
for pname, ptxt in PATTERNS:
    for mname, op, cl in MARKS:
        q = op + QBODY + cl
        inside = op + "First part of it. " + ptxt + ". Last part of it." + cl
        z5_inputs.append((pname + "/" + mname + "/before", ptxt + ". " + q + " " + L))
        z5_inputs.append((pname + "/" + mname + "/before-colon-list",
                          ptxt + ":\n1. " + q + " " + L + "\n2. " + q + " " + L))
        z5_inputs.append((pname + "/" + mname + "/inside", inside + " " + L))
        z5_inputs.append((pname + "/" + mname + "/inside-colon",
                          op + "First part of it. " + ptxt + ": the rest of it." + cl + " " + L))
        z5_inputs.append((pname + "/" + mname + "/after",
                          q + " " + L + " " + ptxt + ". More words follow here."))
        z5_inputs.append((pname + "/" + mname + "/after-list",
                          q + " " + L + "\n\n" + ptxt + ":\n- item one\n- item two"))
assert len(z5_inputs) >= 12
for name, inp in z5_inputs:
    out, acts = sweep(inp)
    labels = re.findall(r"\[[A-Za-z0-9_]+\]", inp)
    ok = spans_kept(inp, out) and all(lab in out for lab in labels)
    check("Z5 " + name, ok, out)

# --- Z6: pins outside quotes, taken from ca77405's bot.py --------------------
print("Z6")
PINS = [
    ('The sign is a figure. Gill argues the sign is the thing. The end is near. [ABC_1_1_S01]',
     'The sign is a figure. The end is near. [ABC_1_1_S01]', ['excised']),
    ('Gill teaches the covenant is one. It stands as written. [ABC_1_1_S01]',
     "Gill's commentary on this subject includes several relevant passages. It stands as written. [ABC_1_1_S01]",
     ['template_replaced']),
    ('Gill holds these points:\n1. First point is here. [ABC_1_1_S01]\n2. Second point is here. [ABC_1_1_S01]',
     "Gill's commentary includes the following:\n1. First point is here. [ABC_1_1_S01]\n2. Second point is here. [ABC_1_1_S01]",
     ['template_replaced']),
    ('Gill affirms the doctrine. For example, the thing stands. [ABC_1_1_S01]',
     'The thing stands. [ABC_1_1_S01]', ['excised']),
    ("Here is the frame. Gill's view of the sign is plain. More follows here. [ABC_1_1_S01]",
     'Here is the frame. More follows here. [ABC_1_1_S01]', ['excised']),
    ('Gill does not treat the sign as the thing. Next sentence here. [ABC_1_1_S01]',
     "Gill's commentary on this subject includes several relevant passages. Next sentence here. [ABC_1_1_S01]",
     ['template_replaced']),
    ("Gill does not use the modern term 'foo', but Gill argues the thing. Then more words. [ABC_1_1_S01]",
     "Gill does not use the modern term 'foo'. Then more words. [ABC_1_1_S01]", ['template_replaced']),
    ('Here it is plainly stated. [ABC_1_1_S01] And this closing prose follows.',
     'Here it is plainly stated. [ABC_1_1_S01].', ['trailing_prose_excised']),
    ('Gill maintains the point. Another sentence here. [ABC_1_1_S01] Closing remark here.',
     "Gill's commentary on this subject includes several relevant passages. Another sentence here. [ABC_1_1_S01].",
     ['template_replaced', 'trailing_prose_excised']),
    ('First paragraph is fine.\n\nGill supports the idea. Then more words. [ABC_1_1_S01]',
     "First paragraph is fine.\n\nGill's commentary on this subject includes several relevant passages. Then more words. [ABC_1_1_S01]",
     ['template_replaced']),
    ('Gill advocates these:\n\n- item one [ABC_1_1_S01]',
     "Gill's commentary includes the following:\n\n- item one [ABC_1_1_S01]", ['template_replaced']),
    ('Intro line here. [ABC_1_1_S01]\n\nGill considers the matter.',
     'Intro line here. [ABC_1_1_S01].', ['trailing_prose_excised']),
    ('The sign is a figure. Gill believes that the sign is plain. Similarly, the seal is a figure. [ABC_1_1_S01]',
     'The sign is a figure. Similarly, the seal is a figure. [ABC_1_1_S01]', ['excised']),
    ('Gill takes the first position on this. Then it ends. [ABC_1_1_S01] Tail words follow.',
     "Gill's commentary on this subject includes several relevant passages. Then it ends. [ABC_1_1_S01].",
     ['template_replaced', 'trailing_prose_excised']),
]
assert len(PINS) >= 10
for n, (inp, want_out, want_acts) in enumerate(PINS, 1):
    assert not any(m in inp for m in (PQ, LQ, RQ)), "pin has a quote mark"
    out, acts = sweep(inp)
    check("Z6 pin %d same output and actions as ca77405" % n,
          out == want_out and acts == want_acts, (out, acts))

# --- Z7: the guard, with a patched tail edit that rewrites a quote -----------
print("Z7")
FILLER = ("the thing stands and the long filler words go on and on for a good while "
          "here to push the label well out of the window")
Z7 = ("Gill affirms the doctrine. For example, " + FILLER + ". "
      + PQ + "Quote words here." + PQ + " " + L)
real_apply = bot._apply_tail_edit
try:
    bot._apply_tail_edit = lambda assembled, tail_edit: assembled.replace("Quote words", "Altered words")
    out, acts = sweep(Z7)
finally:
    bot._apply_tail_edit = real_apply
check("Z7 changed quote: input comes back unchanged", out == Z7, out)
check("Z7 changed quote: record is sweep_reverted_quote_changed",
      "sweep_reverted_quote_changed" in acts, acts)
check("Z7 patch restored", bot._apply_tail_edit is real_apply)

# --- Z8: review KP S2, a Zone-3 sentence glued to a closing quote and label ---
# Read-through 20, review KP: the splitter now also splits after a closing mark
# that follows . ! ? and after "]" before an upper-case letter.
print("Z8")
GILL8 = "Gill argues this is the real point"
PAD8 = ("The long filler words go on and on for a good while here, and they carry "
        "no claim of any kind, only to push the next quote far out of the window "
        "that the exemption reads after a match. ")
for mname, op, cl in MARKS:
    q1 = op + "Quote one." + cl
    q2 = op + "Quote two." + cl
    Z8 = q1 + " " + L + " " + GILL8 + ". " + PAD8 + q2 + " " + L
    assert len(PAD8) > 120
    out, acts = sweep(Z8)
    check("Z8 " + mname + " quote one kept verbatim", q1 + " " + L in out, out)
    check("Z8 " + mname + " quote two and label kept", q2 + " " + L in out, out)
    check("Z8 " + mname + " Gill sentence cut", GILL8 not in out, out)

# --- Z9: review KP S4, a quote across a paragraph break ----------------------
print("Z9")
Z9 = ("Intro words here.\n\n" + LQ + "Para one of it.\n\nGill holds the thing. Para two of it."
      + RQ + " " + L + "\n\nGill argues the outside point. " + L)
res9, recs9 = bot._suppress_zone3(Z9)
out9, acts9 = sweep(Z9)
quote9 = LQ + "Para one of it.\n\nGill holds the thing. Para two of it." + RQ
check("Z9 quote across the paragraph break is unchanged", quote9 in out9, out9)
check("Z9 the outside Zone-3 sentence is cut", "outside point" not in out9, out9)
check("Z9 no sweep_reverted_quote_changed record",
      "sweep_reverted_quote_changed" not in [r["action"] for r in recs9], recs9)

# --- Z10: review KP S5, a revert returns only the revert record --------------
print("Z10")
try:
    bot._apply_tail_edit = lambda assembled, tail_edit: assembled.replace("Quote words", "Altered words")
    res10, recs10 = bot._suppress_zone3(Z7)
finally:
    bot._apply_tail_edit = real_apply
check("Z10 revert returns the input", res10 == Z7, res10)
check("Z10 records are exactly one sweep_reverted_quote_changed",
      [r["action"] for r in recs10] == ["sweep_reverted_quote_changed"], recs10)

# --- Z11: review KP S2, the splitter ------------------------------------------
print("Z11")
s11a = [s for s, _ in bot._iter_sentences("[ABC_1_1_S01] and then more")]
check("Z11 no split after ] before a lower-case word", len(s11a) == 1, s11a)
s11b = [s for s, _ in bot._iter_sentences("He said " + PQ + "Go." + PQ + " Then he went.")]
check("Z11 splits after the closing plain mark", len(s11b) == 2 and s11b[0].endswith(PQ + " "), s11b)
s11c = [s for s, _ in bot._iter_sentences("He said " + LQ + "Go." + RQ + " Then he went.")]
check("Z11 splits after the closing curly mark", len(s11c) == 2, s11c)
s11d = [s for s, _ in bot._iter_sentences("It stands. [ABC_1_1_S01] Then more.")]
check("Z11 splits after ] before an upper-case letter", len(s11d) == 3, s11d)

print("")
print("checks run: %d, failed: %d" % (checks, len(failures)))
if failures:
    print("FAILED: " + ", ".join(failures))
if checks != EXPECTED_CHECKS:
    print("EXPECTED_CHECKS is %d but %d ran: a suite that silently stops running checks "
          "reports zero failures." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
