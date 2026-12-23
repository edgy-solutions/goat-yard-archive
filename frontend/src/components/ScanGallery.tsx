import React, { useEffect, useRef, useState } from 'react';

import {
    chooseScrollTop,
    pagesBlockingScroll,
    pickMostVisible,
    type VisibleEntry,
} from '../viewerFocus';

// Use local interface or import from shared types
interface Rect { x: number; y: number; w: number; h: number; }

export interface GalleryPage {
    vol: number;
    // The scan FILE page. It resolves the PNG url, the scroll-anchor element
    // id and the images-loaded map, and it is NOT shown to a reader: file 106
    // of volume 1 is printed page 18 (D-009).
    page: number;
    url: string;
    boxes: Rect[];
    // What to show a reader for this leaf: "Page 18", or the name of the state
    // for a leaf with no printed number ("Front matter"). Computed once in
    // App.tsx from the mapping the server sent, so this component holds no
    // page arithmetic and no offsets.
    printedLabel: string;
}

interface ScanGalleryProps {
    pages: GalleryPage[];
    originalDims: { w: number; h: number } | null;
    defaultImage?: string; // Fallback if no pages
    onVisiblePageChange?: (page: number) => void;
    // The scan FILE page the citation claims, or null when nothing is
    // cited. The viewer opens on THIS leaf. Required, and nullable,
    // rather than optional with a default: the only available default
    // was the first leaf in the list, which is the leaf BEFORE the
    // citation -- D-008's witnessed failure exactly.
    citedPage: number | null;
}

const ScanPage: React.FC<{ page: GalleryPage; originalDims: { w: number; h: number } | null; shouldFocus?: boolean; onLoaded?: () => void }> = ({ page, originalDims, shouldFocus, onLoaded }) => {
    const imgRef = useRef<HTMLImageElement>(null);
    const canvasRef = useRef<HTMLCanvasElement>(null);
    const scrollAnchorRef = useRef<HTMLDivElement>(null);
    const [loaded, setLoaded] = useState(false);
    const [failed, setFailed] = useState(false);

    // Trigger onLoaded when image loads
    const handleLoad = () => {
        setLoaded(true);
        setFailed(false);
        if (onLoaded) onLoaded();
    };

    // A new address for the same page gets a fresh try: show the image again.
    useEffect(() => {
        setFailed(false);
    }, [page.url]);

    // Draw Function wrapped in useCallback for reuse
    const draw = React.useCallback(() => {
        if (!loaded || !imgRef.current || !canvasRef.current) return;

        const canvas = canvasRef.current;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;

        const img = imgRef.current;

        // If dimensions are zero (hidden), abort
        if (img.clientWidth === 0 || img.clientHeight === 0) return;

        canvas.width = img.clientWidth;
        canvas.height = img.clientHeight;

        // If no highlight boxes, clear and return
        if (!page.boxes || page.boxes.length === 0) {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            return;
        }

        const sourceW = (originalDims ? originalDims.w : img.naturalWidth) || 2500;
        const sourceH = (originalDims ? originalDims.h : img.naturalHeight) || 3800;

        const scaleX = img.clientWidth / sourceW;
        const scaleY = img.clientHeight / sourceH;

        ctx.clearRect(0, 0, canvas.width, canvas.height);

        page.boxes.forEach(box => {
            const x = box.x * scaleX;
            const y = box.y * scaleY;
            const w = box.w * scaleX;
            const h = box.h * scaleY;

            // Semi-transparent yellow fill
            ctx.fillStyle = 'rgba(255, 255, 0, 0.3)';
            ctx.fillRect(x, y, w, h);

            // Solid border
            ctx.strokeStyle = '#F59E0B';
            ctx.lineWidth = 2;
            ctx.strokeRect(x, y, w, h);
        });
    }, [page, originalDims, loaded]);

    // Initial Draw & Effect Dependencies
    useEffect(() => {
        draw();
    }, [draw, shouldFocus]);

    // Resize Observer to handle display:none -> block transitions (mobile gallery toggle)
    useEffect(() => {
        if (!imgRef.current) return;

        const resizeObserver = new ResizeObserver(() => {
            // Force redraw when size changes (e.g. becoming visible)
            draw();
        });

        resizeObserver.observe(imgRef.current);
        return () => resizeObserver.disconnect();
    }, [draw]);

    return (
        <div className="relative w-full mb-8 shadow-lg">
            {/* Page Number Label */}
            <div className="absolute -top-6 left-0 text-amber-200/50 text-xs font-serif">
                {page.printedLabel}
            </div>

            {/* Invisible Scroll Target Anchor */}
            <div ref={scrollAnchorRef} className="absolute left-0 w-1 h-1 pointer-events-none" style={{ top: 0 }} />

            <img
                ref={imgRef}
                src={page.url}
                alt={page.printedLabel}
                className={`w-full h-auto rounded-sm bg-white ${failed ? 'hidden' : 'block'}`}
                onLoad={handleLoad}
                onError={() => { setFailed(true); if (onLoaded) onLoaded(); }}
            />
            {failed && (
                // Page-shaped (the scans are 5400 high, 3360 to 3584 wide): the
                // wrapper is shrink-to-fit, so the note needs a width of its own.
                <div role="note" className="w-[36rem] max-w-full aspect-[3424/5400] flex items-center justify-center rounded-sm bg-black/20 text-amber-200/70 text-sm font-serif">
                    This page scan could not be loaded.
                </div>
            )}
            <canvas
                ref={canvasRef}
                className={`absolute top-0 left-0 pointer-events-none z-10 transition-opacity duration-300 ${loaded ? 'opacity-100' : 'opacity-0'}`}
            />
        </div>
    );
};


