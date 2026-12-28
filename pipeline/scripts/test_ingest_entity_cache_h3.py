"""H3 test: entity cache and recycle are keyed by verse_ref AND text.

Plain script. Does NOT import ingest.py: parses it with ast and execs only the
three pure functions. Usage: test_ingest_entity_cache_h3.py [path-to-ingest.py]
"""
import ast
import hashlib
import sys
from pathlib import Path

EXPECTED_CHECKS = 27
failures = 0
checks = 0


def check(name, cond):
    global failures, checks
    checks += 1
    if cond:
        print(f"PASS {name}")
    else:
        failures += 1
        print(f"FAIL {name}")


path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "ingest.py"
src = path.read_text(encoding="utf-8")
tree = ast.parse(src)

wanted = {"entity_cache_key", "cached_entities", "recycled_entity_uuids"}
ns = {}
exec("import hashlib", ns)
found = set()
process_page_src = ""
pp_node = ast.Module([], [])
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef):
        if node.name in wanted and node in tree.body:
            exec(compile(ast.Module([node], []), str(path), "exec"), ns)
            found.add(node.name)
        elif node.name == "process_page":
            process_page_src = ast.get_source_segment(src, node) or ""
            pp_node = node
missing = wanted - found
if missing:
    print(f"FAIL missing module-level functions: {sorted(missing)}")
    sys.exit(1)

key = ns["entity_cache_key"]
cached = ns["cached_entities"]
recycled = ns["recycled_entity_uuids"]

ref = "GENESIS 1:1"
t1 = "In the beginning God created"
t2 = "In the beginning God createD"
ents1 = [{"name": "GOD"}]
ents2 = [{"name": "OTHER"}]

cache = {key(ref, t1): ents1}
check("same ref same text hits", cached(cache, ref, t1) == ents1)
check("same ref changed text misses", cached(cache, ref, t2) is None)
check("legacy bare verse_ref entry misses", cached({ref: ents1}, ref, t1) is None)

both = {key(ref, t1): ents1, key(ref, t2): ents2}
check("two texts coexist: first returns its own", cached(both, ref, t1) == ents1)
check("two texts coexist: second returns its own", cached(both, ref, t2) == ents2)

h = hashlib.sha256(t1.encode("utf-8")).hexdigest()
check("key deterministic", key(ref, t1) == key(ref, t1))
check("key is ref|sha256:fullhex", key(ref, t1) == f"{ref}|sha256:{h}" and len(h) == 64)
check("key differs for other text", key(ref, t1) != key(ref, t2))

AE = chr(0xE6)  # the ae ligature, written by code point (no bare ligature in source)
tu = f"caf{AE} and {AE}on"
cu = {key(ref, tu): ents2}
check("non-ASCII text hits itself", cached(cu, ref, tu) == ents2)
check("non-ASCII entry not hit by ASCII text", cached(cu, ref, "cafe and eon") is None)
check("non-ASCII text misses ASCII entry", cached(cache, ref, tu) is None)

rmap = {(ref, t1): ["u1", "u2"]}
check("recycle same content gives uuids", recycled(rmap, ref, t1) == ["u1", "u2"])
check("recycle changed content gives None", recycled(rmap, ref, t2) is None)
check("recycle other verse_ref gives None", recycled(rmap, "GENESIS 1:2", t1) is None)

check("process_page calls cached_entities(", "cached_entities(" in process_page_src)
check("process_page calls entity_cache_key(", "entity_cache_key(" in process_page_src)
check("process_page calls recycled_entity_uuids(", "recycled_entity_uuids(" in process_page_src)
check("no 'verse_ref in page_entity_cache'", "verse_ref in page_entity_cache" not in process_page_src)
check("no 'verse_ref in verse_entity_map'", "verse_ref in verse_entity_map" not in process_page_src
      and "page_entity_cache[verse_ref]" not in process_page_src)
check("no 'page_entity_cache[verse_ref]' (and legacy ref cache store)", "page_entity_cache[verse_ref]" not in process_page_src)

rp_ok = False
for node in ast.walk(pp_node):
    if isinstance(node, ast.keyword) and node.arg == "return_properties":
        try:
            vals = ast.literal_eval(node.value)
        except Exception:
            vals = []
        if "content" in vals:
            rp_ok = True
check("recycle fetch return_properties includes content", rp_ok)

# Wiring: WHICH variables reach the helpers (substring checks above cannot see this).
def calls(fname):
    out = []
    for n in ast.walk(pp_node):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
            if name == fname:
                out.append(n)
    return out


def arg_names(call):
    return [a.id if isinstance(a, ast.Name) else None for a in call.args]


ce = calls("cached_entities")
check("every cached_entities call is (page_entity_cache, verse_ref, commentary_text)",
      bool(ce) and all(arg_names(c) == ["page_entity_cache", "verse_ref", "commentary_text"] for c in ce))
ek = calls("entity_cache_key")
check("every entity_cache_key call is (verse_ref, commentary_text)",
      bool(ek) and all(arg_names(c) == ["verse_ref", "commentary_text"] for c in ek))
ru = calls("recycled_entity_uuids")
check("every recycled_entity_uuids call is (recycle_map, verse_ref, vector_content)",
      bool(ru) and all(arg_names(c) == ["recycle_map", "verse_ref", "vector_content"] for c in ru))
ex = calls("extract_entities")
check("entities are extracted from commentary_text (the hashed text)",
      bool(ex) and all(arg_names(c)[:1] == ["commentary_text"] for c in ex))

# recycle_map[(ref, X)] = ... where X = obj.properties.get("content")
content_vars = set()
for n in ast.walk(pp_node):
    if (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
            and n.value.func.attr == "get" and n.value.args
            and isinstance(n.value.args[0], ast.Constant) and n.value.args[0].value == "content"):
        content_vars.add(n.targets[0].id)
rm_keys = []
for n in ast.walk(pp_node):
    if isinstance(n, ast.Assign):
        for t in n.targets:
            if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == "recycle_map":
                rm_keys.append(t.slice)
check("recycle_map is keyed by (ref, stored content)",
      bool(rm_keys) and all(isinstance(k, ast.Tuple) and len(k.elts) == 2
                            and all(isinstance(e, ast.Name) for e in k.elts)
                            and k.elts[1].id in content_vars for k in rm_keys))

stored_as_content = []
for n in ast.walk(pp_node):
    if isinstance(n, ast.Dict):
        for k, v in zip(n.keys, n.values):
            if isinstance(k, ast.Constant) and k.value == "content":
                stored_as_content.append(v.id if isinstance(v, ast.Name) else None)
check("the chunk's stored content is vector_content (what recycle compares)",
      bool(stored_as_content) and all(v == "vector_content" for v in stored_as_content))

print(f"checks={checks} failures={failures}")
sys.exit(0 if failures == 0 and checks == EXPECTED_CHECKS else 1)
