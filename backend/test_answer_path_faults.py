"""FAULT REGISTER, backend half: faults found in a read-through of the answer path.

Run: test environment from the committed lock (uv sync --frozen --python 3.11.1 --extra pipeline --extra backend), network off, from backend/.

Ruling 20261222b: "Each finding gets a failing offline test and a note of what a
visitor would see. No fixes outside 0.4.0 drafts."

Every check below asserts the CORRECT behaviour, so on a tree that still has the
fault it FAILS. It fails until the fault is fixed, and it is NOT part of the green
suite count. The page-side findings (F1, F2 page half, F3) are in
frontend/test/answerPathFaults.test.mjs.

PRECONDITIONS run first. If one fails the file exits 2: a check must never pass
(or fail) on a source line that is no longer there.

Exit: 0 = every fault fixed, 1 = at least one check fails and every failure is a judged fault, 2 = the register
could not judge: a precondition failed, the file itself crashed (an uncaught exception exits 2, never 1, so a
crash cannot read as "faults present"), or a check could not run (main.py's failure block could not be run here,
or cannot be judged: it still prints FAIL with its reason, and the run ends "REGISTER COULD NOT JUDGE: N check(s)
could not run; exit 2"; a caller reading 1 as "the fault is still there" would be misled; cold review of d27c29c, N-5).

What the checks read of the visitor's text (cold review of d27c29c, I-1, N-2): every phrase test runs on the text as
a reader sees it, `_visible(text)`: Unicode NFKC, every format character (category Cf: zero-width, soft hyphen) removed,
every space-like character one space. The phrases are matched case-insensitively with optional space between the words
(`verification\\s*failed`, `missing\\s*:`, `ten\\s+inquiries`, `sign(?:ing)?[\\s-]*(?:in|up)`). Stated limit: a look-alike letter from
another script (a Cyrillic "e" in "Verification") is NOT handled; nor is any text this file cannot read. The
normalisation is for checking only: no text the code sends is changed.

Cold review of 94a4783 (each item is cited again where it is coded):
I-1. main.py's failure block, and the guard tests round it, run in a FORKED CHILD process. The child ends with
os._exit(0) after writing ONE JSON result to a pipe; the parent never runs main.py's block itself. A child that ends
any other way (SystemExit, os._exit, a signal, a crash, a timeout, a result that does not parse) is "could not run"
(exit 2), and the message names how it ended (exit status or signal), never what it printed. The block's builtins are
a COPY in which `exit`, `quit` and `__import__` raise the stand-in stop: an import inside the block cannot run here.
I-4, N-4. `_visible` also removes every Mn/Me character, every Default_Ignorable_Code_Point and the blank letters
(`_INVISIBLE_RANGES`), and the phrase regexes have word edges. A look-alike letter from another script stays a limit;
so does a character that Python's and Node's Unicode tables class differently (the page half uses its own tables).
I-5. After the block, EVERY `return` in `search`'s own body must be exactly `return SearchResponse(...)` with no `*` or
`**` argument and no method chained on it. The answer given as the bare name `answer` is clean; given as anything else
it is a judged fault (exit 1); any other return (a variable, `.model_copy(...)`, `**kwargs`, a bare `return`, another
call), or none, is could-not-judge (exit 2). A clean return beside a non-clean one is not enough. A could-not return
beside a judged-fault return reads as could-not (exit 2): the register is not sure what is sent.
Stated limit kept: a write to `answer` before the block is not run (N-3 of d27c29c).

Cold review of e83469d (direction rule: when this file cannot be sure, it exits 2, never 0):
I-3. The forked child moves the pipe's write end to a random fd in 200..999 before the block runs, keeps the number in
a local, and ends with status 3 if that fd's inode changed or its own write fails. The parent keeps a nonce in a local
and requires child status 0 and exactly one JSON object on the pipe holding the nonce and `done: true`. The block's
builtins copy also stops `open`, `compile`, `exec`, `eval`, `globals`, `vars`, `breakpoint`, `input` and `setattr`.
STATED: this file defends against shapes of a fix, not against code written to attack it. A block that reaches the
register's own objects (for example through a stand-in's `__globals__`) can still forge a result.
N-1. A `return` inside the failure block still exits 2 (the block runs as module code); the message now says so.

Cold review of a9b43cd (round 12; same direction rule):
I-1. The child picks its pipe's fd BELOW the open-file soft limit (RLIMIT_NOFILE): in 200..999 when at least 64
numbers there are below the limit, else in 3..limit-1. It tries another number when one is open or `dup2` refuses it
(up to 200 tries). If none is free it ends with status 4 and the parent names the limit (exit 2; raise `ulimit -n`).
Before this, under `ulimit -n 256` most runs exited 2 whatever main.py held. Under a low limit the number is easier
to guess; the inode check and the nonce still apply.
N-6. STATED, widened: code in the block can reach the child's frames (a `with` whose `__exit__` receives a traceback:
`tb.tb_frame.f_back`), and so the nonce, the fd and `os`, without naming any register object. Code written to attack
this file can forge a result through frames as well as through a stand-in's `__globals__`.
"""
import ast
import os
import re
import sys
import traceback
import unicodedata


def _crash_exits_2(kind, value, tb):
    traceback.print_exception(kind, value, tb)
    print("REGISTER CRASHED: exit 2; no fault check can be read.")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(2)


sys.excepthook = _crash_exits_2

# CONNECTION DETECTOR. Installed before any third-party import. Every name lookup, connect or datagram send is
# recorded in _NET_ATTEMPTS (event and a short repr of the arguments) and refused with OSError, so a caller falls
# back as if offline. A self-test follows at once: the detector must see a lookup and a connect.
import json  # noqa: E402
import socket  # noqa: E402

_NET_ATTEMPTS = []
_NET_SELFTEST = []
_NET_EVENTS = {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex",
               "socket.gethostbyaddr", "socket.sendto", "socket.sendmsg"}


# While main.py is imported (F8), a process it starts is recorded too: the detector cannot see that process's sockets.
_SPAWN_EVENTS = {"subprocess.Popen", "os.system", "os.posix_spawn", "os.exec", "os.spawn", "os.fork", "os.forkpty"}
_SPAWN_WATCH = [False]
_SPAWNS = []


def _net_hook(event, args):
    if event in _NET_EVENTS:
        _NET_ATTEMPTS.append((event, repr(args)[:100]))
        raise OSError("register: network refused (%s)" % event)
    if _SPAWN_WATCH[0] and event in _SPAWN_EVENTS:
        _SPAWNS.append((event, repr(args)[:100]))


sys.addaudithook(_net_hook)
for _probe in ("lookup", "connect"):
    try:
        if _probe == "lookup":
            socket.getaddrinfo("example.invalid", 80)
        else:
            _s = socket.socket()
            try:
                _s.settimeout(1)
                _s.connect(("192.0.2.1", 9))
            finally:
                _s.close()
    except OSError:
        pass
_NET_SELFTEST = list(_NET_ATTEMPTS)
del _NET_ATTEMPTS[:]
_NET_DETECTOR_OK = {"socket.getaddrinfo", "socket.connect"} <= {e for e, _ in _NET_SELFTEST}

# KERNEL PACKET COUNTERS (cold review BA, BA-2). The audit hook sees Python's own sockets only; a C library (grpc's
# core) or a child process is not seen by it. The kernel counts, for THIS network namespace, every packet sent
# (OutRequests, OutDatagrams, ActiveOpens) and every one refused for want of a route (OutNoRoutes: a connect or a
# DNS query under unshare -rn), whoever sent it. The register itself sends none: the hook refuses before the
# system call. Any change across the imports, the import of main.py, or the whole run exits 2.
_K_SNMP = {"Ip": ("OutRequests", "OutDiscards", "OutNoRoutes"), "Tcp": ("ActiveOpens",),
           "Udp": ("OutDatagrams",), "UdpLite": ("OutDatagrams",)}
_K_SNMP6 = ("Ip6OutRequests", "Ip6OutDiscards", "Ip6OutNoRoutes", "Udp6OutDatagrams", "UdpLite6OutDatagrams")


def _net_counters():
    """The counters above, as {name: int}, or None when they cannot be read (then the register cannot judge)."""
    out = {}
    try:
        with open("/proc/self/net/snmp", encoding="ascii") as f:
            rows = f.read().splitlines()
        for head, vals in zip(rows[0::2], rows[1::2]):
            hn, vv = head.split(), vals.split()
            if not hn or hn[0] != vv[0] or len(hn) != len(vv):
                return None
            for n, x in zip(hn[1:], vv[1:]):
                if n in _K_SNMP.get(hn[0].rstrip(":"), ()):
                    out[hn[0].rstrip(":") + "." + n] = int(x)
        with open("/proc/self/net/snmp6", encoding="ascii") as f:
            for ln in f.read().splitlines():
                parts = ln.split()
                if len(parts) == 2 and parts[0] in _K_SNMP6:
                    out[parts[0]] = int(parts[1])
    except (OSError, ValueError, IndexError):
        return None
    need = {"Ip.OutRequests", "Ip.OutNoRoutes", "Tcp.ActiveOpens", "Udp.OutDatagrams", "Ip6OutRequests",
            "Ip6OutNoRoutes"}
    return out if need <= set(out) else None


def _k_moved(before, after):
    """Names of the counters that changed (or "unreadable")."""
    if before is None or after is None:
        return ["unreadable"]
    return sorted(k for k in before if after.get(k) != before[k])


_K_START = _net_counters()

# litellm (imported by dspy) otherwise tries to fetch its model-cost map from the network at import (measured).
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"

