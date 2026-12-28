"""Prod 0.3.3 acceptance -- the items observable WITHOUT opening a
data-exposure channel on production.

Run:  python C:/Users/cnogr/git/goatyard-rel033/evals/accept_0_3_3.py

Prints nothing secret. Every kubectl call is read-only or an in-pod HTTP request
against localhost; no namespace is modified.

Lane A1, 2026-11-01. Extends `C:/Users/cnogr/.gya/accept_0_3_2.py` per Chris's
ruling 3 of 2026-11-01: **two** imageIDs instead of one, plus the x5 cited-SID
witness that 0.3.2 listed and deliberately did not run.

### Why this one lives in the repo and 0.3.2's did not

`accept_0_3_2.py` was written straight into `~/.gya/` and never committed, so
`RELEASE_0.3.2.md`'s Acceptance section cites a script that nobody can recover
from the repository. Same class as every other index-loss finding here: the
record of what was run outlived the thing that ran. This file is committed, and
the runbook invokes it by its repo path, so the acceptance output and the code
that produced it share one git sha.

### Exit codes -- stricter than 0.3.2's, on purpose

    0  every item PASS and nothing unobservable  -- acceptance is complete
    1  any item FAIL
    2  no FAIL, but something was NOT OBSERVABLE -- a half-observed acceptance
       is not an acceptance, and the 0.3.2 record's own claim was
       "3 pass, 0 fail, 0 not-observable, exit 0"

### Order matters, and it is not arbitrary

1-4 read state. 5 SERVES five real requests. 6 reads `/health/stages` LAST,
because D-004 says a cold process reports every stage false with no fault
behind it and clears only once a request has been served. Reading the endpoint
before item 5 would read the warm-up, not the system.
"""
import argparse
import json
import re
import subprocess
import sys
from typing import List, Optional

NS = "gya-frontend"
API_DEPLOY = "deploy/gya-frontend-api"
API_CONTAINER = "api"

API_REPO = "ghcr.io/edgy-solutions/goat-yard-archive/backend"
UI_REPO = "ghcr.io/edgy-solutions/goat-yard-archive/frontend"
# The pairing gya-test served and the paired gate run scored, pinned by digest
# in charts/goat-yard-archive/values-frontend.yaml (commit b8288d7). A digest
# here that disagrees with the chart means this script and the chart are
# describing different releases -- see test_accept_0_3_3.py, which asserts they
# do not drift apart.
API_DIGEST = ("sha256:2fce1e3467d5f53e4f0700cdd51530db86cc"
              "85c8ef7231f091c6e69509b11433")
UI_DIGEST = ("sha256:f386254ee465b77ceee57b3f11ad8f1742e8"
             "f6d671e1fa71452aa819c1996da4")

# The gya-test pins. Separate constants, not a flag, so that
# test_accept_0_3_3.py can assert them against values-test.yaml exactly as it
# already asserts API_DIGEST/UI_DIGEST against values-frontend.yaml. A digest
# here that disagrees with the chart means this script and the chart are
# describing different releases.
#
# Filled by the 0.3.4 pin commit from the build log of CI run 46305854660
# (release-0.3.4 @ 155a381, 2026-11-29). These are MANIFEST-LIST digests, the
# same kind of number values-test.yaml pins; image_id_check compares them as a
# substring of the pod's imageID, which is why the empty string was a refusal
# and not a wildcard -- it is a substring of every imageID.
TEST_API_DIGEST = ("sha256:8e0a8132910e84fb7386208f5099c656"
                   "444944ba021e0520da36b2b59bae6148")
TEST_UI_DIGEST = ("sha256:ab6f1292ba6c8ddd49b3810d4c4a34eb"
                  "71d8816cc20a7330a4f7e233d77144bc")

# One row per deployable frame. Measured 2026-11-29 by rendering the chart:
# values-frontend.yaml:14 sets fullnameOverride "gya-frontend", so the object
# NAMES are identical in both frames and only the helm release -- the
# app.kubernetes.io/instance label -- tells them apart. Selecting on the name
# alone would match prod-shaped pods in either namespace.
ENVIRONMENTS = {
    "prod": {
        "namespace": "gya-frontend",
        "instance": "gya-frontend",
        "api_digest": API_DIGEST,
        "ui_digest": UI_DIGEST,
        "values": "charts/goat-yard-archive/values-frontend.yaml",
    },
    "test": {
        "namespace": "gya-test",
        "instance": "gya-frontend-test",
        "api_digest": TEST_API_DIGEST,
        "ui_digest": TEST_UI_DIGEST,
        "values": "charts/goat-yard-archive/values-test.yaml",
    },
}

