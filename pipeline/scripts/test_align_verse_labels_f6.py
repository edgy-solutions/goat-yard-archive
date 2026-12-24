"""F6: extract_verses_regex must never emit '?' in a verse_ref, and the refs it
makes in place of '?' must be unique (ingest derives the chunk UUID from the ref).

Plain script (no pytest). Does NOT import align_verses (it imports baml_client
and calls load_dotenv). The method sources are read with ast, compiled into a
namespace, and called on a stand-in object. The OLD method comes from
`git show a617c64:pipeline/scripts/align_verses.py`.

Outside witness: the answer readers' citation patterns (backend/bot.py
_ANY_CITE_RE, backend/main.py _SID_IN_ANSWER_RE) are read as text from the repo
and must accept every label this method can produce.

Run:  .venv/bin/python -B -I pipeline/scripts/test_align_verse_labels_f6.py
Env:  ALIGN_SRC=<path> tests another copy of align_verses.py (mutant proofs).
"""
import ast
import logging
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import textwrap
import typing

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NEW_PATH = os.environ.get("ALIGN_SRC") or os.path.join(HERE, "align_verses.py")
OLD_COMMIT = "a617c64"
METHODS = ("extract_verses_regex", "_create_verse_chunk")
EXPECTED_CHECKS = 434

checks = 0
failures = 0


def check(cond, label):
    global checks, failures
    checks += 1
    if not cond:
        failures += 1
        print(f"FAIL: {label}")


def _free_names(node):
    """Names a def or an assigned value reads from outside itself: Load names minus every name it binds
    itself (parameters, assignment/for/with/except targets, nested defs, imports, comprehension targets).
    Attributes (x.y) are not names; only x counts."""
    loads, bound = set(), set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            (loads if isinstance(sub.ctx, ast.Load) else bound).add(sub.id)
        elif isinstance(sub, ast.arg):
            bound.add(sub.arg)
        elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(sub.name)
        elif isinstance(sub, ast.ExceptHandler) and sub.name:
            bound.add(sub.name)
        elif isinstance(sub, (ast.Import, ast.ImportFrom)):
            for al in sub.names:
                bound.add((al.asname or al.name).split(".")[0])
    return loads - bound


