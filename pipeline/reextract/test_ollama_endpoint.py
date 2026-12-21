# -*- coding: utf-8 -*-
"""Born-test for pipeline/reextract/ollama_endpoint.py and its seventeen consumers.

Run: python -B pipeline/reextract/test_ollama_endpoint.py

Chris's ruling of 2026-12-06, item 2, names two checks: "unset address refuses; .169
refuses". Both are here (`t_a_missing_endpoint_refuses`, `t_the_old_cd_host_refuses`), and so is
the thing neither of them can witness -- that an allowed endpoint still passes
(`t_the_new_cd_host_passes_and_comes_back_bare`). A suite of refusals alone would also pass if
this module refused everything, which would be a worse defect than the one it fixes.

RULING d9e5cff11242fd5b (2026-12-17), item C: "every entry point takes --endpoint <ID>; a bare
host is refused."  Since then the module takes an endpoint ID and nothing else, and the bare-host
check uses the ALLOWED C host as bait (`t_a_bare_host_is_refused_by_every_door`): refusing a
closed address would prove only that the guard works.

WHAT THIS SUITE SCANS, AND WHAT IT RUNS
---------------------------------------
The structural checks do not import the consumers. Several of them read files and build dictionaries at
module scope, so importing one does work on disk, and one of them imports another. Their
conformance is therefore read off their source with `ast` -- not with a line regex, because
comments and docstrings in this directory name addresses on purpose, and a line regex cannot
tell those from code. `t_the_code_scanner_can_see_an_address_in_code` proves the scanner fires
on a literal in code and stays silent on the same literal in a comment or a docstring, in one
check, before any file is scanned with it. A scan whose instrument is unproven answers nothing.

WHAT IT DOES NOT CLAIM
----------------------
No network call and no model call: nothing here shows that 192.168.1.213 answers, holds a
model, or is the machine anyone meant. The six scripts that used to default to endpoint E are now in
scope with the original seven, and the remainder is pinned at EMPTY by
`t_the_remainder_is_empty_and_the_directory_census_is_pinned`, so neither a new address
nor a new unlisted script can appear without this suite going red.

Two checks DO call main(). They are the only ones that could have caught what broke
twice while the six were being fixed: a file that imports the entry point, calls it,
compiles, and raises NameError on the first real run. For their duration the single send
layer -- httpx in extract_apparatus -- is replaced by an object that raises on any
attribute access, so a refusal that stopped working turns into a red check here instead
of model traffic to a closed production endpoint.

NO CHECK MAY VANISH SILENTLY. As in the guard's own born-test: each check appends its result,
`main` asserts the recorded count equals the number registered, and prints UNRUN by name
otherwise. That assertion is this suite's own null.
"""

from __future__ import annotations

import ast
import contextlib
import io
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ollama_endpoint as OE  # noqa: E402

G = OE.guard
RESULTS = []
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")

# The seven Chris's ruling names. Spelled out rather than globbed: if one is renamed or
# deleted, this suite must go red and be re-derived, not quietly scan six.
SEVEN = (
    "build3_run.py",
    "model_bakeoff.py",
    "overnight_run.py",
    "per_note_run.py",
    "router_run.py",
    "script_calibrate.py",
    "two_model_flag.py",
)

# Class B1 of docs/audits/ENDPOINT_AUDIT_laneA_20260920.md: six scripts that defaulted to
# endpoint E (192.168.1.179, closed production) -- a worse destination than item 2's .169.
# Fixed under Chris's standing endpoint-safety ruling, after item 2 and in the same shape.
# Still spelled out separately from SEVEN because the two sets have different histories and
# a reader tracing either ruling needs to see which files it covered.
SIX_FORMER_E_DEFAULTS = (
    "build_truthset.py",
    "extract_apparatus.py",
    "nikud_audit_run.py",
    "run_vol1.py",
    "two_model_corpus.py",
    "vol7_run.py",
)

THIRTEEN = SEVEN + SIX_FORMER_E_DEFAULTS

# Four scripts that took their host from ollama_endpoint since fix3a but were in no list here, so
# no check in this file looked at them.  Added 2026-12-17 under RULING d9e5cff11242fd5b item C
# ("every entry point takes --endpoint <ID>").  None imports a client library itself (each sends
# through extract_apparatus), which is why the sender census below never asked about them.
FIX3A_FOUR = ("born_test.py", "collapse_run.py", "gemma_witness.py", "recovery_chain_run.py")

# Every consumer in this directory. The scanners iterate this; the sets above record which
# ruling reached which file.
CONSUMERS = THIRTEEN + FIX3A_FOUR


# Anything that can put bytes on a network to a model. Deliberately NOT the same set as the
# `forbidden` local in t_no_network_call_and_no_model_call_in_this_file: that one includes
# subprocess, because this suite must not shell out, while a pipeline script that calls
# subprocess for `git rev-parse` is not a sender. Two questions, two populations.
CLIENT_LIBRARIES = {"httpx", "requests", "urllib", "urllib3", "aiohttp", "socket",
                    "openai", "ollama", "baml_client"}

# The files in this directory that reach a client library but are NOT entry points in
# THIRTEEN. Derived by ast over every .py here, not by hand: an import of httpx, requests,
# urllib, socket, aiohttp, openai, ollama or baml_client.
#
# The first four take `host` as a function parameter and build `http://{host}:11434/...` from
# it. Their caller is in THIRTEEN and has already been through the guard, so the property that
# keeps them honest is negative: no address of their own and no environment read. The moment
# one of them grows an `os.getenv("OLLAMA_HOST", ...)` it has become an entry point without
# the refusals, and t_a_send_layer_obtains_no_address_of_its_own goes red.
#
# endpoint_canary.py and run_header.py joined on 2026-12-17 (Lane B, RULING c414ef89ec667300:
# "Code gets its endpoint from the guard by endpoint ID.  No address literal outside the guard
# and its tests."): both take the hostport from their caller -- the canary reads through it, the
# header reads /api/tags from it -- and since that ruling neither holds an address (run_header's
# letter table is derived from the guard).
SEND_LAYERS = (
    "column_probe.py",
    "hebrew_recrop.py",
    "per_note_extract.py",
    "script_probe.py",
    "endpoint_canary.py",
    "run_header.py",
)

# The classes below were added by Lane B on 2026-12-17 under RULING c414ef89ec667300, item 1
# (recorded word for word in dr-voluminous reextract_vol1/audits/
# RULING_laneB_ten_files_one_rule_20261217_c414ef89ec667300.json): "Code gets its endpoint from the
# guard by endpoint ID.  No address literal outside the guard and its tests.  A file that is dead or
# laptop-only is marked so it refuses loudly."  Each class has a positive property, asserted in
# t_every_declared_class_has_its_property, so a file cannot be parked in one to get out of a check.
#
# GUARD_SIDE: the guard's own pin and the guard's tests.  The ruling allows these literals: the pin
# states the ruling's addresses INDEPENDENTLY of the guard (deriving them from the guard would make
# it check itself), and the tests name the addresses they assert refusals over.  Skipped by the
# holders scan; must name endpoint_guard and import no client library.
GUARD_SIDE = ("guard_pin.py", "test_endpoint_guard.py")
# ADDRESS_EXCEPTIONS: the ONE address Chris kept in code by name (RULING 1af9cebd5b4784a8, item A,
# option (a)).  tiersend's DNS stub answers a hosted name with this public address so that the
# guard's public-only test passes and check d reaches the route step; 192.0.2.1 is refused as
# non-public before that step.  It is not a gya server.  Exact both ways: the file must hold
# exactly these addresses, so a second address turns the census red, and so does the exception
# going stale (the address removed while the exception stays).
ADDRESS_EXCEPTIONS = {"test_localizer45_tiersend.py": ("93.184.216.34",)}
# ENTRY_BY_ID: entry points that take an endpoint ID and ask the guard (endpoint_for_id).  Unlike
# THIRTEEN they accept no address at all, so they are not driven through ollama_endpoint.
ENTRY_BY_ID = ("hebrew_context_axes.py", "hebrew_local_arms.py",
               # Lane B pad 12 v 24 reads on C (ruling 44ca2379e84f1690): endpoint ID from its lock only
               "pad_reads_c.py")
# HOSTED_ROUTED: hosted calls that go through the guard's sanctioned hosted_route.
HOSTED_ROUTED = ("localizer45_run.py",)
# Three more, 2026-12-17 by Lane B (RULING d9e5cff1 item B): each calls hosted_route on the
# PINNED guard itself and reads its key only through the route.
HOSTED_ROUTED += ("cost_recompute.py", "hebrew_aperture_frontier.py", "hebrew_frontier_or.py")
# HOSTED_ROUTED_VIA: a hosted caller whose key and route come from a HOSTED_ROUTED module it
# imports, rather than from a hosted_route call of its own.  file -> (module, the name it is
# imported as).  score45_run posts to hebrew_frontier_or.URL with hebrew_frontier_or._key().
HOSTED_ROUTED_VIA = {"score45_run.py": ("hebrew_frontier_or", "H")}
# KEY_FROM_ROUTE_ONLY: item B's four, which must not read a key from the environment at all.
KEY_FROM_ROUTE_ONLY = ("cost_recompute.py", "hebrew_aperture_frontier.py",
                       "hebrew_frontier_or.py", "score45_run.py")