# Set by main() from the chosen row, before any kubectl runs. Module-level
# because kubectl() and image_id_check() read them; the defaults are prod so
# that an import-time reader sees the historical frame, but main() always
# overwrites them from an explicitly chosen --env.
INSTANCE = "gya-frontend"

FLAG = "GILL_STRUCTURED_ANSWER"

# The x5 witness query. NOT chosen for being interesting: `predestination_001`
# is one of eight ids that stable-passed 3/3 draws in ALL FOUR scorable arms of
# the gate run -- the three OFF arms and the ON arm (recomputed from
# evals/output/gate_20261025/, intersection of the four STABLE-PASS sets).
# Twelve passing draws is the strongest in-corpus prior available for "this
# query produces a cited answer with the flag on".
WITNESS_ID = "predestination_001"
WITNESS_QUERY = "What does Gill teach about predestination?"

# backend/main.py:18-19 (_SID_LABEL, _SID_IN_ANSWER_RE) and backend/bot.py
# (MAX_CITE_RANGE, _CITE_LABEL_PARSE_RE, expand_cite_labels, _ANY_CITE_RE,
# _CITE_SIGN_RE), copied rather than
# imported: this script runs against a cluster from an operator's shell and must
# not need the backend importable. F22: a bracket may hold a group, a range, a
# mixed-case prefix and padding. test_accept_0_3_3.py asserts, by ast, that every
# copy here has not drifted from its source.
_SID_LABEL = r'[A-Za-z0-9_]+_S\d+(?:-S?\d+)?'
SID_RE = re.compile(r'\[\s*(' + _SID_LABEL + r'(?:\s*,\s*' + _SID_LABEL + r')*)\s*\]')
_ANY_CITE_RE = re.compile(r'\[([A-Za-z0-9_, -]+)\]')
_CITE_SIGN_RE = re.compile(r'_S\d')

# One range may name at most this many labels; a larger one is read as unreadable.
MAX_CITE_RANGE = 50
# At most 9 digits per number, so int() below cannot meet a huge number; more digits do not match (unreadable).
_CITE_LABEL_PARSE_RE = re.compile(r'^([A-Za-z0-9_]+)_S(\d{1,9})(?:-S?(\d{1,9}))?$')


def expand_cite_labels(content: str) -> Optional[List[str]]:
    """The labels named between one pair of brackets, ranges expanded; None if unreadable.

    A copy of backend/bot.py's function; see the note above SID_RE.
    """
    labels: List[str] = []
    for part in (content or "").split(","):
        m = _CITE_LABEL_PARSE_RE.match(part.strip())
        if not m:
            return None
        prefix, first, last = m.group(1), m.group(2), m.group(3)
        if last is None:
            labels.append(f"{prefix}_S{first}")
            continue
        try:
            lo, hi = int(first), int(last)
        except ValueError:
            return None
        if hi < lo or hi - lo + 1 > MAX_CITE_RANGE:
            return None
        width = max(2, len(first))
        labels.extend(f"{prefix}_S{i:0{width}d}" for i in range(lo, hi + 1))
    return labels


def cited_labels(answer):
    """Every label the answer's brackets name, groups and ranges expanded.

    A bracket expand_cite_labels cannot read (reversed range, malformed label)
    is kept as its own stripped text. It then shows up as a cited label that is
    not in the context and the draw fails out loud: the gate must not pass on a
    bracket it cannot read.

    Two walks. SID_RE is main.py's reader (it admits padding). _ANY_CITE_RE is
    bot.py's faithfulness pass: any bracket holding "_S<digit>" is a citation
    there, including one SID_RE does not match (a space-separated group, a
    trailing comma), so it is walked too and such a bracket fails the draw
    instead of passing unseen.
    """
    out = []
    for text in SID_RE.findall(answer or ""):
        labels = expand_cite_labels(text)
        out.extend(labels if labels is not None else [text.strip()])
    for m in _ANY_CITE_RE.finditer(answer or ""):
        if not _CITE_SIGN_RE.search(m.group(1)):
            continue
        labels = expand_cite_labels(m.group(1))
        out.extend(labels if labels is not None else [m.group(1).strip()])
    return out

# D-006: a provider exception is interpolated into the `answer` field and
# returned at HTTP 200. A 200 is therefore not evidence that an answer was
# produced, and the witness below has to look at the text.
#
# 0.3.4 fixed the product side: the generation except block now emits a fixed
# sentence from backend/answer_failure.py and declares `answer_unavailable` on
# the response, so the witness below checks that field FIRST and no longer has
# to read the text to know. The list stays, and stays a DENYLIST, for one
# reason the product fix cannot address: a cluster mid-upgrade, or a pinned
# older image, still emits the 0.3.3 strings. Both are kept for that, and the
# 0.3.4 sentence is added for the window where the field is not yet deployed.
#
# These are COPIES, by the same rule as SID_RE above: this script must run
# without the backend importable. test_accept_0_3_3.py asserts the copies have
# not drifted, and backend/test_d006_no_provider_error_in_answer.py asserts
# from the other side that every sentence the product can emit is caught here.
D006_SIGNATURES = ("Error generating answer:",
                   "could not be verified against sources",
                   "The answer could not be generated for this question.")

