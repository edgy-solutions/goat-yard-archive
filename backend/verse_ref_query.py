"""D-010: parse a bare verse reference, including a RANGE, out of a user query.

Reported by Chris on 2026-11-29: "num 6:4" and "num 6:5" each work, "num 6:4-5"
does not.

WHAT WAS ACTUALLY WRONG, measured on gya-test before a line was changed
-----------------------------------------------------------------------
The failure is not an error and not an empty result. It is a WRONG result that
reads to the user as "Gill has nothing on this".

`gill_search.search_gill` detected a reference with

    re.fullmatch(r'\s*((?:\d\s*)?[A-Za-z]+)\.?\s+(\d+(?:[:.]\d+)?)\s*', ...)

whose verse group has no range alternative, so "num 6:4-5" failed the fullmatch
outright, `ref_match` came back None, and the query fell through to hybrid
semantic retrieval over the literal string "num 6:4-5". Served by gya-test on
backend digest 2fce1e34 (the digest 0.3.3 pins and prod runs), 2026-11-29:

    num 6:4     -> 1 evidence chunk, NUMBERS 6:4, verified, [Vol 1, p. 818]
    num 6:4-5   -> 12 chunks, NONE from Numbers: EXODUS 23:5, EXODUS 38:24,
                   GENESIS 18:28, GENESIS 25:13, LEVITICUS 15:1, LUKE 9:50,
                   MARK 10, MATTHEW 18:4 ... and refused: true

and the same probe found a SECOND defect in the same region, which the bug
report did not ask about and which is worse because the code claims to handle
it. A chapter-only query DOES satisfy that regex:

    num 6       -> 12 chunks, NONE from Numbers, refused: true

`canonical_ref` becomes "NUMBERS 6", the direct lookup is an EQUALITY filter on
`verse_ref`, every stored chunk is "NUMBERS 6:4", so the lookup is empty and the
code falls back to hybrid. The comment above that fallback says the user "still
gets relevant content instead of an empty response". Measured, the user gets
eight other books and a refusal. The fallback was never a safety net; it was an
unverified claim in a comment.

WHY THE PARSE LIVES IN ITS OWN MODULE
-------------------------------------
It is a deterministic property of a string -- owned by code and an assertion,
never by retrieval scores or a model. `gill_search` cannot be imported without a
Weaviate client, so a parse living inside it could only ever be tested through
the thing it is supposed to constrain. Here it is a pure function, and
`test_verse_ref_query.py` proves it by mutation.

SCOPE, STATED RATHER THAN IMPLIED
---------------------------------
Chris: "State what you do for a range crossing chapters (num 6:27-7:3) and for a
whole chapter (num 6); if those are out of scope, they fail with a clear
message, not silently."

  SERVED   a range inside one chapter -- "num 6:4-5", up to RANGE_MAX_VERSES
           verses, each verse looked up by its own exact ref, in verse order.
  SERVED   a single verse, exactly as before. The 2026-06-21 fullmatch fix is
           preserved: an embedded reference inside question text still falls
           through to hybrid retrieval, because starving retrieval to one
           verse's three sentences was its own defect.
  REFUSED  a whole chapter -- "num 6". Serving 27 verses of Numbers 6 means
           raising the retrieval budget, which changes how much text reaches the
           bot; that is a release decision with a cost profile, not a parse fix.
           Out of scope for 0.3.4 and it now SAYS so.
  REFUSED  a range crossing chapters -- "num 6:27-7:3". Enumerating it needs the
           last verse of chapter 6, which exists only in kjv_fast_lookup.json
           under a DIFFERENT key namespace: that file is keyed by USFM code
           ("NUM 6:27") while chunks carry full book names ("NUMBERS 6:27").
           Guessing a chapter length silently truncates Gill. Out of scope for
           0.3.4 and it now SAYS so.
  REFUSED  a descending range -- "num 6:5-4". Nothing sensible to return.
  SERVED   a verse of a one-chapter book cited without its chapter -- "Jude 3"
           is Jude 1:3 (F21, 2026-12-24). Obadiah, Philemon, 2 John, 3 John
           and Jude have one chapter and are cited by verse alone. Before
           this, "Jude 3" was refused as a whole chapter, with advice to ask
           for "Jude 3:1", a verse that does not exist. "Jude 1" is still
           refused as the whole chapter: its advice, "Jude 1:1", is real.

A refusal here is a `VerseQueryRefused` carrying a message written for the
reader, and the caller must surface it. That is the whole point of the item:
these forms fail LOUDLY now. They were already failing.
"""
import re

