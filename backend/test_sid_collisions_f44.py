"""F44 born test: two retrieved chunks with one label must not share sentence ids.

Run: python test_sid_collisions_f44.py   (from backend/, offline)

The fault: ingest builds sentence ids from the label alone, F28 lets two chunks
with one label both be stored, so one answer can hold EXODUS_36_8_S01 twice.
bot._build_chunks_by_sid keeps the LAST chunk per id; the frontend opens the
FIRST. sid_collisions.disambiguate_sentence_ids rewrites the colliding chunks'
ids; gill_search.search_gill calls it on its final results list.

Text below is invented ASCII. No Gill, Greek or Hebrew.
"""
import ast
import copy
import json
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

# bot.py only imports dotenv inside a __main__ block; stub it anyway so this
# file can never read a .env or reach for anything outside the process.
_stub = types.ModuleType("dotenv")
_stub.load_dotenv = lambda *a, **k: False
sys.modules.setdefault("dotenv", _stub)

from backend import bot  # noqa: E402
from backend import sid_collisions  # noqa: E402
from backend.sid_collisions import disambiguate_sentence_ids  # noqa: E402

checks = 0
failures = []


def check(name, cond, detail=""):
    global checks
    checks += 1
    if not cond:
        failures.append(name)
        print("FAIL: %s %s" % (name, detail))
    else:
        print("ok:   %s" % name)


def chunk(chunk_id, ref, vol, page, texts, label=None):
    label = label or ref.replace(" ", "_").replace(":", "_")
    return {
        "chunk_id": chunk_id,
        "verse_ref": ref,
        "vol": vol,
        "page": page,
        "content": " ".join(texts),
        "sentence_data": [
            {"sentence_id": "%s_S%02d" % (label, i), "text": t, "index": i}
            for i, t in enumerate(texts)
        ],
    }


def sids(c):
    return [s["sentence_id"] for s in c["sentence_data"]]


def texts(c):
    return [s["text"] for s in c["sentence_data"]]


# ---- 1. same label, different pages ---------------------------------------
A = chunk("aaaa-1", "EXODUS 36:8", 1, 622, ["alpha one.", "alpha two."])
B = chunk("bbbb-2", "EXODUS 36:8", 1, 640, ["bravo one.", "bravo two.", "bravo three."])
C = chunk("cccc-3", "EXODUS 36:9", 1, 641, ["charlie one."])
orig = copy.deepcopy([A, B, C])
res = disambiguate_sentence_ids([A, B, C])
allids = [s for c in res for s in sids(c)]
check("different pages: every id unique", len(allids) == len(set(allids)), allids)
check("different pages: A gets its own V/P segment",
      sids(res[0]) == ["EXODUS_36_8_V1P0622_S00", "EXODUS_36_8_V1P0622_S01"], sids(res[0]))
check("different pages: B gets its own V/P segment",
      sids(res[1]) == ["EXODUS_36_8_V1P0640_S00", "EXODUS_36_8_V1P0640_S01",
                       "EXODUS_36_8_V1P0640_S02"], sids(res[1]))
check("different pages: sentence text unchanged",
      texts(res[0]) == texts(A) and texts(res[1]) == texts(B))
check("different pages: input dicts not mutated", [A, B, C] == orig)
check("different pages: other fields carried over",
      all(res[i][k] == [A, B][i][k] for i in (0, 1)
          for k in ("chunk_id", "verse_ref", "vol", "page", "content")))
check("different pages: index fields unchanged",
      [s["index"] for s in res[0]["sentence_data"]] == [0, 1])

# ---- 2. same label, same vol and page: letters by chunk_id ----------------
P = chunk("zzzz-9", "EXODUS 36:8", 1, 622, ["papa one."])
Q = chunk("mmmm-5", "EXODUS 36:8", 1, 622, ["quebec one."])
r1 = disambiguate_sentence_ids([P, Q])
r2 = disambiguate_sentence_ids([Q, P])
by1 = {c["chunk_id"]: sids(c) for c in r1}
by2 = {c["chunk_id"]: sids(c) for c in r2}
check("same page: letters by sorted chunk_id (mmmm=A, zzzz=B)",
      by1 == {"mmmm-5": ["EXODUS_36_8_V1P0622A_S00"],
              "zzzz-9": ["EXODUS_36_8_V1P0622B_S00"]}, by1)
