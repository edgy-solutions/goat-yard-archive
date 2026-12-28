"""F24: clean_text must close up a line-end hyphen ("after-\\nwards" -> "after-wards")
instead of storing "after- wards". The hyphen is kept; the spelling is not chosen.

Plain script (no pytest). Does NOT import ingest.py. It parses the source with ast
and execs only close_line_end_hyphens and the clean_text method into one namespace.

Run:  <venv python> -B -I test_ingest_hyphen_join_f24.py [path-to-ingest.py]
"""
import ast
import logging
import os
import re
import sys
import textwrap
from typing import List, Dict, Any, Tuple, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "ingest.py")
EXPECTED_CHECKS = 24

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


def load(path):
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    tree = ast.parse(src)
    ns = {"re": re, "logging": logging, "List": List, "Dict": Dict,
          "Any": Any, "Tuple": Tuple, "Optional": Optional}
    funcs = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "close_line_end_hyphens":
            funcs.setdefault("close_line_end_hyphens", []).append(node)
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in ("_LINE_END_HYPHEN_RE", "_MARK_LABEL"):
                    funcs.setdefault(t.id, []).append(node)  # F47: clean_text reads _MARK_LABEL
        if isinstance(node, ast.ClassDef) and node.name == "GillIngestionEngine":
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name == "clean_text":
                    funcs.setdefault("clean_text", []).append(sub)
    if len(funcs.get("clean_text", [])) != 1:
        print("FAIL: clean_text not found exactly once")
        sys.exit(1)
    if len(funcs.get("close_line_end_hyphens", [])) > 1:
        print("FAIL: close_line_end_hyphens defined twice")
        sys.exit(1)
    for name in ("_MARK_LABEL", "_LINE_END_HYPHEN_RE", "close_line_end_hyphens"):
        for node in funcs.get(name, []):
            seg = ast.get_source_segment(src, node)
            exec(compile(seg, f"<{name}>", "exec"), ns)
    node = funcs["clean_text"][0]
    seg = ast.get_source_segment(src, node)
    first, _, rest = seg.partition("\n")
    code = textwrap.dedent(" " * node.col_offset + first + "\n" + rest)
    exec(compile(code, "<clean_text>", "exec"), ns)
    return ns


ns = load(SRC_PATH)
clean = lambda t: ns["clean_text"](None, t)
close = ns.get("close_line_end_hyphens")


def close_checked(text, want_text, want_places, label):
    if close is None:
        check("close_line_end_hyphens missing", (want_text, want_places), label)
        return
    check(close(text), (want_text, want_places), label)


# --- the fault: the function and clean_text close the hyphen up
close_checked("after-\nwards", "after-wards", ["after-wards"], "func plain")
close_checked("after-\r\nwards", "after-wards", ["after-wards"], "func CRLF")
close_checked("after-  \n\n  wards", "after-wards", ["after-wards"], "func blank lines")
close_checked("a Beth-\nShemesh b", "a Beth-Shemesh b", ["Beth-Shemesh"], "func upper-case second word")
close_checked("one-\ntwo and three- \t\nfour", "one-two and three-four",
              ["one-two", "three-four"], "func two places")

check(clean("after-\nwards"), "after-wards", "clean plain")
check(clean("after-\r\nwards"), "after-wards", "clean CRLF")
check(clean("after-  \n\n  wards"), "after-wards", "clean blank lines")
check(clean("Beth-\nShemesh"), "Beth-Shemesh", "clean upper-case second word")
check(clean("after-\n[^1]: a note\nwards"), "after-wards", "clean footnote definition between")

# --- must NOT touch: clean_text equals the unfixed clean_text (literals worked from the old regex)
check(clean("word -\nnext"), "word - next", "keep: space before hyphen")
check(clean("x--\ny"), "x-- y", "keep: two hyphens")
check(clean("x–\ny"), "x– y", "keep: en dash")
check(clean("well-known"), "well-known", "keep: no line break")
check(clean("pre-\n12 x"), "pre- 12 x", "keep: digit after break")
check(clean("pre-\n(x"), "pre-\n(x", "keep: punctuation after break")
check(clean("dis-\nVer. 1. Text"), "dis- Ver. 1. Text", "keep: verse heading after break")
check(clean("word-\nVER. 5. Text"), "word- VER. 5. Text", "keep: upper-case verse heading after break")
check(clean("word-\nverse 5 Text"), "word- verse 5 Text", "keep: lower-case verse heading after break")
check(clean("The first line ends here\nand goes on. Next\n\nsentence stays."),
      "The first line ends here and goes on. Next sentence stays.", "keep: paragraph with no hyphen")

# the function itself leaves those untouched (only when it exists)
untouched = ["word -\nnext", "x--\ny", "x–\ny", "well-known", "pre-\n12 x", "pre-\n(x", "dis-\nVerse 2. Text"]
want = [(t, []) for t in untouched]
got = [close(t) for t in untouched] if close is not None else "close_line_end_hyphens missing"
check(got, want, "func leaves the keep cases untouched")

# the rest of clean_text is unchanged around a closed place
check(clean("so after-\nwards and\nmore\n\n\n\nnext"), "so after-wards and more next", "clean mixed with step 3")
check(clean("Text.\n[^1]: note\n\nTail"), "Text.\n\nTail", "clean footnote removal unchanged")
check(clean("end.\nVer. 5."), "end.", "clean trailing verse header unchanged")

finish()
