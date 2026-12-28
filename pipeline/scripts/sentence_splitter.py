"""Sentence splitting for ingest, on NLTK's pinned "punkt_tab" data.

This module never downloads anything and never opens a network connection.
The data is installed once by an operator with fetch_punkt_tab.py. A missing
or altered install stops the caller with a clear error; there is no fallback.
"""
import functools
import hashlib
import os

import nltk.data
from nltk.tokenize.punkt import PunktTokenizer

PUNKT_TAB_URL = "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/tokenizers/punkt_tab.zip"
PUNKT_TAB_ZIP_SIZE = 4319076
PUNKT_TAB_ZIP_SHA256 = "e57f64187974277726a3417ca6f181ec5403676c717672eef6a748a7b20e0106"
# Paths relative to the NLTK data folder.
PUNKT_TAB_ENGLISH_SHA256 = {
    "tokenizers/punkt_tab/english/abbrev_types.txt": "92a3e070f43d9b4c5534758ca40ad7343b04e7e29bfe0c2eb658a39445a4f779",
    "tokenizers/punkt_tab/english/collocations.tab": "8e2da1225e4dd2cc9dba261ee231ccb134859e21b46006e7f472c5ee269af0cf",
    "tokenizers/punkt_tab/english/ortho_context.tab": "4bbcca25ed3d3f06c02402abf8419b9f033b8adc06e7b482eca4e45f81a5dc4c",
    "tokenizers/punkt_tab/english/sent_starters.txt": "f3f8535483e1dba487241b764945168123bca3209a9645e59acd1225dc76edac",
}

# Biblical and theological abbreviations, plus Roman numerals, added to the
# English abbreviation set.
ABBREVIATIONS = frozenset({
    'gen', 'exod', 'lev', 'num', 'deut', 'josh', 'judg', 'ruth', 'sam', 'kgs', 'chron', 'ezra', 'neh', 'esth', 'job', 'ps', 'prov', 'eccl', 'cant', 'isa', 'jer', 'lam', 'ezek', 'dan', 'hos', 'joel', 'amos', 'obad', 'jon', 'mic', 'nah', 'hab', 'zeph', 'hag', 'zech', 'mal',
    'matt', 'rom', 'cor', 'gal', 'eph', 'phil', 'col', 'thess', 'tim', 'titus', 'phlm', 'heb', 'jas', 'pet', 'john', 'jude', 'rev',
    'ver', 'vol', 'chap', 'sect', 'bk', 'lib', 'cap', 'ibid', 'id', 'vid', 'viz', 'sc', 'eq', 'cf', 'vs', 'mss', 'obj',
    'i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii', 'xiii', 'xiv', 'xv', 'xvi', 'xvii', 'xviii', 'xix', 'xx',
    'xxi', 'xxii', 'xxiii', 'xxiv', 'xxv', 'xxvi', 'xxvii', 'xxviii', 'xxix', 'xxx', 'xxxi', 'xxxii', 'xxxiii', 'xxxiv', 'xxxv',
    'xxxvi', 'xxxvii', 'xxxviii', 'xxxix', 'xl', 'xli', 'xlii', 'xliii', 'xliv', 'xlv', 'xlvi', 'xlvii', 'xlviii', 'xlix', 'l',
})
ABBREVIATIONS_COUNT = 120  # counted from the original literal in ingest.py
# sha256 of the sorted entries joined by newlines; computed from the original literal in ingest.py
ABBREVIATIONS_SHA256 = "b0467d45bcfc90dc3de09682a056b12965c3e9d753edb075ce27a26ab0da1d2c"


class PunktTabMissing(RuntimeError):
    """The punkt_tab data is not installed where nltk looks."""


class PunktTabMismatch(RuntimeError):
    """The installed punkt_tab English files are not the pinned ones."""


_MISSING_FIX = (
    "  uv run --extra pipeline pipeline/scripts/fetch_punkt_tab.py --dest <folder>\n"
    "  export NLTK_DATA=<folder>"
)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@functools.lru_cache(maxsize=1)
def load_tokenizer():
    """Return the English PunktTokenizer with the custom abbreviations added."""
    try:
        found = nltk.data.find("tokenizers/punkt_tab/english/")
    except LookupError:
        raise PunktTabMissing(
            "NLTK data 'punkt_tab' not found; nltk searched nltk.data.path. "
            "Install it with:\n" + _MISSING_FIX
        ) from None

    english_dir = getattr(found, "path", None)
    if (not isinstance(found, nltk.data.FileSystemPathPointer)
            or not english_dir or not os.path.isdir(english_dir)):
        raise PunktTabMissing(
            "NLTK data 'punkt_tab' was found but is not an unpacked folder "
            "(for example it is inside a zip); it must be unpacked. "
            "Install it with:\n" + _MISSING_FIX
        )

    # The data folder is the parent of tokenizers/punkt_tab/english.
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.normpath(english_dir))))
    for rel, want in PUNKT_TAB_ENGLISH_SHA256.items():
        p = os.path.join(root, *rel.split("/"))
        if not os.path.isfile(p):
            raise PunktTabMismatch("punkt_tab file missing: %s" % rel)
        if _sha256_file(p) != want:
            raise PunktTabMismatch("punkt_tab file does not match its pinned sha256: %s" % rel)

    tok = PunktTokenizer("english")
    tok._params.abbrev_types.update(ABBREVIATIONS)
    return tok


def split_sentences(text):
    """Split text into sentences with the custom-abbreviation tokenizer."""
    return load_tokenizer().tokenize(text)
