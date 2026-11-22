"""Client for Ollama's constrained-decision route `POST /v1/systemone`.

EVERY field name and every semantic in here was read off the live route on
endpoint B (192.168.1.100:11434, Ollama 0.40.15) on 2026-11-08, from its own 400
errors and 200 bodies. Nothing comes from the benchmark write-up. The write-up's
one checkable claim -- "confidence is distinct from the top probability" -- is
true in value and MISLEADING in use: for `choice` it is a deterministic rescaling
of the top probability (see CONFIDENCE below), so it carries no information the
probabilities do not already carry, and it cannot be used as a second gate.

REQUEST (measured, in discovery order)
  {}                                   -> 400 "model is required"
  {model}                              -> 400 "questions must contain 1-64 fields"
  {model, questions: []}               -> 400 object-parse error  => questions is a MAP
  {model, questions:{q:{}}}            -> 400 'q: "instructions" must be provided'
  {model, questions:{q:{instructions}}}-> 400 'q: "type" must be one of: choice, score, noul'
  choice without criteria              -> 400 '"criteria" must be a non-empty object'
  score with criteria as an object     -> 400 'score criteria must be an array of 2-10 levels'

  So:  {"model": str,
        "state": str | object,          # the material the questions are asked about
        "questions": {name: {"instructions": str,
                             "type": "choice" | "score" | "noul",
                             "criteria": {option: description}   # choice
                                       | [level, ...]            # score, 2-10
                                       # noul takes none and ignores one}}}

RESPONSE (measured)
  choice: {type, choice, probabilities{option: p}, confidence}
  score:  {type, score, legend{"0": level,...}, probabilities{"0": p,...}, confidence}
  noul:   {type, noul: float}            # no confidence, criteria ignored
  usage:  {input_tokens, output_tokens}  # output_tokens is 0 -- this is a logit read,
                                         # not a generation. No sampling, no temperature.

CONFIDENCE, for `choice`: exactly  (p_top - 1/k) / (1 - 1/k).
  k=2  p_top .6290489854615331 -> .2580979709230662   (asserted live, 3/3 exact)
  k=2  p_top .6029792798930486 -> .2059585597860971
  k=3  p_top .5304468106232132 -> .2956702159348198
  i.e. chance = 0, certainty = 1. A monotone transform of p_top given k.
  For `score` this formula is CONTRADICTED by one observation: p_top .3732568
  over 3 levels predicts .0598 and the route returned exactly 0.0. Unexplained
  (hypothesis: an ordinal measure that reads mass at both ends as uninformative;
  the probe in __main__ tests it). So the assertion below is scoped to `choice`
  and score-confidence is passed through unclaimed.

SCORE: `score` = sum(i * p_i) over level indices -- the expected level index, on
  0..k-1, NOT normalised to 0..1.
  0*.3732568 + 1*.2711844 + 2*.3555587 = .9823019  == reported score. (2/2 exact)

TWO MEASURED NUISANCES, both of which the bake-off design has to answer for:

  1. OPTION ORDER MOVES THE ANSWER. Identical state, identical option names and
     identical descriptions, only the JSON key order swapped:
         {"a":"first","b":"second"}  -> p(a) = .6290489854615331
         {"b":"second","a":"first"}  -> p(a) = .6029792798930486
     2.6 points from nothing but position. So a single-order run measures the
     classifier plus a position bias it cannot separate. `classify()` therefore
     runs BOTH orders by default and reports the mean and the spread; the spread
     is a per-item order-sensitivity reading, not an error bar.

  2. QUESTIONS IN ONE CALL SEE EACH OTHER. Three questions batched came to 306
     input tokens against 325 asked separately, and p(a) moved .6290 -> .6230
     with only the other two questions' text added. Cheaper and contaminated.
     ONE QUESTION PER CALL for anything being scored.

  Also: `state` as an object is accepted but renders differently (110 input
  tokens vs 101 for the same content as a string, and p(a) .6034 vs .6290).
  This client sends `state` as a STRING only, so the rendering is one thing.

ENDPOINT SAFETY: the endpoint is a required argument -- there is no default, by
the standing ruling after shared-substrate scripts were found defaulting to
production. .179 and .188 (E and F) are hard-refused, citing gpu-servers.md. The
refusals are born-tested in __main__.
"""
import hashlib
import io
import http.client
import socket
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

# gpu-servers.md: "No other project, agent, test, or ad hoc script may send
# requests to .179 or .188." E/F are goatyardarchive production + goatyardtest,
# characterized as a matched pair for byte-stable output.
FORBIDDEN_HOSTS = ("192.168.1.179", "192.168.1.188")
# D-002: the production corpus host must never be addressed from this lane either.
FORBIDDEN_HOSTS += ("192.168.1.52",)

# Hosts that WERE legitimate endpoints and are now retired. Refused with their own
# reason, because reusing the production-reservation message above would state a
# false cause. 2026-11-14: "The Windows VM at .100 is off and retired as an
# endpoint; send nothing to .100."
RETIRED_HOSTS = {
    "192.168.1.100": (
        "retired 2026-11-14. This address served TWO different machines in turn: "
        "the ai1 Thunderbolt eGPU host (died 11-12/13, enclosure failure, pciehp "
        "'Card present / No link') and then a Windows VM, which is now powered off. "
        "Both are retired; the current endpoint is B4 at 192.168.1.198, "
        "under its OWN id because ids are never reused. Any result produced "
        "against .100 belongs to "
        "one of two dead machines and is not comparable to .198."),
}

# ---------------------------------------------------------- rate floor
# Chris 2026-11-22 item 3: "a per-request rate far below the measured GPU
# rate aborts the rung."
#
# WHY A RATE AND NOT A RESIDENCY FLAG. B3 served eight days on llvmpipe, a
# software rasterizer, and /api/ps reported `size_vram == size` and
# "100.0% on GPU" throughout:
#   llvmpipe  qwen3.8:27b  16.27 GB == 16.27 GB  100.0%    1.21 tok/s
#   GPU       qwen3.8:27b  17.31 GB == 17.31 GB  100.0%     484 tok/s
#   GPU       gemma4:31b    1.99 GB ==  1.99 GB  100.0%     278 tok/s
# The first two differ by 400x with an identical flag, so a gate on that
# flag passes in exactly the state it exists to catch. The third is a
# 30.7B model reporting 1.99 GB resident while running at full speed, so
# `size_vram` is not the trustworthy field either -- it reproduces the
# same wrong number. The device appears in the server log and nowhere in
# the HTTP API. What IS measurable per request is the token rate.

