"""F45: add_sentence_citations gives a sentence the citation of the page it is printed on.

Plain script, run offline from backend/:  <venv python> -B -E -s test_sentence_citation_f45.py
"""
import ast
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.modules.setdefault("dotenv", types.SimpleNamespace(load_dotenv=lambda *a, **k: None))

import printed_pages as PP  # noqa: E402
from sentence_citation import add_sentence_citations  # noqa: E402

EXPECTED_CHECKS = 23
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


def same(a, b):
    return a is b


# page int -> keys added, equal to the chunk-level rule for that page
src = [{"sentence_id": "X_S00", "text": "invented text", "index": 0, "page": 92}]
out = add_sentence_citations(src, 1)
check(out[0]["citation"], PP.citation(1, 92), "a) citation equals the chunk-level rule")
check(out[0]["printed_page"], PP.printed_page(1, 92), "a) printed_page equals the chunk-level rule")
check(out[0]["printed_page_basis"], PP.resolve(1, 92).basis, "a) printed_page_basis equals the chunk-level rule")
check(out[0]["citation"], "[Vol 1, p. 4]", "a) the worked example: file page 92 is [Vol 1, p. 4]")
check({k: out[0][k] for k in ("sentence_id", "text", "index", "page")}, src[0],
      "a) the original keys are kept as they were")
check(out[0] is src[0], False, "a) a located entry is a copy")

# not located or not an int page -> the same object back
for label, entry in (("no page", {"sentence_id": "X_S01", "text": "t"}),
                     ("page None", {"sentence_id": "X_S01", "page": None}),
                     ("page True", {"sentence_id": "X_S01", "page": True}),
                     ("page '92'", {"sentence_id": "X_S01", "page": "92"}),
                     ("page 92.0", {"sentence_id": "X_S01", "page": 92.0})):
    res = add_sentence_citations([entry], 1)
    check(same(res[0], entry), True, f"b) {label}: the same object comes back")
check([e is s for e, s in zip(add_sentence_citations(["not a dict", None, 3], 1), ["not a dict", None, 3])][0],
      True, "b) a non-dict entry is returned as it is")

# vol None / non-int -> unchanged
v = {"sentence_id": "X_S02", "page": 92}
check(same(add_sentence_citations([v], None)[0], v), True, "c) vol None leaves the entry unchanged")
check(same(add_sentence_citations([v], "1")[0], v), True, "c) vol '1' leaves the entry unchanged")
check(same(add_sentence_citations([v], True)[0], v), True, "c) vol True leaves the entry unchanged")
check("citation" in v, False, "c) and the entry has no citation key")

# front-matter page -> whatever printed_pages gives
fm = add_sentence_citations([{"sentence_id": "X_S03", "page": 3}], 1)[0]
check((fm["citation"], fm["printed_page"], fm["printed_page_basis"]),
      (PP.citation(1, 3), PP.printed_page(1, 3), PP.resolve(1, 3).basis), "d) front-matter page equals printed_pages")

# input not mutated
before = [{"sentence_id": "X_S04", "page": 92}, {"sentence_id": "X_S05"}]
snapshot = [dict(e) for e in before]
res = add_sentence_citations(before, 1)
check(before, snapshot, "e) the input list and its entries are not mutated")
check(len(res), 2, "e) same length back")

# never raises
class Bad(dict):
    def get(self, *a, **k):
        raise RuntimeError("boom")


bad = Bad(page=92)
res = add_sentence_citations([bad, {"page": 92}], 1)
check(same(res[0], bad), True, "f) an entry that raises is left unchanged")
check("citation" in res[1], True, "f) the next entry is still done")
check(add_sentence_citations(None, 1), None, "f) a non-list s_data comes back as it is")

# source check: gill_search calls it exactly once
with open(os.path.join(HERE, "gill_search.py"), encoding="utf-8") as fh:
    tree = ast.parse(fh.read())
calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
         and ((isinstance(n.func, ast.Name) and n.func.id == "add_sentence_citations")
              or (isinstance(n.func, ast.Attribute) and n.func.attr == "add_sentence_citations"))]
check(len(calls), 1, "g) gill_search.py calls add_sentence_citations exactly once")

print(f"checks {checks}, failures {failures}")
ok = failures == 0 and checks == EXPECTED_CHECKS
if checks != EXPECTED_CHECKS:
    print(f"FAIL check count: got {checks} want {EXPECTED_CHECKS}")
sys.exit(0 if ok else 1)
