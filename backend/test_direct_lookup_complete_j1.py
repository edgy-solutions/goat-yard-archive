"""Born-test for J1: a direct verse lookup must read every chunk of the range.

    python -B -I backend/test_direct_lookup_complete_j1.py [gill_search.py [main.py]]

The optional paths name the files under test (used to run mutants held in a
scratch folder). fetch_direct_all is obtained by ast-extracting the function
from gill_search.py and exec'ing it, so no network, no .env and no package
import is needed. main.py is never imported, only parsed.
"""
import ast
import asyncio
import os
import sys
import types

EXPECTED_CHECKS = 18

_HERE = os.path.dirname(os.path.abspath(__file__))
GILL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(_HERE, "gill_search.py")
MAIN = sys.argv[2] if len(sys.argv) > 2 else os.path.join(_HERE, "main.py")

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


# ---- load fetch_direct_all by ast extraction ----
fn_node = find_func(gill_tree, "fetch_direct_all")
ns = {}
if fn_node is not None:
    mod = ast.Module(body=[fn_node], type_ignores=[])
    exec(compile(mod, GILL, "exec"), ns)
fetch_direct_all = ns.get("fetch_direct_all")


class FakeQuery:
    def __init__(self, items):
        self.items = items
        self.calls = 0

    async def fetch_objects(self, filters=None, limit=None, offset=0, **kw):
        self.calls += 1
        return types.SimpleNamespace(objects=self.items[offset:offset + limit])


def run(items, page_size, max_objects):
    q = FakeQuery(items)
    objs, complete = asyncio.run(
        fetch_direct_all(q, "F", page_size, max_objects, return_properties=["x"]))
    return q, objs, complete


# 14 verses x 2 chunks
items = ["v%d_c%d" % (v, c) for v in range(1, 15) for c in (1, 2)]
q, objs, complete = run(items, 14, 2000)
check("28 objects all returned at page size 14", len(objs) == 28)
check("28 objects: complete True", complete is True)
check("28 objects: no duplicates", len(set(objs)) == len(objs))
check("28 objects: order preserved", objs == items)

# exactly page_size objects
q, objs, complete = run(items[:14], 14, 2000)
check("exactly page_size objects: complete True", complete is True)
check("exactly page_size objects: extra empty-page call (2 calls)", q.calls == 2)
check("exactly page_size objects: 14 returned", len(objs) == 14)

# zero objects
q, objs, complete = run([], 14, 2000)
check("0 objects: ([], True)", (objs, complete) == ([], True))

# over the ceiling
many = ["o%d" % i for i in range(250)]
q, objs, complete = run(many, 14, 100)
check("over ceiling: trimmed to max_objects", len(objs) == 100 and objs == many[:100])
check("over ceiling: complete False", complete is False)

# page_size 0
raised = False
try:
    run(items, 0, 2000)
except ValueError:
    raised = True
check("page_size 0 raises ValueError", raised)

# ---- source checks ----
const_ok = False
for node in gill_tree.body:
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "DIRECT_LOOKUP_MAX_OBJECTS":
                const_ok = isinstance(node.value, ast.Constant) and node.value.value == 2000
check("DIRECT_LOOKUP_MAX_OBJECTS == 2000 at module level", const_ok)

sg = find_func(gill_tree, "search_gill")
calls = [n for n in ast.walk(sg)] if sg is not None else []
calls = [n for n in calls if isinstance(n, ast.Call)]
check("search_gill calls fetch_direct_all",
      any(call_name(c) == "fetch_direct_all" for c in calls))


def limit_is_direct_limit(c):
    for kw in c.keywords:
        if kw.arg == "limit" and isinstance(kw.value, ast.Name) and kw.value.id == "direct_limit":
            return True
    return False


check("search_gill no longer fetches with limit=direct_limit",
      not any(call_name(c) == "fetch_objects" and limit_is_direct_limit(c) for c in calls))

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

guard_if = None
for node in ast.walk(main_tree):
    if isinstance(node, ast.If):
        t = ast.dump(node.test)
        if "direct_lookup_complete" in t:
            guard_if = node
            break
use_line = None
for c in main_calls:
    for kw in c.keywords:
        if kw.arg == "range_verses_without_commentary":
            if use_line is None or c.lineno < use_line:
                use_line = c.lineno
check("main.py direct_lookup_complete guard precedes range_verses_without_commentary use",
      guard_if is not None and use_line is not None and guard_if.lineno < use_line)
sets_empty = False
if guard_if is not None:
    for st in guard_if.body:
        if (isinstance(st, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "_missing_range_refs" for t in st.targets)
                and isinstance(st.value, ast.List) and not st.value.elts):
            sets_empty = True
check("main.py guard sets _missing_range_refs to []", sets_empty)

print("checks=%d failures=%d expected=%d" % (checks, failures, EXPECTED_CHECKS))
sys.exit(0 if (failures == 0 and checks == EXPECTED_CHECKS) else 1)
