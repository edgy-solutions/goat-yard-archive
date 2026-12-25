"""F19 fix, offline equivalence: old expand_query (release-0.4.0) vs new (fix branch).

Both modules get the same key vectors and the same fake embedder. For every question and embedder behaviour,
the outcome (the four return values, or the exception type and text, or "hung") and the printed lines must be
identical, and every text the old version embedded must be embedded by the new one too.

Planted words put a span's vector at a chosen cosine distance from a key, spread across the 0.15 match
threshold and the 0.40 near-miss bound. "Sure" words always match their key, so a question can match every key
early and reach the point where the old loop stopped asking.

Embedder behaviours (one per case, in turn):
  none          every call returns.
  some          about one call in five raises RuntimeError.
  whole         the whole-question call raises.
  spans         every span call raises.
  base_kbi      one chosen span raises KeyboardInterrupt.
  base_exit     one chosen span raises SystemExit.
  cancel        one chosen span raises CancelledError.
  hang          one chosen span never returns (the case is stopped after 0.05 s and marked "hung").
  sync          the embedder is a plain function; for one chosen span it raises before returning an awaitable.
  retexc        one chosen span returns an exception object instead of a vector.
The chosen span is drawn from the question's own spans, so it falls before, at, or after the point where every
key has matched. A behaviour that fires only for spans the old loop never reached must leave no trace.

After each new-version run the event loop is given two more steps; then no embedder call may still be running
(spans the loop stopped reading must be cancelled, not left behind).

Usage (uv venv): .venv/bin/python -B -I equiv_offline.py OLD.py NEW.py N
Exit 0: every case identical, and every triggered behaviour seen both fired and not reached by the old loop.
Exit 1: a difference, or a behaviour not covered. An assertion error aborts.
"""
import asyncio
import contextlib
import hashlib
import importlib.util
import io
import math
import random
import sys

OLD, NEW, N = sys.argv[1], sys.argv[2], int(sys.argv[3])


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


old, new = load(OLD, "qe_old"), load(NEW, "qe_new")
assert list(old.THEOLOGICAL_THESAURUS) == list(new.THEOLOGICAL_THESAURUS)
TERMS = list(old.THEOLOGICAL_THESAURUS)
DIM = 24


def unit(v):
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def hvec(text, salt=""):
    h = hashlib.sha256((salt + text).encode()).digest()
    r = random.Random(h)
    return unit([r.gauss(0, 1) for _ in range(DIM)])


KEYS = {t: hvec(t, "key:") for t in TERMS}
for m in (old, new):
    m._KEY_EMBEDDINGS.clear()
    m._KEY_EMBEDDINGS.update({t: list(v) for t, v in KEYS.items()})

# Planted words (letters only: _extract_spans reads words as [A-Za-z][A-Za-z']*, so a digit would cut the word).
# Matched without regard to case, so upper- and mixed-case questions plant too.
PLANT = {f"pw{chr(97 + i)}": TERMS[i % len(TERMS)] for i in range(10)}
SURE = {f"pq{chr(97 + i)}": TERMS[i] for i in range(len(TERMS))}
FILLER = ["what", "did", "gill", "say", "about", "the", "law", "grace", "of", "god", "in", "christ", "and",
          "faith", "works", "psalms", "singing", "covenant", "elect", "sin", "was", "an", "is", "there"]
REAL = ["exclusive psalmody", "exlusive psalmody", "pactum salutis", "monergism", "regulative principle",
        "imputation", "imputations", "psalmist", "exclusive psalmist"]
MODES = ["none", "some", "whole", "spans", "base_kbi", "base_exit", "cancel", "hang", "sync", "retexc"]
TRIGGERED = {"base_kbi", "base_exit", "cancel", "hang", "sync", "retexc"}


def near(key, d, text):
    # A vector at cosine distance d from key (distance = 1 - cos).
    o = hvec(text, "orth:")
    dot = sum(a * b for a, b in zip(o, key))
    o = unit([a - dot * b for a, b in zip(o, key)])
    c = 1.0 - d
    s = math.sqrt(max(0.0, 1.0 - c * c))
    return [c * a + s * b for a, b in zip(key, o)]


class Embedder:
    def __init__(self, mode, seed, trigger):
        self.mode, self.seed, self.trigger = mode, seed, trigger
        self.texts = []
        self.active = 0

    def vector(self, text):
        h = int(hashlib.sha256((str(self.seed) + "|" + text).encode()).hexdigest(), 16)
        is_whole = " " in text and len(text.split()) > 3
        if self.mode == "whole" and is_whole:
            raise RuntimeError("down")
        if self.mode == "spans" and not is_whole:
            raise RuntimeError("span down")
        if self.mode == "some" and h % 5 == 0:
            raise RuntimeError(f"blip {h % 97}")
        words = text.lower().split()
        for w, term in SURE.items():
            if w in words:
                return near(KEYS[term], 0.02, text)
        for w, term in PLANT.items():
            if w in words:
                d = [0.02, 0.10, 0.1499, 0.15, 0.1501, 0.2, 0.39, 0.41][h % 8]
                return near(KEYS[term], d, text)
        return hvec(text)

    async def body(self, text):
        self.active += 1
        try:
            await asyncio.sleep(0)
            if text == self.trigger:
                if self.mode == "base_kbi":
                    raise KeyboardInterrupt("kbi at " + text)
                if self.mode == "base_exit":
                    raise SystemExit("exit at " + text)
                if self.mode == "cancel":
                    raise asyncio.CancelledError("cancel at " + text)
                if self.mode == "hang":
                    await asyncio.Event().wait()
                if self.mode == "retexc":
                    return RuntimeError("returned, not raised")
            return self.vector(text)
        finally:
            self.active -= 1

    def __call__(self, text):
        self.texts.append(text)
        if self.mode == "sync" and text == self.trigger:
            raise RuntimeError("sync raise at " + text)
        return self.body(text)


