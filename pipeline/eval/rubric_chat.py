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
                             MIN_RATE_SAMPLE_TOKENS, check_rate_floor,
                             prompt_rate_tok_s,
                              ModelIneligible, RunFault, ShapeChanged,
                              _check_endpoint, _get_json, _git_dirty, _git_head,
                              _post, code_repo_root, eval_out_root)

MAX_CONSECUTIVE_FAILURES = 3

# ---------------------------------------------------------------------------
# The rubric, as the prompt. This is the operative test as measured, not the
# ADR's lexical version: layer-2's verb triggers matched 0 of 127 sentences, so
# verb identity is known to be irrelevant and is not mentioned.
# ---------------------------------------------------------------------------
LABELS = ("attribution", "locator", "own_voice", "unclear")

# A three-state argument needs a sentinel. For `seed`, "not passed" and "passed
# None" are DIFFERENT FACTS: an unseeded sampler is a real experimental choice --
# the pilot took three draws per cell and could not have, seeded -- while not
# passing the argument is the inherited default that num_ctx, num_predict and
# think are all guarded against. A plain `seed=None` default collapses the two and
# would record "no seed, chosen" for a run that never chose.
_UNSET = object()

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


_ENUM_TOKEN = re.compile(r"^[a-z_]+$")


def parse_enum(raw, enum):
    """Raw model text + an answer space -> (outcome, label, note). `label` is
    None unless outcome is LABEL.

    This is a deterministic property of a string, so code owns it and the self-test
    watches it -- it is never delegated to a second model call. The ordering of the
    branches is the whole content of the function, and every reason for that order
    is about MODEL BEHAVIOUR, not about any particular answer space -- which is why
    the enum is a parameter here and not four hardcoded labels. parse_label is the
    4-way call of it; the binary rule-(b) instrument is the ("yes", "no") call.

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

    Known misread, named here rather than papered over: the scan is word-level and
    has no notion of negation, so a bare "not yes" extracts `yes`. It cannot be
    fixed by guessing -- "no" is not present in that string and inventing a rule
    for it would be the harness deciding the verdict. Against it stand the `note`
    field, which says `clean` only when the whole answer IS the token and
    `extracted from prose` otherwise, and a one-word instruction at
    num_predict=8. The development run on the 36 rows reads the raw text, so if
    this ever actually happens it is visible there, before any scored cell.
    """
    if not enum:
        raise RunFault("parse_enum was given an empty answer space. There is no "
                       "outcome it could return that would mean anything.")
    bad = [t for t in enum if not (isinstance(t, str) and _ENUM_TOKEN.match(t))]
    if bad:
        raise RunFault(
            "answer-space tokens %r are not matchable by the word scanner "
            "(it finds [a-z_]+ runs). A token with a capital, a space or a "
            "hyphen can never be found in any answer, so EVERY cell would come "
            "back OFF_ENUM and the run would look like a model that never "
            "understood the question. Refused at the parser, not discovered at "
            "cell 472." % (bad,))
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

    found = [w for w in _WORD.findall(low) if w in enum]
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


