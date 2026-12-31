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

THE HOSTED ROUTE, ADDED 2026-11-30. Four clauses of the instruction, each with a check
that can go red: refused by default, the approval record, the key file outside every repo,
and the key read at call time and never logged -- plus one asserting E and F stay closed
through the new door. Two of them are proved by mutation rather than by example: `.git`
appears above a key file that passed a moment earlier, so exactly one thing differs between
the pass and the refusal; and CLOSED_ENDPOINTS is emptied to show the public-address
requirement refuses E without the table's help, then restored. "Never logged" is checked
structurally as well as by probe -- no `raise` anywhere in the module may reference the
variables holding a key file's text -- because a probe can only show that the messages it
happened to trigger were clean.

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

# The sanctioned hosted host, written down rather than taken from the table alone: a table
# that lost its entry would make every hosted check below pass on an empty population, which
# is a probe that misses reporting green. t_the_hosted_table_is_populated asserts the two
# agree, and it is the first hosted check to run.
HOSTED_HOST = "openrouter.ai"
# The two halves of the move of 2026-12-06, written down rather than read out of
# ALLOWED_ENDPOINTS and REFUSED_DESTINATIONS, for the same reason SANCTIONED_HOSTS is: a
# check that asks the tables what the tables should contain agrees with them by
# construction. If .213 is dropped from the allow-list, or .169 from the refusals, these two
# literals are what turns that into a red check instead of a smaller silent population.
NEW_CD_HOST = "192.168.1.213"   # C = :11434, D = :11435, since 2026-12-06
OLD_CD_HOST = "192.168.1.169"   # C and D until 2026-12-06; now a switch and a gadget
# Both hosts Chris sanctioned, named here rather than derived. Every other hosted check
# reads the table, so a table that lost a row would still be internally consistent and the
# whole hosted suite would pass over the smaller population without saying so. These two
# names are the one place the suite asserts WHAT the population should be.
SANCTIONED_HOSTS = ("api.anthropic.com", "openrouter.ai")

# A public address, used only as an answer from an injected resolver. Nothing connects to it;
# it exists so the public-address requirement has a passing case as well as failing ones.
PUBLIC_ADDR = "104.18.0.1"

# Not keys. Written into temporary files so the checks can assert that no message, repr or
# slot of a HostedRoute ever contains the value a key file held.
SENTINEL = "BORN-TEST-NOT-A-KEY-0001"
SENTINEL2 = "BORN-TEST-NOT-A-KEY-0002"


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
    prev = G.set_resolver(lambda h: [NEW_CD_HOST, "192.168.1.198", CLOSED_F])
    try:
        e = _raises(lambda: G.assert_endpoint_allowed("http://pool.lan:11434"),
                    G.ClosedEndpointError, "round-robin")
        assert CLOSED_F in str(e)
    finally:
        G.set_resolver(prev)
    # And the allow-list direction: all addresses must be assigned, not just one.
    #
    # Both fixtures named .169 until 2026-12-06, when that address stopped being assigned and
    # became a refused destination. This half then failed -- it asserted UnassignedEndpointError
    # and got RefusedDestinationError, because .169 is now refused by name before the
    # allow-list is consulted. The guard was right and the fixture was stale: an address used
    # as a stand-in for "assigned" has to be one, so it is the assigned address now.
    prev = G.set_resolver(lambda h: [NEW_CD_HOST, "192.168.1.77"])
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
    returned = [NEW_CD_HOST, "192.168.1.198"]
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
    assert set(G.ENDPOINTS_BY_ID) == {"C", "D", "B4", "G"}, (
        "the id set changed; a ruling names C, D, B4 and G: %s" % sorted(G.ENDPOINTS_BY_ID))
    _raises(lambda: G.endpoint_for_id("Z9"), G.MissingEndpointError, "unknown id")
    return "%d machines and the 4 ids C/D/B4/G pass; an unknown id is refused" % len(
        G.ALLOWED_ENDPOINTS)


