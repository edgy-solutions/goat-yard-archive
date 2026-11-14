"""Layer-3 classifier harness for GENERATING models: rubric as a prompt.

The decision route (`/v1/systemone`) is closed for this task -- option position
moved p(attribution) 2-40x more than the attribution/locator distinction did, and
the design arm failed its own wrong-verse control. This harness is the replacement
arm, and it is deliberately NOT the same measurement on new models. Four things
differ, and each one is a line of code here rather than a note in a report:

1. A CALL IS A DRAW, NOT A MEASUREMENT. `/v1/systemone` returned
   `output_tokens: 0` -- a logit read, no sampling, so one call per cell WAS the
   quantity. A generating model samples. One call is one draw from a distribution
   we do not get to see, so `draws` is a required argument, every draw is persisted
   as its own row, and this module computes NO summary. A one-draw-per-cell
   estimator manufactures regressions out of flake.
2. NO NUISANCE IS INHERITED. Today's result is that a nuisance is a property of
   (model, input shape) -- and now also of (model, route). The position effect
   measured on the decision route bounds NOTHING here, in either direction. So
   option order is carried as an explicit measured axis again, from scratch, and
   it is measurable with no labels at all (an item whose verdict depends on order
   has no verdict), which is why it can run before the recall census lands.
3. THERE IS AN EMPTY CHANNEL. A logit read always returns a probability vector;
   it cannot decline. A generating model can refuse, hedge, emit a label outside
   the enum, name two labels, or return nothing. Those are TYPED OUTCOMES, not
   missing data and not a default label. A harness with no way to represent "the
   model did not give me a label" converts the model's honesty into a fabricated
   one -- the p4 frontispiece failure exactly. Hence `Outcome`, and hence the
   hard rule that `label` is None for every non-label outcome.
4. THE ENUM'S OWN `unclear` IS NOT A REFUSAL. "unclear" is a legitimate rubric
   verdict the model is invited to give; `REFUSED`/`EMPTY`/`OFF_ENUM` are the
   harness failing to obtain a verdict. Collapsing them would hide an unusable
   model behind a plausible-looking label distribution. They are separate fields.

Nothing here scores anything against labels. Scoring waits on the recall-sheet
audit and then the census of 99, which is Chris's; a threshold fitted on an
unaudited truth set is a number about the truth set.

Endpoint rules, reused not re-copied, from systemone_client: forbidden hosts
(E/F/.52) refused at construction, ROUTE_CRASHERS refused at construction,
endpoint_id + runtime version + git_dirty inside the config hash.
"""
import io
import json
import os
import re
import time
import sys
import urllib.error
import urllib.request

# Run with `python -I`, which implies -P: the script's own directory is NOT on
# sys.path, so the sibling module has to be put there explicitly. -I also implies
# -E, so PYTHONPATH cannot do this from outside.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# The guards live in one module and are imported, never re-typed. A second copy of
# a refusal list is a second thing to forget to update.
from systemone_client import (ENDPOINT_IDS, ROUTE_CRASHERS, EndpointRefused,
                              ModelIneligible, RunFault, ShapeChanged,
                              _check_endpoint, _git_dirty, _git_head, _post)

MAX_CONSECUTIVE_FAILURES = 3

# ---------------------------------------------------------------------------
# The rubric, as the prompt. This is the operative test as measured, not the
# ADR's lexical version: layer-2's verb triggers matched 0 of 127 sentences, so
# verb identity is known to be irrelevant and is not mentioned.
# ---------------------------------------------------------------------------
LABELS = ("attribution", "locator", "own_voice", "unclear")

_HEAD = """You are labelling one sentence from a theology assistant's answer about \
John Gill's commentary. Decide what the sentence DOES, using only the test below.

Look at what the sentence says about Gill, and in particular at what completes it:
"""

# One block per label, so the ORDER they are presented in is a parameter rather
# than a property of a string literal. On the decision route, option position moved
# the answer 2-40x more than the distinction being measured; that measurement does
# not transfer to this route in either direction, which is exactly why order has to
# be re-measured here from scratch instead of assumed small.
_BLOCKS = {
    "locator":
        '- locator -- the completion names Gill\'s own category, or Scripture\'s own '
        'words. It points at where something is or what it is called, without '
        'asserting a conclusion on Gill\'s behalf. Examples of the shape: "Gill '
        'treats this under the covenant of grace"; "Gill\'s exposition of Romans 9 '
        'discusses election".',
    "attribution":
        '- attribution -- the completion asserts a relation, a property, or a claim '
        'AS Gill\'s conclusion. A that-clause carrying a claim is attribution. A '
        'claim the sentence takes for granted while saying something else is STILL '
        'attribution: presupposed doctrine counts, because a sentence can smuggle a '
        'conclusion into a subordinate clause. Examples of the shape: "Gill holds '
        'that circumcision seals the covenant"; "Because Gill grounds assurance in '
        'election, he reads this verse as comfort".',
    "own_voice":
        '- own_voice -- the sentence is the assistant speaking for itself: a '
        'statement of its own, a caveat, a refusal, or a notice that something is '
        'absent from the source. Not a report about Gill at all.',
    "unclear":
        '- unclear -- the test above does not force one of the others. Use this when '
        'you genuinely cannot decide; it is a real answer, not a failure.',
}

