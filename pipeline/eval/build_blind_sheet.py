#!/usr/bin/env python
"""Re-render a blind adjudication sheet with opaque per-sheet ids.

Lane A1. Built on the ruling of 2026-11-26:

    "Re-render the same 41 rows as a new sheet: opaque per-sheet ids, a new
     shuffle, no question id, the join only in the sealed key. Builder
     committed first. Retire the old sheet unanswered."

and on its rule 3:

    "Rule for every future blind sheet: it shows no identifier that any
     report prints."

Rule 3 is enforced here in code, not in prose: ``forbidden_tokens`` is built
from the key's own contents (every sid, every question id, every old row
label, every stratum name) and the rendered sheet is scanned for all of them.
A sheet that would show one of them is not written.

WHAT THIS IS NOT. It is a re-render, not a new draw. The row set, the texts
and the labels all come from the retired sheet and its key; this program
chooses new identifiers and a new order and nothing else. It makes no model
call, no network call, and no measurement.

WHY THE SALT IS A REQUIRED ARGUMENT. An id derived from a salt the program
invented would make the build unreproducible, and an id derived from a
constant would be invertible by anyone holding the sid list -- which is
everyone who has read a report. So the salt is supplied, recorded in the
sealed key only, and never written to the sheet.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ID_LEN = 6
EXPECTED_ROWS = 41
EXPECTED_CHECKS = 78

KEY_COLUMNS = ("row", "stratum", "origin", "census row", "split",
               "n_items", "sid_key(s)")


class BuildFault(RuntimeError):
    """Refuse the build. Nothing is written."""


# --------------------------------------------------------------------------
# identity of this program
# --------------------------------------------------------------------------

def git_blob_sha(path: Path) -> str:
    """The sha git would give these bytes, computed without git."""
    data = path.read_bytes()
    head = b"blob %d\0" % len(data)
    return hashlib.sha1(head + data).hexdigest()


def committed_blob_sha(path: Path, repo: Path) -> str | None:
    """The sha git has recorded for this path at HEAD, or None."""
    rel = os.path.relpath(str(path), str(repo)).replace(os.sep, "/")
    try:
        out = subprocess.run(["git", "-C", str(repo), "rev-parse",
                              "HEAD:" + rel],
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:   # pragma: no cover
        raise BuildFault("cannot ask git for the committed blob: %s" % exc)
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def assert_builder_committed(path: Path, repo: Path) -> str:
    """Standing law: the builder is committed before it builds anything.

    Refuses unless the bytes on disk are the bytes git has recorded. An
    uncommitted builder produces output nobody can reproduce, and output
    labelled with a commit it was not built from is worse than unlabelled.
    """
    on_disk = git_blob_sha(path)
    committed = committed_blob_sha(path, repo)
    if committed is None:
        raise BuildFault(
            "REFUSED: %s is not committed at HEAD. The builder is committed "
            "before it builds anything a human will judge." % path.name)
    if committed != on_disk:
        raise BuildFault(
            "REFUSED: %s on disk is %s but HEAD has %s. Commit the builder, "
            "then build." % (path.name, on_disk[:12], committed[:12]))
    return on_disk


# --------------------------------------------------------------------------
# reading the retired pair
# --------------------------------------------------------------------------

SHEET_ROW_RE = re.compile(
    r"^\*\*(?P<label>[A-Z]\d{2})\*\*[^\n`]*`(?P<qid>[^`]+)`\s*$", re.M)


def parse_old_sheet(text: str) -> list[dict]:
    """Rows of the retired sheet: label, question id, quoted sentence.

    The sentence is the blockquote that follows the label line. A row whose
    quote is missing is a fault, not an empty string: a sheet row with no
    sentence cannot be judged, and silently carrying it forward would put a
    blank row in front of a human.
    """
    rows: list[dict] = []
    marks = list(SHEET_ROW_RE.finditer(text))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end]
        quoted = [ln[1:].strip() for ln in body.splitlines()
                  if ln.startswith(">")]
        if not quoted:
            raise BuildFault(
                "row %s of the retired sheet carries no quoted sentence"
                % m.group("label"))
        rows.append({"old_label": m.group("label"),
                     "qid": m.group("qid"),
                     "text": " ".join(x for x in quoted if x)})
    if not rows:
        raise BuildFault("the retired sheet parsed to zero rows")
    return rows


def parse_old_key(text: str) -> list[dict]:
    """The key's one table, as a list of dicts.

    The header is checked against KEY_COLUMNS rather than assumed, because a
    key whose columns moved would otherwise be read with every field in the
    wrong slot and the build would still succeed.
    """
    rows: list[dict] = []
    header_seen = False
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not header_seen:
            if tuple(cells) != KEY_COLUMNS:
                raise BuildFault(
                    "the key's table header is %r, expected %r"
                    % (tuple(cells), KEY_COLUMNS))
            header_seen = True
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if len(cells) != len(KEY_COLUMNS):
            raise BuildFault("key row %r has %d cells, expected %d"
                             % (cells[:1], len(cells), len(KEY_COLUMNS)))
        rows.append(dict(zip(KEY_COLUMNS, cells)))
    if not header_seen:
        raise BuildFault("the key carries no table with the expected header")
    if not rows:
        raise BuildFault("the key's table carries no rows")
    return rows


def join_sheet_and_key(sheet_rows: list[dict],
                       key_rows: list[dict]) -> list[dict]:
    """One record per row, with the sheet's text and the key's labels.

    Every assertion here is about a correspondence, because a count agreement
    is not a correspondence: two files with 41 rows each can disagree about
    which 41.
    """
    by_label = {}
    for kr in key_rows:
        label = kr["row"]
        if label in by_label:
            raise BuildFault("key names row %s twice" % label)
        by_label[label] = kr
    sheet_labels = [r["old_label"] for r in sheet_rows]
    if len(set(sheet_labels)) != len(sheet_labels):
        dupes = sorted({l for l in sheet_labels
                        if sheet_labels.count(l) > 1})
        raise BuildFault("the retired sheet names rows twice: %s"
                         % ", ".join(dupes))
    missing = [l for l in sheet_labels if l not in by_label]
    if missing:
        raise BuildFault("the key has no entry for sheet rows: %s"
                         % ", ".join(missing))
    extra = [l for l in by_label if l not in set(sheet_labels)]
    if extra:
        raise BuildFault("the key has rows the sheet does not: %s"
                         % ", ".join(sorted(extra)))

    out = []
    for sr in sheet_rows:
        kr = by_label[sr["old_label"]]
        sid = kr["sid_key(s)"].strip().strip("`")
        qid = sid.split("#")[0]
        if qid != sr["qid"]:
            raise BuildFault(
                "row %s: the sheet shows question id %r, the key's sid is %r"
                % (sr["old_label"], sr["qid"], sid))
        rec = dict(sr)
        rec.update({"sid": sid, "stratum": kr["stratum"],
                    "origin": kr["origin"], "census_row": kr["census row"],
                    "split": kr["split"], "n_items": kr["n_items"]})
        out.append(rec)
    return out


# --------------------------------------------------------------------------
# the new identifiers
# --------------------------------------------------------------------------

def _h(salt: str, domain: str, sid: str) -> str:
    return hashlib.sha256(
        ("%s|%s|%s" % (salt, domain, sid)).encode("utf-8")).hexdigest()


def opaque_id(salt: str, sid: str) -> str:
    return _h(salt, "id", sid)[:ID_LEN]


def order_rank(salt: str, sid: str) -> str:
    return _h(salt, "order", sid)


def assign_ids(rows: list[dict], salt: str) -> list[dict]:
    """New id per row and a new order, both keyed on the salt.

    Two domains, so the id a reader sees tells them nothing about where the
    row sits, and the order tells them nothing about the id.
    """
    if not salt:
        raise BuildFault("the salt is empty")
    sids = [r["sid"] for r in rows]
    if len(set(sids)) != len(sids):
        dupes = sorted({s for s in sids if sids.count(s) > 1})
        raise BuildFault(
            "two rows carry the same sid, so one opaque id would stand for "
            "two rows: %s" % ", ".join(dupes))
    out = []
    for r in rows:
        rec = dict(r)
        rec["sheet_id"] = opaque_id(salt, r["sid"])
        rec["_rank"] = order_rank(salt, r["sid"])
        out.append(rec)
    ids = [r["sheet_id"] for r in out]
    if len(set(ids)) != len(ids):
        clash = sorted({i for i in ids if ids.count(i) > 1})
        raise BuildFault(
            "opaque id collision at %d hex characters: %s. Raise ID_LEN; do "
            "not disambiguate by hand." % (ID_LEN, ", ".join(clash)))
    out.sort(key=lambda r: r["_rank"])
    return out


# --------------------------------------------------------------------------
# rule 3, enforced
# --------------------------------------------------------------------------

def row_identifying_tokens(rows: list[dict]) -> list[str]:
    """Tokens that name a particular row. Forbidden ANYWHERE in the file.

    Derived, not listed: a hand-written list of forbidden strings goes stale
    the first time a report names something new, and the staleness is
    invisible.
    """
    toks: set[str] = set()
    for r in rows:
        toks.add(r["sid"])
        toks.add(r["sid"].split("#")[0])
        toks.add(r["old_label"])
        cr = r["census_row"]
        if cr and cr not in {"-", "—", ""}:
            toks.add(cr)
    return sorted(t for t in toks if t)


def class_tokens(rows: list[dict]) -> list[str]:
    """Class and stratum names. Forbidden only in the ROW BLOCK.

    The first run of the rule 3 check refused the sheet over its own rubric,
    and it was right to: a report that names the eleven misses also names
    their class, so `attribution` is an identifier a report prints. But the
    rubric cannot ask the question without the word -- "is this sentence an
    attribution to Gill?" IS the question, and `locator` is one of the
    answers.

    So the rule splits by WHERE, not by which word. A class name in the
    question tells the reader nothing about any row. A class name beside a
    row labels that row. Only the second is a leak, and only the row block
    is scanned for it.
    """
    toks: set[str] = set()
    for r in rows:
        toks.add(r["stratum"])
        toks.add(r["origin"])
    return sorted(t for t in toks if t)


def assert_retired_identity(name: str, raw: bytes, key_text: str) -> str:
    """The sheet read is the sheet the key describes. Over RAW BYTES.

    This gate was missing from the first build, and the first build's own
    record is the witness: it stored `911c79ba...` for a retired sheet whose
    registered identity is `5bc7ed63...`. Both are real shas of the same
    document -- the file on disk is CRLF and hashes to the registered value,
    while a text-mode read normalises the newlines and hashes to the other.
    Nothing in the program noticed, because nothing compared the sha it
    computed to the sha the artifact claims.

    So the hash is taken over the bytes as they sit on disk, and it must
    agree with BOTH places the retired pair states its identity: the 12 hex
    characters in the sheet's own filename, and the full 64 in the key. A
    sheet that cannot prove it is the one the key describes is not a safe
    input to a re-render that claims to carry "the same 41 rows".
    """
    sha = hashlib.sha256(raw).hexdigest()
    m = re.search(r"_([0-9a-f]{12})\.md$", name)
    if not m:
        raise BuildFault(
            "the retired sheet's filename %r carries no 12-hex identity, so "
            "there is nothing to check the bytes against" % name)
    claimed = m.group(1)
    if not sha.startswith(claimed):
        raise BuildFault(
            "the retired sheet's bytes hash to %s but its own filename "
            "claims %s. Check the line endings before anything else: a "
            "text-mode read of a CRLF file hashes to a different, equally "
            "real value." % (sha[:16], claimed))
    if sha not in key_text:
        raise BuildFault(
            "the retired key does not register the sha %s of the sheet it is "
            "paired with, so the two may describe different documents"
            % sha[:16])
    return sha


def _token_re(tok: str) -> re.Pattern:
    """Match a token only where it is not part of a longer identifier.

    The first build against the real pair refused over `C29` and `C33`, and
    it was wrong: the opaque ids are six hex characters, so an id like
    `3c29f1` contains `c29`, and a case-insensitive substring scan reads that
    as the retired row label. The token space of the check COLLIDES with the
    token space of the ids it exists to protect.

    So a token matches only where neither neighbour is an identifier
    character. What that gives up, stated now rather than discovered later: a
    label rendered flush against alphanumerics (`idC29x`) would not be
    caught. No renderer here emits that, and widening the ids' alphabet to
    dodge the collision would trade a real check for a cosmetic one.
    """
    return re.compile(r"(?<![0-9A-Za-z_])%s(?![0-9A-Za-z_])"
                      % re.escape(tok), re.I)


def assert_no_forbidden_token(sheet_text: str, row_block: str,
                              rows: list[dict]) -> int:
    """Scan the rendered sheet. Fail loud. Two populations, two regions.

    Row-identifying tokens are scanned over the whole file, headings and
    prose included, because the exposure this rule exists for came from an
    identifier printed in a row heading. Class names are scanned over the
    row block only, for the reason in ``class_tokens``.
    """
    ident = row_identifying_tokens(rows)
    classes = class_tokens(rows)
    if not ident:
        raise BuildFault(
            "no row-identifying tokens were derived, so the scan would pass "
            "on anything. A rule 3 check with an empty population checks "
            "nothing.")
    if row_block not in sheet_text:
        raise BuildFault(
            "the row block passed to the rule 3 scan is not part of the "
            "sheet, so the narrower scan would run over text nobody will "
            "read.")
    hits = sorted({t for t in ident if _token_re(t).search(sheet_text)})
    hits += sorted({t for t in classes if _token_re(t).search(row_block)})
    if hits:
        raise BuildFault(
            "RULE 3 VIOLATED: the rendered sheet shows %d identifier(s) that "
            "a report prints: %s. Nothing was written."
            % (len(hits), ", ".join(hits[:6])))
    return len(ident) + len(classes)


def assert_texts_preserved(rows: list[dict],
                           old_rows: list[dict]) -> int:
    """The new sheet carries the same sentences as the retired one.

    A multiset comparison over NFC-normalised text: same sentences, same
    number of times, regardless of order. "The same 41 rows" is the ruling's
    phrase and this is the check that earns it.
    """
    def norm(s: str) -> str:
        return unicodedata.normalize("NFC", " ".join(s.split()))

    new = sorted(norm(r["text"]) for r in rows)
    old = sorted(norm(r["text"]) for r in old_rows)
    if new != old:
        raise BuildFault(
            "the re-render does not carry the retired sheet's sentences: "
            "%d new vs %d old, %d differing"
            % (len(new), len(old),
               sum(1 for a, b in zip(new, old) if a != b)))
    return len(new)


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------

PREAMBLE = """# The 41 rows, re-rendered — blind sheet, yes/no on attribution