def t_the_old_cd_host_is_refused_as_a_destination():
    """Item 2 of the ruling of 2026-12-06: a send to .169 is refused.

    The assertion that carries the weight is the exception TYPE, not the fact of a refusal.
    Removing .169 from the allow-list alone already refuses it -- as "not an assigned
    endpoint", by the subnet complement -- so a check that only asked "is it refused?" would
    have passed without the refusal the ruling asked for ever being added, and the two
    refusals are different objects with different messages. An operator who sent to .169 from
    a stale config needs to be told the address changed hands, not that someone forgot a
    table row.

    The last block proves the check can see that difference, by deleting the row and watching
    the refusal degrade to the weaker one. A check whose failure mode is untested is a check
    that might be agreeing with anything.
    """
    spellings = [
        OLD_CD_HOST,
        "%s:11434" % OLD_CD_HOST,
        "%s:11435" % OLD_CD_HOST,
        "http://%s:11434" % OLD_CD_HOST,
        "http://%s:11435" % OLD_CD_HOST,
        "HTTP://%s:11434/v1" % OLD_CD_HOST,
        "http://%s:11434/api/chat" % OLD_CD_HOST,
    ]
    for s in spellings:
        e = _raises(lambda s=s: G.assert_endpoint_allowed(s), G.RefusedDestinationError, s)
        assert isinstance(e, G.ClosedEndpointError), (
            "must be caught by handlers that already catch the closed pair: %s" % s)
        assert not isinstance(e, G.UnassignedEndpointError), (
            "%s was refused as unassigned, which is the refusal the ruling replaced" % s)

    # Both ports C and D used to answer on, named in the ruling, and the whole-host claim.
    assert ":11434" in "".join(spellings) and ":11435" in "".join(spellings)

    # The entry's own text: the reason and the date the ruling asked to be recorded.
    basis = G.REFUSED_DESTINATIONS[OLD_CD_HOST]
    for cite in ("2026-12-06", "switch", "never receive model traffic", NEW_CD_HOST):
        assert cite in basis, "the basis string does not carry %r" % cite

    # By name, and through a name that resolves onto it.
    prev = G.set_resolver(lambda h: [OLD_CD_HOST])
    try:
        e = _raises(lambda: G.assert_endpoint_allowed("http://ai2.lan:11434"),
                    G.RefusedDestinationError, "name -> .169")
        assert OLD_CD_HOST in str(e) and "ai2.lan" in str(e)
    finally:
        G.set_resolver(prev)

    # And arriving by env var, which is how a stale address most plausibly arrives.
    os.environ["__BORN_TEST_OLD_CD_HOST__"] = "http://%s:11435" % OLD_CD_HOST
    try:
        _raises(lambda: G.resolve_ollama_base_url(
            None, env_vars=("__BORN_TEST_OLD_CD_HOST__",)),
            G.RefusedDestinationError, "env var -> .169")
    finally:
        del os.environ["__BORN_TEST_OLD_CD_HOST__"]

    # The discrimination, proved by mutation rather than asserted.
    row = G.REFUSED_DESTINATIONS.pop(OLD_CD_HOST)
    try:
        weaker = _raises(lambda: G.assert_endpoint_allowed("http://%s:11434" % OLD_CD_HOST),
                         G.UnassignedEndpointError, "row removed")
        assert "2026-12-06" not in str(weaker), (
            "with the row gone the message still carries the ruling, so the two refusals are "
            "not actually distinct and this check proves nothing")
    finally:
        G.REFUSED_DESTINATIONS[OLD_CD_HOST] = row
    _raises(lambda: G.assert_endpoint_allowed("http://%s:11434" % OLD_CD_HOST),
            G.RefusedDestinationError, "row restored")

    return ("%d spellings of %s refused as a destination (not as unassigned), by name, "
            "through a resolver and through an env var; the row's removal degrades the "
            "refusal, which is how this check knows it is reading the right one"
            % (len(spellings), OLD_CD_HOST))


def t_c_and_d_pass_on_their_new_host():
    """Item 2 of the ruling of 2026-12-06: a send to .213 on the named ports passes.

    The pass is the half of a move that a refusal cannot tell you about: a guard with every
    address refused would satisfy every check above this one. So both ports are asserted, by
    address and by id, and the two ids are asserted to be two ports on ONE machine, which is
    the fact ALLOWED_ENDPOINTS is keyed on.
    """
    for port in ("11434", "11435"):
        url = "http://%s:%s" % (NEW_CD_HOST, port)
        assert G.assert_endpoint_allowed(url) == url, url
        assert G.assert_endpoint_allowed(url + "/api/chat") == url + "/api/chat", url
    assert G.assert_endpoint_allowed(NEW_CD_HOST) == NEW_CD_HOST, "bare address"

    # By id, which is the spelling call sites are asked to use, since an id survives a move.
    assert G.endpoint_for_id("C") == "http://%s:11434" % NEW_CD_HOST, G.endpoint_for_id("C")
    assert G.endpoint_for_id("D") == "http://%s:11435" % NEW_CD_HOST, G.endpoint_for_id("D")

    # Two ports on one machine, derived from the table rather than restated.
    assert G.ALLOWED_ENDPOINTS.get(NEW_CD_HOST) == ("C", "D"), G.ALLOWED_ENDPOINTS
    hosts = set()
    ports = set()
    for eid in ("C", "D"):
        rest = G.endpoint_for_id(eid).split("//", 1)[1]
        hosts.add(rest.split(":")[0])
        ports.add(rest.split(":")[1])
    assert hosts == {NEW_CD_HOST}, "C and D are no longer on one host: %s" % sorted(hosts)
    assert ports == {"11434", "11435"}, sorted(ports)

    # The 11434-only call family: a bare address passes, a host:port form is still refused
    # with an explanation, and the example that explanation offers is not a refused address.
    assert G.resolve_ollama_bare_host(NEW_CD_HOST, purpose="born-test") == NEW_CD_HOST
    e = _raises(lambda: G.resolve_ollama_bare_host("%s:11435" % NEW_CD_HOST, purpose="born-test"),
                G.EndpointError, "host:port into resolve_ollama_bare_host")
    for ip in IPV4_IN_TEXT.findall(str(e)):
        assert ip not in G.REFUSED_DESTINATIONS and ip not in G.CLOSED_ENDPOINTS, (
            "the explanation offers %s, which is refused -- an operator following this "
            "example lands on a refusal: %s" % (ip, e))

    return ("C and D pass on %s:11434 and :11435, by address, bare address, path form and "
            "id; the two ids are two ports on one machine; and resolve_ollama_bare_host's host:port "
            "explanation names no refused address" % NEW_CD_HOST)


def t_no_address_is_both_allowed_and_refused():
    """A table invariant, so that the move's shape cannot be got wrong in one direction.

    The edit of 2026-12-06 adds a host to REFUSED_DESTINATIONS and removes it from
    ALLOWED_ENDPOINTS. Those are two edits, and the failure mode of doing one of them is
    silent in opposite ways: left in the allow-list it would still be refused (the refusal
    runs first) but the suggestion text would offer it, and left out of both it would be
    refused with the wrong message. Asserted over the tables, so it holds for the next move
    too.
    """
    allowed = set(G.ALLOWED_ENDPOINTS)
    refused = set(G.CLOSED_ENDPOINTS) | set(G.REFUSED_DESTINATIONS)
    both = allowed & refused
    assert not both, "in both the allow-list and a refusal table: %s" % sorted(both)
    for ip in sorted(allowed):
        assert G.assert_endpoint_allowed("http://%s:11434" % ip) is not None, ip
    return ("%d allowed and %d refused addresses, disjoint; every allowed address still "
            "passes" % (len(allowed), len(refused)))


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
    r"|ALLOWED_ENDPOINTS|HOSTED_ENDPOINTS)\s*(?::[^=]+)?=\s*[({\[]", re.M)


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
        "tempfile",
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


