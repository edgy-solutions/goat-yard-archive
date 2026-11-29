"""The one place that decides which endpoint a script in this repository may address.

Authority: `gpu-servers.md`, plus `docs/audits/ENDPOINT_AUDIT_laneA_20260920.md` for the
production corpus. Ruling of 2026-11-28 directed this module to be the single one, on a
branch off `main` and then merged, with each lane replacing its own copy by a re-export.

WHY THIS FILE IS THE COLLAPSE OF THREE. Before it, three implementations of the same refusal
lived on disjoint branch sets, and **no branch carried two of them**, so there was nowhere a
comparison could live and all three test suites passed against different rules:

  * `pipeline/eval/systemone_client.py` refused .179, .188, .52 and a retired host, and
    resolved nothing -- so a NAME pointing at a closed endpoint passed it;
  * `pipeline/reextract/endpoint_guard.py` (standalone, 109 lines) refused .179 and .188
    only, resolved nothing, and printed "{raw} resolves to {ip}" on refusal -- prose
    asserting a resolution the code never performed, which is the one sentence a reader
    checks to believe the gap is closed;
  * an earlier `pipeline/common/endpoint_guard.py` resolved names correctly but did not
    refuse the production corpus.

Neither of the first two had a hostname case in its tests, so on those branches the gap was
untested AND unnamed. This module is that earlier `common` file, carried forward, with the
membership settled and the allow-list added.

FOUR REFUSALS, in this order, and the order is part of the contract:

1. **No endpoint, or one that cannot be parsed.** There is deliberately no default. Before
   the first version of this module, six scripts carried
   `default=os.getenv("OLLAMA_HOST", "192.168.1.179")`, so running one with no arguments on a
   clean shell sent traffic to closed production hardware and printed nothing to say so: the
   convenient path was the unsafe one and forgetting the env var failed *silently*. A value
   that parses to no host at all is refused here too, rather than returned unchanged -- that
   was a hole in the earlier version, reachable by calling the assertion directly.

2. **The closed pair, in every spelling.** E = 192.168.1.179 and F = 192.168.1.188, by IP
   literal or by any name that resolves to either. Refused even when passed deliberately on
   the command line. There is no force flag and adding one would defeat the module: a guard
   that fires on a default but waves through `--host 192.168.1.179` is a guard against
   typos, not against reaching closed hardware.

3. **The production corpus.** 192.168.1.52, whole host. See REFUSED_DESTINATIONS for the
   recorded basis -- it is cited there rather than asserted here, because this address is
   absent from `gpu-servers.md` and its authority is a different record.

4. **Anything not assigned.** The endpoint must be one of the machines named in
   ALLOWED_ENDPOINTS. This is an allow-list, and it is what replaced a growing list of
   retirement rows: a machine that is decommissioned needs no entry anywhere, it simply
   stops being named, and nothing can offer it as a suggestion any more. A retired host
   therefore appears nowhere in this module. Adding a machine is an edit to one table in one
   file, which is the reviewable act it should be.

RESOLUTION, AND SAYING ONLY WHAT WAS DONE. Names are resolved, with the real resolver, and
a resolution failure is itself a refusal (per ruling, 2026-09-20): an unresolvable name was
once waved through on the theory that it could not reach anything, which is wrong in exactly
the case that matters, a name resolvable from the run host but not from here. Unknown is
refused, not assumed safe.

IP literals are never resolved -- an address needs no lookup -- and that is also what keeps
the born-tests offline. Every refusal message states which of the two happened and nothing
more: a literal is reported as the address it is, a name is reported with the full set of
addresses the resolver actually returned. A message may not say "resolves to" unless this
module called a resolver and that is what came back. The born-test pins both directions,
because the defect being collapsed here was a true-sounding sentence, not a wrong table.

A NAME MUST CLEAR ON EVERY ADDRESS IT RETURNS. If a name resolves to several addresses, a
refused one anywhere in the set refuses the endpoint, and the allow-list requires *all* of
them to be assigned. A round-robin name that answers with an open host most of the time and
a closed host occasionally is refused every time, not nine times in ten.

Fail loud, never silently substitute. A refused, missing or unverifiable endpoint raises; it
does not fall back to a "safe" endpoint, because a silent redirect would send a run somewhere
the operator did not choose and the artifacts would record a host nobody selected.

SCOPE -- what this does NOT assert: that a permitted endpoint is reachable, that it holds the
model you want, that it is the endpoint you meant, or that a permitted machine is listening on
the port you gave. The allow-list keys on the machine, because the refusals do ("a closed
machine is closed on every port") and because C and D are two ports on one host. It refuses
the known-bad, the unverifiable and the unassigned. Everything else is the caller's problem.

Two call-name families are exported on purpose. `resolve_ollama_*` is this module's own;
`resolve_host` / `host_ip` / `RESERVED` / `EndpointRefused` / `EndpointMissing` are the names
`pipeline/reextract/` was written against (Lane B's born-test imports them by those names and
must keep passing unchanged). They are the same code, not a second implementation.
"""

