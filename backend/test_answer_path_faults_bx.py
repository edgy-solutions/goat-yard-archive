# Small register of answer-path fault F19 (query expansion embeds every 2-3 word span of the question
# one at a time, in series). Offline: the embedder is a fake, nothing here touches a server.
#
# Run from the tree root, as a plain script (no pytest):
#   env -i PATH=/usr/bin:/bin HOME=$HOME unshare -rn sh -c "ip link set lo up && .venv/bin/python -B -E -s backend/test_answer_path_faults_bx.py"
# The network namespace (unshare -rn) is the real guarantee that nothing leaves the machine. This file
# also records any socket or subprocess audit event; an event during the run makes it exit 2.
#
# Exit codes: 0 every F check passes; 1 one or more F checks fail (fault present) and every PRE passes;
#             2 could not judge (a PRE failed, a wrong check or PRE count, a socket or subprocess event,
#             a run over the 20 s watchdog, or any raise).
# Each F check asserts the CORRECT behaviour, so it FAILS until its fix lands. A PRE must always pass:
# it shows the machinery can see the fault, so an F check cannot pass or fail on nothing.
#
# The rule F19 holds a fix to: the span work of one question costs at most ONE round of embedding
# calls, whatever the question's length (the whole question may cost one more). A "round" is a wave of
# calls: a new round starts when a call starts while none is in flight. One batched call, or all spans
# started together (asyncio.gather), is one round. A bounded-concurrency fix (a semaphore of N) is
# ceil(spans / N) rounds and reads as NOT fixed here, although it shortens the wait; it is judged by
# hand from the printed round count (cold review BZ, BZ-2).
# F19 drives expand_query only. A fix that moves the span work elsewhere (into main.py, say) reads as
# not fixed and is judged by hand (BZ-5).
#
# Two watchdogs (cold review CA, CA-2): each expand_query run is cancelled after WATCHDOG_S, and the
# whole process exits 2 after HARD_WATCHDOG_S (a hang with no await, a busy loop, or code that swallows
# the cancellation), through SIGALRM and os._exit(2). It does not cover a C call that never returns to
# Python, or code that replaces or disarms SIGALRM (cold review CB, CB-3).
#
# Span order: PRE-5 frees the order of the span lengths, but not the order within the 3-word spans. A fix
# that reorders the 3-word spans exits 2 on PRE-5 (cold review CB, CB-2).
#
# The round counts are measured with a fake embedder (each call sleeps 5 ms). The real per-call latency
# of the embedding service was not measured.
import asyncio
import os
import signal
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXPECTED_CHECKS = 2
EXPECTED_PRES = 7
WATCHDOG_S = 20
HARD_WATCHDOG_S = 60


def norm(t):
    """Case-folded, trimmed of space and end punctuation (cold review CA, CA-3; CB, CB-1)."""
    return t.lower().strip().rstrip("?.!").strip()
results = {"pre": [], "check": []}
events = []


def _hook(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "subprocess.Popen"):
        events.append(event + " " + repr(args)[:120])


sys.addaudithook(_hook)


def _report(kind, name, ok, detail):
    word = ("PRE-" if kind == "pre" else "") + ("PASS" if ok else "FAIL")
    print(word + " " + name + ("" if ok else " :: " + str(detail)))
    results[kind].append((name, bool(ok)))


def pre(name, ok, detail=""):
    _report("pre", name, ok, detail)


def check(name, ok, detail=""):
    _report("check", name, ok, detail)


# Two ordinary questions that match no thesaurus key and share no 2-3 word span (PRE-2 checks both),
# so a span cache filled by one cannot answer the other (BZ-4).
QUESTION = ("What does Gill say about the way that God hardened Pharaoh's heart and whether Pharaoh "
            "himself was responsible for his own hardness of heart?")
QUESTION_B = ("Explain how the apostle Paul describes baptism, the church at Corinth, and the collection "
              "gathered for poor saints living in Jerusalem during famine.")


