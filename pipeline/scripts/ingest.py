#!/usr/bin/env python3
"""
Weaviate Ingestion Pipeline for Gill Commentary.

This script processes aligned commentary pages and ingests them into Weaviate with:
- Fuzzy slicing to extract verse-specific commentary
- Handling of spanning verses across pages
- Sentence segmentation using NLTK
- Entity extraction via BAML
- Footnote extraction and resolution
- Knowledge graph construction
"""

import os
import sys
import time
import json
import hashlib
import logging
import re
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
from sentence_splitter import ABBREVIATIONS, load_tokenizer, split_sentences
from rapidfuzz import fuzz, process as fuzz_process
import requests
import weaviate
import weaviate.classes as wvc

def get_ollama_embedding(text: str, url: str = "http://localhost:11434/api/embeddings", model_name: str = "qwen3-embedding") -> list[float]:
    """Fetches an embedding vector from the local Ollama instance."""
    payload = {
        "model": model_name,
        "prompt": text
    }
    response = requests.post(url, json=payload, timeout=30)
    response.raise_for_status()
    vec = response.json().get("embedding", [])
    if not vec:
        raise ValueError(f"Ollama model '{model_name}' returned empty embedding.")
    return vec

from dotenv import load_dotenv
import networkx as nx
import matplotlib.pyplot as plt


# Import BAML client
from baml_client.sync_client import b
from baml_py.errors import BamlError

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('ingestion.log', encoding='utf-8')
    ]
)


_LINE_END_HYPHEN_RE = re.compile(
    # A verse heading after the break is never closed up onto the word before it.
    r'(?<=[^\W\d_])-[ \t]*\s*\n\s*(?=[^\W\d_])(?!(?i:ver(?:se)?)\.?\s*\d)'
)


def close_line_end_hyphens(text: str) -> Tuple[str, List[str]]:
    """Close up a letter, one hyphen, a line break and a letter, keeping the hyphen.

    The hyphen is never removed and the joined spelling is never chosen here.
    Returns the new text and one "before-after" entry per place closed.
    """
    places: List[str] = []

    def _close(match):
        start = match.start()
        before = re.search(r'[^\W\d_]+$', text[max(0, start - 200):start])
        after = re.match(r'[^\W\d_]+', text[match.end():match.end() + 200])
        places.append(
            (before.group(0) if before else '') + '-' + (after.group(0) if after else '')
        )
        return '-'

    return _LINE_END_HYPHEN_RE.sub(_close, text), places


# A note mark label: digits, or ONE letter of the printer's 24-letter set (a-z without j and v).
_MARK_LABEL = r'(?:\d+|[a-ik-uw-z])'


class NoteLabelRefused(ValueError):
    """A repeated or mixed letter label is refused, not chosen (Lane A1, F47; Lane B's form 20261225, guards 1-2).

    Applies to LETTER labels only: digit labels restart on every page, so a chunk that
    crosses a page often has [^1] twice, and that stays as it was.
    """


def _page_label_guards(page_md: str, labels_in_text, where: str) -> None:
    """R1 (a letter defined twice on the page) and R3 (digit and letter labels on one page)."""
    defined = [num for num, _d, _c in page_footnote_blocks(page_md)] if page_md else []
    letters = [n for n in defined if not n.isdigit()]
    for n in set(letters):
        if letters.count(n) > 1:
            raise NoteLabelRefused(f"letter note label [{n}] is defined twice on the {where}")
    labels = set(defined) | set(labels_in_text)
    if any(n.isdigit() for n in labels) and any(not n.isdigit() for n in labels):
        raise NoteLabelRefused(f"digit and letter note labels are mixed on the {where}")


def _footnote_def_match(line: str):
    """Match a footnote definition line: group 1 is the label (digits or one letter), group 2 the first text."""
    return re.match(r'^[ \t]*\[\^(' + _MARK_LABEL + r')\]:[ \t]*(.*)', line)


def _footnote_block_stops(line: str) -> bool:
    """True when `line` ends a footnote block and stays in the body: an HTML
    comment, a bracketed marker with a colon (such as a star marker), a verse
    heading, or a Markdown heading. (A definition line is checked separately.)

    Stated limit, not solved here: a printer's signature or running head under a
    definition (a short line of one or two letters) still joins the note.
    """
    return bool(
        re.match(r'^\s*<!--', line)
        or re.match(r'^\s*\[[^\]]*\]:', line)
        or re.match(r'^\s*(\*\*)?ver(se)?\.?\s*\d', line, flags=re.IGNORECASE)
        or re.match(r'^\s*#', line)
    )


def _strip_footnote_comments(text: str) -> str:
    """Remove HTML comments from note text and tidy the spaces left behind."""
    if "<!--" not in text:
        return text
    text = re.sub(r'<!--.*?-->', ' ', text, flags=re.DOTALL)
    return re.sub(r' {2,}', ' ', text).strip()


def _join_footnote_pieces(pieces: List[str]) -> str:
    """Join stripped pieces with one space; a letter + '-' at the end of a piece
    followed by a letter at the start of the next joins with no space."""
    out = ""
    for piece in pieces:
        if not piece:
            continue
        if not out:
            out = piece
        elif len(out) >= 2 and out[-1] == "-" and out[-2].isalpha() and piece[0].isalpha():
            out += piece
        else:
            out += " " + piece
    return out


def page_footnote_blocks(page_md: str) -> List[Tuple[str, str, List[str]]]:
    """Footnote definitions of ONE page: (number, definition text, continuation lines).

    A continuation line is a line directly after the definition line, up to the
    first line that is blank (spaces, tabs, carriage returns only), is another
    definition line, is a stop line (see _footnote_block_stops; it stays in the
    body), or the end of the page. HTML comments inside the note text are removed.
    """
    lines = page_md.split("\n")
    blocks: List[Tuple[str, str, List[str]]] = []
    i = 0
    while i < len(lines):
        m = _footnote_def_match(lines[i])
        if not m:
            i += 1
            continue
        cont: List[str] = []
        j = i + 1
        while j < len(lines):
            if (lines[j].strip(" \t\r") == "" or _footnote_def_match(lines[j])
                    or _footnote_block_stops(lines[j])):
                break
            cont.append(lines[j])
            j += 1
        pieces = [m.group(2).strip(" \t\r")] + [c.strip(" \t\r") for c in cont]
        blocks.append((m.group(1), _strip_footnote_comments(_join_footnote_pieces(pieces)), cont))
        i = j
    return blocks


def strip_footnote_continuations(text: str, pages: Tuple[str, ...]) -> str:
    """Remove continuation lines of footnote definitions from `text`.

    After a definition line for number N, following lines are removed while each
    one equals, in order, the continuation lines of a block for N on one of
    `pages` (the block whose first continuation matches). Nothing else is removed.
    """
    candidates: Dict[str, List[List[str]]] = {}
    for page in pages:
        for num, _defn, cont in page_footnote_blocks(page):
            if cont:
                candidates.setdefault(num, []).append([c.strip() for c in cont])
    if not candidates:
        return text
    lines = text.split("\n")
    out: List[str] = []
    i = 0
    while i < len(lines):
        out.append(lines[i])
        m = _footnote_def_match(lines[i])
        i += 1
        if not m or m.group(1) not in candidates or i >= len(lines):
            continue
        for expected in candidates[m.group(1)]:
            if lines[i].strip() == expected[0]:
                k = 0
                while k < len(expected) and i < len(lines) and lines[i].strip() == expected[k]:
                    i += 1
                    k += 1
                break
    return "\n".join(out)


def split_lemma(full_text: str) -> Tuple[str, str]:
    """Split the verse heading (lemma) from the text after it.

    The lemma runs from the start of the first line up to the first "]" that is
    not the closing bracket of a footnote mark [^N]. A whole mark is passed over
    as a unit. Returns (lemma_text, rest).

    If the first line has no such "]", the old rule is kept unchanged: the lemma
    ends at the first "]" on the first line, even a mark's, and with none there is
    no lemma. Only the proven fault (a mark before the heading's own "]") changes.
    """
    # A "[" that opens a whole mark [^N] can only be consumed as that mark.
    mark = r'\[\^' + _MARK_LABEL + r'\]'
    match = re.match(r'^((?:' + mark + r'|(?!' + mark + r')[^\]\n])*?\])\s*', full_text)
    if not match:
        match = re.match(r'^(.*?\])\s*', full_text)
    if not match:
        return "", full_text
    return match.group(1), full_text[match.end():]


MAX_CONTINUATION_PAGES = 8


def continuation_page_numbers(page_num, last_n):
    """Page numbers P+2 .. P+last_n whose markdown joins the context (empty if last_n < 2)."""
    return [page_num + k for k in range(2, last_n + 1)]


def continuation_scan_entries(volume, page_num, continuation_pages):
    """Scan-data entries for the pages after P; continuation_pages is [(n, boxes), ...]."""
    entries = []
    for cont_n, boxes in continuation_pages:
        if not boxes:
            continue
        entries.append({"vol": volume, "page": page_num + cont_n, "boxes": boxes})
    return entries


