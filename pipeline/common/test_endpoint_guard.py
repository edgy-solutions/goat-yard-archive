# -*- coding: utf-8 -*-
"""Born-test for pipeline/common/endpoint_guard.py -- the collapsed guard.

Run: python -B pipeline/common/test_endpoint_guard.py

Ruling of 2026-11-28 named three born-tests: a hostname case, the message-truth case, and one
per lane asserting that the lane's import resolves to this module -- "that test is where a
comparison can live". All three are here, plus the refusals the three collapsed copies
disagreed about.

TWO DESIGN RULES, both paid for by earlier defects in this project.

1. THE RETIRED HOST IS NOT NAMED HERE. The ruling is that it "appears nowhere, including
   suggestion text", so proving it is refused by writing its address into an assertion would
   defeat the point of the allow-list. Instead `t_the_whole_subnet_complement_is_refused`
   refuses every address in 192.168.1.0/24 that is not in ALLOWED_ENDPOINTS and counts them,
   which covers the retired host, every host that retires later, and every machine that was
   never ours -- as a property, not as an example. `t_no_refused_address_is_ever_suggested`
   closes the other half: every address appearing in a suggestion must be an allowed one.

2. NO CHECK MAY VANISH SILENTLY. A hand-rolled suite ends on the first uncaught exception,
   and this project has lost forty assertions that way while printing a green score. So each
   check appends its result, `main` asserts the recorded count equals the number registered,
   and prints UNRUN by name otherwise. Consider that assertion the suite's own null.

WHAT THIS SUITE DOES NOT CLAIM. It makes no network connection and no model call: the only
name it resolves for real is `localhost`, which is why that case is both the proof that real
resolution runs and the proof that an unassigned machine is refused. It does not assert any
allowed endpoint is reachable, holds a model, or is the one you meant -- the module's SCOPE
section says the same. And on `main` the two lane consumers do not exist yet, so the
per-lane check reports ABSENT by name rather than passing: an absent consumer is an unproven
one, not a clean one.
"""

from __future__ import annotations

import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

import endpoint_guard as G  # noqa: E402

RESULTS = []
IPV4_IN_TEXT = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")

# The one closed address used as a literal in this file. It is in the module's own published
# table, so naming it here adds no information a reader does not already have, and the audit
# of 2026-09-20 classifies naming it for the purpose of refusing it as class D, not a defect.
CLOSED_E = "192.168.1.179"
CLOSED_F = "192.168.1.188"
CORPUS = "192.168.1.52"


def _raises(fn, exc, label):
    try:
        fn()
    except exc as e:
        return e
    except Exception as e:  # noqa: BLE001
        raise AssertionError("%s: raised %s, wanted %s: %s"
                             % (label, type(e).__name__, exc.__name__, e))
    raise AssertionError("%s: did not raise %s at all" % (label, exc.__name__))


# ---------------------------------------------------------------------------
# 1. The closed pair, in every spelling
# ---------------------------------------------------------------------------

def t_the_closed_pair_is_refused_in_every_spelling():
    spellings = [
        CLOSED_E,
        "%s:11434" % CLOSED_E,
        "http://%s:11434" % CLOSED_E,
        "HTTP://%s:11434" % CLOSED_E,
        "http://%s:11434/v1" % CLOSED_E,
        "http://%s:11434/../v1" % CLOSED_E,
        "http://user@%s:11434" % CLOSED_E,
        "http://%s:9999" % CLOSED_E,       # a closed machine is closed on every port
        CLOSED_F,
        "http://%s:11434" % CLOSED_F,
    ]
    for s in spellings:
        e = _raises(lambda s=s: G.assert_endpoint_allowed(s), G.ClosedEndpointError, s)
        assert "REFUSED" in str(e), s
    assert len(spellings) == 10
    return "10 spellings of E/F refused"


def t_there_is_no_force_flag():
    """A deliberate --host of a closed endpoint is refused like an accidental one."""
    _raises(lambda: G.assert_endpoint_allowed(CLOSED_E, source="the --host argument"),
            G.ClosedEndpointError, "explicit --host")
    _raises(lambda: G.resolve_ollama_host(CLOSED_E), G.ClosedEndpointError, "resolve_ollama_host")
    sig = G.assert_endpoint_allowed.__code__.co_varnames[
        :G.assert_endpoint_allowed.__code__.co_argcount]
    for bad in ("force", "override", "allow_closed", "yes_really"):
        assert bad not in sig, "assert_endpoint_allowed grew a %r parameter" % bad
    return "refused when passed deliberately; no override parameter exists"


