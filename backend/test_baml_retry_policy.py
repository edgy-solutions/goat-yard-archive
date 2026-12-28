"""Born-tests for the BoundedTransport retry policy in baml_src/main.baml.

    python backend/test_baml_retry_policy.py

The policy is a deterministic property of a text file, so an assertion owns it
rather than a reviewer's memory. What it watches:

  * the BOUND. "retry" without a ceiling is the same defect under a new name,
    so the four numbers are pinned here, not just the policy's existence;
  * the EXCEPTION. The visitor's answer is not retried automatically
    (24u), so its client must name no retry_policy and must not be a
    fallback or round-robin client, in the source and in the shipped client;
  * the GENERATE step. baml_client/ is committed and the runtime parses the
    INLINED copy of main.baml, not main.baml itself. Editing the source and
    forgetting `baml-cli generate` (AGENTS.md step 3) leaves a source file
    that says "retry" and a shipped client that does not retry, with nothing
    in the diff to say so. The inlined copy is checked for the same bound.

It asserts nothing about whether the bound is OBSERVED. In 0.3.2 it is not:
no attempt counter reaches stage_health, so a call that burned all four
attempts and then failed looks exactly like one that failed on its first try.
See the comment above the policy in main.baml.
"""
from __future__ import annotations

import ast
import io
import os
import re
import sys
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC_DIR = os.path.join(_ROOT, "baml_src")
_MAIN_BAML = os.path.join(_SRC_DIR, "main.baml")
_INLINED = os.path.join(_ROOT, "baml_client", "inlinedbaml.py")

# The bound, as one table. Every assertion below reads it from here, so the
# suite cannot drift from the value it claims to pin.
EXPECTED_POLICY = {
    "name": "BoundedTransport",
    "strategy": "exponential_backoff",
    "max_retries": "3",
    "delay_ms": "200",
    "multiplier": "2",
    "max_delay_ms": "2000",
}

assert os.path.exists(_MAIN_BAML), _MAIN_BAML
assert os.path.exists(_INLINED), _INLINED
_MAIN_TEXT = io.open(_MAIN_BAML, encoding="utf-8").read()


_COMMENT = re.compile(r"(^|\s)//.*$")


def _strip_comments(text):
    """Drop // comments. The policy's own rationale comment names every token
    this suite looks for, so a probe over the raw text could be satisfied by
    the explanation of the thing instead of the thing. A `//` starts a comment
    only at the start of a line or after whitespace, so the `https://` of a
    base_url line is not cut off."""
    return "\n".join(_COMMENT.sub(r"\1", line) for line in text.splitlines())


def _blocks(text, kind):
    """{name: body} for every `<kind> [<..>] <name> .. {` block, brace-counted
    so that a nested `strategy { .. }` does not end the block early. The
    `[^{}]*` before the brace is for `function Foo(a: string) -> Bar {`, whose
    signature sits between the name and the body: a pattern that demanded the
    brace right after the name matched no function at all, and the liveness
    assertion in the caller is what said so."""
    found = {}
    pat = re.compile(r"^%s(?:<[^>]*>)?\s+([A-Za-z_][A-Za-z0-9_]*)\b[^{}]*\{" % kind, re.M)
    for m in pat.finditer(text):
        i, depth = m.end() - 1, 0
        while i < len(text):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        found[m.group(1)] = text[m.end():i]
    return found


def _policy_of(client_body):
    m = re.search(r"\bretry_policy\s+([A-Za-z_][A-Za-z0-9_]*)", client_body)
    return m.group(1) if m else None


def _inlined_main():
    """The copy of main.baml that the generated client actually ships."""
    text = io.open(_INLINED, encoding="utf-8").read()
    m = re.search(r'"main\.baml":\s*("(?:[^"\\]|\\.)*")', text)
    assert m, "no main.baml entry in baml_client/inlinedbaml.py"
    return ast.literal_eval(m.group(1))


