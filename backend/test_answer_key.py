"""Born-tests: the structured answer spends the visitor's own OpenRouter key
(RULING_20261220y item 2).

    python -B backend/test_answer_key.py

Before this change client GillAnswerLM (baml_src/gill_answer.baml) named
env.OPENROUTER_API_KEY, the signed-in key, for every visitor, so with
GILL_STRUCTURED_ANSWER on, anonymous answers spent the signed-in key. The DSPy
path already chose lm_auth / lm_anon per request.

No model is called and nothing leaves the process. The key reaches a recording
stand-in for baml_py.ClientRegistry; the BAML call itself is a stand-in that
stops the answer there. One test builds the real ClientRegistry, offline, to show
it accepts the client the code describes.

Each kind of visitor, with the structured flag ON, through GroundedGillBot.forward:
  - signed in                          -> OPENROUTER_API_KEY
  - anonymous                          -> OPENROUTER_API_KEY_ANON
  - anonymous, OPENROUTER_API_KEY_ANON unset -> OPENROUTER_API_KEY (the fallback
    main.py's lm_anon has; its startup line "Dual Keys Active: False" says so)
main.py cannot be imported here (Weaviate, DSPy LMs), so its wiring is read as
comment-stripped source, the convention of test_stage_health.py.

Not covered: that OpenRouter bills the key sent. That is OpenRouter's side; the
passive status's per-key usage (backend/answer_status.py on 0.3.5) is the live
witness.
"""
from __future__ import annotations

import ast
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _ROOT)

from backend import bot as bot_module  # noqa: E402
from backend import structured_answer as sa  # noqa: E402

EXPECTED_TEST_COUNT = 9

SIGNED_IN_KEY = "TESTONLY-signed-in-key"
ANON_KEY = "TESTONLY-anon-key"
_ENV = ("OPENROUTER_API_KEY", "OPENROUTER_API_KEY_ANON", "GILL_STRUCTURED_ANSWER")


class _Stop(Exception):
    """Raised by the stand-in BAML call: the answer stops once the key is chosen."""


class _RecordingRegistry:
    made = []

    def __init__(self):
        self.clients = {}
        self.primary = None
        _RecordingRegistry.made.append(self)

    def add_llm_client(self, name, provider, options, retry_policy=None):
        self.clients[name] = (provider, dict(options), retry_policy)

    def set_primary(self, name):
        self.primary = name


class _StandInBaml:
    def __init__(self):
        self.calls = []

    def GenerateGillAnswer(self, **kwargs):
        self.calls.append(kwargs)
        raise _Stop()


def _answer_as(signed_in, env):
    """Run GroundedGillBot.forward with the flag ON under `env`; return the
    (provider, options) of the client the BAML call was given."""
    saved = {k: os.environ.get(k) for k in _ENV}
    saved_reg, saved_baml = sa.ClientRegistry, sa.baml_async
    stand_in = _StandInBaml()
    _RecordingRegistry.made = []
    try:
        for k in _ENV:
            os.environ.pop(k, None)
        os.environ.update(env)
        os.environ["GILL_STRUCTURED_ANSWER"] = "1"
        sa.ClientRegistry, sa.baml_async = _RecordingRegistry, stand_in
        bot = bot_module.GroundedGillBot()
        chunk = {"citation": "[Vol 7, p. 1]", "verse_ref": "", "text": "x"}
        try:
            bot.forward(question="q", context_chunks=[chunk], available_books="Matthew",
                        signed_in=signed_in)
        except _Stop:
            pass
        else:
            raise AssertionError("the structured path was not taken with the flag on")
    finally:
        sa.ClientRegistry, sa.baml_async = saved_reg, saved_baml
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    assert len(stand_in.calls) == 1, stand_in.calls
    reg = stand_in.calls[0]["baml_options"]["client_registry"]
    assert reg is _RecordingRegistry.made[-1], "the call did not carry the registry built for it"
    assert reg.primary == sa.ANSWER_CLIENT_NAME and set(reg.clients) == {sa.ANSWER_CLIENT_NAME}
    provider, options, retry = reg.clients[sa.ANSWER_CLIENT_NAME]
    return provider, options


BOTH = {"OPENROUTER_API_KEY": SIGNED_IN_KEY, "OPENROUTER_API_KEY_ANON": ANON_KEY}


# ---- one test per kind of visitor, flag ON, through the bot ----------------------

def test_signed_in_visitor_spends_the_signed_in_key():
    _, options = _answer_as(True, BOTH)
    assert options["api_key"] == SIGNED_IN_KEY, options["api_key"]


def test_anonymous_visitor_spends_the_anonymous_key():
    _, options = _answer_as(False, BOTH)
    assert options["api_key"] == ANON_KEY, options["api_key"]


def test_anonymous_visitor_without_an_anonymous_key_falls_back_to_the_signed_in_key():
    _, options = _answer_as(False, {"OPENROUTER_API_KEY": SIGNED_IN_KEY})
    assert options["api_key"] == SIGNED_IN_KEY, options["api_key"]


def test_a_caller_that_names_no_visitor_gets_the_anonymous_key():
    # forward's default: leaving signed_in out spends the capped key.
    saved = sa.answer_key
    seen = []
    try:
        sa.answer_key = lambda signed_in: seen.append(signed_in) or ANON_KEY
        _RecordingRegistry.made = []
        os.environ["GILL_STRUCTURED_ANSWER"] = "1"
        sa_reg, sa_baml = sa.ClientRegistry, sa.baml_async
        sa.ClientRegistry, sa.baml_async = _RecordingRegistry, _StandInBaml()
        try:
            bot_module.GroundedGillBot().forward(
                question="q", context_chunks=[{"citation": "c", "verse_ref": "", "text": "x"}],
                available_books="Matthew")
        except _Stop:
            pass
        finally:
            sa.ClientRegistry, sa.baml_async = sa_reg, sa_baml
            os.environ.pop("GILL_STRUCTURED_ANSWER", None)
    finally:
        sa.answer_key = saved
    assert seen == [False], seen