# ENVIRONMENT CHECK data: names only are ever kept. An ALLOW-LIST (cold review BA, BA-3: a deny-list of name
# patterns missed LANGFUSE_BASEURL, HTTPS_PROXY and OPENAI_API_BASE): only the variables named here, and LC_*, may
# hold a value; any other variable must be empty or hold a URL whose host ends in ".invalid". Run the register
# under `env -i` with only these set.
_ENV_ALLOWED = {"PATH", "HOME", "TMPDIR", "PWD", "OLDPWD", "SHLVL", "_", "LANG", "LANGUAGE", "TERM", "USER",
                "LOGNAME", "PYTHONPYCACHEPREFIX", "PYTHONDONTWRITEBYTECODE", "PYTHONHASHSEED", "RATE_LIMIT",
                "LITELLM_LOCAL_MODEL_COST_MAP"}


def _env_value_ok(v):
    from urllib.parse import urlsplit
    try:
        h = urlsplit(v).hostname
    except ValueError:
        return False
    return bool(h) and h.lower().endswith(".invalid")


_ENV_BAD = sorted(k for k, v in os.environ.items()
                  if k not in _ENV_ALLOWED and not k.startswith("LC_") and v != "" and not _env_value_ok(v))

from pathlib import Path
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop("GILL_STRUCTURED_ANSWER", None)

import dspy  # noqa: E402
import bot  # noqa: E402
import baml_client  # noqa: E402,F401
import structured_answer as sa  # noqa: E402

