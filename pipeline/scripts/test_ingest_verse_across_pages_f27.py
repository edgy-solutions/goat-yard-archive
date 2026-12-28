"""F27: a verse that runs over more than two pages must keep its text in ingest.

plan_continuation walks the pages after page P. With max_pages=1 it must give the
same result as the old single-page loop; with the default it follows a verse over
whole-page continuations until the next verse starts. The wiring that process_page
needs (continuation_page_numbers, continuation_scan_entries, split_text_by_pages,
footnotes_across_pages) lives in module-level functions and is tested here.

Plain script (no pytest). Does NOT import ingest.py. It parses the source with ast
and execs only the module-level F27 functions and the methods find_phrase_index,
slice_verse_text and extract_footnotes into one namespace, together with every
top-level function or re.compile constant those refer to (followed by name, so a
helper another fix adds, such as F25's page_footnote_blocks, comes along). Any
other top-level name they refer to stops the test. process_page is only parsed,
never run.

Run:  <venv python> -B -I test_ingest_verse_across_pages_f27.py [path-to-ingest.py]
"""
import ast
import json
import logging
import os
import re
import sys
import textwrap
import types
from typing import List, Dict, Any, Tuple, Optional

from rapidfuzz import fuzz

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "ingest.py")
EXPECTED_CHECKS = 63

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


MODULE_ITEMS = ("MAX_CONTINUATION_PAGES", "plan_continuation", "split_text_by_pages",
                "continuation_scan_entries", "continuation_page_numbers", "footnotes_across_pages")
METHODS = ("find_phrase_index", "slice_verse_text", "extract_footnotes")


def _names_used(node):
    """Names the node reads from outside itself: loads, less its own parameters,
    locals and nested function names (a name declared global stays a read)."""
    loads, local, declared_global = set(), set(), set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            (loads if isinstance(n.ctx, ast.Load) else local).add(n.id)
        elif isinstance(n, ast.arg):
            local.add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n is not node:
            local.add(n.name)
        elif isinstance(n, ast.Global):
            declared_global.update(n.names)
    return loads - (local - declared_global)


def _safe_assign(node):
    """A top-level assignment the loader may run: a literal or re.compile(...)."""
    v = node.value
    if isinstance(v, ast.Constant):
        return True
    return (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute)
            and isinstance(v.func.value, ast.Name) and v.func.value.id == "re"
            and v.func.attr == "compile")


