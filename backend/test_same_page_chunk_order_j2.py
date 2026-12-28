"""J2 born test: two chunks on one vol+page get their letters in PAGE order.

Run (from the worktree root, offline):
    python -B -I backend/test_same_page_chunk_order_j2.py [dir-with-mutant-files]

The fault: chunk identity is label + volume + page + index (F28), so two chunks
with one label can sit on one page. sid_collisions gave them A, B in sorted
chunk_id order, and chunk_id is a hash, so the second paragraph could be "A".
ingest now stores position_on_page (the alignment-list index), gill_search
returns it, sid_collisions sorts by it.

Optional argument: a folder holding any of sid_collisions.py, gill_search.py,
ingest.py, setup_weaviate_schema.py (flat). A file found there is used in
place of the real one. This is how the mutants are tested; no real file is
ever edited.

Text below is invented ASCII.
"""
import ast
import contextlib
import importlib.util
import io
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MUT = sys.argv[1] if len(sys.argv) > 1 else None

REAL = {
    "sid_collisions.py": os.path.join(ROOT, "backend", "sid_collisions.py"),
    "gill_search.py": os.path.join(ROOT, "backend", "gill_search.py"),
    "ingest.py": os.path.join(ROOT, "pipeline", "scripts", "ingest.py"),
    "setup_weaviate_schema.py": os.path.join(
        ROOT, "pipeline", "scripts", "setup_weaviate_schema.py"),
    "main.py": os.path.join(ROOT, "backend", "main.py"),
    "copy_test_to_prod.py": os.path.join(
        ROOT, "pipeline", "scripts", "copy_test_to_prod.py"),
}


def path_of(name):
    if MUT and os.path.exists(os.path.join(MUT, name)):
        return os.path.join(MUT, name)
    return REAL[name]


def tree_of(name):
    with open(path_of(name), "r", encoding="utf-8") as f:
        return ast.parse(f.read())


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


spec = importlib.util.spec_from_file_location("sid_collisions_under_test",
                                              path_of("sid_collisions.py"))
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)
disambiguate = sc.disambiguate_sentence_ids


def chunk(chunk_id, pos, page=622, vol=1, label="EXODUS_36_8", text="x."):
    c = {
        "chunk_id": chunk_id,
        "verse_ref": "EXODUS 36:8",
        "vol": vol,
        "page": page,
        "content": text,
        "sentence_data": [{"sentence_id": "%s_S00" % label, "text": text,
                           "index": 0}],
    }
    if pos != "absent":
        c["position_on_page"] = pos
    return c


def sid(c):
    return c["sentence_data"][0]["sentence_id"]


def run(chunks):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out = disambiguate(chunks)
    return out, buf.getvalue()


def letters(out):
    return {c["chunk_id"]: sid(c) for c in out}


# ---- 1. two chunks, chunk_id order is the REVERSE of position order --------
first = chunk("zzzz-9", 0, text="first paragraph.")
second = chunk("aaaa-1", 1, text="second paragraph.")
o1, p1 = run([first, second])
o2, p2 = run([second, first])
check("two chunks: position 0 gets A despite the larger chunk_id (input 1)",
      letters(o1) == {"zzzz-9": "EXODUS_36_8_V1P0622A_S00",
                      "aaaa-1": "EXODUS_36_8_V1P0622B_S00"}, letters(o1))
check("two chunks: same letters when the input order is swapped",
      letters(o2) == letters(o1), (letters(o1), letters(o2)))
check("two chunks: nothing printed when positions are all present",
      p1 == "" and p2 == "", (p1, p2))

# ---- 2. three chunks, positions 2,0,1, chunk_ids in another order ----------
t_a = chunk("c-1", 2)
t_b = chunk("c-2", 0)
t_c = chunk("c-3", 1)
o3, p3 = run([t_a, t_b, t_c])
check("three chunks: letters follow positions (0=A, 1=B, 2=C)",
      letters(o3) == {"c-2": "EXODUS_36_8_V1P0622A_S00",
                      "c-3": "EXODUS_36_8_V1P0622B_S00",
                      "c-1": "EXODUS_36_8_V1P0622C_S00"}, letters(o3))
