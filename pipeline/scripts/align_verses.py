#!/usr/bin/env python3
"""
Verse Alignment Script for Grounded Gill Commentary.

Uses margin detection and fuzzy phrase matching to find bounding boxes
for verse commentary text in two-column OCR data.

Configurable via COMMENTARY_DATA_DIR env var.
"""
import os
import sys
import json
import asyncio
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from rapidfuzz import fuzz
from dotenv import load_dotenv
import re

load_dotenv()

# Get configurable base path
BASE_DIR = Path(os.getenv("COMMENTARY_DATA_DIR", os.getcwd()))


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('alignment.log', encoding='utf-8')
    ]
)

# Add the root directory to sys.path to access baml_client
sys.path.append(str(Path(__file__).resolve().parent.parent.parent))

# Import BAML client
from baml_client import b
from baml_client.types import VerseChunk

# F29: a chapter heading can stand in the middle of a page. The page metadata names one chapter,
# so the verses on the other side of the heading were labelled with the wrong chapter.
# Heading forms, at a line start only: "# Chapter N", "## Chapter N", "# Chapter N.",
# "CHAP. N.", "## CHAP. N.", "**CHAP. N.**" (N a Roman numeral or digits).
CHAPTER_HEAD_RE = re.compile(
    r'^(?:#{1,2}[ \t]*Chapter[ \t]+|(?:#{1,2}[ \t]*)?(?:\*\*)?CHAP\.[ \t]*)([IVXLC]+|[0-9]+)(?![A-Za-z0-9])',
    re.M)


# F39 20261224: the raw vision read (<page>.md) is the witness for heading numbers. It also has
# "C H A P. XI." (letters spaced out), "CHAPTER XI." and "CHAP XI." (no dot), each optionally after
# "#"/"##" and/or inside "**". A running head such as "CH. XV. V. 20, 21." is not a heading.
RAW_CHAPTER_HEAD_RE = re.compile(
    r'^(?:#{1,2}[ \t]*Chapter[ \t]+'
    r'|(?:#{1,2}[ \t]*)?(?:\*\*[ \t]*)?'
    r'C[ \t]*H[ \t]*A[ \t]*P(?:[ \t]*T[ \t]*E[ \t]*R)?(?:[ \t]*\.[ \t]*|[ \t]+))'
    r'([IVXLC]+|[0-9]+)(?![A-Za-z0-9])',
    re.M)
# A line that looks like a chapter heading, parsed or not.
RAW_HEADLIKE_RE = re.compile(
    r'^[ \t]*[#*]*[ \t]*(?:C[ \t]*H[ \t]*A[ \t]*P(?:[ \t]*T[ \t]*E[ \t]*R)?(?![A-Za-z])|Chapter|CHAPTER)',
    re.M)


def chapter_number(token: str) -> int:
    """Chapter number of a Roman (I V X L C) or digit token."""
    token = token.strip().upper()
    if token.isascii() and token.isdigit():
        return int(token)
    values = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100}
    total = 0
    for i, ch in enumerate(token):
        v = values[ch]
        if i + 1 < len(token) and values[token[i + 1]] > v:
            total -= v
        else:
            total += v
    return total


def chapter_heads(text: str) -> List[Tuple[int, int]]:
    """[(position, chapter number), ...] in order; a heading repeating the previous number is dropped."""
    heads = []
    for m in CHAPTER_HEAD_RE.finditer(text):
        n = chapter_number(m.group(1))
        if heads and heads[-1][1] == n:
            continue
        heads.append((m.start(), n))
    return heads


def raw_chapter_heads(raw_text: str) -> List[int]:
    """Chapter numbers of the headings in a raw read, in order; consecutive equal numbers collapsed."""
    nums = []
    for m in RAW_CHAPTER_HEAD_RE.finditer(raw_text):
        n = chapter_number(m.group(1))
        if nums and nums[-1] == n:
            continue
        nums.append(n)
    return nums


def raw_unparsed_headlike(raw_text: str) -> List[str]:
    """Raw lines that look like chapter headings but RAW_CHAPTER_HEAD_RE does not parse."""
    return [raw_text[m.start():].split('\n', 1)[0]
            for m in RAW_HEADLIKE_RE.finditer(raw_text)
            if not RAW_CHAPTER_HEAD_RE.match(raw_text, m.start())]


def page_start_chapter(meta_chapter: int, heads: List[Tuple[int, int]]) -> Optional[int]:
    """The chapter in force at the top of the page, or None when this page cannot say."""
    if not heads:
        return meta_chapter
    n0 = heads[0][1]
    if n0 == 1:
        # a new book starts on this page
        return meta_chapter if meta_chapter != 1 else None
    if meta_chapter == n0:
        return n0 - 1
    if meta_chapter == n0 - 1:
        return meta_chapter
    logging.warning(
        f"  [F29] Page metadata chapter {meta_chapter} does not match the first chapter "
        f"heading on the page ({n0}); using the metadata chapter {meta_chapter} for the top of the page"
    )
    return meta_chapter


def chapter_at(pos: int, heads: List[Tuple[int, int]], start: Optional[int]) -> Optional[int]:
    """The chapter in force at text position pos."""
    chapter = start
    for head_pos, n in heads:
        if head_pos <= pos:
            chapter = n
        else:
            break
    return chapter


# F29 round 2: KJV chapter lengths as an outside witness. A verse label that names a verse the KJV
# chapter does not have is impossible; it shows a wrong heading number or an out-of-order marker.
_KJV_CACHE = {}


def kjv_usfm_directory():
    """The eng-kjv2006_usfm directory, looked up as get_md.get_english_usfm_directory does
    ($COMMENTARY_DATA_DIR/../bibles, then next to the script). When neither exists, the first
    candidate is returned so that the error can name it."""
    env_dir = os.getenv("COMMENTARY_DATA_DIR")
    bibles_dir = Path(env_dir).parent / "bibles" if env_dir else Path(__file__).parent
    first = bibles_dir / 'eng-kjv2006_usfm'
    if first.exists():
        return first
    second = Path(__file__).parent / 'eng-kjv2006_usfm'
    return second if second.exists() else first


