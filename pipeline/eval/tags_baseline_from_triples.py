# -*- coding: utf-8 -*-
u"""Translate an accepted /api/tags baseline into the shape its reader reads.

The B4 baseline accepted by ruling item 4 -- tags_sha256 80db481cfa551bf1, six
models, taken 20261126T051032Z -- was written as a `triples` record by an
ad-hoc command that exists in neither tree. `rung_header.load_tags_baseline`
reads a `models` list of {name, digest}, so the accepted record could not be
read by the code that enforces it: the unattended block's second condition
("/api/tags is unchanged at each start") was not merely unchecked before
2026-11-26, it was unenforceable ON that date too, because the only recorded
baseline refused to load. That is the finding; this file is the repair.

This is a TRANSLATION, not a measurement. It makes no network call, and it
refuses unless the sha it recomputes from the triples equals the registered
one -- so it cannot quietly canonicalise some other record, and a baseline
taken fresh today (which would compare equal to itself and assert nothing)
cannot enter through here.

The serialization was RECOVERED, not remembered: the writer is lost, so
`hashable()` below is the one form out of ten tried that reproduces
80db481cfa551bf1 from the recorded triples. It is written down here so the
next session does not have to find it again.

  python tags_baseline_from_triples.py --in <triples.json> --out <canon.json>
  python tags_baseline_from_triples.py --self-test
"""
import hashlib
import io
import json
import os
import sys

REGISTERED_PREFIX = "80db481cfa551bf1"
REGISTERED_COUNT = 6
REGISTERED_TAKEN = "20261126T051032Z"
REGISTERED_ENDPOINT = "http://192.168.1.198:11434"
REGISTERED_ENDPOINT_ID = "B4"


class Refused(Exception):
    pass


def hashable(triples):
    """The recovered serialization. sorted(), then json.dumps() defaults.

    Recovered by trying ten candidate forms against the recorded sha; this is
    the one that reproduces it. json.dumps with default separators and
    json.dumps(sort_keys=True) give the same bytes for a list of lists, so the
    recovery does not distinguish them and nothing here depends on which the
    lost writer used.
    """
    return json.dumps(sorted(triples)).encode("utf-8")


def translate(payload, path="<memory>"):
    """Gate on the registered record, then emit the canonical shape."""
    if not isinstance(payload, dict):
        raise Refused("baseline %s is not an object." % (path,))
    triples = payload.get("triples")
    if not isinstance(triples, list) or not triples:
        raise Refused(
            "baseline %s has no non-empty `triples`. There is nothing to "
            "translate, and an empty library compares equal to an empty "
            "library." % (path,))
    rows = []
    for t in triples:
        if (not isinstance(t, (list, tuple)) or len(t) != 3
                or not t[0] or not t[1]):
            raise Refused(
                "baseline %s has a triple that is not [name, digest16, size]: "
                "%r. The comparison is name -> digest prefix; an entry missing "
                "either cannot be compared, and dropping it would shrink the "
                "very list the check is over." % (path, t))
        rows.append(list(t))
    got = hashlib.sha256(hashable(rows)).hexdigest()
    if not got.startswith(REGISTERED_PREFIX):
        raise Refused(
            "REFUSED: the triples in %s hash to %s..., and the registered "
            "baseline is %s... This tool canonicalises the ONE accepted "
            "record. A snapshot taken now would compare equal to itself at "
            "run time and assert nothing, so it does not get in through here."
            % (path, got[:16], REGISTERED_PREFIX))
    if len(rows) != REGISTERED_COUNT:
        raise Refused(
            "REFUSED: %d models, and the accepted record has %d. This does "
            "not get in through here." % (len(rows), REGISTERED_COUNT))
    models = [{"name": n, "digest": d, "size": s,
               "size_gb": round(s / float(1 << 30), 3)}
              for n, d, s in sorted(rows)]
    return {
        "models": models,
        "model_count": len(models),
        "names": [m["name"] for m in models],
        "endpoint": payload.get("endpoint", REGISTERED_ENDPOINT),
        "endpoint_id": payload.get("endpoint_id", REGISTERED_ENDPOINT_ID),
        "recorded": payload.get("taken", REGISTERED_TAKEN),
        "tags_sha256": got,
        "source": (
            "TRANSLATED by pipeline/eval/tags_baseline_from_triples.py from "
            "the accepted triples record (ruling item 4), gated on "
            "tags_sha256 %s. NOT a fresh snapshot: no network call was made "
            "to produce this file, and the digests are the ones recorded at "
            "%s." % (REGISTERED_PREFIX,
                     payload.get("taken", REGISTERED_TAKEN))),
        "digest_basis": payload.get("digest_basis"),
        "note": (
            "`digest` here is the 16-character PREFIX the original record "
            "kept, not a full digest. compare_tags() takes digest[:16], so "
            "the comparison is unchanged -- but it is a weaker claim than a "
            "full-digest match and is named as one."),
    }


