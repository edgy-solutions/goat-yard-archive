"""F25: footnotes per page, and multi-line footnote definitions.

Plain script (no pytest). Does NOT import ingest.py (it needs packages and
generated code). The named module-level functions and the named methods of
GillIngestionEngine are read with ast and exec'd into one namespace; methods are
called as plain functions with self=None.

Run:  .venv/bin/python -B -I pipeline/scripts/test_ingest_footnotes_f25.py [path/to/ingest.py]
A missing or twice-defined function prints a FAIL line and counts as a failure;
the checks that need it then fail too (so an old ingest.py gives a readable run).
"""
import ast
import logging
import os
import re
import sys
import typing

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "ingest.py")
FUNCS = ("_footnote_def_match", "_footnote_block_stops", "_strip_footnote_comments",
         "_join_footnote_pieces", "page_footnote_blocks", "strip_footnote_continuations")
METHODS = ("extract_footnotes", "clean_text")
EXPECTED_CHECKS = 46

checks = 0
failures = 0


def report(ok, label, got, want):
    global checks, failures
    checks += 1
    if ok:
        print(f"PASS {label}")
    else:
        failures += 1
        print(f"FAIL {label}: got {got!r} want {want!r}")


def load(src):
    global failures
    ns = {"re": re, "logging": logging, "List": typing.List, "Dict": typing.Dict,
          "Any": typing.Any, "Tuple": typing.Tuple, "Optional": typing.Optional}
    tree = ast.parse(src)
    found = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in FUNCS:
            found.setdefault(node.name, []).append(node)
        if isinstance(node, ast.ClassDef) and node.name == "GillIngestionEngine":
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name in METHODS:
                    found.setdefault(sub.name, []).append(sub)
    for name in FUNCS + METHODS:
        nodes = found.get(name, [])
        if len(nodes) != 1:
            failures += 1
            print(f"FAIL load {name}: defined {len(nodes)} times, want exactly 1")
            continue
        mod = ast.Module(body=[nodes[0]], type_ignores=[])
        exec(compile(ast.fix_missing_locations(mod), SRC, "exec"), ns)
    # Helpers the loaded code calls, which other fixes add to ingest.py (F24's close_line_end_hyphens and its
    # _LINE_END_HYPHEN_RE, on a tree with both): a module-level function, or a module-level NAME = re.compile(...),
    # referred to by name from what is loaded and not loaded yet. Followed until nothing new; a helper defined twice
    # is a FAIL. Names the loaded code does not refer to are never loaded, nor names it binds itself (a parameter or
    # a local variable that shares a helper's name). A helper whose loading would run code beyond defining it (a
    # decorator; a call in a default or an annotation; a re.compile argument other than literals and re flags) is a
    # FAIL and is not loaded; so is a helper that raises while loading.
    helpers = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            helpers.setdefault(node.name, []).append(node)
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
              and node.targets[0].id == "_MARK_LABEL" and isinstance(node.value, ast.Constant)):
            helpers.setdefault("_MARK_LABEL", []).append(node)  # F47: a string literal
        elif (isinstance(node, ast.ClassDef) and node.name == "NoteLabelRefused" and not node.decorator_list
              and [getattr(b, "id", None) for b in node.bases] == ["ValueError"]):
            helpers.setdefault(node.name, []).append(node)  # F47: a plain exception class
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
              and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute)
              and isinstance(node.value.func.value, ast.Name) and node.value.func.value.id == "re"
              and node.value.func.attr == "compile"):
            helpers.setdefault(node.targets[0].id, []).append(node)

    def literal(expr):
        # a str/bytes/number literal, re.FLAG, or | and + of those: nothing that calls or names other code
        if isinstance(expr, ast.Constant):
            return True
        if isinstance(expr, ast.Attribute):
            return isinstance(expr.value, ast.Name) and expr.value.id == "re"
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, (ast.BitOr, ast.Add)):
            return literal(expr.left) and literal(expr.right)
        return False

    def runs_code(node):
        # why defining this helper would run more than a definition, or "" if it would not
        if isinstance(node, ast.ClassDef) or (isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)):
            return ""  # F47: the exception class and the label string, selected above
        if isinstance(node, ast.FunctionDef):
            if node.decorator_list:
                return "has a decorator"
            a = node.args
            at_def = a.defaults + [d for d in a.kw_defaults if d is not None] + [node.returns]
            at_def += [x.annotation for x in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg] if x]
            if any(isinstance(sub, (ast.Call, ast.Lambda, ast.NamedExpr)) for e in at_def if e for sub in ast.walk(e)):
                return "a default or annotation calls code"
            return ""
        call = node.value
        if not (all(literal(x) for x in call.args) and all(literal(k.value) for k in call.keywords)):
            return "re.compile has an argument other than literals and re flags"
        return ""

    def bound_in(node):
        # names the code binds itself: parameters, assignment/loop/with/except targets, imports, nested defs
        names = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.arg):
                names.add(sub.arg)
            elif isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del)):
                names.add(sub.id)
            elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and sub is not node:
                names.add(sub.name)
            elif isinstance(sub, ast.ExceptHandler) and sub.name:
                names.add(sub.name)
            elif isinstance(sub, (ast.Import, ast.ImportFrom)):
                names.update((al.asname or al.name).split(".")[0] for al in sub.names)
        return names

    todo = [n for name in FUNCS + METHODS for n in found.get(name, [])]
    while todo:
        node = todo.pop()
        local = bound_in(node)
        for ref in ast.walk(node):
            if not (isinstance(ref, ast.Name) and isinstance(ref.ctx, ast.Load)):
                continue
            name = ref.id
            if name in ns or name not in helpers or name in local:
                continue
            if len(helpers[name]) != 1:
                failures += 1
                print(f"FAIL load helper {name}: defined {len(helpers[name])} times, want exactly 1")
                ns[name] = None
                continue
            why = runs_code(helpers[name][0])
            if why:
                failures += 1
                print(f"FAIL load helper {name}: {why}; not loaded")
                ns[name] = None
                continue
            mod = ast.Module(body=[helpers[name][0]], type_ignores=[])
            try:
                exec(compile(ast.fix_missing_locations(mod), SRC, "exec"), ns)
            except Exception as exc:
                failures += 1
                print(f"FAIL load helper {name}: {type(exc).__name__}: {exc}")
                ns[name] = None
                continue
            todo.append(helpers[name][0])
    return ns