try:                                     # package (the running app)
    from .bible_mapping import BIBLE_BOOK_MAP
except ImportError:                      # flat (born-test, run from backend/)
    from bible_mapping import BIBLE_BOOK_MAP

# The cap is the retrieval budget that already exists: main.py calls
# search_gill(..., limit=12), so twelve is the number of chunks the pipeline is
# built to carry, and a verse contributes at least one chunk. Naming the
# population matters more than the value -- a cap of "12 verses" is only
# meaningful as "the 12 the caller already asks Weaviate for". If that call site
# changes, test_verse_ref_query.py fails, because it reads the literal out of
# main.py rather than restating it.
RANGE_MAX_VERSES = 12

# F21: the books with one chapter, as BIBLE_BOOK_MAP names them. A number after
# one of them, with no verse, is the verse. test_one_chapter_books_f21.py
# checks every name here against the map.
ONE_CHAPTER_BOOKS = frozenset(["OBADIAH", "PHILEMON", "2 JOHN", "3 JOHN", "JUDE"])

# Every dash a reader might type or paste. ASCII hyphen-minus, Unicode hyphen,
# non-breaking hyphen, figure dash, en dash, em dash, horizontal bar, and the
# true minus sign -- en dash and em dash arrive from word processors and from
# anything that has passed through smart-quote substitution.
DASHES = u"-‐‑‒–—―−"
_DASH_CLASS = u"[" + DASHES + u"]"

# One regex, three shapes, and the shape is named by which groups matched.
# fullmatch is deliberate and load-bearing (see the module docstring).
#   book     an optional leading digit, then letters: "num", "1 cor"
#   chapter  digits
#   sep      ':' or '.'  -- "Matthew 28.17" was fixed in 810b0d4 and stays fixed
#   verse    digits, optionally a dash and either a verse or a chapter:verse
_REF_RE = re.compile(
    u"\\s*"
    u"((?:\\d\\s*)?[A-Za-z]+(?:\\s+[A-Za-z]+){0,2})\\.?\\s+"  # 1 book, up to 3 words
    u"(\\d+)"                                          # 2 chapter
    u"(?:[:.]\\s*(\\d+)"                               # 3 first verse
    u"(?:\\s*" + _DASH_CLASS + u"\\s*"
    u"(?:(\\d+)[:.]\\s*)?"                             # 4 second chapter
    u"(\\d+)"                                          # 5 last verse
    u")?"
    u")?\\s*",
    re.IGNORECASE,
)


# Visitor spellings that BIBLE_BOOK_MAP does not carry. They live here and not
# in bible_mapping.py because pipeline/reextract/entity_guard.py reads that map
# too, and a new key there would change the pipeline. Applied only when the
# target is a key of the map.
QUERY_BOOK_ALIASES = {"canticles": "song of solomon", "revelations": "revelation"}

# Numbered-book prefixes as a reader writes them: "I John", "First John",
# "1st John". Applied only when the normalised name is a key of the map.
_NUMBER_WORDS = {
    "i": "1", "first": "1", "1st": "1",
    "ii": "2", "second": "2", "2nd": "2",
    "iii": "3", "third": "3", "3rd": "3",
}


def _normalise_book(raw_book):
    """raw_book is lower-cased with single spaces. Return the form to look up:
    a changed form only if it is a key of BIBLE_BOOK_MAP, else raw_book."""
    parts = raw_book.split(" ", 1)
    if len(parts) == 2 and parts[0] in _NUMBER_WORDS:
        cand = _NUMBER_WORDS[parts[0]] + " " + parts[1]
        if cand in BIBLE_BOOK_MAP:
            return cand
    alias = QUERY_BOOK_ALIASES.get(raw_book)
    if alias is not None and alias in BIBLE_BOOK_MAP:
        return alias
    return raw_book


class VerseQueryRefused(Exception):
    """A bare reference that parsed and is deliberately not served.

    Distinct from "not a reference at all", which is None and means hybrid
    retrieval. Collapsing the two is how "num 6" came to look like an answer.
    """

    def __init__(self, message, kind):
        Exception.__init__(self, message)
        self.message = message
        self.kind = kind


class VerseQuery(object):
    """A served reference: the exact refs to fetch, already in verse order."""

    def __init__(self, book, chapter, verses, refs, kind):
        self.book = book
        self.chapter = chapter
        self.verses = verses
        self.refs = refs
        self.kind = kind            # "verse" or "range"

    def __repr__(self):
        return "VerseQuery(%s, refs=%r)" % (self.kind, self.refs)