def split_text_by_pages(text, page_texts):
    """Cut text at the page boundaries of "\n".join(page_texts) (F27).

    Returns [(page_index, segment), ...], non-empty segments only, in order;
    page_index 0 is page P. The segments joined back give text exactly. The anchor
    is the first 50 characters of text, as in extract_footnotes; if it is not
    found, the whole text is taken to be on page 0.
    """
    context = "\n".join(page_texts)
    pos = context.find(text[:50])
    if pos == -1:
        return [(0, text)]
    starts = []
    offset = 0
    for page_text in page_texts:
        starts.append(offset)
        offset += len(page_text) + 1
    cuts = [0]
    for start in starts[1:]:
        cuts.append(min(max(start - pos, 0), len(text)))
    cuts.append(len(text))
    segments = []
    for index in range(len(page_texts)):
        segment = text[cuts[index]:cuts[index + 1]]
        if segment:
            segments.append((index, segment))
    return segments


def footnotes_across_pages(extract_footnotes, text_segments, page_texts):
    """Footnotes for a text that runs over three or more pages (F27).

    text_segments comes from split_text_by_pages. The part on pages 0 and 1 goes to
    extract_footnotes with those two pages, as before; each later segment is looked up
    on its own page only, because footnote numbers restart on every page.
    """
    early_text = "".join(seg for idx, seg in text_segments if idx <= 1)
    # A repeated or mixed letter label is refused, not chosen (Lane A1, F47; Lane B's form 20261225, guards 1-2)
    seen_letters: Dict[str, int] = {}
    for page_index, segment in text_segments:
        for ref in re.findall(r'\[\^(' + _MARK_LABEL + r')\](?!:)', segment):
            if ref.isdigit():
                continue
            if ref in seen_letters:
                if seen_letters[ref] == page_index:
                    raise NoteLabelRefused(
                        f"letter note mark [{ref}] is in the text twice on page {page_index} "
                        f"of the chunk (0 = the page it starts on)")
                raise NoteLabelRefused(
                    f"letter note mark [{ref}] is in the text on page {seen_letters[ref]} and "
                    f"page {page_index} of the chunk (0 = the page it starts on)")
            seen_letters[ref] = page_index
    footnotes = list(extract_footnotes(early_text, page_texts[0], page_texts[1]))
    for page_index, segment in text_segments:
        if page_index >= 2:
            footnotes += extract_footnotes(segment, page_texts[page_index], "")
    return footnotes


def sentence_pages(raw_text, text_segments, sentences):
    """Page index (0 is page P) on which each sentence starts, or None (F45).

    raw_text is the verse text before clean_text; text_segments is the return of
    split_text_by_pages for it; sentences is process_sentences's list of dicts.
    Returns a list the length of sentences. Every entry is None if the segments do
    not join back to raw_text. Matching is on whitespace-collapsed text (clean_text
    joins lines): a sentence is located by its first 30 characters, searched forward
    from the end of the previous match; no shorter key is tried (None if not found).
    """
    if not text_segments or "".join(seg for _, seg in text_segments) != raw_text:
        return [None] * len(sentences)
    starts = []
    offset = 0
    for page_index, segment in text_segments:
        starts.append((offset, page_index))
        offset += len(segment)
    collapsed_chars = []
    raw_index = []  # collapsed position -> index in raw_text
    previous_space = False
    for i, ch in enumerate(raw_text):
        if ch.isspace():
            if previous_space:
                continue
            collapsed_chars.append(" ")
            previous_space = True
        else:
            collapsed_chars.append(ch)
            previous_space = False
        raw_index.append(i)
    collapsed = "".join(collapsed_chars)
    result = []
    cursor = 0
    for sentence in sentences:
        full = " ".join(sentence["text"].split())
        key = full[:30]
        if not key:
            result.append(None)
            continue
        c = collapsed.find(key, cursor)
        if c == -1:
            result.append(None)
            continue
        cursor = c + len(full) if collapsed.startswith(full, c) else c + len(key)
        pos = raw_index[c]
        found = None
        for start, page_index in starts:
            if start <= pos:
                found = page_index
        result.append(found)
    return result


def split_is_sure(raw_text, page_texts):
    """True only if the 50-character anchor of raw_text is in the joined page texts exactly once (F45).

    split_text_by_pages cuts at the first place that anchor is found, and takes the
    whole text to be on page 0 when it is not found. Neither is a place to stamp a page.
    Overlapping occurrences count.
    """
    anchor = raw_text[:50]
    if not anchor:
        return False
    context = "\n".join(page_texts)
    first = context.find(anchor)
    if first == -1:
        return False
    return context.find(anchor, first + 1) == -1


def stamp_sentence_pages(sentence_data, ks, page_num, n_pages):
    """Set s["page"] = page_num + k for each sentence whose k is an int in 0 <= k < n_pages (F45).

    Returns (located, not_located). A sentence with any other k gets no "page" key.
    """
    located = 0
    not_located = 0
    for s, k in zip(sentence_data, ks):
        if isinstance(k, int) and not isinstance(k, bool) and 0 <= k < n_pages:
            s["page"] = page_num + k
            located += 1
        else:
            not_located += 1
    return located, not_located


def plan_continuation(verse_ref, load_page_alignments, max_pages=MAX_CONTINUATION_PAGES, page_num=None):
    """Walk the pages after page P to find where verse_ref ends (F27).

    load_page_alignments(n) returns the alignment list of page P+n ([] if none).
    Each page is read exactly as the old single-page loop read page P+1. The walk
    moves on only when the page held a continuation record and no record of a
    different verse (a whole-page continuation).
    """
    pages = []
    stop_phrase = None
    end_fallback = None
    last_n = 0
    truncated = False
    for n in range(1, max_pages + 1):
        page_alignments = load_page_alignments(n)
        if not page_alignments:
            break
        page_boxes = None
        held_continuation = False
        held_other_verse = False
        for next_align in page_alignments:
            if next_align.get("verse_ref") == verse_ref:
                held_continuation = True
                nb = next_align.get("boxes") or next_align.get("highlight_box")
                if nb:
                    if isinstance(nb, list) and len(nb) > 0 and isinstance(nb[0], list):
                        page_boxes = nb
                    elif isinstance(nb, dict):
                        page_boxes = [nb]
                    elif isinstance(nb, list):
                        page_boxes = nb
                if next_align.get("end_phrase"):
                    end_fallback = next_align.get("end_phrase")
                    logging.info(f"  extended end_fallback for {verse_ref} to page +{n}")
            if next_align.get("verse_ref") != verse_ref:
                held_other_verse = True
                if not stop_phrase:
                    stop_phrase = next_align.get("start_phrase")
                    if stop_phrase:
                        last_n = n
        if held_continuation:
            pages.append((n, page_boxes))
            last_n = n
        if held_continuation and not held_other_verse:
            if n == max_pages:
                first_lost = (page_num + max_pages + 1) if page_num is not None else f"P+{max_pages + 1}"
                logging.error(
                    f"Verse {verse_ref} still continues after {max_pages} pages; "
                    f"the text from page {first_lost} on will not be stored")
                truncated = True
                break
            continue
        break
    return {"pages": pages, "stop_phrase": stop_phrase,
            "end_fallback": end_fallback, "last_n": last_n, "truncated": truncated}


def chunk_uuid_key(verse_ref, volume, page_number, index):
    """Identity of one stored chunk: the verse label alone is not unique.

    Two records can share a verse_ref on different pages, in different volumes,
    or twice on one page (index is the record's position in the page's alignment list).
    """
    return {"verse_ref": verse_ref, "volume": volume, "page_number": page_number, "index": index}