def question(r):
    words = []
    if r.random() < 0.25:
        # Every key (or all but one) matched early: the old loop's stopping point falls inside the question.
        sure = list(SURE)
        r.shuffle(sure)
        words += sure[: r.randint(len(sure) - 1, len(sure))]
    for _ in range(r.randint(1, 30)):
        x = r.random()
        if x < 0.12:
            words.append(r.choice(list(PLANT)))
        elif x < 0.18:
            words.append(r.choice(REAL))
        else:
            words.append(r.choice(FILLER))
    if r.random() < 0.3:
        r.shuffle(words)
    words = [w.capitalize() if r.random() < 0.15 else w for w in words]
    q = " ".join(words)
    if r.random() < 0.5:
        q += r.choice(["?", ".", "!", "", " ?"])
    if r.random() < 0.1:
        q = q.upper()
    return q


def run(mod, q, mode, seed, trigger, check_leftover):
    """Run one expand_query in its own event loop; return (outcome, printed, texts, leftover)."""
    buf = io.StringIO()
    emb = Embedder(mode, seed, trigger)
    leftover = [None]

    async def go():
        try:
            if mode == "hang":
                return await asyncio.wait_for(mod.expand_query(q, emb), 0.05)
            return await mod.expand_query(q, emb)
        finally:
            if check_leftover:
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                leftover[0] = emb.active

    with contextlib.redirect_stdout(buf):
        try:
            outcome = ("return", asyncio.run(go()))
        except (asyncio.TimeoutError, TimeoutError):
            outcome = ("hung",)
        except BaseException as e:  # noqa: BLE001 - the outcome is what is compared
            outcome = ("raise", type(e).__name__, str(e))
    return outcome, buf.getvalue(), emb.texts, leftover[0]


def main():
    r = random.Random(20261223)
    stats = {"cases": 0, "same": 0, "diff": 0, "span_match": 0, "all_keys_matched": 0, "degraded": 0,
             "old_calls": 0, "new_calls": 0, "texts_not_superset": 0, "leftover_calls": 0}
    seen = {m: set() for m in TRIGGERED}  # per mode: did the trigger fire in the old run, or was it not reached
    for i in range(N):
        mode = MODES[i % len(MODES)]
        q = question(r)
        spans = old._extract_spans(q)
        trigger = r.choice(spans) if (mode in TRIGGERED and spans) else None
        a, pa, ta, _ = run(old, q, mode, i, trigger, False)
        b, pb, tb, left = run(new, q, mode, i, trigger, True)
        stats["cases"] += 1
        stats["old_calls"] += len(ta)
        stats["new_calls"] += len(tb)
        rest = list(tb)
        for t in ta:
            if t in rest:
                rest.remove(t)
            else:
                stats["texts_not_superset"] += 1
                break
        if left:
            stats["leftover_calls"] += 1
        if a == b and pa == pb:
            stats["same"] += 1
        else:
            stats["diff"] += 1
            if stats["diff"] <= 5:
                print("DIFF", repr(q), mode, repr(trigger), a, b, repr(pa), repr(pb))
        if mode in TRIGGERED and trigger is not None:
            seen[mode].add("fired" if trigger in ta else "not_reached")
        if a[0] == "return":
            res = a[1]
            if any(m["method"] == "vector" and m.get("matched_span") != "query" for m in res[1]):
                stats["span_match"] += 1
            if len({m["term"] for m in res[1]}) == len(TERMS):
                stats["all_keys_matched"] += 1
            if res[3]:
                stats["degraded"] += 1
    # No embedder: both return without calling anything.
    for q in ["exclusive psalmody?", "nothing here"]:
        assert asyncio.run(old.expand_query(q, None)) == asyncio.run(new.expand_query(q, None))
    print(stats)
    print({m: sorted(v) for m, v in sorted(seen.items())})
    covered = all(seen[m] == {"fired", "not_reached"} for m in TRIGGERED)
    ok = (stats["diff"] == 0 and stats["texts_not_superset"] == 0 and stats["leftover_calls"] == 0
          and stats["span_match"] > 0 and stats["degraded"] > 0 and stats["all_keys_matched"] > 0 and covered)
    if not covered:
        print("NOT COVERED: a triggered behaviour was not seen both fired and not reached")
    return 0 if ok else 1


sys.exit(main())