def _top_level_bindings(tree):
    """name -> list of (kind, node) for what binds it at module level. kind is "def" (FunctionDef),
    "assign" (a single-Name Assign) or "other" (import, class, tuple/aug/ann assign, for, with, ...)."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            out.setdefault(node.name, []).append(("def", node))
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            out.setdefault(node.targets[0].id, []).append(("assign", node))
        else:
            stack = [node]
            while stack:
                sub = stack.pop()
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                    out.setdefault(sub.id, []).append(("other", node))
                elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    out.setdefault(sub.name, []).append(("other", node))
                    continue  # a body binds only its own locals
                elif isinstance(sub, (ast.Import, ast.ImportFrom)):
                    for al in sub.names:
                        out.setdefault((al.asname or al.name).split(".")[0], []).append(("other", node))
                stack.extend(ast.iter_child_nodes(sub))
    return out


def pull_module_names(tree, method_nodes, ns):
    """Exec into ns the top-level defs and single-Name assigns the methods use, transitively, in source
    order. Asserts when a needed name is bound at top level any other way, or twice. Returns the names."""
    bindings = _top_level_bindings(tree)
    needed, todo = set(), list(method_nodes)
    while todo:
        for name in sorted(_free_names(todo.pop())):
            if name in ns or name in needed or name not in bindings:
                continue  # provided, already taken, or a builtin / unknown (a NameError at run time says so)
            kinds = bindings[name]
            assert len(kinds) == 1 and kinds[0][0] in ("def", "assign"), (
                f"loader: the methods use the module-level name {name!r}, which is bound at top level "
                f"{len(kinds)} time(s) as {sorted(set(k for k, _ in kinds))}; only a single def or a single "
                f"Name assignment can be pulled in. Provide it in ns or extend the loader.")
            needed.add(name)
            todo.append(kinds[0][1])
    order = [n for n in tree.body if any(n is b[1] for nm in needed for b in bindings[nm])]
    for n in order:
        exec(compile(ast.Module(body=[n], type_ignores=[]), "<module name>", "exec"), ns)
    return sorted(needed)


def load_stub(src):
    """Build a stand-in object from VerseAligner's methods in `src`."""
    tree = ast.parse(src)
    cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "VerseAligner"]
    assert len(cls) == 1, "VerseAligner not found exactly once"
    ns = {"re": re, "logging": logging, "Dict": typing.Dict, "List": typing.List,
          "Optional": typing.Optional, "Any": typing.Any, "Tuple": typing.Tuple, "os": os,
          "Path": pathlib.Path, "__file__": NEW_PATH}
    method_nodes = [n for n in cls[0].body if isinstance(n, ast.FunctionDef) and n.name in METHODS]
    found = []
    for node in cls[0].body:
        if isinstance(node, ast.FunctionDef) and node.name in METHODS:
            seg = ast.get_source_segment(src, node)
            first, _, rest = seg.partition("\n")
            code = textwrap.dedent(" " * node.col_offset + first + "\n" + rest)
            exec(compile(code, f"<{node.name}>", "exec"), ns)
            found.append(node.name)
    assert sorted(found) == sorted(METHODS), found
    pulled = pull_module_names(tree, method_nodes, ns)
    print("loader: module names pulled in: " + (", ".join(pulled) if pulled else "none"))
    pats = [l for l in src.splitlines() if l.strip().startswith("self.verse_pattern = re.compile(")]
    assert len(pats) == 1, f"verse_pattern line found {len(pats)} times"
    stub = type("Stub", (), {})()
    stub.verse_pattern = eval(pats[0].split("self.verse_pattern = ", 1)[1], {"re": re})
    for name in found:
        setattr(stub, name, ns[name].__get__(stub))
    return stub


def module_pattern(src, name):
    """Compile the module-level `name = ...` in src by ast, after the module-level assignments its
    value names (main.py builds _SID_IN_ANSWER_RE from _SID_LABEL since F22). Returns (value, count);
    value is None unless name is assigned exactly once at module level. A comment or docstring that
    quotes a pattern is not an assignment, so it is never read."""
    assigns, counts = {}, {}
    for nd in ast.parse(src).body:
        if isinstance(nd, ast.Assign) and len(nd.targets) == 1 and isinstance(nd.targets[0], ast.Name):
            counts[nd.targets[0].id] = counts.get(nd.targets[0].id, 0) + 1
            assigns[nd.targets[0].id] = nd
    if counts.get(name) != 1:
        return None, counts.get(name, 0)
    ns, done = {"re": re}, set()

    def run(n):
        if n in done:
            return
        done.add(n)
        for sub in ast.walk(assigns[n].value):
            if isinstance(sub, ast.Name) and sub.id in assigns and sub.id != n:
                if counts[sub.id] != 1:
                    raise ValueError("%s is assigned %d times at module level" % (sub.id, counts[sub.id]))
                run(sub.id)
        exec(compile(ast.Module(body=[assigns[n]], type_ignores=[]), "<%s>" % n, "exec"), ns)

    run(name)
    return ns[name], 1


def load_pattern(relpath, name):
    """Compile the module-level `name = ...` pattern of a repo source file, by ast (module_pattern)."""
    with open(os.path.join(ROOT, relpath), encoding="utf-8") as f:
        value, n = module_pattern(f.read(), name)
    assert n == 1, f"{name} assigned {n} times at module level in {relpath}"
    assert isinstance(value, re.Pattern), f"{name} in {relpath} is {type(value).__name__}, not a pattern"
    return value


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


def run(stub, text, chapter, verse, page="page12_image1", old=False, book="BOOKX"):
    md = {"book_name": book}
    if chapter is not None:
        md["chapter"] = chapter
    if verse is not None:
        md["verse"] = verse
    cap = Capture()
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    try:
        if old:
            out = stub.extract_verses_regex(text, md)
        else:
            out = stub.extract_verses_regex(text, md, page)
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
    errors = [r for r in cap.records if r.levelno >= logging.ERROR]
    return [v["verse_ref"] for v in out], errors