def _inlined_all():
    """Every .baml file the generated client ships, joined. The answer's
    function and client live in gill_answer.baml, not main.baml."""
    text = io.open(_INLINED, encoding="utf-8").read()
    found = {m.group(1): ast.literal_eval(m.group(2)) for m in re.finditer(
        r'"([A-Za-z0-9_./-]+\.baml)":\s*("(?:[^"\\]|\\.)*")', text)}
    assert "main.baml" in found, ("liveness: no main.baml entry in "
                                  "baml_client/inlinedbaml.py", sorted(found))
    # The pattern reads only double-quoted one-line literals. An entry written
    # another way, or a file added without `baml-cli generate`, would be
    # silently absent, so the shipped set must equal the source set.
    src = sorted(f for f in os.listdir(_SRC_DIR) if f.endswith(".baml"))
    assert sorted(found) == src, (
        "the shipped client's .baml entries differ from baml_src/ (not "
        "regenerated, or an entry this pattern cannot read)", sorted(found), src)
    return "\n".join(found[k] for k in sorted(found))


def test_the_policy_is_DEFINED_with_the_exact_bound():
    pols = _blocks(_strip_comments(_MAIN_TEXT), "retry_policy")
    assert pols, "no retry_policy is defined in main.baml at all"
    body = pols.get(EXPECTED_POLICY["name"])
    assert body is not None, sorted(pols)
    for key in ("max_retries", "delay_ms", "multiplier", "max_delay_ms"):
        got = re.search(r"\b%s\s+(\S+)" % key, body)
        assert got and got.group(1) == EXPECTED_POLICY[key], (
            key, EXPECTED_POLICY[key], got and got.group(1))
    assert re.search(r"\btype\s+%s\b" % EXPECTED_POLICY["strategy"], body), body


def test_the_bound_is_FINITE_and_small_for_EVERY_policy_in_the_source():
    # The ceiling is the point. A later policy with no max_retries, or a large
    # one, is the unbounded-retry defect back under a new name, so this reads
    # every policy rather than the one named above.
    pols = _blocks(_strip_comments(_MAIN_TEXT), "retry_policy")
    assert pols, "liveness: this probe matched no policies, so it asserted nothing"
    for name, body in sorted(pols.items()):
        m = re.search(r"\bmax_retries\s+(\d+)", body)
        assert m, "%s declares no max_retries, so its retries are unbounded" % name
        assert 1 <= int(m.group(1)) <= 5, (name, m.group(1))


def test_LOCAL_ROUTER_carries_the_policy_INSIDE_its_own_block():
    # `"BoundedTransport" in text` would pass on the definition alone. The
    # claim is that the client the backend calls through uses it.
    clients = _blocks(_strip_comments(_MAIN_TEXT), "client")
    assert "LocalRouter" in clients, sorted(clients)
    assert _policy_of(clients["LocalRouter"]) == EXPECTED_POLICY["name"], (
        _policy_of(clients["LocalRouter"]))


def test_EVERY_retry_policy_a_client_NAMES_is_actually_defined():
    stripped = _strip_comments(_MAIN_TEXT)
    defined = set(_blocks(stripped, "retry_policy"))
    named = {c: _policy_of(b) for c, b in _blocks(stripped, "client").items()
             if _policy_of(b)}
    assert named, "liveness: no client names a retry_policy"
    dangling = {c: p for c, p in named.items() if p not in defined}
    assert not dangling, (dangling, sorted(defined))


# The visitor's answer is NOT retried automatically (waiting-page answer 24u:
# "no automatic retry for the answer"). Every other function the backend calls
# must retry within the bound; these must not retry at all. Both directions are
# asserted, and the exemption must name a function the backend really calls.
NO_RETRY = frozenset({"GenerateGillAnswer"})


def _root_name(node):
    """The plain name an expression hangs from: `ac.b.stream.X` -> "ac",
    `b.with_options(..).X` -> "b". None when it hangs from no plain name."""
    while True:
        if isinstance(node, ast.Attribute):
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, ast.Subscript):
            node = node.value
        else:
            break
    return node.id if isinstance(node, ast.Name) else None