const ScanGallery: React.FC<ScanGalleryProps> = ({ pages, originalDims, defaultImage, onVisiblePageChange, citedPage }) => {
    const containerRef = useRef<HTMLDivElement>(null);
    const [imagesLoaded, setImagesLoaded] = useState<Record<number, boolean>>({});

    // Track image loading state to trigger scroll calculation only when ready
    const handleImageLoad = (pageNum: number) => {
        setImagesLoaded(prev => ({ ...prev, [pageNum]: true }));
    };

    // Track current visible page to prevent flip-flopping
    const currentVisiblePageRef = useRef<number | null>(null);
    // Intersection HEIGHT in px per page, NOT intersectionRatio. The ratio is
    // the visible fraction of the ELEMENT, and a rendered leaf is taller than
    // the viewport, so it cannot exceed viewportHeight / pageHeight -- often
    // under 0.5. Comparing those fractions against a 0.25 threshold compared
    // two different quantities. The decision now lives in viewerFocus.ts and
    // is made in shares of the VIEWPORT. D-008.
    const visibleHeightRef = useRef<Map<number, number>>(new Map());

    // Track Visible Page on Scroll with hysteresis to prevent flip-flop
    useEffect(() => {
        if (!onVisiblePageChange || pages.length === 0) return;

        // Reset visibility tracking when pages change
        visibleHeightRef.current.clear();
        currentVisiblePageRef.current = null;

        const observer = new IntersectionObserver(
            (entries) => {
                // Record the measurement; make no decision here.
                entries.forEach(entry => {
                    const pageId = entry.target.id;
                    const pageNum = parseInt(pageId.replace('gallery-page-', ''), 10);
                    if (isNaN(pageNum)) return;
                    if (entry.isIntersecting) {
                        visibleHeightRef.current.set(pageNum, entry.intersectionRect.height);
                    } else {
                        visibleHeightRef.current.delete(pageNum);
                    }
                });

                const observed: VisibleEntry[] = [];
                visibleHeightRef.current.forEach((intersectionHeight, page) => {
                    observed.push({ page, intersectionHeight });
                });

                const viewportHeight = containerRef.current ? containerRef.current.clientHeight : 0;
                const decision = pickMostVisible(
                    observed, viewportHeight, currentVisiblePageRef.current);
                if (decision.switched && decision.page !== null) {
                    currentVisiblePageRef.current = decision.page;
                    onVisiblePageChange(decision.page);
                }
            },
            {
                root: containerRef.current,
                // Steps of 5% of the ELEMENT. This list only controls how
                // often the callback fires, not what it decides -- but a leaf
                // taller than the viewport can never reach a high
                // element-fraction, so the old coarse list left long stretches
                // of scroll unreported.
                threshold: Array.from({ length: 21 }, (_, i) => i / 20)
            }
        );

        pages.forEach(page => {
            const el = document.getElementById(`gallery-page-${page.page}`);
            if (el) observer.observe(el);
        });

        return () => observer.disconnect();
    }, [pages, onVisiblePageChange]);

    // Track if we have performed the initial auto-scroll for this set of pages
    const hasScrolledRef = useRef(false);

    // Reset scroll tracking when pages change
    useEffect(() => {
        hasScrolledRef.current = false;
    }, [pages]);

    // Auto-scroll: open on the CITED leaf. D-008.
    //
    // This effect now only MEASURES and then applies what viewerFocus.ts
    // decides. The old version decided inside the closure, which is why the
    // two defects it carried could not be tested:
    //
    //   - it returned when no leaf carried a rectangle, leaving the container
    //     at scrollTop 0 -- the leaf BEFORE the citation, since the gallery
    //     renders one either side of it. A citation with no coordinates is
    //     still a citation.
    //   - it centred the highlight with no floor, so a box near the top of
    //     the cited leaf put a quarter of the previous leaf on screen.
    useEffect(() => {
        // If we've already scrolled for this evidence set, don't do it again.
        // This effectively stops the "fighting back" behavior on manual scroll.
        if (hasScrolledRef.current) return;
        if (citedPage === null || pages.length === 0) return;

        // "Not ready yet" and "nothing to scroll to" were the same `return`
        // before, which is how the first defect stayed invisible. They are now
        // separate answers, and this one names the leaves it waits on.
        const blocking = pagesBlockingScroll(
            pages.map(p => ({ page: p.page, hasBoxes: p.boxes.length > 0 })),
            citedPage, imagesLoaded);
        if (blocking.length > 0) return;

        // Delay slightly for layout paint
        const timeout = setTimeout(() => {
            const container = containerRef.current;
            if (!container) return;

            const citedEl = document.getElementById(`gallery-page-${citedPage}`);
            const citedPageTop = citedEl ? citedEl.offsetTop : null;

            // Union of every highlight rectangle, in container coordinates.
            let minY = Infinity;
            let maxY = -Infinity;
            pages.forEach(p => {
                if (p.boxes.length === 0) return;
                const element = document.getElementById(`gallery-page-${p.page}`);
                if (!element) return;

                // Get the image element inside to calculate scale
                const img = element.querySelector('img');
                // A scan that failed (hidden, height 0) draws no box, so it
                // adds nothing to the span the scroll centres on.
                if (!img || img.clientHeight === 0) return;

                const pageTop = element.offsetTop;
                // The image's own height, as the page's canvas uses; every
                // scan measured is 5400 high, so that is the fallback.
                const sourceH = (originalDims ? originalDims.h : img.naturalHeight) || 5400;
                const scaleY = img.clientHeight / sourceH;

                p.boxes.forEach(box => {
                    minY = Math.min(minY, pageTop + (box.y * scaleY));
                    maxY = Math.max(maxY, pageTop + ((box.y + box.h) * scaleY));
                });
            });
            const highlight = maxY > minY ? { top: minY, bottom: maxY } : null;

            const decision = chooseScrollTop({
                citedPageTop,
                highlight,
                viewportHeight: container.clientHeight,
                scrollHeight: container.scrollHeight,
            });

            // The cited leaf is not in the list the gallery was given. There
            // is no position that would be the citation, so hold -- and do not
            // mark the scroll done, so a corrected list still gets one.
            if (decision.basis === 'cited-page-absent') return;

            container.scrollTo({ top: decision.top, behavior: 'smooth' });

            // Mark as done so we don't fight the user
            hasScrolledRef.current = true;

        }, 100);

        return () => clearTimeout(timeout);
    }, [pages, imagesLoaded, originalDims, citedPage]);

    // Unified Render
    return (
        <div className="relative w-full h-full bg-[#1A1410] overflow-hidden">
            {/* 1. Persistent Background Layer */}
            {defaultImage && (
                <div className="absolute inset-0 z-0">
                    <img
                        src={defaultImage}
                        alt="Background"
                        className={`w-full h-full object-cover transition-all duration-700 ${pages.length > 0 ? 'opacity-50' : 'opacity-100'}`}
                    />
                    {/* Dark Overlay only when pages are present to improve readability */}
                    <div className={`absolute inset-0 bg-[#1A1410] mix-blend-multiply transition-opacity duration-700 ${pages.length > 0 ? 'opacity-60' : 'opacity-0'}`}></div>
                </div>
            )}

            {/* 2. Scrollable Content Layer */}
            <div className="relative z-10 w-full h-full overflow-y-auto p-4 custom-scrollbar" ref={containerRef}>
                <div className="w-full mx-auto space-y-12 pb-32 pt-4">
                    {pages.map((page) => (
                        <div id={`gallery-page-${page.page}`} key={page.page} className="flex justify-center relative">
                            <div className="max-w-full">
                                <ScanPage
                                    page={page}
                                    originalDims={originalDims}
                                    shouldFocus={false}
                                    onLoaded={() => handleImageLoad(page.page)}
                                />
                            </div>
                        </div>
                    ))}
                </div>
            </div>
        </div>
    );
};

export default ScanGallery;
