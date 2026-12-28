"""No visitor address goes to Langfuse (0.3.5-rc2, ruling 20261221h; the keyed hash, 0.4.0, ruling 20261221j).

Run: python test_trace_identity.py   (from backend/; offline)

main.py cannot be imported here (it pulls in Weaviate and DSPy), so, as in
test_debug_gate.py, the rule is tested in two halves:
- trace_identity itself (langfuse_user_id, anon_visitor_id, the key state), by calling it;
- its wiring in main.py, by reading main.py's syntax tree. Comments and strings
  cannot satisfy or break these checks.

The wiring checks are functions of main.py's source, so each mutation arm feeds
them a copy with the old behaviour put back and asserts they now FAIL. A check
that passes on the mutant is not a check. The check count is asserted at the end.
"""
import ast
import inspect
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import trace_identity as ti  # noqa: E402

EXPECTED_CHECKS = 32
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


# --- the helper ----------------------------------------------------------------------------
check("anonymous (None) is traced as 'anon'", ti.langfuse_user_id(None) == "anon", ti.langfuse_user_id(None))
check("anonymous (empty) is traced as 'anon'", ti.langfuse_user_id("") == "anon", ti.langfuse_user_id(""))
check("a signed-in visitor keeps their sign-in id", ti.langfuse_user_id("user_2abc") == "user_2abc")
check("the helper is never given the request (the sign-in id and the anonymous id only)",
      list(inspect.signature(ti.langfuse_user_id).parameters) == ["signed_in_user_id", "anon_id"],
      list(inspect.signature(ti.langfuse_user_id).parameters))
check("anonymous with an anonymous id is traced as that id", ti.langfuse_user_id(None, "anon-0123456789abcdef")
      == "anon-0123456789abcdef")
check("a signed-in visitor keeps their sign-in id even with an anonymous id",
      ti.langfuse_user_id("user_2abc", "anon-0123456789abcdef") == "user_2abc")

# --- the keyed hash (0.4.0) ----------------------------------------------------------------
KEY = b"k" * 32
KEY2 = b"j" * 32
ADDRESSES = ["203.0.113.7", "198.51.100.42", "192.0.2.1", "0.0.0.0", "255.255.255.255", "10.1.2.3",
             "2001:db8::1", "2001:0db8:85a3:0000:0000:8a2e:0370:7334", "::1", "fe80::1%eth0",
             "203.0.113.7:51234", "a", "0123456789abcdef"]
SHAPE = re.compile(r"anon-[0-9a-f]{16}")


def leaks(fn):
    """Addresses for which fn sends anything but anon-<16 hex>, or sends a 6-character piece of the address."""
    out = []
    for a in ADDRESSES:
        v = fn(a, KEY)
        pieces = {a[i:i + 6] for i in range(len(a) - 5)}
        if not SHAPE.fullmatch(v) or any(x in v[5:] for x in pieces):
            out.append(a)
    return out


check("key set: every value has the shape anon-<16 hex> and holds no address text",
      not leaks(ti.anon_visitor_id), leaks(ti.anon_visitor_id))
check("key set: the same address gives the same value", ti.anon_visitor_id("203.0.113.7", KEY)
      == ti.anon_visitor_id("203.0.113.7", KEY))
check("key set: different addresses give different values",
      len({ti.anon_visitor_id(a, KEY) for a in ADDRESSES}) == len(ADDRESSES))
check("a new key gives a new value for the same address", ti.anon_visitor_id("203.0.113.7", KEY)
      != ti.anon_visitor_id("203.0.113.7", KEY2))
check("no key: every address is traced as 'anon'", {ti.anon_visitor_id(a, None) for a in ADDRESSES} == {"anon"})
check("no address: traced as 'anon'", ti.anon_visitor_id("", KEY) == "anon" and ti.anon_visitor_id(None, KEY) == "anon")
check("key state: unset, short and set are told apart, and a short key is no key",
      ti.key_state({}) == "unset" and ti.key_state({ti.KEY_SETTING: ""}) == "unset"
      and ti.key_state({ti.KEY_SETTING: "x" * 31}) == "short" and ti.load_key({ti.KEY_SETTING: "x" * 31}) is None
      and ti.key_state({ti.KEY_SETTING: "x" * 32}) == "set" and ti.load_key({ti.KEY_SETTING: "x" * 32}) == b"x" * 32)

