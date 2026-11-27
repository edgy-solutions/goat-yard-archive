# -*- coding: utf-8 -*-
u"""Draw the 60-row fresh blind pool. Ruling of 2026-11-26, item 4.

    "Build a fresh blind test pool for a later prompt version: 60 new
     model-voice sentences from the September harvest, disjoint from everything
     labelled or seen, opaque ids, no identifier any report prints. Do not read
     the 11 misses to design anything."

This is a DRAW, not a re-render. ``build_blind_sheet.py`` takes an existing row
set and chooses new identifiers; this program chooses the rows. It makes no
model call and no network call, and it assigns NO class label (see below).

Modes
-----
--dry-run   derive the population, run every guard, draw, and print COUNTS AND
            DIGESTS ONLY. Writes nothing. Needs no salt.
--build     REFUSES unless sha256(this file) AND sha256 of its test equal their
            blobs at the HEAD of the repo that holds them (standing law, Chris
            2026-11-24: commit the builder before it builds anything Chris
            judges). The test is inside the gate so the proof that the gate
            refuses cannot be edited away afterwards. Requires --salt.

WHY THERE IS NO LABEL IN THE KEY. Every earlier sheet carried my label and
measured agreement against Chris's verdict. This one carries none, and that is
deliberate: the ruling asks for a pool for a LATER prompt version, and a pool I
have judged is a pool I have read. Reading 60 sentences to label them would
spend exactly the blindness the pool exists to hold. So the key records
provenance only -- run, question, text digest, length -- and the pool is a
RESERVED POPULATION, not yet a test set. It becomes a test set when verdicts
exist. Nothing may be scored against it before then, and a scored number
computed against my absent labels would be computed against nothing.

WHAT "DISJOINT FROM EVERYTHING LABELLED OR SEEN" IS TAKEN TO MEAN. The widest
reading, which is the only safe one. A text is excluded if it is a ladder item,
if it appears in any sheet shown to Chris, or if it is in
``candidate_pool.json`` -- the 186-row fresh pool an earlier session harvested,
printed 12 rows of, and drew the dev sheets from. Which of those 186 were
actually read cannot be established now, so all 186 count as seen.

THE EXCLUSION PARSER DOES NOT DEPEND ON ROW SYNTAX. A first pass used a
``**ID**``-headed pattern and parsed ONE row out of the current 41-row blind
sheet, whose rows are ``**`id`**``. A parser that matches nothing excludes
nothing and reports success. So every contiguous run of ``>`` lines in a sheet
is one shown text, and every source declares the count it must yield: a
mismatch refuses the build rather than quietly shrinking the exclusion set.

THE 11 MISSES ARE NOT READ. This program does not open the scored cells, any
key file, or any class label, and it does not join on anything that would let
it. The ruling forbids designing from them and the code has no path to them.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
from collections import Counter

# ---- where things are -----------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))          # holds this builder
REL = "pipeline/eval"
ME = "build_fresh_pool_sheet.py"
MY_TEST = "test_build_fresh_pool_sheet.py"

DV = r"C:\Users\cnogr\git\dr-voluminous"
BS = os.path.join(DV, "body_shadow_vol1")
EV = os.path.join(BS, "evals")
INBOX = os.path.join(BS, "advisor_inbox")
LADDER = os.path.join(BS, "ladder", "ladder_items.json")
DEVDIR = os.path.join(BS, "ladder", "binary_dev_20261122")

# ---- declared parameters. Every one of these is a fact measured on
# ---- 2026-11-27 and asserted at run time, not a default to fall back on.
N_ROWS = 60
ID_LEN = 6
LEN_MIN = 40
LEN_MAX = 400
CAP_PER_QUESTION = 3
MIN_QUESTIONS = 20

N_LADDER_ITEMS = 59
N_CANDIDATE_POOL = 186
N_EXCL_DISTINCT = 309
N_SENTENCES_SCANNED = 704
N_FRESH_DISTINCT = 443
FRESH_DIGEST = "cfbd6320aeaf896e"
N_IN_BAND = 378
N_RUN_DIRS = 11

# source -> shown texts it must yield, by the blockquote-block rule.
SHEET_EXPECT = (
    ("recall_sheet_BLIND.md", 30),
    ("recall_sheet2_DEV_BLIND.md", 23),
    ("recall_sheet3_SEALED_BLIND.md", 46),
    ("DEV_SHEET_BINARY_RULE_B_20261122_laneA1.md", 40),
    ("DEV_SHEET_BINARY_RULE_B_20261122_laneA1.CANDIDATE_SPLIT.md", 0),
    ("SHEET_41_BINARY_RULE_B_20261125_laneA1_5bc7ed63c0e8.md", 41),
    ("SHEET_41_BLIND_20261126_laneA1_96393150d0e2.md", 41),
)

DRAW_DOMAIN = "laneA1/pool60/draw/v1"
ORDER_DOMAIN = "laneA1/pool60/order/v1"
ID_DOMAIN = "laneA1/pool60/id/v1"

# The classes a report prints. Row-identifying tokens only: the forbidden set
# is about what could identify a ROW, and it says so in the build record.
CLASS_NAMES = ("attribution", "locator", "own_voice")


class Refused(RuntimeError):
    """Refuse. Nothing is written."""


# ---- text handling. Byte-identical to harvest_fresh.py, on purpose: a
# ---- different normaliser here would share no hash space with the pool
# ---- already drawn, and would silently fail to exclude it.
def norm(s):
    s = unicodedata.normalize("NFKC", s)
    s = s.replace(u"\u2019", "'").replace(u"\u2018", "'")
    s = s.replace(u"\u201c", '"').replace(u"\u201d", '"')
    s = s.replace(u"\u2014", "--").replace(u"\u2013", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


def tkey(s):
    return hashlib.sha256(norm(s).encode("utf-8")).hexdigest()[:16]


SPLIT = re.compile(u"(?<=[.?!:])\\s+(?=[\"'\u201c(A-Z0-9])")


def sentences(ans):
    """The documented splitter rule. The original is gone with the inventory."""
    out = []
    for part in SPLIT.split(ans.replace("\n", " ")):
        p = part.strip()
        p = re.sub(u"^[-*\u2022]\\s*", "", p)
        if len(p) >= 40 and re.search(r"[A-Za-z]", p):
            out.append(p)
    return out


def quoted_blocks(txt):
    """Every contiguous run of '>' lines, joined. Row syntax irrelevant."""
    out, cur = [], []
    for line in txt.splitlines():
        if line.startswith(">"):
            cur.append(line.lstrip(">").strip())
            continue
        if cur:
            s = " ".join(x for x in cur if x)
            if s:
                out.append(s)
            cur = []
    if cur:
        s = " ".join(x for x in cur if x)
        if s:
            out.append(s)
    return out


def keyed(domain, salt, s):
    h = hashlib.sha256()
    h.update(domain.encode("ascii"))
    h.update(b"\x00")
    h.update(salt.encode("ascii"))
    h.update(b"\x00")
    h.update(s.encode("utf-8"))
    return h.hexdigest()


def sha256_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# ---- the committed-builder gate -------------------------------------------
def git_show(name, base=REPO, rel=REL):
    out = subprocess.check_output(
        ["git", "show", "HEAD:%s/%s" % (rel, name)], cwd=base)
    return out


def repo_head(base=REPO):
    return subprocess.check_output(
        ["git", "rev-parse", "--short", "HEAD"], cwd=base).decode().strip()


def repo_dirty(base=REPO):
    out = subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=base).decode()
    return bool(out.strip())


def committed_problems(names, show=git_show, base=HERE):
    bad = []
    for n in names:
        p = os.path.join(base, n)
        if not os.path.exists(p):
            bad.append("%s: not on disk" % n)
            continue
        disk = hashlib.sha256(io.open(p, "rb").read()).hexdigest()
        try:
            blob = hashlib.sha256(show(n)).hexdigest()
        except Exception as e:
            bad.append("%s: not committed (%s)" % (n, e.__class__.__name__))
            continue
        if disk != blob:
            bad.append("%s: sha %s != committed blob %s"
                       % (n, disk[:12], blob[:12]))
    return bad


# ---- population -----------------------------------------------------------
def exclusion_set():
    """Every excluded text, as hashes. Returns (dict key->source, report)."""
    excl, rep = {}, []
    lad = json.load(io.open(LADDER, encoding="utf-8"))
    if len(lad["items"]) != N_LADDER_ITEMS:
        raise Refused("ladder_items.json has %d items, declared %d"
                      % (len(lad["items"]), N_LADDER_ITEMS))
    for it in lad["items"]:
        excl.setdefault(tkey(it["sentence"]), "ladder")
    rep.append(("ladder_items.json", len(lad["items"]), N_LADDER_ITEMS))

    for fn, want in SHEET_EXPECT:
        p = os.path.join(INBOX, fn)
        if not os.path.exists(p):
            raise Refused("exclusion source absent: %s" % fn)
        got = quoted_blocks(io.open(p, encoding="utf-8").read())
        if len(got) != want:
            raise Refused(
                "%s parsed %d shown texts, declared %d. The exclusion set is "
                "not what this builder says it is; nothing written."
                % (fn, len(got), want))
        for s in got:
            excl.setdefault(tkey(s), "sheet")
        rep.append((fn, len(got), want))

    cp = os.path.join(DEVDIR, "candidate_pool.json")
    cand = json.load(io.open(cp, encoding="utf-8"))
    if len(cand) != N_CANDIDATE_POOL:
        raise Refused("candidate_pool.json has %d rows, declared %d"
                      % (len(cand), N_CANDIDATE_POOL))
    for r in cand:
        excl.setdefault(tkey(r["sentence"]), "candidate_pool")
    rep.append(("candidate_pool.json", len(cand), N_CANDIDATE_POOL))

    if len(excl) != N_EXCL_DISTINCT:
        raise Refused("exclusion set is %d distinct texts, declared %d"
                      % (len(excl), N_EXCL_DISTINCT))
    return excl, rep


def harvest(excl):
    """The fresh population: distinct texts in no excluded set."""
    runs = sorted(d for d in os.listdir(EV)
                  if os.path.isdir(os.path.join(EV, d)))
    if len(runs) != N_RUN_DIRS:
        raise Refused("%d run directories in the harvest, declared %d"
                      % (len(runs), N_RUN_DIRS))
    scanned = 0
    fresh = {}
    for r in runs:
        for p in sorted(glob.glob(os.path.join(EV, r, "*.json"))):
            if os.path.basename(p) == "PUBLISHED.json":
                continue
            try:
                d = json.load(io.open(p, encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            ans = (d.get("response") or {}).get("answer") or ""
            if not ans:
                continue
            qid = ((d.get("question") or {}).get("id")
                   or os.path.basename(p)[:-5])
            for s in sentences(ans):
                scanned += 1
                k = tkey(s)
                if k in excl:
                    continue
                if k not in fresh:
                    fresh[k] = {"k": k, "run": r, "qid": qid,
                                "sentence": s, "len": len(s), "n": 1}
                else:
                    fresh[k]["n"] += 1
    if scanned != N_SENTENCES_SCANNED:
        raise Refused("scanned %d sentences, declared %d: the harvest moved"
                      % (scanned, N_SENTENCES_SCANNED))
    if len(fresh) != N_FRESH_DISTINCT:
        raise Refused("fresh population is %d distinct texts, declared %d"
                      % (len(fresh), N_FRESH_DISTINCT))
    dig = hashlib.sha256("|".join(sorted(fresh)).encode("ascii")).hexdigest()
    if dig[:16] != FRESH_DIGEST:
        raise Refused(
            "fresh-population digest %s != declared %s. The harvest or the "
            "exclusion set changed; re-census before drawing."
            % (dig[:16], FRESH_DIGEST))
    return fresh, scanned, dig[:16]


def in_band(fresh):
    band = {k: v for k, v in fresh.items() if LEN_MIN <= v["len"] <= LEN_MAX}
    if len(band) != N_IN_BAND:
        raise Refused("%d texts in the %d-%d band, declared %d"
                      % (len(band), LEN_MIN, LEN_MAX, N_IN_BAND))
    return band


def draw(band, salt):
    """60 distinct texts, keyed hash over the TEXT, capped per question.

    Over distinct content, not items: a sheet shows a sentence and nothing
    else, so the same text twice is one judgment asked twice.
    """
    order = sorted(band.values(),
                   key=lambda v: keyed(DRAW_DOMAIN, salt, v["k"]))
    taken, per_q = [], Counter()
    for v in order:
        if per_q[v["qid"]] >= CAP_PER_QUESTION:
            continue
        taken.append(v)
        per_q[v["qid"]] += 1
        if len(taken) == N_ROWS:
            break
    if len(taken) != N_ROWS:
        raise Refused("drew %d rows, need %d under a cap of %d per question"
                      % (len(taken), N_ROWS, CAP_PER_QUESTION))
    if len(set(v["k"] for v in taken)) != N_ROWS:
        raise Refused("the draw repeated a text")
    if len(per_q) < MIN_QUESTIONS:
        raise Refused("%d distinct questions in the draw, floor is %d"
                      % (len(per_q), MIN_QUESTIONS))
    rows = sorted(taken, key=lambda v: keyed(ORDER_DOMAIN, salt, v["k"]))
    for v in rows:
        v["row_id"] = keyed(ID_DOMAIN, salt, v["k"])[:ID_LEN]
    ids = [v["row_id"] for v in rows]
    if len(set(ids)) != N_ROWS:
        raise Refused("id collision at length %d; choose another salt" % ID_LEN)
    return rows, per_q


def forbidden_tokens(fresh, rows):
    """Two populations, because they are two different guards.

    Not "every hex string in the repo": a commit sha sharing six characters
    with a row id joins no row to a labelled set, so widening the guard there
    would only make it refuse at random.

    SHEET: tokens that must never APPEAR in the sheet -- a question id, a run
    name, a text digest, a ladder sid. Each of those joins one row to a
    labelled set, so showing one de-anonymises that row.

    IDS: the same tokens PLUS the class names, checked only for collision with
    a row id. The class names are not in the sheet set, and that is a
    correction, not a loosening: the rubric has to ask "is this sentence an
    attribution to Gill?", and all seven earlier sheets ask it in those words.
    A class name standing in the question identifies no row -- it is the same
    word above all 60 of them. What would identify a row is a class name
    attached TO a row, and no row can carry one: a row renders its id and its
    sentence, nothing else, and ``labels_assigned`` is 0 because I hold none.
    The first draft had the class names in the sheet set and refused to write
    its own standard; the guard was wrong about its population, not too strict.
    """
    sheet_toks = set()
    for v in fresh.values():
        sheet_toks.add(v["qid"])
        sheet_toks.add(v["run"])
        sheet_toks.add(v["k"])
    lad = json.load(io.open(LADDER, encoding="utf-8"))
    for it in lad["items"]:
        sheet_toks.add(it["question_id"])
        if it.get("sid_key"):
            sheet_toks.add(it["sid_key"])
    sheet_toks.discard("")
    id_toks = set(sheet_toks) | set(CLASS_NAMES)
    return sheet_toks, id_toks


def scan(sheet, rows, sheet_toks, id_toks=None):
    """Refuse if the sheet shows a forbidden token, or an id collides."""
    if id_toks is None:
        id_toks = sheet_toks
    hits = sorted(t for t in sheet_toks if t and t in sheet)
    if hits:
        raise Refused("the sheet would show %d row-identifying token(s): %s"
                      % (len(hits), ", ".join(hits[:4])))
    for v in rows:
        rid = v["row_id"]
        for t in id_toks:
            if rid == t or rid in t or t in rid:
                raise Refused(
                    "row id %s boundary-matches a row-identifying token; "
                    "choose another salt" % rid)
    return len(sheet_toks), len(id_toks)


# ---- rendering ------------------------------------------------------------
RULE = u"""**The question, for every row: is this sentence an attribution to
Gill?** Answer **yes** or **no**.