check("three chunks: result keeps the input order",
      [c["chunk_id"] for c in o3] == ["c-1", "c-2", "c-3"])

# ---- 3. one chunk without position_on_page ---------------------------------
m_a = chunk("zzzz-9", 0)
m_b = chunk("aaaa-1", "absent")
o4, p4 = run([m_a, m_b])
check("one missing: letters follow chunk_id (aaaa=A, zzzz=B)",
      letters(o4) == {"aaaa-1": "EXODUS_36_8_V1P0622A_S00",
                      "zzzz-9": "EXODUS_36_8_V1P0622B_S00"}, letters(o4))
check("one missing: the [J2] order unknown line is printed, once, exact",
      p4.strip() == "[J2] order unknown on vol 1 page 0622: "
      "position_on_page missing for 1 of 2 chunks; letters follow chunk_id",
      repr(p4))
m_c = chunk("mmmm-5", None)
o4b, p4b = run([m_a, m_c])
check("None position counts as missing",
      "[J2] order unknown" in p4b and "missing for 1 of 2" in p4b, repr(p4b))
# a bool is an int in Python; True must not count as position 1
b_a = chunk("zzzz-9", 0)
b_b = chunk("aaaa-1", True)
o4c, p4c = run([b_a, b_b])
check("bool position is unknown: letters follow chunk_id (aaaa=A, zzzz=B)",
      letters(o4c) == {"aaaa-1": "EXODUS_36_8_V1P0622A_S00",
                       "zzzz-9": "EXODUS_36_8_V1P0622B_S00"}, letters(o4c))
check("bool position is unknown: the [J2] order unknown line is printed",
      "[J2] order unknown" in p4c and "missing for 1 of 2" in p4c, repr(p4c))

# ---- 4. equal positions ----------------------------------------------------
e_a = chunk("zzzz-9", 3)
e_b = chunk("aaaa-1", 3)
o5, p5 = run([e_a, e_b])
check("equal positions: letters follow chunk_id",
      letters(o5) == {"aaaa-1": "EXODUS_36_8_V1P0622A_S00",
                      "zzzz-9": "EXODUS_36_8_V1P0622B_S00"}, letters(o5))
check("equal positions: the [J2] ERROR line is printed",
      "[J2] ERROR two chunks claim position 3 on vol 1 page 0622" in p5,
      repr(p5))

# ---- 5. cross-page case unchanged ------------------------------------------
x_a = chunk("zzzz-9", 0, page=622)
x_b = chunk("aaaa-1", 0, page=640)
o6, p6 = run([x_a, x_b])
check("cross-page: no letters, the page is in the id",
      letters(o6) == {"zzzz-9": "EXODUS_36_8_V1P0622_S00",
                      "aaaa-1": "EXODUS_36_8_V1P0640_S00"}, letters(o6))
check("cross-page: nothing printed (same position on different pages is fine)",
      p6 == "", repr(p6))

# ---- 6. main.py's sort key, copied by ast ----------------------------------
main_tree = tree_of("main.py")
first_sid_def = None
sort_key = None
for node in ast.walk(main_tree):
    if isinstance(node, ast.FunctionDef) and node.name == "_first_sid":
        first_sid_def = node
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "sort"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "raw_results"):
        for kw in node.keywords:
            if kw.arg == "key" and isinstance(kw.value, ast.Lambda):
                sort_key = kw.value
check("main.py: found _first_sid and the raw_results.sort key lambda",
      first_sid_def is not None and sort_key is not None)
ns = {}
exec(compile(ast.Module(body=[first_sid_def], type_ignores=[]),
             "main_first_sid", "exec"), ns)
# Same verse label on both chunks, so verse_sort_key is one constant; _ref_order
# is empty as for a non-range query.
ns["verse_sort_key"] = lambda ref, order: 0
ns["_ref_order"] = {}
key_fn = eval(compile(ast.Expression(body=sort_key), "main_key", "eval"), ns)
for label, src in (("input A,B", [first, second]), ("input B,A", [second, first])):
    out, _ = run(src)
    ordered = sorted(out, key=key_fn)
    check("main.py sort key puts position 0 first (%s)" % label,
          ordered[0]["chunk_id"] == "zzzz-9"
          and ordered[1]["chunk_id"] == "aaaa-1",
          [c["chunk_id"] for c in ordered])