# a mutation arm of the helper itself: the address sent through in place of the hash
_ti_src = open(os.path.join(HERE, "trace_identity.py"), encoding="utf-8").read()
_find = '    return "anon-" + hmac.new(key, address.encode("utf-8"), hashlib.sha256).hexdigest()[:TAG_HEX]\n'
check("MUT-PASSTHROUGH: mutation target found exactly once", _ti_src.count(_find) == 1, _ti_src.count(_find))
_ns = {}
exec(compile(_ti_src.replace(_find, '    return "anon-" + address\n'), "trace_identity_mutant", "exec"), _ns)
check("MUT-PASSTHROUGH: a helper that sends the address is caught", bool(leaks(_ns["anon_visitor_id"])))

# --- the wiring in main.py -----------------------------------------------------------------
ADDRESS_FUNCS = {"get_real_remote_address", "get_remote_address", "anon_limit_key"}
ADDRESS_ATTRS = {"headers", "client"}


def _name(func):
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None


def search_handler(tree):
    hits = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "search"]
    return hits[0] if len(hits) == 1 else None


def body_nodes(fn):
    for stmt in fn.body:  # the body only: the rate-limit decorator may read the address
        yield from ast.walk(stmt)


def address_reads(src):
    """Calls or attribute reads in the search handler that can yield the visitor's address."""
    fn = search_handler(ast.parse(src))
    out = []
    for n in body_nodes(fn):
        if isinstance(n, ast.Call) and _name(n.func) in ADDRESS_FUNCS:
            out.append("call %s line %d" % (_name(n.func), n.lineno))
        if (isinstance(n, ast.Attribute) and n.attr in ADDRESS_ATTRS
                and isinstance(n.value, ast.Name) and n.value.id == "request"):
            out.append("request.%s line %d" % (n.attr, n.lineno))
    return out


def trace_user_ids(src):
    """The user_id= values of every update_current_trace call in main.py."""
    return [kw.value for n in ast.walk(ast.parse(src))
            if isinstance(n, ast.Call) and _name(n.func) == "update_current_trace"
            for kw in n.keywords if kw.arg == "user_id"]


def user_id_assignments(src):
    fn = search_handler(ast.parse(src))
    return [n.value for n in body_nodes(fn) if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "user_id" for t in n.targets)]


def anon_trace_assignments(src):
    """Every assignment to request.state.anon_trace_id anywhere in main.py."""
    return [n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Assign)
            and any(ast.unparse(t) == "request.state.anon_trace_id" for t in n.targets)]


def anon_trace_ok(src):
    """(ok, reason). ok only if the one assignment is anon_visitor_id(<address>, _TRACE_KEY)."""
    vals = anon_trace_assignments(src)
    if len(vals) != 1:
        return False, "request.state.anon_trace_id assigned %d times, not once" % len(vals)
    v = vals[0]
    if not (isinstance(v, ast.Call) and _name(v.func) == "anon_visitor_id" and len(v.args) == 2
            and ast.unparse(v.args[1]) == "_TRACE_KEY" and not v.keywords):
        return False, "anon_trace_id assigned from something other than the keyed hash: %s" % ast.unparse(v)
    return True, ""


