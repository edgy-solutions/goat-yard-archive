import React from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import { useQuery } from '@tanstack/react-query';

// 1. The Regex for Gill's Style
// Matches: "Rom. i. 4", "Matt. 3:16", "Genesis 1:1"
// REQUIRES: Book + Chapter + Verse (complete reference only)
// Fix: Replaced generic `[A-Z][a-z]+` with specific book list to avoid matching "Persic v", "God i"
// Fix2: Made verse number REQUIRED to avoid matching incomplete refs like "Gen. x"
const BOOKS = "Gen|Exod|Lev|Num|Numb|Deut|Josh|Judg|Ruth|Sam|Kgs|Chr|Ezra|Neh|Est|Job|Ps|Psal|Prov|Eccl|Cant|Isa|Jer|Lam|Ezek|Dan|Hos|Joel|Amos|Obad|Jon|Mic|Nah|Hab|Zeph|Hag|Zech|Mal|Matt|Mark|Luke|John|Acts|Rom|Cor|Gal|Eph|Phil|Col|Thess|Tim|Tit|Phm|Heb|Jas|Pet|Jude|Rev";
// Pattern: [optional 1-3] Book[suffix][. or ,] chapter. verse[,verse,verse...] (verse is REQUIRED)
// Include all Roman numeral letters: i, v, x, l, c, d, m
// Support verse lists like "14,15" or "14, 15"
// Support comma after book: "1 John, iii. 8"
const GILL_REF_REGEX = new RegExp(`[1-3]?\\s?(?:${BOOKS})[a-z]*[.,]?[\\s\\xa0]+[ivxlcdmIVXLCDM0-9]+[.:]\\s*[0-9]+(?:[,\\s]*[0-9]+)*\\.?`, 'g');

interface VerseHoverProps {
    reference: string;
    children: React.ReactNode;
}

import { createPortal } from 'react-dom';

// Portal-based Smart Tooltip to avoid all clipping
const SimpleTooltip: React.FC<{ content: string; children: React.ReactNode }> = ({ content, children }) => {
    const [isVisible, setIsVisible] = React.useState(false);
    const [coords, setCoords] = React.useState({ top: 0, left: 0 });
    const [arrowLeft, setArrowLeft] = React.useState(0);
    const [placement, setPlacement] = React.useState<'top' | 'bottom'>('top');
    const triggerRef = React.useRef<HTMLDivElement>(null);
    const tooltipId = React.useId();

    const handleMouseEnter = () => {
        if (triggerRef.current) {
            const rect = triggerRef.current.getBoundingClientRect();
            const TOOLTIP_WIDTH = 320; // Estimated max width
            const TOOLTIP_HEIGHT = 150; // Estimated max height (conservative)
            const GAP = 10;
            const SCREEN_PADDING = 16;

            // 1. Calculate Top/Bottom Placement
            let top = rect.top - gap_adjustment(rect.height) - GAP; // Default: Above
            let place: 'top' | 'bottom' = 'top';

            // Flip to bottom if not enough space on top
            if (rect.top < TOOLTIP_HEIGHT) {
                top = rect.bottom + GAP;
                place = 'bottom';
            }

            // 2. Calculate Left/Right (Clamping)
            let left = rect.left + (rect.width / 2) - (TOOLTIP_WIDTH / 2);

            // Clamp to screen edges
            if (left < SCREEN_PADDING) {
                left = SCREEN_PADDING;
            } else if (left + TOOLTIP_WIDTH > window.innerWidth - SCREEN_PADDING) {
                left = window.innerWidth - TOOLTIP_WIDTH - SCREEN_PADDING;
            }

            // 3. Arrow Position (Relative to tooltip box)
            // Arrow should point to center of trigger
            // arrowX_page = rect.left + rect.width/2
            // arrowX_local = arrowX_page - tooltipLeft
            const arrowL = (rect.left + rect.width / 2) - left;

            setCoords({ top, left });
            setArrowLeft(arrowL);
            setPlacement(place);
            setIsVisible(true);
        }
    };

    const gap_adjustment = (_h: number) => 0; // Placeholder if needed

    return (
        <>
            {/* Keyboard visitors reach the reference with Tab and see the same tooltip; Escape hides it, leaving focus. */}
            <span
                ref={triggerRef}
                tabIndex={0}
                aria-describedby={isVisible ? tooltipId : undefined}
                className="inline cursor-help border-b border-dotted border-gray-400"
                onMouseEnter={handleMouseEnter}
                onMouseLeave={() => setIsVisible(false)}
                onFocus={handleMouseEnter}
                onBlur={() => setIsVisible(false)}
                onKeyDown={(e) => { if (e.key === 'Escape' && isVisible) { e.preventDefault(); e.stopPropagation(); setIsVisible(false); } }}
            >
                {children}
            </span>
            {isVisible && createPortal(
                <div
                    id={tooltipId}
                    role="tooltip"
                    className="fixed z-[99999] px-3 py-2 bg-gray-900 text-white text-xs rounded shadow-2xl min-w-[200px] max-w-[320px] pointer-events-none transition-opacity duration-200"
                    style={{
                        top: coords.top,
                        left: coords.left,
                        transform: placement === 'top' ? 'translateY(-100%)' : 'translateY(0)'
                    }}
                >
                    {content}
                    {/* Arrow */}
                    <div
                        className={`absolute w-3 h-3 bg-gray-900 rotate-45 transform -translate-x-1/2 ${placement === 'top' ? '-bottom-1.5' : '-top-1.5'}`}
                        style={{ left: arrowLeft }}
                    />
                </div>,
                document.body
            )}
        </>
    );
};

