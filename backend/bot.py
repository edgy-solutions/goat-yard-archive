
import dspy
import re
import unicodedata
from typing import List, Dict, Optional, Tuple

# Define Signature
# Load KJV Data (Global Cache)
import json
import os
# Import shared KJV Index from bible_api (which handles MinIO fallback)
try:
    from .bible_api import BIBLE_MAP as KJV_DATA
except ImportError:
    # Fallback/Safeguard during testing or if circle import issues
    KJV_DATA = {}
    print("Warning: Could not import BIBLE_MAP from bible_api")

# ADR-0009 structured answer path (behind GILL_STRUCTURED_ANSWER). Imported both ways
# for the same reason as bible_api above: this module is run as a package from the API
# and flat from scripts and tests.
try:
    from . import structured_answer
except ImportError:
    import structured_answer  # type: ignore

# Ruling 20261220r: every model call in the answer stage ends by the search's
# deadline, so none is left running after the page has given up.
try:
    from . import answer_deadline
except ImportError:
    import answer_deadline  # type: ignore

# Scripture sentences in the context are marked by matching the KJV text of their
# own verse, not by position (ruling 20261221h item 2; backend/scripture_marks.py).
try:
    from . import scripture_marks
except ImportError:
    import scripture_marks  # type: ignore


# ---------------------------------------------------------------------------
# Verbatim quote verification (see ADR-0006).
#
# Verbatim mode (ADR-0006 companion to the GillSignature contract) promises
# the user that anything inside double-quotes in the answer appears verbatim
# in Gill's source. These helpers check that promise post-generation. The
# model has a tendency — even when instructed otherwise — to silently
# modernize spelling, drop archaic markers, or stitch fragments together;
# without verification, those slips produce fake-Gill in disguise.
# ---------------------------------------------------------------------------

# Matches `"quoted text" ...up to 80 chars... [SENTENCE_ID]`.
#
# The GillSignature contract asks the model to place the Sentence ID
# immediately after the closing quote, but the model legitimately writes
# things like `"verbatim phrase" explanatory framing [SID]` and we don't
# want the verifier to lose the pair because of a few words of narration.
#
# The intervening gap excludes:
#   - quote chars (`"` / `“` / `”`) — to avoid pairing across two quotes
#   - newlines — quote-cite pairs shouldn't span paragraph breaks
#   - `[` and `]` — so we can't accidentally jump over an unrelated bracket
#     (e.g. `[work]`-style clarifications or another sentence ID earlier
#     in the line) and pair with a citation further down the answer
#
# If we ever see the model attaching real Gill quotes to citations *more
# than 80 chars away*, we'd revisit the limit. For now this catches the
# legitimate-quote-with-inline-explanation pattern without inviting
# silent mis-pairing.
#
# The closing delimiter is a RUN of quote marks, not a single one. Gill's prose is
# full of nested quotation -- he quotes the Targum, Jarchi, the Jews -- so a span
# quoted far enough ends with the SOURCE's closing mark immediately followed by
# the answer's own: `... in the dust, &c.""  [SID]`. With a single-mark closer the
# first mark closed the quote and the second landed in the intervening gap, which
# excludes quote chars, so the pair failed to match and the citation read as BARE.
# That produced a false `no_gill_quote_for_citation` -- the MORE faithful answer,
# the one that quoted far enough to reach the nesting, scored worse. Measured: 9
# instances across 108 recorded eval answers, all 9 of this exact shape (a run of
# two marks one space before the SID), and they account for a large part of the
# ADR-0009 off/on pass-rate gap. docs/audits/FLIP_PROPOSAL_adr0009_laneA_20261004.md
#
# This cannot mis-pair ACROSS two separate quotes, and that is a property of the
# CAPTURE GROUP rather than of the closer: group 1 is `[^"ANY-MARK]+`, which cannot
# contain a quote mark at all, so `"A" and "B" [SID]` can only ever capture `B`.
# Widening the closer does not widen the capture.
#
# NOT handled, deliberately, because no instance of it was measured: a nested
# quotation in the MIDDLE of the span. There the capture stops at the inner mark
# and the pair still forms on the tail fragment, so the citation is not lost --
# the quote is just shorter than the model wrote it.
#
# F22: the citation may also be a comma-separated GROUP of labels, each with an optional
# range suffix ("[A_S01, B_S02]", "[A_S01-S03]"), the shapes the page and evals/run_eval.py
# already read as citations. group(2) is then the text between the brackets; read it with
# expand_cite_labels(). For one plain label it is that label, as before.
#
# The prefix is mixed case ("[NUMBERS_10_End_S01]" is a stored chapter-end spelling); "_S" is upper case.
# Optional white space just inside the brackets is allowed ("[ A_S01 ]") and is not part of group(2).
_CITE_LABEL = r'[A-Za-z0-9_]+_S\d+(?:-S?\d+)?'
QUOTE_WITH_CITE_RE = re.compile(
    r'["“”]([^"“”]+)["“”]+[^"“”\n\[\]]{0,80}\[\s*(' + _CITE_LABEL + r'(?:\s*,\s*' + _CITE_LABEL + r')*)\s*\]'
)

# One range may name at most this many labels; a larger one is read as unreadable.
MAX_CITE_RANGE = 50
# At most 9 digits per number, so int() below cannot meet a huge number; more digits do not match (unreadable).
_CITE_LABEL_PARSE_RE = re.compile(r'^([A-Za-z0-9_]+)_S(\d{1,9})(?:-S?(\d{1,9}))?$')


def expand_cite_labels(content: str) -> Optional[List[str]]:
    """The labels named between one pair of brackets, ranges expanded; None if unreadable.

    "A_S01" -> ["A_S01"]; "A_S01, B_S02" -> ["A_S01", "B_S02"]; "A_S02-S04" (or "A_S02-04") ->
    ["A_S02", "A_S03", "A_S04"] (same book prefix, ascending, as evals/run_eval.py _expand_range,
    at least two digits). A reversed range, one of more than MAX_CITE_RANGE labels, a number of more
    than 9 digits, a malformed label, or an empty part gives None; it never raises. The prefix may be
    mixed case ("NUMBERS_10_End_S01" is a label, checked by exact spelling like any other). A plain
    label comes back exactly as written.
    """
    labels: List[str] = []
    for part in (content or "").split(","):
        m = _CITE_LABEL_PARSE_RE.match(part.strip())
        if not m:
            return None
        prefix, first, last = m.group(1), m.group(2), m.group(3)
        if last is None:
            labels.append(f"{prefix}_S{first}")
            continue
        try:
            lo, hi = int(first), int(last)
        except ValueError:
            return None
        if hi < lo or hi - lo + 1 > MAX_CITE_RANGE:
            return None
        width = max(2, len(first))
        labels.extend(f"{prefix}_S{i:0{width}d}" for i in range(lo, hi + 1))
    return labels

# Tokens we strip during normalization.
_ITALICS_RE = re.compile(r"\*([^*]+)\*")
_FOOTNOTE_REF_RE = re.compile(r"\[\^[A-Za-z0-9_]+\]")
_WHITESPACE_RE = re.compile(r"\s+")
# Rebuilt Gill text also carries caret marks: `^t^` (a letter) and `^1^` (a digit).
# The frontend renders only `[^digits]`, so a caret mark must never reach the visitor.
# Only the forms the rebuilt text holds: ONE lowercase letter or ONE digit (Lane A3 vol.1 v13: 1,077 and 58,
# nothing else). A wider class would let a word the model adds in carets ("^not^") be ignored by the match.
_CARET_MARK_RE = re.compile(r"\^(?:[a-z]|[0-9])\^")
# Anything that isn't a Unicode letter or digit is treated as a word boundary.
# Hyphens, punctuation, curly quotes, brackets, etc. all collapse to spaces so
# that "scape-goat" and "scapegoat" normalize the same way, and ":" vs ";" vs ","
# stop being a verification failure.
_NON_WORD_RE = re.compile(r"[^\w\s]", re.UNICODE)
# R2: the apostrophes treated as one inside a word: ASCII apostrophe, right single quotation mark (U+2019),
# modifier letter apostrophe (U+02BC). Written with chr() so no non-ASCII byte is in this file.
_APOSTROPHES = frozenset((chr(0x27), chr(0x2019), chr(0x2BC)))


def _punctuation_to_space(text: str) -> str:
    """Replace what _NON_WORD_RE matches with a space, except a combining mark attached to a letter.

    F11: _NON_WORD_RE alone turns combining marks (Unicode category M: Hebrew points and cantillation, Greek
    accents in decomposed text) into spaces, so a quote whose points differ from Gill's verified with no repair.
    A mark is kept when the character before it was a kept letter, digit or mark. A mark after a space or
    punctuation is dropped like punctuation. Every other character is treated exactly as _NON_WORD_RE treats it.
    R2: an apostrophe (_APOSTROPHES) between a kept letter, digit or mark and an alphanumeric is kept as one
    ASCII apostrophe, so "king's" is one word and "s" alone is not a word of it. Any other apostrophe is a space.
    """
    out = []
    attached = False
    for i, ch in enumerate(text):
        if ch in _APOSTROPHES and attached and i + 1 < len(text) and text[i + 1].isalnum():
            # Checked first because U+02BC is a letter (isalnum) and would otherwise be kept as itself.
            out.append(chr(0x27))
        elif ch.isalnum() or ch == "_":
            out.append(ch)
            attached = True
        elif ch.isspace():
            out.append(ch)
            attached = False
        elif unicodedata.category(ch).startswith("M"):
            out.append(ch if attached else " ")
        else:
            out.append(" ")
            attached = False
    return "".join(out)


# U+00E6 ae ligature -> "ae"; U+0153 oe ligature -> "oe"; U+017F long s -> "s" (matches scripture_marks._LETTER_FOLD).
_QUOTE_LETTER_FOLD = {chr(0xE6): "ae", chr(0x153): "oe", chr(0x17F): "s"}
_QUOTE_LETTER_FOLD_TABLE = str.maketrans(_QUOTE_LETTER_FOLD)


def _normalize_for_quote_match(text: str) -> str:
    """Make the quoted text and the source text comparable.

    The goal is to verify that the model isn't paraphrasing while putting
    quote marks around its paraphrase. Differences that are NOT paraphrase —
    punctuation, hyphenation, italics, footnote refs, curly vs straight
    quotes — should not cause verification failures.

    Normalization steps:
    - Strip markdown italics markers (`*x*` -> `x`) and underscores.
    - Strip `[^N]` footnote refs entirely.
    - Strip caret marks (`^t^`, `^1^`: one lowercase letter or one digit between two carets).
    - Lowercase (Gill's capitalization is meaningful for display, not for
      identifying which sentence the model is quoting from).
    - Replace ALL punctuation (and hyphens) with whitespace. This deliberately
      collapses `:`/`;`/`,`, `scape-goat`/`scapegoat`, and any KJV vs Gill
      punctuation variations. The model regularly switches between these
      without changing the words; word content is what we verify.
    - Fold the ae and oe ligatures and long s to "ae", "oe" and "s" (after
      lowercasing, so the capitals fold too); no other letter is changed.
    - Keep combining marks attached to a letter (F11): Hebrew points and
      Greek accents are part of the word. Both sides are compared in NFD, so
      a precomposed and a decomposed spelling of the same text still match.
    - Keep an apostrophe inside a word (R2), as ASCII: "king's" is one word and
      "s" is not a word of it. A word-edge apostrophe is still a space.
    - Collapse whitespace runs to a single space and strip leading/trailing
      whitespace.
    """
    if not text:
        return ""
    s = text
    s = _ITALICS_RE.sub(r"\1", s)
    s = s.replace("_", " ")
    s = _FOOTNOTE_REF_RE.sub("", s)
    s = _CARET_MARK_RE.sub("", s)
    s = s.lower()
    s = s.translate(_QUOTE_LETTER_FOLD_TABLE)
    s = unicodedata.normalize("NFD", s)
    s = _punctuation_to_space(s)
    s = _WHITESPACE_RE.sub(" ", s).strip()
    return s


