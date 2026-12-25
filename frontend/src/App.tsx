import { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import ScanGallery from './components/ScanGallery';
import Header from './components/Header';
import { useAuth } from '@clerk/clerk-react';
import { usePostHog } from 'posthog-js/react';
import { Toaster, toast } from 'sonner';
import ReportModal, { type ReportContextKind, type ReportResult } from './components/ReportModal';
import ResponseActions from './components/ResponseActions';
import About from './pages/About';
import Contact from './pages/Contact';
import Privacy from './pages/Privacy';
import Terms from './pages/Terms';
import { useDialogFocus } from './hooks/useDialogFocus';
import Footer from './components/Footer';
import SearchBar from './components/SearchBar';
import AnalyticsManager from './components/AnalyticsManager';
import HighlightedContent from './components/HighlightedContent';
import { TextWithVerses } from './components/TextWithVerses';
import { STATUS_PAGE_URL } from './content/statusPage.ts';
import { sendSearch, SEARCH_TIMEOUT_MS } from './searchRequest.ts';
import { stripSentenceIds, citationLabel, SEARCH_ERROR_SENTENCE, errorDetailForReport, rangeGapNote, rateLimitSentence } from './visibleText.ts';
import { citedAfter, footnotesForProse } from './answerFootnotes.ts';

// Palette removed as requested (reverting to single yellow highlight on selection)

// ... (Types omitted for brevity, keeping existing)

// ... (Inside App function component)


import { pageLabel, viewerBadgeLabel, type PageMappings } from './printedPages';
import { captionTarget } from './viewerFocus';
import { columnWideBoxes } from './highlightBoxes';
import { expandSentenceIdRange } from './citationRange';
import { shownCitation } from './sentenceCitation';
import { initialEvidence } from './initialEvidence';

interface Rect { x: number; y: number; w: number; h: number; }

interface ScanPageHighlight {
    vol: number;
    page: number;
    boxes: Rect[];
}

interface EvidenceItem {
    chunk_id: string;
    content: string;
    verse_ref?: string;
    citation: string;
    vol: number;
    // The scan FILE page — an internal handle that resolves the PNG. Never
    // render it: file 106 of volume 1 is printed page 18 (D-009).
    page: number;
    // The number a reader can use, or null for a leaf that has none (front
    // matter, back matter). `printed_page_basis` says which.
    printed_page?: number | null;
    printed_page_basis?: string | null;
    // scan can be legacy Rect[] or new ScanPageHighlight[]
    scan: Rect[] | ScanPageHighlight[] | null;
    score: number;
    footnotes?: string[];
    entities?: string[];
    // page, citation, printed_page and printed_page_basis (F45) are the sentence's
    // own, present only on data ingested after F45; see sentenceCitation.ts.
    sentence_data?: {
        sentence_id: string;
        text: string;
        page?: number;
        citation?: string;
        printed_page?: number | null;
        printed_page_basis?: string | null;
    }[];
    lemma?: string;
}

interface SearchResponse {
    answer: string;
    citations: string[];
    evidence: EvidenceItem[];
    verified: boolean;
    // D-009. Per-volume printed-page mapping for the volumes this response
    // mentions, so the gallery and the viewer badge can label a leaf the
    // evidence list does not contain. An absent key means no printed number
    // can be stated for that volume — show none, never the file page.
    page_mappings?: PageMappings;
    // Sentence IDs (bare form, no brackets) whose Gill quote couldn't be
    // verified — paraphrased, KJV-only, or no quote attached at all. Used
    // to apply the warning color + icon to the specific citation pills in
    // the answer, so the user can see WHERE the verification failure is.
    unverified_sentence_ids?: string[];
    // True when the answer contained no inline [SENTENCE_ID] citations,
    // i.e. the bot didn't produce a real verbatim quote (either canned
    // refusal or paraphrase). When true, the UI surfaces the reasoning
    // panel below so the user can see what the model considered.
    refused?: boolean;
    // Model's reasoning text — useful only in the refused=true case to
    // surface what the model identified but chose not to commit to.
    reasoning?: string;
    // Sentence IDs the model named in its reasoning that are real
    // (i.e. exist in the retrieved context). Frontend renders these as
    // clickable amber pills inside the reasoning panel.
    partial_match_sids?: string[];
    trace_id?: string;
    // backend SearchResponse.answer_unavailable: generation failed; `answer` holds a fixed sentence.
    answer_unavailable?: boolean;
    // backend SearchResponse.unsupported_query: a scripture reference this release does not serve.
    unsupported_query?: string | null;
    // backend SearchResponse.range_verses_without_commentary: verses in the requested range Gill does not comment on.
    range_verses_without_commentary?: string[];
}

// Extract every sentence-ID cited in the answer text, using the same
// [SID] bracket + comma-separated + range-expansion logic the citation
// pill renderer uses. Feeds the "which evidence chunk is really primary"
// selection so the UI shows a chunk the answer actually references
// rather than the alphabetically-first retrieved chunk (2026-07-12 fix).
function extractCitedSids(answer: string): Set<string> {
    const sids = new Set<string>();
    const brackets = answer.match(/\[[A-Za-z0-9_, -]+\]/g) || [];
    for (const bracket of brackets) {
        const raw = bracket.replace(/^\[+|\]+$/g, '');
        raw.split(',')
            .map(s => s.trim())
            .filter(Boolean)
            .flatMap(expandSentenceIdRange)
            .forEach(id => sids.add(id));
    }
    return sids;
}

// worker/feedback.js LIMITS.passage; longer would be refused, losing the message.
const MAX_PASSAGE = 300;
// How long "Write to us" waits for the server before it says the message did not reach us.  Without a limit a
// server that never answers left "Sending…" on the button for good (Chris, 2026-12-20: a wait with no end is a
// fault wherever it happens).  The server stores the message and posts to Slack; it answers in well under this.
const FEEDBACK_TIMEOUT_MS = 15_000;

// worker/feedback.js LIMITS.query, counted as the worker counts (UTF-16 units).  The search box takes a question
// of any length, but a report carrying more than this was refused whole, and the visitor's message was lost with it.
// A longer question goes cut, ending in "…" so whoever reads the report sees it was cut; a cut never splits a pair.
const MAX_QUERY = 1000;
function questionForReport(q: string): string {
    if (q.length <= MAX_QUERY) return q;
    let cut = q.slice(0, MAX_QUERY - 1);
    if (/[\uD800-\uDBFF]$/.test(cut)) cut = cut.slice(0, -1);
    return cut + '…';
}

// The page address sent with a message: origin and path, plus the `view` parameter if present.  Every other
// parameter and the fragment stay behind (the server drops them too), so no sign-in or tracking value is sent.
function siteAddress(): string {
    const view = new URLSearchParams(window.location.search).get('view');
    return window.location.origin + window.location.pathname + (view && /^[a-z_]{1,30}$/.test(view) ? `?view=${view}` : '');
}

function App() {
    // The search box holds its own text (SearchBar); App counts the searches it starts so the box can empty.
    const [searchCount, setSearchCount] = useState(0);
    const [loading, setLoading] = useState(false);
    // Force HMR refresh
    const [response, setResponse] = useState<SearchResponse | null>(null);
    const [activeEvidence, setActiveEvidence] = useState<EvidenceItem | null>(null);
    const [currentTraceId, setCurrentTraceId] = useState<string | null>(null);
    const { getToken } = useAuth();
    // User hook removed as logic moved to AnalyticsManager
    const posthog = usePostHog();

    // Track the specifically selected citation sentence (e.g. S01)
    const [focusedSentenceId, setFocusedSentenceId] = useState<string | null>(null);
    // The evidence pane scrolls to the cited sentence when the array it is given changes (HighlightedContent).
    // Built afresh on every render, the array scrolled the pane back whenever anything drew again (a letter typed
    // in the search box, Write to us opened and closed), undoing the visitor's own scrolling.  It is now built
    // only when a citation is clicked, so a second click on the same citation still brings its sentence back.
    const [citationClicks, setCitationClicks] = useState(0);
    const activeIds = useMemo(() => (focusedSentenceId ? [focusedSentenceId] : []),
        [focusedSentenceId, citationClicks]); // citationClicks: a new array per click
    const [visiblePage, setVisiblePage] = useState<number | null>(null);

    // Handle Deep Linking (e.g. ?view=privacy)
    useEffect(() => {
        const params = new URLSearchParams(window.location.search);
        const viewParam = params.get('view');
        if (viewParam === 'privacy') setView('privacy');
        if (viewParam === 'terms') setView('terms');
        if (viewParam === 'contact') setView('contact');
    }, []);

    // User Feedback State
    const [reportModalOpen, setReportModalOpen] = useState(false);
    const [reportContext, setReportContext] = useState<{
        query: string, evidenceIds: string[], kind: ReportContextKind, traceId: string | null,
        pageView: string, passage: string | null, errorDetail: string | null
    } | null>(null);

    // A report can be made from an answer, before any search, or after a failed one (Chris, 2026-12-20).
    // Opened from anywhere but an answer, the kind is read from what the page is showing.
    const handleReportOpen = (from?: ReportContextKind) => {
        const kind: ReportContextKind = from ?? (error ? 'after_failure' : response ? 'answer' : 'before_search');
        setReportContext({
            query: kind === 'before_search' ? '' : questionForReport(lastSearchedQuery),
            evidenceIds: kind === 'answer' ? (response?.evidence.map(e => e.chunk_id) || []) : [],
            kind,
            traceId: kind === 'answer' ? currentTraceId : null,
            // Where the visitor was (Chris, 2026-12-20), read when the form opens: the part of the site
            // showing, and the passage in the scan panel labelled as the panel labels it.
            pageView: view,
            passage: activeEvidence
                ? `${activeEvidence.verse_ref || activeEvidence.citation} · ${viewerBadgeLabel(activeEvidence.vol, captionTarget(activeEvidence.page, highlightPages, visiblePage), response?.page_mappings)}`.slice(0, MAX_PASSAGE)
                : null,
            // After a failed search the server's own words go with the report, never on the page
            // (Chris, 2026-12-20).  One line, at most 500 characters.
            errorDetail: kind === 'after_failure' ? errorDetailForReport(error) : null,
        });
        setReportModalOpen(true);
    };

    // Resolves 'received' only when the server says the report was received and stored; the modal shows
    // "thank you" only then (Chris, 2026-12-20: success shows only when the server confirms it).
    // The reply address goes only to /api/feedback, never to analytics (Chris, choice 4: used only to
    // answer that person).
    const handleReportSubmit = async (issueType: string, description: string, replyEmail: string): Promise<ReportResult> => {
        posthog.capture('user_feedback_submitted', {
            issue_type: issueType,
            description: description,
            user_query: reportContext?.query,
            retrieved_chunk_ids: reportContext?.evidenceIds,
            $set: { has_reported_issue: true }
        });

        const controller = new AbortController();
        const timeoutId = window.setTimeout(() => controller.abort(), FEEDBACK_TIMEOUT_MS);
        try {
            const res = await fetch('/api/feedback', {
                method: 'POST',
                signal: controller.signal,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    issue_type: issueType,
                    comment: description,
                    query: reportContext?.query || null,
                    trace_id: reportContext?.traceId || null,
                    context: reportContext?.kind ?? 'before_search',
                    reply_email: replyEmail.trim() || null,
                    page_url: siteAddress(),
                    page_view: reportContext?.pageView ?? null,
                    passage: reportContext?.passage ?? null,
                    error_detail: reportContext?.errorDetail ?? null,
                })
            });
            const body = await res.json().catch(() => null);
            if (res.status === 202 && body?.status === 'received') {
                toast.success("Message received. Thank you for writing to us.");
                return 'received';
            }
            if (res.status === 400 && body?.error === 'invalid_reply_email') {
                return 'invalid_reply_email';
            }
        } catch (e) {
            console.error('Report did not reach the server:', e);
        } finally {
            window.clearTimeout(timeoutId);
        }
        return 'failed';
    };

    // Track the query that ACTUALLY produced the results, for highlighting
    const [lastSearchedQuery, setLastSearchedQuery] = useState("");

    // Default Image Rotation
    const [defaultImage] = useState(() => {
        const images = ['/scans/gill1.png', '/scans/gill2.png', '/scans/gill3.png'];
        return images[Math.floor(Math.random() * images.length)];
    });

    // Error state. `errorKind` lets the UI render different messaging for
    // backend-down vs rate-limit vs bad-request vs generic.
    const [error, setError] = useState<string | null>(null);
    const [errorKind, setErrorKind] = useState<
        null | 'rate_limit' | 'backend_unavailable' | 'bad_request' | 'other'
    >(null);
    // Which limit a 429 reached: the body's "limit" word ('signed_in' or 'anonymous'), read once from the
    // body already parsed in handleSearch. Only the word is kept; the page never shows the server's text.
    const [rateLimitKind, setRateLimitKind] = useState<unknown>(null);

    // The question is passed in: Retry and the example questions used to set the box and then search
    // with the old (empty) value, so they did nothing.  A second search is not started while one runs.
    const handleSearch = async (asked: string) => {
        asked = asked.trim();
        if (!asked || loading) return;
        setLoading(true);
        setError(null);
        setErrorKind(null);
        setRateLimitKind(null);
        setResponse(null);
        setActiveEvidence(null);
        setFocusedSentenceId(null);
        setShowMobileGallery(false);
        setLastSearchedQuery(asked);
        setSearchCount(c => c + 1);

        // One timeout for the whole search, the sign-in wait included, so the loading dots always end
        // (searchRequest.ts; Chris, 2026-12-20: a wait with no end is a fault wherever it happens).
        const controller = new AbortController();
        const timeoutId = window.setTimeout(() => controller.abort(), SEARCH_TIMEOUT_MS);

        try {
            // Track Search Event (inside the try, so nothing here can leave the dots running)
            posthog.capture('search_performed', {
                query_length: asked.length,
                is_paid_user: false // TODO: Check actual status if available
            });

            // Signed in if sign-in answers within four seconds; otherwise sent as a signed-out search.
            const res = await sendSearch(asked, {
                getToken: () => getToken(),
                fetchFn: (input, init) => fetch(input, init),
                signal: controller.signal,
            });

            if (!res.ok) {
                // The server's own words are kept as a detail for a problem report, never shown
                // (Chris, 2026-12-20).  The body is read once: a second read of a used body throws, and
                // that used to turn a non-JSON 429 into "unable to reach".
                let errorMsg = `Server Error: ${res.status}`;
                let limitWord: unknown = null;
                const errText = await res.text().catch(() => '');
                try {
                    const errorJson = JSON.parse(errText);
                    limitWord = errorJson?.limit;
                    if (errorJson?.detail) {
                        errorMsg = typeof errorJson.detail === 'string' ? errorJson.detail : JSON.stringify(errorJson.detail);
                    }
                } catch {
                    if (errText) errorMsg += ` ${errText.slice(0, 300)}`;
                }

                // Classify based on status code so the UI can render the right
                // tone (rate-limit explanation vs unavailable banner vs generic).
                if (res.status === 429) {
                    setErrorKind('rate_limit');
                    setRateLimitKind(limitWord);
                    throw new Error(errorMsg);
                }
                if (res.status >= 500) {
                    // 5xx from origin OR Cloudflare's 502 when home is unreachable.
                    setErrorKind('backend_unavailable');
                    throw new Error(errorMsg);
                }
                if (res.status === 404) {
                    // /api/search never legitimately returns 404 — the route is
                    // registered on the backend. When traefik has no healthy api
                    // pods (e.g. mid-rollout, OOMKilled, scaled to 0) it returns
                    // 404 with no matching backend. Treat as backend_unavailable
                    // so the user sees the graceful-degradation message instead
                    // of "bad request".
                    setErrorKind('backend_unavailable');
                    throw new Error(errorMsg);
                }
                if (res.status >= 400) {
                    setErrorKind('bad_request');
                    throw new Error(errorMsg);
                }
                setErrorKind('other');
                throw new Error(errorMsg);
            }

            const data = await res.json();
            setResponse(data);
            setCurrentTraceId(data.trace_id || null);

            // Only show evidence if there are actual citations or if the answer DOESN'T indicate failure
            // If citations are empty, it usually means "I regret..." or "No info found"
            if (data.evidence && data.evidence.length > 0 && data.citations && data.citations.length > 0) {
                // Pick the first evidence chunk whose sentence_data contains
                // a SID actually cited in the answer text. The evidence
                // array isn't sorted by relevance — it can arrive in
                // alphabetical-by-verse-ref order — so evidence[0] often
                // isn't the chunk the model quoted from. The 2026-07-12
                // psalmody incident showed JOHN 3:25 as "primary source
                // evidence" while the answer cited LUKE 15:26; this fixes
                // that class by matching on SID membership instead of
                // array position.
                const citedSids = extractCitedSids(data.answer);
                const firstCited = (data.evidence as EvidenceItem[]).find(
                    (ev: EvidenceItem) => ev.sentence_data?.some(
                        (s: { sentence_id: string }) => s.sentence_id && citedSids.has(s.sentence_id)
                    )
                );
                setActiveEvidence(initialEvidence<EvidenceItem>(data, firstCited));
            } else {
                setActiveEvidence(null);
            }
        } catch (err) {
            console.error("Search failed:", err);

            // Disambiguate transport-layer failures (origin unreachable, DNS
            // failure, TLS error, timeout) from response-layer failures
            // (errors with a parsed status code, handled above).
            if (err instanceof DOMException && err.name === 'AbortError') {
                setErrorKind('backend_unavailable');
                setError("The request timed out. The commentary index may be temporarily unavailable.");
            } else if (err instanceof TypeError) {
                // `fetch` throws TypeError for network errors (origin unreachable,
                // CORS, DNS failure). Cloudflare 502/503 are returned via the
                // status-code path above; this branch is for true network errors.
                setErrorKind('backend_unavailable');
                setError("Unable to reach the commentary index.");
            } else {
                // errorKind was already set above for status-code paths; anything else (an answer that
                // could not be read, say) is 'other', so a plain sentence is always shown.
                const message = err instanceof Error ? err.message : "Unknown error";
                setErrorKind(k => k ?? 'other');
                setError(message);
            }
        } finally {
            window.clearTimeout(timeoutId);
            setLoading(false);
        }
    };

    // Prepare Pages for Gallery (Prev + Highlighted + Next)
    const getGalleryPages = (ev: EvidenceItem | null, mappings?: PageMappings) => {
        if (!ev) return [];

        let pages: { vol: number; page: number; url: string; boxes: Rect[]; printedLabel: string }[] = [];
        let minPage = ev.page;
        let maxPage = ev.page;
        let vol = ev.vol;
        let highlights: ScanPageHighlight[] = [];

        // Normalize Scan Data
        if (ev.scan) {
            if (Array.isArray(ev.scan) && ev.scan.length > 0 && 'page' in ev.scan[0]) {
                // New Format
                highlights = ev.scan as ScanPageHighlight[];
            } else if (Array.isArray(ev.scan)) {
                // Old Format (Rect[]) - assume current page
                highlights = [{ vol: ev.vol, page: ev.page, boxes: ev.scan as Rect[] }];
            } else {
                // Single Object Rect
                highlights = [{ vol: ev.vol, page: ev.page, boxes: [ev.scan as Rect] }];
            }
        }

        if (highlights.length > 0) {
            minPage = Math.min(...highlights.map(h => h.page));
            maxPage = Math.max(...highlights.map(h => h.page));
            vol = highlights[0].vol; // Assume single volume for now
        }

        // Add Context Pages (One before, One after)
        const startPage = Math.max(1, minPage - 1);
        const endPage = maxPage + 1; // Limit logic?

        for (let p = startPage; p <= endPage; p++) {
            // Find boxes for this page
            const h = highlights.find(x => x.page === p && x.vol === vol);
            pages.push({
                vol: vol,
                page: p,
                // Suffix is the volume number, not an image index — extract_images.py
                // writes page{N}_image{volume}.png, which setup_minio.py uploads as
                // vol{volume}_page{N}_image{volume}.png. Hardcoding _image1 only ever
                // worked while volume 1 was the sole volume.
                url: `/scans/vol${vol}_page${p}_image${vol}.png`,
                // Only column-wide rectangles are drawn and scrolled to: the
                // stored set also carries stray narrow tokens (a running-head
                // ";" for Luke 8:11). Filtered HERE, once, so the drawing, the
                // scroll target, the badge's claimed leaves and the load wait all
                // see the same set. See highlightBoxes.ts. RULING_20261220p.
                boxes: h ? columnWideBoxes(h.boxes) : [],
                // The label is resolved per leaf, not per row: a context page
                // one either side of the citation is not in the evidence list,
                // and a leaf with no printed number gets the name of its state
                // rather than a substituted file page.
                printedLabel: pageLabel(vol, p, mappings)
            });
        }

        return pages;
    };

    // No fixed scan size. The highlight boxes are in the scan's own pixels,
    // and the scans are served as they were measured (setup_minio.py uploads
    // the page PNGs unchanged). Their widths differ by volume (3360, 3424,
    // 3584) and, in volumes 4 and 8, from page to page, so any fixed size puts
    // the box off the words on some page. With null, the viewers scale by the
    // image's own naturalWidth and naturalHeight.
    const getOriginalDims = (ev: EvidenceItem | null) => {
        void ev;
        return null as { w: number; h: number } | null;
    };

    // Mobile State
    const [showMobileGallery, setShowMobileGallery] = useState(false);

    // The floating search bar covers the bottom of the left pane. Its height changes with the width (the phone
    // footer, the wrapped books line) and when the books list arrives, so it is measured, and the content above it
    // is padded by exactly that much: the passage pane then ends where the bar begins instead of running under it.
    const [searchBarHeight, setSearchBarHeight] = useState(96);
    const searchBarObserver = useRef<ResizeObserver | null>(null);
    const searchBarRef = useCallback((el: HTMLDivElement | null) => {
        searchBarObserver.current?.disconnect();
        searchBarObserver.current = null;
        if (!el) return;
        const measure = () => setSearchBarHeight(Math.ceil(el.getBoundingClientRect().height));
        measure();
        if (typeof ResizeObserver !== 'undefined') {
            searchBarObserver.current = new ResizeObserver(measure);
            searchBarObserver.current.observe(el);
        }
    }, []);

    // Navigation State
    const [view, setView] = useState<'chat' | 'about' | 'contact' | 'privacy' | 'terms'>('chat');

    // Dynamic Book Availability
    const [availableBooks, setAvailableBooks] = useState<string[]>([]);

    // Fetch books on mount
    useEffect(() => {
        fetch('/api/books')
            .then(res => res.json())
            .then(data => setAvailableBooks(data.books))
            .catch(err => console.error("Failed to fetch books:", err));
    }, []);

    const handleCitationClick = (evidence: EvidenceItem, sentenceId?: string, event?: React.MouseEvent) => {
        setActiveEvidence(evidence);
        // If a specific sentence ID is provided (from clicking a [Sxx] button), focus it.
        // If undefined (generic click), clear focus so nothing is highlighted.
        setFocusedSentenceId(sentenceId || null);
        setCitationClicks(c => c + 1);
        // Don't auto-show gallery on mobile - user must click "View Scan" button
        setShowMobileGallery(false);

        // Mobile-only: Scroll answer pane so clicked verse stays visible near top (~1/4 down)
        // On mobile, the scroll container is .answer-pane-responsive (content-wrapper has overflow:hidden)
        if (window.innerWidth < 768 && event?.currentTarget) {
            const clickedButton = event.currentTarget as HTMLElement;
            const answerPane = document.querySelector('.answer-pane-responsive') as HTMLElement;

            if (answerPane) {
                // Position clicked verse near top of pane - leave only ~60px (2-3 sentences) above
                // This gives more room for the evidence pane below
                const targetOffset = 60; // Fixed offset in pixels for minimal context above
                const buttonRect = clickedButton.getBoundingClientRect();
                const paneRect = answerPane.getBoundingClientRect();
                const relativeButtonTop = buttonRect.top - paneRect.top + answerPane.scrollTop;

                // Scroll so button is near top with small offset
                const scrollTarget = relativeButtonTop - targetOffset;

                // Delay slightly to let React re-render with new activeEvidence
                setTimeout(() => {
                    answerPane.scrollTo({
                        top: Math.max(0, scrollTarget),
                        behavior: 'smooth'
                    });
                }, 100);
            }
        }
    };

    // The system Back button: an overlay or the mobile scan view is plain state, so it gets one history entry when it
    // opens (Back then closes it instead of leaving the site) and its own Close button steps back over that entry.
    // After Back then Forward we sit on an old layer entry (state.layer): reuse it instead of pushing a second one.
    // The feedback form counts too: opened from the footer's "Write to us" it is the only layer, and Back must close it.
    const layerOpen = view !== 'chat' || showMobileGallery || reportModalOpen;
    const layerEntry = useRef(false);
    useEffect(() => {
        if (!layerOpen) { layerEntry.current = false; return; }
        if (layerEntry.current) return;
        if (!window.history.state?.layer) window.history.pushState({ layer: true }, '');
        layerEntry.current = true;
    }, [layerOpen]);
    useEffect(() => {
        const onPop = () => {
            layerEntry.current = false;
            setView('chat');
            setShowMobileGallery(false);
            setReportModalOpen(false);
        };
        window.addEventListener('popstate', onPop);
        return () => window.removeEventListener('popstate', onPop);
    }, []);
    const closeLayer = () => {
        if (layerEntry.current) {
            // Clear first: a second Close in the same tick must not step back again (that would leave the site).
            layerEntry.current = false;
            window.history.back();
        } else { setView('chat'); setShowMobileGallery(false); }
    };
    // The feedback form's own close (✕, Cancel, or after it is received). Over another layer it closes only itself and
    // that layer keeps the entry; alone, it steps back over the entry it opened, as closeLayer does.
    const closeReport = () => {
        if (view === 'chat' && !showMobileGallery && layerEntry.current) {
            layerEntry.current = false;
            window.history.back();
        } else { setReportModalOpen(false); }
    };

    // Close overlays
    const closeOverlay = closeLayer;

    // Escape closes the top layer, as its own Close button does: the feedback form first, then an overlay or the
    // phone scan view. One layer per key press: a held key's repeats and a key another handler already used do nothing.
    useEffect(() => {
        if (!layerOpen) return;
        const onKey = (e: KeyboardEvent) => {
            if (e.key !== 'Escape' || e.isComposing || e.repeat || e.defaultPrevented) return;
            e.preventDefault();
            if (reportModalOpen) closeReport(); else closeLayer();
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    });
    const overlayOpen = view === 'about' || view === 'contact' || view === 'privacy' || view === 'terms';
    const overlayRef = useDialogFocus<HTMLDivElement>(overlayOpen, view);
    const OVERLAY_LABEL: Record<string, string> = { about: 'About', contact: 'Contact', privacy: 'Privacy', terms: 'Terms' };
    // A click or tap on the dimmed page around the box closes it, but only when the press both began and ended there.
    // A press that starts on one side and is let go on the other (selecting the box's text, say) still fires a click
    // on the dimmed page, and must not close the box.  Each click clears the record, so a click with no press at all
    // (Enter on a button in the box) never finds one left over from an earlier opening.  Only the main button counts:
    // a right or middle click fires its press and release but no click, so it would leave a record behind.
    const backdropPress = useRef({ down: false, up: false });

    // Memoize the pages so we don't re-trigger ScanGallery's auto-scroll on every render (like when visiblePage updates)
    // The mapping is part of the memo key: the printed label on every leaf is
    // derived from it, so a response carrying a different mapping must
    // relabel. Leaving it out would keep one volume's labels on another
    // volume's answer until the evidence object happened to change.
    const galleryPages = useMemo(
        () => getGalleryPages(activeEvidence, response?.page_mappings),
        [activeEvidence, response?.page_mappings]);

    // Memoize dimensions to avoid recreating object on every render
    const originalDims = useMemo(() => getOriginalDims(activeEvidence), [activeEvidence]);

    // The leaves the citation actually claims -- the ones carrying a
    // highlight rectangle. The badge needs this to tell "the reader is
    // looking at the cited page" from "the reader scrolled to a context
    // leaf", which are different statements about one citation. D-008.
    const highlightPages = useMemo(
        () => galleryPages.filter(p => p.boxes.length > 0).map(p => p.page),
        [galleryPages]);

    // F45: the page and citation the visitor sees for the active evidence -- the focused
    // sentence's own when the gallery holds its page, else the chunk's.
    const shown = activeEvidence
        ? shownCitation(activeEvidence, focusedSentenceId, galleryPages.map(p => p.page))
        : null;

    // Stable handler for visibility changes
    // useCallback ensures this function reference doesn't change unless dependencies do
    const handleVisiblePageChange = useCallback((p: number) => {
        setVisiblePage(p);
    }, []);

    return (
        <div className="flex h-[100dvh] overflow-hidden font-serif bg-cream text-coffee relative selection:bg-[#E6D5B8] selection:text-[#2C241B]">
            <Toaster position="top-center" richColors />
            <AnalyticsManager />

            <ReportModal
                isOpen={reportModalOpen}
                kind={reportContext?.kind ?? 'before_search'}
                onClose={closeReport}
                onSubmit={handleReportSubmit}
                hasContext={!!(reportContext?.query || reportContext?.traceId)}
            />

            {/* Modal Backdrop & Container */}
            {overlayOpen && (
                <div
                    className="fixed inset-0 z-[100] flex items-center justify-center bg-[#2C241B]/40 backdrop-blur-sm p-4 animate-in fade-in duration-200"
                    onPointerDown={(e) => { backdropPress.current.down = e.button === 0 && e.target === e.currentTarget; }}
                    onPointerUp={(e) => { backdropPress.current.up = e.button === 0 && e.target === e.currentTarget; }}
                    onClick={() => { const p = backdropPress.current; if (p.down && p.up) closeOverlay(); p.down = p.up = false; }}
                >
                    <div ref={overlayRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label={OVERLAY_LABEL[view]} className="w-full max-w-4xl max-h-[85vh] overflow-hidden rounded-xl shadow-2xl border border-[#D7CCC8] bg-[#FDFBF7] animate-in zoom-in-95 duration-200 flex flex-col outline-none">
                        <div className="flex-1 overflow-y-auto custom-scrollbar">
                            {view === 'about' && <About onClose={closeOverlay} />}
                            {view === 'contact' && <Contact onClose={closeOverlay} onReport={() => handleReportOpen()} />}
                            {view === 'privacy' && <Privacy onClose={closeOverlay} onOpenContact={() => setView('contact')} />}
                            {view === 'terms' && <Terms onClose={closeOverlay} />}
                        </div>
                    </div>
                </div>
            )}

            {/* Left Pane: Chat & Context */}
            <div className={`w-full md:w-1/2 flex flex-col border-r border-[#E5E0D8] z-10 bg-cream relative
                ${showMobileGallery ? 'hidden md:flex' : 'flex'}
            `}>

                {/* Header - Minimalist */}
                <Header
                    onOpenAbout={() => setView('about')}
                    onOpenContact={() => setView('contact')}
                />

                {/* Main Content Area - 50/50 split, padded by the search bar's measured height */}
                <div className="content-wrapper-responsive flex-1 px-4 md:px-8 pt-3 md:pt-4 flex flex-col" style={{ paddingBottom: searchBarHeight }}>

                    {/* Empty State */}
                    {!response && !loading && !error && (
                        // Scrolls on its own: the wrapper does not scroll, and on a phone the
                        // example questions are taller than the room above the search bar.
                        // my-auto (not justify-center) keeps them centred when they fit without
                        // cutting off the top when they do not.
                        <div className="flex-1 overflow-y-auto flex flex-col mt-10 custom-scrollbar">
                        <div className="my-auto flex flex-col items-center text-center">
                            <div className="text-4xl text-[#D7CCC8] mb-4">❦</div>
                            <h2 className="text-xl font-bold text-[#5D4037] mb-2 font-display italic">The Library is Open</h2>
                            <p className="text-sm text-[#81645A] max-w-xs mx-auto mb-8 font-ui">
                                Ask Dr. Gill a question about scripture, theology, or the history of redemption.
                            </p>

                            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 w-full max-w-4xl px-4">
                                {[
                                    { q: "What does Gill say about the Word of God?", label: "Theology" },
                                    { q: "What does Gill say about baptism?", label: "Ecclesiology" },
                                    { q: "What does Gill say about the Garden?", label: "Genesis" }
                                ].map((item) => (
                                    <button
                                        key={item.q}
                                        onClick={() => handleSearch(item.q)}
                                        className="bg-white border border-[#E5E0D8] p-6 rounded-xl text-[#5D4037] hover:bg-[#FAF9F5] hover:border-[#D7CCC8] hover:shadow-md transition-all text-left group h-full flex flex-col justify-between shadow-[0_2px_8px_-2px_rgba(0,0,0,0.05)]"
                                    >
                                        <div>
                                            <span className="text-[10px] uppercase tracking-widest font-ui text-[#866C63] mb-2 block">{item.label}</span>
                                            <span className="font-serif font-medium text-lg leading-snug block">{item.q}</span>
                                        </div>
                                        <div className="mt-4 flex justify-end">
                                            <span className="text-[#D7CCC8] group-hover:text-[#81645A] transition-colors">→</span>
                                        </div>
                                    </button>
                                ))}
                            </div>
                        </div>
                        </div>
                    )}

                    {/* Error Banner */}
                    {error && errorKind === 'rate_limit' && (
                        <div role="alert" className="bg-amber-50/50 border-l-4 border-amber-700/50 text-amber-900 p-4 rounded-r shadow-sm text-sm backdrop-blur-sm">
                            <span className="italic font-serif text-[#5D4037]">{rateLimitSentence(rateLimitKind)}</span>
                        </div>
                    )}

                    {error && errorKind === 'backend_unavailable' && (
                        <div role="alert" className="bg-stone-50/70 border-l-4 border-stone-600/60 text-stone-800 p-5 rounded-r shadow-sm backdrop-blur-sm">
                            <h3 className="font-serif text-lg text-[#3E2723] mb-2">The commentary index is temporarily unavailable.</h3>
                            <p className="text-sm leading-relaxed text-stone-700">
                                {SEARCH_ERROR_SENTENCE.backend_unavailable}
                            </p>
                            <div className="mt-3 flex flex-wrap items-center gap-3 text-xs font-ui">
                                <button
                                    onClick={() => handleSearch(lastSearchedQuery)}
                                    className="px-3 py-1.5 bg-stone-800 text-stone-50 rounded hover:bg-stone-700 transition-colors"
                                >
                                    Retry
                                </button>
                                {STATUS_PAGE_URL && (
                                    <a
                                        href={STATUS_PAGE_URL}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="underline text-stone-600 hover:text-stone-800"
                                    >
                                        Service status
                                    </a>
                                )}
                                <button
                                    onClick={() => handleReportOpen('after_failure')}
                                    className="underline text-stone-600 hover:text-stone-800"
                                >
                                    Report a problem
                                </button>
                            </div>
                        </div>
                    )}

                    {error && (errorKind === 'bad_request' || errorKind === 'other') && (
                        <div role="alert" className="bg-red-50/50 border-l-4 border-red-800/50 text-red-900 p-4 rounded-r shadow-sm text-sm backdrop-blur-sm">
                            {SEARCH_ERROR_SENTENCE[errorKind]}
                            <button
                                onClick={() => handleReportOpen('after_failure')}
                                className="ml-3 underline text-red-900/80 hover:text-red-950"
                            >
                                Report a problem
                            </button>
                        </div>
                    )}

                    <div role="status" aria-live="polite" aria-atomic="true" className="sr-only">
                        {/* Always mounted so screen readers hear the change; errors are announced by their role="alert" banners. */}
                        {loading ? 'Consulting the Expositor.' : response ? 'Answer ready.' : ''}
                    </div>

                    {/* Loading State */}
                    {loading && (
                        <div className="flex items-center justify-center py-10 space-x-3 text-[#81645A]">
                            {/* No animate-pulse on the text: at its half-opacity trough small text cannot reach 4.5:1 in any colour.  The dots show it is working. */}
                            <div className="w-1.5 h-1.5 bg-[#8D6E63] rounded-full animate-bounce" style={{ animationDelay: '0s' }}></div>
                            <div className="w-1.5 h-1.5 bg-[#8D6E63] rounded-full animate-bounce" style={{ animationDelay: '0.1s' }}></div>
                            <div className="w-1.5 h-1.5 bg-[#8D6E63] rounded-full animate-bounce" style={{ animationDelay: '0.2s' }}></div>
                            <span className="text-xs font-medium uppercase tracking-widest font-ui">Consulting the Expositor...</span>
                        </div>
                    )}

                    {response && (
                        <div className="answer-pane-responsive animate-in fade-in slide-in-from-bottom-4 duration-500 custom-scrollbar">
                            {/* User's question — echoed back so the reader can see
                                what was asked while reading the answer. Absence of
                                this echo caused confusion on the 2026-07-12 psalmody
                                incident where the answer's off-topic quote sat
                                without any anchor to the original query. */}
                            {lastSearchedQuery && (
                                <div className="mb-3 pb-2 border-b border-[#E5E0D8]">
                                    <div className="text-[10px] uppercase tracking-wider text-[#81645A] font-ui mb-0.5 font-bold">
                                        You asked
                                    </div>
                                    <div className="text-base text-[#5D4037] font-serif italic leading-snug">
                                        {lastSearchedQuery}
                                    </div>
                                </div>
                            )}

                            {/* Answer Card */}
                            <div className="relative">
                                <div className="relative z-10">
                                    {/* Decorative quote sits inline with the status pill,
                                        not floating above — trims the gap above the answer. */}
                                    <div className="flex justify-between items-center mb-2">
                                        <span className="text-4xl leading-none text-[#E5E0D8] font-serif pointer-events-none select-none">“</span>
                                        {response.answer_unavailable || response.unsupported_query || (response.evidence?.length ?? 0) === 0 ? (
                                            // No passage was quoted: nothing came back, the reference is
                                            // not served, or the answer failed. Not a failed check.
                                            <span className="text-[10px] text-stone-600 bg-stone-50 px-2 py-1 rounded-full border border-stone-200 font-ui uppercase tracking-wider">
                                                No Passage Quoted
                                            </span>
                                        ) : response.verified ? (
                                            <span className="flex items-center text-[10px] text-green-800 bg-green-50/80 px-2 py-1 rounded-full border border-green-100 font-bold uppercase tracking-wider font-ui backdrop-blur-sm">
                                                ✓ Verified Source
                                            </span>
                                        ) : response.refused && (response.partial_match_sids?.length ?? 0) > 0 ? (
                                            // Refused-but-partial: model didn't quote anything but its
                                            // reasoning identified relevant SIDs. Different shade so users
                                            // know there's nuance below.
                                            <span className="text-[10px] text-amber-900 bg-amber-100 px-2 py-1 rounded-full border border-amber-300 font-ui uppercase tracking-wider">
                                                ⚠️ No Verbatim Quote — Partial Coverage
                                            </span>
                                        ) : (
                                            <span className="text-[10px] text-amber-800 bg-amber-50 px-2 py-1 rounded-full border border-amber-200 font-ui uppercase tracking-wider">
                                                ⚠️ Unverified
                                            </span>
                                        )}
                                    </div>
                                    <div className="prose prose-lg max-w-none text-[#2C241B] leading-relaxed font-serif">
                                        {(() => {
                                        // Footnote definitions for each stretch of prose come from the
                                        // passages cited right after it (answerFootnotes.ts), not from
                                        // one list merged over every passage (prod report B7).
                                        const citationIds = (p: string) => p
                                            .replace(/^\[+|\]+$/g, '')
                                            .split(',')
                                            .map(s => s.trim())
                                            .filter(Boolean)
                                            .flatMap(expandSentenceIdRange);
                                        return response.answer.split('\n').map((line, i) => {
                                            // Allow `-` inside the citation pattern so range citations like
                                            // `[MATTHEW_24_45_S02-S04]` are matched (then expanded below).
                                            // Allow lowercase letters because the model occasionally produces
                                            // non-canonical IDs (e.g. `[GENESIS_1_End_S00]`); matching them
                                            // here at least suppresses the raw bracket text from the UI even
                                            // when the ID won't resolve to a real chunk.
                                            const parts = line.split(/(\[[A-Za-z0-9_, -]+\])/g);
                                            return (
                                                <div key={i} className="mb-4">
                                                    {parts.map((part, partIdx) => {
                                                        if (part.match(/^\[[A-Za-z0-9_, -]+\]$/)) {
                                                            const rawContent = part.replace(/^\[+|\]+$/g, '');
                                                            const ids = rawContent
                                                                .split(',')
                                                                .map(s => s.trim())
                                                                .filter(Boolean)
                                                                .flatMap(expandSentenceIdRange);
                                                            const hasMatch = ids.some(id => response.evidence.find(ev =>
                                                                ev.sentence_data?.some(s => s.sentence_id === id)
                                                            ));

                                                            if (hasMatch) {
                                                                const unverifiedSet = new Set(response.unverified_sentence_ids || []);
                                                                return (
                                                                    <span key={partIdx} className="inline-flex flex-wrap gap-1 align-baseline mx-1">
                                                                        {ids.map((id, idIdx) => {
                                                                            const match = response.evidence.find(ev =>
                                                                                ev.sentence_data?.some(s => s.sentence_id === id)
                                                                            );

                                                                            if (match) {
                                                                                const isFocused = focusedSentenceId === id;
                                                                                const isUnverified = unverifiedSet.has(id);
                                                                                // Yellow + ⚠️ matches the "⚠️ Unverified" badge above,
                                                                                // so users can pinpoint WHICH citation failed verification
                                                                                // rather than only seeing a global pill at the top.
                                                                                const pillClass = isUnverified
                                                                                    ? (isFocused
                                                                                        ? 'bg-amber-100 text-amber-900 border border-amber-300 shadow-sm'
                                                                                        : 'bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100 hover:shadow-sm')
                                                                                    : (isFocused
                                                                                        ? 'bg-[#D7CCC8] text-[#2C241B] shadow-sm'
                                                                                        : 'bg-[#EDE0D4] text-[#5D4037] hover:bg-[#D7CCC8] hover:shadow-sm');
                                                                                return (
                                                                                    <button
                                                                                        key={`${partIdx}-${idIdx}`}
                                                                                        onClick={(e) => handleCitationClick(match, id, e)}
                                                                                        className={`font-bold cursor-pointer px-2 py-1 rounded-md text-[10px] transition-all font-ui tracking-wide no-underline ${pillClass}`}
                                                                                        title={isUnverified
                                                                                            ? `Unverified — Gill quote could not be confirmed against ${citationLabel(match.verse_ref, shownCitation(match, id).citation)}`
                                                                                            : `View Source: ${citationLabel(match.verse_ref, shownCitation(match, id).citation)}`
                                                                                        }
                                                                                    >
                                                                                        {isUnverified && <span className="mr-1" aria-hidden="true">⚠️</span>}
                                                                                        {citationLabel(match.verse_ref, match.citation)}
                                                                                    </button>
                                                                                );
                                                                            }
                                                                            return null;
                                                                        })}
                                                                    </span>
                                                                );
                                                            }
                                                            // A group that resolves to nothing is hidden when any item in it has an underscore:
                                                            // it is an id the model wrote, in any spelling (GENESIS_1_End_S00, MATTHEW_5_s02), and
                                                            // printing the rest would leave debris such as "[, in spirit]". Prose has no
                                                            // underscores, so other groups ("[in spirit]", "[sic]") are the answer's own words.
                                                            if (ids.some(id => id.includes('_'))) return null;
                                                        }
                                                        // Render prose via TextWithVerses (not raw ReactMarkdown)
                                                        // so `[^N]` footnote markers in quoted Gill text become
                                                        // superscript popups + click-to-scroll, matching the
                                                        // evidence pane. TextWithVerses also renders markdown
                                                        // (italics/bold) and Gill verse refs — a superset of what
                                                        // ReactMarkdown did here. Footnotes come from the
                                                        // passages cited right after this stretch of prose.
                                                        return (
                                                            <span key={partIdx}>
                                                                <TextWithVerses text={stripSentenceIds(part)} renderMarkdown={true}
                                                                    footnotes={footnotesForProse(citedAfter(parts, partIdx, citationIds), response.evidence || [])} />
                                                            </span>
                                                        );
                                                    })}
                                                </div>
                                            );
                                        });
                                        })()}
                                    </div>

                                    {/* A requested range with a verse Gill does not comment on; shown only when
                                        passages came back (the no-passage answer already says it). Same classes
                                        as the reasoning panel's small note below. */}
                                    {(response.evidence?.length ?? 0) > 0 && rangeGapNote(response.range_verses_without_commentary) !== null && (
                                        <p className="text-xs text-[#5D4037] leading-relaxed font-ui mt-2">
                                            {rangeGapNote(response.range_verses_without_commentary)}
                                        </p>
                                    )}

                                    {/*
                                     * Reasoning panel — shown when the bot refused to produce a
                                     * verbatim quote (refused=true) but its reasoning identified
                                     * Sentence IDs that exist in the retrieved context. The model's
                                     * own hedge often names exactly what it considered; surfacing
                                     * that text plus clickable pills turns an opaque refusal into
                                     * a starting point for the user.
                                     */}
                                    {response.refused && (response.partial_match_sids?.length ?? 0) > 0 && response.reasoning && (
                                        <div className="mt-4 p-4 bg-amber-50/40 border border-amber-200 rounded-lg">
                                            <div className="text-[10px] font-bold uppercase tracking-wider text-amber-900 font-ui mb-2">
                                                What the system reviewed
                                            </div>
                                            <p className="text-xs text-[#5D4037] leading-relaxed font-ui mb-3">
                                                No verbatim quote could be produced for your question.
                                                Below is the model's reasoning over the available
                                                extracts — the cited passages may still be worth your
                                                review.
                                            </p>
                                            <div className="text-sm text-[#3E2723] font-serif italic leading-relaxed">
                                                {response.reasoning.split(/(\[[A-Za-z0-9_]+_S\d+\])/g).map((part, idx) => {
                                                    const m = part.match(/^\[([A-Za-z0-9_]+_S\d+)\]$/);
                                                    if (m) {
                                                        const sid = m[1];
                                                        const isPartialMatch = response.partial_match_sids?.includes(sid);
                                                        const ev = response.evidence.find(e =>
                                                            e.sentence_data?.some(s => s.sentence_id === sid)
                                                        );
                                                        if (isPartialMatch && ev) {
                                                            return (
                                                                <button
                                                                    key={idx}
                                                                    onClick={(e) => handleCitationClick(ev, sid, e)}
                                                                    className="inline-flex items-center mx-1 font-bold cursor-pointer px-2 py-0.5 rounded-md text-[10px] not-italic bg-amber-100 text-amber-900 border border-amber-300 hover:bg-amber-200 hover:shadow-sm transition-all font-ui tracking-wide"
                                                                    title={`Open: ${citationLabel(ev.verse_ref, ev.citation)}`}
                                                                >
                                                                    <span className="mr-1" aria-hidden="true">⚠️</span>
                                                                    {citationLabel(ev.verse_ref, ev.citation)}
                                                                </button>
                                                            );
                                                        }
                                                        // SID not in retrieved context: no dead button, and a raw sentence ID is
                                                        // never shown to a visitor (Chris, 2026-12-20), so nothing is drawn.
                                                        return null;
                                                    }
                                                    // Prose may still hold IDs the split above does not catch (ranges, lists,
                                                    // lowercase forms, bare IDs).
                                                    return <span key={idx}>{stripSentenceIds(part)}</span>;
                                                })}
                                            </div>
                                        </div>
                                    )}

                                    <div className="mt-4 flex justify-end">
                                        <ResponseActions
                                            responseId={lastSearchedQuery}
                                            traceId={currentTraceId}
                                            onReport={() => handleReportOpen('answer')}
                                        />
                                    </div>
                                </div>
                            </div>
                        </div>
                    )}

                    {/* Active Context Snippet - responsive: mobile=fixed bottom pane, desktop=inline */}
                    {response && activeEvidence && (
                        <div className="evidence-pane-responsive">
                            <div className="evidence-pane-header">
                                <h3 className="text-xs font-bold uppercase text-[#81645A] tracking-widest font-ui flex items-center gap-2">
                                    <span className="w-1.5 h-1.5 bg-[#8D6E63] rounded-full"></span>
                                    Primary Source Evidence
                                    {shown?.citation && (
                                        <span className="text-[#866C63] font-normal normal-case tracking-normal ml-1 hidden sm:inline">
                                            {shown.citation}
                                        </span>
                                    )}
                                </h3>
                                {/* Mobile: View Scan Button */}
                                <button
                                    onClick={() => setShowMobileGallery(true)}
                                    className="md:hidden text-xs bg-white text-[#5D4037] border border-[#D7CCC8] px-3 py-1 rounded-full font-ui shadow-sm whitespace-nowrap"
                                >
                                    View Scan →
                                </button>
                            </div>
                            {/* Evidence content */}
                            <div id="evidence-scroll-container" className="evidence-pane-content text-sm text-[#3E2723] font-serif leading-relaxed relative custom-scrollbar group">
                                {/* Paper texture overlay hint */}
                                <div className="absolute inset-0 bg-[#FDFBF7] opacity-50 pointer-events-none mix-blend-multiply"></div>

                                <div className="relative z-10">
                                    {/* Highlighted Commentary Content */}
                                    <HighlightedContent
                                        content={activeEvidence.content}
                                        sentenceData={activeEvidence.sentence_data}
                                        citations={response.citations}
                                        lemma={activeEvidence.lemma}
                                        verseRef={activeEvidence.verse_ref}
                                        activeIds={activeIds}
                                        footnotes={activeEvidence.footnotes}
                                    />

                                    {/* Footnotes Display */}
                                    {(() => {
                                        if (!activeEvidence.footnotes || activeEvidence.footnotes.length === 0) return null;

                                        let textToSearch = activeEvidence.content || "";
                                        if (activeEvidence.sentence_data) {
                                            textToSearch += " " + activeEvidence.sentence_data.map((s: { text?: string }) => s.text || "").join(" ");
                                        }

                                        const matches = textToSearch.matchAll(/\[\^(\d+)\]/g);
                                        const activeIDs = new Set<string>();
                                        for (const m of matches) {
                                            activeIDs.add(m[1]);
                                        }

                                        if (activeIDs.size === 0) return null;

                                        return (
                                            <div className="mt-6 pt-4 border-t border-[#E5E0D8] text-xs">
                                                <h4 className="font-bold text-[#81645A] uppercase mb-2 font-ui tracking-wider text-[10px]">Original Footnotes</h4>
                                                <ul className="space-y-2 text-[#5D4037]/80">
                                                    {activeEvidence.footnotes.map((fn, idx) => {
                                                        const match = fn.match(/^\[(\d+)\]/);
                                                        if (!match) return null;

                                                        const id = match[1];
                                                        if (!activeIDs.has(id)) return null;

                                                        return (
                                                            <li id={`footnote-${id}`} key={idx} className="flex gap-2">
                                                                <span className="opacity-80 leading-relaxed font-serif text-xs">{fn}</span>
                                                            </li>
                                                        );
                                                    })}
                                                </ul>
                                            </div>
                                        );
                                    })()}
                                </div>
                            </div>
                        </div>
                    )}

                </div>

                {/* Floating Search Bar - with gradient fade backdrop */}
                <div ref={searchBarRef} className="absolute bottom-0 left-0 right-0 pointer-events-none z-20">
                    {/* Minimal gradient fade - just enough to blend search bar edge */}
                    <div className="h-4 md:h-6 bg-gradient-to-t from-[#FAF9F5] to-transparent pointer-events-none"></div>

                    <div className="bg-[#FAF9F5] pb-6 px-4 md:px-6">
                        <SearchBar onSearch={handleSearch} loading={loading} searchCount={searchCount} />

                        {/* Available Books - Discreet Bottom Label */}
                        <div className="text-center mt-3">
                            <span className="text-[10px] text-[#866C63] font-ui tracking-wide">
                                {availableBooks.length > 0 ? `Library Index: ${availableBooks.join(", ")}` : "Indexing Library..."}
                            </span>
                        </div>

                        {/* Mobile-only: Copyright, Privacy, Terms footer.  The bar around it lets taps through to
                            the answer behind (pointer-events-none), so the footer's buttons turn them back on, as the
                            search pill does; without it a tap on Privacy, Terms or Write to us did nothing on a phone.
                            Only the buttons: the rest of the strip still lets a drag through to the answer. */}
                        <div className="md:hidden mt-2 [&_button]:pointer-events-auto">
                            <Footer variant="main" onOpenPrivacy={() => setView('privacy')} onOpenTerms={() => setView('terms')} onReport={() => handleReportOpen()} />
                        </div>
                    </div>
                </div>
            </div>

            {/* Right Pane: Scan Verification */}
            <div className={`w-full md:w-1/2 bg-[#1A1410] relative border-l border-[#2C241B] flex flex-col
                ${showMobileGallery ? 'flex fixed inset-0 z-50 md:static md:flex' : 'hidden md:flex'}
            `}>

                {/* Mobile Back Button */}
                <button
                    onClick={closeLayer}
                    className="md:hidden absolute top-4 left-4 z-[60] bg-white text-[#2C241B] px-4 py-2 rounded-full border border-[#D7CCC8] font-ui text-sm flex items-center gap-2 shadow-md hover:bg-[#FDFBF7] transition-colors"
                >
                    ← Back to Chat
                </button>

                {/* Scan Area */}
                <div className="w-full flex-1 relative min-h-0 bg-[#1A1410] flex flex-col justify-center">
                    <ScanGallery
                        pages={galleryPages}
                        defaultImage={defaultImage}
                        originalDims={originalDims}
                        onVisiblePageChange={handleVisiblePageChange}
                        citedPage={shown ? shown.page : null}
                    />

                    {/* Minimalist Overlay Label (Splash Only) */}
                    {!activeEvidence && (
                        <div className="absolute top-6 right-6 pointer-events-none z-10 text-right">
                            <div className="text-[#E6D5B8] text-sm font-serif italic tracking-wider opacity-80">
                                Dr. John Gill
                            </div>
                            <div className="text-white font-ui font-bold text-lg tracking-widest uppercase opacity-90">
                                Exposition of the Bible
                            </div>
                        </div>
                    )}

                    {/* Active Page Overlay */}
                    {activeEvidence && (
                        <div className="absolute top-6 right-6 pointer-events-none z-10 text-right">
                            <div className="text-sm font-ui tracking-wide uppercase bg-[#1A1410]/80 px-3 py-1 rounded-full backdrop-blur-sm border border-[#8D6E63]/30 shadow-sm text-white/90">
                                {viewerBadgeLabel(
                                    activeEvidence.vol,
                                    captionTarget(shown ? shown.page : activeEvidence.page, highlightPages, visiblePage),
                                    response?.page_mappings)}
                            </div>
                        </div>
                    )}
                </div>

                <div className="absolute bottom-0 inset-x-0 z-50 flex flex-col">
                    {/* Gradient Fade Only Above Text */}
                    <div className="h-6 bg-gradient-to-t from-[#15100D] to-transparent pointer-events-none"></div>
                    {/* Gallery footer */}
                    <div className="bg-[#15100D] pt-2 pb-4">
                        {/* Mobile: Just powered by / text via */}
                        <div className="md:hidden">
                            <Footer variant="gallery" />
                        </div>
                        {/* Desktop: Full footer with copyright, privacy, terms, powered by, text via */}
                        <div className="hidden md:block">
                            <Footer variant="full" onOpenPrivacy={() => setView('privacy')} onOpenTerms={() => setView('terms')} onReport={() => handleReportOpen()} />
                        </div>
                    </div>
                </div>
            </div>

        </div>
    );
}

export default App;