# escalation_tier.py, 2026-12-21 by Lane B, on Chris's word ("No tier run until every hosted caller
# goes through the guard's route. Fix the one that does not, with a test that fails if a new caller
# bypasses it."): it posts only through the pinned guard's hosted_route and takes no key argument.
# It was the one file in HOSTED_UNROUTED.  That class is gone: a hosted caller now has no list to
# stand on except a routed one, and t_every_file_naming_a_hosted_host_is_routed derives the
# population from the code rather than from these lists.
HOSTED_ROUTED += ("escalation_tier.py",)
KEY_FROM_ROUTE_ONLY += ("escalation_tier.py",)
# localizer45_run.py, 2026-12-21 by Lane B, same ruling.  Its OpenRouter arm read H.KEY_ENV (the
# one real read the env-key scanner was proved on); it now takes H._key(), and its unlocked
# --send, whose Anthropic arm went outside hosted_route, refuses before any key is read
# (t_the_unlocked_localizer_send_is_closed).
KEY_FROM_ROUTE_ONLY += ("localizer45_run.py",)
# SOCKET_BLOCKING_TESTS: tests that import socket only to REPLACE its egress primitives, so that a
# send is recorded and refused.  Asserted by the assignment to socket.socket.connect.
SOCKET_BLOCKING_TESTS = ("test_endpoint_in_request_path.py", "test_localizer45_tiersend.py")


NEW_CD_HOST = "192.168.1.213"
OLD_CD_HOST = "192.168.1.169"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def env(host=None, base_url=None):
    """Run with exactly the endpoint environment given, and nothing inherited.

    Both names the guard knows are set or deleted explicitly. An inherited OLLAMA_HOST would
    turn the unset-address check green for the wrong reason, which is the one way this suite
    could lie in the dangerous direction.
    """
    names = ("OLLAMA_HOST", "OLLAMA_BASE_URL")
    saved = {n: os.environ.get(n) for n in names}
    for n, v in (("OLLAMA_HOST", host), ("OLLAMA_BASE_URL", base_url)):
        if v is None:
            os.environ.pop(n, None)
        else:
            os.environ[n] = v
    try:
        yield
    finally:
        for n in names:
            if saved[n] is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = saved[n]


def refusal(fn, *a, **kw):
    """Call `fn` and return the exception it raised, or fail if it returned a value.

    Returning the exception rather than asserting a type here keeps each check free to say
    which refusal it expects -- the difference between "refused" and "refused for the right
    reason" is most of what these checks are for.
    """
    try:
        value = fn(*a, **kw)
    except Exception as e:  # noqa: BLE001
        return e
    raise AssertionError("expected a refusal, got %r" % (value,))


def code_only(src):
    """The executable source of a module: comments and docstrings removed, by ast.

    `ast.unparse` drops comments for free and the docstring of every module, class and
    function is popped here, so what comes back is the code a run would obey and nothing a
    person wrote about it.
    """
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                if len(body) == 1:
                    node.body = [ast.Pass()]
                else:
                    body.pop(0)
    return ast.unparse(tree)


# The env-variable names that could carry an endpoint. Written down rather than left to
# "any getenv with a default", because that wider predicate fires on getenv("PROBE_MODEL",
# "gemma4:31b") -- a model name, which is not what the ruling is about. Naming the class is
# a choice about the population being scanned, so it belongs in the file that scans.
ENDPOINT_ENV_WORDS = ("OLLAMA", "HOST", "ADDR", "ENDPOINT", "SERVER", "BASE_URL", "URL", "IP")


def names_an_endpoint(key):
    k = (key or "").upper()
    return any(w in k for w in ENDPOINT_ENV_WORDS)


def getenv_defaults(code):
    """Every `os.getenv(key, default)` with a literal key, as (key, default) pairs.

    By ast rather than by regex: a regex for `getenv\(([^)]*)\)` stops at the first closing
    bracket, so a default that is itself a call is read as having no default at all.
    """
    pairs = []
    for node in ast.walk(ast.parse(code)):
        if not isinstance(node, ast.Call) or len(node.args) < 2:
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
        if name not in ("getenv", "environ"):
            continue
        key = node.args[0]
        if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
            key = None
        default = node.args[1]
        pairs.append((key.value if key is not None else "<computed>",
                      getattr(default, "value", "<expr>")))
    return pairs


def imported_modules(src):
    """The top-level module names a source file imports, as a set, by ast."""
    names = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module.split(".")[0])
    return names


def read(name):
    with io.open(os.path.join(HERE, name), "r", encoding="utf-8") as fh:
        return fh.read()


def addresses_in_code(name):
    return sorted(set(IPV4.findall(code_only(read(name)))))


# ---------------------------------------------------------------------------
# the module's door: --endpoint <ID>, never an address (RULING d9e5cff11242fd5b item C)
# ---------------------------------------------------------------------------

def _host_port(url):
    """('192.168.1.213', 11434) from 'http://192.168.1.213:11434'.

    Split by hand: urllib is on this file's forbidden-import list (t_no_network_call...), and the
    guard's URLs have one shape, which the assertion below holds them to.
    """
    scheme, rest = url.split("://", 1)
    assert scheme == "http" and "/" not in rest.rstrip("/"), url
    h, _, p = rest.rstrip("/").rpartition(":")
    return h, int(p)


def _ids_on_port():
    return sorted(i for i, u in G.ENDPOINTS_BY_ID.items() if _host_port(u)[1] == OE.PORT)


def _c_host():
    """C's own host, derived from the guard: the ALLOWED address is the bait for "a bare host"."""
    h, p = _host_port(G.ENDPOINTS_BY_ID["C"])
    assert p == OE.PORT and h in G.ALLOWED_ENDPOINTS, (h, p)
    return h


def t_a_missing_endpoint_refuses():
    """Ruling 2026-12-06 item 2's first clause ("an unset address fails loudly"), at item C's door.

    No --endpoint, a blank one, and an argv with none all refuse with MissingEndpointError, naming
    the file, the flag and the ids this script can reach -- and offering no address.
    """
    with env(host=None, base_url=None):
        errs = [refusal(OE.host_for_endpoint_id, "borntest", None),
                refusal(OE.host_for_endpoint_id, "borntest", "   "),
                refusal(OE.host_from_endpoint_arg, "borntest", ["borntest.py", "out.jsonl"])]
    for e in errs:
        assert isinstance(e, G.MissingEndpointError), type(e).__name__
        msg = str(e)
        assert msg.startswith("REFUSED"), msg
        assert "--endpoint" in msg and "no default" in msg, msg
        assert "pipeline/reextract/borntest.py" in msg, msg
        assert IPV4.findall(msg) == [], "the refusal offers an address: %s" % msg
        for i in _ids_on_port():
            assert i in msg, (i, msg)
    return "none, blank, absent from argv -> MissingEndpointError naming --endpoint and %s" % (
        ", ".join(_ids_on_port()),)


def t_a_bare_host_is_refused_by_every_door():
    """Item C's second clause, with the ALLOWED host as the bait.

    Refusing a closed address proves nothing about this rule -- the guard refuses those anyway.
    So the bait is C's own host, which the guard allows: every way it can arrive as a bare host
    must refuse here, even beside a valid --endpoint C.  The two environment names are the
    guard's own DEFAULT_ENV_VARS, asserted equal so a third name cannot go unchecked.
    """
    h = _c_host()
    assert tuple(G.DEFAULT_ENV_VARS) == ("OLLAMA_HOST", "OLLAMA_BASE_URL"), G.DEFAULT_ENV_VARS
    cases = []
    with env(host=None, base_url=None):
        cases.append(("host=", refusal(OE.host_for_endpoint_id, "borntest", "C", host=h)))
        cases.append(("address as the id", refusal(OE.host_for_endpoint_id, "borntest", h)))
        cases.append(("--host in argv", refusal(OE.host_from_endpoint_arg, "borntest",
                                                ["s", "--endpoint", "C", "--host", h])))
        cases.append(("--host= in argv", refusal(OE.host_from_endpoint_arg, "borntest",
                                                 ["s", "--host=%s" % h, "--endpoint=C"])))
    with env(host=h, base_url=None):
        cases.append(("$OLLAMA_HOST beside --endpoint C",
                      refusal(OE.host_for_endpoint_id, "borntest", "C")))
    with env(host=None, base_url="http://%s:%d" % (h, OE.PORT)):
        cases.append(("$OLLAMA_BASE_URL beside --endpoint C",
                      refusal(OE.host_for_endpoint_id, "borntest", "C")))
    for label, e in cases:
        assert isinstance(e, G.EndpointError), (label, type(e).__name__)
        assert str(e).startswith("REFUSED"), (label, str(e))
    for label, e in cases:
        if label != "address as the id":    # the guard refuses that one: not a known id
            assert isinstance(e, OE.EndpointArgRefused), (label, type(e).__name__)
    assert isinstance(dict(cases)["address as the id"], G.MissingEndpointError)
    assert "not a known endpoint id" in str(dict(cases)["address as the id"])
    assert "$OLLAMA_BASE_URL" in str(dict(cases)["$OLLAMA_BASE_URL beside --endpoint C"])
    return "%d doors, C's own host as bait: all refuse" % len(cases)


