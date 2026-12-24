"""F45: a sentence's own citation, from the file page it is printed on.

ingest stores "page" (a scan file page) on each sentence of a chunk's sentence_data.
add_sentence_citations adds the printed-page citation for that page, by the same
printed_pages rule the chunk uses, so a quoted sentence on page P+1 of a chunk that
starts on page P is cited with P+1. Data ingested before F45 has no "page" on its
sentences; those entries come back unchanged.

Does NOT solve: a sentence ingest could not locate has no "page" and keeps the
chunk's citation.
"""
try:
    from . import printed_pages
except ImportError:  # run from backend/ as top-level modules
    import printed_pages


def add_sentence_citations(s_data, vol) -> list:
    """s_data with citation, printed_page and printed_page_basis added where a page is known.

    An entry that is a dict whose "page" is an int (not a bool) is replaced by a copy
    with the three keys, when vol is an int (not a bool). Every other entry is the same
    object. Never raises: an entry that fails is left unchanged. The input is not mutated.
    """
    if not isinstance(s_data, (list, tuple)):
        return s_data
    if not isinstance(vol, int) or isinstance(vol, bool):
        return list(s_data)
    out = []
    for entry in s_data:
        try:
            page = entry.get("page") if isinstance(entry, dict) else None
            if isinstance(page, int) and not isinstance(page, bool):
                copy = dict(entry)
                copy["citation"] = printed_pages.citation(vol, page)
                copy["printed_page"] = printed_pages.printed_page(vol, page)
                copy["printed_page_basis"] = printed_pages.resolve(vol, page).basis
                out.append(copy)
            else:
                out.append(entry)
        except Exception:
            out.append(entry)
    return out
