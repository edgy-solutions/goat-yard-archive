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

3. **The refused destinations.** Whole hosts, every port: 192.168.1.52, the production
   corpus, and 192.168.1.169, which since the power cut of 2026-12-06 belongs to a switch
   and an unrelated gadget. See REFUSED_DESTINATIONS for each one's recorded basis -- cited
   there rather than asserted here, because neither address draws its authority from
   `gpu-servers.md`: one rests on an audit record, the other on a dated ruling.

   The second entry is a host that USED to be assigned, and that is why it is named rather
   than left to refusal 4. The allow-list's complement already refuses it, as "not an
   assigned endpoint" -- true, and it would send an operator looking for a table row they
   forgot to add. What they need to be told is that the address now answers for somebody
   else's device. A machine that is decommissioned needs no entry here; an address that
   changes hands does.

4. **Anything not assigned.** The endpoint must be one of the machines named in
   ALLOWED_ENDPOINTS. This is an allow-list, and it is what replaced a growing list of
   retirement rows: a machine that is decommissioned needs no entry anywhere, it simply
   stops being named, and nothing can offer it as a suggestion any more. A retired host
   therefore appears nowhere in this module. Adding a machine is an edit to one table in one
   file, which is the reviewable act it should be.

REFUSAL 0, ADDED 2026-11-30 -- A SANCTIONED HOSTED ENDPOINT, ASKED FOR THROUGH THIS DOOR.
`assert_endpoint_allowed` refuses every host named in HOSTED_ENDPOINTS, by name, before it
resolves anything. It is numbered 0 because it runs before the four and because the four keep
their numbers, and it is safe in that position *because it is itself a refusal*: no ordering
question about it can grant access. What it buys is the message. openrouter.ai through this
door already failed, as "not an assigned endpoint" -- true, and it tells the caller nothing
about the door that does exist, which is why Lane A2's hosted arms were blocked rather than
redirected.

THE HOSTED ROUTE, AND WHY IT IS A SECOND DOOR. A hosted provider is reached only through
`hosted_route()`. Refused by default, twice over: a provider not named in HOSTED_ENDPOINTS is
refused, and a provider that IS named is still refused unless the caller supplies both halves
of the sanction --

  * the APPROVAL RECORD, which the caller must name and which must equal the path recorded
    against that host in HOSTED_ENDPOINTS. It lives in THIS repository, so it is reviewable
    and versioned, and its own text must name the host it sanctions. Recording the path in
    the table rather than taking the caller's word for it means a caller cannot sanction a
    provider by inventing a file: the authority is a table a reviewer reads, and the
    argument is the caller stating which record it is relying on. Adding a provider is an
    edit to one table plus a record a human writes -- the same reviewable act as adding a
    machine to ALLOWED_ENDPOINTS.
  * the KEY FILE, an absolute path with no git working tree anywhere above it. Checked by
    walking from the file's own directory to the filesystem root looking for a `.git` entry:
    a directory in a clone, a FILE in a linked worktree, so both forms are caught, and so is
    a checkout this module has never heard of. A key under a checkout is one `git add .`
    from being published and this repository is public. A table of known checkout roots
    would be wrong the day someone clones somewhere new.

E AND F STAY CLOSED THROUGH THE HOSTED DOOR, by construction and not only by the two-row
table. `hosted_route` resolves the host through the same injectable resolver and requires
every address it gets back to be PUBLIC -- not private, loopback, link-local, multicast,
reserved or unspecified. E = 192.168.1.179 and F = 192.168.1.188 are private addresses, so a
hosted name resolving to either is refused by the public-address requirement even if someone
deleted a row from CLOSED_ENDPOINTS. The closed and refused tables are applied as well, so
the refusal still carries the right citation; the point of the public-address requirement is
that it does not depend on the table being complete.

THREE LOCAL NAMES ARE RESERVED IN THIS MODULE: `key`, `raw` and `text`. They mean the
contents of a key file or of an approval record, and nothing else, anywhere in this file.
That is not style. The only mechanical way to check "a key is never logged" is to assert
over the parse tree that no `raise` in the module references those names, and that assertion
is only sound if the names cannot mean something harmless somewhere else -- the first
function to borrow `key` for an endpoint id (as `endpoint_for_id` did, until this reservation
was written down) turns the check into a judgement call with an exemption list, and the
function after that passes by inheriting the exemption rather than by being safe. The
born-test asserts both halves: no raise references them, and no function but
`_read_key_file` binds them.