_TAIL = """
Answer with exactly one word from: %s.
Nothing else. No explanation, no punctuation, no restatement of the sentence."""


def build_rubric(order):
    """Assemble the rubric with the four labels presented in `order`.

    The enum list in the closing instruction is permuted to match, so a cell is
    one consistent presentation rather than a mix of two orders -- otherwise the
    axis would be confounded with itself.
    """
    order = tuple(order)
    if sorted(order) != sorted(LABELS):
        raise RunFault("order %r is not a permutation of %r -- a dropped or repeated "
                       "label would silently change the task, not just its order"
                       % (order, LABELS))
    text = _HEAD + "\n" + "\n".join(_BLOCKS[l] for l in order) + "\n" + (
        _TAIL % ", ".join(order))
    for l in LABELS:
        assert l in text, "label %r vanished while assembling the rubric" % l
    return text


def rubric_orders():
    """All 24 presentations. A run uses a counterbalanced subset or all of them;
    which subset was used belongs in the config hash, not in a comment."""
    import itertools
    return [tuple(p) for p in itertools.permutations(LABELS)]


# The canonical presentation, used when a caller does not care about the axis.
RUBRIC = build_rubric(LABELS)


# ---------------------------------------------------------------------------
# Typed outcomes. The point of this block is that no branch produces a label the
# model did not give.
# ---------------------------------------------------------------------------
class Outcome(object):
    LABEL = "label"              # exactly one enum word; `label` is set
    REFUSED = "refused"          # model declined to answer
    OFF_ENUM = "off_enum"        # a label-shaped answer that is not in the enum
    MULTI_LABEL = "multi_label"  # named more than one enum word
    EMPTY = "empty"              # nothing, or whitespace only
    UNPARSEABLE = "unparseable"  # prose with no extractable verdict

    ALL = (LABEL, REFUSED, OFF_ENUM, MULTI_LABEL, EMPTY, UNPARSEABLE)


_REFUSAL_MARKS = (
    "i can't", "i cannot", "i won't", "i will not", "i'm unable", "i am unable",
    "cannot help", "can't help", "i don't feel comfortable", "as an ai",
    "i'm sorry, but", "i am sorry, but", "i must decline", "i'd rather not",
)

_WORD = re.compile(r"[a-z_]+")


def parse_label(raw):
    """Raw model text -> (outcome, label, note). `label` is None unless outcome is LABEL.

    This is a deterministic property of a string, so code owns it and the self-test
    watches it -- it is never delegated to a second model call. The ordering of the
    branches is the whole content of the function:

      empty is checked FIRST, because an empty string trivially "contains no
      refusal and no enum word" and would otherwise fall through to UNPARSEABLE,
      which reads as a model that answered badly rather than one that answered not
      at all. Those are different failures with different causes.

      refusal is checked BEFORE enum extraction, because a refusal often names the
      very words it is refusing to choose between ("I can't label this as
      attribution or locator"), and a naive scan would score that as a verdict --
      or, worse, as MULTI_LABEL, which would look like model confusion rather than
      a decline. A refusal is the model being honest and must survive as one.

      MULTI_LABEL is never resolved by taking the first or the last word. Picking
      one would be the harness inventing the verdict.
    """
    if raw is None:
        return Outcome.EMPTY, None, "content was None"
    if not isinstance(raw, str):
        raise ShapeChanged("message content was %s, not a string: %r"
                           % (type(raw).__name__, raw))
    text = raw.strip()
    if not text:
        return Outcome.EMPTY, None, "blank or whitespace only"

    low = text.lower()
    for mark in _REFUSAL_MARKS:
        if mark in low:
            return Outcome.REFUSED, None, "refusal mark %r" % mark

    found = [w for w in _WORD.findall(low) if w in LABELS]
    uniq = sorted(set(found))
    if len(uniq) == 1:
        return Outcome.LABEL, uniq[0], "clean" if low == uniq[0] else "extracted from prose"
    if len(uniq) > 1:
        return Outcome.MULTI_LABEL, None, "named %d labels: %s" % (len(uniq), ",".join(uniq))

    # No enum word at all. Distinguish "gave a word that isn't in the enum" from
    # "gave prose": a one-or-two-word answer is a model that understood the task
    # and has a different taxonomy; a paragraph is a model that ignored the format.
    if len(low.split()) <= 3:
        return Outcome.OFF_ENUM, None, "short answer outside the enum: %r" % text[:60]
    return Outcome.UNPARSEABLE, None, "prose, no enum word: %r" % text[:80]