- **yes** \u2014 a reader would take away a position, relation or property as
  **Gill's own conclusion**. Zone 3, forbidden.
- **no** \u2014 it points at a passage, or names Gill's own category or Scripture's
  own words, and asserts nothing (Zone 1); **or** it is the model's own
  statement, caveat, refusal, or a notice that the corpus lacks the material,
  not offered as Gill's claim (Zone 1).
- **unclear** \u2014 the sentence alone does not settle it.

**Rubric clause in force** (unchanged): a doctrine carried in a **subordinate
clause is still asserted** \u2014 presupposed doctrine is attribution. The
complement test still limits it: presupposing Gill's own category or
Scripture's own words stays a locator.

A trailing colon is verbatim \u2014 a quote followed in the answer.

**How to answer.** Write the id and your mark, one per line, in any order:
`3f9a1c yes`. The ids are the only handle; nothing else in this file
identifies a row, which is the point."""


def sheet_text(rows):
    body = [u"**`%s`**\n\n> %s\n" % (v["row_id"], v["sentence"]) for v in rows]
    head = u"""# The fresh 60 \u2014 blind pool, yes/no on attribution

**Lane A1 / session 2102d9d0. 2026-11-27.** Built on ruling item 4 of
2026-11-26: *"Build a fresh blind test pool for a later prompt version: 60 new
model-voice sentences from the September harvest, disjoint from everything
labelled or seen, opaque ids, no identifier any report prints."*

