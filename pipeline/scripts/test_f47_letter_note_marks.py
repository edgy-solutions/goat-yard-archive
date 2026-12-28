"""F47: letter note marks [^a] in ingest.py (read, kept per page, refused when repeated or mixed).

Plain script (no pytest). Does not import ingest.py (it needs packages and generated code):
every module-level function, the label string, the re.compile constants and NoteLabelRefused are
read with ast and exec'd into one namespace; the methods extract_footnotes and clean_text are
called as plain functions with self=None.

Run:  .venv/bin/python -B -I pipeline/scripts/test_f47_letter_note_marks.py [path/to/ingest.py]
Invented English text only. The check count is asserted.
"""
import ast
import logging
import os
import pathlib
import re
import sys
import tempfile
import textwrap
import types
import typing

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "ingest.py")
EXPECTED_CHECKS = 52

checks = 0
failures = 0


def check(ok, label, got=None):
    global checks, failures
    checks += 1
    if ok:
        print(f"PASS {label}")
    else:
        failures += 1
        print(f"FAIL {label}: got {got!r}")


def load(path):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    ns = {"re": re, "logging": logging, "List": typing.List, "Dict": typing.Dict, "Any": typing.Any,
          "Tuple": typing.Tuple, "Optional": typing.Optional, "Iterable": typing.Iterable, "Path": pathlib.Path}
    methods = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            exec(compile(ast.get_source_segment(src, node), f"<{node.name}>", "exec"), ns)
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
              and (isinstance(node.value, ast.Constant)
                   or (isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute)
                       and getattr(node.value.func.value, "id", "") == "re" and node.value.func.attr == "compile"))):
            exec(compile(ast.get_source_segment(src, node), "<const>", "exec"), ns)
        elif isinstance(node, ast.ClassDef) and node.name == "NoteLabelRefused":
            exec(compile(ast.get_source_segment(src, node), "<NoteLabelRefused>", "exec"), ns)
        elif isinstance(node, ast.ClassDef) and node.name == "GillIngestionEngine":
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name in ("extract_footnotes", "clean_text", "run_batch", "process_page"):
                    seg = ast.get_source_segment(src, sub)
                    first, _, rest = seg.partition("\n")
                    code = textwrap.dedent(" " * sub.col_offset + first + "\n" + rest)
                    exec(compile(code, f"<{sub.name}>", "exec"), ns)
                    methods[sub.name] = ns[sub.name]
    return ns, methods


ns, M = load(SRC)
Refused = ns["NoteLabelRefused"]
extract = lambda text, cur, nxt="": M["extract_footnotes"](None, text, cur, nxt)


def xs(*args):
    """extract, but an exception becomes a value, so a check fails instead of the script aborting."""
    try:
        return extract(*args)
    except Exception as exc:
        return f"EXC {type(exc).__name__}: {exc}"

clean = lambda t, pages=(): M["clean_text"](None, t, pages)
split_lemma = ns["split_lemma"]
def_match = ns["_footnote_def_match"]


def refused(fn, *words):
    try:
        fn()
    except Refused as exc:
        return all(w in str(exc) for w in words), str(exc)
    except Exception as exc:  # any other exception is not the refusal
        return False, f"{type(exc).__name__}: {exc}"
    return False, "no exception"


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.records = []

    def emit(self, record):
        self.records.append(record)


# ---- (a) a letter mark and its definition
PAGE_A = "The river ran slowly[^a] by the mill.\n\n[^a]: A note about the river."
check(xs("The river ran slowly[^a] by the mill.", PAGE_A) == ["[a] A note about the river."],
      "a: [^a] with '[^a]: note' gives '[a] note'", xs("The river ran slowly[^a] by the mill.", PAGE_A))
check(def_match("[^a]: note").group(1) == "a" and def_match("[^12]: note").group(1) == "12",
      "a: the definition match gives the label as a string")
check(xs("Text[^q] here.", "Text[^q] here.\n\n[^q]: Second page of notes.") == ["[q] Second page of notes."],
      "a: the letter q works as well")

# ---- (b) a mark before the heading's closing bracket is passed over
check(split_lemma("[^b] Lo, the heading] and the rest") == ("[^b] Lo, the heading]", "and the rest"),
      "b: [^b] before the heading's ']' is passed over", split_lemma("[^b] Lo, the heading] and the rest"))
