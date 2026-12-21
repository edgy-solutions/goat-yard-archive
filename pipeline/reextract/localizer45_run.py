# -*- coding: utf-8 -*-
u"""The LOCALIZER presence draw's sender: does the stored box carry the Hebrew at all?

Lane B / session 50612c81.  ALL PAGE NUMBERS ARE FILE pages (printed = file - 88).

Chris, 2026-11-25 (item 4): "Dry-run the localizer draw end to end against a stub endpoint, so the
real run is one command after Chris approves the spend."

The draw itself is registered in PREDICTIONS_localizer45_bf942e009e51c71e.json, written 2026-11-22
and hashed before any of this existed.  EVERY RUN PARAMETER IS READ OUT OF THAT RECORD -- the arms,
the channel, the call count, the token cap, the required population digest -- because a sender that
carries its own copy of the numbers can drift from the lock it claims to run under, and the drift
would be invisible in the output.  The two things this module pins itself are the lock's own sha16
and the names of the files it reads; everything else is derived.

MODES, and what each one may touch:

  --self-test            the parser, the decision rule, the secondary and the falsifiers over
                         hand-made strings.  No files, no network, no money.
  --dry-run              every gate except the key and the network; builds all 90 payloads; writes
                         NOTHING; prints the pre-call check count, which is what `--send` must be
                         given.  A header-scoped guard must never be discovered by spending.
  --stub-run --out-dir D end to end against a LOCAL STUB on 127.0.0.1: the gates, the payloads, the
                         HTTP, the parse, the decision rule, the report and the write path.  The
                         stub's replies are scripted in this file, so the stub run proves the
                         WIRING and says nothing whatever about any box.  No key is read.
  --send --expect-checks N
                         the real paid run.  Needs the gates below to pass, and today it REFUSES:
                         the second sitting is not ingested and the 45-crop sheet has no approval.
                         The refusal names each missing thing, which is the point of item 4.

WHY A STUB AND NOT A --dry-run ALONE.  A dry-run builds payloads and stops, so it cannot exercise
the half of the run where the money has already been spent: the parse of a reply that does not obey
the shape, the retry counter, the run-level aborts, the decision rule, the report's first line, the
write.  Those are exactly the places a defect costs a paid run and not a free one.  The stub also
makes the abort paths demonstrable instead of asserted: `--stub-scenario fault-head` and
`dead-items` MUST abort and leave the output directory empty, and the run says so out loud.

WHAT THE STUB CANNOT DO.  It knows the signed strings, because its script is built from them -- a
stub that could not produce a plausible read could not exercise the scorer.  So no number from a
stub run is evidence about pixels, about boxes, or about any arm, and `scoreable: false` is written
into every stub artifact.  A verifier that calls the producer agrees by construction; this one
announces that it is one.

Interpreter: C:/Users/cnogr/git/goat-yard-archive/.venv/Scripts/python.exe, PYTHONIOENCODING=utf-8,
cwd = this directory.
"""
import importlib.util as _ilu, pathlib as _pl  # the paths setting: pipeline/common/paths_reader.py reads the dv roots file through GYA_DV_WORKTREE
_prs = _ilu.spec_from_file_location('paths_reader', next(d for d in _pl.Path(__file__).resolve().parents if (d / '.git').exists()) / 'pipeline/common/paths_reader.py')
_prm = _ilu.module_from_spec(_prs); _prs.loader.exec_module(_prm); _R = _prm.for_file(__file__)
import argparse
import base64
import hashlib
import io
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import httpx  # noqa: E402

import hebrew_aperture_diag as diag  # noqa: E402
import guard_pin  # noqa: E402
import hebrew_frontier_or as H  # noqa: E402
import localizer45_lock as LOCK  # noqa: E402
import score45_run as S  # noqa: E402
import sealed_boundary as SB  # noqa: E402
import send_refusal as SR  # noqa: E402
import sig_corrections as SIGC  # noqa: E402
import write_scope as WS  # noqa: E402

# ----------------------------------------------- which dr-voluminous checkout this run reads/writes
# Chris, 2026-12-06, on the clean-tree rule: "do not wait on Lane A and do not touch their files.
# Make your own git worktree of dr-voluminous at your commit and run from there, so the tree is
# clean at both ends by construction."
#
# Nine modules name the shared checkout at import time, and five of them are read by this run
# (hebrew_aperture_diag, localizer45_lock, score45_run, send_refusal, write_scope).  Rebinding one
# of them and missing a constant DERIVED from it is the silent failure here -- a run that reports a
# clean worktree while reading a file out of the shared tree.  So the redirect is not a list of
# assignments I believe to be complete: `assert_no_shared_paths()` walks the five namespaces
# AFTERWARDS and refuses if any value still points into the shared checkout.  The guard is derived
# from what is actually in the modules; the assignments are only its input.
#
# WHAT A WORKTREE CANNOT GIVE.  dr-voluminous ignores `*.png` (.gitignore:1, "class (b)
# regenerable crops"), so the 45 crops this run SENDS are in no commit and no worktree can check
# them out.  They are copied in, and their identity is pinned where it can be: every crop's sha16
# is checked against the approved contact sheet before it is sent.  That is a CONTENT pin, which is
# strictly more than tree-cleanliness could witness for a file git never held.
DV_ROOT_ENV = "LANEB_DV_ROOT"
SHARED_DV = Path(_R("C:/Users/cnogr/git/dr-voluminous"))


def _git_common_dir(root):
    """The repository a checkout belongs to, as a realpath, or None if it is not one."""
    try:
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(root),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    if r.returncode != 0 or not (r.stdout or "").strip():
        return None
    g = Path((r.stdout or "").strip())
    if not g.is_absolute():
        g = Path(root) / g
    return os.path.realpath(str(g))


def resolve_dv_root():
    """The dr-voluminous checkout to use: the shared one, or a worktree named by LANEB_DV_ROOT.

    The override widens where this process WRITES, so "a path someone handed me" is not good
    enough: it must be a checkout of dr-voluminous itself, proved by `--git-common-dir` resolving
    to the same repository as the shared checkout's.  A directory that merely looks like one, or a
    worktree of some other repo, is refused here rather than discovered in the artifacts.
    """
    v = (os.environ.get(DV_ROOT_ENV) or "").strip()
    if not v:
        return SHARED_DV, None
    root = Path(os.path.realpath(v))
    want = _git_common_dir(SHARED_DV)
    got = _git_common_dir(root)
    if got is None or want is None or got != want:
        raise SystemExit(
            "%s=%s is not a checkout of dr-voluminous: its git common dir is %r, the shared "
            "checkout's is %r.  Refusing: this value decides where the run writes."
            % (DV_ROOT_ENV, v, got, want))
    aud = root / "reextract_vol1" / "audits"
    if not aud.is_dir():
        raise SystemExit("%s=%s has no reextract_vol1/audits directory" % (DV_ROOT_ENV, v))
    return root, root


DV_ROOT, DV_OVERRIDE = resolve_dv_root()
DV_AUDITS = DV_ROOT / "reextract_vol1" / "audits"

def leaks_in(namespaces, shared_root, my_root):
    """The pure half, so the guard can be tested in BOTH directions in any mode.

    `namespaces` is [(label, mapping)].  Returns ["label.NAME = value", ...] for every string or
    Path value that resolves inside `shared_root` and not inside `my_root`.  Tuples and lists are
    looked into one level, because `write_scope.ALLOWED` is a tuple of roots and a redirect that
    missed it would leave the write guard admitting the shared tree.
    """
    shared = os.path.realpath(str(shared_root))
    mine = os.path.realpath(str(my_root))
    out = []
    for mname, ns in namespaces:
        for k, v in sorted(ns.items()):
            if k.startswith("__") or k in REDIRECT_OWN_NAMES:   # ONE set, see its definition
                continue
            vals = v if isinstance(v, (tuple, list)) else [v]
            for one in vals:
                if not isinstance(one, (str, Path)):
                    continue
                rp = os.path.realpath(str(one))
                in_shared = rp == shared or rp.startswith(shared + os.sep)
                in_mine = rp == mine or rp.startswith(mine + os.sep)
                if in_shared and not in_mine:
                    # not an `in` test: a prefix test.  A substring match would call
                    # "...dr-voluminous-other/x" a path inside dr-voluminous.
                    out.append("%s.%s = %s" % (mname, k, one))
    return out


def redirected_namespaces():
    """The namespaces the redirect touched, by name -- the guard's population, stated once."""
    return [("hebrew_aperture_diag", vars(diag)), ("localizer45_lock", vars(LOCK)),
            ("score45_run", vars(S)), ("send_refusal", vars(SR)), ("write_scope", vars(WS)),
            ("sealed_boundary", vars(SB)), ("localizer45_run", vars(sys.modules[__name__]))]


SHARED_AUDITS = SHARED_DV / "reextract_vol1" / "audits"

# Names that are the redirect's own machinery: rewriting them would destroy the reference the guard
# compares against.  ONE set, shared with `leaks_in`, so the rewriter and the guard cannot drift
# into disagreeing about what is exempt.
REDIRECT_OWN_NAMES = ("SHARED_DV", "SHARED_AUDITS", "DV_ROOT_ENV", "REDIRECT_OWN_NAMES")


def _rebound(one, shared_audits, my_audits):
    """`one` moved from the shared audits dir to mine, keeping its TYPE, or None if it is elsewhere.

    The type matters: `sealed_boundary.POOL` is a plain `str` and `score45_run.A` is a `Path`.
    Handing a module the other type would work until something did `+` on it."""
    if not isinstance(one, (str, Path)):
        return None
    rp = os.path.realpath(str(one))
    base = os.path.realpath(str(shared_audits))
    if rp != base and not rp.startswith(base + os.sep):
        return None
    rel = os.path.relpath(rp, base)
    moved = my_audits if rel == "." else my_audits / rel
    return str(moved) if isinstance(one, str) else moved


def rebind_shared_audits(namespaces, shared_audits, my_audits):
    """Move every module-level value under the shared audits dir to mine.  Returns what it changed.

    THE DEFECT THIS REPLACES.  Each of these constants was computed at its own module's import time
    from that module's hardcoded root, so rebinding the root afterwards leaves every value DERIVED
    from it still pointing at the shared checkout.  The first worktree dry-run refused with 17 of
    them.  A rewrite derived from what is IN the namespaces has no list to fall out of date.

    WHAT IT DOES NOT DO.  It sees module-level values only.  A path built inside a function body is
    invisible to it -- and to the guard.  Measured today: of the seven modules, every hardcoded
    dr-voluminous path is at module level (hebrew_aperture_diag:28,29, score45_run:58,63,
    write_scope:29, sealed_boundary:56), so the aperture is sufficient.  That is a fact about
    today's code, not a property of the design."""
    changed = []
    for mname, ns in namespaces:
        for k in sorted(ns):
            if k.startswith("__") or k in REDIRECT_OWN_NAMES:
                continue
            v = ns[k]
            if isinstance(v, (tuple, list)):
                new = [(_rebound(one, shared_audits, my_audits) or one) for one in v]
                if any(a is not b for a, b in zip(new, v)):
                    ns[k] = type(v)(new)
                    changed.append("%s.%s = %s" % (mname, k, ns[k]))
                continue
            one = _rebound(v, shared_audits, my_audits)
            if one is not None:
                ns[k] = one
                changed.append("%s.%s = %s" % (mname, k, one))
    return changed


REBOUND = []
if DV_OVERRIDE is not None:
    REBOUND = rebind_shared_audits(redirected_namespaces(), SHARED_AUDITS, DV_AUDITS)

    # The two values OUTSIDE the rewritten subtree, each by name and with its reason.  They are
    # deliberately not folded into the rewrite: see this section's header on why the rewrite is
    # narrower than the guard.
    S.REPO_DR = DV_ROOT                              # the repository root, used for `git_state`
    diag.IMG = DV_ROOT / "commentary" / "volume1"     # the page PNGs
    # `commentary/volume1` holds 5669 files in the shared checkout and 4709 in the worktree: the
    # difference is the gitignored `*.png`, the page images themselves.  This run reads no page
    # pixel -- it sends pre-cut crops from CROPDIR -- so pointing here is honest about which
    # checkout it is, and a read of a page image fails loud on a missing file instead of quietly
    # reaching into the shared tree.  Only diag functions this run never calls use it.
    REBOUND += ["score45_run.REPO_DR = %s" % S.REPO_DR, "hebrew_aperture_diag.IMG = %s" % diag.IMG]


def shared_path_leaks():
    """Every value in the redirected namespaces that still points into the shared checkout.

    Empty is the only acceptable answer when the override is in force.  It walks `vars()` rather
    than checking the names assigned above, because the names assigned above are exactly what I
    might have got wrong.
    """
    if DV_OVERRIDE is None:
        return []
    return leaks_in(redirected_namespaces(), SHARED_DV, DV_ROOT)


A = Path(str(diag.DATA))
#: SUPERSEDED 2026-11-30: bf942e009e51c71e -> a86bb34963bc2183.  The predecessor is still on disk
#: and is still the lock the two diagnostic records of 2026-11-30 name, because it is the lock that
#: was in force when they were taken.  Exactly two registered numbers moved -- run.max_tokens
#: 700 -> 1150 and cost.ceiling_usd $0.72 -> $1.12 -- and the new lock's `supersedes` block says so,
#: cites the two measurements and quotes Chris's approval.  The population digest is the SAME
#: (93c398cd1c1d2267), so this is a re-run of the same draw at a corrected cap, attempt still 1, and
#: not a different question.  The cap change moves every request digest: the payload identity is no
#: longer 76a1714a15d3001b, and a dry run reads the new one.
# SUPERSEDED 2026-12-06: 1ba83cb786a4a604 -> 07f354144286024d, the lock Chris approved by name.  It
# carries arms ["claude-opus-5-5", "qwen/qwen3.7-plus"] and the `route.opus_arm` block.  (The
# generator localizer45_lock.py is stale and still emits the predecessor; that is a separate finding.)
LOCK_SHA = "07f354144286024d"
LOCK_PATH = A / ("PREDICTIONS_localizer45_%s.json" % LOCK_SHA)
CLEAN_SHEET = A / LOCK.SHEET41
CLEAN_SHEET_BYTES_SHA = LOCK.SHEET41_SHA
# RULED 2026-11-26 (Chris): "The approval, when Chris gives it, is for sheet
# 3ac8580c8853b9f5."  That is the controls half's OWN self_sha16 under the sheet's stated
# hash rule, which is how the sheet names itself and is not the digest of its file bytes
# (4bfc71ae28568d20).  The path is derived from the pin so the id has one home: a sheet
# swapped underneath this name is caught by the check in plan_rows(), not by a reader
# noticing two constants disagree.
CTRL_SHEET_RULED = "3ac8580c8853b9f5"
CTRL_SHEET = A / ("CONTACT_SHEET_controls4_%s.json" % CTRL_SHEET_RULED)
CROPS = Path(str(LOCK.CROPS))
CUT = LOCK.CUT
CENSUS = A / "hebrew_span_census_20261004.json"
ATTEMPT = 1
PRINTED_OFFSET = 88

# The disclosure legs and their records.  RULED 2026-11-26 (Chris): "the 4-row sheet
# 3ac8580c8853b9f5 carries the approval for the new pixels.  The other 41 crops ride on the
# 2026-11-08 approval by recorded hash equality.  No 45-row sheet is needed."  The four control
# crops are the new disclosure (lock precondition P4); the sheet over them is
# CONTACT_SHEET_controls4_3ac8580c8853b9f5.json -- the sheet the ruling names -- built over a CLEAN
# tree at 48aeed5 from the committed
# builder.  It replaces CONTACT_SHEET_controls4_e9132010ceda4a52.json, built over a dirty tree at
# 1ca1210 (one path: contact_sheet_controls4.py) from a builder that was not yet committed.  (This
# paragraph named e9132010 on BOTH sides of "replacing" until 2026-11-26; the code always pointed at
# the clean rebuild, so no run used the retired sheet, but the prose was wrong and a reader checking
# provenance by reading it would have been told the wrong thing.)  The four crop digests are
# identical across the two sheets -- 2b9ba26f19910277, dcd410eb475afe6f, b77ae8e4a7e6e27b,
# d39e4662adef315f -- so what changed is provenance, not pixels, and no approval existed to
# invalidate.  The 45-row sheet this gate used to demand is gone by the ruling above, and what
# replaces it is two records over two populations, checked separately because they rest on different
# things: a yes over the four new crops, and an earlier yes the 41 ride on by hash.
#
# DATE, CORRECTED 2026-11-26.  The ruling says "the 2026-11-08 approval" and this lane is the reason
# it says that.  The "approved 2026-11-08" label on the 41 was written by Lane B on 2026-11-22
# (localizer45_lock.py, a2872cd) and 2026-11-23 (contact_sheet_controls4.py, 089266c), two weeks
# after the fact, and the ruling inherited the label from this lane's own sheets.  Measured, the
# records say:
#   2026-10-25  the 41 crops' pixels first disclosed, on console
#               CONTACT_SHEET_scoring45_adb9a26835533dbc_c26745f4be489471bd.html (bb50bb1569eaca62)
#   2026-11-08  RE-PRESENTED in REPLICATE45_sheet_and_lock_20261108.md -- a document, not a record
#   2026-11-12  the yes RECORDED: APPROVAL_scoring45_ad1ccbe4e7bbbc8b.json, by Chris Nogradi, over
#               sheet bytes ad1ccbe4e7bbbc8b, pixels_new=false, originally_approved 2026-10-25
# There IS an approval record dated 2026-11-08 and it is not these crops:
# APPROVAL_blank45_4035ea8add73d217.json approves the 45 uniform-255 blanks (cut 45c4cd25300f0989).
# So this gate names the record that exists and the document the ruling dates from, and pins no date
# that no record carries.  A date is a label; the record is the thing.
# SCOPE, NOT CONSENT -- RULED 2026-11-27.  "My earlier item 2 was scope only.  The yes on the four
# control crops is Chris's, after he has looked at sheet 3ac8580c8853b9f5."  So the quote at the top
# of this block names WHICH sheet a yes would have to be given over.  It is NOT that yes.  No
# APPROVAL_controls4_3ac8580c8853b9f5.json exists, this lane did not write one from those words, and
# `--send` refuses on its absence -- which is the gate working, not a blockage to route around.
#
# The distinction is the whole point of the approval-record rule: a record of a human's yes must be
# named by what it describes, and it must exist because the human said yes to THOSE PIXELS, not
# because a lane found a sentence it could read as permission.  A ruling that fixes the scope of a
# future approval is the easiest thing in this project to mistake for the approval itself, because
# it names the same sheet by the same digest.  Nothing here may write that record except Chris's own
# yes, given after he has looked at the sheet.
CTRL_APPROVAL = A / ("APPROVAL_controls4_%s.json" % CTRL_SHEET_RULED)
# The approval of the RUN (attempt, lock, ceiling), which is a different question from the one the
# record above answers (the four new PIXELS).  `gate_disclosure` used to weigh all three scopes on
# the pixel record, a 2026-11-27 document that cannot name a December lock or ceiling, so that call
# could only ever fail.  PINNED by self_sha16, NOT globbed: a glob would let any approval record in
# that directory license the run.
RUN_APPROVAL_SHA = "53307343f8e1298d"
RUN_APPROVAL = A / ("APPROVAL_item4_run_%s.json" % RUN_APPROVAL_SHA)
RIDE_APPROVAL = A / ("APPROVAL_scoring45_%s.json" % CLEAN_SHEET_BYTES_SHA)
RIDE_DOC = "REPLICATE45_sheet_and_lock_20261108.md"

# The sitting-2 gate.  Chris's condition is "the second sitting is INGESTED"; the checkable form is
# the layer manifest that `sitting2_signed_layer.py` writes when accepted rows become a signed layer.
SITTING2_MANIFEST_PREFIX = "SITTING2LAYER_"

# Loopback, computed rather than written (RULING c414ef89, 2026-12-17: no address literal outside
# the guard and its tests).  The stub server binds here; it is this process, not an endpoint.
STUB_HOST = str(ipaddress.IPv4Address(socket.INADDR_LOOPBACK))

# THE ROUTE TABLE.  The run used to have one endpoint, `H.URL`, and one key, and every call site
# assumed both.  It now has two send hosts: arm A goes to Anthropic first-party (Messages API) and
# arm B stays on OpenRouter (OpenAI-shaped chat).  The two routes differ in FOUR ways -- wire
# format, auth headers, response shape, and whether the reply carries a cost -- so the difference
# lives in `route_of`, `build_body`, `post_for` and `parse_api_response` and nowhere else.  A call
# site that grows its own `if arm == ...` is a call site the next route change will miss.
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_HOST = "api.anthropic.com"
OPENROUTER_HOST = "openrouter.ai"
ANTHROPIC_ARM = "claude-opus-5-5"
#: THE ANTHROPIC KEY FILE IS NAMED BY ONE ENVIRONMENT VARIABLE, AND BY NOTHING ELSE (Chris,
#: 2026-12-13, item 2).  There is no default path, no command-line path, and no key-in-the-
#: environment fallback: one source, which Chris sets himself.  Unset, or naming no file, or naming
#: an empty file -> a --send run refuses before any call.  The PATH is never printed and never
#: recorded; the run header says only that a key file was read and names this variable.
ANTHROPIC_KEY_FILE_ENV = "GYA_ANTHROPIC_KEY_FILE"


class KeyFileError(Exception):
    u"""The Anthropic key file could not be read.  The message never carries the path."""


def read_anthropic_key(environ=None):
    u"""The key, read from the file the environment variable names.  Raises KeyFileError, whose
    message names the VARIABLE and never its value, so a refusal cannot leak the path either."""
    env = os.environ if environ is None else environ
    p = env.get(ANTHROPIC_KEY_FILE_ENV)
    if not p:
        raise KeyFileError("no Anthropic key: %s is unset.  It names the key file; Chris sets it."
                           % ANTHROPIC_KEY_FILE_ENV)
    if not os.path.isfile(p):
        raise KeyFileError("no Anthropic key: the file %s names does not exist (path withheld)"
                           % ANTHROPIC_KEY_FILE_ENV)
    k = Path(p).read_text(encoding="utf-8").strip()
    if not k:
        raise KeyFileError("no Anthropic key: the file %s names is empty (path withheld)"
                           % ANTHROPIC_KEY_FILE_ENV)
    return k
# Read from the bundled claude-api skill, curl/examples.md (every example sends this header).
ANTHROPIC_VERSION = "2026-10-21"
# Anthropic list price for claude-opus-5-5 ($4 / $20 per MTok).  The Messages API returns NO cost
# field, so on this route the cost is COMPUTED from token counts and a list price, and a computed
# cost has a different epistemic status from a provider-reported one: it is what the run would cost
# at list, not what Anthropic billed.  OpenRouter's `usage.cost` is the provider's own figure.
ANTHROPIC_LIST_PRICE = {"prompt_usd_per_token": 4e-6, "completion_usd_per_token": 2e-5}
SEND_HOST_ALLOWLIST = frozenset({ANTHROPIC_HOST, OPENROUTER_HOST})


def _hostport(url):
    pu = urlparse(url)
    return "%s:%s" % (pu.hostname, pu.port or (443 if url.startswith("https") else 80))


#: THE ROUTE TABLE IS A MEMBERSHIP TABLE, AND IT IS CLOSED (Lane B, 2026-12-13).  It was an equality
#: test against one literal with a fall-through: any arm that was not `ANTHROPIC_ARM` was sent to
#: OpenRouter.  Handed `claude-sonnet-5-5`, the sender would have re-routed it to another vendor and
#: nothing in the output would have said so -- fatal to a tier comparison, whose whole content is
#: that the arms differ only in the model id.  Each arm a lock has registered is now named here, by
#: route, and an arm in neither set is REFUSED.  The sets hold exactly the arms of the lock in force
#: (07f354144286024d); a new arm is added by a change that a reader can see, never by default.
#: Not `chk`: a refusal here moves no pinned check count, and it is a distinct type so no handler
#: written for a gate's AssertionError can swallow it.
MESSAGES_ARMS = frozenset({ANTHROPIC_ARM})
CHAT_ARMS = frozenset({"qwen/qwen3.7-plus"})
assert not (MESSAGES_ARMS & CHAT_ARMS), "an arm is registered on two routes"


class UnknownArmError(Exception):
    u"""An arm no route registers.  Raised, never routed."""


def route_of(arm):
    u"""Where an arm is SENT in a paid run, and in what wire format.  Never consulted for a stub run's
    URL (`urls_by_arm` does that) -- but the WIRE comes from here in every mode, because the stub
    must receive the same body shape the paid run will send or it rehearses nothing."""
    if arm in MESSAGES_ARMS:
        return {"wire": "messages", "url": ANTHROPIC_URL, "host": ANTHROPIC_HOST,
                "hostport": _hostport(ANTHROPIC_URL), "model": arm}
    if arm in CHAT_ARMS:
        return {"wire": "chat", "url": H.URL, "host": urlparse(H.URL).hostname,
                "hostport": _hostport(H.URL), "model": arm}
    raise UnknownArmError(
        "arm %r is registered on no route (messages: %s; chat: %s).  Refused, not re-routed: an "
        "arm sent to a route its lock did not name measures a different thing under the same name."
        % (arm, sorted(MESSAGES_ARMS), sorted(CHAT_ARMS)))


def urls_by_arm(arms, mode, stub_url):
    u"""The URL each arm is sent to.  Threaded explicitly into the gate and the sender; neither
    derives it.  In a stub run both arms go to the one local server, which tells the wires apart by
    PATH (`/v1/messages` vs `/v1/chat/completions`), exactly as the real services do."""
    if mode == "send":
        return dict((a, route_of(a)["url"]) for a in arms)
    base = stub_url.split("/v1/", 1)[0]
    return dict((a, base + ("/v1/messages" if route_of(a)["wire"] == "messages"
                            else "/v1/chat/completions")) for a in arms)


# ------------------------------------------------------------------- the tier lock (--lock / --arms)
#: Chris, answer to Lane B's second report, item 1 (2026-12-13): "Add --lock/--arms to the
#: localizer; no separate driver.  The pre-call price check reads every arm's price from the lock and
#: refuses an arm with no price.  No model call in this work."
#:
#: A TIER LOCK IS READ, NEVER TRANSCRIBED.  The arms, their prices, the cap, the call count, the
#: ceiling and the 39 crop hashes all come out of the lock named on the command line, and `--arms`
#: must repeat the lock's arms EXACTLY, in order: the command line is the operator's statement of
#: what they think they are running, and the lock is what was approved, so a disagreement is a
#: refusal and never a merge.  Arms reach the messages route ONLY through `admit_tier_arms`, which
#: runs every gate first and rebinds the route set last, so a refused lock leaves the route table
#: exactly as it was.
TIER_LOCK_KIND = "tier_comparison_lock"
TIER_SCHEMA = "tierlock/3"
TIER_SUPERSEDES = "266c96b78e794675"
TIER_N_ARMS = 3

#: Per-token list price of every arm admitted so far.  The Messages API returns no cost, so the cost
#: of a reply is computed from these (see ANTHROPIC_LIST_PRICE); an arm with no entry here has no
#: computable cost and is refused at the parse, not priced at another arm's rate.
ARM_PRICES = {ANTHROPIC_ARM: dict(ANTHROPIC_LIST_PRICE)}


def price_of(arm):
    if arm not in ARM_PRICES:
        raise UnknownArmError("arm %r has no registered price.  Refused, not priced at another "
                              "arm's rate." % (arm,))
    return ARM_PRICES[arm]


def load_tier_lock(path):
    u"""GATE T0: the tier lock recomputes, under the standard hash rule, to the self_sha16 it carries
    AND to the sha16 in its own file name; it is a tier lock of the schema this sender reads; and it
    supersedes the signed 39-crop lock that still carried a key-file path."""
    p = Path(path)
    chk(p.is_file(), "GATE T0: the tier lock %s is not on disk" % p.name)
    rec = json.loads(p.read_text(encoding="utf-8"))
    claim = rec.get("self_sha16")
    body = dict((k, v) for k, v in rec.items() if k != "self_sha16")
    got = sha16(body)
    chk(got == claim, "GATE T0: %s recomputes to %s and claims %r -- the lock has been edited"
        % (p.name, got, claim))
    chk(isinstance(claim, str) and claim in p.name,
        "GATE T0: %s does not carry its own sha16 %r in its name" % (p.name, claim))
    chk(rec.get("kind") == TIER_LOCK_KIND and rec.get("sender_schema") == TIER_SCHEMA,
        "GATE T0: %s is kind %r schema %r; this sender reads %r schema %r"
        % (p.name, rec.get("kind"), rec.get("sender_schema"), TIER_LOCK_KIND, TIER_SCHEMA))
    chk((rec.get("supersedes") or {}).get("its_sha16") == TIER_SUPERSEDES,
        "GATE T0: %s does not supersede %s" % (p.name, TIER_SUPERSEDES))
    return rec


def parse_arms_arg(text):
    arms = [x.strip() for x in (text or "").split(",")]
    chk(all(arms), "--arms %r has an empty name in it" % (text,))
    return arms


def gate_tier_arms(lock, cli_arms):
    u"""GATE T1: `--arms` equals the lock's arms exactly; three distinct ids on the messages wire."""
    r = lock["run"]
    arms = list(r["arms"])
    chk(list(cli_arms) == arms,
        "GATE T1: --arms says %r and the lock registers %r.  Refused, not merged: the command line "
        "is what the operator thinks is running and the lock is what was approved." % (list(cli_arms), arms))
    chk(len(arms) == TIER_N_ARMS and len(set(arms)) == TIER_N_ARMS,
        "GATE T1: a tier lock registers %d distinct arms; this one registers %r" % (TIER_N_ARMS, arms))
    chk(all(isinstance(a, str) and ":batch" not in a for a in arms), "GATE T1: a :batch arm: %r" % arms)
    chk(r.get("wire") == "messages", "GATE T1: the lock's wire is %r, not messages" % r.get("wire"))
    chk(not (set(arms) & CHAT_ARMS), "GATE T1: %r is already registered on the chat route"
        % sorted(set(arms) & CHAT_ARMS))
    return arms