# ---------------------------------------------------------------------------
# 2. The hostname case (the gap in two of the three collapsed copies)
# ---------------------------------------------------------------------------

def t_a_hostname_resolving_to_a_closed_endpoint_is_refused():
    prev = G.set_resolver(lambda h: [CLOSED_E])
    try:
        e = _raises(lambda: G.assert_endpoint_allowed("http://ollama.lan:11434"),
                    G.ClosedEndpointError, "name -> E")
        assert "ollama.lan" in str(e)
        assert CLOSED_E in str(e)
        # And the same name through the reextract-facing spelling, since that tree's copy is
        # the one whose hostname path was open.
        _raises(lambda: G.resolve_host("ollama.lan", who="reextract"),
                G.ClosedEndpointError, "resolve_host name -> E")
    finally:
        G.set_resolver(prev)
    return "a name resolving to E is refused, through both call families"


def t_a_round_robin_name_is_refused_on_any_closed_address():
    """One closed address anywhere in the set refuses the endpoint, every time."""
    prev = G.set_resolver(lambda h: ["192.168.1.169", "192.168.1.198", CLOSED_F])
    try:
        e = _raises(lambda: G.assert_endpoint_allowed("http://pool.lan:11434"),
                    G.ClosedEndpointError, "round-robin")
        assert CLOSED_F in str(e)
    finally:
        G.set_resolver(prev)
    # And the allow-list direction: all addresses must be assigned, not just one.
    prev = G.set_resolver(lambda h: ["192.168.1.169", "192.168.1.77"])
    try:
        e = _raises(lambda: G.assert_endpoint_allowed("http://pool.lan:11434"),
                    G.UnassignedEndpointError, "partly-unassigned round-robin")
        assert "192.168.1.77" in str(e)
    finally:
        G.set_resolver(prev)
    return "a closed OR unassigned address anywhere in a name's set refuses it"


def t_an_unresolvable_name_is_refused_not_assumed_safe():
    def boom(h):
        raise OSError("no such host")
    prev = G.set_resolver(boom)
    try:
        e = _raises(lambda: G.assert_endpoint_allowed("http://nowhere.invalid:11434"),
                    G.UnresolvableEndpointError, "unresolvable")
        assert "could not be resolved" in str(e)
        assert isinstance(e, G.ClosedEndpointError), "must be caught by existing handlers"
        # A name that resolves to nothing at all is the same refusal, not a pass.
        G.set_resolver(lambda h: [])
        _raises(lambda: G.assert_endpoint_allowed("http://empty.invalid:11434"),
                G.UnresolvableEndpointError, "resolves to nothing")
    finally:
        G.set_resolver(prev)
    return "resolution failure and an empty answer are both refusals"


def t_the_real_resolver_runs_and_localhost_is_unassigned():
    """The one case that uses real DNS, and it needs no network.

    It carries two claims at once: that `addresses_for` actually calls a resolver on a name
    (how == "resolved", from the real `socket` path, with no injection in place), and that an
    address nobody assigned is refused. If this module ever stopped resolving -- the defect in
    two of the three copies -- "localhost" would fall through as a literal and this fails.
    """
    assert G._RESOLVER is G._dns_resolver, "a previous check left a resolver installed"
    how, addrs = G.addresses_for("localhost")
    assert how == "resolved", "localhost was not resolved; how=%r" % how
    assert any(a.startswith("127.") for a in addrs), addrs
    e = _raises(lambda: G.assert_endpoint_allowed("http://localhost:11434"),
                G.UnassignedEndpointError, "localhost")
    assert "allow-list" in str(e)
    return "real DNS ran on 'localhost' -> %s, and it is refused as unassigned" % (
        ", ".join(addrs))