check("same page: swapping the input order gives the same ids", by1 == by2, (by1, by2))
check("same page: result keeps input order",
      [c["chunk_id"] for c in r1] == ["zzzz-9", "mmmm-5"]
      and [c["chunk_id"] for c in r2] == ["mmmm-5", "zzzz-9"])

# ---- 3. a third chunk with another label is untouched ---------------------
check("other label: same object, byte-identical",
      res[2] is C and json.dumps(res[2]) == json.dumps(orig[2]))

# ---- 4. a list with no collision is untouched -----------------------------
nocol = [chunk("n1", "GENESIS 1:1", 1, 10, ["one."]),
         chunk("n2", "GENESIS 1:2", 1, 11, ["two.", "three."])]
before = json.dumps(nocol)
out = disambiguate_sentence_ids(nocol)
check("no collision: json.dumps identical", json.dumps(out) == before)
check("no collision: every chunk is the same object",
      all(a is b for a, b in zip(out, nocol)))

# ---- 5. bot._build_chunks_by_sid sees the fault, and the fix --------------
fault = bot._build_chunks_by_sid([A, B])
check("fault visible: un-rewritten list, the later chunk overwrites the earlier",
      "alpha" not in fault["[EXODUS_36_8_S00]"]["gill"]
      and "bravo one." in fault["[EXODUS_36_8_S00]"]["gill"], fault["[EXODUS_36_8_S00]"])
fixed = bot._build_chunks_by_sid(res)
ok_each = True
for c in res[:2]:
    for sid in sids(c):
        ok_each = ok_each and fixed["[%s]" % sid]["gill"] == " ".join(texts(c))
check("fixed: every id maps to its own chunk's text", ok_each)
check("fixed: no id was lost (one key per sentence, plus the unrelated chunk)",
      len(fixed) == 2 + 3 + 1, sorted(fixed))

# ---- 6. every id-shape regex in the backend accepts the new id ------------
NEW_IDS = ["EXODUS_36_8_V1P0622_S01", "EXODUS_36_8_V1P0622A_S01",
           "NUMBERS_10_END_V7P1034B_S12", "JOB_1_1_VXPX_S00"]
OLD_ID = "EXODUS_36_8_S01"
WRAPS = [lambda i: i, lambda i: "[%s]" % i, lambda i: '"some quote" [%s]' % i,
         lambda i: "[%s, %s]" % (i, i), lambda i: "[%s-S03]" % i]
SID_MARK = re.compile(r"_S\\d")
PIN = {"bot.py": 5, "main.py": 1, "structured_answer.py": 1}
# Regexes that only test for the "_S<digit>" sign and never hold a whole id
# (F22's bot._CITE_SIGN_RE). Any other regex must read the old id "whole".
SIGN_ONLY = {("bot.py", r"_S\d")}