def parse_label(raw):
    """The 4-way call of parse_enum. Kept as a name of its own because it is what
    every caller, row and check in the ladder refers to, and because the hooks on
    ChatClassifier assert object identity against it."""
    return parse_enum(raw, LABELS)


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
    # The thinking toggle. MEASURED on the registered rerun
    # laneA1-order-20261114T135923: thinking_chars median 1973 against a median
    # answer of 7 characters, i.e. 99.64% of this model's emitted text. So this
    # is not a tuning knob, it is most of the cost and most of the latency, and
    # an arm that inherits it has not recorded what it measured.
    # An int is SENT in options.seed; None is RECORDED as a chosen absence and
    # nothing is sent, so the server samples. Either way the record distinguishes
    # a seeded run from an unseeded one, which is what the pilot's config could
    # not do: it hardcoded "seed": None whether or not a seed had been considered.
    SEED_BASIS = ("chosen explicitly: an int is sent in options.seed on every "
                  "request, None is a recorded choice to run unseeded and sends "
                  "nothing. Never inherited -- the argument has no default")
    THINK_BASIS = ("sent explicitly as a TOP-LEVEL `think` on every /api/chat "
                   "request; never inherited from the server default. Top level "
                   "and not inside `options`: inside options it is accepted and "
                   "ignored, which reads as success")

    # ---- the three hooks that let a DIFFERENT instrument reuse these gates --
    # Every gate in draw() -- think, the rate floor, the run-level aborts, the
    # trace, the row-key uniformity, the label/outcome invariant -- is the same
    # gate whatever the answer space is. The ANSWER SPACE is not. So draw()
    # names these three rather than the module's 4-way enum, parser and rubric,
    # and a subclass overrides them instead of copying a hundred born-tested
    # lines of gate.
    #
    # Here and in the hosted subclass all three hold exactly what used to be
    # hardcoded, so no 4-way row, config hash or config_sha256 moves by a byte.
    # The identity IS the safety claim and it is asserted in the self-test.
    ENUM = LABELS
    PARSE = staticmethod(parse_label)
    PROMPT = RUBRIC
    INSTRUMENT_BASIS = ("the 4-way rubric: four labels whose PRESENTATION ORDER "
                        "is an axis and is permuted per cell. A subclass that "
                        "overrides ENUM/PARSE/PROMPT is a different instrument "
                        "and its rows cannot be pooled with these")

    def __init__(self, endpoint, model, temperature, num_ctx=None,
                 num_predict=None, repo=None, timeout=300, trace_path=None,
                 run_id=None, think=None, seed=_UNSET,
                 min_prompt_rate=_UNSET):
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
        # Required, never defaulted, and a BOOL specifically. Same law as num_ctx
        # and num_predict: inheriting the server's thinking default is
        # indistinguishable in the output from sending it, so a stored config that
        # merely inherited becomes a false record the day the default moves. This
        # one has the largest effect of the three -- see THINK_BASIS, 99.64% of
        # emitted text -- so an arm whose record cannot say whether thinking was on
        # has not recorded the thing that dominates its result.
        #
        # isinstance(think, bool) and not a truth test: `think="false"` is a
        # non-empty string, so a truth test would send `think: "false"`, turn
        # thinking ON, and record a config that reads as off. The string that looks
        # most like the intended value is the one that would do the opposite of it.
        if not isinstance(think, bool):
            raise RunFault(
                "think must be given explicitly as a bool, got %r. It is part of the "
                "measured config, not a default to inherit: on this model the "
                "thinking channel is 99.64%% of emitted text, and a non-bool truthy "
                "value such as the string 'false' would turn thinking ON while the "
                "record read as off." % (think,))
        self.think = think
        # Required, with None allowed as a CHOICE. A bool is refused: True would
        # otherwise be sent as options.seed = 1, seeding the run with the integer
        # value of a yes-or-no answer.
        if seed is _UNSET:
            raise RunFault(
                "seed must be chosen explicitly: pass an int to seed the sampler, "
                "or None to run unseeded. Not passing it is the inherited default "
                "every other knob on this client is guarded against, and an "
                "unseeded run recorded as `seed: None` is indistinguishable from a "
                "run that chose not to seed.")
        if seed is not None and (isinstance(seed, bool)
                                 or not isinstance(seed, int)):
            raise RunFault(
                "seed must be an int or None, got %r. A bool is refused because "
                "True would be sent as options.seed = 1." % (seed,))
        self.seed = seed
        # Both REQUIRED, neither defaulted.
        #
        # repo: git_head and git_dirty must describe the tree the running bytes
        # came from. `repo or os.getcwd()` recorded whichever directory the
        # operator was standing in -- a provenance field that is confidently
        # wrong rather than absent, and undetectably so. This harness now lives
        # inside one worktree of a repo that has twelve, so the wrong answer is
        # a plausible-looking sha from a sibling lane.
        #
        # run_id: the trace is append-only and was keyed on endpoint_id, which
        # is a ROLE and has named three different machines. A generated default
        # would make every run look like a continuation of the previous one,
        # which is precisely the confusion the field exists to prevent.
        if not repo:
            raise RunFault(
                "repo is required: git_head and git_dirty must describe the tree "
                "the running code came from, not the current directory. Pass "
                "code_repo_root(__file__).")
        if not run_id or not str(run_id).strip():
            raise RunFault(
                "run_id is required: the trace is append-only and endpoint_id is "
                "a role, not a machine, so rows from different runs and different "
                "hardware are otherwise field-identical. Pass an explicit run id.")
        self.repo = repo
        self.run_id = str(run_id).strip()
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

        # ---- min_prompt_rate: Chris 2026-11-22 item 3 ----
        # Required and never defaulted, for the reason temperature, num_ctx
        # and repo are: this is the ONLY gate that can see a software
        # rasterizer. /api/ps reported "100.0% on GPU" through eight days of
        # llvmpipe at 1.21 tok/s, so a client constructed without a floor is
        # a client that cannot tell the card from the CPU, and a default here
        # would be a number nobody signed, applied silently.
        #
        # LAST in __init__, and that position is load-bearing in two
        # directions. Downward: every requirement above is tested by a call
        # site that omits one argument and expects a RunFault, and most of
        # those catch the exception bare -- a new refusal placed earlier
        # makes them pass for THIS reason instead of the one they name, which
        # is how a suite goes green while testing nothing. Upward: the
        # ROUTE_CRASHERS refusal stays ahead of it, because that one is about
        # damage to the host and this one is only about whether the run would
        # be valid. The dedicated check asserts the message text, so this one
        # cannot pass for someone else's reason either.
        if min_prompt_rate is _UNSET:
            raise RunFault(
                "min_prompt_rate is required and has no default. It is the only\n"
                "witness to the DEVICE this endpoint is using: /api/ps reports\n"
                "size_vram == size and '100%% on GPU' on a software rasterizer\n"
                "too, and B3 served eight days that way at 1.21 tok/s. The\n"
                "value is registered in the run lock, not defaulted here.")
        self.min_prompt_rate = check_rate_floor(min_prompt_rate)
        # Counted, not inferred at the end: cells the gate could not score.
        self.rate_measured = 0
        self.rate_unmeasured = 0
        self.rate_min_seen = None

    def version(self):
        if self._version is None:
            # Through _get_json, NOT urllib directly. Until 2026-11-14 this
            # called urlopen here, so the self-test's patch of _get_json missed it
            # and every config_hash() in a suite that promises no network calls
            # made one. The suite now asserts the version it recorded is the fake.
            try:
                self._version = _get_json(
                    self.endpoint + "/api/version", timeout=20).get(
                        "version", "unknown")
            except Exception as e:
                self._version = "unknown (%s)" % e.__class__.__name__
        return self._version

    def model_digest(self):
        """The substrate pin, read from /api/tags, and a RunFault if it cannot be.

        This used to POST /api/show and read body["digest"]. On this Ollama
        /api/show does not carry that field, so every run recorded the bare
        string "unknown" -- while the digest that actually pinned the pilot came
        from a /api/tags read recorded by hand elsewhere. The field exists in
        /api/tags, per model entry, which is where it is now read from.

        It raises rather than degrading to "unknown". A provenance field that
        quietly becomes a plausible placeholder is worse than an absent one,
        because nothing downstream can tell the difference. Raising is free: the
        probes call config_hash() before the first generating call, so an
        unpinnable substrate stops a run at zero cost instead of after an hour.
        """
        if self._digest is None:
            try:
                tags = _get_json(self.endpoint + "/api/tags", timeout=30)
            except Exception as e:
                raise RunFault(
                    "cannot read /api/tags from %s (%s), so the model digest "
                    "cannot be pinned. Refusing to record an unpinned substrate: "
                    "the digest is what makes two runs comparable."
                    % (self.endpoint_id, e.__class__.__name__))
            models = tags.get("models")
            if not isinstance(models, list):
                raise ShapeChanged(
                    "/api/tags on %s returned no `models` list: keys=%r"
                    % (self.endpoint_id, sorted(tags.keys())))
            hit = None
            for m in models:
                if not isinstance(m, dict):
                    continue
                if self.model in (m.get("name"), m.get("model")):
                    hit = m
                    break
            if hit is None:
                raise RunFault(
                    "%s is not present in /api/tags on %s (%d models listed). A "
                    "model that is not on the endpoint cannot be pinned, and the "
                    "run must not proceed as though it had been."
                    % (self.model, self.endpoint_id, len(models)))
            dig = hit.get("digest") or hit.get("details", {}).get("digest")
            if not dig:
                raise ShapeChanged(
                    "the /api/tags entry for %s on %s carries no digest: keys=%r"
                    % (self.model, self.endpoint_id, sorted(hit.keys())))
            self._digest = dig[:16]
        return self._digest

    def config_hash(self, extra=None):
        import hashlib
        cfg = {
            "endpoint_id": self.endpoint_id,
            # See SystemOne.config_hash: the role is reassignable, the machine is
            # not. Both are recorded, neither is inferred.
            "hostport": self.hostport,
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
            # Ruling 9 item 2: `think` enters the config hash. This CHANGES
            # config_sha256 for every run from here on, so no new run is
            # hash-comparable to the two completed 216-cell runs -- their hash has
            # no `think` key, because they did not send the field. A hash that
            # stayed the same across a change in what is sent would be the defect.
            "think": getattr(self, "think", None),
            "think_basis": self.THINK_BASIS,
            # Was hardcoded None: the field looked recorded and was a literal, so
            # a seeded run and an unseeded one hashed identically. Now the chosen
            # value, with its basis.
            "seed": getattr(self, "seed", None),
            "seed_basis": self.SEED_BASIS,
            # self.PROMPT and self.ENUM, not the module's RUBRIC and LABELS:
            # the prompt and the answer space are most of what a config hash
            # IDENTIFIES. A binary run whose hash recorded the 4-way rubric's
            # sha beside four labels that were never offered would be a hash
            # about an instrument that was never run. For this class both are
            # the same objects as before, so the 4-way hash is unchanged.
            "rubric_sha256": _sha(self.PROMPT),
            "labels": list(self.ENUM),
            "run_id": self.run_id,
            "retries_basis": self.RETRIES_BASIS,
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
        # hostport and run_id are recorded on EVERY row, not just in a header.
        # A trace is append-only: a header describes the run that wrote it, and
        # says nothing about the rows a previous run left in the same file. The
        # pilot's trace held two rows from 2026-11-08, produced by different
        # physical hardware under the same endpoint letter, field-identical to
        # live rows except for the timestamp.
        rec = {"t": round(time.time(), 3),
               "t_iso": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "attempt": self.attempts,
               "run_id": self.run_id,
               "endpoint_id": self.endpoint_id,
               "hostport": self.hostport,
               "model": self.model,
               "consecutive_failures": self.consecutive_failures}
        rec.update(fields)
        try:
            with io.open(self.trace_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass

    # One builder for every row this class returns. It exists because the
    # http_error branch used to return a four-key dict while the success branch
    # returned fourteen: the rows P4 counts per order were the rows with no
    # `order` key. A schema that is uniform only while the error branch stays
    # empty is not uniform; the pilot got away with it by producing 0 of them.
    ROW_KEYS = ("outcome", "label", "note", "raw", "thinking", "thinking_chars",
                "http", "elapsed_s", "t_start_iso", "order", "rubric_sha256",
                "draw_index", "eval_count", "prompt_eval_count", "done_reason",
                # The server's own load timing. Absent until 2026-11-14, which is
                # why "was the model evicted mid-run?" could only be answered by
                # ranking cells on seconds-per-token and looking for a cold-load
                # excess. A derived witness that happens to agree is not a record.
                "load_duration",
                # The REST of the same response body. Dropped until
                # 2026-11-16: rung 1 persisted load_duration and
                # elapsed_s only, so its prompt-eval rate existed in no
                # artifact, and rung 2 discovered the rate by aborting on
                # a 300 s client deadline instead. For this rung the
                # prompt IS the cost -- 361 prompt tokens against 2-4
                # output tokens -- so prompt_eval_duration is the term
                # that decides whether a model can run the rung at all,
                # and it was the one term not written down.
                "prompt_eval_duration", "eval_duration",
                "total_duration",
                # The gate's own reading, per cell, recorded whether it
                # passed or not: a floor that records nothing leaves no way
                # to see how close a passing run was to the edge, and no way
                # to tell a run that was never measured from one that was.
                # None with a reason in prompt_rate_basis means the cell
                # could not speak to the rate -- a cache hit, not a pass.
                "prompt_rate_tok_s", "prompt_rate_basis",
                "retries", "fault")

    def _row(self, **fields):
        row = dict((k, None) for k in self.ROW_KEYS)
        # This client makes exactly ONE call per cell: there is no retry loop. A
        # bare 0 here would read as "no retry was needed", which is a measurement
        # nobody took, so the zero travels with its basis.
        row["retries"] = 0
        unknown = [k for k in fields if k not in self.ROW_KEYS]
        assert not unknown, "row field not in ROW_KEYS: %r" % (unknown,)
        row.update(fields)
        return row

    RETRIES_BASIS = ("0 by construction, not by luck: this client issues exactly one "
                     "call per cell and has no retry loop. A failure is either an "
                     "item row (5xx under the consecutive-failure threshold) or a "
                     "run-level abort. The field is present so a future retry loop "
                     "cannot arrive silently.")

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
            # TOP LEVEL, beside `stream`, NOT inside `options`. /api/chat takes the
            # thinking toggle as a request-level field; placed inside `options` it
            # is accepted and ignored, so the call succeeds, the record says
            # thinking-off, and the model thinks anyway. Always sent, never
            # inherited -- see THINK_BASIS.
            "think": self.think,
            # num_ctx is ALWAYS sent. Ruling 2026-11-14 item 6: never inherited.
            "options": {"temperature": self.temperature,
                        "num_ctx": self.num_ctx,
                        # ALWAYS sent, never inherited. See NUM_PREDICT_BASIS.
                        "num_predict": self.num_predict},
        }
        # An int is sent; a chosen None sends NOTHING, because sending a null seed
        # is not the same request as omitting the key and the difference is the
        # server's to interpret. See SEED_BASIS.
        if self.seed is not None:
            payload["options"]["seed"] = self.seed
        self.attempts += 1
        t0 = time.time()
        # Wall-clock START, not just a duration. elapsed_s says how long a cell
        # took; it cannot say when, and "when" is what separates this run's rows
        # from the rows a previous run left in the same append-only file.
        t_start_iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0))
        code, body = _post(self.endpoint + self.ROUTE, payload, self.timeout)
        elapsed = time.time() - t0
        self._trace(http=code, elapsed_s=round(elapsed, 3),
                    order=list(order or self.ENUM),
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
            return self._row(
                outcome="http_error", http=code,
                note=json.dumps(body)[:200], elapsed_s=round(elapsed, 3),
                t_start_iso=t_start_iso,
                # Recorded, not omitted: this is the row class P4 partitions by
                # order, and the branch that used to drop the axis under test.
                order=list(order) if order else list(self.ENUM),
                rubric_sha256=_sha(rubric), draw_index=draw_index,
                fault="http %s, item-level (below the consecutive-failure "
                      "threshold)" % code)
        if code != 200:
            raise RunFault("http %s from %s/%s: %r"
                           % (code, self.endpoint_id, self.model,
                              json.dumps(body)[:300]))
        self.consecutive_failures = 0

        # ---- the rate gate (Chris 2026-11-22 item 3) ----
        # BEFORE the body is interpreted. A label computed on a software
        # rasterizer is not a slow label, it is a label from a different
        # machine, and rung 1's 944 results are void for that reason rather
        # than merely expensive. So this raises RunFault -- a run-level
        # abort that writes nothing -- and never an item row.
        rate, rate_n, rate_why = prompt_rate_tok_s(body)
        if rate is None:
            self.rate_unmeasured += 1
        else:
            self.rate_measured += 1
            if self.rate_min_seen is None or rate < self.rate_min_seen:
                self.rate_min_seen = rate
            if rate < self.min_prompt_rate:
                raise RunFault(
                    "prompt eval ran at %.2f tok/s (%d tokens) on %s/%s, under "
                    "the %.2f tok/s floor. The measured GPU rates on this "
                    "endpoint are 269.5-547.9 tok/s and the measured llvmpipe "
                    "rate is 1.21 tok/s, so this is most likely NOT RUNNING ON "
                    "THE CARD -- check that the vzdump of VM 206 has not "
                    "claimed it again (it fires every Saturday 23:00 CST). The "
                    "run is invalid; rerun from the top, never splice."
                    % (rate, rate_n, self.endpoint_id, self.model,
                       self.min_prompt_rate))

        msg = body.get("message")
        if not isinstance(msg, dict) or "content" not in msg:
            raise ShapeChanged("no message.content in /api/chat response: keys=%r"
                               % (sorted(body.keys()),))
        raw = msg.get("content")
        # self.PARSE: see the ENUM/PARSE/PROMPT note above. The assertion two
        # lines down is what makes the swap safe -- any parser plugged in here
        # must still leave `label` set on a LABEL outcome and ONLY on one, or
        # it fires on the first cell rather than at the end of a run.
        outcome, label, note = self.PARSE(raw)
        # The invariant that makes the empty channel real. Asserted on every call,
        # not in a test: no branch may hand back a label the model did not give.
        assert (label is None) == (outcome != Outcome.LABEL), \
            "label/outcome disagree: %r / %r" % (label, outcome)
        think = msg.get("thinking") or ""
        return self._row(
            outcome=outcome,
            label=label,
            note=note,
            raw=raw if isinstance(raw, str) else repr(raw),
            # The preview stays capped; the LENGTH is recorded separately. The
            # pilot reported exactly 200 characters of thinking on all 216 rows,
            # which was this cap and not a property of the model.
            thinking=think[:200],
            thinking_chars=len(think),
            http=code,
            elapsed_s=round(elapsed, 3),
            t_start_iso=t_start_iso,
            order=list(order) if order else list(self.ENUM),
            rubric_sha256=_sha(rubric),
            draw_index=draw_index,
            eval_count=body.get("eval_count"),
            prompt_eval_count=body.get("prompt_eval_count"),
            # The only witness to truncation that does not depend on the budget
            # being explicit. The pilot could answer "was anything truncated?"
            # only because num_predict was set, making eval_count == 3072 exact.
            done_reason=body.get("done_reason"),
            # Nanoseconds, per Ollama. Non-zero means this cell paid for a load:
            # the direct witness to an eviction, recorded instead of inferred.
            load_duration=body.get("load_duration"),
            # Nanoseconds, per Ollama, straight from the body -- not
            # derived from elapsed_s, which includes transport and cannot
            # be split into prompt and generation after the fact.
            prompt_eval_duration=body.get("prompt_eval_duration"),
            eval_duration=body.get("eval_duration"),
            total_duration=body.get("total_duration"),
            # The gate's reading for THIS cell. Exactly one of the two is
            # set: a rate, or the reason there is none.
            prompt_rate_tok_s=(round(rate, 3) if rate is not None else None),
            prompt_rate_basis=rate_why,
        )


# The canary sentence is deliberately ORDINARY: this gate tests whether the
# thinking channel is closed and the answer channel is open, not whether the model
# is right. A hard sentence would conflate a dead toggle with a hard call.
CANARY_SENTENCE = "This verse is expounded at length by Gill in his comment."


class CanaryFailed(RunFault):
    """A thinking-off arm whose toggle did not take effect. A run-level fault
    before the run: the arm refuses to start rather than spending 216 cells to
    discover that `think` was ignored."""


def canary_thinking_off(client, sentence=None):
    """One real request that must come back with a NON-EMPTY answer AND
    thinking_chars == 0 before a thinking-off arm spends a cell. Ruling 9 item 2.

    Why a live call and not a unit test: the born-tests below prove the field
    reaches the wire at the top level, which is a property of THIS code. Whether
    the SERVER honours it is a property of the server, the model and the Ollama
    build, and nothing local can answer it. The measured failure mode on the
    OpenAI-compatible route is that the toggle is accepted and dropped, i.e. a 200
    with thinking intact -- so the only gate that can see it reads the thinking
    length back off a real response.

    Two directions, both of them refusals:
      - thinking_chars != 0  -> the toggle was accepted and ignored.
      - an empty answer      -> the toggle closed the thinking channel and the
                                answer channel with it, which on this model is the
                                failure the num_predict comments describe.
    Both are run-level: the arm does not start.

    This is NOT a correctness check and does not gate on the label. It also does
    not change how empties are counted DURING a run: those stay in the
    denominator, as a measurement of the arm.

    Returns the canary record for the run header. The draw is marked
    draw_index="canary" -- a string, not a numeric sentinel -- so it can never be
    read as cell 0 or cell -1 of the results.
    """
    if client.think is not False:
        raise CanaryFailed(
            "canary_thinking_off called on an arm with think=%r. This gate can "
            "only vouch for a thinking-OFF arm; calling it on a thinking-ON arm "
            "would record a passed gate that asserted nothing."
            % (client.think,))
    row = client.draw(sentence or CANARY_SENTENCE, order=LABELS,
                      draw_index="canary")
    rec = {
        "canary": "thinking_off",
        "sentence": sentence or CANARY_SENTENCE,
        "http": row.get("http"),
        "outcome": row.get("outcome"),
        "label": row.get("label"),
        "answer_chars": len(row.get("raw") or ""),
        "thinking_chars": row.get("thinking_chars"),
        "eval_count": row.get("eval_count"),
        "elapsed_s": row.get("elapsed_s"),
        "done_reason": row.get("done_reason"),
        "basis": client.THINK_BASIS,
        # THE TERMS OF THE RATE, not only the rate. This record is the evidence
        # that a thinking-off arm may start, and on this endpoint it is also the
        # evidence about the DEVICE: the rate floor is the only gate that can
        # see a software rasterizer, because /api/ps reported "100% on GPU"
        # through eight days of serving on llvmpipe. A rate stored without its
        # count and its duration cannot be audited when the floor fires, and
        # cannot be compared with the 481-548 tok/s readings taken at rung
        # length -- a short canary prompt is a different denominator, not a
        # faster card. prompt_rate_basis carries the REASON when the rate is
        # not measurable, so an unmeasurable rate stays visible as such instead
        # of reading like an absent one.
        "prompt_eval_count": row.get("prompt_eval_count"),
        "prompt_eval_duration": row.get("prompt_eval_duration"),
        "prompt_rate_tok_s": row.get("prompt_rate_tok_s"),
        "prompt_rate_basis": row.get("prompt_rate_basis"),
    }
    if row.get("http") != 200:
        raise CanaryFailed(
            "canary request did not return 200 (http=%r, %r). The arm does not "
            "start: a gate that cannot reach the model has not checked the toggle."
            % (row.get("http"), row.get("note")))
    if not (row.get("raw") or "").strip():
        raise CanaryFailed(
            "canary returned an EMPTY answer with thinking_chars=%r. On this model "
            "a closed thinking channel plus an empty answer channel is the shape "
            "that returns 200 and says nothing, so the arm does not start. Canary "
            "record: %r" % (row.get("thinking_chars"), rec))
    if row.get("thinking_chars") != 0:
        raise CanaryFailed(
            "canary returned %r characters of thinking with think=False: the "
            "toggle was ACCEPTED AND IGNORED. The arm does not start -- a run "
            "under this config would record thinking-off for a model that thought. "
            "Canary record: %r" % (row.get("thinking_chars"), rec))
    return rec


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
    # FIXED 2026-11-14, as the previous text of this constant said it must be
    # before the hosted arm ran. This route exposes max_tokens, the equivalent
    # knob, and it is now sent explicitly -- so this arm's budget is recorded as
    # SENT rather than inherited. That matters for the same reason it matters on
    # the local arm: inheriting a value is indistinguishable in the output from
    # sending one, so every stored config hash that merely inherited becomes a
    # false record of what was sent the day the provider's default moves, with
    # nothing to mark the change.
    NUM_PREDICT_BASIS = ("SENT as max_tokens on every request, explicit and never "
                         "inherited. This route exposes the knob and this client now "
                         "uses it; the provider default no longer applies. (num_ctx "
                         "remains genuinely absent on this route -- a knob that does "
                         "not exist is a different case from one that was skipped.)")

    # This route has NO thinking toggle of the /api/chat kind, and the dangerous
    # part is that sending one is not an error: an OpenAI-compatible endpoint
    # accepts unknown top-level fields and drops them, so a `think: false` here
    # would return 200, record thinking-off in the config hash, and let the model
    # reason for as long as it likes. Measured on Ollama's own /v1 route: the
    # toggle is dropped. So this arm refuses the argument instead of pretending to
    # honour it; a thinking-off hosted arm needs this route's own mechanism, and
    # until that is built and measured, there is no thinking-off hosted arm.
    # This route does expose a seed, but a hosted provider honours it at best
    # on a good day, and this client does not send one yet. So the field is a
    # recorded absence rather than a claim: an arm here is unseeded, and says so.
    SEED_BASIS = ("NOT SENT by this client. The route exposes a seed and the "
                  "provider may or may not honour it, so a sent seed would be a "
                  "claim about determinism nobody measured. This arm is unseeded "
                  "and the record says unseeded")
    THINK_BASIS = ("NOT SENDABLE on this route and therefore REFUSED at "
                   "construction, never silently accepted: an OpenAI-compatible "
                   "endpoint drops an unknown top-level field and returns 200, "
                   "which would record thinking-off for a model that thought")

    def __init__(self, model, temperature, repo=None, timeout=300,
                 endpoint="https://openrouter.ai", run_id=None, num_predict=None,
                 think=None):
        if think is not None:
            raise RunFault(
                "think=%r was passed to the hosted arm, which cannot send it. This "
                "route drops an unknown top-level field and returns 200, so "
                "accepting the argument would record thinking-off for a model that "
                "thought. See OpenRouterClassifier.THINK_BASIS." % (think,))
        self.think = None
        self.seed = None          # see SEED_BASIS: a recorded absence, not a claim
        self.endpoint = endpoint.rstrip("/")
        self.hostport = "openrouter.ai"
        self.endpoint_id = "OPENROUTER"
        self.model = model
        self.temperature = float(temperature)
        self.num_ctx = None   # see NUM_CTX_BASIS: not a knob on this route
        # Required and sent, exactly as on the local arm. Previously hardcoded to
        # None with a basis string admitting the defect; the knob exists on this
        # route, so skipping it inherited the provider's budget silently.
        if (not isinstance(num_predict, int) or isinstance(num_predict, bool)
                or num_predict <= 0):
            raise RunFault(
                "num_predict must be given explicitly as a positive int, got %r. "
                "This route accepts max_tokens, so the budget is a knob that "
                "exists: inheriting it would record a provider default as though "
                "it had been chosen." % (num_predict,))
        self.num_predict = num_predict
        # Required here for the same reasons as on the local arm; see that
        # constructor. A hosted arm needs them more, not less: the model id is a
        # floating alias, so the run boundary is the only thing that makes two
        # days of rows distinguishable.
        if not repo:
            raise RunFault(
                "repo is required: git_head and git_dirty must describe the tree "
                "the running code came from. Pass code_repo_root(__file__).")
        if not run_id or not str(run_id).strip():
            raise RunFault(
                "run_id is required: this arm's model id is a FLOATING alias, so "
                "rows from different days are not the same substrate and must be "
                "separable by run.")
        self.repo = repo
        self.run_id = str(run_id).strip()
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
                   "temperature": self.temperature,
                   # ALWAYS sent. See NUM_PREDICT_BASIS: this is the knob that
                   # exists on this route and used to be skipped.
                   "max_tokens": self.num_predict}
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
        outcome, label, note = self.PARSE(raw)
        # A truncated answer is not a verdict, whatever it happens to contain.
        if finish not in (None, "stop", "end_turn") and outcome == Outcome.LABEL:
            outcome, label, note = (Outcome.UNPARSEABLE, None,
                                    "finish_reason=%r: truncated, not a verdict" % finish)
        assert (label is None) == (outcome != Outcome.LABEL)
        return {"outcome": outcome, "label": label, "note": note,
                "raw": raw if isinstance(raw, str) else repr(raw),
                "http": code, "elapsed_s": round(elapsed, 3),
                "order": list(order) if order else list(self.ENUM),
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


EXPECTED_CHECKS = 126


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
    _b_hostports = sorted(hp for hp, lab in ENDPOINT_IDS.items() if lab == "B4")
    assert len(_b_hostports) == 1, \
        "ENDPOINT_IDS must label exactly one host B4, found %r" % (_b_hostports,)
    B_HOSTPORT = _b_hostports[0]
    B_URL = "http://" + B_HOSTPORT
    _d_hostports = sorted(hp for hp, lab in ENDPOINT_IDS.items() if lab == "D")
    assert len(_d_hostports) == 1, "ENDPOINT_IDS must label exactly one host D"
    D_URL = "http://" + _d_hostports[0]

    SELFTEST_REPO = code_repo_root(__file__)

    def CC(endpoint, model, temperature, **kw):
        """Self-test constructor. Supplies every now-required argument so the
        cases below keep testing what they name; the dedicated checks further
        down call ChatClassifier directly to prove each requirement is live."""
        kw.setdefault("num_ctx", 4096)
        kw.setdefault("num_predict", 3072)
        kw.setdefault("think", True)
        kw.setdefault("seed", None)
        kw.setdefault("repo", SELFTEST_REPO)
        kw.setdefault("run_id", "selftest")
        # The floor CC supplies is the geometric midpoint of the two measured
        # modes (sqrt(1.21 * 269.5)); the dedicated checks below call the
        # constructor directly to prove the requirement is live.
        kw.setdefault("min_prompt_rate", 18.1)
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

    # -- the enum is a parameter, and the 4-way spelling is unchanged ---------
    # The checks above pin parse_label's behaviour on its own fixtures. This one
    # pins the thing they cannot see: that the two spellings agree across EVERY
    # outcome class, including the two that the generalisation touches (the enum
    # scan and MULTI_LABEL). A fixture-by-fixture equality is the only form of
    # "identical" worth asserting here -- the function was reparameterised, so
    # agreeing on one happy path would say nothing.
    _pe_fixtures = ["attribution", "locator", "own_voice", "unclear", "",
                    "   ", None, "I cannot answer that.",
                    "I won't choose between attribution and locator",
                    "attribution and locator", "Attribution.", "banana",
                    "it is the sort of place where he merely points the reader "
                    "somewhere else entirely and says nothing himself"]
    ck("parse_label is exactly parse_enum over the 4 labels, on every outcome "
       "class including the two the generalisation touches",
       all(parse_label(f) == parse_enum(f, LABELS) for f in _pe_fixtures)
       and len(set(parse_label(f)[0] for f in _pe_fixtures)) >= 5)

    # The binary answer space, through the SAME branch order. Each case names
    # the branch it exercises, because the order is the content of the function
    # and a binary instrument that resolved MULTI_LABEL by taking the first word
    # would be the harness inventing the verdict.
    _yn = ("yes", "no")
    ck("the binary space keeps the branch ORDER: empty before unparseable, "
       "refusal before extraction, multi never resolved",
       parse_enum("", _yn)[0] == Outcome.EMPTY
       and parse_enum(None, _yn)[0] == Outcome.EMPTY
       and parse_enum("I cannot say whether that is a yes or a no", _yn)[0]
           == Outcome.REFUSED
       and parse_enum("yes and no", _yn)[:2] == (Outcome.MULTI_LABEL, None)
       and parse_enum("no", _yn)[:2] == (Outcome.LABEL, "no")
       and parse_enum("Yes.", _yn)[:2] == (Outcome.LABEL, "yes")
       and parse_enum("maybe", _yn)[0] == Outcome.OFF_ENUM)
    ck("a binary answer that IS the token is noted `clean`, and one dug out of "
       "prose is not -- the note is what makes a one-word instruction auditable",
       parse_enum("yes", _yn)[2] == "clean"
       and parse_enum("Yes, he states it plainly", _yn)[2]
           == "extracted from prose")

    # The guard on the answer space itself. Each of these tokens is unfindable
    # by the word scanner, so without the guard every cell of a 472-cell run
    # would be a plausible-looking OFF_ENUM row.
    for _bad in (("Yes", "No"), ("yes", "no answer"), ("yes", "non-committal"),
                 ("yes", 7)):
        try:
            parse_enum("yes", _bad)
            ck("unmatchable answer-space token %r is refused" % (_bad,), False)
        except RunFault as e:
            ck("unmatchable answer-space token %r is refused" % (_bad,),
               "never be found in any answer" in str(e))
    try:
        parse_enum("yes", ())
        ck("an empty answer space is refused", False)
    except RunFault as e:
        ck("an empty answer space is refused",
           "no outcome it could return" in str(e))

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
            OpenRouterClassifier("anthropic/claude-sonnet-5.5", 0.0,
                                 repo=SELFTEST_REPO, run_id="selftest",
                                 num_predict=3072)
            ck("hosted arm refuses with no key present", False)
        except EndpointRefused:
            ck("hosted arm refuses with no key present", True)
        os.environ[OpenRouterClassifier.KEY_ENV] = "not-a-real-key-selftest-only"
        c = OpenRouterClassifier("anthropic/claude-sonnet-5.5", 0.0,
                                 repo=SELFTEST_REPO, run_id="selftest",
                                 num_predict=3072)
        ck("hosted arm constructs when the key NAME is set", c.model_resolved is None)
        h = c.config_hash()
        ck("hosted config records the floating-alias limitation",
           "FLOATING ALIAS" in h["pin"])
        ck("hosted config records the key by NAME only",
           h["key_env_var"] == "OPENROUTER_API_KEY"
           and "not-a-real-key-selftest-only" not in json.dumps(h))

        # -- the budget is required here too, for the same reason -------------
        for _bad, _what in ((None, "absent"), (0, "zero")):
            try:
                OpenRouterClassifier("anthropic/claude-sonnet-5.5", 0.0,
                                     repo=SELFTEST_REPO, run_id="selftest",
                                     num_predict=_bad)
                ck("hosted arm requires num_predict (%s)" % _what, False)
            except RunFault:
                ck("hosted arm requires num_predict (%s)" % _what, True)
        ck("hosted arm carries num_predict on the instance", c.num_predict == 3072)

        # -- and it is in the REQUEST BYTES, not only in the basis string -----
        # NUM_PREDICT_BASIS is prose and can drift from the payload. urlopen is
        # replaced for the duration and restored in the finally below, so the body
        # is captured and nothing leaves this process: the fake raises a 401,
        # which is the path a real provider 401 takes through draw().
        _cap = {}
        _real_urlopen = urllib.request.urlopen

        def _fake_urlopen(req, timeout=None):
            _cap["body"] = json.loads(req.data.decode("utf-8"))
            raise urllib.error.HTTPError(
                req.full_url, 401, "selftest: no call was made", {},
                io.BytesIO(b'{"error":"selftest, not a real request"}'))

        try:
            urllib.request.urlopen = _fake_urlopen
            _or = OpenRouterClassifier("anthropic/claude-sonnet-5.5", 0.7,
                                       repo=SELFTEST_REPO, run_id="selftest",
                                       num_predict=2048)
            try:
                _or.draw("a sentence that is never sent anywhere")
            except RunFault:
                pass          # expected: the 401 means no call left this process
        finally:
            urllib.request.urlopen = _real_urlopen
        # Liveness FIRST. Without it the two checks below would assert over an
        # empty dict and pass on nothing if the interception had not happened.
        ck("the hosted request was intercepted, so the next two see a real body",
           "body" in _cap)
        ck("the hosted request body carries max_tokens",
           "max_tokens" in _cap.get("body", {}))
        ck("max_tokens in the body equals the num_predict that was required",
           _cap.get("body", {}).get("max_tokens") == 2048)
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
       and all(l["endpoint_id"] == "B4" for l in lines))
    # The endpoint LABEL is a role: it has named three machines, and a stale row
    # from a retired one is field-identical to a live row without these two.
    ck("every trace row carries hostport and run_id",
       all(l.get("hostport") == c.hostport and l.get("run_id") == "selftest"
           for l in lines))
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
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, repo=SELFTEST_REPO,
                       run_id="selftest")
        ck("num_ctx must be explicit", False)
    except RunFault:
        ck("num_ctx must be explicit", True)
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=0,
                       repo=SELFTEST_REPO, run_id="selftest")
        ck("num_ctx must be a positive int", False)
    except RunFault:
        ck("num_ctx must be a positive int", True)

    # -- min_prompt_rate is required too (Chris 2026-11-22 item 3) -------------
    # Asserts the MESSAGE, not merely that something was raised: this check
    # sits last in the constructor precisely so the others keep failing for
    # their own reasons, and a bare `except RunFault` here would be the same
    # mistake in the other direction.
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096,
                       num_predict=3072, think=True, seed=None,
                       repo=SELFTEST_REPO, run_id="selftest")
        ck("min_prompt_rate must be explicit", False)
    except RunFault as e:
        ck("min_prompt_rate must be explicit, and says so by name",
           "min_prompt_rate is required" in str(e))
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096,
                       num_predict=3072, think=True, seed=None,
                       min_prompt_rate=1.0,
                       repo=SELFTEST_REPO, run_id="selftest")
        ck("a floor inside the llvmpipe mode is refused at construction", False)
    except RunFault as e:
        ck("a floor inside the llvmpipe mode is refused at construction",
           "gates nothing" in str(e))
    _mr = CC(B_URL, NONCRASHER_B, 0.0, min_prompt_rate=42.0)
    ck("the floor is carried on the instance, with the counters zeroed",
       _mr.min_prompt_rate == 42.0 and _mr.rate_measured == 0
       and _mr.rate_unmeasured == 0 and _mr.rate_min_seen is None)

    # -- num_ctx reaches the record --------------------------------------------
    _c = CC(B_URL, NONCRASHER_B, 0.0, num_ctx=8192)
    ck("num_ctx is carried on the instance", _c.num_ctx == 8192)

    # -- num_predict is required too, and reaches the record -------------------
    # Same law as num_ctx and temperature, and the one with teeth on this model:
    # a budget below the thinking channel returns 200 with an empty answer. The
    # direct constructor, not CC, because CC now supplies num_predict.
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096,
                       repo=SELFTEST_REPO, run_id="selftest")
        ck("num_predict must be explicit", False)
    except RunFault:
        ck("num_predict must be explicit", True)
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=0,
                       repo=SELFTEST_REPO, run_id="selftest")
        ck("num_predict must be a positive int", False)
    except RunFault:
        ck("num_predict must be a positive int", True)
    _p = CC(B_URL, NONCRASHER_B, 0.0, num_predict=1234)
    ck("num_predict is carried on the instance", _p.num_predict == 1234)
    # The two bases must still differ -- the routes expose different knobs and a
    # shared string would hide it -- but the second clause USED to read
    # `"NOT SENT" in OpenRouterClassifier.NUM_PREDICT_BASIS`, pinning the check to
    # the defect. That clause failed the day the defect was fixed (2026-11-14),
    # which is the check working and also the test-precondition lesson: a check
    # pinned to a snapshot of what it watches stops testing what it names. The
    # intent is kept; the clause now names the behaviour, and the BYTES are
    # asserted separately below, because this constant is prose.
    ck("num_predict basis is route-specific",
       ChatClassifier.NUM_PREDICT_BASIS != OpenRouterClassifier.NUM_PREDICT_BASIS
       and "SENT as max_tokens" in OpenRouterClassifier.NUM_PREDICT_BASIS)

    # -- the machine, the run boundary, and the label that is not reused -------
    # config_hash calls version() and model_digest(), both of which GET, and BOTH
    # now go through _get_json -- version() called urlopen directly until
    # 2026-11-14, so this patch covered half of what the comment claimed and the
    # suite made a live GET per config_hash(). _get_json
    # is patched through this module's own globals() -- never `import rubric_chat`,
    # which builds a second module object when this file runs as __main__, leaving
    # the real function in place and firing live calls at B3 from a suite that
    # promises it makes none.
    _g = globals()
    _real_get_json = _g["_get_json"]

    def _fake_get_json(url, timeout=None):
        if url.endswith("/api/version"):
            return {"version": "0.40.16-selftest"}
        if url.endswith("/api/tags"):
            return {"models": [{"name": NONCRASHER_B, "digest": "d" * 64}]}
        raise AssertionError("unexpected GET in selftest: %s" % url)

    try:
        _g["_get_json"] = _fake_get_json
        _cfg = CC(B_URL, NONCRASHER_B, 0.0).config_hash()
    finally:
        _g["_get_json"] = _real_get_json
    ck("config_hash records hostport: the MACHINE, not only the role",
       _cfg.get("hostport") == B_HOSTPORT)
    ck("config_hash records run_id: the run boundary",
       _cfg.get("run_id") == "selftest")
    # The detector for the above. A live version and a degraded "unknown (...)"
    # are both plausible data; only the fake string proves the patch was in the
    # path. version()'s broad except would otherwise swallow the fake getter's
    # AssertionError and record "unknown (AssertionError)" as if it were a read.
    ck("the suite's config_hash made NO live GET: the version is the fake one",
       _cfg.get("ollama_version") == "0.40.16-selftest")
    # The module asserts the label resolves to exactly one host. This asserts
    # WHICH label, which is what the 2026-11-14 ruling is about: "B" named the
    # Thunderbolt enclosure on ai1 and then the Windows VM at .100, so a result
    # stored under the bare letter cannot say which machine produced it.
    ck("ENDPOINT_IDS labels .198 as B4, a letter that has never named another host",
       ENDPOINT_IDS.get(B_HOSTPORT) == "B4")

    # -- the crasher table is keyed by machine, not by label -------------------
    # A bare label key is the defect this guard had: it matches nothing after a
    # re-key, so the guard refuses nothing while still looking present.
    ck("ROUTE_CRASHERS is keyed by hostport, not by label",
       bool(ROUTE_CRASHERS) and all(":" in k for k in ROUTE_CRASHERS))

    # -- repo and run_id are required, each for the reason it names ----------
    # num_ctx and num_predict are supplied here so that a RunFault can only be
    # about the argument under test.
    # think=True and seed=None are supplied in all three: both are required and
    # validated before repo, so without them the RunFault these cases catch would
    # be about the thinking toggle or the seed, and each check would pass while
    # testing nothing it names.
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=3072,
                       think=True, seed=None, run_id="selftest")
        ck("repo must be explicit, never os.getcwd()", False)
    except RunFault as e:
        ck("repo must be explicit, never os.getcwd()", "repo is required" in str(e))
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=3072,
                       think=True, seed=None, repo=SELFTEST_REPO)
        ck("run_id must be explicit", False)
    except RunFault as e:
        ck("run_id must be explicit", "run_id is required" in str(e))
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=3072,
                       think=True, seed=None, repo=SELFTEST_REPO,
                       run_id="   ")
        ck("a blank run_id is not a run_id", False)
    except RunFault as e:
        ck("a blank run_id is not a run_id", "run_id is required" in str(e))
    ck("run_id reaches the config record",
       CC(B_URL, NONCRASHER_B, 0.0, run_id="abc123").run_id == "abc123")

    # -- the row schema is uniform across BOTH branches of draw() ------------
    # The defect this catches: the http_error branch returned four keys while the
    # success branch returned fourteen, so the rows P4 counts per order were the
    # rows with no `order` key. It survived the pilot because the pilot produced
    # zero error rows -- a schema that is uniform only when a branch is empty is
    # not uniform, so both branches are exercised here with _post replaced.
    # Patched through this module's OWN globals, never through
    # `import rubric_chat`: run as a script this file is __main__, so importing
    # its own name would build a SECOND module object and patch that one --
    # leaving draw() pointing at the real _post and firing live calls at the
    # endpoint from inside a suite that promises it makes none.
    _g = globals()
    _real_post = _g["_post"]
    _fake = {}

    def _fake_post(url, payload, timeout):
        return _fake["code"], _fake["body"]

    try:
        _g["_post"] = _fake_post
        _rc = CC(B_URL, NONCRASHER_B, 0.0)
        _fake["code"] = 200
        _fake["body"] = {"message": {"content": "attribution", "thinking": "t" * 450},
                         "eval_count": 11, "prompt_eval_count": 7,
                         "done_reason": "stop"}
        ok_row = _rc.draw("a sentence", order=LABELS, draw_index=0)
        _fake["code"] = 503
        _fake["body"] = {"error": "unavailable"}
        err_row = _rc.draw("a sentence", order=LABELS, draw_index=1)
    finally:
        _g["_post"] = _real_post

    ck("success and item-error rows have the SAME key set",
       sorted(ok_row.keys()) == sorted(err_row.keys()))
    ck("every row key is declared in ROW_KEYS",
       sorted(ok_row.keys()) == sorted(ChatClassifier.ROW_KEYS))

    # -- the three instrument hooks ------------------------------------------
    # First, that the 4-way arm holds EXACTLY what was hardcoded. This is the
    # whole safety claim of the indirection -- it buys a second instrument and
    # changes nothing about the first -- and it is asserted as object identity,
    # not equality, so a re-derived lookalike does not pass for the original.
    # Identity, not equality, and it is the STRICTER of the two claims: an
    # EQUAL lookalike -- a re-derived build_rubric(LABELS), a copied tuple --
    # would leave config_sha256 byte-identical, so check 4 below could not see
    # it. What identity buys is the declaration: each hook has exactly one
    # correct value, and a re-derivation that is equal today drifts the day
    # build_rubric or LABELS changes. Caught here, at the declaration, rather
    # than later as an unexplained hash.
    ck("the hooks hold the 4-way instrument itself and not an equal lookalike, "
       "in both classes, and the hosted class shadows none of them",
       ChatClassifier.ENUM is LABELS and ChatClassifier.PROMPT is RUBRIC
       and ChatClassifier.PARSE is parse_label
       and OpenRouterClassifier.ENUM is LABELS
       and OpenRouterClassifier.PROMPT is RUBRIC
       and OpenRouterClassifier.PARSE is parse_label
       and "PARSE" not in OpenRouterClassifier.__dict__
       and "ENUM" not in OpenRouterClassifier.__dict__
       and "PROMPT" not in OpenRouterClassifier.__dict__)

    # Second, that draw() USES them. A hook nothing reads is a comment, and a
    # subclass whose rows still recorded the 4-way enum would be recording an
    # instrument it was never asked under. Exercised through a real draw with
    # _post faked, and with NO `order` argument -- the branch that defaults.
    class _Spy(ChatClassifier):
        ENUM = ("ja", "nein")
        PROMPT = "answer ja or nein"
        PARSE = staticmethod(lambda raw: (Outcome.LABEL, "ja", "spy-parser"))

    try:
        _g["_post"] = _fake_post
        _spy = _Spy(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=8,
                    think=False, seed=7, repo=SELFTEST_REPO, run_id="selftest",
                    min_prompt_rate=18.1)
        _fake["code"] = 200
        _fake["body"] = {"message": {"content": "ja"}, "eval_count": 1,
                         "prompt_eval_count": 7, "done_reason": "stop"}
        _spy_row = _spy.draw("a sentence", rubric="answer ja or nein",
                             draw_index=0)
    finally:
        _g["_post"] = _real_post
    ck("draw() takes the answer space from ENUM, so a row cannot record the "
       "enum of an instrument it was not asked under",
       _spy_row["order"] == ["ja", "nein"])
    ck("draw() takes the parser from PARSE, so a different answer space is "
       "read by its own parser and not by the 4-way one",
       _spy_row["label"] == "ja" and _spy_row["note"] == "spy-parser")

    # Third, the config hash. Both terms are checked in BOTH directions in one
    # pass: the subclass's hash names its own prompt and labels, and the 4-way
    # hash still names the module's. A one-sided check here would pass over an
    # indirection that quietly made every arm binary.
    def _fake_get_json_hooks(url, timeout=None):
        if url.endswith("/api/version"):
            return {"version": "0.40.16-selftest"}
        if url.endswith("/api/tags"):
            return {"models": [{"name": NONCRASHER_B, "digest": "d" * 64}]}
        raise AssertionError("unexpected GET in selftest: %s" % url)

    _real_gj = _g["_get_json"]
    try:
        _g["_get_json"] = _fake_get_json_hooks
        _h_spy = _spy.config_hash()
        _h_4way = CC(B_URL, NONCRASHER_B, 0.0).config_hash()
    finally:
        _g["_get_json"] = _real_gj
    ck("the config hash names the instrument's OWN prompt and answer space, "
       "and the 4-way arm's hash is unchanged by the indirection",
       _h_spy["labels"] == ["ja", "nein"]
       and _h_spy["rubric_sha256"] == _sha("answer ja or nein")
       and _h_4way["labels"] == list(LABELS)
       and _h_4way["rubric_sha256"] == _sha(RUBRIC))

    # Fourth, the record a run leaves ON DISK. The mutation run found this
    # gap: reverting the trace's fallback to the 4-way enum left the suite
    # green, because every classifier built above has trace_path=None, so
    # _trace returns on its first line and no check in 117 ever read a trace.
    # And the error-row branch, though exercised, is exercised WITH an explicit
    # order, so the fallback a binary cell takes never ran either. Both are
    # read here from the bytes, and both branches of draw() are drawn with no
    # `order` argument at all.
    import shutil
    _tr_dir = tempfile.mkdtemp(prefix="rubric_chat_selftest_")
    _tr = os.path.join(_tr_dir, "trace.jsonl")
    try:
        _g["_post"] = _fake_post
        _spy_t = _Spy(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=8,
                      think=False, seed=7, repo=SELFTEST_REPO,
                      run_id="selftest", min_prompt_rate=18.1, trace_path=_tr)
        _fake["code"] = 200
        _fake["body"] = {"message": {"content": "ja"}, "eval_count": 1,
                         "prompt_eval_count": 7, "done_reason": "stop"}
        _spy_t.draw("a sentence", rubric="answer ja or nein", draw_index=0)
        _fake["code"] = 503
        _fake["body"] = {"error": "unavailable"}
        _spy_err = _spy_t.draw("a sentence", rubric="answer ja or nein",
                               draw_index=1)
        _tr_lines = [json.loads(l) for l in
                     io.open(_tr, "r", encoding="utf-8").read().splitlines()
                     if l.strip()]
    finally:
        _g["_post"] = _real_post
        try:
            shutil.rmtree(_tr_dir)
        except Exception:
            pass
    ck("the trace line and the item-error row both name the instrument that "
       "was actually asked -- the two records a post-mortem reads",
       len(_tr_lines) == 2
       and all(r["order"] == ["ja", "nein"] for r in _tr_lines)
       and _spy_err["order"] == ["ja", "nein"]
       and _spy_err["outcome"] == "http_error")

    # Fifth, the hosted route, which this suite cannot call live: its draw()
    # must not reach past the hooks to the module globals. Asserted over source
    # with COMMENT LINES STRIPPED -- an unstripped check would be satisfied by
    # the word appearing in a comment, which is the furniture-passes-the-gate
    # defect, and the strings asserted on appear in comments in this file.
    import inspect as _inspect
    _hosted_src = u"\n".join(
        l for l in _inspect.getsource(OpenRouterClassifier.draw).split("\n")
        if not l.strip().startswith("#"))
    ck("the hosted draw() reads the hooks, not the module's 4-way enum and "
       "parser -- the one path this suite cannot exercise live",
       "parse_label(" not in _hosted_src and "list(LABELS)" not in _hosted_src
       and "self.PARSE(" in _hosted_src and "self.ENUM" in _hosted_src)
    ck("the item-error row keeps the axis under test",
       err_row["order"] == list(LABELS) and err_row["draw_index"] == 1)
    ck("the item-error row names its fault", bool(err_row["fault"]))
    ck("done_reason is captured from the response",
       ok_row["done_reason"] == "stop")
    ck("thinking is previewed at 200 chars but its LENGTH is recorded",
       len(ok_row["thinking"]) == 200 and ok_row["thinking_chars"] == 450)
    ck("wall-clock start is recorded, not only a duration",
       bool(ok_row["t_start_iso"]) and bool(err_row["t_start_iso"]))
    ck("retries is 0 by construction and travels with its basis",
       ok_row["retries"] == 0 and "no retry loop" in ChatClassifier.RETRIES_BASIS)
    try:
        _rc._row(not_a_field=1)
        ck("_row refuses an undeclared field", False)
    except AssertionError:
        ck("_row refuses an undeclared field", True)

    # -- the thinking toggle: required, typed, and ON THE WIRE -----------------
    # Ruling 9 item 2. Every check here is a born-test: the lever did not exist
    # before this commit, so none of them could have passed by accident.
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=3072,
                       seed=None, repo=SELFTEST_REPO, run_id="selftest")
        ck("think must be explicit", False)
    except RunFault as e:
        ck("think must be explicit", "think must be given explicitly" in str(e))
    # The string that looks most like the value is the one that would invert it:
    # think="false" is a non-empty string and a truth test would send it as ON.
    _bad_takes = []
    for _bad in ("false", "true", 0, 1, None):
        try:
            ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096,
                           num_predict=3072, seed=None, repo=SELFTEST_REPO,
                           run_id="selftest", think=_bad)
            _bad_takes.append(_bad)
        except RunFault:
            pass
    ck("think must be a BOOL, not a truthy or falsy stand-in", not _bad_takes)

    _t_off = CC(B_URL, NONCRASHER_B, 0.0, think=False)
    _t_on = CC(B_URL, NONCRASHER_B, 0.0, think=True)
    ck("think is carried on the instance, both ways",
       _t_off.think is False and _t_on.think is True)

    # The wire shape. A payload-capturing _post, because the whole defect class
    # here is a field that is sent to the wrong level and silently ignored: only
    # the bytes can say where it went.
    _g2 = globals()
    _real_post2 = _g2["_post"]
    _real_get2 = _g2["_get_json"]
    _seen = {}

    def _capture_post(url, payload, timeout):
        _seen["payload"] = payload
        return 200, {"message": {"content": "attribution", "thinking": ""},
                     "eval_count": 9, "prompt_eval_count": 7,
                     "done_reason": "stop"}

    def _selftest_get(url, timeout=None):
        if url.endswith("/api/version"):
            return {"version": "0.40.16-selftest"}
        if url.endswith("/api/tags"):
            return {"models": [{"name": NONCRASHER_B, "digest": "d" * 64}]}
        raise AssertionError("unexpected GET in selftest: %s" % url)

    try:
        _g2["_post"] = _capture_post
        _g2["_get_json"] = _selftest_get
        _t_off.draw("a sentence", order=LABELS, draw_index=0)
        _off_payload = _seen["payload"]
        _t_on.draw("a sentence", order=LABELS, draw_index=0)
        _on_payload = _seen["payload"]
        # The canary, exercised against a server that honours the toggle.
        _canary_ok = canary_thinking_off(_t_off)
        # ... and against the two failures it exists to catch.
        def _bad_post(body):
            def _p(url, payload, timeout):
                return 200, body
            return _p
        _g2["_post"] = _bad_post(
            {"message": {"content": "attribution", "thinking": "t" * 900},
             "eval_count": 300, "prompt_eval_count": 7, "done_reason": "stop"})
        try:
            canary_thinking_off(_t_off)
            _ignored_caught = False
        except CanaryFailed:
            _ignored_caught = True
        _g2["_post"] = _bad_post(
            {"message": {"content": "   ", "thinking": ""},
             "eval_count": 1, "prompt_eval_count": 7, "done_reason": "stop"})
        try:
            canary_thinking_off(_t_off)
            _empty_caught = False
        except CanaryFailed:
            _empty_caught = True
        # Inside the patched block: config_hash reads /api/version and /api/tags,
        # and this suite makes no network calls. Both instances cache after the
        # first read, so the dicts are taken here and asserted below.
        _cfg_off = _t_off.config_hash()
        _cfg_on = _t_on.config_hash()
    finally:
        _g2["_post"] = _real_post2
        _g2["_get_json"] = _real_get2

    ck("think:false reaches the wire at the TOP level, not inside options",
       _off_payload.get("think") is False
       and "think" not in _off_payload.get("options", {}))
    ck("think:true reaches the wire as true",
       _on_payload.get("think") is True)
    ck("think and its basis are in the config record",
       _cfg_off["think"] is False and "TOP-LEVEL" in _cfg_off["think_basis"])
    ck("turning think on or off CHANGES config_sha256",
       _cfg_off["config_sha256"] != _cfg_on["config_sha256"])
    ck("the canary passes on a non-empty answer with zero thinking",
       _canary_ok["thinking_chars"] == 0 and _canary_ok["answer_chars"] > 0
       and _canary_ok["canary"] == "thinking_off")
    ck("the canary catches a toggle ACCEPTED AND IGNORED", _ignored_caught)
    # The canary record carries the TERMS of the rate, not just a verdict. The
    # selftest server supplies prompt_eval_count but no prompt_eval_duration,
    # so this also pins the unmeasurable case: the count survives and the
    # REASON survives, rather than both vanishing into a None that reads like
    # a field the server never sent.
    ck("the canary record carries the terms of the rate, including the reason "
       "when it is not measurable",
       all(k in _canary_ok for k in ("prompt_eval_count", "prompt_eval_duration",
                                     "prompt_rate_tok_s", "prompt_rate_basis"))
       and _canary_ok["prompt_eval_count"] == 7
       and _canary_ok["prompt_rate_tok_s"] is None
       and isinstance(_canary_ok["prompt_rate_basis"], str)
       and _canary_ok["prompt_rate_basis"].strip() != "")
    ck("the canary catches a thinking-off arm with an EMPTY answer",
       _empty_caught)
    try:
        canary_thinking_off(_t_on)
        ck("the canary refuses to vouch for a thinking-ON arm", False)
    except CanaryFailed:
        ck("the canary refuses to vouch for a thinking-ON arm", True)
    try:
        OpenRouterClassifier("anthropic/claude-sonnet-5.5", 0.0,
                             repo=SELFTEST_REPO, run_id="selftest",
                             num_predict=64, think=False)
        ck("the hosted route REFUSES a think toggle it cannot send", False)
    except RunFault as e:
        ck("the hosted route REFUSES a think toggle it cannot send",
           "cannot send it" in str(e))

    # -- seed: three states, and the wire ---------------------------------------
    try:
        ChatClassifier(B_URL, NONCRASHER_B, 0.0, num_ctx=4096, num_predict=3072,
                       think=True, repo=SELFTEST_REPO, run_id="selftest")
        ck("seed must be CHOSEN, not left to a default", False)
    except RunFault as e:
        ck("seed must be CHOSEN, not left to a default",
           "seed must be chosen explicitly" in str(e))
    _seed_bad = []
    for _s in (True, False, "7", 1.5):
        try:
            CC(B_URL, NONCRASHER_B, 0.0, seed=_s)
            _seed_bad.append(_s)
        except RunFault:
            pass
    ck("seed must be an int or None -- a bool is not a seed", not _seed_bad)

    _g3 = globals()
    _real_post3 = _g3["_post"]
    _real_get3 = _g3["_get_json"]
    _seen3 = {}

    def _cap3(url, payload, timeout):
        _seen3["payload"] = payload
        return 200, {"message": {"content": "locator", "thinking": ""},
                     "eval_count": 9, "prompt_eval_count": 7,
                     "done_reason": "stop", "load_duration": 4321,
                     "prompt_eval_duration": 777, "eval_duration": 888,
                     "total_duration": 9999}

    def _get3(url, timeout=None):
        if url.endswith("/api/version"):
            return {"version": "0.40.16-selftest"}
        if url.endswith("/api/tags"):
            return {"models": [{"name": NONCRASHER_B, "digest": "d" * 64}]}
        raise AssertionError("unexpected GET in selftest: %s" % url)

    try:
        _g3["_post"] = _cap3
        _g3["_get_json"] = _get3
        _unseeded = CC(B_URL, NONCRASHER_B, 0.0, seed=None)
        _row_u = _unseeded.draw("a sentence", order=LABELS, draw_index=0)
        _pay_u = _seen3["payload"]
        _seeded = CC(B_URL, NONCRASHER_B, 0.0, seed=20261114)
        _seeded.draw("a sentence", order=LABELS, draw_index=0)
        _pay_s = _seen3["payload"]
        _cfg_u = _unseeded.config_hash()
        _cfg_s = _seeded.config_hash()
    finally:
        _g3["_post"] = _real_post3
        _g3["_get_json"] = _real_get3

    # A chosen None must send NOTHING, not a null: omitting the key and sending
    # null are different requests and the difference is the server's to read.
    ck("a chosen seed=None sends NO seed key at all",
       "seed" not in _pay_u.get("options", {}) and _cfg_u["seed"] is None)
    ck("an int seed reaches options.seed on the wire",
       _pay_s["options"].get("seed") == 20261114)
    ck("seeded and unseeded do NOT share a config_sha256",
       _cfg_u["config_sha256"] != _cfg_s["config_sha256"]
       and "recorded choice" in _cfg_u["seed_basis"])
    ck("load_duration is captured from the response, not derived",
       _row_u["load_duration"] == 4321
       and "load_duration" in ChatClassifier.ROW_KEYS)
    # Distinct values, so a field reading another field fails here.
    ck("the whole server timing breakdown is captured, not load alone",
       _row_u["prompt_eval_duration"] == 777
       and _row_u["eval_duration"] == 888
       and _row_u["total_duration"] == 9999
       and all(k in ChatClassifier.ROW_KEYS for k in
               ("prompt_eval_duration", "eval_duration",
                "total_duration")))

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
    # dirname(__file__) was the scratchpad while these files lived there and is
    # pipeline/eval/ inside a PUBLIC repo now that they are committed. Same
    # defect as the probes' outputs, same required root.
    out = io.open(os.path.join(eval_out_root(__file__),
                               "rubric_chat_selftest.txt"), "w", encoding="utf-8")
    # The date is the RUN date, not a literal: a hard-coded one turns a generated
    # report into a false provenance claim the first time the file is run again.
    out.write("Lane A1 / session 2102d9d0 -- rubric_chat.py self-test, %s\n"
              % time.strftime("%Y-%m-%d"))
    out.write("No network calls at all. Both the local and the hosted\n"
              "config_hash() are exercised; the local one runs with _get_json and\n"
              "_post replaced in this module's own globals, so nothing in this\n"
              "suite reaches an endpoint. Guards, wire shape and parse branches\n"
              "only -- including the thinking-off canary, whose two refusal\n"
              "branches are driven by faked responses.\n\n")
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
