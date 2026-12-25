"""F45: each sentence of a chunk is stamped with the file page it is printed on.

sentence_pages(raw_text, text_segments, sentences) places every sentence on a page
index of split_text_by_pages's segments, matching on whitespace-collapsed text.
split_is_sure says whether the cut is trustworthy at all (the 50-character anchor is
found exactly once). stamp_sentence_pages turns an index into a file page
(page_num + k) and stores it as sentence["page"].

Plain script (no pytest). Does NOT import ingest.py: it parses the source with ast and
execs only the module-level functions below. process_page is only parsed.

Run:  <venv python> -B -I test_sentence_pages_f45.py [path-to-ingest.py]
"""
import ast
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "ingest.py")
EXPECTED_CHECKS = 48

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


NEEDED = ("split_text_by_pages", "sentence_pages", "split_is_sure", "stamp_sentence_pages")
with open(SRC_PATH, encoding="utf-8") as fh:
    SRC = fh.read()
TREE = ast.parse(SRC)
ns = {}
found = {}
process_node = None
for node in TREE.body:
    if isinstance(node, ast.FunctionDef) and node.name in NEEDED:
        found.setdefault(node.name, []).append(node)
    if isinstance(node, ast.ClassDef) and node.name == "GillIngestionEngine":
        for sub in node.body:
            if isinstance(sub, ast.FunctionDef) and sub.name == "process_page":
                process_node = sub
for name in NEEDED:
    if len(found.get(name, [])) != 1:
        print(f"FAIL: {name} found {len(found.get(name, []))} times, want exactly once")
        sys.exit(1)
    exec(compile(ast.get_source_segment(SRC, found[name][0]), f"<{name}>", "exec"), ns)
if process_node is None:
    print("FAIL: process_page not found")
    sys.exit(1)
split_text_by_pages = ns["split_text_by_pages"]
sentence_pages = ns["sentence_pages"]
split_is_sure = ns["split_is_sure"]
stamp_sentence_pages = ns["stamp_sentence_pages"]


def sents(*texts):
    return [{"text": t, "index": i} for i, t in enumerate(texts)]


def run(pages, raw, *texts):
    segs = split_text_by_pages(raw, pages)
    return sentence_pages(raw, segs, sents(*texts))


# ---- sentence_pages
# one page: every sentence on index 0
p0 = "Alpha one sentence here. Beta second sentence here."
check(run([p0, ""], p0, "Alpha one sentence here.", "Beta second sentence here."), [0, 0],
      "a) one page: all sentences on page 0")

# sentence on page 1 of 2
pa = "Intro line.\nFirst sentence of the verse text."
pb = "Second sentence is over the page. Third sentence ends."
raw = "First sentence of the verse text.\nSecond sentence is over the page. Third sentence ends."
check(run([pa, pb], raw, "First sentence of the verse text.", "Second sentence is over the page.",
          "Third sentence ends."), [0, 1, 1], "b) sentence on page 1 of 2")

# three pages
q0 = "Head. Zed opens here."
q1 = "Yak middle page sentence one. Xen middle two."
q2 = "Wol last page sentence."
raw3 = "Zed opens here.\nYak middle page sentence one. Xen middle two.\nWol last page sentence."
segs3 = split_text_by_pages(raw3, [q0, q1, q2])
check([i for i, _ in segs3], [0, 1, 2], "c) three pages: three segments")
check(sentence_pages(raw3, segs3, sents("Zed opens here.", "Yak middle page sentence one.", "Xen middle two.",
                                        "Wol last page sentence.")), [0, 1, 1, 2],
      "c) three pages: indexes 0, 1, 1, 2")

# repeated sentence start text: the cursor must pick the later one
r0 = "Same start words here, first use."
r1 = "Same start words here, second use."
rawr = "Same start words here, first use.\nSame start words here, second use."
check(run([r0, r1], rawr, "Same start words here, first use.", "Same start words here, second use."), [0, 1],
      "d) repeated start text: the second occurrence is on page 1")
check(run(["Dup sentence text.", "Dup sentence text."], "Dup sentence text.\nDup sentence text.",
          "Dup sentence text.", "Dup sentence text."), [0, 1], "d) identical sentences land on their own pages")

# not found -> None, next one still found
nf = run([pa, pb], raw, "First sentence of the verse text.", "Qqqq not in the text at all zzzz.",
         "Third sentence ends.")