from __future__ import annotations

import os
import re
import socket
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

# ---------------------------------------------------------------------------
# The tables. Three of them, because the three refusals have three authorities
# and collapsing them into one list would lose the citation each one needs.
# ---------------------------------------------------------------------------

# gpu-servers.md, verbatim identities. Bare IPs: the port is irrelevant to the refusal,
# since a closed machine is closed on every port.
CLOSED_ENDPOINTS: Dict[str, str] = {
    "192.168.1.179": "E",
    "192.168.1.188": "F",
}

# The name pipeline/reextract/ uses for the same table.
RESERVED = CLOSED_ENDPOINTS

# The production corpus. NOT a GPU endpoint and absent from gpu-servers.md entirely, which is
# why it carries its own basis string instead of the gpu-servers citation: a reader who greps
# gpu-servers.md for this address finds nothing, and would otherwise be right to think the
# refusal was invented. Recorded basis, each part checkable:
#
#   * docs/audits/ENDPOINT_AUDIT_laneA_20260920.md:137 classifies the line that names this
#     address as class "D -- production corpus, D-002", where class D means the address is
#     named *so that it can be refused* and "removing it would delete the guard". That audit
#     exists because a sweep that greps for an address and "fixes" every hit disarms the
#     refusal, "and a disarmed refusal looks exactly like a clean file".
#   * pipeline/scripts/copy_test_to_prod.py (on main) documents
#     `PROD_WEAVIATE_URL  e.g. http://192.168.1.52:80` -- independent of the eval tree, and
#     the reason this is a whole-host refusal: it is a Weaviate corpus host, the recorded
#     ports differ across records (80, 8080), and the prohibition is on the destination
#     rather than on a service.
#   * the refusal message it has carried since 2026-09-20: "192.168.1.52 is the production
#     corpus. No agent traffic, including this client's."
#
# What the records do NOT establish, stated because the ceiling of the evidence is part of
# it: nothing found says what listens on which port today, or whether the host still serves
# the corpus. That does not weaken the refusal -- a destination no agent may address needs no
# liveness check -- but it does mean this entry is grounded in the prohibition, not in a
# measurement of the machine.
REFUSED_DESTINATIONS: Dict[str, str] = {
    "192.168.1.52": (
        "the goatyardarchive PRODUCTION CORPUS (Weaviate). No agent traffic, including this "
        "client's. Basis: docs/audits/ENDPOINT_AUDIT_laneA_20260920.md:137 (class D-002) and "
        "pipeline/scripts/copy_test_to_prod.py's PROD_WEAVIATE_URL. Whole host, every port"
    ),
}

# The machines a script in this repository may address, each named by its gpu-servers.md id.
# An allow-list, so that a decommissioned machine needs no entry: it stops being named, and
# from that moment nothing here can offer it, suggest it, or reach it.
#
# Keyed by machine because C and D are two ports on ONE host (.169:11434 and .169:11435), so
# a per-port key would have to choose between them, and because the refusals above are
# whole-host. What this therefore does not do is pin a port -- see SCOPE in the docstring.
ALLOWED_ENDPOINTS: Dict[str, Tuple[str, ...]] = {
    "192.168.1.169": ("C", "D"),   # C = :11434 (R9700, shared); D = :11435 (Strix Halo iGPU)
    "192.168.1.198": ("B4",),      # B4 = :11434 (LXC 116 on landinator, RX 7900 XT, Vulkan)
}

