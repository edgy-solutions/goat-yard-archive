# -*- coding: utf-8 -*-
"""The signed strings Chris overturned, as a STANDOFF record the consumers join.

Chris, 2026-12-06, item 1: "The three overturned answers: correct the signed strings from Chris's
card answers, each with its card as the provenance and the old string kept in the record.  Scores
stand at opus 33 of 38, qwen 28 of 38.  p233:n4 is marked 'reading from a poor crop' as you
describe."

WHY THE STRINGS ARE NOT IN THIS FILE.  The first build of this module carried all five superseded
and corrected strings inline, and the pre-commit hook refused the commit: it would have put two
more truth-set rows (p798:n0, p831:n2) into this PUBLIC repository and moved the ratchet 25 -> 27.
Law 1 (Chris, 2026-11-16) -- the truth set as a whole lives only in dr-voluminous.  The hook
caught it at the only point it could, which is the argument for having it.

The letter glosses went with the strings, and that part the hook could NOT see: it scans for
Hebrew code points, and a space-separated list of Hebrew LETTER NAMES has none.  But a gloss IS
the signed string in another encoding, and a rule that moves the characters while leaving a transcription behind is
not a rule about the data.  So the whole table is private and this file holds the mechanism, the
span ids, the record ids, and the private file's sha256.  A hash is not the data.

WHY THIS IS NOT AN EDIT TO THE SHEET.  The strings live in
`CONTACT_SHEET_scoring45_adb9a26835533dbc_c26745f4be489471bd.json`, whose BYTES are the name of
Chris's approval (`APPROVAL_scoring45_ad1ccbe4e7bbbc8b.json`, where ad1ccbe4e7bbbc8b is the sheet's
stream hash).  Rewriting a signature inside it would change those bytes and leave an approval
filed under a digest nothing on disk has -- an approval record is content-addressed, and a fixed
filename has destroyed one here before.  So the sheet is immutable and this is a separate record
the readers join on span_id: the editor's marks are a standoff record type, never edits, and the
corpus keeps the form that was printed and sent.

FIVE, NOT THREE, AND THE DIFFERENCE IS NAMED.  Chris's item 1 says "the three overturned answers"
and quotes opus 33 of 38.  33/38 is the figure AFTER all five corrections
(CARDANSWERS2_item3_80d6cb68049984ef, `scores_after_all_five_corrections`), against 31/38 for the
same 38 rows scored AS SIGNED.  The other two spans, p442:n0 and p798:n0, are his own rulings of
2026-10-25 in `audit_overlay_20261025.py` which never reached the scorer -- the same kind of
correction from the same authority, found later.  All five are carried with a tag saying WHICH
sitting each comes from, so the count he quoted and the count he named do not have to be
reconciled by a reader guessing.

THE THREE-CARDS-ALONE SCORE IS NOT KNOWN, and is not stated here as one.  No record computes it:
33/38 is after five and 31/38 is after none, and the two-point gap cannot be divided between the
sittings without re-scoring, because a correction only moves the score on a row whose reader
answer differs from both strings.  So if Chris means only the three, the honest answer is that the
figure would have to be measured, not subtracted.  Dropping the two rows tagged `sitting_20261025`
is the whole edit; the born-test's coverage check will then report 3, and the score becomes a
measurement owed rather than a number already in hand.

THE CORRECTION REFUSES RATHER THAN SUBSTITUTES BLIND.  `apply()` requires the string it is
superseding to be present, byte for byte, in the row it is handed.  A correction that fires on a
row already carrying something else is not a correction, it is two edits fighting; and a
correction that silently no-ops is the queued-correction failure, where later runs go on scoring a
superseded truth and the record says the fix was applied.  Both directions raise.

BOTH FIELDS, OR NEITHER.  Two of the five rows carry `signature_full` as well as `signature`, with
the same bytes.  Correcting only the primary would leave the secondary comparison -- reported
beside the primary by `score45_run.py` -- scoring against the string that was overturned, which is
the defect being fixed, reappearing one field over.

FILE pages throughout (printed = file - 88).  This module sends nothing, spends nothing, opens no
sealed page and writes no file.
"""
import importlib.util as _ilu, pathlib as _pl  # the paths setting: pipeline/common/paths_reader.py reads the dv roots file through GYA_DV_WORKTREE
_prs = _ilu.spec_from_file_location('paths_reader', next(d for d in _pl.Path(__file__).resolve().parents if (d / '.git').exists()) / 'pipeline/common/paths_reader.py')
_prm = _ilu.module_from_spec(_prs); _prs.loader.exec_module(_prm); _R = _prm.for_file(__file__)
import hashlib
import io
import json
import os