def t_the_real_resolver_is_ipv4_dns_and_says_so():
    """Pin the real resolver's identity and its stated scope, because the suite is blind here.

    MEASURED, 2026-11-28, on this file: mutating `_dns_resolver`'s BODY three different ways
    -- make it lie and return an allowed address, make it return a CLOSED address for every
    name, make it raise on every name -- reds exactly one check each, and the same one each
    time (`t_the_real_resolver_runs_and_localhost_is_unassigned`). Three materially different
    defects were indistinguishable to the suite. That is the cost of an injectable seam: the
    name paths are tested offline through `set_resolver`, so almost nothing here ever exercises
    the function behind it. Lane B reported the same 1-red number from its own branch.

    So this check does not test the resolver's behaviour again -- it pins WHAT IT IS, from the
    parse tree: one call, to `socket.gethostbyname_ex`, and the default resolver is it. A
    swapped body now reds a check whose NAME says the resolver changed, instead of reporting a
    localhost surprise.

    It also asserts the IPv4 scope is written down. `gethostbyname_ex` cannot see an AAAA
    record, so "every address a name returns" is false and "every IPv4 address" is true. I
    described this resolver as `getaddrinfo` in a report and Lane B corrected it from the
    source; a scope that only a reader of one line can discover is a scope that gets
    misreported, so the docstring must carry it and this check fails if it stops.
    """
    import ast

    assert G._RESOLVER is G._dns_resolver, "the default resolver is not the real one"

    src = open(G.__file__, encoding="utf-8").read()
    fn = None
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.FunctionDef) and node.name == "_dns_resolver":
            fn = node
            break
    assert fn is not None, "_dns_resolver is gone from the module"

    calls = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                calls.append("%s.%s" % (f.value.id, f.attr))
            elif isinstance(f, ast.Name):
                calls.append(f.id)
            else:
                calls.append(ast.dump(f)[:40])
    assert calls == ["socket.gethostbyname_ex"], (
        "the real resolver's body is not one gethostbyname_ex call: %r" % (calls,))

    doc = ast.get_docstring(fn) or ""
    assert "IPv4" in doc, "the resolver does not state its IPv4 scope"
    assert "AAAA" in doc, "the resolver does not state what it cannot see"

    return "the real resolver is exactly socket.gethostbyname_ex, and its IPv4 scope is stated"


def t_a_name_that_cannot_resolve_is_refused_through_real_dns():
    """One real-DNS case on the failure side, since the offline one only covers success.

    `.invalid` is reserved by RFC 2606 and must never resolve, so the expected path is
    UnresolvableEndpointError from the real resolver -- the branch that `addresses_for` turns
    into a refusal, reached without injection for the first time in this file.

    This check accepts EITHER refusal and reports which one happened, deliberately. On a
    network whose DNS hijacks NXDOMAIN into a search-page address, the name does resolve, and
    the honest outcome is then a refusal by allow-list rather than by resolution failure --
    still a refusal, different reason. Asserting only the unresolvable branch would make this
    check a report on the network rather than on the module. What it asserts is the thing the
    module owes: a name it cannot place never passes.

    It touches DNS, which is why it is the only check here that is not strictly offline. It
    sends nothing to any endpoint and resolves a name guaranteed to belong to nobody.
    """
    assert G._RESOLVER is G._dns_resolver, "a previous check left a resolver installed"
    name = "endpoint-guard-born-test.invalid"
    try:
        G.assert_endpoint_allowed("http://%s:11434" % name)
    except G.UnresolvableEndpointError as e:
        assert name in str(e)
        return "a name that cannot resolve was refused by the real resolver (unresolvable)"
    except G.UnassignedEndpointError as e:
        assert name in str(e)
        return ("refused, but this network RESOLVED a .invalid name -- refused by allow-list "
                "instead: %s" % str(e).split("\n")[0][:90])
    raise AssertionError("a .invalid name was not refused at all")


# ---------------------------------------------------------------------------
# 3. The message-truth case
# ---------------------------------------------------------------------------