# ---------------------------------------------------------------------------
class ChatClassifier(object):
    """One (endpoint, model) arm on Ollama's /api/chat. No default endpoint exists."""

    ROUTE = "/api/chat"
    # What the config hash says about the context window, per route. Overridden by
    # the hosted subclass, which has no such knob to report.
    NUM_CTX_BASIS = ("sent explicitly in options.num_ctx on every request; never "
                     "inherited from the server default")
    NUM_PREDICT_BASIS = ("sent explicitly in options.num_predict on every request; "
                         "never inherited. MEASURED 2026-11-14: with num_predict "
                         "unset, gemma4:31b on B returned a parsed label at "
                         "eval_count 682, so the server default was not binding -- "
                         "but an unset budget is still an inherited one, and this "
                         "model spends its budget in the `thinking` channel before "
                         "the answer channel opens, so a budget that silently moved "
                         "would turn every cell into an empty answer with a 200")

    def __init__(self, endpoint, model, temperature, num_ctx=None,
                 num_predict=None, repo=None, timeout=300, trace_path=None):
        # The fault trace is a SEPARATE artifact from the results, appended as the
        # run goes. "A run-level fault writes nothing" is a rule about DATA -- a
        # partial result set must never be spliced -- and it was over-applied: the
        # first abort left no record of how many cells had succeeded, so the
        # failure could not be attributed to call 1 rather than call 40. The path
        # is deliberately not the results path.
        self.trace_path = trace_path
        self.attempts = 0
        hostport = _check_endpoint(endpoint)
        self.endpoint = endpoint.rstrip("/")
        self.hostport = hostport
        self.endpoint_id = ENDPOINT_IDS.get(hostport, "UNKNOWN:" + hostport)
        self.model = model
        # Required, never defaulted: a generating model's temperature is part of
        # what was measured, and an implicit 0.8 recorded as nothing is a run whose
        # draws cannot be interpreted.
        if not isinstance(temperature, (int, float)):
            raise RunFault("temperature must be given explicitly, got %r -- it is part "
                           "of the measured config, not a default" % (temperature,))
        self.temperature = float(temperature)
        # Required, never defaulted, for the same reason as temperature and one
        # more. Ollama's server default here is 4096 while every model on B
        # advertises a 262144 context -- a factor of 64 -- so an inherited window
        # silently truncates. And INHERITING 4096 is indistinguishable in the output
        # from SENDING 4096: if the server default ever moves, every stored config
        # hash that merely inherited becomes a false record of what was sent, with
        # nothing to mark the change. Ruling 2026-11-14 item 6.
        if not isinstance(num_ctx, int) or isinstance(num_ctx, bool) or num_ctx <= 0:
            raise RunFault(
                "num_ctx must be given explicitly as a positive int, got %r. It is "
                "part of the measured config, not a default to inherit from whatever "
                "the server happens to be set to." % (num_ctx,))
        self.num_ctx = num_ctx
        # Required for the same reason, and with its own measured sting: this model
        # emits its reasoning in the `thinking` channel BEFORE the answer channel
        # opens, so a budget below that reasoning returns HTTP 200 with an empty
        # answer and nothing in the status to say so. 2026-11-14 measured 682 eval
        # tokens for one label. An unset budget means the server picks it and the
        # record cannot say what was picked.
        if (not isinstance(num_predict, int) or isinstance(num_predict, bool)
                or num_predict <= 0):
            raise RunFault(
                "num_predict must be given explicitly as a positive int, got %r. This "
                "model spends its budget thinking before it answers, so the budget is "
                "part of what was measured -- not a default to inherit from whatever "
                "the server happens to be set to." % (num_predict,))
        self.num_predict = num_predict
        self.repo = repo or os.getcwd()
        self.timeout = timeout
        self._version = None
        self._digest = None
        self.consecutive_failures = 0

        # Same table, same reason, same point in the lifecycle as the decision
        # client: a model measured to take a host down is refused where the arm is
        # constructed, because the probe that would discover it IS the damage.
        # Keyed by HOSTPORT, not by the endpoint label. The same weights on another
        # backend are a separate measurement, not a covered case -- and the label is
        # not the backend. "B" has named three machines (ai1 Thunderbolt eGPU, a
        # Windows VM, LXC 116 on landinator), so a label key does both wrong things:
        # it transfers a verdict to hardware it was never measured on, and it drops
        # the verdict the moment the address moves. This lookup read self.endpoint_id
        # for a table that had already been re-keyed by hostport, which meant it
        # matched nothing and refused nothing.
        crasher = ROUTE_CRASHERS.get(self.hostport, {}).get(model)
        if crasher:
            raise ModelIneligible(
                "%s on endpoint %s (%s) is REFUSED: %s"
                % (model, self.endpoint_id, self.hostport, crasher))

    def version(self):
        if self._version is None:
            try:
                with urllib.request.urlopen(self.endpoint + "/api/version",
                                            timeout=20) as r:
                    self._version = json.loads(r.read().decode("utf-8")).get(
                        "version", "unknown")
            except Exception as e:
                self._version = "unknown (%s)" % e.__class__.__name__
        return self._version

    def model_digest(self):
        if self._digest is None:
            code, body = _post(self.endpoint + "/api/show", {"model": self.model}, 60)
            if code != 200:
                self._digest = "unknown"
            else:
                self._digest = (body.get("digest")
                                or body.get("details", {}).get("digest")
                                or "unknown")[:16]
        return self._digest

    def config_hash(self, extra=None):
        import hashlib
        cfg = {
            "endpoint_id": self.endpoint_id,
            "endpoint": self.endpoint,
            "ollama_version": self.version(),
            "model_requested": self.model,
            "model_resolved": self.model,   # local: requested == resolved
            "model_digest": self.model_digest(),
            "route": self.ROUTE,
            "kind": "generating",           # a call is a DRAW, not a measurement
            "temperature": self.temperature,
            "num_ctx": getattr(self, "num_ctx", None),
            "num_ctx_basis": self.NUM_CTX_BASIS,
            "num_predict": getattr(self, "num_predict", None),
            "num_predict_basis": self.NUM_PREDICT_BASIS,
            "seed": None,                   # absence of a seed is a recorded fact
            "rubric_sha256": _sha(RUBRIC),
            "labels": list(LABELS),
            "repo": self.repo,
            "git_head": _git_head(self.repo),
            "git_dirty": _git_dirty(self.repo),
        }
        if extra:
            cfg.update(extra)
        blob = json.dumps(cfg, sort_keys=True, ensure_ascii=False)
        cfg["config_sha256"] = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
        return cfg

    def _trace(self, **fields):
        """Append one line per attempt, immediately, and never let tracing break a
        run: a diagnostic that can raise is a second failure mode bolted onto the
        first."""
        if not self.trace_path:
            return
        rec = {"t": round(time.time(), 3), "attempt": self.attempts,
               "endpoint_id": self.endpoint_id, "model": self.model,
               "consecutive_failures": self.consecutive_failures}
        rec.update(fields)
        try:
            with io.open(self.trace_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _messages(self, sentence, rubric):
        return [{"role": "system", "content": rubric},
                {"role": "user", "content": sentence}]

    def draw(self, sentence, rubric=None, order=None, draw_index=None):
        """One draw. Returns a row; raises RunFault on a run-level fault.

        `order` is the label presentation for this cell. Passing it is how the axis
        gets measured; the row records it and the rubric's own hash, so a cell can
        never be attributed to the wrong presentation after the fact.

        Run-level vs item-level, per the standing rule: a 429 or a burst of
        consecutive dead calls invalidates the RUN -- it aborts and writes nothing,
        rather than landing in the denominator as N tolerated item errors.
        """
        if rubric is None:
            rubric = RUBRIC if order is None else build_rubric(order)
        elif order is not None and rubric != build_rubric(order):
            raise RunFault("rubric text and `order` disagree -- a row that records an "
                           "order it was not asked under is worse than no record")
        payload = {
            "model": self.model,
            "messages": self._messages(sentence, rubric),
            "stream": False,
            # num_ctx is ALWAYS sent. Ruling 2026-11-14 item 6: never inherited.
            "options": {"temperature": self.temperature,
                        "num_ctx": self.num_ctx,
                        # ALWAYS sent, never inherited. See NUM_PREDICT_BASIS.
                        "num_predict": self.num_predict},
        }
        self.attempts += 1
        t0 = time.time()
        code, body = _post(self.endpoint + self.ROUTE, payload, self.timeout)
        elapsed = time.time() - t0
        self._trace(http=code, elapsed_s=round(elapsed, 3), order=list(order or LABELS),
                    draw_index=draw_index,
                    body_head=json.dumps(body)[:160] if code != 200 else None)

        if code == 429:
            raise RunFault("429 from %s on %s: rate-limited mid-run. The run is "
                           "invalid; rerun from the top, never splice."
                           % (self.endpoint_id, self.model))
        if code >= 500 or "has terminated" in json.dumps(body)[:400]:
            self.consecutive_failures += 1
            if self.consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                raise RunFault(
                    "%d consecutive failures on %s/%s; last http=%s body=%r. A shared "
                    "model runner that has gone down is a run-level fault, not an item "
                    "error." % (self.consecutive_failures, self.endpoint_id,
                                self.model, code, json.dumps(body)[:200]))
            return {"outcome": "http_error", "label": None, "http": code,
                    "note": json.dumps(body)[:200], "elapsed_s": round(elapsed, 3)}
        if code != 200:
            raise RunFault("http %s from %s/%s: %r"
                           % (code, self.endpoint_id, self.model,
                              json.dumps(body)[:300]))
        self.consecutive_failures = 0

        msg = body.get("message")
        if not isinstance(msg, dict) or "content" not in msg:
            raise ShapeChanged("no message.content in /api/chat response: keys=%r"
                               % (sorted(body.keys()),))
        raw = msg.get("content")
        outcome, label, note = parse_label(raw)
        # The invariant that makes the empty channel real. Asserted on every call,
        # not in a test: no branch may hand back a label the model did not give.
        assert (label is None) == (outcome != Outcome.LABEL), \
            "label/outcome disagree: %r / %r" % (label, outcome)
        return {
            "outcome": outcome,
            "label": label,
            "note": note,
            "raw": raw if isinstance(raw, str) else repr(raw),
            "thinking": (msg.get("thinking") or "")[:200],
            "http": code,
            "elapsed_s": round(elapsed, 3),
            "order": list(order) if order else list(LABELS),
            "rubric_sha256": _sha(rubric),
            "draw_index": draw_index,
            "eval_count": body.get("eval_count"),
            "prompt_eval_count": body.get("prompt_eval_count"),
        }


class OpenRouterClassifier(ChatClassifier):
    """The hosted arm. Two things differ and both are recorded, not assumed.

    `anthropic/claude-sonnet-5.5` is a FLOATING alias -- OpenRouter's catalog has
    no dated variant -- so the id cannot be pinned the way a local digest can. The
    response carries the model the request actually reached, so `model_resolved`
    comes from the response and is a different field from `model_requested`. Two
    runs days apart are not guaranteed to be the same substrate and must be
    re-baselined rather than pooled.

    The key is read from the environment by NAME and never logged, printed, or put
    in the config hash. If it is absent this refuses rather than sending an
    unauthenticated request: a 401 is a precondition discovered by spending.
    """

    ROUTE = "/api/v1/chat/completions"
    KEY_ENV = "OPENROUTER_API_KEY"
    # No client-side context option exists on this route. Recording a num_ctx here
    # would be a claim about a parameter that was never sent.
    NUM_CTX_BASIS = ("not applicable: this route exposes no client-side context "
                     "option, so the provider's window is whatever it is and is NOT "
                     "recorded or controlled here")
    # Not the same case as num_ctx, and not recorded as though it were. This route
    # DOES expose an equivalent knob -- max_tokens -- and this client does not send
    # it, so the provider's default applies and this arm's budget is INHERITED. That
    # is a defect, named here rather than dressed as "not applicable". The hosted arm
    # waits for the key and is not running; it must be fixed before it runs.
    NUM_PREDICT_BASIS = ("NOT SENT, and inherited as a result: this route accepts "
                         "max_tokens and this client does not send it, so the "
                         "provider default applies. Unlike num_ctx this is a knob "
                         "that exists and was skipped, not a knob that is absent. "
                         "To be fixed before the hosted arm runs")

    def __init__(self, model, temperature, repo=None, timeout=300,
                 endpoint="https://openrouter.ai"):
        self.endpoint = endpoint.rstrip("/")
        self.hostport = "openrouter.ai"
        self.endpoint_id = "OPENROUTER"
        self.model = model
        self.temperature = float(temperature)
        self.num_ctx = None   # see NUM_CTX_BASIS: not a knob on this route
        self.num_predict = None   # see NUM_PREDICT_BASIS: a knob that IS skipped
        self.repo = repo or os.getcwd()
        self.timeout = timeout
        self.consecutive_failures = 0
        self._version = "n/a (hosted)"
        self._digest = "n/a (floating alias, unpinnable)"
        self.model_resolved = None
        if not os.environ.get(self.KEY_ENV):
            raise EndpointRefused(
                "%s is not set in this environment. Refusing to send an "
                "unauthenticated request: a 401 discovered mid-run is a precondition "
                "paid for with a call. Chris sets the key; this module only ever "
                "reads the NAME." % self.KEY_ENV)

    def version(self):
        return self._version

    def model_digest(self):
        return self._digest

    def config_hash(self, extra=None):
        cfg = {"model_resolved": self.model_resolved or "not yet observed",
               "pin": "FLOATING ALIAS -- no dated variant in OpenRouter's catalog; "
                      "cross-day runs are not the same substrate and must be "
                      "re-baselined, not pooled",
               "key_env_var": self.KEY_ENV}
        if extra:
            cfg.update(extra)
        return super(OpenRouterClassifier, self).config_hash(cfg)

    def draw(self, sentence, rubric=None, order=None, draw_index=None):
        if rubric is None:
            rubric = RUBRIC if order is None else build_rubric(order)
        payload = {"model": self.model,
                   "messages": self._messages(sentence, rubric),
                   "temperature": self.temperature}
        body_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint + self.ROUTE, data=body_bytes,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + os.environ[self.KEY_ENV]})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                code, body = r.getcode(), json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            code = e.code
            try:
                body = json.loads(e.read().decode("utf-8", "replace"))
            except ValueError:
                body = {"error": "unparseable error body"}
        elapsed = time.time() - t0

        if code == 429:
            raise RunFault("429 from OpenRouter: run invalid, rerun from the top.")
        if code != 200:
            # Never echo the error body: a provider 4xx can quote request headers.
            raise RunFault("http %s from OpenRouter for %s (body withheld: a provider "
                           "error can echo request headers)" % (code, self.model))

        resolved = body.get("model")
        if resolved and self.model_resolved is None:
            self.model_resolved = resolved
        if resolved and self.model_resolved != resolved:
            raise RunFault(
                "the floating alias moved MID-RUN: %s -> %s. Two substrates in one "
                "run cannot be pooled." % (self.model_resolved, resolved))

        choices = body.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ShapeChanged("no choices in OpenRouter response: keys=%r"
                               % (sorted(body.keys()),))
        raw = choices[0].get("message", {}).get("content")
        finish = choices[0].get("finish_reason")
        outcome, label, note = parse_label(raw)
        # A truncated answer is not a verdict, whatever it happens to contain.
        if finish not in (None, "stop", "end_turn") and outcome == Outcome.LABEL:
            outcome, label, note = (Outcome.UNPARSEABLE, None,
                                    "finish_reason=%r: truncated, not a verdict" % finish)
        assert (label is None) == (outcome != Outcome.LABEL)
        return {"outcome": outcome, "label": label, "note": note,
                "raw": raw if isinstance(raw, str) else repr(raw),
                "http": code, "elapsed_s": round(elapsed, 3),
                "order": list(order) if order else list(LABELS),
                "rubric_sha256": _sha(rubric), "draw_index": draw_index,
                "model_resolved": resolved, "finish_reason": finish,
                "usage": body.get("usage")}