# D-010, reported by Chris 2026-11-29: "num 6:4" and "num 6:5" each work,
# "num 6:4-5" does not. Measured on gya-test before a line was changed, on
# the backend digest 0.3.3 pins and prod runs: the range returned 12 chunks
# from EIGHT OTHER BOOKS and `refused: true` -- a WRONG result, not an error
# and not an empty one, and the refusal reads to a reader as "Gill has
# nothing on this". The parse at gill_search.py:219 had no range alternative,
# so the whole string fell through to hybrid semantic retrieval.
#
# The same probe found a SECOND defect the bug report did not ask about:
# "num 6" DID satisfy that regex, became the ref "NUMBERS 6", matched nothing
# through an equality filter on verse_ref (every chunk is "NUMBERS 6:4"), and
# fell back to hybrid under a comment claiming the user "still gets relevant
# content". Measured: eight other books and a refusal.
#
# Both are now items here. The range is the fix; the chapter is the refusal,
# and it is in the gate because a SILENT out-of-scope is the defect -- not
# the out-of-scope itself.
RANGE_QUERY = "num 6:4-5"
RANGE_EXPECT = ["NUMBERS 6:4", "NUMBERS 6:5"]
CHAPTER_QUERY = "num 6"
CHAPTER_KIND = "chapter"          # backend/verse_ref_query.py refusal kind

# A COPY, by the same rule as SID_RE and D006_SIGNATURES above: this script
# must run without the backend importable. backend/structured_answer.py
# FLAT_REFUSAL_TEMPLATE owns the original; test_accept_0_3_3.py asserts the
# copy has not drifted from it. The chapter item needs it because "refused"
# alone cannot tell a reader-facing out-of-scope message apart from the stock
# sentence that made D-010 look like an answer about Gill.
REGRET_PREFIX = "I regret that the provided extracts"
# 0.4.0 replaced the sentence (prod report B6). Both are the stock refusal, so
# the chapter item refuses either; REGRET_PREFIX stays for the 0.3.x servers.
REGRET_PREFIXES = (REGRET_PREFIX, "The extracts found for this question do not address it")

results = []


def record(name, ok, detail):
    results.append((name, ok, detail))
    flag = {True: "PASS", False: "FAIL", None: "NOT OBSERVABLE"}[ok]
    print("[%-14s] %s\n                 %s\n" % (flag, name, detail))