# The canonical URL per id, for call sites that would rather name an endpoint than type an
# address. Naming an id is the preferred spelling: an id survives a machine move, an address
# does not, and gpu-servers.md's own records key on the id.
ENDPOINTS_BY_ID: Dict[str, str] = {
    "C": "http://192.168.1.169:11434",
    "D": "http://192.168.1.169:11435",
    "B4": "http://192.168.1.198:11434",
}

_CITATION = (
    "gpu-servers.md marks this endpoint CLOSED: \"No other project, agent, test, or ad hoc "
    "script may send requests to .179 or .188.\""
)

DEFAULT_ENV_VARS: Sequence[str] = ("OLLAMA_HOST", "OLLAMA_BASE_URL")

_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _allowed_suggestion() -> str:
    """The allowed endpoints, by id. The only place a suggestion text is composed.

    Derived from ALLOWED_ENDPOINTS and ENDPOINTS_BY_ID rather than written out, so a machine
    that leaves the table leaves every message in the module at the same time. The standalone
    copy this collapse replaces hardcoded its suggestions, and went on offering a host that
    had been retired for a fortnight.
    """
    parts = []
    for ip, ids in sorted(ALLOWED_ENDPOINTS.items()):
        for i in ids:
            parts.append("%s = %s" % (i, ENDPOINTS_BY_ID.get(i, ip)))
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class EndpointError(RuntimeError):
    """Base for every failure mode, so a caller can catch them all with one except."""


class ClosedEndpointError(EndpointError):
    """The endpoint requested is one the records mark closed, refused or unassigned.

    Every refusal below subclasses this, on purpose: existing call sites in both consumer
    trees catch this type (or its `EndpointRefused` alias), and a new refusal that arrived as
    a sibling type would pass straight through those handlers. A wider table must not come
    with a narrower catch.
    """


class MissingEndpointError(EndpointError):
    """No endpoint was supplied, or the value supplied parses to no host at all."""


class UnresolvableEndpointError(ClosedEndpointError):
    """A hostname that could not be resolved, and so could not be cleared.

    Subclasses ClosedEndpointError on purpose: every existing call site catches that, and the
    ruling is that an unverifiable endpoint is refused. The message says plainly that this is
    a refusal for lack of evidence, not a claim that the host IS reserved.
    """


class RefusedDestinationError(ClosedEndpointError):
    """A destination the records forbid addressing, for a reason other than gpu-servers.md."""


class UnassignedEndpointError(ClosedEndpointError):
    """Not refused by name -- simply not one of the machines named in ALLOWED_ENDPOINTS."""


# The reserved-pair names (pipeline/reextract/'s spelling). Same exceptions, not parallel ones.
EndpointRefused = ClosedEndpointError
EndpointMissing = MissingEndpointError


# ---------------------------------------------------------------------------
# Resolution, injectable so the born-tests stay offline
# ---------------------------------------------------------------------------

def _dns_resolver(host: str) -> List[str]:
    """Real DNS, IPv4 ONLY. Raises on failure; the caller turns that into a refusal.

    `gethostbyname_ex` returns A records and nothing else, so this resolver cannot see an
    AAAA record. The consequence is written down rather than left implied: a name with only
    IPv6 addresses raises here and is refused as unresolvable, which fails closed; a
    dual-stack name is checked on its IPv4 addresses only. Every address in the tables above
    is IPv4, so nothing in the current table can hide behind an AAAA record -- but the claim
    this module supports is "every IPv4 address a name returns", not "every address".

    Calling this `getaddrinfo` would state a wider guarantee than the code gives. I did
    exactly that in a report on 2026-11-28 and Lane B corrected it from the source, which is
    why the scope is now written here instead of being inferable from one call.
    """
    return socket.gethostbyname_ex(host)[2]


_RESOLVER: Callable[[str], List[str]] = _dns_resolver