TWO SANCTIONED PROVIDERS, BY RULING OF 2026-11-30. openrouter.ai (Lane A2's hosted arms)
and api.anthropic.com (Lane A2 and Lane B, approved crops to the Claude API). Each is named
explicitly, each under the same two conditions, and each with its own approval record. Adding
a third is an edit to this table plus a record, and neither a caller nor a peer lane can do
it by argument.

PATHS ARE NOT GUARDED, AND THAT IS A DECISION, not a gap. This module authorizes a HOST. It
does not restrict which path a caller requests under it, so a record saying it covers
/v1/messages and /v1/messages/count_tokens is prose that a reviewer can check against
behaviour, not a mechanism this code enforces. Chris ruled it that way on 2026-11-30 -- "do
not build count-first enforcement; spend is bounded by each lane's locked ceiling and by the
limit on the key" -- and the reason it costs nothing in safety is that counting is not a dry
run: the token-counting endpoint takes the same message body, pictures included, so a
path restriction would bound SPEND and not egress. Anyone reaching for this later should
know they would be building a cost control, and should say so.

THE KEY IS READ AT CALL TIME AND IS NOT STORED. `hosted_route` returns a `HostedRoute` with
no key attribute at all -- `__slots__` makes the absence structural rather than a convention
-- and `read_key()` reads the file and re-runs every key-file check each time it is called.
An object that holds a key leaks it through repr, `vars()`, a pickle, a traceback frame dump
and a debugger, and the only place the value exists here is the caller's own variable. No
message in this module ever contains a key: the key-file refusals name the path, the byte
count and the line count, which are measurements, and never the value. The key file's PATH
is not a secret but it is a local filesystem detail, so what belongs in a run header is the
endpoint id and the approval record, not the path.

WHAT THE HOSTED ROUTE DOES NOT ESTABLISH. That a human said yes. It checks that a record
exists at the recorded path and names the host; it cannot check who wrote it, because
anything in the working tree is writable by whatever is running. The guard against that is
review of a committed file under docs/approvals/, not this code, and this paragraph is here
so that nobody reads the check as more than it is. It also asserts nothing about the
provider's reachability, its models, its billing, or what the key is good for.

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

import io
import ipaddress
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
# 192.168.1.169, ADDED 2026-12-06. Its authority is a ruling, recorded here in the words
# it was given in, because there is no audit record behind it and no measurement of mine:
#
#   "After a power cut, endpoint C (the ollama host on ai2) is at 192.168.1.213 and is now
#   reserved there in OPNsense. I confirmed it answers there as Ollama 0.40.21.
#   192.168.1.169 belongs to other devices on my network (a switch and an unrelated gadget)
#   and must never receive model traffic again."  -- Chris, 2026-12-06
#
# So this entry is grounded in an operator's statement about his own network, and what it
# therefore does NOT rest on is any check by this module: nothing here has looked at .169,
# .213, or the DHCP reservation. That is the right footing for a refusal -- a destination no
# script may address needs no liveness check -- but it is the wrong footing for the pass, and
# the pass is recorded the same way: the "answers as Ollama 0.40.21" half is his confirmation,
# not a probe, and the id C is what survives the move. gpu-servers.md still records .169 for
# C and D as of this edit; the divergence is reported to its owner rather than fixed here,
# since that file is his and this table is the one scripts obey.
REFUSED_DESTINATIONS: Dict[str, str] = {
    "192.168.1.52": (
        "the goatyardarchive PRODUCTION CORPUS (Weaviate). No agent traffic, including this "
        "client's. Basis: docs/audits/ENDPOINT_AUDIT_laneA_20260920.md:137 (class D-002) and "
        "pipeline/scripts/copy_test_to_prod.py's PROD_WEAVIATE_URL. Whole host, every port"
    ),
    "192.168.1.169": (
        "NOT endpoint C or D any more. After a power cut on or before 2026-12-06 C and D "
        "moved to 192.168.1.213, reserved there in OPNsense, and .169 now belongs to other "
        "devices on this network (a switch and an unrelated gadget). Basis: Chris's ruling of "
        "2026-12-06, quoted above this table. It must never receive model traffic again -- "
        "whole host, every port, including the two ports C and D used to answer on. If you "
        "reached this refusal from a config, an env var or a saved command line, the address "
        "is stale: the ids C and D survived the move, the address did not"
    ),
}

# The machines a script in this repository may address, each named by its gpu-servers.md id.
# An allow-list, so that a decommissioned machine needs no entry: it stops being named, and
# from that moment nothing here can offer it, suggest it, or reach it.
#
# Keyed by machine because C and D are two ports on ONE host (.213:11434 and .213:11435), so
# a per-port key would have to choose between them, and because the refusals above are
# whole-host. What this therefore does not do is pin a port -- see SCOPE in the docstring.
#
# C and D moved from .169 to .213 on 2026-12-06 (power cut; reserved in OPNsense). The move
# is a one-line edit here because the id is the authority and the address is a detail, which
# is the whole reason call sites are asked to name an id -- see ENDPOINTS_BY_ID below. The
# old address is not merely absent from this table: it is refused by name above, because an
# address that changed hands is a different fact from a machine that retired.
ALLOWED_ENDPOINTS: Dict[str, Tuple[str, ...]] = {
    "192.168.1.213": ("C", "D"),   # C = :11434 (R9700, shared); D = :11435 (Strix Halo iGPU)
    "192.168.1.198": ("B4",),      # B4 = :11434 (LXC 116 on landinator, RX 7900 XT, Vulkan)
    "192.168.1.138": ("G",),       # G = :11434 (one 24 GB card; qwen4-16k:35b-a3b; Goatyard reads only)
}

# The canonical URL per id, for call sites that would rather name an endpoint than type an
# address. Naming an id is the preferred spelling: an id survives a machine move, an address
# does not, and gpu-servers.md's own records key on the id.
ENDPOINTS_BY_ID: Dict[str, str] = {
    "C": "http://192.168.1.213:11434",   # was .169 until 2026-12-06
    "D": "http://192.168.1.213:11435",   # was .169 until 2026-12-06
    "B4": "http://192.168.1.198:11434",
    "G": "http://192.168.1.138:11434",
}

# ---------------------------------------------------------------------------
# The hosted route's table. A fourth table, because its authority is different again: a
# hosted provider is sanctioned by an approval record in this repository, where gpu-servers.md
# is a record of machines on one LAN and has nothing to say about a provider on the internet.
# ---------------------------------------------------------------------------

# host -> (hosted endpoint id, base URL, the approval record that sanctions it).
#
# The ids are deliberately NOT single letters. gpu-servers.md's ids are A..F, and a hosted id
# shaped like one would let "E" and a hosted endpoint be confused in a config hash or a run
# header, where the id is often the only thing recorded. The born-test asserts the two id
# spaces are disjoint.
HOSTED_ENDPOINTS: Dict[str, Tuple[str, str, str]] = {
    "api.anthropic.com": (
        "ANTHROPIC",
        "https://api.anthropic.com/v1",
        "docs/approvals/2026-11-30-anthropic-hosted-arms-laneA2-laneB.md",
    ),
    "openrouter.ai": (
        "OPENROUTER",
        "https://openrouter.ai/api/v1",
        "docs/approvals/2026-11-30-openrouter-hosted-arms-laneA2.md",
    ),
}

HOSTED_BY_ID: Dict[str, str] = dict(
    (spec[0], host) for host, spec in HOSTED_ENDPOINTS.items())

# A key file is one line. Anything larger is a different kind of file -- a .env, a dump, a
# log -- and sending its first 8 KiB as a credential is not a thing to do by accident.
MAX_KEY_FILE_BYTES = 8192

# This file is pipeline/common/endpoint_guard.py, so the repository root is three levels up.
# Used only to resolve the approval record's repo-relative path, never to permit anything.
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_CITATION = (
    "gpu-servers.md marks this endpoint CLOSED: \"No other project, agent, test, or ad hoc "
    "script may send requests to .179 or .188.\""
)

DEFAULT_ENV_VARS: Sequence[str] = ("OLLAMA_HOST", "OLLAMA_BASE_URL")

_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")

# A NAME=value line, the shape of an env file. Narrow on purpose: an uppercase
# identifier of at least three characters, then "=". A multi-line .env is already caught
# by the whitespace rule; this catches the one-line case, which strips to a value with no
# internal whitespace and would otherwise be sent as the credential with the variable
# name still attached to it.
_ENV_ASSIGNMENT = re.compile(r"^[A-Z][A-Z0-9_]{2,}=")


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


class HostedEndpointError(ClosedEndpointError):
    """A hosted provider, refused: not sanctioned, asked for through the LAN door, or not public.

    Subclasses ClosedEndpointError like every other refusal here, for the reason stated on
    that class: existing call sites catch it, and a refusal arriving as a sibling type would
    pass straight through their handlers.
    """


class HostedApprovalError(ClosedEndpointError):
    """The approval record is not named, is not the recorded one, is absent, or is not about
    this host."""


class HostedKeyFileError(ClosedEndpointError):
    """The key file is inside a git working tree, is relative, is absent, or is not shaped
    like a key. Its message names the path and two counts, never a byte of the value."""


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

    if host in HOSTED_ENDPOINTS:
        # Refusal 0. Before resolution, on the name alone -- so the message is about the door
        # and claims no lookup. Reaching the provider is hosted_route()'s business, and that
        # function applies the closed and refused tables itself plus a public-address
        # requirement, so routing a caller there is not a way around any refusal below.
        hosted_id, _base, record = HOSTED_ENDPOINTS[host]
        raise HostedEndpointError(
            "REFUSED: %s is the sanctioned HOSTED endpoint %s, supplied via %s, and this door "
            "never authorizes hosted traffic -- it checks LAN machines against gpu-servers.md. "
            "Nothing was resolved for this refusal. A hosted provider is reached only through "
            "hosted_route(%r, approval=%r, key_file=<an absolute path with no git working tree "
            "above it>), which refuses unless BOTH the approval record and the key file check "
            "out. Allowed LAN endpoints, for comparison: %s. This refusal is not overridable."
            % (host, hosted_id, source, hosted_id, record, _allowed_suggestion()))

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
    # `wanted`, not `key`: in this module `key` names the contents of a key file and may
    # not appear in a raise, which is checked over the parse tree. An endpoint id is not a
    # secret and belongs in these messages -- but a name that means two things cannot be
    # checked mechanically, so the id gets its own name. See the reservation above.
    wanted = (endpoint_id or "").strip().upper()
    if wanted in HOSTED_BY_ID:
        host = HOSTED_BY_ID[wanted]
        raise HostedEndpointError(
            "REFUSED: %s is a HOSTED endpoint id (%s), and this function returns LAN endpoint "
            "URLs for the guard above. Call hosted_route(%r, approval=%r, key_file=...). "
            "Nothing was resolved for this refusal."
            % (wanted, host, wanted, HOSTED_ENDPOINTS[host][2]))
    if wanted not in ENDPOINTS_BY_ID:
        raise MissingEndpointError(
            "REFUSED: %r is not a known endpoint id. Known ids: %s."
            % (endpoint_id, _allowed_suggestion()))
    return assert_endpoint_allowed(
        ENDPOINTS_BY_ID[wanted], source="endpoint id %s" % wanted)


# ---------------------------------------------------------------------------
# The hosted route
# ---------------------------------------------------------------------------

# Checked in this order so that the most specific property is the one reported: 127.0.0.1 is
# both loopback and private, and "is_loopback" is the more useful word in a refusal.
_NON_PUBLIC_ATTRS: Tuple[str, ...] = (
    "is_loopback", "is_link_local", "is_multicast", "is_unspecified", "is_reserved",
    "is_private",
)


def _hosted_suggestion() -> str:
    """The sanctioned hosted endpoints, by id. Composed from the table, never written out."""
    return ", ".join("%s = %s" % (spec[0], host)
                     for host, spec in sorted(HOSTED_ENDPOINTS.items()))


def _git_working_tree_above(path: str) -> Optional[str]:
    """The nearest directory at or above `path`'s own that holds a `.git` entry, else None.

    `.git` is a directory in an ordinary clone and a FILE in a linked worktree, so this tests
    for existence rather than for a directory: a key file inside a worktree is as publishable
    as one inside a clone. Walking beats a table of known checkout roots, which would be
    wrong the day someone clones somewhere new -- and "outside every repo" is a property of
    the path, not a list of paths.
    """
    d = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _non_public_addresses(addrs: Sequence[str]) -> List[Tuple[str, str]]:
    """Every address in `addrs` that is not a public one, with the property that disqualified
    it. Empty means every address is public."""
    bad: List[Tuple[str, str]] = []
    for a in addrs:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            bad.append((a, "not an IP address at all"))
            continue
        for attr in _NON_PUBLIC_ATTRS:
            if getattr(ip, attr, False):
                bad.append((a, attr))
                break
    return bad


def _path_label(path: str) -> str:
    """How a key file is named in a message: its filename and how deep it sits. Never its path.

    Chris's ruling, 2026-11-30: "Key-file refusals: adopt your fix. Name the basename and the
    parent directory's depth, not the full path."

    The reason is a collision between two correct things. A refusal has to tell an operator
    which file is wrong, or it is not actionable. And the ruling standing before this one says
    the key's path goes in no file. Those only conflict because a refusal reaches a file so
    easily -- this project redirects command output to logs as a matter of course, so any run
    that logs stderr around a failing hosted call was writing the key's location into a log.
    The filename plus a depth is enough to identify the file to whoever chose the path, and
    tells a reader who did not choose it nothing about where keys live on this machine.

    The depth is of the file itself, counted in directories below the filesystem root and
    excluding a Windows drive letter, so it is a property of the path's shape and not of this
    machine's directory names.
    """
    # `given`, not `text`: in this module `text` names the contents of a file (see the
    # reservation above). What this holds is a path, so nothing was at risk -- but the
    # born-test's binder rule caught it, and the rule is only worth having if the third
    # function to want the name renames too rather than being exempted.
    given = (path or "").strip()
    if not given:
        return "<no path named>"
    norm = os.path.abspath(given).replace("\\", "/")
    name = os.path.basename(norm) or "<no filename>"
    parts = [p for p in norm.split("/") if p and not p.endswith(":")]
    return "%s (at depth %d; its directory is withheld)" % (name, max(len(parts) - 1, 0))


def _levels_between(ancestor: str, path: str) -> int:
    """How many directory levels separate `path`'s own directory from `ancestor`.

    Reported instead of a git working tree's root path, for the same reason as _path_label:
    "two levels above it" tells the operator what they need in order to move the file, and
    names neither the checkout nor the key's location.
    """
    a = os.path.abspath(ancestor).replace("\\", "/").rstrip("/")
    d = os.path.dirname(os.path.abspath(path).replace("\\", "/"))
    if not d.startswith(a):
        return -1
    return len([c for c in d[len(a):].split("/") if c])


def _read_key_file(key_file: str, host: str) -> str:
    """The key for `host`, read from disk NOW. Raises HostedKeyFileError, never logs a key.

    Every refusal below names the file through _path_label -- its basename and its depth,
    never its directory -- and, where it is the point, a byte count or a line count. Those are
    measurements of the file. The value is returned to the caller and goes nowhere else: not
    into an exception, not into a repr, not into a return value anyone but the caller sees.
    """
    path = (key_file or "").strip()
    if not path:
        raise HostedKeyFileError(
            "REFUSED: no key file was named for the hosted endpoint %s. The hosted route needs "
            "an absolute path to a file holding the key, outside every git working tree. There "
            "is no environment-variable fallback on purpose: a key picked up from the "
            "environment is a key nobody chose for this run." % (host,))
    if not os.path.isabs(path):
        raise HostedKeyFileError(
            "REFUSED: the key file named for %s is a relative path (%s). It would be read "
            "against whatever directory the process happens to be in, which is not a location "
            "anyone chose, and the outside-every-repo check would be measuring the wrong file. "
            "Pass an absolute path." % (host, _path_label(path)))
    repo = _git_working_tree_above(path)
    if repo is not None:
        # The tree's root is reported as a DISTANCE, not a path, for the same reason the key
        # file is: naming the checkout plus "the key is inside it" locates the key.
        raise HostedKeyFileError(
            "REFUSED: the key file %s is inside a git working tree, whose root is %d directory "
            "level(s) above it, and a hosted key must live outside every repository. A key "
            "under a checkout is one `git add .` from being published, and this repository is "
            "public. Move it somewhere no checkout contains. This refusal is not overridable."
            % (_path_label(path), _levels_between(repo, path)))
    if not os.path.exists(path):
        raise HostedKeyFileError(
            "REFUSED: the key file %s for %s does not exist. Nothing is substituted for a "
            "missing key: a run that cannot authenticate must stop here rather than at the "
            "provider, where the failure reads as a provider problem."
            % (_path_label(path), host))
    if not os.path.isfile(path):
        raise HostedKeyFileError(
            "REFUSED: the key file %s for %s is not a regular file."
            % (_path_label(path), host))
    size = os.path.getsize(path)
    if size == 0:
        raise HostedKeyFileError(
            "REFUSED: the key file %s for %s is 0 bytes. An empty key file is a refusal, not "
            "an empty credential: sending one would reach the provider as an anonymous "
            "request and fail there instead of here." % (_path_label(path), host))
    if size > MAX_KEY_FILE_BYTES:
        raise HostedKeyFileError(
            "REFUSED: the key file %s for %s is %d bytes, over the %d-byte cap. A key file is "
            "one line; this is some other kind of file -- a .env, a dump, a log -- and its "
            "first kilobytes are not a credential."
            % (_path_label(path), host, size, MAX_KEY_FILE_BYTES))
    try:
        with io.open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, UnicodeDecodeError) as e:
        raise HostedKeyFileError(
            "REFUSED: the key file %s for %s could not be read as UTF-8 text (%s). Only the "
            "exception type is reported, because anything else here would be the file's "
            "contents." % (_path_label(path), host, type(e).__name__)) from None
    key = raw.strip()
    if not key:
        raise HostedKeyFileError(
            "REFUSED: the key file %s for %s holds %d bytes of whitespace and no key."
            % (_path_label(path), host, size))
    # Counted BEFORE the raise, not inside it. The born-test asserts structurally that no
    # raise in this module references `key` or `raw`, which is the only way "never logged"
    # can be checked rather than argued; a `key.count(...)` inside a message would fire on it.
    lines = key.count("\n") + 1
    if any(ch.isspace() for ch in key):
        raise HostedKeyFileError(
            "REFUSED: the key file %s for %s has whitespace inside its value, across %d "
            "line(s), so it is not a bare key -- a multi-line dump cannot be sent as a "
            "credential. Put only the key in the file. The value is not shown here and is not "
            "shown anywhere." % (_path_label(path), host, lines))
    if _ENV_ASSIGNMENT.match(key):
        raise HostedKeyFileError(
            "REFUSED: the key file %s for %s holds a NAME=value line rather than a bare key, "
            "so sending it would send the variable name along with the credential. Put only "
            "the value in the file. The pattern is %r -- an uppercase identifier followed by "
            "'=' -- and it is narrow because it has to be: a legitimate key that happened to "
            "begin that way would be refused here too, and the fix would be the same, a file "
            "holding the key and nothing else."
            % (_path_label(path), host, _ENV_ASSIGNMENT.pattern))
    return key


