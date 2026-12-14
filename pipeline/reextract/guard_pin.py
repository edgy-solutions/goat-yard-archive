# -*- coding: utf-8 -*-
"""Load Lane A1's endpoint guard BY PINNED BYTES, as Chris's ruling of 2026-12-06 directs.

THE RULING (recorded word for word in
dr-voluminous/reextract_vol1/audits/RULING_endpoint_20261206_919b41cea2b62bbb.json):

    "How to adopt it: do not merge and do not edit the guard. Load A1's guard file from a
    clean checkout of main at a817c76, and check its exact bytes against a fixed sha256
    written in your lock before importing it, as Lane A2 does. Your own older copy of the
    guard is retired from use. If your branch's copy allows .169, it must not be the one
    your runs load."

So this module exists to make the LAST sentence impossible rather than merely discouraged.
Three things had to be true at once and none of them implies the others:

  1. the bytes are the ones the ruling names        -> sha256 against GUARD_SHA256
  2. the module that answers is the pinned one      -> __file__ under the pinned checkout
  3. it BEHAVES as the ruling says                  -> .169 refused, .213 allowed, C -> .213

(1) alone is the trap this lane has walked into before: a digest cannot audit its own read,
and schema validity is not behaviour.  A file can hash correctly and still not be what
answers `require_endpoint` if the branch copy was imported first under the same name, which
is why (2) exists; and a module can import cleanly and still allow a refused address, which
is why (3) exists and is checked by CALLING the guard, not by reading its tables.

WHY NOT MERGE.  `apparatus-next` created its own pipeline/common/endpoint_guard.py in
bf4c09f, so a817c76 edits main's copy of a file this branch independently created: add/add
over ~600 divergent lines, inside 275+ commits of divergence.  Resolving that means choosing
the content of Lane A's file, which is not Lane B's to choose.  Pinning sidesteps the whole
question: the bytes that run are A1's bytes at a named commit, and no merge resolution is
authored by anyone.

WHY THE BRANCH COPY IS DANGEROUS AND NOT MERELY STALE.  Measured by executing it: the copy
at pipeline/common/endpoint_guard.py on this branch ALLOWS 192.168.1.169 and REFUSES
192.168.1.213 as unassigned -- the exact inverse of the ruling.  .169 is now a network
switch.  A guard that allows traffic to a switch is worse than no guard, because it answers
the question with the wrong answer instead of declining to answer.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import os
import sys

# ---------------------------------------------------------------------------------------
# THE PIN.  These three constants are the ruling's content; changing one is changing which
# bytes this lane trusts, and nothing in this file may compute them from the filesystem.
# ---------------------------------------------------------------------------------------
GUARD_TREE = "a817c763c79dbf66ecde047067defcf229c20c81"
GUARD_REL = "pipeline/common/endpoint_guard.py"
GUARD_SHA256 = "8316a81808c3b0f86d03ccdaeca355c083e771d41e3f40d69281abd9169724d1"
GUARD_BYTES = 59603

# The clean checkout of main at GUARD_TREE.  A detached worktree, so it cannot drift with a
# branch: `git worktree add --detach <path> a817c76`.  Overridable only to relocate the
# checkout, never to point at a different tree -- the sha256 is what actually decides.
DEFAULT_CHECKOUT = "C:/Users/cnogr/git/gya-guard-a817c76"
CHECKOUT_ENV = "LANEB_GUARD_CHECKOUT"

# The copy this ruling retires.  Named so the refusal can say which file it is refusing.
# DERIVED from this module's own location (roots candidate R2, 2026-12-13), never written as a
# path: it is `pipeline/common/endpoint_guard.py` in the SAME tree as this file.  The laptop's
# literal `C:/Users/.../goatyard-laneB/...` named that same file on the laptop, but on Linux
# `os.path.abspath` of it became `<cwd>/C:/Users/...`, which equals no module's `__file__` -- so
# assert_retired_copy_not_loaded() compared against nothing and passed while the copy WAS loaded.
RETIRED_COPY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "common", "endpoint_guard.py")

MODULE_NAME = "laneB_pinned_endpoint_guard"

# What the guard must DO, not what it must contain.  Checked by calling it.
MUST_REFUSE = ("http://192.168.1.169:11434", "http://192.168.1.169:11435")
MUST_ALLOW = ("http://192.168.1.213:11434", "http://192.168.1.213:11435")
MUST_RESOLVE = {"C": "http://192.168.1.213:11434", "D": "http://192.168.1.213:11435"}


class GuardPinError(RuntimeError):
    """The pinned guard could not be established. Never downgraded to a warning."""


def checkout_dir() -> str:
    return os.environ.get(CHECKOUT_ENV) or DEFAULT_CHECKOUT


def guard_path() -> str:
    return os.path.join(checkout_dir(), *GUARD_REL.split("/"))


def read_pinned_bytes() -> bytes:
    """Read the pinned file and refuse unless its bytes are the ones the ruling names."""
    p = guard_path()
    if not os.path.isfile(p):
        raise GuardPinError(
            "the pinned guard is not present at %s.\n"
            "The ruling of 2026-12-06 requires loading it from a CLEAN CHECKOUT of main at "
            "%s. Create one with:\n"
            "    git -C <shared checkout> worktree add --detach %s %s\n"
            "or set %s to an existing one. This lane does not fall back to its own copy: the "
            "branch copy allows 192.168.1.169, which is now a network switch."
            % (p, GUARD_TREE[:7], DEFAULT_CHECKOUT, GUARD_TREE[:7], CHECKOUT_ENV))
    with io.open(p, "rb") as f:
        raw = f.read()
    got = hashlib.sha256(raw).hexdigest()
    if got != GUARD_SHA256 or len(raw) != GUARD_BYTES:
        raise GuardPinError(
            "the pinned guard's bytes are NOT the ones the ruling names.\n"
            "  path     %s\n"
            "  expected sha256 %s (%d bytes)\n"
            "  found    sha256 %s (%d bytes)\n"
            "Nothing is imported. Either the checkout is not at %s, or the file was edited -- "
            "and the ruling says do not edit the guard."
            % (p, GUARD_SHA256, GUARD_BYTES, got, len(raw), GUARD_TREE[:7]))
    return raw


def _assert_behaviour(mod) -> None:
    """Call the guard. Byte identity is not behaviour, and the ruling is about behaviour."""
    for url in MUST_REFUSE:
        try:
            mod.assert_endpoint_allowed(url, source="guard_pin self-check")
        except Exception:
            pass
        else:
            raise GuardPinError(
                "the loaded guard ALLOWED %s, which the ruling refuses permanently (.169 is a "
                "network switch). The bytes hashed correctly, so this is a behaviour failure, "
                "not a pin failure -- refusing to hand this module to a run." % url)
    for url in MUST_ALLOW:
        try:
            mod.assert_endpoint_allowed(url, source="guard_pin self-check")
        except Exception as exc:
            raise GuardPinError(
                "the loaded guard REFUSED %s, which the ruling assigns to C/D: %s: %s"
                % (url, type(exc).__name__, exc))
    for letter, want in MUST_RESOLVE.items():
        got = mod.endpoint_for_id(letter)
        if got != want:
            raise GuardPinError(
                "the loaded guard resolves %r to %r, not %r" % (letter, got, want))


def load_pinned_guard(force: bool = False):
    """Return Lane A1's guard module, loaded from the pinned bytes and behaviour-checked.

    Idempotent: the module is cached under MODULE_NAME, and a cached module is re-checked
    for provenance (2) every call, because sys.modules is mutable by anything in the process.
    """
    cached = sys.modules.get(MODULE_NAME)
    if cached is not None and not force:
        _assert_provenance(cached)
        return cached

    raw = read_pinned_bytes()
    p = guard_path()
    spec = importlib.util.spec_from_file_location(MODULE_NAME, p)
    if spec is None or spec.loader is None:
        raise GuardPinError("could not build an import spec for %s" % p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(MODULE_NAME, None)
        raise
    # the digest proved the bytes; these two prove the module and the behaviour
    _assert_provenance(mod)
    _assert_behaviour(mod)
    assert len(raw) == GUARD_BYTES  # the read that was hashed is the file that was imported
    return mod


def _assert_provenance(mod) -> None:
    """The module that answers must be the pinned file, not the retired branch copy."""
    f = os.path.abspath(getattr(mod, "__file__", "") or "")
    want = os.path.abspath(guard_path())
    if f != want:
        raise GuardPinError(
            "the module registered as %r is loaded from %s, not from the pinned %s. A correct "
            "hash of the pinned file says nothing about which module answers a call."
            % (MODULE_NAME, f or "<unknown>", want))
    if os.path.abspath(RETIRED_COPY) == f:
        raise GuardPinError("the retired branch copy is loaded: %s" % f)


def assert_retired_copy_not_loaded() -> None:
    """Refuse if anything in this process imported the branch guard under any name.

    The ruling retires that copy from USE, which is a statement about the process, not about
    the file on disk -- the file stays where it is because that path is Lane A's to change.
    """
    bad = []
    retired = os.path.abspath(RETIRED_COPY)
    for name, mod in list(sys.modules.items()):
        if mod is None or name == MODULE_NAME:
            continue
        f = getattr(mod, "__file__", None)
        if f and os.path.abspath(f) == retired:
            bad.append(name)
    if bad:
        raise GuardPinError(
            "the retired guard copy is imported in this process as %s. The ruling of "
            "2026-12-06 retires it from use; a run must load the pinned bytes from %s instead."
            % (", ".join(sorted(bad)), guard_path()))


def pin_record() -> dict:
    """What a run header records about which guard it used. Addresses, never letters alone."""
    return {
        "guard_tree": GUARD_TREE,
        "guard_path": GUARD_REL,
        "guard_sha256": GUARD_SHA256,
        "guard_bytes": GUARD_BYTES,
        "guard_checkout": checkout_dir(),
        "adopted_by": "pinned bytes, per Chris's ruling of 2026-12-06; not merged, not edited",
        "ruling_record": "RULING_endpoint_20261206_919b41cea2b62bbb.json",
    }


if __name__ == "__main__":
    g = load_pinned_guard()
    assert_retired_copy_not_loaded()
    print("pinned guard loaded from %s" % g.__file__)
    print("  sha256 %s (%d bytes) at %s" % (GUARD_SHA256, GUARD_BYTES, GUARD_TREE[:7]))
    for letter in sorted(MUST_RESOLVE):
        print("  endpoint_for_id(%r) -> %s" % (letter, g.endpoint_for_id(letter)))
    for url in MUST_REFUSE:
        try:
            g.assert_endpoint_allowed(url)
            print("  !! ALLOWED %s" % url)
        except Exception as exc:
            print("  refuses %s  (%s)" % (url, type(exc).__name__))
