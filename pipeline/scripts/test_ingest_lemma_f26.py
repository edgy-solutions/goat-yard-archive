"""F26: the verse heading's lemma must not be cut inside a footnote mark [^N].

Plain script (no pytest). Does NOT import ingest.py (it needs packages and
generated code). The source is parsed with ast and only split_lemma is
compiled, into a namespace holding re, logging and the typing names.
Functions are called with plain arguments.

Intended change: the old code cut the lemma at the first "]" even when that
"]" closed a footnote mark, so "He went up[^2]] That is" gave the lemma
"He went up[^2]" and a stored text starting with "]". That is the one change.
A first line whose only "]" belongs to a mark ("He said[^1] unto them") is
still cut at that mark, exactly as before: that case is left as it was.
Every string with no mark gives exactly what the old regex gave.

Run:  .venv/bin/python -B -I pipeline/scripts/test_ingest_lemma_f26.py [path/to/ingest.py]
"""
import ast
import logging
import os
import re
import sys
import typing

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "ingest.py")
FUNCS = ("split_lemma",)
EXPECTED_CHECKS = 14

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


def die(reason):
    print(f"FAIL: {reason}")
    sys.exit(1)


src = open(SRC_PATH, encoding="utf-8").read()
tree = ast.parse(src)
ns = {"re": re, "logging": logging, "List": typing.List, "Dict": typing.Dict,
      "Any": typing.Any, "Tuple": typing.Tuple, "Optional": typing.Optional}
# F47: split_lemma reads the mark-label fragment defined at module level
for _node in tree.body:
    if isinstance(_node, ast.Assign) and len(_node.targets) == 1 and getattr(_node.targets[0], "id", "") == "_MARK_LABEL":
        exec(compile(ast.get_source_segment(src, _node), "<_MARK_LABEL>", "exec"), ns)
for name in FUNCS:
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    if len(nodes) != 1:
        die(f"{name} defined {len(nodes)} times at module level, want 1")
    exec(compile(ast.get_source_segment(src, nodes[0]), f"<{name}>", "exec"), ns)
split_lemma = ns["split_lemma"]

# --- the fault: a footnote mark before the heading's own closing bracket ---
check(split_lemma("Ver. 9. He went up[^2]] That is, he rose."),
      ("Ver. 9. He went up[^2]]", "That is, he rose."), "mark before closing bracket")
check(split_lemma("Ver. 1. A[^1] and B[^12]] Then C."),
      ("Ver. 1. A[^1] and B[^12]]", "Then C."), "two marks before closing bracket")
check(split_lemma("Ver. 2. He went up] That[^1] is"),
      ("Ver. 2. He went up]", "That[^1] is"), "mark after the bracket: cut at first bracket")
check(split_lemma("He said[^1] unto them"),
      ("He said[^1]", "unto them"), "only a mark's bracket: old cut kept")
check(split_lemma("He said[^1]\nunto] them"),
      ("He said[^1]", "unto] them"), "mark on line one, bracket on line two: old cut kept")

# --- unchanged: expected strings are what the old regex ^(.*?\])\s* gave ---
check(split_lemma("[Mat 5:1] And he said ] Then"),
      ("[Mat 5:1]", "And he said ] Then"), "old docstring example")
check(split_lemma("Plain heading] body text here"),
      ("Plain heading]", "body text here"), "plain heading")
check(split_lemma("first line\nsecond] line"),
      ("", "first line\nsecond] line"), "bracket only on second line")
check(split_lemma(""), ("", ""), "empty text")
check(split_lemma("Ver. 3. Lo, he came]\n\nNext para."),
      ("Ver. 3. Lo, he came]", "Next para."), "whitespace incl. newlines after bracket dropped")
check(split_lemma("No bracket at all"), ("", "No bracket at all"), "no bracket")
check(split_lemma("a] b] c"), ("a]", "b] c"), "second bracket stays in rest")
# F47: a lowercase letter such as x is now a mark, so this test's old input [^x] is replaced by [^X] (not a label)
check(split_lemma("[^X] odd] t"), ("[^X]", "odd] t"), "caret with an upper-case letter is not a mark")

# --- process_sentences must use split_lemma (source-level witness) ---
cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "GillIngestionEngine"]
uses = False
if len(cls) == 1:
    for m in cls[0].body:
        if isinstance(m, ast.FunctionDef) and m.name == "process_sentences":
            uses = any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                       and c.func.id == "split_lemma" for c in ast.walk(m))
check(uses, True, "process_sentences calls split_lemma")

print(f"checks {checks}, failures {failures}")
if checks != EXPECTED_CHECKS:
    print(f"FAIL: check count {checks}, want {EXPECTED_CHECKS}")
    sys.exit(1)
sys.exit(1 if failures else 0)