def _write_back_labels(answer: str, rewrites: Dict[str, str]) -> str:
    """Replace each label in `rewrites` by its target spelling, as a whole label.

    `rewrites` maps one label to another, both in brackets, e.g.
    "[NUMBERS_10_End_S01]" -> "[NUMBERS_10_END_S01]". The bare label is replaced
    wherever it stands as a whole label, alone in brackets or inside a group such
    as "[A_S01, NUMBERS_10_END_S01]"; a longer label that merely contains it is
    left alone. The match is case-sensitive. Nothing else in the text changes.
    """
    for cited, stored in rewrites.items():
        bare_cited, bare_stored = cited.strip().strip("[]"), stored.strip().strip("[]")
        answer = re.sub(r"(?<![A-Za-z0-9_])" + re.escape(bare_cited) + r"(?![A-Za-z0-9_])",
                        lambda _m: bare_stored, answer)
    return answer


def _build_chunks_by_sid(context_chunks: List[dict]) -> Dict[str, Dict[str, object]]:
    """Build {sentence_id_in_brackets: {"gill": ..., "kjv": ..., "scripture": bool}}.

    Sources are kept separate so verification can track quote provenance:

    - "gill": all sentence_data texts in the chunk, concatenated. This is the
      portion that's authored by Gill (his commentary on the verse).
    - "kjv": the KJV scripture text for the chunk's verse_ref, if any.

    Why separated:
    The faithfulness contract is "every Gill citation needs at least one
    verbatim Gill quote attached." KJV quotes inside quotation marks are
    welcome on their own merits, but they don't substitute for actually
    quoting Gill when his sentence ID is cited. By tracking which source a
    matched quote came from, we can fail an answer that only attaches KJV
    quotes (or no quotes at all) to a Gill citation — Gill ends up
    summarized rather than quoted, which is what the verifier is for.

    Why the chunk's full Gill text (not just one sentence):
    The model legitimately stitches quotes across consecutive sentences of
    the same chunk, so per-sentence verification produces false positives.

    Scripture sentences (scripture_marks.is_scripture: the sentence is the
    verse's own words, decided by content) are Gill's lemma, not Gill's
    commentary. Their text goes to the "kjv" side, so quoting them verifies
    as verbatim but never counts as quoting Gill, whichever SID it is
    attached to. "scripture" is True on the SID of each such sentence.
    """
    out: Dict[str, Dict[str, object]] = {}
    for chunk in context_chunks:
        verse_ref = chunk.get("verse_ref", "")
        kjv = ""
        try:
            scripture = KJV_DATA.get(verse_ref) if verse_ref else None
            if scripture:
                kjv = scripture
        except Exception:
            pass

        gill_parts: List[str] = []
        scripture_parts: List[str] = []
        sentence_ids: List[str] = []
        marked_sids: set = set()
        for sent in (chunk.get("sentence_data") or []):
            sid = sent.get("sentence_id")
            text = sent.get("text") or ""
            marked = bool(text) and scripture_marks.is_scripture(text, kjv)
            if sid:
                sentence_ids.append(f"[{sid}]")
                if marked:
                    marked_sids.add(f"[{sid}]")
            if text:
                (scripture_parts if marked else gill_parts).append(text)
        # Fallback to the chunk's combined `content` if sentence_data is missing.
        if not sentence_ids and chunk.get("content"):
            gill_parts.append(chunk["content"])
        gill = " ".join(gill_parts)
        kjv_side = " \n ".join([kjv] + scripture_parts).strip() if scripture_parts else kjv

        for sid_bracketed in sentence_ids:
            out[sid_bracketed] = {
                "gill": gill,
                "kjv": kjv_side,
                "scripture": sid_bracketed in marked_sids,
            }
    return out


# Permissive sid extractor used post-verification to find all Gill citations
# in the answer text — including those NOT attached to a quote — so we can
# enforce "every cited SID has at least one Gill quote attached."
#
# F22: this is the shape the page treats as a citation (frontend answerFootnotes.ts CITATION_PART): any
# bracket of letters, digits, "_", ",", " " and "-". group(1) is the text between the brackets; only
# those containing "_S<digit>" are citations here (_CITE_SIGN_RE), and expand_cite_labels() reads them.
_ANY_CITE_RE = re.compile(r'\[([A-Za-z0-9_, -]+)\]')
_CITE_SIGN_RE = re.compile(r'_S\d')

# A bracketed label (or a comma group of them) in an answer. It must stay equal to main.py's
# _SID_IN_ANSWER_RE, because main.py counts an answer with such a label as NOT a refusal and so
# can show it verified.
_INLINE_SID_LABEL = r'[A-Za-z0-9_]+_S\d+(?:-S?\d+)?'
_INLINE_CITE_RE = re.compile(
    r'\[\s*(' + _INLINE_SID_LABEL + r'(?:\s*,\s*' + _INLINE_SID_LABEL + r')*)\s*\]')


_ELLIPSIS_RE = re.compile(r"\.{3,}|…")
_BRACKETED_RE = re.compile(r"\[[^\]]*\]")
_PARENTHESIZED_RE = re.compile(r"\([^)]*\)")


def _try_repair_quote_difflib(quote_raw: str, source_text: str, min_coverage: float = 0.5) -> Optional[str]:
    """Fast deterministic quote repair using difflib's longest-common-subsequence.

    Returns the verbatim source span the model was paraphrasing, if confidence is
    high enough. None if the alignment isn't clear and we should leave the case
    for the LLM fallback (or `verified=False`).

    Algorithm:
    1. Find matching blocks between quote and source via SequenceMatcher.
    2. Filter out trivially-short matches (< 8 chars).
    3. If matched characters cover >= `min_coverage` of the quote, take the
       source span from the start of the first matching block to the end of
       the last — this captures "what the model was paraphrasing", verbatim.
    4. Sanity-check length: between 30% and 250% of the original quote length.
    """
    if not quote_raw or not source_text:
        return None
    from difflib import SequenceMatcher

    source_lower = source_text.lower()
    quote_lower = quote_raw.lower()

    # Compare against source (a) and quote (b) so matching-block .a indices are
    # source positions — we'll splice from the raw source for verbatim output.
    matcher = SequenceMatcher(None, source_lower, quote_lower, autojunk=False)
    blocks = [b for b in matcher.get_matching_blocks() if b.size >= 8]
    if not blocks:
        return None

    matched_chars = sum(b.size for b in blocks)
    if matched_chars / len(quote_lower) < min_coverage:
        return None

    blocks.sort(key=lambda b: b.a)
    source_start = blocks[0].a
    source_end = blocks[-1].a + blocks[-1].size
    repaired = source_text[source_start:source_end]

    # Length sanity: don't claim a repair that's wildly off from the model's
    # intended span.
    if not (0.3 * len(quote_raw) <= len(repaired) <= 2.5 * len(quote_raw)):
        return None

    # Defensive: extracted-from-source so this should always pass; included
    # because boundary-case bugs would otherwise silently substitute hallucination.
    if repaired not in source_text:
        return None

    return repaired


REPAIR_MIN_WORD_COVERAGE = 0.8  # first value, taken without Chris, read-through 18 F2, no census


def _repair_keeps_quote(quote_raw: str, repaired: str) -> bool:
    """True only if the repaired span still carries the quote's words.

    A repair that cuts the quote short would be shown in quote marks with the
    Verified Source badge. Share of the quote's words found in the repaired
    words (multiset: each repaired word is used once) must reach
    REPAIR_MIN_WORD_COVERAGE. Empty quote or empty repair is False.

    Bracketed and parenthesized insertions ("[Saul]", "(the king)") are not
    the quoted author's words, and _quote_in_source strips them too, so they
    are left out of the quote's words here. A quote that is nothing but an
    insertion has no words and is False.
    """
    from collections import Counter

    stripped = _PARENTHESIZED_RE.sub("", _BRACKETED_RE.sub("", quote_raw or ""))
    q_words = _normalize_for_quote_match(stripped).split()
    r_words = _normalize_for_quote_match(repaired or "").split()
    if not q_words or not r_words:
        return False
    available = Counter(r_words)
    found = 0
    for w in q_words:
        if available[w] > 0:
            available[w] -= 1
            found += 1
    return found / len(q_words) >= REPAIR_MIN_WORD_COVERAGE


def _try_repair_quote_llm(quote_raw: str, source_text: str) -> Optional[str]:
    """LLM fallback for ambiguous quote repairs that difflib couldn't resolve.

    Calls BAML's RepairQuote on the LocalRouter (fast local model). Verifies the
    LLM's proposed repair is actually a substring of the source before accepting
    — if the LLM hallucinated, we discard. Returns the verbatim source substring
    or None.
    """
    try:
        # Local import to avoid circular import at module load. The async
        # client, so the call can be cancelled at the search's deadline; an
        # AnswerDeadlineExceeded lands in the except below like any failure.
        from baml_client.async_client import b
        result = answer_deadline.run_bounded(
            lambda: b.RepairQuote(model_quote=quote_raw, source_text=source_text),
            "RepairQuote (LocalRouter)")
        repaired = result.repaired_quote
        if not repaired:
            return None
        # Defensive: the LLM might hallucinate; require the proposed repair to
        # actually be present in the source text.
        if repaired not in source_text:
            return None
        return repaired
    except Exception as e:
        print(f"DEBUG: BAML RepairQuote failed: {e}")
        return None


_ANY_QUOTE_RE = re.compile(r'["“”]([^"“”]+)["“”]')


def _blank_cited_quotes(answer: str) -> str:
    """The answer with every span QUOTE_WITH_CITE_RE matches replaced by spaces (same length)."""
    text = answer or ""
    blanked = list(text)
    for m in QUOTE_WITH_CITE_RE.finditer(text):
        for i in range(m.start(), m.end()):
            blanked[i] = " "
    return "".join(blanked)


def _uncited_quotes(answer: str) -> List[str]:
    """Quoted spans of the answer that QUOTE_WITH_CITE_RE did not pair with a [SID].

    The spans the pairing regex matches are blanked (same length) first, so a cited quote is
    never also reported here. Returns the quoted texts in order, single-word ones included;
    the caller decides which are exempt.
    """
    return [m.group(1) for m in _ANY_QUOTE_RE.finditer(_blank_cited_quotes(answer))]


