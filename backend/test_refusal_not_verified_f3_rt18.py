"""A refusal is never verified (read-through 18, F3; 0.4.0).

Run: python test_refusal_not_verified_f3_rt18.py   (from backend/; offline)

The bot passes an answer with no citation through with citations=[] and no quote failures, so main.py's
`verified = not quote_failures` was True for it, and the page showed "Verified Source" over a refusal.
The early exits already return verified=False ("Nothing was quoted, so nothing is verified").

main.py cannot be imported here (it pulls in Weaviate, DSPy and fastapi), so, as in
test_empty_answer_badge.py, it is read from its syntax tree. Beyond that file, the realised statements
are RUN: the statements of the answer path that assign `verified`, `answer_sids` and `refused` are lifted
out of main.py by ast and exec'd over invented inputs, so a check sees what the code computes, not what a
string says. The regex is lifted from main.py the same way. Invented English only.

Each check is a function of the source, so the mutation arms feed it a copy with the old behaviour put
back and assert it now FAILS. The check count is asserted at the end.
"""
import ast
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = io.open(os.path.join(HERE, "main.py"), encoding="utf-8").read()

EXPECTED_CHECKS = 14
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


def is_const(node, value):
    return isinstance(node, ast.Constant) and node.value is value


def assigns_to(node, name):
    return isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)


def module_regex_source(src):
    """The two module-level assignments that define _SID_IN_ANSWER_RE, as code."""
    tree = ast.parse(src)
    keep = [n for n in tree.body if assigns_to(n, "_SID_LABEL") or assigns_to(n, "_SID_IN_ANSWER_RE")]
    mod = ast.Module(body=keep, type_ignores=[])
    return compile(ast.fix_missing_locations(mod), "main.py:regex", "exec")


def is_verified_step(n):
    """A statement the answer path uses to settle `verified`, `answer_sids` or `refused`."""
    if assigns_to(n, "verified") or assigns_to(n, "answer_sids") or assigns_to(n, "refused"):
        return True
    # `if refused: verified = False` (any test that names `refused`, body only assigns `verified`)
    return (isinstance(n, ast.If) and not n.orelse and all(assigns_to(b, "verified") for b in n.body)
            and any(isinstance(x, ast.Name) and x.id == "refused" for x in ast.walk(n.test)))


def answer_block(src):
    """The statement list holding `verified = ...` and `refused = ...` for the bot's answer; its steps."""
    found = []
    for n in ast.walk(ast.parse(src)):
        body = getattr(n, "body", None)
        if isinstance(body, list) and any(assigns_to(b, "refused") for b in body) \
                and any(assigns_to(b, "verified") for b in body):
            found.append([b for b in body if is_verified_step(b)])
    return found[0] if len(found) == 1 else None


def run_answer_path(src, answer, quote_failures):
    """Run main.py's own statements over an invented bot answer; returns (verified, refused) or None."""
    steps = answer_block(src)
    if not steps:
        return None
    ns = {"re": __import__("re")}
    exec(module_regex_source(src), ns)
    ns.update(pred=type("Pred", (), {"answer": answer})(), quote_failures=quote_failures)
    code = compile(ast.fix_missing_locations(ast.Module(body=steps, type_ignores=[])), "main.py:answer", "exec")
    exec(code, ns)
    return ns["verified"], ns["refused"]


def responses(src):
    out = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "SearchResponse":
            out.append({kw.arg: kw.value for kw in n.keywords if kw.arg})
    return out


def early_refusal_exits(src):
    """SearchResponse calls that state refused=True outright (the early exits)."""
    return [r for r in responses(src) if is_const(r.get("refused"), True)]


def timeout_verified_false(src):
    """The `except asyncio.TimeoutError` handler(s), each as: does it set verified = False outright."""
    out = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.ExceptHandler) and isinstance(n.type, ast.Attribute) \
                and n.type.attr == "TimeoutError":
            out.append(any(assigns_to(b, "verified") and is_const(b.value, False) for b in n.body))
    return out


