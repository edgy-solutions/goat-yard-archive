# -*- coding: utf-8 -*-
"""Born-test: the BAML transport must not name an endpoint the Python guard would refuse.

Why this file exists, and why it is NOT a check inside test_endpoint_guard.py.

`pipeline/common/endpoint_guard.py` guards what PYTHON call sites send. It cannot see
`baml_src/main.baml`, because BAML clients carry their own `base_url`, and the generated
`baml_client/` bundle inlines the whole of `baml_src` as string literals. Until 2026-11-28
two live clients in `main.baml` hardcoded endpoint F, with endpoint E beside them in a
commented alternate. Every BAML call therefore went to a closed production endpoint with
the guard having no opinion about it at all. The guard was never bypassed; it was never in
the path.

That is the mirror of the lane-guard defect. There, absence from a denylist was evidence of
nothing. Here, the guard's PRESENCE was evidence of nothing about a whole second transport.

Kept as its own module, deliberately, for two reasons:
  1. It is a different predicate. test_endpoint_guard.py asserts the behaviour of a
     function. This asserts a property of FILES ON DISK, one of them generated and read by
     nobody.
  2. Lane B and Lane A2 are currently measuring their trees against test_endpoint_guard.py's
     check count of 19. Adding a 20th check there would move a number two other lanes are
     comparing against, mid-collapse. A new file leaves that count alone.

The sets are DERIVED from the guard's own tables, never transcribed, so this test cannot
drift from the guard. And note which property is binding: the guard is an ALLOW-LIST, so
the real assertion is not "these two addresses are absent" -- absence from a two-entry
denylist is evidence of nothing -- but "every address named here is one the guard allows".
That form also catches a retired address such as .100, which sits in no denylist anywhere.

The detector proves itself live before anything passes: a grep for a literal that is absent
everywhere passes on nothing, so the search is first run against a file known to contain
the literals (the guard's own table).

No network, no model, and baml_client is read as TEXT and counted -- never imported.
"""
from __future__ import unicode_literals

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))

# Same import style as test_endpoint_guard.py:44-46 -- the module by name from its own
# directory, NOT `from pipeline.common...`, because pipeline/__init__.py imports
# dagster_slack and this property has nothing to do with Dagster being installed.
sys.path.insert(0, HERE)

import endpoint_guard as G  # noqa: E402

# Explicitly-named refused addresses, for clear messages and for the liveness check. A
# retired address such as .100 is deliberately NOT here: the guard refuses it by omission
# from ALLOWED_ENDPOINTS, and inventing a denylist row for it here would recreate exactly
# the false-assurance shape this collapse is removing.
REFUSED = tuple(sorted(set(G.CLOSED_ENDPOINTS) | set(G.REFUSED_DESTINATIONS)))
ALLOWED_ADDRS = frozenset(G.ALLOWED_ENDPOINTS)

# The trees this property covers. baml_client is GENERATED and included on purpose: it is
# precisely where a stale address survives a source fix that was never followed by a
# regeneration.
TREES = ("baml_src", "baml_client")

# A file known to contain the refused literals, used only to prove the search works.
LIVENESS_FILE = os.path.join("pipeline", "common", "endpoint_guard.py")

PRIVATE_RE = re.compile(r"192\.168\.\d{1,3}\.\d{1,3}")
# Non-greedy, and (?<![\d.]) so the capture starts at the FIRST octet. With a greedy
# [^"]* the group began inside the address and the check reported 2.168.1.169 for
# 192.168.1.169 -- right about whether, wrong about which, and the wrong one is not a
# host in the register. The trailing [^"]* is dropped: it constrained nothing.
BASE_URL_IP_RE = re.compile(
    r'^\s*base_url\s+"[^"]*?(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})', re.M)
# (?<!:) so that the `//` in `http://` is not mistaken for a comment. See _strip_comments.
COMMENT_RE = re.compile(r"(?<!:)//[^\n]*")

_results = []


def _check(ok, label, detail=""):
    _results.append((bool(ok), label, detail))
    print("  %s  %-56s %s" % ("ok " if ok else "FAIL", label, detail))


def _files(tree):
    root = os.path.join(REPO, tree)
    if not os.path.isdir(root):
        return []
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__")]
        for fn in filenames:
            if fn.endswith((".py", ".baml", ".json", ".ts", ".rb", ".go")):
                out.append(os.path.join(dirpath, fn))
    return sorted(out)


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except (IOError, OSError):
        return ""