PROVENANCE_RECORD = "CARDANSWERS2_item3_80d6cb68049984ef"
SUPERSEDES_RECORD = "CARDANSWERS_item2_9390ffac2f284c85"
CARD_RECORD = "CARDS_item2_54502f7228a70188"
CARD_SHA16 = "dbcc17f184c2a718"
SHEET_BYTES_SHA16 = "ad1ccbe4e7bbbc8b"
SCORES_AFTER = {"claude-opus-5-5": "33/38", "qwen/qwen3.7-plus": "28/38"}

# The spans are public; what was written in them is not.  Keeping the ids here means a reader of
# this repository can see WHICH rows were corrected and audit the mechanism, without the strings.
CORRECTED_SPANS = ("p233:n4", "p254:n1", "p442:n0", "p798:n0", "p831:n2")
CARD_SPANS = ("p233:n4", "p254:n1", "p831:n2")
SITTING_SPANS = ("p442:n0", "p798:n0")
assert tuple(sorted(CARD_SPANS + SITTING_SPANS)) == CORRECTED_SPANS

# ---- the private table
DATA_DIRS = (_R("C:/Users/cnogr/git/dv-laneB-item4/reextract_vol1/audits"),
             _R("C:/Users/cnogr/git/dr-voluminous/reextract_vol1/audits"))
DATA_FILE = "SIGCORR_DATA_8d42cb938a276d27.json"
DATA_SHA256 = "71c8545cf582b6dc966112c1b6d8cef82720552e4165a9676d5fdebce4a7abc0"


class SignatureCorrectionError(Exception):
    """A correction could not be applied to the row it was handed."""


_CACHE = {}


def data_path():
    for d in DATA_DIRS:
        p = os.path.join(d, DATA_FILE).replace("\\", "/")
        if os.path.exists(p):
            return p
    raise SignatureCorrectionError(
        "%s is not in any of %r.  The corrections table is private (Law 1) and this public module "
        "holds only the mechanism, so a consumer without the dr-voluminous tree cannot score under "
        "these corrections and must not score without them either." % (DATA_FILE, DATA_DIRS))


def _load():
    if "t" in _CACHE:
        return _CACHE["t"]
    p = data_path()
    raw = io.open(p, "rb").read()
    got = hashlib.sha256(raw).hexdigest()
    if got != DATA_SHA256:
        raise SignatureCorrectionError(
            "%s hashes to %s, but this module is pinned to %s.  The pin is how a run says which "
            "corrections it scored under; an unpinned load would let the table change without any "
            "record saying so, which is the queued-correction failure with extra steps."
            % (p, got, DATA_SHA256))
    d = json.loads(raw.decode("utf-8"))
    t = d["corrections"]
    if tuple(sorted(t)) != CORRECTED_SPANS:
        raise SignatureCorrectionError(
            "the private table corrects %r but this module names %r.  The span list is public so "
            "that this disagreement is possible to see." % (tuple(sorted(t)), CORRECTED_SPANS))
    if d["provenance_record"] != PROVENANCE_RECORD or d["card_sha16"] != CARD_SHA16 \
            or d["sheet_bytes_sha16"] != SHEET_BYTES_SHA16 or d["scores_after"] != SCORES_AFTER:
        raise SignatureCorrectionError(
            "the private table's provenance does not match this module's: records %r/%r, card %r, "
            "sheet %r, scores %r.  Two copies of the same provenance are two places for it to "
            "drift, so they are checked against each other rather than trusted."
            % (d["provenance_record"], PROVENANCE_RECORD, d["card_sha16"], d["sheet_bytes_sha16"],
               d["scores_after"]))
    _CACHE["t"] = t
    _CACHE["p"] = p
    return t


def corrections():
    """The private table, loaded and pinned.  Raises if it is absent or not the pinned bytes."""
    return _load()


def __getattr__(name):
    # `CORRECTIONS` stays available as an attribute so the consumers and the born-test read the
    # same name they did when the table was inline -- but it loads at the point of USE, so this
    # module still imports in a tree that has no dr-voluminous beside it, and fails loud, naming
    # the file, the moment anything actually needs a string.
    if name == "CORRECTIONS":
        return _load()
    raise AttributeError(name)