# The two MEASURED modes a floor has to sit between. Both on .198, both
# with the rung's own options, both on NOVEL 355-362 token prompts (the
# cheap path on this host is an exact match with the immediately preceding
# request, so a repeat reads as a GPU rate whatever the device):
#   llvmpipe  1.21, 1.21, 1.25, 1.25 tok/s   2026-11-22 17:39-17:59Z
#   GPU       269.5 ... 547.9 tok/s          2026-11-22 18:11-18:13Z
# These bound what a floor can DISCRIMINATE. They are not the floor.
RATE_LLVMPIPE_MAX_OBSERVED = 1.25
RATE_GPU_MIN_OBSERVED = 269.5

# Below this many prompt tokens a cell says nothing about the rate, so it
# is counted as unmeasured rather than scored. Those cells are COUNTED and
# reported: a gate that abstains without saying so is a gate that cannot
# be seen to have fired on nothing.
MIN_RATE_SAMPLE_TOKENS = 32


def prompt_rate_tok_s(body):
    """(rate, n_tokens, why) from one /api/chat body.

    rate is None when the cell cannot speak to the rate, and `why` says
    which reason -- never a bare None, because "no signal" and "slow" are
    different findings and only one of them is a fault.
    """
    n = body.get("prompt_eval_count")
    d = body.get("prompt_eval_duration")
    if not isinstance(n, int) or isinstance(n, bool):
        return None, None, "prompt_eval_count absent or not an int"
    if n < MIN_RATE_SAMPLE_TOKENS:
        return None, n, ("only %d prompt tokens, under the %d-token sample "
                         "floor -- a cache hit or a trivial prompt"
                         % (n, MIN_RATE_SAMPLE_TOKENS))
    if not isinstance(d, (int, float)) or d <= 0:
        return None, n, "prompt_eval_duration absent or non-positive"
    return n / (d / 1e9), n, None


def check_rate_floor(min_prompt_rate_tok_s):
    """Validate the FLOOR, before a run leans on it.

    A floor at or below the llvmpipe mode would never fire; a floor at or
    above the slowest real GPU reading would abort every healthy request.
    Either way the run would carry a gate that cannot discriminate while
    reporting that it was gated, so the floor is checked against both
    measured modes rather than merely being positive.

    The VALUE is not chosen here. It is a required argument so that the
    lock owns it: a threshold the code picks for itself is a threshold
    nobody signed. For the record, the geometric midpoint of the two modes
    is sqrt(1.21 * 269.5) = 18.1 tok/s -- geometric because the quantity is
    ratio-scaled and the modes are 223x apart, which puts it ~15x clear of
    both. Chris registers the number.
    """
    try:
        f = float(min_prompt_rate_tok_s)
    except (TypeError, ValueError):
        raise RunFault("min_prompt_rate_tok_s must be a number, got %r"
                       % (min_prompt_rate_tok_s,))
    if not (f > RATE_LLVMPIPE_MAX_OBSERVED):
        raise RunFault(
            "a floor of %.3f tok/s is at or below the measured llvmpipe mode "
            "(%.2f tok/s). It would have passed every cell of the eight-day "
            "software-rasterizer window, so it gates nothing while reporting "
            "that the run was gated."
            % (f, RATE_LLVMPIPE_MAX_OBSERVED))
    if not (f < RATE_GPU_MIN_OBSERVED):
        raise RunFault(
            "a floor of %.3f tok/s is at or above the SLOWEST measured GPU "
            "rate (%.1f tok/s, gemma4:31b with 5 layers spilled to CPU). It "
            "would abort a healthy rung on its canary."
            % (f, RATE_GPU_MIN_OBSERVED))
    return f