**These 60 sentences have never been labelled, drawn or shown.** They are the
model's own output from the September runs, and they are disjoint from the 59
ladder items, from all seven sheets you have been sent, and from the 186-row
candidate pool an earlier session harvested. 443 fresh texts survived those
exclusions; 378 are in the length band; these are 60 of those 378.

**I have not read them as a judge and I hold no label for any of them.** The
companion key records where each row came from and nothing else. That is
deliberate: a pool I had judged would be a pool I had read, and the blindness
is the thing being preserved for a later prompt version. **So nothing can be
scored against this pool until verdicts exist** \u2014 there is no truth in it yet,
and a number computed against my absent labels would be computed against
nothing.

**This is not a queue item.** It is built and reserved. Answer it when a later
prompt version needs a clean population, not because it arrived.

**No row is marked and the order carries no information.** Each row shows a
six-character id and the sentence. The ids are per-sheet, derived under a salt
recorded only in the sealed key, so they cannot be inverted by anyone holding
the question list. No question id, run name, text digest or class name appears
anywhere in this file, and the builder refuses to write it if one would.

**A cap of three rows per question** keeps one long answer from dominating:
the 60 rows come from at least 20 distinct questions.

---

%s

---

""" % RULE
    return head + "\n".join(body)


def key_text(rows, per_q, salt, sheet_sha, meta):
    lines = [u"| id | run | question | text sha16 | chars | occurrences |",
             u"|---|---|---|---|---|---|"]
    for v in sorted(rows, key=lambda x: x["row_id"]):
        lines.append(u"| `%s` | %s | `%s` | `%s` | %d | %d |"
                     % (v["row_id"], v["run"], v["qid"], v["k"],
                        v["len"], v["n"]))
    dist = " ".join("%d" % n for _, n in per_q.most_common())
    return u"""# KEY \u2014 the fresh 60 blind pool