def set_resolver(fn: Optional[Callable[[str], List[str]]]) -> Callable[[str], List[str]]:
    """Swap the name resolver; returns the previous one so a test can restore it.

    This exists so the name paths can be tested without a network, NOT as an escape hatch: a
    resolver cannot make a refused IP acceptable, because the literal-IP checks run first and
    do not consult it, and it cannot make an unassigned machine acceptable either, because
    every address it returns must clear the allow-list. Passing None restores real DNS.
    """
    global _RESOLVER
    prev = _RESOLVER
    _RESOLVER = _dns_resolver if fn is None else fn
    return prev


def host_ip(value: str) -> str:
    """The bare host from a URL, a host:port pair, or a bare host.

    The refusal keys on the parsed host, not on string equality with a bare IP, so
    'http://192.168.1.179:11434/v1', 'HTTP://192.168.1.179:11434',
    'http://user@192.168.1.179:11434', '192.168.1.179:11434' and '192.168.1.179' are all the
    same endpoint as far as this module is concerned. Spellings cannot smuggle one through.
    """
    v = (value or "").strip()
    if not v:
        return ""
    if "://" in v:
        try:
            return (urlparse(v).hostname or "").strip()
        except ValueError:
            return ""
    # 'host:port' or 'host/path' -- but not a bare IPv6 literal, which we do not use here.
    head = v.split("/", 1)[0]
    if "@" in head:
        head = head.rsplit("@", 1)[1]
    if head.count(":") == 1:
        head = head.split(":", 1)[0]
    return head.strip()


# Kept as the old private name; some call sites import it.
_host_of = host_ip


def addresses_for(host: str) -> Tuple[str, Tuple[str, ...]]:
    """What this host IS, or what it RESOLVED to. Returns (how, addresses).

    `how` is "literal" for an IP address, in which case nothing was resolved and the single
    address is the host itself, or "resolved" for a name, in which case the addresses are
    exactly what the resolver returned. Every message in this module is built from this pair
    and may claim nothing else: that is the whole of "says only what it did", and it is one
    function so that no caller can describe a lookup it did not perform.

    Raises UnresolvableEndpointError when a name cannot be resolved -- unknown is refused.
    """
    if _IPV4.match(host):
        return "literal", (host,)
    try:
        addrs = tuple(_RESOLVER(host))
    except Exception as e:
        raise UnresolvableEndpointError(
            "REFUSED: the endpoint name %r could not be resolved (%s: %s), so it could not be "
            "checked against the refusal tables. An endpoint that cannot be verified is "
            "refused rather than assumed safe: a name that resolves from the run host but not "
            "from here would otherwise pass. Pass an address, or name an id (%s), or fix "
            "resolution. This refusal is not overridable."
            % (host, type(e).__name__, e, _allowed_suggestion())
        ) from e
    if not addrs:
        raise UnresolvableEndpointError(
            "REFUSED: the endpoint name %r resolved to no addresses at all, so it could not be "
            "checked against the refusal tables. An endpoint that cannot be verified is "
            "refused rather than assumed safe. Allowed endpoints: %s. This refusal is not "
            "overridable." % (host, _allowed_suggestion())
        )
    return "resolved", addrs


def _how_phrase(host: str, how: str, addrs: Tuple[str, ...]) -> str:
    """How the addresses were obtained, in words, true by construction.

    The word "resolve" may appear only on the branch where a resolver ran. The standalone
    guard this collapse replaces printed "{raw} resolves to {ip}" unconditionally while never
    calling a resolver, and that sentence is the reason this function exists rather than an
    f-string at each raise site.
    """
    if how == "literal":
        return "%s is an address, so nothing was resolved" % (host,)
    return "the name %r resolved to %s, and every one of them was checked" % (
        host, ", ".join(addrs))


def _reserved_ip_for(host: str) -> Optional[str]:
    """The closed-pair IP this host is, or resolves to; None if it is neither.

    Kept under its original private name because call sites in both consumer trees import it.
    """
    if host in CLOSED_ENDPOINTS:
        return host
    how, addrs = addresses_for(host)
    if how == "literal":
        return None
    for a in addrs:
        if a in CLOSED_ENDPOINTS:
            return a
    return None


# ---------------------------------------------------------------------------
# The assertion
# ---------------------------------------------------------------------------