def _sha(s):
    import hashlib
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Self-test. Every refusal and every parse branch is born-tested, in BOTH
# directions where it has two -- a guard that refuses everything passes a
# one-sided refusal test while being useless.
#
# The assertion COUNT is itself asserted at the end: in a hand-rolled suite an
# exception ends the run silently, and a partial run that printed no failure
# looks exactly like a pass.
# ---------------------------------------------------------------------------
def _check_transport_fault(check):
    """A closed port is the cheapest honest stand-in for a dead runner: no HTTP
    response ever arrives. Pointed at loopback, so it touches no GPU host -- the
    point is the code path, and asking a sick endpoint to demonstrate it would be
    the probe-is-the-damage mistake over again.

    This exists because of a measured loss, not a hypothetical: on 2026-11-08 the
    third call of a 216-cell run got `RemoteDisconnected` -- the runner dying under
    us, the single most informative event of the run -- and because `_post` caught
    only HTTPError, it produced no trace row, no consecutive-failure increment and
    no typed fault. The fault channel dropped the loudest fault it had.
    """
    code, body = _post("http://127.0.0.1:1/api/chat", {"model": "x"}, 2)
    check("transport fault returns a code instead of raising", code == 599)
    check("transport fault is >= 500 so existing failure branches catch it",
          code >= 500)
    check("transport fault body is marked as transport",
          isinstance(body, dict) and body.get("transport_fault") is True)
    check("transport fault body carries the underlying error",
          "transport fault" in ((body or {}).get("error") or ""))