def t_a_message_says_resolved_only_when_it_resolved():
    """The defect this collapse exists to kill: prose asserting a lookup never performed.

    The standalone copy printed "{raw} resolves to {ip}" on every refusal while calling no
    resolver at all, so the one sentence a reader checks to believe the hostname gap was
    closed was false. Both directions are pinned.
    """
    e_literal = _raises(lambda: G.assert_endpoint_allowed(CLOSED_E),
                        G.ClosedEndpointError, "literal")
    m = str(e_literal)
    assert "resolved to" not in m, "a literal refusal claimed a resolution: %s" % m
    assert "resolves to" not in m, "a literal refusal claimed a resolution: %s" % m
    assert "nothing was resolved" in m, m

    prev = G.set_resolver(lambda h: [CLOSED_E])
    try:
        e_name = _raises(lambda: G.assert_endpoint_allowed("http://ollama.lan:11434"),
                         G.ClosedEndpointError, "name")
    finally:
        G.set_resolver(prev)
    n = str(e_name)
    assert "resolved to %s" % CLOSED_E in n, n
    return "'resolved to' appears iff a resolver ran"


def t_the_phrase_names_exactly_the_addresses_the_resolver_returned():
    """Scoped on purpose to `_how_phrase`, not to the whole message.

    A full refusal message also carries the allowed-endpoint suggestion, so it legitimately
    contains addresses that were never resolved. The claim about what was looked up lives in
    one function, and this is the check over that function's own output -- stating the
    population rather than loosening the assertion.
    """
    returned = ["192.168.1.169", "192.168.1.198"]
    phrase = G._how_phrase("pool.lan", "resolved", tuple(returned))
    found = set(IPV4_IN_TEXT.findall(phrase))
    assert found == set(returned), "phrase named %s, resolver returned %s" % (found, returned)
    assert "resolved to" in phrase

    lit = G._how_phrase(CLOSED_E, "literal", (CLOSED_E,))
    assert set(IPV4_IN_TEXT.findall(lit)) == {CLOSED_E}, lit
    assert "resolved to" not in lit and "resolves to" not in lit, lit
    return "the phrase names the resolver's answer and nothing else, both ways"


# ---------------------------------------------------------------------------
# 4. The production corpus, with its basis on the record
# ---------------------------------------------------------------------------

def t_the_production_corpus_is_refused_whole_host():
    for spelling in (CORPUS, "%s:8080" % CORPUS, "http://%s:80" % CORPUS,
                     "http://%s:11434" % CORPUS):
        e = _raises(lambda s=spelling: G.assert_endpoint_allowed(s),
                    G.RefusedDestinationError, spelling)
        assert "PRODUCTION CORPUS" in str(e), spelling
        assert isinstance(e, G.ClosedEndpointError), "must be caught by existing handlers"
    basis = G.REFUSED_DESTINATIONS[CORPUS]
    for cite in ("ENDPOINT_AUDIT_laneA_20260920.md", "D-002", "copy_test_to_prod.py"):
        assert cite in basis, "the basis string dropped %s" % cite
    return "refused on 4 spellings, and the entry still carries its three citations"


# ---------------------------------------------------------------------------
# 5. The allow-list, and the retired host it covers without naming
# ---------------------------------------------------------------------------

def t_the_whole_subnet_complement_is_refused():
    """Every address in 192.168.1.0/24 that is not assigned, as a property.

    This is how the retired host is covered: by being in the complement, not by being typed
    into an assertion. It also covers every machine that retires after this was written, and
    the production corpus, and the closed pair -- all four refusals land as one subclass.
    """
    allowed = set(G.ALLOWED_ENDPOINTS)
    tested = refused = 0
    for last in range(1, 255):
        ip = "192.168.1.%d" % last
        if ip in allowed:
            continue
        tested += 1
        _raises(lambda ip=ip: G.assert_endpoint_allowed("http://%s:11434" % ip),
                G.ClosedEndpointError, ip)
        refused += 1
    assert tested == 254 - len([a for a in allowed if a.startswith("192.168.1.")]), tested
    assert refused == tested, "%d of %d refused" % (refused, tested)
    return "%d of %d addresses in the /24 complement refused, 0 passed" % (refused, tested)


def t_the_assigned_machines_pass():
    for ip in G.ALLOWED_ENDPOINTS:
        assert G.assert_endpoint_allowed("http://%s:11434" % ip) == "http://%s:11434" % ip
    for eid, url in G.ENDPOINTS_BY_ID.items():
        assert G.endpoint_for_id(eid) == url, eid
        assert G.endpoint_for_id(eid.lower()) == url, eid
    assert set(G.ENDPOINTS_BY_ID) == {"C", "D", "B4"}, (
        "the id set changed; a ruling names C, D and B4: %s" % sorted(G.ENDPOINTS_BY_ID))
    _raises(lambda: G.endpoint_for_id("Z9"), G.MissingEndpointError, "unknown id")
    return "%d machines and the 3 ids C/D/B4 pass; an unknown id is refused" % len(
        G.ALLOWED_ENDPOINTS)