def _baml_roots(tree):
    """(names bound to the generated client object `b`, every name bound by
    any baml_client import) in one module. The first scan read only the
    literal `b.`, so structured_answer.py's `baml_async.` calls (the visitor's
    answer) were outside it. Covers `from baml_client[.m] import X [as Y]`
    (including `*`, which binds `b`), `import baml_client[.m] [as Y]`, and a
    plain rebind `y = <root>` or `y = <root>.b`, to a fixed point.
    Module-wide, not per scope: a different object that shares a name is
    over-counted, never missed. Not covered: a client passed in as a
    parameter, or reached through getattr with a name that is not a literal."""
    clients, roots = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "baml_client":
            for a in node.names:
                if a.name == "*":
                    clients.add("b")
                    roots.add("b")
                    continue
                roots.add(a.asname or a.name)
                if a.name == "b":
                    clients.add(a.asname or "b")
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] == "baml_client":
                    roots.add(a.asname or "baml_client")
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Assign)
                    and isinstance(node.value, (ast.Name, ast.Attribute))
                    and _root_name(node.value) in roots):
                continue
            is_client = ((isinstance(node.value, ast.Name) and node.value.id in clients)
                         or (isinstance(node.value, ast.Attribute) and node.value.attr == "b"))
            for t in node.targets:
                if isinstance(t, ast.Name):
                    if t.id not in roots:
                        roots.add(t.id)
                        changed = True
                    if is_client and t.id not in clients:
                        clients.add(t.id)
                        changed = True
    return clients, roots


def _backend_modules():
    """The backend's own modules, every folder under backend/ included.
    Test files and mutation harnesses (mutate_*.py) are excluded: a harness
    holds mutant SOURCE as strings, and one such string
    (".b.GenerateGillAnswer(") was once read here as a call."""
    for d, dirs, files in os.walk(_HERE):
        dirs[:] = sorted(x for x in dirs
                         if not x.startswith(".") and x not in ("__pycache__", "node_modules"))
        for f in sorted(files):
            if f.endswith(".py") and not f.startswith(("test_", "mutate_")):
                yield os.path.join(d, f)


def _backend_baml_calls(funcs):
    """({function name: {"module:root", ..}}, every client alias seen,
    {name: {module, ..}} unresolved) over the backend's own modules.

    A use is any attribute named after a baml_src function (`funcs`) that
    hangs from a baml_client name: a call, `b.stream.X(..)`,
    `b.with_options(..).X(..)`, `b.request.X(..)`, an uncalled reference such
    as `to_thread(b.X, ..)`, or `getattr(b, "X")` with a literal name.
    Unresolved: `<client>.<Capitalised>` where the name is no baml_src
    function, such as a call left behind when a BAML function was renamed.
    Read with ast, so a string or a comment that looks like a call is not one."""
    calls, seen, unresolved = {}, set(), {}
    for path in _backend_modules():
        rel = os.path.relpath(path, _HERE)
        tree = ast.parse(io.open(path, encoding="utf-8").read(), rel)
        clients, roots = _baml_roots(tree)
        seen |= clients
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                root = _root_name(node.value)
                if root in roots and node.attr in funcs:
                    calls.setdefault(node.attr, set()).add("%s:%s" % (rel, root))
                elif (isinstance(node.value, ast.Name) and node.value.id in clients
                      and node.attr[:1].isupper()):
                    unresolved.setdefault(node.attr, set()).add(rel)
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                  and node.func.id == "getattr" and len(node.args) >= 2
                  and _root_name(node.args[0]) in roots
                  and isinstance(node.args[1], ast.Constant)
                  and node.args[1].value in funcs):
                calls.setdefault(node.args[1].value, set()).add("%s:getattr" % rel)
    return calls, seen, unresolved


def _functions_and_retrying_clients(text):
    stripped = _strip_comments(text)
    policies = set(_blocks(stripped, "retry_policy"))
    clients = _blocks(stripped, "client")
    retrying = {c for c, b in clients.items() if _policy_of(b) in policies}
    return _blocks(stripped, "function"), clients, retrying


def _client_of(func_body):
    m = re.search(r"\bclient\s+([A-Za-z_][A-Za-z0-9_]*)", func_body)
    return m.group(1) if m else None


def _baml_src_text():
    src = ""
    for f in sorted(os.listdir(_SRC_DIR)):
        if f.endswith(".baml"):
            src += io.open(os.path.join(_SRC_DIR, f), encoding="utf-8").read() + "\n"
    return src


