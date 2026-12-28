// F45: the citation for a quoted sentence names the page the sentence is printed
// on, not only the page its chunk starts on.
//
// Ingest stamps a sentence with `page` (a scan FILE page) when it can place it, and
// the backend adds `citation`, `printed_page` and `printed_page_basis` for that page.
// Data ingested before F45 has none of these on its sentences, and then every value
// here comes from the chunk, exactly as before.
//
// Never mixes the two sources: either all four values are the sentence's or all four
// are the chunk's. A page without its citation, or a page the gallery does not hold,
// is not enough to use the sentence.

export interface SentenceCitationSource {
    page: number;
    citation: string;
    printed_page?: number | null;
    printed_page_basis?: string | null;
    sentence_data?: {
        sentence_id: string;
        page?: number;
        citation?: string;
        printed_page?: number | null;
        printed_page_basis?: string | null;
    }[];
}

export interface ShownCitation {
    page: number;
    citation: string;
    printed_page: number | null | undefined;
    printed_page_basis: string | null | undefined;
}

export function shownCitation(
    ev: SentenceCitationSource,
    sentenceId: string | null | undefined,
    galleryPages?: number[],
): ShownCitation {
    if (typeof sentenceId === 'string' && sentenceId !== '') {
        const s = ev.sentence_data?.find(x => x.sentence_id === sentenceId);
        if (s
            && typeof s.page === 'number' && Number.isInteger(s.page)
            && typeof s.citation === 'string' && s.citation !== ''
            && (galleryPages === undefined || galleryPages.includes(s.page))) {
            return {
                page: s.page,
                citation: s.citation,
                printed_page: s.printed_page,
                printed_page_basis: s.printed_page_basis,
            };
        }
    }
    return {
        page: ev.page,
        citation: ev.citation,
        printed_page: ev.printed_page,
        printed_page_basis: ev.printed_page_basis,
    };
}
