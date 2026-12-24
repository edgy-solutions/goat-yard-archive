"""Born-test for J1: a direct verse lookup must read every chunk of the range.

    python -B -I backend/test_direct_lookup_complete_j1.py [gill_search.py [main.py]]

The optional paths name the files under test (used to run mutants held in a
scratch folder). fetch_direct_all (gill_search.py) and claimable_missing_refs
(main.py) are obtained by ast-extracting the function and exec'ing it, so no
network, no .env and no package import is needed. main.py is never imported,
only parsed.

What is behaviour and what is shape:
  * fetch_direct_all: driven with a fake query (behaviour).
  * claimable_missing_refs: exec'd and called (behaviour).
  * search_gill's recording of the flag is an AST check, not a driven run:
    search_gill needs a live GillSearchEngine (Weaviate client, embeddings,
    .env), and stubbing all of that would test the stub. The check pins that
    the recorded value is the very Name bound from fetch_direct_all's second
    return value, which is what a "records True instead" mutant breaks.
"""
import ast
import asyncio
import os
import sys
import types

EXPECTED_CHECKS = 45

_HERE = os.path.dirname(os.path.abspath(__file__))
GILL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(_HERE, "gill_search.py")
MAIN = sys.argv[2] if len(sys.argv) > 2 else os.path.join(_HERE, "main.py")

CALL_CAP = 1000

failures = 0
checks = 0


def check(name, ok):
    global failures, checks
    checks += 1
    if not ok:
        failures += 1
    print("%s  %s" % ("PASS" if ok else "FAIL", name))


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


gill_src = read(GILL)
main_src = read(MAIN)
gill_tree = ast.parse(gill_src)
main_tree = ast.parse(main_src)


def find_func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) and node.name == name:
            return node
    return None


def call_name(call):
    f = call.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def load(tree, path, name):
    node = find_func(tree, name)
    ns = {}
    if node is not None:
        mod = ast.Module(body=[node], type_ignores=[])
        exec(compile(mod, path, "exec"), ns)
    return ns.get(name)


fetch_direct_all = load(gill_tree, GILL, "fetch_direct_all")
claimable_missing_refs = load(main_tree, MAIN, "claimable_missing_refs")


class FakeQuery:
    """Honours limit and offset only. Raises after CALL_CAP calls so a
    looping mutant FAILS instead of hanging."""

    def __init__(self, items):
        self.items = items
        self.calls = []

    async def fetch_objects(self, filters=None, limit=None, offset=0, **kw):
        self.calls.append((limit, offset))
        if len(self.calls) > CALL_CAP:
            raise RuntimeError("call cap %d exceeded: looping" % CALL_CAP)
        return types.SimpleNamespace(objects=self.items[offset:offset + limit])


def obj(name):
    return types.SimpleNamespace(uuid="u-" + name, name=name)


def run(items, page_size, max_objects):
    """Returns (query, objects, complete); objects is None on any error."""
    q = FakeQuery(items)
    try:
        objs, complete = asyncio.run(
            fetch_direct_all(q, "F", page_size, max_objects, return_properties=["x"]))
    except Exception as exc:
        print("  (run raised %s: %s)" % (type(exc).__name__, exc))
        return q, None, None
    return q, objs, complete


def names(objs):
    return None if objs is None else [o.name for o in objs]


# 14 verses x 2 chunks
items = [obj("v%d_c%d" % (v, c)) for v in range(1, 15) for c in (1, 2)]
want = names(items)
q, objs, complete = run(items, 14, 2000)
check("28 objects all returned at page size 14", objs is not None and len(objs) == 28)
check("28 objects: complete True", complete is True)
check("28 objects: no duplicates", objs is not None and len(set(names(objs))) == len(objs))
check("28 objects: order preserved", names(objs) == want)

# exactly page_size objects
q, objs, complete = run(items[:14], 14, 2000)
check("exactly page_size objects: complete True", complete is True)
check("exactly page_size objects: extra empty-page call (2 calls)", len(q.calls) == 2)
check("exactly page_size objects: 14 returned", objs is not None and len(objs) == 14)

# zero objects
q, objs, complete = run([], 14, 2000)
check("0 objects: ([], True)", (objs, complete) == ([], True))

# over the ceiling, page size does not divide it
many = [obj("o%d" % i) for i in range(250)]
q, objs, complete = run(many, 14, 100)
check("over ceiling: trimmed to max_objects",
      objs is not None and len(objs) == 100 and names(objs) == names(many)[:100])
