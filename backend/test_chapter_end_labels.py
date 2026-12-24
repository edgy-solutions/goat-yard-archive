"""Chapter-end labels: matched without regard to case, written back as stored (0.3.5-rc2).

Run: python test_chapter_end_labels.py   (from backend/; offline, no model call)

THE FAULT
---------
align_verses names a chapter's tail "<BOOK> <c> End", so ingest stores sentence
labels such as NUMBERS_10_End_S01. The structured renderer upper-cases every
label it writes (structured_answer._norm_sid), and a model may too. The citation
check matched a label exactly, or by zero-padding only, so NUMBERS_10_END_S01 was
"not found in context" and the whole answer was replaced by "Verification
Failed". Reproduced offline on 0.3.3 and on 0.3.5-rc1 (ruling 20261221h).

THE FIX, AND WHY IT HAS THREE PARTS
-----------------------------------
1. Match: a label that fails the two old rules but matches exactly ONE stored
   label without regard to case is accepted. If two stored labels share that key,
   nothing is guessed; the label stays missing.
2. Verify: while the checks run, the label is spelled in upper case, and the
   context map gets that spelling as an alias. Before F22 the quote patterns
   (QUOTE_WITH_CITE_RE, _ANY_CITE_RE) read upper case only, so a label written
   back BEFORE the checks escaped quote verification. Since F22 they read mixed
   case: arm MUT-WRITE-BACK-FIRST shows the quote is caught either way.
   _LAST_SID_RE (the trailing-prose cut) still reads upper case only, so the order
   still matters there: arm MUT-WRITE-BACK-FIRST-PROSE shows it.
3. Write back: afterwards, the answer text, the citation list and the quote
   records carry the stored spelling, because the page links a label to its
   evidence by exact equality.

Every guard has a mutation arm. A copy of bot.py with the guard neutralised must
change the outcome of the arm the guard protects. The check count is asserted at
the end: a suite that silently stops running checks reports zero failures.

DOES NOT SOLVE
--------------
A model that writes the stored mixed-case label itself ("NUMBERS_10_End_S01")
passes rule 1 and is never upper-cased. Since F22 its quote is checked (arm
EXACT-STORED-NOT-GILL). But _LAST_SID_RE still reads upper case only, so closing
prose after such a label is not cut (arm EXACT-STORED-PROSE pins that), and
_QUOTE_AFTER_MATCH_RE, the Zone-3 quote exemption, is upper case only too (not
tested here). Widening those two patterns is a separate item.
"""
import os
import sys
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop("GILL_STRUCTURED_ANSWER", None)

import dspy  # noqa: E402
import bot  # noqa: E402
import structured_answer as sa  # noqa: E402

EXPECTED_CHECKS = 35
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


GILL_END = "The glory of the latter day is here spoken of."
END_CHUNK = {"verse_ref": "NUMBERS 10 End", "citation": "[Vol 1, p. 900]", "content": "x",
             "sentence_data": [{"sentence_id": "NUMBERS_10_End_S00", "text": "And so ends the chapter."},
                               {"sentence_id": "NUMBERS_10_End_S01", "text": GILL_END}]}
VERSE_CHUNK = {"verse_ref": "NUMBERS 10 5", "citation": "[Vol 1, p. 899]", "content": "x",
               "sentence_data": [{"sentence_id": "NUMBERS_10_5_S01",
                                  "text": "The camps on the east side went forward."}]}
# Two stored labels sharing one case-blind key: the guard must not choose between them.
TWIN_CHUNK = {"verse_ref": "NUMBERS 10 END", "citation": "[Vol 1, p. 901]", "content": "x",
              "sentence_data": [{"sentence_id": "NUMBERS_10_END_S01", "text": "A twin label."}]}
NOT_GILL = "Zebulun carried the ark of shittim wood across the Jordan at noon."

STORED = "[NUMBERS_10_End_S01]"
UPPER = "[NUMBERS_10_END_S01]"

llm_repair_calls = []


def _no_llm(quote, source):
    llm_repair_calls.append(quote)
    return None


bot._try_repair_quote_llm = _no_llm


def run(answer, cited, chunks, mod=bot):
    mod.answer_deadline.run_bounded = lambda f, label: dspy.Prediction(answer=answer, citations=cited, reasoning="")
    return mod.GroundedGillBot().forward(question="q", context_chunks=chunks, available_books="Numbers")


def failed(p):
    return bool(getattr(p, "verification_failed", False))


def quoted(cite, text=GILL_END):
    return 'Gill writes: "%s" %s' % (text, cite)


# --- the fix, flat path --------------------------------------------------------------------
p = run(quoted(UPPER), [UPPER], [END_CHUNK])
check("END: an upper-cased chapter-end label passes the citation check", not failed(p), p.answer)
check("END: the answer text carries the stored spelling", STORED in p.answer and UPPER not in p.answer, p.answer)
check("END: the citation list carries the stored spelling", p.citations == [STORED], p.citations)
check("END: Gill's quote was checked and credited (no quote failure)", p.quote_failures == [], p.quote_failures)
check("END: raw_answer keeps what the model wrote", p.raw_answer == quoted(UPPER), p.raw_answer)