def t_no_refused_address_is_ever_suggested():
    """Nothing refused may be offered as an alternative, anywhere a message is built.

    The standalone copy offered a host that had been retired for a fortnight, in the very
    text a reader would follow. Derived from the tables rather than listed, so it keeps
    holding when the tables change.
    """
    suggestion = G._allowed_suggestion()
    for ip in list(G.CLOSED_ENDPOINTS) + list(G.REFUSED_DESTINATIONS):
        assert ip not in suggestion, "%s is offered in the suggestion text" % ip
    for ip in IPV4_IN_TEXT.findall(suggestion):
        assert ip in G.ALLOWED_ENDPOINTS, "the suggestion offers unassigned %s" % ip

    # And in every refusal message the module can produce, not only the suggestion fragment.
    #
    # POPULATION, stated: a refusal message legitimately names the address it refused, and it
    # must -- an operator needs to see what was rejected. So the addresses permitted in a
    # given message are the three tables PLUS whatever that probe supplied. The first version
    # of this check omitted the probe's own address and fired on a message that was correct,
    # which is the same defect as a probe that scans its own forbidden list: the assertion was
    # right and the population was wrong.
    probes = ["http://%s:11434" % CLOSED_E, "http://%s:80" % CORPUS,
              "http://192.168.1.77:11434"]
    messages = []
    for probe in probes:
        try:
            G.assert_endpoint_allowed(probe)
        except G.ClosedEndpointError as e:
            messages.append((set(IPV4_IN_TEXT.findall(probe)), str(e)))
    try:
        G.resolve_ollama_host(None, env_vars=("__ENDPOINT_GUARD_NO_SUCH_VAR__",))
    except G.MissingEndpointError as e:
        messages.append((set(), str(e)))
    assert len(messages) == len(probes) + 1, len(messages)
    in_tables = set(G.ALLOWED_ENDPOINTS) | set(G.CLOSED_ENDPOINTS) | set(G.REFUSED_DESTINATIONS)
    for supplied, m in messages:
        for ip in IPV4_IN_TEXT.findall(m):
            assert ip in in_tables or ip in supplied, (
                "a message names %s, which is in no table and was not the address supplied "
                "-- so it is either a stale suggestion or an invented address: %s" % (ip, m))
    return ("no closed or refused address is suggested; %d messages name only table entries "
            "or the address they refused" % len(messages))


# ---------------------------------------------------------------------------
# 6. No endpoint, and no default
# ---------------------------------------------------------------------------

def t_a_missing_or_unparseable_endpoint_is_refused():
    saved = {v: os.environ.pop(v, None) for v in G.DEFAULT_ENV_VARS}
    try:
        _raises(lambda: G.resolve_ollama_host(), G.MissingEndpointError, "nothing supplied")
        _raises(lambda: G.resolve_ollama_host(""), G.MissingEndpointError, "empty string")
        _raises(lambda: G.resolve_host(None, who="reextract"), G.MissingEndpointError, "reextract")
        # The hole in the earlier version: this returned the value unchanged.
        for bad in ("", "   ", "://", "http://"):
            _raises(lambda b=bad: G.assert_endpoint_allowed(b),
                    G.MissingEndpointError, "unparseable %r" % bad)
        assert not isinstance(G.MissingEndpointError("x"), G.ClosedEndpointError), (
            "a missing endpoint is not a claim that it is closed")
    finally:
        for v, old in saved.items():
            if old is not None:
                os.environ[v] = old
    return "nothing, empty and 4 unparseable values all refuse; no default anywhere"