def label_of(ref):
    return ref.replace(" ", "_").replace(":", "_") + "_S00"


def main():
    global failures
    new_src = open(NEW_PATH, encoding="utf-8").read()
    old_src = subprocess.run(
        ["git", "show", f"{OLD_COMMIT}:pipeline/scripts/align_verses.py"],
        cwd=HERE, check=True, capture_output=True, text=True).stdout
    new = load_stub(new_src)
    old = load_stub(old_src)
    # load_pattern raises when a name the pattern needs is missing, imported, or assigned more than
    # once. That is reported as a failure, never as a bare traceback.
    try:
        any_cite = load_pattern("backend/bot.py", "_ANY_CITE_RE")
        sid_in_answer = load_pattern("backend/main.py", "_SID_IN_ANSWER_RE")
    except Exception as e:  # noqa: BLE001 - any error here means a pattern could not be read
        print(f"FAIL: a source pattern could not be read: {type(e).__name__}: {e}")
        print(f"checks run: {checks}   failures: {failures + 1}")
        sys.exit(1)

    plain = "alpha beta gamma delta"
    marked = "Ver. 3. alpha beta gamma Ver. 4. delta epsilon zeta"
    spill_marked = "intro words here Ver. 4. delta epsilon zeta Ver. 5. eta theta"
    spill_v1 = "intro words here Ver. 1. delta epsilon"
    spill_v1_hdr = "book intro words\n# Chapter V\nchapter intro words\nVer. 1. delta epsilon"
    spill_bad = "intro words here Ver. 4. delta epsilon"

    calls = []  # dicts: refs, book, chapter, newform, allow_pre

    def N(text, chapter, verse, page="page12_image1", newform=False, allow_pre=False):
        refs, errs = run(new, text, chapter, verse, page)
        calls.append(dict(refs=refs, chapter=chapter, newform=newform, allow_pre=allow_pre, page=page))
        return refs, errs

    old_q_labels = []

    with tempfile.TemporaryDirectory() as td:
        cwd = os.getcwd()
        os.chdir(td)
        try:
            # --- no markers
            r, e = N(plain, "5", "", newform=True)
            check(r == ["BOOKX 5 FILEPAGE12"], f"no markers ch5 verse '' -> {r}")
            r, e = N(plain, "", "", newform=True)
            check(r == ["BOOKX FILEPAGE12"], f"no markers ch'' verse '' -> {r}")
            r, e = N(plain, "5", "7-9")
            check(r == ["BOOKX 5:7"], f"no markers ch5 verse 7-9 -> {r}")
            r, e = N(plain, None, None, newform=True)
            check(r == ["BOOKX FILEPAGE12"], f"no markers, no keys -> {r}")
            r, e = N(plain, "", "7-9", newform=True)
            check(r == ["BOOKX FILEPAGE12"], f"no markers, verse known, chapter unknown -> {r}")
            r, e = N(plain, "5", "x-y", newform=True)
            check(r == ["BOOKX 5 FILEPAGE12"], f"no markers ch5 verse unparsable -> {r}")
            r, e = N(plain, "٥", "", newform=True)
            check(r == ["BOOKX FILEPAGE12"], f"arabic-indic digit chapter is not known -> {r}")
            r, e = N(plain, "²", "", newform=True)
            check(r == ["BOOKX FILEPAGE12"], f"superscript-two chapter is not known -> {r}")
            r, e = N(plain, "5", "", page="page12_image2", newform=True)
            check(r == ["BOOKX 5 FILEPAGE12IMAGE2"], f"image 2 token -> {r}")
            r, e = N(plain, "", "", page="page007_image1", newform=True)
            check(r == ["BOOKX FILEPAGE007"], f"digits as in the name -> {r}")

            # --- no usable page_name: plain form, loud
            r, e = N(plain, "", "", page=None)
            check(r == ["BOOKX"] and len(e) == 1 and "page_name" in e[0].getMessage(), f"page None, ch'' -> {r}, {len(e)} errors")
            r, e = N(plain, "5", "", page="notapage")
            check(r == ["BOOKX 5"] and len(e) == 1, f"page 'notapage', ch5 -> {r}, {len(e)} errors")
            r, e = N(plain, "5", "7", page=None)
            check(r == ["BOOKX 5:7"] and e == [], f"page None but nothing unplaced -> {r}, {len(e)} errors")
            r, e = N(marked, "", "3-4", page=None)
            check(r == ["BOOKX", "BOOKX"] and len(e) >= 2, f"markers ch'' page None -> {r}, {len(e)} errors")
            calls.pop()  # these refs collide by design (loud); keep out of the distinctness pool

            # --- markers, chapter known: new == old
            for label, text in [("marked", marked), ("spill_marked", spill_marked),
                                ("spill_v1", spill_v1), ("spill_v1_hdr", spill_v1_hdr)]:
                for verse in ("3-4", "4-5", "1"):
                    rn, _ = N(text, "5", verse)
                    ro, _ = run(old, text, "5", verse, old=True)
                    check(rn == ro, f"{label} ch5 verse {verse}: new {rn} != old {ro}")
                    check(all("?" not in x for x in rn), f"{label} ch5 verse {verse}: '?' in {rn}")
            r, _ = N(marked, "5", "3-4")
            check(r == ["BOOKX 5:3", "BOOKX 5:4"], f"marked refs -> {r}")
            r, _ = N(spill_v1_hdr, "5", "1")
            check(r[:2] == ["BOOKX 4 End", "BOOKX 5"], f"pre_ref/spill chapter -> {r}")
            rn, _ = N(spill_bad, "5", "")
            ro, _ = run(old, spill_bad, "5", "", old=True)
            check(rn == ro, f"chapter known, verse '' with markers: new {rn} old {ro}")
            r, e = N(marked, "5", "3-4")
            check(e == [], "no ERROR when chapter known")

            # --- spillover
            r, e = N(spill_marked, "5", "")
            check(r[0] == "BOOKX 5:3", f"spillover before Ver.4 ch5 -> {r}")
            r, e = N(spill_v1, "5", "")
            check(r[0] == "BOOKX 5", f"spillover before Ver.1 ch5 verse '' -> {r}")
            r, e = N(spill_v1, "", "", newform=True)
            check(r == ["BOOKX FILEPAGE12", "BOOKX FILEPAGE12:1"], f"spillover before Ver.1 ch'' -> {r}")
            check(len(e) == 1, f"one ERROR for the one marker, got {len(e)}")
            r, e = N(spill_v1_hdr, "", "", newform=True, allow_pre=True)
            check(r == ["BOOKX", "BOOKX FILEPAGE12", "BOOKX FILEPAGE12:1"], f"header split ch'' -> {r}")
            r, e = N(spill_marked, "", "", newform=True)
            check(r == ["BOOKX FILEPAGE12", "BOOKX FILEPAGE12:4", "BOOKX FILEPAGE12:5"], f"spill before Ver.4 ch'' -> {r}")

            # --- markers with chapter unknown: verses kept, page token, ERROR per marker
            r, e = N(marked, "", "3-4", newform=True)
            check(r == ["BOOKX FILEPAGE12:3", "BOOKX FILEPAGE12:4"], f"markers ch'' -> {r}")
            check(len(e) == 2, f"markers ch'' -> 2 ERROR records, got {len(e)}")
            msgs = " ".join(x.getMessage() for x in e)
            check("BOOKX" in msgs and "3" in msgs and "4" in msgs and "no chapter" in msgs, f"ERROR names book, verses: {msgs!r}")
            r, e = N(marked, None, None, page="page12_image2", newform=True)
            check(r == ["BOOKX FILEPAGE12IMAGE2:3", "BOOKX FILEPAGE12IMAGE2:4"] and len(e) == 2, f"markers, no chapter key, image 2 -> {r}")
            # two different pages never collide
            ra, _ = N(marked, "", "", page="page12_image1", newform=True)
            rb, _ = N(marked, "", "", page="page13_image1", newform=True)
            check(not set(ra) & set(rb), "different file pages give disjoint refs")
            # the same file page in volume 1 and volume 7 (the _image<m> part is the volume) never collides
            r7, _ = N(marked, "", "", page="page12_image7", newform=True)
            check(r7 == ["BOOKX FILEPAGE12IMAGE7:3", "BOOKX FILEPAGE12IMAGE7:4"] and not set(ra) & set(r7),
                  f"same file page, volumes 1 and 7, chapter unknown: {ra} vs {r7}")
            k1, _ = N(plain, "5", "", page="page12_image1", newform=True)
            k7, _ = N(plain, "5", "", page="page12_image7", newform=True)
            check(k1 == ["BOOKX 5 FILEPAGE12"] and k7 == ["BOOKX 5 FILEPAGE12IMAGE7"],
                  f"same file page, volumes 1 and 7, chapter known: {k1} vs {k7}")
            check(not set(k1) & set(k7), "same file page, volumes 1 and 7, give disjoint refs")

            # --- OLD arm sees the fault (missing 'chapter' key gives '?')
            for lab, text, ch, vs in [("no markers, ch5 verse ''", plain, "5", ""),
                                      ("no markers, no chapter key", plain, None, ""),
                                      ("markers, no chapter key", marked, None, "3-4"),
                                      ("spillover, no chapter key", spill_v1, None, "")]:
                ro, _ = run(old, text, ch, vs, old=True)
                check(any("?" in x for x in ro), f"OLD {lab} gives '?': {ro}")
                old_q_labels += [label_of(x) for x in ro if "?" in x]
        finally:
            os.chdir(cwd)

    # --- pool-wide checks over every call
    labels = []
    for c in calls:
        refs = c["refs"]
        check(len(set(refs)) == len(refs), f"refs distinct within a call: {refs}")
        if c["newform"]:
            ch = c["chapter"]
            intro = {"BOOKX"} | ({f"BOOKX {ch}"} if ch not in (None, "") else set())
            bad = [x for x in refs if x in intro and not (c["allow_pre"] and x == "BOOKX" and x == refs[0])]
            check(not bad, f"new-form refs collide with an intro ref: {bad} in {refs}")
        for ref in refs:
            check(re.fullmatch(r"[A-Za-z0-9 :]+", ref) is not None, f"character set of {ref!r}")
            lab = label_of(ref)
            labels.append(lab)
            check(re.match(r"^[A-Za-z0-9_]+_S\d+$", lab) is not None, f"ingest label shape {lab!r}")
    check(len(labels) > 60, f"label pool size {len(labels)}")

    # --- outside witness: the answer readers accept every label, and refuse the old '?' ones
    # Known, unchanged old-code limitation: pre_ref "<BOOK> <n> End" (lower-case) is refused by both readers.
    # Not part of F6 (rule 6: pre_ref stays byte-identical); reported, exempted here.
    witness_labels = [l for l in labels if not l.endswith("_End_S00")]
    for lab in witness_labels:
        check(any_cite.findall("[" + lab + "]") == [lab], f"bot.py _ANY_CITE_RE accepts [{lab}]")
        check(sid_in_answer.findall("[" + lab + "]") == [lab], f"main.py _SID_IN_ANSWER_RE accepts [{lab}]")
    check(len(old_q_labels) >= 4, f"old '?' labels collected: {len(old_q_labels)}")
    for lab in old_q_labels:
        check(any_cite.findall("[" + lab + "]") == [], f"bot.py refuses old [{lab}]")
        check(sid_in_answer.findall("[" + lab + "]") == [], f"main.py refuses old [{lab}]")

    if checks != EXPECTED_CHECKS:
        failures += 1
        print(f"FAIL: expected {EXPECTED_CHECKS} checks, ran {checks}")
    print(f"checks run: {checks}   failures: {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