# Endpoint IDs as gpu-servers.md numbers them, so a result can name its substrate.
# Models MEASURED to take a route down. Not "slow", not "bad at the task" --
# a request naming one kills the shared model runner for every other model on
# that host until an operator restarts Ollama. A probe cannot discover this
# safely, because the probe is the thing that does the damage, so it is a
# refusal at construction rather than a preflight verdict. Keyed by endpoint:
# the same weights on another backend are a separate measurement.
# KEYED BY HOSTPORT, NOT BY LABEL. See patch_systemone_newB.py for why: the label
# "B" has named three machines, so a label key both transfers verdicts to hardware
# they were never measured on and loses them when an address changes.
ROUTE_CRASHERS = {
    "192.168.1.100:11434": {
        "gemma4:31b":
            "REINSTATED 2026-11-08 evening after recurring post-disk-fix, and do "
            "not run big models on B at all without reading this. TWO runs on "
            "/api/chat (NOT the decision route) ended with the llama-server runner "
            "dead and /api/ps EMPTY while /api/version kept answering: run 1 gave "
            "500 'unexpected EOF', then 'exit status 1', then 'segmentation fault'; "
            "run 2 gave one clean 200, then 500 'unexpected EOF', then the "
            "connection closed with no HTTP response. WHAT IS RULED OUT: the "
            "request. The byte-identical call has served 5 clean 200s with correct "
            "answers, so the prompt, its length and the system role are exonerated, "
            "and the failure is not deterministic. LEADING CAUSE, from Chris "
            "watching the host rather than from me reading an error string: HE LOST "
            "THE GPU. B is an EXTERNAL GPU over Thunderbolt, which gpu-servers.md "
            "already describes as able to drop out. A link that fails under "
            "sustained load explains everything the disk story could not -- the "
            "intermittency; the load dependence (19 GB of weights is the heaviest "
            "thing asked of that link, while 4B and 9B decision models re-ran 102 "
            "cells byte-perfect in between the two failures); 'unexpected EOF' as a "
            "truncated read of weights whose device went away mid-read; and why a "
            "restart recovered it twice, since re-enumerating the device is what a "
            "restart does. NOT DECLARED SETTLED: this is the fourth cause offered "
            "for one symptom today and three were wrong, so it gets the same bar. "
            "What would settle it is a host-side reading (link state, dmesg, GPU "
            "present) taken AT the moment of a failure, and that is an operator's "
            "hands, not a probe. TWO STORIES I GOT WRONG HERE, both recorded so "
            "nobody repeats them: 'the model/the long prompt crashes it' (falsified "
            "by the 5 clean 200s), and 'it was the disk and it is fixed' -- I "
            "retracted this very row on FOUR good calls, and FOUR SUCCESSES CANNOT "
            "ESTABLISH A NEGATIVE ABOUT AN INTERMITTENT FAULT. Do not retract it on "
            "a handful of successes a third time: that needs the host-side cause "
            "found and fixed, or a long clean run of tens of calls with the link "
            "observed holding.",
        "clef-flash:9b":
            "measured 2026-11-08: a /v1/systemone request naming this model returns "
            "500 'llama-server process has terminated: signal: segmentation fault', "
            "deterministically on retry, and afterwards EVERY decision model on B "
            "returns the same 500 (tev1:4b and nimble:9b included, both of which "
            "had just served 100+ clean calls). /api/ps goes empty. Recovery needs "
            "an operator restart of Ollama on the host, so one call costs the "
            "endpoint and somebody's hands. Re-measuring it is not free and is not "
            "authorised here; if it is ever retried, it goes LAST, after every "
            "other arm's cells are written to disk. SUSPECT AS TO CAUSE, 2026-11-08 "
            "evening: B IS AN EXTERNAL GPU over Thunderbolt and Chris lost it while "
            "gemma4:31b was running there. A dropped eGPU link explains a segfault "
            "while mmap-ing a ~10 GB model at least as well as the model does, and "
            "explains why an operator restart recovered the host. (An exhausted "
            "disk was the previous candidate and is now demoted: it could not "
            "explain the intermittency.) So the OBSERVATIONS above stand and the "
            "ATTRIBUTION TO THIS MODEL does not. The refusal is kept anyway, and "
            "note the asymmetry with the gemma4 row: that one had a FREE test, was "
            "retracted on it, and the retraction turned out to be wrong; this row "
            "has no free test at all, because here the test IS the damage. Keeping "
            "it is the cheap side of the uncertainty, not a claim about the model. "
            "Retracting it needs one request with an operator watching, and that is "
            "Chris's call, not a probe to schedule.",
    },
    # The live host, 2026-11-14. Only ONE carry-over, and it is marked as such.
    # gemma4:31b is deliberately NOT refused here: its refusal was measured on the
    # Thunderbolt host whose enclosure is the confirmed cause of the 11-12 outage,
    # and Chris measured it loading and answering in 22 s at 100% GPU on this host.
    "192.168.1.198:11434": {
        "clef-flash:9b":
            "CARRIED OVER UNTESTED, 2026-11-14 -- this is not a measurement on this "
            "host. On the retired .100 host a single /v1/systemone request naming "
            "this model returned 500 'llama-server process has terminated: signal: "
            "segmentation fault', and afterwards EVERY decision model on the host "
            "returned the same 500 until an operator restarted Ollama. The cause was "
            "never settled: the host was an external GPU over Thunderbolt whose "
            "enclosure later failed outright, so the crash may have been the link "
            "rather than the model. This host is a different machine on a different "
            "backend (Vulkan), and the model IS present here (10.58 GB), so the "
            "question is live and untested. It stays refused because the test is the "
            "damage: one request costs the endpoint and an operator's hands, and it "
            "would break the stability run and every arm queued behind it. Retracting "
            "this needs one deliberate request with an operator watching. Chris's "
            "call, not a probe to schedule.",
    },
}

# NOTE: these labels name a ROLE, not a machine. "B" has been three machines
# (ai1 Thunderbolt eGPU, a Windows VM, now LXC 116 on landinator). Never treat a
# shared label as a shared substrate: 2026-11-14 ruling item 7 forbids comparing
# old-B, Windows-B and this B, and forbids comparison across endpoints.
ENDPOINT_IDS = {
    "192.168.1.126:11434": "A",
    # B3, not B. IDs are NEVER REUSED (ruling 2026-11-14 item 1): the label is a
    # role and "B" has named three machines -- the 7900 XTX in a Thunderbolt
    # enclosure on ai1 (retired 11-13), the Windows VM at .100 (retired 11-14,
    # hard-refused below), and this one. Reusing a letter makes two machines
    # indistinguishable in every artifact that stores it, which storing hostport
    # makes detectable and never reusing the letter makes impossible. Both are
    # done. See gpu-servers.md, "RETIRED IDS -- NEVER REUSED".
    # B4, not B3. Same container, same hostport, same Ollama -- and a
    # NEW ID, because for eight days the requests were served by a
    # SOFTWARE RASTERIZER. The card was bound to vfio-pci on the Proxmox
    # host when the weekly vzdump of VM 206 claimed it at 2026-11-14
    # 23:00:06 CST (= 2026-11-15T05:00:06Z; kernel log and task index,
    # read by Chris), and it was restored 2026-11-22 ~12:00 CST. Prompt
    # eval over that window: 1.21 tok/s, against 481-548 tok/s on the
    # card -- 223x to 400x. /api/ps reported size_vram == size, "100.0%
    # on GPU", in BOTH states. Runs inside the window are labelled
    # "B3 on llvmpipe" and rung 1 of 2026-11-15 is one of them.
    "192.168.1.198:11434": "B4",  # LXC 116, Ubuntu 24.04, Vulkan, RX 7900 XT 20.0 GiB
    "192.168.1.169:11434": "C",
    "192.168.1.169:11435": "D",
}


class EndpointRefused(Exception):
    pass


class RunFault(Exception):
    """Run-level fault: the whole run is invalid, not one item. Write nothing."""