def t_an_env_var_cannot_smuggle_a_closed_endpoint():
    saved = os.environ.get("OLLAMA_HOST")
    os.environ["OLLAMA_HOST"] = "http://%s:11434" % CLOSED_E
    try:
        e = _raises(lambda: G.resolve_ollama_host(), G.ClosedEndpointError, "via $OLLAMA_HOST")
        assert "$OLLAMA_HOST" in str(e), "the message does not say where it came from: %s" % e
    finally:
        if saved is None:
            os.environ.pop("OLLAMA_HOST", None)
        else:
            os.environ["OLLAMA_HOST"] = saved
    return "an endpoint arriving by env var is guarded, and the source is named"


# ---------------------------------------------------------------------------
# 7. One check per lane consumer -- where a comparison can live
# ---------------------------------------------------------------------------

LANE_CONSUMERS = (
    ("A1 (eval)", "pipeline/eval/systemone_client.py",
     ("FORBIDDEN_HOSTS", "RETIRED_HOSTS")),
    ("B / A2 (reextract)", "pipeline/reextract/endpoint_guard.py",
     ("RESERVED", "CLOSED_ENDPOINTS")),
)

_LOCAL_TABLE = re.compile(
    r"^(FORBIDDEN_HOSTS|RETIRED_HOSTS|RESERVED|CLOSED_ENDPOINTS|REFUSED_DESTINATIONS"
    r"|ALLOWED_ENDPOINTS)\s*(?::[^=]+)?=\s*[({\[]", re.M)


def _consumer_state(rel, forbidden_tables):
    """ABSENT, REEXPORT, or DIVERGED -- with the reason, for one lane's module."""
    path = os.path.join(REPO, rel.replace("/", os.sep))
    if not os.path.exists(path):
        return "ABSENT", "not on this branch"
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        src = fh.read()
    src = re.sub(r"#[^\n]*", "", src)
    imports_common = bool(re.search(
        r"from\s+(?:\w+\.)*common\.endpoint_guard\s+import|"
        r"import\s+(?:\w+\.)*common\.endpoint_guard", src))
    own = [m.group(1) for m in _LOCAL_TABLE.finditer(src)]
    if own:
        return "DIVERGED", "defines its own table(s): %s" % ", ".join(sorted(set(own)))
    if not imports_common:
        return "DIVERGED", "does not import pipeline/common/endpoint_guard.py"
    return "REEXPORT", "imports common and defines no table of its own"


def t_each_lane_consumer_is_a_reexport_or_absent():
    """The comparison site. A lane that has landed must hold no table of its own.

    On `main` both consumers are ABSENT, and that is reported by name rather than passed
    over: an absent consumer is unproven, not clean. The check that can go red is the one
    that matters after each lane merges -- a lane file carrying its own FORBIDDEN_HOSTS or
    RESERVED is a second implementation, which is the state this collapse ends.
    """
    states = []
    for lane, rel, tables in LANE_CONSUMERS:
        state, why = _consumer_state(rel, tables)
        states.append((lane, rel, state, why))
    assert len(states) == len(LANE_CONSUMERS)
    diverged = [s for s in states if s[2] == "DIVERGED"]
    absent = [s for s in states if s[2] == "ABSENT"]
    landed = [s for s in states if s[2] == "REEXPORT"]
    for lane, rel, state, why in states:
        print("      %-20s %-9s %s (%s)" % (lane, state, rel, why))
    if diverged:
        raise AssertionError("second implementation still present: %s"
                             % "; ".join("%s %s -- %s" % (d[0], d[1], d[3]) for d in diverged))
    return "lane consumers landed: %d of %d (absent: %s)" % (
        len(landed), len(LANE_CONSUMERS),
        ", ".join(a[0] for a in absent) if absent else "none")


def t_this_module_is_the_only_guard_on_this_branch():
    """No sibling implementation anywhere in pipeline/, by the same table signature."""
    mine = os.path.join(REPO, "pipeline", "common", "endpoint_guard.py")
    others = []
    for root, dirs, files in os.walk(os.path.join(REPO, "pipeline")):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "baml_client")]
        for f in files:
            if not f.endswith(".py"):
                continue
            p = os.path.join(root, f)
            if os.path.abspath(p) == os.path.abspath(mine):
                continue
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                src = re.sub(r"#[^\n]*", "", fh.read())
            if _LOCAL_TABLE.search(src):
                others.append(os.path.relpath(p, REPO))
    assert not others, "another refusal table lives in: %s" % ", ".join(others)
    return "one refusal table on this branch, in this file"