def _strip_comments(src):
    """Remove BAML line comments WITHOUT eating a URL scheme.

    The negative lookbehind is the whole point. `re.sub(r"//[^\n]*", "", src)` truncates
    `base_url "http://192.168.1.169:11434/v1"` to `base_url "http:` -- so the check that
    searches for a hardcoded base_url could never match one, and it passed green over
    exactly the thing it was written to find. A `//` preceded by a colon is a scheme.
    """
    return COMMENT_RE.sub("", src)


def t_the_detector_is_live_before_anything_passes():
    """A grep for an absent literal passes on nothing. Prove the search finds them."""
    path = os.path.join(REPO, LIVENESS_FILE)
    if not os.path.exists(path):
        raise AssertionError(
            "liveness file %s is missing, so this suite cannot prove its own search works "
            "and must not report a pass" % LIVENESS_FILE)
    text = _read(path)
    missing = sorted(a for a in REFUSED if text.count(a) == 0)
    if missing:
        raise AssertionError(
            "the search found 0 occurrences of %s in %s, which is supposed to name every "
            "refused address. The detector cannot be trusted to find them elsewhere."
            % (", ".join(missing), LIVENESS_FILE))
    if not PRIVATE_RE.search(text):
        raise AssertionError(
            "the private-address regex matched nothing in %s" % LIVENESS_FILE)
    return "all %d refused addresses and the regex found in %s" % (
        len(REFUSED), LIVENESS_FILE.replace(os.sep, "/"))


def t_the_sets_are_not_empty_and_come_from_the_guard():
    if not REFUSED:
        raise AssertionError(
            "the refused set derived from the guard is EMPTY, so every assertion below "
            "would pass vacuously")
    if not ALLOWED_ADDRS:
        raise AssertionError(
            "ALLOWED_ENDPOINTS is empty, so the allow-list check would refuse everything "
            "and tell us nothing")
    for name in ("CLOSED_ENDPOINTS", "REFUSED_DESTINATIONS", "ALLOWED_ENDPOINTS"):
        if not getattr(G, name):
            raise AssertionError("%s is empty in the guard" % name)
    overlap = sorted(set(REFUSED) & ALLOWED_ADDRS)
    if overlap:
        raise AssertionError(
            "the guard both allows and refuses %s" % ", ".join(overlap))
    return "%d refused, %d allowed, disjoint, all derived from the guard" % (
        len(REFUSED), len(ALLOWED_ADDRS))


def t_no_refused_address_appears_in_baml_source_or_the_generated_bundle():
    hits = []
    scanned = 0
    for tree in TREES:
        for path in _files(tree):
            scanned += 1
            text = _read(path)
            for addr in REFUSED:
                n = text.count(addr)
                if n:
                    hits.append((os.path.relpath(path, REPO).replace(os.sep, "/"),
                                 addr, n))
    if hits:
        lines = "\n".join("    %s names %s (%d time(s))" % h for h in hits)
        raise AssertionError(
            "a refused address is named in the BAML transport, which the Python endpoint "
            "guard cannot see:\n%s\n  Fix it in baml_src/ and then run `baml-cli generate`; "
            "fixing only the source leaves the inlined copy live." % lines)
    return "%d files across %s scanned, 0 of %d refused addresses present" % (
        scanned, "+".join(TREES), len(REFUSED))


def t_every_private_address_named_is_an_allowed_endpoint():
    """The binding property, and it needs no denylist at all.

    The guard is an allow-list: membership is necessary AND sufficient. The matching
    property for the BAML transport is therefore "every address that appears is one the
    guard would allow", which catches a retired address such as .100 that is in no denylist
    anywhere, and an address nobody has thought of yet.
    """
    seen = {}
    for tree in TREES:
        for path in _files(tree):
            for m in PRIVATE_RE.finditer(_read(path)):
                seen.setdefault(m.group(0), set()).add(
                    os.path.relpath(path, REPO).replace(os.sep, "/"))
    bad = sorted(a for a in seen if a not in ALLOWED_ADDRS)
    if bad:
        lines = "\n".join("    %s in %s" % (a, ", ".join(sorted(seen[a]))) for a in bad)
        raise AssertionError(
            "the BAML transport names %d address(es) that are not allowed endpoints:\n%s\n"
            "  Allowed: %s" % (len(bad), lines, ", ".join(sorted(ALLOWED_ADDRS))))
    return "%d private address(es) named across %s, all allowed" % (
        len(seen), "+".join(TREES))