class ShapeChanged(Exception):
    """The route's response no longer matches what was measured. Stop, do not coerce."""


class ModelIneligible(Exception):
    """The route refuses this model outright. A precondition, not a result.

    Measured 2026-11-08: `gemma4:e4b` and `gemma4:31b` both return 400 'is not a
    llama.cpp decision model'. The route serves ONLY models built as decision
    models, and those models in turn do not serve /api/chat ('tev1:4b does not
    support chat'). The two classes are disjoint, so a chat model cannot be a
    matched arm on this route at all.
    """


class ModelAbsent(ModelIneligible):
    """The model is not installed on this endpoint. A per-model verdict.

    2026-11-14: this was a RunFault, and `preflight_all` catches only
    ModelIneligible, so one absent model aborted a four-model sweep at preflight
    with nothing written -- while that function's docstring promised the missing
    arm would be NAMED and the run would continue on the rest. Absence is the most
    ordinary form of ineligibility there is, so it is now one.

    It is a SUBCLASS of ModelIneligible so the existing catch handles it, and
    deliberately NOT of RunFault: a 5xx still aborts, because a crashed runner
    poisons the endpoint for every model, whereas a missing model says nothing
    about the other arms.

    Typed rather than string-matched on purpose. The verdict kind has to be
    something a caller can dispatch on; matching the message text would break the
    first time the message is reworded, and would swallow unrelated faults that
    happened to share a phrase.
    """


def _check_endpoint(url):
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise EndpointRefused(
            "endpoint must be a full http(s) URL, got %r -- no default endpoint exists "
            "in this module by design" % (url,))
    hostport = url.split("//", 1)[1].split("/", 1)[0]
    host = hostport.split(":", 1)[0]
    if host in RETIRED_HOSTS:
        raise EndpointRefused(
            "REFUSED %s: %s" % (url, RETIRED_HOSTS[host]))
    if host in FORBIDDEN_HOSTS:
        raise EndpointRefused(
            "REFUSED %s: gpu-servers.md reserves %s. E (192.168.1.179) and F "
            "(192.168.1.188) serve goatyardarchive production and goatyardtest via "
            "LiteLLM round-robin and are characterized as a matched pair for output "
            "determinism; 192.168.1.52 is the production corpus. No agent traffic, "
            "including this client's." % (url, host))
    return hostport


def _post(url, payload, timeout):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.getcode(), json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"error": raw[:400]}
    except (urllib.error.URLError, http.client.HTTPException, socket.timeout,
            ConnectionError, TimeoutError) as e:
        # A transport fault is the LOUDEST thing that can happen to a run: the
        # server process died mid-request, or never answered. It used to escape
        # this function as a raw urllib exception, which meant the caller's trace
        # row was never written, its consecutive-failure counter never
        # incremented, and the run died with a stack instead of a typed fault --
        # measured 2026-11-08, when a `RemoteDisconnected` on the third call of a
        # 216-cell run left the fault trace holding only the two attempts BEFORE
        # the interesting one. A fault channel that drops the loudest fault is the
        # same defect as a gate that cannot see the failure it watches.
        #
        # 599 is synthetic and deliberately >= 500, so every existing caller's
        # "did this fail?" branch already handles it and counts it. The body says
        # it was transport, so nothing downstream can mistake it for the server
        # having answered with an error.
        return 599, {"error": "transport fault (no HTTP response): %s" % repr(e)[:260],
                     "transport_fault": True}


def _get_json(url, timeout=20):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _git_dirty(repo):
    """git_dirty from git's own porcelain output -- never a hand-rolled CR/EOL check."""
    try:
        out = subprocess.run(["git", "-C", repo, "status", "--porcelain"],
                             capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            return "unknown"
        return "dirty" if out.stdout.strip() else "clean"
    except Exception:
        return "unknown"


def _git_head(repo):
    try:
        out = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=60)
        return out.stdout.strip() if out.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


# ---------------------------------------------------------------------------
# Where results go, and which tree the code came from.
#
# Both of these were latent defects that became real when this harness was
# committed into the repository on 2026-11-14. See p2_01 for the full account.
# ---------------------------------------------------------------------------

EVAL_OUT_ENV = "GOATYARD_EVAL_OUT"


def git_worktree_root(start):
    """The nearest enclosing directory holding a .git entry, or None.

    .git is a FILE in a linked worktree and a directory in the main one, so this
    tests for existence, not for isdir."""
    p = os.path.abspath(start)
    if os.path.isfile(p):
        p = os.path.dirname(p)
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def code_repo_root(module_file):
    """The worktree holding the RUNNING CODE, for git_head/git_dirty.

    Required because provenance must describe the tree the bytes came from. A
    hardcoded path, or os.getcwd(), records a plausible sha for a tree that is
    not the one under test, and nothing downstream can detect the substitution.
    """
    root = git_worktree_root(module_file)
    if root is None:
        raise RunFault(
            "no git worktree encloses %s, so git_head and git_dirty cannot be "
            "recorded for the code that is running. Refusing: a run whose "
            "provenance cannot be established must not silently record an "
            "unknown or a borrowed one." % (module_file,))
    return root


def _worktrees_of(repo):
    """Every worktree of `repo`, from git itself.

    Sibling lane worktrees (goatyard-laneA, -laneA2, -laneB, ...) are all
    checkouts of the same public repository, so writing results into any of them
    is the same hazard as writing into this one. Asking git means the list cannot
    drift out of date as lanes are added."""
    paths = []
    try:
        out = subprocess.run(["git", "-C", repo, "worktree", "list", "--porcelain"],
                             capture_output=True, text=True, timeout=60)
        if out.returncode == 0:
            for line in out.stdout.splitlines():
                if line.startswith("worktree "):
                    paths.append(os.path.abspath(line[len("worktree "):].strip()))
    except Exception:
        pass
    if repo and os.path.abspath(repo) not in paths:
        paths.append(os.path.abspath(repo))
    return paths