# ---------------------------------------------------------------------------
# 8. The suite's own null
# ---------------------------------------------------------------------------

def t_an_address_outside_the_local_subnet_is_refused():
    """The complement property stops at the /24 edge. This is the other side of it.

    `t_the_whole_subnet_complement_is_refused` covers every unassigned address in
    192.168.1.0/24, which is where every machine this project has ever had lives. Nothing
    asserted anything about an address OUTSIDE that subnet -- which is the egress case, and
    the one an exfiltration would use. The allow-list already refuses them; this pins it.

    Private ranges and a public address are both included, because "not ours" is the
    predicate, not "not local". The hostname case goes through real DNS, so this is also a
    second witness that resolution runs before the allow-list decides.

    No retired host is named here, per design rule 1 at the top of this file.
    """
    off_subnet = [
        "http://8.8.8.8:11434",            # public, a resolver everyone recognises
        "http://1.1.1.1:11434",            # public
        "http://10.0.0.5:11434",           # RFC1918, a different private range
        "http://172.16.4.9:11434",         # RFC1918, the third private range
        "http://192.168.2.50:11434",       # the ADJACENT /24 -- one octet from ours
        "http://127.0.0.1:11434",          # loopback is not an assigned endpoint either
    ]
    seen = []
    for url in off_subnet:
        e = _raises(lambda url=url: G.assert_endpoint_allowed(url),
                    G.UnassignedEndpointError, url)
        seen.append(type(e).__name__)
    # The subclass matters: an off-subnet host must land as UNASSIGNED, not as the closed
    # pair or the refused corpus, because saying "this is production" about 8.8.8.8 would
    # state a false cause -- the defect this project fixed once already.
    assert set(seen) == {"UnassignedEndpointError"}, seen
    # And it must not be offered back as a suggestion.
    msg = str(_raises(lambda: G.assert_endpoint_allowed("http://8.8.8.8:11434"),
                      G.UnassignedEndpointError, "suggestion text"))
    for bad in ("8.8.8.8", "1.1.1.1", "10.0.0.5", "172.16.4.9", "192.168.2.50"):
        assert bad not in msg.split("Allowed endpoints are")[-1], \
            "%s appears in the suggestion text" % bad
    return "%d off-subnet addresses refused as UnassignedEndpointError, none suggested" % (
        len(off_subnet),)