def test_the_BACKENDs_OWN_baml_functions_resolve_to_a_RETRYING_client():
    # Derived, not a literal list: find the functions backend/ uses through
    # any baml_client name, look up each one's `client`, require that client
    # to carry a defined policy. A function moved to a client with no policy
    # fails here even though nothing in main.baml changed.
    funcs, _clients, retrying = _functions_and_retrying_clients(_baml_src_text())
    calls, aliases, unresolved = _backend_baml_calls(funcs)
    assert calls, "liveness: found no calls through baml_client's b in backend/"
    # The alias the first scan could not see. If it is renamed, update this line.
    assert "baml_async" in aliases, ("liveness: the widened scan did not see "
                                     "structured_answer.py's alias", sorted(aliases))
    # A renamed BAML function would otherwise drop out of the check silently.
    assert not unresolved, (
        "the backend calls these through baml_client's b, but baml_src defines "
        "no such function: %r" % unresolved)

    resolved, unretried = {}, {}
    for name in sorted(calls):
        body = funcs[name]
        client = _client_of(body)
        assert client, "baml function %s binds no client" % name
        resolved[name] = client
        if name in NO_RETRY:
            continue  # asserted the other way round below
        if client not in retrying:
            unretried[name] = client
    assert set(resolved) - NO_RETRY, (
        "liveness: none of the called functions were found in baml_src, so this "
        "asserted nothing", sorted(calls))
    assert not unretried, (
        "these functions the backend calls route through a client with no bounded "
        "retry policy: %r" % unretried)


def test_the_visitors_ANSWER_is_NOT_retried_in_source_or_shipped_client():
    calls, _aliases, _unresolved = _backend_baml_calls(
        _functions_and_retrying_clients(_baml_src_text())[0])
    stale = sorted(NO_RETRY - set(calls))
    assert not stale, ("NO_RETRY names a function the backend does not call, so "
                       "the exemption is stale: %r" % stale)
    for label, text in (("baml_src", _baml_src_text()),
                        ("baml_client/inlinedbaml.py", _inlined_all())):
        funcs, clients, _retrying = _functions_and_retrying_clients(text)
        for name in sorted(NO_RETRY):
            assert name in funcs, "%s: no function %s" % (label, name)
            client = _client_of(funcs[name])
            assert client in clients, "%s: %s binds client %r, not defined" % (
                label, name, client)
            # Not only "no defined policy": no retry_policy line at all, so a
            # dangling name cannot pass as "does not retry".
            assert _policy_of(clients[client]) is None, (
                "%s: %s's client %s names retry_policy %s, but the answer is not "
                "retried automatically (24u)" % (label, name, client,
                                                 _policy_of(clients[client])))
            # A fallback or round-robin client retries through its children's
            # policies while naming none itself.
            assert not re.search(r"\bprovider\s+\"?(fallback|round-robin)\b",
                                 clients[client]), (
                "%s: %s's client %s is a fallback or round-robin client, which "
                "retries through its children" % (label, name, client))
            assert not re.search(r"\bstrategy\s*\[", clients[client]), (
                "%s: %s's client %s lists a strategy of other clients" % (
                    label, name, client))


def test_the_GENERATED_client_was_REGENERATED_after_the_source_edit():
    # The runtime parses the inlined copy, so this is the assertion that
    # actually speaks about shipped behaviour.
    inlined = _strip_comments(_inlined_main())
    body = _blocks(inlined, "retry_policy").get(EXPECTED_POLICY["name"])
    assert body is not None, (
        "baml_client/inlinedbaml.py has no %s: main.baml was edited without running "
        "`baml-cli generate` (AGENTS.md step 3), so the shipped client does not retry"
        % EXPECTED_POLICY["name"])
    m = re.search(r"\bmax_retries\s+(\d+)", body)
    assert m and m.group(1) == EXPECTED_POLICY["max_retries"], m and m.group(1)
    clients = _blocks(inlined, "client")
    assert _policy_of(clients.get("LocalRouter", "")) == EXPECTED_POLICY["name"], (
        "the inlined LocalRouter does not carry the policy")


if __name__ == "__main__":
    EXPECTED_TEST_COUNT = 7
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  expected %d tests, collected %d -- a test silently disappeared"
              % (EXPECTED_TEST_COUNT, len(tests)))
        sys.exit(1)

    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("  ok    %s" % name)
        except KeyboardInterrupt:
            raise
        # SystemExit is NOT an Exception: `except Exception` lets a test that
        # reaches sys.exit end the whole run with no summary line, which reads
        # as a shorter suite (witnessed 2026-10-11 in evals/test_gate_paired.py).
        except BaseException:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    print("")
    print("%d/%d passed" % (len(tests) - failed, len(tests)))
    sys.exit(1 if failed else 0)