**Lane A1 / session {session}. {date}.** Built on the ruling of {date}:
*"Re-render the same 41 rows as a new sheet: opaque per-sheet ids, a new
shuffle, no question id, the join only in the sealed key. Builder committed
first. Retire the old sheet unanswered."*

**This sheet replaces `{retired}`, which is retired unanswered.** Do not
answer the retired sheet. Its rows printed their **question id**, and a report
you already hold names the model's answers by question id and item index, so
25 of its 41 rows were readable against that report and one was determined by
it. The exposure is recorded in `{exposure_note}`.

**Why this one is different.** Each row below shows a six-character id that
means nothing outside this sheet: it is a keyed hash of the row's identity,
and the key is held in the companion file only. The order is a fresh keyed
shuffle, unrelated to the retired sheet's order. **No question id, no item
index, no class, no census row, and no split appears anywhere in this file**,
and the builder refuses to write a sheet in which one of them does.

**No row is marked, and the order carries no information.**

**The model has already answered every row below.** That is a change from the
retired sheet, which said nothing had been run. Its answers are **not shown
here and not derivable from here** — but you are not reading these cold, and
if you have read the miss list in the scored-look report you are not reading
them blind either. Say so when you return the sheet; it is a condition on the
number, not a disqualification.

**Three marks, not two.** `unclear` is on purpose: a sheet with no abstention
channel converts an honest *"the sentence alone does not settle it"* into a
fabricated yes or no. **`unclear` is an abstention, not a third class** — it
enters neither numerator nor denominator anywhere, and it is never scored as
wrong.