# ---------------------------------------------------------------------------
# 9. The hosted route
# ---------------------------------------------------------------------------

def _public_resolver(host):
    """An injected resolver answering with one public address. Resolves nothing for real."""
    return [PUBLIC_ADDR]


def _record_for(host):
    return G.HOSTED_ENDPOINTS[host][2]


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


def t_the_hosted_table_is_populated():
    """The population, asserted before anything is tested against it.

    Every hosted check is keyed on HOSTED_HOST. An empty or renamed table would make them all
    pass without testing anything -- the shape of a grep for a literal nobody checked is
    present.
    """
    assert G.HOSTED_ENDPOINTS, (
        "HOSTED_ENDPOINTS is empty, so every hosted check below would pass on nothing")
    for sanctioned in SANCTIONED_HOSTS:
        assert sanctioned in G.HOSTED_ENDPOINTS, (
            "%s is sanctioned by a committed record in docs/approvals/ but is no longer in "
            "HOSTED_ENDPOINTS (now: %s). Either the table lost a row -- which closes a route "
            "Chris opened, silently, since the refusal reads as 'not sanctioned' -- or the "
            "approval was withdrawn, in which case its record goes too and so does this name."
            % (sanctioned, sorted(G.HOSTED_ENDPOINTS)))
    assert HOSTED_HOST in G.HOSTED_ENDPOINTS, (
        "%s is no longer in HOSTED_ENDPOINTS (now: %s); the per-host checks below use it as "
        "their worked example" % (HOSTED_HOST, sorted(G.HOSTED_ENDPOINTS)))
    ids = set(G.HOSTED_BY_ID)
    assert ids == set(spec[0] for spec in G.HOSTED_ENDPOINTS.values()), (
        "HOSTED_BY_ID and HOSTED_ENDPOINTS disagree about the id set")
    collide = ids & set(G.ENDPOINTS_BY_ID)
    assert not collide, (
        "a hosted id collides with a gpu-servers.md id: %s -- a run header often records only "
        "the id, and two id spaces that overlap make it ambiguous" % sorted(collide))
    for host, (hid, base, record) in sorted(G.HOSTED_ENDPOINTS.items()):
        assert len(hid) >= 4 and hid == hid.upper(), (
            "hosted id %r is short enough to be confused with a gpu-servers.md id" % hid)
        assert not IPV4_IN_TEXT.match(host), (
            "a hosted entry is keyed on an address, %r -- hosted endpoints are named" % host)
        assert base.startswith("https://"), "hosted base URL is not https: %r" % base
        assert base.split("//", 1)[1].split("/", 1)[0] == host, (
            "the base URL's host is not the key it is filed under: %r under %r" % (base, host))
        assert record.startswith("docs/approvals/"), (
            "the approval record is not under docs/approvals/: %r" % record)
    return ("%d hosted endpoint(s) including all %d sanctioned by record, ids %s, disjoint "
            "from the %d gpu-servers.md ids"
            % (len(G.HOSTED_ENDPOINTS), len(SANCTIONED_HOSTS), ", ".join(sorted(ids)),
               len(G.ENDPOINTS_BY_ID)))


def t_the_approval_record_exists_and_is_about_its_host():
    """The record is the sanction, so it must exist, and it must be about this destination.

    It must name the host (which the module enforces at call time) and also the id and the
    base URL, so that a reviewer reading only the record knows what was sanctioned without
    having to hold the table in their head.
    """
    checked = []
    for host, (hid, base, record) in sorted(G.HOSTED_ENDPOINTS.items()):
        path = os.path.join(REPO, *record.split("/"))
        assert os.path.isfile(path), (
            "the approval record %s for %s is not in this repository (looked at %s) -- the "
            "route is refused until it is, which is correct, but then this entry sanctions "
            "nothing and should not be in the table" % (record, hid, path))
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
        assert text.strip(), "the approval record %s is empty" % record
        for needed in (host, hid, base):
            assert needed in text, (
                "the approval record %s does not name %r, so it does not state what it "
                "sanctions" % (record, needed))
        checked.append("%s -> %s (%d bytes)" % (hid, record, len(text)))
    return "; ".join(checked)


def t_a_hosted_host_is_refused_through_the_lan_door():
    """Refusal 0: by name, in every spelling, with no resolver call and no resolution claimed.

    The message is the point of this refusal existing at all -- openrouter.ai already failed
    here as "not an assigned endpoint", which is true and says nothing about the door that
    does exist. So the assertions are about the message, plus one about the resolver: the
    refusal must not call it, because a message that claims no lookup must make no lookup.
    """
    calls = []
    # A REFUSED address on purpose, and left as .169 after the move of 2026-12-06: this check
    # asserts the resolver is never called, so the answer it would have given should be one
    # that could not pass. If the refusal ever stops happening before resolution, the address
    # this resolver hands back is refused at the next branch rather than admitted.
    prev = G.set_resolver(lambda h: calls.append(h) or [OLD_CD_HOST])
    try:
        # EVERY host in the table, not one of them. This check was written against a
        # one-row table, where "a hosted host is refused here" and "this host is refused
        # here" are the same sentence. They stopped being the same sentence the moment a
        # second row existed, and the version that iterates is the one that keeps meaning
        # what its name says as the table grows.
        hosts = sorted(G.HOSTED_ENDPOINTS)
        spellings = []
        for host in hosts:
            record = _record_for(host)
            for spelling in (host,
                             "https://%s/api/v1" % host,
                             "HTTPS://%s/API/V1" % host,
                             "%s:443" % host,
                             "https://user@%s/api/v1" % host):
                spellings.append(spelling)
                e = _raises(lambda s=spelling: G.assert_endpoint_allowed(s),
                            G.HostedEndpointError, "LAN door: %s" % spelling)
                m = str(e)
                assert "hosted_route(" in m, m
                assert record in m, (
                    "the refusal for %s does not name its own approval record %s: %s"
                    % (host, record, m))
                assert "resolves to" not in m, "the message claims a resolution: %s" % m
                assert "Nothing was resolved for this refusal." in m, m
        assert calls == [], (
            "refusal 0 called the resolver %r, so its 'nothing was resolved' is false" % calls)
        assert issubclass(G.HostedEndpointError, G.EndpointRefused), (
            "a hosted refusal is not caught by the handlers that catch every other refusal")
        # The other call families reach the same refusal, so no spelling is a way round it.
        for host in hosts:
            _raises(lambda h=host: G.resolve_host(h, who="reextract"),
                    G.HostedEndpointError, "resolve_host %s" % host)
            _raises(lambda h=host: G.resolve_ollama_base_url(h),
                    G.HostedEndpointError, "resolve_ollama_base_url %s" % host)
        os.environ["__BORNTEST_HOSTED__"] = "https://%s/api/v1" % HOSTED_HOST
        try:
            _raises(lambda: G.resolve_ollama_host(None, env_vars=("__BORNTEST_HOSTED__",)),
                    G.HostedEndpointError, "env var")
        finally:
            del os.environ["__BORNTEST_HOSTED__"]
    finally:
        G.set_resolver(prev)
    return ("%d spellings of %d hosted host(s) and 4 call paths refused at the LAN door, 0 "
            "resolver calls, every message naming hosted_route and that host's own approval "
            "record" % (len(spellings), len(hosts)))