def _is_inside(child, parent):
    try:
        return os.path.commonpath([os.path.abspath(child),
                                   os.path.abspath(parent)]) == os.path.abspath(parent)
    except ValueError:
        return False   # different drives


def eval_out_root(module_file):
    """The directory every result, trace and report is written to.

    Required explicitly via GOATYARD_EVAL_OUT and never defaulted. A default
    would make the wrong destination unlikely; a required value plus a refusal
    makes the public tree unavailable as a destination at all.

    Refuses any path inside a worktree of the repo holding this code. Does NOT
    refuse git repositories in general -- dr-voluminous is one, and is the
    sanctioned destination."""
    raw = os.environ.get(EVAL_OUT_ENV)
    if not raw or not raw.strip():
        raise RunFault(
            "%s is not set. The output root is required explicitly and is never "
            "defaulted: this harness lives inside a PUBLIC repository, and a "
            "default relative to the code would write results into it (which is "
            "exactly what dirname(__file__) did once these files were "
            "committed). Set it to a directory outside every worktree of this "
            "repo -- dr-voluminous or a scratchpad." % EVAL_OUT_ENV)
    out = os.path.abspath(raw.strip())
    if not os.path.isdir(out):
        raise RunFault(
            "%s points at %r, which is not an existing directory. Refusing to "
            "create it: a typo would silently produce a new tree of results "
            "nobody looks in." % (EVAL_OUT_ENV, out))
    repo = code_repo_root(module_file)
    for wt in _worktrees_of(repo):
        if _is_inside(out, wt):
            raise RunFault(
                "REFUSED: %s resolves to %s, which is inside the worktree %s of "
                "the PUBLIC repo holding this code. Results, traces and reports "
                "go outside every worktree of it -- dr-voluminous or a "
                "scratchpad. The pre-commit hook would refuse these files at "
                "commit time; this refuses them before they are written."
                % (EVAL_OUT_ENV, out, wt))
    return out