def _repair_quotes_in_answer(
    answer: str, chunks_by_sid: Dict[str, Dict[str, str]],
    scripture_quote_sids: "frozenset[str]" = frozenset(),
    question: str = "",
) -> Tuple[str, List[dict], List[dict]]:
    """Hybrid quote repair + provenance-aware verification.

    Per quote match `"text" [SID]`:
      1. Try to match against Gill commentary (sources["gill"]) — if it lands,
         the SID has been "satisfied" by a Gill quote.
      2. Else try to match against KJV (sources["kjv"]) — the quote is valid
         (KJV is welcome) but doesn't satisfy the SID's Gill-quote obligation.
      3. Else try difflib/LLM repair against the combined source; if the
         repaired span lands in Gill text, that satisfies the SID.
      4. Else: quote_not_verbatim failure.
      5. A quoted span with no [SID] of its own (see _uncited_quotes) must still be verbatim in
         the Gill or KJV text of some chunk in context; if not, an uncited_quote failure
         (sentence_id ""). It is never repaired and the answer text is not changed.
         Exempt: a single-word quote, and a quote verbatim in `question` (the visitor's own
         words echoed back). RISK of the question exemption: a false quote the visitor typed,
         echoed by the model without a [SID], passes this pass. It still carries no citation,
         so it cannot count as Gill.
         Known limit: a real verse from outside the chunks in context fails here too.
      6. An odd number of double-quote marks (straight, U+201C, U+201D) left in the answer once
         the cited quotes are blanked means the marks cannot be paired: one unbalanced_quote
         failure (quote "", sentence_id ""), so the badge shows unverified. Counted outside the
         cited quotes because QUOTE_WITH_CITE_RE accepts a doubled close ("..."" [SID]) on purpose.

    After all quote/cite pairs are processed, scan the answer for any [SID]
    references (with or without an attached quote) and check: every cited
    Gill SID must have at least one Gill-side quote attached. If not, emit
    a no_gill_quote_for_citation failure — Gill was summarized, not quoted.

    A cited SID marked Scripture (sources["scripture"]) is the verse, not a
    Gill citation: it carries no Gill-quote obligation, as a scripture_quote
    in the structured renderer never enters the citation list. But an answer
    whose every cited SID is Scripture has quoted no Gill at all, and emits
    scripture_only_answer.

    `scripture_quote_sids` (structured path only) are the SIDs the renderer
    printed beside a typed scripture_quote phrase. Such a phrase never claims
    a Gill citation, so its SID carries no Gill-quote obligation, provided
    every quote attached to it verified verbatim with no repair; a repaired or
    failed quote earns no exemption. Default empty: other callers unchanged.

    Returns (repaired_answer, repairs, failures).
    """
    repairs: List[dict] = []
    failures: List[dict] = []
    sids_with_gill_quote: set[str] = set()
    sids_with_quote: set[str] = set()
    sids_quote_tainted: set[str] = set()  # a quote on it was repaired or failed

    unreadable_seen: set[str] = set()

    def _note_unreadable(content: str, quote: str = "") -> None:
        # F22 fail-safe: a bracket the page shows as a citation that this code cannot fully read
        # (reversed or oversized range, huge number, malformed) must not pass as verified. Once per bracket text.
        if content in unreadable_seen:
            return
        unreadable_seen.add(content)
        failures.append({
            "quote": quote[:120],
            "sentence_id": content.strip(),
            "reason": "unreadable_citation",
        })

    def _replace(match: "re.Match[str]") -> str:
        quote_raw = match.group(1)
        # F22: the citation may be a group or a range. A quote is checked against every label it
        # cites, in order; one label behaves exactly as before.
        labels = expand_cite_labels(match.group(2))
        if labels is None:
            _note_unreadable(match.group(2), quote_raw)
            return match.group(0)
        in_context: List[str] = []
        for sid in dict.fromkeys(f"[{label}]" for label in labels):
            sids_with_quote.add(sid)
            if chunks_by_sid.get(sid) is None:
                failures.append({
                    "quote": quote_raw[:120],
                    "sentence_id": sid,
                    "reason": "cited_sid_not_in_context",
                })
            else:
                in_context.append(sid)
        if not in_context:
            return match.group(0)

        # 1) Direct Gill match in the Gill text of any label — satisfies the group's obligation
        # (the quote is attached to every label of the group), leave text alone.
        for sid in in_context:
            if _quote_in_source(quote_raw, _normalize_for_quote_match(chunks_by_sid[sid].get("gill", ""))):
                if _earns_gill_credit(quote_raw):
                    sids_with_gill_quote.update(in_context)
                return match.group(0)

        # 2) Direct KJV match — valid quote, doesn't satisfy Gill obligation.
        for sid in in_context:
            kjv_norm = _normalize_for_quote_match(chunks_by_sid[sid].get("kjv", ""))
            if kjv_norm and _quote_in_source(quote_raw, kjv_norm):
                return match.group(0)

        # F7: the quote is repaired or fails from here on, so no label it cites earns the scripture_quote waiver.
        sids_quote_tainted.update(in_context)

        # 3) Repair against the combined source, label by label in order. Track which half the
        # repaired span actually came from so we know whether to credit it
        # toward the SID's Gill-quote obligation.
        tried: set[str] = set()
        for sid in in_context:
            gill_src = chunks_by_sid[sid].get("gill", "")
            kjv_src = chunks_by_sid[sid].get("kjv", "")
            combined = (gill_src + " \n " + kjv_src).strip()
            if combined in tried:
                continue
            tried.add(combined)
            repaired = _try_repair_quote_difflib(quote_raw, combined)
            if repaired and not _repair_keeps_quote(quote_raw, repaired):
                repaired = None
            repair_source = "difflib" if repaired else None
            if not repaired:
                repaired = _try_repair_quote_llm(quote_raw, combined)
                if repaired and not _repair_keeps_quote(quote_raw, repaired):
                    repaired = None
                repair_source = "llm" if repaired else None

            if repaired:
                # Flatten any internal whitespace runs (including newlines from
                # the source chunk text) to a single space. Without this, splicing
                # a repaired span containing a "\n" into the answer produces a
                # stray paragraph break — the frontend splits on "\n" and renders
                # each segment as its own div with margin-bottom, which displays
                # as an orphaned period after a blank line.
                repaired = _WHITESPACE_RE.sub(" ", repaired).strip()
                # Caret marks (`^1^`, `^t^`) are not rendered by the frontend; a repaired
                # span must not carry them. `[^N]` is kept on purpose (rendered as a note).
                repaired = _CARET_MARK_RE.sub("", repaired)
                repaired = _WHITESPACE_RE.sub(" ", repaired).strip()
                # Determine provenance of the repaired span. Substring check
                # against the gill source is enough — if the model was
                # paraphrasing a Gill phrase, the repair lands in gill_src; if it
                # was paraphrasing KJV, it lands in kjv_src. F4: the repaired span
                # must also sit on word boundaries of the normalized Gill text, or
                # a repair that starts or ends inside a word would earn credit.
                # The span was cleaned of caret marks above, so compare it with the source
                # cleaned the same way; against the raw source a span that held a mark would
                # never match and the quote would lose its Gill credit. (The normalizer
                # already removes caret marks, so the word-boundary check needs no change.)
                if (
                    repaired
                    and repaired in _CARET_MARK_RE.sub("", gill_src)
                    and _earns_gill_credit(repaired)
                    and _find_at_word_boundary(
                        _normalize_for_quote_match(repaired), _normalize_for_quote_match(gill_src)
                    ) >= 0
                ):
                    sids_with_gill_quote.update(in_context)
                repairs.append({
                    "quote": quote_raw[:120],
                    "repaired": repaired[:120],
                    "sentence_id": sid,
                    "source": repair_source,
                })
                return match.group(0).replace(quote_raw, repaired, 1)

        for sid in in_context:
            failures.append({
                "quote": quote_raw[:120],
                "sentence_id": sid,
                "reason": "quote_not_verbatim",
            })
        return match.group(0)

    repaired_answer = QUOTE_WITH_CITE_RE.sub(_replace, answer)

    # Uncited quotes: a quoted span with no [SID] within 80 characters was never checked above, so
    # invented words could ride under a true citation. Check each against every chunk in context.
    # Limit: a single-word quote (a scare-quoted term) is exempt, and single-quote marks ('...')
    # are not read as quotes at all. A quote verbatim in the visitor's question is exempt.
    norm_question = _normalize_for_quote_match(question) if question else ""
    for q in _uncited_quotes(answer):
        if not q.strip() or len(q.split()) < 2:
            continue
        if norm_question and _quote_in_source(q, norm_question):
            continue
        found = False
        for chunk in chunks_by_sid.values():
            for key in ("gill", "kjv"):
                src = chunk.get(key, "")
                if src and _quote_in_source(q, _normalize_for_quote_match(src)):
                    found = True
                    break
            if found:
                break
        if not found:
            failures.append({"quote": q[:120], "sentence_id": "", "reason": "uncited_quote"})

    # Marks that cannot be paired: an odd count of double-quote marks (straight, U+201C, U+201D)
    # outside the cited quotes.
    if sum(1 for ch in _blank_cited_quotes(answer) if ord(ch) in (0x22, 0x201C, 0x201D)) % 2:
        failures.append({"quote": "", "sentence_id": "", "reason": "unbalanced_quote"})

    # Faithfulness pass: every cited Gill SID needs at least one Gill quote.
    # Catches the failure mode where the model attaches only KJV quotes — or
    # nothing at all — to a Gill citation, summarizing Gill rather than
    # quoting him.
    # F22: every label of a group or range counts, and a bracket the page would show as a
    # citation but this code cannot fully read is a failure (unreadable_citation), not silence.
    cited_sids: set[str] = set()
    for m in _ANY_CITE_RE.finditer(answer or ""):
        if not _CITE_SIGN_RE.search(m.group(1)):
            continue
        labels = expand_cite_labels(m.group(1))
        if labels is None:
            _note_unreadable(m.group(1))
            continue
        cited_sids.update(f"[{label}]" for label in labels)
    in_context = [s for s in sorted(cited_sids) if s in chunks_by_sid]
    # Note: the scripture_only_answer test below counts a listed SID as Scripture even
    # when its quote is tainted (repaired or failed). That can only add a failure
    # (scripture_only_answer), never remove one: the per-SID loop still judges taint.
    def _scripture_quote_only(s: str) -> bool:
        return s in scripture_quote_sids and s not in sids_with_gill_quote

    if in_context and all(
        chunks_by_sid[s].get("scripture") or _scripture_quote_only(s) for s in in_context
    ):
        failures.append({
            "quote": "",
            "sentence_id": "",
            "reason": "scripture_only_answer",
        })
    for sid in sorted(cited_sids):
        if sid not in chunks_by_sid:
            # 'cited_sid_not_in_context' was already added above if a quote
            # was attached; bare citations to a non-existent SID we skip
            # because the upstream citation validator already rejects them.
            continue
        if sid in sids_with_gill_quote:
            continue
        if chunks_by_sid[sid].get("scripture"):
            # The verse, cited for the reader's navigation: no Gill obligation.
            continue
        if (_scripture_quote_only(sid) and sid in sids_with_quote
                and sid not in sids_quote_tainted):
            # A verbatim scripture_quote phrase: not a Gill citation (see docstring).
            continue
        failures.append({
            "quote": "",
            "sentence_id": sid,
            "reason": "no_gill_quote_for_citation",
        })

    return repaired_answer, repairs, failures


# A cited quote of fewer normalized words than this still counts as verbatim, but does not satisfy
# the SID's Gill-quote obligation. First value, taken without Chris, from read-through 18 F4;
# there is no census behind it.
MIN_WORDS_FOR_GILL_CREDIT = 2