def source_regexes(fname):
    with open(os.path.join(HERE, fname), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and SID_MARK.search(node.value) and len(node.value) < 400:
            try:
                rx = re.compile(node.value)
            except re.error:
                continue
            if node.value not in [f[0] for f in found]:
                found.append((node.value, rx))
    return found


def reading(rx, sid):
    """How rx reads sid: "whole" if some wrapping's match holds the whole id,
    "sign" if it matches only part of it (a sign test such as F22's r'_S\d'),
    "none" if no wrapping matches at all."""
    part = False
    for w in WRAPS:
        m = rx.search(w(sid))
        if m and sid in m.group(0):
            return "whole"
        part = part or bool(m)
    return "sign" if part else "none"


# reading() itself: one regex of each kind, so a broken reading() cannot pass silently.
check("reading(): an id-shape regex reads the old id whole",
      reading(re.compile(r"\[[A-Z0-9_]+_S\d+\]"), OLD_ID) == "whole")
check("reading(): a sign test reads the old id as sign only",
      reading(re.compile(r"_S\d"), OLD_ID) == "sign")
check("reading(): a regex that cannot match reads none",
      reading(re.compile(r"ZZZ_Q\d"), OLD_ID) == "none")

for fname in ("bot.py", "main.py", "structured_answer.py"):
    found = source_regexes(fname)
    check("%s: %d id-shape regexes read from source (pinned %d)"
          % (fname, len(found), PIN[fname]), len(found) == PIN[fname],
          [f[0] for f in found])
    blind = [p for p, rx in found if reading(rx, OLD_ID) == "none"]
    check("%s: the probe sees the OLD id in every regex (else it proves nothing)"
          % fname, not blind, blind)
    partial = [p for p, rx in found if reading(rx, OLD_ID) == "sign" and (fname, p) not in SIGN_ONLY]
    check("%s: only a known sign test reads part of the old id" % fname,
          not partial, partial)
    bad = [(p, i, reading(rx, OLD_ID), reading(rx, i)) for p, rx in found
           for i in NEW_IDS if reading(rx, i) != reading(rx, OLD_ID)]
    check("%s: every regex reads the new id shapes as it reads the old id" % fname,
          not bad, bad)

# normalize_id_for_cmp lives inside bot(): it must not strip the new segment.
with open(os.path.join(HERE, "bot.py"), encoding="utf-8") as fh:
    bot_tree = ast.parse(fh.read())
norm_src = None
for node in ast.walk(bot_tree):
    if isinstance(node, ast.FunctionDef) and node.name == "normalize_id_for_cmp":
        norm_src = ast.unparse(node)
ns = {}
exec(norm_src, ns)  # noqa: S102 - the function text from bot.py itself
norm = ns["normalize_id_for_cmp"]
check("normalize_id_for_cmp keeps the V/P segment and only unpads S",
      norm("[EXODUS_36_8_V1P0622A_S01]") == "EXODUS_36_8_V1P0622A_S1"
      and norm("[EXODUS_36_08_V1P0622_S01]") == "EXODUS_36_8_V1P0622_S1")
check("normalize_id_for_cmp leaves V1P0622 unchanged (no zero stripped)",
      "V1P0622" in norm("[EXODUS_36_8_V1P0622_S01]").split("_"))
check("padded page: P0622 sorts before P1034 as a string, as main.py's sort sees it",
      "EXODUS_36_8_V1P0622_S01" < "EXODUS_36_8_V1P1034_S01"
      and "EXODUS_36_8_V1P622_S01" > "EXODUS_36_8_V1P1034_S01")

# ---- 7. guard: search_gill ends in the call, on every return -------------
with open(os.path.join(HERE, "gill_search.py"), encoding="utf-8") as fh:
    gs_tree = ast.parse(fh.read())
fn = [n for n in ast.walk(gs_tree)
      if isinstance(n, ast.AsyncFunctionDef) and n.name == "search_gill"][0]


def returns_with_prev(body, found):
    for i, st in enumerate(body):
        if isinstance(st, ast.Return):
            found.append((st, body[i - 1] if i else None))
        for field in ("body", "orelse", "finalbody"):
            sub = getattr(st, field, None)
            if isinstance(sub, list) and not isinstance(
                    st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                returns_with_prev(sub, found)
        for h in getattr(st, "handlers", []) or []:
            returns_with_prev(h.body, found)


rets = []
returns_with_prev(fn.body, rets)


def is_fix_call(st):
    return (isinstance(st, ast.Assign) and len(st.targets) == 1
            and isinstance(st.targets[0], ast.Name) and st.targets[0].id == "results"
            and isinstance(st.value, ast.Call)
            and getattr(st.value.func, "id", None) == "disambiguate_sentence_ids"
            and [getattr(a, "id", None) for a in st.value.args] == ["results"])


res_rets = [(r, p) for r, p in rets
            if isinstance(r.value, ast.Name) and r.value.id == "results"]
check("search_gill has exactly one `return results` of its own", len(res_rets) == 1,
      len(res_rets))
check("search_gill: every return of its own is `return results`",
      len(res_rets) == len(rets), len(rets))
check("search_gill: the statement just before each `return results` is the call",
      bool(res_rets) and all(p is not None and is_fix_call(p) for _, p in res_rets))
with open(os.path.join(HERE, "gill_search.py"), encoding="utf-8") as fh:
    gs_text = fh.read()
check("gill_search imports disambiguate_sentence_ids from .sid_collisions",
      "from .sid_collisions import disambiguate_sentence_ids" in gs_text)
gs_binds = []
for node in ast.walk(gs_tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
            and node.name == "disambiguate_sentence_ids":
        gs_binds.append(("def", node.lineno))
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        for a in node.names:
            if (a.asname or a.name) == "disambiguate_sentence_ids":
                gs_binds.append(("import", node.lineno))
    elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        tg = node.targets if isinstance(node, ast.Assign) else [node.target]
        for t in tg:
            if isinstance(t, ast.Name) and t.id == "disambiguate_sentence_ids":
                gs_binds.append(("assign", node.lineno))
check("gill_search binds the name exactly once, by that import (no shadowing def/assign)",
      [b[0] for b in gs_binds] == ["import"], gs_binds)
from backend import gill_search  # noqa: E402
check("gill_search.disambiguate_sentence_ids IS sid_collisions.disambiguate_sentence_ids",
      gill_search.disambiguate_sentence_ids is sid_collisions.disambiguate_sentence_ids)

# The real wiring: run search_gill itself over two stored chunks with one
# label. Stubbed: the engine is built with object.__new__ (no __init__, so no
# Weaviate connection), `chunks.query.fetch_objects` returns the two fake
# objects, and `_get_embedding` returns [0.0]. Everything else is the real code.
import asyncio  # noqa: E402


def fake_obj(uuid, ref, vol, page, texts_):
    sd = [{"sentence_id": "EXODUS_36_8_S%02d" % i, "text": t, "index": i}
          for i, t in enumerate(texts_)]
    return types.SimpleNamespace(uuid=uuid, references=None, metadata=None, properties={
        "content": " ".join(texts_), "verse_ref": ref, "page_number": page,
        "volume": vol, "scan_json": None, "footnotes": [],
        "sentence_data": json.dumps(sd), "lemma": ""})


def run_search(objs):
    class FakeQuery:
        async def fetch_objects(self, **kw):
            return types.SimpleNamespace(objects=objs)

    async def fake_embedding(text):
        return [0.0]

    eng = object.__new__(gill_search.GillSearchEngine)
    eng.chunks = types.SimpleNamespace(query=FakeQuery())
    eng._get_embedding = fake_embedding
    return asyncio.run(eng.search_gill("Exodus 36:8", entities=[], limit=5,
                                       original_query="Exodus 36:8"))


import contextlib  # noqa: E402
import io  # noqa: E402
with contextlib.redirect_stdout(io.StringIO()):
    wired = run_search([fake_obj("u-late", "EXODUS 36:8", 1, 1034, ["late one.", "late two."]),
                        fake_obj("u-early", "EXODUS 36:8", 1, 622, ["early one."])])
wired_ids = [s for c in wired for s in sids(c)]
check("search_gill itself: two stored chunks, one label -> unique ids in the result",
      len(wired_ids) == 3 and len(set(wired_ids)) == 3
      and all("_V1P" in s for s in wired_ids), wired_ids)
check("search_gill itself: a string sort of the new ids orders by page",
      sorted(wired_ids)[0].startswith("EXODUS_36_8_V1P0622")
      and sorted(wired_ids)[-1].startswith("EXODUS_36_8_V1P1034"), sorted(wired_ids))
with contextlib.redirect_stdout(io.StringIO()):
    wired_one = run_search([fake_obj("u-solo", "EXODUS 36:8", 1, 622, ["solo one."])])
check("search_gill itself: a lone chunk keeps its plain id",
      sids(wired_one[0]) == ["EXODUS_36_8_S00"], sids(wired_one[0]))
check("main.py takes its chunks from search_gill and nowhere else",
      len(re.findall(r"raw_results\s*=", open(os.path.join(HERE, "main.py"),
                                              encoding="utf-8").read())) == 1
      and "raw_results = await search_engine.search_gill(" in open(
          os.path.join(HERE, "main.py"), encoding="utf-8").read())

# ---- 8. the uniqueness assert fires ---------------------------------------
# Ids that do not have the _S<nn> shape cannot be rewritten; they stay equal.
X = chunk("x1", "ODD 1:1", 1, 5, ["x one."])
Y = chunk("y1", "ODD 1:1", 1, 6, ["y one."])
X["sentence_data"][0]["sentence_id"] = "NOSHAPE"
Y["sentence_data"][0]["sentence_id"] = "NOSHAPE"

def logged(fn_, *a):
    buf = io.StringIO()
    err = None
    result = None
    with contextlib.redirect_stdout(buf):
        try:
            result = fn_(*a)
        except Exception as e:  # noqa: BLE001 - the point is that none escapes
            err = e
    return result, err, buf.getvalue()


res8, err8, log8 = logged(disambiguate_sentence_ids, [X, Y])
check("legacy-shaped collision: no exception, the list comes back", err8 is None
      and res8 is not None and len(res8) == 2, err8)
check("legacy-shaped collision: one '[F44] ERROR' line naming the id and chunk_ids",
      log8.count("[F44] ERROR") == 1 and log8.startswith("[F44] ERROR")
      and "NOSHAPE" in log8 and "x1" in log8 and "y1" in log8, log8)
check("legacy-shaped collision: input untouched",
      X["sentence_data"][0]["sentence_id"] == "NOSHAPE")

saved = sid_collisions._SID_SHAPE
sid_collisions._SID_SHAPE = re.compile(r"^\0$")  # rewrite becomes a no-op
res8b, err8b, log8b = logged(disambiguate_sentence_ids,
                             [chunk("p1", "EXODUS 1:1", 1, 1, ["p."]),
                              chunk("p2", "EXODUS 1:1", 1, 2, ["q."])])
sid_collisions._SID_SHAPE = saved
check("rewrite neutralised: the leftover check still logs the shared id, no raise",
      err8b is None and "[F44] ERROR" in log8b and "EXODUS_1_1_S00" in log8b, (err8b, log8b))

_, _, log_ok = logged(disambiguate_sentence_ids, [A, B])
check("a successful rewrite logs nothing", log_ok == "", log_ok)

# ---- 8b. owners are chunks, not list positions -----------------------------
Dup1 = chunk("same-id", "EXODUS 36:8", 1, 622, ["twin one."])
Dup2 = copy.deepcopy(Dup1)
rd, ed, ld = logged(disambiguate_sentence_ids, [Dup1, Dup2])
check("the same chunk_id twice is ONE owner: no collision, same objects, no log",
      ed is None and rd[0] is Dup1 and rd[1] is Dup2 and ld == "", (ed, ld))
Other = chunk("other-id", "EXODUS 36:8", 1, 700, ["other one."])
rd2, ed2, ld2 = logged(disambiguate_sentence_ids, [Dup1, Dup2, Other])
check("the same chunk_id twice plus a real rival: both entries get the same new ids",
      ed2 is None and sids(rd2[0]) == sids(rd2[1]) == ["EXODUS_36_8_V1P0622_S00"]
      and sids(rd2[2]) == ["EXODUS_36_8_V1P0700_S00"] and ld2 == "", (sids(rd2[0]), ld2))
Inner = chunk("inner", "ODD 2:2", 1, 9, ["a.", "b."])
Inner["sentence_data"][1]["sentence_id"] = Inner["sentence_data"][0]["sentence_id"]
ri, ei, li = logged(disambiguate_sentence_ids, [Inner])
check("an id repeated inside ONE chunk is not a collision: untouched, not reported",
      ei is None and ri[0] is Inner and li == "", (ei, li))
ri2, ei2, li2 = logged(disambiguate_sentence_ids,
                       [Inner, chunk("zz", "OTHER 1:1", 1, 3, ["z."])])
check("... also when another chunk is present",
      ei2 is None and ri2[0] is Inner and li2 == "", (ei2, li2))
N1 = chunk(None, "EXODUS 36:8", 1, 622, ["nid one."])
N2 = chunk(None, "EXODUS 36:8", 1, 640, ["nid two."])
rn, en, ln = logged(disambiguate_sentence_ids, [N1, N2])
check("no chunk_id: owners fall back to list position, so these two collide and separate",
      en is None and ln == ""
      and sids(rn[0]) == ["EXODUS_36_8_V1P0622_S00"]
      and sids(rn[1]) == ["EXODUS_36_8_V1P0640_S00"], (en, ln))

# ---- 8c. missing vol/page ----------------------------------------------------
V1 = chunk("v1", "JOB 9:9", None, None, ["none one."])
V2 = chunk("v2", "JOB 9:9", 3, 12, ["some one."])
rv = disambiguate_sentence_ids([V1, V2])
check("vol and page None become X: JOB_9_9_VXPX_S00",
      sids(rv[0]) == ["JOB_9_9_VXPX_S00"] and sids(rv[1]) == ["JOB_9_9_V3P0012_S00"],
      [sids(c) for c in rv])
rp = disambiguate_sentence_ids([chunk("p5", "JOB 9:9", 1, 622, ["a."]),
                                chunk("p6", "JOB 9:9", 1, 1034, ["b."])])
check("colliding ids sort as strings in page order (P0622 before P1034)",
      sorted(s for c in rp for s in sids(c)) == [sids(rp[0])[0], sids(rp[1])[0]],
      [sids(c) for c in rp])

# ---- 9. odd shapes are left alone -----------------------------------------
odd = [{"chunk_id": "o1", "vol": 1, "page": 1, "verse_ref": "A 1:1",
        "sentence_data": "not a list"},
       {"chunk_id": "o2", "vol": 1, "page": 2, "verse_ref": "A 1:1",
        "sentence_data": [{"text": "no id"}]},
       {"chunk_id": "o3", "vol": 1, "page": 3, "verse_ref": "A 1:1",
        "sentence_data": []},
       {"chunk_id": "o4", "vol": 1, "page": 4, "verse_ref": "A 1:1"}]
check("odd sentence_data shapes: untouched, no error",
      disambiguate_sentence_ids(odd) == odd
      and all(a is b for a, b in zip(disambiguate_sentence_ids(odd), odd)))

# collision among three where two share a page: only that pair gets letters
T1 = chunk("t1", "JOB 1:1", 2, 50, ["one."])
T2 = chunk("t2", "JOB 1:1", 2, 50, ["two."])
T3 = chunk("t3", "JOB 1:1", 2, 51, ["three."])
r3 = disambiguate_sentence_ids([T3, T2, T1])
check("three colliding: letters only on the pair sharing a page",
      [sids(c) for c in r3] == [["JOB_1_1_V2P0051_S00"], ["JOB_1_1_V2P0050B_S00"],
                                ["JOB_1_1_V2P0050A_S00"]], [sids(c) for c in r3])
check("new segment is upper-case letters and digits only",
      all(re.fullmatch(r"[A-Z0-9_]+_S\d+", s) for c in r3 + res for s in sids(c)))

print()
print("-" * 70)
EXPECTED_CHECKS = 59
print("checks %d, fails %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d" % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