def t_the_old_cd_host_refuses():
    """Ruling 2026-12-06 item 2's second clause, ".169 refuses", at every door that is left.

    There is no door that resolves an address any more, so .169 cannot reach the guard's
    RefusedDestinationError from here: it is refused as a bare host or as "not a known endpoint
    id".  The by-name entry in the guard is still asserted, so the stronger refusal is not lost,
    only no longer reachable through this module.
    """
    with env(host=None, base_url=None):
        errs = [refusal(OE.host_for_endpoint_id, "borntest", OLD_CD_HOST),
                refusal(OE.host_for_endpoint_id, "borntest", " %s " % OLD_CD_HOST),
                refusal(OE.host_for_endpoint_id, "borntest", "C", host=OLD_CD_HOST),
                refusal(OE.host_from_endpoint_arg, "borntest", ["s", "--host", OLD_CD_HOST])]
    with env(host=OLD_CD_HOST, base_url=None):
        errs.append(refusal(OE.host_for_endpoint_id, "borntest", "C"))
    for e in errs:
        assert isinstance(e, G.EndpointError) and str(e).startswith("REFUSED"), (type(e), str(e))
    assert OLD_CD_HOST in G.REFUSED_DESTINATIONS, "the guard's .169 entry is gone"
    assert OE.endpoint_label(OLD_CD_HOST) is None
    return "%d doors refuse .169; the guard still names it" % len(errs)


def t_the_new_cd_host_passes_and_comes_back_bare():
    """A module that refused everything would satisfy every check above.

    C and B4 (both on PORT) pass, by every spelling an operator can give, and come back as the
    bare host the guard holds -- no scheme, no port -- because every consumer interpolates it
    into "http://{host}:11434/...".  argv forms are taken OUT of argv, so a script's own
    positional reads are unchanged.
    """
    h = _c_host()
    with env(host=None, base_url=None):
        got = [OE.host_for_endpoint_id("borntest", "C"),
               OE.host_for_endpoint_id("borntest", " c ")]
        argv1 = ["s.py", "--endpoint", "C", "out.jsonl"]
        argv2 = ["s.py", "in.png", "--endpoint=C"]
        got += [OE.host_from_endpoint_arg("borntest", argv1),
                OE.host_from_endpoint_arg("borntest", argv2)]
        b4 = OE.host_for_endpoint_id("borntest", "B4")
    for g in got:
        assert g == h, (g, h)
        assert "://" not in g and ":" not in g and "/" not in g, g
    assert argv1 == ["s.py", "out.jsonl"] and argv2 == ["s.py", "in.png"], (argv1, argv2)
    assert b4 == _host_port(G.ENDPOINTS_BY_ID["B4"])[0], b4
    assert OE.endpoint_label(h) == "C" and OE.endpoint_label(b4) == "B4"
    return "C -> %s by four spellings, argv stripped; B4 -> %s" % (h, b4)


def t_closed_hosted_and_unknown_ids_refuse():
    """E and F (closed), the hosted ids, an unknown id, and the closed addresses all refuse.

    The closed letters are read from the guard's CLOSED_ENDPOINTS, not typed, and asserted to be
    two, so a change to the closed set reaches this check.  A hosted id must not come back as a
    LAN host: it raises the guard's HostedEndpointError, which names hosted_route.
    """
    closed = sorted(G.CLOSED_ENDPOINTS)
    letters = sorted(set(G.CLOSED_ENDPOINTS.values()))
    assert len(closed) == 2 and len(letters) == 2, (closed, letters)
    hosted = sorted(G.HOSTED_BY_ID)
    assert hosted, "no hosted ids: the hosted arm checks nothing"
    with env(host=None, base_url=None):
        for x in letters + closed + ["Z"]:
            e = refusal(OE.host_for_endpoint_id, "borntest", x)
            assert isinstance(e, G.MissingEndpointError), (x, type(e).__name__)
            assert "not a known endpoint id" in str(e), (x, str(e))
        for x in hosted:
            e = refusal(OE.host_for_endpoint_id, "borntest", x)
            assert isinstance(e, G.HostedEndpointError), (x, type(e).__name__)
            assert "hosted_route" in str(e), (x, str(e))
    return "closed %s, %s, hosted %s, and Z refused" % (
        "/".join(letters), ", ".join(closed), "/".join(hosted))


def t_an_id_off_this_port_refuses_rather_than_rerouting():
    """D is on :11435 and these call sites build http://{host}:11434/..., so D would reach C.

    Returning D's host would send the run to whatever answers on C's port while the operator
    asked for D, and the record would name D.  So an id whose URL is off PORT is refused, with
    that URL named.  The set is derived from the guard, so a new off-port id is covered too.
    """
    off = sorted(i for i, u in G.ENDPOINTS_BY_ID.items() if _host_port(u)[1] != OE.PORT)
    assert "D" in off, off
    with env(host=None, base_url=None):
        for i in off:
            e = refusal(OE.host_for_endpoint_id, "borntest", i)
            assert isinstance(e, OE.EndpointArgRefused), (i, type(e).__name__)
            assert G.ENDPOINTS_BY_ID[i] in str(e), (i, str(e))
    return "off-port %s refused with the URL named" % ", ".join(off)


def t_take_endpoint_arg_refuses_malformed_and_leaves_argv_alone():
    """The argv parser for the thirteen scripts without argparse.

    A refusal must leave argv as it was (a caller that catches it sees what it passed), and an
    argv with no --endpoint must come back unchanged with None -- the missing-endpoint refusal
    is the next function's, not this one's.
    """
    bad = (["s", "--endpoint"], ["s", "--endpoint", "--other"], ["s", "--endpoint", "C",
           "--endpoint=D"], ["s", "--host", "x"], ["s", "--host=x"])
    for argv in bad:
        before = list(argv)
        e = refusal(OE.take_endpoint_arg, argv)
        assert isinstance(e, OE.EndpointArgRefused), (before, type(e).__name__)
        assert argv == before, (before, argv)
    plain = ["s", "a.png", "b.jsonl"]
    assert OE.take_endpoint_arg(plain) is None and plain == ["s", "a.png", "b.jsonl"], plain
    first = ["--endpoint", "C"]          # argv[0] is the script and is never read
    assert OE.take_endpoint_arg(first) is None and first == ["--endpoint", "C"], first
    return "%d malformed argvs refused, argv unchanged; plain argv -> None" % len(bad)


# ---------------------------------------------------------------------------
# the module itself
# ---------------------------------------------------------------------------

def t_a_missing_guard_refuses_to_run_rather_than_running_unrefused():
    """Proved by mutation, with the real path as the null arm.

    The failure this guards against is not a crash, it is a degradation: a consumer that
    cannot find the guard must stop, never continue with no refusals in force.
    """
    saved_path = OE.GUARD_PATH
    saved_mod = sys.modules.pop("_reextract_endpoint_guard", None)
    try:
        OE.GUARD_PATH = os.path.join(HERE, "no_such_endpoint_guard.py")
        assert not os.path.isfile(OE.GUARD_PATH)
        e = refusal(OE._load_guard)
        assert isinstance(e, RuntimeError), type(e).__name__
        assert "will not run" in str(e), str(e)
        # The message interpolates the path with %r, which on Windows doubles every
        # separator, so the raw path is not a substring of it. Compare the repr.
        assert repr(OE.GUARD_PATH) in str(e), str(e)
        assert "no_such_endpoint_guard.py" in str(e), str(e)
    finally:
        OE.GUARD_PATH = saved_path
        sys.modules.pop("_reextract_endpoint_guard", None)
    # null arm: the same call, the real path, must load -- otherwise the red above proves
    # nothing about the path check in particular.
    mod = OE._load_guard()
    sys.modules["_reextract_endpoint_guard"] = mod
    assert hasattr(mod, "endpoint_for_id"), dir(mod)
    assert saved_mod is None or os.path.samefile(mod.__file__, saved_mod.__file__)
    return "missing -> RuntimeError naming the path; real path -> loads (null arm)"