// 2. The Hover Component
const VerseHover: React.FC<VerseHoverProps> = ({ reference, children }) => {
    // Fetch verse text on hover (or pre-fetch)
    const { data, isLoading, isError } = useQuery({
        queryKey: ['verse', reference],
        queryFn: async () => {
            const res = await fetch(`/api/verse/${encodeURIComponent(reference)}`);
            if (res.status === 404) return { text: null }; // the verse genuinely does not exist
            if (!res.ok) throw new Error("Could not load verse");
            return res.json();
        },
        enabled: true, // Eager load for now to test, or we can make it lazy on hover? 
        // React Query caches aggressively so eager is fine for visible text.
        retry: false
    });

    const tooltipContent = isLoading ? "Loading..." : (isError && !data?.text) ? "Could not load this verse. Try again later." : (data?.text || "Verse text not found");

    return (
        <SimpleTooltip content={tooltipContent}>
            <span
                className="text-amber-700 underline decoration-dotted cursor-help decoration-amber-400/50 hover:text-amber-900 hover:decoration-amber-600 transition-colors"
            >
                {children}
            </span>
        </SimpleTooltip>
    );
};

// 2. Footnote Regex: Matches `[^1]`, `[^12]`.
const FOOTNOTE_REF_REGEX = /\[\^\d+\]/g;

// With markdown on, references and footnote marks are turned into links to these in-page addresses and the whole
// text is read by the markdown reader once, so bold or slanted words around a reference keep their pair of stars
// together.  (Cutting the text at each reference first left "**" in one piece and its closing "**" in another, and
// the visitor saw the stars.)  The `a` renderer below turns the links back into the verse and footnote popups.
const VERSE_HREF = '#gill-verse:';
const FOOTNOTE_HREF = '#gill-footnote:';

// A footnote mark: a superscript number that shows the footnote on hover and scrolls to it on click.
const FootnoteRef: React.FC<{ fnIndex: number; footnotes: string[] }> = ({ fnIndex, footnotes }) => {
    // Get footnote content by matching prefix "[ID]"
    const fnContent = footnotes.find(f => f.startsWith(`[${fnIndex}]`)) || "Footnote content not found.";

    const scrollToFootnote = (e: React.MouseEvent) => {
        e.stopPropagation();
        const el = document.getElementById(`footnote-${fnIndex}`);
        if (el) {
            el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            // Optional: Flash highlight
            el.classList.add('bg-yellow-100');
            setTimeout(() => el.classList.remove('bg-yellow-100'), 2000);
        }
    };

    return (
        <span className="cursor-pointer align-super text-[10px] text-[#8D6E63] font-bold hover:text-[#5D4037]" onClick={scrollToFootnote}>
            <SimpleTooltip content={fnContent}>
                <span className="underline decoration-dotted decoration-[#D7CCC8]">[{fnIndex}]</span>
            </SimpleTooltip>
        </span>
    );
};