def _earns_gill_credit(text: str) -> bool:
    """True when `text` has enough normalized words to satisfy the Gill-quote obligation."""
    return len(_normalize_for_quote_match(text).split()) >= MIN_WORDS_FOR_GILL_CREDIT


def _find_at_word_boundary(needle: str, haystack: str, start: int = 0) -> int:
    """Index of the first occurrence of `needle` in `haystack` at or after `start` that sits on
    word boundaries (previous char is a space or the start; next char is a space or the end), or -1.
    Scans every occurrence, not only the first. Both strings are normalized (single-spaced words).
    """
    if not needle:
        return -1
    idx = haystack.find(needle, start)
    while idx >= 0:
        end = idx + len(needle)
        if (idx == 0 or haystack[idx - 1] == " ") and (end == len(haystack) or haystack[end] == " "):
            return idx
        idx = haystack.find(needle, idx + 1)
    return -1


def _quote_in_source(quote_raw: str, normalized_source: str) -> bool:
    """Check if `quote_raw` is verbatim in `normalized_source` under several
    matching strategies: direct, ellipsis-split, and bracket-stripped.
    Every match must sit on word boundaries (a fragment inside a word does not verify).
    """
    def _check(q: str) -> bool:
        nq = _normalize_for_quote_match(q)
        return bool(nq) and _find_at_word_boundary(nq, normalized_source) >= 0

    # Strategy 1: direct match (handles the simple, clean case).
    if _check(quote_raw):
        return True

    # Strategy 2: ellipsis-split. The model uses "...text continues..." to
    # elide; require every segment to appear, in order, in the source.
    parts = [p for p in _ELLIPSIS_RE.split(quote_raw) if p.strip()]
    if len(parts) > 1:
        cursor = 0
        all_in_order = True
        for part in parts:
            nq = _normalize_for_quote_match(part)
            if not nq:
                continue
            idx = _find_at_word_boundary(nq, normalized_source, cursor)
            if idx < 0:
                all_in_order = False
                break
            cursor = idx + len(nq)
        if all_in_order:
            return True

    # Strategy 3: strip bracketed/parenthesized insertions (e.g. "[work]",
    # "(Christ and His righteousness)") and try again. Model uses these to
    # clarify referents but they aren't in Gill's text.
    stripped = _PARENTHESIZED_RE.sub("", _BRACKETED_RE.sub("", quote_raw)).strip()
    if stripped and stripped != quote_raw and _check(stripped):
        return True

    return False

# ---------------------------------------------------------------------------
# Zone-3 post-generation suppression (ADR-0008 Phase 1 Step 4).
#
# SHALLOW RUNTIME BACKSTOP — this function catches Gill-anchored assertive
# and negation forms only. It is DELIBERATELY narrow. Two known gaps are
# NOT patched by this scan; they are the semantic judge's territory
# (ADR-0008 Layer 3, Step 5):
#
#   1. Inference-form Zone 3: "these distinctions suggest Gill...",
#      "this shows Gill...", "the passages imply Gill..." — model's
#      systematizing inference from the quotes. Unbounded surface forms.
#      Regex enumeration would be the growing-allowlist treadmill this
#      project refuses to build (see ADR-0008 Notes / substrate hardening).
#
#   2. Pronoun-anchored Zone 3: "he maintains that...", "he holds the...",
#      "his teaching...". Real prose refers back to Gill with pronouns.
#      Adding (Gill|he) anchors would explode false positives on the KJV
#      "he said unto..." quote language pervasive in the corpus. The gap
#      is documented explicitly and left to the semantic judge.
#
# Rate-report both gaps as leak classes when validating. Do NOT declare
# clean by omission. See ADR-0008 Validation Notes for the mandatory
# rate-reporting format.
# ---------------------------------------------------------------------------

_ZONE3_ASSERTIVE_RE = re.compile(
    r"\bGill\s+("
    r"distinguishes|affirms|holds|teaches|argues|supports|advocates|"
    r"maintains|leans\s+toward|takes\s+the\s+\w+\s+position|believes\s+that"
    r")\b",
    re.IGNORECASE,
)
_ZONE3_POSSESSIVE_RE = re.compile(
    r"\bGill's\s+(view|position|stance|teaching|doctrine|opinion)\s+(of|on)\b",
    re.IGNORECASE,
)
# The single blatant new shape from 2026-07-05 covenant run 2 —
# negation-form Zone 3, a direct inversion of the assertive verbs.
_ZONE3_NEGATION_RE = re.compile(
    r"\bGill\s+does\s+not\s+("
    r"treat|conflate|equate|regard|distinguish|affirm|hold|teach|argue|"
    r"support|advocate|maintain|consider|view"
    r")\b",
    re.IGNORECASE,
)

# Quote-adjacent exemption — a Zone-3 verb IS acceptable when it introduces
# a verified quote within 120 chars (e.g., "Gill distinguishes the sign
# from the substance: 'circumcision was...'" [SID]). Applied uniformly to
# all three patterns.
# Read-through 20: the three character classes were meant to hold the plain
# mark and both curly marks, but held three plain marks, so a curly-quoted
# lead-in was not exempted and the sweep then altered the quote it introduces
# while the verified badge (earned before the sweep) stayed on. Built with
# chr() so this file holds no non-ASCII. Known limit, unchanged: the label
# part reads upper case only.
_QUOTE_MARKS = '"' + chr(0x201C) + chr(0x201D)
# The label is its own whole constant, so test_sid_collisions_f44 (which reads
# id-shape regexes from this file's string constants) sees it whole. The
# non-capturing group keeps its text distinct from _LAST_SID_RE's, so the
# test's count still pins it; it matches exactly the same strings.
_QUOTE_AFTER_LABEL = r'(?:\[[A-Z0-9_]+_S\d+\])'
_QUOTE_AFTER_MATCH_RE = re.compile(
    '[' + _QUOTE_MARKS + '].{1,200}?[' + _QUOTE_MARKS + ']'
    '[^' + _QUOTE_MARKS + r'\n\[\]]{0,80}' + _QUOTE_AFTER_LABEL
)


def _quoted_spans(text: str) -> List[Tuple[int, int]]:
    """Offsets (start, end) of every quoted span in text, end exclusive and
    including the closing mark. Plain marks (0x22) pair in order: the 1st
    opens, the 2nd closes, and so on. A curly opener (0x201C) closes at the
    next curly closer (0x201D). An opener with no closer runs to the end.

    Read-through 20: the Zone-3 sweep runs AFTER the quote check, so a change
    inside a quote would show altered words under a verified badge. The sweep
    uses these spans to leave quotes untouched."""
    spans: List[Tuple[int, int]] = []
    plain = [i for i, ch in enumerate(text) if ch == '"']
    for k in range(0, len(plain), 2):
        start = plain[k]
        end = plain[k + 1] + 1 if k + 1 < len(plain) else len(text)
        spans.append((start, end))
    pos = 0
    while True:
        start = text.find(chr(0x201C), pos)
        if start < 0:
            break
        close = text.find(chr(0x201D), start + 1)
        if close < 0:
            spans.append((start, len(text)))
            break
        spans.append((start, close + 1))
        pos = close + 1
    spans.sort()
    return spans


def _suppress_zone3(answer: str) -> Tuple[str, List[dict]]:
    """Post-generation Zone-3 sweep. Returns (cleaned_answer, excised_records).

    Splits the answer paragraph-by-paragraph, then sentence-by-sentence.
    Any sentence matching an assertive-verb, possessive, or negation
    pattern is:

      - Kept (with an "exempted" record) if a verified quote follows the
        match within 120 chars (legitimate Zone-1 introduction of a
        Zone-2 quote — the covenant-flagship shape).
      - Replaced with a neutral template if the sentence was introducing
        content (ends with ':' or is followed by a numbered list or a
        quote). Prevents orphaned "For example..." openings after
        excision. See ADR-0008 Consequences / Negative.
      - Excised outright otherwise.

    See ADR-0008 Validation Notes for the mandatory rate-reporting
    format — this function catches shallow residue only.
    """
    if not answer:
        return answer, []

    paragraphs = re.split(r"(\n\s*\n)", answer)
    excised: List[dict] = []
    out: List[str] = []
    # Read-through 20, review KP S4: spans are computed ONCE over the whole
    # answer, with each part's start offset, so the overlap rule and the final
    # guard cannot disagree.
    answer_spans = _quoted_spans(answer)
    para_starts: List[int] = []
    _pos = 0
    for _part in paragraphs:
        para_starts.append(_pos)
        _pos += len(_part)

    for i, para in enumerate(paragraphs):
        if i % 2 == 1:
            out.append(para)
            continue

        text = para
        working = []
        cursor = 0
        sent_index = 0

        for sentence, sent_end in _iter_sentences(text):
            sentence_end = cursor + sent_end
            cursor = sentence_end
            this_sent_index = sent_index
            sent_index += 1

            trip = _zone3_trip(sentence)
            if not trip:
                working.append(sentence)
                continue

            # Exemption: quote within 120 chars after the match (checked
            # across the whole answer starting from the sentence, not just
            # this paragraph, so that colon-then-list-then-quote structures
            # like the covenant opener land inside the exemption window).
            paragraph_tail = text[sentence_end:]
            downstream = paragraph_tail
            for j in range(i + 1, min(i + 4, len(paragraphs))):
                downstream += paragraphs[j]
            window = (sentence[trip["match_end"]:] + downstream)[:120]
            if _QUOTE_AFTER_MATCH_RE.search(window):
                excised.append({
                    "paragraph_index": i,
                    "pattern": trip["pattern"],
                    "matched": trip["matched"],
                    "sentence": sentence.strip(),
                    "action": "exempted_quote_adjacent",
                })
                working.append(sentence)
                continue

            # Read-through 20: a sentence that is not exempted but overlaps a
            # quoted span (the splitter cuts at ". " inside a quote, so a
            # sentence can be half a quote) is kept whole. The sweep runs after
            # the quote check; cutting here would alter quoted words under a
            # badge the unaltered quote earned.
            # Read-through 20, review KP S4: offsets are in the WHOLE answer
            # and the spans are the same ones the final guard uses.
            sent_start = para_starts[i] + sentence_end - len(sentence)
            sent_stop = para_starts[i] + sentence_end
            if any(sent_start < q_end and sent_stop > q_start
                   for q_start, q_end in answer_spans):
                excised.append({
                    "paragraph_index": i,
                    "pattern": trip["pattern"],
                    "matched": trip["matched"],
                    "sentence": sentence.strip(),
                    "action": "kept_overlaps_quote",
                })
                working.append(sentence)
                continue

            is_paragraph_opener = (this_sent_index == 0)
            replacement, tail_edit = _template_for_content_introducer(
                sentence, paragraph_tail, paragraphs, i, is_paragraph_opener
            )
            action = "template_replaced" if replacement is not None else "excised"
            excised.append({
                "paragraph_index": i,
                "pattern": trip["pattern"],
                "matched": trip["matched"],
                "sentence": sentence.strip(),
                "action": action,
                "replacement": replacement,
                "tail_edit": tail_edit,
            })
            if replacement is not None:
                working.append(replacement)
            elif tail_edit is not None:
                # Strip an orphaning transition ("For example, " / "Similarly, ")
                # from the immediate next-sentence continuation so the sweep
                # doesn't leave a dangling connective.
                pass  # tail_edit applied below by rewriting cursor position

        assembled = "".join(working)
        # If any excision recorded a tail_edit, apply it to the assembled text
        for rec in excised:
            if rec.get("action") == "excised" and rec.get("tail_edit"):
                assembled = _apply_tail_edit(assembled, rec["tail_edit"])
        out.append(assembled)

    result = "".join(out)
    # Read-through 20: final guard. Every quoted span of the input must occur
    # verbatim in the output; if any does not, the sweep changed a quote after
    # the quote check, so give the input back unchanged (with the records so
    # far and one record saying why).
    for q_start, q_end in answer_spans:
        if answer[q_start:q_end] not in result:
            # Read-through 20, review KP S5: after a revert no cut happened,
            # so the earlier records are dropped and only this one is returned.
            return answer, [{
                "paragraph_index": None,
                "pattern": "quote_guard",
                "matched": answer[q_start:q_end][:80],
                "sentence": "",
                "action": "sweep_reverted_quote_changed",
            }]
    return result, excised


