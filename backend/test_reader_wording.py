"""Plainer wording for a refusal and for a failed citation check (0.4.0).

Run: python test_reader_wording.py   (from backend/; offline, no model call)

Prod report, ruling 20261221h item 2:
- A4: when a cited label was not among the passages found, the reader saw
  "Verification Failed: Cited sources not found in context. Missing: [LABEL]".
  The reader now sees bot.CITATION_CHECK_FAILED. The labels go to the log and to
  Prediction.missing_citations. main.py marks the answer unverified from
  Prediction.verification_failed, never from the text.
- B6 fault 2: the flat refusal asked whether the reader was "looking for
  something not in the library" even when the book was in it. The one sentence
  is structured_answer.FLAT_REFUSAL_TEMPLATE; bot.py's fallback uses it, and the
  flat path maps the prompt's fixed sentence to it.

The flat path's prompt is NOT changed: it still tells the model to reply with
the old sentence (a prompt edit needs a before-and-after comparison). Check 4
asserts that, so the mapping is not a probe that misses.

Behaviour is tested through GroundedGillBot.forward with the model call
replaced, as in test_chapter_end_labels.py. Each guard has a mutation arm, and
the check count is asserted at the end.
"""
import ast
import inspect
import io
import os
import sys
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
os.environ.pop("GILL_STRUCTURED_ANSWER", None)

import dspy  # noqa: E402
import bot  # noqa: E402
import structured_answer as sa  # noqa: E402

EXPECTED_CHECKS = 16
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


BOOKS = "Genesis, Numbers"
TEMPLATE = sa.FLAT_REFUSAL_TEMPLATE.format(available_books=BOOKS)
OLD_SENTENCE = ("I regret that the provided extracts from the Doctor's writings do not appear to "
                "address this specific inquiry. Could it be that you are looking for something not "
                "in the library (%s)?" % BOOKS)
CHUNK = {"verse_ref": "NUMBERS 10 5", "citation": "[Vol 1, p. 899]", "content": "x",
         "sentence_data": [{"sentence_id": "NUMBERS_10_5_S01",
                            "text": "The camps on the east side went forward."}]}
ABSENT = "[GENESIS_1_1_S01]"

bot._try_repair_quote_llm = lambda quote, source: None
SRC = io.open(os.path.join(HERE, "bot.py"), encoding="utf-8").read()


def run(answer, cited, mod=bot):
    mod.answer_deadline.run_bounded = lambda f, label: dspy.Prediction(answer=answer, citations=cited, reasoning="")
    return mod.GroundedGillBot().forward(question="q", context_chunks=[CHUNK], available_books=BOOKS)


def mutant(name, find, repl):
    n = SRC.count(find)
    check("%s: mutation target found exactly once" % name, n == 1, n)
    ns = {"__name__": "bot_" + name, "__file__": os.path.join(HERE, "bot.py")}
    exec(compile(SRC.replace(find, repl), "<bot %s>" % name, "exec"), ns)
    ns["_try_repair_quote_llm"] = lambda quote, source: None
    return NS(answer_deadline=ns["answer_deadline"], GroundedGillBot=ns["GroundedGillBot"])


def run_eval_markers():
    tree = ast.parse(io.open(os.path.join(ROOT, "evals", "run_eval.py"), encoding="utf-8").read())
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "REFUSAL_MARKERS" for t in n.targets):
            return ast.literal_eval(n.value)
    return ()


def string_constants(src):
    return [n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


# --- the sentences ---------------------------------------------------------------------------
check("the refusal makes no claim about the library",
      "not in the library" not in TEMPLATE and "regret" not in TEMPLATE.lower(), TEMPLATE)
check("the refusal names the books the library holds", BOOKS in TEMPLATE, TEMPLATE)
markers = run_eval_markers()
check("evals/run_eval.py's markers recognise the new refusal (and the markers were found)",
      len(markers) >= 2 and any(m in TEMPLATE.lower() for m in markers), markers)
check("the flat prompt still asks for the old sentence, so the mapping has something to map",
      sa.PROMPT_FLAT_REFUSAL_MARK in inspect.getsource(bot.GillSignature))
check("the reader's citation-failure sentence carries no label and no 'Verification Failed'",
      "_S" not in bot.CITATION_CHECK_FAILED and "Verification Failed" not in bot.CITATION_CHECK_FAILED)

# --- behaviour through forward() -------------------------------------------------------------
p = run(OLD_SENTENCE, [])
check("flat path: the prompt's fixed refusal is shown in the reader's wording", p.answer == TEMPLATE, p.answer)
p = run("The indexed corpus does not contain a discussion of this subject.", [])
check("flat path: any other refusal passes through unchanged",
      p.answer == "The indexed corpus does not contain a discussion of this subject.", p.answer)
p = run('He said "' + "x" * 60 + '" and so on.', [])
check("fallback: an uncited verbatim-style quote degrades to the same sentence", p.answer == TEMPLATE, p.answer)
p = run('Gill writes: "The camps on the east side went forward." ' + ABSENT, [ABSENT])
check("a label not in context: the reader's sentence, flagged, labels kept aside",
      p.answer == bot.CITATION_CHECK_FAILED and getattr(p, "verification_failed", False) is True
      and ABSENT.strip("[]") in str(getattr(p, "missing_citations", "")), (p.answer, getattr(p, "missing_citations", None)))
p = run('Gill writes: "The camps on the east side went forward." [NUMBERS_10_5_S01]', ["[NUMBERS_10_5_S01]"])
check("a label in context is not flagged", not getattr(p, "verification_failed", False), p.answer)

# --- main.py reads the flag, not the text ----------------------------------------------------
MAIN = io.open(os.path.join(HERE, "main.py"), encoding="utf-8").read()
check("main.py keys on no 'Verification Failed' text",
      not [s for s in string_constants(MAIN) if "Verification Failed" in s])
check("main.py reads Prediction.verification_failed",
      any(isinstance(n, ast.Call) and getattr(n.func, "id", None) == "getattr" and len(n.args) >= 2
          and isinstance(n.args[1], ast.Constant) and n.args[1].value == "verification_failed"
          for n in ast.walk(ast.parse(MAIN))))

# --- mutation arms ---------------------------------------------------------------------------
m = mutant("MUT-NO-MAP", "            if structured_answer.PROMPT_FLAT_REFUSAL_MARK in pred.answer:\n",
           "            if False:\n")
p = run(OLD_SENTENCE, [], m)
check("MUT-NO-MAP: without the mapping the old sentence reaches the reader", p.answer == OLD_SENTENCE, p.answer)
m = mutant("MUT-NO-FLAG", "                 verification_failed=True,\n", "")
p = run('Gill writes: "The camps on the east side went forward." ' + ABSENT, [ABSENT], m)
check("MUT-NO-FLAG: without the flag the failure is not marked", not getattr(p, "verification_failed", False))

print()
print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("EXPECTED %d checks, ran %d: a check that did not run is not a pass." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