def t_this_module_is_not_a_second_guard():
    """It holds no address of its own, allowed or refused, and makes no decision.

    Every refusal in this suite came out of pipeline/common/endpoint_guard.py. If an address
    were to appear in this module's code, there would be two tables to keep in step and the
    whole point of routing through the guard would be gone.
    """
    assert addresses_in_code("ollama_endpoint.py") == [], addresses_in_code("ollama_endpoint.py")
    assert os.path.normpath(OE.GUARD_PATH) == os.path.normpath(
        os.path.join(HERE, os.pardir, "common", "endpoint_guard.py")), OE.GUARD_PATH
    assert os.path.samefile(G.__file__, OE.GUARD_PATH), (G.__file__, OE.GUARD_PATH)
    return "no address in its code; resolves to %s" % os.path.relpath(OE.GUARD_PATH, HERE)


# ---------------------------------------------------------------------------
# the consumers
# ---------------------------------------------------------------------------

def t_the_code_scanner_can_see_an_address_in_code():
    """The instrument, proved in both directions before anything is scanned with it.

    A scan that cannot see the thing it looks for passes on every file. This bait holds the
    same address three times -- in a docstring, in a comment, and in code -- and the scanner
    must report exactly the one in code.
    """
    bait = (
        '"""A docstring naming 192.168.1.169."""\n'
        '# A comment naming 192.168.1.188.\n'
        'HOST = "192.168.1.179"\n'
        'def f():\n'
        '    """Only a docstring, naming 192.168.1.198."""\n'
    )
    found = sorted(set(IPV4.findall(code_only(bait))))
    assert found == ["192.168.1.179"], found
    assert IPV4.findall(bait).count("192.168.1.169") == 1, "the bait no longer baits"
    return "code literal seen; docstring and comment literals ignored"


def t_the_getenv_scanner_can_see_an_endpoint_default():
    """The second instrument, proved on bait before the seven are scanned with it.

    Three ways the defect could be written, and one way it could not: a model name is not an
    endpoint, and a scanner that flags it would have to be ignored, which is how a scanner
    stops being read at all.
    """
    bait = (
        'import os\n'
        'A = os.getenv("OLLAMA_HOST", "192.168.1.169")\n'
        'B = os.getenv("VISION_SERVER", "x")\n'
        'C = os.getenv("PROBE_MODEL", "gemma4:31b")\n'
        'D = os.getenv("OLLAMA_HOST")\n'
        'E = os.getenv("API_BASE_URL", os.getenv("FALLBACK", "y"))\n'
    )
    pairs = getenv_defaults(bait)
    flagged = sorted(k for k, _ in pairs if names_an_endpoint(k))
    assert flagged == ["API_BASE_URL", "OLLAMA_HOST", "VISION_SERVER"], flagged
    # FALLBACK is seen but not flagged, which is the pair of facts this bait is for: the ast
    # scan reaches a getenv nested inside another call's argument list -- where a regex ending
    # at the first bracket does not -- and the name class then correctly leaves it alone.
    assert "FALLBACK" in [k for k, _ in pairs], "a nested getenv was not seen"
    assert not names_an_endpoint("FALLBACK"), "the name class widened"
    assert "PROBE_MODEL" in [k for k, _ in pairs], "the scanner missed a getenv entirely"
    assert not names_an_endpoint("PROBE_MODEL"), "a model name counted as an endpoint"
    assert "OLLAMA_HOST" not in [k for k, d in pairs if d == "<expr>"]
    return "endpoint defaults flagged, a model default not, a nested default seen"


def _declares_arg(src, flag):
    """True if `src` calls .add_argument(...) with `flag` as one of its string arguments, by ast.

    Replaces a substring test for '"--host"' over code_only(): code_only goes through
    ast.unparse, which writes every string with single quotes, so that test could never fire.
    """
    for node in ast.walk(ast.parse(src)):
        if (isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "add_argument"
                and any(isinstance(x, ast.Constant) and x.value == flag for x in node.args)):
            return True
    return False


def t_the_argument_scanner_can_see_a_declared_flag():
    """The instrument, proved on bait -- and the dead check it replaces, shown dead.

    The bait declares --host with double quotes, as every file here writes it.  The old test
    ('"--host"' in code_only(...)) is run on the same bait and must MISS: that is the finding.
    """
    bait = 'import argparse\nap = argparse.ArgumentParser()\nap.add_argument("--host", default=None)\n'
    assert _declares_arg(bait, "--host"), "the scanner cannot see a declared --host"
    assert not _declares_arg(bait, "--endpoint"), "the scanner sees a flag that is not there"
    assert not _declares_arg('x = "--host"\n', "--host"), "a bare string counted as a flag"
    assert '"--host"' not in code_only(bait), "the old check would have fired; re-examine"
    return "add_argument(\"--host\") seen by ast; the old substring check misses it on the same bait"


def t_all_consumers_route_through_this_module():
    """Each of the seventeen imports an endpoint-ID entry point and calls it, by source.

    Counted per file so a file that imports it and never calls it -- the shape a half-applied
    patch leaves -- goes red rather than passing on the import alone.  A file that declares
    --host must also declare --endpoint and hand the --host value to host_for_endpoint_id,
    where it is refused; a --host read anywhere else would be a bare host that is used.
    """
    missing = [f for f in CONSUMERS if not os.path.isfile(os.path.join(HERE, f))]
    assert not missing, "named consumers absent: %s" % missing
    for f in CONSUMERS:
        src = read(f)
        code = code_only(src)
        m = re.search(r"from ollama_endpoint import (host_for_endpoint_id|host_from_endpoint_arg)\b",
                      code)
        assert m, "%s does not import an endpoint-ID entry point" % f
        calls = len(re.findall(r"\b%s\(" % m.group(1), code))
        assert calls >= 1, "%s imports the entry point and never calls it" % f
        assert "require_bare_host" not in code, "%s still names require_bare_host" % f
        if _declares_arg(src, "--host"):
            assert _declares_arg(src, "--endpoint"), "%s takes --host but not --endpoint" % f
            assert re.search(r"host_for_endpoint_id\([^)]*host=\w+\.host\b", code), (
                "%s declares --host and does not hand it to host_for_endpoint_id" % f)
        elif m.group(1) == "host_for_endpoint_id":
            assert _declares_arg(src, "--endpoint"), "%s takes no --endpoint" % f
    return "%d/%d consumers import and call an endpoint-ID entry point" % (len(CONSUMERS),
                                                                         len(CONSUMERS))


def t_no_consumer_holds_an_address_or_a_getenv_default():
    """The defect itself: an address in the code, or a default behind os.getenv.

    Both halves are needed. An address with no getenv is the model_bakeoff shape (an argparse
    default); a getenv with no address would be a default supplied some other way.
    """
    for f in CONSUMERS:
        code = code_only(read(f))
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
        assert "OLLAMA_HOST" not in code, (
            "%s reads the endpoint environment directly; it must go through the guard" % f)
        for key, default in getenv_defaults(code):
            assert not names_an_endpoint(key), (
                "%s: an endpoint default remains: getenv(%r, %r)" % (f, key, default))
    return "no address, no $OLLAMA_HOST read, no endpoint getenv default in any of the %d" % (
        len(CONSUMERS),)


def t_the_remainder_is_empty_and_the_directory_census_is_pinned():
    """No script in this directory holds an address, and the consumer list is complete.

    This check used to pin the remainder at exactly six by name, and it went red the moment
    they were fixed -- which is what a gate in both directions is for, and the reason the
    fix could not land unrecorded. It now pins the remainder at EMPTY.

    The second half matters more than the first now. With the remainder empty, "no addresses
    found" is also what a scan over nothing returns, so the check would pass if the
    directory were emptied or if the scanner stopped finding files. So the census is pinned
    too: every .py file here is either a consumer in THIRTEEN, this suite, the entry point,
    or on a named list of files that do not send. A new script appears as a red check, and
    somebody has to say which it is.
    """
    holders = {}
    for f in sorted(os.listdir(HERE)):
        if not f.endswith(".py") or f == os.path.basename(__file__):
            continue
        if f in GUARD_SIDE:     # RULING c414ef89: "outside the guard and its tests"
            continue
        found = addresses_in_code(f)
        if f in ADDRESS_EXCEPTIONS:
            assert found == sorted(ADDRESS_EXCEPTIONS[f]), (
                "%s holds %s, but its named exception (RULING 1af9cebd item A) is exactly %s"
                % (f, found, sorted(ADDRESS_EXCEPTIONS[f])))
            continue
        if found:
            holders[f] = found
    assert holders == {}, "an address is back in code: %s" % holders
    assert len(ADDRESS_EXCEPTIONS) == 1, "item A named ONE exception: %s" % sorted(ADDRESS_EXCEPTIONS)
    assert "192.168.1.179" in G.CLOSED_ENDPOINTS, "E is no longer closed; re-derive this"
    assert "192.168.1.169" in G.REFUSED_DESTINATIONS, "the .169 refusal is gone"
    # An empty remainder is also what a scan over nothing returns, so the population is
    # pinned as well -- by who can SEND, derived here rather than hand-listed. A new file that
    # imports a client library turns this red and somebody has to say which class it is in.
    present = sorted(f for f in os.listdir(HERE) if f.endswith(".py"))
    assert len(present) > 20, "only %d .py found -- the scan is not looking at the directory"
    senders = {f for f in present if imported_modules(read(f)) & CLIENT_LIBRARIES}
    classes = (set(CONSUMERS) | set(SEND_LAYERS) | set(ENTRY_BY_ID)
               | set(HOSTED_ROUTED) | set(HOSTED_ROUTED_VIA) | set(SOCKET_BLOCKING_TESTS))
    declared = classes | {"ollama_endpoint.py", os.path.basename(__file__)}
    undeclared = sorted(senders - declared)
    assert not undeclared, (
        "these reach a client library and are in no class: %s -- put each in THIRTEEN if it "
        "obtains an address, SEND_LAYERS if its caller supplies one, ENTRY_BY_ID if it takes an "
        "endpoint ID, HOSTED_ROUTED or HOSTED_ROUTED_VIA if it goes to a hosted service, or "
        "SOCKET_BLOCKING_TESTS, and say which "
        "in the commit" % undeclared)
    gone = sorted((classes | set(GUARD_SIDE)) - set(present))
    assert not gone, "listed but absent: %s" % gone
    (exc_file, exc_addrs), = ADDRESS_EXCEPTIONS.items()
    return ("no address in %d .py files outside %d guard-side and 1 named exception (%s: %s); "
            "%d senders declared (%d entry points, %d by id, %d send layers, %d hosted-routed, "
            "%d socket-blocking tests)"
            % (len(present), len(GUARD_SIDE), exc_file, ", ".join(exc_addrs), len(senders),
               len(THIRTEEN), len(ENTRY_BY_ID), len(SEND_LAYERS), len(HOSTED_ROUTED),
               len(SOCKET_BLOCKING_TESTS)))