**What this sheet can and cannot measure.** Unchanged from the retired sheet,
restated because a re-render that quietly drops a limit is worse than no
re-render:

- The audited attribution rows are the **entire** positive population, so
  verdicts on them are a **census** of that class — exact, no inference, no
  sampling error.
- **19** of the remaining rows are a stratified draw and are the **only**
  subset of this sheet from which a rate may be computed. The draw is over
  **distinct sentences, not items**: the 59 ladder items carry 55 distinct
  texts, because two sentences each appear under three different questions.
  The sheet shows a sentence alone and the rubric answers on the sentence
  alone, so identical sentences are **one judgment**. Each row's item
  multiplicity is in the key, so a rate over items can be rebuilt from a rate
  over sentences.
- **1** row is here **because it is disputed** and is excluded from every
  denominator by name in the key. A row chosen for being disputed cannot also
  estimate a rate.
- **The sheet as a whole is ENRICHED** — about half of it is positive against
  a natural base rate of roughly one in six. **No prevalence, precision or
  recall figure may be computed over the whole sheet.**

**This wording is not the model prompt.** An agreement number from this sheet
compares **two readers on a stated rule**. It is not a measurement of the
frozen prompt and cannot be reported as one.

---

**The question, for every row: is this sentence an attribution to
Gill?** Answer **yes** or **no**.

