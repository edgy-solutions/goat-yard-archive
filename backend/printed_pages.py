"""The printed page of a volume, from the scan file page. One named place.

D-009: every user-visible page number in the product was the SCAN FILE PAGE --
the index of a PNG in a directory. A reader sent to "p. 106" who opens the book
finds page 18 there. The file page is an internal handle; the printed page is
the only number a reader, a footnote or a citation can use.

This module is the only place in the backend that converts between the two.
Call sites must not do the arithmetic themselves: `backend/test_printed_pages.py`
asserts that no other backend module contains these offsets as literals. That
is the point of "one named place, keyed by volume" -- an offset copied to seven
render sites is seven things to get wrong, and the two volumes served do NOT
share an offset.

THE MAPPING IS A FUNCTION WITH A DECLARED DOMAIN
------------------------------------------------
Front matter (title leaves, the preface, the memoir) carries roman numerals or
no number at all, and no integer offset covers it: `file 1 - 88` is negative.
Back matter past the last numbered leaf has no printed number either. Those
pages are NOT a number. `resolve()` returns a typed "no printed number" with a
basis naming WHY, and the renderer shows no page number for them.

Never a clamped 1, never a negative, never a silently substituted file page. A
system with no "this page has no printed number" channel turns an honest gap
into a fabricated citation.

HOW THE OFFSETS WERE DERIVED (not remembered)
---------------------------------------------
Lane A1, 2026-11-22. The offsets below were NOT pinned from a number carried in
notes. Volume 1's offset of 88 was a lane fact with no derivation sample
anywhere in the repo, and volume 7's offset did not exist at all -- assuming 88
for it would have been wrong by 62 pages on every volume-7 citation.

They were derived by reading the printed number in the RUNNING HEAD of every
page of both volumes, from the ingestion pipeline's own Tesseract word boxes
(`dr-voluminous: commentary/<volume>/pageNNN_imageM_ocr.json`). That reader
knows nothing about any offset, so it cannot be this mapping agreeing with
itself. No model call was involved.

The stated rule: the running head is the topmost text line; the printed page
number is the integer-shaped token at the OUTER margin, discriminated from the
chapter/verse numerals in the same head ("CH. I. V. 3.") by the GAP to its
inboard neighbour -- a ratio, not a pixel threshold -- and a page whose margins
do not discriminate ABSTAINS rather than guessing. offset = file - printed.

What the census found, per volume, is recorded in
`backend/data/printed_page_readings.json` under `census`, and the readings
themselves are committed there as the born-test's fixtures. The two results
that matter:

  * One dominant offset per volume (vol 1: 655 of 781 resolved readings;
    vol 7: 703 of 787), with the ~15% remainder being single-digit Tesseract
    confusions (229 read as "209", 818 as "518") scattered across the volume.
  * The longest CONTIGUOUS run of any non-dominant offset is 1 page in volume 1
    and 2 pages in volume 7. That is the test that could have come back the
    other way: a numbering discontinuity -- an inserted plate, a restart at a
    new book -- produces a LONG RUN at a different offset, which would mean a
    single integer is the wrong model for that volume and must be said rather
    than averaged. Neither volume shows one.
  * The domain boundaries are evidenced on both sides, not inferred: agreement
    is 0.0 in the twenty pages below each domain and 0.0 above it. The page
    immediately below each domain reads "AN EXPOSITION" in both volumes -- an
    unnumbered title leaf -- so printed page 1 is that leaf and the numbered
    sequence genuinely begins at printed 2.

WHAT THIS DOES NOT ESTABLISH
----------------------------
* Not that any individual page's printed number is right where Tesseract
  abstained or misread it. The offset is supported by hundreds of agreeing
  readings and by the absence of a contiguous alternative; it is not a
  per-page verification, and about 15% of pages produced no agreeing reading.
* Not anything about a volume that is not listed here. An unlisted volume
  resolves to "no printed number" with basis `volume-not-mapped`, and
  `mapped_volumes()` exists so a caller can assert coverage loudly rather than
  discover it as a missing label.
* Not a fix for the viewer landing on the wrong page (D-008), nor for the
  answer LM being handed the file page in its prompt context (named in D-009,
  not decided here).
"""
from typing import NamedTuple, Optional, Tuple

# Basis values. A caller that shows no page number should be able to say WHY,
# and an operator should be able to tell "this leaf has no printed number" from
# "nobody mapped this volume". Those are different facts and one of them is a
# bug.
BASIS_DERIVED = "derived-offset"
BASIS_FRONT_MATTER = "front-matter"
BASIS_BACK_MATTER = "back-matter"
BASIS_VOLUME_NOT_MAPPED = "volume-not-mapped"
BASIS_FILE_PAGE_INVALID = "file-page-invalid"

NO_NUMBER_BASES = frozenset({
    BASIS_FRONT_MATTER, BASIS_BACK_MATTER,
    BASIS_VOLUME_NOT_MAPPED, BASIS_FILE_PAGE_INVALID,
})


class VolumeMapping(NamedTuple):
    offset: int            # printed = file - offset, inside the domain
    file_page_first: int   # first file page bearing a printed arabic number
    file_page_last: int    # last file page bearing a printed arabic number
    derivation: str        # how this volume's offset was read, and when


class PrintedPage(NamedTuple):
    printed: Optional[int]  # None means: this leaf has no printed page number
    basis: str              # one of the BASIS_* values above

    @property
    def has_number(self) -> bool:
        return self.printed is not None