def wiring_ok(src):
    """(ok, reason). ok only if every route from the request to the trace's user_id is the helper."""
    if search_handler(ast.parse(src)) is None:
        return False, "search handler not found exactly once"
    reads = address_reads(src)
    if reads:
        return False, "address read in the search handler: %s" % reads
    vals = trace_user_ids(src)
    if not vals:
        return False, "no update_current_trace(user_id=...) found: the probe would pass on nothing"
    if not all(isinstance(v, ast.Name) and v.id == "user_id" for v in vals):
        return False, "a trace user_id is not the plain name user_id: %s" % [ast.dump(v)[:80] for v in vals]
    assigns = user_id_assignments(src)
    if not assigns:
        return False, "user_id is never assigned in the search handler"
    for v in assigns:
        if not (isinstance(v, ast.Call) and _name(v.func) == "langfuse_user_id" and len(v.args) == 2
                and ast.unparse(v.args[0]) == "request.state.user_id"
                and ast.unparse(v.args[1]) == "request.state.anon_trace_id" and not v.keywords):
            return False, "user_id assigned from something other than the helper: %s" % ast.unparse(v)
    return True, ""


SRC = open(os.path.join(HERE, "main.py"), encoding="utf-8").read()
ok, why = wiring_ok(SRC)
check("main.py: the search handler reads no visitor address", not address_reads(SRC), address_reads(SRC))
check("main.py: every trace user_id comes from trace_identity.langfuse_user_id", ok, why)
check("main.py: exactly one trace call sets user_id (the probe has a target)", len(trace_user_ids(SRC)) == 1,
      len(trace_user_ids(SRC)))
ok2, why2 = anon_trace_ok(SRC)
check("main.py: the anonymous trace id is set once, from the keyed hash", ok2, why2)
check("main.py: imports trace_identity",
      any(isinstance(n, ast.ImportFrom) and any(a.name == "trace_identity" for a in n.names)
          for n in ast.walk(ast.parse(SRC))))

# --- mutation arms -------------------------------------------------------------------------
NEW = "                user_id = trace_identity.langfuse_user_id(request.state.user_id, request.state.anon_trace_id)\n"
OLD = ('                user_id = request.state.user_id if request.state.user_id '
       'else f"anon-{get_real_remote_address(request)}"\n')


def mutant(name, find, repl):
    n = SRC.count(find)
    check("%s: mutation target found exactly once" % name, n == 1, n)
    return SRC.replace(find, repl)


m = mutant("MUT-RC1-LINE", NEW, OLD)
ok, why = wiring_ok(m)
check("MUT-RC1-LINE: the rc1 line (anon-<address>) is caught", not ok and "get_real_remote_address" in why, why)

m = mutant("MUT-HEADER", NEW, "                user_id = request.headers.get('cf-connecting-ip', 'anon')\n")
ok, why = wiring_ok(m)
check("MUT-HEADER: reading a header straight into user_id is caught", not ok, why)

m = mutant("MUT-KWARG", "                            user_id=user_id,\n",
           "                            user_id=f\"anon-{request.client.host}\",\n")
ok, why = wiring_ok(m)
check("MUT-KWARG: an address put into the trace call itself is caught", not ok, why)

m = mutant("MUT-HELPER-ARG", NEW,
           "                user_id = trace_identity.langfuse_user_id(request.state.user_id, str(request.client))\n")
ok, why = wiring_ok(m)
check("MUT-HELPER-ARG: an address passed through the helper is caught", not ok, why)

MW = "    request.state.anon_trace_id = trace_identity.anon_visitor_id(get_real_remote_address(request), _TRACE_KEY)\n"
m = mutant("MUT-ANON-RAW", MW, "    request.state.anon_trace_id = get_real_remote_address(request)\n")
ok2, why2 = anon_trace_ok(m)
check("MUT-ANON-RAW: the middleware storing the raw address is caught", not ok2, why2)

m = mutant("MUT-ANON-NOKEY", MW,
           "    request.state.anon_trace_id = trace_identity.anon_visitor_id(get_real_remote_address(request), b'fixed-key-in-code-00000000000000')\n")
ok2, why2 = anon_trace_ok(m)
check("MUT-ANON-NOKEY: a key written in the code in place of _TRACE_KEY is caught", not ok2, why2)

print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d. A suite that silently stops "
          "running checks reports zero failures." % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