def final_response_reads_verified(src):
    """The one SearchResponse that passes the computed `verified` through by name."""
    return [r for r in responses(src)
            if isinstance(r.get("verified"), ast.Name) and r["verified"].id == "verified"]


CITED = "The steward kept the keys [ABC_1_S01] and locked the gate."
REFUSAL = "The commentary offers nothing on that question."
FAIL = [{"sentence_id": "[ABC_1_S01]", "reason": "not found"}]

# --- the probe can see what it probes ------------------------------------------------------
check("the answer block is found in main.py (a probe that finds none passes on nothing)",
      answer_block(MAIN) is not None and len(answer_block(MAIN)) >= 3,
      answer_block(MAIN) and len(answer_block(MAIN)))
check("the regex lifted from main.py reads a cited answer and not a refusal",
      run_answer_path(MAIN, CITED, []) is not None and run_answer_path(MAIN, CITED, [])[1] is False
      and run_answer_path(MAIN, REFUSAL, [])[1] is True)

# --- a-c: behaviour of main.py's own statements ---------------------------------------------
r = run_answer_path(MAIN, REFUSAL, [])
check("a. bot refusal with no failures -> verified False",
      r is not None and r[0] is False, r)
check("a. bot refusal with no failures -> refused True", r is not None and r[1] is True, r)
r = run_answer_path(MAIN, CITED, [])
check("b. cited answer, no failures -> verified True", r is not None and r[0] is True, r)
check("b. cited answer, no failures -> refused False", r is not None and r[1] is False, r)
r = run_answer_path(MAIN, CITED, FAIL)
check("c. cited answer with a quote failure -> verified False", r is not None and r[0] is False, r)
r = run_answer_path(MAIN, REFUSAL, FAIL)
check("a2. refusal that also has a failure -> verified False", r is not None and r[0] is False, r)

# --- d, e: the exits that already agreed; the final response still reads the computed value --
early = early_refusal_exits(MAIN)
check("d. the early refusal exits (found, at least two) all state verified=False",
      len(early) >= 2 and all(is_const(e.get("verified"), False) for e in early), len(early))
tf = timeout_verified_false(MAIN)
check("e. the timeout handler is found and sets verified = False",
      len(tf) == 1 and tf[0] is True, tf)
check("the final SearchResponse passes the computed verified through by name (once)",
      len(final_response_reads_verified(MAIN)) == 1, len(final_response_reads_verified(MAIN)))

# --- mutation arms ------------------------------------------------------------------------
NEW_IF = "                    if refused:\n                        verified = False\n"
OLD_LINE = "                    verified = not quote_failures\n"
assert MAIN.count(NEW_IF) == 1 and MAIN.count(OLD_LINE) == 1, "the fix lines are not uniquely locatable"

mut_old = MAIN.replace(NEW_IF, "")  # the old behaviour: verified = not quote_failures, nothing after
r = run_answer_path(mut_old, REFUSAL, [])
check("MUT-OLD: with `verified = not quote_failures` alone, the refusal check (a) fails",
      r is not None and r[0] is True, r)

mut_ign = MAIN.replace(NEW_IF, "").replace(OLD_LINE, "                    verified = True\n").replace(
    "                    refused = len(answer_sids) == 0\n",
    "                    refused = len(answer_sids) == 0\n                    verified = not refused\n")
r_cited_fail = run_answer_path(mut_ign, CITED, FAIL)
check("MUT-NOT-REFUSED: with verified = not refused (failures ignored), check (c) fails",
      r_cited_fail is not None and r_cited_fail[0] is True, r_cited_fail)

mut_early = MAIN.replace(NEW_IF, "").replace(
    OLD_LINE, "                    refused = False\n                    verified = not quote_failures and not refused\n")
r = run_answer_path(mut_early, REFUSAL, [])
check("MUT-BEFORE: with verified computed from refused BEFORE it is set, check (a) fails",
      r is not None and r[0] is True, r)

print()
print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("EXPECTED %d checks, ran %d: a check that did not run is not a pass." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