check(nf, [0, None, 1], "e) not found gives None and the next is still found")
# CHANGED (was: the first 12 characters locate it): the 12-character fallback is gone
check(run([pa, pb], raw, "Second sentence is NOT the same ending here"), [None],
      "e) no 12-character fallback: a 30-character miss is None")
check(run([pa, pb], raw, "Short zz"), [None], "e) a short key with no match is None")

# segments that do not join to raw_text -> all None
check(sentence_pages(raw, [(0, "something else"), (1, "entirely")], sents("First sentence of the verse text.")),
      [None], "f) segments that do not join to raw_text give all None")
check(sentence_pages(raw, [], sents("First sentence of the verse text.", "Third sentence ends.")), [None, None],
      "f) empty segments give all None")
check(sentence_pages(raw, split_text_by_pages(raw, [pa, pb]), []), [], "f) no sentences give an empty list")

# empty key
check(run([pa, pb], raw, "", "   ", "Third sentence ends."), [None, None, 1], "g) an empty or blank key gives None")
check(len(run([pa, pb], raw, "a", "First sentence of the verse text.", "")), 3, "h) same length as sentences")

# the review's newline-join case: clean_text joins "unto\nMoses" into "unto Moses"
n0 = "Head.\nHe wrote: And the Lord spoke of old."
n1 = "And the Lord said unto\nMoses go up."
rawn = "He wrote: And the Lord spoke of old.\nAnd the Lord said unto\nMoses go up."
check(run([n0, n1], rawn, "He wrote: And the Lord spoke of old.", "And the Lord said unto Moses go up."), [0, 1],
      "j) a sentence whose key spans a line join (review case) is on page 1")
# whitespace runs in the raw text collapse too
check(run(["Head.\nAlpha   beta\n\ngamma delta epsilon zeta eta theta.", "Iota kappa."],
          "Alpha   beta\n\ngamma delta epsilon zeta eta theta.\nIota kappa.",
          "Alpha beta gamma delta epsilon zeta eta theta.", "Iota kappa."), [0, 1],
      "j) runs of spaces and newlines collapse to one space")

# a sentence text that itself holds runs of whitespace is collapsed the same way
check(run(["Head.\nAlpha beta gamma delta epsilon zeta eta theta.", "Iota kappa."],
          "Alpha beta gamma delta epsilon zeta eta theta.\nIota kappa.",
          "Alpha  beta\ngamma delta epsilon zeta eta theta.", "Iota\n kappa."), [0, 1],
      "j) whitespace runs inside the sentence text are collapsed too")

# a repeat of the NEXT sentence's opening inside the previous sentence (no newline)
m0 = "Head.\nStart: Go and tell the people now, and more."
m1 = "Go and tell the people now, and more words."
rawm = "Start: Go and tell the people now, and more.\nGo and tell the people now, and more words."
check(run([m0, m1], rawm, "Start: Go and tell the people now, and more.", "Go and tell the people now, and more words."),
      [0, 1], "k) opening of the next sentence repeated inside the previous one: the full-form cursor skips it")
# the previous sentence only matches by its key (text changed in its tail): cursor = c + len(key)
t0 = "Head.\nAlpha beta gamma delta epsilon zeta eta [12] theta."
t1 = "Iota kappa lambda mu nu xi omicron."
rawt = "Alpha beta gamma delta epsilon zeta eta [12] theta.\nIota kappa lambda mu nu xi omicron."
check(run([t0, t1], rawt, "Alpha beta gamma delta epsilon zeta eta theta.", "Iota kappa lambda mu nu xi omicron."),
      [0, 1], "k) a sentence matched by its key only still advances the cursor")

# short sentences (under 12 characters)
check(run(["Head.\nIt is so. Yes.", "No way at all."], "It is so. Yes.\nNo way at all.",
          "It is so.", "Yes.", "No way at all."), [0, 0, 1], "l) short sentences are located")

# text clean_text changed beyond whitespace (a removed character): not matched, next one found
check(run([pa, pb], raw, "Fiirst sentence of the verse text.", "Third sentence ends."), [None, 1],
      "m) a sentence changed beyond whitespace is None and the next one is found")