def t_no_network_call_and_no_model_call_in_this_file():
    """What this file may do: resolve 'localhost' and one .invalid name. What it may not:
    connect, or call a model.

    TWO ASSERTIONS OVER TWO POPULATIONS, because the thing being asserted is not textual.

    (1) CALLS. Every call expression in this file, from the parse tree, must have a callee
    that is not a network primitive. A call is what can reach the network; a string that
    names one cannot.

    (2) REACH. Every import in this file must be the standard library or the module under
    test, so there is nothing here that COULD transport a string even if one named a route.

    (2) was a text scan for `/api/chat` and friends, and it fired on its own route list --
    the same self-reference, a fourth time, in the fix for the third. I am not narrowing the
    population again. Given (1), no string in this file is passed to anything that connects,
    so a route literal here is inert, and the property that actually carries the weight is
    reach: no call out, and nothing imported that could make one. A text scan for routes
    would add nothing to that and would keep colliding with any check that has to write a
    route down.

    This is the fourth version of this population and the first that is not a text proxy.
    History, because the shape repeated under each patch: the forbidden list fired on itself
    (occurrence three in this project), so I excluded this function's line range; then a new
    check's DOCSTRING said `gethostbyname` and it fired again on the fix; so I stripped
    docstrings and comments, and it fired a THIRD time -- on
    `assert calls == ["socket.gethostbyname_ex"]`, which is executable code that must name
    the resolver in order to pin it. At that point the conflict was real and not a population
    error: a check that pins the resolver's identity has to write the name down, and a text
    scan cannot tell that from a call. Every earlier fix narrowed WHICH LINES to read; the
    defect was reading LINES at all. Asserting over call expressions ends the sequence,
    because now the two checks are about different things and cannot collide.
    """
    import ast
    import io as _io
    import tokenize

    path = os.path.abspath(__file__)
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    lines = src.splitlines()
    tree = ast.parse(src)

    # Prose, part 1: every docstring, from the parse tree.
    prose = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", None)
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                for n in range(body[0].lineno, body[0].end_lineno + 1):
                    prose.add(n)
    docstring_lines = len(prose)

    # Prose, part 2: comments, from the tokenizer rather than a regex that cannot tell a '#'
    # inside a string from a comment.
    blanked = {}
    comment_tokens = 0
    for tok in tokenize.generate_tokens(_io.StringIO(src).readline):
        if tok.type == tokenize.COMMENT:
            comment_tokens += 1
            ln = tok.start[0]
            text = blanked.get(ln, lines[ln - 1])
            blanked[ln] = text[:tok.start[1]]

    # (1) CALLS. Every call in the file, by dotted callee name.
    def _callee(node):
        parts = []
        f = node.func
        while isinstance(f, ast.Attribute):
            parts.append(f.attr)
            f = f.value
        if isinstance(f, ast.Name):
            parts.append(f.id)
        elif isinstance(f, ast.Call):
            parts.append("<call>")
        return ".".join(reversed(parts))

    FORBIDDEN_CALLEES = ("socket.socket", "socket.gethostbyname", "socket.gethostbyname_ex",
                         "socket.getaddrinfo", "socket.create_connection", "urlopen",
                         "urllib.request.urlopen", "requests.get", "requests.post",
                         "http.client.HTTPConnection", "httpx.get", "httpx.post")
    calls = [(node.lineno, _callee(node)) for node in ast.walk(tree)
             if isinstance(node, ast.Call)]
    assert len(calls) > 50, "the call population collapsed to %d" % len(calls)
    for lineno, name in calls:
        for bad in FORBIDDEN_CALLEES:
            assert not (name == bad or name.endswith("." + bad)), (
                "line %d CALLS %s" % (lineno, name))

    # (2) REACH. Every import must be stdlib or the module under test.
    ALLOWED_IMPORTS = {
        "endpoint_guard",                                   # the module under test
        "os", "re", "sys", "traceback", "ast", "io", "tokenize", "ipaddress", "json",
    }
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.append((node.module or "").split(".")[0])
    imports = [m for m in imports if m and m != "__future__"]
    assert imports, "no imports found at all; the parse tree is not being read"
    unexpected = sorted(set(imports) - ALLOWED_IMPORTS)
    assert not unexpected, (
        "this file imports something that is neither stdlib nor the module under test: %r"
        % (unexpected,))

    return ("no network call and nothing imported that could make one: %d call expressions "
            "checked against %d forbidden callees, %d imports all in the allowed set "
            "(%d docstring lines, %d comments present as prose and not scanned)"
            % (len(calls), len(FORBIDDEN_CALLEES), len(set(imports)),
               docstring_lines, comment_tokens))


CHECKS = (
    t_the_closed_pair_is_refused_in_every_spelling,
    t_there_is_no_force_flag,
    t_a_hostname_resolving_to_a_closed_endpoint_is_refused,
    t_a_round_robin_name_is_refused_on_any_closed_address,
    t_an_unresolvable_name_is_refused_not_assumed_safe,
    t_the_real_resolver_runs_and_localhost_is_unassigned,
    t_the_real_resolver_is_ipv4_dns_and_says_so,
    t_a_name_that_cannot_resolve_is_refused_through_real_dns,
    t_a_message_says_resolved_only_when_it_resolved,
    t_the_phrase_names_exactly_the_addresses_the_resolver_returned,
    t_the_production_corpus_is_refused_whole_host,
    t_the_whole_subnet_complement_is_refused,
    t_the_assigned_machines_pass,
    t_no_refused_address_is_ever_suggested,
    t_a_missing_or_unparseable_endpoint_is_refused,
    t_an_env_var_cannot_smuggle_a_closed_endpoint,
    t_each_lane_consumer_is_a_reexport_or_absent,
    t_this_module_is_the_only_guard_on_this_branch,
    t_an_address_outside_the_local_subnet_is_refused,
    t_no_network_call_and_no_model_call_in_this_file,
)


def main():
    print("born-test: pipeline/common/endpoint_guard.py")
    print("  module: %s" % os.path.abspath(G.__file__))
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