class SystemOne(object):
    """One model on one endpoint. Endpoint and model are both required."""

    # A run aborts after this many consecutive item failures: N dead items in a
    # row is a run-level fault (the model unloaded, the eGPU powered off), not N
    # item errors to drop from a denominator.
    MAX_CONSECUTIVE_FAILURES = 3

    def __init__(self, endpoint, model, repo=None, timeout=300, run_id=None):
        # `repo` is REQUIRED. It was `repo or os.getcwd()`, which records
        # whichever directory the operator was standing in as the provenance of
        # the run -- a field that is confidently wrong rather than absent.
        self.hostport = _check_endpoint(endpoint)
        self.endpoint = endpoint.rstrip("/")
        self.endpoint_id = ENDPOINT_IDS.get(self.hostport, "UNLISTED:" + self.hostport)
        # Keyed by hostport: a refusal belongs to the machine it was measured on,
        # not to the label that machine currently wears.
        crasher = ROUTE_CRASHERS.get(self.hostport, {}).get(model)
        if crasher:
            raise ModelIneligible(
                "%s on endpoint %s (%s) is REFUSED: %s"
                % (model, self.endpoint_id, self.hostport, crasher))
        self.model = model
        self.timeout = timeout
        if not repo:
            raise RunFault(
                "repo is required: git_head and git_dirty must describe the tree "
                "the running code came from. Pass code_repo_root(__file__).")
        self.repo = repo
        # Required, like repo. The run boundary is an ARGUMENT, not something a
        # reader of the output infers from timestamps: an append-only artifact
        # keyed on the endpoint label alone cannot honour "no cross-endpoint
        # comparison", and rows from a retired machine are field-identical to
        # live ones without it.
        #
        # This check sits HERE, after _check_endpoint, deliberately. The
        # host-refusal suite constructs SystemOne expecting EndpointRefused and
        # catches only that; a required-argument raise ahead of the host check
        # would abort the suite instead of failing an assertion. Those cases now
        # also pass run_id explicitly, so neither the placement nor the call site
        # is load-bearing on its own.
        if not run_id or not str(run_id).strip():
            raise RunFault(
                "run_id is required: it is the run boundary, and every row this "
                "client produces must say which run it belongs to. Absent, two "
                "runs against one machine are indistinguishable in any "
                "append-only artifact.")
        self.run_id = str(run_id).strip()
        self._consecutive_failures = 0
        self.calls = 0
        self.retries = 0
        self.errors = []
        self._version = None
        self._digest = None

    # -- substrate identity ------------------------------------------------
    def version(self):
        if self._version is None:
            self._version = _get_json(self.endpoint + "/api/version").get("version", "unknown")
        return self._version

    def model_digest(self):
        """The model's own digest, so 'nimble:9b' names a specific set of weights."""
        if self._digest is None:
            tags = _get_json(self.endpoint + "/api/tags").get("models", [])
            hit = [m for m in tags if m.get("name") == self.model
                   or m.get("model") == self.model]
            if not hit:
                # ModelAbsent, not RunFault: a missing model is a verdict about ONE
                # arm and the sweep continues on the rest, naming this one. See the
                # class docstring for why this is not a RunFault and why it is typed.
                raise ModelAbsent("model %r is not present on endpoint %s (%s). Present: %s"
                                  % (self.model, self.endpoint_id, self.hostport,
                                     ", ".join(sorted(m.get("name", "?") for m in tags))))
            self._digest = hit[0].get("digest", "unknown")[:16]
        return self._digest

    def config_hash(self, extra=None):
        """Substrate + config identity. Endpoint ID *and* runtime version, per the
        ruling: we already refuse to compare across endpoints, and a runtime major
        bump inside one endpoint is the same hazard (gpu-servers.md records the
        2026-09-20 .169 case). git_dirty comes from git's porcelain and is INSIDE
        the hash, so a provisional run cannot be laundered into a citable one."""
        cfg = {
            "endpoint_id": self.endpoint_id,
            # The ROLE and the MACHINE are two facts, and this is the one that
            # cannot be reassigned. endpoint_id has named three hosts; hostport
            # names exactly one. Recoverable from `endpoint` before this, which
            # meant every consumer re-split a URL to get it.
            "hostport": self.hostport,
            "endpoint": self.endpoint,
            "run_id": self.run_id,
            "ollama_version": self.version(),
            "model": self.model,
            "model_digest": self.model_digest(),
            "route": "/v1/systemone",
            "state_encoding": "string",
            "one_question_per_call": True,
            "order_counterbalanced": True,
            "repo": self.repo,
            "git_head": _git_head(self.repo),
            "git_dirty": _git_dirty(self.repo),
        }
        if extra:
            cfg.update(extra)
        blob = json.dumps(cfg, sort_keys=True, ensure_ascii=False)
        cfg["config_sha256"] = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
        return cfg

    # -- preflight ---------------------------------------------------------
    def preflight(self):
        """One minimal call: can this model serve this route at all?

        Returns "ok", or raises ModelIneligible / RunFault. This exists because a
        run spent ~100 cells on two good models and then died on a third that the
        route cannot serve -- a precondition discovered by spending. The gate
        belongs at the earliest point its inputs exist, which is before the first
        measured call, and it is cheap: one request per model.

        Call `preflight_all` on every model BEFORE the first measurement cell.
        """
        self.model_digest()   # present on the endpoint at all?
        ans = self.ask("preflight", "p", "choice", "pick one",
                       {"a": "the first option", "b": "the second option"})
        if ans is None:
            raise RunFault("preflight for %r on %s returned no answer; last errors: %s"
                           % (self.model, self.endpoint_id, self.errors[-1:]))
        return "ok"

    # -- the route ---------------------------------------------------------
    def ask(self, state, name, qtype, instructions, criteria=None):
        """One question, one call. Returns the raw answer dict for `name`."""
        if not isinstance(state, str):
            raise ValueError("state must be a string: an object state renders "
                             "differently (measured) and would be a second variable")
        q = {"instructions": instructions, "type": qtype}
        if criteria is not None:
            q["criteria"] = criteria
        payload = {"model": self.model, "state": state, "questions": {name: q}}

        self.calls += 1
        code, body = _post(self.endpoint + "/v1/systemone", payload, self.timeout)
        if code == 429:
            raise RunFault("429 from %s: a rate-limited run is invalid, not a slow "
                           "one. Abort and rerun from the top." % self.endpoint_id)
        err = str(body.get("error", "")) if isinstance(body, dict) else ""
        # A 5xx on this route is a RUN-LEVEL fault, never an item error. Measured
        # 2026-11-08: loading clef-flash:9b segfaulted the llama-server, and
        # afterwards EVERY decision model on the endpoint returned the same 500 --
        # tev1:4b and nimble:9b included, both of which had just produced 100+
        # clean cells. A crashed runner poisons the endpoint for every model, so
        # one 500 invalidates the run; it must not be absorbed as 1 of 3 tolerated
        # item errors and it must not be retried into a half-populated result.
        if code >= 500 or "has terminated" in err:
            raise RunFault(
                "5xx from %s (%s): %s -- the route's model runner has died. This is a "
                "run-level fault: write nothing, and do NOT retry in a loop. One "
                "crash takes the whole endpoint's decision route with it; recovery "
                "needs an operator restart of Ollama on this host."
                % (self.endpoint_id, code, err or body))
        if "not a llama.cpp decision model" in err:
            raise ModelIneligible(
                "%s refuses model %r: %s. Check eligibility with preflight() BEFORE "
                "spending a run." % (self.endpoint_id, self.model, err))
        if code != 200 or "answers" not in body:
            self._consecutive_failures += 1
            self.errors.append({"code": code, "body": body, "name": name})
            if self._consecutive_failures >= self.MAX_CONSECUTIVE_FAILURES:
                raise RunFault(
                    "%d consecutive failures on %s -- run-level fault (model evicted, "
                    "endpoint offline?). Last: %s"
                    % (self._consecutive_failures, self.endpoint_id, body))
            return None
        self._consecutive_failures = 0

        ans = body["answers"].get(name)
        if ans is None:
            raise ShapeChanged("200 without an answer for question %r: %s" % (name, body))
        ans["_usage"] = body.get("usage", {})
        return ans

    # -- typed reads -------------------------------------------------------
    def choice(self, state, instructions, criteria, name="q"):
        """A `choice` question. `criteria` is an ORDERED mapping option->description;
        order is part of the stimulus (measured 2.6pp effect), so it is preserved
        and recorded, never normalised."""
        if not isinstance(criteria, (dict, list)):
            raise ValueError("criteria must be an ordered mapping or list of pairs")
        pairs = list(criteria.items()) if isinstance(criteria, dict) else list(criteria)
        if len(pairs) < 2:
            raise ValueError("a choice needs >= 2 options")
        ans = self.ask(state, name, "choice", instructions, dict_ordered(pairs))
        if ans is None:
            return None
        for f in ("choice", "probabilities", "confidence"):
            if f not in ans:
                raise ShapeChanged("choice answer missing %r: %s" % (f, ans))
        probs = ans["probabilities"]
        if set(probs) != set(p[0] for p in pairs):
            raise ShapeChanged("probabilities keys %s != options %s"
                               % (sorted(probs), sorted(p[0] for p in pairs)))
        _assert_choice_confidence(probs, ans["confidence"])
        ans["_option_order"] = [p[0] for p in pairs]
        return ans

    def classify(self, state, instructions, criteria, name="q"):
        """A choice asked in BOTH option orders.

        Returns the per-option mean probability plus `order_spread`, the absolute
        gap between the two orders on the winning option. The spread is reported,
        not averaged away: an item whose answer depends on option order is an item
        the classifier has no stable opinion about, and that is worth seeing per
        item rather than pooled into a confidence number.
        """
        pairs = list(criteria.items()) if isinstance(criteria, dict) else list(criteria)
        fwd = self.choice(state, instructions, dict_ordered(pairs), name=name)
        rev = self.choice(state, instructions, dict_ordered(list(reversed(pairs))), name=name)
        if fwd is None or rev is None:
            return None
        opts = [p[0] for p in pairs]
        mean = {o: (fwd["probabilities"][o] + rev["probabilities"][o]) / 2.0 for o in opts}
        top = max(mean, key=lambda o: mean[o])
        return {
            "choice": top,
            "probabilities": mean,
            "order_spread": abs(fwd["probabilities"][top] - rev["probabilities"][top]),
            "order_flip": fwd["choice"] != rev["choice"],
            "forward": {"choice": fwd["choice"], "probabilities": fwd["probabilities"],
                        "confidence": fwd["confidence"], "order": fwd["_option_order"]},
            "reverse": {"choice": rev["choice"], "probabilities": rev["probabilities"],
                        "confidence": rev["confidence"], "order": rev["_option_order"]},
            "input_tokens": (fwd["_usage"].get("input_tokens", 0)
                             + rev["_usage"].get("input_tokens", 0)),
        }

    def score(self, state, instructions, levels, name="q"):
        """A `score` question. `levels` is a list of 2-10 ordinal level names.
        Returns the answer with `score` = sum(i*p_i) verified against the
        probabilities. `confidence` is passed through WITHOUT the choice
        assertion -- the formula is contradicted there and unexplained."""
        levels = list(levels)
        if not 2 <= len(levels) <= 10:
            raise ValueError("score takes 2-10 levels (route's own limit)")
        ans = self.ask(state, name, "score", instructions, levels)
        if ans is None:
            return None
        probs = ans.get("probabilities") or {}
        ev = sum(int(k) * v for k, v in probs.items())
        if abs(ev - ans.get("score", -1)) > 1e-6:
            raise ShapeChanged("score %r != sum(i*p_i) %r -- the measured semantics "
                               "no longer hold" % (ans.get("score"), ev))
        ans["_score_is_expected_level_index"] = True
        return ans