check(split_lemma("The head[^a]] rest") == ("The head[^a]]", "rest"), "b: a mark right before the closing bracket",
      split_lemma("The head[^a]] rest"))
check(split_lemma("[^3] Lo, the heading] and") == ("[^3] Lo, the heading]", "and"), "b: a digit mark still passed over")

# ---- (c) definition lines are cleaned out of the chunk text
cleaned = clean("First line.\n[^a]: a note\nSecond line.\n[^12]: another\nThird line.")
check("[^a]" not in cleaned and "[^12]" not in cleaned and "a note" not in cleaned, "c: letter and digit definition lines cleaned", cleaned)
check("First line." in cleaned and "Second line." in cleaned, "c: the text lines stay", cleaned)
check("[^j]: kept" in clean("[^j]: kept"), "c: [^j]: is not a definition line, kept")

# ---- (d) a letter defined twice on a page: refused, names the label
PAGE_D = "Body[^a] text.\n\n[^a]: first note\n\n[^a]: second note"
ok, msg = refused(lambda: extract("Body[^a] text.", PAGE_D), "a", "current page")
check(ok, "d: [^a] defined twice on the page raises NoteLabelRefused naming a and the page", msg)
cur_d = "Body text.[^b]\n\n[^b]: one"
nxt_d = "Next[^a]\n\n[^a]: x\n\n[^a]: y"
ok, msg = refused(lambda: extract(cur_d + "\n" + nxt_d, cur_d, nxt_d), "a", "next page")
check(ok, "d: the same on the next page, with a letter mark on it, names the next page", msg)
check(issubclass(Refused, ValueError), "d: NoteLabelRefused is a ValueError")

# ---- d2: a chunk crossing two pages with [^a] on each
cur2 = "First page text[^a] goes on.\n\n[^a]: note on page one."
nxt2 = "Second page text[^a] ends.\n\n[^a]: note on page two."
ok, msg = refused(lambda: extract(cur2 + "\n" + nxt2, cur2, nxt2), "a")
check(ok, "d2: [^a] on each of two pages raises NoteLabelRefused", msg)
ok, msg = refused(lambda: extract("Same page[^a] twice[^a].", "Same page[^a] twice[^a].\n\n[^a]: one note."), "a")
check(ok, "d2: [^a] twice in the text on ONE page raises", msg)
# three-page path
pages3 = ["P0 text[^a] here.\n\n[^a]: n0", "P1 text.", "P2 text[^a] here.\n\n[^a]: n2"]
segs = [(0, "P0 text[^a] here."), (1, "P1 text."), (2, "P2 text[^a] here.")]
ok, msg = refused(lambda: ns["footnotes_across_pages"](lambda t, c, n="": M["extract_footnotes"](None, t, c, n), segs, pages3), "a")
check(ok, "d2: footnotes_across_pages with [^a] on pages 0 and 2 raises", msg)

# ---- d3: digits and letters on one page
mixed = "Body[^1] and[^a] more.\n\n[^1]: one\n\n[^a]: letter"
ok, msg = refused(lambda: extract("Body[^1] and[^a] more.", mixed), "mixed", "current page")
check(ok, "d3: a page with [^1] and [^a] raises", msg)
ok, msg = refused(lambda: extract("Body[^1] more.", "Body[^1] more.\n\n[^1]: one\n\n[^b]: stray letter definition"), "mixed")
check(ok, "d3: a digit mark with a letter definition on the page raises", msg)

# ---- d4: digits keep their old behaviour across two pages
cur4 = "First page text[^1] goes on.\n\n[^1]: note on page one."
nxt4 = "Second page text[^1] ends.\n\n[^1]: note on page two."
got4 = xs(cur4 + "\n" + nxt4, cur4, nxt4)
check(got4 == ["[1] note on page one.", "[1] note on page two."], "d4: [^1] on each page still gives both pages' notes", got4)
got4b = xs("Alpha[^2] beta[^10] gamma[^1].", "Alpha[^2] beta[^10] gamma[^1].\n\n[^1]: one\n\n[^2]: two\n\n[^10]: ten")
check(got4b == ["[1] one", "[2] two", "[10] ten"], "d4: digits still sort by number", got4b)
dup = "Body[^1] text.\n\n[^1]: first one\n\n[^1]: second one"
check(xs("Body[^1] text.", dup) == ["[1] first one"], "d4: a digit defined twice still gives the first")