# ---------------------------------------------------------------------------
_CHECKS = []


def _ck(name, ok):
    _CHECKS.append(name)
    if not ok:
        raise SystemExit("CHECK %d FAILED: %s" % (len(_CHECKS), name))


def _refuses(fn, fragment):
    try:
        fn()
    except Refused as e:
        return fragment in str(e)
    return False


REAL = [["clef-flash:9b", "73e026ff389b2846", 10578965269],
        ["gemma4:31b", "17ba34c06c801ba2", 20385458234],
        ["gemma4:e4b", "dc35e8d9c6061baa", 6583656505],
        ["nimble:9b", "6aa3fde96874d5d9", 9527504198],
        ["qwen3.8:27b", "aaee06c39dcf2437", 17741872154],
        ["tev1:4b", "7954dce22bc6c29c", 4610594686]]
EXPECTED_CHECKS = 11


def selftest():
    base = {"triples": [list(r) for r in REAL], "taken": REGISTERED_TAKEN,
            "endpoint": REGISTERED_ENDPOINT, "endpoint_id": "B4"}
    out = translate(base, "real")
    _ck("the recovered serialization reproduces the registered sha",
        out["tags_sha256"].startswith(REGISTERED_PREFIX))
    _ck("six models, the accepted count", out["model_count"] == 6)
    row = dict((m["name"], m["digest"]) for m in out["models"])
    _ck("the registered run model is present with its registered digest",
        row.get("qwen3.8:27b") == "aaee06c39dcf2437")
    _ck("names are sorted, so the reader's sort is a no-op not a repair",
        out["names"] == sorted(out["names"]))
    _ck("the record says in its own text that it is a translation",
        "NOT a fresh snapshot" in out["source"])
    _ck("the 16-char digest is named as the weaker claim it is",
        "weaker claim" in out["note"])
    # A FRESH snapshot must not be able to enter through here: this is the
    # self-comparison the whole gate exists to prevent.
    moved = [list(r) for r in REAL]
    moved[0][1] = "0000000000000000"
    _ck("a library that has MOVED is refused, not canonicalised",
        _refuses(lambda: translate({"triples": moved}, "moved"),
                 "does not get in through here"))
    _ck("a record with one model fewer is refused",
        _refuses(lambda: translate({"triples": [list(r) for r in REAL[:5]]},
                                   "short"), "does not get in through here"))
    _ck("an empty triples list is refused",
        _refuses(lambda: translate({"triples": []}, "empty"),
                 "nothing to translate"))
    _ck("a malformed triple is refused rather than skipped",
        _refuses(lambda: translate({"triples": [["a", "b"]] * 6}, "bad"),
                 "dropping it would shrink"))
    _ck("a non-object payload is refused",
        _refuses(lambda: translate([], "list"), "is not an object"))
    if len(_CHECKS) != EXPECTED_CHECKS:
        raise SystemExit(
            "the suite ran %d checks and claims %d. A guard about the counter "
            "must not go through the counter." % (len(_CHECKS),
                                                  EXPECTED_CHECKS))
    print("tags_baseline_from_triples selftest: %d checks OK (no network)"
          % len(_CHECKS))
    return 0


def _arg(argv, flag):
    if flag not in argv:
        raise SystemExit("%s is required." % flag)
    return argv[argv.index(flag) + 1]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return selftest()
    src, dst = _arg(argv, "--in"), _arg(argv, "--out")
    payload = json.load(io.open(src, encoding="utf-8"))
    out = translate(payload, src)
    if os.path.exists(dst):
        raise SystemExit(
            "%s exists. A baseline overwritten in place destroys the thing it "
            "was evidence of." % dst)
    with io.open(dst, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, sort_keys=True)
        fh.write(u"\n")
    print("wrote %s: %d models, tags_sha256 %s (translated, not measured)"
          % (dst, out["model_count"], out["tags_sha256"][:16]))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Refused as e:
        sys.stderr.write("REFUSED: %s\n" % e)
        sys.exit(3)