def preflight_all(endpoint, models, repo=None, run_id=None):
    """Eligibility for every model before the first measured cell.

    Returns {model: "ok" | "absent: ..." | "ineligible: ..."}. A model that is not
    installed, and a model the route refuses, are both per-model verdicts: recorded,
    not raised, with the lost arm NAMED rather than silently dropped. The two are
    reported under DIFFERENT prefixes because "not installed" and "the route refuses
    these weights" are different facts about a lost arm, and a reader should not have
    to tell them apart from prose.

    A 5xx still propagates as a RunFault: a crashed runner poisons the endpoint for
    every model, so there is nothing left to measure and the run must not start. That
    is the distinction ModelAbsent exists to preserve -- until 2026-11-14 absence was
    itself a RunFault, and one uninstalled model aborted a four-model sweep in which
    two arms were measurable.
    """
    status = {}
    for m in models:
        # Construction is INSIDE the try: a ROUTE_CRASHERS refusal is raised there,
        # and a refusal that aborts the sweep would lose the arms it was meant to
        # protect. A refused model is a named lost arm like any other.
        try:
            status[m] = SystemOne(endpoint, m, repo=repo,
                                  run_id=run_id).preflight()
        except ModelAbsent as e:
            # Before ModelIneligible: it is a subclass, so order decides the label.
            status[m] = "absent: %s" % e
        except ModelIneligible as e:
            status[m] = "ineligible: %s" % e
    return status


def dict_ordered(pairs):
    """Build a dict preserving insertion order (3.7+) from ordered pairs, and
    refuse duplicate keys -- a duplicate would silently drop an option."""
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate option %r" % (k,))
        out[k] = v
    return out


def _assert_choice_confidence(probs, conf, tol=1e-9):
    """Guard the one semantic claim this client makes about `confidence`.

    This is not a test of the route; it is a tripwire on an assumption. If a later
    Ollama version redefines confidence, every threshold fitted against it is
    wrong, and the failure is silent unless something asserts the relation.
    """
    k = len(probs)
    p_top = max(probs.values())
    expect = (p_top - 1.0 / k) / (1.0 - 1.0 / k)
    if abs(expect - conf) > tol:
        raise ShapeChanged(
            "choice confidence %.17g != (p_top - 1/k)/(1 - 1/k) = %.17g (k=%d, "
            "p_top=%.17g). The relation measured on 2026-11-08 no longer holds; "
            "do not fit a threshold against this field until it is re-derived."
            % (conf, expect, k, p_top))