def assert_endpoint_allowed(value: str, source: str = "endpoint") -> str:
    """Raise unless `value` names an assigned, non-refused endpoint. Return it unchanged.

    The four refusals in the module docstring, in that order. A caller that wants to know
    *why* catches the specific subclass; a caller that only wants the refusal catches
    ClosedEndpointError (alias EndpointRefused), which all four of the refusing types are.
    """
    host = host_ip(value)
    if not host:
        # Previously this returned the value unchanged, which made assert_endpoint_allowed("")
        # a silent pass. An unparseable endpoint is a missing endpoint.
        raise MissingEndpointError(
            "REFUSED: %r (supplied via %s) parses to no host at all, so there is nothing to "
            "check and no default to fall back on. Allowed endpoints: %s."
            % (value, source, _allowed_suggestion()))

    how, addrs = addresses_for(host)
    phrase = _how_phrase(host, how, addrs)

    for a in addrs:
        if a in CLOSED_ENDPOINTS:
            raise ClosedEndpointError(
                "REFUSED: endpoint %s = %s, supplied via %s -- %s. %s E and F are a matched "
                "pair serving goatyardarchive PRODUCTION and goatyardtest via LiteLLM "
                "round-robin; a stray request can evict a pinned production model, because "
                "keep_alive: -1 only disables the idle timer, it does not protect the "
                "weights. This refusal is not overridable; allowed endpoints are %s."
                % (CLOSED_ENDPOINTS[a], a, source, phrase, _CITATION, _allowed_suggestion()))

    for a in addrs:
        if a in REFUSED_DESTINATIONS:
            raise RefusedDestinationError(
                "REFUSED: %s is %s, supplied via %s -- %s. This refusal is not overridable; "
                "allowed endpoints are %s."
                % (a, REFUSED_DESTINATIONS[a], source, phrase, _allowed_suggestion()))

    unassigned = [a for a in addrs if a not in ALLOWED_ENDPOINTS]
    if unassigned:
        raise UnassignedEndpointError(
            "REFUSED: %s is not an assigned endpoint, supplied via %s -- %s. This is an "
            "allow-list: a machine that is not named here cannot be addressed, whether it is "
            "new, retired, or someone else's. Allowed endpoints are %s -- name the id, or add "
            "the machine to ALLOWED_ENDPOINTS in pipeline/common/endpoint_guard.py with its "
            "gpu-servers.md id, which is a reviewable edit in one place."
            % (", ".join(unassigned), source, phrase, _allowed_suggestion()))

    return value


def endpoint_for_id(endpoint_id: str) -> str:
    """The URL for a gpu-servers.md endpoint id, guarded. The preferred way to name one.

    An id survives a machine move and an address does not, so a call site that says "B4" stays
    correct when B4 moves; one that says "192.168.1.198" becomes a lie that still connects.
    The result goes through assert_endpoint_allowed, so this is not a way around the tables:
    an id whose machine left ALLOWED_ENDPOINTS raises like anything else.
    """
    key = (endpoint_id or "").strip().upper()
    if key not in ENDPOINTS_BY_ID:
        raise MissingEndpointError(
            "REFUSED: %r is not a known endpoint id. Known ids: %s."
            % (endpoint_id, _allowed_suggestion()))
    return assert_endpoint_allowed(ENDPOINTS_BY_ID[key], source="endpoint id %s" % key)


# ---------------------------------------------------------------------------
# Resolution of WHICH endpoint, as opposed to whether it is allowed
# ---------------------------------------------------------------------------

def resolve_ollama_host(
    explicit: Optional[str] = None,
    *,
    env_vars: Sequence[str] = DEFAULT_ENV_VARS,
    purpose: str = "this script",
) -> str:
    """The endpoint to use, or an exception. Never a default.

    Order: `explicit` (a --host argument or an endpoint id), then each name in `env_vars`. An
    endpoint found anywhere in that order is still put through `assert_endpoint_allowed`.
    """
    if explicit and explicit.strip().upper() in ENDPOINTS_BY_ID:
        return endpoint_for_id(explicit)

    candidates = [(explicit, "the --host argument")]
    candidates += [(os.getenv(v), "$%s" % v) for v in env_vars]

    for value, source in candidates:
        if value and value.strip():
            return assert_endpoint_allowed(value.strip(), source)

    raise MissingEndpointError(
        "No endpoint supplied for %s, and there is no default on purpose. Pass one explicitly "
        "-- an id is preferred -- or set %s. Allowed endpoints: %s. %s = 192.168.1.179 and "
        "%s = 192.168.1.188 are closed and will be refused. See gpu-servers.md."
        % (purpose, " or ".join("$" + v for v in env_vars), _allowed_suggestion(),
           CLOSED_ENDPOINTS["192.168.1.179"], CLOSED_ENDPOINTS["192.168.1.188"]))