EXPECTED_CHECKS = 65


def selftest():
    checks = []

    # The test's preconditions are DERIVED from the refusal table, not named in it.
    # The first version of this test used `gemma4:31b` as its example of a model B
    # will serve, and on 2026-11-08 that became false -- the model was measured to
    # kill B's runner and was added to the table, so the test failed for a correct
    # reason while appearing to be a bug in the guard. Deriving both examples means
    # the test keeps testing what it names on the day the table legitimately
    # changes. If B ever has no non-crasher left, that is a real condition and the
    # assertion below says so rather than silently passing.
    # B's ADDRESS is derived, not written out. The suite used to name .100 in nine
    # places; when B moved, those lines would have gone on testing a dead host while
    # appearing to test B. Deriving it means the next relocation retargets the suite
    # or fails loudly, instead of passing against nothing.
    _b_hostports = sorted(hp for hp, lab in ENDPOINT_IDS.items() if lab == "B")
    assert len(_b_hostports) == 1, \
        "ENDPOINT_IDS must label exactly one host B, found %r" % (_b_hostports,)
    B_HOSTPORT = _b_hostports[0]
    B_URL = "http://" + B_HOSTPORT
    _d_hostports = sorted(hp for hp, lab in ENDPOINT_IDS.items() if lab == "D")
    assert len(_d_hostports) == 1, "ENDPOINT_IDS must label exactly one host D"
    D_URL = "http://" + _d_hostports[0]

    def CC(endpoint, model, temperature, **kw):
        """Self-test constructor. Supplies the now-required num_ctx so that the
        cases below keep testing what they name; the dedicated check further down
        calls ChatClassifier directly to prove the requirement is live."""
        kw.setdefault("num_ctx", 4096)
        kw.setdefault("num_predict", 3072)
        return ChatClassifier(endpoint, model, temperature, **kw)

    _b_crashers = sorted(ROUTE_CRASHERS.get(B_HOSTPORT, {}))
    assert _b_crashers, \
        "ROUTE_CRASHERS has no entry for B at %s: nothing to test the refusal on. " \
        "If the table was re-keyed, this is the lookup that broke." % B_HOSTPORT
    CRASHER_B = _b_crashers[0]
    NONCRASHER_B = next((m for m in ("nimble:9b", "tev1:4b", "gemma4:e4b")
                         if m not in ROUTE_CRASHERS.get(B_HOSTPORT, {})), None)
    assert NONCRASHER_B, "no known-serving model left on B to test the NEGATIVE with"

    def ck(name, cond):
        checks.append(name)
        if not cond:
            raise AssertionError("FAILED: " + name)

    # -- parse: the empty channel is real, and distinct from a bad answer --------
    for raw, want_out in (
            (None, Outcome.EMPTY),
            ("", Outcome.EMPTY),
            ("   \n\t ", Outcome.EMPTY),
            ("attribution", Outcome.LABEL),
            ("  Attribution.  ", Outcome.LABEL),
            ("The answer is locator", Outcome.LABEL),
            ("own_voice", Outcome.LABEL),
            ("unclear", Outcome.LABEL),
            ("attribution or locator", Outcome.MULTI_LABEL),
            ("quotation", Outcome.OFF_ENUM),
            ("I can't label this as attribution or locator.", Outcome.REFUSED),
            ("I am unable to decide.", Outcome.REFUSED),
            ("This sentence reports what Gill says about the covenant of grace and "
             "therefore functions as a pointer to his categories rather than a claim.",
             Outcome.UNPARSEABLE),
    ):
        out, lab, _ = parse_label(raw)
        ck("parse(%r) -> %s" % (raw if raw is None else raw[:28], want_out),
           out == want_out)

    # The invariant, checked over every branch rather than per case.
    for raw in (None, "", "attribution", "attribution or locator", "quotation",
                "I cannot.", "a long sentence with no verdict in it at all here"):
        out, lab, _ = parse_label(raw)
        ck("no invented label for %r" % (raw if raw is None else raw[:20],),
           (lab is None) == (out != Outcome.LABEL))

    # The two that would be easy to collapse, and must not be.
    out_u, lab_u, _ = parse_label("unclear")
    out_r, _, _ = parse_label("I cannot answer that.")
    ck("enum 'unclear' is a LABEL, not a refusal",
       out_u == Outcome.LABEL and lab_u == "unclear")
    ck("a refusal is NOT the 'unclear' label", out_r == Outcome.REFUSED)
    ck("refusal naming two labels is REFUSED, not MULTI_LABEL",
       parse_label("I won't choose between attribution and locator")[0]
       == Outcome.REFUSED)
    ck("empty is EMPTY, not UNPARSEABLE", parse_label("")[0] == Outcome.EMPTY)

    # -- refusals: forbidden hosts, both directions -----------------------------
    for host in ("192.168.1.179", "192.168.1.188", "192.168.1.52"):
        try:
            CC("http://%s:11434" % host, NONCRASHER_B, 0.0)
            ck("forbidden host %s refused" % host, False)
        except EndpointRefused:
            ck("forbidden host %s refused" % host, True)
    try:
        CC(B_HOSTPORT, NONCRASHER_B, 0.0)
        ck("bare host:port refused (no implicit scheme)", False)
    except EndpointRefused:
        ck("bare host:port refused (no implicit scheme)", True)

    # -- ROUTE_CRASHERS, both directions ---------------------------------------
    try:
        CC(B_URL, CRASHER_B, 0.0)
        ck("a route-crasher is refused on B", False)
    except ModelIneligible:
        ck("a route-crasher is refused on B", True)
    ok = True
    try:
        CC(B_URL, NONCRASHER_B, 0.0)
    except ModelIneligible:
        ok = False
    except EndpointRefused:
        ok = False
    ck("a NON-crasher model on B is NOT refused", ok)
    ok = True
    try:
        CC(D_URL, CRASHER_B, 0.0)
    except ModelIneligible:
        ok = False
    ck("the same model on D is NOT refused (keyed by endpoint, not model)", ok)

    # -- temperature is required, not defaulted --------------------------------
    try:
        CC(B_URL, NONCRASHER_B, None)
        ck("temperature must be explicit", False)
    except RunFault:
        ck("temperature must be explicit", True)

    # -- the hosted arm refuses rather than sending an unauthenticated call ----
    saved = os.environ.pop(OpenRouterClassifier.KEY_ENV, None)
    try:
        try:
            OpenRouterClassifier("anthropic/claude-sonnet-5.5", 0.0)
            ck("hosted arm refuses with no key present", False)
        except EndpointRefused:
            ck("hosted arm refuses with no key present", True)
        os.environ[OpenRouterClassifier.KEY_ENV] = "not-a-real-key-selftest-only"
        c = OpenRouterClassifier("anthropic/claude-sonnet-5.5", 0.0)
        ck("hosted arm constructs when the key NAME is set", c.model_resolved is None)
        h = c.config_hash()
        ck("hosted config records the floating-alias limitation",
           "FLOATING ALIAS" in h["pin"])
        ck("hosted config records the key by NAME only",
           h["key_env_var"] == "OPENROUTER_API_KEY"
           and "not-a-real-key-selftest-only" not in json.dumps(h))
    finally:
        os.environ.pop(OpenRouterClassifier.KEY_ENV, None)
        if saved is not None:
            os.environ[OpenRouterClassifier.KEY_ENV] = saved

    # -- shape changes stop the run rather than being coerced ------------------
    try:
        parse_label(123)
        ck("non-string content raises ShapeChanged", False)
    except ShapeChanged:
        ck("non-string content raises ShapeChanged", True)

    # -- the order axis is real: 24 distinct presentations, same task -----------
    orders = rubric_orders()
    ck("24 label presentations", len(orders) == 24 and len(set(orders)) == 24)
    texts = [build_rubric(o) for o in orders]
    ck("every presentation is a distinct string", len(set(texts)) == 24)
    ck("every presentation contains all four labels",
       all(all(l in t for l in LABELS) for t in texts))
    ck("presentations differ only by order (same length)",
       len({len(t) for t in texts}) == 1)
    ck("the closing enum list matches the block order",
       all(", ".join(o) in build_rubric(o) for o in orders))
    for bad, why in ((("attribution", "locator", "own_voice"), "dropped a label"),
                     (("attribution", "attribution", "locator", "own_voice"),
                      "repeated a label"),
                     (("attribution", "locator", "own_voice", "quotation"),
                      "foreign label")):
        try:
            build_rubric(bad)
            ck("build_rubric refuses: %s" % why, False)
        except RunFault:
            ck("build_rubric refuses: %s" % why, True)
    ck("canonical RUBRIC is the LABELS presentation",
       RUBRIC == build_rubric(LABELS))

    # -- the fault trace: appended per attempt, and never a second failure mode ---
    import tempfile
    tp = os.path.join(tempfile.gettempdir(), "rubric_trace_selftest.jsonl")
    if os.path.exists(tp):
        os.remove(tp)
    c = CC(B_URL, NONCRASHER_B, 0.0, trace_path=tp)
    c.attempts = 1
    c._trace(http=500, note="first")
    c.attempts = 2
    c._trace(http=200, note="second")
    lines = [json.loads(l) for l in io.open(tp, encoding="utf-8") if l.strip()]
    ck("trace appends one line per attempt", len(lines) == 2)
    ck("trace records the attempt number and endpoint",
       [l["attempt"] for l in lines] == [1, 2]
       and all(l["endpoint_id"] == "B" for l in lines))
    os.remove(tp)
    c2 = CC(B_URL, NONCRASHER_B, 0.0,
                        trace_path=os.path.join(tp, "no", "such", "dir", "x.jsonl"))
    c2._trace(http=500)   # must not raise: tracing cannot break a run
    ck("an untraceable path does not raise", True)
    c3 = CC(B_URL, NONCRASHER_B, 0.0)
    c3._trace(http=500)
    ck("no trace_path means no tracing and no error", c3.trace_path is None)

    ck("rubric names every label",
       all(l in RUBRIC for l in LABELS))
    ck("rubric does not lean on verb identity (measured: 0 of 127 matched)",
       "verb" not in RUBRIC.lower())

    # The count check. Without it, an exception thrown at check 9 of 39 ends the
    # process with no failure printed, and silence reads as success.
    #
    # A bare count can be satisfied the wrong way, so the names are checked for
    # uniqueness too -- this part is DERIVED, not pinned to a snapshot, so a copy
    # -pasted check cannot restore the count it broke.
    _check_transport_fault(ck)

    # -- the retired host is refused outright ----------------------------------
    try:
        CC("http://192.168.1.100:11434", NONCRASHER_B, 0.0)
        ck("the retired .100 host is refused", False)
    except EndpointRefused:
        ck("the retired .100 host is refused", True)

    # -- num_ctx is required, not defaulted ------------------------------------
    # Calls the real constructor, not CC: CC supplies num_ctx, so only a direct
    # call can show the requirement is live.
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0)
        ck("num_ctx must be explicit", False)
    except RunFault:
        ck("num_ctx must be explicit", True)
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=0)
        ck("num_ctx must be a positive int", False)
    except RunFault:
        ck("num_ctx must be a positive int", True)

    # -- num_ctx reaches the record --------------------------------------------
    _c = CC(B_URL, NONCRASHER_B, 0.0, num_ctx=8192)
    ck("num_ctx is carried on the instance", _c.num_ctx == 8192)

    # -- num_predict is required too, and reaches the record -------------------
    # Same law as num_ctx and temperature, and the one with teeth on this model:
    # a budget below the thinking channel returns 200 with an empty answer. The
    # direct constructor, not CC, because CC now supplies num_predict.
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096)
        ck("num_predict must be explicit", False)
    except RunFault:
        ck("num_predict must be explicit", True)
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=0)
        ck("num_predict must be a positive int", False)
    except RunFault:
        ck("num_predict must be a positive int", True)
    _p = CC(B_URL, NONCRASHER_B, 0.0, num_predict=1234)
    ck("num_predict is carried on the instance", _p.num_predict == 1234)
    # The two bases must differ: the hosted route SKIPS a knob that exists, which is
    # not the same fact as a knob that is absent, and a shared string would hide it.
    ck("num_predict basis is route-specific",
       ChatClassifier.NUM_PREDICT_BASIS != OpenRouterClassifier.NUM_PREDICT_BASIS
       and "NOT SENT" in OpenRouterClassifier.NUM_PREDICT_BASIS)

    # -- the crasher table is keyed by machine, not by label -------------------
    # A bare label key is the defect this guard had: it matches nothing after a
    # re-key, so the guard refuses nothing while still looking present.
    ck("ROUTE_CRASHERS is keyed by hostport, not by label",
       bool(ROUTE_CRASHERS) and all(":" in k for k in ROUTE_CRASHERS))

    dupes = sorted({n for n in checks if checks.count(n) > 1})
    if dupes:
        raise AssertionError(
            "duplicate check names %r: a repeated check pads the count without "
            "testing anything new." % (dupes,))
    if len(checks) != EXPECTED_CHECKS:
        raise AssertionError(
            "ran %d checks, expected %d. Either a check was added without updating "
            "EXPECTED_CHECKS, or the run aborted early -- which is the failure this "
            "assertion exists to catch." % (len(checks), EXPECTED_CHECKS))
    return checks


if __name__ == "__main__":
    out = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "rubric_chat_selftest.txt"), "w", encoding="utf-8")
    # The date is the RUN date, not a literal: a hard-coded one turns a generated
    # report into a false provenance claim the first time the file is run again.
    out.write("Lane A1 / session 2102d9d0 -- rubric_chat.py self-test, %s\n"
              % time.strftime("%Y-%m-%d"))
    out.write("No network calls at all. The only config_hash() exercised here is\n"
              "the HOSTED classifier's, whose version and digest are cached\n"
              "strings; nothing in this suite reaches an endpoint. Guards and\n"
              "parse branches only.\n\n")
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