def _assigns_to(src, dotted):
    """True if any assignment target (tuple targets unpacked) unparses to `dotted`."""
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                for e in (t.elts if isinstance(t, ast.Tuple) else [t]):
                    if ast.unparse(e) == dotted:
                        return True
    return False


def t_every_declared_class_has_its_property():
    """A class is a claim about the file, so each one is checked for the property that earns it.

    Added 2026-12-17 under RULING c414ef89ec667300.  Without this, a list is a way out of the
    holders scan or the sender census: a file parked in GUARD_SIDE or SOCKET_BLOCKING_TESTS would
    pass for no reason.  Each property is positive, so a mutant that removes it turns this red.
    """
    for f in GUARD_SIDE:
        code = code_only(read(f))
        assert "endpoint_guard" in code, "%s is GUARD_SIDE but names no endpoint_guard" % f
        assert not (imported_modules(read(f)) & CLIENT_LIBRARIES), (
            "%s is GUARD_SIDE but imports a client library" % f)
    for f in ENTRY_BY_ID:
        code = code_only(read(f))
        assert "endpoint_for_id(" in code, "%s is ENTRY_BY_ID but never calls endpoint_for_id" % f
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
        assert "OLLAMA_HOST" not in code, "%s reads the environment" % f
        assert not _declares_arg(read(f), "--host"), "%s still accepts --host" % f
    for f in HOSTED_ROUTED:
        code = code_only(read(f))
        assert "hosted_route(" in code, "%s is HOSTED_ROUTED but never calls hosted_route" % f
        assert "load_pinned_guard()" in code, (
            "%s is HOSTED_ROUTED but its route is not from the pinned guard" % f)
        assert "read_key()" in code, "%s is HOSTED_ROUTED but never reads the route's key" % f
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
    for f, (mod, alias) in sorted(HOSTED_ROUTED_VIA.items()):
        code = code_only(read(f))
        assert mod + ".py" in HOSTED_ROUTED, "%s routes via %s, which is not HOSTED_ROUTED" % (f, mod)
        assert "import %s as %s" % (mod, alias) in code, "%s does not import %s as %s" % (f, mod, alias)
        for use in ("%s._key()" % alias, "%s._route_record()" % alias):
            assert use in code, "%s is HOSTED_ROUTED_VIA but never calls %s" % (f, use)
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
    for f in KEY_FROM_ROUTE_ONLY:
        assert f in HOSTED_ROUTED or f in HOSTED_ROUTED_VIA, "%s is in no routed class" % f
        assert _env_key_reads(read(f)) == [], (
            "%s reads a key from the environment: %s" % (f, _env_key_reads(read(f))))
    for f in SOCKET_BLOCKING_TESTS:
        assert f.startswith("test_"), "%s is not a test" % f
        assert _assigns_to(read(f), "socket.socket.connect"), (
            "%s is SOCKET_BLOCKING_TESTS but never replaces socket.socket.connect" % f)
    return ("%d guard-side, %d by id, %d hosted-routed, %d routed-via, %d key-from-route-only, "
            "%d socket-blocking: each has its property"
            % (len(GUARD_SIDE), len(ENTRY_BY_ID), len(HOSTED_ROUTED), len(HOSTED_ROUTED_VIA),
               len(KEY_FROM_ROUTE_ONLY), len(SOCKET_BLOCKING_TESTS)))


# A literal URL whose host is a NAME (letters and dots), not a numeric address and not a
# "{host}" template: that is a hosted service, because every local endpoint here is reached by
# an address the guard hands out.  Read from code with comments stripped; strings are kept,
# because a URL lives in a string.
HOSTED_URL = re.compile(r"https?://([A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+)+)")


def hosted_hosts(src):
    return sorted(set(h.lower() for h in HOSTED_URL.findall(code_only(src))))


def _unlocked_send_refusals(src):
    """Each `if a.send:` block whose first non-print statement is `return 2`, by ast."""
    found, total = 0, 0
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.If) and ast.unparse(node.test) == "a.send":
            total += 1
            body = [b for b in node.body
                    if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Call)
                            and ast.unparse(b.value.func) == "print")]
            if body and isinstance(body[0], ast.Return) and ast.unparse(body[0]) == "return 2":
                found += 1
    return found, total


def t_the_unlocked_localizer_send_is_closed():
    """localizer45_run's --send without --lock refuses before any key is read.

    Added 2026-12-21 (ruling 5c043ca76d1b7fb9, "No tier run until every hosted caller goes
    through the guard's route").  Its Anthropic arm read its own key file and checked its own
    allow-list, outside hosted_route.  The file is HOSTED_ROUTED because its tier path calls
    hosted_route, so the file-level census could not see this path: the check is on the path.
    STATIC: it reads the code, it does not run the send.  It proves itself on a refusing and a
    non-refusing sample first.
    """
    shut = "def m(a):\n    if a.send:\n        print('REFUSED')\n        return 2\n"
    open_ = "def m(a):\n    if a.send:\n        key = read_anthropic_key()\n        return 2\n"
    assert _unlocked_send_refusals(shut) == (1, 1), _unlocked_send_refusals(shut)
    assert _unlocked_send_refusals(open_) == (0, 1), _unlocked_send_refusals(open_)
    found, total = _unlocked_send_refusals(read("localizer45_run.py"))
    assert total == 1, "expected one `if a.send:` in localizer45_run.py, found %d" % total
    assert found == 1, "localizer45_run.py's unlocked --send no longer refuses first"
    return "the one `if a.send:` block refuses (return 2) before any other statement"


def t_every_file_naming_a_hosted_host_is_routed():
    """Chris, 2026-12-21: "No tier run until every hosted caller goes through the guard's route.
    Fix the one that does not, with a test that fails if a new caller bypasses it."

    The population is DERIVED, not listed: every .py file here, tests and the guard side apart,
    whose code holds a URL to a named host.  Each must be HOSTED_ROUTED, and so must carry that
    class's property (hosted_route from the pinned guard, key from read_key()).  A new caller
    that posts to a hosted service turns this red whatever list it is put on, and there is no
    longer an unrouted list to put it on.  A hosted caller with no literal URL of its own reaches
    one through a routed module, and is HOSTED_ROUTED_VIA, which the sender census covers.

    LIMITS, said here so the green is not read wider than it is: this directory only; a URL
    assembled at run time from parts holds no literal and is not seen; a test file is not scanned
    (the guard-side tests and the socket-blocking tests name hosted hosts on purpose).
    """
    # The instrument, both directions, before the population: a probe that misses passes on nothing.
    seen = hosted_hosts('u = "https://openrouter.ai/api/v1/chat/completions"\n')
    assert seen == ["openrouter.ai"], seen
    for local in ('u = "http://{host}/api/chat"\n', 'u = "http://127.0.0.1:11434/x"\n',
                  '# see https://openrouter.ai/docs\nx = 1\n'):
        assert hosted_hosts(local) == [], (local, hosted_hosts(local))
    present = sorted(f for f in os.listdir(HERE) if f.endswith(".py"))
    assert len(present) > 20, "only %d .py found -- the scan is not looking at the directory" % len(present)
    scanned = [f for f in present if not f.startswith("test_") and f not in GUARD_SIDE]
    callers = {f: hosted_hosts(read(f)) for f in scanned}
    callers = {f: h for f, h in callers.items() if h}
    # The literal this check exists for must be found where it is known to be, or a green means
    # the scanner went blind rather than that every caller is routed.
    assert "openrouter.ai" in callers.get("escalation_tier.py", []), sorted(callers)
    assert "openrouter.ai" in callers.get("hebrew_frontier_or.py", []), sorted(callers)
    unrouted = sorted(f for f in callers if f not in HOSTED_ROUTED)
    assert not unrouted, (
        "these name a hosted host and are not on the guard's route: %s -- route each through the "
        "pinned guard's hosted_route and list it in HOSTED_ROUTED" % {f: callers[f] for f in unrouted})
    assert "HOSTED_UNROUTED" not in globals(), "an unrouted class is back"
    return "%d of %d non-test files name a hosted host; all %d are HOSTED_ROUTED (%s)" % (
        len(callers), len(scanned), len(callers), ", ".join(sorted(callers)))


