"""FAULT REGISTER, backend half: faults found in a read-through of the answer path.

Run: python test_answer_path_faults.py   (from backend/; offline, no model call)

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
(`verification\\s*failed`, `missing\\s*:`, `ten\\s+inquiries`, `signing\\s+in`). Stated limit: a look-alike letter from
another script (a Cyrillic "e" in "Verification") is NOT handled; nor is any text this file cannot read. The
normalisation is for checking only: no text the code sends is changed.

Cold review of 94a4783 (each item is cited again where it is coded):
I-1. main.py's failure block, and the guard tests round it, run in a FORKED CHILD process. The child ends with
os._exit(0) after writing ONE JSON result to a pipe; the parent never runs main.py's block itself. A child that ends
any other way (SystemExit, os._exit, a signal, a crash, a timeout, a result that does not parse) is "could not run"
(exit 2), and the message names how it ended (exit status or signal), never what it printed. The block's builtins are
a COPY in which `exit`, `quit` and `__import__` raise the stand-in stop: an import inside the block cannot run here.
I-2, N-3. main.py may set exception handlers only by the two forms this file counts. Any other route (a store to
`.exception_handlers[...]`, a method call on it, an `exception_handlers=` keyword, a string `add_exception_handler`,
`exception_handler` or `exception_handlers`, or a registration whose first argument is not a bare class name) makes the
precondition fail: exit 2. N-3: a constructor-only registration (`FastAPI(..., exception_handlers={...})`) is a correct
style change that exits 2, by design: the register cannot read it, and says so.
I-3. A main.py function called in the 429 text is read only when its name is bound once (by its own def), the def has no
decorator, and the name is bound nowhere inside the handler or the delegate being read; else it is unreadable, and
F8 with an unreadable 429 text is a could-not-judge failure (exit 2), not a judged fault.
I-4, N-4. `_visible` also removes every Mn/Me character, every Default_Ignorable_Code_Point and the blank letters
(`_INVISIBLE_RANGES`), and the phrase regexes have word edges. A look-alike letter from another script stays a limit;
so does a character that Python's and Node's Unicode tables class differently (the page half uses its own tables).
I-5. After the block, EVERY `return` in `search`'s own body must be exactly `return SearchResponse(...)` with no `*` or
`**` argument and no method chained on it. The answer given as the bare name `answer` is clean; given as anything else
it is a judged fault (exit 1); any other return (a variable, `.model_copy(...)`, `**kwargs`, a bare `return`, another
call), or none, is could-not-judge (exit 2). A clean return beside a non-clean one is not enough. A could-not return
beside a judged-fault return reads as could-not (exit 2): the register is not sure what is sent.
Stated limits kept: a write to `answer` before the block is not run (N-3 of d27c29c); a delegate read by F8 is read as
its def (only a helper CALLED in the text gets the I-3 test).

Cold review of e83469d (direction rule: when this file cannot be sure, it exits 2, never 0):
I-1, N-2. Exception-handler registration is an ALLOW-LIST. Counted: a top-level call statement
`X.add_exception_handler(...)` and a decorator `@X.exception_handler(...)` on a top-level def. Any other mention of
`add_exception_handler`, `exception_handler` or `exception_handlers` (a stored alias, `functools.partial(...)`), a
counted form inside a loop, comprehension, `if`, `with`, `try` or function body, any `from M import *`, and
RateLimitExceeded bound any way but one plain `from M import RateLimitExceeded` (no `as`) fail the precondition (exit
2). First argument of a counted form: the class RateLimitExceeded (counted); an int other than 429, such as 404
(ignored, N-2); another name only if main.py binds it exactly once, by `from M import Name`; an attribute only if its
root is bound exactly once by a plain `import`; anything else exits 2. The int 429, and a name or attribute whose last
part has no lower-case letter (a constant such as HTTP_429_TOO_MANY_REQUESTS), exit 2: starlette consults a
status-code handler before a class handler when the exception is an HTTPException, and this file cannot see offline
whether slowapi's RateLimitExceeded is one (round 11, R7).
I-2. F8 reads a def only when it is what runs: a name main.py stores an attribute on (`name.__code__ = ...`), deletes
(`del name`) or passes to `setattr` is unsure (F8 could-not, exit 2), and ANY call of `globals`, `vars`, `setattr`,
`exec` or `eval` in main.py makes every read def unsure: a fix that uses one of these exits 2. The star import is
closed by I-1.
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
I-2. First argument of a counted form, now an allow-list of shapes: the class RateLimitExceeded (counted); an int
literal other than 429 (ignored, N-2); a class-shaped name (CapWords: a capital first, a lower-case letter, no `_`)
bound exactly once by a plain `from M import Name`; a builtin exception class that main.py never binds (N-5); an
attribute `module.sub.Class` whose root is bound exactly once by a plain `import`, whose middle parts are lower-case
module names and whose last part is class-shaped. Anything else exits 2: the int 429, an enum value such as
`http.HTTPStatus.TOO_MANY_REQUESTS.value` (which passed F8 in a9b43cd), and any constant-shaped or lower-case name.
STATED: a class-shaped name that main.py imports but that holds a status code (`from M import TooMany`, where M sets
TooMany = 429) is read as a class.
N-3. STATED: text read from a handler parameter or from app state (`request.app.state.msg`, set by main.py to the old
text) reads as no literal, so as reworded: F8 passes while the visitor sees the old text. This file reads the
handler's literals; it does not follow values through the request, app state or settings. Same family as round 10's
"context that does not tell who was limited still counts".
N-4. A method named like a dynamic builtin (`r.eval(...)`, `session.exec(...)`) still makes every read def unsure
(exit 2, the safe direction). The message names a method with a leading dot (".eval") and says this file reads names,
not what they are bound to. A bare reference (`f = setattr`, then `f(...)`) now counts as well as a call; before
this, that route put the old handler's code back and passed F8.
N-5. A handler for a builtin exception class that main.py does not rebind (`ValueError`, `Exception`) no longer exits 2.
N-6. STATED, widened: code in the block can reach the child's frames (a `with` whose `__exit__` receives a traceback:
`tb.tb_frame.f_back`), and so the nonce, the fd and `os`, without naming any register object. Code written to attack
this file can forge a result through frames as well as through a stand-in's `__globals__`.

Cold review of 62e2509 (round 13; same direction rule):
F-1. Round 12 counted a bare NAME `setattr`, but the same code swap spelled another way still passed F8: `from builtins
import setattr as _sa`, `builtins.setattr` not called, `getattr(builtins, 'setattr')`, `object.__setattr__(h,
'__code__', ...)` and `h.__setattr__(...)`. Each put the old handler's code back. Rather than add these one by one,
every read def is now unsure (exit 2) when main.py has ANY of the following:
- an attribute of a dynamic name (`x.setattr`, `x.eval`), called or not;
- an attribute that reaches a function's or module's inside: `__setattr__`, `__delattr__`, `__getattribute__`,
  `__code__`, `__dict__`, `__globals__`, `__builtins__`, `__closure__`, `__defaults__`, `__kwdefaults__`;
- an import of the `builtins` module, or an import of a dynamic name (`from M import setattr`);
- the names `__builtins__` or `__import__`;
- a string equal to a dynamic name, to one of those attribute names, or to "builtins" (a getattr or import route).
STATED: a name built at run time from pieces (`"set" + "attr"`) is code written to attack this file, and is not seen.
F-2. An edit of the builtins module (`builtins.ValueError = 429`, `__builtins__.ValueError = 429`,
`sys.modules['builtins']...`) is closed by F-1's rule: each needs `builtins` as a name, a string or an import.
F-3. A dotted class registration whose root is bound only by plain imports (`import starlette.exceptions` and `import
starlette.status`, both binding `starlette`) is accepted; before, the second import made it exit 2.

Cold review of 5aa4b1d (round 14; same direction rule):
AH-1. The module's namespace could still be written without one of round 13's routes, and F8 passed with the old
text: `locals()[...] = old` at module level, `sys._getframe().f_globals[...]`, `inspect.currentframe().f_globals[...]`,
`sys.modules[__name__].handler = old`, and `mock.patch.object(sys.modules[__name__], 'handler', old).start()`. Every
read def is now also unsure (exit 2) when main.py has:
- `locals` at module level (outside def, lambda and class bodies; inside a function it reads that function only);
- `delattr`, counted like the five dynamic names;
- a frame or module-table route, as an attribute, an imported name or a string: `f_globals`, `f_locals`,
  `f_builtins`, `f_back`, `gi_frame`, `cr_frame`, `ag_frame`, `tb_frame`, `_getframe`, `currentframe`, `modules`;
- a string equal to a name main.py binds at module level (a def, a class, a `from` import, an assignment): a write
  by name (`d['handler']`, `patch.object(m, 'handler', ...)`) needs one. A name bound ONLY by plain `import`
  statements (`import http`) is left out: `@app.middleware("http")` and logger names are common, and a fix that
  adds `import http` must still be able to pass;
- an import of `importlib`, `gc`, `inspect`, `ctypes`, `unittest` or `mock`, or an attribute `import_module`,
  `get_referrers`, `get_objects` or `getmodule`: the routes to main.py's module object or dict by which such a
  plain-import name could be written by name;
- an attribute store or `del` whose attribute is a top-level def's name (`<anything>.handler = old`): that def is
  unsure.
AH-2. A store or `del` on an attribute or item of a backend module main.py imports (`from . import m` then
`m.TEXT = old`) makes every read def unsure: the register reads that module's literals from its source. So does a
store whose target chain passes through a call (`f().TEXT = old`), whose object it cannot name.
AH-3. A registration's class root (`codes.TooMany`, or a bare `TooMany`) is a route not read (exit 2) when main.py
also stores to or deletes an attribute of it (`codes.TooMany = 429`), stores an attribute of that name anywhere
(`sys.modules[__name__].codes = ...`), or names it in a string (`locals()['codes'] = ...`); and it must be bound by an
import AT MODULE LEVEL (an import found only inside a function is a NameError when main.py loads, an outage).
`x.RateLimitExceeded` now has its root read by the same rule as any dotted class.
AH-4. A string piece of an f-string that also has a `{...}` part (`f"eval{run_id}"`) is not a string this file
checks; an f-string with no `{...}` part is checked as its whole value.
AH-5. `from .builtins import x` (a backend file named builtins) is not the builtins module and no longer counts.
STATED, unchanged: a name built at run time from pieces, including from f-string pieces, is code written to attack
this file and is not seen. A store on a module main.py did not import itself (reached by `importlib`, a call or a
table) is seen only through the routes above.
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
_SIGNING_RE = re.compile(r"\bsigning\s+in\b", re.I)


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

# --- PRECONDITIONS ---------------------------------------------------------------------------
print("PRECONDITIONS")
sid_line = [l for l in MAIN_SRC.splitlines() if l.startswith("_SID_IN_ANSWER_RE")]
pre("main.py has the _SID_IN_ANSWER_RE line", len(sid_line) == 1, sid_line)
pre("main.py has `refused = len(answer_sids) == 0`", "refused = len(answer_sids) == 0" in MAIN_SRC)
_TOP_FNS = {n.name: n for n in ast.parse(MAIN_SRC).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


# F8 reads the handler main.py REGISTERS for RateLimitExceeded, whatever its name: `<x>.add_exception_handler(
# RateLimitExceeded, H)` anywhere in the module, or `@<x>.exception_handler(RateLimitExceeded)` on a function (cold
# review of d27c29c, I-5: a reworded but unregistered handler passed). Exactly one registration of a function
# defined at module level is read; none, several, or another kind of value exits 2 naming what was found.
def _is_rle(n):
    return (isinstance(n, ast.Name) and n.id == "RateLimitExceeded") or (
        isinstance(n, ast.Attribute) and n.attr == "RateLimitExceeded")


_REGISTERED = []   # (name or source text of H, whether it is a function defined at module level)
_REG_TREE = ast.parse(MAIN_SRC)
for _n in ast.walk(_REG_TREE):
    if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and _n.func.attr == "add_exception_handler":
        _kw = {k.arg: k.value for k in _n.keywords}
        _exc = _n.args[0] if _n.args else _kw.get("exc_class_or_status_code")
        _h = _n.args[1] if len(_n.args) > 1 else _kw.get("handler")
        if _exc is not None and _is_rle(_exc):
            _REGISTERED.append((ast.unparse(_h) if _h is not None else "nothing",
                                isinstance(_h, ast.Name) and _h.id in _TOP_FNS))
    if isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for _d in _n.decorator_list:
            if (isinstance(_d, ast.Call) and isinstance(_d.func, ast.Attribute) and _d.func.attr == "exception_handler"
                    and _d.args and _is_rle(_d.args[0])):
                _REGISTERED.append((_n.name, _n in _REG_TREE.body))
# Every OTHER way main.py can set an exception handler is a route this file does not read, so it exits 2 (cold review of
# 94a4783, I-2: `app.exception_handlers[RateLimitExceeded] = old`, a getattr route, and a status-code registration
# `add_exception_handler(429, old)` each put the old text back after the counted registration and passed F8).
# N-3: a constructor-only registration (`FastAPI(..., exception_handlers={RateLimitExceeded: h})`) is a correct style
# that exits 2 here, by design: this file reads the two counted forms only.
_HANDLER_WORDS = ("add_exception_handler", "exception_handler", "exception_handlers")


def _attr_named(n, name):
    return isinstance(n, ast.Attribute) and n.attr == name


def _all_bindings(tree):
    """{name: [kind, ...]} for EVERY binding of a name anywhere in main.py (any scope). kind is "from" for
    `from M import X` (no `as`), "import" for `import X` (no `as`), "other" for everything else: an `as` alias, an
    assignment, a for or with target, a def, class or parameter, an except or match name, a walrus, `del`, `global`
    (cold review of e83469d, I-1: an alias, a loop target or a partial let a second handler in unseen)."""
    out = {}

    def add(name, kind):
        out.setdefault(name, []).append(kind)

    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            add(n.id, "other")
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                if a.name != "*":
                    add(a.asname or a.name, "other" if a.asname else "from")
        elif isinstance(n, ast.Import):
            for a in n.names:
                add(a.asname or a.name.split(".")[0], "other" if a.asname else "import")
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(n.name, "other")
        elif isinstance(n, ast.arg):
            add(n.arg, "other")
        elif isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name:
            add(n.name, "other")
        elif isinstance(n, ast.MatchMapping) and n.rest:
            add(n.rest, "other")
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for x in n.names:
                add(x, "other")
    return out


_CLASS_SHAPED = re.compile(r"[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*")   # CapWords: fullmatch only
_MODULE_SHAPED = re.compile(r"[a-z_][a-z0-9_]*")                    # a lower-case module name: fullmatch only


def _builtin_exception_class(name):
    import builtins
    v = getattr(builtins, name, None)
    return isinstance(v, type) and issubclass(v, BaseException)


def _module_scope(tree):
    """Every node main.py runs at module level: all of it except the bodies of defs, lambdas and classes (their
    decorators, defaults, parameter and return annotations and bases are module level). Round 14 (cold review of
    5aa4b1d, AH-1, AH-3); parameter annotations, round 15 (AJ-4). Under `from __future__ import annotations` an
    annotation does not run; it is still read (the safe direction)."""
    out, todo = [], list(tree.body)
    while todo:
        n = todo.pop()
        out.append(n)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            todo.extend(n.decorator_list + n.args.defaults + [x for x in n.args.kw_defaults if x is not None])
            if n.returns is not None:
                todo.append(n.returns)
            a = n.args   # round 15 (cold review of f3b809c, AJ-4): parameter annotations run when the def does
            todo.extend(x.annotation for x in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg]
                        if x is not None and x.annotation is not None)
        elif isinstance(n, ast.Lambda):
            todo.extend(n.args.defaults + [x for x in n.args.kw_defaults if x is not None])
        elif isinstance(n, ast.ClassDef):
            todo.extend(n.decorator_list + n.bases + [k.value for k in n.keywords])
        else:
            todo.extend(ast.iter_child_nodes(n))
    return out


def _stores(tree):
    """(chain roots stored to or deleted, attribute names stored to or deleted, whether a stored chain passes through a
    call) for every attribute or item target in main.py: `a.b.c = x` gives root `a` and attribute `c`."""
    roots, attrs, via_call = set(), set(), False
    for n in ast.walk(tree):
        if isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(n.ctx, (ast.Store, ast.Del)):
            if isinstance(n, ast.Attribute):
                attrs.add(n.attr)
            root = n.value
            while isinstance(root, (ast.Attribute, ast.Subscript, ast.Call)):
                if isinstance(root, ast.Call):
                    via_call = True
                    root = root.func
                else:
                    root = root.value
            if isinstance(root, ast.Name):
                roots.add(root.id)
    return roots, attrs, via_call


def _checked_strings(tree):
    """[(string, node)] for every string constant this file checks: each one, except a piece of an f-string that also
    has a `{...}` part; an f-string with no `{...}` part is checked as its whole value (round 14, AH-4)."""
    skip, out = set(), []
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            if any(isinstance(v, ast.FormattedValue) for v in n.values):
                skip.update(id(v) for v in n.values)
            else:
                skip.update(id(v) for v in n.values)
                out.append(("".join(v.value for v in n.values if isinstance(v, ast.Constant)), n))
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip:
            out.append((n.value, n))
    return out


def _class_root_unsafe(tree, root, cls=()):
    """Why a registration's class root may not be the class at run time (round 14, AH-3), or None. `cls` is the
    class name of a dotted registration `root.sub.Cls`: a store of an attribute named Cls through any alias of
    the module (`_e = slowapi.errors; _e.Cls = X`) swaps the class too (round 15, cold review of f3b809c, AJ-3).
    `cls` is every part after the root: a store of the middle part (`_s = slowapi; _s.errors = X`) swaps the class
    as well (round 16, cold review of b530b70, AM-3)."""
    roots, attrs, _ = _stores(tree)
    if root in roots:
        return "main.py stores to or deletes an attribute or item of %s" % root
    if root in attrs:
        return "main.py stores an attribute named %s" % root
    for part in cls:
        if part in attrs:
            return "main.py stores an attribute named %s (round 15, AJ-3; round 16, AM-3)" % part
    if set(_all_bindings(tree).get(root, [])) != {"import"} and any(s == root for s, _n in _checked_strings(tree)):
        return "main.py names %s in a string" % root   # a plain-import root: see the module-object routes (14b)
    mod = _module_scope(tree)
    if not any(isinstance(n, (ast.Import, ast.ImportFrom)) and any((a.asname or a.name.split(".")[0]) == root
                                                                    for a in n.names) for n in mod):
        return "%s is not imported at module level (an import only inside a function fails when main.py loads)" % root
    return None


def _extra_binding_line(tree, name):
    """The first line that binds `name` other than by a plain `from M import name` (else the second such import):
    the line to name when a name is bound other than once (round 15, cold review of f3b809c, AJ-5)."""
    plain, extra = [], []
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            for a in n.names:
                if (a.asname or a.name) == name:
                    (extra if a.asname else plain).append(n.lineno)
        elif isinstance(n, ast.Import):
            if any((a.asname or a.name.split(".")[0]) == name for a in n.names):
                extra.append(n.lineno)
        elif ((isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del)))
              or (isinstance(n, ast.arg) and n.arg == name)
              or (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name)
              or (isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name == name)
              or (isinstance(n, ast.MatchMapping) and n.rest == name)
              or (isinstance(n, (ast.Global, ast.Nonlocal)) and name in n.names)):
            extra.append(n.lineno)
    lines = sorted(extra) or sorted(plain)[1:] or sorted(plain) or [1]
    return lines[0]


def _unread_routes(tree):
    """[(what, line)] for each way main.py sets exception handlers that this file does not read. An allow-list (cold
    review of e83469d, I-1, N-2): the only counted forms are a top-level call statement `X.add_exception_handler(...)`
    and a decorator `@X.exception_handler(...)` on a top-level def. Any other mention of those attribute names (a
    reference such as `_add = app.add_exception_handler`, a `functools.partial`) is a route this file does not read;
    so is a counted form inside a loop, comprehension, `if`, `with`, `try` or function body, a star import, a
    RateLimitExceeded bound any way but one plain `from M import RateLimitExceeded`, and a first argument that is not
    one of the allowed shapes (round 12, cold review of a9b43cd, I-2, N-5): the class, an int literal other than 429
    (ignored: N-2), a class-shaped name bound exactly once by a plain `from M import Name`, a builtin exception class
    main.py never binds, or `module.sub.Class` whose root is bound only by plain `import` statements (round 13)."""
    binds, found = _all_bindings(tree), []
    counted = {}   # id(func Attribute node) -> first-argument node (or None) of a counted form

    def add(what, n):
        found.append((what, n.lineno))

    for s in tree.body:
        if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and _attr_named(s.value.func, "add_exception_handler"):
            c = s.value
            counted[id(c.func)] = c.args[0] if c.args else next(
                (k.value for k in c.keywords if k.arg == "exc_class_or_status_code"), None)
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in s.decorator_list:
                if isinstance(d, ast.Call) and _attr_named(d.func, "exception_handler"):
                    counted[id(d.func)] = d.args[0] if d.args else next(
                        (k.value for k in d.keywords if k.arg == "exc_class_or_status_code"), None)
    if binds.get("RateLimitExceeded") not in (None, ["from"]):
        found.append(("RateLimitExceeded bound other than once by `from M import RateLimitExceeded` (an alias, a "
                      "second binding or an assignment)", _extra_binding_line(tree, "RateLimitExceeded")))
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names):
            add("a star import (`from %s import *`), which can rebind any name" % (n.module or "."), n)
        if isinstance(n, ast.ImportFrom) and any(a.name == "RateLimitExceeded" and a.asname for a in n.names):
            add("RateLimitExceeded imported `as` another name", n)
        if isinstance(n, ast.Attribute) and n.attr in _HANDLER_WORDS and id(n) not in counted:
            add("a reference to .%s that is not a counted registration (a stored alias, a partial, a nested or "
                "conditional registration)" % n.attr, n)
        if isinstance(n, (ast.Subscript, ast.Attribute)) and isinstance(n.ctx, (ast.Store, ast.Del)):
            if (isinstance(n, ast.Subscript) and _attr_named(n.value, "exception_handlers")) or _attr_named(n, "exception_handlers"):
                add("a store to .exception_handlers", n)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in _HANDLER_WORDS:
            add("the string %r (a getattr or setattr route)" % n.value, n)
        if not isinstance(n, ast.Call):
            continue
        if isinstance(n.func, ast.Attribute) and _attr_named(n.func.value, "exception_handlers"):
            add("a call of .exception_handlers.%s(...)" % n.func.attr, n)
        if any(k.arg == "exception_handlers" for k in n.keywords):
            add("an exception_handlers= keyword", n)
    for fid, first in counted.items():
        node = next(x for x in ast.walk(tree) if isinstance(x, ast.Attribute) and id(x) == fid)
        if first is None:
            add("a registration with no first argument", node)
        elif isinstance(first, ast.Name) and first.id == "RateLimitExceeded":
            if binds.get("RateLimitExceeded") != ["from"]:
                add("a registration of RateLimitExceeded, which is not bound exactly once by `from M import "
                    "RateLimitExceeded`", node)
            elif _class_root_unsafe(tree, "RateLimitExceeded"):
                add("a registration of RateLimitExceeded, which may not be the class at run time: %s (round 14, AH-3)"
                    % _class_root_unsafe(tree, "RateLimitExceeded"), node)
        elif isinstance(first, ast.Constant) and type(first.value) is int and first.value == 429:
            add("a registration for status code 429, which starlette consults before the class handler when the "
                "exception is an HTTPException (round 11, R7: not judged offline)", node)
        elif isinstance(first, ast.Constant) and type(first.value) is int:
            pass   # a status code other than 429 (ignored, N-2); `x.RateLimitExceeded` is read as a dotted class below
        elif isinstance(first, ast.Name):
            if first.id not in binds and _builtin_exception_class(first.id):
                pass   # a builtin exception class main.py never binds (round 12, N-5)
            elif not _CLASS_SHAPED.fullmatch(first.id):
                add("a registration whose first argument %s is not class-shaped (CapWords); it may be a status code "
                    "such as 429 (round 12, cold review of a9b43cd, I-2)" % first.id, node)
            elif binds.get(first.id) != ["from"]:
                add("a registration whose first argument %s is not bound exactly once by a plain `from M import %s`"
                    % (first.id, first.id), node)
            elif _class_root_unsafe(tree, first.id):
                add("a registration whose first argument %s may not be the class at run time: %s (round 14, AH-3)"
                    % (first.id, _class_root_unsafe(tree, first.id)), node)
        elif isinstance(first, ast.Attribute):
            parts, root = [], first
            while isinstance(root, ast.Attribute):
                parts.insert(0, root.attr)
                root = root.value
            # round 13 (cold review of 62e2509, F-3): `import a.b` and `import a.c` both bind `a` to package a
            if not (isinstance(root, ast.Name) and binds.get(root.id) and set(binds[root.id]) == {"import"}):
                add("a registration whose first argument %s has a root not bound only by plain `import` statements"
                    % ast.unparse(first), node)
            elif not (_CLASS_SHAPED.fullmatch(parts[-1]) and all(_MODULE_SHAPED.fullmatch(x) for x in parts[:-1])):
                add("a registration whose first argument %s is not shaped module.Class; it may be a status code such "
                    "as 429 (round 12, cold review of a9b43cd, I-2)" % ast.unparse(first), node)
            elif _class_root_unsafe(tree, root.id, parts):
                add("a registration whose first argument %s may not be the class at run time: %s (round 14, AH-3)"
                    % (ast.unparse(first), _class_root_unsafe(tree, root.id, parts)), node)
        else:
            add("a registration whose first argument (%s) is not a bare class name" % ast.unparse(first), node)
    # Round 19 (Lane A1, from implementer AV's rerun): sorted by line, then text. Sorted by line alone, two
    # clauses on one line kept the set's order, which follows the per-process string hash, so the reason's
    # clause order changed between runs (the verdict never did).
    return sorted(set(found), key=lambda x: (x[1], x[0]))


_ROUTES = _unread_routes(ast.parse(MAIN_SRC))
pre("main.py sets exception handlers only by the two routes this file reads", not _ROUTES,
    "main.py sets exception handlers by a route this file does not read: "
    + "; ".join("%s, line %d" % r for r in _ROUTES[:3]) + (" (and %d more)" % (len(_ROUTES) - 3) if len(_ROUTES) > 3 else ""))
pre("main.py registers exactly one handler for RateLimitExceeded", len(_REGISTERED) == 1,
    "main.py registers %d handlers for RateLimitExceeded: %s"
    % (len(_REGISTERED), ", ".join(h for h, _ in _REGISTERED) or "none"))
pre("the handler main.py registers for RateLimitExceeded is a function defined at module level",
    len(_REGISTERED) != 1 or _REGISTERED[0][1],
    "main.py registers %s, which is not a function defined at module level" % (_REGISTERED[0][0] if _REGISTERED else "?"))
handler = [_TOP_FNS[_REGISTERED[0][0]]] if len(_REGISTERED) == 1 and _REGISTERED[0][1] else []
pre("the registered handler is an async function", bool(handler) and isinstance(handler[0], ast.AsyncFunctionDef),
    handler[0].name if handler else "no handler read")
# The handler must still return; its WORDING is not a precondition, because rewording it is one of F8's two
# fixes (a cold review of 7a28918 showed a reworded handler exited 2 here), and neither is where the text lives:
# a handler that hands over to a helper (`return _rl(request, exc)`) is read through it, in F8 (cold review of
# a81dc2e, I-4).
pre("the handler returns something",
    bool(handler) and any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(handler[0])))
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
# Source: main.py:15 _SID_IN_ANSWER_RE (upper-case only), main.py ~1081-1082 (refused), ~1097
# (partial_match_sids from the reasoning); the same regex is on the page at App.tsx ~838.
# COPY: main.py cannot be imported here (fastapi is not in this venv), so the regex is read from
# the source line and exec'd; `refused = len(answer_sids) == 0` is mirrored from main.py ~1082.
# ==============================================================================================
_ns = {"re": re}
exec(sid_line[0], _ns)
SID_RE = _ns["_SID_IN_ANSWER_RE"]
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
# REACH UNCONFIRMED: no count exists of stored labels with characters outside [A-Z0-9_].
# Source: align_verses.py ~186-196 sets the verse to "?"; ingest.py ~342 swaps only space and colon.
# COPY: make_label below mirrors ingest's label rule; it does not call ingest.
# ONE FIX ASSUMED: these checks assert the reader side accepts the label. If the fix is instead at the
# source (align_verses never stores '?', or ingest refuses such a label), replace these two checks with
# one on that rule.
# ==============================================================================================
check("F6: structured_answer._norm_sid accepts the label ingest's rule makes",
      sa._norm_sid(GEN_LABEL) == "[%s]" % GEN_LABEL.upper(), sa._norm_sid(GEN_LABEL))
check("F6: a verbatim quote under that label yields citations",
      bool(p_f6.citations) and not p_f6.answer.startswith("I regret"), (p_f6.citations, p_f6.answer))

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
# and the anonymous RATE_LIMIT. Same text at frontend/src/visibleText.ts SEARCH_ERROR_SENTENCE.rate_limit,
# shown for every 429. Read by ast because main.py cannot be imported (no fastapi).
# ==============================================================================================
# "Varies" is judged on the text that carries the phrases, two ways (cold review of d587196, I1, I2):
#  (a) COMPOSED: walking up from a phrase-bearing string, before the first container (dict, list, tuple,
#      keyword argument, a call's argument list) or statement, an f-string, `+`, a method on the text, `or`/`and`
#      or conditional expression uses context. A context value put BESIDE the text (`"limit": exc.detail`)
#      does not count.
#  (b) BRANCHED: an `if` statement whose test uses context returns a 429 in a branch (a 429 constant or a
#      name holding "429" in the returned expression), so who is limited decides which 429 text is sent. An
#      early return of another status does not count (cold review of a2ff9a1, I-1).
# CONTEXT is anything read from the handler's own parameters (`request`, `exc`), or getenv/environ/settings
# (cold review of a2ff9a1, I-4: a closed list of words failed `anon_limit_key(request)`). A local is followed
# one step: `msg = request.state.x` makes `msg` context. An unused local does not count (review of 7a28918, N5).
# The text is read from the handler's string constants AND from the names in it that hold a literal string
# main.py defines or imports (`RATE_TEXT`, `answer_failure.X`): moving the text out of the handler is not a fix
# (cold review of 7a671bf, I-1). A branch's 429 may also be a handler parameter's `.status_code` (the
# exception's own; N-2).
# A handler that returns a call to a main.py function (`return _rl(request, exc)`) is read together with that
# function, one step (cold review of a81dc2e, I-4).
# The other fix, NOT SAYING the phrases, needs the 429 text read in full: every 429 the handler returns must have
# text this file can read (a literal, a constant, a context value, or those joined by an f-string, `+` or a method
# on the text). Text it cannot read (a dict lookup, a joined constant, a helper's result) fails the check, naming
# it, instead of reading as text without the phrases (I-3).
# Stated limits: a deeper flow reads as not varying; context that does not tell who was limited (`request.url`)
# still counts; two branches, or the two arms of a conditional, that give the same phrases read as varying;
# a helper called with the text as an argument (`_text_for(request, "...")`) reads as not composed.
# A delegate's parameter is the text when the handler's call gives it a literal, context when the call gives it
# context (cold review of 3803d8e, I-1). "sign in" reads as reworded: the check is on the two phrases, not their
# sense (stated since d587196). A case change ("Ten inquiries") no longer does (cold review of d27c29c, N-2).
# Cold review of d27c29c: the handler read is the one main.py REGISTERS for RateLimitExceeded, whatever its name (I-5).
# A call in the 429 text to a function defined at module level in main.py is read one step, its parameters bound by
# the call as for a delegate (I-4); a call to anything else in the text is unreadable and fails closed (read=False).
# The phrases are matched in the visible text, case-insensitively, a non-breaking space or a zero-width character
# between the words does not hide them (I-1, N-2); so "Ten inquiries" now reads as the phrase, not as reworded.
# Stated limits (cold review of d27c29c): a 429 branch whose test can never be true still counts as branched (N-1);
# a dict lookup is unreadable and fails closed, even when its texts are right (N-4); a helper whose own text varies
# with context and still says the phrases reads as not varying (it fails closed); a look-alike letter from another
# script is not read as the phrase.


def _delegate(r):
    v = r.value
    return (isinstance(v, ast.Await) and v.value) or v


FNS = [handler[0]] + [_TOP_FNS[_delegate(r).func.id] for r in ast.walk(handler[0])
                      if isinstance(r, ast.Return) and isinstance(_delegate(r), ast.Call)
                      and isinstance(_delegate(r).func, ast.Name) and _delegate(r).func.id in _TOP_FNS
                      and _delegate(r).func.id != handler[0].name]
fn = ast.Module(body=FNS, type_ignores=[])
# The handler and each delegate are read by their def only when the def IS what the name is at run time (the I-3 rule
# of the cold review of 94a4783, applied here too, Lane A1 round 10): not rebound at module level, no decorator other
# than the one registration this file counts, and the delegate's name not bound inside the handler. Otherwise F8
# could not judge (exit 2), even when the def it would read looks fixed.
# Cold review of e83469d, I-2: the def read must also be what runs after main.py has loaded. A name is unsure when main.py
# has, anywhere, an attribute store on it (`name.__code__ = ...`, plain, augmented or annotated), `del name`, or
# `setattr(name, ...)`; and EVERY read def is unsure when main.py calls `globals`, `vars`, `setattr`, `exec` or `eval`
# at all (a fix that uses one of these exits 2: the register cannot say what the name is afterwards). A star import is
# closed by the precondition (`_unread_routes`). Stated: this reads shapes of a fix, not code written to attack it.
# Round 12 (cold review of a9b43cd, N-4): a bare reference to one of these names counts as well as a call (`_sa =
# setattr; _sa(h, "__code__", old.__code__)` passed F8 before); a METHOD of the same name (`r.eval(...)`) also counts,
# and is named with a leading dot: this reads names, not what they are bound to (exit 2, the safe direction).
_DYNAMIC_CALLS = ("globals", "vars", "setattr", "exec", "eval", "delattr")   # delattr: round 14, AH-1
# Round 13 (cold review of 62e2509, F-1, F-2): the routes to the same swap that do not name one of the five.
_DUNDER_ROUTES = ("__setattr__", "__delattr__", "__getattribute__", "__code__", "__dict__", "__globals__",
                  "__builtins__", "__closure__", "__defaults__", "__kwdefaults__")
_DYNAMIC_NAMES = ("__builtins__", "__import__")
# Round 14 (cold review of 5aa4b1d, AH-1): the routes to the module's own namespace through a frame or the module table.
_FRAME_ROUTES = ("f_globals", "f_locals", "f_builtins", "f_back", "gi_frame", "cr_frame", "ag_frame", "tb_frame",
                 "_getframe", "currentframe", "modules", "import_module", "get_referrers", "get_objects", "getmodule")
# Round 14b: a module that hands out main.py's module object or dict (needed to write a plain-import name by string).
_MODULE_ROUTES = ("importlib", "gc", "inspect", "ctypes", "unittest", "mock")
_DYNAMIC_STRINGS = frozenset(_DYNAMIC_CALLS + _DUNDER_ROUTES + _FRAME_ROUTES + ("builtins", "locals"))


def _read_attr_names(tree):
    """Names whose store on ANY object this file treats as unsure (round 15, AJ-1, AJ-2): every name in
    _MAIN_LITERALS (main.py's literals, the siblings it imports and names taken from them), every non-dunder
    attribute of such a sibling, every name main.py binds by an import, and every class main.py defines."""
    out = set(_MAIN_LITERALS)
    for v in _MAIN_LITERALS.values():
        if isinstance(v, (_Module, type(sys))):
            out.update(k for k in vars(v) if not k.startswith("__"))
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            out.update(a.asname or a.name for a in n.names if a.name != "*")
        elif isinstance(n, ast.Import):
            out.update(a.asname or a.name.split(".")[0] for a in n.names)
        elif isinstance(n, ast.ClassDef):
            out.add(n.name)
    return out


def _module_object_shaped(v, imported):
    """True when a store's object could be a module: a bare name (any alias), or a chain of attributes whose root
    is a name bound by any import, `as` or not (`backend.main`). Round 15, AJ-1."""
    if isinstance(v, ast.Name):
        return True
    while isinstance(v, ast.Attribute):
        v = v.value
    return isinstance(v, ast.Name) and v.id in imported


def _dynamic_scan(tree):
    """(names stored to / deleted / setattr'd, list of dynamic routes found) in main.py's whole tree. A dynamic route
    is a dynamic name, an attribute of one or of a function's or module's inside, an import of builtins or of a
    dynamic name, or a string naming one of those (round 13); `locals` at module level, a frame or module-table
    route, a string naming a module-level name, a store on a backend module or through a call (round 14)."""
    touched, dyn = set(), []
    _b = _all_bindings(tree)
    # 14b: not names bound only by plain `import X`. A name bound by `from M import Y` counts, so a forward-reference
    # annotation such as `request: "Request"` exits 2 (stated, the safe direction; round 16, cold review of b530b70,
    # AM-4).
    module_names = {x for x in _module_bindings(tree)[0] if set(_b.get(x, [])) != {"import"}}
    for n in _module_scope(tree):
        if isinstance(n, ast.Name) and n.id == "locals":
            dyn.append("locals at module level")   # round 14, AH-1: there it is the module's own dict
    sib = set()   # names bound to a backend module main.py imports (round 14, AH-2)
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.level >= 1:
            sib.update(a.asname or a.name for a in n.names if a.name != "*")
        if isinstance(n, ast.Import):
            for a in n.names:
                top = a.name.split(".")[0]
                if os.path.exists(os.path.join(HERE, top + ".py")) or os.path.isdir(os.path.join(HERE, top)):
                    sib.add(a.asname or top)
    roots, _attrs, via_call = _stores(tree)
    for r in sorted(roots & sib):
        dyn.append("a store on " + r)   # AH-2: the register reads that module's literals from its source
    # Round 15 (cold review of f3b809c, AJ-1, AJ-2): a module object has many spellings (`import backend.main as
    # m`, `from backend import main`, `import __main__`, an alias or loop variable over a sibling), so a store is
    # judged by the NAME it stores. (a) At any depth: a name whose value this file reads (main.py's literals, a
    # sibling module or a name taken from one, any attribute of such a module), a name main.py imports, a class
    # main.py defines. (b) Any other module-level name of main.py, when the store's object is a bare name or a
    # chain from an imported name: `app.state.limiter = limiter` stores into app.state and stays read.
    read_names = _read_attr_names(tree)
    imported = {a.asname or (a.name if isinstance(n, ast.ImportFrom) else a.name.split(".")[0])
                for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    module_all = set(_module_bindings(tree)[0])
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)):
            if n.attr in read_names:
                dyn.append("a store to an attribute named %s, a name this file reads or main.py imports" % n.attr)
            elif n.attr in module_all and _module_object_shaped(n.value, imported):
                dyn.append("a store to an attribute named %s, a module-level name of main.py, on a name or an "
                           "imported chain" % n.attr)
    if via_call:
        dyn.append("a store through a call")   # AH-2: an object the register cannot name
    for s, _n in _checked_strings(tree):
        if s in _DYNAMIC_STRINGS:
            dyn.append("the string %r" % s)   # a getattr or import route (round 13, F-1, F-2; round 14, AH-4)
        elif s in module_names:
            dyn.append("the string %r" % s)   # round 14, AH-1: a write by name needs the name
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)) and n.attr in _TOP_FNS:
            touched.add(n.attr)   # round 14, AH-1: `<anything>.handler = old`
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)):
            root = n
            while isinstance(root, (ast.Attribute, ast.Subscript)):
                root = root.value
            if isinstance(root, ast.Name):
                touched.add(root.id)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Del):
            touched.add(n.id)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in _DYNAMIC_CALLS + _DYNAMIC_NAMES:
            dyn.append(n.id)   # a call or a bare reference (round 12, N-4; round 13: __builtins__, __import__)
        if isinstance(n, ast.Attribute) and n.attr in _DYNAMIC_CALLS + _DUNDER_ROUTES + _FRAME_ROUTES:
            dyn.append("." + n.attr)   # called or not, any context (round 12, N-4; round 13, F-1; round 14, AH-1)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in ("_getframe", "currentframe"):
            dyn.append(n.id)   # round 14, AH-1
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name.split(".")[0] == "builtins":
                    dyn.append("import builtins")   # round 13, F-1, F-2
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name.split(".")[0] in _MODULE_ROUTES:
                    dyn.append("import " + a.name)   # round 14b
        if isinstance(n, ast.ImportFrom) and n.level == 0 and (n.module or "").split(".")[0] in _MODULE_ROUTES:
            dyn.append("from %s import" % n.module)   # round 14b
        if isinstance(n, ast.ImportFrom):
            if n.level == 0 and (n.module or "").split(".")[0] == "builtins":
                dyn.append("from builtins import")   # round 13, F-1; round 14, AH-5: not `from .builtins`
            for a in n.names:
                if a.name in _DYNAMIC_CALLS + _DYNAMIC_NAMES + _FRAME_ROUTES:
                    dyn.append("an import of " + a.name)   # round 13, F-1; round 14, AH-1
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Name) and n.func.id == "setattr" and n.args and isinstance(n.args[0], ast.Name):
                touched.add(n.args[0].id)
    return touched, dyn


_TOUCHED, _DYN = _dynamic_scan(ast.parse(MAIN_SRC))


def _def_unsure(f, is_handler):
    decos = [d for d in f.decorator_list
             if not (is_handler and isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                     and d.func.attr == "exception_handler" and d.args and _is_rle(d.args[0]))]
    return (f.name in _MAIN_REBOUND or bool(decos) or f.name in _TOUCHED or bool(_DYN)
            or (not is_handler and _binds_name(handler[0], f.name)))



def _names(node):
    return ({n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
            | {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)})


def _params(f):
    """(name, default node or None) for each parameter of f."""
    a = f.args
    pos = a.posonlyargs + a.args
    defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    return list(zip([x.arg for x in pos], defaults)) + list(zip([x.arg for x in a.kwonlyargs], a.kw_defaults))


def _expand(base, body):
    out = set(base)
    for a in ast.walk(body):
        if isinstance(a, ast.Assign) and (_names(a.value) & out):
            out |= {t.id for t in a.targets if isinstance(t, ast.Name)}
    return out


parent = {}
for n in ast.walk(fn):
    for c in ast.iter_child_nodes(n):
        parent[c] = n
_COMPOSE = (ast.JoinedStr, ast.FormattedValue, ast.BinOp, ast.Call, ast.Attribute, ast.BoolOp, ast.IfExp)
_STOP = (ast.Dict, ast.List, ast.Tuple, ast.Set, ast.keyword, ast.stmt)


def _composed(const):
    child, n = const, parent.get(const)
    while n is not None and not isinstance(n, _STOP):
        # A call is composing only when the text is its receiver (`"...{n}".format(n=exc.detail)`); entered
        # through an argument, its other arguments sit BESIDE the text, like a dict's other values.
        if isinstance(n, ast.Call) and child is not n.func:
            return False
        if isinstance(n, _COMPOSE) and (_names(n) & ctx):
            return True
        child, n = n, parent.get(n)
    return False


def _returns_429(node):
    for r in ast.walk(node):
        if isinstance(r, ast.Return) and r.value is not None:
            for x in ast.walk(r.value):
                if isinstance(x, ast.Constant) and x.value == 429:
                    return True
                if isinstance(x, (ast.Name, ast.Attribute)) and "429" in (x.id if isinstance(x, ast.Name) else x.attr):
                    return True
                if (isinstance(x, ast.Attribute) and x.attr == "status_code" and isinstance(x.value, ast.Name)
                        and x.value.id in PARAMS):
                    return True
    return False


# Round 18 (cold review of 5e69003, AQ-1, AQ-2): a bare name is read as main.py's module-level string only when no
# code on this read binds it: not the handler, not a delegate, not a helper open on the read (a local assignment, a
# parameter, a loop or with target, a nested def, an import, a walrus, `global`). A helper that sets its own
# `_LIMIT_MSG` to the old text and returns it, beside a module `_LIMIT_MSG` with the new text, read as the new text
# (a false pass), and the reverse read as the old text (a false fail). Such a name is now unreadable, so F8 cannot
# judge (exit 2) and the reason names it. Every scope on the read is checked, not only the one that holds the name:
# this overmatches (exit 2), as the round-17 helper rule does.
_SHADOWED = set()


def _shadowed(name):
    scopes = list(globals().get("FNS", [])) + [_TOP_FNS[h] for h in globals().get("_HELPERS_OPEN", [])]
    if any(_binds_name(x, name) for x in scopes):
        _SHADOWED.add(name)
        return True
    return False


def _resolve_str(node):
    """The literal string a node holds: a string constant, a name main.py binds to a literal string, or
    `m.NAME` for a backend module main.py imports. None otherwise, and None for a name that the code on this read
    binds too (round 18, AQ-1)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in globals().get("SUBST", {}):
        return SUBST[node.id]
    if isinstance(node, ast.Name) and isinstance(_MAIN_LITERALS.get(node.id), str):
        return None if _shadowed(node.id) else _MAIN_LITERALS[node.id]
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        m = _MAIN_LITERALS.get(node.value.id)
        if isinstance(m, (_Module, type(_json))) and isinstance(m.__dict__.get(node.attr), str):
            return None if _shadowed(node.value.id) else m.__dict__[node.attr]
    return None


def _text_of(e, top=False):
    """The text an expression puts in the response, or None when this file cannot read it. A context value
    reads as "" (it is not the fixed text)."""
    if e is None:
        return ""
    if isinstance(e, ast.Constant):
        return e.value if isinstance(e.value, str) else ""
    s = _resolve_str(e)
    if s is not None:
        return s
    if isinstance(e, ast.Name) and e.id in UNREAD:
        return None
    if isinstance(e, (ast.Name, ast.Attribute)):
        return "" if _names(e) & ctx else None
    if isinstance(e, ast.Await):
        # Round 17 (cold review of cab760f, AN-3): `await _limit_text(request)` reads the helper, which must be async;
        # an Await of anything else is unreadable, as before
        return _helper_text(e.value, awaited=True) if _is_helper_call(e.value, top) else None
    parts = None
    if isinstance(e, ast.JoinedStr):
        parts = e.values
    elif isinstance(e, ast.FormattedValue):
        parts = [e.value]
    elif isinstance(e, ast.BinOp) and isinstance(e.op, ast.Add):
        parts = [e.left, e.right]
    elif isinstance(e, (ast.Dict,)):
        parts = e.values
    elif isinstance(e, (ast.List, ast.Tuple)):
        parts = e.elts
    elif isinstance(e, ast.BoolOp):
        parts = e.values
    elif isinstance(e, ast.IfExp):
        parts = [e.body, e.orelse]
    elif isinstance(e, ast.Call):
        args = list(e.args) + [k.value for k in e.keywords]
        if _is_helper_call(e, top):
            return _helper_text(e)  # a main.py function called inside the text: read one step (I-4)
        if ((isinstance(e.func, ast.Name) and e.func.id in ("dict", "str") and e.func.id not in _MAIN_LITERALS)
                or (isinstance(e.func, ast.Attribute) and e.func.attr in ("dumps", "loads")
                    and isinstance(e.func.value, ast.Name) and e.func.value.id not in ctx)):
            parts = args  # dict(detail="..."), str(...), json.dumps/loads(...) under any name: the text is in the arguments (N-3)
        elif isinstance(e.func, ast.Attribute) and _text_of(e.func.value) is not None:
            parts = [e.func.value] + args  # a method on readable text (`.format`, `.strip`)
        elif top and _plain_callee(e.func):
            parts = args  # the response itself: JSONResponse(status_code=429, content={...})
        elif top:
            # Round 18 (cold review of 5e69003, AQ-4): `return _limited(429, "new")` read only its arguments, while
            # `_limited`'s own body put the old text in the response; a method on a call's result
            # (`_resp(request).init_headers(...)`) did the same. Neither is read now (exit 2).
            # Round 19 (AU-1 to AU-3): the reason states the allow-list, not only the round-18 cases.
            return _refuse(_callee_root(e.func), "the 429 response is not built by a response class imported from "
                           "fastapi or starlette and bound by nothing else, and only such a class's arguments are read")
        else:
            return None  # any other call (a helper outside main.py, `lookup(request)`): unreadable, fails closed (I-4)
    if parts is None:
        return None
    texts = [_text_of(p) for p in parts]
    # Joined parts are joined as Python joins them, with nothing between (N-4: "ten " + "inquiries" is the phrase);
    # separate values (a dict's, a call's arguments) are kept apart by a space.
    sep = "" if isinstance(e, (ast.JoinedStr, ast.BinOp)) else " "
    return None if any(t is None for t in texts) else sep.join(texts)


_HELPERS_OPEN = []
# Round 17 (cold review of cab760f, AN-2): each main.py helper this file declined to read, and why, for the F8 reason
_REFUSED = set()


def _is_helper_call(c, top=False):
    """A call, by bare name, to a function defined at the top of main.py, read as a helper inside the text."""
    return (isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in _TOP_FNS and not top
            and c.func.id not in ("dict", "str"))


def _refuse(name, why):
    _REFUSED.add((name, why))
    return None


# Round 19 (cold review of f482ea4, AU-1 to AU-3): round 18 declined only a callee rooted at a main.py top-level def,
# so anything else was read as a response class: a JSONResponse subclass defined in main.py whose `__init__` or
# `render` sends the old text, a staticmethod, a def nested in the handler, a local alias of a main.py function, a
# function imported from another backend module, and `JSONResponse = _limited` at module level all passed F8 while the
# visitor got the old text. The rule is now an allow-list: the response is read by its arguments only when its callee
# is a name, or a dotted path from a name, that main.py binds ONLY by imports from fastapi or starlette (no relative
# import), whose last part is a class name ending in "Response", and that no code on this read and nothing in main.py
# binds otherwise. Anything else is declined and named (exit 2). Stated over-match: a correct fix that imports its
# response class from anywhere else (a backend module that re-exports it) exits 2.
_RESPONSE_PKGS = ("fastapi", "starlette")


def _plain_callee(f):
    """The response itself is read by its arguments only when its callee is a response class imported from fastapi
    or starlette and bound by nothing else (round 19, AU-1 to AU-3; replaces round 18's deny-list)."""
    attrs = []
    while isinstance(f, ast.Attribute):
        attrs.append(f.attr)
        f = f.value
    if not isinstance(f, ast.Name):
        return False
    imps = [(n, a) for n in ast.walk(_REG_TREE) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names
            if (a.asname or a.name.split(".")[0]) == f.id]
    if not imps:
        return False
    for n, a in imps:
        if isinstance(n, ast.ImportFrom) and (n.level or (n.module or "").split(".")[0] not in _RESPONSE_PKGS):
            return False
        if isinstance(n, ast.Import) and a.name.split(".")[0] not in _RESPONSE_PKGS:
            return False
        last = attrs[0] if attrs else (a.name if isinstance(n, ast.ImportFrom) else "")
        if not last.endswith("Response"):
            return False
    scopes = [_REG_TREE] + list(globals().get("FNS", [])) + [_TOP_FNS[h] for h in globals().get("_HELPERS_OPEN", [])]
    return not any(_binds_name(x, f.id, imports=False) for x in scopes)


def _callee_root(f):
    while isinstance(f, (ast.Attribute, ast.Call)):
        f = f.value if isinstance(f, ast.Attribute) else f.func
    return f.id if isinstance(f, ast.Name) else "a call"


def _binds_name(fn, name, imports=True):
    """True when `name` is bound anywhere inside fn (nested scopes included): assignment, def, class, lambda or def
    parameter, import (unless imports=False), for/with/except target, walrus, global/nonlocal, match capture."""
    for x in ast.walk(fn):
        if isinstance(x, ast.Name) and isinstance(x.ctx, (ast.Store, ast.Del)) and x.id == name:
            return True
        if isinstance(x, ast.arg) and x.arg == name:
            return True
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and x is not fn and x.name == name:
            return True
        if imports and isinstance(x, (ast.Import, ast.ImportFrom)) and any((a.asname or a.name.split(".")[0]) == name
                                                                            for a in x.names):
            return True
        if (isinstance(x, ast.ExceptHandler) and x.name == name) or (isinstance(x, (ast.Global, ast.Nonlocal)) and name in x.names):
            return True
        if (isinstance(x, (ast.MatchAs, ast.MatchStar)) and x.name == name) or (isinstance(x, ast.MatchMapping) and x.rest == name):
            return True
    return False


def _helper_text(call, awaited=False):
    """The text a call to a main.py function puts in the response: the texts of its returns, its parameters bound by
    this call as for a delegate (a literal is the text, context is context, anything else is unreadable). None when
    it cannot be read, or the helper calls itself or another past a few steps. (cold review of d27c29c, I-4)
    `awaited`: the call is the operand of an `await` (round 17, AN-3). Each refusal is recorded in _REFUSED (AN-2)."""
    global SUBST, UNREAD, ctx
    f = _TOP_FNS[call.func.id]
    if f.name in _HELPERS_OPEN or len(_HELPERS_OPEN) >= 4:
        return _refuse(f.name, "it calls itself, or helpers nest past four")
    # Read the def only when it IS what the name is at run time (cold review of 94a4783, I-3): the name is bound once,
    # by its own def (not in `_rebound`), the def has no decorator, and the name is bound nowhere inside the handler
    # or the delegate being read (a local def, lambda, assignment, import, loop or with target, walrus, parameter).
    # Round 16 (cold review of b530b70, AM-2): nor when main.py stores an attribute named like it anywhere
    # (`_holder.m._limit_text = old`), as for the handler and a delegate.
    # Round 17 (cold review of cab760f, AN-1): nor when the name is bound inside a helper already open on this read
    # (a parameter, local def, lambda, assignment or loop target of `_limit_text` named `_msg`): the call there is
    # to that binding, not to the top-level def. AN-3: an async helper is read only when awaited, a sync one only
    # when not (the other two would not give text at run time).
    # Every open helper is checked, not only the one whose body holds the call: an outer one's local binding cannot
    # reach a top-level def's lookup, so this overmatches (exit 2), and it costs nothing to keep it simple.
    in_open = [h for h in _HELPERS_OPEN if _binds_name(_TOP_FNS[h], f.name)]
    why = ("its name is rebound in main.py" if f.name in _MAIN_REBOUND
           else "it is decorated" if f.decorator_list
           else "its name is bound inside the handler or a delegate" if any(_binds_name(x, f.name) for x in FNS)
           else "its name is bound inside the helper %s" % in_open[0] if in_open
           else "main.py stores an attribute named like it" if f.name in _TOUCHED
           # Round 18 (cold review of 5e69003, AQ-3): a generator's text is what it yields, which this file does not
           # read (`"".join(_limit_text(request))` read as ""); a helper with no `return` of a value gives no text
           else "it yields" if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in _own_nodes(f))
           # Round 19 (AU-6): `return None` is no value either (the visitor got null; it read as "")
           else "it returns no value" if not any(isinstance(n, ast.Return) and n.value is not None
                                                 and not (isinstance(n.value, ast.Constant) and n.value.value is None)
                                                 for n in _own_nodes(f))
           else "it is async and not awaited" if isinstance(f, ast.AsyncFunctionDef) and not awaited
           else "it is awaited and not async" if awaited and not isinstance(f, ast.AsyncFunctionDef)
           else None)
    if why:
        return _refuse(f.name, why)
    ps = _params(f)
    bind = {nm: d for nm, d in ps}
    for (nm, _d), v in zip(ps, call.args):
        bind[nm] = v
    starred = any(isinstance(v, ast.Starred) for v in call.args) or any(k.arg is None for k in call.keywords)
    for k in call.keywords:
        if k.arg is not None:
            bind[k.arg] = k.value
    sub, unread, pctx = {}, set(), set()
    for nm, v in bind.items():
        if v is None or starred:
            unread.add(nm)
        elif _names(v) & ctx:
            pctx.add(nm)
        elif _resolve_str(v) is not None:
            sub[nm] = _resolve_str(v)
        else:
            unread.add(nm)
    saved = (SUBST, UNREAD, ctx)
    SUBST, UNREAD = sub, unread
    ctx = _expand(pctx | {"getenv", "environ", "settings"}, f)
    _HELPERS_OPEN.append(f.name)
    try:
        texts = []
        for r in (n for n in _own_nodes(f) if isinstance(n, ast.Return)):
            # `return await _other(x)` keeps its Await for a main.py helper (AN-3); any other Await is read through
            v = (r.value.value if isinstance(r.value, ast.Await) and not _is_helper_call(r.value.value)
                 else r.value)
            texts.append(_text_of(v))
    finally:
        _HELPERS_OPEN.pop()
        SUBST, UNREAD, ctx = saved
    return None if any(t is None for t in texts) else " ".join(texts)


# Which parameters are context (cold review of 3803d8e, I-1). The framework calls the handler with the request and
# the exception: a handler parameter with a literal-string default keeps that default, so it is the TEXT, not
# context. A delegate's parameter is what the handler's call gives it: context if the call passes context, the text
# if it passes a literal string (or leaves a literal default), and unreadable otherwise (a different literal on two
# calls, or anything else), which fails closed.
SUBST, UNREAD, PARAMS = {}, set(), set()
for _p, _d in _params(handler[0]):
    _lit = _resolve_str(_d) if _d is not None else None
    if _lit is not None:
        SUBST[_p] = _lit
    else:
        PARAMS.add(_p)
_hctx = _expand(PARAMS | {"getenv", "environ", "settings"}, handler[0])
for _f in FNS[1:]:
    _seen = {}
    for _c in [_delegate(r) for r in ast.walk(handler[0]) if isinstance(r, ast.Return)]:
        if not (isinstance(_c, ast.Call) and isinstance(_c.func, ast.Name) and _c.func.id == _f.name):
            continue
        _ps = _params(_f)
        _bind = {nm: d for nm, d in _ps}
        for (nm, _d), v in zip(_ps, _c.args):
            _bind[nm] = v
        _starred = any(isinstance(v, ast.Starred) for v in _c.args) or any(k.arg is None for k in _c.keywords)
        for k in _c.keywords:
            if k.arg is not None:
                _bind[k.arg] = k.value
        for nm, v in _bind.items():
            kind = ("?" if v is None or _starred else "ctx" if _names(v) & _hctx
                    else _resolve_str(v) if _resolve_str(v) is not None else "?")
            _seen.setdefault(nm, set()).add(kind)
    for nm, kinds in _seen.items():
        if "ctx" in kinds:
            PARAMS.add(nm)
        elif len(kinds) == 1 and "?" not in kinds:
            SUBST[nm] = next(iter(kinds))
        else:
            UNREAD.add(nm)
CONTEXT = PARAMS | {"getenv", "environ", "settings"}
ctx = _expand(CONTEXT, fn)


handler_strs = [(n, s) for n in ast.walk(fn) for s in [_resolve_str(n)] if s is not None]
phrase_consts = [n for n, s in handler_strs if _SIGNING_RE.search(_visible(s)) or _TEN_RE.search(_visible(s))]
rets_429 = [r for r in ast.walk(fn) if isinstance(r, ast.Return) and r.value is not None and _returns_429(r)]
_SHADOWED.clear()  # name only what the F8 read itself met (round 18)
texts_429 = [_text_of(_delegate(r), top=True) for r in rets_429]
text_read = bool(texts_429) and all(t is not None for t in texts_429)
f8_text = " ".join(t for t in texts_429 if t)
reworded = text_read and not (_SIGNING_RE.search(_visible(f8_text)) and _TEN_RE.search(_visible(f8_text)))
composed = any(_composed(c) for c in phrase_consts)
# A conditional EXPRESSION counts only through (a), when it holds the phrase: one elsewhere in the handler
# says nothing about the text.
branched = any(isinstance(n, ast.If) and (_names(n.test) & ctx)
               and any(_returns_429(b) for b in n.body + n.orelse)
               for n in ast.walk(fn))
uses_context = composed or branched
names = sorted(ctx & set().union(*[_names(n) for n in ast.walk(fn)]))
# A 429 text this file could not read is a could-not-judge failure (exit 2), not a judged fault (cold review of
# 94a4783, I-3): a text read as unreadable may be the new one. A text it read keeps today's judged verdict.
_DEFS_UNSURE = sorted({f.name for i, f in enumerate(FNS) if _def_unsure(f, i == 0)})
_F8_OK = (uses_context or reworded) and not _DEFS_UNSURE
check("F8: the 429 text varies with who was limited or the configured limit, or does not say "
      "'signing in' and 'ten inquiries' to everyone",
      _F8_OK,
      ("read by a def that may not be what runs (rebound, decorated, stored to, deleted, or bound in the handler%s): %s; "
       % ("; main.py uses %s (this file reads names, not what they are bound to; a leading dot is an attribute), so "
          "a fix that uses one exits 2" % "/".join(sorted(set(_DYN))) if _DYN else "",
          ", ".join(_DEFS_UNSURE)) if _DEFS_UNSURE else "")
      + ("" if text_read or _F8_OK else "the 429 text could not be read here%s%s; " % (
          " (main.py helper not read: %s)" % "; ".join("%s, %s" % x for x in sorted(_REFUSED)) if _REFUSED else "",
          " (a name main.py binds to a string is bound again in the code read: %s)" % ", ".join(sorted(_SHADOWED))
          if _SHADOWED else ""))
      + "composed=%s branched=%s 429 text read=%s (returns: %d) context names in handler: %s"
      % (composed, branched, text_read, len(rets_429), names),
      could_not=not _F8_OK and (not text_read or bool(_DEFS_UNSURE)))

# ----------------------------------------------------------------------------------------------
EXPECTED_CHECKS = 12
print("\nFAULT REGISTER: %d checks, %d fail (each expected to fail until its fault is fixed)" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d. A suite that silently stops running checks "
          "reports zero failures." % (EXPECTED_CHECKS, checks))
    sys.exit(2)
if failures:
    print("failing: %s" % "; ".join(failures))
if could_not_run:
    print("REGISTER COULD NOT JUDGE: %d check(s) could not run; exit 2" % len(could_not_run))
    sys.exit(2)
sys.exit(1 if failures else 0)