def t_no_live_base_url_names_an_ip_literal():
    """Broader than the refused set: a base_url should name no IP literal at all.

    An ALLOWED endpoint hardcoded here would be just as unguarded as a closed one -- simply
    unguarded and currently harmless. The property is that the BAML transport takes its
    endpoint from the environment, not from a literal.
    """
    # Prove this check can SEE a failure before it is allowed to report a pass. It once
    # could not: the comment stripper ate `http://` and the check passed over a hardcoded
    # endpoint. A gate that cannot see the failure is not a gate.
    probe = 'client<llm> Probe {\n  options {\n    base_url "http://10.1.2.3:11434/v1"\n'
    hit = BASE_URL_IP_RE.search(_strip_comments(probe))
    if not hit:
        raise AssertionError(
            "this check cannot find a hardcoded base_url even in a synthetic probe, so a "
            "pass from it would mean nothing. Most likely the comment stripper is eating "
            "the URL scheme.")
    # Assert the REPORTED address, not merely that something matched. A greedy [^"]* made
    # this check report 2.168.1.169 for 192.168.1.169: it found the offender and named a
    # host that does not exist. "Did it match" is satisfied by a wrong capture; only
    # comparing the captured string to the known answer is not.
    if hit.group(1) != "10.1.2.3":
        raise AssertionError(
            "this check captured %r from a probe whose address is 10.1.2.3, so its "
            "offender list would name the wrong host" % (hit.group(1),))
    if BASE_URL_IP_RE.search(_strip_comments('    // base_url "http://10.1.2.3:11434/v1"\n')):
        raise AssertionError(
            "this check fires on a COMMENTED base_url, so it would report a send that "
            "cannot happen")

    offenders = []
    for path in _files("baml_src"):
        src = _strip_comments(_read(path))  # a comment is not a send
        for m in BASE_URL_IP_RE.finditer(src):
            offenders.append((os.path.relpath(path, REPO).replace(os.sep, "/"),
                              m.group(1)))
    if offenders:
        raise AssertionError(
            "a live base_url names an IP literal instead of reading the environment: %s"
            % ", ".join("%s -> %s" % o for o in offenders))
    checked = len(_files("baml_src"))
    return "%d baml_src file(s) checked, no live base_url names an IP literal" % checked


def t_source_and_generated_bundle_agree_on_endpoints():
    """The regeneration gate.

    This is the exact state the repo sits in whenever someone edits main.baml and does not
    run `baml-cli generate`: the source is clean and the inlined copy still sends.
    """
    def addrs(tree):
        found = set()
        for path in _files(tree):
            found.update(m.group(0) for m in PRIVATE_RE.finditer(_read(path)))
        return found

    src, gen = addrs("baml_src"), addrs("baml_client")
    only_generated = sorted(gen - src)
    if only_generated:
        raise AssertionError(
            "baml_client/ names %s, which baml_src/ does not. The bundle is stale with "
            "respect to its source: run `baml-cli generate`."
            % ", ".join(only_generated))
    return "baml_src names %d private address(es), baml_client %d, generated carries " \
           "nothing extra" % (len(src), len(gen))


CHECKS = (
    t_the_detector_is_live_before_anything_passes,
    t_the_sets_are_not_empty_and_come_from_the_guard,
    t_no_refused_address_appears_in_baml_source_or_the_generated_bundle,
    t_every_private_address_named_is_an_allowed_endpoint,
    t_no_live_base_url_names_an_ip_literal,
    t_source_and_generated_bundle_agree_on_endpoints,
)


def main():
    print("test_baml_endpoints.py -- the BAML transport the Python guard cannot see")
    print("repo:    %s" % REPO)
    print("refused: %s   (derived)" % ", ".join(REFUSED))
    print("allowed: %s   (derived)" % ", ".join(sorted(ALLOWED_ADDRS)))
    print("")
    registered = len(CHECKS)
    for fn in CHECKS:
        try:
            _check(True, fn.__name__, fn() or "")
        except AssertionError as exc:
            _check(False, fn.__name__, str(exc))
        except Exception as exc:  # a broken check is a failure, never a skip
            _check(False, fn.__name__,
                   "check itself raised %s: %s" % (type(exc).__name__, exc))
    recorded = len(_results)
    failed = [r for r in _results if not r[0]]
    print("")
    print("%d checks registered, %d recorded, %d failing"
          % (registered, recorded, len(failed)))
    if recorded != registered:
        print("MISMATCH: a check neither passed nor failed; treat this run as void")
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