def t_a_hosted_id_is_refused_through_endpoint_for_id():
    """A hosted id is not a LAN id. The refusal names the door that is."""
    for hid in sorted(G.HOSTED_BY_ID):
        for spelling in (hid, hid.lower(), "  %s  " % hid):
            e = _raises(lambda s=spelling: G.endpoint_for_id(s),
                        G.HostedEndpointError, "endpoint_for_id(%r)" % spelling)
            assert "hosted_route(" in str(e), str(e)
    # And the LAN ids are untouched: an unknown id is still a MissingEndpointError, not a
    # hosted hint, so the new branch did not widen into the old one.
    _raises(lambda: G.endpoint_for_id("Z9"), G.MissingEndpointError, "unknown id")
    assert G.endpoint_for_id("D") == G.ENDPOINTS_BY_ID["D"]
    return "every hosted id is refused by endpoint_for_id and pointed at hosted_route"


def t_the_hosted_route_is_refused_by_default():
    """Both halves of the sanction, or nothing. And the admitting case, so this is a gate.

    The order matters and is asserted: an unsanctioned provider is refused with no key file
    supplied at all, which is only possible because the destination is checked before
    anything is read off disk.
    """
    prev = G.set_resolver(_public_resolver)
    try:
        record = _record_for(HOSTED_HOST)
        _raises(lambda: G.hosted_route(""), G.MissingEndpointError, "empty endpoint")
        _raises(lambda: G.hosted_route(None), G.MissingEndpointError, "None endpoint")

        # The negative population is DERIVED, not listed. A hardcoded probe here would be a
        # trap: this suite shipped asserting that api.anthropic.com is refused, and Lane A2
        # expects to ask for exactly that host next. Had it stayed hardcoded, sanctioning it
        # would turn this check red and the obvious repair would be to delete the probe --
        # editing a test to accommodate the change it exists to notice. Filtering instead
        # means a newly sanctioned host leaves the negative population by rule.
        CANDIDATES = ("api.openai.com", "https://api.anthropic.com/v1",
                      "api.deepseek.com", "example.com", "192.168.1.169")
        sanctioned = set(G.HOSTED_ENDPOINTS)
        others = [c for c in CANDIDATES
                  if c.split("//")[-1].split("/")[0].split(":")[0] not in sanctioned]
        skipped = [c for c in CANDIDATES if c not in others]
        assert others, (
            "every candidate unsanctioned provider is now in HOSTED_ENDPOINTS (%s), so this "
            "check has nothing left to refuse and proves nothing. Add a candidate that is not "
            "sanctioned." % sorted(sanctioned))
        # Not derived, and must not be: a subdomain of a sanctioned host is refused whatever
        # the table says, because a table of hosts is not a table of suffixes.
        others = others + ["%s.evil.test" % HOSTED_HOST]
        for other in others:
            e = _raises(lambda o=other: G.hosted_route(o, approval=record, key_file=None),
                        G.HostedEndpointError, "unsanctioned provider %s" % other)
            assert "allow-list" in str(e), str(e)

        e = _raises(lambda: G.hosted_route(HOSTED_HOST, key_file=None),
                    G.HostedApprovalError, "no approval named")
        assert record in str(e), str(e)
        e = _raises(lambda: G.hosted_route(HOSTED_HOST, approval="docs/approvals/i-wrote-it.md",
                                           key_file=None),
                    G.HostedApprovalError, "wrong approval named")
        assert "i-wrote-it" in str(e) and record in str(e), str(e)
        e = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=None),
                    G.HostedKeyFileError, "no key file named")
        assert "outside every git working tree" in str(e), str(e)

        # The approval record's content is load-bearing, both directions. _REPO_ROOT is
        # redirected to a temporary tree so the real record is never written to.
        import tempfile
        saved_root = G._REPO_ROOT
        try:
            with tempfile.TemporaryDirectory() as d:
                G._REPO_ROOT = d
                os.makedirs(os.path.join(d, "docs", "approvals"))
                target = os.path.join(d, *record.split("/"))
                kp = _write(os.path.join(d, "k.txt"), SENTINEL + "\n")
                assert G._git_working_tree_above(kp) is None, (
                    "the temporary directory is inside a checkout; this check cannot run here")
                _write(target, "")
                e = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=kp),
                            G.HostedApprovalError, "empty record")
                assert "empty" in str(e), str(e)
                _write(target, "approved: some other provider entirely\n")
                e = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=kp),
                            G.HostedApprovalError, "record not about this host")
                assert "does not name" in str(e), str(e)
                _write(target, "approved: %s, see the real record\n" % HOSTED_HOST)
                r = G.hosted_route(HOSTED_HOST, approval=record, key_file=kp)
                assert r.host == HOSTED_HOST and r.approval == record
        finally:
            G._REPO_ROOT = saved_root
        assert G._REPO_ROOT == saved_root

        # And the real thing, against the real record in this repository.
        with tempfile.TemporaryDirectory() as d:
            kp = _write(os.path.join(d, "openrouter.key"), SENTINEL + "\n")
            r = G.hosted_route(HOSTED_HOST, approval=record, key_file=kp,
                               purpose="the born-test")
            assert r.endpoint_id == G.HOSTED_ENDPOINTS[HOSTED_HOST][0]
            assert r.base_url == G.HOSTED_ENDPOINTS[HOSTED_HOST][1]
            assert r.read_key() == SENTINEL
    finally:
        G.set_resolver(prev)
    return ("refused with no provider, with %d unsanctioned providers%s, with no approval, "
            "with the wrong approval, with an empty or off-subject record, and with no key "
            "file; admitted once all of it checks out"
            % (len(others),
               " (%s now sanctioned, so not probed)" % ", ".join(skipped) if skipped else ""))


