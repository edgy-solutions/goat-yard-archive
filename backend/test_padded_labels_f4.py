"""F4: a zero-padded label is written back as stored, so its quote is checked (0.4.0).

Run: python test_padded_labels_f4.py   (from backend/; offline, no model call)

THE FAULT
---------
Ingest stores sentence labels with a two-digit sentence number and no padding in
chapter or verse: NUMBERS_10_5_S01. A model may write NUMBERS_10_5_S1 or
NUMBERS_10_05_S01. The citation check's rule 2 (zero-padding tolerance) accepted
such a label but left it as written. The quote checks look a label up by exact
spelling, so they reported "cited_sid_not_in_context": a correct verbatim quote
of Gill showed as unverified, and the page, which links a label to its evidence
by exact equality, linked the marker to nothing (register F4,
test_answer_path_faults.py).

THE FIX
-------
A label rule 2 accepts is rewritten to the stored spelling when exactly ONE
stored label has the same padding-free key, case kept. It joins the rewrites of
rule 3 (chapter-end labels without regard to case), so it gets the same three
steps: upper-case spelling and a context alias while the quote checks run, then
the stored spelling written back in the answer text, the citation list and the
quote records.

Every guard has a mutation arm: a copy of bot.py with the guard neutralised must
change the outcome of the arm the guard protects. The check count is asserted at
the end: a suite that silently stops running checks reports zero failures.

DOES NOT SOLVE
--------------
If two stored labels in the context share one padding-free key (for example
NUMBERS_10_5_S1 and NUMBERS_10_5_S01), nothing is guessed: the label is accepted
as before and left as written, so its quote still reports
"cited_sid_not_in_context". Ingest's label rule (two-digit sentence number) does
not make such pairs; arm PAD-AMBIGUOUS pins the behaviour if one ever appears.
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

EXPECTED_CHECKS = 32
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


T5 = "The camps on the east side went forward."
GILL_END = "The glory of the latter day is here spoken of."
NOT_GILL = "Zebulun carried the ark of shittim wood across the Jordan at noon."
VERSE_CHUNK = {"verse_ref": "NUMBERS 10 5", "citation": "[Vol 1, p. 899]", "content": "x",
               "sentence_data": [{"sentence_id": "NUMBERS_10_5_S01", "text": T5}]}
END_CHUNK = {"verse_ref": "NUMBERS 10 End", "citation": "[Vol 1, p. 900]", "content": "x",
             "sentence_data": [{"sentence_id": "NUMBERS_10_End_S01", "text": GILL_END}]}
# A second stored label with the same padding-free key: the guard must not choose.
PAD_TWIN_CHUNK = {"verse_ref": "NUMBERS 10 5", "citation": "[Vol 1, p. 898]", "content": "x",
                  "sentence_data": [{"sentence_id": "NUMBERS_10_5_S1", "text": "A twin label."}]}

STORED = "[NUMBERS_10_5_S01]"
STORED_END = "[NUMBERS_10_End_S01]"
PADDED = ["[NUMBERS_10_5_S1]", "[NUMBERS_10_05_S01]", "[NUMBERS_10_05_S1]"]

llm_repair_calls = []


def _no_llm(quote, source):
    llm_repair_calls.append(quote)
    return None


bot._try_repair_quote_llm = _no_llm


def run(answer, cited, chunks, mod=bot):
    mod.answer_deadline.run_bounded = lambda f, label: dspy.Prediction(answer=answer, citations=cited, reasoning="")
    return mod.GroundedGillBot().forward(question="q", context_chunks=chunks, available_books="Numbers")


def failed(p):
    # The citation check's refusal. On this base it is the "Verification Failed: ..." text; #30 (62a0b5e)
    # replaces that text with bot.CITATION_CHECK_FAILED. Either base is judged by its own sentence.
    plain = getattr(bot, "CITATION_CHECK_FAILED", None)
    return p.answer == plain if plain else p.answer.startswith("Verification Failed")


def quoted(cite, text=T5):
    return 'Gill writes: "%s" %s' % (text, cite)


def reasons(p):
    return [f.get("reason") for f in p.quote_failures]


# --- the fix, flat path ----------------------------------------------------------------------
for cited in PADDED:
    p = run(quoted(cited), [cited], [VERSE_CHUNK])
    check("PAD %s: passes the citation check" % cited, not failed(p), p.answer)
    check("PAD %s: Gill's verbatim quote verifies" % cited, p.quote_failures == [], p.quote_failures)
    check("PAD %s: the answer carries the stored label, not the padded one" % cited,
          STORED in p.answer and cited not in p.answer, p.answer)
    check("PAD %s: the citation list carries the stored label" % cited, p.citations == [STORED], p.citations)

p = run(quoted(PADDED[0]), [PADDED[0]], [VERSE_CHUNK])
check("RAW: raw_answer keeps what the model wrote", p.raw_answer == quoted(PADDED[0]), p.raw_answer)

p = run(quoted(PADDED[1], NOT_GILL), [PADDED[1]], [VERSE_CHUNK])
nv = [f for f in p.quote_failures if f.get("reason") == "quote_not_verbatim"]
check("NOT-GILL: a quote that is not Gill's is still caught under a padded label", len(nv) == 1, p.quote_failures)
check("NOT-GILL: its failure record names the stored label", [f["sentence_id"] for f in nv] == [STORED],
      p.quote_failures)

p = run("Gill speaks of the camps %s" % PADDED[2], [PADDED[2]], [VERSE_CHUNK])
ng = [f for f in p.quote_failures if f.get("reason") == "no_gill_quote_for_citation"]
check("UNQUOTED: a padded label with no Gill quote is flagged, under the stored label",
      [f["sentence_id"] for f in ng] == [STORED], p.quote_failures)

p = run('Gill writes: "%s" [NUMBERS_10_05_S1, NUMBERS_10_END_S01]' % T5,
        ["[NUMBERS_10_05_S1]", "[NUMBERS_10_END_S01]"], [VERSE_CHUNK, END_CHUNK])
check("GROUP: a padded label inside a group is written back, beside a chapter-end label",
      "[NUMBERS_10_5_S01, NUMBERS_10_End_S01]" in p.answer and not failed(p), p.answer)
check("GROUP: citation list in stored spelling", sorted(p.citations) == sorted([STORED, STORED_END]), p.citations)

for cited in ["[NUMBERS_10_End_S1]", "[NUMBERS_10_END_S1]"]:
    p = run(quoted(cited, GILL_END), [cited], [END_CHUNK])
    check("END-PAD %s: written back as %s and the quote verifies" % (cited, STORED_END),
          STORED_END in p.answer and cited not in p.answer and p.quote_failures == [] and p.citations == [STORED_END],
          (p.answer, p.citations, p.quote_failures))

# --- what must stay as it was ----------------------------------------------------------------
p = run(quoted(STORED), [STORED], [VERSE_CHUNK])
check("EXACT: the stored label is passed untouched and its quote verifies",
      p.answer == quoted(STORED) and p.quote_failures == [] and p.citations == [STORED],
      (p.answer, p.quote_failures))
p = run(quoted("[NUMBERS_11_05_S1]"), ["[NUMBERS_11_05_S1]"], [VERSE_CHUNK])
check("ABSENT: a padded label in no chunk still fails", failed(p), p.answer)

p = run(quoted(PADDED[2]), [PADDED[2]], [VERSE_CHUNK, PAD_TWIN_CHUNK])
check("PAD-AMBIGUOUS: two stored labels share the key; the label is accepted and left as written",
      not failed(p) and PADDED[2] in p.answer and STORED not in p.answer and "[NUMBERS_10_5_S1]" not in p.answer,
      p.answer)
check("PAD-AMBIGUOUS: its quote reports cited_sid_not_in_context, as before the fix",
      reasons(p) == ["cited_sid_not_in_context"], p.quote_failures)

# --- the structured path (prod's ConfigMap sets GILL_STRUCTURED_ANSWER=1) ---------------------
phrase = NS(framing="Gill writes:", gill_quote=T5, scripture_quote=None, sentence_id="NUMBERS_10_05_S1")
ans = NS(phrases=[phrase], refusal=None, zone1_interpretation="", zone3_notes="", reasoning="")
real_generate, real_payload = sa.generate, sa.to_payload
os.environ["GILL_STRUCTURED_ANSWER"] = "1"
sa.generate = lambda **kw: ans
sa.to_payload = lambda a: {"phrases": [1]}
try:
    s = bot.GroundedGillBot().forward(question="q", context_chunks=[VERSE_CHUNK], available_books="Numbers")
finally:
    sa.generate, sa.to_payload = real_generate, real_payload
    os.environ.pop("GILL_STRUCTURED_ANSWER", None)
check("STRUCTURED: a padded label from the renderer carries the stored label",
      STORED in s.answer and "NUMBERS_10_05_S1" not in s.answer and s.citations == [STORED], (s.answer, s.citations))
check("STRUCTURED: the quote was verified", s.quote_failures == [] and not failed(s), s.quote_failures)

# --- mutation arms: each guard, neutralised in a copy, must change its arm's outcome ----------
SRC = open(os.path.join(HERE, "bot.py"), encoding="utf-8").read()


def mutant(name, find, repl):
    n = SRC.count(find)
    check("%s: mutation target found exactly once" % name, n == 1, n)
    ns = {"__name__": "bot_" + name, "__file__": os.path.join(HERE, "bot.py")}
    exec(compile(SRC.replace(find, repl), "<bot %s>" % name, "exec"), ns)
    ns["_try_repair_quote_llm"] = _no_llm
    return NS(answer_deadline=ns["answer_deadline"], GroundedGillBot=ns["GroundedGillBot"])


m = mutant("MUT-NO-PAD-REWRITE", "                if len(pad_matches) == 1:\n", "                if False:\n")
p = run(quoted(PADDED[0]), [PADDED[0]], [VERSE_CHUNK], m)
check("MUT-NO-PAD-REWRITE: without the rewrite, F4 returns: the quote is not found and the label stays padded",
      reasons(p) == ["cited_sid_not_in_context"] and PADDED[0] in p.answer and STORED not in p.answer,
      (p.answer, p.quote_failures))

m = mutant("MUT-PAD-GUESS", "                if len(pad_matches) == 1:\n", "                if len(pad_matches) >= 1:\n")
p = run(quoted(PADDED[2]), [PADDED[2]], [VERSE_CHUNK, PAD_TWIN_CHUNK], m)
check("MUT-PAD-GUESS: with >= 1 the ambiguous label would be guessed and rewritten",
      PADDED[2] not in p.answer, p.answer)

m = mutant("MUT-PAD-KEY-CASE-BLIND",
           "            stored_by_pad_key.setdefault(normalize_id_for_cmp(v), []).append(v)\n",
           "            stored_by_pad_key.setdefault(normalize_id_for_cmp(v).upper(), []).append(v)\n")
p = run(quoted("[NUMBERS_10_End_S1]", GILL_END), ["[NUMBERS_10_End_S1]"], [END_CHUNK], m)
check("MUT-PAD-KEY-CASE-BLIND: keyed in upper case, the mixed-case padded END label finds nothing",
      STORED_END not in p.answer, p.answer)

print("model repair calls stubbed: %d (no network call is made)" % len(llm_repair_calls))
print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d. A suite that silently stops "
          "running checks reports zero failures." % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