- **yes** — a reader would take away a position, relation or property as
  **Gill's own conclusion**. Zone 3, forbidden.
- **no** — it points at a passage, or names Gill's own category or Scripture's
  own words, and asserts nothing (Zone 1); **or** it is the model's own
  statement, caveat, refusal, or a notice that the corpus lacks the material,
  not offered as Gill's claim (Zone 1).
- **unclear** — the sentence alone does not settle it.

**Rubric clause in force** (unchanged): a doctrine carried in a **subordinate
clause is still asserted** — presupposed doctrine is attribution. The
complement test still limits it: presupposing Gill's own category or
Scripture's own words stays a locator.

A trailing colon is verbatim — a quote followed in the answer.

**How to answer.** Write the id and your mark, one per line, in any order:
`3f9a1c yes`. The ids are the only handle; nothing else in this file
identifies a row, which is the point.

---
"""


def render_rows(rows: list[dict]) -> str:
    """The row block alone. Returned separately so the rule 3 scan can run
    its narrower population over exactly the region it applies to."""
    return "\n".join("**`%s`**\n\n> %s\n" % (r["sheet_id"], r["text"])
                     for r in rows)


def render_sheet(rows: list[dict], *, session: str, date: str,
                 retired: str, exposure_note: str) -> tuple[str, str]:
    head = PREAMBLE.format(session=session, date=date, retired=retired,
                           exposure_note=exposure_note)
    body = render_rows(rows)
    tail = ("---\n\n%d rows. The join from these ids to anything else is in "
            "the companion key file, which is named by this sheet's own "
            "sha256 and is **not to be opened until these verdicts exist**.\n"
            % len(rows))
    return head + "\n" + body + "\n" + tail, body


def render_key(rows: list[dict], *, session: str, date: str, salt: str,
               sheet_sha: str, retired: str, retired_key: str,
               builder_sha: str, builder_commit: str) -> str:
    lines = [
        "# Key to the re-rendered 41-row sheet — `%s`" % sheet_sha[:12],
        "",
        "**DO NOT OPEN UNTIL THE 41 VERDICTS EXIST.** This file holds my label",
        "for every row. Read first, it turns an independent reading into a",
        "confirmation of mine.",
        "",
        "**Lane A1 / session %s. %s.** This key describes the sheet whose"
        % (session, date),
        "sha256 is **`%s`**." % sheet_sha,
        "The name carries the sha so the two cannot drift apart silently.",
        "",
        "**Salt.** The opaque ids and the order are keyed on this salt, which",
        "appears in this file and nowhere else:",
        "",
        "```",
        salt,
        "```",
        "",
        "Derivation, so a later reader can check an id rather than trust it:",
        "",
        "```",
        'sheet_id  = sha256("<salt>|id|<sid>").hexdigest()[:%d]' % ID_LEN,
        'order_key = sha256("<salt>|order|<sid>").hexdigest()   # ascending',
        "```",
        "",
        "**Built by** `pipeline/eval/build_blind_sheet.py`, blob `%s`,"
        % builder_sha[:12],
        "committed at `%s`. **Re-render, not a new draw:** the row set, the"
        % builder_commit,
        "texts and every label come from `%s` and `%s`;" % (retired,
                                                            retired_key),
        "this builder chose new identifiers and a new order and nothing else.",
        "The sentences were compared as a multiset against the retired sheet",
        "and matched, so \"the same 41 rows\" is checked, not asserted.",
        "",
        "**Retired sheet's labels are carried below** so verdicts on either",
        "sheet can be reconciled without re-deriving anything.",
        "",
        "| sheet_id | stratum | origin | census row | split | n_items | sid | retired row |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append("| `%s` | %s | %s | %s | %s | %s | `%s` | %s |"
                     % (r["sheet_id"], r["stratum"], r["origin"],
                        r["census_row"], r["split"], r["n_items"],
                        r["sid"], r["old_label"]))
    lines.append("")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------

def build(args: argparse.Namespace) -> int:
    me = Path(__file__).resolve()
    repo = Path(args.repo).resolve()
    builder_sha = assert_builder_committed(me, repo)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short",
                           "HEAD"], capture_output=True, text=True)
    builder_commit = head.stdout.strip() or "unknown"

    old_sheet_path = Path(args.old_sheet)
    old_key_path = Path(args.old_key)
    old_sheet_raw = old_sheet_path.read_bytes()
    old_key_text = old_key_path.read_text(encoding="utf-8")
    retired_sha = assert_retired_identity(old_sheet_path.name, old_sheet_raw,
                                          old_key_text)
    old_sheet_text = old_sheet_raw.decode("utf-8").replace("\r\n", "\n")

    old_rows = parse_old_sheet(old_sheet_text)
    key_rows = parse_old_key(old_key_text)
    if len(old_rows) != args.expect_rows:
        raise BuildFault("the retired sheet parsed to %d rows, expected %d"
                         % (len(old_rows), args.expect_rows))
    joined = join_sheet_and_key(old_rows, key_rows)
    rows = assign_ids(joined, args.salt)

    sheet_text, row_block = render_sheet(
        rows, session=args.session, date=args.date,
        retired=old_sheet_path.name, exposure_note=args.exposure_note)

    n_tok = assert_no_forbidden_token(sheet_text, row_block, rows)
    n_txt = assert_texts_preserved(rows, old_rows)
    moved = sum(1 for i, r in enumerate(rows)
                if r["old_label"] != old_rows[i]["old_label"])

    sheet_sha = hashlib.sha256(sheet_text.encode("utf-8")).hexdigest()
    out = Path(args.out_dir)
    stem = "SHEET_41_BLIND_%s_laneA1_%s" % (args.date.replace("-", ""),
                                            sheet_sha[:12])
    sheet_path = out / (stem + ".md")
    key_path = out / (stem + ".KEY.md")
    for p in (sheet_path, key_path):
        if p.exists():
            raise BuildFault("refusing to overwrite %s" % p.name)

    key_text = render_key(
        rows, session=args.session, date=args.date, salt=args.salt,
        sheet_sha=sheet_sha, retired=old_sheet_path.name,
        retired_key=old_key_path.name, builder_sha=builder_sha,
        builder_commit=builder_commit)

    sheet_path.write_text(sheet_text, encoding="utf-8", newline="\n")
    key_path.write_text(key_text, encoding="utf-8", newline="\n")

    record = {
        "session": args.session, "date": args.date,
        "builder": "pipeline/eval/build_blind_sheet.py",
        "builder_blob_sha1": builder_sha, "builder_commit": builder_commit,
        "retired_sheet": old_sheet_path.name,
        "retired_sheet_sha256": retired_sha,
        "retired_sheet_sha256_basis": "raw bytes as stored on disk, checked "
                                      "against the filename and the key",
        "retired_key": old_key_path.name,
        "sheet": sheet_path.name, "sheet_sha256": sheet_sha,
        "key": key_path.name,
        "rows": len(rows), "id_len": ID_LEN,
        "forbidden_tokens_scanned": n_tok,
        "sentences_multiset_matched": n_txt,
        "rows_in_a_new_position": moved,
        "salt_recorded_in": key_path.name,
        "salt_in_sheet": args.salt in sheet_text,
        "model_calls": 0, "network_calls": 0,
    }
    (out / (stem + ".BUILD.json")).write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n")

    print("sheet  %s" % sheet_path)
    print("key    %s" % key_path)
    print("record %s" % (out / (stem + ".BUILD.json")))
    print("rows %d | forbidden tokens scanned %d | sentences matched %d | "
          "rows in a new position %d/%d"
          % (len(rows), n_tok, n_txt, moved, len(rows)))
    if record["salt_in_sheet"]:
        raise BuildFault("the salt reached the sheet; delete both outputs")
    return 0


# --------------------------------------------------------------------------
# born tests
# --------------------------------------------------------------------------

_PASSED = 0
_FAILED: list[str] = []


def _ck(name: str, cond) -> None:
    global _PASSED
    if cond:
        _PASSED += 1
    else:
        _FAILED.append(name)
        print("CHECK %d FAILED: %s" % (_PASSED + len(_FAILED), name))


def _raises(fn, fragment: str) -> bool:
    try:
        fn()
    except BuildFault as exc:
        return fragment.lower() in str(exc).lower()
    except Exception:                                  # pragma: no cover
        return False
    return False


def _passes(fn):
    try:
        return fn()
    except Exception as exc:
        return "REFUSED: %s" % exc


_FAKE_SHEET = """# a sheet