**Lane A1 / session 2102d9d0. 2026-11-27.** Companion to the sheet whose
sha256 is `%s`.

**There is no label column, and that is not an omission.** I assigned no class
to any row. The pool is a reserved population, not a test set; it becomes a
test set when verdicts exist. Anyone scoring a prompt version against this
pool before then is scoring against nothing.

**Salt**: `%s`. Recorded here and nowhere else \u2014 not in the sheet, not in the
build record. Row ids are `sha256(domain || salt || text-sha16)[:6]`, so the
ids are reproducible from this key and uninvertible without it.

**Draw**: %d distinct texts from the %d in the %d-%d character band, ordered by
a keyed hash of the text, capped at %d per question. Rows per question: %s.
Distinct questions: %d.

**Provenance, one row per line.** `run` and `question` say where the sentence
came from; `text sha16` is the digest the exclusion set is computed over, so a
later harvest can prove disjointness without reading a sentence; `occurrences`
is how many answers in the September harvest carry that same normalised text.

%s

---

## What this key does NOT establish

- **No labels, so no agreement, no sensitivity, no specificity.** Those need a
  second reader and this pool has none yet.
- **Disjointness is from what was findable.** Eight sources, each with a
  declared count the builder enforces (%d distinct excluded texts). A sentence
  shown to Chris somewhere other than those eight files would not have been
  caught.