def t_the_key_file_must_be_outside_every_git_working_tree():
    """Proved by mutation: `.git` appears above a file that passed a moment earlier.

    One bit differs between the pass and the refusal, so the refusal is attributable to
    containment and not to anything else about the file. Both forms of `.git` are tested --
    a directory, as in a clone, and a FILE, as in a linked worktree -- because a key inside
    a worktree is exactly as publishable as one inside a clone.
    """
    import tempfile
    prev = G.set_resolver(_public_resolver)
    record = _record_for(HOSTED_HOST)
    try:
        with tempfile.TemporaryDirectory() as d:
            sub_dir = os.path.join(d, "keys", "deeper")
            os.makedirs(sub_dir)
            kp = _write(os.path.join(sub_dir, "openrouter.key"), SENTINEL + "\n")
            route = G.hosted_route(HOSTED_HOST, approval=record, key_file=kp)
            assert route.read_key() == SENTINEL, "the admitting case does not admit"

            git_dir = os.path.join(d, ".git")
            os.makedirs(git_dir)
            e = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=kp),
                        G.HostedKeyFileError, ".git directory two levels above")
            assert "inside a git working tree" in str(e), str(e)
            # The route built BEFORE the mutation must also refuse now: read_key re-checks,
            # so a key file that moves into a checkout after routing fails at use.
            e2 = _raises(route.read_key, G.HostedKeyFileError, "read_key after .git appeared")
            assert "inside a git working tree" in str(e2), str(e2)
            os.rmdir(git_dir)
            assert route.read_key() == SENTINEL, "removing .git did not restore the pass"

            _write(os.path.join(d, ".git"), "gitdir: /somewhere/else\n")
            e3 = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=kp),
                         G.HostedKeyFileError, ".git file (worktree form)")
            assert "inside a git working tree" in str(e3), str(e3)

        # This checkout itself, which is a linked worktree, so its root holds a .git FILE.
        # The path does not exist, and the refusal is still the containment one: containment
        # is checked before existence, so a nonexistent path inside a repo reports the real
        # problem instead of sending the operator to create the file there.
        inside = os.path.join(REPO, "openrouter.key")
        assert not os.path.exists(inside), "a key file is sitting in this checkout: %s" % inside
        e4 = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=inside),
                     G.HostedKeyFileError, "a path inside this checkout")
        assert "inside a git working tree" in str(e4), str(e4)
        assert "does not exist" not in str(e4), (
            "containment is being checked after existence: %s" % e4)
        # And the deepest file in this checkout, to show the walk is not depth-one.
        deep = os.path.join(REPO, "pipeline", "common", "openrouter.key")
        e5 = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=deep),
                     G.HostedKeyFileError, "a deep path inside this checkout")
        assert "inside a git working tree" in str(e5), str(e5)
    finally:
        G.set_resolver(prev)
    return ("a key file is refused by a .git directory or a .git file anywhere above it, at "
            "routing time and again at read_key; the same file passes when it is not")


def t_the_key_file_must_be_shaped_like_a_key():
    """The misshapen cases, and not one of their messages contains the value."""
    import tempfile
    prev = G.set_resolver(_public_resolver)
    record = _record_for(HOSTED_HOST)
    messages = []
    try:
        with tempfile.TemporaryDirectory() as d:
            def refused(name, content, label, mode="w"):
                p = os.path.join(d, name)
                if content is not None:
                    _write(p, content)
                e = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=p),
                            G.HostedKeyFileError, label)
                messages.append((label, str(e)))
                return str(e)

            e = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record,
                                               key_file="openrouter.key"),
                        G.HostedKeyFileError, "relative path")
            messages.append(("relative", str(e)))
            assert "relative path" in str(e), str(e)

            m = refused("absent.key", None, "absent")
            assert "does not exist" in m, m
            m = refused("empty.key", "", "empty")
            assert "0 bytes" in m, m
            m = refused("blank.key", "   \n\n", "whitespace only")
            assert "whitespace and no key" in m, m
            m = refused("dump.key", "line one\nline two\n", "multi-line")
            assert "whitespace inside its value" in m, m
            m = refused("env.key", "OPENROUTER_API_KEY=%s\n" % SENTINEL, "one-line env file")
            assert "NAME=value" in m, m
            m = refused("big.key", "x" * (G.MAX_KEY_FILE_BYTES + 1), "over the cap")
            assert "over the" in m and str(G.MAX_KEY_FILE_BYTES) in m, m

            p = os.path.join(d, "dir.key")
            os.makedirs(p)
            e = _raises(lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=p),
                        G.HostedKeyFileError, "a directory")
            messages.append(("directory", str(e)))

            # The admitting shapes: a bare key, with and without a trailing newline, and one
            # at exactly the cap. A rule that refuses everything is not a shape check.
            for name, content in (("a.key", SENTINEL), ("b.key", SENTINEL + "\n"),
                                  ("c.key", "  %s  \n" % SENTINEL),
                                  ("d.key", "y" * G.MAX_KEY_FILE_BYTES)):
                p = _write(os.path.join(d, name), content)
                r = G.hosted_route(HOSTED_HOST, approval=record, key_file=p)
                assert r.read_key() == content.strip(), name

        for label, m in messages:
            assert SENTINEL not in m, "the %s refusal contains the key file's value: %s" % (
                label, m)
    finally:
        G.set_resolver(prev)
    return ("%d misshapen key files refused and 4 well-shaped ones admitted; no refusal "
            "message contains the value" % len(messages))