# ---- split_is_sure
A50 = "Unique anchor text for the verse, long enough to be fifty chars."
check(split_is_sure(A50, ["Head\n" + A50, "More."]), True, "n) anchor found once: True")
check(split_is_sure("Qqq not found anywhere in these pages at all, fifty chars or so.", ["abc", "def"]),
      False, "n) anchor not found: False")
check(split_is_sure(A50, [A50 + " x", A50 + " y"]), False, "n) anchor found twice: False")
check(split_is_sure("a" * 60, ["a" * 70, "b"]), False, "n) overlapping repeat of the anchor: False")
check(split_is_sure("", ["abc", "def"]), False, "n) empty raw text: False")
check(split_is_sure("short exact text", ["x short exact text y", "z"]), True, "n) a text under 50 characters is its own anchor")


# ---- stamp_sentence_pages, by value
def stamp(ks, page_num=100, n_pages=3):
    data = [{"sentence_id": f"S{i}", "text": "t"} for i in range(len(ks))]
    counts = stamp_sentence_pages(data, ks, page_num, n_pages)
    return [d.get("page", "none") for d in data], counts


check(stamp([0, 1, 2]), ([100, 101, 102], (3, 0)), "o) k 0, 1, n_pages-1 give page_num + k")
check(stamp([None]), (["none"], (0, 1)), "o) k None: no page key, counted not located")
check(stamp([-1]), (["none"], (0, 1)), "o) k -1: no page key")
check(stamp([3]), (["none"], (0, 1)), "o) k == n_pages: no page key")
check(stamp([True]), (["none"], (0, 1)), "o) k True (a bool): no page key")
check(stamp([False]), (["none"], (0, 1)), "o) k False (a bool): no page key")
check(stamp([1.0]), (["none"], (0, 1)), "o) k 1.0 (a float): no page key")
check(stamp([0, None, 2, 7, 1], page_num=5, n_pages=3), ([5, "none", 7, "none", 6], (3, 2)),
      "o) a mix: the pages and the two counts")
check(stamp([]), ([], (0, 0)), "o) no sentences: (0, 0)")

# ---- process_page, structurally (ast)
calls = {}
for node in ast.walk(process_node):
    if isinstance(node, ast.Call):
        fn = node.func
        nm = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else None)
        calls.setdefault(nm, []).append(node)
NAMES = ("split_is_sure", "sentence_pages", "stamp_sentence_pages", "process_sentences", "clean_text")
for nm in NAMES:
    check(len(calls.get(nm, [])), 1, f"p) process_page calls {nm} exactly once")
if all(len(calls.get(nm, [])) == 1 for nm in NAMES):
    line = {nm: calls[nm][0].lineno for nm in NAMES}
    check(line["stamp_sentence_pages"] > line["sentence_pages"] > line["process_sentences"], True,
          "p) order: process_sentences, then sentence_pages, then stamp_sentence_pages")
    guarded = False
    for node in ast.walk(process_node):
        if isinstance(node, ast.If):
            test_calls = [n for n in ast.walk(node.test) if isinstance(n, ast.Call)
                          and isinstance(n.func, ast.Name) and n.func.id == "split_is_sure"]
            in_body = any(n is calls["sentence_pages"][0] for stmt in node.body for n in ast.walk(stmt))
            in_else = any(n is calls["sentence_pages"][0] for stmt in node.orelse for n in ast.walk(stmt))
            if test_calls and in_body and not in_else:
                guarded = True
    check(guarded, True, "p) sentence_pages runs only when split_is_sure is true")
    arg_names = [a.id for a in calls["sentence_pages"][0].args if isinstance(a, ast.Name)]
    check(arg_names[:1], ["raw_commentary_text"], "p) sentence_pages is given the text saved before clean_text")
    check(any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "raw_commentary_text"
                                                 for t in n.targets) and n.lineno < line["clean_text"]
              for n in ast.walk(process_node)), True, "p) raw_commentary_text is assigned before clean_text runs")
    check(", ".join(ast.unparse(a) for a in calls["stamp_sentence_pages"][0].args[2:]), "page_num, len(page_texts)",
          "p) stamp_sentence_pages gets page_num and len(page_texts)")
seg = ast.get_source_segment(SRC, process_node)
check("sentences_located +=" in seg and "sentences_not_located +=" in seg, True,
      "p) both counters are increased in process_page")
check("not located" in SRC and "sentences_located" in SRC, True, "p) located and not-located totals are logged")

finish()