# ---- the per-visitor client is GillAnswerLM with another key ----------------------

def _strip(src):
    # A BAML comment is // at a line start or after whitespace; the // inside
    # "https://..." follows a colon and is kept.
    return "\n".join(re.sub(r"(^|\s)//.*$", "", l) for l in src.splitlines())


def test_client_options_equal_GillAnswerLM_in_the_baml_except_the_key():
    with open(os.path.join(_ROOT, "baml_src", "gill_answer.baml"), encoding="utf-8") as f:
        src = _strip(f.read())
    m = re.search(r"client<llm>\s+GillAnswerLM\s*\{(.*?)\n\}", src, re.S)
    assert m, "client GillAnswerLM not found in baml_src/gill_answer.baml"
    block = m.group(1)
    prov = re.search(r"^\s*provider\s+(\S+)\s*$", block, re.M)
    assert prov and prov.group(1) == sa.ANSWER_CLIENT_PROVIDER, prov and prov.group(1)
    # A retry policy added to GillAnswerLM must be carried here too: fail until it is.
    assert not re.search(r"^\s*retry_policy\b", block, re.M), "GillAnswerLM gained a retry_policy"
    opts = re.search(r"options\s*\{(.*?)\}", block, re.S)
    assert opts, block
    found = {}
    for line in opts.group(1).splitlines():
        line = line.strip()
        if not line:
            continue
        k, v = line.split(None, 1)
        found[k] = v.strip()
    assert found.pop("api_key") == "env.OPENROUTER_API_KEY", "GillAnswerLM's key changed; re-read item 2"
    want = {k: (v if isinstance(v, (int, float)) else '"%s"' % v)
            for k, v in sa.ANSWER_CLIENT_OPTIONS.items()}
    assert set(found) == set(want), (sorted(found), sorted(want))
    for k, v in want.items():
        if isinstance(v, float):
            assert float(found[k]) == v, (k, found[k], v)
        else:
            assert found[k] == v, (k, found[k], v)


def test_the_real_ClientRegistry_accepts_the_client_offline():
    saved = {k: os.environ.get(k) for k in _ENV}
    try:
        os.environ.update(BOTH)
        for signed_in in (True, False):
            reg = sa.answer_client(signed_in)
            assert type(reg).__name__ == "ClientRegistry", type(reg)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_generate_refuses_a_call_that_does_not_say_which_visitor():
    try:
        sa.generate(context="c", question="q", available_books="b")
    except TypeError:
        return
    raise AssertionError("generate() accepted a call without signed_in")



def test_test_options_without_a_registry_are_refused():
    """baml_options is for tests. Without a client_registry the call would fall
    back to GillAnswerLM, which spends the signed-in key, so it is refused before
    any call is made."""
    try:
        sa.generate(context="c", question="q", available_books="b", signed_in=False,
                    baml_options={})
    except ValueError:
        return
    raise AssertionError("generate() accepted baml_options without a client_registry")

# ---- main.py's wiring, read as comment-stripped source ----------------------------

def test_main_decides_the_visitor_once_and_hands_it_to_the_bot():
    with open(os.path.join(_HERE, "main.py"), encoding="utf-8") as f:
        source = f.read()
    code = "\n".join(l for l in source.splitlines() if not l.lstrip().startswith("#"))
    decision = 'signed_in = bool(getattr(request.state, "user_id", None))'
    calls = re.findall(r"asyncio\.to_thread\(bot,[^\n]*\)", code)
    assert len(calls) == 1, calls
    assert "signed_in=signed_in" in calls[0], calls[0]
    # The answer path decides once: counted inside the one function that calls the bot (by ast).
    tree = ast.parse(source)
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    def body_code(fn):
        seg = ast.get_source_segment(source, fn) or ""
        return "\n".join(l for l in seg.splitlines() if not l.lstrip().startswith("#"))
    callers = [n for n, fn in funcs.items() if re.search(r"asyncio\.to_thread\(bot,", body_code(fn))]
    assert len(callers) == 1, callers
    search_code = body_code(funcs[callers[0]])
    assert search_code.count(decision) == 1, search_code.count(decision)
    assert search_code.count("target_lm = lm_auth if signed_in else lm_anon") == 1
    assert code.count("target_lm = lm_auth if signed_in else lm_anon") == 1
    # F8 (#117): the 429 handler reads the same state to choose its sentence. It chooses no LM and no key. Any
    # other copy of the decision outside these two functions fails here.
    outside = [n for n, fn in funcs.items() if n not in (callers[0], "custom_rate_limit_handler")
               and decision in body_code(fn)]
    assert outside == [], outside
    assert code.count(decision) == search_code.count(decision) + (
        body_code(funcs["custom_rate_limit_handler"]).count(decision) if "custom_rate_limit_handler" in funcs else 0)
    # The test that chose the LM is gone: one decision, not two that can part.
    assert "lm_auth if (hasattr(request.state" not in code


if __name__ == "__main__":
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    if len(fns) != EXPECTED_TEST_COUNT:
        print("expected %d tests, found %d" % (EXPECTED_TEST_COUNT, len(fns)))
        sys.exit(1)
    failed = []
    for name, fn in fns:
        try:
            fn()
            print(f"  ok   {name}")
        except Exception as e:
            print(f"  FAIL {name}: {type(e).__name__}: {e}")
            failed.append(name)
    print("")
    print(f"{len(fns) - len(failed)}/{len(fns)} passed")
    sys.exit(1 if failed else 0)