class Run(object):
    """One subprocess attempt, with a THIRD state.

    `stdout` and `stderr` are always str -- never None. `fault` is non-empty
    exactly when the attempt did not SPEAK: the binary is absent, it timed out,
    or its output could not be decoded. A fault is NOT OBSERVABLE at every call
    site. It is never a FAIL -- that would blame the cluster for a defect in
    this script's reading -- and never a pass.
    """

    def __init__(self, returncode, stdout, stderr, fault=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.fault = fault


def decode(raw, stream):
    """bytes|str|None -> (str, fault). Both faults here crashed the prod run.

    1.  THE PLATFORM CODEC. `text=True` with no `encoding=` decodes with
        `locale.getpreferredencoding(False)`, which is cp1252 on this host.
        Byte 0x9d is UNDEFINED in cp1252, so a response body carrying a curly
        quote out of Gill's text (U+201D is e2 80 9d in UTF-8) raised
        UnicodeDecodeError inside `subprocess.run` -- before any check could
        read a byte of it. The pipes carry UTF-8 and this decodes UTF-8
        explicitly and strictly.

        `errors="replace"` is deliberately NOT used. A replacement character
        would turn a JSON body into "unparseable", which records as a release
        FAULT when the fault is in the reading. Abstain over silent repair.

    2.  A STREAM THAT IS None. `TimeoutExpired.stdout` is bytes OR None. A
        stream that was never captured is not an empty stream: empty means the
        command printed nothing, None means nobody looked.
    """
    if raw is None:
        return "", ("%s was never captured (None) -- which is not the same as "
                    "empty" % stream)
    if isinstance(raw, str):
        return raw, ""
    try:
        return raw.decode("utf-8"), ""
    except UnicodeDecodeError as exc:
        bad = raw[exc.start:exc.start + 1]
        return "", ("%s is not valid UTF-8: byte 0x%02x at offset %d (%s). "
                    "NOT re-read with the platform codec -- that is the defect "
                    "this replaced." % (stream, bad[0] if bad else 0,
                                        exc.start, exc.reason))


def run(argv, timeout=None):
    """`subprocess.run` that returns a Run and raises nothing a check can hit.

    Bytes out of the pipes, decoded here, rather than `text=True` with an
    `encoding=`: a strict decode inside `subprocess.run` still raises, and an
    exception at item 5 left items 5 and 6 with no verdict at all.
    """
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        out, _ = decode(exc.stdout, "stdout")
        err, _ = decode(exc.stderr, "stderr")
        return Run(-1, out, err,
                   "timed out after %ss (partial output is not a verdict)"
                   % timeout)
    except FileNotFoundError:
        return Run(-1, "", "", "%s is not on PATH" % argv[0])
    except OSError as exc:
        return Run(-1, "", "", "could not run %s: %r" % (argv[0], exc))
    out, ofault = decode(p.stdout, "stdout")
    err, efault = decode(p.stderr, "stderr")
    return Run(p.returncode, out, err, ofault or efault)


def kubectl(*args, **kw):
    return run(["kubectl", "-n", NS] + list(args), **kw)


def image_id_check(name, selector_name, repo, digest):
    """One imageID item. The kubelet's resolved digest, not the manifest's ask."""
    # The instance label is the ONLY thing distinguishing the prod and
    # gya-test pods: fullnameOverride makes the names identical. It comes
    # from the resolved frame, never from a literal.
    r = kubectl("get", "pod",
                "-l", "app.kubernetes.io/name=%s,"
                      "app.kubernetes.io/instance=%s"
                      % (selector_name, INSTANCE),
                "-o", "jsonpath={range .items[*]}{.metadata.name}"
                      "{\" \"}{.status.containerStatuses[*].imageID}{\"|\"}{end}")
    if r.fault:
        record(name, None, "could not read the imageID: " + r.fault)
        return
    if r.returncode != 0:
        record(name, False, "kubectl failed: " + r.stderr.strip()[:300])
        return
    rows = [x.strip() for x in r.stdout.split("|") if x.strip()]
    if not rows:
        # An empty selector result is not "no drift": it is a probe that missed,
        # and a probe that misses must not pass on nothing.
        record(name, False,
               "no pod matched app.kubernetes.io/name=%s,"
               "app.kubernetes.io/instance=%s in namespace %s -- nothing to "
               "accept. Both halves of the selector are printed because the "
               "names are identical in prod and gya-test and only the "
               "instance differs, so a wrong --env looks exactly like this."
               % (selector_name, INSTANCE, NS))
        return
    bad = [x for x in rows if digest not in x]
    detail = "; ".join(rows)
    record(name, not bad,
           ("all %d pod(s) on the signed digest: %s" % (len(rows), detail))
           if not bad else
           ("expected %s@%s\n                 got: %s" % (repo, digest, detail)))


def in_pod_http(path, method="GET", body=None, timeout=120):
    """One python one-liner inside the api container.

    Returns `(status, text, fault)`. A non-empty `fault` means the probe never
    reached the endpoint, and then `status is None` -- so a caller that forgets
    the fault gets a TypeError on the comparison rather than a wrong verdict.
    """
    script = (
        "import json,urllib.request,urllib.error,sys\n"
        "url='http://localhost:8000%s'\n"
        "data=%s\n"
        "req=urllib.request.Request(url, data=(json.dumps(data).encode() if data else None),"
        " headers={'Content-Type':'application/json'}, method='%s')\n"
        "try:\n"
        "    r=urllib.request.urlopen(req, timeout=%d)\n"
        "    print(r.status); print(r.read().decode())\n"
        "except urllib.error.HTTPError as e:\n"
        "    print(e.code); print(e.read().decode()[:2000])\n"
        "except Exception as e:\n"
        "    print(-1); print(repr(e))\n"
    ) % (path, repr(body), method, timeout - 10)
    r, faults = None, []
    for interp in ("python", "python3"):
        r = kubectl("exec", API_DEPLOY, "-c", API_CONTAINER, "--",
                    interp, "-c", script, timeout=timeout)
        if r.fault:
            # The attempt did not speak. Try the other interpreter name, but
            # keep the reason: if neither speaks there is no status to report,
            # and -1 would be read as "the endpoint answered badly".
            faults.append("%s: %s" % (interp, r.fault))
            continue
        if r.returncode == 0 and r.stdout.strip():
            head, _, rest = r.stdout.partition("\n")
            try:
                return int(head.strip()), rest.strip(), ""
            except ValueError:
                return -1, r.stdout.strip(), ""
    if faults and (r is None or r.fault):
        # A non-empty fault means status is None. No caller may compare it.
        return None, "", "; ".join(faults)
    return -1, ((r.stderr or r.stdout).strip()[:500] if r
                else "no kubectl run"), ""


def context_sids(doc):
    """Every sentence id in the RETRIEVED context of one response.

    `citations` is a list of human-readable citation strings
    (`ev.citation`, backend/main.py:1108), NOT sentence ids -- so the cited-SID
    check cannot be built on it. The context SID set lives in
    evidence[*].sentence_data[*], under either `sentence_id` or `sid`
    (backend/main.py:737 reads both).
    """
    out = set()
    for ev in doc.get("evidence") or []:
        for sd in (ev.get("sentence_data") or []):
            if isinstance(sd, dict):
                sid = sd.get("sentence_id") or sd.get("sid")
                if sid:
                    out.add(str(sid).strip("[]"))
    return out


def witness_draw(doc):
    """What one draw establishes. Pure, so test_accept_0_3_3.py can drive it.

    Returns (fault_or_None, observation_dict). A fault is a release failure; the
    observation is reported either way.
    """
    answer = doc.get("answer") or ""
    cited = set(cited_labels(answer))
    ctx = context_sids(doc)
    obs = {"cited": sorted(cited), "n_context": len(ctx),
           "verified": doc.get("verified"), "refused": doc.get("refused"),
           "unverified": sorted(doc.get("unverified_sentence_ids") or [])}

    # The declared signal first. backend/bot.py's No-Free-Lunch guard records
    # why: branch on the deterministic field, never on a lexical guess about
    # stochastic output. False/absent on an older build, which is what the
    # signature loop below is still for.
    if doc.get("answer_unavailable"):
        return ("D-006: answer_unavailable=True -- the generation stage raised "
                "and the answer field carries a fixed refusal, not a produced "
                "answer. A 200 here is not an answer."), obs

    for sig in D006_SIGNATURES:
        if sig in answer:
            return ("D-006: the answer field carries an error string, not an "
                    "answer (%r). A 200 here is not a produced answer." % sig), obs
    if not ctx:
        # Without this, `cited <= ctx` is 0 <= 0 and the subset check passes
        # vacuously on a response that retrieved nothing.
        return ("no sentence ids in the retrieved context -- the subset check "
                "below would pass on nothing"), obs
    if not cited:
        return ("the answer cites no sentence id (refused=%r). The structured "
                "answer path produced no verbatim-cited claim."
                % doc.get("refused")), obs
    orphan = sorted(cited - ctx)
    if orphan:
        return ("cited_sid_not_in_context (ADR-0006): %s cited but not in the "
                "retrieved context" % orphan), obs
    if doc.get("verified") is not True:
        return "verified=%r -- the verifier did not affirm this answer" % doc.get(
            "verified"), obs
    return None, obs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=5,
                    help="draws for the cited-SID witness (default 5). Each one "
                         "is a real LM call and one slot of the anonymous rate "
                         "limit (RATE_LIMIT, default 10/day, backend/main.py:398).")
    ap.add_argument("--skip-witness", action="store_true",
                    help="record the x5 witness NOT OBSERVABLE and serve no "
                         "requests. Exits 2: the acceptance is then incomplete.")
    ap.add_argument("--skip-range", action="store_true",
                    help="record the D-010 verse-range items NOT OBSERVABLE "
                         "and serve no requests for them. Exits 2: the "
                         "acceptance is then incomplete.")
    ap.add_argument("--env", required=True, choices=sorted(ENVIRONMENTS),
                    help="which deployable frame to accept. REQUIRED and "
                         "deliberately undefaulted: the prod and gya-test "
                         "pods have identical names and differ only by the "
                         "instance label, so a forgotten flag would spend "
                         "production's rate-limit budget and report PASSes "
                         "about the wrong cluster.")
    args = ap.parse_args(argv)

    # --- 0. resolve the frame, and SAY which one ---------------------------
    global NS, INSTANCE
    env = ENVIRONMENTS[args.env]
    NS = env["namespace"]
    INSTANCE = env["instance"]
    api_digest, ui_digest = env["api_digest"], env["ui_digest"]

    # An unpinned frame refuses before it touches the cluster. Accepting
    # against an empty digest would make every imageID row pass on a
    # substring test against "" -- the gate agreeing with itself.
    missing = [k for k in ("api_digest", "ui_digest") if not env[k]]
    if missing:
        print("REFUSED: --env %s has no %s pinned in %s.\n"
              "         The pin commit has not run, so this gate cannot name "
              "the artefact it\n         would be accepting, and an empty "
              "digest is a substring of every imageID."
              % (args.env, " and ".join(m.replace("_", " ") for m in missing),
                 __file__))
        return 3

    print("ACCEPTANCE RUN -- env=%s namespace=%s instance=%s" 
          % (args.env, NS, INSTANCE))
    print("  api expected %s" % api_digest)
    print("  ui  expected %s" % ui_digest)
    print("  pins declared in %s" % env["values"])
    print("")

    # --- 1-2. imageID x2 ---------------------------------------------------
    image_id_check("api imageID", "gya-frontend-api", API_REPO, api_digest)
    image_id_check("ui imageID", "gya-frontend-ui", UI_REPO, ui_digest)

    # --- 3. did the flag actually LAND in the running container? -----------
    # Not the same question as the imageID above, and this is the one item
    # 0.3.2 had no analogue for.
    #
    # On prod the flag is a ConfigMap key consumed via `envFrom`
    # (templates/api-deployment.yaml:58-62), so it does NOT appear as an
    # explicit `env` entry in the pod spec. The gate run's probe --
    # jsonpath over .spec.template.spec.containers[0].env[?(@.name==FLAG)] --
    # returns EMPTY here, because gya-test's flag was set by `kubectl set env`
    # and prod's comes from the chart. Reading the ConfigMap instead would
    # answer a different question: `envFrom` is resolved at container start.
    # Through 0.3.3, templates/api-deployment.yaml carried no `checksum/config`
    # annotation (D-007), so an updated ConfigMap and a stale container were a
    # consistent state. 0.3.4 fixes that (7f68d52 adds checksum/config and
    # checksum/secret to both consumers), so a ConfigMap change now rolls the
    # deployment -- but this item does not change, because a rolled deployment
    # is not the same claim as "this process started with that value". The only
    # probe that answers "what did THIS container start with" is the
    # container's own environment. evals/test_accept_0_3_3.py pins both states
    # by date rather than deleting the old one.
    r = kubectl("exec", API_DEPLOY, "-c", API_CONTAINER, "--",
                "sh", "-c", "printenv " + FLAG)
    val = "" if r.fault else r.stdout.strip()
    if r.fault:
        record("flag landed in the running container", None,
               "could not read the container's own environment: " + r.fault)
    elif r.returncode != 0 and not val:
        record("flag landed in the running container", None,
               "could not exec into %s: %s" % (API_DEPLOY, (r.stderr or "").strip()[:200]))
    elif val == "":
        record("flag landed in the running container", False,
               "%s is UNSET in the container. Unset is a THIRD state (the "
               "code's default), not the same thing as 0, and it is what a "
               "ConfigMap-only update with no pod restart looks like." % FLAG)
    elif val != "1":
        record("flag landed in the running container", False,
               "%s=%r in the container; 0.3.3 ships it as \"1\". The ConfigMap "
               "may already say 1 -- this reads the container, which is what "
               "the process actually got." % (FLAG, val))
    else:
        record("flag landed in the running container", True,
               "%s=1 in the running api container (read from the container's "
               "own environment, not from the ConfigMap)" % FLAG)

    # --- 4. debug captures refuse by default -------------------------------
    status, text, fault = in_pod_http("/api/search", "POST",
                                      {"query": "faith", "debug": True})
    if fault:
        record("debug 403 by default", None,
               "the probe never reached the debug gate: " + fault)
    elif status == 403:
        names_var = "GYA_DEBUG_STAGES" in text
        record("debug 403 by default", names_var,
               "403 and the refusal names the variable" if names_var else
               "403 but the message does not name GYA_DEBUG_STAGES: " + text[:300])
    elif status == 429:
        record("debug 403 by default", None,
               "429 -- rate limited before the debug gate could answer. This "
               "probe cannot speak to the gate.")
    elif status in (401, 422):
        record("debug 403 by default", None,
               "status %s -- rejected before the debug gate could answer "
               "(auth/validation), so this probe cannot speak to the gate." % status)
    elif status == 200:
        record("debug 403 by default", False,
               "200 -- debug captures are ENABLED on prod. This is the "
               "data-exposure channel open; GYA_DEBUG_STAGES is not '0'.")
    else:
        record("debug 403 by default", False, "status %s: %s" % (status, text[:300]))

    # --- 5. the x5 cited-SID witness ---------------------------------------
    name = "cited-SID witness x%d" % args.draws
    if args.skip_witness:
        record(name, None, "--skip-witness: no request served, nothing observed")
    else:
        faults, obs, aborted = [], [], None
        for i in range(args.draws):
            status, text, fault = in_pod_http("/api/search", "POST",
                                              {"query": WITNESS_QUERY})
            if fault:
                # Run-level, exactly like the 429 below: every remaining draw
                # would measure the same dead channel. Abort, report
                # inconclusive, never splice a short run into a pass.
                aborted = ("draw %d of %d never ran: %s"
                           % (i + 1, args.draws, fault))
                break
            if status == 429:
                # A rate limit is a RUN-level fault, not an item error: the
                # remaining draws would measure the limiter. Abort, report
                # inconclusive, never splice a short run into a pass.
                aborted = ("429 on draw %d of %d -- rate limited (anonymous "
                           "limit is RATE_LIMIT, default 10/day). The witness "
                           "did not run; it has not passed." % (i + 1, args.draws))
                break
            if status != 200:
                aborted = ("draw %d returned status %s: %s"
                           % (i + 1, status, text[:200]))
                break
            try:
                doc = json.loads(text)
            except Exception as exc:
                aborted = "draw %d unparseable: %r" % (i + 1, exc)
                break
            fault, o = witness_draw(doc)
            obs.append(o)
            if fault:
                faults.append("draw %d: %s" % (i + 1, fault))

        sets = [tuple(o["cited"]) for o in obs]
        lines = ["%s x%d draws, query id %s" % (name, len(obs), WITNESS_ID)]
        for i, o in enumerate(obs, 1):
            lines.append("                 draw %d: verified=%s refused=%s "
                         "context_sids=%d cited=%s"
                         % (i, o["verified"], o["refused"], o["n_context"],
                            o["cited"]))
        # OBSERVED, never asserted: the answer is model-generated, so an
        # identical SID set across five draws is a stability observation. A gate
        # that failed the release on it would cry wolf on the first deploy and
        # then get relaxed, which is worse than not having it.
        if sets:
            lines.append("                 cited-SID set identical across draws: "
                         "%s  (OBSERVED, not asserted -- %d distinct set(s))"
                         % (len(set(sets)) == 1, len(set(sets))))
        if aborted:
            lines.append("                 ABORTED: " + aborted)
            record(name, None, "\n".join(lines))
        elif faults:
            lines.extend("                 FAULT " + f for f in faults)
            record(name, False, "\n".join(lines))
        else:
            record(name, True, "\n".join(lines))

    # --- 5b. D-010: a verse range, and a named out-of-scope ----------------
    # Two requests. Placed after item 5 and before item 6 because item 6 has
    # to read /health/stages once requests have been served (D-004), and
    # because the budget matters: the anonymous limiter is RATE_LIMIT, default
    # 10/day (backend/main.py:398), and this script now spends 1 (item 4) + 5
    # (item 5) + 2 (here) = 8 of it. /health/stages is not a search. If the
    # operator runs the gate twice in a day the second run will 429, and a 429
    # here is reported as a run-level abort, never spliced into a pass.
    #
    # Neither probe asserts anything a model produced. Both read fields the
    # product DECLARES -- `evidence[].verse_ref`, `refused`,
    # `unsupported_query` -- for the reason D-006 taught: branch on the
    # deterministic signal, never on a lexical guess about the answer text.
    name = "D-010 verse range + named out-of-scope"
    if args.skip_range:
        record(name, None, "--skip-range: no request served, nothing observed")
    else:
        lines, bad, aborted = [], [], None
        for query, want_refs, want_kind in (
                (RANGE_QUERY, RANGE_EXPECT, None),
                (CHAPTER_QUERY, [], CHAPTER_KIND)):
            status, text, fault = in_pod_http("/api/search", "POST",
                                             {"query": query})
            if fault:
                aborted = "%r never ran: %s" % (query, fault)
                break
            if status == 429:
                aborted = ("429 on %r -- rate limited (anonymous limit is "
                           "RATE_LIMIT, default 10/day). These items did not "
                           "run; they have not passed." % query)
                break
            if status != 200:
                aborted = "%r returned status %s: %s" % (query, status,
                                                         text[:200])
                break
            try:
                doc = json.loads(text)
            except Exception as exc:
                aborted = "%r unparseable: %r" % (query, exc)
                break

            ev = doc.get("evidence") or []
            refs = [e.get("verse_ref") for e in ev]
            kind = doc.get("unsupported_query")
            refused = doc.get("refused")
            answer = doc.get("answer") or ""
            lines.append("                 %r -> refused=%s "
                         "unsupported_query=%r evidence=%d refs=%s"
                         % (query, refused, kind, len(ev), refs))
            for e in ev:
                lines.append("                   %s  %s  printed_page=%s"
                             % (e.get("verse_ref"), e.get("citation"),
                                e.get("printed_page")))

            if want_kind is None:
                # The served range. The ORDER is part of the claim: Chris
                # asked for "each verse in it, in order".
                if refs != want_refs:
                    bad.append("%r returned %s, not %s in that order -- this\n"
                               "                 is D-010 itself if the refs\n"
                               "                 are other books, and an\n"
                               "                 ordering regression if they\n"
                               "                 are the right two reversed"
                               % (query, refs, want_refs))
                if refused:
                    bad.append("%r came back refused -- the user-visible "
                               "symptom of D-010" % query)
                if kind is not None:
                    bad.append("%r declared unsupported_query=%r; a served "
                               "range must declare none" % (query, kind))
                if len(set(e.get("chunk_id") for e in ev)) != len(ev):
                    bad.append("%r returned the same chunk twice; a range is "
                               "N verses, not one repeated" % query)
                if not all(e.get("citation") for e in ev):
                    bad.append("%r returned a verse with no citation" % query)
            else:
                # The out-of-scope. It must fail by NAME. A refusal that
                # cannot be told from "Gill has nothing" is the defect.
                if kind != want_kind:
                    bad.append("%r declared unsupported_query=%r, not %r -- "
                               "an out-of-scope reference that does not name "
                               "itself is the silent failure this item "
                               "exists for" % (query, kind, want_kind))
                if ev:
                    bad.append("%r returned %d evidence chunk(s) %s -- a "
                               "refused query must retrieve nothing, and 12 "
                               "chunks from eight other books is what the "
                               "old hybrid fallback did" % (query, len(ev),
                                                            refs))
                if any(p in answer for p in REGRET_PREFIXES):
                    bad.append("%r answered with the stock refusal sentence; "
                               "that sentence says Gill has nothing to say, "
                               "which is not what an unsupported reference "
                               "means" % query)
                for sig in D006_SIGNATURES:
                    if sig in answer:
                        bad.append("%r answer carries the D-006 signature "
                                   "%r" % (query, sig))

        if aborted:
            lines.append("                 ABORTED: " + aborted)
            record(name, None, "\n".join([name] + lines))
        elif bad:
            lines.extend("                 BAD " + b for b in bad)
            record(name, False, "\n".join([name] + lines))
        else:
            record(name, True, "\n".join(
                ["%s -- the range serves %s in order, each with its own "
                 "citation, and %r names itself as out of scope"
                 % (name, RANGE_EXPECT, CHAPTER_QUERY)] + lines))

    # --- 6. /health/stages, read LAST (D-004) ------------------------------
    status, text, fault = in_pod_http("/health/stages")
    if fault:
        record("/health/stages", None, "the probe never ran: " + fault)
    elif status != 200:
        record("/health/stages", False, "status %s: %s" % (status, text[:300]))
    else:
        try:
            doc = json.loads(text)
            stages, notobs = doc.get("stages", {}), doc.get("not_observable", [])
            bools = all(isinstance(v, bool) for v in stages.values())
            absent = [k for k in ("answer", "verifier") if k not in stages]
            ok = (bools and sorted(notobs) == ["answer", "verifier"]
                  and len(absent) == 2 and len(stages) > 0)
            record("/health/stages", ok,
                   "stages=%s not_observable=%s (answer/verifier absent from "
                   "stages: %s)" % (json.dumps(stages, sort_keys=True),
                                    sorted(notobs), len(absent) == 2))
        except Exception as exc:
            record("/health/stages", False,
                   "unparseable: %r -- %s" % (exc, text[:200]))

    # --- summary -----------------------------------------------------------
    print("=" * 72)
    passed = [n for n, ok, _ in results if ok is True]
    failed = [n for n, ok, _ in results if ok is False]
    unobs = [n for n, ok, _ in results if ok is None]
    print("pass %d   fail %d   not-observable %d"
          % (len(passed), len(failed), len(unobs)))
    for n in failed:
        print("  FAIL           " + n)
    for n in unobs:
        print("  NOT OBSERVABLE " + n)

    print("""
WHAT THIS DOES NOT CHECK (named, not swept)
  - nested-quote citation pairing, and the entity manifest x5. Both read
    `available_entities` / the per-stage capture, which backend/main.py
    populates ONLY when the debug gate allows it. Observing them on prod means
    setting GYA_DEBUG_STAGES=1 there -- opening the exposure channel that item 4
    exists to keep shut. This script will not do that. Item 5 is the part of
    that pair which needs no debug channel, because cited SIDs are in the
    ordinary response body.
  - that the flip is a quality WIN. The gate run passed the pre-registered
    ratchet (zero STABLE-PASS -> STABLE-FAIL, zero must_not_cite); its effect
    clause abstained. Item 5 witnesses that the cited-answer path WORKS with the
    flag on, on prod's corpus. It is not a measurement of whether it is better.
  - prod's corpus. The witness query's twelve-for-twelve record is on gya-test's
    corpus. If it refuses on prod, a corpus difference is the first hypothesis
    and a flag failure is not -- which is why `refused` and `context_sids` are
    printed per draw rather than folded into the verdict.
  - D-004, D-005 and D-006 ride along to prod unfixed; all three are 0.3.4.
    D-006 is pre-existing on prod, so it is not a 0.3.3 regression.
""")
    if failed:
        return 1
    return 2 if unobs else 0


if __name__ == "__main__":
    sys.exit(main())