def t_the_key_is_read_at_call_time_and_is_not_stored():
    """The object holds no key, and read_key reads the file each time it is called."""
    import tempfile
    prev = G.set_resolver(_public_resolver)
    record = _record_for(HOSTED_HOST)
    try:
        with tempfile.TemporaryDirectory() as d:
            kp = _write(os.path.join(d, "openrouter.key"), SENTINEL + "\n")
            r = G.hosted_route(HOSTED_HOST, approval=record, key_file=kp)

            # Not stored, and structurally unable to be.
            try:
                vars(r)
                raise AssertionError(
                    "HostedRoute has a __dict__, so a key can be attached to it and will then "
                    "appear in vars(), a pickle and a frame dump")
            except TypeError:
                pass
            for attr in ("api_key", "key", "token", "secret", "_api_key"):
                assert not hasattr(r, attr), "HostedRoute carries a %s attribute" % attr
            for slot in r.__slots__:
                assert SENTINEL not in str(getattr(r, slot)), slot

            # Not logged, through every path a value reaches a log by.
            for rendered in (repr(r), str(r), "%s" % r, "{}".format(r), "%r" % r):
                assert SENTINEL not in rendered, "a rendering of HostedRoute leaks the key"
                assert "not stored" in rendered, rendered

            # Read at call time: the file changes, and so does the next read.
            assert r.read_key() == SENTINEL
            _write(kp, SENTINEL2 + "\n")
            assert r.read_key() == SENTINEL2, (
                "read_key returned a cached value, so the key is not read at call time")

            # And a key file that stops checking out fails loud rather than returning stale.
            _write(kp, "")
            e = _raises(r.read_key, G.HostedKeyFileError, "emptied key file")
            assert SENTINEL not in str(e) and SENTINEL2 not in str(e)
    finally:
        G.set_resolver(prev)
    return ("HostedRoute has no __dict__ and no key attribute; 5 renderings leak nothing; "
            "read_key re-reads the file and refuses when it stops checking out")


def t_a_key_file_refusal_never_names_its_directory():
    """Item 2 of Chris's ruling, 2026-11-30: the basename and the depth, never the full path.

    Found as a defect in my own design, after the route shipped: every refusal in
    _read_key_file interpolated the absolute path, and this project redirects command output
    to log files as a matter of course, so any run that captured stderr around a failing
    hosted call was writing the key's location into a file -- against the standing ruling
    that the key's path goes in no file. I verified it by running a refusal rather than by
    reading the code, surfaced it, and Chris ruled the fix in.

    Every refusal branch is driven here, and so is HostedRoute.__repr__, which was the
    second exposure and the likelier one: nobody writes a repr on purpose, it arrives through
    a log line or a traceback frame.

    Three assertions per rendering, because two of them are not enough:
      - the key file's directory does not appear, under any of its names;
      - the BASENAME does appear -- a redaction that printed nothing at all would satisfy the
        first assertion perfectly and leave an operator unable to tell which file to fix,
        which is how a safety change turns into an unactionable error message;
      - a depth is reported, so what replaced the path is the thing the ruling asked for.

    The directory gets a distinctive name so that the absence being asserted is the absence
    of THIS path, not the absence of a string that was never going to be printed anyway.
    """
    import tempfile

    record = _record_for(HOSTED_HOST)
    DIRNAME = "BORNTEST-KEYDIR-MUST-NOT-APPEAR"
    prev = G.set_resolver(_public_resolver)
    try:
        with tempfile.TemporaryDirectory() as td:
            secret = os.path.join(td, DIRNAME)
            os.mkdir(secret)
            kp = os.path.join(secret, "hosted.key")
            renderings = []

            def refusal(label, path):
                e = _raises(
                    lambda: G.hosted_route(HOSTED_HOST, approval=record, key_file=path),
                    G.HostedKeyFileError, "redaction: %s" % label)
                renderings.append((label, path, str(e)))

            refusal("no path at all", "")
            refusal("a relative path", os.path.join(DIRNAME, "hosted.key"))
            refusal("a file that does not exist", kp)
            adir = os.path.join(secret, "a-directory.key")
            os.mkdir(adir)
            refusal("not a regular file", adir)
            _write(kp, "")
            refusal("0 bytes", kp)
            _write(kp, "   \n\t\n")
            refusal("whitespace only", kp)
            _write(kp, "x" * (G.MAX_KEY_FILE_BYTES + 1))
            refusal("over the byte cap", kp)
            with open(kp, "wb") as fh:
                fh.write(b"\xff\xfe\x00not utf-8")
            refusal("not UTF-8", kp)
            _write(kp, "two words here\n")
            refusal("whitespace inside the value", kp)
            _write(kp, "ANTHROPIC_API_KEY=%s\n" % SENTINEL)
            refusal("a NAME=value line", kp)

            # Inside a git working tree: the one refusal that also named a SECOND path, the
            # tree's root. It reports a distance now, because "the checkout is here and the
            # key is inside it" locates the key just as well as naming it would.
            tree = os.path.join(secret, "checkout")
            os.makedirs(os.path.join(tree, ".git"))
            os.makedirs(os.path.join(tree, "sub"))
            inside = _write(os.path.join(tree, "sub", "hosted.key"), SENTINEL + "\n")
            refusal("inside a git working tree", inside)
            assert "1 directory level" in renderings[-1][2], (
                "the containment refusal does not report how far above the file the tree's "
                "root is, so the operator cannot act on it: %s" % renderings[-1][2])

            # And the rendering of a route that is NOT refused.
            _write(kp, SENTINEL + "\n")
            route = G.hosted_route(HOSTED_HOST, approval=record, key_file=kp)
            renderings.append(("the repr of a live route", kp, repr(route)))
            renderings.append(("the str of a live route", kp, str(route)))
            assert route.key_file == kp, (
                "the attribute was redacted, not the rendering -- read_key() needs the real "
                "path, and a route that cannot find its own key file is not safer")
            assert route.read_key() == SENTINEL, "the route cannot read its own key file"

            forbidden = [DIRNAME, secret, td, tree, os.path.dirname(kp)]
            for label, path, text in renderings:
                for needle in forbidden:
                    assert needle not in text, (
                        "%s names the key file's directory (%r):\n%s" % (label, needle, text))
                assert SENTINEL not in text, (
                    "%s contains the key itself:\n%s" % (label, text))
                if path:
                    base = os.path.basename(path)
                    assert base in text, (
                        "%s does not name the file (%r), so an operator cannot tell which file "
                        "to fix -- redaction has to leave the message actionable:\n%s"
                        % (label, base, text))
                    assert ("depth" in text or "directory level" in text), (
                        "%s names neither a depth nor a distance, so nothing replaced the "
                        "path the ruling removed:\n%s" % (label, text))
    finally:
        G.set_resolver(prev)
    return ("%d renderings -- every refusal branch, the repr and the str -- name the file and "
            "its depth, and none names its directory" % len(renderings))