def _load_collection_names_module():
    """Load backend/collection_names.py by path (standard library only; the
    backend directory is not a package and is not on sys.path here)."""
    import importlib.util
    path = Path(__file__).resolve().parents[2] / "backend" / "collection_names.py"
    spec = importlib.util.spec_from_file_location("gya_collection_names", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_collection_names_mod = _load_collection_names_module()
CollectionSettingError = _collection_names_mod.CollectionSettingError
collection_names = _collection_names_mod.collection_names
CHUNK_ENV = _collection_names_mod.CHUNK_ENV
ENTITY_ENV = _collection_names_mod.ENTITY_ENV


def check_named_collections(client, chunk_name: str, entity_name: str) -> None:
    """Refuse (CollectionSettingError) unless both collections exist and the
    chunk collection's mentions_entity link targets exactly entity_name.
    Read-only; called before any write, and only when a name was set."""
    for name in (chunk_name, entity_name):
        if not client.collections.exists(name):
            raise CollectionSettingError(
                "collection %r does not exist in Weaviate" % name)
    cfg = client.collections.get(chunk_name).config.get()
    targets = [list(ref.target_collections) for ref in cfg.references
               if ref.name == "mentions_entity"]
    if targets != [[entity_name]]:
        raise CollectionSettingError(
            "collection %r: its mentions_entity link aims at %r, but the entity "
            "collection is %r (%s / %s); refusing to write"
            % (chunk_name, targets, entity_name, CHUNK_ENV, ENTITY_ENV))

def entity_cache_key(verse_ref: str, text: str) -> str:
    """Cache key for a page's entity cache: the verse label plus the full SHA-256 of the text."""
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"{verse_ref}|sha256:{h}"


def cached_entities(cache: dict, verse_ref: str, text: str):
    """Return the cached entities for exactly this verse_ref and text, else None.

    A bare legacy key (verse_ref alone, no "|sha256:") is never used.
    """
    key = entity_cache_key(verse_ref, text)
    if key in cache:
        return cache[key]
    return None


def recycled_entity_uuids(recycle_map: dict, verse_ref: str, content: str):
    """Return the stored entity uuids for (verse_ref, content), or None if the text changed or is absent."""
    return recycle_map.get((verse_ref, content))


class GillIngestionEngine:
    """Orchestrates the ingestion of Gill Commentary into Weaviate."""

    def __init__(self, weaviate_host: str = "localhost", weaviate_port: int = 80, ollama_url: str = "http://localhost:11434/api/embeddings", ollama_model: str = "qwen3-embedding"):
        """Initialize the ingestion engine."""
        load_tokenizer()  # a missing or wrong punkt_tab stops here, before any connection to Weaviate
        # Names first: a refused setting stops here, before any connection.
        chunk_name, entity_name = collection_names(os.environ)
        print(f"Weaviate collections: chunks={chunk_name} entities={entity_name}")
        # Connect to Weaviate with env var support
        weaviate_url = os.getenv("WEAVIATE_URL")
        weaviate_api_key = os.getenv("WEAVIATE_API_KEY")
        
        # Prepare headers for modules
        headers = {}
        if os.getenv("OPENROUTER_API_KEY"):
            headers["X-OpenAI-Api-Key"] = os.getenv("OPENROUTER_API_KEY")
            headers["X-OpenAI-BaseURL"] = "https://openrouter.ai/api/v1"
            
        if weaviate_url:
            logging.info(f"Connecting to Weaviate at {weaviate_url}")
            
            http_host = weaviate_url.replace("http://", "").replace("https://", "").split(":")[0]
            http_port = int(weaviate_url.split(":")[-1]) if ":" in weaviate_url else 80
            
            # Allow gRPC override
            grpc_host = os.getenv("WEAVIATE_GRPC_HOST", http_host)
            grpc_port = int(os.getenv("WEAVIATE_GRPC_PORT", "50051"))
            
            logging.info(f"gRPC Target: {grpc_host}:{grpc_port}")

            self.client = weaviate.connect_to_custom(
                http_host=http_host,
                http_port=http_port,
                http_secure=weaviate_url.startswith("https"),
                grpc_host=grpc_host,
                grpc_port=grpc_port,
                grpc_secure=weaviate_url.startswith("https"),
                headers=headers,
                auth_credentials=weaviate.auth.AuthApiKey(weaviate_api_key) if weaviate_api_key else None,
                skip_init_checks=True # Often needed for complex network setups
            )
        else:
            self.client = weaviate.connect_to_local(
                host=weaviate_host,
                port=weaviate_port,
                grpc_port=50051,
                headers=headers
            )
            
        self.ollama_url = ollama_url
        self.ollama_model = ollama_model
        self.sentences_located = 0  # F45 run totals
        self.sentences_not_located = 0
            
        # Get collection references
        if CHUNK_ENV in os.environ or ENTITY_ENV in os.environ:
            try:
                check_named_collections(self.client, chunk_name, entity_name)
            except Exception:
                self.client.close()
                raise
        self.entities = self.client.collections.get(entity_name)
        self.chunks = self.client.collections.get(chunk_name)
        
        # Cache for entity deduplication
        self.entity_cache: Dict[Tuple[str, str], str] = {}  # (name, category) -> UUID
        
        self.has_failures = False
        self.note_label_refusals: List[str] = []

        logging.info(f"Connected to Weaviate")
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.client:
            self.client.close()
    
    def parse_page_info(self, page_name: str, volume_override: int = None) -> Tuple[int, int]:
        """Parse volume and page number from filename."""
        if volume_override:
             # If override is provided, use it for volume, parse page num from name
             parts = page_name.split("_")
             if len(parts) >= 1:
                 # page100_image1 -> page100 -> 100
                 # Try to extract number from first part
                 try:
                     page_str = parts[0].replace("page", "")
                     return volume_override, int(page_str)
                 except:
                     pass

        # Try parsing standard formats
        parts = page_name.split("_")
        
        # Case 1: vol1_page100_image1 (New standardized format)
        if len(parts) >= 3 and parts[0].startswith("vol") and "page" in parts[1]:
            try:
                extracted_vol = int(parts[0].replace("vol", ""))
                extracted_page = int(parts[1].replace("page", ""))
                # Prefer override if given, else extracted
                return (volume_override if volume_override else extracted_vol), extracted_page
            except:
                pass

        # Case 2: page100_image1 (Legacy format)
        if len(parts) >= 2 and "page" in parts[0]:
            try:
                page_num = int(parts[0].replace("page", ""))
                extracted_vol = 1
                if "image" in parts[1]:
                    try:
                        extracted_vol = int(parts[1].replace("image", "").replace(".png", ""))
                    except:
                        pass
                return (volume_override if volume_override else extracted_vol), page_num
            except:
                pass

        # Default fallback
        logging.warning(f"Could not parse volume/page from {page_name}. Defaulting to (Volume 1, Page 0) unless overridden.")
        return (volume_override if volume_override else 1), 0
    
    def load_adjacent_markdown(self, page_name: str, qwen_dir: Path) -> Tuple[str, str, str]:
        """
        Load current page and adjacent pages for cross-page verse handling.
        Prioritizes _normalized.md files if they exist, falling back to .md.
        """
        def load_file(p_name: str) -> str:
            # Try normalized first
            norm_path = qwen_dir / f"{p_name}_normalized.md"
            if norm_path.exists():
                with open(norm_path, 'r', encoding='utf-8') as f:
                    return f.read()
            
            # Fallback to raw
            raw_path = qwen_dir / f"{p_name}.md"
            if raw_path.exists():
                with open(raw_path, 'r', encoding='utf-8') as f:
                    return f.read()
            return ""

        # Parse page number
        volume, page_num = self.parse_page_info(page_name)
        
        # Load pages
        current_md = load_file(page_name)
        
        prev_page_name = f"page{page_num - 1}_image{volume}"
        prev_md = load_file(prev_page_name)
        
        next_page_name = f"page{page_num + 1}_image{volume}"
        next_md = load_file(next_page_name)
        
        return prev_md, current_md, next_md

    def find_phrase_index(self, text: str, phrase: str, start_search_idx: int = 0) -> int:
        """Find the starting index of a fuzzy match for a phrase."""
        if not phrase:
            return -1
            
        remaining_text = text[start_search_idx:]
        if not remaining_text:
            return -1
            
        # Use rapidfuzz alignment for O(N) matching
        alignment = fuzz.partial_ratio_alignment(phrase.lower(), remaining_text.lower())
        
        if alignment and alignment.score >= 80:
            return start_search_idx + alignment.dest_start
            
        return -1

    def slice_verse_text(self, full_text: str, start_phrase: str, stop_phrase: Optional[str], end_fallback: str) -> Optional[str]:
        """
        Extract text from start_phrase to stop_phrase (start of next verse).
        If stop_phrase is None, uses end_fallback (end of current verse from alignment).
        """
        # Find Start
        start_idx = self.find_phrase_index(full_text, start_phrase)
        if start_idx == -1:
            logging.warning(f"Could not find start phrase: {start_phrase[:30]}...")
            return None
            
        # Find Stop
        end_idx = -1
        if stop_phrase:
            # Look for stop phrase AFTER start phrase
            # We want to stop AT the stop phrase (start of next verse), so we don't include it.
            # But duplicate headers happen? Assume next match is correct.
            next_verse_start_idx = self.find_phrase_index(full_text, stop_phrase, start_search_idx=start_idx + len(start_phrase))
            if next_verse_start_idx != -1:
                end_idx = next_verse_start_idx
            
        if end_idx == -1:
            # Fallback: Use alignment end phrase
             # Look for end phrase
             match_end_idx = self.find_phrase_index(full_text, end_fallback, start_search_idx=start_idx)
             if match_end_idx != -1:
                 # Include the end phrase
                 end_idx = match_end_idx + len(end_fallback)
             else:
                 # Last resort: Take a reasonable chunk? Or fail.
                 # Failing is better than hallucinating.
                 # But if we found start, maybe take lines?
                 pass

        if end_idx != -1 and end_idx > start_idx:
            extracted = full_text[start_idx:end_idx].strip()
            return extracted
            
        return None

    def extract_footnotes(self, text: str, current_md: str, next_md: str = "") -> List[str]:
        """
        Extract footnote definitions for references found in the text.
        
        For spanning verses, we need to determine which PAGE each reference is on,
        since footnote IDs reset per-page in the original work.
        
        Strategy:
        1. Find where current_md ends in the merged context
        2. For each ref in `text`, find its position
        3. If ref appears in portion from current_md -> search current_md for definition
        4. If ref appears in portion from next_md -> search next_md for definition
        """
        # Find refs like [^1], [^12] but NOT followed by a colon (which would indicate a definition)
        # Note numbers restart on each page, so one note is kept per (page, number).
        # Determine page boundary in the merged text
        # We search `text` against both pages to determine affinity
        current_boundary = len(current_md)
        merged_context = current_md + "\n" + next_md

        # Find this reference's position in the merged context
        # Use fuzzy matching since text was sliced from merged context
        ref_pos_in_merged = merged_context.find(text[:50])  # Use start of text as anchor
        if ref_pos_in_merged == -1:
            ref_pos_in_merged = 0

        seen = set()
        letter_places: Dict[str, bool] = {}
        current_refs = []
        next_refs = []
        for ref_match in re.finditer(r'\[\^(' + _MARK_LABEL + r')\](?!:)', text):
            ref = ref_match.group(1)
            on_next = (ref_pos_in_merged + ref_match.start()) >= current_boundary
            # A repeated or mixed letter label is refused, not chosen (Lane A1, F47; Lane B's form 20261225, guards 1-2)
            if not ref.isdigit() and ref in letter_places:
                prev = letter_places[ref]
                raise NoteLabelRefused(
                    f"letter note mark [{ref}] is in the text twice, on the "
                    f"{'next' if prev else 'current'} page and on the {'next' if on_next else 'current'} page")
            if not ref.isdigit():
                letter_places[ref] = on_next
            if (on_next, ref) in seen:
                continue
            seen.add((on_next, ref))
            (next_refs if on_next else current_refs).append(ref)

        blocks_cache: Dict[str, List[Tuple[str, str, List[str]]]] = {}

        def find_definition(page_md: str, ref: str) -> Optional[str]:
            if page_md not in blocks_cache:
                blocks_cache[page_md] = page_footnote_blocks(page_md)
            for num, defn, _cont in blocks_cache[page_md]:
                if num == ref:
                    return defn
            return None

        # A repeated or mixed letter label is refused, not chosen (Lane A1, F47; Lane B's form 20261225, guards 1-2)
        # A page is guarded only for a chunk that has a mark on it.
        if next_md:
            if current_refs:
                _page_label_guards(current_md, current_refs, "current page")
            if next_refs:
                _page_label_guards(next_md, next_refs, "next page")
        elif current_refs or next_refs:
            _page_label_guards(current_md, current_refs + next_refs, "current page")

        footnotes = []
        for on_next, refs in ((False, current_refs), (True, next_refs)):
            # Digits sort by number as before; letters keep their place in the text, never the label
            # (a wrap from z back to a makes alphabetical order wrong). Mixed refs are refused above.
            for ref in (sorted(refs, key=int) if all(r.isdigit() for r in refs) else refs):
                if on_next:
                    # Reference is on next page, search next_md for definition
                    search_context = next_md if next_md else current_md
                else:
                    # Reference is on current page, search current_md for definition
                    search_context = current_md
                defn = find_definition(search_context, ref)
                if defn is None:
                    # Numbers restart on each page: fall back to the other page's
                    # note of this number only when the text has no reference of
                    # that number on the other page itself.
                    other_refs = current_refs if on_next else next_refs
                    if ref in other_refs:
                        logging.warning(
                            f"Footnote [{ref}] has no definition on the "
                            f"{'next' if on_next else 'current'} page; no fallback")
                    else:
                        fallback_context = next_md if search_context == current_md else current_md
                        defn = find_definition(fallback_context, ref)
                        if defn is not None:
                            logging.debug(f"Footnote [{ref}] found in fallback context")
                if defn:
                    footnotes.append(f"[{ref}] {defn}")

        return footnotes

    def process_sentences(self, verse_ref: str, full_text: str) -> Tuple[List[Dict[str, Any]], str]:
        """Segment text into sentences better handling abbreviations. Returns (sentences, lemma_text)."""
        safe_ref = verse_ref.replace(" ", "_").replace(":", "_")
        lemma_text = ""
        
        # 1. Detect and Strip Lemma (Header Phrase ending in ']')
        # Regex: Start of string, non-greedy match until first ']', followed by optional whitespace
        # Example: "[Mat 5:1] And he said... ] Then he..." -> Lemma: "And he said... ]", Text: "Then he..."
        if "]" in full_text:
            lemma_text, full_text = split_lemma(full_text)
        
        # Configure Tokenizer with Custom Abbreviations
        # We load the default English tokenizer
        abbrevs = ABBREVIATIONS
        raw_sentences = split_sentences(full_text)

        # Heuristic Post-Processing: Merge sentences starting with lowercase
        merged_sentences = []
        if raw_sentences:
            merged_sentences.append(raw_sentences[0])
            
            for i in range(1, len(raw_sentences)):
                curr = raw_sentences[i]
                prev = merged_sentences[-1]
                
                # Check 1: Starts with lowercase (continuations)
                # Check 2: Previous ended with common abbrv
                if curr[0].islower() or (prev.strip().endswith('.') and len(prev.split()[-1]) <= 3 and prev.split()[-1].lower().replace('.','') in abbrevs):
                     merged_sentences[-1] = f"{prev} {curr}"
                else:
                     merged_sentences.append(curr)
        
        sentences = merged_sentences
        
        structured_data = []
        for i, txt in enumerate(sentences):
            structured_data.append({
                "sentence_id": f"{safe_ref}_S{i:02d}",
                "text": txt.strip(),
                "index": i
            })
        
        return structured_data, lemma_text
    
    def extract_verse_number(self, verse_ref: str) -> str:
        """Extract verse number from reference."""
        if ":" in verse_ref:
            return verse_ref.split(":")[1].lstrip("0")
        return ""
    
    @staticmethod
    def compute_search_key(name: str) -> str:
        """
        Canonical lookup key: lowercased, with everything that isn't a Unicode
        letter or digit stripped. Spaces, hyphens, punctuation, and combining
        marks (e.g. Hebrew niqqud, Greek accents) are removed.

        Examples:
          'scape-goat'           -> 'scapegoat'
          'Scape-goat'           -> 'scapegoat'
          'Day of Atonement'     -> 'dayofatonement'
          'Aben Ezra'            -> 'abenezra'
          'דְּבָרֵי סוֹפְרִים'      -> 'דבריסופרים'   (niqqud stripped as combining marks)
          'λόγος'                -> 'λόγος'        (Greek letters kept)

        Using str.isalnum() rather than a regex like [a-z0-9] so that non-Latin
        scripts (Hebrew, Greek, Arabic) produce meaningful keys instead of empty
        strings. Empty-string keys are a fragmentation hazard — see ADR-0005.

        This is the value used by get_relevant_entities for substring matching
        AND by get_or_create_entity for deduplication. Code computes it; the LLM
        never produces it.
        """
        return "".join(c for c in (name or "").lower() if c.isalnum())

    @staticmethod
    def compute_display_normalized_name(name: str) -> str:
        """
        Human-readable display form of an entity name. Distinct from search_key.

        We DON'T try to be clever (e.g. 'Christ' -> 'Jesus Christ') because that
        kind of canonicalization is what we just removed from BAML for being
        unreliable. The display form is just a cleaned version of the raw name:
        stripped, hyphens preserved, whitespace collapsed.
        """
        return re.sub(r"\s+", " ", (name or "").strip())

    def get_or_create_entity(
        self,
        name: str,
        category: str,
        normalized_name: Optional[str] = None,  # kept for backwards-compat; ignored if provided
        description: Optional[str] = None,
        biblical_era: Optional[str] = None,
        role: Optional[str] = None,
    ) -> Optional[str]:
        """
        Get-or-create an entity, deduplicating by (search_key, biblical_era).

        Same biblical reality (regardless of casing, hyphenation, or category-
        perception) collapses to one graph node. Categories accumulate on that
        node rather than forking it. See ADR-0005 Phase 2.

        Note: the `normalized_name` parameter is accepted for backwards
        compatibility but is ignored; code computes both `search_key` and the
        display `normalized_name` deterministically from `name`.
        """
        safe_name = str(name)
        safe_category = str(category)
        safe_desc = str(description) if description else None
        safe_era = str(biblical_era) if biblical_era else "NotApplicable"
        safe_role = str(role) if role else None
        search_key = self.compute_search_key(safe_name)
        display_normalized_name = self.compute_display_normalized_name(safe_name)

        if not search_key:
            logging.warning(f"Skipping entity with empty search_key: name={safe_name!r}")
            return None

        # Cache lookup key — same biblical reality is one entry regardless of category.
        cache_key = (search_key, safe_era)
        if cache_key in self.entity_cache:
            cached_uuid = self.entity_cache[cache_key]
            # Even on cache hit, ensure this category is present on the entity.
            self._ensure_category_on_entity(cached_uuid, safe_category)
            return cached_uuid

        # Deterministic UUID derived from (search_key, era). Removes the previous
        # primitives' dependence on the LLM-supplied role and category.
        import weaviate.util
        entity_uuid = weaviate.util.generate_uuid5({
            "search_key": search_key,
            "biblical_era": safe_era,
        })

        # Probe Weaviate by UUID — fastest path when the entity already exists
        # at this exact (search_key, era).
        try:
            existing = self.entities.query.fetch_object_by_id(entity_uuid)
        except Exception as e:
            logging.warning(f"Error probing entity by UUID: {e}")
            existing = None

        # Fallback probe: legacy entities (pre-Phase-1) may have been written
        # with a different UUID scheme but happen to share the same (search_key, era).
        # If the backfill has run and populated search_key on those legacy rows,
        # we can find them. If not, the worst case is we briefly create a new
        # entity and the backfill merges it later.
        if not existing:
            try:
                results = self.entities.query.fetch_objects(
                    filters=(
                        wvc.query.Filter.by_property("search_key").equal(search_key) &
                        wvc.query.Filter.by_property("biblical_era").equal(safe_era)
                    ),
                    limit=1,
                )
                if results.objects:
                    legacy_uuid = str(results.objects[0].uuid)
                    self.entity_cache[cache_key] = legacy_uuid
                    self._ensure_category_on_entity(legacy_uuid, safe_category)
                    return legacy_uuid
            except Exception as e:
                logging.warning(f"Error searching legacy entity: {e}")

        if existing:
            # Already at the canonical UUID — just make sure this category is present.
            self.entity_cache[cache_key] = str(entity_uuid)
            self._ensure_category_on_entity(str(entity_uuid), safe_category)
            return str(entity_uuid)

        # Create new
        try:
            vector_text = safe_name
            if safe_desc:
                vector_text += f" - {safe_desc}"
            use_client_vectorization = os.getenv("USE_CLIENT_SIDE_VECTORIZATION", "true").lower() == "true"
            entity_vector = (
                get_ollama_embedding(vector_text, url=self.ollama_url, model_name=self.ollama_model)
                if use_client_vectorization else None
            )

            insert_kwargs = {
                "properties": {
                    "name": safe_name,
                    "search_key": search_key,
                    "category": safe_category,           # kept for backwards-compat
                    "categories": [safe_category],       # the new accumulating field
                    "normalized_name": display_normalized_name,
                    "description": safe_desc,
                    "biblical_era": safe_era,
                    "role": safe_role,
                },
                "uuid": entity_uuid,
            }
            if entity_vector:
                insert_kwargs["vector"] = entity_vector

            try:
                self.entities.data.insert(**insert_kwargs)
                logging.info(f"Created Entity: {safe_name} ({safe_category}) -> {entity_uuid}")
            except weaviate.exceptions.UnexpectedStatusCodeError as e:
                if e.status_code == 422:
                    self.entities.data.replace(**insert_kwargs)
                    logging.info(f"Replaced Entity: {safe_name} ({safe_category}) -> {entity_uuid}")
                else:
                    raise

            uuid_str = str(entity_uuid)
            self.entity_cache[cache_key] = uuid_str
            return uuid_str
        except Exception as e:
            logging.error(f"Error creating entity {name}: {e}")
            import traceback
            logging.error(traceback.format_exc())
            return None

    def _ensure_category_on_entity(self, entity_uuid: str, category: str) -> None:
        """If `category` is not already in the entity's `categories` array, append it."""
        try:
            obj = self.entities.query.fetch_object_by_id(entity_uuid)
            if not obj:
                return
            existing = obj.properties.get("categories") or []
            if not isinstance(existing, list):
                existing = []
            if category in existing:
                return
            new_categories = existing + [category]
            self.entities.data.update(
                uuid=entity_uuid,
                properties={"categories": new_categories},
            )
            logging.debug(f"Appended category '{category}' to entity {entity_uuid} (now {new_categories})")
        except Exception as e:
            logging.warning(f"Failed to ensure category on entity {entity_uuid}: {e}")

    class EntityStub:
        def __init__(self, name, category, normalized_name=None, description=None, biblical_era=None, role=None):
            self.name = name
            self.category = category
            self.normalized_name = normalized_name
            self.description = description
            self.biblical_era = biblical_era
            self.role = role

    def load_entities_from_cache(self, cache_file: Path) -> List[Any]:
        """Load entities from local JSON cache file."""
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return [self.EntityStub(**item) for item in data]
        except Exception as e:
            logging.warning(f"Error loading entity cache {cache_file}: {e}")
            return []

    def save_entities_to_cache(self, entities: List[Any], cache_file: Path):
        """Save extracted entities to local JSON cache file."""
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            # normalized_name is no longer in the BAML schema (see ADR-0005);
            # we omit it from the cache too. Code computes search_key downstream.
            data = [
                {
                    "name": e.name,
                    "category": e.category,
                    "description": getattr(e, 'description', None),
                    "biblical_era": getattr(e, 'biblical_era', None),
                    "role": getattr(e, 'role', None)
                }
                for e in entities
            ]
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            logging.info(f"Saved {len(data)} entities to cache: {cache_file.name}")
        except Exception as e:
            logging.error(f"Error saving entity cache {cache_file}: {e}")

    def is_citation_mistake(self, entity_name: str) -> bool:
        """
        Detects if an entity is actually a scripture citation.
        Matches: 
          - "Rom. i. 4"
          - "Mark xvi. 11"
          - "Gen 4:5"
          - "1 Cor. v. 1"
        """
        # 1. Cleaning: Strip whitespace
        name = entity_name.strip()
        
        # 2. The "Book Chapter" Regex
        # Looks for:
        #  - Optional number prefix (1 Cor, 2 Kings) -> (?:[1-3]\s+)?
        #  - Name (Rom, Gen) -> [A-Z][a-z]+
        #  - Optional dot -> \.?
        #  - Whitespace -> \s+
        #  - Chapter (digits or roman numerals) -> ([0-9]+|[ivxlcIVXLC]+)
        citation_pattern = r"^(?:[1-3]\s+)?[A-Z][a-z]+\.?\s+([0-9]+|[ivxlcIVXLC]+)"
        
        # 3. Check Match
        import re
        if re.match(citation_pattern, name):
            return True
            
        return False

    
    def extract_entities(self, commentary_text: str, previous_entities: str = None) -> Tuple[List[Any], List[str]]:
        """Use BAML to extract entities from commentary text."""
        try:
            result = b.ExtractGillKnowledge(commentary_text, previous_entities=previous_entities)
            # Handle new return structure (ExtractionResult)
            if hasattr(result, 'entities'):
                 return result.entities, getattr(result, 'cross_references', [])
            return result, [] # Fallback if direct list (shouldn't happen with new BAML)
        except BamlError as e:
            logging.error(f"BAML error extracting entities: {e}")
            return [], []
            
    def load_alignment_json(self, page_name: str, alignment_dir: Path) -> List[Dict]:
        path = alignment_dir / f"{page_name}_alignment.json"
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return []

    def parse_verse_ref(self, ref: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Parses 'BOOK CHAPTER:VERSE' into ('BOOK', 'CHAPTER:VERSE').
        Handles numeric prefixes like '1 JOHN 1:1'.
        """
        if not ref:
            return None, None
            
        import re
        # Match "BOOK NAME" "CHAPTER:VERSE" OR "BOOK NAME" "CHAPTER"
        # The chapter:verse (or just chapter) is always at the end
        match = re.search(r'^(.*?)\s+(\d+(?::\d+)?)$', ref)
        if match:
            return match.group(1).strip(), match.group(2).strip()
            
        return None, None

    def process_page(self, page_name: str, data_dir: Path, alignment_dir: Path, qwen_dir: Path, volume_override: int = None, recycle_entities: bool = False, entity_cache_dir: Optional[Path] = None) -> int:
        """Process a single page and ingest into Weaviate."""
        logging.info(f"Processing {page_name}...")
        
        volume, page_num = self.parse_page_info(page_name, volume_override)
        
        # Setup Cache Path
        if entity_cache_dir:
            # Namespace cache by Volume to avoid collisions
            cache_file = entity_cache_dir / f"vol{volume}_{page_name}_entities.json"
        else:
            cache_file = None


        
        # Load Entity Cache for this Page
        page_entity_cache = {}
        cache_dirty = False
        
        if cache_file and cache_file.exists():
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    page_entity_cache = json.load(f)
                logging.info(f"Loaded entity cache for {page_name}")
                legacy_keys = sum(1 for k in page_entity_cache if "|sha256:" not in k)
                logging.info(f"Entity cache for {page_name}: {legacy_keys} legacy key(s) without a text hash present; they are not used.")
            except Exception as e:
                logging.warning(f"Failed to load cache {cache_file}: {e}")

        recycle_map = {}
        recycle_hits = 0
        recycle_skipped_changed = 0
        if recycle_entities:
             logging.info("♻️ Recycling Entities: Fetching existing links...")
             try:
                existing = self.chunks.query.fetch_objects(
                    filters=(wvc.query.Filter.by_property("page_number").equal(page_num) &
                            wvc.query.Filter.by_property("volume").equal(volume)),
                    limit=1000, # Max per page
                    return_properties=["verse_ref", "content"],
                    return_references=[wvc.query.QueryReference(link_on="mentions_entity")]
                )
                for obj in existing.objects:
                    ref = obj.properties.get("verse_ref")
                    stored_content = obj.properties.get("content")
                    if obj.references.get("mentions_entity"):
                         # Just need UUIDs, keyed by (verse_ref, stored text)
                         uuids = [str(o.uuid) for o in obj.references["mentions_entity"].objects]
                         recycle_map[(ref, stored_content)] = uuids
                logging.info(f"♻️ Found existing entities for {len(recycle_map)} chunks.")
             except Exception as e:
                 logging.warning(f"Failed to fetch existing entities: {e}")

        def delete_existing_chunks():
            # Delete existing chunks
            try:
                 self.chunks.data.delete_many(
                    where=wvc.query.Filter.by_property("page_number").equal(page_num) &
                          wvc.query.Filter.by_property("volume").equal(volume)
                )
                 logging.info(f"Deleted existing chunks for Vol {volume} Page {page_num}")
            except Exception as e:
                 logging.warning(f"Failed to delete existing chunks: {e}")

        # Load metadata
        metadata_path = data_dir / f"{page_name}_metadata.json"
        if not metadata_path.exists():
            delete_existing_chunks()
            logging.warning(f"Metadata not found: {metadata_path}")
            return 0
        
        with open(metadata_path, 'r', encoding='utf-8') as f:
            metadata = json.load(f)
        
        # Load alignments
        alignments = self.load_alignment_json(page_name, alignment_dir)
        if not alignments:
             delete_existing_chunks()
             logging.warning(f"No alignments found for {page_name}")
             return 0

        # Get file-specific volume for filename construction
        file_volume, _ = self.parse_page_info(page_name) 

        # Load previous page alignments (to detect spillover)
        prev_page_name = f"page{page_num - 1}_image{file_volume}"
        
        prev_alignments = self.load_alignment_json(prev_page_name, alignment_dir)
        prev_verse_refs = {a.get("verse_ref") for a in prev_alignments if a.get("verse_ref")}

        # Load next page alignments for lookahead
        next_page_name = f"page{page_num + 1}_image{file_volume}"
        next_alignments = self.load_alignment_json(next_page_name, alignment_dir)
        
        # Load Markdown Text (Current + Next for spanning)
        prev_md, current_md, next_md = self.load_adjacent_markdown(page_name, qwen_dir)
        full_context_text = current_md + "\n" + next_md
        
        chunks_ingested = 0
        recent_entities = []

        # Pass 1 (prepare): no database or entity side effect; a refused label raises here.
        prepared = {}
        for i, alignment in enumerate(alignments):
            verse_ref = alignment.get("verse_ref")
            
            # Skip if this verse started on the previous page
            if verse_ref in prev_verse_refs:
                logging.info(f"Skipping {verse_ref} on {page_name} (handled by previous page)")
                continue
                
            start_phrase = alignment.get("start_phrase")
            end_fallback = alignment.get("end_phrase") # Use this if we can't find next verse
            
            # Handle 'boxes' list (new format) or 'highlight_box' (old format)
            highlight_box = alignment.get("highlight_box")
            boxes = alignment.get("boxes")
            
            scan_data = None
            if boxes and isinstance(boxes, list) and len(boxes) > 0:
                scan_data = boxes
            elif highlight_box:
                scan_data = highlight_box
            
            if not all([verse_ref, start_phrase]):
                continue
                
            # Determine Stop Phrase & Check Next Page for Spanning Boxes
            stop_phrase = None
            continuation_pages = []
            context_text = full_context_text
            page_texts = [current_md, next_md]
            plan_last_n = 0

            if i + 1 < len(alignments):
                stop_phrase = alignments[i+1].get("start_phrase")
            elif next_alignments:
                # F27: follow the verse over as many pages as it runs
                plan = plan_continuation(
                    verse_ref,
                    lambda n: next_alignments if n == 1 else self.load_alignment_json(
                        f"page{page_num + n}_image{file_volume}", alignment_dir),
                    page_num=page_num)
                continuation_pages = plan["pages"]
                plan_last_n = plan["last_n"]
                if not stop_phrase and plan["stop_phrase"]:
                    stop_phrase = plan["stop_phrase"]
                if plan["end_fallback"] is not None:
                    end_fallback = plan["end_fallback"]
                for cont_number in continuation_page_numbers(page_num, plan["last_n"]):
                    page_texts.append(self.load_adjacent_markdown(
                        f"page{cont_number}_image{file_volume}", qwen_dir)[1])
                if plan["last_n"] >= 2:
                    context_text = "\n".join(page_texts)

            # Construct Composite Scan Data
            # Format: [ { "vol": 1, "page": 100, "boxes": [...] }, ... ]
            
            final_scan_data = []
            
            # Current Page
            if scan_data:
                 # Normalize scan_data to list of boxes
                 current_boxes_norm = scan_data if isinstance(scan_data, list) else [scan_data]
                 final_scan_data.append({
                     "vol": volume,
                     "page": page_num,
                     "boxes": current_boxes_norm
                 })
            
            # Next Page (if spanning)
            # CRITICAL FIX: Use the 'volume' variable which respects the override!
            # Do NOT re-parse from filename as it might default to Vol 1 (legacy heuristic).
            for entry in continuation_scan_entries(volume, page_num, continuation_pages):
                 final_scan_data.append(entry)
                 logging.info(f"Merged spanning boxes for {verse_ref} (Page {page_num} -> {entry['page']})")

            # Update scan_data variable for insertion
            # If we have structured data, use it. If effectively empty, None.
            scan_data_to_store = final_scan_data if final_scan_data else None
            
            # Slice Text
            commentary_text = self.slice_verse_text(context_text, start_phrase, stop_phrase, end_fallback)
            
            if not commentary_text:
                logging.warning(f"Could not extract text for {verse_ref}")
                continue
            
            # Extract Footnotes
            # Pass current_md and next_md separately so we can match refs to correct page definitions
            raw_commentary_text = commentary_text  # F45: before clean_text, as split_text_by_pages cuts it
            text_segments = split_text_by_pages(raw_commentary_text, page_texts)  # both branches use it
            try:
                if plan_last_n <= 1:
                    footnotes = self.extract_footnotes(commentary_text, current_md, next_md)
                else:
                    # F27: footnote numbers restart on each page, so a mark is looked up on its own page only
                    footnotes = footnotes_across_pages(self.extract_footnotes, text_segments, page_texts)
            except NoteLabelRefused as refused:
                # A repeated or mixed letter label is refused, not chosen (Lane A1, F47; Lane B's form 20261225, guards 1-2)
                raise NoteLabelRefused(f"Vol {volume} file page {page_num}, {verse_ref}: {refused}") from refused

            prepared[i] = {
                "verse_ref": verse_ref,
                "commentary_text": commentary_text,
                "raw_commentary_text": raw_commentary_text,
                "text_segments": text_segments,
                "page_texts": page_texts,
                "footnotes": footnotes,
                "scan_data_to_store": scan_data_to_store,
            }

        # F47: every label check for the page runs before anything is deleted or written.
        delete_existing_chunks()

        # Pass 2 (write): same order as the alignments.
        for i, alignment in enumerate(alignments):
            item = prepared.get(i)
            if item is None:
                continue  # skipped or not prepared in pass 1
            verse_ref = item["verse_ref"]
            commentary_text = item["commentary_text"]
            raw_commentary_text = item["raw_commentary_text"]
            text_segments = item["text_segments"]
            page_texts = item["page_texts"]
            footnotes = item["footnotes"]
            scan_data_to_store = item["scan_data_to_store"]

            # Clean text (remove footnotes and next-verse headers)
            commentary_text = self.clean_text(commentary_text, pages=(current_md, next_md))

            # Blob Strategy: Append footnotes to the content so they are vector-searchable, 
            # while keeping the 'footnotes' array separate for UI display.
            vector_content = commentary_text
            if footnotes:
                vector_content += "\n\nFootnotes:\n" + "\n".join(footnotes)
            
            # Process sentences
            sentence_data, lemma = self.process_sentences(verse_ref, commentary_text)
            # F45: the file page each sentence is printed on. page_texts[k] is the page k
            # after page_num: [current_md, next_md] + continuation_page_numbers(page_num, last_n).
            if split_is_sure(raw_commentary_text, page_texts):
                page_ks = sentence_pages(raw_commentary_text, text_segments, sentence_data)
            else:
                page_ks = [None] * len(sentence_data)
            located, not_located = stamp_sentence_pages(sentence_data, page_ks, page_num, len(page_texts))
            self.sentences_located += located
            self.sentences_not_located += not_located
            
            # Meta extraction
            # Meta extraction
            parts = verse_ref.split()
            book = parts[0] if parts else metadata.get("book_name", "")
            
            # Handle Book Intro (e.g. "GENESIS")
            if len(parts) == 1:
                # No chapter/verse part
                chapter_val = metadata.get("chapter", 0)
                try:
                     # If metadata is empty string or None, default to 0
                    chapter = int(chapter_val) if chapter_val else 0
                except:
                    chapter = 0
            else:
                chapter_verse = parts[1]
                if ":" in chapter_verse:
                    try:
                        chapter = int(chapter_verse.split(":")[0])
                    except:
                        chapter = 0
                else:
                    # Case: "GENESIS 1" -> parts[1] is "1"
                    try:
                        chapter = int(chapter_verse)
                    except:
                        # Fallback for "GENESIS Intro" -> "Intro" is not int
                        chapter = 0
            
            verse_num = self.extract_verse_number(verse_ref)
            hebrew_data = metadata.get("hebrew_text") or {}
            greek_data = metadata.get("greek_text") or {}
            original_snippet = hebrew_data.get(verse_num, "") or greek_data.get(verse_num, "")
            
            # Extract Entities
            entity_uuids = []
            serialized_ents = []
            
            recycled_uuids = None
            if recycle_entities:
                recycled_uuids = recycled_entity_uuids(recycle_map, verse_ref, vector_content)
                if recycled_uuids is None:
                    recycle_skipped_changed += 1
                else:
                    recycle_hits += 1

            if recycled_uuids is not None:
                entity_uuids = recycled_uuids
            else:
                # Check Cache (keyed by verse_ref AND a hash of the text)
                raw_ents = cached_entities(page_entity_cache, verse_ref, commentary_text)
                if raw_ents is not None:
                    logging.info(f"🟢 Cache HIT for {verse_ref}")
                    for ent_dict in raw_ents:
                        uuid = self.get_or_create_entity(
                            ent_dict.get("name"), 
                            ent_dict.get("category"), 
                            ent_dict.get("normalized_name"),
                            ent_dict.get("description"),
                            ent_dict.get("biblical_era"),
                            ent_dict.get("role")
                        )
                        if uuid:
                            entity_uuids.append(uuid)
                    serialized_ents = raw_ents
                else:
                    logging.info(f"⚪ Cache MISS for {verse_ref}")
                    # LLM Extraction with rolling context hint for pronoun resolution
                    context_hint = ", ".join(recent_entities) if recent_entities else "None yet."
                    extracted_data, cross_refs = self.extract_entities(commentary_text, previous_entities=context_hint)
                    extracted_entities = extracted_data # ExtractGillKnowledge returns ExtractionResult
                    
                    # Detect if LLM flagged unresolved pronouns at page boundary
                    needs_resolution = any(ent.name == "UNRESOLVED_PRONOUN" for ent in extracted_entities)
                    
                    # Store in Cache
                    for entity in extracted_entities:
                        # REGEX GUARD: Check for "Fake People" (actually citations)
                        if self.is_citation_mistake(entity.name):
                            logging.info(f"🧹 Sweeping away citation artifact: '{entity.name}'")
                            # Add to cross_refs if possible, or just skip
                            if 'cross_refs' in locals():
                                # Normalize slightly if we want, but just appending is better than making a fake person
                                cross_refs.append(entity.name) 
                            continue

                        # Process and store
                        # Try to get description/role/era safely
                        desc = getattr(entity, 'description', None)
                        era = getattr(entity, 'biblical_era', None)
                        role = getattr(entity, 'role', None)
                        
                        # CRITICAL FIX: Do not create a graph node for the IOU flag!
                        if entity.name != "UNRESOLVED_PRONOUN":
                            # `normalized_name` is no longer extracted by BAML — passed as None;
                            # get_or_create_entity computes search_key + display normalized_name from `name`.
                            uuid = self.get_or_create_entity(entity.name, entity.category, None, desc, era, role)
                            if uuid:
                                entity_uuids.append(uuid)
                        
                        serialized_ents.append({
                            "name": entity.name, 
                            "category": entity.category, 
                            "normalized_name": entity.normalized_name,
                            "description": desc,
                            "biblical_era": era,
                            "role": role
                        })
                        
                        # Update rolling buffer for coreference resolution
                        if entity.name != "UNRESOLVED_PRONOUN" and entity.name not in recent_entities:
                            recent_entities.append(entity.name)
                    
                    # Trim buffer to last 10 explicit entities
                    recent_entities = recent_entities[-10:]
                    
                    page_entity_cache[entity_cache_key(verse_ref, commentary_text)] = serialized_ents
                    cache_dirty = True
            
            # Ingest with retry logic
            MAX_RETRIES = 5
            use_client_vectorization = os.getenv("USE_CLIENT_SIDE_VECTORIZATION", "true").lower() == "true"
            inserted_successfully = False
            for attempt in range(MAX_RETRIES):
                try:
                    # Conditionally use Client-Side Vectorization
                    chunk_vector = get_ollama_embedding(vector_content, url=self.ollama_url, model_name=self.ollama_model) if use_client_vectorization else None
                    
                    insert_kwargs = {
                        "properties": {
                            "content": vector_content,
                            "verse_ref": verse_ref,
                            "book": self.parse_verse_ref(verse_ref)[0] if verse_ref else None,
                            "chapter": int(self.parse_verse_ref(verse_ref)[1].split(':')[0]) if self.parse_verse_ref(verse_ref)[1] else 0,
                            "volume": volume,
                            "page_number": page_num,
                            "position_on_page": i, # 0-based position in the page's alignment list (reading order)
                            "lemma": lemma, # Store the extracted lemma for UI display
                            "scan_json": json.dumps(scan_data_to_store) if scan_data_to_store else None,
                            "sentence_data": json.dumps(sentence_data), # Serialized JSON blob
                            "footnotes": footnotes,
                            "scripture_refs": cross_refs if 'cross_refs' in locals() and cross_refs else None,
                            "needs_boundary_resolution": needs_resolution if 'needs_resolution' in locals() else False,
                            "entities": [ent['name'] for ent in serialized_ents if ent['name'] != "UNRESOLVED_PRONOUN"]
                        },
                        "uuid": weaviate.util.generate_uuid5(chunk_uuid_key(verse_ref, volume, page_num, i)) # Explicit UUID ensures idempotent retries
                    }
                    if entity_uuids:
                        insert_kwargs["references"] = {"mentions_entity": entity_uuids}
                    if chunk_vector:
                        insert_kwargs["vector"] = chunk_vector
                        
                    try:
                        self.chunks.data.insert(**insert_kwargs)
                        logging.debug(f"Ingested {verse_ref}")
                    except weaviate.exceptions.UnexpectedStatusCodeError as e:
                        if e.status_code == 422:
                            # If 422 (already exists), update/replace it instead
                            logging.warning(f"A chunk with this identity already existed and was replaced: verse_ref={verse_ref} volume={volume} page={page_num}")
                            self.chunks.data.replace(**insert_kwargs)
                            logging.debug(f"🔄 Updated {verse_ref}")
                        else:
                            raise
                    
                    chunks_ingested += 1
                    inserted_successfully = True
                    break # Success!
                    
                except Exception as e:
                    if attempt == MAX_RETRIES - 1:
                        logging.error(f"Error ingesting {verse_ref} after {MAX_RETRIES} attempts: {e}")
                        self.has_failures = True
                    else:
                        delay = 2 ** attempt # 1s, 2s, 4s, 8s...
                        logging.warning(f"Weaviate busy/timeout inserting {verse_ref}. Retrying in {delay}s... (Attempt {attempt+1}/{MAX_RETRIES}) (Error: {e})")
                        time.sleep(delay)
        
        if recycle_entities:
            logging.info(f"♻️ {page_name}: recycled {recycle_hits} chunk(s); not recycled (no stored chunk with entity links and this exact text: new verse, no links, or changed text): {recycle_skipped_changed}")

        if cache_dirty and cache_file:
             try:
                 with open(cache_file, 'w', encoding='utf-8') as f:
                     json.dump(page_entity_cache, f, indent=2)
                 logging.info(f"💾 Saved entity cache for {page_name}")
             except Exception as e:
                 logging.error(f"Failed to save cache {cache_file}: {e}")

        return chunks_ingested
    
    def run_batch(self, data_dir: str, alignment_dir: str, qwen_subdir: str = "qwen_qwen3-vl-235b-a22b-thinking", page_filter: str = None, volume_override: int = None, recycle_entities: bool = False, limit: int = None, entity_cache_dir: str = "outputs/entities"):
        """Process all pages, optionally filtering by page name."""
        data_path = Path(data_dir)
        alignment_path = Path(alignment_dir)
        qwen_path = data_path / qwen_subdir
        cache_path = Path(entity_cache_dir)
        
        if not cache_path.exists():
            cache_path.mkdir(parents=True, exist_ok=True)
        
        alignment_files = list(alignment_path.glob("*_alignment.json"))
        
        # Sort files to ensure deterministic order for "first N" testing
        alignment_files.sort(key=lambda x: str(x.name))
        
        if page_filter:
            alignment_files = [f for f in alignment_files if f.name.replace("_alignment.json", "") == page_filter]
            logging.info(f"Filtered to {len(alignment_files)} files matching {page_filter}")
        else:
            logging.info(f"Found {len(alignment_files)} alignment files")

        if limit:
            logging.info(f"Limiting to first {limit} pages.")
            alignment_files = alignment_files[:limit]
        
        total_chunks = 0
        processed_pages = 0
        
        for align_file in alignment_files:
            page_name = align_file.name.replace("_alignment.json", "")
            try:
                chunks = self.process_page(page_name, data_path, alignment_path, qwen_path, volume_override, recycle_entities, cache_path)
                total_chunks += chunks
                processed_pages += 1
                if processed_pages % 10 == 0:
                    logging.info(f"Progress: {processed_pages}/{len(alignment_files)} pages, {total_chunks} chunks")
            except NoteLabelRefused as e:
                self.note_label_refusals.append(str(e))
                logging.error(f"Refused {page_name}: {e}")
                self.has_failures = True
            except Exception as e:
                logging.error(f"Error processing {page_name}: {e}")

        if self.note_label_refusals:
            logging.error(f"NOTE LABEL REFUSALS: {len(self.note_label_refusals)} page(s)")
            for refusal in self.note_label_refusals:
                logging.error(f"  refused: {refusal}")
        logging.info(f"✅ Ingestion complete: {processed_pages} pages, {total_chunks} chunks")
        logging.info(f"F45 sentence pages: {self.sentences_located} located, {self.sentences_not_located} not located")
        return total_chunks

    def clean_text(self, text: str, pages: Tuple[str, ...] = ()) -> str:
        """
        Clean the commentary text:
        1. Remove footnote definitions (e.g. [^1]: ...) and, when `pages` are
           given, their continuation lines
        2. Remove trailing 'Ver. N.' or 'Verse N.' headers that belong to the next section.
        """
        # 1. Remove footnote definitions
        if pages:
            text = strip_footnote_continuations(text, pages)
        cleaned = re.sub(r'^\s*\[\^' + _MARK_LABEL + r'\]:.*$', '', text, flags=re.MULTILINE)
        
        # 2. Collapse excessive newlines (often left by footnote removal)
        # 3 or more newlines -> 2 newlines (max 1 blank line)
        cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
        
        # 3. Merge split sentences (Basic Heuristic)
        # If line ends with non-terminal punctuation (char other than . ? ! " ' : or ]) 
        # AND next line starts with a word char (and not a bullet point or header), join them.
        # This fixes "as the \n\n Persic" -> "as the Persic" 
        # (Looking for spaces between newlines too)
        
        def merge_match(match):
            # match.group(1) is the preceding char
            # match.group(2) is the following char
            return f"{match.group(1)} {match.group(2)}"

        # Negative lookbehind for terminal chars: (?<![.?!;:"\]])
        # Followed by 1+ newlines and whitespace
        # Followed by a word char (but not a dash/bullet)
        # This is tricky with regex lookbehinds. Simpler to match the gap context.
        
        # Match: (Non-terminal char) (newlines) (Start of word)
        # Exclude common abbreviations if needed, but for now assuming clean text.
        # Using [^\.?!;:"\]] to match any char that is NOT a sentence ender. 
        # But we need to capture it to put it back.
        
        cleaned, hyphen_places = close_line_end_hyphens(cleaned)
        for place in hyphen_places:
            logging.warning("HELD line-end hyphen closed up keeping the hyphen: %s", place)

        cleaned = re.sub(
            r'([^\.\?!;:"\]\)\s])\s*\n+\s*([a-zA-Z0-9])', 
            r'\1 \2', 
            cleaned
        )

        
        # 4. Remove trailing Verse headers (e.g. "Ver. 35." at end of string)
        # Matches "Ver. 35." or "Verse 35." optionally preceded by newlines, at the very end
        cleaned = re.sub(r'\n+\s*(?:Ver|Verse)\.?\s*\d+\.?\s*$', '', cleaned, flags=re.IGNORECASE)
        
        return cleaned.strip()

    def visualize_connections(self, limit: int = 50, output_file: str = "graph_debug.pdf"):
        """
        Generate a network graph visualization of chunks and their linked entities.
        Uses networkx to build the graph and matplotlib to save it as PDF.
        """
        logging.info(f"Generating graph visualization (limit={limit})...")
        
        try:
            # Fetch recent chunks with their entity references
            response = self.chunks.query.fetch_objects(
                limit=limit,
                return_properties=["verse_ref", "book"],
                return_references=[
                    wvc.query.QueryReference(
                        link_on="mentions_entity",
                        return_properties=["name", "category"]
                    )
                ]
            )
            
            if not response.objects:
                logging.warning("No data found to visualize.")
                return

            G = nx.DiGraph()
            
            chunk_nodes = []
            entity_nodes = []
            
            for obj in response.objects:
                verse_ref = obj.properties.get("verse_ref", "Unknown")
                
                # Add Chunk Node
                G.add_node(verse_ref, type="chunk", label=verse_ref)
                chunk_nodes.append(verse_ref)
                
                # Add Edges to Entities
                if obj.references.get("mentions_entity"):
                    for ent in obj.references["mentions_entity"].objects:
                        name = ent.properties.get("name")
                        category = ent.properties.get("category")
                        node_id = f"{name} ({category})"
                        
                        G.add_node(node_id, type="entity", label=name)
                        entity_nodes.append(node_id)
                        G.add_edge(verse_ref, node_id)
            
            logging.info(f"Graph built: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges.")
            
            if G.number_of_nodes() == 0:
                logging.info("Graph is empty.")
                return

            # Draw
            plt.figure(figsize=(12, 12))
            try:
                pos = nx.spring_layout(G, k=0.5, iterations=50)
                
                # Draw Chunks (Blue square)
                nx.draw_networkx_nodes(G, pos, nodelist=[n for n in chunk_nodes if n in G], node_color='skyblue', node_size=1500, node_shape='s', alpha=0.8)
                
                # Draw Entities (Green circle)
                nx.draw_networkx_nodes(G, pos, nodelist=[n for n in entity_nodes if n in G], node_color='lightgreen', node_size=1000, alpha=0.8)
                
                # Draw Edges
                nx.draw_networkx_edges(G, pos, width=1.0, alpha=0.5, arrows=True)
                
                # Labels
                labels = {n: n for n in G.nodes()}
                nx.draw_networkx_labels(G, pos, labels, font_size=8)
                
                plt.title("Weaviate Connection Graph (Sample)")
                plt.axis('off')
                
                plt.savefig(output_file, format="pdf", bbox_inches="tight")
                plt.close()
                logging.info(f"Graph saved to {output_file}")
            except Exception as e:
                 logging.error(f"Drawing failed: {e}")
            
        except Exception as e:
            logging.error(f"Visualization failed: {e}")

if __name__ == "__main__":
    # Base paths
    BASE_DIR = Path(os.getenv("COMMENTARY_DATA_DIR", os.getcwd()))
    
    DEFAULT_DATA_DIR = BASE_DIR / "volume1"
    DEFAULT_ALIGN_DIR = BASE_DIR / "artifacts" / "alignment" / "genesis"
    DEFAULT_ENTITY_DIR = BASE_DIR / "artifacts" / "entities"

    import argparse
    parser = argparse.ArgumentParser(description="Ingest Gill Commentary")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="Source data directory")
    parser.add_argument("--alignment-dir", default=str(DEFAULT_ALIGN_DIR), help="Alignment output directory")
    parser.add_argument("--weaviate-host", default="localhost", help="Weaviate host")
    parser.add_argument("--weaviate-port", type=int, default=80, help="Weaviate port")
    parser.add_argument("--page", help="Process only a specific page")
    parser.add_argument("--visualize", action="store_true", help="Generate PDF graph of current data")
    parser.add_argument("--volume", type=int, help="Override volume number")
    parser.add_argument("--recycle-entities", action="store_true", help="Reuse existing entity links from DB (skips LLM) only when the stored chunk's text is unchanged")
    parser.add_argument("--limit", type=int, help="Limit number of pages to process (for testing)")
    parser.add_argument("--entity-cache-dir", default=str(DEFAULT_ENTITY_DIR), help="Directory to cache entity extraction results")
    parser.add_argument("--ollama-url", default="http://localhost:11434/api/embeddings", help="Ollama embeddings API URL")
    parser.add_argument("--ollama-model", default="qwen3-embedding", help="Ollama model name for embeddings")
    
    args = parser.parse_args()
    
    # Intelligently derive volume from data_dir if not explicitly provided
    if not args.volume:
        try:
            data_path_name = Path(args.data_dir).resolve().name
            if 'volume' in data_path_name.lower():
                extracted = data_path_name.lower().replace('volume', '')
                if extracted.isdigit():
                    args.volume = int(extracted)
                    logging.info(f"Automatically derived Volume {args.volume} from data directory '{data_path_name}'")
        except Exception as e:
            logging.warning(f"Could not automatically detect volume from data-dir {args.data_dir}: {e}")
            
    print(f"Starting Ingestion Engine (Target Volume: {args.volume or 'Unknown'})")
    
    with GillIngestionEngine(args.weaviate_host, args.weaviate_port, args.ollama_url, args.ollama_model) as engine:
        if args.visualize:
            engine.visualize_connections()
        elif args.page:
            # Auto-detect qwen dir logic
            base_data = Path(args.data_dir)
            qwen_dir = next(base_data.glob("qwen*"), None)
            if not qwen_dir:
                qwen_dir = base_data / "qwen_qwen3-vl-235b-a22b-thinking"
             
            chunks = engine.process_page(
                args.page,
                base_data,
                Path(args.alignment_dir),
                qwen_dir,
                args.volume,
                args.recycle_entities,
                Path(args.entity_cache_dir)
            )
            print(f"[OK] Test complete: {chunks} chunks ingested for {args.page}")
        else:
            base_data = Path(args.data_dir)
            qwen_dir = next(base_data.glob("qwen*"), base_data / "qwen_qwen3-vl-235b-a22b-thinking")
            chunks = engine.run_batch(args.data_dir, args.alignment_dir, qwen_dir.name, None, args.volume, args.recycle_entities, args.limit, args.entity_cache_dir)
            print(f"[OK] Batch complete: {chunks} chunks total")
        
        if engine.has_failures:
            print("[ERROR] Ingestion finished with errors.")
            sys.exit(1)