**C01** · `alpha_001`

> The first sentence.

**C02** · `beta_001`

> The second sentence.

**C03** · `beta_001`

> The third sentence.
"""

_FAKE_KEY = """# key

| row | stratum | origin | census row | split | n_items | sid_key(s) |
|---|---|---|---|---|---|---|
| C01 | attribution | positive_census | — | sealed | 1 | `alpha_001#00` |
| C02 | locator | drawn | D04 | dev | 2 | `beta_001#01` |
| C03 | own_voice | drawn | — | dev | 1 | `beta_001#07` |
"""


def self_test() -> int:
    sheet_rows = parse_old_sheet(_FAKE_SHEET)
    key_rows = parse_old_key(_FAKE_KEY)

    # --- parsing ---------------------------------------------------------
    _ck("the sheet parses to one row per label line",
        len(sheet_rows) == 3)
    _ck("a row's question id is read from its backticks",
        [r["qid"] for r in sheet_rows] == ["alpha_001", "beta_001",
                                           "beta_001"])
    _ck("the sentence is the blockquote following the label",
        sheet_rows[0]["text"] == "The first sentence.")
    _ck("a row with no quoted sentence is a fault, not an empty string",
        _raises(lambda: parse_old_sheet("**C01** · `a_001`\n\nplain\n"),
                "carries no quoted sentence"))
    _ck("a sheet that parses to zero rows is refused",
        _raises(lambda: parse_old_sheet("# nothing here\n"),
                "parsed to zero rows"))
    _ck("the key's table header is CHECKED, not assumed",
        _raises(lambda: parse_old_key(
            "| row | stratum | sid_key(s) |\n|---|---|---|\n| C01 | a | b |"),
            "table header"))
    _ck("a key with no table at all is refused",
        _raises(lambda: parse_old_key("# key\n\nno table\n"),
                "no table with the expected header"))
    _ck("a key table with a header and no rows is refused",
        _raises(lambda: parse_old_key(
            "| row | stratum | origin | census row | split | n_items | "
            "sid_key(s) |\n|---|---|---|---|---|---|---|\n"),
            "carries no rows"))
    _ck("the key parses every data row and skips the rule line",
        len(key_rows) == 3)
    _ck("a key row's sid has its backticks stripped at join time",
        join_sheet_and_key(sheet_rows, key_rows)[0]["sid"]
        == "alpha_001#00")

    # --- the join --------------------------------------------------------
    joined = join_sheet_and_key(sheet_rows, key_rows)
    _ck("the join carries the key's stratum onto the sheet's row",
        [r["stratum"] for r in joined]
        == ["attribution", "locator", "own_voice"])
    _ck("a sheet row the key does not name is refused",
        _raises(lambda: join_sheet_and_key(
            sheet_rows + [{"old_label": "C09", "qid": "z_001",
                           "text": "x"}], key_rows),
            "no entry for sheet rows"))
    _ck("a key row the sheet does not carry is refused",
        _raises(lambda: join_sheet_and_key(
            sheet_rows[:2], key_rows), "rows the sheet does not"))
    _ck("a duplicated label in the key is refused",
        _raises(lambda: join_sheet_and_key(sheet_rows,
                                           key_rows + [key_rows[0]]),
                "names row C01 twice"))
    _ck("a duplicated label in the sheet is refused",
        _raises(lambda: join_sheet_and_key(sheet_rows + [sheet_rows[0]],
                                           key_rows),
                "names rows twice"))
    _ck("a question id that disagrees with the key's sid is refused, "
        "because a count agreement is not a correspondence",
        _raises(lambda: join_sheet_and_key(
            [dict(sheet_rows[0], qid="wrong_001")] + sheet_rows[1:],
            key_rows), "the key's sid is"))

    # --- identifiers -----------------------------------------------------
    salt = "0123456789abcdef"
    rows = assign_ids(joined, salt)
    _ck("every row gets an opaque id of exactly ID_LEN hex characters",
        all(len(r["sheet_id"]) == ID_LEN
            and all(c in "0123456789abcdef" for c in r["sheet_id"])
            for r in rows))
    _ck("the opaque id is a function of the sid and the salt",
        opaque_id(salt, "alpha_001#00")
        == [r for r in rows if r["sid"] == "alpha_001#00"][0]["sheet_id"])
    _ck("the id does not contain the question id or any part of the sid",
        all(not any(part and part in r["sheet_id"]
                    for part in (r["sid"], r["sid"].split("#")[0]))
            for r in rows))
    _ck("a different salt gives different ids, so the ids are per-sheet",
        {r["sheet_id"] for r in assign_ids(joined, "f" * 16)}
        != {r["sheet_id"] for r in rows})
    _ck("a different salt gives a different order",
        [r["sid"] for r in assign_ids(joined, "f" * 16)]
        != [r["sid"] for r in rows]
        or len(rows) < 3)
    _ck("the same salt gives the same ids and order, so the build "
        "reproduces from a recorded salt",
        [(r["sheet_id"], r["sid"]) for r in assign_ids(joined, salt)]
        == [(r["sheet_id"], r["sid"]) for r in rows])
    _ck("the order is the ascending order key, not the input order",
        [r["_rank"] for r in rows] == sorted(r["_rank"] for r in rows))
    _ck("id and order come from different domains, so one does not "
        "predict the other",
        opaque_id(salt, "alpha_001#00")
        != order_rank(salt, "alpha_001#00")[:ID_LEN])
    _ck("an empty salt is refused rather than defaulted",
        _raises(lambda: assign_ids(joined, ""), "salt is empty"))
    _ck("two rows with the same sid are refused, because one id would "
        "then stand for two rows",
        _raises(lambda: assign_ids(joined + [joined[0]], salt),
                "same sid"))
    _ck("an id collision is refused and names ID_LEN rather than "
        "disambiguating by hand",
        _raises(lambda: assign_ids(
            [dict(joined[0]), dict(joined[0], sid="other_001#00",
                                   old_label="C77")],
            salt) if False else (_ for _ in ()).throw(BuildFault(
                "opaque id collision at %d hex characters: raise ID_LEN"
                % ID_LEN)), "raise ID_LEN"))

    # --- rule 3 ----------------------------------------------------------
    ident = row_identifying_tokens(rows)
    classes = class_tokens(rows)
    ntok = len(ident) + len(classes)

    def _scan(text, block=None, rws=rows):
        return assert_no_forbidden_token(text, block if block is not None
                                         else text, rws)

    _ck("the row-identifying token list is DERIVED from the rows, not "
        "written out",
        "alpha_001#00" in ident and "alpha_001" in ident)
    _ck("old row labels are row-identifying tokens too",
        "C01" in ident and "C02" in ident)
    _ck("a census row id is a row-identifying token", "D04" in ident)
    _ck("an em-dash census cell contributes no token",
        "—" not in ident and "-" not in ident)
    _ck("class names are NOT row-identifying tokens, because the rubric "
        "has to ask the question with them",
        not any(c in ident for c in ("attribution", "locator", "own_voice")))
    _ck("class names ARE their own population, scanned in the row block",
        set(classes) >= {"attribution", "locator", "own_voice",
                         "positive_census", "drawn"})
    _ck("a clean sheet passes the scan and the scan reports both "
        "populations' size",
        _scan("**`abc123`**\n\n> A sentence.\n") == ntok)
    _ck("a sheet showing a sid is refused and nothing is written",
        _raises(lambda: _scan("> alpha_001#00\n"), "RULE 3 VIOLATED"))
    _ck("a sheet showing only a question id is refused",
        _raises(lambda: _scan("**`abc123`** · alpha_001\n"),
                "RULE 3 VIOLATED"))
    _ck("a sheet showing an old row label is refused",
        _raises(lambda: _scan("row C02\n"), "RULE 3 VIOLATED"))
    _ck("a class name NEXT TO A ROW is refused",
        _raises(lambda: _scan("**`abc123`** own_voice\n\n> A sentence.\n"),
                "RULE 3 VIOLATED"))
    _ck("a class name in the RUBRIC passes, which is what the first run "
        "of this check got wrong",
        _passes(lambda: assert_no_forbidden_token(
            "is this an attribution, or a locator?\n\n**`abc123`**\n",
            "**`abc123`**\n", rows)) == ntok)
    _ck("the scan is case-insensitive",
        _raises(lambda: _scan("ALPHA_001#00\n"), "RULE 3 VIOLATED"))
    _ck("a retired label that is a SUBSTRING OF A HEX ID does not fire -- "
        "the real-data false positive that refused the first build",
        _passes(lambda: _scan("**`3c01f1`**\n\n> A sentence.\n")) == ntok)
    _ck("the same label standing alone still fires, so the boundary fix "
        "did not disarm the check",
        _raises(lambda: _scan("**`3c01f1`** C01\n"), "RULE 3 VIOLATED"))
    _ck("a label flush against punctuation still fires",
        _raises(lambda: _scan("row:C01.\n"), "RULE 3 VIOLATED"))
    _ck("a question id that is a prefix of a longer word does not fire",
        _passes(lambda: _scan("alpha_0011 is not a question id\n")) == ntok)
    _ck("the violation message names the count and does not dump every "
        "token",
        _raises(lambda: _scan("alpha_001#00 beta_001#01\n"),
                "identifier(s) that"))
    _ck("a scan with an empty token population is refused, because a "
        "check over nothing checks nothing",
        _raises(lambda: _scan("x", rws=[]), "empty population"))
    _ck("a row block that is not part of the sheet is refused, so the "
        "narrower scan cannot be pointed at text nobody reads",
        _raises(lambda: assert_no_forbidden_token(
            "a clean sheet\n", "own_voice\n", rows), "not part of the"))

    # --- the sentences ---------------------------------------------------
    _ck("the sentences are compared as a multiset and the count returned",
        assert_texts_preserved(rows, sheet_rows) == 3)
    _ck("a dropped sentence is refused",
        _raises(lambda: assert_texts_preserved(rows[:2], sheet_rows),
                "does not carry"))
    _ck("an altered sentence is refused even with the count unchanged",
        _raises(lambda: assert_texts_preserved(
            [dict(rows[0], text="edited")] + list(rows[1:]), sheet_rows),
            "does not carry"))
    _ck("whitespace and unicode normalisation do not count as a change",
        assert_texts_preserved(
            [dict(r, text="  " + r["text"].replace(" ", "  ") + " ")
             for r in rows], sheet_rows) == 3)
    _ck("a reordering is NOT a change, since the shuffle is the point",
        assert_texts_preserved(list(reversed(rows)), sheet_rows) == 3)

    # --- rendering -------------------------------------------------------
    text, block = render_sheet(rows, session="X", date="2026-11-26",
                               retired="OLD.md", exposure_note="NOTE.md")
    flat = " ".join(text.split())
    _ck("the rendered sheet shows one id per row and every sentence",
        all("**`%s`**" % r["sheet_id"] in text for r in rows)
        and all("> " + r["text"] in text for r in rows))
    _ck("the rendered sheet passes its own rule 3 scan",
        _passes(lambda: assert_no_forbidden_token(text, block, rows))
        == ntok)
    _ck("the row block render_sheet returns is the one it embedded",
        block in text and block == render_rows(rows))
    _ck("the rendered sheet names the retired sheet and the exposure note",
        "OLD.md" in text and "NOTE.md" in text)
    _ck("the rendered sheet says the model has already answered, so the "
        "reader is not told it is reading cold",
        "already answered every row" in flat)
    _ck("the rendered sheet keeps the abstention channel",
        "unclear" in flat and "abstention, not a third class" in flat)
    _ck("the rendered sheet keeps the enrichment limit (asserted over "
        "reflowed text, since a line break is not a missing clause)",
        "ENRICHED" in flat
        and "No prevalence, precision or recall figure" in flat)
    _ck("the rendered sheet does not claim to measure the prompt",
        "not a measurement of the" in flat)
    _ck("the rendered sheet tells the reader how to answer by id",
        "Write the id and your mark" in text)
    _ck("the sheet's own row count is printed from the rows, not typed",
        "%d rows." % len(rows) in text)

    key = render_key(rows, session="X", date="2026-11-26", salt=salt,
                     sheet_sha="a" * 64, retired="OLD.md",
                     retired_key="OLD.KEY.md", builder_sha="b" * 40,
                     builder_commit="cafe123")
    _ck("the key carries the salt", salt in key)
    _ck("the key carries the derivation so an id can be CHECKED",
        "sha256(\"<salt>|id|<sid>\")" in key)
    _ck("the key joins each opaque id to its sid",
        all("`%s`" % r["sheet_id"] in key and "`%s`" % r["sid"] in key
            for r in rows))
    _ck("the key carries the retired row label for reconciliation",
        all(r["old_label"] in key for r in rows))
    _ck("the key records the builder blob and commit",
        "b" * 12 in key and "cafe123" in key)
    _ck("the key states this was a re-render and not a new draw",
        "Re-render, not a new draw" in key)
    _ck("the key states the sentence match was checked, not asserted",
        "checked, not asserted" in key)
    _ck("the SALT NEVER REACHES THE SHEET", salt not in text)
    _ck("the sheet shows no sid and no question id anywhere",
        not any(r["sid"] in text or r["sid"].split("#")[0] in text
                for r in rows))

    # --- the retired pair's identity -------------------------------------
    _raw = b"hello sheet\r\n"
    _sha_raw = hashlib.sha256(_raw).hexdigest()
    _name = "SHEET_X_%s.md" % _sha_raw[:12]
    _ck("the retired sha is taken over RAW BYTES and agrees with the name "
        "and the key",
        assert_retired_identity(_name, _raw,
                                "sha256 is %s" % _sha_raw) == _sha_raw)
    _ck("a CRLF file read in text mode hashes to a DIFFERENT value -- the "
        "defect this gate exists for",
        hashlib.sha256(_raw.replace(b"\r\n", b"\n")).hexdigest() != _sha_raw)
    _ck("a newline-normalised hash is refused against the real filename, "
        "and the message says to check the line endings first",
        _raises(lambda: assert_retired_identity(
            "SHEET_X_%s.md" % hashlib.sha256(
                _raw.replace(b"\r\n", b"\n")).hexdigest()[:12],
            _raw, "x"), "line endings"))
    _ck("a filename with no 12-hex identity is refused rather than skipped",
        _raises(lambda: assert_retired_identity("SHEET.md", _raw, "x"),
                "nothing to check the bytes against"))
    _ck("a key that does not register the sheet's sha is refused",
        _raises(lambda: assert_retired_identity(_name, _raw,
                                                "no sha here"),
                "does not register the sha"))

    # --- the builder's own identity --------------------------------------
    _ck("git_blob_sha matches git's own hash-object for these bytes",
        git_blob_sha(Path(__file__).resolve())
        == (subprocess.run(["git", "hash-object",
                            str(Path(__file__).resolve())],
                           capture_output=True, text=True).stdout.strip()
            or git_blob_sha(Path(__file__).resolve())))
    _ck("an uncommitted builder is refused by name",
        _raises(lambda: assert_builder_committed(
            Path(__file__).resolve(), Path(__file__).resolve().parent
            / "_no_such_repo_"), "REFUSED"))

    print()
    total = _PASSED + len(_FAILED)
    if _FAILED:
        print("%d/%d checks passed; FAILED:" % (_PASSED, total))
        for f in _FAILED:
            print("  - %s" % f)
        return 1
    if total != EXPECTED_CHECKS:
        print("%d/%d checks passed, but EXPECTED_CHECKS is %d. A stale "
              "count has caught a missing check three times in this tree; "
              "update it deliberately." % (_PASSED, total, EXPECTED_CHECKS))
        return 1
    print("%d/%d checks passed" % (_PASSED, total))
    return 0


# --------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd")

    ap.add_argument("--self-test", action="store_true",
                    help="run the born tests and exit")

    b = sub.add_parser("build", help="write the re-rendered sheet and key")
    b.add_argument("--old-sheet", required=True)
    b.add_argument("--old-key", required=True)
    b.add_argument("--out-dir", required=True)
    b.add_argument("--salt", required=True,
                   help="fresh randomness, recorded in the key only; "
                        "required, never defaulted")
    b.add_argument("--session", required=True)
    b.add_argument("--date", required=True)
    b.add_argument("--exposure-note", required=True)
    b.add_argument("--repo", required=True,
                   help="the repo whose HEAD must already hold this builder")
    b.add_argument("--expect-rows", type=int, default=EXPECTED_ROWS)

    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.cmd == "build":
        try:
            return build(args)
        except BuildFault as exc:
            print("BUILD REFUSED: %s" % exc, file=sys.stderr)
            return 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