def helper_nodes(tree, start_nodes, ns, skip):
    """Top-level definitions the start nodes need, followed by name, in source order.

    Functions and safe assignments are returned. An imported or otherwise
    defined top-level name that is used but not already in ns stops the test,
    so a missing helper fails here by name and not later as a NameError."""
    top = {}
    imported = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            top.setdefault(node.name, []).append(node)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            top.setdefault(node.targets[0].id, []).append(node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                imported.add((a.asname or a.name).split(".")[0])
        elif (isinstance(node, ast.ClassDef) and node.name == "NoteLabelRefused" and not node.decorator_list
              and [getattr(b, "id", None) for b in node.bases] == ["ValueError"]):
            top.setdefault(node.name, []).append(node)  # F47: a plain exception class, safe to run
        elif isinstance(node, ast.ClassDef):
            imported.add(node.name)
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.For, ast.With)) and not (
                isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            for n in ast.walk(node):
                if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
                    imported.add(n.id)
    wanted = set()
    for node in start_nodes:
        wanted |= _names_used(node)
    out = {}
    seen = set()
    while wanted:
        name = wanted.pop()
        if name in seen or name in skip or name in ns:
            continue
        seen.add(name)
        if name in top:
            nodes = top[name]
            if len(nodes) != 1:
                print(f"FAIL: helper {name} defined {len(nodes)} times, want exactly once")
                sys.exit(1)
            node = nodes[0]
            if isinstance(node, ast.Assign) and not _safe_assign(node):
                print(f"FAIL: helper {name} is a top-level assignment the test will not run")
                sys.exit(1)
            out[name] = node
            wanted |= _names_used(node)
        elif name in imported:
            print(f"FAIL: {name} is imported or bound at module level in a form the test will not run, and the loaded code uses it; add it to the test namespace")
            sys.exit(1)
    return sorted(out.items(), key=lambda kv: kv[1].lineno)


def load(path):
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    tree = ast.parse(src)
    ns = {"re": re, "logging": logging, "json": json, "fuzz": fuzz,
          "List": List, "Dict": Dict, "Any": Any, "Tuple": Tuple, "Optional": Optional}
    found = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in MODULE_ITEMS:
            found.setdefault(node.name, []).append(node)
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "MAX_CONTINUATION_PAGES":
                    found.setdefault("MAX_CONTINUATION_PAGES", []).append(node)
        if isinstance(node, ast.ClassDef) and node.name == "GillIngestionEngine":
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name in METHODS + ("process_page",):
                    found.setdefault(sub.name, []).append(sub)
    for name in MODULE_ITEMS + METHODS + ("process_page",):
        count = len(found.get(name, []))
        if count != 1:
            print(f"FAIL: {name} found {count} times in {path}, want exactly once")
            sys.exit(1)
    starts = [found[name][0] for name in MODULE_ITEMS + METHODS]
    helpers = helper_nodes(tree, starts, ns, set(MODULE_ITEMS) | set(METHODS) | {"self"})
    ns["__helpers_loaded__"] = [name for name, _ in helpers]
    for name, node in helpers:
        exec(compile(ast.get_source_segment(src, node), f"<{name}>", "exec"), ns)
    for name in MODULE_ITEMS:
        seg = ast.get_source_segment(src, found[name][0])
        exec(compile(seg, f"<{name}>", "exec"), ns)
    for name in METHODS:
        node = found[name][0]
        seg = ast.get_source_segment(src, node)
        first, _, rest = seg.partition("\n")
        code = textwrap.dedent(" " * node.col_offset + first + "\n" + rest)
        exec(compile(code, f"<{name}>", "exec"), ns)
    return ns, src, found["process_page"][0]


ns, SRC, process_node = load(SRC_PATH)
print("loader: helpers pulled in by name:", ", ".join(ns["__helpers_loaded__"]) or "none")
plan_continuation = ns["plan_continuation"]
split_text_by_pages = ns["split_text_by_pages"]
continuation_scan_entries = ns["continuation_scan_entries"]
continuation_page_numbers = ns["continuation_page_numbers"]
footnotes_across_pages = ns["footnotes_across_pages"]


def reference_loop(verse_ref, next_alignments, stop_phrase, end_fallback):
    """Copy of the loop body in process_page at origin/release-0.4.0 (a617c64)."""
    next_page_boxes = None
    for next_align in next_alignments:
        if next_align.get("verse_ref") == verse_ref:
             # Found continuation!
             nb = next_align.get("boxes") or next_align.get("highlight_box")
             if nb:
                 if isinstance(nb, list) and len(nb) > 0 and isinstance(nb[0], list):
                      # Already list of lists?
                      next_page_boxes = nb
                 elif isinstance(nb, dict):
                      next_page_boxes = [nb]
                 elif isinstance(nb, list):
                      next_page_boxes = nb

             if next_align.get("end_phrase"):
                 end_fallback = next_align.get("end_phrase")
                 logging.info(f"  extended end_fallback for {verse_ref} to next page")

        if next_align.get("verse_ref") != verse_ref and not stop_phrase:
            stop_phrase = next_align.get("start_phrase")
    return next_page_boxes, stop_phrase, end_fallback


def via_plan(verse_ref, pages, own_end, **kw):
    """Run plan_continuation the way process_page uses it; return the same triple."""
    plan = plan_continuation(verse_ref, lambda n: pages.get(n, []), **kw)
    stop = plan["stop_phrase"] if plan["stop_phrase"] else None
    end = plan["end_fallback"] if plan["end_fallback"] is not None else own_end
    boxes = plan["pages"][0][1] if plan["pages"] else None
    return (boxes, stop, end), plan


REF = "Book 3:3"
NEXT = "Book 3:4"
BOX = [[1, 2, 3, 4]]


def rec(ref, start, end, **extra):
    d = {"verse_ref": ref, "start_phrase": start, "end_phrase": end}
    d.update(extra)
    return d


# a) one-page cases
one_page_cases = {
    "no continuation": {},
    "continuation then next verse": {1: [
        rec(REF, "rest one two", "rest end words", boxes=BOX),
        rec(NEXT, "next verse start", "next end")]},
    "next verse only": {1: [rec(NEXT, "next verse start", "next end", boxes=BOX)]},
    "whole page continuation, P+2 empty (dict box)": {1: [
        rec(REF, "whole page start", "whole page end", highlight_box={"x": 1})]},
}
for label, pages in one_page_cases.items():
    want = reference_loop(REF, pages.get(1, []), None, "own end")
    got1, _ = via_plan(REF, pages, "own end", max_pages=1)
    check(got1, want, f"a) max_pages=1 equals old loop: {label}")
    gotd, _ = via_plan(REF, pages, "own end")
    check(gotd, want, f"a) default equals old loop: {label}")

# b) A2
pages_b = {
    1: [rec(REF, "mid one", "mid end", boxes=BOX)],
    2: [rec(REF, "spill one", "spill end", boxes=BOX), rec(NEXT, "verse four start", "verse four end")],
}
_, plan_b = via_plan(REF, pages_b, "own end")
check([n for n, _b in plan_b["pages"]], [1, 2], "b) A2 pages are 1 and 2")
check(plan_b["stop_phrase"], "verse four start", "b) A2 stop phrase from P+2")
check(plan_b["last_n"], 2, "b) A2 last_n is 2")
check(plan_b["truncated"], False, "b) A2 is not truncated")
old_b = reference_loop(REF, pages_b[1], None, "own end")
check(old_b[1], None, "b) A2 old loop has no stop phrase (the fault)")

# c) A3
pages_c = {
    1: [rec(REF, "mid one", "mid end", boxes=BOX)],
    2: [rec(REF, "mid two", "mid two end", boxes=BOX)],
    3: [rec(REF, "spill one", "spill end", boxes=BOX), rec(NEXT, "verse four start", "verse four end")],
}
_, plan_c = via_plan(REF, pages_c, "own end")
check([n for n, _b in plan_c["pages"]], [1, 2, 3], "c) A3 pages are 1, 2, 3")
check(plan_c["stop_phrase"], "verse four start", "c) A3 stop phrase from P+3")
check(plan_c["last_n"], 3, "c) A3 last_n is 3")

# d) empty P+2
pages_d = {1: [rec(REF, "mid one", "mid end", boxes=BOX)]}
_, plan_d = via_plan(REF, pages_d, "own end")
check(plan_d["last_n"], 1, "d) empty P+2 stops with last_n 1")
check(plan_d["stop_phrase"], None, "d) empty P+2 gives no stop phrase")
check([n for n, _b in plan_d["pages"]], [1], "d) empty P+2 pages is just 1")
check(plan_d["truncated"], False, "d) empty P+2 is not truncated")

# e) the limit: ERROR log naming the verse and the first page not stored, truncated flag
pages_e = {n: [rec(REF, f"whole {n}", f"whole {n} end", boxes=BOX)] for n in range(1, 11)}


class Catch(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


catcher = Catch()
root_logger = logging.getLogger()
old_level = root_logger.level
root_logger.setLevel(logging.DEBUG)
root_logger.addHandler(catcher)
_, plan_e = via_plan(REF, pages_e, "own end", max_pages=3, page_num=100)
root_logger.removeHandler(catcher)
root_logger.setLevel(old_level)
problems = [r for r in catcher.records if r.levelno >= logging.WARNING]
check(len(plan_e["pages"]), 3, "e) limit 3 stops at 3 pages")
check(plan_e["last_n"], 3, "e) limit 3 last_n is 3")
check(plan_e["truncated"], True, "e) limit 3 sets truncated True")
check([r.levelname for r in problems], ["ERROR"], "e) limit 3 logs exactly one record, at ERROR level")
msg = problems[0].getMessage() if problems else ""
check(REF in msg, True, "e) the ERROR names the verse_ref")
check("page 104 " in msg, True, "e) the ERROR names the first page not stored (page_num + max_pages + 1 = 104)")

# f) slicing over three made-up pages
page_p = "Ver. 3. first words one two three four five six seven eight nine ten eleven"
page_p1 = "mid words twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty"
page_p2 = ("spillover words alpha beta gamma delta epsilon zeta\n\n"
           "Ver. 4. next verse words kappa lambda mu nu xi omicron pi rho")
pages_f = {
    1: [rec(REF, "mid words twelve thirteen fourteen", "eighteen nineteen twenty", boxes=BOX)],
    2: [rec(REF, "spillover words alpha beta gamma", "alpha beta gamma delta epsilon zeta", boxes=BOX),
        rec(NEXT, "Ver. 4. next verse words kappa lambda", "xi omicron pi rho")],
}
_, plan_f = via_plan(REF, pages_f, "own end")
engine = types.SimpleNamespace(
    find_phrase_index=lambda t, p, start_search_idx=0: ns["find_phrase_index"](None, t, p, start_search_idx))
start_f = "Ver. 3. first words one two three four five"
fixed_context = page_p + "\n" + page_p1 + "\n" + page_p2
fixed_text = ns["slice_verse_text"](engine, fixed_context, start_f, plan_f["stop_phrase"], plan_f["end_fallback"])
old_text = ns["slice_verse_text"](engine, page_p + "\n" + page_p1, start_f, None, "eighteen nineteen twenty")
check(bool(fixed_text) and "spillover words alpha" in fixed_text, True, "f) slice holds P+2 spillover words")
check(bool(fixed_text) and "kappa lambda" not in fixed_text, True, "f) slice leaves out the next verse words")
check(bool(fixed_text) and "first words one" in fixed_text and "twenty" in fixed_text, True,
      "f) slice keeps the start and the middle page")
check(bool(old_text) and "spillover" not in old_text, True, "f) the old two-page context lacks the spillover")

# g) split_text_by_pages: round trip and the page index of each piece
G0 = "Ver. 3. zero zero zero zero zero zero zero zero zero zero zero"
G1 = "mid one one one one one one one one one one one one"
G2 = "spill two two two two two two two two two two two two"
G3 = "tail three three three three three three three three three"
pt3 = [G0, G1, G2]
ctx3 = "\n".join(pt3)
segs = split_text_by_pages(ctx3, pt3)
check("".join(s for _i, s in segs), ctx3, "g) round trip: text over three pages")
check([i for i, _s in segs], [0, 1, 2], "g) page indexes 0, 1, 2")
check([s for i, s in segs if i == 1][0].startswith("mid one"), True, "g) page 1 piece starts at its first character")
check([s for i, s in segs if i == 2][0].startswith("spill two"), True, "g) page 2 piece starts at its first character")
check([s for i, s in segs if i == 0][0].endswith("zero\n"), True,
      "g) page 0 piece ends with its last character and the separator newline")
text_mid = ctx3[len("Ver. 3. zero zero"):len(G0) + 1 + 20]   # starts inside page 0, ends inside page 1
segs_mid = split_text_by_pages(text_mid, pt3)
check("".join(s for _i, s in segs_mid), text_mid, "g) round trip: text ending inside page 1")
check([i for i, _s in segs_mid], [0, 1], "g) text ending inside page 1 has pieces 0 and 1 only")
text_late = ctx3[len(G0) + 1 + 4:]                # starts inside page 1
segs_late = split_text_by_pages(text_late, pt3)
check("".join(s for _i, s in segs_late), text_late, "g) round trip: text starting inside page 1")
check([i for i, _s in segs_late], [1, 2], "g) text starting inside page 1 has pieces 1 and 2 (no empty piece 0)")
check(split_text_by_pages("not in the context at all, not even a little bit of it", pt3),
      [(0, "not in the context at all, not even a little bit of it")], "g) anchor not found: whole text on page 0")
check(all(s for _i, s in segs), True, "g) no empty piece is returned")
pt4 = [G0, G1, G2, G3]
segs4 = split_text_by_pages("\n".join(pt4), pt4)
check([i for i, _s in segs4], [0, 1, 2, 3], "g) four pages: indexes 0, 1, 2, 3")
check("".join(s for _i, s in segs4), "\n".join(pt4), "g) four pages: round trip")

# h) footnotes: the same mark number means a different note on each page
FP0 = ("Ver. 3. first words one two three four[^1] five six\n\n"
       "[^1]: note on page zero\n[^2]: decoy note on page zero")
FP1 = ("mid words twelve thirteen[^2] fourteen fifteen\n\n"
       "[^2]: note on page one")
FP2 = ("spillover words alpha beta[^1] gamma delta\n\n"
       "[^1]: note on page two\n\nVer. 4. next verse words kappa lambda")
FP2_END = FP2.split("\n\nVer. 4.")[0]
FP3 = ("tail words sigma tau[^1] upsilon phi\n\n"
       "[^1]: note on page three\n\nVer. 5. later verse words chi psi")


def extract(text, current_md, next_md=""):
    return ns["extract_footnotes"](None, text, current_md, next_md)


def run_footnotes(page_texts, end_marker):
    ctx = "\n".join(page_texts)
    text = ctx[:ctx.find(end_marker)]
    segments = split_text_by_pages(text, page_texts)
    return footnotes_across_pages(extract, segments, page_texts), text


notes3, text_h3 = run_footnotes([FP0, FP1, FP2], "Ver. 4.")
check(notes3, ["[1] note on page zero", "[2] note on page one", "[1] note on page two"],
      "h) three pages: each mark gets the note of its own page")
old_notes3 = extract(text_h3, FP0, FP1)
check("[1] note on page two" in old_notes3, False, "h) the old two-page call misses the page 2 note (the fault)")
notes4, _ = run_footnotes([FP0, FP1, FP2_END, FP3], "Ver. 5.")
check(notes4, ["[1] note on page zero", "[2] note on page one", "[1] note on page two",
               "[1] note on page three"], "h) four pages: the page 3 mark gets the page 3 note")

# i) the process_page wiring, by ast
call_names = set()
for node in ast.walk(process_node):
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Name):
            call_names.add(fn.id)
        elif isinstance(fn, ast.Attribute):
            call_names.add(fn.attr)
for name in ("continuation_scan_entries", "continuation_page_numbers", "split_text_by_pages",
             "plan_continuation", "footnotes_across_pages"):
    check(name in call_names, True, f"i) process_page calls {name}")
process_src = ast.get_source_segment(SRC, process_node)
check("page_num + 1," in process_src, False, 'i) process_page has no literal "page_num + 1," scan-entry code')
check("full_context_text = current_md + \"\\n\" + next_md" in process_src, True,
      "i) full_context_text is current_md + newline + next_md")
check("\n".join(["cur", "nxt"]) == "cur" + "\n" + "nxt", True,
      "i) the join of [current_md, next_md] equals full_context_text")

# the last_n <= 1 branch must be the old call, unchanged
want_stmt = ast.dump(ast.parse("footnotes = self.extract_footnotes(commentary_text, current_md, next_md)").body[0])
branch_ok = False
for node in ast.walk(process_node):
    if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
        t = node.test
        if (isinstance(t.left, ast.Name) and t.left.id == "plan_last_n"
                and len(t.ops) == 1 and isinstance(t.ops[0], ast.LtE)
                and isinstance(t.comparators[0], ast.Constant) and t.comparators[0].value == 1):
            if len(node.body) == 1 and ast.dump(node.body[0]) == want_stmt:
                branch_ok = True
check(branch_ok, True, "i) if plan_last_n <= 1: the call is the old extract_footnotes(commentary_text, current_md, next_md)")

# j) continuation_page_numbers
check([continuation_page_numbers(100, n) for n in (0, 1)], [[], []], "j) last_n 0 and 1 give no extra pages")
check(continuation_page_numbers(100, 2), [102], "j) last_n 2 gives [P+2]")
check(continuation_page_numbers(100, 3), [102, 103], "j) last_n 3 gives [P+2, P+3]")

# k) continuation_scan_entries
check(continuation_scan_entries(7, 100, [(1, BOX)]), [{"vol": 7, "page": 101, "boxes": BOX}],
      "k) n=1 credits page_num + 1 and the volume")
check(continuation_scan_entries(7, 100, [(2, BOX)]), [{"vol": 7, "page": 102, "boxes": BOX}],
      "k) n=2 credits page_num + 2")
check(continuation_scan_entries(7, 100, [(1, BOX), (2, BOX), (3, [[9, 9, 9, 9]])]),
      [{"vol": 7, "page": 101, "boxes": BOX}, {"vol": 7, "page": 102, "boxes": BOX},
       {"vol": 7, "page": 103, "boxes": [[9, 9, 9, 9]]}], "k) n=1,2,3 give three entries in order")
check(continuation_scan_entries(7, 100, [(1, None), (2, BOX), (3, [])]),
      [{"vol": 7, "page": 102, "boxes": BOX}], "k) empty or missing boxes are skipped")
check(continuation_scan_entries(7, 100, []), [], "k) no continuation pages give no entries")

finish()