def _cross_chapter_message(book, chapter, start, end_chapter, end_verse):
    """The refusal for a range that crosses chapters, with a next step that
    is itself a query the parser serves.

    Verse counts per chapter are not known here, so the first chapter's part
    is named as "to the end of chapter N" rather than invented as a range.
    The earlier text passed the start verse twice and suggested a one-verse
    "range" (Numbers 6:27-27).
    """
    asked = "%s %d:%d-%d:%d" % (book, chapter, start, end_chapter, end_verse)
    if end_chapter < chapter:
        return ("That range runs backwards across chapters: %s. Did you mean "
                "%s %d:%d-%d:%d? A range crossing chapters is not supported "
                "yet; ask for each chapter separately."
                % (asked, book, end_chapter, end_verse, chapter, start))
    if end_verse == 1:
        last = "%s %d:1" % (book, end_chapter)
    else:
        last = "%s %d:1-%d" % (book, end_chapter, end_verse)
    if end_chapter > chapter + 1:
        between = " then chapter by chapter up to"
    else:
        between = " then"
    return ("A range crossing chapters is not supported yet: %s. Ask for each "
            "chapter separately: %s %d:%d to the end of chapter %d,%s %s."
            % (asked, book, chapter, start, chapter, between, last))


def parse_verse_query(raw):
    """None if this is not a bare reference; VerseQuery if served; raises
    VerseQueryRefused if it is a reference this release does not serve.

    Three outcomes, never two. The caller must not treat a refusal as a miss.
    """
    if not raw or not raw.strip():
        return None
    cleaned = raw.strip().rstrip(u"?.!").strip()
    if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
        cleaned = cleaned[1:-1].strip()
    m = _REF_RE.fullmatch(cleaned)
    if not m:
        return None

    raw_book = _normalise_book(re.sub(r"\s+", " ", m.group(1).lower()))
    if raw_book not in BIBLE_BOOK_MAP:
        # Unknown book: not our reference to refuse. Hybrid retrieval may still
        # find something, and that is the pre-existing behaviour.
        return None
    book = BIBLE_BOOK_MAP[raw_book]

    chapter = int(m.group(2))
    first_verse = m.group(3)
    second_chapter = m.group(4)
    last_verse = m.group(5)

    if first_verse is None and chapter > 1 and book in ONE_CHAPTER_BOOKS:
        ref = "%s 1:%d" % (book, chapter)
        return VerseQuery(book, 1, [chapter], [ref], "verse")

    if first_verse is None:
        raise VerseQueryRefused(
            "A whole chapter is not supported yet: %s %d. Ask for a verse "
            "(%s %d:1) or a range inside the chapter (%s %d:1-5)."
            % (book.title(), chapter, book.title(), chapter, book.title(),
               chapter),
            "chapter")

    start = int(first_verse)
    if last_verse is None:
        ref = "%s %d:%d" % (book, chapter, start)
        return VerseQuery(book, chapter, [start], [ref], "verse")

    if second_chapter is not None and int(second_chapter) != chapter:
        raise VerseQueryRefused(
            _cross_chapter_message(book.title(), chapter, start,
                                   int(second_chapter), int(last_verse)),
            "cross_chapter")

    end = int(last_verse)
    if end < start:
        raise VerseQueryRefused(
            "That range runs backwards: %s %d:%d-%d. Did you mean %s %d:%d-%d?"
            % (book.title(), chapter, start, end, book.title(), chapter, end,
               start),
            "descending")
    if end == start:
        ref = "%s %d:%d" % (book, chapter, start)
        return VerseQuery(book, chapter, [start], [ref], "verse")

    count = end - start + 1
    if count > RANGE_MAX_VERSES:
        raise VerseQueryRefused(
            "That range is %d verses; this release serves up to %d at a time. "
            "Ask for %s %d:%d-%d, then continue from %d."
            % (count, RANGE_MAX_VERSES, book.title(), chapter, start,
               start + RANGE_MAX_VERSES - 1, start + RANGE_MAX_VERSES),
            "too_long")

    verses = list(range(start, end + 1))
    refs = ["%s %d:%d" % (book, chapter, v) for v in verses]
    return VerseQuery(book, chapter, verses, refs, "range")


def verse_sort_key(verse_ref, order):
    """Order retrieved chunks the way the user asked for them.

    `order` is the served ref list. A chunk whose ref is not in it sorts last
    rather than being dropped here -- dropping is the caller's post-filter, and
    two places deciding the same thing is how one of them goes stale.
    """
    try:
        return (0, order.index(verse_ref))
    except ValueError:
        return (1, 0)