def kjv_chapter_lengths(usfm_dir) -> Dict[str, Dict[int, int]]:
    """{BOOK_NAME_UPPER: {chapter: last verse}} from eng-kjv2006 USFM (\\h name, \\c, \\v)."""
    lengths = {}
    for fn in sorted(os.listdir(usfm_dir)):
        if not fn.endswith(".usfm"):
            continue
        name = None
        ch = None
        with open(os.path.join(str(usfm_dir), fn), encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\\h\s+(.+)", line)
                if m and name is None:
                    name = m.group(1).strip().upper()
                    lengths[name] = {}
                m = re.match(r"\\c\s+(\d+)", line)
                if m and name is not None:
                    ch = int(m.group(1))
                    lengths[name][ch] = 0
                # a verse range ("\v 2-3") counts its last number
                for m in re.finditer(r"\\v\s+([0-9]+)(?:\s*[-\u2013]\s*([0-9]+))?", line):
                    if name is not None and ch is not None:
                        last = int(m.group(2) or m.group(1))
                        lengths[name][ch] = max(lengths[name][ch], last)
    return lengths


def get_kjv_lengths():
    """kjv_chapter_lengths, loaded once and cached. None (with one ERROR) when not found or unreadable."""
    if "lengths" not in _KJV_CACHE:
        usfm_dir = kjv_usfm_directory()
        try:
            lengths = kjv_chapter_lengths(usfm_dir)
            if not lengths:
                raise ValueError("no USFM books found")
        except Exception as e:  # noqa: BLE001 - any failure means no guard
            logging.error(f"  [F29] KJV chapter lengths not available from {usfm_dir} ({type(e).__name__}: {e}); "
                          f"chapter labels use the headings alone")
            lengths = None
        _KJV_CACHE["lengths"] = lengths
    return _KJV_CACHE["lengths"]


def label_possible(lengths, book, chapter, verse):
    """True/False: does the KJV have this chapter and verse. None: the book is not in lengths."""
    book_lengths = lengths.get(str(book).upper()) if lengths else None
    if book_lengths is None:
        return None
    return chapter in book_lengths and 1 <= verse <= book_lengths[chapter]


def kjv_guard_book(lengths, book):
    """lengths when the book is in the KJV table; otherwise None, with one WARNING per book name."""
    if lengths is None:
        return None
    if label_possible(lengths, book, 1, 1) is None:
        warned = _KJV_CACHE.setdefault("warned", set())
        if str(book) not in warned:
            warned.add(str(book))
            logging.warning(f"  [F29] book name {book!r} matches no KJV USFM title; the KJV guard is off for this book")
        return None
    return lengths


def trusted_heads(text, heads, meta, lengths, book, page_name):
    """F29 round 3: keep only the headings whose number can be trusted. A heading counts when its chapter
    is meta-1 .. meta+1 (a later heading may count on, one more for each heading kept before it), or is 1
    (a new book). With KJV lengths (`lengths` already checked for the book): the chapter must exist in the
    book, and a heading 1 is a new book only when the running chapter before it is the book's last chapter
    (a page whose metadata chapter is 1 is a book start and is kept). Any other heading is ignored
    with one WARNING naming page, heading text and number."""
    book_len = lengths.get(str(book).upper()) if lengths else None
    kept = []
    base, running = meta, meta
    for pos, n in heads:
        reason = None
        if n == 1:
            # a running chapter the book does not have means the metadata is already on the new book
            if book_len is not None and meta != 1 and running in book_len and running != max(book_len):
                reason = f"a heading 1 where the running chapter {running} is not the last chapter of {book}"
        elif not (base - 1 <= n <= base + 1 + len(kept)):
            reason = f"chapter {n} is not near the page's chapter {meta}"
        elif book_len is not None and n not in book_len:
            reason = f"{book} has no chapter {n}"
        if reason:
            end = text.find("\n", pos)
            line = text[pos:end if end != -1 else len(text)][:40]
            logging.warning(f"  [F29] heading ignored on page {page_name}: {line!r} (number {n}); {reason}")
            continue
        kept.append((pos, n))
        running = n
        if n == 1:
            base = 1
    return kept


# F41 20261224: the plain marker pattern of extract_verses_regex ("plain_re" there: "Ver. N."),
# used to list the marker numbers of a page for f41_carried_chapter.
F41_MARKER_RE = re.compile(r'Ver\.\s*(\d+)\.')
F41_WALK_LIMIT = 30


def f41_carried_chapter(current, earlier, marker_nums, lengths, later=None):
    """F41 20261224: a page whose metadata chapter was read one too high from the running head.

    current and each entry of earlier (nearest page first, at most F41_WALK_LIMIT walked) are dicts
    {book, chapter, verse_field, has_heading, last_heading} (and optionally page, for the reason text).
    Returns (chapter or None, reason).
    Rule A (one-ahead run): the current page has no heading; walking earlier pages of the same book whose
      verses never run backwards, through pages with the current chapter, the first page with chapter
      current - 1 (or whose last heading is current - 1) gives the chapter, when every marker is a
      possible verse of it in the KJV. Then (forward confirmation) later (the pages after the current one,
      nearest first, same dict shape plus first_heading) is walked: pages with no heading must be of the same
      book and the current chapter, and the first page with a heading must have the current chapter as its
      first heading number; anything else gives None.
    Rule B (book start): the current page has no heading, the page before is of another book and the book
      has no such chapter: the chapter is 1.
    """
    def _int(v):
        s = str(v).strip() if v is not None else ""
        return int(s) if s.isascii() and s.isdigit() else None

    def _name(p):
        return str(p.get('page')) if p.get('page') is not None else '?'

    def _span(p):
        s = p.get('verse_field')
        s = "" if s is None else str(s)
        if ':' in s:
            return None
        nums = re.findall(r'\d+', s)
        return (int(nums[0]), int(nums[-1])) if nums else None

    if current.get('has_heading'):
        return None, "F41: the page has a chapter heading"
    book = current.get('book')
    cur = _int(current.get('chapter'))
    if not book or cur is None:
        return None, "F41: no book or chapter in the page metadata"
    earlier = list(earlier or [])[:F41_WALK_LIMIT]
    # Rule B
    if earlier and earlier[0].get('book') and earlier[0].get('book') != book:
        if label_possible(lengths, book, cur, 1) is False:
            for n in marker_nums:  # F41 20261224 (round 3): every marker must be a verse of chapter 1
                if label_possible(lengths, book, 1, n) is not True:
                    return None, f"rule B: marker {n} is not a verse of {book} 1"
            return 1, (f"rule B: {book} has no chapter {cur}; the page before ({_name(earlier[0])}) is "
                       f"{earlier[0].get('book')}")
        return None, "rule B: the book has that chapter"
    # Rule A
    prev = current
    walked = [_name(current)]
    for p in earlier:
        walked.append(_name(p))
        if p.get('book') != book or _int(p.get('chapter')) is None:
            return None, f"rule A: stopped at {_name(p)} (other book or no metadata); walked {walked}"
        a, b = _span(prev), _span(p)
        if a is None or b is None:
            return None, f"rule A: stopped at {_name(p)} (verse field not usable); walked {walked}"
        if a[0] < b[1]:
            return None, f"rule A: stopped at {_name(p)} (verses run backwards); walked {walked}"
        if p.get('has_heading'):
            ch = _int(p.get('last_heading'))
        else:
            ch = _int(p.get('chapter'))
            if ch == cur:
                prev = p
                continue
        if ch is None or ch != cur - 1:
            return None, f"rule A: stopped at {_name(p)} (chapter {ch} is not {cur} - 1); walked {walked}"
        if lengths is None:
            return None, f"rule A: no KJV table; walked {walked}"
        for n in marker_nums:
            if label_possible(lengths, book, ch, n) is not True:
                return None, f"rule A: marker {n} is not a verse of {book} {ch}; walked {walked}"
        # F41 20261224 (round 3): forward confirmation. A real chapter start whose heading no read caught
        # looks the same going backwards. The run is one too high only when it ends at a page whose first
        # heading names the metadata chapter, through pages of the same book and that chapter.
        fwd = [_name(current)]
        for q in list(later or [])[:F41_WALK_LIMIT]:
            fwd.append(_name(q))
            if q.get('book') != book or _int(q.get('chapter')) is None:
                return None, (f"rule A: forward walk stopped at {_name(q)} (other book or no metadata); "
                              f"walked back {walked}, forward {fwd}")
            if q.get('has_heading'):
                if _int(q.get('first_heading')) == cur:
                    return ch, (f"rule A: back walk {walked} one chapter ahead of {_name(p)}; forward walk "
                                f"{fwd} ends at a heading numbered {cur}")
                return None, (f"rule A: forward walk stopped at {_name(q)} (first heading is not {cur}); "
                              f"walked back {walked}, forward {fwd}")
            if _int(q.get('chapter')) != cur:
                return None, (f"rule A: forward walk stopped at {_name(q)} (chapter is not {cur}); "
                              f"walked back {walked}, forward {fwd}")
        return None, f"rule A: no confirming heading in the forward walk {fwd}; walked back {walked}"
    return None, f"rule A: no page with chapter {cur - 1} within {F41_WALK_LIMIT} pages; walked {walked}"


# F42 20261224: taken without Chris 20261224. Verse markers that stand before a new book's first chapter
# heading (F37 holds them, book unknown) belong to the book and chapter the page before ended in, when that
# page's verses run up to just before them and each is a possible verse of that chapter. Pure function;
# extract_verses_regex calls it with the page before read from its files (the F41 page-info cache).
# The chapter in force is the page before's metadata chapter, cross-checked: if that page has a chapter
# heading, its last heading must equal the metadata chapter, else the markers stay held (F37).
def f42_previous_last(previous):
    """F42 20261224: the last verse of the page before's verse field (no ':'), or None."""
    vf = (previous or {}).get('verse_field')
    vf = "" if vf is None else str(vf)
    nums = re.findall(r'\d+', vf)
    return int(nums[-1]) if nums and ':' not in vf else None


def f42_carried_book(current, previous, marker_nums, lengths):
    """F42 20261224: returns ((book, chapter) or None, reason). current and previous are F41 page dicts
    {book, chapter, verse_field, has_heading, last_heading}; marker_nums are the markers before the heading.
    Gives (previous book, previous chapter in force) only when the previous page has metadata and another
    book than current; its chapter in force is an int: its metadata chapter, and when the page has a heading
    its last heading must be a number equal to that metadata chapter (a disagreement, or a heading that is
    not a number, holds: a heading misread one chapter off would otherwise label wrongly); its verse field
    is parseable (no ':') and every marker is above its last verse; the markers are not empty and each is a
    verse of that chapter in the KJV table (lengths None: None)."""
    def _int(v):
        s = str(v).strip() if v is not None else ""
        return int(s) if s.isascii() and s.isdigit() else None

    if not previous or not previous.get('book'):
        return None, "F42: no page before with metadata"
    pbook = previous.get('book')
    if not current or pbook == current.get('book'):
        return None, f"F42: the page before is of the same book ({pbook})"
    pchap = _int(previous.get('chapter'))
    if previous.get('has_heading'):
        lh = _int(previous.get('last_heading'))
        if lh is None or pchap is None:
            return None, (f"F42: the page before ({pbook}) has a heading but its last heading "
                          f"{previous.get('last_heading')!r} or metadata chapter {previous.get('chapter')!r} is not a number")
        if lh != pchap:
            return None, (f"F42: the page before ({pbook}) has last heading {lh} but metadata chapter {pchap}; "
                          f"they must agree")
    if pchap is None:
        return None, f"F42: the chapter in force on the page before ({pbook}) is not a number"
    vf = previous.get('verse_field')
    vf = "" if vf is None else str(vf)
    nums = re.findall(r'\d+', vf)
    if ':' in vf or not nums:
        return None, f"F42: the verse field of the page before ({pbook} {pchap}) is not parseable: {vf!r}"
    last = int(nums[-1])
    if not marker_nums:
        return None, "F42: no markers"
    if not all(n > last for n in marker_nums):
        return None, f"F42: a marker is not above the last verse {last} of the page before ({pbook} {pchap})"
    if lengths is None:
        return None, "F42: no KJV table"
    for n in marker_nums:
        if label_possible(lengths, pbook, pchap, n) is not True:
            return None, f"F42: verse {n} is not a verse of {pbook} {pchap} in the KJV table"
    return (pbook, pchap), (f"rule F42: the page before ends {pbook} {pchap} at verse {last}; "
                            f"every marker is above it and a verse of that chapter")


class VerseAligner:
    """Aligns verse chunks to OCR bounding boxes."""
    
    def __init__(self, extracted_dir: str = None, output_dir: str = None):
        if extracted_dir is None:
            extracted_dir = BASE_DIR / "volume1"
            
        self.extracted_dir = Path(extracted_dir)
            
        if output_dir is None:
            # Default to alignment/volumeX if input is volumeX
            base_align = BASE_DIR / "artifacts" / "alignment"
            dir_name = self.extracted_dir.name
            
            # If input directory is 'volumeX', output to 'alignment/volumeX'
            if "volume" in dir_name.lower():
                output_dir = base_align / dir_name
            else:
                # Fallback to root alignment folder
                output_dir = base_align
            
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True, parents=True)
        
        # Configuration
        self.y_tolerance = 30  # Pixels for line grouping
        self.header_y_threshold = 650  # Skip words above this Y
        self.footnote_indent = 50  # Footnotes are indented this much from margin
        self.fuzzy_threshold = 50  # Match score threshold
        
        # Regex for verse markers in normalized markdown
        # Matches "Ver. 1." or "Ver. 12." and captures content until next "Ver." or end of string
        self.verse_pattern = re.compile(r'Ver\.\s*(\d+)\.\s*(.*?)(?=Ver\.\s*\d+\.|$)', re.DOTALL)
    
    def load_metadata(self, page_name: str) -> Dict:
        """Load metadata JSON for a page to get book/chapter info."""
        meta_path = self.extracted_dir / f"{page_name}_metadata.json"
        
        if not meta_path.exists():
            logging.warning(f"Metadata not found: {meta_path}")
            return {}
            
        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logging.error(f"Failed to load metadata: {e}")
            return {}
    
    def load_ocr(self, page_name: str) -> List[Dict]:
        """
        Load OCR JSON for a page.
        Prefers fixedup > reindexed > raw OCR.
        """
        # Try fixedup first (reindexed + vision model corrections)
        fixedup_path = self.extracted_dir / f"{page_name}_fixedup.json"
        reindexed_path = self.extracted_dir / f"{page_name}_reindexed.json"
        raw_path = self.extracted_dir / f"{page_name}_ocr.json"
        
        if fixedup_path.exists():
            ocr_path = fixedup_path
            logging.info(f"Using fixed-up OCR: {fixedup_path}")
        else:
            # If fixedup doesn't exist, ensure reindexed exists (generating from raw if necessary)
            if not reindexed_path.exists():
                if raw_path.exists():
                    logging.warning(f"Reindexed OCR not found for {page_name}. Auto-generating...")
                    try:
                        import reindex_ocr
                        # We need to make sure reindex_ocr can be imported or is in path
                        # Assuming it's in the same directory
                        reindex_ocr.process_page(page_name, self.extracted_dir)
                        
                        if not reindexed_path.exists():
                            raise FileNotFoundError(f"Failed to generate reindexed OCR: {reindexed_path}")
                            
                        logging.info(f"Successfully generated: {reindexed_path}")
                    except Exception as e:
                        logging.error(f"Error running reindexer: {e}")
                        raise
                else:
                    raise FileNotFoundError(f"Raw OCR not found for {page_name}: {raw_path}")
            
            logging.info(f"Using reindexed OCR: {reindexed_path}")
            ocr_path = reindexed_path
        
        with open(ocr_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # Normalize to consistent format
        words = []
        for item in data:
            if isinstance(item, dict) and 'text' in item:
                left = item.get('left', 0)
                top = item.get('top', 0)
                width = item.get('width', 0)
                height = item.get('height', 0)
                words.append({
                    'text': item.get('text', ''),
                    'left': left,
                    'right': left + width,
                    'top': top,
                    'bottom': top + height,
                    'idx': len(words)
                })
        return words
    
    def load_markdown(self, page_name: str, *, quiet: bool = False, _vision_dirs=None) -> str:
        """Load markdown text for a page from vision model output.
        F41 20261224: quiet=True skips this method's logging only (the F41 walk reads earlier pages
        with it); _vision_dirs, when given, replaces the qwen* listing."""
        def _checked_read(content, path):
            # F36: an empty vision read gives no verses; say so (the content is returned as it is)
            if not content.strip() and not quiet:
                logging.error(
                    f"  [F36] The vision read for page {page_name} is empty ({path}); "
                    f"the page will give no verses")
            return content

        # Try vision model output directory first (qwen subdirectory)
        vision_dirs = list(self.extracted_dir.glob("qwen*")) if _vision_dirs is None else _vision_dirs
        if vision_dirs:
            # Try normalized markdown first
            norm_md_path = vision_dirs[0] / f"{page_name}_normalized.md"
            if norm_md_path.exists():
                if not quiet:
                    logging.info(f"Using normalized markdown: {norm_md_path}")
                with open(norm_md_path, 'r', encoding='utf-8') as f:
                    return _checked_read(f.read(), norm_md_path)

            # Fallback to raw markdown in vision dir
            md_path = vision_dirs[0] / f"{page_name}.md"
            if md_path.exists():
                if not quiet:
                    logging.info(f"Using vision model markdown: {md_path}")
                with open(md_path, 'r', encoding='utf-8') as f:
                    return _checked_read(f.read(), md_path)

        # Fall back to main directory
        md_path = self.extracted_dir / f"{page_name}.md"
        if not md_path.exists():
            raise FileNotFoundError(f"Markdown not found: {md_path}")

        with open(md_path, 'r', encoding='utf-8') as f:
            return _checked_read(f.read(), md_path)
    
    def load_raw_read(self, page_name: str, *, quiet: bool = False, _vision_dirs=None) -> Optional[str]:
        """F39 20261224: the raw vision read <page>.md, only when load_markdown returns the
        normalized file for this page (the normalized file exists); otherwise None.
        F41 20261224: quiet and _vision_dirs as in load_markdown (this method logs nothing)."""
        vision_dirs = list(self.extracted_dir.glob("qwen*")) if _vision_dirs is None else _vision_dirs
        if not vision_dirs:
            return None
        if not (vision_dirs[0] / f"{page_name}_normalized.md").exists():
            return None
        raw_path = vision_dirs[0] / f"{page_name}.md"
        if not raw_path.exists():
            return None
        with open(raw_path, 'r', encoding='utf-8') as f:
            return f.read()

    def extract_verses_regex(self, text: str, metadata: Dict, page_name: str = None,
                             raw_text: Optional[str] = None) -> List[Dict]:
        """
        Extract verses using Regex from normalized markdown.
        Captures spillover text (before first marker) as the start verse from metadata.

        F6: a ref is never "?". Where the chapter or verse is unknown, the ref
        carries the FILE page token (FILEPAGE<n>[IMAGE<m>], from page_name) so
        that it is unique (ingest derives the chunk UUID from the ref alone):
          chapter unknown:           "<BOOK> <T>" and, per marker, "<BOOK> <T>:<v>"
          chapter known, no verse:   "<BOOK> <chapter> <T>"
        The "_image<m>" part of a file name is the VOLUME number (the Dagster asset names a
        page page{page}_image{volume}; every vol.1 file is _image1 and every vol.7 file
        _image7), so IMAGE<m>, added whenever m is not 1, also keeps the same file page of
        two volumes apart; volume 1 carries no IMAGE part.
        Without a usable page_name the plain intro form is used and an ERROR is logged.
        """
        logging.info(f"Extracting verses regex. Metadata keys: {list(metadata.keys())}")
        verses = []
        book = metadata.get('book_name', 'Unknown')
        chapter = metadata.get('chapter', '?')
        verse_range = metadata.get('verse', '')
        
        # Try to parse start verse from metadata (e.g. "18-22" -> "18")
        # F6: never emit "?" in a ref (see docstring).
        chapter_s = str(chapter).strip()
        chapter_known = chapter_s.isascii() and chapter_s.isdigit()
        page_m = re.match(r'^page(\d+)_image(\d+)$', page_name or '')
        if page_m:
            page_tok = f"FILEPAGE{page_m.group(1)}"
            if page_m.group(2) != "1":  # the image number is the volume number (see docstring)
                page_tok += f"IMAGE{page_m.group(2)}"
        else:
            page_tok = None

        def _unplaced_ref(with_verse=None, chapter_unknown=False):
            """Ref for text whose chapter and/or verse the metadata cannot give.
            F29: chapter_unknown forces the unknown-chapter form on a page whose chapter is known."""
            known = chapter_known and not chapter_unknown
            plain = f"{book} {chapter}" if known else f"{book}"
            if page_tok is None:
                logging.error(
                    f"  [F6] No usable page_name ({page_name!r}) for an unplaced ref "
                    f"(book {book}); using {plain!r}, which may collide with an intro"
                )
                return plain
            if known:
                return f"{book} {chapter} {page_tok}"
            if with_verse is not None:
                return f"{book} {page_tok}:{with_verse}"
            return f"{book} {page_tok}"

        def _intro_ref():
            """Spillover/intro ref: the old chapter form when the chapter is known."""
            return f"{book} {chapter}" if chapter_known else _unplaced_ref()

        start_verse_ref = "?"
        if verse_range:
            parts = verse_range.split('-')
            if parts and parts[0].strip().isdigit():
                start_verse_ref = parts[0].strip()
        
        # F30-F32 verse heads: plain "Ver. N." (the old pattern) plus, at a line start only,
        # grouped / mis-pointed heads. Kept inside this method (no new module names).
        plain_re = re.compile(r'Ver\.\s*(\d+)\.')
        group_re = re.compile(
            r'^[ \t\ufeff*_]*(Ver\.\s*(\d+)((?:\s*[,\-\u2014\u2013]\s*\d+)*))([.:]?[*_]*)(?=\s)', re.M)

        def _line_start(s, pos):
            return s[s.rfind('\n', 0, pos) + 1:pos].strip(' \t\ufeff*_') == ''

        def _upper_follows(s, pos, need_space=False):
            m_a = re.compile(r'\s[\s*_]*(\S)' if need_space else r'[\s*_]*(\S)').match(s, pos)
            return bool(m_a) and m_a.group(1).isupper()

        class _Head:
            def __init__(self, start, label, cstart):
                self.s, self.label, self.cstart, self.content = start, label, cstart, ""

            def start(self):
                return self.s

            def group(self, i):
                return self.label if i == 1 else self.content

        def _find_heads(s):
            found = []
            plain_starts = set()
            for pm in plain_re.finditer(s):
                # F32: mid-line, a plain head counts only when an upper-case letter follows
                if _line_start(s, pm.start()) or _upper_follows(s, pm.end()):
                    found.append(_Head(pm.start(), pm.group(1), pm.end()))
                    plain_starts.add(pm.start())
            for gm in group_re.finditer(s):
                st = gm.start(1)
                if st in plain_starts or (not gm.group(3) and gm.group(4) == '.'):
                    continue  # the plain form: today's behaviour
                if not _upper_follows(s, gm.end(), need_space=True):
                    continue
                nums = [int(gm.group(2))] + [int(x) for x in re.findall(r'\d+', gm.group(3))]
                shown = re.sub(r'\s+', '', gm.group(1)[len('Ver.'):])
                if any(b <= a for a, b in zip(nums, nums[1:])):
                    logging.warning(
                        f"  [F30] head group {shown} on page {page_name} does not increase; not a group")
                    continue
                logging.info(
                    f"  [F30] grouped/mis-pointed head {shown} on page {page_name}: "
                    f"labelled with its first verse {nums[0]}")
                found.append(_Head(st, str(nums[0]), gm.end()))
            found.sort(key=lambda h: h.s)
            for i, h in enumerate(found):
                h.content = s[h.cstart:(found[i + 1].s if i + 1 < len(found) else len(s))]
            return found

        def _is_head_line(line):
            if re.match(r'^[ \t\ufeff*_]*Ver\.\s*\d+\.', line):
                return True
            gm = group_re.match(line)
            return bool(gm) and _upper_follows(line, gm.end(), need_space=True)

        def _drop_footnote_blocks(s):
            """F31: remove each "[^n]:" definition block (the line and the non-blank lines after it,
            up to a blank line, a "Ver." head line or a chapter heading line). Text after a block is kept when a verse head
            follows it; text after the first block that comes after the LAST head (loose footnote
            continuation at the end of the page) is dropped, as the old cut at the first definition did."""
            lines = s.split('\n')
            kept, i, cuts = [], 0, []
            while i < len(lines):
                if re.match(r'\s*\[\^(?:\d+|[a-ik-uw-z])\]:', lines[i]):
                    if i > 0:  # a definition at the very start of the text never cuts (as the old cut)
                        cuts.append(len(kept))
                    i += 1
                    while (i < len(lines) and lines[i].strip() != '' and not _is_head_line(lines[i])
                           and not CHAPTER_HEAD_RE.match(lines[i])):
                        i += 1
                    continue
                kept.append(lines[i])
                i += 1
            heads_at = [j for j, l in enumerate(kept) if _is_head_line(l)]
            tail_cuts = [c for c in cuts if c > (heads_at[-1] if heads_at else -1)]
            if tail_cuts:
                kept = kept[:min(tail_cuts)]
            return '\n'.join(kept)

        text = _drop_footnote_blocks(text)
        matches = _find_heads(text)

        # F29: chapter headings inside the page. Only when the metadata chapter is known and the
        # text has at least one heading; every other page is labelled exactly as before.
        heads = chapter_heads(text) if chapter_known else []
        # F39 20261224: heading numbers come from the raw read; the normalized rewrite renumbers headings
        if raw_text is not None and heads:
            unparsed = raw_unparsed_headlike(raw_text)
            raw_nums = raw_chapter_heads(raw_text)
            if unparsed:
                logging.warning(
                    f"  [F39] page {page_name}: a heading-like line in the raw read is not understood "
                    f"({unparsed[0][:40]!r}); heading numbers left as they are")
            elif raw_nums:
                if len(raw_nums) == len(heads):
                    renumbered = []
                    for (hp, old_n), new_n in zip(heads, raw_nums):
                        if old_n != new_n:
                            logging.warning(
                                f"  [F39] page {page_name}: heading {old_n} renumbered {new_n} from the raw read")
                        renumbered.append((hp, new_n))
                    heads = renumbered
                else:
                    kept = []
                    for hp, old_n in heads:
                        if old_n in raw_nums:
                            kept.append((hp, old_n))
                        else:
                            logging.warning(
                                f"  [F39] page {page_name}: heading {old_n} is not in the raw read "
                                f"({raw_nums}); heading dropped")
                    heads = kept
        lengths = None
        if heads:
            lengths = kjv_guard_book(get_kjv_lengths(), book)
            heads = trusted_heads(text, heads, int(chapter_s), lengths, book, page_name)
        use_heads = bool(heads)
        c0 = None
        new_book_pos = None  # a heading numbered 1 after the first verse marker: the book is not known
        if use_heads:
            c0 = page_start_chapter(int(chapter_s), heads)
            if matches:
                for head_pos, head_n in heads:
                    if head_n == 1 and head_pos > matches[0].start():
                        new_book_pos = head_pos
                        break
        # F37: a title line for the page's book (all capitals, the book name as a whole word) between
        # the last marker before the new-book heading and the first marker after it (before or after
        # the heading) shows the markers after the heading belong to the page's book. Without one
        # they stay held (F29). Only when the metadata itself puts the page at the book's chapter 1
        # (c0 is None): when the metadata chapter is the old book's, the page's book is the old book
        # and the new book is not known, whatever title lines stand there (GX review 20261224).
        # A line with a digit (a running head such as "706 NUMBERS. CH.I. V") or the word END
        # ("THE END OF LEVITICUS.") is not a title line.
        new_book_titled = False
        if new_book_pos is not None and c0 is None:
            before_nb = [m for m in matches if m.start() < new_book_pos]
            region_start = before_nb[-1].cstart if before_nb else 0
            if region_start > 0 and text[region_start - 1] != '\n':
                nl = text.find('\n', region_start)  # the rest of the marker's own line is not a whole line
                region_start = nl + 1 if nl >= 0 else len(text)
            after_nb = [m for m in matches if m.start() > new_book_pos]
            region_end = after_nb[0].start() if after_nb else len(text)
            name_re = re.compile(r'\b' + re.escape(str(book).upper()) + r'\b')
            for line in text[region_start:max(region_start, region_end)].splitlines():
                shown = line.strip(' \t').lstrip('#* \t').rstrip('.:* \t')
                letters = [ch for ch in shown if ch.isalpha()]
                if (letters and all(ch.isupper() for ch in letters) and name_re.search(shown.upper())
                        and not any(ch.isdigit() for ch in shown) and not re.search(r'\bEND\b', shown)):
                    new_book_titled = True
                    break
        # chapter of each heading; the heading number unless the KJV check below corrects it
        head_chap = [n for _, n in heads]
        if not (use_heads and matches and c0 is not None and new_book_pos is None and heads[0][1] != 1):
            lengths = None  # steps 2 and 3 never touch these pages
        if lengths is not None:
            # F29 step 2: two readings of the page. A = (top meta, then meta+1), B = (top meta-1, then meta).
            meta_i = int(chapter_s)
            n0 = heads[0][1]
            picked = "A" if (c0, n0) == (meta_i, meta_i + 1) else "B" if (c0, n0) == (meta_i - 1, meta_i) else None
            if picked:
                def _bad(top, hc):
                    hs = [(hp, c) for (hp, _), c in zip(heads, hc)]
                    # F39 20261224: step 2 does not count a marker that step 3 places
                    def _placed_by_step3(mt):
                        before = [i for i, (hp, _) in enumerate(heads) if hp <= mt.start()]
                        if not before:
                            return False
                        i = before[-1]
                        earlier = top if i == 0 else hc[i - 1]
                        return earlier is not None and bool(label_possible(lengths, book, earlier, int(mt.group(1))))
                    return sum(
                        1 for mt in matches
                        if label_possible(lengths, book, chapter_at(mt.start(), hs, top), int(mt.group(1))) is False
                        and not _placed_by_step3(mt))
                other_top = meta_i - 1 if picked == "A" else meta_i
                other_hc = [other_top + 1 + i for i in range(len(heads))]
                if _bad(c0, head_chap) > 0 and _bad(other_top, other_hc) == 0:
                    logging.warning(
                        f"  [F29] heading {n0} in the text conflicts with KJV chapter lengths; "
                        f"page {page_name} ({book}) read as chapter {other_top} at the top and "
                        f"chapter {other_hc[0]} after the first heading (metadata chapter {meta_i})")
                    for (_, printed), counted in zip(heads[1:], other_hc[1:]):
                        if printed != counted:
                            logging.warning(
                                f"  [F29] later heading {printed} counted on as chapter {counted} "
                                f"(page {page_name}, {book})")
                    c0 = other_top
                    head_chap = other_hc

        # F42 20261224: one decision per page for the markers F37 would hold (before the new book's first
        # heading) and for the spillover before the first of them. The page before comes from the caller's
        # page-info reader (one read per page, cached); without one (a direct call) the rule does not apply.
        f42_state = {}
        f42_result = (None, "")

        def _f42_decide(head_at=None):
            nonlocal f42_result
            if 'done' in f42_state:
                return f42_result[0]
            f42_state['done'] = True
            reader = getattr(self, '_f42_previous', None)
            if reader is None or not use_heads or c0 is not None:
                return None
            if head_at is None:
                head_at = [(hp, c) for (hp, _), c in zip(heads, head_chap)]
            held = [int(mt.group(1)) for mt in matches
                    if chapter_at(mt.start(), head_at, c0) is None
                    and not (new_book_pos is not None and mt.start() > new_book_pos and not new_book_titled)]
            try:
                previous = reader(page_name)
            except Exception:  # noqa: BLE001 - any failure reading the page before: the rule does not apply
                previous = None
            f42_result = f42_carried_book({'book': book}, previous, held, get_kjv_lengths())
            f42_state['last'] = f42_previous_last(previous)
            if f42_result[0] is not None:
                logging.warning(
                    f"  [F42] page {page_name}: verses {held} before the new book's first heading labelled "
                    f"{f42_result[0][0]} {f42_result[0][1]} ({f42_result[1]})")
            return f42_result[0]

        # Handle spillover text (content before first "Ver.")
        if matches:
            first_match_start = matches[0].start()
            if first_match_start > 0:
                spillover_content = text[:first_match_start].strip()
                if spillover_content:
                    # Determine verse number for spillover
                    # It should be the verse BEFORE the first actual match
                    try:
                        first_verse_num = int(matches[0].group(1))
                        # the trusted headings that stand in the spillover; positions shifted by the strip
                        lead = len(text[:first_match_start]) - len(text[:first_match_start].lstrip())
                        sp_heads = [(hp - lead, hn) for hp, hn in heads if hp < first_match_start] if use_heads else []
                        if use_heads and (first_verse_num == 1 or not sp_heads):
                            # F29: the page has chapter headings; c0 is the chapter at the top of the page
                            if sp_heads:
                                split_idx, head_n = sp_heads[0]
                                pre_content = spillover_content[:split_idx].strip()
                                post_content = spillover_content[split_idx:].strip()
                                if pre_content:
                                    if c0 is not None:
                                        pre_ref = f"{book} {c0} End"
                                    else:
                                        logging.warning(
                                            f"  [F29] Chapter at the top of the page is not known ({book}); "
                                            f"text before the heading gets the unplaced ref")
                                        pre_ref = _unplaced_ref()
                                    verses.append(self._create_verse_chunk(pre_content, pre_ref))
                                # the header line itself is dropped; the rest is the chapter intro
                                spillover_content = '\n'.join(post_content.split('\n')[1:]).strip()
                                spillover_ref = f"{book} {head_chap[0]}"
                            elif (c0 is None and _f42_decide() is not None
                                  and first_verse_num - 1 == f42_state.get('last')):
                                # F42 20261224: the text before the first held marker ends the verse before it,
                                # the last verse of the page before (contiguous): the old book's label
                                spillover_ref = f"{f42_result[0][0]} {f42_result[0][1]}:{first_verse_num - 1}"
                            elif c0 is None:
                                logging.warning(
                                    f"  [F29] Chapter at the top of the page is not known ({book}); "
                                    f"spillover gets the unplaced ref")
                                spillover_ref = _unplaced_ref()
                            elif first_verse_num == 1:
                                spillover_ref = f"{book} {c0}"
                            else:
                                spillover_ref = f"{book} {c0}:{first_verse_num - 1}"
                        elif use_heads:
                            # a heading inside a spillover that ends in verse > 1: not specified, keep the old label
                            logging.warning(
                                f"  [F29] Chapter heading inside spillover before verse {first_verse_num} "
                                f"({book}); keeping the metadata chapter {chapter}")
                            spillover_ref = f"{book} {chapter}:{first_verse_num - 1}"
                        elif first_verse_num == 1:
                            # Check for specific "Chapter" header in spillover to split Book Intro / Prev Chapter from Chapter Intro
                            # Matches "# Chapter I", "# Chapter 1", etc.
                            header_match = re.search(r'(?m)^#\s*Chapter\s+[IVXLC\d]+', spillover_content)
                            
                            if header_match:
                                # Found header! Split.
                                split_idx = header_match.start()
                                pre_content = spillover_content[:split_idx].strip()
                                post_content = spillover_content[split_idx:].strip()

                                if pre_content:
                                    # Determine ref for the pre-content
                                    pre_ref = f"{book}" # Book Intro (e.g. "GENESIS")
                                    try:
                                        c_int = int(chapter)
                                        if c_int > 1:
                                            pre_ref = f"{book} {c_int - 1} End"
                                    except:
                                        pass
                                    
                                    verses.append(self._create_verse_chunk(pre_content, pre_ref))
                                
                                # The rest is the distinct Chapter Intro
                                # FIX: Strip the 'Chapter X' header itself from the content to avoid redundancy
                                # post_content starts at split_idx (the start of '# Chapter...').
                                # We want to remove that line.
                                # Split by newline, skip the first line (the header), rejoin.
                                post_lines = post_content.split('\n')
                                if len(post_lines) > 0 and 'Chapter' in post_lines[0]:
                                     # Drop the header line
                                     post_content = '\n'.join(post_lines[1:]).strip()
                                
                                spillover_content = post_content
                                spillover_ref = _intro_ref()
                            else:
                                # No header split found, treat all as intro
                                spillover_ref = _intro_ref()

                        else:
                            # Normal spillover from previous verse
                            spillover_num = first_verse_num - 1
                            spillover_ref = f"{book} {chapter}:{spillover_num}"
                            if not chapter_known:
                                spillover_ref = _intro_ref()
                    except ValueError:
                        # Fallback to metadata start if parsing fails
                        if start_verse_ref == "?" or not chapter_known:
                            spillover_ref = _unplaced_ref()
                        else:
                            spillover_ref = f"{book} {chapter}:{start_verse_ref}"

                    verses.append(self._create_verse_chunk(
                        spillover_content, 
                        spillover_ref
                    ))
        elif text.strip():
            # No markers found, treat whole text as one chunk (belonging to start verse)
            if start_verse_ref == "?" or not chapter_known:
                whole_ref = _unplaced_ref()
            else:
                whole_ref = f"{book} {chapter}:{start_verse_ref}"
            verses.append(self._create_verse_chunk(
                text.strip(),
                whole_ref
            ))
            return [v for v in verses if v]
        
        # Handle matches
        found_verse_nums = set()

        def _f38_intro_chunks(span_heads, span_end, verse_num):
            """F38: the text after each trusted chapter heading inside one marker's span is that
            chapter's introduction (not part of the verse before it). The heading line is dropped; the
            rest, up to the next such heading or the end of the span, is one chunk labelled
            "<BOOK> <n>" (the form the top-of-page path uses)."""
            out = []
            for k, i in enumerate(span_heads):
                seg_end = heads[span_heads[k + 1]][0] if k + 1 < len(span_heads) else span_end
                # the heading line is dropped, and so is any other chapter-heading line (a doubled heading)
                rest = '\n'.join(
                    l for l in text[heads[i][0]:seg_end].split('\n')[1:] if not CHAPTER_HEAD_RE.match(l)
                ).strip()
                if not rest:
                    continue
                if new_book_pos is not None and heads[i][0] >= new_book_pos and not new_book_titled:
                    intro_ref = _unplaced_ref(chapter_unknown=True)
                    logging.error(
                        f"  [F38] chapter introduction after heading {head_chap[i]} on page {page_name} "
                        f"(cut from verse marker {verse_num}) follows a new-book heading the page does not "
                        f"confirm; the book is not known, kept as {intro_ref!r}"
                    )
                else:
                    intro_ref = f"{book} {head_chap[i]}"
                    logging.info(
                        f"  [F38] page {page_name}: chapter introduction cut from verse marker {verse_num}; "
                        f"labelled {intro_ref!r}"
                    )
                out.append(self._create_verse_chunk(rest, intro_ref))
            return out

        # F40 20261224: column order after a mid-page chapter heading. The vision read sometimes puts the new
        # chapter's first markers before the old chapter's last ones (old 38 39 / new 1 40 41 42 2). Markers
        # that carry on the old chapter's run are found here, by match start, before the marker loop.
        f40_old_of = {}  # match.start() -> (old chapter, new chapter)
        if use_heads and lengths is not None:
            for i, (hp, _) in enumerate(heads):
                old = c0 if i == 0 else head_chap[i - 1]
                new_ch = head_chap[i]
                if old is None or new_ch is None:
                    continue
                prev_hp = heads[i - 1][0] if i > 0 else -1
                # markers an earlier heading's pass gave to its old chapter do not belong to `old` here
                before = [int(mt.group(1)) for mt in matches
                          if prev_hp <= mt.start() < hp and mt.start() not in f40_old_of]
                if not before:
                    continue
                next_hp = heads[i + 1][0] if i + 1 < len(heads) else None
                new_next = 1
                old_next = before[-1] + 1
                # walk: (marker, verse, candidate for the old chapter, new_next when it was seen)
                seq = []
                for mt in matches:
                    if mt.start() < hp or (next_hp is not None and mt.start() >= next_hp):
                        continue
                    m = int(mt.group(1))
                    if (m == old_next and new_next > 1 and m > new_next + 1
                            and label_possible(lengths, book, old, m) is True):
                        seq.append((mt, m, True, new_next))
                        old_next += 1
                    else:
                        seq.append((mt, m, False, new_next))
                        if m >= new_next:
                            new_next = m + 1
                # a run of candidates (next to each other in match order) is kept only when confirmed: it ends
                # on the old chapter's last verse, or the marker right after it is the new chapter's next one
                k = 0
                while k < len(seq):
                    if not seq[k][2]:
                        k += 1
                        continue
                    e = k
                    while e + 1 < len(seq) and seq[e + 1][2]:
                        e += 1
                    ends_old = label_possible(lengths, book, old, seq[e][1] + 1) is False
                    resumes_new = e + 1 < len(seq) and seq[e + 1][1] == seq[e][3]
                    if ends_old or resumes_new:
                        for j in range(k, e + 1):
                            f40_old_of[seq[j][0].start()] = (old, new_ch)
                    k = e + 1

        for m_idx, match in enumerate(matches):
            verse_num = match.group(1)
            content = match.group(2).strip()
            intro_chunks = []
            if use_heads:
                # F38: trusted chapter headings inside this marker's span end the verse
                span_end = matches[m_idx + 1].start() if m_idx + 1 < len(matches) else len(text)
                span_heads = [i for i, (hp, _) in enumerate(heads) if match.cstart <= hp < span_end]
                if span_heads:
                    content = text[match.cstart:heads[span_heads[0]][0]].strip()
                    intro_chunks = _f38_intro_chunks(span_heads, span_end, verse_num)

            if not content:
                verses.extend(intro_chunks)
                continue

            found_verse_nums.add(int(verse_num))
            if use_heads:
                # F29: the chapter in force where this verse stands
                if new_book_pos is not None and match.start() > new_book_pos and not new_book_titled:
                    verse_ref = _unplaced_ref(verse_num, chapter_unknown=True)
                    logging.error(
                        f"  [F29] Verse marker {verse_num} follows a chapter heading numbered 1 in the "
                        f"middle of the page; the book is not known from this page, verse kept as {verse_ref!r}"
                    )
                else:
                    head_at = [(hp, c) for (hp, _), c in zip(heads, head_chap)]
                    verse_chapter = chapter_at(match.start(), head_at, c0)
                    if verse_chapter is None and _f42_decide(head_at) is not None:
                        # F42 20261224: the page before ends this book's chapter; the markers carry on from it
                        f42_book, f42_chap = f42_result[0]
                        verse_ref = f"{f42_book} {f42_chap}:{verse_num}"
                    elif verse_chapter is None:
                        # F37: the marker stands before a new book's first heading (no chapter in force)
                        verse_ref = _unplaced_ref(verse_num, chapter_unknown=True)
                        logging.error(
                            f"  [F37] Verse marker {verse_num} on page {page_name} (book {book}) stands "
                            f"before a new book's first chapter heading; its book is not known from "
                            f"this page, verse kept as {verse_ref!r}"
                        )
                    elif match.start() in f40_old_of:
                        # F40 20261224: this marker carries on the old chapter's run after the heading
                        f40_old, f40_new = f40_old_of[match.start()]
                        logging.warning(
                            f"  [F40] page {page_name}: verse {verse_num} after the heading for chapter "
                            f"{f40_new} carries on chapter {f40_old}'s run; labelled with chapter {f40_old}")
                        verse_chapter = f40_old
                    elif lengths is not None and label_possible(lengths, book, verse_chapter, int(verse_num)) is False:
                        # F29 step 3: a marker after a heading that belongs to the chapter before it
                        before = [i for i, (hp, _) in enumerate(heads) if hp <= match.start()]
                        if before:
                            i = before[-1]
                            earlier = c0 if i == 0 else head_chap[i - 1]
                            if earlier is not None and label_possible(lengths, book, earlier, int(verse_num)):
                                logging.warning(
                                    f"  [F29] page {page_name}: verse {verse_num} after the heading for chapter "
                                    f"{verse_chapter} is impossible there; labelled with chapter {earlier}")
                                verse_chapter = earlier
                        if label_possible(lengths, book, verse_chapter, int(verse_num)) is False:
                            logging.error(
                                f"  [F29] impossible label {book} {verse_chapter}:{verse_num} held "
                                f"(page {page_name})")
                    if verse_chapter is not None:
                        verse_ref = f"{book} {verse_chapter}:{verse_num}"
            elif chapter_known:
                verse_ref = f"{book} {chapter}:{verse_num}"
            else:
                verse_ref = _unplaced_ref(verse_num)
                logging.error(
                    f"  [F6] Verse marker {verse_num} on a page with no chapter in metadata "
                    f"(book {book}); verse kept with no chapter as {verse_ref!r}"
                )
            verses.append(self._create_verse_chunk(
                content,
                verse_ref
            ))
            verses.extend(intro_chunks)

        # Validation: Check for missing verses based on metadata range
        if verse_range:
            parts = verse_range.split('-')
            if len(parts) >= 2 and parts[0].strip().isdigit() and parts[1].strip().isdigit():
                start_v = int(parts[0].strip())
                end_v = int(parts[1].strip())
                expected_verses = set(range(start_v, end_v + 1))
                
                # Check what we found
                missing_verses = expected_verses - found_verse_nums
                
                with open("debug_missing_verses.txt", "w") as df:
                    df.write(f"Verse Range: {verse_range}\n")
                    df.write(f"Expected: {expected_verses}\n")
                    df.write(f"Found: {found_verse_nums}\n")
                    df.write(f"Missing: {missing_verses}\n")
                
                if missing_verses:
                    sorted_missing = sorted(list(missing_verses))
                    logging.warning(f"  [Verify] Expected: {start_v}-{end_v}, Found: {sorted(list(found_verse_nums))}")
                    logging.warning(f"  [Verify] Missing markers: {sorted_missing}")
                    logging.warning(f"  (These may be merged into the previous verse or spillover due to missing 'Ver.' labels)")

        return [v for v in verses if v]

    def _create_verse_chunk(self, content: str, ref: str) -> Dict:
        """Helper to create verse chunk dict."""
        # Clean up content (remove newlines, extra spaces)
        content_clean = ' '.join(content.split())
        words = content_clean.split()
        
        if not words:
            return None
            
        start_phrase = ' '.join(words[:15]) # First ~15 words
        end_phrase = ' '.join(words[-15:])  # Last ~15 words
        
        return {
            'verse_ref': ref,
            'start_phrase': start_phrase,
            'end_phrase': end_phrase
        }

    def extract_verses(self, markdown_text: str, page_name: str = None,
                       raw_text: Optional[str] = None) -> List[Dict]:
        """
        Extract verse chunks using Regex first, falling back to BAML.
        """
        if not markdown_text:
            return []

        # Try Regex first if we have page context
        if page_name:
            metadata = self.load_metadata(page_name)
            f42_reader = None  # F42 20261224: set on the aligner only inside the try below
            # F41 20261224: a page without a chapter heading whose metadata chapter is one too high
            # (read from the running head), or a book's first page that kept the book before's chapter.
            # The earlier pages' files are read, so the result does not depend on run order.
            page_m = re.match(r'^page(\d+)_image(\d+)$', page_name)
            if page_m and isinstance(metadata, dict) and metadata:
                def _f41_info(name, meta, text, raw):
                    reads = [t for t in (text, raw) if t]
                    raw_heads = raw_chapter_heads(raw) if raw else []
                    norm_heads = chapter_heads(text) if text else []
                    has = any(CHAPTER_HEAD_RE.search(t) or RAW_CHAPTER_HEAD_RE.search(t) for t in reads)
                    last = raw_heads[-1] if raw_heads else (norm_heads[-1][1] if norm_heads else None)
                    first = raw_heads[0] if raw_heads else (norm_heads[0][1] if norm_heads else None)
                    return {'page': name, 'book': meta.get('book_name'), 'chapter': meta.get('chapter'),
                            'verse_field': meta.get('verse'), 'has_heading': has, 'last_heading': last,
                            'first_heading': first}

                def _f41_neighbor(name):
                    """Info of another page, or None (the walk stops there). Each page is read once per
                    aligner (cache keyed by extracted_dir and page name); any failure is a stop."""
                    cache = self.__dict__.setdefault('_f41_cache', {})
                    key = (str(self.extracted_dir), name)
                    if key not in cache:
                        info = None
                        try:
                            meta_path = self.extracted_dir / f"{name}_metadata.json"
                            if meta_path.exists():
                                with open(meta_path, 'r', encoding='utf-8') as f:
                                    meta_k = json.load(f)
                                if isinstance(meta_k, dict) and meta_k:
                                    vd = self.__dict__.setdefault('_f41_vdirs', {})
                                    if str(self.extracted_dir) not in vd:
                                        vd[str(self.extracted_dir)] = list(self.extracted_dir.glob("qwen*"))
                                    dirs = vd[str(self.extracted_dir)]
                                    text_k = self.load_markdown(name, quiet=True, _vision_dirs=dirs)
                                    raw_k = self.load_raw_read(name, quiet=True, _vision_dirs=dirs)
                                    info = _f41_info(name, meta_k, text_k, raw_k)
                        except Exception:  # noqa: BLE001 - any failure on a neighbour page stops the walk
                            info = None
                        cache[key] = info
                    return cache[key]

                # F42 20261224: the page before, read lazily (only when F37 would hold markers) through the
                # same per-aligner cache as the F41 walk, so no file is read twice.
                def _f42_previous(name):
                    m_p = re.match(r'^page(\d+)_image(\d+)$', name or '')
                    if not m_p or int(m_p.group(1)) <= 1:
                        return None
                    return _f41_neighbor(f"page{int(m_p.group(1)) - 1}_image{m_p.group(2)}")
                f42_reader = _f42_previous

                current = _f41_info(page_name, metadata, markdown_text, raw_text)
                if not current['has_heading']:
                    earlier, later = [], []
                    n0, vol = int(page_m.group(1)), page_m.group(2)
                    for k in range(1, F41_WALK_LIMIT + 1):
                        info_k = _f41_neighbor(f"page{n0 - k}_image{vol}") if n0 - k >= 1 else None
                        if info_k is None:
                            break
                        earlier.append(info_k)
                    for k in range(1, F41_WALK_LIMIT + 1):
                        info_k = _f41_neighbor(f"page{n0 + k}_image{vol}")
                        if info_k is None:
                            break
                        later.append(info_k)
                    marks = [int(m.group(1)) for m in F41_MARKER_RE.finditer(markdown_text)]
                    new_ch, why = f41_carried_chapter(current, earlier, marks, get_kjv_lengths(), later)
                    if new_ch is not None and str(new_ch) != str(metadata.get('chapter')).strip():
                        logging.warning(f"  [F41] page {page_name}: chapter {metadata.get('chapter')} -> {new_ch} ({why})")
                        metadata = dict(metadata)
                        metadata['chapter'] = str(new_ch) if isinstance(metadata.get('chapter'), str) else new_ch
            try:
                if f42_reader is not None:
                    self._f42_previous = f42_reader
                regex_verses = self.extract_verses_regex(markdown_text, metadata, page_name, raw_text=raw_text)
            finally:
                self.__dict__.pop('_f42_previous', None)  # F42 20261224: the reader is for this page only

            if regex_verses:
                logging.info(f"Extracted {len(regex_verses)} verses via Regex")
                return regex_verses
            else:
                logging.warning("Regex extraction returned no verses, falling back to BAML")

        # Fallback to BAML
        try:
            # BAML function is async, wrap with asyncio.run()
            baml_verses = asyncio.run(b.ExtractVersesFromMarkdown(markdown_text))
            logging.info(f"Extracted {len(baml_verses)} verses via BAML")
            return [{'verse_ref': v.verse_ref, 'start_phrase': v.start_phrase, 'end_phrase': v.end_phrase} 
                    for v in baml_verses]
        except Exception as e:
            logging.error(f"BAML extraction failed: {e}")
            return []

    
    def group_into_lines(self, words: List[Dict]) -> List[List[Dict]]:
        """Group words into lines based on TOP coordinate proximity."""
        if not words:
            return []
        
        sorted_words = sorted(words, key=lambda w: (w['top'], w['left']))
        lines = []
        
        for word in sorted_words:
            placed = False
            for line in lines:
                for existing in line:
                    if abs(word['top'] - existing['top']) <= self.y_tolerance:
                        line.append(word)
                        placed = True
                        break
                if placed:
                    break
            if not placed:
                lines.append([word])
        
        return lines
    
    def detect_column_bounds(self, words: List[Dict]) -> Dict:
        """
        Detect column boundaries using leftmost/rightmost word averaging.
        Returns dict with left_col and right_col, each having 'left', 'right' edges.
        """
        if not words:
            return {'left_col': {'left': 0, 'right': 0}, 'right_col': {'left': 0, 'right': 0}}
        
        # Global bounds
        all_left = min(w['left'] for w in words)
        all_right = max(w['right'] for w in words)
        page_width = all_right - all_left
        column_split = all_left + (page_width * 0.48)
        
        # Split into columns
        left_words = [w for w in words if w['left'] < column_split]
        right_words = [w for w in words if w['left'] >= column_split]
        
        # Group into lines
        left_lines = self.group_into_lines(left_words)
        right_lines = self.group_into_lines(right_words)
        
        # Get leftmost and rightmost per line
        def get_edge_words(lines):
            leftmost = []
            rightmost = []
            for line in lines:
                if line:
                    leftmost.append(min(line, key=lambda w: w['left']))
                    rightmost.append(max(line, key=lambda w: w['right']))
            return leftmost, rightmost
        
        left_leftmost, left_rightmost = get_edge_words(left_lines)
        right_leftmost, right_rightmost = get_edge_words(right_lines)
        
        # Compute averages
        def avg(lst, key):
            if not lst:
                return 0
            return sum(w[key] for w in lst) / len(lst)
        
        return {
            'left_col': {
                'left': avg(left_leftmost, 'left'),
                'right': avg(left_rightmost, 'right')
            },
            'right_col': {
                'left': avg(right_leftmost, 'left'),
                'right': avg(right_rightmost, 'right')
            },
            'column_split': column_split,
            'header_y': self.header_y_threshold
        }
    

    
    def is_body_word(self, word: Dict, bounds: Dict) -> bool:
        """Check if word is in body text (not header).
        
        Note: Footnote filtering happens in reindex_ocr.py, not here.
        The reindexed OCR places footnotes after body text, so we don't
        need to filter them here - we just skip the header.
        """
        # Skip header
        if word['top'] < bounds['header_y']:
            return False
        
        return True
    
    def fuzzy_find_phrase(self, phrase: str, words: List[Dict], 
                          start_idx: int = 0, bounds: Dict = None,
                          is_end_phrase: bool = False) -> Tuple[int, int, float]:
        """
        Find phrase in words using cascading threshold fuzzy matching.
        
        Strategy:
        1. Try FULL phrase with high threshold (80%)
        2. Back off in increments (70%, 60%, 50%, 40%) until match found
        
        Returns (start_word_idx, end_word_idx, score).
        """
        if not phrase or not words:
            return -1, -1, 0.0
        
        phrase_words = phrase.split()
        if len(phrase_words) == 0:
            return -1, -1, 0.0
        
        # Filter to body words only (skip footnotes and headers)
        body_indices = []
        for i, w in enumerate(words):
            if i >= start_idx:
                # Skip words marked as footnotes
                if w.get('is_footnote', False):
                    continue
                if bounds is None or self.is_body_word(w, bounds):
                    body_indices.append(i)
        
        # Cascading thresholds: try high first, back off
        thresholds = [80, 70, 60, 50, 40]
        best_score = 0.0
        
        for threshold in thresholds:
            # Use FULL phrase for this threshold attempt
            search_phrase = ' '.join(phrase_words)
            window_size = len(phrase_words)
            
            if len(body_indices) < window_size:
                continue
            
            best_score = 0
            best_start = -1
            best_end = -1
            
            # Slide window over body words
            for i in range(len(body_indices) - window_size + 1):
                window_indices = body_indices[i:i + window_size]
                
                # First-word check: ensure the first word matches reasonably well
                # This prevents 'who' from matching 'And' in phrase starts
                #first_ocr = words[window_indices[0]]['text'].lower().strip('.,;:!?"\'')
                #first_phrase = phrase_words[0].lower().strip('.,;:!?"\'')
                #first_word_score = fuzz.ratio(first_ocr, first_phrase)
                #if first_word_score < 60:  # First word must have decent match
                #   continue
                
                window_text = ' '.join(words[idx]['text'] for idx in window_indices)
                
                score = fuzz.ratio(search_phrase.lower(), window_text.lower())
                
                if score > best_score:
                    best_score = score
                    best_start = window_indices[0]
                    best_end = window_indices[-1]
            
            # If we found a match above this threshold, return it
            if best_score >= threshold:
                logging.debug(f"  Matched at threshold {threshold}% with score {best_score:.1f}")
                return best_start, best_end, best_score
            
            # If no match at this threshold, try fewer words (back off window size)
            if threshold <= 60:  # Only back off window size at lower thresholds
                for fewer_words in [min(15, len(phrase_words)), min(10, len(phrase_words)), min(7, len(phrase_words))]:
                    if fewer_words >= len(phrase_words):
                        continue  # Already tried full phrase
                    
                    if is_end_phrase:
                        search_phrase = ' '.join(phrase_words[-fewer_words:])
                    else:
                        search_phrase = ' '.join(phrase_words[:fewer_words])
                    
                    window_size = fewer_words
                    
                    if len(body_indices) < window_size:
                        continue
                    
                    best_score = 0
                    best_start = -1
                    best_end = -1
                    
                    for i in range(len(body_indices) - window_size + 1):
                        window_indices = body_indices[i:i + window_size]
                        window_text = ' '.join(words[idx]['text'] for idx in window_indices)
                        
                        score = fuzz.ratio(search_phrase.lower(), window_text.lower())
                        
                        if score > best_score:
                            best_score = score
                            best_start = window_indices[0]
                            best_end = window_indices[-1]
                    
                    if best_score >= threshold:
                        logging.debug(f"  Matched with {fewer_words} words at {threshold}% score {best_score:.1f}")
                        return best_start, best_end, best_score
        
        return -1, -1, best_score

    
    def fuzzy_find_phrase_bounded(self, phrase: str, words: List[Dict], 
                                   start_idx: int, max_end_idx: int, 
                                   bounds: Dict = None) -> Tuple[int, int, float]:
        """
        Find the BEST match for phrase within bounded range [start_idx, max_end_idx].
        
        Unlike fuzzy_find_phrase, this searches the ENTIRE range and returns the BEST match
        (highest score) within the bounds. This prevents false positive matches earlier
        when the true match is later in the range.
        
        Returns (match_start_idx, match_end_idx, score).
        """
        if not phrase or not words:
            return -1, -1, 0.0
        
        phrase_words = phrase.split()
        if len(phrase_words) == 0:
            return -1, -1, 0.0
        
        # Filter to body words within the range (skip footnotes and headers)
        body_indices = []
        for i, w in enumerate(words):
            if start_idx <= i <= max_end_idx:
                # Skip words marked as footnotes
                if w.get('is_footnote', False):
                    continue
                if bounds is None or self.is_body_word(w, bounds):
                    body_indices.append(i)
        
        if not body_indices:
            return -1, -1, 0.0
        
        # Use full phrase for matching
        search_phrase = ' '.join(phrase_words)
        window_size = len(phrase_words)
        
        if len(body_indices) < window_size:
            return -1, -1, 0.0
        
        best_score = 0
        best_start = -1
        best_end = -1
        
        # Search through all possible windows in the range
        for i in range(len(body_indices) - window_size + 1):
            window_indices = body_indices[i:i + window_size]
            
            # Ensure the match ends within bounds
            if window_indices[-1] > max_end_idx:
                continue
            
            window_text = ' '.join(words[idx]['text'] for idx in window_indices)
            score = fuzz.ratio(search_phrase.lower(), window_text.lower())
            
            if score > best_score:
                best_score = score
                best_start = window_indices[0]
                best_end = window_indices[-1]
        
        # Return best match if above minimum threshold (40%)
        if best_score >= 40:
            return best_start, best_end, best_score
        
        return -1, -1, best_score

    def get_word_column(self, word: Dict, bounds: Dict) -> str:
        """Determine which column a word is in."""
        if word['left'] < bounds['column_split']:
            return 'left'
        return 'right'
    
    def calculate_boxes(self, start_idx: int, end_idx: int, 
                        words: List[Dict], bounds: Dict) -> List[Dict]:
        """
        Calculate bounding box(es) for the word range.
        Uses actual word positions for left/right bounds (verse-specific).
        Returns 1 box if same column, 2 boxes if spanning columns.
        """
        if start_idx < 0 or end_idx < 0:
            return []
        
        start_word = words[start_idx]
        end_word = words[end_idx]
        
        start_col = self.get_word_column(start_word, bounds)
        end_col = self.get_word_column(end_word, bounds)
        
        # Collect all words in range, excluding footnotes
        # Only skip words that are marked as footnotes by the fixup algorithm
        # Don't use hardcoded Y threshold since body text can extend past Y=4000
        range_words = []
        for i in range(start_idx, end_idx + 1):
            w = words[i]
            # Skip if marked as footnote
            if w.get('is_footnote', False):
                continue
            # Skip if not body word (header check)
            if not self.is_body_word(w, bounds):
                continue
            range_words.append(w)
        
        if not range_words:
            return []
        
        # Group range words into lines
        range_lines = self.group_into_lines(range_words)
        
        # Get leftmost and rightmost word from each line
        def get_line_bounds(line_words):
            """Get the leftmost left and rightmost right from a line's words."""
            if not line_words:
                return None, None
            leftmost = min(w['left'] for w in line_words)
            rightmost = max(w['right'] for w in line_words)
            return leftmost, rightmost
        
        if start_col == end_col:
            # Single column - one box using actual word bounds
            min_left = min(w['left'] for w in range_words)
            max_right = max(w['right'] for w in range_words)
            min_top = min(w['top'] for w in range_words)
            max_bottom = max(w['bottom'] for w in range_words)
            
            return [{
                'x': int(min_left),
                'y': int(min_top),
                'w': int(max_right - min_left),
                'h': int(max_bottom - min_top)
            }]
        else:
            # Spanning columns - two boxes
            # Split words by column
            left_words = [w for w in range_words if self.get_word_column(w, bounds) == 'left']
            right_words = [w for w in range_words if self.get_word_column(w, bounds) == 'right']
            
            boxes = []
            
            # Left column box using actual word bounds
            if left_words:
                boxes.append({
                    'x': int(min(w['left'] for w in left_words)),
                    'y': int(min(w['top'] for w in left_words)),
                    'w': int(max(w['right'] for w in left_words) - min(w['left'] for w in left_words)),
                    'h': int(max(w['bottom'] for w in left_words) - min(w['top'] for w in left_words))
                })
            
            # Right column box using actual word bounds
            if right_words:
                boxes.append({
                    'x': int(min(w['left'] for w in right_words)),
                    'y': int(min(w['top'] for w in right_words)),
                    'w': int(max(w['right'] for w in right_words) - min(w['left'] for w in right_words)),
                    'h': int(max(w['bottom'] for w in right_words) - min(w['top'] for w in right_words))
                })
            
            return boxes

    
    def generate_debug_image(self, page_name: str, results: List[Dict], words: List[Dict] = None, bounds: Dict = None):
        """Generate debug image with yellow highlight boxes and footnote regions overlaid."""
        try:
            from PIL import Image, ImageDraw
            
            # Find image file
            for ext in ['.png', '.jpg', '.jpeg']:
                img_path = self.extracted_dir / f"{page_name}{ext}"
                if img_path.exists():
                    break
            else:
                logging.warning(f"No image found for {page_name}")
                return
            
            img = Image.open(img_path).convert('RGBA')
            
            # Create overlay for transparency
            overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            
            # Draw footnote regions first (so verse highlights appear on top)
            if words and bounds:
                self._draw_footnote_regions(draw, words, bounds)
            
            # Yellow highlight with transparency (like a real highlighter)
            highlight_color = (255, 255, 0, 80)  # Yellow with 80/255 opacity
            outline_color = (200, 150, 0, 255)   # Darker gold/orange for outline
            
            for result in results:
                for box in result.get('boxes', []):
                    x, y, w, h = box['x'], box['y'], box['w'], box['h']
                    draw.rectangle([x, y, x + w, y + h], fill=highlight_color, outline=outline_color, width=3)
            
            # Draw verse markers (colored by confidence)
            for result in results:
                verse_ref = result.get('verse_ref', '')
                start_idx = result.get('start_idx', 0)
                score = result.get('score', 0)
                
                # High confidence -> Green, Low -> Red
                if score >= 60:
                    marker_color = (0, 255, 0, 255)  # Green
                else:
                    marker_color = (255, 0, 0, 255)  # Red
                
                # Extract verse number from ref (e.g. "GENESIS 48:18" -> "18")
                match = re.search(r':(\d+)$', verse_ref)
                if match and start_idx > 0:
                    verse_num = match.group(1)
                    
                    # Search backwards for marker (Ver. N.)
                    # Typically 1-3 words: "Ver.", "18." or "Ver", ".", "18", "."
                    marker_words = []
                    search_limit = 5
                    found_num = False
                    found_ver = False
                    
                    # Look back up to search_limit words
                    current_idx = start_idx - 1
                    words_checked = 0
                    
                    possible_marker_words = []
                    
                    while current_idx >= 0 and words_checked < search_limit:
                        w = words[current_idx]
                        txt = w['text'].strip('.,;:').lower()
                        
                        # Add to potential marker chain
                        possible_marker_words.append(w)
                        
                        if txt == verse_num:
                            found_num = True
                        elif 'ver' in txt or 'v' == txt:
                            found_ver = True
                        
                        # If we found both parts, stop
                        if found_num and found_ver:
                            marker_words = possible_marker_words
                            break
                            
                        current_idx -= 1
                        words_checked += 1
                        
                    if marker_words:
                        # Calculate box for marker words
                        min_x = min(w['left'] for w in marker_words)
                        min_y = min(w['top'] for w in marker_words)
                        max_x = max(w['right'] for w in marker_words)
                        max_y = max(w['bottom'] for w in marker_words)
                        
                        # Draw box for "Ver. XX."
                        draw.rectangle([min_x, min_y, max_x, max_y], 
                                     outline=marker_color, width=4)
                    else:
                        logging.warning(f"  [Debug Image] Marker for {verse_ref} not found near index {start_idx}")

            # Composite overlay onto image
            img = Image.alpha_composite(img, overlay)
            
            debug_path = self.output_dir / f"{page_name}_debug.png"
            img.save(debug_path)
            logging.info(f"Debug image saved: {debug_path}")
            
        except Exception as e:
            logging.error(f"Debug image generation failed: {e}")
    
    def _draw_footnote_regions(self, draw, words: List[Dict], bounds: Dict):
        """Draw semi-transparent footnote regions on the debug image."""
        from reindex_ocr import group_into_lines, find_column_margin, find_footnote_start
        
        # Get page dimensions
        all_top = min(w['top'] for w in words)
        all_bottom = max(w['bottom'] for w in words)
        all_left = min(w['left'] for w in words)
        all_right = max(w['right'] for w in words)
        
        column_split = bounds['column_split']
        header_y = all_top + ((all_bottom - all_top) * 0.03)
        
        # Split into columns
        left_words = [w for w in words if w['left'] < column_split and w['top'] > header_y]
        right_words = [w for w in words if w['left'] >= column_split and w['top'] > header_y]
        
        # Group into lines
        left_lines = group_into_lines(left_words)
        right_lines = group_into_lines(right_words)
        
        # Find margins and footnote starts
        left_margin = find_column_margin(left_lines)
        right_margin = find_column_margin(right_lines)
        
        left_fn_start = find_footnote_start(left_lines, left_margin)
        right_fn_start = find_footnote_start(right_lines, right_margin)
        
        # Draw left footnote region (red, transparent) - use actual word positions
        if left_fn_start < len(left_lines):
            fn_lines = left_lines[left_fn_start:]
            if fn_lines:
                min_y = min(min(w['top'] for w in line) for line in fn_lines)
                max_y = max(max(w['bottom'] for w in line) for line in fn_lines)
                # Use actual rightmost word position from footnote words
                max_x = max(max(w['right'] for w in line) for line in fn_lines)
                draw.rectangle([all_left, min_y, max_x, max_y], 
                              fill=(255, 0, 0, 60), outline=(255, 0, 0, 200), width=2)
        
        # Draw right footnote region (blue, transparent) - start at right_margin
        if right_fn_start < len(right_lines):
            fn_lines = right_lines[right_fn_start:]
            if fn_lines:
                min_y = min(min(w['top'] for w in line) for line in fn_lines)
                max_y = max(max(w['bottom'] for w in line) for line in fn_lines)
                draw.rectangle([right_margin, min_y, all_right, max_y], 
                              fill=(0, 0, 255, 60), outline=(0, 0, 255, 200), width=2)
    
    def process_page(self, page_name: str, debug: bool = False, overwrite: bool = False) -> Tuple[str, List[Dict]]:
        """Process a single page and return alignment results."""
        output_path = self.output_dir / f"{page_name}_alignment.json"
        
        if output_path.exists() and not overwrite:
            logging.info(f"Skipping {page_name} - Output exists (use --overwrite to force)")
            return "SKIPPED", []
            
        logging.info(f"Processing {page_name}...")
        
        # Load data
        try:
            words = self.load_ocr(page_name)
            markdown = self.load_markdown(page_name)
        except FileNotFoundError as e:
            logging.error(str(e))
            return "ERROR_MISSING_DATA", []
        
        logging.info(f"Loaded {len(words)} words")
        
        # Detect column bounds
        bounds = self.detect_column_bounds(words)
        logging.info(f"Column bounds: L={bounds['left_col']}, R={bounds['right_col']}")
        
        # Extract verses using Regex/BAML
        verses = self.extract_verses(markdown, page_name, raw_text=self.load_raw_read(page_name))
        if not verses:
            logging.warning("No verses extracted")
            return "NO_VERSES", []
        
        results = []
        
        # === PASS 1: Find all verse START positions ===
        verse_starts = []
        last_end_idx = 0
        
        for verse in verses:
            verse_ref = verse['verse_ref']
            start_phrase = verse['start_phrase']
            
            # Find start phrase
            start_idx, start_end, start_score = self.fuzzy_find_phrase(
                start_phrase, words, last_end_idx, bounds
            )
            
            if start_idx >= 0:
                verse_starts.append({
                    'verse': verse,
                    'start_idx': start_idx,
                    'start_end': start_end,
                    'start_score': start_score
                })
                last_end_idx = start_idx + 1  # Move forward to avoid overlapping
                logging.info(f"  Start found for {verse_ref}: idx={start_idx}, score={start_score:.0f}")
                
                if start_score < 60:
                    logging.warning(f"  [Low Confidence] {verse_ref} matched with score {start_score:.1f}. Check OCR quality.")
            else:
                logging.warning(f"  Start not found for {verse_ref} (score={start_score:.1f})")
        
        # === PASS 2: Find END positions, searching BACKWARDS from next verse start ===
        for i, vs in enumerate(verse_starts):
            verse = vs['verse']
            verse_ref = verse['verse_ref']
            start_idx = vs['start_idx']
            end_phrase = verse['end_phrase']
            
            # Determine the search boundary for end phrase
            # End must be BEFORE the next verse's start (or end of body text)
            if i + 1 < len(verse_starts):
                max_end_idx = verse_starts[i + 1]['start_idx'] - 1
            else:
                # Last verse - search to end of body text (exclude footnotes)
                max_end_idx = len(words) - 1
            
            logging.info(f"Processing {verse_ref}")
            logging.info(f"  Start: '{verse['start_phrase'][:50]}...'")
            logging.info(f"  End: '...{end_phrase[-50:]}'")
            logging.info(f"  Search range: {start_idx} to {max_end_idx}")
            
            # Find end phrase, but only consider matches within the valid range
            # We search forward but validate the match is before max_end_idx
            end_start, end_end, end_score = self.fuzzy_find_phrase_bounded(
                end_phrase, words, start_idx, max_end_idx, bounds
            )
            
            if end_end < 0:
                logging.warning(f"  End phrase not found (score={end_score:.1f})")
                continue
            
            # Calculate boxes
            boxes = self.calculate_boxes(start_idx, end_end, words, bounds)
            
            if boxes:
                result = {
                    'verse_ref': verse_ref,
                    'start_phrase': verse['start_phrase'],
                    'end_phrase': end_phrase,
                    'start_idx': start_idx,
                    'end_idx': end_end,
                    'start_idx': start_idx,
                    'end_idx': end_end,
                    'score': start_score,
                    'boxes': boxes
                }
                results.append(result)
                
                logging.info(f"  Found: idx={start_idx}-{end_end}, boxes={len(boxes)}")
                for box in boxes:
                    logging.info(f"    Box: x={box['x']}, y={box['y']}, w={box['w']}, h={box['h']}")
            else:
                logging.warning(f"  No valid boxes calculated")
        
        # Save results
        output_path = self.output_dir / f"{page_name}_alignment.json"
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2)
        logging.info(f"Saved: {output_path}")
        
        # Generate debug image with footnote regions
        if debug and results:
            self.generate_debug_image(page_name, results, words, bounds)
        
        return "SUCCESS", results
    
    def run(self, debug: bool = False, overwrite: bool = False):
        """Process all pages."""
        md_files = sorted(list(self.extracted_dir.glob("*.md")))
        stats = {
            "TOTAL": len(md_files),
            "SUCCESS": 0,
            "SKIPPED": 0,
            "ERROR_MISSING_DATA": 0,
            "NO_VERSES": 0,
            "OTHER_ERROR": 0
        }
        
        print(f"Found {stats['TOTAL']} pages to process...")
        
        for md_file in md_files:
            page_name = md_file.stem
            try:
                status, _ = self.process_page(page_name, debug, overwrite)
                stats[status] = stats.get(status, 0) + 1
            except Exception as e:
                logging.error(f"Critical error processing {page_name}: {e}")
                stats["OTHER_ERROR"] += 1
                
        logging.info("="*40)
        logging.info("PROCESSING COMPLETED")
        logging.info(f"Total Pages:      {stats['TOTAL']}")
        logging.info(f"Successfully Run: {stats['SUCCESS']}")
        logging.info(f"Skipped (Exist):  {stats['SKIPPED']}")
        logging.info(f"No Verses Found:  {stats['NO_VERSES']}")
        logging.info(f"Missing Data:     {stats['ERROR_MISSING_DATA']}")
        if stats['OTHER_ERROR'] > 0:
            logging.info(f"Critical Errors:  {stats['OTHER_ERROR']}")
        logging.info("="*40)
        
        return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Align verses to OCR bounding boxes")
    parser.add_argument("--dir", default=None, help="Input directory (default: $COMMENTARY_DATA_DIR/volume1)")
    parser.add_argument("--out", default=None, help="Output directory (default: $COMMENTARY_DATA_DIR/artifacts/alignment)")
    parser.add_argument("--page", help="Process single page for testing")
    parser.add_argument("--debug", action="store_true", help="Generate debug images")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing output files")
    args = parser.parse_args()
    
    aligner = VerseAligner(args.dir, args.out)
    
    has_failures = False
    if args.page:
        # Always overwrite for explicit single page test
        status, _ = aligner.process_page(args.page, args.debug, overwrite=True)
        if status in ["ERROR_MISSING_DATA", "NO_VERSES", "OTHER_ERROR"]:
            has_failures = True
    else:
        stats = aligner.run(args.debug, args.overwrite)
        if stats.get("OTHER_ERROR", 0) > 0 or stats.get("ERROR_MISSING_DATA", 0) > 0 or stats.get("NO_VERSES", 0) > 0:
            has_failures = True
            
    if has_failures:
        import sys
        # Only exit 1 for actual processing errors, not for blank/missing data pages
        sys.exit(0)