def main():
    from backend import query_expansion as qe

    terms = list(qe.THEOLOGICAL_THESAURUS)
    dim = len(terms) + 1

    def unit(i):
        v = [0.0] * dim
        v[i] = 1.0
        return v

    e_last = unit(dim - 1)
    keys = {t: unit(i) for i, t in enumerate(terms)}

    class Fake:
        """Counts rounds: a round starts when a call starts while none is in flight.

        mapping: lower-cased text -> key index (BZ-7: a fix that case-folds spans still matches).
        only_ok: if set, a call raises when ANY text it carries is not this text (compared by norm),
        so a one-call batch holding the spans fails as a whole, like the serial span calls (BZ-3). A fix
        that trims or case-folds the whole question is still answered (cold review CB, CB-1).
        calls: one (items, answered) pair per call.
        """

        def __init__(self, mapping=None, only_ok=None):
            self.mapping = {k.lower(): v for k, v in (mapping or {}).items()}
            self.only_ok = norm(only_ok) if only_ok is not None else None
            self.inflight = 0
            self.rounds = 0
            self.texts = []
            self.calls = []

        def _vec(self, text):
            i = self.mapping.get(text.lower())
            return unit(i) if i is not None else list(e_last)

        async def __call__(self, arg):
            items = [arg] if isinstance(arg, str) else list(arg)
            self.texts.extend(items)
            if self.inflight == 0:
                self.rounds += 1
            self.inflight += 1
            try:
                await asyncio.sleep(0.005)
            finally:
                self.inflight -= 1
            if self.only_ok is not None and any(norm(t) != self.only_ok for t in items):
                self.calls.append((items, False))
                raise RuntimeError("embedder down")
            self.calls.append((items, True))
            if isinstance(arg, str):
                return self._vec(arg)
            return [self._vec(t) for t in items]

    def with_keys(coro_fn):
        saved = qe._KEY_EMBEDDINGS
        qe._KEY_EMBEDDINGS = keys
        try:
            return asyncio.run(asyncio.wait_for(coro_fn(), WATCHDOG_S))
        finally:
            qe._KEY_EMBEDDINGS = saved

    def no_key_by_text(q):
        return not any(qe._COMPILED[t].search(q) or qe._FUZZY_COMPILED[t].search(q) for t in terms)

    # PRE-1 the round counter sees serial, concurrent and batched calls differently.
    async def drive():
        out = []
        f = Fake()
        await f("a")
        await f("b")
        out.append(f.rounds)
        f = Fake()
        await asyncio.gather(f("a"), f("b"))
        out.append(f.rounds)
        f = Fake()
        await f(["a", "b"])
        out.append(f.rounds)
        return out

    got1 = asyncio.run(asyncio.wait_for(drive(), WATCHDOG_S))

    # PRE-2 both questions are long, match no key by the exact or fuzzy tier, and share no span.
    spans_a = qe._extract_spans(QUESTION)
    spans_b = qe._extract_spans(QUESTION_B)
    shared = {s.lower() for s in spans_a} & {s.lower() for s in spans_b}
    ok2 = (len(QUESTION.split()) >= 20 and len(QUESTION_B.split()) >= 20 and len(spans_a) > 2
           and len(spans_b) > 2 and no_key_by_text(QUESTION) and no_key_by_text(QUESTION_B) and not shared)
    detail2 = (len(QUESTION.split()), len(QUESTION_B.split()), len(spans_a), len(spans_b),
               no_key_by_text(QUESTION), no_key_by_text(QUESTION_B), sorted(shared))

    # The F runs come FIRST, before any PRE that calls expand_query, so a span cache in a fix is cold
    # for them (BZ-4). F19-a and F19-b use different questions for the same reason.
    fa = Fake()
    with_keys(lambda: qe.expand_query(QUESTION, fa))
    # F19-b: the embedder answers the whole question and fails every call that carries a span.
    fb = Fake(only_ok=QUESTION_B)
    res_b = with_keys(lambda: qe.expand_query(QUESTION_B, fb))
    degraded = res_b[3]

    # PRE-3 the span tier still finds a concept inside a wrapped question (a 2-word span).
    term = terms[0]
    phrase2 = "zzq wvx"
    wrapped = "was gill an " + phrase2 + "?"
    ok3a = not qe._COMPILED[term].search(wrapped) and not qe._FUZZY_COMPILED[term].search(wrapped)
    f3 = Fake(mapping={phrase2: 0})
    res3 = with_keys(lambda: qe.expand_query(wrapped, f3))
    hits3 = [m for m in res3[1] if m["term"] == term]
    ok3b = (len(hits3) == 1 and hits3[0]["method"] == "vector"
            and hits3[0]["matched_span"].lower() == phrase2)

    # PRE-5 the span tier still reaches the last 3-word span of a long question (BZ-6). It checks that
    # the phrase is the last 3-word span _extract_spans gives, not the last span of all, so the order of
    # the span lengths is free (cold review CA, CA-1). Guards against a "fix" that bounds the rounds by
    # embedding only the first few spans, or only the 2-word ones.
    phrase3 = "kkp yyb jjm"  # no word shared with phrase2, so a span cache in a fix cannot carry PRE-3 over
    long_q = QUESTION + " " + phrase3
    spans_long = qe._extract_spans(long_q)
    f5 = Fake(mapping={phrase3: 0})
    res5 = with_keys(lambda: qe.expand_query(long_q, f5))
    hits5 = [m for m in res5[1] if m["term"] == term]
    spans3 = [sp for sp in spans_long if len(sp.split()) == 3]
    ok5 = (bool(spans3) and spans3[-1].lower() == phrase3 and no_key_by_text(long_q)
           and len(hits5) == 1 and hits5[0]["method"] == "vector"
           and hits5[0]["matched_span"].lower() == phrase3)

    pre("PRE-1 the round counter reads serial 2, gathered 1, batched 1", got1 == [2, 1, 1], got1)
    pre("PRE-2 both questions: at least 20 words, more than 2 spans, no key by text, no shared span",
        ok2, detail2)
    pre("PRE-3a the 2-word phrase does not match the first term by the exact or fuzzy tier", ok3a, wrapped)
    pre("PRE-3b the span tier matches the term by vector with the 2-word span as matched_span", ok3b, res3[1])
    # Compared by norm: case-folded, trimmed of space and end punctuation (cold review CA, CA-3).
    pre("PRE-4 the whole question was embedded in the F19-a run",
        any(norm(t) == norm(QUESTION) for t in fa.texts), fa.texts[:1])
    pre("PRE-5 the span tier matches a concept in the last 3-word span of a long question", ok5,
        (spans3[-1:], res5[1]))
    # PRE-6 (cold review CB, CB-1): F19-b's scenario held. The whole question was sent, and was answered,
    # unless it shared one call with the spans (then the scenario cannot split them, and the whole call
    # failing is the fault's own shape). A fix that changes the whole question's text beyond norm (a
    # prefix, say) exits 2 here rather than passing F19-b on a refused whole question.
    whole_b = [(items, ok) for items, ok in fb.calls if any(norm(t) == norm(QUESTION_B) for t in items)]
    ok6 = bool(whole_b) and all(ok or len(items) > 1 for items, ok in whole_b)
    pre("PRE-6 F19-b: the whole question was sent and answered (or sent in one call with the spans)", ok6,
        [(len(items), ok) for items, ok in whole_b][:3])

    # F19-a. Visitor: every question that matches no thesaurus key (nearly all) waits for one embedding
    # round trip per 2-3 word span, one after another, before retrieval starts: 45 span calls
    # plus the whole question, 46 in all, for this 24-word question. With a slow embedder the wait is
    # that many times the per-call wait. The count is measured with a fake; the real per-call latency
    # was not measured.
    print("F19-a measured: %d rounds, %d texts embedded" % (fa.rounds, len(fa.texts)))
    check("F19-a a 24-word question costs at most 2 rounds of embedding calls", fa.rounds <= 2,
          "%d rounds, %d texts" % (fa.rounds, len(fa.texts)))

    # F19-b. Visitor: when the embedder answers the whole question and then fails or stalls on later
    # calls, each span waits out its own attempts (each real call up to 3 attempts, 40 s read timeout),
    # so the page's 90 s limit is reached and the visitor gets the timeout message. When the embedder
    # is down from the first call, no span call is made (the span tier runs only after the whole question
    # is embedded), so this is the partly failing case, not the fully down one (BZ-1).
    print("F19-b measured: %d rounds, %d texts, vector_degraded=%s" % (fb.rounds, len(fb.texts), degraded))
    check("F19-b with every span call failing: at most 2 rounds, and the degraded flag is set",
          fb.rounds <= 2 and degraded is True,
          "%d rounds, vector_degraded=%s" % (fb.rounds, degraded))

    if len(results["check"]) != EXPECTED_CHECKS or len(results["pre"]) != EXPECTED_PRES:
        print("wrong count: %d checks (expected %d), %d pres (expected %d)" % (
            len(results["check"]), EXPECTED_CHECKS, len(results["pre"]), EXPECTED_PRES))
        return 2
    if not all(ok for _, ok in results["pre"]):
        print("a PRE failed; not judged")
        return 2
    if events:
        print("socket or subprocess events during the run; not judged: " + "; ".join(events))
        return 2
    return 0 if all(ok for _, ok in results["check"]) else 1


def _hard_stop(signum, frame):
    sys.stdout.write("hard watchdog: run over %d s; not judged\n" % HARD_WATCHDOG_S)
    sys.stdout.flush()
    os._exit(2)


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, _hard_stop)
    signal.alarm(HARD_WATCHDOG_S)
    try:
        code = main()
    except BaseException:
        traceback.print_exc()
        print("unexpected exception; not judged")
        code = 2
    sys.exit(code)