check("over ceiling: complete False", complete is False)

# N1: ceiling boundary
exact = [obj("e%d" % i) for i in range(100)]
q, objs, complete = run(exact, 10, 100)
check("total == max_objects, page divides it: complete True", complete is True)
check("total == max_objects: all 100 returned, in order",
      objs is not None and names(objs) == names(exact))
check("total == max_objects: probe made (limit=1, offset=max_objects)",
      (1, 100) in q.calls)
check("total == max_objects: probe is the last call", q.calls[-1:] == [(1, 100)])

plus = [obj("p%d" % i) for i in range(101)]
q, objs, complete = run(plus, 10, 100)
check("total == max_objects+1: complete False", complete is False)
check("total == max_objects+1: exactly max_objects returned",
      objs is not None and names(objs) == names(plus)[:100])
check("total == max_objects+1: probe made", (1, 100) in q.calls)

q, objs, complete = run(exact, 14, 100)
check("total == max_objects, page does not divide it: complete True", complete is True)
check("total == max_objects, page does not divide it: 100 returned",
      objs is not None and len(objs) == 100)

# A short last page that carries the count past the ceiling: 7 full pages of 14
# (98), then a short page of 5 (103); 100 are returned, so not complete.
over_short = [obj("s%d" % i) for i in range(103)]
q, objs, complete = run(over_short, 14, 100)
check("short last page past the ceiling: complete False", complete is False)
check("short last page past the ceiling: first 100 returned",
      objs is not None and names(objs) == names(over_short)[:100])

q, objs, complete = run(items[:20], 10, 100)
check("total below ceiling: no probe at offset max_objects",
      all(off != 100 for _, off in q.calls) and complete is True)

# N2: repeated objects across pages are dropped, first kept
rep = [obj("a"), obj("b"), obj("c"), obj("b"), obj("d"), obj("a")]
q, objs, complete = run(rep, 3, 100)
check("repeats across pages dropped, first kept, order kept",
      names(objs) == ["a", "b", "c", "d"])
check("repeats across pages: complete True", complete is True)

# page_size 0 (a looping mutant hits the call cap and so fails here)
raised = False
try:
    asyncio.run(fetch_direct_all(FakeQuery(items), "F", 0, 2000))
except ValueError:
    raised = True
except Exception:
    raised = False
check("page_size 0 raises ValueError", raised)

# the call cap itself: a never-short fake must end in an error, not a hang
class Endless:
    def __init__(self):
        self.calls = 0

    async def fetch_objects(self, filters=None, limit=None, offset=0, **kw):
        self.calls += 1
        if self.calls > CALL_CAP:
            raise RuntimeError("call cap")
        return types.SimpleNamespace(objects=[obj("x%d" % (offset + i)) for i in range(limit)])


ended = None
try:
    ended = asyncio.run(fetch_direct_all(Endless(), "F", 10, 2000))
except RuntimeError:
    ended = "cap"
check("endless source stops at the ceiling (complete False), not the call cap",
      ended is not None and ended != "cap" and ended[1] is False and len(ended[0]) == 2000)

# ---- claimable_missing_refs (exec'd from main.py) ----
check("main.py defines claimable_missing_refs", claimable_missing_refs is not None)
if claimable_missing_refs is not None:
    f = claimable_missing_refs
    order = ["Gen 1:1", "Gen 1:2", "Gen 1:3"]
    check("guard: complete True -> missing listed in order",
          f(order, {"Gen 1:2"}, True) == ["Gen 1:1", "Gen 1:3"])
    check("guard: complete False -> []", f(order, {"Gen 1:2"}, False) == [])
    check("guard: complete None (key not set) -> missing listed",
          f(order, {"Gen 1:2"}, None) == ["Gen 1:1", "Gen 1:3"])
    check("guard: all returned -> []", f(order, set(order), True) == [])
    check("guard: none returned, complete True -> all, in order",
          f(order, set(), True) == order)
    check("guard: complete 0 (falsy, not False) -> missing listed",
          f(order, set(), 0) == order)
else:
    for n in range(6):
        check("guard behaviour %d (function missing)" % n, False)

# ---- source checks: gill_search.py ----
const_ok = False
for node in gill_tree.body:
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "DIRECT_LOOKUP_MAX_OBJECTS":
                const_ok = isinstance(node.value, ast.Constant) and node.value.value == 2000
check("DIRECT_LOOKUP_MAX_OBJECTS == 2000 at module level", const_ok)