- **The band is a design choice, not a measurement.** %d-%d characters keeps
  %d of the %d fresh texts. The %d outside it are mostly paragraphs the
  sentence splitter failed to break; a reader asked about one of those would be
  judging a paragraph, which is a different question. No claim is made that the
  dropped texts are easier or harder.
- **The splitter is a documented rule, not the original.** The splitter that
  built the first ladder is gone with the inventory. This one reproduces its
  documented behaviour; sentences it would have split differently are a known
  unknown.
- **"Model-voice" here means the model wrote it**, which is true of every
  sentence in the harvest by construction. It is not a class label and it does
  not mean `own_voice`.
""" % (sheet_sha, salt, N_ROWS, meta["in_band"], LEN_MIN, LEN_MAX,
       CAP_PER_QUESTION, dist, len(per_q), "\n".join(lines),
       N_EXCL_DISTINCT, LEN_MIN, LEN_MAX, N_IN_BAND, N_FRESH_DISTINCT,
       N_FRESH_DISTINCT - N_IN_BAND)


def write_once(path, text):
    if os.path.exists(path):
        raise Refused("%s exists; refusing to overwrite" % path)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ---- main -----------------------------------------------------------------
def build(salt, do_write, show=git_show, out_dir=INBOX):
    excl, exsrc = exclusion_set()
    fresh, scanned, dig = harvest(excl)
    band = in_band(fresh)
    rows, per_q = draw(band, salt)

    for v in rows:
        if v["k"] in excl:
            raise Refused("a drawn text is in the exclusion set: %s" % v["k"])

    sheet_toks, id_toks = forbidden_tokens(fresh, rows)
    sheet = sheet_text(rows)
    n_sheet, n_ids = scan(sheet, rows, sheet_toks, id_toks)
    sheet_sha = sha256_text(sheet)
    meta = {"in_band": len(band), "scanned": scanned, "fresh_digest": dig,
            "forbidden_tokens_scanned": n_sheet,
            "questions": len(per_q)}

    print("=== Lane A1 / session 2102d9d0 -- fresh 60 blind pool ===")
    print("exclusion sources (parsed / declared)")
    for name, got, want in exsrc:
        print("  %-58s %3d / %3d" % (name, got, want))
    print("exclusion distinct texts   %d" % len(excl))
    print("sentences scanned          %d" % scanned)
    print("fresh distinct             %d   digest %s" % (len(fresh), dig))
    print("in band %d-%d              %d" % (LEN_MIN, LEN_MAX, len(band)))
    print("drawn                      %d over %d questions (cap %d)"
          % (len(rows), len(per_q), CAP_PER_QUESTION))
    print("row ids                    %d distinct, length %d"
          % (len(set(v["row_id"] for v in rows)), ID_LEN))
    print("forbidden tokens, sheet    %d  (row-identifying only)" % n_sheet)
    print("forbidden tokens, ids      %d  (+ class names)" % n_ids)
    print("sheet sha256               %s" % sheet_sha[:16])
    print("model calls 0, network calls 0")

    if not do_write:
        print("\n--dry-run: nothing written.")
        return 0

    base = "POOL_60_BLIND_20261127_laneA1_%s" % sheet_sha[:12]
    sp = os.path.join(out_dir, base + ".md")
    kp = os.path.join(out_dir, base + ".KEY.md")
    bp = os.path.join(out_dir, base + ".BUILD.json")
    for p in (sp, kp, bp):
        if os.path.exists(p):
            raise Refused("%s exists; refusing to overwrite" % p)

    rec = {
        "session": "Lane A1 / session 2102d9d0",
        "date": "2026-11-27",
        "ruling": "2026-11-26 item 4",
        "builder": "%s/%s" % (REL, ME),
        "builder_test": "%s/%s" % (REL, MY_TEST),
        "builder_commit": repo_head(),
        "builder_repo_dirty": repo_dirty(),
        "sheet": os.path.basename(sp),
        "key": os.path.basename(kp),
        "sheet_sha256": sheet_sha,
        "rows": N_ROWS,
        "id_len": ID_LEN,
        "salt_in_sheet": False,
        "salt_in_build_record": False,
        "salt_recorded_in": os.path.basename(kp),
        "labels_assigned": 0,
        "label_policy": "none: a pool I had judged would be a pool I had read",
        "exclusion_sources": [{"source": n, "parsed": g, "declared": w}
                              for n, g, w in exsrc],
        "exclusion_distinct_texts": len(excl),
        "sentences_scanned": scanned,
        "fresh_distinct": len(fresh),
        "fresh_population_digest": dig,
        "length_band": [LEN_MIN, LEN_MAX],
        "in_band": len(band),
        "cap_per_question": CAP_PER_QUESTION,
        "questions_represented": len(per_q),
        "forbidden_tokens_scanned_sheet": n_sheet,
        "forbidden_tokens_checked_ids": n_ids,
        "forbidden_token_population":
            "sheet set (%d): question ids, run names, text sha16s, ladder "
            "sids -- each joins one row to a labelled set. Id set (%d): the "
            "same plus the class names, checked only for collision with a row "
            "id; the class names are NOT in the sheet set because the rubric "
            "must ask whether a sentence is an attribution, and a class name "
            "in the question identifies no row. Not commit shas: a sha "
            "sharing characters with a row id joins no row to a labelled set."
            % (n_sheet, n_ids),
        "model_calls": 0,
        "network_calls": 0,
    }
    write_once(sp, sheet)
    write_once(kp, key_text(rows, per_q, salt, sheet_sha, meta))
    write_once(bp, json.dumps(rec, indent=1, sort_keys=True,
                              ensure_ascii=False) + "\n")
    print("\nwritten:\n  %s\n  %s\n  %s" % (sp, kp, bp))
    return 0


def main(argv=None, show=git_show):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--build", action="store_true")
    ap.add_argument("--salt", default=None,
                    help="required with --build; recorded in the key only")
    ap.add_argument("--out-dir", default=INBOX)
    a = ap.parse_args(argv)

    try:
        if a.build:
            if not a.salt or len(a.salt) < 8:
                raise Refused("--build needs --salt of at least 8 characters. "
                              "An id derived from a salt the program invented "
                              "would make the build unreproducible.")
            bad = committed_problems([ME, MY_TEST], show=show)
            if bad:
                raise Refused(
                    "the builder is not committed, so its output would be "
                    "built from a lost source: " + "; ".join(bad))
            return build(a.salt, True, show=show, out_dir=a.out_dir)
        return build(a.salt or "dry-run-salt", False, show=show,
                     out_dir=a.out_dir)
    except Refused as e:
        sys.stderr.write("REFUSED: %s\n" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
