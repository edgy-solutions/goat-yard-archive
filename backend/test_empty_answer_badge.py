"""No "Verified Source" over an answer that quotes nothing (0.4.0, prod report B1).

Run: python test_empty_answer_badge.py   (from backend/; offline)

The empty-retrieval exit returned verified=True, so the page showed
"Verified Source" over "No relevant commentary found." Nothing was quoted, so
nothing was verified.

main.py cannot be imported here (it pulls in Weaviate and DSPy), so the rule is
read from main.py's syntax tree, as in test_trace_identity.py. Comments and
strings cannot satisfy or break these checks. App.tsx is read as text: the
badge must turn on the evidence, before it turns on `verified`.

Each check is a function of the source, so the mutation arms feed it a copy
with the old behaviour put back and assert it now FAILS. The check count is
asserted at the end.
"""
import ast
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MAIN = io.open(os.path.join(HERE, "main.py"), encoding="utf-8").read()
APP = io.open(os.path.join(ROOT, "frontend", "src", "App.tsx"), encoding="utf-8").read()

EXPECTED_CHECKS = 8
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


def responses(src):
    """Every SearchResponse(...) call in the source, as {keyword: node}."""
    out = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "SearchResponse":
            out.append({kw.arg: kw.value for kw in n.keywords if kw.arg})
    return out


def is_const(node, value):
    return isinstance(node, ast.Constant) and node.value is value


def is_empty_list(node):
    return isinstance(node, ast.List) and not node.elts


def literal_true_verified(src):
    """The SearchResponse calls that state verified=True outright."""
    return [r for r in responses(src) if is_const(r.get("verified"), True)]


def quoteless_calls_claiming_verified(src):
    """Calls with no evidence and no citation whose verified is anything but False."""
    return [r for r in responses(src)
            if is_empty_list(r.get("evidence")) and is_empty_list(r.get("citations"))
            and not is_const(r.get("verified"), False)]


def empty_exit(src):
    """The empty-retrieval exit: the call whose answer names "No commentary on"."""
    hits = [r for r in responses(src)
            if any(isinstance(c, ast.Constant) and isinstance(c.value, str) and "No commentary on" in c.value
                   for c in ast.walk(r.get("answer", ast.Constant(None))))]
    return hits[0] if len(hits) == 1 else None


def badge_turns_on_evidence_first(app):
    i_evid = app.find("(response.evidence?.length ?? 0) === 0 ? (")
    i_ver = app.find("{response.verified ? (")
    i_badge = app.find("Verified Source")
    nested = app.find(") : response.verified ? (")
    return i_evid != -1 and i_ver == -1 and nested != -1 and i_evid < nested < i_badge


# --- main.py ------------------------------------------------------------------------------
check("main.py has SearchResponse calls to read (a probe that finds none passes on nothing)",
      len(responses(MAIN)) >= 3, len(responses(MAIN)))
check("no SearchResponse states verified=True outright; it is only ever computed",
      not literal_true_verified(MAIN), len(literal_true_verified(MAIN)))
check("every answer with no evidence and no citation says verified=False",
      not quoteless_calls_claiming_verified(MAIN), len(quoteless_calls_claiming_verified(MAIN)))
ex = empty_exit(MAIN)
check("the empty-retrieval exit is found, and marks itself refused (no citation)",
      ex is not None and is_const(ex.get("refused"), True), ex and ast.dump(ex.get("refused", ast.Constant(None))))

# --- App.tsx ------------------------------------------------------------------------------
check("the page draws no badge of verification when there is no evidence",
      badge_turns_on_evidence_first(APP))
check("the neutral pill names what happened", "No Passage Quoted" in APP)

# --- mutation arms ------------------------------------------------------------------------
OLD_EXIT = "            verified=False,\n            refused=True,\n            range_verses_without_commentary"
assert MAIN.count(OLD_EXIT) == 1, "the empty exit is not uniquely locatable in main.py"
mut = MAIN.replace(OLD_EXIT, "            verified=True,\n            range_verses_without_commentary")
check("MUT-EXIT: with verified=True put back, both main.py checks fail",
      literal_true_verified(mut) and quoteless_calls_claiming_verified(mut))
# The badge guard as each base writes it: the evidence-only guard, or F3's guard, which also names
# answer_unavailable and unsupported_query. Exactly one of them must be in App.tsx, once.
GUARDS = ["{(response.evidence?.length ?? 0) === 0 ? (",
          "{response.answer_unavailable || response.unsupported_query || (response.evidence?.length ?? 0) === 0 ? ("]
_found = [g for g in GUARDS if APP.count(g) == 1]
assert len(_found) == 1 and sum(APP.count(g) for g in GUARDS) == 1, \
    "the badge guard is not uniquely locatable in App.tsx"
OLD_APP = _found[0]
mut_app = APP.replace(OLD_APP, "{false ? (")
check("MUT-BADGE: with the evidence guard removed, the page check fails",
      not badge_turns_on_evidence_first(mut_app))

print()
print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("EXPECTED %d checks, ran %d: a check that did not run is not a pass." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