def resolve_host(
    explicit: Optional[str] = None,
    env: str = "OLLAMA_HOST",
    who: Optional[str] = None,
) -> str:
    """`pipeline/reextract/`'s spelling: one env var, a `who` label, the value as given.

    Kept compatible with the signature those scripts and Lane B's born-test call. It is a thin
    adapter over `resolve_ollama_host`, not a second implementation, so the refusal rules
    cannot drift between the two trees.
    """
    return resolve_ollama_host(
        explicit,
        env_vars=(env,),
        purpose="[%s]" % who if who else "this script",
    )


def resolve_ollama_base_url(
    explicit: Optional[str] = None,
    *,
    port: int = 11434,
    scheme: str = "http",
    env_vars: Sequence[str] = DEFAULT_ENV_VARS,
    purpose: str = "this script",
) -> str:
    """`resolve_ollama_host` as a base URL, for call sites that want one.

    A value that already carries a scheme is returned as given (still guarded); a bare host or
    host:port is expanded with `scheme` and, when no port is present, `port`.
    """
    value = resolve_ollama_host(explicit, env_vars=env_vars, purpose=purpose)
    if "://" in value:
        return value.rstrip("/")
    head = value.split("/", 1)[0]
    if head.count(":") == 1:
        return ("%s://%s" % (scheme, value)).rstrip("/")
    return "%s://%s:%d" % (scheme, value, port)


def resolve_ollama_bare_host(
    explicit: Optional[str] = None,
    *,
    env_vars: Sequence[str] = DEFAULT_ENV_VARS,
    purpose: str = "this script",
) -> str:
    """An endpoint for call sites that hardcode the port, e.g. "http://{host}:11434/...".

    Those call sites cannot accept a host:port pair -- "192.168.1.169:11435" would build
    "http://192.168.1.169:11435:11434", a malformed URL that fails confusingly at connect
    time. So a port here is refused with an explanation rather than silently stripped:
    stripping it would send the run to :11434 on a machine where the operator asked for a
    different port, and the artifacts would record a host that was never chosen.

    Note this means such call sites can only reach port 11434, which excludes endpoint D
    (192.168.1.169:11435) while still permitting C on the same machine. Widening them is a
    change to the URL construction in the consumer tree and is deliberately not done here.
    """
    value = resolve_ollama_host(explicit, env_vars=env_vars, purpose=purpose)
    head = value.split("/", 1)[0]
    if "://" in value or head.count(":") == 1:
        raise EndpointError(
            "%s builds its own URL as http://<host>:11434/..., so it needs a bare host, not "
            "%r. Pass just the address (e.g. 192.168.1.169). A host:port or URL form cannot "
            "be used here; note this also means this call site cannot reach endpoint D on "
            "port 11435." % (purpose, value))
    return value


__all__ = [
    "ALLOWED_ENDPOINTS",
    "CLOSED_ENDPOINTS",
    "DEFAULT_ENV_VARS",
    "ENDPOINTS_BY_ID",
    "REFUSED_DESTINATIONS",
    "RESERVED",
    "ClosedEndpointError",
    "EndpointError",
    "EndpointMissing",
    "EndpointRefused",
    "MissingEndpointError",
    "RefusedDestinationError",
    "UnassignedEndpointError",
    "UnresolvableEndpointError",
    "addresses_for",
    "assert_endpoint_allowed",
    "endpoint_for_id",
    "host_ip",
    "resolve_host",
    "resolve_ollama_bare_host",
    "resolve_ollama_base_url",
    "resolve_ollama_host",
    "set_resolver",
]