def t_a_send_layer_obtains_no_address_of_its_own():
    """The send layers take `host` from their caller: no literal, no environment read.

    This is the property that keeps the entry-point boundary real. These files are where the
    POST actually happens, so if one of them ever resolves its own address the guard stops
    being on the path and every check above it is measuring a route nothing takes. A negative
    assertion is the right shape here: there is nothing for them to do correctly, only
    something they must not start doing.
    """
    for f in SEND_LAYERS:
        code = code_only(read(f))
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
        assert "OLLAMA_HOST" not in code, "%s reads the environment; it is an entry point now" % f
        # Only ENDPOINT defaults. getenv_defaults returns every default in the file, and
        # hebrew_recrop.py legitimately defaults TESSERACT_CMD to a local binary path -- a
        # local tool path is not an address, and the filter the consumer check next door
        # already uses is names_an_endpoint.
        for key, default in getenv_defaults(code):
            assert not names_an_endpoint(key), (
                "%s defaults the endpoint variable %s to %r" % (f, key, default))
        # and it must still be reached with a host, i.e. it has not grown a default parameter
        tree = ast.parse(read(f))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = [a.arg for a in node.args.args]
                if "host" not in args:
                    continue
                i = args.index("host") - (len(args) - len(node.args.defaults))
                if i >= 0:
                    d = node.args.defaults[i]
                    assert isinstance(d, ast.Constant) and d.value is None, (
                        "%s:%s has a default host" % (f, node.name))
    return "%d send layers hold no address, read no env, default no host" % len(SEND_LAYERS)


def t_no_network_call_and_no_model_call_in_this_file():
    """The same claim the guard's born-test makes, for this suite.

    Nothing here connects to anything. Any green in this file is a statement about code, never
    about a machine.
    """
    forbidden = {"httpx", "requests", "urllib", "urllib3", "socket", "http", "subprocess"}
    # By ast, not by substring: this file names those libraries in the line above, so a
    # substring scan would match its own forbidden list and could only ever go red. What is
    # being asked is which modules the file imports, and that is a question about the tree.
    imported = imported_modules(read(os.path.basename(__file__)))
    assert not (imported & forbidden), sorted(imported & forbidden)
    # the instrument, proved: the same scan over bait that does import one
    bait = imported_modules("import os\nimport httpx as h\nfrom socket import socket\n")
    assert bait & forbidden == {"httpx", "socket"}, sorted(bait)
    return "imports %d modules, none of %d client libraries" % (len(imported), len(forbidden))



# ---------------------------------------------------------------------------
# The behavioural checks: through main(), with the send layer replaced.
# ---------------------------------------------------------------------------

# Everything in this directory that sends does it through one call -- httpx.post in
# extract_apparatus.transcribe. two_model_flag imports `transcribe` by name, so its globals
# are extract_apparatus's module dict and replacing the attribute there covers it too.
#
# (argv, env-overrides) per consumer. argv is what argparse must see for parse_args to reach
# the resolve line; the paths in it never exist, because a refusal must happen before anything
# looks at them. A consumer whose refusal came AFTER a file read would fail on the missing
# file instead, with a different exception, and that is also a finding.
ENTRY_POINTS = (
    ("build_truthset", ["build_truthset.py"], {}),
    ("extract_apparatus", ["extract_apparatus.py", "no_such_page.png"], {}),
    ("two_model_corpus", ["two_model_corpus.py", "--census", "no_such.jsonl",
                          "--out", "no_such_out.jsonl"], {}),
    ("vol7_run", ["vol7_run.py"], {}),
    ("nikud_audit_run", ["nikud_audit_run.py"], {"AUDIT_DIR": None}),   # None -> the temp dir
    ("run_vol1", ["run_vol1.py"], {"VOL1_OUT": None}),                  # None -> temp/out.jsonl
)


class SendAttempted(AssertionError):
    """Raised instead of sending. A test that could reach the network is the damage."""


class _NoSend(object):
    """Stands in for httpx. Any attribute access that could send raises.

    Not a mock that records the call: there is no legitimate send in this suite, so the only
    useful behaviour is to fail loudly. If a refusal ever stops working, this turns a run that
    would have addressed a closed production endpoint into a red check.
    """

    def __getattr__(self, name):
        raise SendAttempted(
            "a send was attempted through httpx.%s -- a refusal did not hold" % name)


def _run_entry_point(mod_name, argv, overrides, tmp, host, extra=()):
    """Import the consumer, stub its send layer, call main() with `extra` appended to argv and
    $OLLAMA_HOST set to `host` (None: unset), and return what it raised.

    The import is inside the call and not at the top of this file so that a consumer which
    cannot be imported fails as one check rather than as a collection error, and so that the
    import happens under the temporary environment rather than the operator's.
    """
    import importlib

    ea = importlib.import_module("extract_apparatus")
    saved_httpx = getattr(ea, "httpx", None)
    saved_argv = list(sys.argv)
    saved_stdout = sys.stdout
    saved_env = {k: os.environ.get(k) for k in overrides}
    ea.httpx = _NoSend()
    # A throwaway stdout for the duration. build_truthset.py:49 and extract_apparatus.py:122
    # do `sys.stdout = io.TextIOWrapper(sys.stdout.buffer, ...)`, which is harmless once per
    # process and is what they do in real use. Called twice in one process it stacks a
    # wrapper over the previous wrapper's buffer, and the collected intermediate closes that
    # buffer -- so the suite's next print raised ValueError instead of showing a FAIL line.
    # Pointing the consumers at a BytesIO keeps the real stdout out of their reach entirely.
    sys.stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    try:
        for k, v in overrides.items():
            os.environ[k] = tmp if v is None and k == "AUDIT_DIR" else (
                os.path.join(tmp, "out.jsonl") if v is None else v)
        if "AUDIT_DIR" in overrides:
            with io.open(os.path.join(tmp, "recrop_pages.json"), "w", encoding="utf-8") as fh:
                fh.write(u"[]")
        sys.argv = list(argv) + list(extra)
        mod = importlib.import_module(mod_name)
        with env(host=host):
            return refusal(mod.main)
    finally:
        sys.argv = saved_argv
        sys.stdout = saved_stdout
        if saved_httpx is not None:
            ea.httpx = saved_httpx
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def t_every_entry_point_refuses_a_missing_endpoint_when_actually_called():
    """main() with no --endpoint raises the guard's MissingEndpointError -- not NameError.

    This is the check the source scanners cannot make. Twice while removing these defaults I
    produced a file that imported the entry point, called it, compiled, satisfied every anchor
    assertion in the patch, and raised NameError on the first real run: once from a value used
    in its own definition, once from a use site left reading a constant that had been deleted.
    A scanner that asks "does this file call host_for_endpoint_id" answers yes in both cases.

    So the exception TYPE is the assertion, and NameError/AttributeError/TypeError are called
    out by name: those are what a half-applied patch raises, and reading one of them as
    "it refused" is how this would have shipped.
    """
    import tempfile

    seen = []
    for mod_name, argv, overrides in ENTRY_POINTS:
        tmp = tempfile.mkdtemp(prefix="oe_entry_")
        e = _run_entry_point(mod_name, argv, overrides, tmp, host=None)
        assert not isinstance(e, (NameError, AttributeError, TypeError)), (
            "%s: main() raised %s, not a refusal -- this is the shape a half-applied patch "
            "leaves (a name used in its own definition, or a use site still reading a deleted "
            "constant): %s" % (mod_name, type(e).__name__, e))
        assert isinstance(e, G.MissingEndpointError), (
            "%s: expected MissingEndpointError, got %s: %s" % (mod_name, type(e).__name__, e))
        assert "--endpoint" in str(e), (mod_name, str(e)[:200])
        left = [f for f in os.listdir(tmp) if f != "recrop_pages.json"]
        assert left == [], (
            "%s: a refusal left files behind in %s: %s -- the resolve is not early enough"
            % (mod_name, tmp, left))
        seen.append(mod_name)
    return "%d entry points refuse a missing --endpoint, nothing written" % len(seen)


