"""F28: a stored verse chunk must not share its uuid with another chunk that has the same
verse label (other page, other volume, or a second record on the same page).

Plain script (no pytest). Does NOT import ingest.py. It parses the source with ast and
execs only chunk_uuid_key into one namespace, and reads the source text of the method
process_page (never runs it).

Run:  <venv python> -B -I test_ingest_chunk_identity_f28.py [path-to-ingest.py]
"""
import ast
import json
import logging
import os
import re
import sys
import uuid
from typing import List, Dict, Any, Tuple, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "ingest.py")
EXPECTED_CHECKS = 16

checks = 0
failures = 0


def check(got, want, label):
    global checks, failures
    checks += 1
    if got == want:
        print(f"PASS {label}")
    else:
        failures += 1
        print(f"FAIL {label}: got {got!r} want {want!r}")


def finish():
    print(f"checks {checks}, failures {failures}")
    ok = failures == 0 and checks == EXPECTED_CHECKS
    if checks != EXPECTED_CHECKS:
        print(f"FAIL check count: got {checks} want {EXPECTED_CHECKS}")
    sys.exit(0 if ok else 1)


def uuid5_like_weaviate(identifier, namespace=""):
    # Logic copied from weaviate.util.generate_uuid5 (weaviate client, util.py):
    # str(uuid.uuid5(uuid.NAMESPACE_DNS, str(namespace) + str(identifier)))
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, str(namespace) + str(identifier)))


def load(path):
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    tree = ast.parse(src)
    ns = {"re": re, "logging": logging, "json": json, "List": List, "Dict": Dict,
          "Any": Any, "Tuple": Tuple, "Optional": Optional}
    key_nodes = []
    process_nodes = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "chunk_uuid_key":
            key_nodes.append(node)
        if isinstance(node, ast.ClassDef) and node.name == "GillIngestionEngine":
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name == "process_page":
                    process_nodes.append(sub)
    if len(process_nodes) != 1:
        print("FAIL: process_page not found exactly once")
        sys.exit(1)
    if len(key_nodes) > 1:
        print("FAIL: chunk_uuid_key defined twice")
        sys.exit(1)
    for node in key_nodes:
        exec(compile(ast.get_source_segment(src, node), "<chunk_uuid_key>", "exec"), ns)
    process_src = ast.get_source_segment(src, process_nodes[0])
    return ns, process_src, process_nodes[0]


NESTED_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ListComp,
                 ast.SetComp, ast.DictComp, ast.GeneratorExp)


def walk_same_scope(nodes):
    """Yield every node under nodes, not entering nested functions or comprehensions."""
    stack = list(nodes)
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, NESTED_SCOPES):
            continue
        stack.extend(ast.iter_child_nodes(node))


def stored_names(target):
    return {n.id for n in ast.walk(target) if isinstance(n, ast.Name)}


def names_assigned(nodes):
    """Names bound by any statement under nodes (same scope)."""
    out = set()
    for node in walk_same_scope(nodes):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                out |= stored_names(t)
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            out |= stored_names(node.target)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            out |= stored_names(node.target)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    out |= stored_names(item.optional_vars)
        elif isinstance(node, ast.NamedExpr):
            out |= stored_names(node.target)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            out.add(node.name)
    return out


def uuid_index_facts(process_node):
    """For the loop `for <i>, alignment in enumerate(alignments)` that holds the insert:
    returns (loop_found, index_is_loop_target, assigned_in_body)."""
    for loop in ast.walk(process_node):
        if not isinstance(loop, ast.For):
            continue
        if not (isinstance(loop.target, ast.Tuple) and len(loop.target.elts) == 2
                and all(isinstance(e, ast.Name) for e in loop.target.elts)
                and loop.target.elts[1].id == "alignment"):
            continue
        it = loop.iter
        if not (isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "enumerate"
                and len(it.args) == 1 and isinstance(it.args[0], ast.Name) and it.args[0].id == "alignments"):
            continue
        target_name = loop.target.elts[0].id
        for node in ast.walk(ast.Module(body=loop.body, type_ignores=[])):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "generate_uuid5" and node.args
                    and isinstance(node.args[0], ast.Call) and isinstance(node.args[0].func, ast.Name)
                    and node.args[0].func.id == "chunk_uuid_key" and len(node.args[0].args) == 4):
                index_arg = node.args[0].args[3]
                is_target = isinstance(index_arg, ast.Name) and index_arg.id == target_name
                assigned = target_name in names_assigned(loop.body)
                return True, is_target, assigned
    return False, False, False


ns, process_src, process_node = load(SRC_PATH)
key = ns.get("chunk_uuid_key")


def k(*args):
    if key is None:
        return "chunk_uuid_key missing"
    return key(*args)


def u(*args):
    if key is None:
        return "chunk_uuid_key missing"
    return uuid5_like_weaviate(key(*args))


REF = "Gen 1:1"

# a) different identities give different keys
check(k(REF, 1, 10, 0) != k(REF, 1, 11, 0), True, "a1 different pages, same ref: keys differ")
check(k(REF, 1, 10, 2) != k(REF, 1, 10, 5), True, "a2 same page, index 2 vs 5, same ref: keys differ")
check(k(REF, 1, 10, 0) != k(REF, 2, 10, 0), True, "a3 different volumes, same page and ref: keys differ")

# b) same inputs twice give equal keys
check(k(REF, 1, 10, 2) == k(REF, 1, 10, 2) and key is not None, True, "b same four inputs twice: keys equal")

# c) JSON-serialisable, exactly four names
sample = k(REF, 1, 10, 2)
try:
    json.dumps(sample)
    serialisable = True
except Exception:
    serialisable = False
check(serialisable, True, "c1 key is JSON-serialisable")
check(sorted(sample) if isinstance(sample, dict) else sample,
      ["index", "page_number", "verse_ref", "volume"], "c2 key has exactly the four names")

# d) process_page source
check('generate_uuid5(chunk_uuid_key(verse_ref, volume, page_num, i))' in process_src, True,
      "d1 process_page uses chunk_uuid_key for the uuid")
check('generate_uuid5({"verse_ref": verse_ref})' in process_src, False,
      "d2 process_page no longer uses the verse_ref-only uuid")
loop_found, index_is_target, index_assigned = uuid_index_facts(process_node)
check(loop_found, True, "d3 the uuid call sits in `for <i>, alignment in enumerate(alignments)`")
check(index_is_target, True, "d4 the uuid index argument is a Name that is that loop's target")
check(index_assigned, False, "d5 no statement in the loop body assigns the loop index name")

# e) real uuid strings
check(u(REF, 1, 10, 0) != u(REF, 1, 11, 0), True, "e1 uuid differs across pages")
check(u(REF, 1, 10, 2) != u(REF, 1, 10, 5), True, "e2 uuid differs across indexes on one page")
check(u(REF, 1, 10, 0) != u(REF, 2, 10, 0), True, "e3 uuid differs across volumes")
check(u(REF, 1, 10, 2) == u(REF, 1, 10, 2) and key is not None, True, "e4 uuid equal on a retry")

# f) the replace path warns
check("already existed and was replaced" in process_src, True, "f replace path logs a warning")

finish()