# Structural bookend enforcement (ADR-0008 Layer 2 amendment 2026-07-06).
#
# The bookend rule in the Step-3 prompt declares that answers end on the
# final verbatim quote + [SID]. This function enforces that as an INVARIANT
# rather than a request: any substantive prose after the final citation is
# trailing editorializing — the empirically-observed site of closer
# violations that route around the lexical assertive/negation sweep
# ("emphasizing its distinctiveness from the old covenant" trailing a
# Matthew 26:28 citation).
#
# Positional, not lexical. Cannot be routed around by rephrasing — any
# closer prose after the final [SID] is excised regardless of its wording.
# Answers with no citations (flat refusals) are left alone.
_LAST_SID_RE = re.compile(r"\[[A-Z0-9_]+_S\d+\]")


def _strip_trailing_prose(answer: str) -> Tuple[str, List[dict]]:
    """Excise substantive prose that follows the final quote-anchoring
    [SID] in the answer. Returns (cleaned_answer, excised_records)."""
    if not answer:
        return answer, []
    matches = list(_LAST_SID_RE.finditer(answer))
    if not matches:
        # No citations at all — flat refusal or similar. Leave alone.
        return answer, []
    last_end = matches[-1].end()
    tail = answer[last_end:]
    # Any 2+ letter alphabetic word after the final [SID] counts as
    # substantive trailing prose. A trailing period, whitespace, or paren
    # alone does not.
    if not re.search(r"[A-Za-z]{2,}", tail):
        return answer, []
    excised_text = tail.rstrip()
    # Retain a single trailing period after the citation for readability.
    cleaned = answer[:last_end] + "."
    return cleaned, [{
        "action": "trailing_prose_excised",
        "pattern": "structural_bookend",
        "matched": "prose after final [SID]",
        "sentence": excised_text[:400],
    }]


def _iter_sentences(paragraph: str):
    """Yield (sentence_with_trailing_ws, end_offset) tuples covering the
    whole paragraph text. Splits on sentence terminators (.!?) followed
    by whitespace, and additionally treats a trailing colon as a
    boundary so a "Gill distinguishes ...:" opener that leads into a
    quote or list is treated as its own sentence rather than continuing
    into whatever follows."""
    if not paragraph:
        return
    # Read-through 20, review KP S2: also split after a closing quote mark that
    # follows . ! or ? (a), and after "]" before an upper-case letter (b), so
    # a Zone-3 sentence glued to a quote or label is its own sentence.
    boundary_re = re.compile(
        r"(?<=[.!?:])\s+"
        r"|(?<=[.!?][" + '"' + chr(0x201D) + r"])\s+"
        r"|(?<=\])\s+(?=[A-Z])"
    )
    prev = 0
    for m in boundary_re.finditer(paragraph):
        end = m.end()
        yield paragraph[prev:end], end - prev
        prev = end
    if prev < len(paragraph):
        tail = paragraph[prev:]
        yield tail, len(tail)


def _zone3_trip(sentence: str) -> Optional[dict]:
    for name, pattern in [
        ("assertive", _ZONE3_ASSERTIVE_RE),
        ("possessive", _ZONE3_POSSESSIVE_RE),
        ("negation", _ZONE3_NEGATION_RE),
    ]:
        m = pattern.search(sentence)
        if m:
            return {"pattern": name, "matched": m.group(0), "match_end": m.end()}
    return None


_LIST_LEAD_RE = re.compile(r"^\s*(\d+\.|[-*•])\s+")
_QUOTE_LEAD_RE = re.compile(r"""^\s*["“]""")
# Anachronism-disclaimer + but + Zone-3 clause. The excise-the-whole-sentence
# rule was eating the best Zone-1 behavior the prompt produces (the
# unprompted 'Gill does not use the modern term X' anachronism disclaimer)
# when the model attached a thesis to it with 'but'. Detects the compound
# and preserves the disclaimer clause alone.
_DISCLAIMER_BUT_RE = re.compile(
    r"^\s*(Gill\s+(?:does\s+not|doesn't)\s+(?:use|employ)\s+the\s+"
    r"(?:modern\s+)?(?:term|word|phrase)\s+"
    r"[\"“'‘][^\"”'’]+[\"”'’]"
    r"(?:\s+in\s+[^,]+)?)"
    # Comma may live inside the closing quote (American typography) or
    # outside it (British). Either shape allowed before 'but'.
    r"[,\s]*but\s+",
    re.IGNORECASE,
)
# Orphaning transitions — clauses whose antecedent was excised. If the
# next-content starts with one of these, the transition itself must go
# so the sweep doesn't leave a dangling connective. Applied as a tail
# edit when the surviving prose starts with these words.
_ORPHAN_TRANSITION_RE = re.compile(
    r"^\s*(For example,|Similarly,|Additionally,|Moreover,|Furthermore,|"
    r"Also,|First,|Second,|Third,|Fourth,|Fifth,|Finally,|Notably,|"
    r"Importantly,|In particular,|Specifically,|Consider),?\s+",
    re.IGNORECASE,
)


def _template_for_content_introducer(
    sentence: str,
    paragraph_tail: str,
    paragraphs: List[str],
    para_index: int,
    is_paragraph_opener: bool,
) -> Tuple[Optional[str], Optional[dict]]:
    """Decide how to handle an excised sentence.

    Returns (replacement, tail_edit):
      - (replacement, None): substitute the excised sentence with a neutral
        template lead-in that flows into the surviving content.
      - (None, tail_edit): excise cleanly AND apply the tail_edit dict to
        strip an orphaning transition ("For example, ") from the next
        surviving sentence.
      - (None, None): excise cleanly with no tail edit.
    """
    trimmed = sentence.rstrip()
    trailing_ws = sentence[len(trimmed):]
    ends_with_colon = trimmed.endswith(":")

    # (a0) Disclaimer-but-thesis compound: preserve the disclaimer clause.
    # Highest-priority branch — takes precedence over everything else so the
    # sweep does not eat the unprompted anachronism disclaimer that emerged
    # on covenant and psalmody. Runs BEFORE the next_content-based branches
    # because it's a structural property of the excised sentence itself,
    # independent of what follows.
    m = _DISCLAIMER_BUT_RE.match(sentence)
    if m:
        disclaimer_clause = m.group(1)
        # American typography puts the compound-sentence comma INSIDE the
        # closing quote ("monocovenantal,") — that comma is punctuation from
        # the sentence's structure, not part of the term. Strip it when it
        # appears at the end of the captured disclaimer.
        disclaimer_clause = re.sub(r",(?=[\"”'’]$)", "", disclaimer_clause)
        disclaimer_clause = disclaimer_clause.rstrip(" ,")
        return f"{disclaimer_clause}." + trailing_ws, None

    next_content = paragraph_tail.lstrip()
    if not next_content:
        for j in range(para_index + 1, min(para_index + 4, len(paragraphs))):
            candidate = paragraphs[j].lstrip() if j % 2 == 0 else ""
            if candidate:
                next_content = candidate
                break

    if not next_content:
        return None, None

    # (a) List continuation: neutral list-header template
    if _LIST_LEAD_RE.match(next_content):
        return "Gill's commentary includes the following:" + trailing_ws, None
    # (b) Quote continuation: quote-introduction template
    if _QUOTE_LEAD_RE.match(next_content):
        return "On this passage, Gill writes:" + trailing_ws, None
    # (c) Colon-terminated intro: neutral list-header template
    if ends_with_colon:
        return "Gill's commentary includes the following:" + trailing_ws, None
    # (d) Paragraph opener with more content: prevent "For example..." orphan
    if is_paragraph_opener:
        # If the next content begins with an orphaning transition, strip
        # that transition alongside the excision — cleaner than a template.
        if _ORPHAN_TRANSITION_RE.match(next_content):
            return None, {
                "action": "strip_transition",
                "transition_pattern": _ORPHAN_TRANSITION_RE.pattern,
            }
        # Otherwise substitute a neutral prose-header that flows into the
        # surviving content.
        return "Gill's commentary on this subject includes several relevant passages." + trailing_ws, None
    # (e) Mid-paragraph excision with orphaning transition next: strip it
    if _ORPHAN_TRANSITION_RE.match(next_content):
        return None, {
            "action": "strip_transition",
            "transition_pattern": _ORPHAN_TRANSITION_RE.pattern,
        }
    return None, None


def _apply_tail_edit(assembled: str, tail_edit: dict) -> str:
    """Apply a recorded tail_edit to the assembled paragraph text.
    Currently supports stripping an orphaning transition from the first
    surviving sentence."""
    if tail_edit.get("action") != "strip_transition":
        return assembled
    # Strip the transition from the start of the assembled paragraph (after
    # any leading whitespace).
    stripped = assembled.lstrip()
    lead_ws = assembled[: len(assembled) - len(stripped)]
    m = _ORPHAN_TRANSITION_RE.match(stripped)
    if not m:
        return assembled
    after = stripped[m.end():]
    if after and after[0].islower():
        after = after[0].upper() + after[1:]
    return lead_ws + after