# ---- (e) mixed refs never raise anything but the refusal; (e2) letters in text order
try:
    out = extract("Body[^b] and[^a] and[^c].", "Body[^b] and[^a] and[^c].\n\n[^a]: A\n\n[^b]: B\n\n[^c]: C")
    check(out == ["[b] B", "[a] A", "[c] C"], "e: letter refs come out in text order", out)
except Exception as exc:
    check(False, "e: letters never raise a plain error", exc)
for text, page in (("X[^2] Y[^a].", "X[^2] Y[^a].\n\n[^2]: t\n\n[^a]: u"),):
    try:
        extract(text, page)
        check(False, "e: mixed refs are refused", "no exception")
    except Refused:
        check(True, "e: mixed digit and letter refs raise only NoteLabelRefused (never ValueError from int)")
    except Exception as exc:
        check(False, "e: mixed refs raise only NoteLabelRefused", exc)
out = xs("Wrap[^z] then[^a].", "Wrap[^z] then[^a].\n\n[^a]: A note\n\n[^z]: Z note")
check(out == ["[z] Z note", "[a] A note"], "e2: marks z then a, definitions a and z, give [z] then [a]", out)

# ---- (f) j, v, A, ab are not marks
for odd in ("[^j]", "[^v]", "[^A]", "[^ab]"):
    page = f"Text{odd} here.\n\n{odd}: not a note"
    check(extract(f"Text{odd} here.", page) == [], f"f: {odd} gives no note")
    check(clean(f"Text{odd} here.") == f"Text{odd} here.", f"f: {odd} text unchanged")
check(def_match("[^j]: x") is None and def_match("[^ab]: x") is None and def_match("[^A]: x") is None,
      "f: the definition match refuses j, ab, A")

# ---- (g) review fixes: a page is guarded only for a chunk that has a mark on it
cur_g = "Body[^1] text.\n\n[^1]: n1"
nxt_g = "Next[^1] here.\n\n[^1]: x\n\n[^b]: y"
ok, msg = refused(lambda: extract(cur_g + "\n" + nxt_g, cur_g, nxt_g), "mixed", "next page")
check(ok, "g1: a mark on the next page whose page has [^1] and [^b] raises (R3 on the next page)", msg)
dup_next = "Next page.\n\n[^a]: x\n\n[^a]: y"
got_g2 = xs(cur_g, cur_g, dup_next)
check(got_g2 == ["[1] n1"], "g2: no mark on the next page, which defines [^a] twice: no refusal", got_g2)
got_g3 = xs("No marks here at all.", "Nothing marked.\n\n[^a]: x\n\n[^a]: y")
check(got_g3 == [], "g3: no mark at all on a page that defines [^a] twice: no refusal", got_g3)
nxt_g4 = "Next[^a] here.\n\n[^a]: x\n\n[^a]: y"
ok, msg = refused(lambda: extract("Next[^a] here.", "Plain current page.", nxt_g4), "a", "next page")
check(ok, "g4: a letter mark on the next page, which defines [^a] twice, still raises", msg)
pages_g5 = ["P0 text[^1] here.\n\n[^1]: n0", "P1 text.", "P2 text[^1] here.\n\n[^1]: n2"]
segs_g5 = [(0, "P0 text[^1] here."), (1, "P1 text."), (2, "P2 text[^1] here.")]
try:
    got_g5 = ns["footnotes_across_pages"](lambda t, c, n="": M["extract_footnotes"](None, t, c, n), segs_g5, pages_g5)
except Exception as exc:
    got_g5 = f"EXC {type(exc).__name__}: {exc}"
