"""Mark the context sentences that are Scripture, by content, not by position.

A passage's sentences come from ingest (`pipeline/scripts/ingest.py`,
`process_sentences`). Sentence S00 is the verse heading only when the passage starts
with Gill's lemma line ("Ver. 11. I indeed baptize you with water, &c.") and ingest
did not cut it away. Ingest cuts the text up to the first `]`, which can be the `]`
of a footnote mark `[^N]`, so S00 can also be Gill's own prose, part of a lemma, or a
lemma with Gill's words after it. Inner lemmas, where Gill quotes the next clause,
sit at S01 or later. A rule keyed on position is wrong in both directions.

So a sentence is marked Scripture when its text, with Gill's lemma notation removed
and spelling folded, is contained in the KJV text of the chunk's own verse. This is
code plus an assertion (`backend/test_scripture_marks.py`), not a model's judgment.

Removed from the sentence before the comparison:
  - a leading byte-order mark and a leading "Ver. N." (also "Ver.N." and
    "Ver. 28-34."), the shapes counted in the volume 1 text;
  - footnote marks `[^N]`;
  - "&c." anywhere. (The italic marks and the lemma's closing `]` go in the fold.)
Removed from the KJV text: everything from the first " + ", where the lookup appends
the translators' margin notes ("+ 1.4 the light from…: Heb. …").
Folded on both sides: case; the ligature and long-s letters (written here as code
points, never typed); every character that is not a letter or digit becomes a space;
runs of spaces collapse. Containment is on word boundaries.

The population this decides over is the sentences of one retrieved chunk, compared
with the KJV text of that chunk's own verse_ref. A sentence of fewer than MIN_WORDS
words after stripping is never marked. MIN_WORDS is not measured: it is set so that
a two-word phrase of Gill's that happens to occur in the verse is not taken for the
verse. A sentence that mixes Scripture with Gill's words is not contained, so it is
not marked and is treated as Gill's, exactly as before this module existed.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable, Mapping, Optional, Set

MIN_WORDS = 3

# "Ver. 11. ", "Ver.14. ", "Ver. 28-34. ", optionally after a BOM or stray marks.
_VER_PREFIX_RE = re.compile(r"^[\W_]*ver\.?\s*\d+(?:\s*[-–]\s*\d+)?\s*\.?\s*", re.IGNORECASE)
_MARK_LABEL = r"(?:\d+|[a-ik-uw-z])"  # digits, or one letter of the printer's 24 (no j, v)
_FOOTNOTE_MARK_RE = re.compile(r"\[\^" + _MARK_LABEL + r"\]")
_ETC_RE = re.compile(r"&\s*c\b\.?", re.IGNORECASE)
_MARGIN_RE = re.compile(r"\s\+\s")
_NON_ALNUM_RE = re.compile(r"[^0-9a-z]+")

# Ligatures and long s, as code points. Lower-cased before this table is applied.
_LETTER_FOLD = {
    "æ": "ae",  # ligature a-e
    "œ": "oe",  # ligature o-e
    "ſ": "s",   # long s
}


def fold(text: str) -> str:
    """Case, ligatures, long s, accents and punctuation folded; single spaces."""
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(_LETTER_FOLD.get(ch, ch) for ch in t if not unicodedata.combining(ch))
    return _NON_ALNUM_RE.sub(" ", t).strip()


def sentence_body(text: str) -> str:
    """The sentence with Gill's lemma notation removed (before folding)."""
    t = (text or "").lstrip("﻿").strip()
    t = _FOOTNOTE_MARK_RE.sub(" ", t)
    t = _VER_PREFIX_RE.sub("", t, count=1)
    # The italic marks and the lemma's closing `]` need no step of their own:
    # fold() turns every mark that is not a letter or digit into a space.
    return _ETC_RE.sub(" ", t)


def kjv_body(kjv_text: str) -> str:
    """The verse text without the margin notes the lookup appends after " + "."""
    return _MARGIN_RE.split(kjv_text or "", maxsplit=1)[0]


def is_scripture(sentence_text: str, kjv_text: Optional[str]) -> bool:
    """True when the sentence is the verse's own words (see the module doc)."""
    if not kjv_text:
        return False
    body = fold(sentence_body(sentence_text))
    if len(body.split()) < MIN_WORDS:
        return False
    verse = fold(kjv_body(kjv_text))
    if not verse:
        return False
    return f" {body} " in f" {verse} "


def scripture_sids(context_chunks: Iterable[dict], kjv_lookup: Mapping[str, str]) -> Set[str]:
    """Bracketed sentence ids, "[SID]", of every marked sentence in the context."""
    out: Set[str] = set()
    for chunk in context_chunks or []:
        verse_ref = chunk.get("verse_ref", "") or ""
        try:
            kjv = kjv_lookup.get(verse_ref) if verse_ref else None
        except Exception:
            kjv = None
        if not kjv:
            continue
        for sent in chunk.get("sentence_data") or []:
            sid = sent.get("sentence_id")
            if sid and is_scripture(sent.get("text") or "", kjv):
                out.add(f"[{sid}]")
    return out


SCRIPTURE_LABEL = "(Scripture)"


def context_line(sentence_id: str, text: str, marked: bool) -> str:
    """One context line: "[SID] text", or "[SID] (Scripture) text" when marked."""
    if marked:
        return f"[{sentence_id}] {SCRIPTURE_LABEL} {text}"
    return f"[{sentence_id}] {text}"