# Keyed by volume. Derivation sample and date beside each, per D-009.
VOLUMES = {
    1: VolumeMapping(
        offset=88,
        file_page_first=90,
        file_page_last=959,
        derivation=(
            "2026-11-22, Lane A1. Running head read on all 960 pages with OCR "
            "in dr-voluminous commentary/volume1/. 781 readings resolved; 655 "
            "agree on offset 88; longest contiguous non-agreeing run 1 page; "
            "agreement 0.0 in the 20 pages below file 90 and above file 959. "
            "File 89 reads 'AN EXPOSITION' -- an unnumbered title leaf -- so "
            "the arabic sequence starts at file 90 = printed 2."),
    ),
    7: VolumeMapping(
        offset=26,
        file_page_first=28,
        file_page_last=881,
        derivation=(
            "2026-11-22, Lane A1. Running head read on all 882 pages with OCR "
            "in dr-voluminous commentary/volume7/. 787 readings resolved; 703 "
            "agree on offset 26; longest contiguous non-agreeing run 2 pages "
            "(file 506-507, an 8-for-5 digit confusion on 480/481); agreement "
            "1.0 across the first 20 pages in domain and 0.0 in the 20 below "
            "file 28. This volume's offset is 26, NOT volume 1's 88; it had no "
            "recorded value anywhere before this derivation."),
    ),
}


def mapped_volumes() -> Tuple[int, ...]:
    """The volumes this module can convert. Callers assert coverage with it."""
    return tuple(sorted(VOLUMES))


def mapping_for_volumes(vols) -> dict:
    """The mapping records for `vols`, shaped for the API response.

    Unmapped volumes are OMITTED rather than given a null entry: a consumer
    that finds no record for a volume must show no page number, and an absent
    key says that without inventing a domain. Keys are strings because this
    crosses JSON.
    """
    out = {}
    for v in vols:
        try:
            vi = int(v)
        except (TypeError, ValueError):
            continue
        m = VOLUMES.get(vi)
        if m is None:
            continue
        out[str(vi)] = {
            "offset": m.offset,
            "file_page_first": m.file_page_first,
            "file_page_last": m.file_page_last,
        }
    return out


def resolve(vol, file_page) -> PrintedPage:
    """The printed page for a scan file page, or a typed 'no printed number'.

    Never raises, never clamps, never substitutes the file page. A caller that
    cannot show a number gets a basis saying why.
    """
    try:
        vol_i = int(vol)
        fp = int(file_page)
    except (TypeError, ValueError):
        return PrintedPage(None, BASIS_FILE_PAGE_INVALID)
    if fp < 1:
        return PrintedPage(None, BASIS_FILE_PAGE_INVALID)

    m = VOLUMES.get(vol_i)
    if m is None:
        return PrintedPage(None, BASIS_VOLUME_NOT_MAPPED)
    if fp < m.file_page_first:
        return PrintedPage(None, BASIS_FRONT_MATTER)
    if fp > m.file_page_last:
        return PrintedPage(None, BASIS_BACK_MATTER)

    printed = fp - m.offset
    # Unreachable while the import-time guards below hold; kept because a
    # non-positive printed page must never leave this module even if a future
    # edit breaks a domain.
    if printed < 1:
        return PrintedPage(None, BASIS_FRONT_MATTER)
    return PrintedPage(printed, BASIS_DERIVED)


def printed_page(vol, file_page) -> Optional[int]:
    """Just the number, or None. Use resolve() when the basis matters."""
    return resolve(vol, file_page).printed


# How a page with no printed number is NAMED to a reader. These are not page
# numbers and must never be formatted as one.
NO_NUMBER_LABEL = {
    BASIS_FRONT_MATTER: "front matter",
    BASIS_BACK_MATTER: "unnumbered",
    BASIS_VOLUME_NOT_MAPPED: "page not mapped",
    BASIS_FILE_PAGE_INVALID: "page not mapped",
}


def citation(vol, file_page) -> str:
    """The user-visible citation, carrying the PRINTED page or no page at all.

    `[Vol 1, p. 18]` where a printed number exists, `[Vol 1, front matter]`
    where none does. One record may not carry a true and a false statement
    about one page, so there is no form of this string that shows the file
    page.
    """
    r = resolve(vol, file_page)
    try:
        vol_s = str(int(vol))
    except (TypeError, ValueError):
        vol_s = str(vol)
    if r.has_number:
        return "[Vol %s, p. %d]" % (vol_s, r.printed)
    return "[Vol %s, %s]" % (vol_s, NO_NUMBER_LABEL.get(r.basis, "unnumbered"))


# --- import-time guards -------------------------------------------------
# A domain that does not agree with its own offset would render negative or
# clamped numbers at the boundary. This is the earliest point the inputs exist.
for _v, _m in VOLUMES.items():
    assert isinstance(_v, int) and _v > 0, "D-009: volume key must be a positive int: %r" % (_v,)
    assert _m.file_page_first >= 1, "D-009: vol %s domain starts below file page 1" % _v
    assert _m.file_page_last >= _m.file_page_first, (
        "D-009: vol %s domain is empty (%s..%s)"
        % (_v, _m.file_page_first, _m.file_page_last))
    assert _m.file_page_first - _m.offset >= 1, (
        "D-009: vol %s would render printed page %s at the start of its own "
        "domain -- a non-positive printed page must be impossible, not clamped"
        % (_v, _m.file_page_first - _m.offset))
    assert _m.derivation and str(_m.file_page_first) in _m.derivation, (
        "D-009: vol %s must record the derivation sample beside the offset, "
        "naming the domain it was read over" % _v)
del _v, _m
