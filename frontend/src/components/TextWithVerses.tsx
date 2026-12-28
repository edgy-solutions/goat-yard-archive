import React from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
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

// Portal-based Smart Tooltip to avoid all clipping.
// The box is placed from its real size, measured before it is painted (and again when its text arrives), not from a
// guessed 320 x 150: it is never wider than the screen less a margin each side, it goes above the reference when it
// fits there and below when it fits there, it is kept on screen, and its arrow stays inside it.
const TIP_GAP = 10;        // between the reference and the box
const TIP_PAD = 16;        // between the box and the screen's edge
const TIP_ARROW_INSET = 10; // the arrow's centre stays this far inside the box's ends
type TipPos = { top: number; left: number; arrow: number; place: 'top' | 'bottom' };
const SimpleTooltip: React.FC<{ content: string; children: React.ReactNode }> = ({ content, children }) => {
    const [isVisible, setIsVisible] = React.useState(false);
    const [anchor, setAnchor] = React.useState<DOMRect | null>(null);
    const [pos, setPos] = React.useState<TipPos | null>(null);
    const triggerRef = React.useRef<HTMLSpanElement>(null);
    const boxRef = React.useRef<HTMLDivElement>(null);
    const tooltipId = React.useId();

    const handleMouseEnter = () => {
        if (triggerRef.current) {
            setAnchor(triggerRef.current.getBoundingClientRect());
            setPos(null);
            setIsVisible(true);
        }
    };

    React.useLayoutEffect(() => {
        const el = boxRef.current;
        if (!isVisible || !anchor || !el) return;
        // Measure at the left edge, where the box takes its natural width, then put it back for React.
        const prevLeft = el.style.left;
        el.style.left = '0px';
        const w = el.offsetWidth, h = el.offsetHeight;
        el.style.left = prevLeft;
        const vw = document.documentElement.clientWidth, vh = window.innerHeight;
        const roomAbove = anchor.top - TIP_GAP - TIP_PAD, roomBelow = vh - anchor.bottom - TIP_GAP - TIP_PAD;
        const place: 'top' | 'bottom' = h <= roomAbove || (h > roomBelow && roomAbove >= roomBelow) ? 'top' : 'bottom';
        let top = place === 'top' ? anchor.top - TIP_GAP - h : anchor.bottom + TIP_GAP;
        top = Math.min(Math.max(top, TIP_PAD), Math.max(TIP_PAD, vh - h - TIP_PAD));
        const cx = anchor.left + anchor.width / 2;
        const left = Math.min(Math.max(cx - w / 2, TIP_PAD), Math.max(TIP_PAD, vw - w - TIP_PAD));
        const arrow = Math.min(Math.max(cx - left, TIP_ARROW_INSET), w - TIP_ARROW_INSET);
        setPos({ top, left, arrow, place });
    }, [isVisible, anchor, content]);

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
                    ref={boxRef}
                    className="fixed z-[99999] px-3 py-2 bg-gray-900 text-white text-xs rounded shadow-2xl pointer-events-none transition-opacity duration-200"
                    style={{
                        top: pos ? pos.top : 0,
                        left: pos ? pos.left : 0,
                        minWidth: `min(200px, calc(100vw - ${2 * TIP_PAD}px))`,
                        maxWidth: `min(320px, calc(100vw - ${2 * TIP_PAD}px))`,
                        visibility: pos ? 'visible' : 'hidden'
                    }}
                >
                    {content}
                    {/* Arrow */}
                    <div
                        className={`absolute w-3 h-3 bg-gray-900 rotate-45 transform -translate-x-1/2 ${pos?.place === 'bottom' ? '-top-1.5' : '-bottom-1.5'}`}
                        style={{ left: pos ? pos.arrow : 0 }}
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

// 2. Footnote Regex: Matches `[^1]`, `[^12]` and a letter mark `[^a]`.
// A label is digits, or ONE letter of the printer's 24 (a-z without j and v). FOOTNOTE_LABEL is the same
// fragment for the other patterns below; the literal here is kept as a literal because a test reads it.
const FOOTNOTE_LABEL = '(?:\\d+|[a-ik-uw-z])';
const FOOTNOTE_REF_REGEX = /\[\^(?:\d+|[a-ik-uw-z])\]/g;
// A digit label above zero that is a safe integer, or one allowed letter.
const isFootnoteLabel = (s: string): boolean =>
    /^[a-ik-uw-z]$/.test(s) || (/^[0-9]+$/.test(s) && Number.isSafeInteger(Number(s)) && Number(s) > 0);

// With markdown on, references and footnote marks are turned into links to these in-page addresses and the whole
// text is read by the markdown reader once, so bold or slanted words around a reference keep their pair of stars
// together.  (Cutting the text at each reference first left "**" in one piece and its closing "**" in another, and
// the visitor saw the stars.)  The `a` renderer below turns the links back into the verse and footnote popups.
const VERSE_HREF = '#gill-verse:';
const FOOTNOTE_HREF = '#gill-footnote:';

// A footnote mark: a superscript number that shows the footnote on hover and scrolls to it on click.
const FootnoteRef: React.FC<{ label: string; footnotes: string[] }> = ({ label, footnotes }) => {
    // Get footnote content by matching prefix "[ID]"
    const fnContent = footnotes.find(f => f.startsWith(`[${label}]`)) || "Footnote content not found.";

    const scrollToFootnote = (e: React.MouseEvent) => {
        e.stopPropagation();
        const el = document.getElementById(`footnote-${label}`);
        if (el) {
            el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            // Optional: Flash highlight
            el.classList.add('bg-yellow-100');
            setTimeout(() => el.classList.remove('bg-yellow-100'), 2000);
        }
    };

    return (
        <span className="cursor-pointer align-super text-[10px] text-[#81645A] font-bold hover:text-[#5D4037]" onClick={scrollToFootnote}>
            <SimpleTooltip content={fnContent}>
                <span className="underline decoration-dotted decoration-[#D7CCC8]">[{label}]</span>
            </SimpleTooltip>
        </span>
    );
};

// The renderers live outside the component, so each render hands ReactMarkdown the same component types: built
// inline they would be new types every time, and every verse popup would be remounted (and its verse fetched again)
// on each redraw of the answer.  The footnotes reach the footnote marks through this context.
const FootnotesContext = React.createContext<string[]>([]);
const MarkdownFootnote: React.FC<{ label: string }> = ({ label }) => (
    <FootnoteRef label={label} footnotes={React.useContext(FootnotesContext)} />
);
const ENTITY_BANG = '&#33;';
const ENTITY_SLASH = '&#92;';
// Inside a code span or block Markdown makes no link, so the link written for a reference or footnote mark would
// show as its raw text: read it back and show the same reference or footnote mark as outside code, and write back
// the "!" or backslash that was turned into an entity just before it.  The written address is URL-encoded, so it
// holds no "[": stopping there keeps a long run of unclosed links from being re-read from every start.
const CODE_LINK = new RegExp(
    `(${ENTITY_BANG}|${ENTITY_SLASH})?(?:\\[([^\\]\\[]+)\\]\\(${VERSE_HREF}([^)\\s\\[]*)\\)|\\[\\\\\\[(${FOOTNOTE_LABEL})\\\\\\]\\]\\(${FOOTNOTE_HREF}(${FOOTNOTE_LABEL})\\))`, 'g');
const restoreInCode = (text: string): React.ReactNode[] => {
    const out: React.ReactNode[] = [];
    let last = 0;
    for (const m of text.matchAll(CODE_LINK)) {
        let node: React.ReactNode = null;
        if (m[3] !== undefined) {
            let reference = '';
            try { reference = decodeURIComponent(m[3]).trim(); } catch { reference = ''; }
            if (reference) node = <VerseHover reference={reference}>{m[2]}</VerseHover>;
        } else if (m[4] !== undefined && m[4] === m[5] && isFootnoteLabel(m[4])) {
            node = <MarkdownFootnote label={m[4]} />;
        }
        if (node === null) continue;
        const escaped = m[1] === ENTITY_BANG ? '!' : m[1] === ENTITY_SLASH ? '\\' : '';
        out.push(text.slice(last, m.index) + escaped);
        out.push(<React.Fragment key={out.length}>{node}</React.Fragment>);
        last = (m.index ?? 0) + m[0].length;
    }
    out.push(text.slice(last));
    return out;
};
const MARKDOWN_COMPONENTS: Components = {
    code: ({ node, children, ...props }) => (
        <code {...props}>{typeof children === 'string' ? restoreInCode(children) : children}</code>
    ),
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
            const label = href.slice(FOOTNOTE_HREF.length);
            if (isFootnoteLabel(label)) return <MarkdownFootnote label={label} />;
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
        // Each reference and footnote mark becomes a link.  Two characters just before a link would change how
        // Markdown reads it, so they are written as entities (the `code` renderer writes them back):
        //  - a `!` makes `![..](..)` an image, so "end!Matt. v. 3" lost its "!" and showed a broken image, unless an
        //    odd number of backslashes already escapes the `!`;
        //  - a lone backslash (an odd number of them) would escape the `[`, so the link showed as raw markup.
        let marked = '';
        let last = 0;
        for (const m of trimmed.matchAll(COMBINED_REGEX)) {
            const match = m[0];
            // The reference pattern can take in the space before it: keep that space outside the link's words,
            // and keep the reference exactly as matched for the verse lookup, as before.
            const lead = match.match(/^\s*/)?.[0] || '';
            const start = m.index ?? 0;
            // Only the text since the previous link is read back, from its end: testing the whole answer so far
            // with a regex anchored at $ re-read it at every reference.  The previous link ends in ")", so no run
            // of backslashes reaches back past it.  A space before the reference ends the text with a space, so
            // nothing is written as an entity then.
            let gap = trimmed.slice(last, start);
            last = start + match.length;
            if (!lead) {
                const bang = gap.endsWith('!');
                let slashes = 0;
                for (let i = gap.length - (bang ? 2 : 1); i >= 0 && gap[i] === '\\'; i--) slashes++;
                if (bang && slashes % 2 === 0) gap = gap.slice(0, -1) + ENTITY_BANG;
                else if (!bang && slashes % 2 === 1) gap = gap.slice(0, -1) + ENTITY_SLASH;
            }
            marked += gap + lead;
            const fn = match.match(new RegExp(`^\\[\\^(${FOOTNOTE_LABEL})\\]$`));
            marked += fn
                ? `[\\[${fn[1]}\\]](${FOOTNOTE_HREF}${fn[1]})`
                : `[${match.slice(lead.length)}](${VERSE_HREF}${encodeURIComponent(match)})`;
        }
        marked += trimmed.slice(last);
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
                const fnMatch = part.match(new RegExp(`^\\[\\^(${FOOTNOTE_LABEL})\\]$`));
                if (fnMatch) {
                    return <FootnoteRef key={index} label={fnMatch[1]} footnotes={footnotes} />;
                }

                // 3. Plain Text
                return <span key={index}>{part}</span>;
            })}
        </>
    );
};