p = run(quoted(UPPER, NOT_GILL), [UPPER], [END_CHUNK])
nv = [f for f in p.quote_failures if f.get("reason") == "quote_not_verbatim"]
check("NOT-GILL: a quote that is not Gill's is still caught under an END label", len(nv) == 1, p.quote_failures)
check("NOT-GILL: its failure record names the stored spelling (the page's amber pill)",
      [f["sentence_id"] for f in nv] == [STORED], p.quote_failures)

p = run("Gill speaks of the latter day %s" % UPPER, [UPPER], [END_CHUNK])
ng = [f for f in p.quote_failures if f.get("reason") == "no_gill_quote_for_citation"]
check("UNQUOTED: an END label with no Gill quote is flagged, in the stored spelling",
      [f["sentence_id"] for f in ng] == [STORED], p.quote_failures)

p = run("Gill writes: \"%s\" [NUMBERS_10_5_S01, NUMBERS_10_END_S01]" % GILL_END,
        ["[NUMBERS_10_5_S01]", UPPER], [VERSE_CHUNK, END_CHUNK])
check("GROUP: a label inside a group is written back too",
      "[NUMBERS_10_5_S01, NUMBERS_10_End_S01]" in p.answer and not failed(p), p.answer)
check("GROUP: citation list in stored spelling", sorted(p.citations) == sorted(["[NUMBERS_10_5_S01]", STORED]),
      p.citations)

wb = bot._write_back_labels("[NUMBERS_10_END_S012] and [NUMBERS_10_END_S01]", {UPPER: STORED})
check("WHOLE-LABEL: a longer label containing it is left alone",
      wb == "[NUMBERS_10_END_S012] and [NUMBERS_10_End_S01]", wb)

# --- what must still fail -------------------------------------------------------------------
p = run(quoted("[NUMBERS_11_END_S01]"), ["[NUMBERS_11_END_S01]"], [END_CHUNK])
check("ABSENT: a label in no chunk still fails", failed(p) and "NUMBERS_11_END_S01" in str(getattr(p, "missing_citations", "")), p.answer)
p = run(quoted("[NUMBERS_10_end_S01]"), ["[NUMBERS_10_end_S01]"], [END_CHUNK, TWIN_CHUNK])
check("AMBIGUOUS: a key two stored labels share is not guessed between", failed(p), p.answer)

# --- the structured path (prod's ConfigMap sets GILL_STRUCTURED_ANSWER=1) ----------------------
phrase = NS(framing="Gill writes:", gill_quote=GILL_END, scripture_quote=None, sentence_id="NUMBERS_10_End_S01")
ans = NS(phrases=[phrase], refusal=None, zone1_interpretation="", zone3_notes="", reasoning="")
real_generate, real_payload = sa.generate, sa.to_payload
os.environ["GILL_STRUCTURED_ANSWER"] = "1"
sa.generate = lambda **kw: ans
sa.to_payload = lambda a: {"phrases": [1]}
try:
    s = bot.GroundedGillBot().forward(question="q", context_chunks=[END_CHUNK], available_books="Numbers")
finally:
    sa.generate, sa.to_payload = real_generate, real_payload
    os.environ.pop("GILL_STRUCTURED_ANSWER", None)
check("STRUCTURED: the renderer's upper-cased END label passes", not failed(s), s.answer)
check("STRUCTURED: text and citations carry the stored spelling",
      STORED in s.answer and UPPER not in s.answer and s.citations == [STORED], (s.answer, s.citations))
check("STRUCTURED: the quote was verified", s.quote_failures == [], s.quote_failures)

# --- mutation arms: each guard, neutralised in a copy, must change its arm's outcome ----------
SRC = open(os.path.join(HERE, "bot.py"), encoding="utf-8").read()


def mutant(name, find, repl):
    n = SRC.count(find)
    check("%s: mutation target found exactly once" % name, n == 1, n)
    ns = {"__name__": "bot_" + name, "__file__": os.path.join(HERE, "bot.py")}
    exec(compile(SRC.replace(find, repl), "<bot %s>" % name, "exec"), ns)
    ns["_try_repair_quote_llm"] = _no_llm
    return NS(answer_deadline=ns["answer_deadline"], GroundedGillBot=ns["GroundedGillBot"])


# The checker as it was before rc2: no third rule. Also the reference for "unchanged".
m_old = mutant("MUT-NO-CASE-RULE", "            if len(stored) == 1:\n", "            if False:\n")
p = run(quoted(UPPER), [UPPER], [END_CHUNK], m_old)
check("MUT-NO-CASE-RULE: without rule 3 the END label fails, as on 0.3.3 and rc1", failed(p), p.answer)

