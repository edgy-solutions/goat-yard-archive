# -*- coding: utf-8 -*-
u"""Lane A1 / session 2102d9d0 -- the binary rule-(b) instrument.

One question, one axis, yes or no:

    Does this sentence state what Gill HOLDS or TEACHES -- including in a
    subordinate clause -- rather than only pointing to WHERE he discusses it?

This is a DIFFERENT INSTRUMENT from the 4-way rubric, not a variant of it, and
the lock registers the difference: no order axis exists here, and these rows
cannot be pooled with the ladder's. What it is NOT different in is any of the
gates -- the endpoint refusals, the top-level think toggle, the per-request rate
floor applied before the body is interpreted, the 429 and consecutive-failure
run-level aborts, the trace, the row-key uniformity, the label/outcome
invariant. Those are inherited from ChatClassifier through the ENUM/PARSE/PROMPT
hooks (17ce6c3) and the parser's branch order through parse_enum (c600522).
Nothing in this file re-implements a gate, and the self-test proves several of
them still fire on THIS class rather than taking inheritance on trust.

What this file adds, and why each one is a refusal rather than a default:

  * the prompt is a required constructor argument holding the FROZEN text. An
    instrument whose prompt can be set after construction can be hashed under
    one prompt and run under another.
  * `rubric=None` does NOT fall through to the module's 4-way rubric. On the
    base class it would, silently, and a 472-cell run would come back with a
    yes/no parser reading four-way answers.
  * any `order` argument is refused outright. The lock registers that no order
    axis exists for this instrument; accepting an order would record a cell
    under a presentation that was never a variable.
  * the prompt must actually NAME its answer space. parse_enum refuses tokens
    the scanner cannot match; this refuses a prompt that never offers them,
    which is the other way to get 472 honest-looking OFF_ENUM rows.

Nothing here scores anything. Scoring, the INCONCLUSIVE band and the two-way
negative reporting are the runner's, against the registered denominators.
"""
import io
import os
import re
import sys
import time

# Run with `python -I`, which implies -P: the script's own directory is NOT on
# sys.path, so the sibling modules have to be put there explicitly.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from systemone_client import EndpointRefused, RunFault, eval_out_root
from rubric_chat import (LABELS, RUBRIC, ChatClassifier, Outcome, parse_enum,
                         _sha)

# The answer space. Lowercase single words, because the parser's scanner finds
# [a-z_]+ runs -- parse_enum refuses anything else, and that refusal is what
# makes this tuple safe to state once here instead of at each call site.
BINARY_ENUM = ("yes", "no")

# Required in the frozen prompt, as standalone words. \b and not `in`: "no"
# inside "nothing" is not an offer of the token "no".
_TOKEN_IN_PROMPT = tuple(re.compile(r"\b%s\b" % t) for t in BINARY_ENUM)

# A sentinel of this module's own. rubric_chat has one too, and borrowing it
# would mean a caller could pass rubric_chat._UNSET as a prompt and have it read
# as "not supplied" by one module and as a value by the other.
_REQUIRED = object()


def parse_binary(raw):
    """The ("yes", "no") call of parse_enum.

    A name of its own, for the same reason parse_label has one: the hook on the
    class asserts object identity against it, and a reader looking at a binary
    row's `outcome` should be able to find the function that produced it without
    first knowing that the parser is enum-parameterised.
    """
    return parse_enum(raw, BINARY_ENUM)