def call(ns, name, *args, **kw):
    """Call a loaded function; any failure comes back as a string, not a raise."""
    try:
        if name not in ns:
            return f"<missing {name}>"
        return ns[name](*args, **kw)
    except Exception as exc:  # noqa: BLE001
        return f"<{type(exc).__name__}: {exc}>"


def main():
    with open(SRC, encoding="utf-8") as fh:
        ns = load(fh.read())

    def notes(text, cur, nxt=""):
        return call(ns, "extract_footnotes", None, text, cur, nxt)

    def clean(text, pages=None):
        if pages is None:
            return call(ns, "clean_text", None, text)
        return call(ns, "clean_text", None, text, pages=pages)

    def eq(label, got, want):
        report(got == want, label, got, want)

    # --- (a) repeated number across a page break ---
    cur = "Verse words [^1] run on\n\n[^1]: note one"
    nxt = "over the break [^1] more words\n\n[^1]: note other"
    text = "Verse words [^1] run on\n\n[^1]: note one\nover the break [^1] more words"
    eq("a1 two pages both use [^1]: two notes, current first",
       notes(text, cur, nxt), ["[1] note one", "[1] note other"])

    cur = "Alpha [^1] beta [^3]\n\n[^1]: one\n[^3]: three"
    nxt = "gamma [^2] delta [^1]\n\n[^1]: uno\n[^2]: two"
    text = "Alpha [^1] beta [^3]\n\n[^1]: one\n[^3]: three\ngamma [^2] delta [^1]"
    eq("a2 order: current page by number, then next page by number",
       notes(text, cur, nxt), ["[1] one", "[3] three", "[1] uno", "[2] two"])

    cur = "Only [^1] here\n\n[^1]: single note"
    eq("a3 number used once: one note", notes("Only [^1] here", cur, ""), ["[1] single note"])
    eq("a4 number used twice on the same page: one note",
       notes("Only [^1] here and [^1] again", "Only [^1] here and [^1] again\n\n[^1]: single note", ""),
       ["[1] single note"])
    eq("a5 old order, one page, several numbers (sorted by int)",
       notes("x [^10] y [^2]", "x [^10] y [^2]\n\n[^2]: two\n[^10]: ten", ""),
       ["[2] two", "[10] ten"])
    eq("a6 reference only on next page, definition on next page",
       notes("tail words\nnext [^4] here", "tail words", "next [^4] here\n\n[^4]: four"),
       ["[4] four"])
    eq("a7 fallback: reference on current page, definition only on next page",
       notes("see [^5] now", "see [^5] now", "stuff\n\n[^5]: five"), ["[5] five"])
    eq("a8 no definition anywhere: no note", notes("see [^6] now", "see [^6] now", ""), [])
    eq("a9 no reference: no note", notes("plain words", "plain words\n\n[^1]: unused", ""), [])

    # --- (b) multi-line definitions ---
    cur = "Body [^1] here.\n\n[^1]: first part\nsecond part\nthird part\n\nTail words."
    eq("b1 two continuation lines: joined note",
       notes(cur, cur, ""), ["[1] first part second part third part"])
    eq("b2 clean_text(pages) removes definition and continuation lines",
       clean(cur, (cur, "")), "Body [^1] here.\n\nTail words.")
    eq("b3 clean_text without pages keeps continuation lines (as before)",
       clean(cur), "Body [^1] here.\n\nsecond part third part Tail words.")

    # --- THE TRAP ---
    page_a = "Opening [^2] words\n\n[^2]: a short note"
    page_b = "Plain body words here\n\nMore body."
    both = page_a + "\n" + page_b
    eq("t1 trap: next page's first line kept by clean_text",
       clean(both, (page_a, page_b)), "Opening [^2] words Plain body words here More body.")
    eq("t2 trap: extract_footnotes gives the short note only",
       notes(both, page_a, page_b), ["[2] a short note"])

    # --- hyphen join ---
    cur = "Word [^1]\n\n[^1]: he was re-\nturned home"
    eq("h1 letter + hyphen then letter joins with no space",
       notes(cur, cur, ""), ["[1] he was re-turned home"])

    # --- carriage returns ---
    cur = "Body [^1].\n\n[^1]: head\r\nmore\r\n\r\nafter para\r\n"
    eq("r1 a line holding only a carriage return ends the block",
       notes(cur, cur, ""), ["[1] head more"])
    eq("r2 page_footnote_blocks on the same page",
       call(ns, "page_footnote_blocks", cur), [("1", "head more", ["more\r"])])

    # --- page_footnote_blocks ---
    eq("p1 adjacent definitions end each other's block; end of page ends the last",
       call(ns, "page_footnote_blocks", "[^1]: one\ntwo\n[^2]: three\nfour"),
       [("1", "one two", ["two"]), ("2", "three four", ["four"])])
    eq("p2 no definition: no block", call(ns, "page_footnote_blocks", "just text\n"), [])

    # --- clean_text rules ---
    eq("c1 no matching continuation: nothing more removed",
       clean("Body.\n\n[^1]: a\nzzz line", ("[^1]: a\nyyy line", "")),
       call(ns, "clean_text", None, "Body.\n\n[^1]: a\nzzz line"))
    eq("c2 pages=() output equals the old output (literal)",
       clean("Para one.\n\n[^1]: note\nnext line text\n\nPara two. Ver. 3."),
       "Para one.\n\nnext line text Para two. Ver. 3.")
    eq("c3 pages=() merges split sentence and drops definition (literal)",
       clean("as the\n\nPersic [^2] king\n[^2]: a note"), "as the Persic [^2] king")
    eq("c4 pages=() equals pages given with no continuation lines",
       clean("Body [^1] x\n[^1]: a note\n\nTail", ("Body [^1] x\n[^1]: a note\n\nTail", "")),
       clean("Body [^1] x\n[^1]: a note\n\nTail"))

    # --- change 1: where a continuation stops ---
    def one(defn_block):
        page = "Body [^1] here.\n\n" + defn_block
        return page, notes(page, page, "")

    page, got = one("[^1]: A note.\n<!-- retry-x -->")
    eq("s1 comment line stops the note", got, ["[1] A note."])
    eq("s2 comment line stays in the body", clean(page, (page, "")),
       "Body [^1] here.\n\n<!-- retry-x -->")
    page, got = one("[^1]: A note <!-- retry-x --> goes on.")
    eq("s3 inline comment removed, single spaces", got, ["[1] A note goes on."])
    page, got = one("[^1]: A note.\n[*]: Another.")
    eq("s4 bracketed marker with colon stops the note", got, ["[1] A note."])
    eq("s5 marker line stays in the body", clean(page, (page, "")),
       "Body [^1] here.\n\n[*]: Another.")
    page, got = one("[^1]: A note.\nVer. 5. Text")
    eq("s6 'Ver.' heading stops the note", got, ["[1] A note."])
    eq("s7 'Ver.' heading stays in the body", clean(page, (page, "")),
       "Body [^1] here.\n\nVer. 5. Text")
    page, got = one("[^1]: A note.\nVER. 5. Text")
    eq("s8 'VER.' heading stops the note", got, ["[1] A note."])
    eq("s9 'VER.' heading stays in the body", clean(page, (page, "")),
       "Body [^1] here.\n\nVER. 5. Text")
    page, got = one("[^1]: A note.\n# CHAP. II")
    eq("s10 Markdown heading stops the note", got, ["[1] A note."])
    eq("s11 Markdown heading stays in the body", clean(page, (page, "")),
       "Body [^1] here.\n\n# CHAP. II")
    page, got = one("[^1]: A note.\n**Verse 5** Text")
    eq("s12 bold 'Verse' heading stops the note", got, ["[1] A note."])
    page, got = one("[^1]: A note\nthat goes on.")
    eq("s13 a real continuation still joins", got, ["[1] A note that goes on."])
    eq("s14 the real continuation is removed by clean_text", clean(page, (page, "")),
       "Body [^1] here.")
    page, got = one("[^1]: A note\nvery long line.")
    eq("s15 a line starting 'very' is not a verse heading", got, ["[1] A note very long line."])
    eq("s16 page_footnote_blocks keeps the raw continuation lines",
       call(ns, "page_footnote_blocks", "[^1]: a <!-- x --> b\nmore\n<!-- y -->"),
       [("1", "a b more", ["more"])])

    # --- change 2: no wrong fallback ---
    class Grab(logging.Handler):
        def __init__(self):
            super().__init__(level=logging.WARNING)
            self.records = []

        def emit(self, record):
            self.records.append(record.getMessage())

    grab = Grab()
    logging.getLogger().addHandler(grab)
    cur = "a [^1]\n\n[^1]: cur note"
    nxt = "b [^1] more"
    got = notes(cur + "\n" + nxt, cur, nxt)
    logging.getLogger().removeHandler(grab)
    eq("f1 other page has its own reference: one note, no wrong fallback", got, ["[1] cur note"])
    eq("f2 exactly one warning naming the number and the page",
       grab.records, ["Footnote [1] has no definition on the next page; no fallback"])
    cur = "a [^1]\n\nno definition here"
    nxt = "b [^1] more\n\n[^1]: next note"
    eq("f3 current page lacks the definition, next page has own: only the next note",
       notes(cur + "\n" + nxt, cur, nxt), ["[1] next note"])
    cur = "tail words\n\n[^4]: four"
    nxt = "next [^4] here"
    eq("f4 reference on next page only, definition only on current: fallback kept",
       notes("tail words\nnext [^4] here", cur, nxt), ["[4] four"])

    # --- change 3: empty notes ---
    page = "Body [^1] here.\n\n[^1]:"
    eq("e1 empty definition at page end: no note", notes(page, page, ""), [])
    page = "Body [^1] [^2] here.\n\n[^1]:\n\n[^2]: two"
    eq("e2 empty definition: no note; the next one stays", notes(page, page, ""), ["[2] two"])
    page = "Body [^1] here.\n\n[^1]: <!-- only a comment -->"
    eq("e3 a definition holding only a comment: no note", notes(page, page, ""), [])

    print(f"checks {checks}, failures {failures}")
    if checks != EXPECTED_CHECKS:
        print(f"FAIL check count: ran {checks}, wrote {EXPECTED_CHECKS}")
        return 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