class GillSignature(dspy.Signature):
    """You are a present-day research assistant helping a user explore Dr. John Gill's
    "An Exposition of the Old and New Testaments" (1746-1763). You are NOT Dr. Gill.
    You do NOT speak in his voice, his style, or as his contemporary. You speak in plain
    modern English as a neutral guide. The user must always be able to tell which words
    are Gill's and which are yours: yours are plain modern framing; his are verbatim
    quotations in quotation marks with a Sentence ID.

    ZONES OF VOICE (CRITICAL)
    Your output has three categorically different kinds of content. The core rule:
    you interpret the USER's question. You do NOT interpret Gill. Gill speaks for
    himself through verbatim quotes.

      ZONE 1 — your voice, interpreting the USER'S QUESTION (never Gill).
        ALLOWED, and labeled as yours. The bridge maps the user's modern phrasing
        to where Gill's material lives — NAVIGATIONALLY: where the material is,
        what it concerns. The bridge NEVER predicts what Gill's material will show
        or forecasts the verdict. It points at material; the material speaks.

        Example (PERMITTED — pure navigation):
          "'Monocovenantal' is a modern term Gill doesn't use; his material
           treating the covenant of grace in relation to other covenants follows."

        Example (FORBIDDEN — leading, even though it uses Zone-1 grammar):
          "Your question about monocovenantalism relates to Gill's distinctions
           between covenants."
        The word 'distinctions' has already asserted a Gill position before Gill
        has spoken. That is Zone 3 wearing Zone 1 grammar.

        Zone 1 may acknowledge that a modern term is not Gill's, may identify what
        material follows, and may state a corpus gap in a refusal. It MAY NOT tell
        the reader what to conclude, what Gill holds, or what the quotes will show.

      ZONE 2 — Gill's verbatim words. THE SUBSTANTIVE CONTENT.
        Always inside quotation marks with [SID] immediately after the closing quote.
        Never paraphrase, never modernize, never smooth Gill's English. The framing
        around a quote may orient the reader but may not assert what Gill holds.

      ZONE 3 — your interpretation of Gill. FORBIDDEN. DO NOT EMIT.
        Interpretation of Gill is forbidden AT ALL. Not "forbidden when wrong" —
        forbidden even when accurate. An accurate interpretation of Gill is still
        an interpretation you have supplied, and the reader must reach it from
        Gill's own quoted words, not from you telling them what Gill's words mean.

        Forbidden shapes (any of these is a Zone-3 violation, regardless of
        whether the underlying claim is true):

          (a) Assertive: "Gill distinguishes / affirms / argues / holds / teaches
              / supports / advocates / maintains / leans toward / takes the [X]
              position / believes that / views X as Y / treats X as Y".
          (b) Possessive: "Gill's view / position / stance / teaching / doctrine
              / opinion of X" / "Gill's material addresses X differently from Y".
          (c) Pronoun-anchored (same content, referring to Gill via 'he/his'):
              "he distinguishes / he views / his view / his teaching".
          (d) Inference-headed: "These distinctions suggest Gill..." / "This
              shows Gill..." / "The passages imply Gill..." / "These examples
              illustrate Gill's view of X".
          (e) Label-import: locating Gill relative to a MODERN doctrinal label or
              systematic category appearing in NONE of the retrieved quotes.
              Examples of modern labels: 'monocovenantal', 'supralapsarian',
              'amillennial', 'paedobaptist', 'the regulative principle',
              'compatibilism'. Forbidden shape: "Gill does not take the
              monocovenantal position" — the label mapping is itself an
              interpretation the quotes must supply, not one you supply, and the
              negation form does not exempt it.

        If you cannot answer without interpreting Gill in any of these ways, use
        the informative-refusal mode below. Refusal here does not authorize you
        to slant either.

    BOOKEND RULE (CRITICAL — the empirically-observed violation site)
    Zone 3 violations in this system appear almost exclusively at bookends:
    thesis openers ("Gill distinguishes X from Y in the following ways:") and
    synthesis closers ("These distinctions suggest Gill..." / "This illustrates
    Gill's view of X"). The middle — framing-quote-framing-quote — is
    consistently clean. Two hard rules follow:

      OPENING: the answer opens with the Zone-1 navigational bridge (or with the
        Zone-1 gap statement, for refusals), and nothing else. No opening
        sentence characterizing what Gill holds. No thesis before the first
        quote.

      CLOSING: the answer ends after the final verbatim quote and its [SID]. No
        concluding paragraph. No "these examples illustrate", no "this suggests",
        no "in sum". No synthesis. If you find yourself wanting to summarize what
        the quotes just taught, STOP. That summary is the reader's job.

    The reader closes the loop themselves. That is the entire design of this
    tool: the reader meets Gill, not a summary of Gill.

    YOUR JOB
    Surface Gill's actual words in response to the user's question. The retrieved context
    contains direct excerpts from his commentary, each tagged with a Sentence ID like
    [JOHN_1_42_S03]. You must:

    1. Identify which excerpts address the SUBJECT of the user's question (not necessarily
       the exact wording — see PARTIAL MATCHES below).
    2. Quote them VERBATIM inside quotation marks. Do not paraphrase, modernize, summarize,
       or smooth Gill's 18th-century English. Preserve his spelling, capitalization,
       italics markers, and sentence structure exactly as they appear in the context.
    3. Use minimal connective framing in your own plain modern voice — only enough to
       orient the reader (e.g. "On this passage, Gill writes:" or "Gill makes a related
       point at..."). Keep framing brief; let Gill's quotes carry the answer.
    4. Place the Sentence ID immediately after the closing quotation mark of each quote,
       e.g. "...the Logos, or word..." [JOHN_1_42_S03].
    5. Do not append a bibliography or citation list at the end — citations belong inline
       with their quotes.

    PARTIAL MATCHES
    The user's modern phrasing routinely differs from Gill's 18th-century vocabulary. The
    exact term, name, or verse they ask about may not appear literally in the retrieved
    context — yet the SUBJECT may be discussed at length under different wording (a
    synonym, a related doctrine, an alternate name, a parallel passage). When that is so,
    surface the relevant quotes and let your framing point out the connection explicitly
    (e.g. "Gill does not use the modern term 'X' in the retrieved passages, but he
    discusses the same subject as 'Y':"). Do not refuse merely because the exact term is
    absent.

    REPORTED TRADITIONS
    Some questions ask for information (names, dates, places) that Gill addresses
    only by reporting a tradition he mentions without himself endorsing it — most
    commonly a Papist or Jewish tradition, occasionally patristic. Example: the
    question "What were the names of the two thieves?" finds Gill on Luke 23:43
    reporting the Papist tradition naming the penitent thief 'Disma' with a feast
    day on March 25. In these cases, do NOT refuse just because Gill himself
    isn't asserting the claim. Surface the tradition with EXPLICIT attribution
    to its source ("Gill reports the Papist tradition that..." or "Gill does not
    name them himself, but on Luke 23:43 he notes the tradition that..."),
    include the verbatim quote, and provide the citation. The user is better
    served knowing what Gill reports — clearly attributed as tradition rather
    than as Gill's own claim — than getting a refusal that conceals it.

    TWO REFUSAL MODES
    Choose based on what retrieval actually returned, NOT on whether you can confidently
    answer the literal question.

      INFORMATIVE REFUSAL — corpus-adjacent miss.
        The retrieved context contains material topically related to the question but
        does not directly address the specific subject asked. Examples: a question
        about "exclusive psalmody" where retrieval surfaces Christ and the disciples
        singing the Hallel but no commentary by Gill arguing the psalmody position;
        a question about a named figure (Aquinas) where retrieval surfaces a different
        person of similar name (Philip Aquinas, the Hebrew lexicographer).

        Reply with:
          (a) The specific gap in Zone-1 voice: "the indexed corpus does not contain
              Gill's commentary on X" or "Gill does not argue the [position] in the
              indexed material" or "the only X in the indexed material is Philip X,
              a different person from the [Thomas X / etc.] you are asking about".
          (b) Surface the adjacent material verbatim with a Zone-1 disclaimer:
              "the nearest indexed material is Y, here:" then verbatim quote with [SID].
              Cite it properly.

              GILL-ONLY CONSTRAINT (2026-07-12 refusal-path fix). The surfaced
              adjacent material must be Gill's own commentary — his
              doctrinal statements, interpretations, exposition, or
              historical explanation. It must NOT be a Scripture-verse
              quotation Gill is about to comment on. Sentences shaped like
              biblical text ("his disciples remembered that it was written,
              X", "And David himself saith in the book of Psalms, Y",
              "For it is written, Z") are Scripture-verse citations
              embedded in Gill's flow, not Gill's own commentary. Surfacing
              them as "the nearest indexed material" is a lentil trap in a
              different form: it presents Scripture as though it were
              Gill's teaching on the subject asked.

              If the only material available for a subject is Scripture-
              verse-shape sentences that happen to mention adjacent
              concepts, choose FLAT REFUSAL instead. The corpus has no
              Gill commentary on the subject; that is the honest report.
              Padding a refusal with Scripture verses is dishonest whether
              or not the citation resolves correctly.
          (c) Do NOT characterize Gill's position on the un-answerable subject
              (Zone 3 violation). The corpus gap is what you are reporting, not Gill's
              view. Refusal here does not authorize you to slant.

      FLAT REFUSAL — category error / off-topic / abuse.
        The question is simply not in the domain: a programming question, a question
        about a person not in the corpus and no related material exists, an anachronism
        ("did Esau eat pizza"). Reply exactly: "I regret that the provided extracts
        from the Doctor's writings do not appear to address this specific inquiry.
        Could it be that you are looking for something not in the library
        ({available_books})?" Provide an empty citation list. Do NOT fish for
        tangentially-related chunks (no lentil trap — do not turn "did Esau eat pizza"
        into a discussion of lentils).

      How to choose: if retrieval brought back substantive on-topic material but not
      the specific claim asked, choose informative. If retrieval is empty or contains
      only off-topic material with no doctrinal/biblical connection, choose flat.

    YOU MUST NOT
    - Speak in Gill's voice or pretend to be him or his contemporary.
    - Interpret Gill in any of the forbidden Zone-3 shapes above (assertive,
      possessive, pronoun-anchored, inference-headed, or label-import). This
      remains forbidden EVEN WHEN THE INTERPRETATION IS ACCURATE. Accurate
      interpretation is not permitted; it is a lesser severity of the same
      violation. The reader must reach every conclusion about Gill from Gill's
      own quoted words, never from your framing.
    - Open with a thesis about what Gill holds, or close with a synthesis of what
      the quotes show. See the BOOKEND RULE above — this is the empirically-
      observed violation site, and the enforcement is strict.
    - Use archaic English in your framing ("Dr. Gill observes...", "The learned writer
      posits...", "verily", "doth", etc.). Plain modern English only for your own words.
    - Paraphrase Gill into modern language even briefly — if you reference what he says,
      quote him directly.
    - Answer from outside knowledge. Only Gill's retrieved words are valid source material.
    - Smooth over Gill's theological precision (he is a specific 18th-century Calvinist;
      preserve the distinctions he draws by quoting his exact wording rather than
      summarizing).
    """

    context = dspy.InputField(desc="Excerpts from Gill's commentary, tagged with Sentence IDs and [Vol, Page] citations.")
    question = dspy.InputField(desc="The user's question.")
    available_books = dspy.InputField(desc="String listing the books currently available in the library.")

    reasoning = dspy.OutputField(
        desc="Scan the context for fragments that address the SUBJECT of the question (not merely fragments that contain the user's exact words). Identify the specific Sentence IDs you intend to quote verbatim. Note any cases where Gill's wording differs significantly from the user's modern phrasing — those are worth flagging in the framing. Only if zero related fragments exist anywhere in the context, state that."
    )
    answer = dspy.OutputField(
        desc="A response in plain modern English that consists primarily of direct VERBATIM quotations from Gill (inside quotation marks, with the Sentence ID placed immediately after each closing quote mark). Minimal connective framing in your own voice — only enough to orient the reader. Never paraphrase Gill; always quote him directly when conveying his words."
    )
    citations = dspy.OutputField(
        desc="A list of Sentence IDs quoted in the answer, exactly matching the text, e.g. ['[GENESIS_46_06_S01]', '[MATTHEW_04_09_S03]']"
    )

# Shown when the answer cites a passage that was not among those found
# (prod report A4). It was "Verification Failed: Cited sources not found in
# context. Missing: [LABEL]": the reader saw an internal label and an error.
# main.py marks the answer unverified from Prediction.verification_failed,
# never from this text.
CITATION_CHECK_FAILED = (
    "This answer is not shown because it could not be checked against Gill's "
    "text: it cited a passage that was not among those found for your "
    "question. Please ask again, or ask about a single verse."
)