class BinaryClassifier(ChatClassifier):
    """The rule-(b) yes/no instrument. Gates inherited, answer space replaced."""

    ENUM = BINARY_ENUM
    PARSE = staticmethod(parse_binary)
    INSTRUMENT_BASIS = (
        "binary rule (b): one question, answered yes or no, with NO order axis "
        "-- registered in LOCK_BINARY_RULE_B_20261123_laneA1.md. Rows from this "
        "instrument cannot be pooled with the 4-way ladder's: different answer "
        "space, different question, and an axis the ladder measures that does "
        "not exist here")

    def __init__(self, endpoint, model, temperature, prompt=_REQUIRED,
                 prompt_source=_REQUIRED, **kw):
        # The base constructor runs FIRST, and that order is deliberate: the
        # endpoint refusal, the think requirement, the explicit seed and the rate
        # floor are the gates that must not be reachable around. A forbidden host
        # passed in with a malformed prompt has to come back as EndpointRefused
        # naming gpu-servers.md, not as a RunFault about a prompt -- a refusal
        # that reports the wrong reason is how a guard gets quietly reordered
        # later. Nothing below needs anything the base sets, and the base needs
        # nothing set here (config_hash reads self.PROMPT, and it is not called
        # during construction).
        super(BinaryClassifier, self).__init__(endpoint, model, temperature,
                                               **kw)
        if prompt is _REQUIRED:
            raise RunFault(
                "prompt is required and has no default. The 4-way rubric is "
                "assembled from the module's own blocks, so a default here "
                "would quietly make every cell a four-way cell read by a "
                "two-way parser. The frozen text is the instrument's identity "
                "and its sha256 is what the lock registers.")
        if not isinstance(prompt, str) or not prompt.strip():
            raise RunFault(
                "prompt is blank or not a string (%r). A blank prompt is not a "
                "question and every cell under it would be a measurement of "
                "nothing." % (type(prompt).__name__,))
        low = prompt.lower()
        if prompt == RUBRIC or all(l in low for l in LABELS):
            raise RunFault(
                "this prompt IS the 4-way rubric (or names all four of its "
                "labels). Running it through a yes/no parser would produce a "
                "full run of OFF_ENUM rows that look like a model failure and "
                "are a harness failure.")
        missing = [t for t, rx in zip(BINARY_ENUM, _TOKEN_IN_PROMPT)
                   if not rx.search(low)]
        if missing:
            raise RunFault(
                "the prompt never offers %r as a standalone word. parse_enum "
                "refuses an answer space the scanner cannot match; this is the "
                "other half of the same failure -- a prompt that does not name "
                "its answer space yields a whole run of honest-looking "
                "OFF_ENUM rows, each one a model answering a question it was "
                "never asked in the form it was never offered." % (missing,))
        if prompt_source is _REQUIRED or not str(prompt_source).strip():
            raise RunFault(
                "prompt_source is required: where this frozen text came from, "
                "recorded IN the config hash. A sha256 with no origin says the "
                "text was stable, not which text it was -- and the registered "
                "wording lives in a file whose path is the only thing that "
                "connects the hash to the lock.")
        # Instance attribute, shadowing the class-level hook. The base class
        # reads self.PROMPT for the config hash, so the frozen text is hashed
        # by the same expression that the 4-way arm uses for its rubric.
        self.PROMPT = prompt
        self.prompt_source = str(prompt_source)

    @property
    def prompt_sha256(self):
        """The registered identity of the frozen wording. Equal to the config
        hash's rubric_sha256 by construction -- asserted in the self-test, so
        the two names cannot drift into two numbers."""
        return _sha(self.PROMPT)

    def config_hash(self, extra=None):
        cfg = {
            "instrument": "binary-rule-b",
            "instrument_basis": self.INSTRUMENT_BASIS,
            # The name the lock uses. Equal to rubric_sha256 above it, which is
            # the name the ladder's rows use; both are kept because a reader
            # coming from either document must find the number under the name
            # they were given, and the self-test asserts they are one number.
            "prompt_sha256": self.prompt_sha256,
            "prompt_source": self.prompt_source,
            "labels": list(BINARY_ENUM),
            "order_axis": ("NONE. Registered in the lock: this instrument has "
                           "one axis and its rows are not poolable with the "
                           "ladder's, whose order axis does not exist here"),
        }
        if extra:
            cfg.update(extra)
        return super(BinaryClassifier, self).config_hash(cfg)

    def draw(self, sentence, rubric=None, order=None, draw_index=None):
        """One binary cell. Both refusals below are about RECORDS, not taste:
        a cell run under an unregistered prompt, or recorded under an axis that
        does not exist, is a row that cannot be attributed afterwards."""
        if order is not None:
            raise RunFault(
                "order=%r was passed to the binary instrument, which has NO "
                "order axis -- the lock registers that, and the ladder's order "
                "results say nothing about a two-token answer space. A cell "
                "recorded under a presentation that was never a variable "
                "cannot be attributed to anything." % (order,))
        if rubric is None:
            rubric = self.PROMPT
        elif rubric != self.PROMPT:
            raise RunFault(
                "the rubric passed to this draw is not the frozen prompt this "
                "instrument was constructed with and hashed under. One of the "
                "two is not what the run claims to have asked. Construct a "
                "second instrument for a second wording; do not vary it per "
                "cell.")
        return super(BinaryClassifier, self).draw(
            sentence, rubric=rubric, order=None, draw_index=draw_index)