sg = find_func(gill_tree, "search_gill")
sg_nodes = list(ast.walk(sg)) if sg is not None else []
calls = [n for n in sg_nodes if isinstance(n, ast.Call)]
check("search_gill calls fetch_direct_all",
      any(call_name(c) == "fetch_direct_all" for c in calls))


def limit_is_direct_limit(c):
    for kw in c.keywords:
        if kw.arg == "limit" and isinstance(kw.value, ast.Name) and kw.value.id == "direct_limit":
            return True
    return False


check("search_gill no longer fetches with limit=direct_limit",
      not any(call_name(c) == "fetch_objects" and limit_is_direct_limit(c) for c in calls))

# the flag fetch_direct_all returned is the flag recorded
flag_name = None
for n in sg_nodes:
    if (isinstance(n, ast.Assign) and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Tuple) and len(n.targets[0].elts) == 2
            and isinstance(n.value, ast.Await) and isinstance(n.value.value, ast.Call)
            and call_name(n.value.value) == "fetch_direct_all"
            and isinstance(n.targets[0].elts[1], ast.Name)):
        flag_name = n.targets[0].elts[1].id


def is_flag_store(n):
    return (isinstance(n, ast.Assign) and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Subscript)
            and isinstance(n.targets[0].value, ast.Name)
            and n.targets[0].value.id == "_debug_capture"
            and isinstance(n.targets[0].slice, ast.Constant)
            and n.targets[0].slice.value == "direct_lookup_complete")


stores = [n for n in sg_nodes if is_flag_store(n)]
check("search_gill binds fetch_direct_all's second return value to a Name",
      flag_name is not None)
check("search_gill: the direct branch records exactly that Name",
      flag_name is not None and any(
          isinstance(s.value, ast.Name) and s.value.id == flag_name for s in stores))
check("search_gill: only the hybrid branch records a constant, and it is True",
      sum(1 for s in stores if isinstance(s.value, ast.Constant)) == 1
      and all(s.value.value is True for s in stores if isinstance(s.value, ast.Constant)))
check("search_gill: exactly two places record direct_lookup_complete", len(stores) == 2)

# ---- source checks: main.py ----
main_calls = [n for n in ast.walk(main_tree) if isinstance(n, ast.Call)]
sg_calls = [c for c in main_calls if call_name(c) == "search_gill"]
dbg = []
for c in sg_calls:
    for kw in c.keywords:
        if kw.arg == "_debug_capture":
            dbg.append(kw.value)
check("main.py search_gill call passes retrieval_debug unconditionally",
      len(dbg) >= 1 and all(isinstance(v, ast.Name) and v.id == "retrieval_debug" for v in dbg))
check("main.py _debug_capture argument is not under a stages_capture condition",
      len(dbg) >= 1 and not any(isinstance(v, ast.IfExp) for v in dbg))


def is_flag_get(a):
    return (isinstance(a, ast.Call) and isinstance(a.func, ast.Attribute)
            and a.func.attr == "get" and isinstance(a.func.value, ast.Name)
            and a.func.value.id == "retrieval_debug"
            and len(a.args) == 2
            and isinstance(a.args[0], ast.Constant) and a.args[0].value == "direct_lookup_complete"
            and isinstance(a.args[1], ast.Constant) and a.args[1].value is True)


cm_calls = [c for c in main_calls if call_name(c) == "claimable_missing_refs"]
check("main.py calls claimable_missing_refs with retrieval_debug.get('direct_lookup_complete', True)",
      len(cm_calls) == 1 and len(cm_calls[0].args) == 3 and is_flag_get(cm_calls[0].args[2]))

assigned = False
for n in ast.walk(main_tree):
    if (isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "_missing_range_refs" for t in n.targets)
            and isinstance(n.value, ast.Call) and call_name(n.value) == "claimable_missing_refs"):
        assigned = True
check("main.py assigns _missing_range_refs from claimable_missing_refs", assigned)

use_line = None
for c in main_calls:
    for kw in c.keywords:
        if kw.arg == "range_verses_without_commentary":
            if use_line is None or c.lineno < use_line:
                use_line = c.lineno
check("main.py guard call precedes range_verses_without_commentary use",
      len(cm_calls) == 1 and use_line is not None and cm_calls[0].lineno < use_line)

print("checks=%d failures=%d expected=%d" % (checks, failures, EXPECTED_CHECKS))
sys.exit(0 if (failures == 0 and checks == EXPECTED_CHECKS) else 1)