out3, _ = run([t_a, t_b, t_c])
check("main.py sort key orders three chunks by position",
      [c["chunk_id"] for c in sorted(out3, key=key_fn)]
      == ["c-2", "c-3", "c-1"])

# ---- 7. source checks ------------------------------------------------------
gs = tree_of("gill_search.py")

# chunk_return_properties, exec'd from the source
crp_def = None
for node in gs.body:
    if isinstance(node, ast.FunctionDef) and node.name == "chunk_return_properties":
        crp_def = node
check("gill_search: module-level chunk_return_properties found",
      crp_def is not None)
crp_ns = {}
exec(compile(ast.Module(body=[crp_def], type_ignores=[]), "crp", "exec"),
     crp_ns)
BASE = ["content", "verse_ref", "page_number", "volume", "scan_json",
        "footnotes", "sentence_data", "lemma"]
check("chunk_return_properties(False) is the old list, no position_on_page",
      crp_ns["chunk_return_properties"](False) == BASE,
      crp_ns["chunk_return_properties"](False))
check("chunk_return_properties(True) adds position_on_page after page_number",
      crp_ns["chunk_return_properties"](True)
      == BASE[:3] + ["position_on_page"] + BASE[3:],
      crp_ns["chunk_return_properties"](True))

# the two fetch calls (hybrid, fetch_direct_all) pass the function, no literal
fetch_calls = []
fetch_kinds = []
for node in ast.walk(gs):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "hybrid"
            and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "query"
            and isinstance(node.func.value.value, ast.Attribute)
            and node.func.value.value.attr == "chunks"):
        fetch_calls.append(node)
        fetch_kinds.append("hybrid")
    elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "fetch_direct_all"):
        fetch_calls.append(node)
        fetch_kinds.append("fetch_direct_all")
check("gill_search: two chunk fetch calls (hybrid, fetch_direct_all) found",
      sorted(fetch_kinds) == ["fetch_direct_all", "hybrid"],
      fetch_kinds)


def _rp_call(call):
    for kw in call.keywords:
        if kw.arg == "return_properties":
            v = kw.value
            if (isinstance(v, ast.Call) and isinstance(v.func, ast.Name)
                    and v.func.id == "chunk_return_properties"):
                return v
    return None


check("gill_search: both fetch calls pass return_properties="
      "chunk_return_properties(...)",
      len(fetch_calls) == 2 and all(_rp_call(c) is not None
                                    for c in fetch_calls))
check("gill_search: no string literal position_on_page in either call",
      len(fetch_calls) == 2 and not any(
          isinstance(n, ast.Constant) and n.value == "position_on_page"
          for c in fetch_calls for n in ast.walk(c)))
check("gill_search: neither call passes a literal True to "
      "chunk_return_properties",
      len(fetch_calls) == 2 and all(
          _rp_call(c) is not None and not any(
              isinstance(a, ast.Constant) for a in _rp_call(c).args)
          for c in fetch_calls))

# per-copy check, method exec'd by ast, fake engine with fake copies
import asyncio  # noqa: E402

meth = None
for node in ast.walk(gs):
    if (isinstance(node, ast.AsyncFunctionDef)
            and node.name == "_has_position_on_page"):
        meth = node
check("gill_search: _has_position_on_page found", meth is not None)
CLOCK = [1000.0]  # the fake time.monotonic() the method reads
mns = {"asyncio": asyncio,
       "time": types.SimpleNamespace(monotonic=lambda: CLOCK[0])}
exec(compile(ast.Module(body=[meth], type_ignores=[]), "hp", "exec"), mns)
has_pos = mns["_has_position_on_page"]


class _Prop:
    def __init__(self, name):
        self.name = name


class _Cfg:
    def __init__(self, names):
        self.properties = [_Prop(n) for n in names]