ROOT = Path(HERE).parent
MAIN_SRC = (Path(HERE) / "main.py").read_text(encoding="utf-8")
APP_SRC = (ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")

checks, failures = 0, []
pre_failures = []
could_not_run = []   # failing checks whose failure is "this file could not run what it reads", not a judged fault


# Characters that render blank or zero-width (cold review of 94a4783, I-4). Python has no Default_Ignorable_Code_Point
# property, so the ranges are written out once here, from the Unicode list (DerivedCoreProperties), and the page half
# is checked against THIS constant (answerPathFaults.test.mjs, first PRECONDITION). The last rows are the blank
# LETTERS (category Lo, So or Mn that draw nothing): U+2800 braille blank, U+3164 and U+FFA0 Hangul fillers (NFKC
# turns both into U+1160), U+17B4 and U+17B5 Khmer inherent vowels. Category Mn/Me are removed apart from this list.
_INVISIBLE_RANGES = [
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
    (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
    (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF),
    (0x2800, 0x2800),
]


def _invisible(c):
    o = ord(c)
    return (unicodedata.category(c) in ("Cf", "Mn", "Me")
            or any(a <= o <= z for a, z in _INVISIBLE_RANGES))


def _visible(s):
    """The text as a reader sees it, for checking only: NFKC, then every format character (Cf), mark (Mn, Me),
    default-ignorable character and blank letter removed (`_invisible`), every space-like character (category Z*, or
    \\s) one space, runs collapsed. A look-alike letter from another script is not handled (stated)."""
    s = unicodedata.normalize("NFKC", s)
    s = "".join(" " if (unicodedata.category(c).startswith("Z") or c.isspace()) else c
                for c in s if not _invisible(c))
    return re.sub(r"\s+", " ", s)


# Word edges at the start and end of each phrase (cold review of 94a4783, N-4: "signing\s+in" matched "designing in").
_VF_RE = re.compile(r"\bverification\s*failed\b", re.I)
_MISSING_RE = re.compile(r"\bmissing\s*:", re.I)
_TEN_RE = re.compile(r"\bten\s+inquiries\b", re.I)
_SIGNIN_RE = re.compile(r"\bsign(?:ing)?[\s\-]*(?:in|up)\b", re.I)


def pre(name, ok, detail=""):
    print(("   PRE-PASS  " if ok else "   PRE-FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        pre_failures.append(name)


def check(name, ok, detail="", could_not=False):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)
        if could_not:
            could_not_run.append(name)


def _no_llm(quote, source):
    return None


bot._try_repair_quote_llm = _no_llm


def flat(answer, cited, chunks):
    bot.answer_deadline.run_bounded = lambda f, label: dspy.Prediction(answer=answer, citations=cited, reasoning="")
    return bot.GroundedGillBot().forward(question="q", context_chunks=chunks, available_books="Numbers")


def structured(phrases, chunks):
    ans = NS(phrases=phrases, refusal=None, zone1_interpretation="", zone3_notes="", reasoning="")
    rg, rp = sa.generate, sa.to_payload
    os.environ["GILL_STRUCTURED_ANSWER"] = "1"
    sa.generate = lambda **kw: ans
    sa.to_payload = lambda a: {"phrases": [1]}
    try:
        return bot.GroundedGillBot().forward(question="q", context_chunks=chunks, available_books="Numbers")
    finally:
        sa.generate, sa.to_payload = rg, rp
        os.environ.pop("GILL_STRUCTURED_ANSWER", None)


def chunk(ref, sids_texts, cit="[Vol 1, p. 9]"):
    return {"verse_ref": ref, "citation": cit, "content": "x",
            "sentence_data": [{"sentence_id": s, "text": t} for s, t in sids_texts]}


# --- data -----------------------------------------------------------------------------------
T5 = "The camps on the east side went forward."
C5 = chunk("NUMBERS 10 5", [("NUMBERS_10_5_S01", T5)])
G_END = "The glory of the latter day is here spoken of."
C_END = chunk("NUMBERS 10 End", [("NUMBERS_10_End_S00", "And so ends the chapter."),
                                 ("NUMBERS_10_End_S01", G_END)])
F2_CITED = "[NUMBERS_11_5_S01]"

# --- real runs, made once (before any check) -------------------------------------------------
p_f2 = flat('Gill writes: "%s" %s' % (T5, F2_CITED), [F2_CITED], [C5])
p_f4_ctl = flat('Gill writes: "%s" [NUMBERS_10_5_S01]' % T5, ["[NUMBERS_10_5_S01]"], [C5])
p_f4 = {c: flat('Gill writes: "%s" %s' % (T5, c), [c], [C5]) for c in ["[NUMBERS_10_5_S1]", "[NUMBERS_10_05_S01]"]}
p_f5 = structured([NS(framing="Gill writes:", gill_quote=G_END, scripture_quote=None,
                      sentence_id="NUMBERS_10_End_S01")], [C_END])

GEN_LABEL = "GENESIS_1_?_S00"     # ingest.py's label rule applied to align_verses' "?" verse (copy, below)
G6 = "In the beginning God created."
C6 = chunk("GENESIS 1:?", [(GEN_LABEL, G6)])
p_f6 = structured([NS(framing="Gill writes:", gill_quote=G6, scripture_quote=None, sentence_id=GEN_LABEL)], [C6])

G7 = "He was bruised for our iniquities, as the apostle observes."
K7 = "the chastisement of our peace was upon him"
C7 = chunk("ISAIAH 53 5", [("ISAIAH_53_5_S00", G7), ("ISAIAH_53_5_S01", "Gill adds a second remark here.")])
C7b = chunk("ISAIAH 53 6", [("ISAIAH_53_6_S00", "All we like sheep have gone astray.")])
_kjv_saved = getattr(bot, "KJV_DATA", None)
bot.KJV_DATA = {"ISAIAH 53 5": "But he was wounded for our transgressions, " + K7 + "; and with his stripes we are healed."}
try:
    ph7 = [NS(framing="Gill writes:", gill_quote=G7, scripture_quote=None, sentence_id="ISAIAH_53_5_S00"),
           NS(framing="The text reads:", gill_quote=None, scripture_quote=K7, sentence_id="ISAIAH_53_5_S01")]
    p_f7 = structured(ph7, [C7, C7b])
    p_f7_ctl = structured(ph7[:1], [C7, C7b])
finally:
    bot.KJV_DATA = _kjv_saved

def module_pattern(src, name):
    """Compile the module-level `name = ...` in src by ast, after the module-level assignments its
    value names (main.py builds _SID_IN_ANSWER_RE from _SID_LABEL since F22). Returns (value, count);
    value is None unless name is assigned exactly once at module level. A comment or docstring that
    quotes a pattern is not an assignment, so it is never read."""
    assigns, counts = {}, {}
    for nd in ast.parse(src).body:
        if isinstance(nd, ast.Assign) and len(nd.targets) == 1 and isinstance(nd.targets[0], ast.Name):
            counts[nd.targets[0].id] = counts.get(nd.targets[0].id, 0) + 1
            assigns[nd.targets[0].id] = nd
    if counts.get(name) != 1:
        return None, counts.get(name, 0)
    ns, done = {"re": re}, set()

    def run(n):
        if n in done:
            return
        done.add(n)
        for sub in ast.walk(assigns[n].value):
            if isinstance(sub, ast.Name) and sub.id in assigns and sub.id != n:
                if counts[sub.id] != 1:
                    raise ValueError("%s is assigned %d times at module level" % (sub.id, counts[sub.id]))
                run(sub.id)
        exec(compile(ast.Module(body=[assigns[n]], type_ignores=[]), "<%s>" % n, "exec"), ns)

    run(name)
    return ns[name], 1


# --- PRECONDITIONS ---------------------------------------------------------------------------
print("PRECONDITIONS")
# module_pattern raises when a name it needs is missing, imported, or assigned more than once. That
# is a failed precondition (exit 2), never a traceback before the preconditions are reported.
try:
    SID_RE_MAIN, n_sid = module_pattern(MAIN_SRC, "_SID_IN_ANSWER_RE")
except Exception as e:  # noqa: BLE001 - any error here means the pattern could not be read
    SID_RE_MAIN, n_sid = None, "module_pattern raised %s: %s" % (type(e).__name__, e)
pre("main.py assigns _SID_IN_ANSWER_RE once at module level", n_sid == 1, n_sid)
pre("main.py _SID_IN_ANSWER_RE is a compiled pattern", isinstance(SID_RE_MAIN, re.Pattern),
    type(SID_RE_MAIN).__name__)
pre("main.py has `refused = len(answer_sids) == 0`", "refused = len(answer_sids) == 0" in MAIN_SRC)
# App.tsx's reasoning-panel regex is read by the page half (page F5), not here: requiring today's literal
# here made a correct fix on both sides exit 2 (cold review of d587196, I3).
# Read from bot.py's string constants (ast), never from raw text: a comment or docstring that quotes the old
# sentence is not code. (#30's own comment quotes it; a cold review showed a raw-text read refuses #30 once
# that comment is reflowed onto one line.)
def _bot_code_strings():
    tree = ast.parse((Path(HERE) / "bot.py").read_text(encoding="utf-8"))
    doc = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc]
# The shape is reported, never required: the F2 checks read bot's REAL answer, so any fix of the text (the
# #30 constant, another wording, main.py replacing it) is judged by what the visitor would be sent. A cold
# review of 7a28918 showed a required shape made every other bot-side fix exit 2.
_BOT_OLD = any("Verification Failed: Cited sources not found in context" in s for s in _bot_code_strings())
_BOT_NEW = hasattr(bot, "CITATION_CHECK_FAILED")
print("   INFO      bot.py shape: old literal in code=%s, bot.CITATION_CHECK_FAILED present=%s" % (_BOT_OLD, _BOT_NEW))
# F2: the run reached the citation-failure branch. Read by behaviour, not by its text: the absent label
# leaves no citation, where the control's present label leaves one.
pre("F2: the absent label [NUMBERS_11_5_S01] leaves no citation, the control's present label leaves one",
    p_f2.citations == [] and bool(p_f4_ctl.citations), (p_f2.citations, p_f4_ctl.citations))
pre("F2: bot's real answer for the absent label is a non-empty string", isinstance(p_f2.answer, str) and p_f2.answer.strip(),
    p_f2.answer)
# F4: control, the stored spelling verifies
pre("F4: control, the stored label [NUMBERS_10_5_S01] verifies a verbatim quote",
    p_f4_ctl.quote_failures == [] and "[NUMBERS_10_5_S01]" in p_f4_ctl.answer, p_f4_ctl.quote_failures)
# F5: the real answer carries the stored chapter-end label
pre("F5: bot's real answer carries [NUMBERS_10_End_S01]", "[NUMBERS_10_End_S01]" in (p_f5.answer or ""), p_f5.answer)
# F6: control, an ordinary label yields citations
_pc = structured([NS(framing="Gill writes:", gill_quote=T5, scripture_quote=None, sentence_id="NUMBERS_10_5_S01")], [C5])
pre("F6: control, an ordinary label yields a cited answer", bool(_pc.citations), _pc.answer)
def make_label(ref, i=0):  # COPY of ingest.py:342 + :394 label rule (not called from ingest)
    return "%s_S%02d" % (ref.replace(" ", "_").replace(":", "_"), i)


INGEST_SRC = (ROOT / "pipeline" / "scripts" / "ingest.py").read_text(encoding="utf-8")
pre("F6: ingest.py still builds the label as the COPY does (lines 342 and 394)",
    'safe_ref = verse_ref.replace(" ", "_").replace(":", "_")' in INGEST_SRC
    and '"sentence_id": f"{safe_ref}_S{i:02d}"' in INGEST_SRC
    and make_label("GENESIS 1:?") == GEN_LABEL)
# F7: control, a Gill quote alone verifies
pre("F7: control, a Gill quote alone verifies", p_f7_ctl.quote_failures == [], p_f7_ctl.quote_failures)
_SEARCH = [n for n in ast.parse(MAIN_SRC).body
           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "search"]
pre("main.py has exactly one top-level function named search (F2's main.py route is read inside it)",
    len(_SEARCH) == 1, len(_SEARCH))
# _visible removes one character of each invisible range, at its start and at its end (cold review of 94a4783, I-4);
# the page half's readable() is held to the same list by its first PRECONDITION test.
_SAMPLE_INVISIBLE = "".join(chr(a) + chr(z) for a, z in _INVISIBLE_RANGES) + "́⃝"
pre("_visible removes the start and the end of every invisible range, and an Mn and an Me mark",
    _visible("Veri" + _SAMPLE_INVISIBLE + "fication") == "Verification", repr(_visible("Veri" + _SAMPLE_INVISIBLE + "fication")))
pre("the connection detector sees a lookup and a connect", _NET_DETECTOR_OK,
    "recorded in the self-test: %s" % ([e for e, _ in _NET_SELFTEST] or "nothing"))
pre("no variable outside the allow-list holds a value (other than a .invalid URL)",
    not _ENV_BAD, "set (names only): %s" % ", ".join(_ENV_BAD))
pre("the kernel packet counters of this namespace can be read", _K_START is not None, "/proc/self/net/snmp, snmp6")
pre("no packet was sent or refused for want of a route during the register's imports",
    not _k_moved(_K_START, _net_counters()), "moved: %s" % ", ".join(_k_moved(_K_START, _net_counters())))
# The detector sees Python's own socket calls only. A C library's own socket (grpc's core, for example) or a child
# process is not seen by it, so the network itself must be off: the only interface is the loopback (unshare -rn).
# /proc/self/net/dev lists the interfaces of THIS process's network namespace (/sys/class/net shows the host's).
try:
    with open("/proc/self/net/dev", encoding="ascii") as _f:
        _IFACES = sorted(ln.split(":", 1)[0].strip() for ln in _f.read().splitlines()[2:] if ":" in ln)
except (OSError, ValueError) as _e:
    _IFACES = ["(unreadable: %s)" % type(_e).__name__]
pre("the network is off: the only network interface is lo (run under unshare -rn)", _IFACES == ["lo"],
    "interfaces: %s" % ", ".join(_IFACES))
pre("no connection was attempted by the register's imports", not _NET_ATTEMPTS,
    "; ".join("%s %s" % x for x in _NET_ATTEMPTS[:4]))
if pre_failures:
    print("PRECONDITION FAILED: %s. Exit 2; no fault check can be read." % ", ".join(pre_failures))
    sys.exit(2)
print("preconditions: all passed\n")

# main.py:1260 is the one place the API touches the failure sentence. If a fix makes that block
# replace `answer`, the visitor no longer gets bot's sentence, whatever bot returns.
# Scoped to the `search` handler: an `if "Verification Failed" in answer:` anywhere else in main.py does
# not change what search sends (cold review of 7a28918, N6).


# The block is RUN, not read: every `if` in `search` whose test holds "Verification Failed" is executed, in
# source order, with `answer` set to bot's real answer, and the answer it leaves is what the visitor gets.
# A shape read was fooled both ways (cold reviews of d587196, I7, and a2ff9a1, I-6 and N-1): `answer = answer`,
# an alias, or `if False:` passed; a tuple target or a fix built from `answer` (a split) failed.
# Names the block reads that are not set in it: main.py's top-level literal constants, plain or annotated, are
# supplied, and so are the literal constants of the backend modules main.py imports (`from . import m` gives
# `m.NAME`; `from .m import NAME` gives `NAME`), read with ast, never imported (cold review of 7a671bf, I-3).
# A backend module that imports only the standard library is imported for real, so `answer_failure.user_text(k)`
# runs (cold review of a81dc2e, N-3). A name main.py binds again later (declared `global` in a function, or bound
# twice at top level: `bot = None`, set in lifespan) is not a constant and is not supplied (N-2).
# `re` and `json` are real; any other name is a stand-in. Its attributes, items and calls return stand-ins, and
# writing to it does nothing, but it FAILS CLOSED: using it as a value (truth, iteration, length, `in`, `==`,
# hashing) stops the block, and the check fails naming it. An unknown name can therefore never decide the text
# (cold review of a81dc2e, I-1: a stand-in iterated as empty and dropped the sentence). The stop is not an
# Exception, so the block's own `except Exception:` cannot swallow it; the same holds for the 5 s limit.
# The block runs only if the `if`s around it in `search` would let it: their tests are evaluated in the same
# namespace; a block under an `except` handler does not run on the normal path; inside a loop, a nested function
# or a `match`, the block cannot be judged and the check fails (I-2: `if False:` around it passed).
# The block runs in ONE namespace, so a comprehension, generator or lambda in it sees the same names.
# Stated limits: an identity test on a stand-in (`x is None`) sees an object that is not None; a decision taken
# on a stand-in's printed form (its length) is not seen; a fix that tests runtime state (`if bot.ready:`) or
# builds the text from a helper this file cannot run fails the check naming it; a failure block is found by the
# literal "Verification Failed" in its test (cold review of 7a671bf, N-1: a test that builds that text is not
# found).
# Cold review of d27c29c: a name main.py binds inside a top-level `if`/`try`/`for`/`while`/`with`/`match`, or more than
# once, is not supplied (I-3). What `search` gives SearchResponse after the block must be the bare name `answer`
# (I-2); a different variable, an expression, or no return SearchResponse after the block fails F2. Stated limits:
# a write to `answer` BEFORE the block is not run: F2 starts from the bot's answer, so a correct fix placed before
# the block reads as a fault (N-3); a failure block that cannot be run here, or judged, still prints FAIL with its
# reason and ends the run with exit 2 (N-5); a look-alike letter from another script is not read as the phrase.
# Cold review of 94a4783, I-1: the block and the guard tests run in a FORKED CHILD (`_in_child`), never in this process,
# so a block that ends the process (`raise SystemExit(0)`, `exit()`, `__import__("os")._exit(0)`) cannot end the register
# with a verdict. Inside the child, BaseException (SystemExit, KeyboardInterrupt) is a "could not run" result; `exit`,
# `quit` and `__import__` are, in the block's own builtins COPY, the stand-in stop (an import inside the block cannot
# run here). A child that ends without a complete result is "could not run" too, naming how it ended.
import builtins as _builtins
import json as _json
import select as _select
import signal as _signal
import time as _time
import resource as _resource


def _module_bindings(tree):
    """(how often each name is bound at module level, names bound other than by a direct top-level statement).
    Module level is everything outside function, lambda and class bodies, so a name bound inside a top-level
    `if`/`try`/`for`/`while`/`with`/`match` counts, as do all binding forms: assignment targets (tuples too), an
    annotated assignment with a value, `+=`, `for` targets, `with ... as`, `except ... as`, walrus, import aliases,
    match captures, `del`, and a def or class name (cold review of d27c29c, I-3). A walrus in a parameter, return
    or module-level annotation binds too (round 16, cold review of b530b70, AM-1)."""
    count, nested = {}, set()

    def add(name, direct):
        count[name] = count.get(name, 0) + 1
        if not direct:
            nested.add(name)

    def walk(n, direct=False):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(n.name, direct)
            for d in n.decorator_list:
                walk(d)
            if isinstance(n, ast.ClassDef):
                for d in n.bases + [k.value for k in n.keywords]:
                    walk(d)
            else:
                for d in n.args.defaults + [x for x in n.args.kw_defaults if x is not None]:
                    walk(d)
                # round 16 (cold review of b530b70, AM-1): annotations run when the def does, so a walrus in one
                # binds a module-level name, as in `_module_scope` (round 15, AJ-4)
                a = n.args
                for x in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg]:
                    if x is not None and x.annotation is not None:
                        walk(x.annotation)
                if n.returns is not None:
                    walk(n.returns)
            return
        if isinstance(n, ast.Lambda):
            for d in n.args.defaults + [x for x in n.args.kw_defaults if x is not None]:
                walk(d)
            return
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for x in ast.walk(n):  # its own targets are local; a walrus in it binds in the module
                if isinstance(x, ast.NamedExpr) and isinstance(x.target, ast.Name):
                    add(x.target.id, False)
            return
        if isinstance(n, ast.Name):
            if isinstance(n.ctx, (ast.Store, ast.Del)):
                add(n.id, direct)
            return
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                if a.name != "*":
                    add(a.asname or a.name.split(".")[0], direct)
            return
        if isinstance(n, ast.ExceptHandler) and n.name:
            add(n.name, False)
        if isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name:
            add(n.name, False)
        if isinstance(n, ast.MatchMapping) and n.rest:
            add(n.rest, False)
        if direct and isinstance(n, ast.Assign):
            for t in n.targets:
                walk(t, True)
            walk(n.value)
        elif direct and isinstance(n, ast.AugAssign):
            walk(n.target, True)
            walk(n.value)
        elif direct and isinstance(n, ast.AnnAssign):
            if n.value is not None:  # an annotation alone binds nothing
                walk(n.target, True)
                walk(n.value)
            walk(n.annotation)   # round 16, AM-1: a walrus in a module-level annotation binds
        else:
            for c in ast.iter_child_nodes(n):
                walk(c)

    for s in tree.body:
        walk(s, direct=isinstance(s, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Import, ast.ImportFrom,
                                      ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
    return count, nested


def _rebound(tree):
    """Top-level names that are not constants: declared `global` in a function, bound more than once at module
    level, or bound anywhere other than by a direct top-level statement (inside a top-level `if`, `try`, `for` ...).
    Only a name bound exactly once, by a direct top-level statement, is supplied. An import binds its name too, so a
    name imported and then reassigned is not the imported value (cold reviews of 3803d8e, N-1, and d27c29c, I-3)."""
    count, nested = _module_bindings(tree)
    again = {x for x, c in count.items() if c > 1} | nested
    for n in ast.walk(tree):
        if isinstance(n, ast.Global):
            again.update(n.names)
    return again


def _literals(src):
    out = {}
    tree = ast.parse(src)
    skip = _rebound(tree)
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            target, value = n.targets[0].id, n.value
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            target, value = n.target.id, n.value
        else:
            continue
        if target in skip:
            continue
        try:
            out[target] = ast.literal_eval(value)
        except Exception:
            pass
    return out


_OPAQUE_TEXT = "<opaque stand-in>"


class _StandInUsed(BaseException):
    """A stand-in was used as a value. BaseException: a block's own `except Exception:` must not swallow it."""


class _Opaque:
    def __init__(self, name="?"):
        object.__setattr__(self, "_name", name)

    def __getattr__(self, k):
        return _Opaque("%s.%s" % (self._name, k))

    def __setattr__(self, k, v):
        pass

    def __getitem__(self, k):
        return _Opaque("%s[...]" % self._name)

    def __setitem__(self, k, v):
        pass

    def __call__(self, *a, **k):
        return _Opaque("%s(...)" % self._name)

    def _used(self, *a, **k):
        raise _StandInUsed("a stand-in for %s (this file cannot know its value) was used as a value" % self._name)

    __bool__ = __iter__ = __len__ = __contains__ = __hash__ = __eq__ = __ne__ = _used
    __lt__ = __le__ = __gt__ = __ge__ = __index__ = __int__ = __float__ = _used
    # Arithmetic, `with` and `await` on a stand-in stop too: `"text" + stand_in` would otherwise raise a plain
    # TypeError that the block's own `except Exception:` can swallow (cold review of 3803d8e, I-3).
    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __mod__ = __rmod__ = _used
    __truediv__ = __rtruediv__ = __floordiv__ = __rfloordiv__ = __neg__ = __pos__ = __invert__ = _used
    __and__ = __rand__ = __or__ = __ror__ = __xor__ = __rxor__ = __enter__ = __exit__ = _used
    __aenter__ = __aexit__ = __await__ = __aiter__ = __next__ = __complex__ = __round__ = _used

    @property
    def __class__(self):  # isinstance(stand_in, str) asks for this: it may not decide (I-3)
        self._used()

    def __repr__(self):
        return _OPAQUE_TEXT


class _Module:
    """A backend module main.py imports: its literal constants, and a stand-in for anything else."""

    def __init__(self, lits):
        self.__dict__.update(lits)

    def __getattr__(self, k):
        return _Opaque(k)


class _BlockTimeout(BaseException):
    pass


def _alarm(signum, frame):
    raise _BlockTimeout("main.py's block ran past 5 s")


def _pure_module(path, name):
    """The module itself when it imports only the standard library (and nothing relative); else None."""
    import importlib.util
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and (n.level or (n.module or "").split(".")[0] not in sys.stdlib_module_names):
            return None
        if isinstance(n, ast.Import) and any(a.name.split(".")[0] not in sys.stdlib_module_names for a in n.names):
            return None
    spec = importlib.util.spec_from_file_location("_register_real_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    # Run under the same 5 s timer as the block. An Exception falls back to the module's literals. Anything else
    # (SystemExit, a timeout) would end or hang this file with a code that reads as a verdict, so it exits 2
    # (cold review of 3803d8e, I-4: `raise SystemExit(0)` in a sibling made the register exit 0).
    old = _signal.signal(_signal.SIGALRM, _alarm)
    _signal.setitimer(_signal.ITIMER_REAL, 5)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        return None
    except BaseException as e:
        print("REGISTER CANNOT RUN: importing %s raised %s: %s; exit 2" % (path.name, type(e).__name__, e))
        sys.stdout.flush()
        os._exit(2)
    finally:
        _signal.setitimer(_signal.ITIMER_REAL, 0)
        _signal.signal(_signal.SIGALRM, old)
    return mod


_MAIN_LITERALS = _literals(MAIN_SRC)
_MAIN_REBOUND = _rebound(ast.parse(MAIN_SRC))
for _n in ast.parse(MAIN_SRC).body:
    if isinstance(_n, ast.ImportFrom) and _n.level == 1:
        for _a in _n.names:
            _mod = _n.module or _a.name
            _p = Path(HERE) / (_mod.replace(".", "/") + ".py")
            if not _p.exists() or (_a.asname or _a.name) in _MAIN_REBOUND:
                continue
            _real = _pure_module(_p, _mod.replace(".", "_"))
            _lits = vars(_real) if _real is not None else _literals(_p.read_text(encoding="utf-8"))
            if _n.module is None:  # from . import m
                _MAIN_LITERALS.setdefault(_a.asname or _a.name, _real if _real is not None else _Module(_lits))
            elif _a.name in _lits:  # from .m import NAME
                _MAIN_LITERALS.setdefault(_a.asname or _a.name, _lits[_a.name])


def _failure_blocks():
    found = [n for n in ast.walk(_SEARCH[0]) if isinstance(n, ast.If)
             and any(isinstance(c, ast.Constant) and isinstance(c.value, str) and "Verification Failed" in c.value
                     for c in ast.walk(n.test))]
    inner = {id(x) for n in found for x in ast.walk(n) if x is not n}
    return sorted((n for n in found if id(n) not in inner), key=lambda n: n.lineno)


_SEARCH_PARENT = {c: n for n in ast.walk(_SEARCH[0]) for c in ast.iter_child_nodes(n)}
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp,
           ast.GeneratorExp)


def _own_nodes(fn):
    """The nodes of fn's own scope (nested functions, classes and comprehensions left out)."""
    todo = list(ast.iter_child_nodes(fn))
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, _SCOPES):
            todo.extend(ast.iter_child_nodes(n))


def _bound_by(n):
    if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
        return [n.id]
    if isinstance(n, (ast.Import, ast.ImportFrom)):
        return [a.asname or a.name.split(".")[0] for a in n.names]
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [n.name]
    if isinstance(n, ast.ExceptHandler) and n.name:
        return [n.name]
    return []


# A name `search` binds anywhere is its local everywhere in it: main.py's top-level value of that name is not what
# the block reads (cold review of 3803d8e, N-1: a local `STRICT_FIX = False` shadowing a top-level True).
_SEARCH_ARGS = _SEARCH[0].args
_SEARCH_GLOBAL = {x for n in _own_nodes(_SEARCH[0]) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}
_SEARCH_LOCALS = ({a.arg for a in _SEARCH_ARGS.posonlyargs + _SEARCH_ARGS.args + _SEARCH_ARGS.kwonlyargs}
                  | {x for n in _own_nodes(_SEARCH[0]) for x in _bound_by(n)}) - _SEARCH_GLOBAL - {"answer"}


def _later_writes(blocks):
    """Lines in `search`, outside the failure blocks and after the first, that write `answer` again: this file runs
    only the blocks, so a write after them is not judged (cold review of 3803d8e, I-2)."""
    if not blocks:
        return []
    inside = {id(x) for b in blocks for x in ast.walk(b)}
    return sorted(n.lineno for n in _own_nodes(_SEARCH[0])
                  if "answer" in _bound_by(n) and id(n) not in inside and n.lineno > blocks[0].lineno)


class _HandlerRan(BaseException):
    pass


def _no_swallow(blk):
    """A copy of blk in which every `except` re-raises at once: an error caught inside the block in this run means
    its outcome turned on something this file stands in for (cold review of 3803d8e, I-3: a bare `except:` swallowed
    the stop)."""
    import copy
    blk = copy.deepcopy(blk)
    for h in ast.walk(blk):
        if isinstance(h, ast.ExceptHandler):
            stop = ast.Raise(exc=ast.Call(func=ast.Name(id="_HandlerRan", ctx=ast.Load()),
                                          args=[ast.Constant(value="an except at line %d caught an error" % h.lineno)],
                                          keywords=[]), cause=None)
            h.body = [ast.copy_location(stop, h)] + h.body
    return ast.fix_missing_locations(blk)


def _guards(blk):
    """The `if`s around blk inside `search`, outermost first, as (test, must_be_true); or a reason it cannot be
    judged; or "skip" when it does not run on the normal path."""
    out, child, n = [], blk, _SEARCH_PARENT.get(blk)
    while n is not None and n is not _SEARCH[0]:
        if isinstance(n, ast.If):
            out.append((n.test, child in n.body))
        elif isinstance(n, ast.ExceptHandler):
            return "skip"
        elif not isinstance(n, (ast.Try, ast.With, ast.AsyncWith) + ((ast.TryStar,) if hasattr(ast, "TryStar") else ())):
            return "the block sits inside a %s at line %d" % (type(n).__name__, n.lineno)
        child, n = n, _SEARCH_PARENT.get(n)
    return list(reversed(out))


def _fill(g, node):
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and n.id not in g and not hasattr(_builtins, n.id):
            g[n.id] = _Opaque(n.id)


def _response_problem(blocks):
    """What `search` hands SearchResponse as the answer, after the first failure block: each `return
    SearchResponse(...)` after it must give exactly the bare name `answer`, the variable the block fixes (cold review
    of d27c29c, I-2: `answer=_raw_answer`, a copy made before the block, sent the old sentence). Returns
    (problem or None, could_not).

    Cold review of 94a4783, I-5: EVERY `return` in `search`'s own body after the block is read, not only the ones that
    look like `return SearchResponse(`. Each must be exactly `return SearchResponse(<args>)`, no `*` or `**` argument,
    no method chained on it, the answer given as `answer=` or as the first positional argument. The bare name `answer`
    is clean; any other answer expression is a judged fault (could_not False, today's message); any other return (a
    variable, `.model_copy(...)`, `**kwargs`, a bare `return`, another call), or no return after the block, is
    could-not-judge (could_not True): a clean return beside such a return is no longer enough. If one return is
    judged a fault and another cannot be read, the result is could-not (the register is not sure what is sent)."""
    if not blocks:
        return None, False
    end = blocks[0].end_lineno
    rets = sorted((n for n in _own_nodes(_SEARCH[0]) if isinstance(n, ast.Return) and n.lineno > end),
                  key=lambda n: n.lineno)
    if not rets:
        return "main.py has no return after the block (line %d); this file cannot tell what answer it sends" % end, True
    fault = None
    for r in rets:
        arg = _response_answer_arg(r.value)
        if arg is None:
            return "main.py returns %s at line %d; this file cannot tell what answer it sends" % (
                ast.unparse(r.value)[:120] if r.value is not None else "nothing", r.lineno), True
        if fault is None and not (isinstance(arg, ast.Name) and arg.id == "answer"):
            fault = "main.py sends %s at line %d, not the answer the block fixes" % (ast.unparse(arg), r.lineno)
    return fault, False


def _response_answer_arg(v):
    """The answer argument of `v` when v is exactly `SearchResponse(...)` (a Name, or an attribute of plain names),
    with no `*` or `**` argument and an answer given; None for anything else (cold review of 94a4783, I-5)."""
    if not isinstance(v, ast.Call) or any(isinstance(a, ast.Starred) for a in v.args) or any(k.arg is None for k in v.keywords):
        return None
    f = v.func
    if isinstance(f, ast.Attribute):
        base = f.value
        while isinstance(base, ast.Attribute):
            base = base.value
        if f.attr != "SearchResponse" or not isinstance(base, ast.Name):
            return None
    elif not (isinstance(f, ast.Name) and f.id == "SearchResponse"):
        return None
    kw = [k.value for k in v.keywords if k.arg == "answer"]
    return kw[0] if kw else v.args[0] if v.args else None


def _block_builtins():
    """A COPY of the builtins for main.py's block in which `exit`, `quit` and `__import__` raise the stand-in stop (an
    import inside the block cannot run here). The real builtins module is not touched (cold review of 94a4783, I-1)."""
    def stop(what):
        def f(*a, **k):
            raise _StandInUsed("%s in main.py's block cannot run here (this file stands in for it)" % what)
        return f

    b = dict(vars(_builtins))
    b["exit"], b["quit"], b["__import__"] = stop("exit()"), stop("quit()"), stop("an import")
    # Cold review of e83469d, I-3: no file access, no code from text, no namespace reach, no debugger or prompt.
    for name in ("open", "compile", "exec", "eval", "globals", "vars", "breakpoint", "input", "setattr"):
        b[name] = stop(name + "()")
    return b


def _in_child(work):
    """Run work() in a forked child and return (its JSON-able result, None), or (None, why it could not run). The child
    writes ONE JSON result to a pipe and ends with os._exit(0); anything that ends it otherwise (SystemExit, os._exit,
    a signal, a crash, a timeout, a result that does not parse) is "could not run", named by how it ended (exit status
    or signal), never by what it printed. The parent waits 10 s (the block's own timer is 5 s), then kills the child
    (cold review of 94a4783, I-1)."""
    sys.stdout.flush()
    sys.stderr.flush()
    # Cold review of e83469d, I-3: the parent's nonce lives in this local only (never a module global); the child
    # writes it back, and the parent accepts exactly one JSON object holding it. The child moves the pipe's write end
    # to a random fd before the block runs, keeps the number in a local, and ends with status 3 if the pipe's inode
    # changed during the block or its own write fails. Round 12 (cold review of a9b43cd, I-1): the fd is below the
    # open-file soft limit (200..999 when 64 or more of those are below it, else 3..limit-1); a number that is open or
    # that dup2 refuses is skipped, up to 200 tries; none free ends the child with status 4, named by the parent.
    nonce = os.urandom(16).hex()
    soft = _resource.getrlimit(_resource.RLIMIT_NOFILE)[0]
    fd_hi = 1000 if soft == _resource.RLIM_INFINITY or soft > 1000 else soft
    fd_lo = 200 if fd_hi - 200 >= 64 else 3
    rfd, wfd = os.pipe()
    pid = os.fork()
    if pid == 0:
        code = 3
        try:
            os.close(rfd)
            spare = os.dup(wfd)
            out_fd = None
            for _try in range(200 if fd_hi > fd_lo else 0):
                cand = fd_lo + int.from_bytes(os.urandom(2), "big") % (fd_hi - fd_lo)
                try:
                    os.fstat(cand)      # open already: try another
                    continue
                except OSError:
                    pass
                try:
                    os.dup2(spare, cand)
                except OSError:
                    continue
                out_fd = cand
                break
            if out_fd is None:
                os._exit(4)             # no free fd below the open-file limit: the parent names it
            os.close(spare)
            os.close(wfd)
            ino = os.fstat(out_fd).st_ino
            try:
                msg = {"done": True, "nonce": nonce, "ok": True, "value": work()}
            except BaseException as e:  # SystemExit and KeyboardInterrupt too: they are a result, not an exit
                msg = {"done": True, "nonce": nonce, "ok": False, "reason": "%s: %s" % (type(e).__name__, e)}
            if os.fstat(out_fd).st_ino == ino:
                data = _json.dumps(msg).encode("utf-8")
                while data:
                    data = data[os.write(out_fd, data):]
                code = 0
        except BaseException:
            code = 3    # a failed result write is never swallowed into a pass
        finally:
            os._exit(code)
    os.close(wfd)
    buf, deadline, overran = b"", _time.monotonic() + 10, False
    while True:
        left = deadline - _time.monotonic()
        if left <= 0:
            overran = True
            break
        if not _select.select([rfd], [], [], left)[0]:
            continue
        chunk = os.read(rfd, 65536)
        if not chunk:
            break
        buf += chunk
    os.close(rfd)
    if overran:
        os.kill(pid, _signal.SIGKILL)
    status = os.waitpid(pid, 0)[1]
    if os.WIFSIGNALED(status):
        how = "was ended by signal %s%s" % (_signal.Signals(os.WTERMSIG(status)).name, " after it overran 10 s" if overran else "")
    elif os.WIFEXITED(status):
        how = "exited with status %d" % os.WEXITSTATUS(status)
    else:
        how = "ended in a way this file cannot name"
    if how == "exited with status 4":
        return None, ("the child process that runs main.py's block found no free file descriptor in %d..%d below the "
                      "open-file soft limit (%s), so it could not move its result pipe; raise `ulimit -n`"
                      % (fd_lo, fd_hi - 1, "unlimited" if soft == _resource.RLIM_INFINITY else soft))
    try:  # exactly ONE JSON object and nothing else on the pipe (two objects, or text round one, do not parse)
        text = buf.decode("utf-8")
        msg, end = _json.JSONDecoder().raw_decode(text)
        if end != len(text):
            msg = None
    except Exception:
        msg = None
    if not (isinstance(msg, dict) and msg.get("done") is True and "ok" in msg and msg.get("nonce") == nonce) \
            or overran or how != "exited with status 0":
        return None, "the child process that runs main.py's block %s without a complete result" % how
    if not msg["ok"]:
        return None, str(msg.get("reason"))
    return msg.get("value"), None


def _main_block_answer(sent):
    """What main.py's failure block(s) leave in `answer` when bot sends `sent`: (answer, problem or None, could_not).
    could_not is True when the problem is that this file could not run or judge the block (exit 2), False when it
    judged a fault (exit 1)."""
    g = {"__builtins__": _block_builtins(), "re": re, "json": _json, "_HandlerRan": _HandlerRan}
    g.update(_MAIN_LITERALS)
    for x in _SEARCH_LOCALS:
        g.pop(x, None)
    g["answer"] = sent
    blocks = _failure_blocks()
    wrong, wrong_could_not = _response_problem(blocks)
    if wrong:
        return None, wrong, wrong_could_not
    later = _later_writes(blocks)
    if later:
        return None, ("main.py writes answer again at line(s) %s, after its failure block; this file runs only the "
                      "block, so what is sent cannot be judged here" % later), True
    plan = []
    for blk in blocks:
        guards = _guards(blk)
        if guards == "skip":
            continue
        if isinstance(guards, str):
            return None, "main.py's block at line %d cannot be judged here: %s" % (blk.lineno, guards), True
        plan.append((blk, guards))

    def work():  # runs in the forked child only (cold review of 94a4783, I-1): the guard tests and the block
        old = _signal.signal(_signal.SIGALRM, _alarm)
        for blk, guards in plan:
            _signal.setitimer(_signal.ITIMER_REAL, 5)
            try:  # compile inside: an `await` in the block cannot compile outside its async def
                runs = True
                for test, must in guards:
                    _fill(g, test)
                    if bool(eval(compile(ast.Expression(body=test), "main.py", "eval"), g)) != must:
                        runs = False
                        break
                if runs:
                    _fill(g, blk)
                    code = compile(ast.fix_missing_locations(ast.Module(body=[_no_swallow(blk)], type_ignores=[])),
                                   "main.py", "exec")
                    exec(code, g)
            except BaseException as e:  # the block cannot run here: say so, never pass on it (SystemExit too)
                if isinstance(e, SyntaxError) and "'return' outside function" in str(e):   # cold review of e83469d, N-1
                    return [None, "main.py's failure block holds a `return`; this file runs the block as module code "
                                  "and cannot judge it (block at line %d)" % blk.lineno]
                return [None, "main.py's block at line %d could not run here: %s: %s" % (blk.lineno, type(e).__name__, e)]
            finally:
                _signal.setitimer(_signal.ITIMER_REAL, 0)
        _signal.signal(_signal.SIGALRM, old)
        out = g.get("answer")
        if type(out) is not str:  # not isinstance: a stand-in stops on that
            return [None, "main.py's block sets answer from something this file cannot run: %r" % (out,)]
        if _OPAQUE_TEXT in out:
            return [None, "main.py's block builds answer from something this file cannot run (a stand-in reached the text)"]
        return [out, None]

    got, why = _in_child(work)
    if why:
        return None, "main.py's block could not run here: %s" % why, True
    if got[1]:
        return None, got[1], True
    return got[0], None, False


MAIN_SENT, MAIN_PROBLEM, MAIN_COULD_NOT = _main_block_answer(p_f2.answer)

# ==============================================================================================
# F2 (backend half)
# VISITOR SEES: the answer card reads "Verification Failed: Cited sources not found in context.
#   Missing: ['']" under "⚠️ Unverified".
# Source: bot.py ~1323 (the replacement answer); main.py ~1260 only sets verified=False and sends
# the text on. Page half: frontend/test/answerPathFaults.test.mjs F2.
# ONE FAULT, EITHER SIDE: these judge the text main.py sends, which is bot's real answer after main.py's
# failure block has run on it (above). They pass if bot stops writing the sentence OR main.py's block
# replaces it. The page half renders a plain-text replacement and defers any other to this half.
# On the 0.4.0 stack: fixed by #30 (62a0b5e); the visitor sees CITATION_CHECK_FAILED's text under '⚠️ Unverified'.
# ==============================================================================================
_F2_READ = ("%r (bot's real answer after main.py's `if \"Verification Failed\"` block(s); a change elsewhere in "
            "search is not read here)" % MAIN_SENT)
# The phrases are looked for in the text as a reader sees it (`_visible`, `_VF_RE`, `_MISSING_RE`; cold review of
# d27c29c, I-1).
check("F2: the answer sent to a visitor carries no 'Verification Failed'",
      MAIN_SENT is not None and not _VF_RE.search(_visible(MAIN_SENT)), MAIN_PROBLEM or _F2_READ, MAIN_COULD_NOT)
check("F2: the answer sent to a visitor carries no 'Missing:'",
      MAIN_SENT is not None and not _MISSING_RE.search(_visible(MAIN_SENT)), MAIN_PROBLEM or _F2_READ, MAIN_COULD_NOT)
if MAIN_SENT is not None and MAIN_SENT != p_f2.answer:
    print("   NOTE  main.py's failure block changes the answer bot sends")
if p_f2.answer == getattr(bot, "CITATION_CHECK_FAILED", None):
    print("   NOTE  F2 is fixed on this tree by #30 (62a0b5e): bot answers CITATION_CHECK_FAILED")

# ==============================================================================================
# F4
# VISITOR SEES: a correct verbatim quote shows "⚠️ Unverified", and its citation marker renders
# as nothing.
# Source: bot.py citation-matching rule 2 (zero-padding tolerance) accepts the label, but the quote
# check cannot find it. NOTE: test_chapter_end_labels.py's ZERO-PAD arm pins today's behaviour as
# unchanged; a fix will have to revisit that arm.
# ==============================================================================================
for cited, p in p_f4.items():
    check("F4: padded label %s: Gill's verbatim quote verifies (quote_failures == [])" % cited,
          p.quote_failures == [], p.quote_failures)
    check("F4: padded label %s: the answer carries the stored label [NUMBERS_10_5_S01]" % cited,
          "[NUMBERS_10_5_S01]" in p.answer, p.answer)

# ==============================================================================================
# F5
# VISITOR SEES: a verified answer citing only a chapter-end label is marked refused. The "What the
# system reviewed" panel can appear under a good answer, and the trace records retrieval_success=0.
# Source: main.py _SID_IN_ANSWER_RE, near the top of the file (upper case only when this fault was
# found; mixed case since the F5 fix; groups and ranges since F22), and in main.py the
# `refused = len(answer_sids) == 0` line and the partial_match_sids read from the reasoning. The
# same regex is on the page in App.tsx. Line numbers are left out: they differ before and after F22.
# Since F22, findall returns the text of each bracket ("A_S01, A_S02"), which main.py expands with
# _labels_in_brackets. The checks below use only one label per bracket, where the bracket text is
# the label, so findall serves as the label list here. It would not with a group or a range.
# COPY: main.py cannot be imported here (fastapi is not in this venv), so the regex is read from
# main.py by ast (module_pattern) and exec'd; `refused = len(answer_sids) == 0` is mirrored from
# main.py.
# ==============================================================================================
SID_RE = SID_RE_MAIN
answer_sids = SID_RE.findall(p_f5.answer or "")
refused = len(answer_sids) == 0
check("F5: answer_sids found in the real chapter-end answer is non-empty (not flagged refused)",
      bool(answer_sids), "answer_sids=%r refused=%r answer=%r" % (answer_sids, refused, p_f5.answer))
valid = {"NUMBERS_10_End_S01"}
reasoning = "The model considered [NUMBERS_10_End_S01] and [NUMBERS_10_End_S00]."
found = {s for s in SID_RE.findall(reasoning) if s in valid}
check("F5: the reasoning partial match finds the stored-spelling label", bool(found), found)

# ==============================================================================================
# F6
# VISITOR SEES: if any stored label holds "?", the quote shows with the raw label text
# (e.g. GENESIS_1_?_S00) and no citation.
# REACH (lane data census, 2026-12-24): vol.1 88 and vol.7 27 file pages make at least one "?" ref.
# Source: align_verses.py extract_verses_regex wrote "?" for an unknown chapter or verse; ingest.py ~342
# swaps only space and colon, so the label keeps the "?".
# COPY: make_label mirrors ingest's label rule; it does not call ingest.
# FIXED AT THE SOURCE (ruling 24c, taken without Chris; the F6 fix PR): align_verses never writes "?".
# One check on that rule: extract_verses_regex, read from the source with ast (never imported: it imports
# baml_client and loads .env), is run on the fault's cases, and every label made from its refs must hold
# no "?" and be accepted by bot._ANY_CITE_RE. page_name is passed only where the method takes it, so the
# check runs on the base too (where it fails). A raise is a FAIL with the error, never an abort.
# ==============================================================================================
def _f6_refs():
    src = (ROOT / "pipeline" / "scripts" / "align_verses.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "VerseAligner"]
    if len(cls) != 1:
        raise RuntimeError("VerseAligner found %d times" % len(cls))
    import logging as _logging, textwrap as _textwrap, typing as _typing, inspect as _inspect
    ns = {"re": re, "logging": _logging, "Dict": _typing.Dict, "List": _typing.List,
          "Optional": _typing.Optional, "Any": _typing.Any}
    stub = NS()
    got = []
    for node in cls[0].body:
        if isinstance(node, ast.FunctionDef) and node.name in ("extract_verses_regex", "_create_verse_chunk"):
            seg = ast.get_source_segment(src, node)
            first, _, rest = seg.partition("\n")
            exec(compile(_textwrap.dedent(" " * node.col_offset + first + "\n" + rest), "<%s>" % node.name, "exec"), ns)
            setattr(stub, node.name, ns[node.name].__get__(stub))
            got.append(node.name)
        if (isinstance(node, ast.FunctionDef) and node.name == "__init__"):
            pats = [l for l in ast.get_source_segment(src, node).splitlines()
                    if l.strip().startswith("self.verse_pattern = re.compile(")]
            if len(pats) != 1:
                raise RuntimeError("verse_pattern line found %d times" % len(pats))
            stub.verse_pattern = eval(pats[0].split("self.verse_pattern = ", 1)[1], {"re": re})
    if "extract_verses_regex" not in got:
        raise RuntimeError("extract_verses_regex not found")
    # Since F29 the method calls module-level helpers of align_verses.py. Follow the names it uses,
    # transitively, and exec the top-level defs and single-Name assigns that bind them, in source order.
    # A needed name bound at top level any other way (import, class, tuple/aug/ann assign, for, with), or
    # twice, is a RuntimeError (a FAIL with this message), never a silent skip.
    ns.update({"Tuple": _typing.Tuple, "os": os, "Path": Path, "__file__": str(ROOT / "pipeline" / "scripts" / "align_verses.py")})

    def _free(nd):
        loads, bound = set(), set()
        for sub in ast.walk(nd):
            if isinstance(sub, ast.Name):
                (loads if isinstance(sub.ctx, ast.Load) else bound).add(sub.id)
            elif isinstance(sub, ast.arg):
                bound.add(sub.arg)
            elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                bound.add(sub.name)
            elif isinstance(sub, ast.ExceptHandler) and sub.name:
                bound.add(sub.name)
            elif isinstance(sub, (ast.Import, ast.ImportFrom)):
                bound.update((a.asname or a.name).split(".")[0] for a in sub.names)
        return loads - bound

    binds = {}
    for top in tree.body:
        if isinstance(top, ast.FunctionDef):
            binds.setdefault(top.name, []).append(("def", top))
        elif isinstance(top, ast.Assign) and len(top.targets) == 1 and isinstance(top.targets[0], ast.Name):
            binds.setdefault(top.targets[0].id, []).append(("assign", top))
        else:
            stack = [top]
            while stack:
                sub = stack.pop()
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                    binds.setdefault(sub.id, []).append(("other", top))
                elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    binds.setdefault(sub.name, []).append(("other", top))
                    continue
                elif isinstance(sub, (ast.Import, ast.ImportFrom)):
                    for a in sub.names:
                        binds.setdefault((a.asname or a.name).split(".")[0], []).append(("other", top))
                stack.extend(ast.iter_child_nodes(sub))
    needed, todo = set(), [n for n in cls[0].body if isinstance(n, ast.FunctionDef) and n.name in got]
    while todo:
        for nm in sorted(_free(todo.pop())):
            if nm in ns or nm in needed or nm not in binds:
                continue
            kinds = binds[nm]
            if len(kinds) != 1 or kinds[0][0] not in ("def", "assign"):
                raise RuntimeError(
                    "align_verses.py: the methods use the module-level name %r, bound at top level %d time(s) as %s; "
                    "only a single def or a single Name assignment can be pulled in" % (
                        nm, len(kinds), sorted(set(k for k, _ in kinds))))
            needed.add(nm)
            todo.append(kinds[0][1])
    for top in tree.body:
        if any(top is b[1] for nm in needed for b in binds[nm]):
            exec(compile(ast.Module(body=[top], type_ignores=[]), "<module name>", "exec"), ns)
    takes_page = "page_name" in _inspect.signature(stub.extract_verses_regex).parameters
    cases = [("alpha beta gamma", {"book_name": "GENESIS", "chapter": "1", "verse": ""}),
             ("alpha beta gamma", {"book_name": "GENESIS"}),
             ("Ver. 3. alpha beta Ver. 4. gamma delta", {"book_name": "GENESIS", "verse": "3-4"}),
             ("intro words Ver. 1. alpha beta", {"book_name": "GENESIS"})]
    refs = []
    _root = _logging.getLogger()
    _lvl = _root.level
    _root.setLevel(_logging.CRITICAL)
    try:
        for text, md in cases:
            out = (stub.extract_verses_regex(text, md, "page12_image1") if takes_page
                   else stub.extract_verses_regex(text, md))
            refs += [v["verse_ref"] for v in out]
    finally:
        _root.setLevel(_lvl)
    return refs


try:
    _f6_r = _f6_refs()
    _f6_bad = [make_label(r) for r in _f6_r
               if "?" in r or bot._ANY_CITE_RE.findall("[" + make_label(r) + "]") != [make_label(r)]]
    check("F6: align_verses writes no '?' ref for an unknown chapter or verse, and bot reads every label",
          bool(_f6_r) and not _f6_bad, "refused labels: %r (of %d refs)" % (_f6_bad, len(_f6_r)))
except Exception as _e:  # a raise is a failed check, never an abort
    check("F6: align_verses writes no '?' ref for an unknown chapter or verse, and bot reads every label",
          False, "raised %s: %s" % (type(_e).__name__, _e))

# ==============================================================================================
# F7
# RULING NEEDED: may be intended by ADR-0009. The check asserts the behaviour as proposed.
# VISITOR SEES: a Gill quote beside a KJV phrase shows "⚠️ Unverified" and an amber pill on the
# KJV phrase's citation.
# Source: structured path; a scripture_quote phrase carries its own sentence id, which is not in
# the citation list, and the faithfulness pass flags every id it finds in the rendered text.
# ==============================================================================================
check("F7: a Gill quote plus a KJV scripture_quote phrase verifies (quote_failures == [])",
      p_f7.quote_failures == [], p_f7.quote_failures)

# ==============================================================================================
# F8
# VISITOR SEES: a signed-in visitor at the 100/day limit is told the limit is ten a day and asked
# to sign in.
# Source: main.py custom_rate_limit_handler (~112): one text for the authenticated 100/day limit
# and the anonymous RATE_LIMIT. (frontend SEARCH_ERROR_SENTENCE.rate_limit is the page half's business.)
# HOW it is read: the registered handler is RUN, not read.
#  (a) main.py is imported as `backend.main` (it uses relative imports) from a temporary directory holding an empty
#      kjv_fast_lookup.json (its bible_api reads that file at import, else downloads it); the import must make no
#      connection (the detector at the top of this file records any), and must load HERE/main.py.
#  (b) Two requests are built from real starlette and slowapi objects: a SIGNED-IN one (request state user_id,
#      a bearer header, RateLimitExceeded for 100/day) and an ANONYMOUS control (RATE_LIMIT, default 10/day).
#  (c) The app's middleware stack is built as the server builds it, its ExceptionMiddleware is found, its inner app
#      is replaced by one that raises the prepared exception, and the middleware is called: starlette itself chooses
#      the handler (status handler first, then the exception's MRO). The choice is reported; none, starlette's
#      own http_exception default, or a generic handler found under HTTPException (FastAPI installs one) means
#      main.py registers no 429 handler (exit 2).
#  (d) The BYTES sent are read: status, body (JSON: every string in it, keys too, for the phrases; the values
#      alone for the blank test; else the UTF-8 text).
#  (e) The phrases are tested on `_visible(text)`: `_TEN_RE` and `_SIGNIN_RE`, each self-checked first.
#  (f) The anonymous control must give a readable 429, and the signed-in call a 429 with visible text, else exit 2.
#  (g) ONE check; ok when the signed-in text has neither phrase.
# Stated limits: the fake request carries only the limit inside the exception and the request state the auth
# step sets, plus a bearer header; a fix that tells the visitor apart some other way, such as re-checking the
# sign-in token, reads as not fixed (exit 1, the safe direction). A handler written to tell this fake from a
# real request can pass falsely. Middleware outside the exception layer (CORS, the auth step) is not run.
# A body in another encoding than JSON or plain UTF-8 text (compressed, HTML entities) is read as it is sent.
# ==============================================================================================


def _f8_strings(v, keys=True):
    # keys=True: every string, keys too (the phrase search: more text can only find more).
    # keys=False: the values only (the blank test: a key such as "detail" is not text a visitor is shown).
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [s for k, x in v.items() for s in (_f8_strings(k) if keys else []) + _f8_strings(x, keys)]
    if isinstance(v, (list, tuple)):
        return [s for x in v for s in _f8_strings(x, keys)]
    return []


def _f8_first_line(e):
    return ((str(e).splitlines() or [""])[0])[:200]


def _f8_run():
    """Returns (could_not_reason or None, info dict)."""
    import asyncio
    import tempfile
    info = {}
    # (e) the phrase tests are checked before use
    cur = "My dear friend, you have exhausted your daily allowance of ten inquiries per day. I pray you would join our number by signing in, that we may search."
    for lit, rx, nm in [(cur, _TEN_RE, "_TEN_RE"), (cur, _SIGNIN_RE, "_SIGNIN_RE"),
                        ("Sign-in", _SIGNIN_RE, "_SIGNIN_RE"), ("sign in", _SIGNIN_RE, "_SIGNIN_RE")]:
        if not rx.search(_visible(lit)):
            return "the phrase self-check failed: %s does not find its phrase in %r" % (nm, lit[:40]), info
    # (a) import
    # First on sys.path: the tree this file sits in, not the tree the venv was installed from (its editable .pth).
    root = str(ROOT)
    sys.path.insert(0, root)
    n0 = len(_NET_ATTEMPTS)
    k0 = _net_counters()
    prev = os.getcwd()
    try:
        with tempfile.TemporaryDirectory() as d:
            Path(d, "kjv_fast_lookup.json").write_text("{}", encoding="utf-8")
            os.chdir(d)
            _SPAWN_WATCH[0] = True
            try:
                import importlib
                main = importlib.import_module("backend.main")
            finally:
                _SPAWN_WATCH[0] = False
                os.chdir(prev)
    except BaseException as e:  # noqa: BLE001  (SystemExit included: it is reported, not swallowed)
        return "importing backend.main raised %s: %s" % (type(e).__name__, _f8_first_line(e)), info
    made = _NET_ATTEMPTS[n0:]
    if made:
        return ("importing backend.main attempted a connection: "
                + "; ".join("%s %s" % x for x in made[:4])), info
    moved = _k_moved(k0, _net_counters())
    if moved:
        return ("importing backend.main sent, or tried to send, packets (kernel counters moved: %s)"
                % ", ".join(moved)), info
    if _SPAWNS:
        return ("importing backend.main started a process (its sockets cannot be seen): "
                + "; ".join("%s %s" % x for x in _SPAWNS[:4])), info
    try:
        same = Path(main.__file__).resolve() == (Path(HERE) / "main.py").resolve()
    except Exception as e:  # noqa: BLE001
        return "backend.main has no readable __file__: %s" % type(e).__name__, info
    if not same:
        return "backend.main was loaded from %s, not %s" % (getattr(main, "__file__", "?"), Path(HERE) / "main.py"), info
    app = main.app
    # (b) the two requests
    import limits
    from slowapi.errors import RateLimitExceeded
    from slowapi.wrappers import Limit
    from starlette.exceptions import HTTPException
    from starlette.middleware.exceptions import ExceptionMiddleware

    def lim(spec, key_func):
        return Limit(limit=limits.parse(spec), key_func=key_func, scope=None, per_method=False, methods=None,
                     error_message=None, exempt_when=None, cost=1, override_defaults=False)

    def scope_for(state, headers):
        return {"type": "http", "http_version": "1.1", "method": "POST", "path": "/api/search",
                "raw_path": b"/api/search", "root_path": "", "scheme": "http", "query_string": b"",
                "client": ("192.168.0.2", 50000), "server": ("testserver", 80), "app": app,
                "state": state, "headers": headers}
    base_headers = [(b"host", b"testserver"), (b"content-type", b"application/json")]
    signed = (scope_for({"user_id": "user_" + "register_fake"},
                        base_headers + [(b"authorization", ("Bearer " + "register-" + "fake-token").encode())]),
              RateLimitExceeded(lim("100/day", main.auth_limit_key)))
    anon = (scope_for({"user_id": None}, list(base_headers)),
            RateLimitExceeded(lim(os.getenv("RATE_LIMIT", "10/day"), main.anon_limit_key)))
    # (c) dispatch through the server's own exception layer
    stack = app.build_middleware_stack()
    em = stack
    for _ in range(50):
        if em is None or isinstance(em, ExceptionMiddleware):
            break
        em = getattr(em, "app", None)
    if not isinstance(em, ExceptionMiddleware):
        return "no ExceptionMiddleware found in the app's middleware stack", info

    def choose(exc):
        # starlette's own rule (wrap_app_handling_exceptions): the status handler first, then the class handlers
        # along the exception's MRO. Returns (handler, the class it was found under or None for a status handler).
        if isinstance(exc, HTTPException) and exc.status_code in em._status_handlers:
            return em._status_handlers[exc.status_code], None
        for cls in type(exc).__mro__:
            if cls in em._exception_handlers:
                return em._exception_handlers[cls], cls
        return None, None
    ch, via = choose(signed[1])
    # No 429 handler registered: nothing found, starlette's own http_exception default, or a GENERIC handler found
    # under HTTPException or a base class (FastAPI installs one for HTTPException: it answers every HTTPException,
    # and says nothing of ten inquiries or sign-in; it is not a handler main.py registered for the 429).
    if ch is None or ch == em.http_exception or via in (HTTPException, Exception, BaseException):
        what = ("none" if ch is None else "its own http_exception" if ch == em.http_exception
                else "a generic handler found under %s" % via.__name__)
        return ("main.py registers no handler for RateLimitExceeded or for status 429 (starlette would use %s; "
                "a handler registered only for a base class is not read)" % what), info
    info["handler"] = getattr(ch, "__qualname__", repr(ch))

    def call(pair):
        sc, exc = pair

        async def raiser(scope, receive, send):
            raise exc

        em.app = raiser
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(m):
            sent.append(m)
        asyncio.run(em(sc, receive, send))
        return sent

    def read(sent):
        start = [m for m in sent if m.get("type") == "http.response.start"]
        if not start:
            return None, None, "no http.response.start was sent", None
        status = start[0]["status"]
        for k, v in start[0].get("headers", []):
            if k.lower() == b"content-encoding" and v.strip().lower() not in (b"", b"identity"):
                return status, None, "the body is content-encoded (%s)" % v.decode("latin-1")[:20], None
        body = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
        try:
            raw = body.decode("utf-8")
        except UnicodeDecodeError:
            return status, None, "the body is not UTF-8", None
        try:
            data = json.loads(raw)
            text = " ".join(_f8_strings(data))
            shown = " ".join(_f8_strings(data, keys=False))
        except ValueError:
            text = shown = raw
        return status, text, None, shown
    out = {}
    for nm, pair in (("signed-in", signed), ("anonymous", anon)):
        try:
            out[nm] = read(call(pair))
        except BaseException as e:  # noqa: BLE001
            return "calling the exception layer for the %s request raised %s: %s" % (nm, type(e).__name__, _f8_first_line(e)), info
        if out[nm][2]:
            return "the %s response could not be read: %s" % (nm, out[nm][2]), info
    # (f) control
    if out["anonymous"][0] != 429 or not _visible(out["anonymous"][3]).strip():
        return "the control call did not produce a readable 429 (status %s)" % out["anonymous"][0], info
    # The signed-in answer must itself be a 429 with visible text: a blank body or another status says neither phrase
    # but is not a text this file can judge (the page then shows its own sentence for the status).
    if out["signed-in"][0] != 429 or not _visible(out["signed-in"][3]).strip():
        return "the signed-in call did not produce a 429 with visible text (status %s)" % out["signed-in"][0], info
    info["status"], info["text"] = out["signed-in"][0], out["signed-in"][1]
    return None, info


_F8_REASON, _F8_INFO = _f8_run()
if _F8_REASON:
    check("F8: the 429 text a signed-in visitor at 100/day gets says neither 'ten inquiries' nor sign-in",
          False, _F8_REASON, could_not=True)
else:
    _t = _visible(_F8_INFO["text"])
    _ten, _sig = bool(_TEN_RE.search(_t)), bool(_SIGNIN_RE.search(_t))
    check("F8: the 429 text a signed-in visitor at 100/day gets says neither 'ten inquiries' nor sign-in",
          not _ten and not _sig,
          "status %s; phrases found: %s; handler %s; text: %s"
          % (_F8_INFO["status"], ", ".join(p for p, f in (("ten inquiries", _ten), ("sign-in", _sig)) if f) or "none",
             _F8_INFO["handler"], _F8_INFO["text"][:160]))

# ----------------------------------------------------------------------------------------------
EXPECTED_CHECKS = 11
print("\nFAULT REGISTER: %d checks, %d fail (each expected to fail until its fault is fixed)" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d. A suite that silently stops running checks "
          "reports zero failures." % (EXPECTED_CHECKS, checks))
    sys.exit(2)
if failures:
    print("failing: %s" % "; ".join(failures))
_K_MOVED = _k_moved(_K_START, _net_counters())
if _K_MOVED:
    print("REGISTER'S RUN SENT, OR TRIED TO SEND, PACKETS (kernel counters moved: %s); exit 2" % ", ".join(_K_MOVED))
    sys.exit(2)
if _NET_ATTEMPTS:
    print("REGISTER ATTEMPTED A CONNECTION: %s; exit 2" % "; ".join("%s %s" % x for x in _NET_ATTEMPTS[:6]))
    sys.exit(2)
if could_not_run:
    print("REGISTER COULD NOT JUDGE: %d check(s) could not run; exit 2" % len(could_not_run))
    sys.exit(2)
sys.exit(1 if failures else 0)