def t_every_entry_point_refuses_closed_endpoint_e_when_actually_called():
    """main() refuses E by every door left to it, and a bare host even when it is C's own.

    .179 is endpoint E, closed. It is what all six of these scripts defaulted to before the
    2026-12 fixes, so this is the arm that says the removed default is now refused rather than
    merely absent.  Since RULING d9e5cff11242fd5b item C it can arrive only as `--endpoint E`,
    `--endpoint <its address>`, or $OLLAMA_HOST beside a valid `--endpoint C`; and `--host` is
    refused even with the ALLOWED C host.  The send layer is replaced for the duration: if a
    refusal did not hold, this check goes red instead of a closed production endpoint receiving
    model traffic.  Nothing may be left in the temp dir after a refusal.

    LIMIT: these six are driven through main(); the other eleven consumers are checked by
    source only (t_all_consumers_route_through_this_module), because their main() reads data
    paths before or around the resolve and driving them would touch real data.
    """
    import tempfile

    # The stub, proved before it is relied on. No mutation available here drives traffic
    # through it: extract_apparatus reads its image before it posts, so a run with the guard
    # removed dies on the missing file rather than reaching httpx. Making a mutation that DID
    # reach the send would mean letting a real page through to a real address, which is the
    # damage. So the instrument is checked directly.
    try:
        _NoSend().post("http://192.168.1.179:11434/api/generate")
        raise AssertionError("the send stub did not raise -- a broken refusal could SEND and "
                             "these checks would not notice")
    except SendAttempted:
        pass

    e_addr = "192.168.1.179"
    e_letter = G.CLOSED_ENDPOINTS[e_addr]
    doors = (
        ("--endpoint %s" % e_letter, None, ["--endpoint", e_letter], G.MissingEndpointError),
        ("--endpoint <E address>", None, ["--endpoint", e_addr], G.MissingEndpointError),
        ("$OLLAMA_HOST=<E address> --endpoint C", e_addr, ["--endpoint", "C"],
         OE.EndpointArgRefused),
        ("--host <C host>", None, ["--host", _c_host()], OE.EndpointArgRefused),
    )
    n = 0
    for mod_name, argv, overrides in ENTRY_POINTS:
        for label, host, extra, want in doors:
            tmp = tempfile.mkdtemp(prefix="oe_entry_e_")
            e = _run_entry_point(mod_name, argv, overrides, tmp, host=host, extra=extra)
            assert not isinstance(e, SendAttempted), "%s %s SENT: %s" % (mod_name, label, e)
            assert isinstance(e, want), (
                "%s %s: expected %s, got %s: %s"
                % (mod_name, label, want.__name__, type(e).__name__, e))
            assert str(e).startswith("REFUSED"), (mod_name, label, str(e)[:200])
            left = [f for f in os.listdir(tmp) if f != "recrop_pages.json"]
            assert left == [], "%s %s: a refusal left files behind: %s" % (mod_name, label, left)
            n += 1
    return ("%d entry points x %d doors = %d refusals of E or a bare host, nothing written; "
            "send stub bites" % (len(ENTRY_POINTS), len(doors), n))


def resolves_at_import(src):
    """Line numbers where importing `src` would resolve an endpoint. Possibly empty.

    "Resolve" is a call of host_for_endpoint_id, host_from_endpoint_arg, or the retired
    require_bare_host (kept in the set so a revert is still caught).

    The predicate is "executes on import", not "is a top-level statement". Those differ in
    one place that matters here: `if __name__ == "__main__":` is a top-level statement whose
    body does not run on import, and two of the thirteen resolve there. Reading the nesting
    instead of the import-time behaviour reported both as defects.

    Both exclusions are narrow on purpose. A function or class body is skipped because it is
    not called here; a __main__ guard is skipped only when its test is literally that
    comparison, so `if __name__ == "__main__" or DEBUG:` is NOT excluded -- a wider test
    could be true on import and the exclusion must not cover it.
    """
    out = []
    for node in ast.parse(src).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, ast.If) and _is_main_guard(node.test):
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Call)
                    and getattr(sub.func, "id", getattr(sub.func, "attr", None))
                    in RESOLVERS):
                out.append(sub.lineno)
    return out


RESOLVERS = ("host_for_endpoint_id", "host_from_endpoint_arg", "require_bare_host")


