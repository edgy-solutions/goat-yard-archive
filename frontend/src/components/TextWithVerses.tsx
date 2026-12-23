import React from 'react';
import ReactMarkdown from 'react-markdown';
import { useQuery } from '@tanstack/react-query';

// 1. The Regex for Gill's Style
// Matches: "Rom. i. 4", "Matt. 3:16", "Genesis 1:1"
// REQUIRES: Book + Chapter + Verse (complete reference only)
// Fix: Replaced generic `[A-Z][a-z]+` with specific book list to avoid matching "Persic v", "God i"
// Fix2: Made verse number REQUIRED to avoid matching incomplete refs like "Gen. x". Fix3: "Kings" (Gill's spelling; "Kgs" never matched it)
const BOOKS = "Gen|Genesis|Exod|Exodus|Lev|Levit|Leviticus|Num|Numb|Numbers|Deut|Deuteronomy|Josh|Joshua|Judg|Judges|Ruth|Sam|Samuel|Kgs|Kings|Chr|Chron|Chronicles|Ezra|Neh|Nehem|Nehemiah|Est|Esth|Esther|Job|Ps|Psa|Psal|Psalm|Psalms|Prov|Proverbs|Eccl|Eccles|Ecclesiastes|Cant|Isa|Isaiah|Jer|Jeremiah|Lam|Lamentations|Ezek|Ezekiel|Dan|Daniel|Hos|Hosea|Joel|Amos|Obad|Obadiah|Jon|Jonah|Mic|Micah|Nah|Nahum|Hab|Habakkuk|Zeph|Zephaniah|Hag|Hagg|Haggai|Zech|Zechariah|Mal|Malachi|Matt|Matth|Matthew|Mark|Luke|John|Acts|Rom|Romans|Cor|Corinthians|Gal|Galatians|Eph|Ephesians|Phil|Philippians|Col|Colossians|Thess|Thessalonians|Tim|Timothy|Tit|Titus|Phm|Philem|Philemon|Heb|Hebrews|Jas|James|Pet|Peter|Jude|Rev|Revelation";
// Pattern: [optional 1-3] Book (one exact spelling above, not a prefix: "Habbechira", "Galba" are not books)[. or ,] chapter. verse[,verse,verse...] (verse is REQUIRED)
// Include all Roman numeral letters: i, v, x, l, c, d, m
// Support verse lists like "14,15" or "14, 15"; a lone 1-3 that starts the next reference is that reference's ("v. 3, 2 Cor. iv. 6")
// Support comma after book: "1 John, iii. 8"
const GILL_REF_REGEX = new RegExp(`[1-3]?\\s?(?:${BOOKS})(?![a-z])[.,]?[\\s\\xa0]+[ivxlcdmIVXLCDM0-9]+[.:]\\s*[0-9]+(?:[,\\s]*(?![1-3]\\s?(?:${BOOKS})(?![a-z])[.,]?[\\s\\xa0]+[ivxlcdmIVXLCDM0-9]+[.:])[0-9]+)*\\.?`, 'g');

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
            <span
                ref={triggerRef}
                className="inline cursor-help border-b border-dotted border-gray-400"
                onMouseEnter={handleMouseEnter}
                onMouseLeave={() => setIsVisible(false)}
            >
                {children}
            </span>
            {isVisible && createPortal(
                <div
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
    const { data, isLoading } = useQuery({
        queryKey: ['verse', reference],
        queryFn: async () => {
            const res = await fetch(`/api/verse/${encodeURIComponent(reference)}`);
            if (!res.ok) throw new Error("Not found");
            return res.json();
        },
        enabled: true, // Eager load for now to test, or we can make it lazy on hover? 
        // React Query caches aggressively so eager is fine for visible text.
        retry: false
    });

    const tooltipContent = isLoading ? "Loading..." : (data?.text || "Verse text not found");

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

    const parts = text.split(COMBINED_REGEX).filter(part => part !== undefined && part !== '');

    // A reference or a footnote mark as its element; null for plain text.
    const renderToken = (part: string, index: number): React.ReactNode => {
                // 1. Is it a Verse Ref?
                if (part.match(new RegExp(`^${GILL_REF_REGEX.source}$`))) {
                    return (
                        <VerseHover key={index} reference={part}>{part}</VerseHover>
                    );
                }

                // 2. Is it a Footnote Ref? `[^N]`
                const fnMatch = part.match(/^\[\^(\d+)\]$/);
                if (fnMatch) {
                    const fnIndex = parseInt(fnMatch[1], 10);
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
                        <span key={index} className="cursor-pointer align-super text-[10px] text-[#8D6E63] font-bold hover:text-[#5D4037]" onClick={scrollToFootnote}>
                            <SimpleTooltip content={fnContent}>
                                <span className="underline decoration-dotted decoration-[#D7CCC8]">[{fnIndex}]</span>
                            </SimpleTooltip>
                        </span>
                    );
                }

                return null;
    };

    // 3. Markdown: ONE ReactMarkdown over the whole text, so an italic run that holds a reference or a footnote
    // mark keeps its pair of `*` (F16; one ReactMarkdown per plain part cut the pair and showed bare asterisks).
    // Each reference and footnote mark goes in as a placeholder link `[ref](#twv-token-N)`; the `a` renderer
    // puts the element back. Markdown never reads the reference text itself, as before.
    if (renderMarkdown) {
        const isToken = (part: string) =>
            new RegExp(`^${GILL_REF_REGEX.source}$`).test(part) || /^\[\^\d+\]$/.test(part);
        // The placeholder's mark is one the text does not hold, so text such as `[x](#twv-token-0)` stays a link.
        let mark = 'twv-token-';
        while (text.includes(mark)) mark = 'x' + mark;
        const tokens: string[] = [];
        const rewritten: string[] = []; // per placeholder: the character written as an entity just before it, or ''
        let source = '';
        for (const part of parts) {
            if (!isToken(part)) {
                source += part;
                continue;
            }
            // A reference can begin with one space (" Matt. v. 3"): that space stays in the Markdown text, so
            // "- Matt. v. 3" is still a list item and "word *Matt. v. 3*" still pairs its `*`.
            const lead = part.match(/^\s*/)?.[0] || '';
            source += lead;
            // A `!` just before the placeholder would make it an image (`![ref](...)`): write that `!` as `&#33;`,
            // unless an odd number of backslashes already escapes it. A lone backslash just before it would escape
            // its `[`: write that backslash as `&#92;`.
            let before = '';
            const bang = source.match(/(\\*)!$/);
            const slashes = source.match(/\\+$/);
            if (bang && bang[1].length % 2 === 0) {
                source = source.slice(0, -1) + '&#33;';
                before = '!';
            } else if (slashes && slashes[0].length % 2 === 1) {
                source = source.slice(0, -1) + '&#92;';
                before = '\\';
            }
            rewritten.push(before);
            tokens.push(part.slice(lead.length));
            source += `[ref](#${mark}${tokens.length - 1})`;
        }
        // Inside a code span or block Markdown makes no link, so the placeholder would show as text: put the
        // reference element back there too (and the character this code wrote as an entity just before it).
        const restoreInCode = (s: string): React.ReactNode[] => {
            const out: React.ReactNode[] = [];
            let last = 0;
            for (const m of s.matchAll(new RegExp(`(&#33;|&#92;)?\\[ref\\]\\(#${mark}(\\d+)\\)`, 'g'))) {
                const part = tokens[Number(m[2])];
                if (part === undefined) continue;
                const ours = m[1] !== undefined && rewritten[Number(m[2])] === (m[1] === '&#33;' ? '!' : '\\');
                out.push(s.slice(last, m.index) + (ours ? rewritten[Number(m[2])] : (m[1] ?? '')));
                out.push(<React.Fragment key={out.length}>{renderToken(part, out.length)}</React.Fragment>);
                last = (m.index ?? 0) + m[0].length;
            }
            out.push(s.slice(last));
            return out;
        };

        // Preserve leading/trailing whitespace that ReactMarkdown might strip
        const leadingSpace = source.match(/^(\s+)/)?.[1] || '';
        const trailingSpace = source.match(/(\s+)$/)?.[1] || '';
        const trimmedSource = source.trim();

        if (!trimmedSource) {
            // Text is empty or only whitespace, render it directly
            return source ? <span>{source}</span> : null;
        }

        return (
            <span>
                {leadingSpace}
                <ReactMarkdown
                    components={{
                        p: ({ node, ...props }) => <span {...props} />,
                        a: ({ node, href, children, ...props }) => {
                            const token = href?.match(new RegExp(`^#${mark}(\\d+)$`));
                            const part = token ? tokens[Number(token[1])] : undefined;
                            if (part !== undefined) return <>{renderToken(part, 0)}</>;
                            return <a href={href} {...props}>{children}</a>;
                        },
                        code: ({ node, children, ...props }) => (
                            <code {...props}>{typeof children === 'string' ? restoreInCode(children) : children}</code>
                        )
                    }}
                >
                    {trimmedSource}
                </ReactMarkdown>
                {trailingSpace}
            </span>
        );
    }

    return (
        <>
            {parts.map((part, index) => {
                return renderToken(part, index) ?? <span key={index}>{part}</span>;
            })}
        </>
    );
};
