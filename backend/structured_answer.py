"""ADR-0009 structured answer path — schema call, structural gates, prose renderer.

Behind the `GILL_STRUCTURED_ANSWER` flag. Default OFF: `backend/bot.py` takes the
DSPy path and this module is never entered.

Three jobs, in order:

1. `generate()` — one BAML call returning a typed `GillAnswer`.
2. `check_structure()` — DETERMINISTIC structural gates. Everything checked here is a
   property of the object, not a judgement about the prose: exactly-one-of
   phrases/refusal, exactly-one-of gill_quote/scripture_quote, informative refusals
   carry adjacent material, flat refusals carry none, every sentence_id is one the
   context actually supplied. Code owns these; no model is consulted about them.
3. `render()` — the typed object back to the prose shape `main.py`, the quote verifier,
   and `evals/run_eval.py` already consume: framing, then `"quote" [SID]`, matching
   `bot.QUOTE_WITH_CITE_RE`. The structured object rides alongside for the ADR-0008
   voice-marked UI; nothing downstream is forced to use it yet.

Two rules this module exists to make structural rather than hoped-for:

  - `zone3_notes` is NEVER rendered. It is logged. That is the whole contract.
  - The FLAT refusal wording is a deterministic string owned here, not something the
    model is trusted to reproduce. `evals/run_eval.py:is_refusal()` keys on that exact
    wording, so on the DSPy path a flat refusal only scores as a refusal when the model
    happens to echo the sentence verbatim. Here `mode == "flat"` makes it certain.
    (Deterministic property, so code owns it.)
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Tuple

from baml_client.async_client import b as baml_async

try:
    from . import answer_deadline
except ImportError:
    import answer_deadline  # type: ignore
from baml_client.types import GillAnswer, GillRefusal, Zone2Phrase
from baml_py import ClientRegistry

# The visitor's key (RULING_20261220y item 2). Client GillAnswerLM in
# baml_src/gill_answer.baml names env.OPENROUTER_API_KEY, the signed-in key, so
# until this change every structured answer spent it, anonymous ones included.
# generate() now builds the client per call with the visitor's key. Its other
# options must equal GillAnswerLM's; backend/test_answer_key.py reads the .baml
# and fails if they part.
ANSWER_CLIENT_NAME = "GillAnswerLMForVisitor"
ANSWER_CLIENT_PROVIDER = "openai"
ANSWER_CLIENT_OPTIONS = {
    "base_url": "https://openrouter.ai/api/v1",
    "model": "deepseek/deepseek-chat",
    "temperature": 0.0,
}

# The canonical flat refusal, the only copy. bot.py's fallback and its flat
# path use it; evals/run_eval.py REFUSAL_MARKERS carry its phrases.
# 0.4.0 (prod report B6, fault 2): the earlier sentence asked whether the
# reader was "looking for something not in the library" even when the book was
# in it. This one makes no claim about the library; it says what was found.
FLAT_REFUSAL_TEMPLATE = (
    "The extracts found for this question do not address it. "
    "The library holds {available_books}; try naming a verse."
)

# The sentence the flat path's prompt still tells the model to reply with
# (bot.py, the GillSignature instructions). The prompt is left unchanged: a
# prompt edit can move what passes as verbatim and needs a before-and-after
# comparison. bot.py maps a reply carrying it to FLAT_REFUSAL_TEMPLATE, so a
# reader never sees it.
PROMPT_FLAT_REFUSAL_MARK = "I regret that the provided extracts"

_SID_RE = re.compile(r"[A-Z0-9_]+_S\d+")


def structured_enabled() -> bool:
    """Read the flag per call, not at import.

    Per-call so a single running backend can serve the before-and-after eval without a
    restart, and so flipping it in production is a config change rather than a deploy.
    """
    return os.getenv("GILL_STRUCTURED_ANSWER", "").strip().lower() in ("1", "true", "yes", "on")


def _norm_sid(raw: str) -> str:
    """'[MATTHEW_26_28_S01]' / 'matthew_26_28_s01' -> '[MATTHEW_26_28_S01]'."""
    m = _SID_RE.search((raw or "").upper())
    return f"[{m.group(0)}]" if m else ""


def answer_key(signed_in: bool) -> Optional[str]:
    """Signed-in: OPENROUTER_API_KEY. Anonymous: OPENROUTER_API_KEY_ANON, or
    OPENROUTER_API_KEY when it is unset -- the same fallback as main.py's lm_anon,
    whose startup line "Dual Keys Active: False" says when it applies."""
    main = os.getenv("OPENROUTER_API_KEY")
    if signed_in:
        return main
    return os.getenv("OPENROUTER_API_KEY_ANON") or main


def answer_client(signed_in: bool) -> ClientRegistry:
    cr = ClientRegistry()
    cr.add_llm_client(ANSWER_CLIENT_NAME, ANSWER_CLIENT_PROVIDER,
                      dict(ANSWER_CLIENT_OPTIONS, api_key=answer_key(signed_in)))
    cr.set_primary(ANSWER_CLIENT_NAME)
    return cr


def generate(context: str, question: str, available_books: str, *,
             signed_in: bool,
             baml_options: Optional[Dict[str, Any]] = None) -> GillAnswer:
    """The OpenRouter call, with the visitor's own key (RULING_20261220y item 2).
    Run async and cancelled at the search's deadline (answer_deadline, ruling
    20261220r).

    `signed_in` has no default: a caller that does not say which visitor this is
    fails here rather than spending a key it did not choose. `baml_options` is
    for tests that point the client at a stand-in server; it must carry its own
    client_registry, because without one the call would fall back to
    GillAnswerLM, which spends the signed-in key."""
    if baml_options is None:
        baml_options = {"client_registry": answer_client(signed_in)}
    elif "client_registry" not in baml_options:
        raise ValueError("baml_options without a client_registry would spend the signed-in key")
    return answer_deadline.run_bounded(
        lambda: baml_async.GenerateGillAnswer(
            context=context, question=question, available_books=available_books,
            baml_options=baml_options),
        "OpenRouter structured answer (BAML)")


# --------------------------------------------------------------------------
# Structural gates
# --------------------------------------------------------------------------

def _check_phrase(p: Zone2Phrase, idx: int, where: str, valid_sids: set) -> List[str]:
    v: List[str] = []
    has_gill = bool((p.gill_quote or "").strip())
    has_scripture = bool((p.scripture_quote or "").strip())
    if has_gill and has_scripture:
        v.append(f"{where}[{idx}]: both gill_quote and scripture_quote populated")
    if not has_gill and not has_scripture:
        v.append(f"{where}[{idx}]: neither gill_quote nor scripture_quote populated")
    sid = _norm_sid(p.sentence_id)
    if not sid:
        v.append(f"{where}[{idx}]: sentence_id {p.sentence_id!r} is not a Sentence ID")
    elif valid_sids and sid not in valid_sids:
        # Not in the context = fabricated or guessed. The DSPy path can only catch this
        # after the fact by regex-scraping prose; here it is a field comparison.
        v.append(f"{where}[{idx}]: sentence_id {sid} was not in the retrieved context")
    return v


def check_structure(ans: GillAnswer, valid_sids: Optional[set] = None) -> List[str]:
    """Return a list of structural violations. Empty list == structurally sound.

    A violation is a FLAG, not a crash: the caller renders anyway and records the flag,
    because a structurally odd answer that still quotes Gill correctly is better for the
    reader than an error screen. What the flags buy is that the oddity is visible.
    """
    valid_sids = valid_sids or set()
    v: List[str] = []

    has_phrases = bool(ans.phrases)
    has_refusal = ans.refusal is not None
    if has_phrases and has_refusal:
        v.append("both phrases and refusal populated (exactly one is allowed)")
    if not has_phrases and not has_refusal:
        v.append("neither phrases nor refusal populated")

    for i, p in enumerate(ans.phrases or []):
        v.extend(_check_phrase(p, i, "phrases", valid_sids))

    r: Optional[GillRefusal] = ans.refusal
    if r is not None:
        mode = (r.mode or "").strip().lower()
        if mode not in ("flat", "informative"):
            v.append(f"refusal.mode {r.mode!r} is neither 'flat' nor 'informative'")
        if not (r.gap_statement or "").strip():
            v.append("refusal.gap_statement is empty")
        adj = r.adjacent_phrases or []
        if mode == "informative" and not adj:
            v.append("refusal.mode='informative' with no adjacent_phrases")
        if mode == "flat" and adj:
            v.append(f"refusal.mode='flat' with {len(adj)} adjacent_phrases")
        for i, p in enumerate(adj):
            v.extend(_check_phrase(p, i, "refusal.adjacent_phrases", valid_sids))
            # The 2026-07-12 refusal-path fix, now a field check rather than a prose
            # heuristic: adjacent material must be Gill's own commentary, never the
            # Scripture verse he is about to comment on.
            if (p.scripture_quote or "").strip() and not (p.gill_quote or "").strip():
                v.append(
                    f"refusal.adjacent_phrases[{i}]: Scripture surfaced as adjacent "
                    "material (GILL-ONLY constraint)"
                )
    return v


# --------------------------------------------------------------------------
# Renderer
# --------------------------------------------------------------------------

def _render_phrase(p: Zone2Phrase) -> str:
    quote = (p.gill_quote or p.scripture_quote or "").strip()
    # The model is told not to include the wrapping quote marks; strip them if it did
    # anyway, so the rendered text never doubles them.
    if len(quote) >= 2 and quote[0] in '"“”' and quote[-1] in '"“”':
        quote = quote[1:-1].strip()
    framing = (p.framing or "").strip()
    sid = _norm_sid(p.sentence_id) or p.sentence_id
    if not quote:
        return framing
    body = f'"{quote}" {sid}'
    return f"{framing} {body}".strip() if framing else body


def render(
    ans: GillAnswer, available_books: str, scripture_sids: Optional[set] = None
) -> Tuple[str, List[str], Dict[str, Any]]:
    """Typed answer -> (prose, citations, meta).

    `meta` carries what the structured path knows and the prose cannot express:
    the zone3 sinkhole, the refusal mode, and the structural flags.
    """
    parts: List[str] = []
    citations: List[str] = []
    marked = set(scripture_sids or ())
    # SIDs printed beside a quoted phrase that never enter `citations`: the SIDs of
    # scripture_quote phrases, and of gill_quote phrases on a marked SID.
    quote_only_sids: set = set()

    def emit(phrases: List[Zone2Phrase]) -> None:
        for p in phrases:
            parts.append(_render_phrase(p))
            sid = _norm_sid(p.sentence_id)
            rendered_quote = (p.gill_quote or p.scripture_quote or "").strip()
            if len(rendered_quote) >= 2 and rendered_quote[0] in '"“”' and rendered_quote[-1] in '"“”':
                rendered_quote = rendered_quote[1:-1].strip()
            shows_sid = bool(sid and rendered_quote)  # _render_phrase prints a SID only with a quote
            if shows_sid and not ((p.gill_quote or "").strip() and sid not in marked):
                quote_only_sids.add(sid)
            # Only Gill quotes claim a Gill citation. A Scripture quote is rendered with
            # its SID for the reader's navigation but does not enter the citation list,
            # so it can never stand in for having quoted Gill. That substitution is the
            # Garden of Eden failure.
            # A gill_quote on a sentence the context marked Scripture (by content,
            # backend/scripture_marks.py) is the verse, so it is treated as a
            # scripture_quote here too.
            if sid and sid in marked:
                continue
            if sid and (p.gill_quote or "").strip() and sid not in citations:
                citations.append(sid)

    r = ans.refusal
    if r is not None and (r.mode or "").strip().lower() == "flat":
        # Deterministic wording, code-owned. The model's gap_statement is logged, not shown.
        prose = FLAT_REFUSAL_TEMPLATE.format(available_books=available_books)
        return prose, [], {
            "refusal_mode": "flat",
            "model_gap_statement": (r.gap_statement or "").strip(),
            "zone3_notes": ans.zone3_notes or "",
            "zone1_interpretation": ans.zone1_interpretation or "",
            "scripture_quote_sids": [],
        }

    if (ans.zone1_interpretation or "").strip():
        parts.append(ans.zone1_interpretation.strip())

    if r is not None:
        parts.append((r.gap_statement or "").strip())
        emit(r.adjacent_phrases or [])
        mode = (r.mode or "").strip().lower() or "informative"
    else:
        emit(ans.phrases or [])
        mode = ""

    prose = "\n\n".join(p for p in parts if p)
    return prose, citations, {
        "refusal_mode": mode,
        "model_gap_statement": (r.gap_statement or "").strip() if r else "",
        "zone3_notes": ans.zone3_notes or "",
        "zone1_interpretation": ans.zone1_interpretation or "",
        # Quoted-phrase SIDs that claim no Gill citation (see emit). bot uses them so a
        # verbatim KJV phrase beside a Gill sentence's SID is not read as an unquoted citation.
        "scripture_quote_sids": sorted(quote_only_sids - set(citations)),
    }


def to_payload(ans: GillAnswer) -> Dict[str, Any]:
    """The structured object as plain dicts, for the trace and the future gutter UI.

    `zone3_notes` is deliberately present here — this payload goes to logs and traces,
    never to the rendered answer. Anything rendering this to a user must drop that key.
    """
    def ph(p: Zone2Phrase) -> Dict[str, Any]:
        return {
            "framing": p.framing,
            "gill_quote": p.gill_quote,
            "scripture_quote": p.scripture_quote,
            "sentence_id": _norm_sid(p.sentence_id) or p.sentence_id,
        }

    out: Dict[str, Any] = {
        "reasoning": ans.reasoning,
        "zone1_interpretation": ans.zone1_interpretation,
        "phrases": [ph(p) for p in (ans.phrases or [])],
        "zone3_notes": ans.zone3_notes,
        "refusal": None,
    }
    if ans.refusal is not None:
        out["refusal"] = {
            "mode": ans.refusal.mode,
            "gap_statement": ans.refusal.gap_statement,
            "adjacent_phrases": [ph(p) for p in (ans.refusal.adjacent_phrases or [])],
        }
    return out