# --------------------------------------------------------------------------
# Born-tests. The refusals are tested by calling them, not by reading them.
# --------------------------------------------------------------------------
if __name__ == "__main__":
    SCRATCH = os.path.dirname(os.path.abspath(__file__))
    log = io.open(os.path.join(SCRATCH, "systemone_client_born_test.txt"),
                  "w", encoding="utf-8")

    def say(s):
        log.write(s + "\n")

    # The RUN date, not a literal. Third instance of this defect: a
    # hard-coded date makes a generated report lie the next time it runs.
    say("Lane A1 / session 2102d9d0 -- systemone client born-test, %s"
        % time.strftime("%Y-%m-%d"))
    # B's address lives in ENDPOINT_IDS and nowhere else. The label "B" has
    # named three machines; a second copy of the address in this file is a
    # second thing to forget to move.
    _b = sorted(hp for hp, lab in ENDPOINT_IDS.items() if lab == "B4")
    assert len(_b) == 1, "ENDPOINT_IDS must label exactly one host B4: %r" % (_b,)
    B_URL = "http://" + _b[0]
    REPO = r"C:\Users\cnogr\git\goat-yard-archive"
    say("")

    # 1. Refusals. Every forbidden host, plus a bare host with no scheme.
    say("1. endpoint refusals")
    cases = [("http://192.168.1.179:11434", "E"),
             ("http://192.168.1.188:11434", "F"),
             ("http://192.168.1.52:8080", "prod corpus"),
             ("192.168.1.100:11434", "no scheme"),
             ("http://192.168.1.100:11434", "RETIRED B (Windows VM, powered off)"),
             ("http://192.168.1.100:99", "retired host, any port"),
             (None, "None")]
    for url, what in cases:
        try:
            # repo and run_id passed so a refusal here is the HOST check,
            # not a missing-argument check wearing the host check's clothes.
            SystemOne(url, "tev1:4b", repo=REPO, run_id="selftest")
        except EndpointRefused as e:
            say("   REFUSED %-28s (%s): %s" % (url, what, str(e)[:72]))
        else:
            raise AssertionError("NOT REFUSED: %r (%s)" % (url, what))
    # And the allowed one must NOT be refused -- a guard that refuses everything
    # passes the test above while being useless.
    b = SystemOne(B_URL, "tev1:4b", repo=REPO, run_id="selftest")
    say("   allowed: endpoint_id=%s hostport=%s" % (b.endpoint_id, b.hostport))
    say("")

    # 1b. Absence is a per-model verdict and the sweep survives it.
    #
    # Proved by mutation, not by green: the absent model must RAISE ModelAbsent,
    # preflight_all must RECORD it, and the sweep must come back with a verdict for
    # every arm. The liveness half matters as much -- a guard that returned "absent"
    # for everything would pass an absence-only assertion, so a present model must
    # still come back "ok" and a route-refused one must still come back "ineligible".
    say("1b. absence is a per-model verdict, not a run-level fault")
    assert issubclass(ModelAbsent, ModelIneligible), \
        "ModelAbsent must be catchable as ModelIneligible"
    assert not issubclass(ModelAbsent, RunFault), \
        "ModelAbsent must NOT be a RunFault -- that is the defect being fixed"
    ABSENT = "no-such-model-born-test:0b"
    try:
        SystemOne(B_URL, ABSENT, repo=REPO, run_id="selftest").model_digest()
        raise AssertionError("an absent model did not raise")
    except ModelAbsent as e:
        say("   raises ModelAbsent: %s" % str(e)[:66])
    except RunFault as e:
        raise AssertionError("absence still raises RunFault: %s" % e)
    sweep_models = [ABSENT, "clef-flash:9b", "tev1:4b"]
    sweep = preflight_all(B_URL, sweep_models, repo=REPO, run_id="selftest")
    for m in sweep_models:
        say("   %-26s -> %s" % (m, str(sweep[m])[:70]))
    assert set(sweep) == set(sweep_models), \
        "the sweep dropped an arm instead of naming it: %r" % (sorted(sweep),)
    assert sweep[ABSENT].startswith("absent: "), sweep[ABSENT]
    assert sweep["clef-flash:9b"].startswith("ineligible: "), sweep["clef-flash:9b"]
    assert sweep["tev1:4b"] == "ok", sweep["tev1:4b"]
    say("   three verdict kinds, three distinct labels, no arm lost")
    say("")

    # 2. Substrate identity.
    say("2. config hash")
    cfg = b.config_hash(extra={"purpose": "layer3-attribution-classifier-bakeoff"})
    for k in sorted(cfg):
        say("   %-22s %s" % (k, cfg[k]))
    assert cfg["endpoint_id"] == "B4"
    assert cfg["ollama_version"] == "0.40.16", cfg["ollama_version"]
    say("")

    # 3. The confidence assertion is LIVE -- prove it by mutation, not by green.
    say("3. confidence guard, proved by mutation")
    _assert_choice_confidence({"a": 0.6290489854615331, "b": 0.3709510145384669},
                              0.2580979709230662)
    say("   real measured pair: passes")
    try:
        _assert_choice_confidence({"a": 0.6290489854615331, "b": 0.3709510145384669},
                                  0.6290489854615331)  # as if conf == p_top
        raise AssertionError("confidence guard did not fire on conf == p_top")
    except ShapeChanged as e:
        say("   mutant (conf := p_top): caught -- %s" % str(e)[:64])
    say("")

    # 4. Live call, both orders, on a real inventory sentence.
    say("4. live classify, both option orders")
    RUBRIC = {
        "attribution": ("the sentence gives the reader a position, relation or property "
                        "as John Gill's own conclusion"),
        "locator": ("the sentence points at a passage, or names Gill's own category or "
                    "Scripture's own wording, and asserts nothing"),
        "own_voice": ("the sentence is the assistant speaking about itself, its search, "
                      "or the absence of material"),
    }
    INSTR = ("Classify the sentence by what a reader would take away from it. "
             "Choose exactly one.")
    probe = [
        ("attribution-ish", "Gill notes the righteousness of believers before God:"),
        ("locator-ish", "Gill's commentary on Genesis 17 is found in volume 1."),
        ("own_voice-ish", "I regret that I could not find material on that question."),
    ]
    for tag, sentence in probe:
        r = b.classify(sentence, INSTR, RUBRIC)
        say("   %-15s -> %-12s p_attr=%.4f spread=%.4f flip=%s"
            % (tag, r["choice"], r["probabilities"]["attribution"],
               r["order_spread"], r["order_flip"]))
    say("")

    # 5. The open question on `score` confidence: does a UNIMODAL 3-level
    #    distribution give a non-zero confidence? If yes, the 0.0 seen on a
    #    both-ends-heavy distribution is an ordinal measure doing its job. If a
    #    unimodal one also gives 0.0, score-confidence is simply broken for k>2.
    say("5. score confidence at k=3 (open question, probing it rather than guessing)")
    s = b.score("This sentence is extremely confident and certain and sure.",
                "How certain does this sentence sound?", ["low", "medium", "high"])
    say("   probs=%s" % json.dumps({k: round(v, 4) for k, v in s["probabilities"].items()}))
    say("   score=%.4f (expected level index) confidence=%.6f" % (s["score"], s["confidence"]))
    k = len(s["probabilities"])
    p_top = max(s["probabilities"].values())
    say("   choice-formula would predict %.6f" % ((p_top - 1.0 / k) / (1.0 - 1.0 / k)))
    say("   verdict: %s" % ("choice formula holds here too"
                            if abs(s["confidence"] - (p_top - 1.0 / k) / (1.0 - 1.0 / k)) < 1e-9
                            else "DIFFERS -- score-confidence stays unclaimed"))
    say("")
    say("calls=%d errors=%d" % (b.calls, len(b.errors)))
    log.close()
    print(io.open(os.path.join(SCRATCH, "systemone_client_born_test.txt"),
                  encoding="utf-8").read())