def _is_main_guard(test):
    """True only for exactly `__name__ == "__main__"`, in either operand order."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq) and len(test.comparators) == 1):
        return False
    sides = (test.left, test.comparators[0])
    names = {s.id for s in sides if isinstance(s, ast.Name)}
    consts = {s.value for s in sides if isinstance(s, ast.Constant)}
    return names == {"__name__"} and consts == {"__main__"}


def t_no_consumer_resolves_an_address_at_module_scope():
    """The endpoint is resolved inside a function, never at import, in all seventeen.

    Two of the six did resolve at module scope (`HOST = os.getenv(...)` at column zero). That
    form is worse than it looks: a guard call added to such a file still passes a test that
    patches the environment and then calls a helper, while a real run builds its URL at import
    from the unpatched value. It also makes importing the module -- which summarize_vol1.py
    does -- fail or send rather than refuse at the point of work.

    By ast and not by indentation: a line's leading whitespace is not the question, the tree
    is. A call anywhere in a module-level statement counts, including inside a comprehension
    or a default argument, which is the shape that would otherwise slip through.
    """
    offenders = []
    for f in CONSUMERS:
        offenders += ["%s:%d" % (f, n) for n in resolves_at_import(read(f))]
    assert not offenders, "resolved at import: %s" % offenders
    # The instrument, both directions and for every name, because the __main__ exclusion is
    # invisible: if it over-reached, this check would pass by looking at nothing.
    for r in RESOLVERS:
        caught = resolves_at_import("H = %s('x')" % r)
        assert caught == [1], "a bare module-scope %s is no longer caught: %s" % (r, caught)
        guarded = resolves_at_import(
            "if __name__ == '__main__':\n    h = %s('x')\n" % r)
        assert guarded == [], "the __main__ exclusion does not apply: %s" % guarded
        inside = resolves_at_import("def main():\n    h = %s('x')\n" % r)
        assert inside == [], "a call inside a function is being read as import-time"
    return "nothing in the %d resolves at import; exclusion proved both ways for %d names" % (
        len(CONSUMERS), len(RESOLVERS))


def t_endpoint_label_derives_the_letter_from_the_address_and_only_that_way():
    """address -> letter is permitted and derived; letter -> address is not offered for records.

    (host_for_endpoint_id does map a CURRENT id to its current host, through the guard, for a new
    run -- RULING d9e5cff11242fd5b item C requires it.  What the 2026-12-06 ruling forbids is
    rebuilding a PAST run's address from its letter; no helper here reads a record's letter.)

    Chris's ruling of 2026-12-06: "every run record stores the real address it sent to, as well
    as the endpoint letter. Never rebuild a past run's address from the letter." So this
    function exists in one direction only, and the letter it returns is read out of the guard's
    own ENDPOINTS_BY_ID rather than from a copy here.

    The B4 case is what proves it reads the table: a hardcoded "C" would pass every .213 case
    and fail this one.
    """
    assert OE.endpoint_label("192.168.1.213") == "C", OE.endpoint_label("192.168.1.213")
    assert OE.endpoint_label("192.168.1.198") == "B4", OE.endpoint_label("192.168.1.198")
    # D is :11435 and these call sites can only reach :11434, so D is not reachable from here
    # and must not be claimed. The address alone does not name an endpoint; address+port does.
    assert OE.PORT == 11434, OE.PORT
    assert G.ENDPOINTS_BY_ID["D"].endswith(":11435"), G.ENDPOINTS_BY_ID["D"]
    # An address with no entry returns None rather than a guess. .169 is the case that matters:
    # it was C until 2026-12-06, so a function willing to guess would label it C.
    assert OE.endpoint_label("192.168.1.169") is None
    assert OE.endpoint_label("192.168.1.179") is None
    assert OE.endpoint_label("not-an-address") is None
    # No reverse direction is exported, which is the ruling's actual prohibition.
    assert not any("label" in n and n != "endpoint_label" for n in OE.__all__), OE.__all__
    assert not hasattr(OE, "address_for_label"), "a letter-to-address route exists"
    return "C and B4 derived from the guard's table, unknown -> None, no reverse route"

def _env_key_reads(src):
    """Reads of a KEY (not a key-file path) from the environment, by ast, unparsed.

    A read is os.getenv(x), os.environ.get(x) or os.environ[x] whose x is a name or attribute
    ending in KEY_ENV, or a string literal ending in _API_KEY.  KEY_FILE_ENV and a literal
    ending in _KEY_FILE name a PATH, which is what the hosted route takes, and do not match.
    """
    found = []
    for node in ast.walk(ast.parse(src)):
        arg = None
        if isinstance(node, ast.Call) and node.args and ast.unparse(node.func) in (
                "os.getenv", "os.environ.get", "getenv", "environ.get"):
            arg = node.args[0]
        elif isinstance(node, ast.Subscript) and ast.unparse(node.value) in ("os.environ", "environ"):
            arg = node.slice
        if arg is None:
            continue
        if isinstance(arg, (ast.Name, ast.Attribute)) and ast.unparse(arg).endswith("KEY_ENV"):
            found.append(ast.unparse(node))
        elif (isinstance(arg, ast.Constant) and isinstance(arg.value, str)
              and arg.value.endswith("_API_KEY")):
            found.append(ast.unparse(node))
    return found


def t_the_env_key_scanner_can_see_a_key_read():
    """The KEY_FROM_ROUTE_ONLY property is a scan that finds nothing, so the scan is proved.

    Bait in every spelling it claims to see, and a key-file path it must not see.  (RULING
    d9e5cff1 item B.)  Until 2026-12-21 it was also proved on one real read, localizer45_run.py's
    os.environ.get(H.KEY_ENV); that read is gone (ruling 5c043ca76d1b7fb9), so the positive arm
    is now the bait alone, plus the verbatim old line, which must still be seen.
    """
    bait = ("import os\n"
            "a = os.getenv(KEY_ENV)\n"
            "b = os.environ.get(H.KEY_ENV)\n"
            "c = os.environ['OPENROUTER_API_KEY']\n"
            "d = os.getenv('FRONTIER_API_KEY', '')\n")
    seen = _env_key_reads(bait)
    assert len(seen) == 4, "the scanner saw %d of 4 bait reads: %s" % (len(seen), seen)
    path_only = ("import os\n"
                 "a = os.environ.get(KEY_FILE_ENV, '')\n"
                 "b = os.environ.get(cfg['key_file_env'])\n"
                 "c = os.environ['GYA_ANTHROPIC_KEY_FILE']\n")
    assert _env_key_reads(path_only) == [], _env_key_reads(path_only)
    old = ("import os\n"
           "def f():\n"
           "    key = os.environ.get(H.KEY_ENV)\n"
           "    return key\n")
    assert len(_env_key_reads(old)) == 1, "the scanner does not see localizer45_run's old read"
    real = _env_key_reads(read("localizer45_run.py"))
    assert real == [], "localizer45_run.py reads a key from the environment again: %s" % real
    return ("4 bait reads seen, 3 key-file paths not, the old localizer line seen; "
            "localizer45_run.py now reads none")


def t_the_hosted_routes_refuse_closed_hardware_when_actually_called():
    """Item B by behaviour: each new route reaches the PINNED guard's hosted_route, which refuses.

    The pinned guard's resolver is made to answer every hosted name with a closed endpoint's
    address (read from its table, not typed).  hosted_route checks the destination before the
    approval record and the key file, so the refusal comes before any key is read, and nothing
    here can send: the route raises before a URL is used.  A route that did not go through the
    pinned guard would not see this resolver, and would not raise ClosedEndpointError.

    No DNS either way.  Every OTHER guard module loaded in this process (this directory's own
    copy, and any other name it was loaded under) gets a resolver that records the name and
    answers with nothing, so a route through an unpinned copy is refused as unresolvable and
    reported as UNPINNED, rather than resolving a hosted name for real.

    LIMIT: cost_recompute.py reads its run record before routing, and score45_run.py routes
    through hebrew_frontier_or; both are checked by source only (the class properties above).
    """
    import importlib
    import guard_pin
    PG = guard_pin.load_pinned_guard()
    closed = sorted(PG.CLOSED_ENDPOINTS)[0]
    H = importlib.import_module("hebrew_frontier_or")
    AF = importlib.import_module("hebrew_aperture_frontier")
    ET = importlib.import_module("escalation_tier")
    doors = (("hebrew_frontier_or._key()", H._key),
             ("escalation_tier._key()", ET._key),
             ("hebrew_aperture_frontier._route('anthropic')", lambda: AF._route("anthropic")),
             ("hebrew_aperture_frontier._route('openrouter')", lambda: AF._route("openrouter")))
    # This directory's copy (G) is loaded without a sys.modules entry, so it is added by identity.
    assert G is not PG, "this directory's guard copy IS the pinned guard; the check cannot tell them apart"
    others = [G]
    for m in list(sys.modules.values()):
        if (m is not PG and all(m is not o for o in others)
                and hasattr(m, "set_resolver") and hasattr(m, "CLOSED_ENDPOINTS")):
            others.append(m)
    unpinned = []
    saved = [(m, m.set_resolver(lambda host: unpinned.append(host) or [])) for m in others]
    prev = PG.set_resolver(lambda host: [closed])
    try:
        for name, door in doors:
            H._ROUTE.clear()
            ET._ROUTE.clear()
            del unpinned[:]
            try:
                door()
            except PG.ClosedEndpointError as e:
                assert str(e).startswith("REFUSED"), (name, str(e)[:80])
            except Exception as e:  # noqa: BLE001
                raise AssertionError("%s raised %s, not the pinned guard's ClosedEndpointError%s"
                                     % (name, type(e).__name__,
                                        "; the UNPINNED guard was asked to resolve %s" % unpinned
                                        if unpinned else ""))
            else:
                raise AssertionError("%s was not refused when its host resolved onto %s"
                                     % (name, PG.CLOSED_ENDPOINTS[closed]))
            assert not unpinned, "%s consulted the UNPINNED guard for %s" % (name, unpinned)
        assert not H._ROUTE and not ET._ROUTE, "a refused route was cached"
    finally:
        PG.set_resolver(prev)
        for m, fn in saved:
            m.set_resolver(fn)
        H._ROUTE.clear()
        ET._ROUTE.clear()
    return "%d routes refused by the pinned guard when the host resolved onto %s" % (
        len(doors), PG.CLOSED_ENDPOINTS[closed])


CHECKS = (
    t_a_missing_endpoint_refuses,
    t_a_bare_host_is_refused_by_every_door,
    t_the_old_cd_host_refuses,
    t_the_new_cd_host_passes_and_comes_back_bare,
    t_closed_hosted_and_unknown_ids_refuse,
    t_an_id_off_this_port_refuses_rather_than_rerouting,
    t_take_endpoint_arg_refuses_malformed_and_leaves_argv_alone,
    t_a_missing_guard_refuses_to_run_rather_than_running_unrefused,
    t_this_module_is_not_a_second_guard,
    t_the_code_scanner_can_see_an_address_in_code,
    t_the_getenv_scanner_can_see_an_endpoint_default,
    t_the_argument_scanner_can_see_a_declared_flag,
    t_all_consumers_route_through_this_module,
    t_no_consumer_holds_an_address_or_a_getenv_default,
    t_no_consumer_resolves_an_address_at_module_scope,
    t_the_remainder_is_empty_and_the_directory_census_is_pinned,
    t_a_send_layer_obtains_no_address_of_its_own,
    t_the_env_key_scanner_can_see_a_key_read,
    t_every_declared_class_has_its_property,
    t_every_file_naming_a_hosted_host_is_routed,
    t_the_unlocked_localizer_send_is_closed,
    t_the_hosted_routes_refuse_closed_hardware_when_actually_called,
    t_endpoint_label_derives_the_letter_from_the_address_and_only_that_way,
    t_every_entry_point_refuses_a_missing_endpoint_when_actually_called,
    t_every_entry_point_refuses_closed_endpoint_e_when_actually_called,
    t_no_network_call_and_no_model_call_in_this_file,
)


def main():
    print("born-test: pipeline/reextract/ollama_endpoint.py")
    print("  module: %s" % os.path.abspath(OE.__file__))
    print("  guard:  %s" % os.path.abspath(G.__file__))
    print()
    failed = []
    for fn in CHECKS:
        try:
            note = fn()
            RESULTS.append((fn.__name__, "ok", note))
            print("  ok    %-58s %s" % (fn.__name__, note))
        except AssertionError as e:
            RESULTS.append((fn.__name__, "FAIL", str(e)))
            failed.append(fn.__name__)
            print("  FAIL  %-58s %s" % (fn.__name__, e))
        except Exception:  # noqa: BLE001
            RESULTS.append((fn.__name__, "ERROR", "unexpected"))
            failed.append(fn.__name__)
            print("  ERROR %s" % fn.__name__)
            traceback.print_exc()

    ran = {name for name, _, _ in RESULTS}
    unrun = [fn.__name__ for fn in CHECKS if fn.__name__ not in ran]
    print()
    print("  %d checks registered, %d recorded, %d failing"
          % (len(CHECKS), len(RESULTS), len(failed)))
    if unrun:
        print("  UNRUN: %s" % ", ".join(unrun))
    assert len(RESULTS) == len(CHECKS), "checks vanished: %s" % unrun
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