def apply(row):
    """Return (row, applied) with the corrected signature in place.

    `row` is a dict carrying `span_id` and `signature` (and maybe `signature_full`).  The row is
    not mutated; a corrected copy is returned.  `applied` is the correction record, or None when
    the span has no correction.

    Raises SignatureCorrectionError when the row does not carry the string being superseded --
    including when it carries the CORRECTED string already, because applying a correction twice
    and applying it to a changed standard look identical from the inside, and only one of them is
    harmless.
    """
    sid = row.get("span_id")
    c = _load().get(sid)
    if c is None:
        return dict(row), None
    got = row.get("signature")
    if got == c["now"]:
        raise SignatureCorrectionError(
            "%s already carries the corrected string.  Either this correction has been applied "
            "once already -- in which case the caller is joining twice and some other field will "
            "be double-counted -- or the source was edited in place, which is the thing this "
            "standoff record exists to avoid.  Refusing rather than no-opping." % sid)
    if got != c["was"]:
        raise SignatureCorrectionError(
            "%s does not carry the string this correction supersedes.  A correction applied to a "
            "row holding a third string is two edits fighting, and the one that wins is whichever "
            "ran last.  Refusing.  (The strings are not printed here: this module is in the "
            "public repository and the comparison is what matters, not the bytes.)" % sid)
    out = dict(row)
    out["signature"] = c["now"]
    if c["also_signature_full"]:
        if row.get("signature_full") != c["was"]:
            raise SignatureCorrectionError(
                "%s is marked as carrying the superseded string in signature_full too, but that "
                "field holds something else.  Correcting the primary and leaving the secondary is "
                "how the superseded truth survives a fix." % sid)
        out["signature_full"] = c["now"]
    elif row.get("signature_full") == c["was"]:
        raise SignatureCorrectionError(
            "%s has signature_full holding the superseded string while this correction is marked "
            "as primary-only.  The marking is wrong, not the data." % sid)
    out["signature_corrected"] = {
        "from": c["was"], "from_letters": c["was_letters"],
        "to": c["now"], "to_letters": c["now_letters"],
        "position": c["position"], "sitting": c["sitting"],
        "provenance": c["provenance"], "qualifier": c["qualifier"],
        "record": PROVENANCE_RECORD, "data": DATA_FILE,
    }
    return out, c


def apply_all(rows):
    """Join the corrections over a population, and assert the join COVERED what it claims.

    A correction naming a span the population does not contain is not an inert row: it means the
    population is not the one the correction was written against, and the count of corrections
    applied would look right while a span went uncorrected somewhere else.
    """
    t = _load()
    ids = [r.get("span_id") for r in rows]
    missing = [k for k in t if k not in ids]
    if missing:
        raise SignatureCorrectionError(
            "the population does not contain %r, which this record corrects.  %d of %d "
            "corrections could be applied; the rest would be silently dropped."
            % (missing, len(t) - len(missing), len(t)))
    out, n = [], 0
    for r in rows:
        rr, applied = apply(r)
        out.append(rr)
        n += 1 if applied else 0
    if n != len(t):
        raise SignatureCorrectionError("applied %d of %d corrections" % (n, len(t)))
    return out


def record():
    """The provenance block a run header carries, so a run says which corrections it scored under."""
    _load()
    return {
        "sig_corrections": list(CORRECTED_SPANS),
        "n": len(CORRECTED_SPANS),
        "from_cards_20261206": list(CARD_SPANS),
        "from_sitting_20261025": list(SITTING_SPANS),
        "provenance_record": PROVENANCE_RECORD,
        "supersedes_record": SUPERSEDES_RECORD,
        "card_record": CARD_RECORD,
        "card_sha16": CARD_SHA16,
        "sheet_whose_bytes_are_NOT_edited": SHEET_BYTES_SHA16,
        "scores_after": dict(SCORES_AFTER),
        "private_table": DATA_FILE,
        "private_table_sha256": DATA_SHA256,
        "private_table_loaded_from": _CACHE.get("p"),
        "why_the_table_is_private": "Law 1 (Chris, 2026-11-16): the truth set as a whole lives "
                                    "only in dr-voluminous.  The strings and their letter glosses "
                                    "are the truth set; this repository holds the mechanism.",
        "ruled": "Chris, 2026-12-06, item 1.",
    }