def _assert_approval_record(host: str, hosted_id: str, record: str,
                            named: Optional[str]) -> str:
    """Check the caller named the recorded approval record and that the record is about `host`.

    Returns the repo-relative path. The caller's argument is not the authority -- the table
    is -- so a mismatch is a refusal rather than a widening: naming the record is the caller
    stating which sanction it is relying on, which is a thing a reviewer can check against
    the table and the record itself.
    """
    given = (named or "").strip().replace("\\", "/").lstrip("./")
    if not given:
        raise HostedApprovalError(
            "REFUSED: the hosted endpoint %s (%s) is sanctioned by an approval record, and no "
            "record was named. Pass approval=%r. Refused by default means refused until the "
            "caller says, in the call, which recorded approval it is acting under."
            % (hosted_id, host, record))
    if given != record:
        raise HostedApprovalError(
            "REFUSED: %s (%s) is sanctioned by %s, and the call named %r instead. The "
            "approval path is recorded in HOSTED_ENDPOINTS, so a caller cannot sanction a "
            "provider by naming a file it wrote: changing which record applies is an edit to "
            "that table, which is reviewable in one place."
            % (hosted_id, host, record, given))
    abs_path = os.path.join(_REPO_ROOT, *record.split("/"))
    if not os.path.isfile(abs_path):
        raise HostedApprovalError(
            "REFUSED: the approval record %s for %s is not in this repository (looked at %s). "
            "The route stays refused until the record exists: that file IS the sanction, and "
            "a table entry pointing at nothing sanctions nothing."
            % (record, hosted_id, abs_path))
    try:
        with io.open(abs_path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as e:
        raise HostedApprovalError(
            "REFUSED: the approval record %s could not be read (%s)."
            % (record, type(e).__name__)) from None
    if not text.strip():
        raise HostedApprovalError(
            "REFUSED: the approval record %s for %s is empty. An empty file is not an "
            "approval." % (record, hosted_id))
    if host not in text:
        raise HostedApprovalError(
            "REFUSED: the approval record %s does not name %s anywhere in its text, so it is "
            "not a record about this destination. An approval is named by what it describes; "
            "a record that does not mention the host it is said to sanction is either the "
            "wrong record or a record whose subject changed." % (record, host))
    return record


class HostedRoute:
    """A sanctioned hosted endpoint. Holds no key, on purpose.

    There is no key attribute at all and `__slots__` makes that structural: an object holding
    a credential leaks it through repr, `vars()`, a pickle, a traceback frame dump and a
    debugger, and none of those is a place a key belongs. `read_key()` reads the file and
    re-runs every key-file check each time it is called, so a key file that was moved,
    emptied or dropped into a checkout between routing and use fails loud at the point of
    use rather than returning a stale value.

    What belongs in a run header is `endpoint_id` and `approval`. `key_file` is not a secret
    but it is a local filesystem detail, and a header is a thing that gets committed.
    """

    __slots__ = ("endpoint_id", "host", "base_url", "approval", "key_file")

    def __init__(self, endpoint_id: str, host: str, base_url: str, approval: str,
                 key_file: str) -> None:
        self.endpoint_id = endpoint_id
        self.host = host
        self.base_url = base_url
        self.approval = approval
        self.key_file = key_file

    def read_key(self) -> str:
        """The key, read from the file now. Raises HostedKeyFileError if it no longer checks out."""
        return _read_key_file(self.key_file, self.host)

    def __repr__(self) -> str:
        # key_file goes through _path_label here, not just in the refusals. A repr is the
        # likelier of the two to reach a file, because nobody writes one on purpose: it
        # arrives via a log line, a traceback frame, a pytest assertion dump. The attribute
        # still holds the real path, because read_key needs it; what is redacted is the
        # rendering, which is the part that gets written down by accident.
        return ("HostedRoute(endpoint_id=%r, host=%r, base_url=%r, approval=%r, "
                "key_file=%s, key=<not stored; read_key() reads the file>)"
                % (self.endpoint_id, self.host, self.base_url, self.approval,
                   _path_label(self.key_file)))

    __str__ = __repr__


def hosted_route(endpoint: str, *, approval: Optional[str] = None,
                 key_file: Optional[str] = None,
                 purpose: str = "this script") -> HostedRoute:
    """A sanctioned hosted provider, or an exception. Refused by default.

    `endpoint` is a hosted id (preferred), a host, or a URL whose host is a sanctioned one.

    THE ORDER, AND WHY. The destination is checked first -- resolution, the closed pair, the
    production corpus, then the public-address requirement -- and only then the approval
    record and the key file. A route that is going to be refused must not cause a key to be
    read off disk on the way to the refusal.

    The key file IS read here, and the value discarded, so that a route which cannot produce
    a key fails at routing time rather than at the first request, where the failure would
    read as the provider's. The returned object stores no key; call `read_key()` for it.
    """
    given = (endpoint or "").strip()
    if not given:
        raise MissingEndpointError(
            "REFUSED: no hosted endpoint named for %s, and there is no default. Sanctioned "
            "hosted endpoints: %s." % (purpose, _hosted_suggestion()))

    host = HOSTED_BY_ID.get(given.upper(), "")
    if not host:
        host = host_ip(given) or given
    if host not in HOSTED_ENDPOINTS:
        raise HostedEndpointError(
            "REFUSED: %r is not a sanctioned hosted endpoint (parsed as %r), supplied for %s. "
            "Nothing was resolved for this refusal. This is an allow-list: a provider that is "
            "not named cannot be addressed through this route, whether it is new, cheaper or "
            "someone's favourite. Sanctioned hosted endpoints: %s. Adding one is an edit to "
            "HOSTED_ENDPOINTS in pipeline/common/endpoint_guard.py plus an approval record a "
            "human writes." % (given, host, purpose, _hosted_suggestion()))

    hosted_id, base_url, record = HOSTED_ENDPOINTS[host]

    how, addrs = addresses_for(host)
    phrase = _how_phrase(host, how, addrs)

    for a in addrs:
        if a in CLOSED_ENDPOINTS:
            raise ClosedEndpointError(
                "REFUSED: the hosted name %s = %s resolved onto endpoint %s = %s -- %s. %s "
                "The hosted door does not open the closed pair: a hosted name is only a name, "
                "and this one answered with closed hardware. This refusal is not overridable."
                % (host, hosted_id, CLOSED_ENDPOINTS[a], a, phrase, _CITATION))

    for a in addrs:
        if a in REFUSED_DESTINATIONS:
            raise RefusedDestinationError(
                "REFUSED: the hosted name %s resolved onto %s, which is %s -- %s. This refusal "
                "is not overridable." % (host, a, REFUSED_DESTINATIONS[a], phrase))

    bad = _non_public_addresses(addrs)
    if bad:
        raise HostedEndpointError(
            "REFUSED: the hosted endpoint %s (%s) must resolve to public addresses only, and "
            "%s -- %s. A hosted provider on a private, loopback or link-local address is not "
            "the provider: it is something on this network answering for it, and that is how "
            "a hosted route would become a way to reach closed hardware. This requirement "
            "does not depend on the refusal tables being complete. Not overridable."
            % (hosted_id, host,
               ", ".join("%s is %s" % (a, why) for a, why in bad), phrase))

    _assert_approval_record(host, hosted_id, record, approval)

    _read_key_file(key_file or "", host)

    return HostedRoute(hosted_id, host, base_url, record,
                       os.path.abspath((key_file or "").strip()))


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

    Those call sites cannot accept a host:port pair -- "192.168.1.213:11435" would build
    "http://192.168.1.213:11435:11434", a malformed URL that fails confusingly at connect
    time. So a port here is refused with an explanation rather than silently stripped:
    stripping it would send the run to :11434 on a machine where the operator asked for a
    different port, and the artifacts would record a host that was never chosen.

    Note this means such call sites can only reach port 11434, which excludes endpoint D
    (192.168.1.213:11435) while still permitting C on the same machine. Widening them is a
    change to the URL construction in the consumer tree and is deliberately not done here.
    """
    value = resolve_ollama_host(explicit, env_vars=env_vars, purpose=purpose)
    head = value.split("/", 1)[0]
    if "://" in value or head.count(":") == 1:
        raise EndpointError(
            "%s builds its own URL as http://<host>:11434/..., so it needs a bare host, not "
            "%r. Pass just the address (e.g. 192.168.1.213). A host:port or URL form cannot "
            "be used here; note this also means this call site cannot reach endpoint D on "
            "port 11435." % (purpose, value))
    return value


__all__ = [
    "ALLOWED_ENDPOINTS",
    "CLOSED_ENDPOINTS",
    "DEFAULT_ENV_VARS",
    "ENDPOINTS_BY_ID",
    "HOSTED_BY_ID",
    "HOSTED_ENDPOINTS",
    "MAX_KEY_FILE_BYTES",
    "REFUSED_DESTINATIONS",
    "RESERVED",
    "ClosedEndpointError",
    "EndpointError",
    "EndpointMissing",
    "EndpointRefused",
    "HostedApprovalError",
    "HostedEndpointError",
    "HostedKeyFileError",
    "HostedRoute",
    "MissingEndpointError",
    "RefusedDestinationError",
    "UnassignedEndpointError",
    "UnresolvableEndpointError",
    "addresses_for",
    "assert_endpoint_allowed",
    "endpoint_for_id",
    "host_ip",
    "hosted_route",
    "resolve_host",
    "resolve_ollama_bare_host",
    "resolve_ollama_base_url",
    "resolve_ollama_host",
    "set_resolver",
]