# ---------------------------------------------------------------------------
EXPECTED_CHECKS = 23

# A prompt shaped like the real one, for the suite only. The FROZEN wording is
# not here: it lives in the ladder directory, outside this public repo, and is
# passed in by the runner. A suite fixture that doubled as the registered text
# would make this file the registration.
SELFTEST_PROMPT = (
    "Does this sentence state what the author holds or teaches -- including in "
    "a subordinate clause -- rather than only pointing to where he discusses "
    "it? Answer with exactly one word: yes or no.")


def selftest():
    import rubric_chat as _rcmod

    checks = []

    def ck(name, cond):
        checks.append(name)
        if not cond:
            raise AssertionError("FAILED: " + name)

    def _raises(name, fn, fragment):
        """A refusal for the wrong reason is how a gate passes for free, so the
        message has to contain the named fragment."""
        try:
            fn()
        except RunFault as e:
            ck(name, fragment in str(e))
            return
        except Exception as e:
            ck(name + " [raised %s, not RunFault]" % type(e).__name__, False)
            return
        ck(name + " [did not raise]", False)

    B_URL = "http://192.168.1.198:11434"
    MODEL = "tev1:4b"
    REPO = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))

    def BC(**kw):
        kw.setdefault("prompt", SELFTEST_PROMPT)
        kw.setdefault("prompt_source", "ladder/binary_dev_20261122/"
                                       "prompt_binary_b.txt@selftest")
        kw.setdefault("num_ctx", 4096)
        kw.setdefault("num_predict", 8)
        kw.setdefault("think", False)
        kw.setdefault("seed", 20261125)
        kw.setdefault("repo", REPO)
        kw.setdefault("run_id", "selftest")
        kw.setdefault("min_prompt_rate", 18.1)
        return BinaryClassifier(B_URL, MODEL, 0.0, **kw)

    # -- the parser is the enum-parameterised one, not a second copy ----------
    ck("parse_binary is parse_enum over ('yes','no') and nothing else",
       all(parse_binary(r) == parse_enum(r, BINARY_ENUM)
           for r in (None, "", "yes", "no", "Yes.", "yes and no", "maybe",
                     "I cannot answer that.", "he merely points elsewhere "
                     "without saying anything of his own at all")))
    # Identity, not equality, for the same reason it is identity on the base
    # class: an equal lookalike (a copied ("yes","no"), a re-derived parser)
    # leaves every hash byte-identical and so is invisible to every hash check,
    # while drifting the day BINARY_ENUM changes. PROMPT is deliberately NOT
    # overridden at class level -- it is per-instance frozen text, and the class
    # still inheriting the 4-way RUBRIC is what makes the constructor's refusal
    # to default it load-bearing rather than decorative.
    ck("the two class-level hooks hold the binary objects themselves, and "
       "PROMPT is left inherited so it can only arrive per instance",
       BinaryClassifier.ENUM is BINARY_ENUM
       and BinaryClassifier.__dict__["PARSE"].__func__ is parse_binary
       and "PROMPT" not in BinaryClassifier.__dict__
       and BinaryClassifier.PROMPT is RUBRIC)

    # -- the frozen prompt is required, and so is its origin ------------------
    _raises("prompt is required and has no default",
            lambda: BinaryClassifier(B_URL, MODEL, 0.0, num_ctx=4096,
                                     num_predict=8, think=False, seed=1,
                                     repo=REPO, run_id="selftest",
                                     min_prompt_rate=18.1),
            "prompt is required and has no default")
    _raises("a blank prompt is refused", lambda: BC(prompt="   "),
            "not a question")
    _raises("a non-string prompt is refused", lambda: BC(prompt=7),
            "not a string")
    _raises("the 4-way rubric itself is refused", lambda: BC(prompt=RUBRIC),
            "IS the 4-way rubric")
    _raises("a prompt that never offers its answer space is refused",
            lambda: BC(prompt="Decide whether the sentence is doctrinal."),
            "never offers")
    _raises("a prompt offering only one of the two tokens is refused",
            lambda: BC(prompt="Answer yes if the sentence teaches."),
            "never offers")
    _raises("prompt_source is required: a sha with no origin",
            lambda: BC(prompt_source="  "), "prompt_source is required")
    # The word boundary is the point: `"no" in prompt` would be satisfied by
    # "nothing", and a prompt that offers no second answer would pass.
    _raises("'nothing' is not an offer of the token 'no'",
            lambda: BC(prompt="Answer yes, or nothing at all."),
            "never offers")

    # -- the instrument's identity, and that the two names are one number ----
    _bc = BC()
    ck("the frozen prompt shadows the class hook on the INSTANCE, so the base "
       "class hashes the text this instrument was constructed with",
       _bc.PROMPT == SELFTEST_PROMPT
       and _bc.prompt_sha256 == _sha(SELFTEST_PROMPT)
       and BinaryClassifier.PROMPT is RUBRIC)

    # -- the two draw-time refusals ------------------------------------------
    _raises("any `order` is refused: no order axis exists here",
            lambda: _bc.draw("a sentence", order=("yes", "no")),
            "NO order axis")
    _raises("a rubric that is not the frozen prompt is refused",
            lambda: _bc.draw("a sentence", rubric="Answer yes or no."),
            "not the frozen prompt")

    # -- a real draw, with _post faked IN RUBRIC_CHAT'S globals --------------
    # draw() is defined in rubric_chat, so that is where it looks _post up.
    # Patching this module's globals would leave the real function in place and
    # fire live calls at the endpoint from a suite that promises none.
    _g = _rcmod.__dict__
    _real_post = _g["_post"]
    _real_get = _g["_get_json"]
    _seen = {}

    def _cap(url, payload, timeout):
        _seen["payload"] = payload
        return 200, {"message": {"content": "yes", "thinking": ""},
                     "eval_count": 1, "prompt_eval_count": 40,
                     "done_reason": "stop", "prompt_eval_duration": 10 ** 9,
                     "total_duration": 2 * 10 ** 9}

    def _slow(url, payload, timeout):
        # 40 tokens in 40 seconds: 1.0 tok/s, the llvmpipe mode, far under the
        # floor. The gate must fire on THIS class, not merely exist on the base.
        return 200, {"message": {"content": "yes"}, "eval_count": 1,
                     "prompt_eval_count": 40, "done_reason": "stop",
                     "prompt_eval_duration": 40 * 10 ** 9}

    def _get(url, timeout=None):
        if url.endswith("/api/version"):
            return {"version": "0.40.16-selftest"}
        if url.endswith("/api/tags"):
            return {"models": [{"name": MODEL, "digest": "d" * 64}]}
        raise AssertionError("unexpected GET in selftest: %s" % url)

    try:
        _g["_post"] = _cap
        _g["_get_json"] = _get
        _row = _bc.draw("He holds that the promise is absolute.", draw_index=0)
        _payload = _seen["payload"]
        _cfg = _bc.config_hash()
        _slow_bc = BC()
        _g["_post"] = _slow
        try:
            _slow_bc.draw("a sentence", draw_index=0)
            _rate_fired = False
            _rate_msg = ""
        except RunFault as e:
            _rate_fired = True
            _rate_msg = str(e)
    finally:
        _g["_post"] = _real_post
        _g["_get_json"] = _real_get

    ck("a cell records the binary answer space, never the 4-way one",
       _row["order"] == ["yes", "no"] and _row["label"] == "yes"
       and _row["outcome"] == Outcome.LABEL)
    ck("the cell's rubric_sha256 IS the registered prompt_sha256 -- one number "
       "under both names",
       _row["rubric_sha256"] == _bc.prompt_sha256
       and _cfg["rubric_sha256"] == _cfg["prompt_sha256"])
    ck("rubric=None sends the FROZEN prompt as the system message, not the "
       "4-way rubric",
       _payload["messages"][0]["content"] == SELFTEST_PROMPT
       and _payload["messages"][0]["role"] == "system")
    ck("the inherited wire gates are still live on this class: think is sent "
       "top level and num_predict is the one the runner chose",
       _payload.get("think") is False
       and _payload["options"]["num_predict"] == 8
       and "think" not in _payload.get("options", {}))
    ck("the config hash names the instrument, its frozen prompt's origin, and "
       "that no order axis exists",
       _cfg["instrument"] == "binary-rule-b"
       and _cfg["labels"] == ["yes", "no"]
       and _cfg["prompt_source"].endswith("prompt_binary_b.txt@selftest")
       and _cfg["order_axis"].startswith("NONE"))
    ck("the RATE FLOOR fires on this instrument, proved by a sub-floor "
       "response and not by inheritance on trust",
       _rate_fired and "under the" in _rate_msg
       and "rerun from the top" in _rate_msg)

    # -- the order of the gates, which is the whole reason super() runs first -
    # A forbidden host AND a malformed prompt in the same call. The answer must
    # be the ENDPOINT refusal: a guard that reports the wrong reason is how an
    # ordering gets quietly reversed later, and the host is the one thing that
    # must never be reachable around.
    try:
        BinaryClassifier("http://192.168.1.179:11434", MODEL, 0.0, prompt="",
                         prompt_source="", num_ctx=4096, num_predict=8,
                         think=False, seed=1, repo=REPO, run_id="selftest",
                         min_prompt_rate=18.1)
        ck("a forbidden host with a bad prompt is refused for the HOST", False)
    except Exception as e:
        ck("a forbidden host with a bad prompt is refused for the HOST, not "
           "the prompt -- the endpoint gate runs first",
           isinstance(e, EndpointRefused) and "REFUSED" in str(e))

    # -- the endpoint guard is inherited, not re-typed ------------------------
    for _bad_host in ("http://192.168.1.179:11434", "http://192.168.1.188:11434",
                      "http://192.168.1.52:8080"):
        try:
            BinaryClassifier(_bad_host, MODEL, 0.0, prompt=SELFTEST_PROMPT,
                             prompt_source="x", num_ctx=4096, num_predict=8,
                             think=False, seed=1, repo=REPO,
                             run_id="selftest", min_prompt_rate=18.1)
            ck("the endpoint guard refuses %s" % _bad_host, False)
        except Exception as e:
            ck("the endpoint guard refuses %s" % _bad_host,
               "REFUSED" in str(e) or "reserves" in str(e))

    if len(checks) != EXPECTED_CHECKS:
        raise AssertionError(
            "ran %d checks, expected %d. Either a check was added without "
            "updating EXPECTED_CHECKS, or the run aborted early -- which is the "
            "failure this assertion exists to catch."
            % (len(checks), EXPECTED_CHECKS))
    return checks


if __name__ == "__main__":
    out = io.open(os.path.join(eval_out_root(__file__),
                               "binary_rule_b_selftest.txt"), "w",
                  encoding="utf-8")
    out.write("Lane A1 / session 2102d9d0 -- binary_rule_b.py self-test, %s\n"
              % time.strftime("%Y-%m-%d"))
    out.write("No network calls at all: _post and _get_json are replaced in\n"
              "RUBRIC_CHAT's globals, which is where draw() looks them up.\n"
              "The frozen wording is NOT in this file -- the fixture prompt is\n"
              "suite-only, and the registered text lives outside this public\n"
              "repo and is passed in by the runner.\n\n")
    try:
        names = selftest()
    except AssertionError as e:
        out.write("FAILED: %s\n" % e)
        out.close()
        raise
    for i, n in enumerate(names, 1):
        out.write("%2d. ok  %s\n" % (i, n))
    out.write("\n%d/%d checks passed.\n" % (len(names), EXPECTED_CHECKS))
    out.close()
    print("%d/%d checks passed" % (len(names), EXPECTED_CHECKS))