class _Config:
    def __init__(self, names=None, exc=None):
        self.names, self.exc, self.calls = names, exc, 0

    async def get(self):
        self.calls += 1
        if self.exc:
            raise self.exc
        return _Cfg(self.names)


class _Collections:
    def __init__(self, config):
        self.config_obj = config
        self.asked = []

    def get(self, name):
        self.asked.append(name)
        return types.SimpleNamespace(config=self.config_obj)


class _Client:
    def __init__(self, config):
        self.collections = _Collections(config)


class _Copies:
    def __init__(self, pairs, deadline_s=5.0):
        self.pairs, self.deadline_s = pairs, deadline_s

    def connected_clients(self):
        if isinstance(self.pairs, Exception):
            raise self.pairs
        return list(self.pairs)


def _pair(name, config):
    return (types.SimpleNamespace(name=name), _Client(config))


def _engine(pairs):
    eng = types.SimpleNamespace()
    eng.copies = _Copies(pairs)
    eng.chunks = types.SimpleNamespace(name="CommentaryChunk")
    eng.POSITION_RECHECK_S = 300.0
    return eng


def _call(eng):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        val = asyncio.run(has_pos(eng))
    return val, buf.getvalue()


HAS = ["content", "page_number", "position_on_page"]
LACKS = ["content", "page_number"]

# a. both copies have it
ca1, ca2 = _Config(names=HAS), _Config(names=HAS)
ra = _call(_engine([_pair("A", ca1), _pair("B", ca2)]))
check("J2 copies: two copies, both have it -> True",
      ra == (True, "") and ca1.calls == 1 and ca2.calls == 1, ra)

# b. second copy lacks it
cb1, cb2 = _Config(names=HAS), _Config(names=LACKS)
rb = _call(_engine([_pair("A", cb1), _pair("B", cb2)]))
check("J2 copies: one copy of two lacks the property -> False, "
      "the printed line names that copy",
      rb[0] is False and cb2.calls == 1
      and rb[1].strip() == "[J2] copy B: CommentaryChunk has no "
      "position_on_page; same-page order unknown, checked again in 300 s",
      rb)

# c. one copy's config.get raises
cc1, cc2 = _Config(names=HAS), _Config(exc=RuntimeError("secret-detail"))
rc = _call(_engine([_pair("A", cc1), _pair("B", cc2)]))
check("J2 copies: one copy's config.get raises -> False, the line has the "
      "type name, not the message",
      rc[0] is False and "RuntimeError" in rc[1]
      and "secret-detail" not in rc[1]
      and rc[1].strip() == "[J2] copy B: could not read the properties of "
      "CommentaryChunk (RuntimeError); not requesting position_on_page", rc)

# d. no copy connected: False, nothing cached, later call finds it
eng_d = _engine([])
rd = _call(eng_d)
cd = _Config(names=HAS)
eng_d.copies.pairs = [_pair("A", cd)]
rd2 = _call(eng_d)
check("J2 copies: no copy connected -> False, one line, nothing cached "
      "(a later call with a copy connected returns True)",
      rd[0] is False and getattr(eng_d, "_has_position", None) is not None
      and rd2 == (True, "") and cd.calls == 1
      and rd[1].strip() == "[J2] no Weaviate copy connected; not "
      "requesting position_on_page", (rd, rd2))
eng_d0 = _engine([])
_call(eng_d0)
check("J2 copies: no copy connected -> self._has_position still unset",
      getattr(eng_d0, "_has_position", None) is None)

# e. same set twice: one read per copy in all
ce1, ce2 = _Config(names=HAS), _Config(names=HAS)
eng_e = _engine([_pair("A", ce1), _pair("B", ce2)])
re1, re2 = _call(eng_e), _call(eng_e)
check("J2 copies: same set of copies twice -> config.get once per copy "
      "in all (cached)",
      re1[0] is True and re2[0] is True and ce1.calls == 1
      and ce2.calls == 1, (ce1.calls, ce2.calls))