// The renderers live outside the component, so each render hands ReactMarkdown the same component types: built
// inline they would be new types every time, and every verse popup would be remounted (and its verse fetched again)
// on each redraw of the answer.  The footnotes reach the footnote marks through this context.
const FootnotesContext = React.createContext<string[]>([]);
const MarkdownFootnote: React.FC<{ fnIndex: number }> = ({ fnIndex }) => (
    <FootnoteRef fnIndex={fnIndex} footnotes={React.useContext(FootnotesContext)} />
);
const MARKDOWN_COMPONENTS: Components = {
    p: ({ node, ...props }) => <span {...props} />,
    a: ({ node, href, children, ...props }) => {
        // A link that only looks like ours (text that happens to contain one) is shown as its plain words,
        // never as an error that would blank the answer, and never as a link that goes nowhere.
        if (href?.startsWith(VERSE_HREF)) {
            let reference = '';
            try { reference = decodeURIComponent(href.slice(VERSE_HREF.length)).trim(); } catch { reference = ''; }
            if (reference) return <VerseHover reference={reference}>{children}</VerseHover>;
            return <span>{children}</span>;
        }
        if (href?.startsWith(FOOTNOTE_HREF)) {
            const digits = href.slice(FOOTNOTE_HREF.length);
            const fnIndex = /^[0-9]+$/.test(digits) ? Number(digits) : NaN;
            if (Number.isSafeInteger(fnIndex) && fnIndex > 0) return <MarkdownFootnote fnIndex={fnIndex} />;
            return <span>{children}</span>;
        }
        return <a href={href} {...props}>{children}</a>;
    },
};

interface TextWithVersesProps {
    text: string;
    renderMarkdown?: boolean;
    footnotes?: string[];
}

export const TextWithVerses: React.FC<TextWithVersesProps> = ({ text, renderMarkdown = false, footnotes = [] }) => {
    // Debug Footnotes
    // console.log("TextWithVerses Render:", { textLen: text.length, footnotesCount: footnotes.length, footnotes });

    // Determine which parts are Gill verses or Footnote Refs
    // We can use a combined splitting logic or iterative split.
    // Let's do iterative: Split by Verses first, then process text chunks for Footnotes?
    // Or just one massive regex split if we combine them?
    // Combining regexes is cleaner if they don't overlap. They shouldn't.

    // Combined Regex: (GILL_REF) | (FOOTNOTE_REF)
    // IMPORTANT: Capture groups determine the split output.
    const COMBINED_REGEX = new RegExp(`(${GILL_REF_REGEX.source})|(${FOOTNOTE_REF_REGEX.source})`, 'g');

    if (renderMarkdown) {
        // Preserve leading/trailing whitespace that ReactMarkdown might strip
        const leadingSpace = text.match(/^(\s+)/)?.[1] || '';
        const trailingSpace = text.match(/(\s+)$/)?.[1] || '';
        const trimmed = text.trim();
        if (!trimmed) return <span>{text}</span>;
        const marked = trimmed.replace(COMBINED_REGEX, (match) => {
            const fn = match.match(/^\[\^(\d+)\]$/);
            if (fn) return `[\\[${fn[1]}\\]](${FOOTNOTE_HREF}${fn[1]})`;
            // The reference pattern can take in the space before it: keep that space outside the link's words,
            // and keep the reference exactly as matched for the verse lookup, as before.
            const lead = match.match(/^\s*/)?.[0] || '';
            return `${lead}[${match.slice(lead.length)}](${VERSE_HREF}${encodeURIComponent(match)})`;
        });
        return (
            <span>
                {leadingSpace}
                <FootnotesContext.Provider value={footnotes}>
                    <ReactMarkdown components={MARKDOWN_COMPONENTS}>{marked}</ReactMarkdown>
                </FootnotesContext.Provider>
                {trailingSpace}
            </span>
        );
    }

    const parts = text.split(COMBINED_REGEX).filter(part => part !== undefined && part !== '');

    return (
        <>
            {parts.map((part, index) => {
                // 1. Is it a Verse Ref?
                if (part.match(new RegExp(`^${GILL_REF_REGEX.source}$`))) {
                    return (
                        <VerseHover key={index} reference={part}>{part}</VerseHover>
                    );
                }

                // 2. Is it a Footnote Ref? `[^N]`
                const fnMatch = part.match(/^\[\^(\d+)\]$/);
                if (fnMatch) {
                    return <FootnoteRef key={index} fnIndex={parseInt(fnMatch[1], 10)} footnotes={footnotes} />;
                }

                // 3. Plain Text
                return <span key={index}>{part}</span>;
            })}
        </>
    );
};