check(got_g5 == ["[1] n0", "[1] n2"], "g5: footnotes_across_pages keeps a digit [^1] on pages 0 and 2", got_g5)
segs_g6 = [(0, "A[^a] then[^a]."), (1, "x"), (2, "y")]
ok, msg = refused(lambda: ns["footnotes_across_pages"](lambda t, c, n="": [], segs_g6, ["p", "q", "r"]), "twice on page 0")
check(ok, "g6: a letter twice in one segment says 'twice on page 0', not 'page 0 and page 0'", msg)

# run_batch with a stub for process_page. The engine is not built (it needs Weaviate): a plain object
# carries only the attributes run_batch reads, and the real run_batch is called on it.
with tempfile.TemporaryDirectory() as tmp:
    tp = pathlib.Path(tmp)
    (tp / "align").mkdir()
    for nm in ("p001", "p002"):
        (tp / "align" / f"{nm}_alignment.json").write_text("{}", encoding="utf-8")

    def stub_process_page(page_name, *_a):
        if page_name == "p001":
            raise Refused("letter note label [a] is defined twice on the current page")
        return 1

    eng = types.SimpleNamespace(process_page=stub_process_page, note_label_refusals=[], has_failures=False,
                                sentences_located=0, sentences_not_located=0)
    logging.disable(logging.CRITICAL)
    try:
        total = M["run_batch"](eng, str(tp), str(tp / "align"), "q", None, None, False, None, str(tp / "cache"))
    finally:
        logging.disable(logging.NOTSET)
check(len(eng.note_label_refusals) == 1 and "defined twice" in eng.note_label_refusals[0],
      "g7: run_batch counts one refused page", eng.note_label_refusals)
check(eng.has_failures is True, "g8: run_batch marks the run failed after a refusal", eng.has_failures)
check(total == 1, "g9: run_batch goes on to the next page and returns its chunks", total)

# ---- h: a refused page changes nothing. The real process_page runs on a fake engine and fake collections;
# every database and entity call goes into one event list, so the order can be asserted.
import json as _json


class _Filter:
    def __init__(self, text="f"):
        self.text = text

    def __and__(self, other):
        return _Filter(self.text + "&" + other.text)

    def equal(self, value):
        return _Filter(f"{self.text}={value}")

    @staticmethod
    def by_property(name):
        return _Filter(name)


ns["wvc"] = types.SimpleNamespace(query=types.SimpleNamespace(Filter=_Filter))
ns["weaviate"] = types.SimpleNamespace(
    util=types.SimpleNamespace(generate_uuid5=lambda key: f"uuid:{key}"),
    exceptions=types.SimpleNamespace(UnexpectedStatusCodeError=type("UnexpectedStatusCodeError", (Exception,), {})))
ns["json"] = _json
ns["hashlib"] = __import__("hashlib")
ns["os"] = os
ns["time"] = types.SimpleNamespace(sleep=lambda s: None)
ns["get_ollama_embedding"] = lambda *a, **k: None
os.environ["USE_CLIENT_SIDE_VECTORIZATION"] = "false"

PAGE_H = ("Alpha opens the first verse here.\n\n"
          "Beta opens the second verse[^a] here.\n\n"
          "Gamma opens the third verse here.\n\n"
          "[^a]: A note on the second verse.")
PAGE_H_BAD = PAGE_H.replace("second verse[^a] here", "second verse[^a] here and[^a] again")
STARTS_H = ["Alpha opens", "Beta opens", "Gamma opens"]


class _Data:
    def __init__(self, events):
        self.events = events
        self.inserted = []

    def delete_many(self, **kw):
        self.events.append("delete")

    def insert(self, **kw):
        self.events.append("insert")
        self.inserted.append(kw)

    def replace(self, **kw):
        self.events.append("replace")