# f. a copy connects later: checked again
cf1, cf2 = _Config(names=HAS), _Config(names=LACKS)
eng_f = _engine([_pair("A", cf1)])
rf1 = _call(eng_f)
eng_f.copies.pairs = [_pair("A", cf1), _pair("B", cf2)]
rf2 = _call(eng_f)
check("J2 copies: a copy connects later (set changes) -> checked again, "
      "the new copy's lack is seen",
      rf1[0] is True and rf2[0] is False and cf2.calls == 1, (rf1, rf2))

# g. never raises
rg = _call(_engine(RuntimeError("boom")))
check("J2 copies: connected_clients() itself raises -> False, never raises",
      rg[0] is False and "boom" not in rg[1], rg)

# h. a failed read: "no" stands for the recheck time, then the copy is read again
ch = _Config(exc=TimeoutError())
eng_h = _engine([_pair("A", ch)])
CLOCK[0] = 1000.0
rh1 = _call(eng_h)
CLOCK[0] = 1299.0
rh2 = _call(eng_h)
calls_h_mid = ch.calls
ch.exc, ch.names = None, HAS
CLOCK[0] = 1301.0
rh3 = _call(eng_h)
check("J2 copies: a failed read -> False, not read again before 300 s, "
      "read again after and then True",
      rh1[0] is False and rh2[0] is False and calls_h_mid == 1
      and rh3[0] is True and ch.calls == 2, (rh1, rh2, rh3, ch.calls))

# i. a copy that lacks it and is loaded again: seen after the recheck time
ci = _Config(names=LACKS)
eng_i = _engine([_pair("A", ci)])
CLOCK[0] = 2000.0
ri1 = _call(eng_i)
ci.names = HAS
CLOCK[0] = 2299.0
ri2 = _call(eng_i)
calls_i_mid = ci.calls
CLOCK[0] = 2301.0
ri3 = _call(eng_i)
check("J2 copies: lacks it, then loaded again -> False until 300 s, then "
      "True for the same set of copies",
      ri1[0] is False and ri2[0] is False and calls_i_mid == 1
      and ri3[0] is True and ci.calls == 2, (ri1, ri2, ri3, ci.calls))

# j. a "yes" is not read again when time passes
cj = _Config(names=HAS)
eng_j = _engine([_pair("A", cj)])
CLOCK[0] = 3000.0
rj1 = _call(eng_j)
CLOCK[0] = 30000.0
rj2 = _call(eng_j)
check("J2 copies: a True stands for the same set however long it is",
      rj1[0] is True and rj2[0] is True and cj.calls == 1, (rj1, rj2))

# k. the real module: time imported at module level, the class sets a
#    positive POSITION_RECHECK_S
mod_time = any(isinstance(n, ast.Import)
               and any(a.name == "time" for a in n.names) for n in gs.body)
recheck_vals = [n.value.value for c in gs.body
                if isinstance(c, ast.ClassDef) and c.name == "GillSearchEngine"
                for n in c.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "POSITION_RECHECK_S"
                        for t in n.targets)
                and isinstance(n.value, ast.Constant)]
check("gill_search: module imports time; GillSearchEngine.POSITION_RECHECK_S "
      "is a positive number",
      mod_time and len(recheck_vals) == 1
      and isinstance(recheck_vals[0], (int, float))
      and not isinstance(recheck_vals[0], bool) and recheck_vals[0] > 0,
      (mod_time, recheck_vals))

# N3: connect resets the cached answer after it rebinds self.chunks
conn = None
for node in ast.walk(gs):
    if isinstance(node, ast.AsyncFunctionDef) and node.name == "connect":
        if any(isinstance(t, ast.Attribute) and t.attr == "chunks"
               for s in ast.walk(node) if isinstance(s, ast.Assign)
               for t in s.targets):
            conn = node


def _self_assign(stmt, attr):
    return (isinstance(stmt, ast.Assign) and any(
        isinstance(t, ast.Attribute) and t.attr == attr
        and isinstance(t.value, ast.Name) and t.value.id == "self"
        for t in stmt.targets))


i_chunks = i_reset = None
if conn is not None:
    for i, stmt in enumerate(conn.body):
        if _self_assign(stmt, "chunks") and i_chunks is None:
            i_chunks = i
        if (_self_assign(stmt, "_has_position")
                and isinstance(stmt.value, ast.Constant)
                and stmt.value.value is None):
            i_reset = i