def t_no_raise_in_the_guard_names_the_variables_holding_a_file():
    """Structural, because a probe only shows the messages it happened to trigger were clean.

    This check has already earned its place: on first run it fired on `endpoint_for_id`,
    which held an endpoint ID in a local called `key` and interpolated it into a refusal.
    That was not a leak -- an id is not a secret -- but it was the end of the check being
    mechanical, so the local was renamed and the three names were reserved in the module.
    The second half of this check enforces that reservation.

    Every `raise` in the module, from the parse tree: none may reference the local names that
    hold a key file's text or an approval record's text. A message that interpolated one
    would put the file into a log, a traceback and whatever collects them, and there is no
    amount of care at each raise site that makes that unnecessary to check.
    """
    import ast
    path = os.path.abspath(G.__file__)
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())

    raises = [n for n in ast.walk(tree) if isinstance(n, ast.Raise)]
    assert len(raises) > 15, (
        "the raise population collapsed to %d; this check would be asserting over nothing"
        % len(raises))
    FORBIDDEN = {"key", "raw", "text"}
    offenders = []
    for r in raises:
        for n in ast.walk(r):
            if isinstance(n, ast.Name) and n.id in FORBIDDEN:
                offenders.append((r.lineno, n.id))
    assert not offenders, (
        "a raise references a variable holding a file's contents: %s"
        % ", ".join("line %d names %r" % o for o in offenders))

    # The reservation that keeps the assertion above mechanical rather than lucky: a function
    # may BIND these names only if it reads a file, because that is what they mean. Without
    # it, the first function to borrow `key` for something harmless -- endpoint_for_id did,
    # for an endpoint id, and this check is what found it -- turns the raise check into a
    # judgement with an exemption list, and reports a leak where there is none.
    #
    # Membership is DERIVED, from whether the function calls open(), and not listed. A list
    # of two reader names would be satisfied by the third reader adding itself to the list,
    # which is not the same as being a reader; the derived rule holds for a function this
    # check has never seen. The protecting half is unchanged either way: the raise scan above
    # covers every raise in the module, readers included.
    def _opens_a_file(fn):
        # Both spellings: a bare open() and io.open(), which is what this module uses. The
        # assertion below that _read_key_file is in the derived set is what caught the first
        # version of this predicate matching only the bare Name and deriving an EMPTY reader
        # set -- at which point the binder rule would have refused the readers themselves.
        for n in ast.walk(fn):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            if isinstance(f, ast.Name) and f.id == "open":
                return True
            if isinstance(f, ast.Attribute) and f.attr == "open":
                return True
        return False

    functions = [n for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    readers = sorted(fn.name for fn in functions if _opens_a_file(fn))
    assert "_read_key_file" in readers, (
        "_read_key_file does not call open(), so the derived reader set is wrong: %s" % readers)
    assert len(readers) <= 3, (
        "%d functions in the guard read files (%s). The guard reads two: a key file and an "
        "approval record. A third reader is a design change and should be looked at, not "
        "waved through by this check." % (len(readers), ", ".join(readers)))

    borrowers = []
    for fn in functions:
        if _opens_a_file(fn):
            continue
        for n in ast.walk(fn):
            bound = []
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                bound = [n.id]
            elif isinstance(n, ast.arg):
                bound = [n.arg]
            for name in bound:
                if name in FORBIDDEN:
                    borrowers.append((fn.name, n.lineno, name))
    assert not borrowers, (
        "a function that reads no file binds a reserved name, so `key`/`raw`/`text` no longer "
        "mean the contents of a file everywhere in this module and the raise check above "
        "cannot be mechanical: %s. Rename the local -- these names belong to the functions "
        "that read files (%s)."
        % (", ".join("%s() line %d binds %r" % b for b in borrowers), ", ".join(readers)))

    fns = [n for n in ast.walk(tree)
           if isinstance(n, ast.FunctionDef) and n.name == "_read_key_file"]
    assert len(fns) == 1, "_read_key_file is not in the module under test"
    inner = [n for n in ast.walk(fns[0]) if isinstance(n, ast.Raise)]
    assert len(inner) >= 8, "_read_key_file raises only %d times" % len(inner)
    returns = [n for n in ast.walk(fns[0]) if isinstance(n, ast.Return)]
    assert len(returns) == 1 and isinstance(returns[0].value, ast.Name), (
        "_read_key_file has %d returns; the key must leave by exactly one" % len(returns))
    assert returns[0].value.id == "key", returns[0].value.id
    return ("%d raises in the module reference none of %s, and "
            "no function that reads no file binds them; _read_key_file raises %d times and "
            "returns the key from exactly one place"
            % (len(raises), "/".join(sorted(FORBIDDEN)), len(inner)))


def t_e_and_f_stay_closed_through_the_hosted_door():
    """The clause "E and F stay closed", on the new door, twice over.

    First by the tables, with their citation. Then by construction: with CLOSED_ENDPOINTS
    emptied, E is STILL refused, because a hosted endpoint must resolve to public addresses
    only and E is a private address. The second part is the one that does not depend on the
    table being complete, and it is why the requirement is phrased as "public only" rather
    than as another refusal list.
    """
    import tempfile
    record = _record_for(HOSTED_HOST)
    in_tables = (set(G.ALLOWED_ENDPOINTS) | set(G.CLOSED_ENDPOINTS)
                 | set(G.REFUSED_DESTINATIONS))
    with tempfile.TemporaryDirectory() as d:
        kp = _write(os.path.join(d, "openrouter.key"), SENTINEL + "\n")

        def route(answers):
            prev = G.set_resolver(lambda h, a=answers: list(a))
            try:
                return G.hosted_route(HOSTED_HOST, approval=record, key_file=kp)
            finally:
                G.set_resolver(prev)

        for closed in (CLOSED_E, CLOSED_F):
            e = _raises(lambda c=closed: route([c]), G.ClosedEndpointError,
                        "hosted name -> %s" % closed)
            m = str(e)
            assert closed in m and G.CLOSED_ENDPOINTS[closed] in m, m
            assert "gpu-servers.md" in m, "the closed refusal lost its citation: %s" % m
            for ip in IPV4_IN_TEXT.findall(m):
                assert ip in in_tables or ip == closed, (
                    "a hosted refusal names %s, which is in no table and was not supplied: %s"
                    % (ip, m))

        e = _raises(lambda: route([CORPUS]), G.RefusedDestinationError, "hosted name -> corpus")
        assert "production corpus" in str(e).lower(), str(e)

        # One closed address anywhere in the set refuses it, as on the LAN door.
        e = _raises(lambda: route([PUBLIC_ADDR, CLOSED_E]), G.ClosedEndpointError,
                    "round-robin with one closed address")
        assert CLOSED_E in str(e), str(e)

        # Not refused by name, but not public either.
        for addr, why in ((CLOSED_E, "is_private"), ("10.0.0.5", "is_private"),
                          ("127.0.0.1", "is_loopback"), ("169.254.1.1", "is_link_local"),
                          ("224.0.0.1", "is_multicast"), ("0.0.0.0", "is_unspecified")):
            if addr in G.CLOSED_ENDPOINTS or addr in G.REFUSED_DESTINATIONS:
                continue
            e = _raises(lambda a=addr: route([a]), G.HostedEndpointError,
                        "hosted name -> %s" % addr)
            assert why in str(e), "%s was refused but not as %s: %s" % (addr, why, e)

        # By construction. The table is emptied, E is still refused, and it is restored.
        saved = G.CLOSED_ENDPOINTS
        try:
            G.CLOSED_ENDPOINTS = {}
            e = _raises(lambda: route([CLOSED_E]), G.HostedEndpointError,
                        "E with the closed table emptied")
            assert "is_private" in str(e), str(e)
        finally:
            G.CLOSED_ENDPOINTS = saved
        assert G.CLOSED_ENDPOINTS is saved, "the closed table was not restored"
        assert set(G.CLOSED_ENDPOINTS) == {CLOSED_E, CLOSED_F}, sorted(G.CLOSED_ENDPOINTS)
        _raises(lambda: route([CLOSED_E]), G.ClosedEndpointError, "E again, table restored")

        # And the admitting case still admits, so none of the above is a blanket refusal.
        r = route([PUBLIC_ADDR])
        assert r.read_key() == SENTINEL
    return ("E and F refused through the hosted door by the table with its citation, and "
            "still refused with the table emptied because they are private addresses; "
            "6 non-public forms refused by property; a public address admits")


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
    t_the_old_cd_host_is_refused_as_a_destination,
    t_c_and_d_pass_on_their_new_host,
    t_no_address_is_both_allowed_and_refused,
    t_no_refused_address_is_ever_suggested,
    t_a_missing_or_unparseable_endpoint_is_refused,
    t_an_env_var_cannot_smuggle_a_closed_endpoint,
    t_each_lane_consumer_is_a_reexport_or_absent,
    t_this_module_is_the_only_guard_on_this_branch,
    t_the_hosted_table_is_populated,
    t_the_approval_record_exists_and_is_about_its_host,
    t_a_hosted_host_is_refused_through_the_lan_door,
    t_a_hosted_id_is_refused_through_endpoint_for_id,
    t_the_hosted_route_is_refused_by_default,
    t_the_key_file_must_be_outside_every_git_working_tree,
    t_the_key_file_must_be_shaped_like_a_key,
    t_the_key_is_read_at_call_time_and_is_not_stored,
    t_a_key_file_refusal_never_names_its_directory,
    t_no_raise_in_the_guard_names_the_variables_holding_a_file,
    t_e_and_f_stay_closed_through_the_hosted_door,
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