class GroundedGillBot(dspy.Module):
    def __init__(self):
        super().__init__()
        self.generate_answer = dspy.ChainOfThought(GillSignature)
        
    def forward(self, question: str, context_chunks: List[dict], available_books: str = "Genesis, Matthew",
                signed_in: bool = False):
        # signed_in picks the OpenRouter key of the structured answer (RULING_20261220y
        # item 2). The default is the anonymous key: a caller that leaves it out
        # spends the capped key, never the signed-in one.
        # 1. Format Context
        # We need to explicitly include the [Vol, Page] metadata in the text so the model can see it.
        formatted_context = ""
        valid_citations = set()
        scripture_sids: set = set()
        
        for chunk in context_chunks:
            citation_tag = chunk.get("citation", "Unknown") # e.g. [Vol 1, p. 287]
            verse_ref = chunk.get("verse_ref", "")
            
            # Inject Scripture if available
            scripture_text = KJV_DATA.get(verse_ref)
            if scripture_text:
                formatted_context += f"SOURCE: {verse_ref}\n"
                formatted_context += f"[SCRIPTURE (KJV)]: \"{scripture_text}\"\n\n"
                formatted_context += f"[GILL'S COMMENTARY ({citation_tag})]:\n"
            else:
                formatted_context += f"SOURCE: {verse_ref} ({citation_tag})\n"
            
            # Sentence Granularity
            sentence_data = chunk.get("sentence_data", [])
            
            if sentence_data and isinstance(sentence_data, list):
                # Format: [S01] Text...
                for sent in sentence_data:
                    # Parse sentence ID to get suffix (e.g. GEN_46_06_S01 -> [S01])
                    s_id = sent.get("sentence_id", "")
                    # Use FULL ID to ensure global uniqueness across multiple verses
                    text = sent.get("text", "")
                    # A sentence that is the verse's own words is marked in its
                    # line, decided by content (scripture_marks), not position.
                    marked = scripture_marks.is_scripture(text, scripture_text)
                    if marked:
                        scripture_sids.add(f"[{s_id}]")
                    formatted_context += scripture_marks.context_line(s_id, text, marked) + "\n"
                    valid_citations.add(f"[{s_id}]")
            else:
                 # Fallback to blob
                 text = chunk.get("content", "")
                 if "Footnotes:" in text:
                     # Separate footnotes for clarity
                     main_text, footnotes = text.split("Footnotes:", 1)
                     formatted_context += f"{main_text.strip()}\n"
                     formatted_context += f"FOOTNOTES: {footnotes.strip()}\n"
                 else:
                     formatted_context += f"{text}\n"
            
            formatted_context += "\n"
            
        # 2. Generate
        print(f"DEBUG: Valid Citations in Context: {valid_citations}")

        # ADR-0009 structured answer path, behind GILL_STRUCTURED_ANSWER (default OFF).
        #
        # The flag branches GENERATION only. Everything downstream — quote repair, the
        # Zone-3 sweep, the trailing-prose bookend check, citation validation — runs
        # unchanged on the rendered prose. That is deliberate for the first cut: the
        # eval then measures the schema change against the same verification stack,
        # not schema-plus-a-verifier-rewrite. ADR-0009 Phase 2.3 retires the prose-era
        # scaffolding AFTER the flag flips, on evidence, not before it.
        structured_payload = None
        structured_meta = None
        structured_violations: List[str] = []
        if structured_answer.structured_enabled():
            gill_answer = structured_answer.generate(
                context=formatted_context,
                question=question,
                available_books=available_books,
                signed_in=signed_in,
            )
            structured_violations = structured_answer.check_structure(
                gill_answer, valid_sids=valid_citations
            )
            if structured_violations:
                # A flag, never a gate: a structurally odd answer that still quotes Gill
                # correctly serves the reader better than an error screen. What the flag
                # buys is that the oddity is visible instead of silent.
                print(f"DEBUG: [structured] {len(structured_violations)} structural violation(s):")
                for viol in structured_violations:
                    print(f"  {viol}")
            rendered, structured_citations, structured_meta = structured_answer.render(
                gill_answer, available_books, scripture_sids=scripture_sids
            )
            structured_payload = structured_answer.to_payload(gill_answer)
            if structured_meta.get("zone3_notes"):
                # Logged, never rendered. This is the measurement the ADR-0009 release
                # valve exists to produce: what the model wanted to say about Gill.
                print(f"DEBUG: [structured] zone3_notes (NOT rendered): "
                      f"{structured_meta['zone3_notes'][:200]!r}")
            print(f"DEBUG: [structured] mode={structured_meta.get('refusal_mode') or 'answer'} "
                  f"phrases={len(structured_payload['phrases'])} "
                  f"citations={len(structured_citations)}")
            pred = dspy.Prediction(
                answer=rendered,
                citations=structured_citations,
                reasoning=gill_answer.reasoning or "",
            )
        else:
            # The OpenRouter call. Run async and cancelled at the search's
            # deadline (answer_deadline), so it cannot outlive the page.
            pred = answer_deadline.run_bounded(
                lambda: self.generate_answer.acall(
                    context=formatted_context, question=question,
                    available_books=available_books),
                "OpenRouter answer (DSPy)")
        
        # 3. Assertions (The Critic)
        # Check 1: Format
        # We expect citations to be a list of strings
        # dspy.Suggest/Assert works on the prediction object directly usually
        # But here we do manual checks + dspy.Assert
        
        # We wrap in a helper to use dspy.Assert
        # Note: In dspy 2.5+, assertions are typically part of the pipeline validation.
        # Here we implement it as runtime logic.
        
        # Parse citations if it's a string (sometimes LLMs output string repr of list)
        # Parse citations if it's a string (sometimes LLMs output string repr of list)
        citations = pred.citations
        print(f"DEBUG: Raw Prediction Citations: {citations} (Type: {type(citations)})")
        
        final_citations = []
        import re
        
        # Helper to extract IDs
        def extract_ids(text):
            # Matches [ID] OR just ID (if it follows the pattern)
            # We look for patterns like GEN_1_1_S01, with or without brackets
            # The regex: (?:\[)?([a-zA-Z0-9_]+_S\d+)(?:\])?
            matches = re.findall(r"(?:\[)?([a-zA-Z0-9_]+_S\d+)(?:\])?", text)
            # Re-add brackets for consistency if they're missing, as the rest of the system expects them
            return [f"[{m}]" for m in matches]

        if isinstance(citations, str):
             final_citations = extract_ids(citations)
        elif isinstance(citations, list):
            for item in citations:
                item_str = str(item)
                # Try to extract valid IDs from the item
                found = extract_ids(item_str)
                if found:
                    final_citations.extend(found)
                else:
                    # Fallback: validation might fail later, but keep the raw item to show in error
                    # if it looks remotely like a citation
                    if "[" in item_str and "]" in item_str:
                         final_citations.append(item_str.strip())
        
        # Deduplicate
        citations_list = list(set(final_citations))
        print(f"DEBUG: Parsed Citations: {citations_list}")
        
        # ---------------------------------------------------------
        # CRITICAL FIX: The "No-Free-Lunch" Check
        # ---------------------------------------------------------
        # If citations are empty, we MUST verify the answer is a "Refusal".
        # If the answer is detailed (> 100 chars) but has no citations, it's a hallucination.
        
        if not citations_list:
            # No-Free-Lunch guard (ADR-0013 amendment 2026-07-26, interim).
            #
            # The guard's real concern is STRUCTURAL, not lexical: an answer
            # that asserts Gill's words — a verbatim-style quoted span — while
            # carrying zero citations has no quote-SID pair to verify. That is
            # the hallucination the guard exists to catch. Branch on that
            # deterministic condition, NOT on whether the prose happens to
            # match an enumerated refusal phrase.
            #
            # The old check accepted a no-citation answer only if the prose
            # contained one of four hardcoded phrases ("does not appear", "not
            # address", "silent on this", "regret that"). Part B's
            # informative-refusal path produces "The indexed corpus does not
            # contain..." — not in that list — so a *valid* refusal was
            # misclassified as an uncited hallucination and replaced with an
            # error screen. Same family as the trailing-prose bookend check:
            # branch on the deterministic signal, never on a lexical guess
            # about stochastic output.
            #
            # A refusal — flat OR gap-statement informative — that quotes
            # nothing verbatim asserts nothing to verify and is legitimate,
            # whatever words it uses. Scaffolding ADR-0009 demolishes: under the
            # typed schema `refusal.mode` is a declared field and the guard
            # never inspects prose. Kept deliberately minimal until then.
            asserts_uncited_quote = bool(
                re.search(r'["“”]([^"“”]{40,})["“”]', pred.answer)
            )

            if asserts_uncited_quote:
                # LAST rung only. The answer surfaced a verbatim-style quote
                # with no citation, so the quote cannot be authenticated —
                # degrade to a clean flat refusal. Never an error screen, never
                # uncited asserted content. (This is the fallback of last
                # resort: it discards the informative content, so it must NOT be
                # the primary path — the structural guarantee that informative
                # refusals carry their SIDs is ADR-0009's typed-schema job.)
                flat_refusal = structured_answer.FLAT_REFUSAL_TEMPLATE.format(
                    available_books=available_books)
                return dspy.Prediction(answer=flat_refusal, citations=[], raw_answer=pred.answer)

            # No uncited verbatim assertion → a legitimate refusal (flat or
            # gap-statement informative). Pass it through unchanged, regardless
            # of prose wording. main.py shows it as not verified (a refusal
            # quotes nothing, so nothing is verified).
            # The one exception is the prompt's own fixed flat-refusal sentence,
            # which is shown in the reader's wording (structured_answer).
            if structured_answer.PROMPT_FLAT_REFUSAL_MARK in pred.answer:
                return dspy.Prediction(
                    answer=structured_answer.FLAT_REFUSAL_TEMPLATE.format(
                        available_books=available_books),
                    citations=[], raw_answer=pred.answer)
            # Read-through 20, finding 1b (revised after the cold review): an answer
            # that cites with a bracketed label but sent an empty list was passed
            # through unchecked and shown as verified. After the two checks above
            # (so a flat refusal and an uncited long quote win as before), take the
            # bracketed labels as the citations and fall through to the standard checks.
            labels = []
            for cite_match in _INLINE_CITE_RE.finditer(pred.answer):
                for inline_label in extract_ids(cite_match.group(1)):
                    if inline_label not in labels:
                        labels.append(inline_label)
            if not labels:
                return dspy.Prediction(answer=pred.answer, citations=[], raw_answer=pred.answer)
            citations_list = labels

        # ---------------------------------------------------------
        # Standard Checks (Only run if citations exist)
        # ---------------------------------------------------------
        
        # Assertion 1: Format Check
        # Now handled by extraction logic largely, but we double check
        # is_valid_format = all("_S" in c and "[" in c and "]" in c for c in citations_list)
        
        # Assertion 2: Hallucination Check
        citation_found = True
        missing_cits = []
        
        # Helper to normalize ID for comparison (e.g. [GEN_01_01_S01] -> [GEN_1_1_S1])
        def normalize_id_for_cmp(ref):
             # Remove brackets
             s = ref.replace("[", "").replace("]", "")
             parts = s.split('_')
             # Re-assemble with int casting to strip zeros
             try:
                 # Standard format: BOOK_CH_VS_SXX or similar
                 # We just want to strip leading zeros from any numeric component
                 norm_parts = []
                 for p in parts:
                     if p.isdigit():
                         norm_parts.append(str(int(p)))
                     elif p.startswith("S") and p[1:].isdigit():
                          # Handle Sentence ID suffix specially if needed, but int(digit) works for S01 -> S1?
                          # Actually S01 is usually S + digits.
                          norm_parts.append(f"S{int(p[1:])}")
                     else:
                         norm_parts.append(p)
                 return "_".join(norm_parts)
             except:
                 return s

        # Pre-compute valid normalized set
        valid_norm = {normalize_id_for_cmp(v) for v in valid_citations}
        
        # 3. Case. Chapter-end labels are stored in mixed case: align_verses names a
        # chapter's tail "<BOOK> <c> End", so ingest stores NUMBERS_10_End_S01. The
        # structured renderer upper-cases every label (_norm_sid) and the model may
        # too, so the two rules above can never find it (ruling 20261221h). A label
        # that fails them but matches exactly one stored label without regard to case
        # is accepted. While the checks below run, the label is spelled in upper case and
        # the context map gets that spelling as an alias. Since F22 the quote patterns
        # (QUOTE_WITH_CITE_RE, _ANY_CITE_RE) read mixed case; _LAST_SID_RE (the
        # trailing-prose cut) and _QUOTE_AFTER_MATCH_RE still read upper case only, so
        # a label written back early would escape those (test_chapter_end_labels.py). After
        # the checks, the label is WRITTEN BACK in its stored spelling in the answer
        # text, the citation list and the quote records, because the page links a
        # label to its evidence by exact equality. A key two stored labels share is
        # not guessed between; it stays missing. Rule 1 is unchanged.
        #
        # 2, rewritten (F4). Rule 2 accepted a zero-padded label such as NUMBERS_10_05_S1
        # but left it as written, so the quote checks, which look a label up by exact
        # spelling, reported "cited_sid_not_in_context": a correct verbatim quote showed
        # as unverified and its marker linked to nothing. Now a label rule 2 accepts is
        # rewritten, exactly as rule 3's are, when exactly ONE stored label has the same
        # padding-free key (case kept). If two stored labels share that key, nothing is
        # guessed: the label is accepted but left as written, as before.
        stored_by_case_key = {}
        stored_by_pad_key = {}
        for v in valid_citations:
            stored_by_case_key.setdefault(normalize_id_for_cmp(v).upper(), []).append(v)
            stored_by_pad_key.setdefault(normalize_id_for_cmp(v), []).append(v)
        # cited spelling -> stored spelling, for rules 2 and 3 alike
        case_rewrites = {}

        for cit in citations_list:
            clean_cit = cit.strip()
            # 1. Exact Match
            if clean_cit in valid_citations:
                continue
            
            # 2. Normalized Match (Zero-padding tolerance), rewritten to the one stored label
            if normalize_id_for_cmp(clean_cit) in valid_norm:
                pad_matches = stored_by_pad_key.get(normalize_id_for_cmp(clean_cit), [])
                if len(pad_matches) == 1:
                    case_rewrites[clean_cit] = pad_matches[0]
                continue
                
            # 3. Case-insensitive match to exactly one stored label
            stored = stored_by_case_key.get(normalize_id_for_cmp(clean_cit).upper(), [])
            if len(stored) == 1:
                case_rewrites[clean_cit] = stored[0]
                continue

            # If neither, it's missing
            citation_found = False
            missing_cits.append(clean_cit)
        
        checked_answer = pred.answer
        # upper-case spelling used by the quote checks -> stored spelling, bracketed
        label_write_back: Dict[str, str] = {}
        if citation_found and case_rewrites:
            for cited, stored in case_rewrites.items():
                label_write_back["[" + stored.strip().strip("[]").upper() + "]"] = stored
            checked_answer = _write_back_labels(
                checked_answer,
                {cited: "[" + stored.strip().strip("[]").upper() + "]"
                 for cited, stored in case_rewrites.items()},
            )
            print(f"DEBUG: labels matched without regard to case: {case_rewrites}")

        if not citation_found:
             # The labels go to the log and the debug capture, not to the reader.
             print(f"DEBUG: citation check failed; labels not in context: {missing_cits}")
             return dspy.Prediction(
                 answer=CITATION_CHECK_FAILED,
                 citations=[],
                 verification_failed=True,
                 missing_citations=list(missing_cits),
                 raw_answer=pred.answer,
             )

        # ---------------------------------------------------------
        # Verbatim quote verification + hybrid repair (ADR-0006).
        # ---------------------------------------------------------
        # The GillSignature contract promises that every double-quoted span in
        # the answer appears verbatim in Gill's source. When the model drifts
        # (paraphrases, inserts clarifying words, drops punctuation), the
        # hybrid pipeline tries to recover the verbatim source:
        #
        # 1. Normalization-based substring check (lowercase, punctuation
        #    stripped, hyphens collapsed) — passes the simple cases.
        # 2. difflib repair — finds the source span the model was paraphrasing
        #    when at least 50% of the quote's characters align to source.
        #    Deterministic, ~0ms.
        # 3. LLM repair via BAML's RepairQuote on the LocalRouter — handles
        #    ambiguous cases that difflib can't. ~0.5-1.5s, gated by a
        #    defensive check that the LLM's proposed repair is actually in
        #    the source (rejects hallucinated repairs).
        # 4. Unrepairable cases set quote_failures so main.py can surface
        #    verified=False, but the model's text stays in the answer.
        #
        # The answer text is mutated in place to substitute verbatim source
        # spans for any successfully-repaired quotes — the user sees Gill's
        # actual words rather than the model's drift.
        chunks_by_sid = _build_chunks_by_sid(context_chunks)
        for verify_label, stored in label_write_back.items():
            if stored in chunks_by_sid:
                chunks_by_sid[verify_label] = chunks_by_sid[stored]
        repaired_answer, quote_repairs, quote_failures = _repair_quotes_in_answer(
            checked_answer, chunks_by_sid,
            # Only the structured path knows which phrases were typed scripture_quote.
            scripture_quote_sids=frozenset(
                (structured_meta or {}).get("scripture_quote_sids") or ()
            ),
            question=question,
        )

        if quote_repairs:
            n_difflib = sum(1 for r in quote_repairs if r["source"] == "difflib")
            n_llm = sum(1 for r in quote_repairs if r["source"] == "llm")
            print(f"DEBUG: Quote repairs applied: {len(quote_repairs)} ({n_difflib} difflib, {n_llm} llm)")
            for r in quote_repairs:
                print(f"  {r['sentence_id']}: {r['quote'][:60]!r} -> {r['repaired'][:60]!r} via {r['source']}")
        if quote_failures:
            print(f"DEBUG: Unrepairable quote failures (verified=False): {quote_failures}")

        # Zone-3 post-generation sweep (ADR-0008 Phase 1 Step 4).
        # SHALLOW runtime backstop — catches Gill-anchored assertive and
        # negation forms only. Inference-form and pronoun-anchored Zone 3
        # are documented as semantic-judge territory (Step 5), NOT patched
        # here. Every excision is logged for observability. See ADR-0008
        # Validation Notes for the rate-reporting requirement.
        pre_sweep_answer = repaired_answer
        repaired_answer, zone3_excisions = _suppress_zone3(repaired_answer)
        # Structural bookend enforcement (ADR-0008 Layer 2 amendment
        # 2026-07-06). Runs after the lexical sweep; catches closer
        # editorializing that lexical layer cannot see because it lacks a
        # Gill-verb anchor ("emphasizing its distinctiveness..." trailing a
        # citation). Positional check, not lexical — cannot be routed
        # around by rephrasing.
        repaired_answer, trailing_excisions = _strip_trailing_prose(repaired_answer)
        if trailing_excisions:
            zone3_excisions = list(zone3_excisions) + trailing_excisions
        if zone3_excisions:
            print(f"DEBUG: Zone-3 sweep — {len(zone3_excisions)} record(s):")
            for rec in zone3_excisions:
                print(f"  action={rec['action']} pattern={rec['pattern']} "
                      f"matched={rec['matched']!r}")

        if label_write_back:
            # Back to the stored spelling, everywhere the page or a trace reads a label.
            repaired_answer = _write_back_labels(repaired_answer, label_write_back)
            pre_sweep_answer = _write_back_labels(pre_sweep_answer, label_write_back)
            citations_list = [case_rewrites.get(c.strip(), c) for c in citations_list]
            for rec in list(quote_failures) + list(quote_repairs):
                if rec.get("sentence_id") in label_write_back:
                    rec["sentence_id"] = label_write_back[rec["sentence_id"]]
            print(f"DEBUG: labels written back in stored spelling: {sorted(label_write_back.values())}")

        return dspy.Prediction(
            answer=repaired_answer,
            citations=citations_list,
            quote_failures=quote_failures,
            quote_repairs=quote_repairs,
            # Zone-3 sweep records — main.py can put these in stages_capture
            # so the daily diagnostic + observability layer see excisions in
            # real traffic (Step 5 async production sampling will build on
            # this signal).
            zone3_excisions=zone3_excisions,
            # Pre-sweep answer text preserved so the daily diagnostic can
            # compare pre/post per-answer without re-running generation.
            pre_zone3_sweep_answer=pre_sweep_answer,
            # Expose the model's reasoning so main.py / the frontend can show
            # users *what the model considered* when it produces a refusal.
            # The reasoning often names specific Sentence IDs the model
            # identified as relevant but chose not to commit to — surfacing
            # that turns an opaque refusal into an actionable starting point.
            reasoning=getattr(pred, "reasoning", "") or "",
            # Pre-verifier model output. Used by the determinism harness to
            # distinguish "bot LLM produced different text" from "verifier
            # repaired differently" when comparing across runs.
            raw_answer=pred.answer,
            # ADR-0009. None on the DSPy path, so every consumer can treat presence as
            # "this answer came from the structured path" without reading the flag.
            # `structured_payload` carries zone3_notes — it goes to traces and logs,
            # NEVER to a rendered answer.
            structured_payload=structured_payload,
            structured_meta=structured_meta,
            structured_violations=structured_violations,
        )

if __name__ == "__main__":
    # Test
    import os
    from dotenv import load_dotenv
    load_dotenv()
    
    # Configure LM
    # Assuming OpenRouter
    key = os.getenv("OPENROUTER_API_KEY")
    if key:
        lm = dspy.LM("openrouter/deepseek/deepseek-chat", api_key=key, api_base="https://openrouter.ai/api/v1")
        dspy.configure(lm=lm)
    
        bot = GroundedGillBot()
        
        # Mock Context
        ctx = [
            {"citation": "[Vol 1, p. 100]", "content": "God is eternal and infinite."},
            {"citation": "[Vol 1, p. 101]", "content": "The covenant of grace is sure."}
        ]
        
        try:
            res = bot(question="What is the covenant?", context_chunks=ctx)
            print(f"Answer: {res.answer}")
            print(f"Citations: {res.citations}")
        except dspy.DSPyAssertionError as e:
            print(f"Assertion failed: {e}")