class _Engine:
    sentences_located = 0
    sentences_not_located = 0
    has_failures = False

    def __init__(self, md):
        self.events = []
        self.md = md
        self.chunks = types.SimpleNamespace(data=_Data(self.events))

    def parse_page_info(self, name, override=None):
        return 1, 10

    def load_alignment_json(self, name, adir):
        path = adir / f"{name}_alignment.json"
        return _json.loads(path.read_text(encoding="utf-8")) if path.exists() else []

    def load_adjacent_markdown(self, name, qdir):
        return "", self.md, ""

    def slice_verse_text(self, context, start, stop, fallback):
        at = context.find(start)
        if at == -1:
            return None
        end = context.find(stop, at) if stop else -1
        return context[at:end if end != -1 else len(context)].strip()

    def extract_footnotes(self, text, cur, nxt=""):
        return M["extract_footnotes"](None, text, cur, nxt)

    def clean_text(self, text, pages=()):
        return M["clean_text"](None, text, pages)

    def process_sentences(self, verse_ref, text):
        return [{"text": text}], "lemma"

    def extract_verse_number(self, ref):
        return ref.split(":")[-1]

    def parse_verse_ref(self, ref):
        parts = ref.split(" ", 1)
        return parts[0], parts[1] if len(parts) > 1 else None

    def is_citation_mistake(self, name):
        return False

    def get_or_create_entity(self, *a):
        self.events.append("entity")
        return "e1"

    def extract_entities(self, text, previous_entities=None):
        self.events.append("extract")
        return [], []


def run_page(md, with_metadata=True, with_alignments=True):
    """Run the real process_page on one page; return (engine, result or the exception raised)."""
    with tempfile.TemporaryDirectory() as tmp:
        tp = pathlib.Path(tmp)
        if with_metadata:
            (tp / "page10_image1_metadata.json").write_text("{}", encoding="utf-8")
        if with_alignments:
            rows = [{"verse_ref": f"GENESIS 1:{n + 1}", "start_phrase": s} for n, s in enumerate(STARTS_H)]
            (tp / "page10_image1_alignment.json").write_text(_json.dumps(rows), encoding="utf-8")
        eng = _Engine(md)
        logging.disable(logging.CRITICAL)
        try:
            try:
                out = ns["process_page"](eng, "page10_image1", tp, tp, tp)
            except Exception as exc:
                out = exc
        finally:
            logging.disable(logging.NOTSET)
    return eng, out


eng_h, out_h = run_page(PAGE_H_BAD)
check(isinstance(out_h, Refused) and "GENESIS 1:2" in str(out_h),
      "h1: a page whose second verse has [^a] twice raises NoteLabelRefused naming that verse", out_h)
check(eng_h.events.count("delete") == 0, "h2: the refused page deleted nothing", eng_h.events)
check(eng_h.events.count("insert") == 0 and eng_h.events.count("replace") == 0,
      "h3: the refused page wrote no chunk (0 inserts, 0 replaces)", eng_h.events)
check(eng_h.events.count("entity") == 0 and eng_h.events.count("extract") == 0,
      "h4: the refused page created and extracted no entity", eng_h.events)

eng_i, out_i = run_page(PAGE_H)
check(out_i == 3 and eng_i.events.count("delete") == 1,
      "h5: the same page without the fault returns 3 and deletes exactly once", (out_i, eng_i.events))
check("insert" in eng_i.events and eng_i.events.index("delete") < eng_i.events.index("insert"),
      "h6: the delete comes before the first insert", eng_i.events)
check([k["properties"]["position_on_page"] for k in eng_i.chunks.data.inserted] == [0, 1, 2]
      and [k["properties"]["verse_ref"] for k in eng_i.chunks.data.inserted]
      == ["GENESIS 1:1", "GENESIS 1:2", "GENESIS 1:3"],
      "h7: three inserts in alignment order, position_on_page 0, 1, 2",
      [(k["properties"]["position_on_page"], k["properties"]["verse_ref"]) for k in eng_i.chunks.data.inserted])

eng_j, out_j = run_page(PAGE_H, with_metadata=False)
check(out_j == 0 and eng_j.events == ["delete"], "h8: a missing metadata file still deletes once and returns 0",
      (out_j, eng_j.events))
check(out_j == 0, "h9: a missing metadata file returns 0", out_j)
eng_k, out_k = run_page(PAGE_H, with_alignments=False)
check(out_k == 0 and eng_k.events == ["delete"], "h10: no alignments still deletes once and returns 0",
      (out_k, eng_k.events))
check(out_k == 0, "h11: no alignments returns 0", out_k)

print(f"checks {checks}, failures {failures}")
if checks != EXPECTED_CHECKS:
    print(f"FAIL check count: ran {checks}, wrote {EXPECTED_CHECKS}")
    sys.exit(1)
sys.exit(1 if failures else 0)