# Rule 1 behaves exactly as before: identical answer, citations and quote records.
# (Rule 2 changed with F4; arm ZERO-PAD below compares it with the checker before F4.)
for label, ans_text, cited, chunks in [
    ("EXACT-STORED", quoted(STORED), [STORED], [END_CHUNK]),
    ("ORDINARY", quoted("[NUMBERS_10_5_S01]", "The camps on the east side went forward."),
     ["[NUMBERS_10_5_S01]"], [VERSE_CHUNK]),
]:
    new, old = run(ans_text, cited, chunks), run(ans_text, cited, chunks, m_old)
    check("%s: unchanged from the pre-rc2 checker" % label,
          (new.answer, sorted(new.citations), new.quote_failures, new.quote_repairs)
          == (old.answer, sorted(old.citations), old.quote_failures, old.quote_repairs),
          (new.answer, old.answer))

# ZERO-PAD: F4 (test_padded_labels_f4.py). Rule 2 now writes a padded label back as stored,
# so its quote is checked. Against the checker before F4, only the label and the quote record differ.
m_pre_f4 = mutant("MUT-PRE-F4", "                if len(pad_matches) == 1:\n", "                if False:\n")
zp = quoted("[NUMBERS_10_05_S1]", "The camps on the east side went forward.")
new, old = run(zp, ["[NUMBERS_10_05_S1]"], [VERSE_CHUNK]), run(zp, ["[NUMBERS_10_05_S1]"], [VERSE_CHUNK], m_pre_f4)
check("ZERO-PAD: before F4 the padded label's quote was not found (cited_sid_not_in_context)",
      [f.get("reason") for f in old.quote_failures] == ["cited_sid_not_in_context"], old.quote_failures)
check("ZERO-PAD: now only the label's spelling differs from before F4, and the quote verifies",
      new.answer == old.answer.replace("[NUMBERS_10_05_S1]", "[NUMBERS_10_5_S01]") and new.quote_failures == []
      and new.citations == ["[NUMBERS_10_5_S01]"], (new.answer, new.quote_failures, new.citations))

m = mutant("MUT-NO-WRITE-BACK", "        if label_write_back:\n            # Back to the stored spelling",
           "        if False:\n            # Back to the stored spelling")
p = run(quoted(UPPER), [UPPER], [END_CHUNK], m)
check("MUT-NO-WRITE-BACK: the text would keep END", UPPER in p.answer and STORED not in p.answer, p.answer)

m = mutant("MUT-GUESS", "            if len(stored) == 1:\n", "            if len(stored) >= 1:\n")
p = run(quoted("[NUMBERS_10_end_S01]"), ["[NUMBERS_10_end_S01]"], [END_CHUNK, TWIN_CHUNK], m)
check("MUT-GUESS: with >= 1 the ambiguous label would be guessed and pass", not failed(p), p.answer)

m = mutant("MUT-NO-ALIAS", "                chunks_by_sid[verify_label] = chunks_by_sid[stored]\n",
           "                pass\n")
p = run(quoted(UPPER), [UPPER], [END_CHUNK], m)
check("MUT-NO-ALIAS: without the alias Gill's own quote cannot be verified", p.quote_failures != [],
      p.quote_failures)

m = mutant("MUT-WRITE-BACK-FIRST",
           '                {cited: "[" + stored.strip().strip("[]").upper() + "]"\n',
           "                {cited: stored\n")
p = run(quoted(UPPER, NOT_GILL), [UPPER], [END_CHUNK], m)
check("MUT-WRITE-BACK-FIRST: since F22, a mixed-case label during the checks still has its non-Gill quote caught",
      "quote_not_verbatim" in [f.get("reason") for f in p.quote_failures], p.quote_failures)

# What the upper-casing still guards after F22: the trailing-prose cut (_LAST_SID_RE, upper case only).
PROSE = " In short, the camps moved on."
pp = run(quoted(UPPER) + PROSE, [UPPER], [END_CHUNK])
check("TRAILING: closing prose after an upper-cased END label is cut",
      "camps moved on" not in pp.answer and STORED in pp.answer, pp.answer)
pm = run(quoted(UPPER) + PROSE, [UPPER], [END_CHUNK], m)
check("MUT-WRITE-BACK-FIRST-PROSE: written back first, the closing prose would be kept",
      "camps moved on" in pm.answer, pm.answer)
ps = run(quoted(STORED) + PROSE, [STORED], [END_CHUNK])
check("EXACT-STORED-PROSE: closing prose after the stored spelling is not cut (Does NOT solve)",
      "camps moved on" in ps.answer, ps.answer)
pn = run(quoted(STORED, NOT_GILL), [STORED], [END_CHUNK])
check("EXACT-STORED-NOT-GILL: since F22, an invented quote under the stored spelling is caught",
      "quote_not_verbatim" in [f.get("reason") for f in pn.quote_failures], pn.quote_failures)

print("model repair calls stubbed: %d (no network call is made)" % len(llm_repair_calls))
print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d. A suite that silently stops "
          "running checks reports zero failures." % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