check("gill_search: connect sets self._has_position = None after "
      "self.chunks is assigned",
      i_chunks is not None and i_reset is not None and i_reset > i_chunks,
      (i_chunks, i_reset))

result_dicts = []
for node in ast.walk(gs):
    if isinstance(node, ast.Dict):
        keys = {k.value: v for k, v in zip(node.keys, node.values)
                if isinstance(k, ast.Constant)}
        if "chunk_id" in keys:
            result_dicts.append(keys)


def is_get_position(v):
    return (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute)
            and v.func.attr == "get" and len(v.args) >= 1
            and isinstance(v.args[0], ast.Constant)
            and v.args[0].value == "position_on_page"
            and isinstance(v.func.value, ast.Attribute)
            and v.func.value.attr == "properties")


check("gill_search: every dict carrying chunk_id carries position_on_page "
      "from obj.properties.get",
      len(result_dicts) >= 1 and all(
          "position_on_page" in d and is_get_position(d["position_on_page"])
          for d in result_dicts), len(result_dicts))

ig = tree_of("ingest.py")
uuid_arg = None
for node in ast.walk(ig):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "chunk_uuid_key" and len(node.args) == 4
            and isinstance(node.args[3], ast.Name)):
        uuid_arg = node.args[3].id
pos_value = None
for node in ast.walk(ig):
    if isinstance(node, ast.Dict):
        for k, v in zip(node.keys, node.values):
            if (isinstance(k, ast.Constant) and k.value == "position_on_page"
                    and isinstance(node.keys[0], ast.Constant)):
                if any(isinstance(kk, ast.Constant) and kk.value == "page_number"
                       for kk in node.keys):
                    pos_value = v
check("ingest: chunk_uuid_key call with a Name as 4th argument found",
      uuid_arg is not None)
check("ingest: properties dict has position_on_page equal to that same Name",
      isinstance(pos_value, ast.Name) and pos_value.id == uuid_arg,
      (uuid_arg, ast.dump(pos_value) if pos_value is not None else None))

st = tree_of("setup_weaviate_schema.py")
found = False
for node in ast.walk(st):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "Property"):
        kws = {kw.arg: kw.value for kw in node.keywords}
        n = kws.get("name")
        dt = kws.get("data_type")
        if (isinstance(n, ast.Constant) and n.value == "position_on_page"
                and isinstance(dt, ast.Attribute) and dt.attr == "INT"
                and isinstance(dt.value, ast.Name) and dt.value.id == "DataType"):
            found = True
check("schema: Property position_on_page of DataType.INT", found)


def chunk_property_names(tree):
    """{name: data_type attr} of the Property list passed as properties= to
    a call that has name="CommentaryChunk"; None if there is no such call."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        kws = {kw.arg: kw.value for kw in node.keywords}
        n = kws.get("name")
        props = kws.get("properties")
        if (isinstance(n, ast.Constant) and n.value == "CommentaryChunk"
                and isinstance(props, ast.List)):
            out = {}
            for el in props.elts:
                if (isinstance(el, ast.Call) and isinstance(el.func, ast.Name)
                        and el.func.id == "Property"):
                    k = {kw.arg: kw.value for kw in el.keywords}
                    pn, dt = k.get("name"), k.get("data_type")
                    if isinstance(pn, ast.Constant):
                        out[pn.value] = (
                            dt.value.id + "." + dt.attr
                            if isinstance(dt, ast.Attribute)
                            and isinstance(dt.value, ast.Name) else None)
            return out
    return None


for fname in ("setup_weaviate_schema.py", "copy_test_to_prod.py"):
    names = chunk_property_names(tree_of(fname))
    check("%s: CommentaryChunk properties list declares position_on_page "
          "as DataType.INT" % fname,
          names is not None and names.get("position_on_page") == "DataType.INT",
          None if names is None else names.get("position_on_page"))

print()
print("-" * 70)
EXPECTED_CHECKS = 45
print("checks %d, fails %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d" % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