def _usd(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0


def gate_tier_prices(lock, arms):
    u"""GATE T2, the pre-call price check: every arm's price is READ FROM THE LOCK, and an arm with no
    price is refused.  A priced arm the run does not send is refused too -- a card that does not match
    the arms is a lock written for another run.  The opus price must equal the module's, or there are
    two numbers for one price and a reply would be costed by whichever was consulted."""
    card = lock["cost"]["list_prices_usd_per_mtok"]
    out = {}
    for arm in arms:
        e = card.get(arm)
        chk(isinstance(e, dict) and _usd(e.get("in")) and _usd(e.get("out")),
            "GATE T2: arm %r has no price in the lock (%r).  Refused before any call." % (arm, e))
        out[arm] = {"prompt_usd_per_token": e["in"] / 1e6, "completion_usd_per_token": e["out"] / 1e6}
    chk(sorted(card) == sorted(arms), "GATE T2: the lock prices %r and sends %r" % (sorted(card), arms))
    if ANTHROPIC_ARM in out:
        chk(all(abs(out[ANTHROPIC_ARM][k] - ANTHROPIC_LIST_PRICE[k]) < 1e-15 for k in ANTHROPIC_LIST_PRICE),
            "GATE T2: the lock prices %s at %r and this module at %r" % (ANTHROPIC_ARM,
                                                                        out[ANTHROPIC_ARM], ANTHROPIC_LIST_PRICE))
    return out


def tier_ceiling(lock, arms, prices):
    u"""GATE T3: the ceiling is the ARITHMETIC of the registered parameters, recomputed here, and the
    registered ceiling must not be below it.  The signed 39-crop lock registered $1.47 over a basis
    that sums to $1.471681; this gate refuses that lock, which is the point of recomputing.

    Per arm: calls_per_arm x cap x output price, plus the input tokens measured over the 39 x the
    registered headroom x input price.  Then the budget: spend to date + this ceiling <= the total
    allowed, and the remaining figure the lock states is that difference."""
    r, c = lock["run"], lock["cost"]
    n, cap = int(r["calls_per_arm"]), int(r["max_tokens"])
    tin, head = int(c["input_tokens_measured"]), float(c["input_headroom"])
    chk(n * len(arms) == int(r["calls"]), "GATE T3: %d calls per arm x %d arms is not the %r calls registered"
        % (n, len(arms), r["calls"]))
    per = dict((a, n * cap * prices[a]["completion_usd_per_token"]
                + tin * head * prices[a]["prompt_usd_per_token"]) for a in arms)
    total = sum(per.values())
    reg = float(c["ceiling_usd"])
    chk(total <= reg + 1e-9,
        "GATE T3: the recomputed ceiling is $%.6f and the lock registers $%.4f.  A ceiling below its "
        "own arithmetic bounds nothing." % (total, reg))
    reg_per = c["per_arm_ceiling_usd"]
    chk(sorted(reg_per) == sorted(arms) and all(abs(reg_per[a] - round(per[a], 6)) < 1e-6 for a in arms),
        "GATE T3: per-arm ceilings registered %r, recomputed %r"
        % (reg_per, dict((a, round(per[a], 6)) for a in arms)))
    spent, allowed = float(c["spend_to_date_usd"]), float(c["allowed_total_usd"])
    chk(abs(float(c["remaining_usd"]) - (allowed - spent)) < 1e-6,
        "GATE T3: the lock says $%r remains; $%.6f allowed - $%.6f spent is $%.6f"
        % (c["remaining_usd"], allowed, spent, allowed - spent))
    chk(spent + reg <= allowed + 1e-9,
        "GATE T3: $%.6f spent + a $%.4f ceiling exceeds the $%.2f allowed" % (spent, reg, allowed))
    return {"per_arm_usd": dict((a, round(per[a], 6)) for a in arms), "recomputed_usd": round(total, 6),
            "ceiling_usd_registered": reg, "spend_to_date_usd": spent, "allowed_total_usd": allowed,
            "expected_usd": float(c["expected_usd"])}


def gate_tier_held_fixed(lock):
    u"""GATE T4: the terms held fixed across arms are the ones this module sends."""
    r = lock["run"]
    chk(int(r["max_tokens"]) == LOCK.MAX_TOKENS_PINNED,
        "GATE T4: the lock's cap is %r and the module pins %d" % (r["max_tokens"], LOCK.MAX_TOKENS_PINNED))
    chk(r.get("effort") == REQUESTED_EFFORT, "GATE T4: the lock's effort is %r and this module sends %r"
        % (r.get("effort"), REQUESTED_EFFORT))
    chk(list(r.get("channels") or []) == ["bare"] and int(r.get("draws_per_item", 0)) == 1,
        "GATE T4: channels %r, draws %r" % (r.get("channels"), r.get("draws_per_item")))
    got = sha16_bytes(PROMPT.encode("utf-8"))
    chk(r.get("prompt_sha16") == got, "GATE T4: the lock's prompt is %r and this module's is %s"
        % (r.get("prompt_sha16"), got))


def admit_tier_arms(lock, cli_arms):
    u"""Every gate first, then the route table and the price table are rebound, together.  A lock any
    gate refuses leaves both tables untouched."""
    global MESSAGES_ARMS, ARM_PRICES
    arms = gate_tier_arms(lock, cli_arms)
    prices = gate_tier_prices(lock, arms)
    cost = tier_ceiling(lock, arms, prices)
    gate_tier_held_fixed(lock)
    new_msgs = MESSAGES_ARMS | frozenset(arms)
    chk(not (new_msgs & CHAT_ARMS), "an arm is registered on two routes")
    MESSAGES_ARMS = new_msgs
    ARM_PRICES = dict(ARM_PRICES)
    ARM_PRICES.update(prices)
    return {"arms": arms, "cap": int(lock["run"]["max_tokens"]), "cost": cost}


def gate_tier_population(lock, rows_all, crop_dir):
    u"""GATE T5: the lock's crops are a strict subset of the approved population, the held spans are
    not among them, sent + held is the whole approved population, and every crop's bytes on disk hash
    to the sha16 the lock registers.  The signed lock: "abort the RUN -- not the call -- on any
    mismatch", so this runs over all of them before the first payload is built."""
    pop = lock["population"]
    crops = pop["crops"]
    ids = [c["span_id"] for c in crops]
    chk(len(ids) == len(set(ids)) == int(pop["n_crops"]) == int(lock["run"]["calls_per_arm"]),
        "GATE T5: %d crops, %d distinct, n_crops %r, calls per arm %r"
        % (len(ids), len(set(ids)), pop["n_crops"], lock["run"]["calls_per_arm"]))
    held = set(pop["held_and_therefore_NOT_sent"])
    chk(not (held & set(ids)), "GATE T5: held spans in the sent list: %r" % sorted(held & set(ids)))
    by = dict((r["span_id"], r) for r in rows_all)
    chk(set(ids) <= set(by), "GATE T5: not in the approved population: %r" % sorted(set(ids) - set(by)))
    chk(set(ids) | held == set(by), "GATE T5: sent + held is not the approved population (%r)"
        % sorted(set(by) ^ (set(ids) | held)))
    bad = []
    for c in crops:
        r = by[c["span_id"]]
        src = Path(crop_dir) / r["crop_file"]
        got = S.stream_sha16(src) if src.is_file() else None
        if r["crop_file"] != c.get("crop_file") or got != c["crop_sha16_sent"]:
            bad.append((c["span_id"], r["crop_file"], got, c["crop_sha16_sent"]))
    chk(not bad, "GATE T5: %d crop(s) are not the bytes the lock registers -- the RUN aborts: %r"
        % (len(bad), bad))
    order = dict((i, k) for k, i in enumerate(ids))
    return sorted((by[i] for i in ids), key=lambda r: order[r["span_id"]])


#: GATE T7 and the tier send path (Lane B / session 93be4b96, spec tier_send_spec_20261215).
#: BUILT FOR REVIEW AND NEVER USED: no model call has been made through any line below.  A real
#: `--send` refuses today: the signed tier lock is tierlock/2 and T0 refuses it, and under a
#: tierlock/3 lock it refuses at P1, because score45_run loads the retired guard copy into this
#: process (see `tier_precall`).
TIER_SESSION = "93be4b96"
TIER_RUN_KIND = "localizer_tier_run"
TIER_APPROVAL_KIND = "tier_run_approval"
TIER_APPROVES = ("lock_digest", "hosted_service_for_this_run")
TIER_JOURNAL_PREFIX = "JOURNAL_tier39_"
TIER_RECORD_PREFIX = "TIERRUN_keyless39_"
TIER_SEGMENT_EXIT = 4
TIER_ROUTE_APPROVAL = "docs/approvals/2026-11-30-anthropic-hosted-arms-laneA2-laneB.md"
PUB_ROOT = next(d for d in HERE.parents if (d / ".git").exists())


def _dv_rel_ok(rel):
    u"""A dv-relative POSIX path: a string, no backslash, no leading slash, no drive letter, no `..`,
    no empty or `.` component."""
    return (isinstance(rel, str) and rel != "" and "\\" not in rel and not rel.startswith("/")
            and not re.match(r"^[A-Za-z]:", rel)
            and all(c not in ("", ".", "..") for c in rel.split("/")))


def gate_tier_outputs(lock, arms):
    u"""GATE T7, in EVERY mode: where the replies go is a statement the lock makes, and it is checked
    before anything else about the run is believed.  Returns the resolved replies directory."""
    o = lock.get("outputs")
    chk(isinstance(o, dict), "GATE T7: the lock has no `outputs` object (a tierlock/3 lock carries one)")
    rel = o.get("replies_dir_in_dv")
    chk(_dv_rel_ok(rel), "GATE T7: replies_dir_in_dv %r is not a relative POSIX path without `..`, "
                         "a leading `/` or a drive letter" % (rel,))
    base = Path(os.path.realpath(str(_prm.REPO)))
    resolved = Path(_prm.REPO) / rel
    real = Path(os.path.realpath(str(resolved)))
    chk(real == base or base in real.parents,
        "GATE T7: replies_dir_in_dv %r resolves outside the private checkout" % (rel,))
    # Not through chk: a refusal here is a write-scope refusal, and the scope is not widened to fit
    # a lock.  If it refuses a dv path, that is a finding for Chris, not a thing to route around.
    WS.assert_inside(resolved, why="GATE T7: the lock's replies_dir_in_dv")
    chk(list(o.get("segments") or []) == list(arms),
        "GATE T7: outputs.segments %r is not the lock's arms %r, in order" % (o.get("segments"), list(arms)))
    big = o.get("large_files_dir")
    chk(isinstance(big, str) and big.startswith("@data/"),
        "GATE T7: large_files_dir %r is not a named @data/ location" % (big,))
    chk(isinstance(o.get("commit_rule"), str) and o["commit_rule"].strip() != "",
        "GATE T7: outputs.commit_rule is missing or empty")
    return resolved


def tier_journal_name(pid):
    u"""The journal a SEND would open, named as the 45-draw names its own (journal_key) with this
    path's prefix.  Computed from the payload identity and the send role, with no route and no
    network, so every mode can look at the same file."""
    key = journal_key("send", {"role": "send", "url_host": ANTHROPIC_HOST}, pid)
    return "%s%s.jsonl" % (TIER_JOURNAL_PREFIX, key)


def _git_show_head(rel):
    u"""The bytes of `rel` at the private checkout's HEAD, or None if it is not in HEAD."""
    try:
        r = subprocess.run(["git", "-C", str(_prm.REPO), "show", "HEAD:" + rel],
                           capture_output=True)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def tier_p2_approval(approval_rel, lock):
    u"""P2: the run approval.  (ok, which-sub-condition-failed)."""
    if not approval_rel:
        return False, "P2 (named): no --approval was given"
    if not _dv_rel_ok(approval_rel):
        return False, "P2 (named): --approval is not a dv-relative POSIX path"
    p = Path(_prm.REPO) / approval_rel
    if not p.is_file():
        return False, "P2 (exists): %s is not a file under the private checkout" % approval_rel
    head = _git_show_head(approval_rel)
    if head is None:
        return False, "P2 (committed): %s is not tracked in the private checkout's HEAD" % approval_rel
    if head != p.read_bytes():
        return False, "P2 (committed): %s on disk is not the bytes committed at HEAD" % approval_rel
    try:
        rec = json.loads(head.decode("utf-8"))
    except ValueError:
        return False, "P2 (parses): %s is not JSON" % approval_rel
    if not isinstance(rec, dict):
        return False, "P2 (parses): %s is not a JSON object" % approval_rel
    got = sha16(dict((k, v) for k, v in rec.items() if k != "self_sha16"))
    if rec.get("self_sha16") != got:
        return False, "P2 (sha16): the approval recomputes to %s and claims %r" % (got, rec.get("self_sha16"))
    if rec.get("kind") != TIER_APPROVAL_KIND:
        return False, "P2 (kind): the approval is kind %r, not %r" % (rec.get("kind"), TIER_APPROVAL_KIND)
    lsha = lock["self_sha16"]
    if rec.get("lock_sha16") != lsha:
        return False, "P2 (lock): the approval names lock %r, this run's lock is %s" % (rec.get("lock_sha16"), lsha)
    ap = rec.get("approves")
    if not (isinstance(ap, list) and all(x in ap for x in TIER_APPROVES)):
        return False, "P2 (approves): the approval does not approve both of %r" % (list(TIER_APPROVES),)
    words = rec.get("words")
    if not (isinstance(words, str) and lsha in words):
        return False, "P2 (words): the approver's words do not carry the lock's sha16 %s" % lsha
    if lsha not in p.name:
        return False, "P2 (name): the approval's file name does not carry the lock's sha16 %s" % lsha
    return True, "the approval is committed, recomputes, and names this lock"


def tier_p4_committed(jpath):
    u"""P4: every answer already in the journal is committed.  (ok, why)."""
    if not jpath.exists():
        return True, "no journal yet"
    data = jpath.read_bytes()
    rel = jpath.relative_to(Path(_prm.REPO)).as_posix()
    head = _git_show_head(rel)
    if head is None:
        if data == b"":
            return True, "an empty journal, untracked"
        return False, ("P4 (segment rule): %s holds %d byte(s) and is not in HEAD.  Commit it to the "
                       "private repo by path, and push under the saved-secrets procedure, first" % (rel, len(data)))
    if head != data:
        return False, ("P4 (segment rule): %s on disk is not the bytes committed at HEAD: answers are "
                       "uncommitted.  Commit it by path, and push, first" % rel)
    return True, "the journal on disk is the committed one"


def tier_precall(lock_path, arms_text, mode, a):
    u"""Every gate that can run before a call, for ALL THREE tier modes ("dry", "stub", "send"), so the
    pre-call check COUNT IS MODE-INDEPENDENT (the 45-draw learnt this by losing a paid run to it).

    The five preconditions only a send needs are CHECKED in every mode, each as exactly one chk
    written `chk(mode != "send" or ok, msg)`, and their state is reported either way: in a dry or a
    stub run they are "pending", never silently skipped.  Returns
    (lock, adm, rows, payloads, pid, facts)."""
    chk(mode in ("dry", "stub", "send"), "tier mode %r" % (mode,))
    lock = load_tier_lock(lock_path)
    adm = admit_tier_arms(lock, parse_arms_arg(arms_text))
    replies_dir = gate_tier_outputs(lock, adm["arms"])
    leaks = shared_path_leaks()
    chk(not leaks, "%d path constant(s) still point into the shared checkout" % len(leaks))
    rows = gate_tier_population(lock, population_rows(), CROPS)
    chk(not SB.intersects(r["page_file"] for r in rows), "GATE T6: a sealed page is in the tier population")
    payloads = build_payloads(rows, adm["arms"], CROPS, None, adm["cap"], ())
    chk(len(payloads) == int(lock["run"]["calls"]), "GATE T6: %d payloads, %r calls registered"
        % (len(payloads), lock["run"]["calls"]))
    pid = payload_identity(payloads)
    pre = {}
    # P1: the pinned guard loads from its pinned file, bytes and behaviour checked (no network).
    # load_pinned_guard() re-checks provenance on every call, so a module registered under the
    # pinned name from any other file refuses here.  Every mode needs G, so P1 binds every mode.
    try:
        G = guard_pin.load_pinned_guard()
        ok1, why1 = True, "the pinned guard is loaded from %s" % G.__file__
    except guard_pin.GuardPinError as e:
        G, ok1, why1 = None, False, str(e)
    chk(ok1, "P1 (guard): %s" % why1)
    pre["P1"] = (ok1, why1)
    # P2: the committed run approval.
    ok2, why2 = tier_p2_approval(getattr(a, "approval", None), lock)
    chk(mode != "send" or ok2, why2)
    pre["P2"] = (ok2, why2)
    # P3: the payload pin.
    pin = getattr(a, "expect_payload_digest", None)
    ok3 = pin is not None and pin == pid
    why3 = "payload identity %s %s" % (pid, "equals the pin" if ok3 else
                                         ("is not the pin %r" % (pin,) if pin else "has no --expect-payload-digest"))
    chk(mode != "send" or ok3, "P3 (payload pin): %s" % why3)
    pre["P3"] = (ok3, why3)
    # P4: the segment rule.
    jpath = replies_dir / tier_journal_name(pid)
    ok4, why4 = tier_p4_committed(jpath)
    chk(mode != "send" or ok4, why4)
    pre["P4"] = (ok4, why4)
    # P5: the key variable (its NAME only is ever printed).
    ok5 = bool(os.environ.get(ANTHROPIC_KEY_FILE_ENV))
    why5 = "%s is %s" % (ANTHROPIC_KEY_FILE_ENV, "set" if ok5 else "not set")
    chk(mode != "send" or ok5, "P5 (key variable): %s" % why5)
    pre["P5"] = (ok5, why5)
    facts = {"checks_precall": CHECKS, "pre": pre, "guard": G, "replies_dir": replies_dir,
             "journal_in_dv": jpath, "payload_identity": pid, "arms": adm["arms"], "cap": adm["cap"]}
    return lock, adm, rows, payloads, pid, facts


def tier_print_header(title, lock_path, lock, adm, rows, payloads, pid, facts, mode):
    print("Lane B / session %s -- localizer tier comparison, %s" % (TIER_SESSION, title))
    print("  FILE pages throughout (printed = file - 88)")
    print("  lock            %s (self_sha16 %s)" % (Path(lock_path).name, lock["self_sha16"]))
    print("  arms            %s, messages wire, bare, cap %d" % (", ".join(adm["arms"]), adm["cap"]))
    print("  population      %d crops, every hash equal to the lock's" % len(rows))
    print("  ceiling         registered $%.4f, recomputed $%.6f; spent $%.6f of $%.2f"
          % (adm["cost"]["ceiling_usd_registered"], adm["cost"]["recomputed_usd"],
             adm["cost"]["spend_to_date_usd"], adm["cost"]["allowed_total_usd"]))
    print("  calls           %d; payload identity %s" % (len(payloads), pid))
    for k in ("P1", "P2", "P3", "P4", "P5"):
        ok, why = facts["pre"][k]
        state = "ok" if ok else ("REFUSES a send" if mode == "send" else "pending (a send would refuse)")
        print("  %s              %s%s" % (k, state, "" if ok else ": " + why.splitlines()[0][:160]))
    print("  pre-call checks %d" % facts["checks_precall"])


def tier_dry_run(lock_path, arms_text, a=None):
    u"""The tier path, dry only.  Nothing is sent and nothing is written."""
    lock, adm, rows, payloads, pid, facts = tier_precall(lock_path, arms_text, "dry", a)
    tier_print_header("DRY RUN", lock_path, lock, adm, rows, payloads, pid, facts, "dry")
    print("DRY RUN: nothing was sent and nothing was written.")
    print("  pin this for the paid pass:  --send --expect-checks %d" % facts["checks_precall"])
    print("  payload identity to compare: --expect-payload-digest %s" % pid)
    return 0


FORBIDDEN_HOSTS = S.FORBIDDEN_HOSTS          # one list, and now ONE SOURCE: score45_run
# derives it from pipeline/common/endpoint_guard.py (2026-11-29) instead of transcribing it.
# Still the same three hosts -- the closed pair by the shared table, the local endpoint by its
# id -- so no check-count pin in either file moved.  See score45_run.py for what that scan
# deliberately does NOT cover and what widening it would cost.
RETRY_CODES = S.RETRY_CODES
RETRIES = H.RETRIES
BACKOFF = H.BACKOFF
CONSECUTIVE_FAIL_ABORT = S.CONSECUTIVE_FAIL_ABORT
NIKUD = S.NIKUD
HEB = S.HEB

MUST_FAULT = ("fault-head", "fault-head-last-arm", "dead-items")  # scenarios whose WHOLE POINT is the abort

VERDICTS = ("present", "absent_candidate", "disputed", "unmeasured")
STRATA = ("clean", "control")
# The three spans the signer marked `not-hebrew-or-blank`.  p677:n13 is in the control stratum too
# but is the MISLOCATION control, not an absence control, so F1 is scored over these three only.
NOT_HEBREW_CONTROLS = ("p257:n3", "p399:n5", "p426:n1")

PROMPT = (
    "This image is a tight crop from a page of an 18th-century printed English book.\n"
    "Some crops like this one contain a short word printed in the Hebrew alphabet. Others contain "
    "no Hebrew at all: only Latin-alphabet text, a printer's rule or ornament, or part of the line "
    "above or below.\n"
    "Answer about THIS image only. Do not guess at what a crop like this usually holds.\n"
    "1. Does the image contain text in the Hebrew alphabet?\n"
    "2. If it does, write the Hebrew consonants that are printed, in the order they appear on the "
    "page. Write only what you can see.\n"
    "If the image contains no Hebrew-alphabet text, answer no. `no` is a complete and correct "
    "answer and needs no transcription.\n"
    "Reply with one JSON object and nothing else:\n"
    '{"hebrew_present": "yes" or "no", "consonants": "the consonants, or an empty string", '
    '"reason": "one short line"}'
)

CHECKS = 0

#: Checks a SEND runs that a dry run does not -- ZERO, and that is a property the two
#: mode-branching gates now assert about themselves rather than a hope.  It was 1: the disclosure
#: gate required two things of a send (the ride record, and an approver named on the new-pixel
#: record) and reported the pair in a single dry line, so the pre-call count was mode-dependent
#: and every dry run's printed pin was structurally one short of what a send produces.  The first
#: paid send ever attempted died on exactly that ("486 and the pin says 485") and sent nothing.
#: Deriving the printed pin by adding 1 would have fixed the number while leaving the pin
#: unverifiable by any mode that does not spend money; making the gate report one line per
#: precondition instead removes the asymmetry, so a dry run's own count IS the send's count and
#: the pin a dry run prints is a number a cheap run has already produced.
SEND_ONLY_CHECKS = 0


def chk(cond, msg):
    u"""Every assertion in this run goes through here, so the counter is live and the pin can bite."""
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(msg)


def canon(o):
    return S.canon(o)


def sha16_bytes(b):
    return S.sha16_bytes(b)


def sha16(o):
    return S.sha16_bytes(canon(o).encode("utf-8"))


HASH_RULE = ("sha256[:16] over the UTF-8 bytes of json.dumps(obj, sort_keys=True, "
             "separators=(\",\",\":\"), ensure_ascii=False)")


# A prefix-specific leak guard silently stopped covering the run when the route changed: the scan
# knew `sk-or-` (OpenRouter) and the run now also holds an Anthropic key, which begins `sk-ant-`,
# so a leak of THAT key would have passed a check that still read as green.
KEY_PREFIXES = ("sk-or-", "sk-ant-")
# A key VALUE is a prefix followed by secret-shaped material.  A bare prefix is prose: a record that
# documents the two prefixes in backticks must not be refused for naming them.  One pattern, derived
# from KEY_PREFIXES, so a prefix added there cannot miss the value check.
KEY_VALUE_RE = re.compile("(?:%s)[A-Za-z0-9_-]{16,}" % "|".join(re.escape(x) for x in KEY_PREFIXES))


def scan_for_leaks(text, what):
    u"""One predicate, two populations: the header before the calls and every record after them."""
    for h in FORBIDDEN_HOSTS:
        chk(h not in text, "forbidden host %s in %s" % (h, what))
    chk(not KEY_VALUE_RE.search(text), "key material in %s" % what)


def _nfc(t):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", t or "")).strip()


def bare_consonants(t):
    u"""The consonant skeleton: NFC, marks stripped, spaces collapsed.  The comparison unit for the
    SECONDARY analysis only -- nikud is a verdict of its own elsewhere and is never 'wrong' here."""
    return NIKUD.sub("", _nfc(t))


# --------------------------------------------------------------------------------- the registration
# Exactly ONE serialisation recipe for the lock's self-hash.  Lock 07f354144286024d does NOT
# recompute under the rule its own `hash_rule` field states (compact separators): it was written
# with indent=1, this lane's record convention, and its `hash_rule` text was inherited verbatim from
# its compact-serialised predecessor.  The bytes were never edited -- see record
# LOCKHASH_localizer45_07f_47dea2225dac6715.  The other three locks in the directory DO recompute
# under the stated rule through the same `sha16`, so this is one record's production, not the gate.
# It is NOT a loop over forms until one passes: a gate that tries until something matches cannot
# fail.  The recipe is named, and the other recipe is asserted to be genuinely wrong.
LOCK_HASH_FORM = "indent1"


def lock_hash_forms(body):
    u"""(the pinned recipe's digest, the compact recipe's digest).  Pure, so a test can mutate."""
    assert LOCK_HASH_FORM == "indent1"
    return (sha16_bytes(json.dumps(body, ensure_ascii=False, sort_keys=True,
                                   indent=1).encode("utf-8")), sha16(body))


def lock_hash_verdict(body, claimed):
    u"""(the pinned recipe reproduces `claimed`, the other recipe does NOT).  Both must be True.
    Pure, so the self-test can feed it a body whose compact form matches and watch it refuse."""
    pinned, compact = lock_hash_forms(body)
    return pinned == claimed, compact != claimed


def chk_ctrl_attempt(rec):
    u"""The pixel approval is checked for the attempt by NAME as well as the run approval: a yes to
    showing four crops on attempt 1 is not a yes to attempt 3."""
    chk(ATTEMPT in (rec.get("approves_attempts") or []),
        "%s licenses attempts %r and this is attempt %d"
        % (CTRL_APPROVAL.name, rec.get("approves_attempts"), ATTEMPT))


def load_lock():
    u"""GATE 0S: the lock recomputes to its own name, and nothing here is transcribed from it."""
    chk(LOCK_PATH.exists(), "GATE 0S: the methods lock %s is not on disk" % LOCK_PATH.name)
    rec = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    body = dict((k, v) for k, v in rec.items() if k != "self_sha16")
    got, compact = lock_hash_forms(body)
    ok_pinned, ok_negative = lock_hash_verdict(body, LOCK_SHA)
    chk(ok_pinned,
        "GATE 0S: %s recomputes to %s under indent=1, not %s -- the registered lock has been edited"
        % (LOCK_PATH.name, got, LOCK_SHA))
    chk(ok_negative,
        "GATE 0S: %s also matches under the compact form, so the pinned recipe (%s) no longer "
        "distinguishes it from the other and the pin proves nothing" % (LOCK_PATH.name,
                                                                         LOCK_HASH_FORM))
    chk(rec.get("self_sha16") == LOCK_SHA, "GATE 0S: %s's own self_sha16 is not %s"
        % (LOCK_PATH.name, LOCK_SHA))
    chk(rec["run"]["attempt"] == ATTEMPT,
        "GATE 0S: the lock registers attempt %r and this sender is attempt %d"
        % (rec["run"]["attempt"], ATTEMPT))
    chk(rec["run"]["population_digest_required"] == LOCK.PINNED_DIGEST,
        "GATE 0S: the lock requires population digest %r, and localizer45_lock pins %r -- two "
        "numbers for one population" % (rec["run"]["population_digest_required"],
                                        LOCK.PINNED_DIGEST))
    return rec


def run_params(lock):
    u"""The arms, the channel, the cap and the call count, READ OUT OF THE LOCK.

    Not module constants.  A sender holding its own copy of `ARMS` can send a different draw under a
    lock's numbers, and no artifact would show it: the lock's hash would still check, the call count
    would still be 90, and the arm names would sit in the record looking registered."""
    r = lock["run"]
    arms = list(r["arms"])
    chk(len(arms) == len(set(arms)) and len(arms) == 2,
        "the lock registers %r as its arms" % (arms,))
    chk(all(":batch" not in a for a in arms),
        "no :batch variants this run -- the lock says so and so does the standing rule")
    chk(list(r["channels"]) == ["bare"],
        "the lock registers channels %r; this sender only knows bare" % (r["channels"],))
    chk(int(r["draws_per_item"]) == 1, "the lock registers %r draws per item" % r["draws_per_item"])
    cap = int(r["max_tokens"])
    chk(cap == LOCK.MAX_TOKENS_PINNED and cap < H.MAX_TOKENS,
        "the cap in the lock is %d, the module pins %d, and the sender default is %d"
        % (cap, LOCK.MAX_TOKENS_PINNED, H.MAX_TOKENS))
    # The reasoning toggle, for the same reason as the arms and the cap: it changes what is SENT and
    # what is BILLED, so the sender does not hold its own copy of it.
    chk("reasoning_disabled_for" in r,
        "the lock registers no `reasoning_disabled_for`.  It is not optional and it does not "
        "default to empty: a sender that quietly sent no toggle under a lock written for one would "
        "reproduce the qwen cap fault and spend the attempt doing it.")
    off = list(r["reasoning_disabled_for"])
    chk(len(off) == len(set(off)), "the lock names an arm twice in reasoning_disabled_for: %r" % off)
    for nm in off:
        chk(nm in arms,
            "the lock disables reasoning for %r, which is not one of its arms %r.  A name that "
            "matches no arm disables reasoning on NOTHING and the run would silently send the "
            "payload that faulted, which is the whole thing this lock exists to change." % (nm, arms))
    return arms, cap, int(r["calls"]), tuple(off)


# ----------------------------------------------------------------------------------- the population
def _row_clean(r):
    return {"span_id": r["span_id"], "stratum": "clean",
            "page_file": r["page_file"], "page_printed": r["page_printed"],
            "crop_file": r["crop_file"], "crop_sha16": r["crop_sha16"],
            "signature": r.get("signature"), "signature_full": r.get("signature_full"),
            # Carried, not dropped: Chris asked for "the old string kept in the record", and the
            # record is this row.  None on the 36 rows no correction touches, which is the honest
            # value -- an absent key would make "not corrected" and "field not built yet"
            # indistinguishable downstream.
            "signature_corrected": r.get("signature_corrected"),
            "signer_fault_october": None, "candidate_shown_to_the_signer": None}


def _row_control(r):
    om = r.get("october_mark") or {}
    return {"span_id": r["span_id"], "stratum": "control",
            "page_file": r["file_page"], "page_printed": r["printed_page"],
            "crop_file": r["crop_file"], "crop_sha16": r["crop_sha16"],
            # NO SIGNED STRING, and the field says so rather than holding an empty string: pass 1
            # recorded `complete: false` for all four, so the secondary comparison is undefined for
            # them and must not quietly score as a miss against "".
            "signature": None, "signature_full": None, "signature_corrected": None,
            "signer_fault_october": om.get("fault") or om.get("note") or "marked 2026-10-04",
            "candidate_shown_to_the_signer": om.get("candidate_shown_to_the_signer")}


def population_rows():
    u"""The 45 rows: 41 from the approved scoring sheet, 4 from the controls sheet.

    DERIVED from the lock's own population() -- which derives the clean set from the sheet and the
    law-8 sidecar and asserts the refusal set has not moved -- and then matched against the two
    sheets.  A hand-copied list of 45 ids is a snapshot pin and a snapshot pin cannot tell a
    legitimate change from a mistake."""
    clean_ids, ctrl_ids = LOCK.population()
    sheet = json.loads(CLEAN_SHEET.read_text(encoding="utf-8"))
    chk(sha16_bytes(CLEAN_SHEET.read_bytes()) == CLEAN_SHEET_BYTES_SHA,
        "the approved scoring sheet's bytes are %s, not the approved %s"
        % (sha16_bytes(CLEAN_SHEET.read_bytes()), CLEAN_SHEET_BYTES_SHA))
    # THE FIVE OVERTURNED SIGNED STRINGS, joined here and not edited into the sheet above.
    # Chris, 2026-12-06, item 1.  The bytes check immediately above is the reason the join has to
    # be a join: those bytes are the name of his approval, so correcting a signature inside the
    # file would fail that very check, and "fixing" the check to match would discard the approval.
    # SIGC.apply_all refuses unless every one of its five spans is present AND still carries the
    # exact string being superseded, so a sheet rebuild that changed a signature aborts here
    # rather than scoring half-corrected.  All five are in the sendable clean 41.
    _srows = SIGC.apply_all(sheet["rows"])
    _ncorr = sum(1 for r in _srows if "signature_corrected" in r)
    chk(_ncorr == len(SIGC.CORRECTIONS),
        "the signature corrections joined %d of %d rows" % (_ncorr, len(SIGC.CORRECTIONS)))
    _was = set(c["was"] for c in SIGC.CORRECTIONS.values())
    chk(not [r for r in _srows if r.get("signature") in _was or r.get("signature_full") in _was],
        "a superseded signed string survived the join: later runs would score the overturned "
        "truth while this record says the correction was applied")
    by_id = dict((r["span_id"], r) for r in _srows)
    chk(set(clean_ids) <= set(by_id), "law-8 sendable ids missing from the sheet: %r"
        % sorted(set(clean_ids) - set(by_id)))
    chk(CTRL_SHEET.exists(), "the controls sheet %s is not on disk" % CTRL_SHEET.name)
    csheet = json.loads(CTRL_SHEET.read_text(encoding="utf-8"))
    # The ruled sheet is identified by its CONTENT, not by the name it is filed under: recompute
    # the sheet's own self_sha16 under its own stated hash rule and require the ruling's id.  A
    # filename is a label a rebuild can reuse; this cannot be satisfied by renaming a file.
    _cclaim = csheet.get("self_sha16")
    _cbody = dict(csheet)
    _cbody.pop("self_sha16", None)
    chk(sha16(_cbody) == CTRL_SHEET_RULED,
        "the controls half on disk hashes to %s under its own hash rule and the ruling of "
        "2026-11-26 names sheet %s.  These are not the same sheet."
        % (sha16(_cbody), CTRL_SHEET_RULED))
    chk(_cclaim == CTRL_SHEET_RULED,
        "the controls half CLAIMS self_sha16 %r and the ruling names %s"
        % (_cclaim, CTRL_SHEET_RULED))
    cby_id = dict((r["span_id"], r) for r in csheet["rows"])
    chk(sorted(cby_id) == sorted(ctrl_ids),
        "the controls sheet holds %r and the lock's control stratum is %r"
        % (sorted(cby_id), sorted(ctrl_ids)))
    rows = [_row_clean(by_id[i]) for i in clean_ids] + [_row_control(cby_id[i]) for i in ctrl_ids]
    for r in rows:
        chk(r["page_printed"] == r["page_file"] - PRINTED_OFFSET,
            "%s: printed %r is not file %r minus %d"
            % (r["span_id"], r["page_printed"], r["page_file"], PRINTED_OFFSET))
        chk(r["crop_file"].endswith(diag.OFFNET_SUFFIX),
            "%s: %s is not an A2 span-box crop" % (r["span_id"], r["crop_file"]))
        chk("A1_notebox" not in r["crop_file"], "%s: a note-box crop is in the plan" % r["span_id"])
    chk(len(rows) == len(set(x["span_id"] for x in rows)), "a span is in the population twice")
    return rows


def population_digest(rows):
    u"""sha16 over the REALIZED bytes of the crops, keyed by span.  The lock's own recipe, over the
    rows this sender built -- so a crop recut, renamed or re-padded moves it and the run aborts."""
    items = sorted([r["span_id"], S.stream_sha16(CROPS / r["crop_file"])] for r in rows)
    return sha16(items), items


def gate_population(rows, lock):
    dig, items = population_digest(rows)
    n_clean = sum(1 for r in rows if r["stratum"] == "clean")
    n_ctrl = sum(1 for r in rows if r["stratum"] == "control")
    chk(len(rows) == lock["population"]["n_spans"],
        "F5: %d spans in the plan, %d registered" % (len(rows), lock["population"]["n_spans"]))
    chk(n_clean == lock["population"]["strata"]["clean"]["n"]
        and n_ctrl == lock["population"]["strata"]["control"]["n"],
        "F5: strata are %d clean / %d control; the lock registers %d / %d"
        % (n_clean, n_ctrl, lock["population"]["strata"]["clean"]["n"],
           lock["population"]["strata"]["control"]["n"]))
    chk(dig == lock["run"]["population_digest_required"],
        "F5: the population digest is %s, not the registered %s.  Something about the 45 crops "
        "changed.  The run is UNSCOREABLE against this lock -- write a new lock, never repin."
        % (dig, lock["run"]["population_digest_required"]))
    # The sheet's row for each clean span claims a crop hash.  Compared against the file, because
    # the row's claim and the bytes an arm is shown are two different things.
    byid = dict(items)
    for r in rows:
        if r["stratum"] == "clean":
            chk(byid[r["span_id"]] == r["crop_sha16"],
                "%s: the file hashes to %s and the sheet says %s"
                % (r["span_id"], byid[r["span_id"]], r["crop_sha16"]))
    return dig


def gate_law8(rows, lock):
    u"""Law 8 twice over: the refusal set over the sheet is still the pinned four, and none of the 45
    is refused.  The lock's population() asserts the first; this asserts the second, over the rows
    actually planned, because the plan is what reaches the wire."""
    flags = SR.load_span_flags(str(A / SR.SIDECAR_NAME))
    ids = [r["span_id"] for r in rows]
    sendable, refused = SR.partition(ids, flags)
    chk(not refused,
        "law 8 refuses %r out of the planned population.  A refusal set that eats part of the "
        "draw moves the denominators: re-measure free, write a new lock." % sorted(refused))
    chk(sorted(sendable) == sorted(ids), "law 8's sendable set is not the planned set")
    chk(lock["population"]["law_8"]["refused_in_this_draw"] == 0,
        "the lock registers %r refusals in this draw"
        % lock["population"]["law_8"]["refused_in_this_draw"])
    return sorted(refused)


def gate_sealed(rows, lock):
    u"""0 of the 45 sit on a sealed page, measured 2026-11-22 and re-measured here.

    SEALED pages are spent: never re-scored, never opened.  This gate is not a formality -- it is
    the one check that keeps a presence draw from becoming a re-score of ratified work."""
    sealed = sealed_pages()
    on = sorted(r["span_id"] for r in rows if r["page_file"] in sealed)
    chk(not on, "sealed pages intersected by the draw: %r -- SEALED is spent, the run does not go"
                % on)
    chk(lock["population"]["sealed_pages_intersected"] == 0,
        "the lock registers %r sealed intersections"
        % lock["population"]["sealed_pages_intersected"])
    # The registered 0 above is a PREDICTION I wrote into the lock; the `chk` before it is the
    # measurement, and it is now taken over all fifteen pages rather than the ten a span table
    # knows about.  Both are kept and they are not the same claim.
    chk(len(sealed) == SB.PINNED_UNION,
        "the sealed union is %d pages, not the %d pinned in sealed_boundary"
        % (len(sealed), SB.PINNED_UNION))
    return sorted(sealed)


def sealed_pages():
    u"""Every page ANY record calls sealed -- fifteen -- from sealed_boundary.py.

    The first version of this function derived the boundary from the keys of SEALED_TRUTH, which is
    a SPAN table: ten pages, five short of the page-level record, and four of the five missing ones
    (129, 206, 478, 543) are pages the DRAW did not exclude either.  A boundary each consumer
    re-derives is one consumer away from a page being spent twice.  See sealed_boundary.py for the
    three records and why the union is not a compromise: over-excluding costs one unsent span,
    under-excluding re-opens ratified work, and those errors are not the same size.

    An unreadable record raises there.  An unreadable boundary is not an empty one."""
    return SB.union()


# ---------------------------------------------------------------------------------------- the gates
#: THE THREE SCOPES AN APPROVAL BINDS.  An approval record here is not a yes to a script; it is a
#: yes to a named run at a named price on named attempt.  APPROVAL_controls4_3ac8580c8853b9f5 binds
#: all three in its own words:
#:
#:    attempt   `approves_attempts: [1]`, and `not_licensed`: "any further attempt on these crops"
#:    run       `licenses.run`: "the presence draw registered in
#:              PREDICTIONS_localizer45_bf942e009e51c71e.json"
#:    price     `what_was_approved[1]`: "the spend of about $0.145 ... ceiling $0.72"
#:
#: Until this commit the gate checked the FIRST ONLY.  That is not a small omission: the attempt
#: number is the one term of the three that did not move.  The run of 2026-11-30
#: (LOCALIZER45_send_9c3992c800636c56) executed under lock 1ba83cb786a4a604 against a registered
#: ceiling of $1.13, while this record names lock bf942e009e51c71e and $0.72 -- and the gate passed
#: it, because 1 was in [1].  The spend itself was authorised (Chris approved the cap change and
#: $1.50 in total on 2026-11-30), so nothing was spent that no one allowed; what was wrong is that
#: the gate's pass had no basis.  A gate that checks the one field nobody changes is decoration.
#:
#: WHY EQUALITY ON THE LOCK AND NOT A CHAIN-WALK.  The locks carry a typed `supersedes.lock_self_sha16`
#: and the running lock does descend from the approved one: 1ba83cb786a4a604 -> a86bb34963bc2183 ->
#: bf942e009e51c71e.  Admitting a descendant is tempting and it is exactly wrong, because that chain
#: IS the defect: the ceiling went $0.72 -> $1.12 -> $1.13 along it, one supersession at a time, each
#: with a reason.  A gate that follows the chain re-admits every raise it was built to catch.  So the
#: check is equality, and the chain is REPORTED in the refusal instead, so a reader is told precisely
#: what has to be re-approved rather than left to diff two locks.
#:
#: WHY AN UNSTATED SCOPE IS A REFUSAL AND NOT A PASS.  This record states its lock and its ceiling in
#: PROSE.  A gate must not parse prose -- a regex over an English sentence is a model of what a human
#: meant, and the whole point of a gate is that it is not one.  So the typed fields are REQUIRED, and
#: a record that lacks them is refused with its own prose quoted back.  That refuses the existing
#: record, which is the correct outcome and not a bug in this fix: it predates the typed scope, so
#: the next paid run needs a fresh record that names its lock and its ceiling in fields.  Silence is
#: not consent, and the direction of the error matters: refusing a licensed run costs a round trip,
#: passing an unlicensed one spends Chris's money on his behalf without his sentence behind it.
APPROVAL_SCOPES = ("attempt", "lock", "ceiling")


def approval_scopes(rec, attempt, lock_sha, ceiling_registered, chain=()):
    u"""The three scopes, each as its own decidable proposition.  Pure: no files, no globals.

    Returns one dict per scope in `APPROVAL_SCOPES` order, every one carrying what the record
    approved and what the run is actually doing, so the run header can store the comparison and not
    just its verdict.  `chain` is the running lock's supersession ancestry, newest first; it is
    reported, never followed.
    """
    out = []

    lic = rec.get("licenses") or {}
    appr_att = rec.get("approves_attempts") or []
    out.append({
        "scope": "attempt", "approved": list(appr_att), "running": attempt,
        "ok": attempt in appr_att,
        "why": "%r licenses attempts %r and this is attempt %r.  A yes to one spend is not a yes to "
               "the next one on the same crops." % (rec.get("kind") or "the approval record",
                                                    list(appr_att), attempt)})

    appr_lock = rec.get("approves_lock_self_sha16")
    out.append({
        "scope": "lock", "approved": appr_lock, "running": lock_sha,
        "ok": bool(appr_lock) and appr_lock == lock_sha,
        "chain_reported_not_followed": list(chain),
        "why": ("the record states no `approves_lock_self_sha16`.  It names its run in prose -- "
                "licenses.run = %r -- and a gate does not read prose.  A fresh record naming the "
                "lock in a field is what licenses this run." % (lic.get("run"),))
               if not appr_lock else
               ("the record licenses lock %s and this run is under %s.%s  A lock is the registered "
                "question, the population, the cap and the price; a different lock is a different "
                "run." % (appr_lock, lock_sha,
                          ("  The running lock descends from the approved one through %d "
                           "supersession(s) (%s), which is reported and NOT accepted: the ceiling "
                           "was raised along that chain." % (len(chain), " -> ".join(chain)))
                          if appr_lock in chain else ""))})

    appr_ceil = rec.get("approves_ceiling_usd")
    try:
        ceil_ok = appr_ceil is not None and float(appr_ceil) + 1e-9 >= float(ceiling_registered)
    except (TypeError, ValueError):
        appr_ceil, ceil_ok = None, False
    out.append({
        "scope": "ceiling", "approved": appr_ceil, "running": ceiling_registered,
        "ok": bool(ceil_ok),
        "direction": "approved >= registered.  A bound has a direction: the run's ceiling must fit "
                     "inside the approved one, and `gate_ceiling` separately holds recomputed <= "
                     "registered, so the two together give approved >= recomputed.",
        "why": ("the record states no `approves_ceiling_usd`.  It names its price in prose -- "
                "what_was_approved = %r -- and a gate does not read prose."
                % (rec.get("what_was_approved"),))
               if appr_ceil is None else
               ("the record approves a ceiling of $%s and this run registers $%s.  An approved "
                "price is a bound, so a run may cost less than it and may not be allowed to cost "
                "more." % (appr_ceil, ceiling_registered))})

    assert [o["scope"] for o in out] == list(APPROVAL_SCOPES)
    return out


def lock_chain(lock, root):
    u"""The running lock's ancestry by typed `supersedes.lock_self_sha16`, newest first.

    Read from the lock dict in hand plus the records on disk, and bounded: a cycle or a missing file
    stops the walk rather than raising, because this is REPORTING for a refusal message and a gate
    must not be able to fail on the way to saying no.
    """
    chain, seen, cur = [], set(), lock
    for _ in range(8):
        nxt = ((cur.get("supersedes") or {}).get("lock_self_sha16")
               if isinstance(cur, dict) else None)
        if not nxt or nxt in seen:
            break
        chain.append(nxt)
        seen.add(nxt)
        p = root / ("PREDICTIONS_localizer45_%s.json" % nxt)
        if not p.exists():
            break
        try:
            cur = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            break
    return chain


def gate_disclosure(dry, rows, lock):
    u"""The two disclosure legs of the ruling of 2026-11-26, checked separately.

    Reported in a dry run, FATAL for a send.
      NEW PIXELS -- the four controls.  A record over the ruled sheet 3ac8580c8853b9f5, naming it by
      the id the ruling names, licensing THIS attempt.
      THE 41 -- already disclosed, not reshown.  The earlier yes has to exist, and the crops it
      approved have to be these crops: approved bytes -> sheet rows -> crop files, every link
      checked and the riding crops COUNTED.  "Rides on an earlier approval" is a claim about 41
      specific crops, and an uncounted claim is prose.

    What this gate does NOT assert: that the spend is approved.  Chris, 2026-11-26 item 4 -- nothing
    is sent until the second sitting is ingested and he approves the spend.  Disclosure is about
    which pixels a human has seen; the spend is a separate yes.  So attempt scope is checked on the
    NEW-PIXEL record, which is this draw's own disclosure, and NOT on the ride record, whose attempt
    list ([3]) belongs to the score45 run it was written for.  Borrowing that attempt list would be
    exactly the laundering the attempt check exists to stop."""
    clean = [r for r in rows if r["stratum"] == "clean"]
    state = {"ruling": "2026-11-26: the 4-row sheet carries the new pixels; the 41 ride by hash",
             "sheet45_required": False,
             "controls_sheet": CTRL_SHEET.name if CTRL_SHEET.exists() else None,
             "controls_sheet_self_sha16": CTRL_SHEET_RULED,
             "controls_sheet_bytes_sha16":
                 sha16_bytes(CTRL_SHEET.read_bytes()) if CTRL_SHEET.exists() else None,
             "approval": None, "by": None, "on": None,
             # The three scopes land in the run header as the COMPARISON, approved against running,
             # per scope -- not as a verdict.  A gate that asserts and stores nothing leaves the
             # next reader re-deriving what it weighed, and a measurement not persisted is a
             # comment.  None here means the gate never reached them, which is itself the record.
             "scopes": None, "scopes_bind": list(APPROVAL_SCOPES),
             "ride_approval": None, "ride_by": None, "ride_on": None, "ride_doc": RIDE_DOC,
             "n_riding": len(clean), "n_riding_hash_equal": 0}

    # ---- leg 2, the 41.  Free, and it is the leg the ruling moved.  population_rows() has already
    # pinned the approved sheet's BYTES and hashed every clean crop file against its row; this
    # re-reads the approved sheet and asserts the correspondence the ruling rests on, by id, with a
    # count.  A count the gate prints is the difference between a checked ride and a described one.
    sheet = json.loads(CLEAN_SHEET.read_text(encoding="utf-8"))
    recorded = dict((r["span_id"], r["crop_sha16"]) for r in sheet["rows"])
    n = 0
    for r in clean:
        chk(r["span_id"] in recorded,
            "%s rides on the earlier approval and is not in the approved sheet %s"
            % (r["span_id"], CLEAN_SHEET.name))
        chk(recorded[r["span_id"]] == r["crop_sha16"],
            "%s: the approved sheet recorded crop %s and this plan carries %s.  The ride is by "
            "RECORDED HASH EQUALITY and these are not equal -- the pixels are not the approved "
            "pixels, so this crop is new disclosure and needs a sheet."
            % (r["span_id"], recorded[r["span_id"]], r["crop_sha16"]))
        n += 1
    state["n_riding_hash_equal"] = n
    chk(n == len(clean) and n > 0,
        "the ride was verified for %d of %d clean crops" % (n, len(clean)))
    if RIDE_APPROVAL.exists():
        rr = json.loads(RIDE_APPROVAL.read_text(encoding="utf-8"))
        chk(rr.get("approves_sheet_bytes_sha16") == CLEAN_SHEET_BYTES_SHA,
            "%s approves sheet bytes %r and the 41 ride on %s"
            % (RIDE_APPROVAL.name, rr.get("approves_sheet_bytes_sha16"), CLEAN_SHEET_BYTES_SHA))
        chk(rr.get("approves_sheet_file") == LOCK.SHEET41,
            "%s approves sheet file %r, not %s"
            % (RIDE_APPROVAL.name, rr.get("approves_sheet_file"), LOCK.SHEET41))
        chk(bool(rr.get("by")) and bool(rr.get("on")),
            "%s names no approver or no date" % RIDE_APPROVAL.name)
        chk((rr.get("disclosure_basis") or {}).get("pixels_new") is False,
            "%s does not record pixels_new=false, so it cannot be the approval 41 already-disclosed "
            "crops ride on" % RIDE_APPROVAL.name)
        state.update(ride_approval=RIDE_APPROVAL.name, ride_by=rr.get("by"), ride_on=rr.get("on"))

    # ---- leg 1, the four new crops.
    if CTRL_APPROVAL.exists():
        rec = json.loads(CTRL_APPROVAL.read_text(encoding="utf-8"))
        chk(rec.get("approves_sheet_self_sha16") == CTRL_SHEET_RULED,
            "%s names new-disclosure sheet %r and the ruling of 2026-11-26 is for %s"
            % (CTRL_APPROVAL.name, rec.get("approves_sheet_self_sha16"), CTRL_SHEET_RULED))
        chk(rec.get("approves_sheet_bytes_sha16") == state["controls_sheet_bytes_sha16"],
            "%s approves controls-sheet bytes %r and the sheet on disk hashes to %r"
            % (CTRL_APPROVAL.name, rec.get("approves_sheet_bytes_sha16"),
               state["controls_sheet_bytes_sha16"]))
        chk(rec.get("approves_cut_digest") == CUT,
            "%s approves cut %r, not %s -- the approved crops are not these crops"
            % (CTRL_APPROVAL.name, rec.get("approves_cut_digest"), CUT))
        chk(bool(rec.get("by")) and bool(rec.get("on")),
            "%s names no approver or no date" % CTRL_APPROVAL.name)
        # Attempt is checked on THIS record too, by name.  The attempt/lock/ceiling scopes are
        # weighed on RUN_APPROVAL below; a pixel approval for attempt 1 is not one for attempt 3.
        chk_ctrl_attempt(rec)
        state.update(approval=CTRL_APPROVAL.name, by=rec.get("by"), on=rec.get("on"))

    # ---- the approval of the RUN itself: attempt, lock, ceiling.  Before `_before` so the mode
    # symmetry assertion below keeps holding unchanged.
    state.update(run_approval=None, scopes=None)
    if RUN_APPROVAL.exists():
        rrec = json.loads(RUN_APPROVAL.read_text(encoding="utf-8"))
        _rbody = dict((k, v) for k, v in rrec.items() if k != "self_sha16")
        chk(sha16_bytes(json.dumps(_rbody, ensure_ascii=False, sort_keys=True,
                                   indent=1).encode("utf-8")) == RUN_APPROVAL_SHA
            and rrec.get("self_sha16") == RUN_APPROVAL_SHA,
            "%s does not self-hash to its pinned name %s under indent=1: the approval has been "
            "edited, or is not the record that was pinned" % (RUN_APPROVAL.name, RUN_APPROVAL_SHA))
        chk(bool(rrec.get("by")) and bool(rrec.get("on")),
            "%s names no approver or no date" % RUN_APPROVAL.name)
        # ARITY FIRST: a helper that returned two scopes instead of three would silently reduce
        # this gate to the omission it replaces, and a loop over a short list raises nothing.
        scopes = approval_scopes(rrec, ATTEMPT, LOCK_SHA,
                                 (lock.get("cost") or {}).get("ceiling_usd"),
                                 lock_chain(lock, A))
        chk(len(scopes) == len(APPROVAL_SCOPES) == 3,
            "the approval gate weighed %d scopes, not the %d it binds" % (len(scopes),
                                                                          len(APPROVAL_SCOPES)))
        for sc in scopes:
            chk(sc["ok"], "%s does not license this run on scope %r: %s"
                          % (RUN_APPROVAL.name, sc["scope"], sc["why"]))
        state.update(run_approval=RUN_APPROVAL.name, scopes=scopes)
    # ONE check in both modes (not send-only), so the pre-call count stays mode-independent.
    chk(RUN_APPROVAL.exists() if not dry else True,
        "NOT APPROVED: %s is not on disk.  What is wanted is the record of Chris's yes to the RUN, "
        "in typed fields and not prose: approves_attempts including %d, "
        "approves_lock_self_sha16=%s, approves_ceiling_usd >= the lock's registered ceiling, by, on."
        % (RUN_APPROVAL.name, ATTEMPT, LOCK_SHA))

    _before = CHECKS
    if dry:
        # TWO reported lines, one for each thing a send REQUIRES, so this gate spends the same
        # number of checks either way.  A single combined line made the pre-call count
        # mode-dependent, which made the dry run's printed pin unusable for the send it was
        # printed for.  Reporting the two propositions separately is also the better dry run:
        # each precondition is named with its own answer instead of being summarised.
        chk(True, "disclosure (dry: reported, not fatal): the 41 ride on %r, present=%s, %d of %d "
                  "riding crops hash-equal to the approved sheet"
                  % (RIDE_APPROVAL.name, RIDE_APPROVAL.exists(), n, len(clean)))
        chk(True, "disclosure (dry: reported, not fatal): new-pixel record=%r, approver=%r"
                  % (state["approval"], state.get("by")))
    else:
        chk(RIDE_APPROVAL.exists(),
            "NOT APPROVED: the 41 ride on an earlier approval and %s is not on disk.  The ride is "
            "by recorded hash equality (ruling of 2026-11-26) and hash equality to a sheet nobody "
            "is recorded as having approved licenses nothing." % RIDE_APPROVAL.name)
        chk(state["approval"] is not None and state["by"] is not None,
            "NOT APPROVED: the four control crops are new disclosure (lock P4) and %s does not "
            "exist or names no approver.  The ruling of 2026-11-26 settles WHICH sheet the yes is "
            "over -- %s, by its own self_sha16 %s -- and no 45-row sheet is needed.  What is still "
            "wanted is the record of the yes: approves_sheet_self_sha16=%s, "
            "approves_sheet_bytes_sha16=%s, approves_cut_digest=%s, approves_attempts including "
            "%d, by, on.  Chris approves the crops on what they SHOW."
            % (CTRL_APPROVAL.name, CTRL_SHEET.name, CTRL_SHEET_RULED, CTRL_SHEET_RULED,
               state["controls_sheet_bytes_sha16"], CUT, ATTEMPT))
    # THIS is where the pre-call count USED to differ by mode, and it was the only place it did: a
    # send spent two checks here where a dry run spent one.  So the pin a dry run printed was
    # always one short of what a send produces, and the first send ever attempted died on its own
    # pin ("486 and the pin says 485") having sent nothing.  The pin was right to bite -- a count
    # it cannot produce is not a weak pin -- but the number it told me to use was advice about a
    # different mode.  The dry branch now reports one line per precondition, matching the send's
    # two checks one for one, so the count is mode-independent and this assertion is what says so.
    # It is deliberately NOT written as `1 if dry else 2`: that form would let the asymmetry back
    # in by agreeing with it.
    chk(CHECKS - _before == 2 + SEND_ONLY_CHECKS,
        "the disclosure gate spent %d checks in %s mode, not %d -- it is the gate that used to be "
        "mode-asymmetric, and SEND_ONLY_CHECKS=%d is the claim that it no longer is"
        % (CHECKS - _before, "dry" if dry else "send", 2 + SEND_ONLY_CHECKS, SEND_ONLY_CHECKS))
    return state

def gate_sitting2(dry):
    u"""Chris's own precondition: the second sitting is INGESTED before the first paid call.

    The checkable form is the layer manifest `sitting2_signed_layer.py` writes from accepted rows.
    Reported in a dry run, fatal for a send.  It is a real gate and not a formality: the sitting
    changes which spans carry a signed string, which is what the secondary analysis compares to."""
    mans = sorted(p for p in A.glob(SITTING2_MANIFEST_PREFIX + "*.json"))
    state = {"manifest": None, "layer": None, "layer_rows": None}
    if mans:
        chk(len(mans) == 1, "more than one sitting-2 layer manifest: %r" % [p.name for p in mans])
        rec = json.loads(mans[0].read_text(encoding="utf-8"))
        state["manifest"] = mans[0].name
        lay = rec.get("layer") or rec.get("layer_file")
        # `layer` is a MAPPING in the shape sitting2_signed_layer actually writes --
        # {"file", "name_sha16", "bytes_sha16", "spans", "glyphs"} -- and this branch was written
        # against a guessed string.  Nothing could reach it until the sitting was held, so it ran
        # for the first time on 2026-11-29 and raised TypeError on `A / lay`, after every other
        # gate had passed.  Both shapes are read now, and the mapping's digest is USED: the gate
        # asks whether this manifest describes the layer on disk, not merely whether a file of
        # that name exists.  An existence test would pass over a layer rebuilt from other verdicts.
        if isinstance(lay, dict):
            lay_name, want_bytes = lay.get("file"), lay.get("bytes_sha16")
        else:
            lay_name, want_bytes = lay, None
        state["layer"] = lay_name
        p = A / lay_name if lay_name else None
        chk(p is not None and p.exists(),
            "%s names layer %r, which is not on disk" % (mans[0].name, lay_name))
        state["layer_rows"] = sum(1 for l in io.open(str(p), encoding="utf-8") if l.strip())
        state["layer_bytes_sha16"] = sha16_bytes(p.read_bytes())
        state["layer_bytes_sha16_claimed"] = want_bytes
        chk(want_bytes is not None,
            "%s carries no bytes_sha16 for its layer, so nothing here can tell that layer from "
            "another file of the same name" % mans[0].name)
        chk(state["layer_bytes_sha16"] == want_bytes,
            "%s describes a layer whose bytes are %s, but %s on disk hashes to %s -- the manifest "
            "and the layer are not the same document"
            % (mans[0].name, want_bytes, lay_name, state["layer_bytes_sha16"]))
    _before = CHECKS
    if dry:
        chk(True, "sitting-2 gate evaluated (dry: reported, not fatal): manifest=%r"
                  % state["manifest"])
    else:
        chk(state["manifest"] is not None,
            "the second sitting is not ingested: no %s*.json in %s.  Chris's condition for this "
            "spend, and the honest order -- the sitting's verdicts change which spans carry a "
            "signed string." % (SITTING2_MANIFEST_PREFIX, A))
    # This gate is SYMMETRIC -- one check either way -- which is the same claim SEND_ONLY_CHECKS=0
    # makes about the pre-call path as a whole.  It is a claim about THIS branch too, so it is
    # enforced here and not only at the disclosure gate: if a send-only check is ever added below,
    # this fires rather than the next paid run dying on its pin after the dry run told it a number
    # no send can produce.
    chk(CHECKS - _before == 1 + SEND_ONLY_CHECKS,
        "the sitting-2 gate spent %d checks in %s mode, not %d; both mode-branching gates must "
        "spend the same in either mode or a dry run's printed pin is not a pin a send can meet"
        % (CHECKS - _before, "dry" if dry else "send", 1 + SEND_ONLY_CHECKS))
    return state


def gate_endpoint(mode, stub_url, payloads, arms, urls):
    u"""The endpoint is a ROLE and a hostport, and both are recorded.

    `mode` is a required argument with no default.  A sender that can infer its own endpoint can
    infer the wrong one, and the one artifact that would show it is the one the run writes.

    `arms` and `urls` (arm -> URL) are required and passed in by the caller.  The run has TWO send
    hosts now, so the old single-host gate (`host == "openrouter.ai"`) was wrong in both directions:
    it would have refused the Anthropic arm, and had it been loosened to a bare allow-list it would
    have passed a run whose Anthropic arm was silently re-pointed at OpenRouter.  The send gate is
    therefore per arm: the set of hosts the arms REQUIRE (from the route table) must equal the set
    the payloads WILL BE SENT to (from `urls`), each arm's own URL must be its own route's, and
    every host must be in the explicit allow-list.  Anything else fails."""
    chk(mode in ("send", "stub"), "endpoint mode %r" % mode)
    chk(set(urls) == set(arms) == set(p["arm"] for p in payloads),
        "GATE 6: the arms (%s), the URL table (%s) and the payloads' arms disagree"
        % (sorted(arms), sorted(urls)))
    hosts = set(urlparse(urls[a]).hostname for a in arms)
    if mode == "send":
        required = set(route_of(a)["host"] for a in arms)
        chk(required == hosts, "GATE 6: the arms require hosts %s and the payloads go to %s"
            % (sorted(required), sorted(hosts)))
        chk(hosts <= SEND_HOST_ALLOWLIST, "GATE 6: a send host outside the allow-list: %s"
            % sorted(hosts - SEND_HOST_ALLOWLIST))
        for a in arms:
            chk(urls[a] == route_of(a)["url"], "GATE 6: arm %s would be sent to %r, its route is %r"
                % (a, urls[a], route_of(a)["url"]))
    else:
        chk(hosts == {STUB_HOST}, "GATE 6: the stub endpoint is %s, not %s"
            % (sorted(hosts), STUB_HOST))
        chk(all(urlparse(urls[a]).port not in (None, 0) for a in arms),
            "the stub endpoint has no port: %r" % sorted(urls.values()))
        chk(all(_hostport(urls[a]) == _hostport(stub_url) for a in arms),
            "GATE 6: an arm's stub URL is not on the stub server %s" % _hostport(stub_url))
    # GATE 5, on the constant that actually exists.  The first version of this line read
    # `diag.APERTURE`, which is not an attribute of that module: it raised AttributeError on the
    # first stub run, after every gate had passed.  A check that names something that is not there
    # is not a weak check, it is no check -- and the only thing that found it was running the
    # module.  OFFNET_SUFFIX is the licence Chris gave in his own words ("A2 span-box crops only"),
    # so pinning its value pins the aperture that is allowed off the network.
    chk(diag.OFFNET_SUFFIX == "_A2_spanbox.png",
        "GATE 5: the only aperture licensed off the network is %r, which is not the A2 span box"
        % diag.OFFNET_SUFFIX)
    blob = "\n".join(canon(p["body"]) + p["row"]["crop_file"] for p in payloads)
    chk("A1_notebox" not in blob, "GATE 5: A1_notebox referenced in a constructed payload")
    scan_for_leaks(blob + " ".join(urls[a] for a in arms),
                   "the constructed payloads and the endpoint")
    chk(all(p["row"]["crop_file"].endswith(diag.OFFNET_SUFFIX) for p in payloads),
        "a payload carries a crop that is not an A2 span box")
    # `url_host` stays ONE string (the journal key hashes it): the sorted hosts, comma-joined, which
    # is the bare host in a stub run and moves the key in a send run only if the route set moves.
    return {"role": mode,
            "hostport": ",".join(sorted(set(_hostport(urls[a]) for a in arms))),
            "url_host": ",".join(sorted(hosts)),
            "by_arm": dict((a, {"host": urlparse(urls[a]).hostname, "url": urls[a]})
                           for a in arms)}


def gate_counts(payloads, rows, arms, lock):
    n_expected = len(rows) * len(arms)
    chk(len(payloads) == n_expected,
        "call count %d != %d spans x %d arms" % (len(payloads), len(rows), len(arms)))
    chk(len(payloads) == lock["run"]["calls"],
        "F5: %d calls planned, %d registered" % (len(payloads), lock["run"]["calls"]))
    per_arm = {}
    for p in payloads:
        per_arm[p["arm"]] = per_arm.get(p["arm"], 0) + 1
    chk(sorted(per_arm) == sorted(arms) and len(set(per_arm.values())) == 1,
        "the arms do not carry equal passes: %r" % per_arm)
    chk(len(set((p["arm"], p["row"]["span_id"]) for p in payloads)) == n_expected,
        "a (span, arm) pair is planned twice -- one draw per item is the registered design")
    return n_expected


def gate_ceiling(lock, n_calls, cap):
    u"""The ceiling is priced by the REGISTERED parameter, not by the expected case.

    An expected value is not a bound, and a bound computed from a cap nobody pinned is decoration.
    So: every call running to the cap, at the lock's own measured max prompt, against the ceiling
    the lock registers.  If the arithmetic exceeds what was registered, the run does not go."""
    cost = lock["cost"]
    m = cost["measured_bare_per_arm"]
    # list prices back out of the lock's own ceiling sentence: opus at $4e-6 prompt, $2e-5 out.
    opus = [k for k in m if "opus" in k][0]
    other = [k for k in m if k != opus][0]
    pmax = m[opus]["prompt_tokens_min_med_max"][2]
    per_arm_calls = n_calls // 2
    worst = per_arm_calls * (pmax * 4e-6 + cap * 2e-5) + m[other]["usd_total"]
    reg = float(cost["ceiling_usd"])
    chk(worst <= reg + 1e-9,
        "the priced ceiling is $%.4f (%d calls x cap %d) and the lock registers $%.4f.  A ceiling "
        "that is not the arithmetic of the registered parameters bounds nothing."
        % (worst, per_arm_calls, cap, reg))
    return {"expected_usd": float(cost["expected_usd"]), "ceiling_usd_registered": reg,
            "ceiling_usd_recomputed": round(worst, 4),
            "ceiling_basis": "%d calls per arm x cap %d at list price, plus %s's measured total"
                             % (per_arm_calls, cap, other)}


def git_state_both():
    return {"laneB": S.git_state(WS.LANE_B), "dr_voluminous": S.git_state(Path(str(A)).parents[1])}


def _without(state, names):
    u"""`git_state` for both repos with the named files taken out of the porcelain, and `dirty` and
    `n` RECOMPUTED from what is left rather than carried over from the measurement."""
    out = {}
    for repo, s in state.items():
        if "paths" not in s:                             # git_state's error shape: leave it alone
            out[repo] = s
            continue
        keep = [l for l in s["paths"] if not any(nm in l for nm in names)]
        # `dirty` comes from what is LEFT.  `n` can exceed len(paths) because git_state truncates
        # the list at 12, so a tree stays dirty whenever the untruncated count is larger than the
        # lines this function could actually see and strip.
        n = s["n"] - (len(s["paths"]) - len(keep))
        out[repo] = dict(s, paths=keep, n=n, dirty=bool(keep) or n > len(keep))
    return out


def gate_clean_run(start, end, mode, own_outputs=()):
    u"""A run is clean only if git_state at start and at end are both clean and identical.

    Not fatal, and that is deliberate: the rule says such a run is PROVISIONAL and cannot be cited
    in an ADR or a tier change.  So the verdict is computed, written into the artifact, and the
    report's own first line carries it.  A rule enforced by silence is not enforced.

    `own_outputs` is THIS RUN'S OWN JOURNAL and nothing else.  `git_end` is sampled after the calls
    and before `write_artifacts` precisely so that the three artifacts cannot make a run provisional
    -- a run must not be judged for its own output.  The journal, ruled in on 2026-11-30, is written
    BEFORE the calls, so it lands inside that window, and without this a paid run could never be
    clean no matter how still the tree was held.  That would be a gate measuring the wrong thing.

    The exclusion is narrow (one content-addressed filename, shape-checked below), applies to both
    terms, and is NAMED in the verdict next to the unstripped figures, because the characteristic
    failure of an exclusion is that nobody downstream can see it was made."""
    own = [Path(str(o)).name for o in own_outputs]
    for nm in own:
        chk(nm.startswith("JOURNAL_localizer45_") and nm.endswith(".jsonl"),
            "only this run's own journal may be excluded from the clean-run verdict, and %r is not "
            "one: an allow-list by shape, so no other dirty path can ride in on this argument" % nm)
    raw_same = canon(start) == canon(end)
    raw_clean = not (start["laneB"]["dirty"] or start["dr_voluminous"]["dirty"]
                     or end["laneB"]["dirty"] or end["dr_voluminous"]["dirty"])
    s2, e2 = _without(start, own), _without(end, own)
    same = canon(s2) == canon(e2)
    clean = not (s2["laneB"]["dirty"] or s2["dr_voluminous"]["dirty"]
                 or e2["laneB"]["dirty"] or e2["dr_voluminous"]["dirty"])
    chk(isinstance(same, bool) and isinstance(clean, bool), "the clean-run verdict is not boolean")
    chk(not own or (same or not raw_same) and (clean or not raw_clean),
        "the exclusion made the verdict WORSE, which it cannot do by construction: raw "
        "(identical=%r, clean=%r) stripped (identical=%r, clean=%r)"
        % (raw_same, raw_clean, same, clean))
    return {"identical": same, "clean_at_both_ends": clean,
            "provisional": not (same and clean),
            "ignored_own_outputs": own,
            "before_ignoring_own_outputs": {"identical": raw_same, "clean_at_both_ends": raw_clean},
            "why": ("" if same and clean else
                    "the tree moved mid-run or was dirty; this run is provisional and cannot be "
                    "cited in an ADR or a tier change"),
            "mode_note": ("a stub run is never citable anyway" if mode == "stub" else "")}


# ------------------------------------------------------------------------------------- the payloads
def build_body(arm, img_b64, cap, reasoning_off):
    u"""One image, the question, the answer shape.  No note text, no candidate, no signed form, no
    verse, no page number, no neighbouring span -- and no reasoning ladder: presence is not a hard
    glyph read, and a ladder step would change the payload and the cost without moving the endpoint.

    `reasoning_off` names the arms that must be told so EXPLICITLY, and comes from the lock.  The
    qwen arm is in it because it does not merely volunteer a ladder, it spends the whole cap on one:
    measured, every attempt returned finish_reason `length`, 1150 completion tokens all of them
    reasoning, and content of length zero -- an answer that cannot be parsed because it was never
    written.  With `{"enabled": false}` the same crop came back `stop`, 69 completion tokens, 0
    reasoning tokens and clean JSON.  The toggle is per REQUEST, not per model (a memory of mine:
    the OpenAI-shaped /v1 route drops a model-level think setting), so it has to ride in the body.

    TWO WIRES, chosen by `route_of(arm)["wire"]`.  The `messages` wire (Anthropic first-party,
    claude-opus-5-5) has NO `temperature` key: that model answers HTTP 400 to one, so the field's
    absence is a property the body must have, not an omission.  It also has no `thinking` field
    (thinking is always on and cannot be disabled on this model; sending `disabled` or a budget is
    a 400 too), no `provider` and no `usage` (those are OpenRouter-only), and no server-side
    fallback.  Depth is governed by `output_config.effort`, pinned `low` here.  The `chat` wire is
    exactly the body this function always built, `temperature: 0` included."""
    if route_of(arm)["wire"] == "messages":
        return {"model": arm, "max_tokens": cap,
                "output_config": {"effort": REQUESTED_EFFORT},
                "messages": [{"role": "user", "content": [
                    {"type": "image",
                     "source": {"type": "base64", "media_type": "image/png", "data": img_b64}},
                    {"type": "text", "text": PROMPT},
                ]}]}
    body = {"model": arm, "temperature": 0, "max_tokens": cap,
            "provider": {"data_collection": "deny"},
            "usage": {"include": True},
            "messages": [{"role": "user", "content": [
                {"type": "image_url",
                 "image_url": {"url": "data:image/png;base64,%s" % img_b64}},
                {"type": "text", "text": PROMPT},
            ]}]}
    if arm in reasoning_off:
        body["reasoning"] = {"enabled": False}
    return body


def body_image_b64(arm, body):
    u"""The base64 crop inside a built body, per wire.  `do_call` uses this to prove the image about
    to be sent hashes to the planned crop, and it must work on BOTH wires: the chat-only path it
    replaced would have raised KeyError on the Messages body, and the 'fix' that skips the guard for
    that arm would have left the paid arm unguarded."""
    if route_of(arm)["wire"] == "messages":
        return body["messages"][0]["content"][0]["source"]["data"]
    return body["messages"][0]["content"][0]["image_url"]["url"].split(",", 1)[1]


def build_payloads(rows, arms, crop_dir, allow_fault, cap, reasoning_off):
    u"""`crop_dir`, `allow_fault` and `cap` are REQUIRED arguments with no defaults.

    A function that derives its own input fails silently.  Had `crop_dir` defaulted, a control run
    that lost its flag between argparse and here would send the real crops and be written up as a
    floor -- the one failure no later reader could detect, because every byte of the output would
    look right."""
    out = []
    for arm in arms:
        for r in rows:
            src = crop_dir / r["crop_file"]
            b64 = diag.b64_gated(src, what="localizer45 crop", offnet=True,
                                 allow_fault=allow_fault)
            sent = sha16_bytes(base64.b64decode(b64))
            chk(sent == S.stream_sha16(src),
                "%s: the encoded bytes do not hash to the file on disk" % r["span_id"])
            body = build_body(arm, b64, cap, reasoning_off)
            chk(("reasoning" in body) == (arm in reasoning_off),
                "%s: the reasoning flag in the body does not match the lock's "
                "reasoning_disabled_for" % r["span_id"])
            H._no_hebrew_outbound(body)
            chk(not HEB.search(PROMPT), "the prompt itself carries Hebrew")
            out.append({"arm": arm, "channel": "bare", "row": r, "body": body,
                        "crop_sha16_sent": sent,
                        "request_sha16": sha16_bytes(canon(body).encode("utf-8"))})
    return out


def payload_identity(payloads):
    u"""One digest over (span, arm, request) and the crops, so a rerun can prove it sent the same
    thing -- and so a rerun that did NOT can say which axis moved."""
    reqs = sorted([p["row"]["span_id"], p["arm"], p["request_sha16"]] for p in payloads)
    crops = sorted(set((p["row"]["span_id"], p["crop_sha16_sent"]) for p in payloads))
    return sha16({"requests": reqs, "crops": [list(c) for c in crops]})


# ----------------------------------------------------------------------------------------- the parse
def parse_presence(raw):
    u"""(present, consonants, reason, how) with present in True / False / None.

    None is a FIRST-CLASS outcome and not a silent false: a reply that does not answer the question
    is an item error, counted and named, never folded into `absent`.  A system with no way to say
    `nothing here` turns an honest component into a fabricator; a system with no way to say `I could
    not read this reply` turns a parse failure into a measurement."""
    t = (raw or "").strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    m = re.search(r"\{.*\}", t, flags=re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            v = str(d.get("hebrew_present", d.get("present", ""))).strip().lower()
            cons = d.get("consonants", d.get("hebrew", "")) or ""
            if isinstance(cons, list):
                cons = " ".join(str(x) for x in cons)
            reason = str(d.get("reason", ""))[:200]
            if v in ("yes", "true", "y"):
                return True, str(cons).strip(), reason, "json"
            if v in ("no", "false", "n"):
                return False, str(cons).strip(), reason, "json"
            return None, str(cons).strip(), reason, "json-no-verdict"
        except Exception:
            pass
    low = t.lower()
    # THE BARE WORD HAS TO BE THE WHOLE REPLY.  The first version asked whether the reply STARTS
    # with "no", and "no idea" starts with it -- so a non-answer came back as `absent`, which on
    # this run is the consequential verdict (an absent_candidate is a claim that a signed span box
    # holds no Hebrew).  Caught by this module's own self-test on its first execution, 2026-11-25.
    # Anchored both directions, so there is no asymmetry to defend: a reply that says more than the
    # verdict word must carry the explicit field or it is unparsed.  The cost is real and taken on
    # purpose -- prose like "No Hebrew is present" now lands in `unmeasured`, which is counted and
    # named, rather than in a verdict, which is not.
    # Maximal RUNS, not characters: HEB is a one-character class, so joining its findall with a
    # space puts a word boundary between every letter.  Derived from HEB.pattern -- a second copy of
    # the class is a second thing to drift.
    heb = " ".join(re.findall("(?:%s)+" % HEB.pattern, t))
    if re.search(r"\bhebrew_present\b\s*[:=]\s*\"?yes", low):
        return True, heb, "", "text-field"
    if re.search(r"\bhebrew_present\b\s*[:=]\s*\"?no", low):
        return False, "", "", "text-field"
    if re.match(r"^yes[\s.!,:;]*$", low):
        return True, heb, "", "text-bare"
    if re.match(r"^no[\s.!,:;]*$", low):
        return False, "", "", "text-bare"
    return None, heb, t[:200], "unparsed"


# ------------------------------------------------------------------------------------------ the call
def _post(url, body, key, timeout=300):
    return httpx.post(url, headers={"Authorization": "Bearer %s" % key,
                                    "content-type": "application/json"},
                      json=body, timeout=timeout)


def post_for(arm, url, body, keys, timeout=300):
    u"""Send one body by the arm's own wire and auth.  `keys` is {"messages": ..., "chat": ...}: one
    key per wire, so the Anthropic key can never be put in an OpenRouter header or the reverse."""
    wire = route_of(arm)["wire"]
    if wire == "messages":
        return httpx.post(url, headers={"x-api-key": keys["messages"],
                                        "anthropic-version": ANTHROPIC_VERSION,
                                        "content-type": "application/json"},
                          json=body, timeout=timeout)
    return _post(url, body, keys["chat"], timeout)


def parse_api_response(arm, d):
    u"""One reply, either wire, as the same eight fields.

    On the `messages` wire the text is the concatenation of the `text` blocks only (`thinking`
    blocks are ignored: thinking is always on for this model, and its text is not the answer),
    `provider` is None because Anthropic returns none and inventing one would be a fabricated
    field, and the cost is COMPUTED from list price -- see ANTHROPIC_LIST_PRICE for why that is a
    different kind of number.  A `stop_reason` of `refusal` is a RUN-LEVEL fault, treated like a
    surviving 429: abort, write nothing -- a refusal is the model declining the whole class of
    input, not one item having gone wrong.

    ABSENT METERS ARE RECORDED ABSENT, NOT ZERO.  `usage`, `content`, and the token counts inside
    `usage` are all read with `.get`, because the failure this guards against is not a wrong number
    -- it is a `KeyError` raised AFTER the $1.13 is spent, which costs the whole run: the run writes
    nothing and the rerun needs a fresh approval.  A reply with no `usage` therefore yields
    `usage_in`/`usage_out`/`cost_usd` of None, which every consumer already skips by name
    (`falsifiers.F3` sums only the costed calls and reports `n_calls_costed` beside the total, so a
    partial total is visibly a FLOOR and not mistaken for the whole bill).  Zero would be worse than
    a crash: it is a cheap figure the ceiling check would pass.  Established by probing this function
    with eight documented reply shapes, of which this was the one that raised -- the stub cannot
    find it, because the stub's reply was authored to match what this function expects."""
    if route_of(arm)["wire"] == "messages":
        if d.get("stop_reason") == "refusal":
            raise S.RunFault("stop_reason `refusal` from %s (gen %s): run-level fault, the run "
                             "aborts and writes nothing" % (arm, d.get("id")))
        raw = "".join(b.get("text") or "" for b in (d.get("content") or [])
                      if b.get("type") == "text").strip()
        u = d.get("usage")
        u = dict(u) if isinstance(u, dict) else None
        n_in = u.get("input_tokens") if u else None
        n_out = u.get("output_tokens") if u else None
        priced = isinstance(n_in, int) and isinstance(n_out, int)
        return {"raw": raw, "usage_in": n_in, "usage_out": n_out,
                "finish_reason": d.get("stop_reason"), "stop_reason": d.get("stop_reason"),
                "usage": u, "reply_top_level_keys": sorted(d), "provider": None,
                "model_returned": d.get("model"), "gen_id": d.get("id"),
                "cost_usd": (n_in * price_of(arm)["prompt_usd_per_token"]
                             + n_out * price_of(arm)["completion_usd_per_token"])
                if priced else None}
    u = d.get("usage") or {}
    return {"raw": (d["choices"][0]["message"].get("content") or "").strip(),
            "usage_in": u.get("prompt_tokens"), "usage_out": u.get("completion_tokens"),
            "finish_reason": d["choices"][0].get("finish_reason"), "stop_reason": None,
            "usage": dict(u), "reply_top_level_keys": sorted(d),
            "provider": d.get("provider"), "model_returned": d.get("model"),
            "gen_id": d.get("id"), "cost_usd": u.get("cost")}


def do_call(p, keys, urls, endpoint):
    u"""One call.  Returns a record.  Raises RunFault on a 429 that survives the retries."""
    row, arm = p["row"], p["arm"]
    url = urls[arm]
    img = body_image_b64(arm, p["body"])
    chk(sha16_bytes(base64.b64decode(img)) == p["crop_sha16_sent"],
        "%s %s: the image in the body is not the planned crop" % (row["span_id"], arm))
    chk(urlparse(url).hostname == endpoint["by_arm"][arm]["host"] and url == endpoint["by_arm"][arm]["url"]
        and (endpoint["role"] != "send" or url == route_of(arm)["url"]),
        "the host moved between the gate and the send: arm %s, %r" % (arm, urlparse(url).hostname))
    H._no_hebrew_outbound(p["body"])
    rec = {"span_id": row["span_id"], "stratum": row["stratum"],
           "page_file": row["page_file"], "page_printed": row["page_printed"],
           "arm": arm, "channel": "bare",
           "request_sha16": p["request_sha16"], "crop_sha16": row["crop_sha16"],
           "crop_sha16_sent": p["crop_sha16_sent"],
           "endpoint_role": endpoint["role"], "endpoint_hostport": endpoint["hostport"],
           "response_raw": None, "present": None, "consonants": None, "reason": None,
           "parse": None, "retries": 0, "cost_usd": None, "usage_in": None,
           "out_tokens": None,
           "finish_reason": None, "stop_reason": None, "usage": None,
           "reply_top_level_keys": None, "error": None, "provider": None,
           "model_returned": None, "gen_id": None}
    r, err = None, None
    try:
        r = post_for(arm, url, p["body"], keys)
        for attempt in range(RETRIES):
            if r.status_code not in RETRY_CODES:
                break
            rec["retries"] += 1
            time.sleep(BACKOFF * (2 ** attempt) if endpoint["role"] == "send" else 0.01)
            r = post_for(arm, url, p["body"], keys)
    except Exception as e:                                  # transport failure: an ITEM error
        err = "transport:%s:%s" % (type(e).__name__, str(e)[:100])
        r = None
    if r is not None and r.status_code == 429:
        raise S.RunFault("429 survived %d retries on %s %s" % (RETRIES, row["span_id"], arm))
    if err:
        rec["error"] = err
    elif r.status_code >= 400:
        rec["error"] = "http%d:%s" % (r.status_code, r.text[:160])
    else:
        try:
            d = r.json()
            pr = parse_api_response(arm, d)
            raw = pr["raw"]
            present, cons, reason, how = parse_presence(raw)
            rec.update(response_raw=raw, present=present, consonants=cons, reason=reason,
                       parse=how, cost_usd=pr["cost_usd"], usage_in=pr["usage_in"],
                       out_tokens=pr["usage_out"], finish_reason=pr["finish_reason"],
                       provider=pr["provider"], model_returned=pr["model_returned"],
                       gen_id=pr["gen_id"], stop_reason=pr["stop_reason"], usage=pr["usage"],
                       reply_top_level_keys=pr["reply_top_level_keys"])
            if present is None:
                rec["error"] = "unparseable:%s" % how
        except S.RunFault:                                  # a refusal is run-level, not an item
            raise
        except Exception as e:
            rec["error"] = "malformed_body:%s:%s" % (type(e).__name__, str(e)[:100])
    chk(rec["present"] in (True, False, None), "%s: a presence verdict outside the three"
                                               % row["span_id"])
    return rec


def ensure_out_dir(out_dir, why):
    u"""Make the output directory, and report whether THIS RUN is the one that made it.

    This used to live inside `write_artifacts`, as `None if out_dir.exists() else out_dir` just
    above its own mkdir, which was right while the artifacts were the first thing written.  The
    journal is now written first, so by the time `write_artifacts` looked, the answer was always
    "it existed" -- and the stub cleanup would have reported a directory it created as one that
    pre-existed the run, and left it behind.  A function deriving its own input fails silently.

    The decision is knowable at exactly one moment, before the first write of any kind, so it is
    taken here and passed down rather than re-derived from a filesystem that has moved on."""
    out_dir = Path(WS.assert_inside(Path(out_dir), why=why))
    created = None if out_dir.exists() else out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    chk(out_dir.is_dir(), "%s is not a directory after mkdir" % out_dir)
    return out_dir, created


def journal_key(mode, endpoint, payload_identity):
    u"""The id the journal is filed under, and it is deliberately NOT `run_sha16`.

    RULED 2026-11-30 (Chris): "store every paid reply to disk as it arrives, under the run id.  A
    fault in a later call is a hold, and a resume skips calls already answered.  Paying twice for 45
    answers is not a safeguard."

    `run_sha16` mixes in `int(t0)`, a start-second, precisely so two runs cannot collide on an
    artifact name.  That property is exactly wrong here: a resume IS a second run, and it has to
    find the first one's replies, so the key must be stable across attempts.  What identifies the
    work rather than the occasion is the payload identity (all 90 request bodies, byte for byte,
    and the crops they carry), the mode, and the service.  Two runs share a journal when and only
    when they would send the same bytes to the same place, which is the condition under which
    skipping a call is sound.

    Mode is in the key, so a stub run and a paid run can never share a journal.  The endpoint enters
    as ROLE and HOST and not as `hostport`: the stub's port is ephemeral, so including it would make
    a stub journal unresumable and the free rehearsal of this whole mechanism impossible.  A port is
    an occasion, like the start-second; the role and the host are the destination."""
    return sha16_bytes(("%s|%s|%s|%s" % (payload_identity, mode, endpoint["role"],
                                         endpoint["url_host"])).encode("utf-8"))


def journal_append(fh, p, rec, mode, payload_identity, lock_sha):
    u"""One line per call, flushed and fsynced BEFORE the next call goes out.

    Buffered, a crash or a kill loses exactly the replies that were dearest to get -- which is the
    failure this exists to stop.  An fsync costs milliseconds against a call that costs seconds.

    EVERY reply is written, errors included.  Only `load_journal` decides what may be skipped, and
    it skips answers only; a journaled error is a record of money spent, not an answer."""
    e = {"kind": "localizer45_journal_line", "mode": mode, "lock_self_sha16": lock_sha,
         "payload_identity": payload_identity, "request_sha16": p["request_sha16"],
         "crop_sha16_sent": p["crop_sha16_sent"],
         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "record": rec}
    line = json.dumps(e, ensure_ascii=False, sort_keys=True)
    scan_for_leaks(line, "a journal line")
    fh.write(line + "\n")
    fh.flush()
    os.fsync(fh.fileno())


def open_journal(path):
    u"""APPEND, and that is the opposite of the artifact writer two screens down.

    `_new` opens an artifact with "x" because an artifact is a claim and a second claim on one name
    is a collision.  A journal is the other kind of object: a ledger of calls that were PAID FOR,
    and a later attempt is meant to add to it.  Opening it "w" would erase the replies a resume
    exists to reuse -- the same money this change was ruled to stop spending twice."""
    return io.open(str(path), "a", encoding="utf-8", newline="\n")


def load_journal(path, mode, payloads, lock_sha, payload_identity, resuming):
    u"""The replies an earlier attempt already paid for, keyed by request digest.

    Only ANSWERED calls are returned.  A journaled error is not an answer, and skipping it would
    turn one transient failure into a permanent hole in the population that no later count could
    see.  The request digest is the key because the request body is what was paid for -- it carries
    the base64 crop, the prompt and the cap -- so two calls share a key only if they are the same
    call.

    Every line is checked against THIS run before it is honoured: same lock, same payload identity,
    same mode, a digest that is one of the planned requests, and a (span, arm) that matches the
    payload filed under that digest.  A reply reused from different bytes is a fabricated
    measurement and nothing downstream could ever tell."""
    if not path.exists():
        # The refusal goes BEFORE the early return, and the self-test is what found it missing here.
        # This is the expensive direction of --resume: the operator believes 45 answers are on disk,
        # the journal key has moved under them, and the run silently buys every one of them again.
        chk(not resuming,
            "--resume was passed and %s does not exist, so there is nothing to resume and every "
            "call would be paid for from scratch.  Either the journal key has moved -- a different "
            "lock, payload identity, mode or service -- or the earlier attempt never wrote one."
            % path.name)
        return {}
    planned = dict((p["request_sha16"], p) for p in payloads)
    chk(len(planned) == len(payloads),
        "two of the %d payloads share a request digest, so the journal key is not unique per call"
        % len(payloads))
    done, lines, errs = {}, 0, 0
    for ln in io.open(str(path), encoding="utf-8"):
        ln = ln.strip()
        if not ln:
            continue
        lines += 1
        e = json.loads(ln)
        chk(e.get("kind") == "localizer45_journal_line",
            "journal line %d is a %r" % (lines, e.get("kind")))
        chk(e.get("lock_self_sha16") == lock_sha,
            "journal line %d was written under lock %r; this run is %r.  A reply paid for under a "
            "different lock is evidence about that lock, not this one."
            % (lines, e.get("lock_self_sha16"), lock_sha))
        chk(e.get("payload_identity") == payload_identity,
            "journal line %d carries payload identity %r; this run is %r"
            % (lines, e.get("payload_identity"), payload_identity))
        chk(e.get("mode") == mode,
            "journal line %d was written in mode %r; this run is %r" % (lines, e.get("mode"), mode))
        rs = e.get("request_sha16")
        chk(rs in planned,
            "journal line %d carries request digest %r, which is not one of the %d planned "
            "requests" % (lines, rs, len(planned)))
        rec = e.get("record") or {}
        chk(rec.get("request_sha16") == rs,
            "journal line %d is filed under %r and its record says %r"
            % (lines, rs, rec.get("request_sha16")))
        chk(rec.get("span_id") == planned[rs]["row"]["span_id"]
            and rec.get("arm") == planned[rs]["arm"],
            "journal line %d is filed under a digest whose planned span and arm are (%s, %s), but "
            "the record says (%s, %s)"
            % (lines, planned[rs]["row"]["span_id"], planned[rs]["arm"],
               rec.get("span_id"), rec.get("arm")))
        if rec.get("error"):
            errs += 1
        else:
            done[rs] = rec
    chk(len(done) + errs <= lines, "the journal accounting lost a line")
    chk(len(done) < len(planned),
        "%s holds an answer for all %d planned calls, which means a complete pass was paid for and "
        "never scored.  That is not a resume, it is a lost run: look at the journal before "
        "spending anything." % (path.name, len(planned)))
    # The two-payments case this whole mechanism was ruled into existence to stop.  A journal with
    # answers in it and no --resume is the one situation where carrying on costs real money for
    # replies that are already on disk.
    chk(resuming or not done,
        "%s already holds %d ANSWERED calls of this exact run (%d lines, %d of them errors).  "
        "Running without --resume would pay for those answers a second time, which is the thing "
        "this journal exists to prevent.  Pass --resume to continue that attempt, or move the file "
        "aside to start over knowing what that costs." % (path.name, len(done), lines, errs))
    chk(not resuming or done,
        "--resume was passed and %s holds no answered call, so there is nothing to resume.  Either "
        "the wrong journal is being named or the earlier attempt bought nothing; run without "
        "--resume rather than letting the flag pass silently." % path.name)
    return done


def send_all(payloads, keys, urls, endpoint, journal):
    u"""The loop, with the run-level faults the lock registers.

    A faulted HEAD poisons the load: if the FIRST call of an arm fails, that arm's whole pass is
    discarded, not patched around -- every later item of it would be unmeasured rather than fine.
    Four consecutive dead items is a run-level fault too.  Neither writes an artifact and neither
    scores anything.

    EVERY ARM'S HEAD IS CALLED BEFORE ANY ARM'S BODY, and that ordering is the whole point of the
    first stanza below.  `build_payloads` emits arm-major (`for arm in arms: for r in rows`), so in
    call order the second arm's head is payload 46 of 90.  On 2026-11-30 that cost real money: the
    opus arm's 45 calls were all billed, then the qwen arm's head returned an empty body and the
    write-nothing rule discarded the lot -- $0.2965 to learn one fact about call 46.  A probe pass
    buys the same fact for one call per arm, and the fact is worth having early precisely BECAUSE
    the remedy is to discard: a rule that throws work away should be reached before the work is
    paid for, not after.  Nothing about the payloads changes here, only the order in which they are
    called, and the records are sorted back into payload order before returning so that no
    consumer -- the written .jsonl included -- can tell the difference.

    EVERY REPLY IS ON DISK BEFORE THE NEXT CALL GOES OUT, and an answer already in the journal is
    not bought again.  The head probe made a head fault cheap; it did nothing for a fault at call
    89, which still threw 88 paid replies away.  RULED 2026-11-30: that is a HOLD.  The fault still
    stops the run, still writes no artifact and still scores nothing -- "write nothing" governs
    SCORING -- but the replies stay on disk and a resume starts from where the money stopped."""
    done = journal["done"]
    made, reused = [], []

    def call_or_reuse(i, p):
        hit = done.get(p["request_sha16"])
        if hit is not None:
            # A per-item assertion at the point of REUSE, not only in `load_journal`.  Two reasons:
            # the record that goes into `recs` is the thing that must match the payload at this
            # index, and the post-loop check that every item contributed an assertion would
            # otherwise quietly weaken by three for every call a resume skips.
            chk(hit["span_id"] == p["row"]["span_id"] and hit["arm"] == p["arm"]
                and hit["request_sha16"] == p["request_sha16"] and not hit.get("error"),
                "the journalled reply for payload %d is (%s, %s, %s, error=%r) and the payload is "
                "(%s, %s, %s)"
                % (i, hit.get("span_id"), hit.get("arm"), hit.get("request_sha16"),
                   hit.get("error"), p["row"]["span_id"], p["arm"], p["request_sha16"]))
            reused.append(i)
            return hit
        rec = do_call(p, keys, urls, endpoint)
        journal_append(journal["fh"], p, rec, journal["mode"], journal["payload_identity"],
                       journal["lock_sha"])
        made.append(i)
        return rec

    heads, rest, seen = [], [], set()
    for i, p in enumerate(payloads):
        if p["arm"] in seen:
            rest.append((i, p))
        else:
            seen.add(p["arm"])
            heads.append((i, p))
    chk(len(heads) == len(set(p["arm"] for p in payloads)),
        "the head probe picked %d payloads for %d arms" % (len(heads), len(seen)))
    chk(len(heads) + len(rest) == len(payloads),
        "the head/rest split lost or duplicated payloads: %d + %d != %d"
        % (len(heads), len(rest), len(payloads)))

    by_payload = []
    try:
        for i, p in heads:
            rec = call_or_reuse(i, p)
            by_payload.append((i, rec))
            if rec["error"]:
                f = S.RunFault(
                    "the FIRST call of arm %s faulted (%s).  A `done: false` at the head of a load "
                    "leaves every later item of it UNMEASURED, not fine: the arm's pass is "
                    "discarded and the run is rerun from the top, never spliced.  This is the head "
                    "PROBE, so the other arms' bodies have not been paid for: %d of %d calls were "
                    "made." % (p["arm"], rec["error"], len(by_payload), len(payloads)))
                # Carried on the exception, not only in the prose, so the caller can ASSERT the
                # bound instead of a reader checking a sentence.  The invariant is the repair: a
                # head fault can have paid for at most one call per arm.
                f.head_fault, f.calls_made = True, len(by_payload)
                raise f

        consecutive = 0
        for i, p in rest:
            rec = call_or_reuse(i, p)
            by_payload.append((i, rec))
            consecutive = consecutive + 1 if rec["error"] else 0
            if consecutive >= CONSECUTIVE_FAIL_ABORT:
                raise S.RunFault("%d consecutive dead items ending at %s %s: run-level fault, the "
                                 "run aborts and scores nothing"
                                 % (consecutive, p["row"]["span_id"], p["arm"]))
    except S.RunFault as e:
        # What the caller needs in order to tell a HOLD from a discard, measured here rather than
        # re-derived there.  A head fault stays a discard: at most one call per arm was made, so
        # there is nothing worth holding.  Anything later -- the consecutive-dead rule, a 429 out of
        # `do_call` -- is a hold, because by then real replies are on disk.
        e.journal_path, e.journal_answered = journal["path"], len(
            [r for _, r in by_payload if not r.get("error")])
        e.calls_made_this_attempt, e.calls_reused = len(made), len(reused)
        if not getattr(e, "head_fault", False):
            e.hold = True
        raise

    # Back into payload order, so the call order is invisible downstream.  Asserted rather than
    # trusted: a sort that silently dropped or duplicated a record would be a quiet miscount in
    # every later denominator.
    by_payload.sort(key=lambda t: t[0])
    recs = [rec for _, rec in by_payload]
    chk(sorted(i for i, _ in by_payload) == list(range(len(payloads))),
        "the restored order is not a permutation of the %d payloads" % len(payloads))
    chk([(r["span_id"], r["arm"]) for r in recs]
        == [(p["row"]["span_id"], p["arm"]) for p in payloads],
        "the records are not in payload order after the head probe was sorted back")
    chk(len(made) + len(reused) == len(payloads),
        "%d calls made and %d reused for %d payloads" % (len(made), len(reused), len(payloads)))
    journal["made"], journal["reused"] = len(made), len(reused)
    return recs


# ------------------------------------------------------------------------------------ the decisions
def census_by_page():
    u"""page -> [(span_id, consonants)] from the 2026-10-04 Hebrew span census.

    The SECONDARY analysis needs the Hebrew of the OTHER notes on a page: a read that matches
    another note's Hebrew is positive evidence of MISLOCATION, and a read that matches nothing is
    evidence of nothing in particular."""
    d = json.loads(CENSUS.read_text(encoding="utf-8"))
    out = {}
    for r in d["rows"]:
        out.setdefault(int(r["page"]), []).append((r["span_id"], bare_consonants(r.get("hebrew"))))
    return out


def decide(recs, rows, arms):
    u"""Per span: the pair of presence verdicts.

    both present -> present; both absent -> absent_candidate; disagree -> disputed; either arm
    unmeasured -> unmeasured.  AGREEMENT IS NOT CONFIDENCE and is not reported as any: two arms on
    the same pixels share priors.  Disagreement is the signal and its only use is the queue."""
    by = {}
    for r in recs:
        by.setdefault(r["span_id"], {})[r["arm"]] = r
    out = []
    for row in rows:
        got = by.get(row["span_id"], {})
        vals = [got.get(a, {}).get("present") if not got.get(a, {}).get("error") else None
                for a in arms]
        if any(v is None for v in vals):
            v = "unmeasured"
        elif all(v is True for v in vals):
            v = "present"
        elif all(v is False for v in vals):
            v = "absent_candidate"
        else:
            v = "disputed"
        out.append({"span_id": row["span_id"], "stratum": row["stratum"],
                    "page_file": row["page_file"], "page_printed": row["page_printed"],
                    "per_arm": dict((a, got.get(a, {}).get("present")) for a in arms),
                    "errors": dict((a, got.get(a, {}).get("error")) for a in arms
                                   if got.get(a, {}).get("error")),
                    "verdict": v,
                    "queued": v in ("absent_candidate", "disputed"),
                    "queue_as": {"absent_candidate": "candidate no_hebrew_on_crop (GEOMETRY5 "
                                                     "vocabulary), for a human sitting",
                                 "disputed": "disputed presence, for a human sitting"}.get(v, "")})
    chk(len(out) == len(rows), "the decision table is not the population")
    chk(all(o["verdict"] in VERDICTS for o in out), "a verdict outside the registered four")
    return out


def secondary(recs, rows, census):
    u"""Reported, NEVER primary: for `present` reads in the clean stratum, the consonant skeleton
    against the row's own signed signature, and on a miss against the other notes on the page.

    Undefined for the control stratum: pass 1 recorded `complete: false` for all four, so there is
    no signed string, and a comparison against "" would score a miss that means nothing."""
    byrow = dict((r["span_id"], r) for r in rows)
    out = []
    for r in recs:
        row = byrow[r["span_id"]]
        if row["stratum"] != "clean":
            out.append({"span_id": r["span_id"], "arm": r["arm"], "class": "undefined_no_signed_string",
                        "text": r["consonants"] or ""})
            continue
        if r["error"] or r["present"] is not True:
            out.append({"span_id": r["span_id"], "arm": r["arm"], "class": "not_a_present_read",
                        "text": r["consonants"] or ""})
            continue
        got = bare_consonants(r["consonants"])
        own = bare_consonants(row.get("signature"))
        if own and got == own:
            cls, who = "matches_own_signature", r["span_id"]
        else:
            others = [(sid, h) for sid, h in census.get(row["page_file"], [])
                      if sid != r["span_id"] and h]
            hit = [sid for sid, h in others if got and h == got]
            if hit:
                cls, who = "matches_another_note_on_the_page", ",".join(sorted(hit))
            else:
                cls, who = "unattributed", ""
        out.append({"span_id": r["span_id"], "arm": r["arm"], "class": cls, "matched": who,
                    "text": r["consonants"] or ""})
    chk(len(out) == len(recs), "the secondary table is not the record set")
    return out


REGISTERED_FALSIFIER_IDS = frozenset(["F1", "F2", "F3", "F4", "F5"])
REQUESTED_EFFORT = "low"
FALSIFIER_VERDICTS = ("fired", "not_fired", "unevaluable")
FALSIFIER_KEYS = ("id", "namespace", "proposition", "registered_text", "basis", "verdict",
                  "measured")


def chk_falsifier_shape(fl):
    u"""Refuse any `falsifiers` that is not a dict of five prose strings, F1..F5.

    There is no second branch for another shape: a function that tries shapes until one works
    cannot fail.  The predecessor lock's list-of-dicts is REFUSED here, by name."""
    chk(isinstance(fl, dict),
        "the lock's `falsifiers` is a %s, not a dict of prose strings" % type(fl).__name__)
    chk(all(isinstance(v, str) for v in fl.values()),
        "the lock's `falsifiers` values are %s, not all str"
        % sorted(set(type(v).__name__ for v in fl.values())))
    chk(set(fl) == REGISTERED_FALSIFIER_IDS,
        "the lock's `falsifiers` keys are %s, not exactly F1..F5" % sorted(fl))


def _med(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def falsifiers(lock, recs, rows, arms):
    u"""The five registered ROUTE falsifiers, evaluated and WRITTEN, each as one or more entries.

    Never keyed on a bare F-id by any consumer: F1..F5 here name route propositions and the
    predecessor's F1..F6 named measurement-draw propositions, so each entry carries `namespace`
    and a `proposition` slug and consumers switch on the slug.  `registered_text` is the lock's
    prose, verbatim.  `verdict` has three states because F5's channel does not exist on the reply:
    `not_fired` would assert the realized effort WAS low."""
    chk_falsifier_shape(lock["falsifiers"])
    reg = lock["falsifiers"]
    opus = arms[0]
    orows = [r for r in recs if r["arm"] == opus]
    out = []

    def add(fid, prop, basis, verdict, measured):
        chk(verdict in FALSIFIER_VERDICTS, "falsifier verdict %r is outside the three" % verdict)
        out.append({"id": fid, "namespace": "falsifiers", "proposition": prop,
                    "registered_text": reg[fid], "basis": basis, "verdict": verdict,
                    "measured": measured})

    old = lock["run"]["arms_renamed_from"][opus]
    seen = sorted(set(r["model_returned"] for r in orows))
    differs = seen != [old]
    add("F1", "model_returned_differs_across_routes",
        "The prose compares `model_returned` across the two routes; read literally as old-route "
        "value != new-route values.  The old route returned its own id and the lock registers the "
        "new id as a rename (`run.arms_renamed_from`), so this fires by construction on every "
        "span and is not evidence about the route.",
        "fired" if differs else "not_fired",
        {"old_model_returned": old, "new_model_returned_values": seen, "registered_new_id": opus,
         "n_opus_rows": len(orows), "fires_by_construction": True})
    bad = sorted(set(r["span_id"] for r in orows if r["model_returned"] != opus))
    add("F1", "model_returned_equals_registered_id",
        "The substantive reading of the same prose: every opus row's `model_returned` equals the "
        "registered arm id, which is the silent-substitution check; it fires if any row differs. "
        "It is not evidence about the route either.",
        "fired" if bad or not orows else "not_fired",
        {"registered_id": opus, "n_opus_rows": len(orows), "rows_differing": bad})

    ref = sorted(r["span_id"] for r in orows if r.get("stop_reason") == "refusal")
    add("F2", "opus_stop_reason_refusal",
        "Fires if any opus row carries `stop_reason == \"refusal\"`.  Such a reply raises a "
        "run-level fault before a record is kept, so a completed run cannot fire it; evaluated "
        "anyway over the persisted field.",
        "fired" if ref else "not_fired", {"n_opus_rows": len(orows), "refusal_rows": ref})

    ceil = float(lock["cost"]["ceiling_usd"])
    tot = sum(r["cost_usd"] for r in recs if r["cost_usd"] is not None)
    add("F3", "recomputed_cost_exceeds_ceiling",
        "Fires if the summed per-call `cost_usd` (opus recomputed from native tokens at list "
        "price, qwen as the provider reports) exceeds `cost.ceiling_usd`.",
        "fired" if tot > ceil else "not_fired",
        {"recomputed_total_usd": round(tot, 6), "ceiling_usd": ceil,
         "n_calls_costed": sum(1 for r in recs if r["cost_usd"] is not None)})

    sheet = set(r["crop_sha16"] for r in rows)
    off = sorted(set((r["span_id"], r["arm"]) for r in recs if r["crop_sha16_sent"] not in sheet))
    add("F4", "sent_crop_sha_not_in_approved_sheet",
        "Fires if any sent crop's sha16 is not a `crop_sha16` of the approved population rows "
        "(the contact sheet the gates check the rows against).",
        "fired" if off else "not_fired",
        {"n_calls": len(recs), "sent_not_in_sheet": [list(x) for x in off]})

    tt = [r["usage"]["output_tokens_details"]["thinking_tokens"] for r in orows
          if isinstance(r.get("usage"), dict)
          and isinstance(r["usage"].get("output_tokens_details"), dict)
          and r["usage"]["output_tokens_details"].get("thinking_tokens") is not None]
    first = next((r for r in orows if r.get("usage") is not None), None)
    add("F5", "realized_effort_reported_is_low",
        "Unevaluable, not `not_fired`: the Messages reply has no documented field echoing "
        "`output_config.effort`, so the realized label cannot be read back and `not_fired` would "
        "assert it was low.  `requested_effort` and `request_accepted` are REQUEST-side, not "
        "realized; `thinking_tokens` is a realized quantity governed by effort, a proxy and not "
        "the label.",
        "unevaluable",
        {"why": "no response field on the Messages API carries the realized `effort`",
         "thinking_tokens": ({"n": len(tt), "min": min(tt), "median": _med(tt), "max": max(tt)}
                             if tt else {"n": 0, "min": None, "median": None, "max": None}),
         "requested_effort": REQUESTED_EFFORT,
         "request_accepted": bool(orows) and not any(
             str(r.get("error") or "").startswith("http400") for r in orows),
         "reply_top_level_keys": (first.get("reply_top_level_keys") if first else None),
         "reply_usage_keys": (sorted(first["usage"]) if first else None)})

    chk(set(o["id"] for o in out) == set(reg),
        "falsifiers evaluated %s, registered %s" % (sorted(set(o["id"] for o in out)), sorted(reg)))
    chk(all(tuple(sorted(o)) == tuple(sorted(FALSIFIER_KEYS)) for o in out),
        "a falsifier entry has keys outside the registered record shape")
    return out


def scoreability(lock, fals, decisions):
    u"""What the run may be read as saying.

    Carries the lock's four `scoreability_preconditions` verbatim (ids P1..P4 are a DIFFERENT
    namespace from `predictions` P1..P4).  The lock registers NO falsifier-keyed withdrawal rule,
    so none is enforced here; the only lock-independent rule is that an unmeasured item makes the
    stratum PARTIAL.  Switches on `proposition` slugs, never on bare ids."""
    fired = [f["id"] + ":" + f["proposition"] for f in fals if f["verdict"] == "fired"]
    unevaluable = [f["id"] + ":" + f["proposition"] for f in fals if f["verdict"] == "unevaluable"]
    unmeasured = sum(1 for d in decisions if d["verdict"] == "unmeasured")
    base = {"fired": fired, "unevaluable": unevaluable,
            "preconditions_namespace": "scoreability_preconditions",
            "preconditions": lock["scoreability_preconditions"],
            "route_comparison": "cost only",
            "route_comparison_cite": "COMPARABILITY_item4_effort_2c01f5ae859d3ae8"}
    if unmeasured:
        return dict(base, clean_stratum="PARTIAL",
                    why="%d span(s) unmeasured: an item with an error on either arm has no pair, "
                        "and a pair is the unit" % unmeasured)
    return dict(base, clean_stratum="a count over the unfaulted residual, one draw per item",
                why="")


# ------------------------------------------------------------------------------------- the artifacts
def report_lines(header, decisions, sec, fals, score, recs, arms):
    L = []
    L.append("# Localizer presence draw -- %s" % header["mode"])
    L.append("")
    L.append("Lane B / session 50612c81.  ALL PAGE NUMBERS ARE FILE pages (printed = file - 88).")
    if header["mode"] != "send":
        L.append("")
        L.append("**NOT A MEASUREMENT.** This is a %s against %s. The replies are scripted in "
                 "localizer45_run.py from the signed strings, so every number below is the stub's "
                 "own script: it exercises the wiring and says nothing about any box, any arm or "
                 "any crop. `scoreable: false`." % (header["mode"], header["endpoint"]["hostport"]))
    L.append("")
    L.append("- run: `%s`  mode: %s  endpoint: %s (%s)"
             % (header["run_sha16"], header["mode"], header["endpoint"]["role"],
                header["endpoint"]["hostport"]))
    L.append("- lock: `%s` (self_sha16 %s), attempt %d" % (LOCK_PATH.name, LOCK_SHA, ATTEMPT))
    L.append("- population digest: `%s`; payload identity: `%s`"
             % (header["population_digest"], header["payload_identity"]))
    L.append("- scoreability of the clean stratum: **%s** %s"
             % (score["clean_stratum"], ("-- " + score["why"]) if score["why"] else ""))
    L.append("- falsifiers fired: %s; unevaluable: %s; route comparison: %s (%s)"
             % (", ".join(score["fired"]) or "none", ", ".join(score["unevaluable"]) or "none",
                score["route_comparison"], score["route_comparison_cite"]))
    L.append("- checks: %d before the artifacts were written (pre-call %d); the run total is "
             "in `%s`, which this file cannot hold; calls %d; retries %d; cost $%s"
             % (header["checks_before_artifacts"], header["checks_precall"],
                header["checks_total_final_cite"], len(recs),
                sum(r["retries"] for r in recs),
                header["cost_usd_total"] if header["cost_usd_total"] is not None else "n/a"))
    L.append("- clean-run rule: %s" % ("PROVISIONAL -- " + header["clean_run"]["why"]
                                       if header["clean_run"]["provisional"]
                                       else "clean at both ends and identical"))
    L.append("")
    L.append("## Verdicts, by stratum, never pooled")
    L.append("")
    for st in STRATA:
        d = [x for x in decisions if x["stratum"] == st]
        counts = dict((v, sum(1 for x in d if x["verdict"] == v)) for v in VERDICTS)
        L.append("- **%s** (n=%d): %s" % (st, len(d),
                                          ", ".join("%s %d" % (k, counts[k]) for k in VERDICTS)))
    L.append("")
    L.append("## The queue (nothing here is a verdict)")
    L.append("")
    q = [d for d in decisions if d["queued"]]
    if not q:
        L.append("- empty")
    for d in q:
        L.append("- `%s` (printed p%d, %s): %s -- %s"
                 % (d["span_id"], d["page_printed"], d["stratum"], d["verdict"], d["queue_as"]))
    L.append("")
    L.append("## Falsifiers")
    L.append("")
    for f in fals:
        L.append("- **%s / %s: %s** %s" % (f["id"], f["proposition"],
                                          f["verdict"].upper().replace("_", " "),
                                          canon(f["measured"])))
    L.append("")
    L.append("## Secondary (reported, never primary)")
    L.append("")
    cls = {}
    for s in sec:
        cls[s["class"]] = cls.get(s["class"], 0) + 1
    for k in sorted(cls):
        L.append("- %s: %d" % (k, cls[k]))
    ml = [s for s in sec if s["class"] == "matches_another_note_on_the_page"]
    for s in ml:
        L.append("  - `%s` %s matched `%s` -- positive evidence of MISLOCATION"
                 % (s["span_id"], s["arm"], s["matched"]))
    L.append("")
    L.append("## What this run cannot settle")
    L.append("")
    for w in header["what_this_cannot_settle"]:
        L.append("- %s" % w)
    return L


def write_checks_tail(out_dir, header, paths, checks_after_artifacts):
    """Write the one quantity the header cannot: the check count AFTER the artifacts exist.

    RUNS NO CHECKS, BY CONSTRUCTION.  Not as a style preference -- `chk` increments the counter
    this file reports, so a single `chk` in here would make the recorded total wrong by exactly the
    number of guards protecting it.  The caller asserts the count is unchanged across this call,
    which is the born-test's hook and the only place in the module where a bare `assert` is the
    correct instrument rather than a lazy one.

    WHAT IT STILL CANNOT SAY.  This file's own write is not counted in any number it contains, and
    nothing can close that gap -- a count of the writing of a count is a regress.  What changes is
    that the gap is now ONE named file write wide, declared in the record, instead of 378 checks
    hiding behind the word "total".
    """
    stem = re.sub(r"[^A-Za-z0-9._-]", "-", str(header["mode"]))
    name = "LOCALIZER45_%s_%s.checks.json" % (stem, header["run_sha16"])
    # The header already committed to this filename before the artifacts were written.  If the two
    # disagree the citation in the artifacts points at nothing, so it is compared, not trusted.
    assert header["checks_total_final_cite"] == name, (
        "the header cites %r and the tail is %r: the artifacts would name a file that does not "
        "exist" % (header["checks_total_final_cite"], name))
    rec = {
        "record": "CHECKS_TAIL",
        "run_sha16": header["run_sha16"],
        "mode": header["mode"],
        "lock": header.get("lock_sha16"),
        "checks_precall": header["checks_precall"],
        "checks_before_artifacts": header["checks_before_artifacts"],
        "checks_during_artifact_write": checks_after_artifacts - header["checks_before_artifacts"],
        "checks_total_final": checks_after_artifacts,
        "excluded_from_every_count_here": "the writing of this file.  A count of the writing of a "
                                          "count is a regress; it is declared, not closed.",
        "why_this_file_exists": "`checks_total` in the header was set before write_artifacts and "
                                "was therefore not a total.  The paid run printed 1642 on the "
                                "console and recorded 1264, both honest readings of different "
                                "moments under one name.",
        "artifacts": dict((k, str(v.name)) for k, v in sorted(paths.items())),
    }
    p = Path(WS.assert_inside(Path(out_dir) / name, why="the run's check-count tail"))
    rec["self_sha16"] = sha16(rec)
    with io.open(str(p), "x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return p


def write_artifacts(out_dir, header, recs, decisions, sec, fals, score, arms, created_dir):
    out_dir = Path(WS.assert_inside(Path(out_dir), why="the run's artifacts"))
    # `assert_inside` returns the REQUEST, not a realized path: it resolves only to decide
    # and hands back what it was given, so nothing downstream holds a canonical directory.
    # `created_dir` ARRIVES now and is not derived here.  It says whether this run made the
    # directory, which the cleanup block needs and which stopped being knowable at this line the
    # moment the journal began writing before the artifacts did.  `ensure_out_dir` decides it.
    chk(out_dir.is_dir(), "%s is not a directory: ensure_out_dir runs before anything is written, "
                          "so by here it must exist" % out_dir)
    chk(created_dir is None or Path(created_dir) == out_dir,
        "created_dir is %r and the artifacts are going to %r" % (created_dir, out_dir))
    run = header["run_sha16"]
    # THE FILENAME TOKEN, sanitised.  "stub:normal" put all three artifacts into NTFS alternate
    # data streams on a zero-byte file: the sizes were real, the paths resolved, and the directory
    # was empty.  The header keeps the unsanitised mode, which is the truthful value of the field.
    slug = re.sub(r"[^A-Za-z0-9._-]", "-", str(header["mode"]))
    chk(bool(slug) and re.match(r"^[A-Za-z0-9._-]+$", slug),
        "the mode slug %r is not a safe filename token" % slug)
    md = "\n".join(report_lines(header, decisions, sec, fals, score, recs, arms)) + "\n"
    scan_for_leaks(md, "the report")
    def _new(p):
        # THE CLOBBER AXIS.  Mode "x", not "w".  `write_scope` owns WHERE the file lands and
        # nothing here owned whether it may replace one -- the exact mirror of the sibling, where
        # two guards sat on the clobber axis and none on location.  `write_scope`'s own docstring
        # models `io.open(assert_inside(OUT), "w")`, which is how the mode spread.  A collision
        # here needs an identical run_sha16 and mode slug, so the file on disk came from this
        # same configuration and refusing loses nothing.  WHAT THIS IS AND IS NOT: no rerun
        # can collide, because run_sha16 is sha16 over payload_identity + mode + endpoint
        # hostport + int(t0) -- a start-second and the stub's ephemeral port.  So this closes
        # nothing that is reachable by running the script twice, and the measured arm that
        # looked like a clobber test was really two differently named artifact sets.  What it
        # buys is a change of kind: the clobber axis stops resting on a PROPERTY OF THE NAME
        # (that it happens to carry a timestamp) and starts resting on the open mode, which is
        # what the sibling needed for real -- its stem takes a caller-supplied token.  Proven
        # by replaying `write_artifacts` with a recorded header, same run_sha16, same
        # directory: refused, and the six files on disk byte-identical afterwards.
        try:
            return io.open(str(p), "x", encoding="utf-8", newline="\n")
        except FileExistsError:
            raise S.RunFault(
                "%s already exists: same run_sha16, same mode slug, so an identical run wrote it "
                "(a previous --keep).  Refusing to overwrite; pass a fresh --out-dir, or remove "
                "that file if you mean to replace it." % p)

    paths = {}
    p = out_dir / ("LOCALIZER45_%s_%s.md" % (slug, run))
    _new(p).write(md)
    paths["report"] = p
    p = out_dir / ("LOCALIZER45_%s_%s.jsonl" % (slug, run))
    with _new(p) as f:
        for r in recs:
            line = json.dumps(r, ensure_ascii=False, sort_keys=True)
            scan_for_leaks(line, "a record")
            f.write(line + "\n")
    paths["records"] = p
    p = out_dir / ("LOCALIZER45_%s_%s.json" % (slug, run))
    obj = dict(header, decisions=decisions, secondary=sec, falsifiers=fals, scoreability=score)
    txt = json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    scan_for_leaks(txt, "the header artifact")
    _new(p).write(txt)
    paths["header"] = p
    # WITNESSED BY THE DIRECTORY, not by the path that wrote the file.  `exists()` and `stat()`
    # both answered yes about three data streams nobody can open by name, because they ask through
    # the same path the write used.  `os.listdir` does not list streams, so it is an independent
    # witness, and the size is compared with the bytes this function actually produced.
    listed = set(os.listdir(str(out_dir)))
    wrote = {"report": len(md.encode("utf-8")), "records": None, "header": None}
    for k, v in sorted(paths.items()):
        chk(v.name in listed,
            "the %s artifact is not in the directory listing of %s: the name %r did not become a "
            "file (on Windows a colon in a name writes an NTFS data stream, which exists(), "
            "stat() and the hash all agree about and nobody can open)" % (k, out_dir, v.name))
        chk(v.exists() and v.stat().st_size > 0, "the %s artifact was not written" % k)
        if wrote.get(k):
            chk(v.stat().st_size == wrote[k],
                "the %s artifact is %d bytes on disk and %d were written"
                % (k, v.stat().st_size, wrote[k]))
    return paths


# ------------------------------------------------------------------------------------- the stub
class _StubHandler(BaseHTTPRequestHandler):
    scenario = "normal"
    table = {}
    state = {}
    dead = set()     # (arm, crop_sha16) pairs that fail on EVERY attempt

    def log_message(self, *a):                                    # silence
        return

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
        st = _StubHandler.state
        st["n"] = st.get("n", 0) + 1
        i = st["n"]
        arm = body.get("model")
        key = (self.headers.get("Authorization") or "") + (self.headers.get("x-api-key") or "")
        if any(pref in key for pref in KEY_PREFIXES):
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error":"a real key reached the stub"}')
            return
        msgs = self.path.endswith("/v1/messages")
        # The stub enforces what the real Messages API enforces, so a body or header drift fails
        # here for free instead of as an HTTP 400 on the first paid call.
        if msgs and ("temperature" in body or "thinking" in body or
                     not self.headers.get("x-api-key") or
                     not self.headers.get("anthropic-version") or
                     self.headers.get("Authorization")):
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error":"stub: a messages request the real API would refuse"}')
            return
        sc = _StubHandler.scenario
        # `retry` is the only scenario that may key on the request index, because a retry is a
        # property of the REQUEST: the same item is asked twice and answered the second time.
        if sc == "retry" and i == 1 and st.get("retried", 0) < 2:
            st["retried"] = st.get("retried", 0) + 1
            self.send_response(429)
            self.end_headers()
            self.wfile.write(b'{"error":"slow down"}')
            return
        # The image is the key the script is written against: the sender's own crop hashes.
        img = body_image_b64(arm, body)
        csha = sha16_bytes(base64.b64decode(img))
        # A DEAD ITEM IS DEAD EVERY TIME IT IS ASKED.  The first version of these two scenarios
        # returned a retryable code on request numbers 1 and 2..8; since the request counter
        # advances with each retry, the retry cured both and the two fault branches in `send_all`
        # had never run -- fault-head produced a normal run's artifacts and exited 0.  Keyed on the
        # item, the retries exhaust, the item errors, and the law fires.
        if (arm, csha) in (_StubHandler.dead or set()):
            st["dead_served"] = st.get("dead_served", 0) + 1
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b'{"error":"upstream: this item is dead on every attempt"}')
            return
        spec = _StubHandler.table.get((arm, csha)) or {"raw": '{"hebrew_present":"no",'
                                                              '"consonants":"","reason":"stub"}',
                                                       "finish": "stop"}
        fin = "length" if sc == "cap" and i <= 3 else spec["finish"]
        if msgs:
            # The Messages shape, thinking block first as the real model returns it, so the parse
            # path that ignores it is exercised.
            out = {"id": "stub-%d" % i, "type": "message", "role": "assistant", "model": arm,
                   "content": [{"type": "thinking", "thinking": "stub thought", "signature": "x"},
                               {"type": "text", "text": spec["raw"]}],
                   "stop_reason": "max_tokens" if fin == "length" else "end_turn",
                   "usage": {"input_tokens": 240, "output_tokens": 30,
                             "output_tokens_details": {"thinking_tokens": 12}}}
        else:
            out = {"id": "stub-%d" % i, "model": arm, "provider": "stub",
                   "choices": [{"message": {"content": spec["raw"]}, "finish_reason": fin}],
                   "usage": {"cost": 0.0, "prompt_tokens": 240, "completion_tokens": 30}}
        raw = json.dumps(out, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def stub_table(rows, arms, census):
    u"""The scripted replies, keyed by (arm, crop sha16).

    BUILT FROM THE SIGNED STRINGS, which is why a stub run is not a measurement.  The script
    deliberately covers every branch the scorer has: a matching read, a read that matches ANOTHER
    note on the page (the mislocation branch), a read that matches nothing (unattributed), a reply
    that does not answer (an item error), a disagreement between the arms, and `no` on all four
    controls."""
    t, notes = {}, []
    clean = [r for r in rows if r["stratum"] == "clean"]
    for ai, arm in enumerate(arms):
        for i, r in enumerate(clean):
            csha = S.stream_sha16(CROPS / r["crop_file"])
            own = r.get("signature") or ""
            if i == 0:
                others = [h for sid, h in census.get(r["page_file"], [])
                          if sid != r["span_id"] and h]
                txt = others[0] if others else own
                why = "mislocation branch: another note's census Hebrew"
            elif i == 1:
                txt, why = "", "present with no consonants: the unattributed branch"
            elif i == 2:
                t[(arm, csha)] = {"raw": "I am not sure what this image shows.", "finish": "stop"}
                notes.append((r["span_id"], arm, "unparseable reply: an item error"))
                continue
            elif i == 3 and ai == 1:
                t[(arm, csha)] = {"raw": '{"hebrew_present":"no","consonants":"",'
                                         '"reason":"stub disagreement"}', "finish": "stop"}
                notes.append((r["span_id"], arm, "one arm says no: the disputed branch"))
                continue
            else:
                txt, why = own, "matches its own signature"
            t[(arm, csha)] = {"raw": json.dumps({"hebrew_present": "yes", "consonants": txt,
                                                 "reason": "stub"}, ensure_ascii=False),
                              "finish": "stop"}
            if i < 4:
                notes.append((r["span_id"], arm, why))
    for r in [x for x in rows if x["stratum"] == "control"]:
        csha = S.stream_sha16(CROPS / r["crop_file"])
        for arm in arms:
            t[(arm, csha)] = {"raw": '{"hebrew_present":"no","consonants":"",'
                                     '"reason":"stub control"}', "finish": "stop"}
    return t, notes


def start_stub(scenario, table, payloads):
    u"""The dead set is DERIVED from the planned payload order, never typed.

    `payloads` is a required argument: a function that derives its own notion of "the head" or "the
    next four" fails silently when the order changes under it."""
    chk(bool(payloads), "start_stub needs the planned payloads to know which item is the head")
    keys = [(p["arm"], p["crop_sha16_sent"]) for p in payloads]
    dead = set()
    if scenario == "fault-head":
        dead = {keys[0]}
    elif scenario == "fault-head-last-arm":
        # The head of the LAST arm in planned order -- payload 46 of 90, and the exact item that
        # cost a paid run on 2026-11-30.  `fault-head` kills payload 1, which aborted at call 1
        # even BEFORE the head probe existed, so it could never have caught the defect: the
        # scenario that can see the failure is this one, and it did not exist until the failure
        # had already been paid for.  Derived from the order like every other dead set, so it
        # follows the arm list rather than restating it.
        seen, heads = set(), []
        for k in keys:
            if k[0] not in seen:
                seen.add(k[0])
                heads.append(k)
        chk(len(heads) > 1, "this scenario needs at least two arms to say anything; the payloads "
                            "carry %d" % len(heads))
        chk(keys.index(heads[-1]) > 1, "the last arm's head is at planned index %d, so this "
                                       "scenario would not be distinguishable from fault-head"
                                       % keys.index(heads[-1]))
        dead = {heads[-1]}
    elif scenario == "dead-items":
        chk(len(keys) > CONSECUTIVE_FAIL_ABORT,
            "the population is too small to script %d consecutive dead items"
            % CONSECUTIVE_FAIL_ABORT)
        dead = set(keys[1:1 + CONSECUTIVE_FAIL_ABORT])
    _StubHandler.dead = dead
    _StubHandler.scenario = scenario
    _StubHandler.table = table
    _StubHandler.state = {}
    srv = ThreadingHTTPServer((STUB_HOST, 0), _StubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, "http://%s:%d/v1/chat/completions" % (STUB_HOST, srv.server_address[1])


# ------------------------------------------------------------------------------------- the self-test
SELF_TEST_PIN = 473


def self_test():
    u"""The parser, the decision rule, the secondary and the falsifier arithmetic over hand-made
    inputs.  No files, no network.  The check COUNT is asserted: an exception in a hand-rolled
    suite ends the run silently, and that has cost this lane 40 assertions once already."""
    before = CHECKS
    chk(not HEB.search(PROMPT), "the prompt carries Hebrew")
    chk("page" not in PROMPT.lower().replace("page of a", "").replace("on the page", ""),
        "the prompt names a page number or a note")
    # --- the parser, including the three outcomes of `present`
    for raw, want in [('{"hebrew_present":"yes","consonants":"\u05d0\u05d1","reason":"x"}', True),
                      ('{"hebrew_present":"no","consonants":"","reason":"x"}', False),
                      ('```json\n{"hebrew_present":"YES","consonants":"\u05d0"}\n```', True),
                      ('{"hebrew_present":"maybe"}', None),
                      ("no idea", None),
                      ("not sure", None),
                      ("No clear view of this crop.", None),
                      ("Yes, I think so, but the edge is cut.", None),
                      ("no", False),
                      ("Yes.", True),
                      ("hebrew_present: no", False),
                      ("", None)]:
        got = parse_presence(raw)[0]
        chk(got is want, "parse_presence(%r) -> %r, wanted %r" % (raw[:40], got, want))
    # The reply is never stored in the field the secondary reads as a transcription.
    chk(parse_presence("Yes, I see \u05d0\u05d1 here")[1] == "\u05d0\u05d1",
        "an unparsed reply's prose leaked into the consonants field")
    chk(parse_presence("no idea")[2] == "no idea",
        "an unparsed reply is not kept verbatim as the reason")
    chk(parse_presence('{"hebrew_present":"yes","consonants":["\u05d0","\u05d1"]}')[1]
        == "\u05d0 \u05d1", "a list of consonants is not joined")
    # --- bare_consonants: nikud is stripped for the SECONDARY only
    chk(bare_consonants("\u05d0\u05b8") == "\u05d0", "nikud is not stripped")
    chk(bare_consonants(None) == "", "None is not the empty skeleton")
    # --- the decision rule, all four outcomes, both orders of the pair
    arms = ["a1", "a2"]
    rows = [{"span_id": "p1:n0", "stratum": "clean", "page_file": 100, "page_printed": 12},
            {"span_id": "p2:n0", "stratum": "clean", "page_file": 101, "page_printed": 13},
            {"span_id": "p3:n0", "stratum": "control", "page_file": 102, "page_printed": 14},
            {"span_id": "p4:n0", "stratum": "clean", "page_file": 103, "page_printed": 15}]

    def rec(sid, arm, present, error=None):
        return {"span_id": sid, "arm": arm, "present": present, "error": error,
                "consonants": "", "retries": 0}

    recs = [rec("p1:n0", "a1", True), rec("p1:n0", "a2", True),
            rec("p2:n0", "a1", False), rec("p2:n0", "a2", False),
            rec("p3:n0", "a1", True), rec("p3:n0", "a2", False),
            rec("p4:n0", "a1", None, "unparseable:text"), rec("p4:n0", "a2", True)]
    d = dict((x["span_id"], x["verdict"]) for x in decide(recs, rows, arms))
    chk(d == {"p1:n0": "present", "p2:n0": "absent_candidate", "p3:n0": "disputed",
              "p4:n0": "unmeasured"}, "the decision rule: %r" % d)
    # the pair is unordered: swapping which arm disagreed must not change the verdict
    swapped = [rec("p3:n0", "a1", False) if r["span_id"] == "p3:n0" and r["arm"] == "a1"
               else (rec("p3:n0", "a2", True) if r["span_id"] == "p3:n0" else r) for r in recs]
    chk([x["verdict"] for x in decide(swapped, rows, arms) if x["span_id"] == "p3:n0"]
        == ["disputed"], "disputed is not symmetric in the arms")
    # an ERROR on one arm is not an `absent`: that is the whole point of the third outcome
    err = [rec("p1:n0", "a1", False, "http500"), rec("p1:n0", "a2", False)]
    chk([x["verdict"] for x in decide(err, rows[:1], arms)] == ["unmeasured"],
        "an item error on one arm scored as a pair")
    # --- the secondary's four classes
    srows = [{"span_id": "p1:n0", "stratum": "clean", "page_file": 100,
              "signature": "\u05d0\u05d1"},
             {"span_id": "p3:n0", "stratum": "control", "page_file": 102, "signature": None}]
    census = {100: [("p1:n0", "\u05d0\u05d1"), ("p1:n1", "\u05d2\u05d3")]}
    sr = [{"span_id": "p1:n0", "arm": "a1", "present": True, "error": None,
           "consonants": "\u05d0\u05d1"},
          {"span_id": "p1:n0", "arm": "a2", "present": True, "error": None,
           "consonants": "\u05d2\u05d3"},
          {"span_id": "p3:n0", "arm": "a1", "present": True, "error": None,
           "consonants": "\u05d0"}]
    got = secondary(sr, srows, census)
    chk([g["class"] for g in got] == ["matches_own_signature",
                                      "matches_another_note_on_the_page",
                                      "undefined_no_signed_string"],
        "the secondary classes: %r" % [g["class"] for g in got])
    chk(got[1]["matched"] == "p1:n1", "the mislocation match does not name the other note")
    sr2 = [{"span_id": "p1:n0", "arm": "a1", "present": True, "error": None,
            "consonants": "\u05d8\u05d8\u05d8"}]
    chk(secondary(sr2, srows, census)[0]["class"] == "unattributed",
        "a read matching nothing is not unattributed")
    # a present read whose consonants are empty is not a match to anything
    sr3 = [{"span_id": "p1:n0", "arm": "a1", "present": True, "error": None, "consonants": ""}]
    chk(secondary(sr3, srows, census)[0]["class"] == "unattributed",
        "an empty read matched a signature")
    # --- the falsifiers: the REAL approved lock, driven by synthetic rows and records
    lk = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    chk_falsifier_shape(lk["falsifiers"])
    chk(True, "the shape guard accepts the real approved lock")
    for why, mut in [("a sixth falsifier key", dict(lk["falsifiers"], F6="x")),
                     ("a missing key", dict((k, v) for k, v in lk["falsifiers"].items()
                                            if k != "F5")),
                     ("dict values", dict((k, {"fires_if": v, "then": "t"})
                                          for k, v in lk["falsifiers"].items())),
                     ("the predecessor's list", [{"id": "F1", "fires_if": "x", "then": "t"}])]:
        try:
            chk_falsifier_shape(mut)
            raise AssertionError("passed")
        except AssertionError as e:
            chk("passed" != str(e) and "falsifiers" in str(e),
                "the shape guard did not refuse %s: %s" % (why, e))
    try:
        falsifiers(dict(lk, falsifiers=dict(lk["falsifiers"], F6="x")), [], [], arms)
        raise AssertionError("passed")
    except AssertionError as e:
        chk("falsifiers" in str(e) and "passed" != str(e), "falsifiers() evaluated a mutated lock")
    arms_f = list(lk["run"]["arms"])
    op, qw = arms_f
    frows = [{"span_id": "p1:n0", "crop_sha16": "aaaa"}, {"span_id": "p2:n0", "crop_sha16": "bbbb"}]

    def frec(sid, arm, sha, mr, cost=0.01, stop="end_turn", usage=None, err=None):
        return {"span_id": sid, "arm": arm, "crop_sha16_sent": sha, "model_returned": mr,
                "cost_usd": cost, "stop_reason": stop, "error": err,
                "usage": usage if usage is not None else
                {"input_tokens": 1, "output_tokens": 1,
                 "output_tokens_details": {"thinking_tokens": 10}},
                "reply_top_level_keys": ["content", "id", "usage"]}

    good = [frec("p1:n0", op, "aaaa", op), frec("p2:n0", op, "bbbb", op, usage={
                "input_tokens": 1, "output_tokens": 1,
                "output_tokens_details": {"thinking_tokens": 30}}),
            frec("p1:n0", qw, "aaaa", qw), frec("p2:n0", qw, "bbbb", qw)]

    def V(recs_):
        return dict(((x["id"], x["proposition"]), x) for x in falsifiers(lk, recs_, frows, arms_f))

    g = V(good)
    chk(all(set(x) == set(FALSIFIER_KEYS) and x["namespace"] == "falsifiers"
            and x["registered_text"] == lk["falsifiers"][x["id"]] for x in g.values()),
        "a falsifier entry is not the registered shape or the lock's prose verbatim")
    chk(g[("F1", "model_returned_differs_across_routes")]["verdict"] == "fired"
        and g[("F1", "model_returned_differs_across_routes")]["measured"]["fires_by_construction"],
        "F1 as written did not fire on the renamed id")
    chk(g[("F1", "model_returned_equals_registered_id")]["verdict"] == "not_fired",
        "F1 on the registered id fired over clean rows")
    chk(g[("F2", "opus_stop_reason_refusal")]["verdict"] == "not_fired"
        and g[("F3", "recomputed_cost_exceeds_ceiling")]["verdict"] == "not_fired"
        and g[("F4", "sent_crop_sha_not_in_approved_sheet")]["verdict"] == "not_fired",
        "F2/F3/F4 fired over clean rows")
    f5 = g[("F5", "realized_effort_reported_is_low")]
    chk(f5["verdict"] == "unevaluable" and f5["measured"]["thinking_tokens"]
        == {"n": 2, "min": 10, "median": 20.0, "max": 30}
        and f5["measured"]["requested_effort"] == "low"
        and f5["measured"]["request_accepted"] is True
        and f5["measured"]["reply_usage_keys"] == ["input_tokens", "output_tokens",
                                                   "output_tokens_details"],
        "F5 is not an unevaluable carrying the thinking-token proxy: %r" % f5)
    bad = [dict(good[0], model_returned="other/model")] + good[1:]
    chk(V(bad)[("F1", "model_returned_equals_registered_id")]["verdict"] == "fired",
        "a substituted model_returned did not fire F1 on the registered id")
    chk(V([dict(good[0], stop_reason="refusal")] + good[1:])[("F2", "opus_stop_reason_refusal")]
        ["verdict"] == "fired", "a refusal row did not fire F2")
    chk(V([dict(good[0], cost_usd=2.0)] + good[1:])[("F3", "recomputed_cost_exceeds_ceiling")]
        ["verdict"] == "fired", "a cost over the ceiling did not fire F3")
    chk(V([dict(good[0], crop_sha16_sent="zzzz")] + good[1:])
        [("F4", "sent_crop_sha_not_in_approved_sheet")]["verdict"] == "fired",
        "a crop outside the sheet did not fire F4")
    f5n = V([frec("p1:n0", op, "aaaa", op, usage={"input_tokens": 1, "output_tokens": 1})])[
        ("F5", "realized_effort_reported_is_low")]
    chk(f5n["verdict"] == "unevaluable" and f5n["measured"]["thinking_tokens"]["n"] == 0,
        "F5 over a reply with no thinking-token field is not an unevaluable with n=0")
    # --- scoreability: the lock's preconditions verbatim, no falsifier-keyed withdrawal
    sc = scoreability(lk, falsifiers(lk, good, frows, arms_f), [{"verdict": "present"}])
    chk(sc["preconditions"] == lk["scoreability_preconditions"] and len(sc["preconditions"]) == 4,
        "the lock's four preconditions are not carried verbatim")
    chk(sc["route_comparison"] == "cost only" and "COMPARABILITY_item4" in
        sc["route_comparison_cite"], "the route comparison is not recorded as cost only")
    chk(sc["clean_stratum"].startswith("a count") and "F1:model_returned_differs_across_routes"
        in sc["fired"], "F1 as written fired and still changed the stratum's scoreability")
    chk(scoreability(lk, falsifiers(lk, [dict(good[0], stop_reason="refusal")] + good[1:],
                                    frows, arms_f), [])["clean_stratum"].startswith("a count"),
        "a fired F2 withdrew the stratum under a rule the lock does not register")
    chk(scoreability(lk, [], [{"verdict": "unmeasured"}])["clean_stratum"] == "PARTIAL",
        "an unmeasured item did not make the run partial")
    # --- the leak predicate fires on both populations
    for h in FORBIDDEN_HOSTS:
        try:
            scan_for_leaks("x %s y" % h, "a synthetic record")
            raise AssertionError("the leak scan passed %s" % h)
        except AssertionError as e:
            chk("forbidden host" in str(e), "the leak scan raised the wrong thing for %s" % h)
    try:
        scan_for_leaks("sk-or-" + "v1-" + "B" * 24, "a synthetic record")
        raise AssertionError("the leak scan passed key material")
    except AssertionError as e:
        chk("key material" in str(e), "the leak scan raised the wrong thing for a key")
    try:
        scan_for_leaks("x-api-key " + "sk-ant-" + "A" * 24, "a synthetic record")
        raise AssertionError("the leak scan passed an Anthropic key")
    except AssertionError as e:
        chk("key material" in str(e), "the leak scan raised the wrong thing for an Anthropic key")
    # both directions: a real-shaped fake is refused (above); prose naming the prefix is admitted
    _before = CHECKS
    scan_for_leaks("the prefixes are `sk-ant-` and `sk-or-`, in prose", "a synthetic record")
    chk(CHECKS > _before, "the leak scan did not run over the prefix-only prose")
    chk(KEY_VALUE_RE.search("`sk-ant-`") is None and KEY_VALUE_RE.search("sk-ant-" + "A" * 24),
        "the key-value pattern admits a real-shaped key or refuses a bare prefix")
    # --- GATE 0S, two-sided: the indent=1 lock passes, a body whose COMPACT form matches is refused
    _lk = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    _lkb = dict((k, v) for k, v in _lk.items() if k != "self_sha16")
    chk(lock_hash_verdict(_lkb, LOCK_SHA) == (True, True),
        "GATE 0S does not accept the real indent=1 lock: %r" % (lock_hash_verdict(_lkb, LOCK_SHA),))
    chk(lock_hash_verdict(_lkb, sha16(_lkb)) == (False, False),
        "GATE 0S accepted a claim equal to the COMPACT digest of the real lock")
    # `{}` serialises identically either way, so its digest matches BOTH recipes: only the negative
    # assertion can see that the pin has stopped distinguishing them.
    chk(lock_hash_verdict({}, sha16({})) == (True, False),
        "the negative assertion did not bite on a body whose two forms coincide")
    # --- the run approval: three scopes, all ok; and each broken copy refuses
    _ra = json.loads(RUN_APPROVAL.read_text(encoding="utf-8"))
    chk(sha16_bytes(json.dumps(dict((k, v) for k, v in _ra.items() if k != "self_sha16"),
                               ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8"))
        == RUN_APPROVAL_SHA, "RUN_APPROVAL does not self-hash to its pinned name")
    _ceil = _lk["cost"]["ceiling_usd"]
    _ch = lock_chain(_lk, A)
    _rs = approval_scopes(_ra, ATTEMPT, LOCK_SHA, _ceil, _ch)
    chk(len(_rs) == 3 and all(x["ok"] for x in _rs),
        "the real run approval does not license the real lock: %r"
        % [(x["scope"], x["ok"]) for x in _rs])
    _noL = dict((k, v) for k, v in _ra.items() if k != "approves_lock_self_sha16")
    for _lab, _rc, _scope in (
            ("no lock field", _noL, "lock"),
            ("the predecessor lock", dict(_ra, approves_lock_self_sha16="1ba83cb786a4a604"), "lock"),
            ("ceiling 0.72", dict(_ra, approves_ceiling_usd=0.72), "ceiling")):
        _o = dict((x["scope"], x) for x in approval_scopes(_rc, ATTEMPT, LOCK_SHA, _ceil, _ch))
        chk(_o[_scope]["ok"] is False and not all(x["ok"] for x in _o.values()),
            "an approval with %s still licensed the run" % _lab)
    chk("approved >= registered" in dict((x["scope"], x) for x in approval_scopes(
        dict(_ra, approves_ceiling_usd=0.72), ATTEMPT, LOCK_SHA, _ceil, _ch))["ceiling"]["direction"],
        "the ceiling scope does not state its direction")
    try:
        chk_ctrl_attempt({"approves_attempts": [3]})
        raise AssertionError("the pixel approval for attempt 3 licensed attempt 1")
    except AssertionError as e:
        chk("licenses attempts" in str(e), "the pixel-approval attempt check raised the wrong "
                                           "thing: %s" % e)
    chk_ctrl_attempt({"approves_attempts": [ATTEMPT]})
    # --- the reasoning toggle: read out of the lock, and it has to REACH the body
    _ARMS = [ANTHROPIC_ARM, "qwen/qwen3.7-plus"]

    def _rlock(off, arms=None):
        return {"run": {"arms": list(_ARMS if arms is None else arms), "channels": ["bare"],
                        "draws_per_item": 1, "max_tokens": LOCK.MAX_TOKENS_PINNED, "calls": 90,
                        "reasoning_disabled_for": off}}

    _a, _c, _n, _off = run_params(_rlock(["qwen/qwen3.7-plus"]))
    chk(_off == ("qwen/qwen3.7-plus",), "run_params did not return the lock's toggle: %r" % (_off,))
    chk(run_params(_rlock([]))[3] == (), "an empty toggle list did not come back empty")
    _b_q = build_body("qwen/qwen3.7-plus", "AAAA", 10, _off)
    _b_o = build_body(ANTHROPIC_ARM, "AAAA", 10, _off)
    chk(_b_q.get("reasoning") == {"enabled": False},
        "the named arm's body carries no disabled-reasoning flag, so the attempt would send the "
        "payload that faulted: %r" % (_b_q.get("reasoning"),))
    chk("reasoning" not in _b_o,
        "the flag reached an arm the lock did not name -- opus is ANSWERING and is not being "
        "changed by this lock")
    chk(canon(build_body("qwen/qwen3.7-plus", "AAAA", 10, ())) == canon(
        dict((k, v) for k, v in _b_q.items() if k != "reasoning")),
        "the flag is not the ONLY difference the toggle makes to the body")
    # --- the two wires.  The Messages body must not carry `temperature` (claude-opus-5-5 answers
    # HTTP 400 to one) and the chat body must still carry it; neither may carry the other's fields.
    chk("temperature" not in _b_o,
        "the messages-wire body carries `temperature`, which claude-opus-5-5 refuses with a 400")
    chk(_b_q.get("temperature") == 0, "the chat-wire body lost `temperature: 0`")
    chk(_b_o.get("output_config") == {"effort": "low"}
        and "thinking" not in _b_o and "provider" not in _b_o and "usage" not in _b_o,
        "the messages-wire body is not exactly the pinned Anthropic shape: %r" % sorted(_b_o))
    chk(route_of(ANTHROPIC_ARM)["wire"] == "messages" and route_of("qwen/qwen3.7-plus")["wire"] == "chat"
        and route_of(ANTHROPIC_ARM)["host"] == ANTHROPIC_HOST
        and route_of("qwen/qwen3.7-plus")["host"] == OPENROUTER_HOST,
        "the route table does not send the arms where the spec says")
    for _arm, _bd in ((ANTHROPIC_ARM, _b_o), ("qwen/qwen3.7-plus", _b_q)):
        chk(body_image_b64(_arm, _bd) == "AAAA", "the image re-derivation failed on the %s wire"
            % route_of(_arm)["wire"])
    # --- the dv-checkout redirect, BOTH directions, in whichever mode this suite is run.
    # PRECONDITION, stated rather than borrowed: these drive `leaks_in` with a synthetic namespace,
    # so they hold whether or not LANEB_DV_ROOT is set for this process.  A test that only ran
    # under the override would stop testing on the day the override is dropped.
    _sh, _mn = Path("C:/x/dr-voluminous"), Path("C:/x/dv-laneB")
    _ns = [("m", {"IN_SHARED": _sh / "reextract_vol1/audits/f.json",
                  "IN_MINE": _mn / "reextract_vol1/audits/f.json",
                  "SIBLING": Path("C:/x/dr-voluminous-other/f.json"),
                  "THE_ROOT_ITSELF": _sh,
                  "ALLOWED_TUPLE": (_mn / "a", _sh / "b"),
                  "NOT_A_PATH": 7})]
    _lk = leaks_in(_ns, _sh, _mn)
    chk(_lk == ["m.ALLOWED_TUPLE = %s" % (_sh / "b"),
                "m.IN_SHARED = %s" % (_sh / "reextract_vol1/audits/f.json"),
                "m.THE_ROOT_ITSELF = %s" % _sh],
        "the shared-path guard does not see what it must see, or sees what it must not: %r" % (_lk,))
    chk(leaks_in([("m", {"IN_MINE": _mn / "f", "SIBLING": Path("C:/x/dr-voluminous-other/f")})],
                 _sh, _mn) == [],
        "the guard reports a leak for a path that is NOT in the shared checkout -- a substring "
        "match would do that, and would make the gate unpassable")
    chk(leaks_in([("m", {"NESTED": _sh / "wt/reextract_vol1/audits/f"})],
                 _sh, _sh / "wt") == [],
        "a worktree nested inside the shared checkout must not be reported as a leak")
    # and the override itself: a path that is not a checkout of dr-voluminous is refused, not used
    _saved = os.environ.get(DV_ROOT_ENV)
    try:
        os.environ[DV_ROOT_ENV] = str(Path(tempfile.gettempdir()) / "definitely-not-a-dv-checkout")
        try:
            resolve_dv_root()
            raise AssertionError("resolve_dv_root accepted a directory that is not a dv checkout")
        except SystemExit:
            chk(True, "the dv-root override refuses a path that is not a checkout of "
                      "dr-voluminous -- it decides where the run writes")
        os.environ[DV_ROOT_ENV] = str(WS.LANE_B)
        try:
            resolve_dv_root()
            raise AssertionError("resolve_dv_root accepted a checkout of the WRONG repository")
        except SystemExit:
            chk(True, "the dv-root override refuses a checkout of another repository, which is a "
                      "git worktree and so passes any test that only asks `is this a worktree`")
    finally:
        if _saved is None:
            os.environ.pop(DV_ROOT_ENV, None)
        else:
            os.environ[DV_ROOT_ENV] = _saved
    chk((os.environ.get(DV_ROOT_ENV) or None) == _saved,
        "the override test did not restore the environment it borrowed")
    # --- the audits-subtree rewrite.  Driven on a synthetic namespace so these hold in BOTH
    # modes: with the override set and without it.  The first dry-run from the worktree refused
    # with 17 constants still pointing into the shared checkout, every one DERIVED at its own
    # module's import time, which is the defect this rewrite exists to make unrepeatable.
    _sa = Path("C:/x/dr-voluminous/reextract_vol1/audits")
    _ma = Path("C:/x/dv-laneB/reextract_vol1/audits")
    _ns = {"AS_PATH": _sa / "sheet.json",
           "AS_STR": str(_sa / "pool.json"),
           "THE_BASE_ITSELF": _sa,
           "SIBLING_DIR": _sa.parent / "audits-other" / "f.json",
           "OUTSIDE_SUBTREE": Path("C:/x/dr-voluminous/commentary/volume1"),
           "SHARED_DV": Path("C:/x/dr-voluminous"),
           "A_TUPLE": (Path("C:/x/goatyard-laneB"), _sa / "t.json"),
           "NOT_A_PATH": 7}
    _ch = rebind_shared_audits([("m", _ns)], _sa, _ma)
    chk(_ns["AS_PATH"] == _ma / "sheet.json",
        "the rewrite did not move a Path under the shared audits dir: %s" % (_ns["AS_PATH"],))
    chk(_ns["AS_STR"] == str(_ma / "pool.json") and isinstance(_ns["AS_STR"], str),
        "the rewrite did not preserve `str`: sealed_boundary.POOL is a str, and handing that module "
        "a Path would work until something concatenated it.  Got %r" % (_ns["AS_STR"],))
    chk(_ns["THE_BASE_ITSELF"] == _ma,
        "the rewrite skipped the audits dir itself, which is the value of diag.DATA and score45.A")
    chk(_ns["SIBLING_DIR"] == _sa.parent / "audits-other" / "f.json",
        "the rewrite moved a path under a SIBLING directory whose name merely starts with the "
        "audits dir's: that is a prefix test done as a substring test")
    chk(_ns["OUTSIDE_SUBTREE"] == Path("C:/x/dr-voluminous/commentary/volume1"),
        "the rewrite reached outside the audits subtree, which is exactly what it must not do")
    chk(_ns["SHARED_DV"] == Path("C:/x/dr-voluminous"),
        "the rewrite rewrote SHARED_DV, destroying the reference the guard compares against")
    chk(isinstance(_ns["A_TUPLE"], tuple) and _ns["A_TUPLE"][1] == _ma / "t.json"
        and _ns["A_TUPLE"][0] == Path("C:/x/goatyard-laneB"),
        "the rewrite mishandled a tuple: write_scope.ALLOWED is a tuple of roots, and a rewrite "
        "that missed it would leave the write guard admitting the shared tree.  Got %r"
        % (_ns["A_TUPLE"],))
    chk(_ns["NOT_A_PATH"] == 7, "the rewrite touched a non-path value")
    chk(len(_ch) == 4, "the rewrite reported %d changes, expected the 4 it made: %s" % (len(_ch), _ch))
    # THE TEST THAT KEEPS THE GUARD HONEST.  After the rewrite has run, the guard must STILL report
    # the value outside the audits subtree.  If the rewrite were ever widened to the whole shared
    # root, the guard would pass by construction and would confirm only that the rewriter ran --
    # and this check is what fails instead of that happening silently.
    _left = leaks_in([("m", _ns)], Path("C:/x/dr-voluminous"), Path("C:/x/dv-laneB"))
    chk(_left == ["m.OUTSIDE_SUBTREE = " + str(Path("C:/x/dr-voluminous/commentary/volume1")),
                  "m.SIBLING_DIR = " + str(_sa.parent / "audits-other" / "f.json")],
        "after the rewrite the guard must still see the shared path OUTSIDE the rewritten subtree, "
        "or the guard is true by construction.  It reported: %s" % (_left,))
    # --- the parse adapter, both wires, including the thinking block and the refusal fault
    _pm = parse_api_response(ANTHROPIC_ARM, {
        "id": "msg_1", "model": ANTHROPIC_ARM, "stop_reason": "end_turn",
        "content": [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": " a"},
                    {"type": "text", "text": "b "}],
        "usage": {"input_tokens": 1000, "output_tokens": 100}})
    chk(_pm["raw"] == "ab" and _pm["provider"] is None and _pm["usage_in"] == 1000
        and abs(_pm["cost_usd"] - (1000 * 4e-6 + 100 * 2e-5)) < 1e-12
        and _pm["finish_reason"] == "end_turn" and _pm["gen_id"] == "msg_1",
        "the messages parse is wrong: %r" % (_pm,))
    _pc = parse_api_response("qwen/qwen3.7-plus", {
        "id": "g1", "model": "m", "provider": "P", "choices": [{"message": {"content": " x "},
                                                               "finish_reason": "stop"}],
        "usage": {"cost": 0.5, "prompt_tokens": 7, "completion_tokens": 3}})
    chk(_pc["raw"] == "x" and _pc["cost_usd"] == 0.5 and _pc["usage_out"] == 3
        and _pc["provider"] == "P", "the chat parse is wrong: %r" % (_pc,))
    try:
        parse_api_response(ANTHROPIC_ARM, {"id": "r", "stop_reason": "refusal", "content": [],
                                           "usage": {"input_tokens": 1, "output_tokens": 0}})
        raise AssertionError("a refusal did not fault the run")
    except S.RunFault:
        chk(True, "a refusal is a run-level fault")
    # --- BORN TEST (2026-12-06): a reply whose meters are ABSENT must not raise.
    # Before the fix this block read `d["usage"]` and `d["content"]` directly, so each of the four
    # shapes below raised KeyError or TypeError -- AFTER the money is spent, which loses the run and
    # not merely the item.  Found by probing the parse with documented reply shapes the stub never
    # scripts; the stub's own reply was authored to match this function, so it agrees by
    # construction.  The assertion is that the meters come back ABSENT (None) and never 0: a zero
    # input-token count prices the call at $0 and the ceiling check would pass it.
    for _nm, _rp in (
            ("no usage key", {"id": "u0", "model": ANTHROPIC_ARM, "stop_reason": "end_turn",
                              "content": [{"type": "text", "text": "a"}]}),
            ("usage is null", {"id": "u1", "model": ANTHROPIC_ARM, "stop_reason": "end_turn",
                               "content": [{"type": "text", "text": "a"}], "usage": None}),
            ("usage without the token counts",
             {"id": "u2", "model": ANTHROPIC_ARM, "stop_reason": "end_turn",
              "content": [{"type": "text", "text": "a"}],
              "usage": {"output_tokens_details": {"thinking_tokens": 4}}}),
            ("no content key", {"id": "u3", "model": ANTHROPIC_ARM, "stop_reason": "end_turn",
                                "usage": {"input_tokens": 3, "output_tokens": 1}})):
        _p = parse_api_response(ANTHROPIC_ARM, _rp)
        chk(_p["cost_usd"] is None if _nm != "no content key" else _p["cost_usd"] is not None,
            "a reply with %s priced the call anyway: %r" % (_nm, _p["cost_usd"]))
        chk(_p["gen_id"] == _rp["id"] and _p["stop_reason"] == "end_turn",
            "a reply with %s lost the fields it DOES carry: %r" % (_nm, _p))
    _pu = parse_api_response(ANTHROPIC_ARM, {"id": "u0", "model": ANTHROPIC_ARM,
                                             "stop_reason": "end_turn",
                                             "content": [{"type": "text", "text": "a"}]})
    chk(_pu["usage"] is None and _pu["usage_in"] is None and _pu["usage_out"] is None
        and _pu["raw"] == "a" and _pu["reply_top_level_keys"] == ["content", "id", "model",
                                                                 "stop_reason"],
        "an absent `usage` must be recorded absent, with the rest of the reply intact: %r" % (_pu,))
    chk(parse_api_response(ANTHROPIC_ARM, {"id": "u3", "model": ANTHROPIC_ARM,
                                           "stop_reason": "end_turn",
                                           "usage": {"input_tokens": 3,
                                                     "output_tokens": 1}})["raw"] == "",
        "an absent `content` must give the empty string, which is an ITEM-level parse failure")
    # and the shapes a live API may add at any time must not disturb the fields we read
    _px = parse_api_response(ANTHROPIC_ARM, {
        "id": "x1", "model": ANTHROPIC_ARM, "stop_reason": "end_turn", "container": None,
        "content": [{"type": "text", "text": "a"}],
        "usage": {"input_tokens": 2, "output_tokens": 1, "some_new_meter": 7,
                  "output_tokens_details": {"thinking_tokens": 9}}})
    chk(_px["usage"]["some_new_meter"] == 7 and "container" in _px["reply_top_level_keys"]
        and _px["usage"]["output_tokens_details"]["thinking_tokens"] == 9,
        "an unknown field must be CARRIED, not dropped -- the whole `usage` dict is the record")
    # --- the endpoint gate fails when an arm's host is anything else
    _ua = dict((a, route_of(a)["url"]) for a in _ARMS)
    _pl = [{"arm": a, "body": {}, "row": {"crop_file": "x" + diag.OFFNET_SUFFIX}} for a in _ARMS]
    gate_endpoint("send", None, _pl, _ARMS, _ua)
    for _bad_u in ("https://example.invalid/v1/messages", "https://openrouter.ai/v1/messages"):
        try:
            gate_endpoint("send", None, _pl, _ARMS, dict(_ua, **{ANTHROPIC_ARM: _bad_u}))
            raise AssertionError("the send gate passed an arm sent to %s" % _bad_u)
        except AssertionError as e:
            chk("GATE 6" in str(e), "the send gate raised the wrong thing for %s: %s" % (_bad_u, e))
    for _bad, _needle, _why in (
            (["qwen/qwen-3.7-plus"], "is not one of its arms", "a one-character typo in an arm name"),
            (["qwen/qwen3.7-plus:batch"], "is not one of its arms", "a :batch variant"),
            (["qwen/qwen3.7-plus", "qwen/qwen3.7-plus"], "names an arm twice", "a duplicate"),
            ([ANTHROPIC_ARM, "qwen/qwen3.7-plus", "x/y"], "is not one of its arms",
             "a third name alongside the two real arms")):
        try:
            run_params(_rlock(_bad))
            raise AssertionError("run_params accepted %s: %r" % (_why, _bad))
        except AssertionError as _x:
            chk(_needle in str(_x), "%s was refused for the wrong reason: %s" % (_why, str(_x)[:100]))
    _nokey = _rlock([])
    del _nokey["run"]["reasoning_disabled_for"]
    try:
        run_params(_nokey)
        raise AssertionError("run_params accepted a lock with no reasoning_disabled_for at all")
    except AssertionError as _x:
        chk("registers no `reasoning_disabled_for`" in str(_x),
            "an unregistered toggle aborted instead of refusing: %s" % str(_x)[:120])

    # --- the clean-run exclusion, which is a gate WEAKENED and so has to be shown to admit one
    # thing only.  The send case is what it was written for and it is unreachable in a stub run
    # (`debug/` is gitignored, so the journal never reaches the porcelain), so: synthetic states.
    _JN = "JOURNAL_localizer45_0123456789abcdef.jsonl"
    def _st(paths):
        return {"laneB": {"head": "h", "dirty": False, "n": 0, "paths": []},
                "dr_voluminous": {"head": "h", "dirty": bool(paths), "n": len(paths),
                                  "paths": list(paths)}}
    _s = _st([])
    _e = _st(["?? reextract_vol1/audits/%s" % _JN])
    _v = gate_clean_run(_s, _e, "send", own_outputs=[Path("C:/x/audits") / _JN])
    chk(_v["identical"] and _v["clean_at_both_ends"] and not _v["provisional"],
        "a tree that moved ONLY by this run's own journal came out provisional, so a paid run "
        "could never be clean however still the tree was held")
    chk(_v["before_ignoring_own_outputs"] == {"identical": False, "clean_at_both_ends": False},
        "the unstripped verdict is not recorded beside the stripped one, so the exclusion is "
        "invisible to every later reader")
    chk(_v["ignored_own_outputs"] == [_JN], "the exclusion does not name what it excluded")
    # ... and it must NOT swallow a tree that moved for any other reason.
    _v2 = gate_clean_run(_s, _st(["?? reextract_vol1/audits/%s" % _JN,
                                  " M pipeline/reextract/score45_run.py"]), "send",
                         own_outputs=[Path(_JN)])
    chk(_v2["provisional"] and not _v2["identical"],
        "a real mid-run change rode in alongside the journal: the exclusion is not narrow")
    _v3 = gate_clean_run(_st([]), _st([]), "send", own_outputs=[Path(_JN)])
    chk(not _v3["provisional"], "a still tree with a journal argument came out provisional")
    # The truncation hole: git_state keeps only 12 porcelain lines but counts them all, so stripping
    # the one visible journal line must not report a tree with 30 other changes as clean.
    _big = _st(["?? reextract_vol1/audits/%s" % _JN])
    _big["dr_voluminous"]["n"] = 31
    chk(gate_clean_run(_s, _big, "send", own_outputs=[Path(_JN)])["provisional"],
        "a tree with 30 unlisted changes was called clean because the one line git_state did show "
        "happened to be the journal")
    for _bad in ("LOCALIZER45_stub-normal_x.jsonl", "score45_run.py", _JN + ".bak", "JOURNAL.jsonl"):
        try:
            gate_clean_run(_s, _e, "send", own_outputs=[Path(_bad)])
            raise AssertionError("the clean-run exclusion accepted %r" % _bad)
        except AssertionError as _x:
            chk("only this run's own journal" in str(_x),
                "the exclusion refused %r for the wrong reason: %s" % (_bad, str(_x)[:90]))

    # --- the journal: the key, and every line check that stands between a resume and a fake read
    # The send fixture now names BOTH hosts, as `gate_endpoint` returns for the real arm pair, so
    # the host-moves-the-key assertion below exercises the comma-joined form a paid run produces.
    _ep = {"role": "send", "url_host": "%s,%s" % (ANTHROPIC_HOST, OPENROUTER_HOST),
           "hostport": "%s:443,%s:443" % (ANTHROPIC_HOST, OPENROUTER_HOST)}
    _ep_port = dict(_ep, hostport="%s:443,%s:8443" % (ANTHROPIC_HOST, OPENROUTER_HOST))
    chk(journal_key("send", _ep, "pid1") == journal_key("send", _ep_port, "pid1"),
        "the journal key moved with the port, so a stub journal could never be resumed")
    chk(journal_key("send", _ep, "pid1") != journal_key("stub", _ep, "pid1"),
        "a stub run and a paid run share a journal key")
    chk(journal_key("send", _ep, "pid1") != journal_key("send", _ep, "pid2"),
        "the journal key does not move with the payload identity")
    chk(journal_key("send", _ep, "pid1")
        != journal_key("send", {"role": "send", "url_host": "example.invalid"}, "pid1"),
        "the journal key does not move with the host")

    _d = Path(tempfile.mkdtemp(prefix="loc45jt-"))
    _pay = [{"request_sha16": "r1", "arm": "arm/a", "crop_sha16_sent": "c1",
             "row": {"span_id": "p1:n1"}},
            {"request_sha16": "r2", "arm": "arm/a", "crop_sha16_sent": "c2",
             "row": {"span_id": "p2:n1"}}]

    def _line(**kw):
        e = {"kind": "localizer45_journal_line", "mode": "send", "lock_self_sha16": "L",
             "payload_identity": "PID", "request_sha16": "r1", "crop_sha16_sent": "c1", "at": "t",
             "record": {"span_id": "p1:n1", "arm": "arm/a", "request_sha16": "r1", "error": None}}
        e.update(kw)
        return json.dumps(e, sort_keys=True)

    def _jw(*lines):
        p = _d / ("j%d.jsonl" % len(list(_d.glob("*.jsonl"))))
        io.open(str(p), "w", encoding="utf-8", newline="\n").write("".join(l + "\n" for l in lines))
        return p

    def _refuses(p, resuming, needle, why):
        try:
            load_journal(p, "send", _pay, "L", "PID", resuming)
        except AssertionError as e:
            chk(needle in str(e), "%s: refused with %r" % (why, str(e)[:120]))
            return
        raise AssertionError("load_journal accepted %s" % why)

    chk(load_journal(_d / "absent.jsonl", "send", _pay, "L", "PID", False) == {},
        "an absent journal is not an empty one")
    _ok = load_journal(_jw(_line()), "send", _pay, "L", "PID", True)
    chk(list(_ok) == ["r1"] and _ok["r1"]["span_id"] == "p1:n1",
        "a good journal line did not come back as an answered call")
    # An ERROR is money spent and is not an answer: skipping it would leave a hole in the population
    # that no later count could see.
    chk(load_journal(_jw(_line(record={"span_id": "p1:n1", "arm": "arm/a", "request_sha16": "r1",
                                       "error": "http500:x"})),
                      "send", _pay, "L", "PID", False) == {},
        "a journalled ERROR was returned as an answer, so a resume would skip an unmeasured item")
    _refuses(_jw(_line()), False, "without --resume",
             "answers in the journal and no --resume, which is the two-payments case")
    _refuses(_jw(_line(lock_self_sha16="OTHER")), True, "under lock", "a line from another lock")
    _refuses(_jw(_line(payload_identity="OTHER")), True, "payload identity",
             "a line from another payload identity")
    _refuses(_jw(_line(mode="stub")), True, "in mode", "a stub reply offered to a paid run")
    _refuses(_jw(_line(request_sha16="r9")), True, "not one of the",
             "a digest that is not a planned request")
    _refuses(_jw(_line(record={"span_id": "p2:n1", "arm": "arm/a", "request_sha16": "r1",
                               "error": None})),
             True, "planned span and arm", "a record filed under another span's digest")
    _refuses(_jw(_line(record={"span_id": "p1:n1", "arm": "arm/a", "request_sha16": "r9",
                               "error": None})),
             True, "its record says", "a record whose own digest disagrees with its line")
    _refuses(_jw(_line(kind="something_else")), True, "is a ", "a line of another kind")
    _refuses(_jw(_line(), _line(request_sha16="r2",
                                record={"span_id": "p2:n1", "arm": "arm/a",
                                        "request_sha16": "r2", "error": None})),
             True, "a complete pass was paid for",
             "a journal holding every planned answer, which is a lost run and not a resume")
    _refuses(_d / "absent.jsonl", True, "nothing to resume",
             "--resume against a journal that holds nothing")
    shutil.rmtree(str(_d), ignore_errors=True)

    # ---- the three scopes an approval binds.  BORN FAILING, and the thing it is born against is
    # kept here rather than described: `_gate_before_this_commit` is the gate's whole predicate as
    # it stood, and the suite asserts it ACCEPTS the record/run pair the three-scope gate refuses.
    # Without that line, "the new gate refuses this" is a statement about new code only and says
    # nothing about what was wrong; with it, reverting the fix fails this test, which is what being
    # born failing has to mean.  The fixture is not invented: it is the REAL pair -- the shape of
    # APPROVAL_controls4_3ac8580c8853b9f5 against the lock and ceiling the run of 2026-11-30
    # actually used.
    def _gate_before_this_commit(rec, attempt):
        return attempt in (rec.get("approves_attempts") or [])

    _real = {"kind": "APPROVAL_controls4", "approves_attempts": [1],
             "licenses": {"attempt": 1,
                          "run": "localizer45_run.py --send, the presence draw registered in "
                                 "PREDICTIONS_localizer45_bf942e009e51c71e.json"},
             "what_was_approved": ["disclosure of four crops never shown before",
                                   "the spend of about $0.145 on the localizer45 presence draw, "
                                   "attempt 1, ceiling $0.72"]}
    _chain = ["a86bb34963bc2183", "bf942e009e51c71e"]
    _sc = dict((s["scope"], s) for s in approval_scopes(_real, 1, "1ba83cb786a4a604", 1.13, _chain))
    chk(sorted(_sc) == sorted(APPROVAL_SCOPES), "the scopes weighed are %r" % sorted(_sc))
    chk(_sc["attempt"]["ok"] is True, "attempt 1 is in [1] and the gate says otherwise")
    chk(_sc["lock"]["ok"] is False,
        "THE DEFECT: a run under lock 1ba83cb786a4a604 passed a record that names "
        "bf942e009e51c71e")
    chk(_sc["ceiling"]["ok"] is False,
        "THE DEFECT: a run registering a $1.13 ceiling passed a record that approves $0.72")
    chk("bf942e009e51c71e" in _sc["lock"]["why"],
        "the lock refusal does not quote the record's own prose, so a reader cannot see what to "
        "re-approve")
    chk("0.72" in _sc["ceiling"]["why"],
        "the ceiling refusal does not quote the approved price")
    chk(_gate_before_this_commit(_real, 1) is True,
        "the mutation witness no longer reproduces the old gate, so this test has stopped being a "
        "test of the fix")
    chk(_gate_before_this_commit(_real, 1) and not all(s["ok"] for s in _sc.values()),
        "the old gate and the new gate agree on this pair, so nothing was fixed")

    # the guard ADMITS: a record that names this lock and a ceiling at or above the registered one.
    # A fixture set of refusals alone cannot catch a gate that refuses everything.
    _typed = dict(_real, approves_lock_self_sha16="1ba83cb786a4a604", approves_ceiling_usd=1.13)
    for s in approval_scopes(_typed, 1, "1ba83cb786a4a604", 1.13, _chain):
        chk(s["ok"] is True, "the gate refuses a fully licensed run on scope %r: %s"
                             % (s["scope"], s["why"]))
    _gen = dict(_typed, approves_ceiling_usd=1.50)
    chk(all(s["ok"] for s in approval_scopes(_gen, 1, "1ba83cb786a4a604", 1.13, _chain)),
        "a run costing LESS than the approved ceiling was refused; an approved price is a bound, "
        "not a quota to be met")
    # and it refuses one scope at a time, so a refusal locates the fault
    _onelock = dict(_typed, approves_lock_self_sha16="deadbeefdeadbeef")
    _r = dict((s["scope"], s["ok"]) for s in approval_scopes(_onelock, 1, "1ba83cb786a4a604",
                                                             1.13, _chain))
    chk(_r == {"attempt": True, "lock": False, "ceiling": True},
        "a wrong lock alone gave %r, so the refusal does not locate the fault" % (_r,))
    _oneceil = dict(_typed, approves_ceiling_usd=1.12)
    _r = dict((s["scope"], s["ok"]) for s in approval_scopes(_oneceil, 1, "1ba83cb786a4a604",
                                                             1.13, _chain))
    chk(_r == {"attempt": True, "lock": True, "ceiling": False},
        "a ceiling one cent under the registered bound gave %r" % (_r,))
    # a non-numeric or absent price is not a licence, and must not raise on the way to saying no
    for bad in (None, "", "about $1.50", {}):
        s = [x for x in approval_scopes(dict(_typed, approves_ceiling_usd=bad), 1,
                                        "1ba83cb786a4a604", 1.13, _chain)
             if x["scope"] == "ceiling"][0]
        chk(s["ok"] is False, "a ceiling of %r was read as a licence" % (bad,))

    # THE CHAIN IS REPORTED, NOT FOLLOWED.  The approved lock is a genuine ancestor of the running
    # one; admitting it would re-admit the $0.72 -> $1.13 raise that the chain is made of.
    _anc = dict(_typed, approves_lock_self_sha16="bf942e009e51c71e")
    s = [x for x in approval_scopes(_anc, 1, "1ba83cb786a4a604", 1.13, _chain)
         if x["scope"] == "lock"][0]
    chk(s["ok"] is False, "an ANCESTOR of the running lock was accepted: the supersession chain is "
                          "how the ceiling was raised, so following it re-admits every raise")
    chk("supersession" in s["why"] and "a86bb34963bc2183" in s["why"],
        "the refusal does not report the chain it declined to follow")
    chk(s["chain_reported_not_followed"] == _chain, "the chain is not carried into the record")

    # lock_chain itself: bounded, and it cannot raise on the way to a refusal message
    class _NoFile(object):
        def __truediv__(self, _):
            return self
        __div__ = __truediv__

        def exists(self):
            return False
    chk(lock_chain({"supersedes": {"lock_self_sha16": "x"}}, _NoFile()) == ["x"],
        "lock_chain did not stop at a lock that is not on disk")
    chk(lock_chain({}, _NoFile()) == [], "lock_chain invented an ancestor for a lock with none")
    chk(lock_chain({"supersedes": {}}, _NoFile()) == [],
        "an empty supersedes block was read as an ancestor")

    # MEASURED on 2026-11-25, the first execution of this module, and not estimated: the 44 that
    # stood here was a number I wrote while writing the suite and never ran.  It is a snapshot and
    # it says nothing about whether the checks are good -- its one job is that an exception cannot
    # end this hand-rolled suite quietly, which has cost this lane 40 assertions once already.
    # Changing a check means changing SELF_TEST_PIN in the same commit, on purpose.  It is the count
    # BEFORE the pin's own check, so the line the run prints reads one higher; both numbers are real
    # and neither is a typo for the other.  It moved 74 -> 206 on 2026-11-30 with the journal and
    # clean-run suites, and 206 -> 270 the same day with the reasoning toggle, and most of those are
    # not lines of test: `load_journal` asserts six things about every line it reads and `run_params`
    # seven, so each refusal above spends the checks of the lines it got through before refusing
    # 270 -> 294 on 2026-11-30 with the three-scope approval gate and its mutation witness: 24
    # checks, MEASURED by running the suite against the pin that was there and reading what it
    # said, not counted off the source by eye.  The number lives in a module constant rather than inline because the
    # count the suite asserts and the count it reports have to be one term, not two.
    ran = CHECKS - before
    chk(ran == SELF_TEST_PIN,
        "the self-test ran %d checks, not the %d it asserts" % (ran, SELF_TEST_PIN))
    return CHECKS - before


# ------------------------------------------------------------ the tier run (--stub-run / --send --lock)
def sender_identity():
    u"""What actually sends: the sha16 of this file's bytes and of every loaded module whose file is
    under the public worktree (the import closure), as {worktree-relative path: sha16}.  Taken
    immediately before the first call and again after the last, and asserted equal: a sender edited
    or swapped while it ran is not the sender the record names."""
    clo = {}
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            rp = Path(os.path.realpath(f))
            if (rp.is_file() and (PUB_ROOT in rp.parents)
                    and not ({".venv", "site-packages"} & set(rp.relative_to(PUB_ROOT).parts))):
                clo[rp.relative_to(PUB_ROOT).as_posix()] = S.stream_sha16(rp)
        except (OSError, ValueError):
            continue
    return {"file_sha16": S.stream_sha16(Path(__file__)), "closure_sha16": dict(sorted(clo.items()))}


def _journal_answers(jpath):
    u"""(lines, {request_sha16: record}) for the ANSWERED calls in a journal, read back from disk."""
    n, out = 0, {}
    for ln in io.open(str(jpath), encoding="utf-8"):
        if ln.strip():
            n += 1
            rec = json.loads(ln)["record"]
            if not rec.get("error"):
                out[rec["request_sha16"]] = rec
    return n, out


def tier_write_record(path_dir, body):
    u"""The run record: content-addressed, mode "x", re-read and re-hashed after writing."""
    claim = sha16(body)
    p = Path(WS.assert_inside(Path(path_dir) / ("%s%s.json" % (TIER_RECORD_PREFIX, claim)),
                              why="the tier run record"))
    full = dict(body, self_sha16=claim)
    text = json.dumps(full, ensure_ascii=False, sort_keys=True, indent=1)
    scan_for_leaks(text, "the tier run record")
    with io.open(str(p), "x", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    back = json.loads(p.read_text(encoding="utf-8"))
    again = sha16(dict((k, v) for k, v in back.items() if k != "self_sha16"))
    chk(again == claim == back.get("self_sha16") and claim in p.name,
        "the tier run record %s re-hashes to %s, not to the %s it claims" % (p.name, again, claim))
    return p, claim


def tier_run(a, mode):
    u"""`--stub-run --lock` and `--send --lock`: one SEGMENT (one arm) per invocation in a send.

    Exit codes: 0 the run is complete and its record written; 2 refused before any call; 3 a
    run-level fault or an incomplete segment (a HOLD: the journal is on disk, resume it); 4 a
    segment is complete and must be committed before the next one."""
    git_start = git_state_both()
    lock, adm, rows, payloads, pid, facts = tier_precall(a.lock, a.arms, mode, a)
    precall_checks = facts["checks_precall"]
    arms = adm["arms"]
    segments = list(lock["outputs"]["segments"])
    tier_print_header("STUB RUN" if mode == "stub" else "SEND", a.lock, lock, adm, rows, payloads,
                      pid, facts, mode)
    srv = None
    route = None
    try:
        if mode == "send":
            # Pins first, then the route LAST: nothing is resolved, approved or read off disk for
            # a run that was going to be refused anyway.
            chk(a.expect_checks is not None,
                "--send needs --expect-checks N, the count a free --dry-run pinned.")
            chk(a.expect_checks == precall_checks,
                "the pre-call check count is %d and the pin says %d.  Either a gate was added or one "
                "stopped running; find out which before spending." % (precall_checks, a.expect_checks))
            G = facts["guard"]
            try:
                route = G.hosted_route("ANTHROPIC", approval=TIER_ROUTE_APPROVAL,
                                       key_file=os.environ[ANTHROPIC_KEY_FILE_ENV],
                                       purpose="localizer tier run")
                key = route.read_key()
            except Exception as e:
                print("REFUSED: the hosted route was not granted (%s): %s" % (type(e).__name__, e))
                return 2
            urls = urls_by_arm(arms, "send", None)
            chk(all(urls[x] == route_of(x)["url"] and urlparse(urls[x]).hostname == route.host
                    for x in arms),
                "an arm's URL is not its route's, or its host is not the sanctioned route's host")
            keys = {"messages": key, "chat": ""}
            out_dir = facts["replies_dir"]
            endpoint = gate_endpoint("send", urls[arms[0]], payloads, arms, urls)
        else:
            chk(a.out_dir is not None,
                "--stub-run needs --out-dir: the one argument a stub run must state")
            out_dir = Path(WS.assert_inside(Path(a.out_dir), why="--out-dir, before the stub server starts"))
            srv, stub_url = start_stub("normal", {}, payloads)
            keys = {"messages": "stub-not-a-key", "chat": "stub-not-a-key"}
            urls = urls_by_arm(arms, "stub", stub_url)
            endpoint = gate_endpoint("stub", urls[arms[0]], payloads, arms, urls)
            print("  stub            %s, every reply the stub default (no scripted branches)" % stub_url)
        out_dir, created_dir = ensure_out_dir(out_dir, "the tier run's output directory")
        jkey = journal_key(mode, endpoint, pid)
        jpath = out_dir / ("%s%s.jsonl" % (TIER_JOURNAL_PREFIX, jkey))
        if mode == "send":
            chk(jpath == facts["journal_in_dv"],
                "the journal this send opens is not the one P4 looked at")
        done = load_journal(jpath, mode, payloads, lock["self_sha16"], pid, a.resume)
        jdisp = jpath.relative_to(Path(_prm.REPO)).as_posix() if mode == "send" else jpath.name
        print("  journal         %s (%d answered call%s already paid for)"
              % (jdisp, len(done), "" if len(done) == 1 else "s"))
        start_id = sender_identity()
        jfh = open_journal(jpath)
        journal = {"path": jpath, "key": jkey, "fh": jfh, "done": done, "mode": mode,
                   "payload_identity": pid, "lock_sha": lock["self_sha16"], "made": None, "reused": None}
        t0 = time.time()
        while True:
            seg_arm = next((x for x in segments
                            if any(p["arm"] == x and p["request_sha16"] not in done for p in payloads)), None)
            chk(seg_arm is not None, "no incomplete segment, and the journal loader let the run in")
            k = segments.index(seg_arm) + 1
            seg = [p for p in payloads if p["arm"] == seg_arm]
            print("  segment         %d of %d (%s): %d call%s, %d already answered"
                  % (k, len(segments), seg_arm, len(seg), "" if len(seg) == 1 else "s",
                     sum(1 for p in seg if p["request_sha16"] in done)))
            try:
                recs = send_all(seg, keys, urls, endpoint, journal)
            except S.RunFault as e:
                jfh.close()
                print("")
                print("RUN-LEVEL FAULT: %s" % e)
                print("  HOLD: the replies already paid for are in %s; nothing is scored.  Resume "
                      "with the same pins plus --resume." % jdisp)
                return 3
            done.update((r["request_sha16"], r) for r in recs if not r["error"])
            n_ok = sum(1 for r in recs if not r["error"])
            if n_ok != len(seg):
                jfh.close()
                print("")
                print("SEGMENT %d of %d (%s) is INCOMPLETE: %d of %d answered.  Commit %s by path, "
                      "then rerun with the same pins plus --resume to retry the rest."
                      % (k, len(segments), seg_arm, n_ok, len(seg), jdisp))
                return 3
            if k == len(segments):
                break
            if mode == "send" or a.stub_segments:
                jfh.close()
                print("")
                print("SEGMENT %d of %d complete (%s): commit %s to the private repo by path and push "
                      "under the saved-secrets procedure, then rerun with the same pins plus --resume"
                      % (k, len(segments), seg_arm, jdisp))
                return TIER_SEGMENT_EXIT
        jfh.close()
        wall = time.time() - t0
        end_id = sender_identity()
        _diff = sorted(set(start_id["closure_sha16"]) ^ set(end_id["closure_sha16"])
                       | set(k for k in start_id["closure_sha16"]
                             if start_id["closure_sha16"][k] != end_id["closure_sha16"].get(k)))
        chk(start_id == end_id,
            "the sender changed while the run was in flight: the file or a loaded module of the "
            "public worktree hashes differently after the last call than before the first (%s)"
            % (", ".join(_diff) or "localizer45_run.py"))
        git_end = git_state_both()
        n_lines, answers = _journal_answers(jpath)
        chk(len(answers) == len(payloads), "%d answered calls in the journal for %d payloads"
            % (len(answers), len(payloads)))
        by_req = dict((p["request_sha16"], p) for p in payloads)
        per_arm, usage, models = {}, {}, {}
        for rs, r in answers.items():
            x = by_req[rs]["arm"]
            per_arm[x] = per_arm.get(x, 0) + 1
            u = usage.setdefault(x, {"input_tokens": 0, "output_tokens": 0, "cost_usd_at_list": 0.0})
            n_in, n_out = r.get("usage_in") or 0, r.get("out_tokens") or 0
            u["input_tokens"] += n_in
            u["output_tokens"] += n_out
            u["cost_usd_at_list"] += (n_in * price_of(x)["prompt_usd_per_token"]
                                      + n_out * price_of(x)["completion_usd_per_token"])
            models.setdefault(x, set()).add(r.get("model_returned"))
        for u in usage.values():
            u["cost_usd_at_list"] = round(u["cost_usd_at_list"], 6)
        jbytes = jpath.read_bytes()
        body = {
            "kind": TIER_RUN_KIND, "mode": mode, "lane": "Lane B", "session": TIER_SESSION,
            "page_convention": "FILE pages (printed = file - 88)", "hash_rule": HASH_RULE,
            "lock": {"name": Path(a.lock).name, "self_sha16": lock["self_sha16"]},
            "arms": arms, "cap": adm["cap"], "effort": lock["run"]["effort"],
            "payload_identity": pid, "n_calls": len(payloads),
            "checks_precall": precall_checks, "checks_before_record": CHECKS,
            "sender": {"file": "localizer45_run.py", "start": start_id, "end": end_id,
                       "taken": "start: immediately before the first call of the final invocation, "
                                "after every precondition; end: after its last call"},
            "guard": guard_pin.pin_record(),
            "route": ({"endpoint_id": route.endpoint_id, "approval": route.approval}
                      if route is not None else {"endpoint_id": None, "approval": None,
                                                 "note": "stub: a local server, no hosted route"}),
            "git_state_start": git_start, "git_state_end": git_end,
            "journal": {"path": jdisp, "sha256": hashlib.sha256(jbytes).hexdigest(),
                        "bytes": len(jbytes), "lines": n_lines},
            "answered_per_arm": dict((x, per_arm.get(x, 0)) for x in arms),
            "model_returned_per_arm": dict((x, sorted(str(m) for m in models.get(x, ()))) for x in arms),
            "usage_per_arm": dict((x, usage.get(x)) for x in arms),
            "usage_total": {"input_tokens": sum(u["input_tokens"] for u in usage.values()),
                            "output_tokens": sum(u["output_tokens"] for u in usage.values()),
                            "cost_usd_at_list": round(sum(u["cost_usd_at_list"] for u in usage.values()), 6),
                            "priced_by": "the lock's list prices, per token; not what the provider billed"},
            "wall_clock_s_final_invocation": round(wall, 1),
            "scoreable": False,
            "scoreable_reason": "scoring is a separate step over the committed journal",
            "server_version": "not applicable: hosted Messages API; the realized model id per reply is "
                              "recorded instead",
            "what_this_does_NOT_do": [
                "it applies no decision rule and scores nothing",
                "it cannot verify that a committed journal was pushed: push is not verifiable offline; "
                "P4 checks only that the bytes on disk are the committed ones",
                "it does not commit the final segment's journal or this record: both are committed by path "
                "afterwards",
                "it prices at the lock's list prices, which is not the provider's bill",
                "a stub-mode record is evidence about the wiring only",
            ],
        }
        rec_path, claim = tier_write_record(out_dir, body)
        print("")
        print("  record          %s (self_sha16 %s)" % (rec_path.name, claim))
        print("  answered        %s" % ", ".join("%s %d" % (x, per_arm.get(x, 0)) for x in arms))
        print("  checks          %d pre-call, %d now" % (precall_checks, CHECKS))
        if mode == "send":
            print("SEGMENT %d of %d complete (%s): commit %s and %s to the private repo by path and push "
                  "under the saved-secrets procedure" % (k, len(segments), seg_arm, jdisp,
                                                         rec_path.relative_to(Path(_prm.REPO)).as_posix()))
        elif not a.keep:
            rec_path.unlink()
            jpath.unlink()
            if created_dir is not None:
                try:
                    created_dir.rmdir()
                except OSError:
                    pass
            print("  removed         the stub record, its journal and the directory this run created "
                  "(pass --keep to leave them)")
        return 0
    finally:
        if srv is not None:
            srv.shutdown()


# ------------------------------------------------------------------------------------------- the run
def precall(mode, dry, lock):
    u"""Every gate that can run before a call, in one place, so `--dry-run` and `--send` cannot
    disagree about which gates ran.  Returns (rows, payloads, facts)."""
    # FIRST, and in every mode, so the pinned count stays mode-independent: if the run was pointed
    # at a worktree, nothing it reads or writes may still resolve into the shared checkout.  A run
    # reporting a clean worktree while reading one file out of the shared tree would be a
    # cleanliness claim about a tree that did not supply the inputs.
    leaks = shared_path_leaks()
    chk(not leaks, "%s is in force (%s) but %d path constant(s) still point into the shared "
                   "checkout:\n      %s" % (DV_ROOT_ENV, DV_ROOT, len(leaks),
                                            "\n      ".join(leaks)))
    arms, cap, n_reg, reasoning_off = run_params(lock)
    rows = population_rows()
    pop_dig = gate_population(rows, lock)
    refused = gate_law8(rows, lock)
    sealed = gate_sealed(rows, lock)
    disc = gate_disclosure(dry, rows, lock)
    sit2 = gate_sitting2(dry)
    payloads = build_payloads(rows, arms, CROPS, None, cap, reasoning_off)
    n_calls = gate_counts(payloads, rows, arms, lock)
    cost = gate_ceiling(lock, n_calls, cap)
    pid = payload_identity(payloads)
    return rows, payloads, {"arms": arms, "cap": cap, "n_calls": n_calls,
                            "reasoning_disabled_for": list(reasoning_off),
                            "population_digest": pop_dig, "law8_refused": refused,
                            "sealed_pages": sorted(sealed),
                            "sealed_sources": dict((k, sorted(v))
                                                   for k, v in SB.sources().items()),
                            "sealed_disagreement": [list(x) for x in SB.disagreement()],
                            "disclosure": disc, "sitting2": sit2,
                            "cost": cost, "payload_identity": pid,
                            # which checkout supplied the inputs, in the artifact and not only in
                            # my shell history: `git_state` below measures THIS root, so a reader
                            # comparing a clean state against the shared checkout's needs the pair.
                            "dv_root": str(DV_ROOT),
                            "dv_root_is_worktree_override": DV_OVERRIDE is not None,
                            # every module-level constant the redirect MOVED, by name.  The
                            # first worktree dry-run refused with 17 of these still pointing
                            # into the shared checkout, each DERIVED at its own module's
                            # import time from a base rebound afterwards.
                            "dv_rebound_constants": sorted(REBOUND),
                            "dv_rebound_n": len(REBOUND),
                            "dv_shared_checkout_state": S.git_state(SHARED_DV)}


def main():
    ap = argparse.ArgumentParser(description="the localizer presence draw's sender")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--stub-run", action="store_true")
    ap.add_argument("--stub-scenario", default="normal",
                    choices=["normal", "retry", "fault-head", "fault-head-last-arm",
                             "dead-items", "cap"])
    ap.add_argument("--out-dir", default=None,
                    help="required for --stub-run; must be inside Lane B's write scope")
    ap.add_argument("--keep", action="store_true",
                    help="--stub-run: leave the artifacts on disk (default: verify, then remove, "
                         "so a wiring test does not leave data in the audits directory)")
    ap.add_argument("--send", action="store_true", help="the real paid run")
    ap.add_argument("--expect-checks", type=int, default=None,
                    help="required for --send: the pre-call check count a free --dry-run pinned")
    ap.add_argument("--expect-payload-digest", default=None)
    ap.add_argument("--resume", action="store_true",
                    help="continue the attempt whose replies are in this run's journal: calls "
                         "already ANSWERED are not sent again.  Refused if the journal holds no "
                         "answer, and REQUIRED if it holds one.")
    ap.add_argument("--lock", default=None,
                    help="a tier lock (kind %s, schema %s); requires --arms; with --dry-run, "
                         "--stub-run or --send" % (TIER_LOCK_KIND, TIER_SCHEMA))
    ap.add_argument("--approval", default=None,
                    help="--send --lock: the dv-relative path of the committed run approval")
    ap.add_argument("--stub-segments", action="store_true",
                    help="--stub-run --lock: stop at each segment boundary like a send (exit 4) "
                         "and need --resume")
    ap.add_argument("--arms", default=None,
                    help="with --lock: the lock's arms, comma-separated, exactly and in order")
    a = ap.parse_args()
    modes = [m for m in ("self_test", "dry_run", "stub_run", "send") if getattr(a, m)]
    if len(modes) != 1:
        print("pick exactly one of --self-test / --dry-run / --stub-run / --send")
        return 2
    if (a.lock is None) != (a.arms is None):
        print("REFUSED: --lock and --arms go together.  The lock is what was approved; --arms is "
              "the operator's statement of it, and one without the other checks nothing.")
        return 2
    if a.lock is not None:
        if a.self_test:
            print("REFUSED: --self-test takes no --lock.")
            return 2
        if a.send and a.out_dir:
            print("REFUSED: a tier --send writes where the lock says (outputs.replies_dir_in_dv); "
                  "--out-dir is for --stub-run only.")
            return 2
        if a.dry_run:
            return tier_dry_run(a.lock, a.arms, a)
        return tier_run(a, "send" if a.send else "stub")
    if a.approval or a.stub_segments:
        print("REFUSED: --approval and --stub-segments belong to the tier path (--lock).")
        return 2

    if a.self_test:
        n = self_test()
        print("self-test: %d checks, all green" % n)
        return 0

    git_start = git_state_both()
    lock = load_lock()
    mode = "send" if a.send else ("stub" if a.stub_run else "dry")
    dry = not a.send
    rows, payloads, facts = precall(mode, dry, lock)
    precall_checks = CHECKS
    print("Lane B / session 50612c81 -- localizer presence draw, attempt %d" % ATTEMPT)
    print("  FILE pages throughout (printed = file - 88)")
    print("  dv checkout     %s%s" % (facts["dv_root"],
                                      "  (worktree override)"
                                      if facts["dv_root_is_worktree_override"] else "  (shared)"))
    print("  shared tree     head %s, dirty %s (%d entr%s) -- NOT this run's tree unless the line "
          "above says shared"
          % (facts["dv_shared_checkout_state"]["head"][:8],
             facts["dv_shared_checkout_state"]["dirty"], facts["dv_shared_checkout_state"]["n"],
             "y" if facts["dv_shared_checkout_state"]["n"] == 1 else "ies"))
    print("  lock            %s (self_sha16 %s)" % (LOCK_PATH.name, LOCK_SHA))
    print("  population      %d spans (%d clean + %d control), digest %s"
          % (len(rows), sum(1 for r in rows if r["stratum"] == "clean"),
             sum(1 for r in rows if r["stratum"] == "control"), facts["population_digest"]))
    print("  arms            %s, bare only, cap %d" % (", ".join(facts["arms"]), facts["cap"]))
    print("  reasoning off   %s" % (", ".join(facts["reasoning_disabled_for"]) or "(no arm)"))
    print("  calls           %d; payload identity %s" % (facts["n_calls"], facts["payload_identity"]))
    print("  cost            expected $%.3f, ceiling $%.3f (recomputed $%.3f: %s)"
          % (facts["cost"]["expected_usd"], facts["cost"]["ceiling_usd_registered"],
             facts["cost"]["ceiling_usd_recomputed"], facts["cost"]["ceiling_basis"]))
    print("  law 8           refuses %d of the planned population" % len(facts["law8_refused"]))
    print("  sealed pages    %d in the union of %d records, %d intersected (measured)"
          % (len(facts["sealed_pages"]), len(facts["sealed_sources"]),
             len(SB.intersects(r["page_file"] for r in rows))))
    for _k, _p in facts["sealed_disagreement"]:
        print("                  DISAGREEMENT: %s does not name page %s" % (_k, _p))
    print("  disclosure      new-pixel sheet=%r approval=%r; the 41 ride on %r (%d of %d "
          "hash-equal)"
          % (facts["disclosure"]["controls_sheet"], facts["disclosure"]["approval"],
             facts["disclosure"]["ride_approval"], facts["disclosure"]["n_riding_hash_equal"],
             facts["disclosure"]["n_riding"]))
    print("  sitting 2       manifest=%r" % facts["sitting2"]["manifest"])
    print("  pre-call checks %d" % precall_checks)

    if a.dry_run:
        print("")
        print("DRY RUN: nothing was sent and nothing was written.")
        print("  pin this for the paid pass:  --send --expect-checks %d"
              % (precall_checks + SEND_ONLY_CHECKS))
        print("     (%d here + %d a send runs that this did not: the pre-call count is "
              "mode-independent, asserted in both gates that branch on it)"
              % (precall_checks, SEND_ONLY_CHECKS))
        print("  payload identity to compare: --expect-payload-digest %s" % facts["payload_identity"])
        return 0

    if a.send:
        # CLOSED 2026-12-21, Lane B.  Chris, ruling 5c043ca76d1b7fb9: "No tier run until every
        # hosted caller goes through the guard's route."  This send (the 45 pass, no --lock) has
        # an Anthropic arm that reads its own key file and checks its own allow-list, outside the
        # guard's hosted_route; routing it would mean choosing an approval record for the run,
        # which is Chris's to name.  So it refuses before any key is read.  The tier path
        # (--send --lock) is routed and is unchanged.
        print("REFUSED: --send without --lock is closed: its Anthropic arm goes outside the "
              "guard's hosted_route (ruling 5c043ca76d1b7fb9).  Reopening it needs a route and an "
              "approval record named by Chris.  The tier path, --send --lock, is routed.")
        return 2
        chk(a.expect_checks is not None,
            "--send needs --expect-checks N, the count a free --dry-run pinned.  A header-scoped "
            "guard must never be discovered by spending.")
        chk(a.expect_checks == precall_checks,
            "the pre-call check count is %d and the pin says %d.  Either a gate was added or one "
            "stopped running; find out which before spending." % (precall_checks, a.expect_checks))
        if a.expect_payload_digest:
            chk(a.expect_payload_digest == facts["payload_identity"],
                "payload identity %s, pinned %s" % (facts["payload_identity"],
                                                    a.expect_payload_digest))
        # The OpenRouter arm's key comes only from the pinned guard's hosted route, through
        # hebrew_frontier_or._key(), as score45_run's does; never from the environment.  Chris,
        # ruling 5c043ca76d1b7fb9: "No tier run until every hosted caller goes through the
        # guard's route."  One chk, as before, so the pinned pre-call count does not move.
        try:
            key = H._key()
        except Exception as e:
            key, _okerr = "", "the hosted route refused (%s): %s" % (type(e).__name__, e)
        else:
            _okerr = ""
        chk(bool(key), _okerr or "no OpenRouter key from the guard's route")
        try:
            akey = read_anthropic_key()
        except KeyFileError as e:
            akey, _kerr = "", str(e)
        else:
            _kerr = ""
        chk(bool(akey), _kerr or "no Anthropic key")
        keys = {"messages": akey, "chat": key}
        # GATED HERE, not at the write.  The write is post-spend: a paid run would pay in
        # full and then be refused for an argument that was already wrong at parse time.
        # `assert_inside` does not go through `chk`, so no pinned count moves.
        out_dir = Path(WS.assert_inside(Path(a.out_dir) if a.out_dir else A,
                                        why="--out-dir, before anything is spent"))
        stub_url = None
        srv = None
        census = census_by_page()
    else:
        chk(a.out_dir is not None,
            "--stub-run needs --out-dir: a run that picks its own output directory can write over "
            "something, and the directory is the one argument a stub run must state")
        out_dir = Path(WS.assert_inside(Path(a.out_dir),
                                        why="--out-dir, before the stub server starts"))
        census = census_by_page()
        table, notes = stub_table(rows, facts["arms"], census)
        srv, stub_url = start_stub(a.stub_scenario, table, payloads)
        key = "stub-not-a-key"
        keys = {"messages": key, "chat": key}
        chk(not H._ROUTE, "the stub run was granted the real hosted route")
        print("  stub            %s, scenario %s, %d scripted replies"
              % (stub_url, a.stub_scenario, len(table)))
        for sid, arm, why in notes:
            print("      scripted   %-10s %-28s %s" % (sid, arm.split("/")[-1], why))

    # Per-arm URLs, built here and handed to the gate and the sender explicitly: the run has no
    # single URL any more, and neither of them may derive its own.  A dry run takes the stub shape
    # with a placeholder port, as it always took the stub branch of the gate.
    urls = urls_by_arm(facts["arms"], mode, stub_url or "http://%s:1/v1/chat/completions" % STUB_HOST)
    endpoint = gate_endpoint(mode if mode != "dry" else "stub", urls[facts["arms"][0]], payloads,
                             facts["arms"], urls)

    # THE JOURNAL, read before a single call goes out.  It is loaded here and not inside `send_all`
    # because a refusal about money has to arrive before any is spent: a journal full of answers and
    # no --resume must stop the run at argument-checking cost, not at call 46.
    out_dir, created_dir = ensure_out_dir(out_dir, "the run's output directory, before the "
                                                   "journal is opened in it")
    jkey = journal_key(mode, endpoint, facts["payload_identity"])
    jpath = out_dir / ("JOURNAL_localizer45_%s.jsonl" % jkey)
    jdone = load_journal(jpath, mode, payloads, LOCK_SHA, facts["payload_identity"], a.resume)
    print("  journal         %s (%d answered call%s already paid for%s)"
          % (jpath.name, len(jdone), "" if len(jdone) == 1 else "s",
             ", skipped by --resume" if jdone else ""))
    jfh = open_journal(jpath)
    journal = {"path": jpath, "key": jkey, "fh": jfh, "done": jdone, "mode": mode,
               "payload_identity": facts["payload_identity"], "lock_sha": LOCK_SHA,
               "made": None, "reused": None}

    t0 = time.time()
    try:
        recs = send_all(payloads, keys, urls, endpoint, journal)
    except S.RunFault as e:
        print("")
        print("RUN-LEVEL FAULT: %s" % e)
        # The scenario's own expectation, asserted in BOTH directions.  fault-head and dead-items
        # once produced a normal run's three artifacts and exit 0, and nothing in this module said
        # a word: the only reader of the outcome was me, looking at a log.
        if mode == "stub":
            chk(a.stub_scenario in MUST_FAULT,
                "scenario %r faulted, and only %r are supposed to" % (a.stub_scenario, MUST_FAULT))
        # THE BOUND THE HEAD PROBE EXISTS TO ESTABLISH, asserted rather than printed.  Before
        # 2026-11-30 a fault at the second arm's head arrived at call 46 of 90 with the first arm's
        # 45 calls already billed and about to be discarded; now no more than one call per arm can
        # have been made when a head faults, whichever arm it is.
        if getattr(e, "head_fault", False):
            cm, n_arms = getattr(e, "calls_made", None), len(facts["arms"])
            chk(cm is not None and cm <= n_arms,
                "a head fault reports %r calls made for %d arms.  The head probe calls every arm's "
                "head before any arm's body, so a head fault can have paid for at most one call "
                "per arm -- %r means some arm's body was billed before the fault was reached, "
                "which is the defect the probe was added to remove" % (cm, n_arms, cm))
            print("  head probe: %d of %d calls made (at most one per arm), so no arm's body was "
                  "paid for before the fault was reached" % (cm, len(payloads)))
        jfh.close()
        if getattr(e, "hold", False):
            # RULED 2026-11-30.  The fault still stops everything that makes a claim -- no artifact,
            # no decision, no falsifier, no score -- and that is what "write nothing" governs.  What
            # it no longer does is throw away replies that were paid for, because a rule whose only
            # effect is a second payment for the same 45 answers is not a safeguard.
            print("  HOLD, not a discard.  %d answered repl%s are on disk and will NOT be bought "
                  "again:" % (e.journal_answered, "y" if e.journal_answered == 1 else "ies"))
            print("     %s" % e.journal_path)
            print("     this attempt made %d call%s and reused %d."
                  % (e.calls_made_this_attempt,
                     "" if e.calls_made_this_attempt == 1 else "s", e.calls_reused))
            print("     resume with the same pins plus --resume; nothing is scored or asserted "
                  "until a pass completes clean.")
        else:
            # A HEAD fault is still the discard case -- but "discard" was always about SCORING, and
            # since the journal it is no longer about the bytes.  What separates the two faults now
            # is the advice, not the disk: a head fault says the arm itself is wrong, so resuming
            # before it is fixed just buys the same refusal again; and if the fix changes what is
            # SENT, the payload identity moves, the journal key moves with it, and these replies
            # stop applying -- which is correct, because they answered a different question.
            print("  nothing was written and nothing is scored: the run is rerun from the top, "
                  "never spliced.")
            print("     %d repl%s this attempt paid for, the faulted one included, %s on disk:"
                  % (e.calls_made_this_attempt,
                     "y" if e.calls_made_this_attempt == 1 else "ies",
                     "is" if e.calls_made_this_attempt == 1 else "are"))
            print("     %s" % e.journal_path)
            print("     %d of them answered.  Fix the ARM before resuming -- and if the fix "
                  "changes what is sent, the payload identity moves and this journal correctly "
                  "stops applying." % e.journal_answered)
        left = sorted(p.name for p in Path(out_dir).glob("LOCALIZER45_*")) \
            if Path(out_dir).exists() else []
        print("  artifacts in %s: %s" % (out_dir, left or "none"))
        if srv is not None:
            srv.shutdown()
        return 3
    finally:
        if srv is not None and not srv.__dict__.get("_done"):
            pass
    wall = time.time() - t0
    if srv is not None:
        srv.shutdown()

    if mode == "stub":
        chk(a.stub_scenario not in MUST_FAULT,
            "scenario %r ran to completion: it exists to make the run-level fault fire, and a "
            "fault scenario that finishes is a probe that passed on nothing" % a.stub_scenario)
    chk(len(recs) == facts["n_calls"], "%d records for %d calls" % (len(recs), facts["n_calls"]))
    chk(CHECKS - precall_checks >= len(recs),
        "the call loop contributed %d checks over %d calls -- a per-call assertion went missing"
        % (CHECKS - precall_checks, len(recs)))
    decisions = decide(recs, rows, facts["arms"])
    sec = secondary(recs, rows, census)
    capped = [(r["span_id"], r["arm"]) for r in recs if r["finish_reason"] == "length"]
    fals = falsifiers(lock, recs, rows, facts["arms"])
    score = scoreability(lock, fals, decisions)
    git_end = git_state_both()
    costs = [r["cost_usd"] for r in recs if r["cost_usd"] is not None]
    header = {
        "kind": "localizer45_run",
        "mode": "send" if a.send else ("stub:%s" % a.stub_scenario),
        "scoreable": bool(a.send),
        "lane": "Lane B", "session": "50612c81",
        "page_convention": "FILE pages (printed = file - 88)",
        "hash_rule": HASH_RULE,
        "lock": LOCK_PATH.name, "lock_sha16": LOCK_SHA, "attempt": ATTEMPT,
        "arms": facts["arms"], "channel": "bare", "max_tokens": facts["cap"],
        "reasoning_disabled_for": facts["reasoning_disabled_for"],
        "population_digest": facts["population_digest"],
        "payload_identity": facts["payload_identity"],
        "law8_refused_in_draw": facts["law8_refused"],
        # MEASURED, not the registered 0 copied into the record it is supposed to witness. A
        # written claim that restates the prediction it was meant to check witnesses nothing.
        "sealed_pages_intersected": len(SB.intersects(r["page_file"] for r in rows)),
        "sealed_pages_union": sorted(facts["sealed_pages"]),
        "sealed_sources": dict((k, len(v)) for k, v in facts["sealed_sources"].items()),
        "sealed_disagreement": facts["sealed_disagreement"],
        "disclosure": facts["disclosure"], "sitting2": facts["sitting2"],
        "cost": facts["cost"],
        "cost_usd_total": round(sum(costs), 6) if costs else None,
        # Chris, 2026-12-13: the record says a key file was read and names the variable, never the
        # path.  A stub run reads no key file, and says so.
        "anthropic_key": ({"read_from": "a key file", "named_by_env": ANTHROPIC_KEY_FILE_ENV,
                           "path_recorded": False} if a.send else
                          {"read_from": "nothing (stub key)", "named_by_env": None,
                           "path_recorded": False}),
        "endpoint": endpoint,
        "wall_clock_s": round(wall, 1),
        "retries_total": sum(r["retries"] for r in recs),
        # A MEASUREMENT NOT PERSISTED IS A COMMENT.  `cost_usd_total` below is the cost of the
        # records, which after a resume is the cost of SEVERAL attempts; these three say how the
        # pass was actually assembled, so the figure can be read for what it is.
        "journal": {"file": jpath.name, "key": jkey,
                    "calls_made_this_attempt": journal["made"],
                    "calls_reused_from_journal": journal["reused"],
                    "is": "every reply was written to the journal before the next call went out.  "
                          "A reused reply was paid for by an earlier attempt of this exact run "
                          "(same lock, same payload identity, same mode, same request bytes) and "
                          "its cost_usd is that attempt's."},
        # THREE QUANTITIES, NOT ONE.  `checks_total` used to be set before the artifacts were
        # written and was therefore never the total.  `checks_before_artifacts` is the most
        # this file can honestly hold; the true final count lives in the tail record named by
        # `checks_total_final_cite`, because a file cannot state a number its own writing
        # changes.  The null is the point: it is a declared absence, not a missing field.
        "checks_precall": precall_checks, "checks_before_artifacts": None,
        "checks_total_final": None, "checks_total_final_cite": None,
        "checks_aperture": "checks_before_artifacts is measured at the last line before "
                           "write_artifacts.  The artifact writer runs checks of its own, so "
                           "this header cannot carry the run total; the tail record does.",
        "git_start": git_start, "git_end": git_end,
        "clean_run": gate_clean_run(git_start, git_end, mode, own_outputs=[jpath]),
        # WHICH dr-voluminous checkout supplied the inputs.  `git_start`/`git_end` above
        # measure that checkout, but they record a head and a dirty flag, not a PATH: two
        # checkouts of the same commit are indistinguishable there.  `dv_shared_checkout`
        # is recorded beside it so a reader can see the shared tree's state was measured
        # and was NOT this run's tree.  `dv_rebound_constants` is the evidence the redirect
        # actually moved the module-level paths rather than merely being asked to.
        "dv_root": facts["dv_root"],
        "dv_root_is_worktree_override": facts["dv_root_is_worktree_override"],
        "dv_shared_checkout": str(SHARED_DV),
        "dv_shared_checkout_state": facts["dv_shared_checkout_state"],
        "dv_rebound_constants": facts["dv_rebound_constants"],
        "dv_rebound_n": facts["dv_rebound_n"],
        "what_this_cannot_settle": lock["what_this_cannot_settle"],
        "stub_note": None if a.send else
            "The replies were scripted in localizer45_run.stub_table from the signed strings. "
            "This run proves the wiring and is evidence about nothing else.",
    }
    header["run_sha16"] = sha16({"payload_identity": facts["payload_identity"],
                                 "mode": header["mode"], "endpoint": endpoint["hostport"],
                                 "started": int(t0)})
    header["checks_before_artifacts"] = CHECKS
    header["checks_total_final_cite"] = "LOCALIZER45_%s_%s.checks.json" % (
        re.sub(r"[^A-Za-z0-9._-]", "-", str(header["mode"])), header["run_sha16"])
    jfh.close()
    paths = write_artifacts(out_dir, header, recs, decisions, sec, fals, score, facts["arms"],
                            created_dir)
    # THE TAIL, and why the guard below is a bare `assert` and not `chk`.  `chk` increments
    # the very counter being measured, so using it here would make the tail's own write
    # change the number the tail reports -- the defect again, one layer down.  The tail must
    # run ZERO checks, and this is the only assertion that can say so.
    _after_artifacts = CHECKS
    paths["checks_tail"] = write_checks_tail(out_dir, header, paths, _after_artifacts)
    assert CHECKS == _after_artifacts, (
        "write_checks_tail ran %d check(s).  It must run none by construction, or the regress "
        "it exists to stop starts again one file along." % (CHECKS - _after_artifacts))
    print("")
    print("  verdicts        %s" % ", ".join(
        "%s %d" % (v, sum(1 for d in decisions if d["verdict"] == v)) for v in VERDICTS))
    for st in STRATA:
        print("    %-8s      %s" % (st, ", ".join(
            "%s %d" % (v, sum(1 for d in decisions
                              if d["verdict"] == v and d["stratum"] == st)) for v in VERDICTS)))
    print("  falsifiers      %s" % ("; ".join("%s/%s %s" % (f["id"], f["proposition"], f["verdict"])
                                           for f in fals)))
    print("  scoreability    %s %s" % (score["clean_stratum"], score["why"]))
    print("  secondary       %s" % canon(dict(
        (k, sum(1 for s in sec if s["class"] == k)) for k in sorted(set(s["class"] for s in sec)))))
    print("  retries %d, capped %d, errors %d, wall %.1fs, cost $%s"
          % (header["retries_total"], len(capped), sum(1 for r in recs if r["error"]), wall,
             header["cost_usd_total"]))
    print("  checks          %d pre-call, %d before artifacts, %d now (the tail record holds "
          "the last of these)" % (precall_checks, header["checks_before_artifacts"], CHECKS))
    print("  clean-run       %s" % ("PROVISIONAL: " + header["clean_run"]["why"]
                                    if header["clean_run"]["provisional"] else "clean"))
    for k in sorted(paths):
        print("  %-15s %s  (%d bytes, sha16 %s)"
              % (k, paths[k], paths[k].stat().st_size, S.stream_sha16(paths[k])))
    if not a.send and not a.keep:
        for p in sorted(paths.values()):
            p.unlink()
        # The stub journal goes with them.  It records fake money, and leaving it behind would make
        # the NEXT stub run refuse itself for holding answers -- and would also keep `rmdir` below
        # from ever succeeding.  A paid journal is never removed by this module.
        if jpath.exists():
            jpath.unlink()
        # AIM THE DELETE AT WHAT THIS RUN CREATED, not at what --out-dir resolves to.  The
        # location gate admits `AUDITS/x/..` correctly -- it IS inside the allowed root --
        # and the artifacts then land in the signed audits root itself, which this block
        # used to hand to rmdir with the OSError swallowed.  329 entries are the only
        # reason that attempt failed; an empty allowed directory the run did not create
        # would have gone, and silently, because `pass` cannot report anything.
        if created_dir is None:
            print("  kept            %s pre-existed this run, so only the artifacts it "
                  "wrote were removed; the directory is left alone" % out_dir)
        else:
            try:
                created_dir.rmdir()
            except OSError as e:
                print("  NOT removed     %s: %s.  Something this run did not write is in "
                      "the directory it created; left in place rather than forced"
                      % (created_dir, e.__class__.__name__))
            if not created_dir.exists():
                print("  removed         the stub artifacts and the directory this run "
                      "created (pass --keep to leave them); the audits directory is as it "
                      "was")
    return 0


if __name__ == "__main__":
    sys.exit(main())
