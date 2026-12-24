import React, { useEffect, useRef, useState } from 'react';

// Use local interface or import from shared types
interface Rect { x: number; y: number; w: number; h: number; }

export interface GalleryPage {
    vol: number;
    page: number;
    url: string;
    boxes: Rect[];
}

interface ScanGalleryProps {
    pages: GalleryPage[];
    originalDims: { w: number; h: number } | null;
    defaultImage?: string; // Fallback if no pages
    onVisiblePageChange?: (page: number) => void;
}

const ScanPage: React.FC<{ page: GalleryPage; originalDims: { w: number; h: number } | null; shouldFocus?: boolean; onLoaded?: () => void }> = ({ page, originalDims, shouldFocus, onLoaded }) => {
    const imgRef = useRef<HTMLImageElement>(null);
    const canvasRef = useRef<HTMLCanvasElement>(null);
    const scrollAnchorRef = useRef<HTMLDivElement>(null);
    const [loaded, setLoaded] = useState(false);
    const [failed, setFailed] = useState(false);
    // The gallery keys pages by page number, so another volume's page with the same number reuses this
    // component: a new picture starts fresh, with neither the old one's "not available" note nor its highlight
    // boxes.  Reset while rendering, not in an effect, so a load or error event for the new picture can never
    // arrive before the reset and be undone by it.
    const [shownUrl, setShownUrl] = useState(page.url);
    if (shownUrl !== page.url) {
        setShownUrl(page.url);
        setFailed(false);
        setLoaded(false);
    }

    // A scan that cannot be fetched (missing, or past the end of the volume) is settled, not pending:
    // the gallery must not wait on it before scrolling to the highlights on the pages that did load.
    const handleError = () => {
        setFailed(true);
        setLoaded(false);
        if (onLoaded) onLoaded();
    };

    // Trigger onLoaded when image loads
    const handleLoad = () => {
        setLoaded(true);
        if (onLoaded) onLoaded();
    };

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

        // Box positions are in the pixels of the page picture as extracted.  Those pictures are 5400 high in every
        // volume, but their width differs by volume (3360, 3424 or 3584) and, in volume 4, by page.  The picture
        // served keeps that shape, so the width in box pixels follows from its own: a fixed width per volume put
        // the boxes off the words on every volume whose pages are not that width.
        const sourceH = (originalDims ? originalDims.h : img.naturalHeight) || 3800;
        const sourceW = (img.naturalWidth && img.naturalHeight)
            ? img.naturalWidth * sourceH / img.naturalHeight
            : ((originalDims ? originalDims.w : 0) || 2500);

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
                Page {page.page}
            </div>

            {/* Invisible Scroll Target Anchor */}
            <div ref={scrollAnchorRef} className="absolute left-0 w-1 h-1 pointer-events-none" style={{ top: 0 }} />

            {failed ? (
                <div role="note" className="w-full min-h-[12rem] flex items-center justify-center rounded-sm bg-[#2C241B] border border-amber-200/30 text-amber-100/80 font-serif text-sm text-center p-6">
                    Scan of page {page.page} is not available.
                </div>
            ) : (
                <img
                    ref={imgRef}
                    src={page.url}
                    alt={`Page ${page.page}`}
                    className="w-full h-auto block rounded-sm bg-white"
                    onLoad={handleLoad}
                    onError={handleError}
                />
            )}
            {/* No highlight canvas over a scan that failed: nothing is under it to highlight. */}
            {!failed && (
                // A new scan gets a new, empty canvas, so the old scan's boxes have no pixels to show.
                <canvas
                    key={page.url}
                    ref={canvasRef}
                    className={`absolute top-0 left-0 pointer-events-none z-10 transition-opacity duration-300 ${loaded ? 'opacity-100' : 'opacity-0'}`}
                />
            )}
        </div>
    );
};


const ScanGallery: React.FC<ScanGalleryProps> = ({ pages, originalDims, defaultImage, onVisiblePageChange }) => {
    const containerRef = useRef<HTMLDivElement>(null);
    // Keyed by the scan's URL, not its page number: another volume's page with the same number is a different scan.
    const [imagesLoaded, setImagesLoaded] = useState<Record<string, boolean>>({});

    // Track image loading state to trigger scroll calculation only when ready
    const handleImageLoad = (url: string) => {
        setImagesLoaded(prev => ({ ...prev, [url]: true }));
    };

    // Track current visible page to prevent flip-flopping
    const currentVisiblePageRef = useRef<number | null>(null);
    // Track visibility ratios of all pages (persists across callbacks)
    const visibilityMapRef = useRef<Map<number, number>>(new Map());

    // Track Visible Page on Scroll with hysteresis to prevent flip-flop
    useEffect(() => {
        if (!onVisiblePageChange || pages.length === 0) return;

        // Reset visibility tracking when pages change
        visibilityMapRef.current.clear();
        currentVisiblePageRef.current = null;

        const observer = new IntersectionObserver(
            (entries) => {
                // Update the persistent visibility map with changed entries
                entries.forEach(entry => {
                    const pageId = entry.target.id;
                    const pageNum = parseInt(pageId.replace('gallery-page-', ''), 10);
                    if (!isNaN(pageNum)) {
                        if (entry.isIntersecting) {
                            visibilityMapRef.current.set(pageNum, entry.intersectionRatio);
                        } else {
                            visibilityMapRef.current.delete(pageNum);
                        }
                    }
                });

                // Find the page with the highest visibility from ALL visible pages
                let maxRatio = 0;
                let bestPage: number | null = null;

                visibilityMapRef.current.forEach((ratio, pageNum) => {
                    if (ratio > maxRatio) {
                        maxRatio = ratio;
                        bestPage = pageNum;
                    }
                });

                if (bestPage !== null) {
                    const currentPage = currentVisiblePageRef.current;

                    // Hysteresis: Only change page if:
                    // 1. There's no current page, or
                    // 2. The current page is no longer visible at all, or
                    // 3. The new page has at least 25% more visibility than current
                    const currentRatio = currentPage !== null ? (visibilityMapRef.current.get(currentPage) || 0) : 0;
                    const shouldSwitch = currentPage === null ||
                        currentRatio === 0 ||
                        (maxRatio - currentRatio > 0.25);

                    if (shouldSwitch && bestPage !== currentPage) {
                        currentVisiblePageRef.current = bestPage;
                        onVisiblePageChange(bestPage);
                    }
                }
            },
            {
                root: containerRef.current,
                threshold: [0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]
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

    // True while the scroll container has a real height (on a phone the panel is hidden until "View Scan")
    const [containerVisible, setContainerVisible] = useState(false);
    useEffect(() => {
        const el = containerRef.current;
        if (!el) return;
        const update = () => setContainerVisible(el.clientHeight > 0);
        update();
        const ro = new ResizeObserver(update);
        ro.observe(el);
        return () => ro.disconnect();
    }, []);

    // Auto-scroll logic: Global Centering
    useEffect(() => {
        // If we've already scrolled for this evidence set, don't do it again.
        // This effectively stops the "fighting back" behavior on manual scroll.
        if (hasScrolledRef.current) return;

        // Hidden panel measures as zeros: wait until it is shown (this effect re-runs then).
        if (!containerVisible) return;

        // Wait for all relevant images to load? Or just the ones with highlights?
        // Let's assume we need layout to be stable.
        const pagesWithHighlights = pages.filter(p => p.boxes.length > 0);
        if (pagesWithHighlights.length === 0) return;

        // Check if relevant pages are loaded
        const allRelevantLoaded = pagesWithHighlights.every(p => imagesLoaded[p.url]);
        if (!allRelevantLoaded) return;

        // Delay slightly for layout paint
        const timeout = setTimeout(() => {
            if (!containerRef.current) return;

            // 1. Calculate Global Bounds
            let globalMinY = Infinity;
            let globalMaxY = -Infinity;
            let validMeasurements = false;

            pagesWithHighlights.forEach(p => {
                const element = document.getElementById(`gallery-page-${p.page}`);
                if (!element) return;

                // Get the image element inside to calculate scale
                const img = element.querySelector('img');
                if (!img) return;

                if (img.clientHeight === 0) return; // not laid out yet: do not measure zeros

                const pageTop = element.offsetTop;
                const sourceH = (originalDims ? originalDims.h : 3800); // fallback
                const scaleY = img.clientHeight / sourceH;

                p.boxes.forEach(box => {
                    const boxTop = pageTop + (box.y * scaleY);
                    const boxBottom = pageTop + ((box.y + box.h) * scaleY);

                    if (boxTop < globalMinY) globalMinY = boxTop;
                    if (boxBottom > globalMaxY) globalMaxY = boxBottom;
                    validMeasurements = true;
                });
            });

            if (!validMeasurements) return;

            // 2. Determine Scroll Target
            const contentHeight = globalMaxY - globalMinY;
            const viewportHeight = containerRef.current.clientHeight;
            const contentCenter = globalMinY + (contentHeight / 2);

            let targetScroll = 0;

            if (contentHeight > (viewportHeight * 0.9)) {
                // If content is taller than viewport (or close to it), align top
                // Add a little padding (e.g. 20px)
                targetScroll = Math.max(0, globalMinY - 20);
            } else {
                // Center the content block in the viewport
                targetScroll = Math.max(0, contentCenter - (viewportHeight / 2));
            }

            containerRef.current.scrollTo({ top: targetScroll, behavior: 'smooth' });

            // Mark as done so we don't fight the user
            hasScrolledRef.current = true;

        }, 100);

        return () => clearTimeout(timeout);
    }, [pages, imagesLoaded, originalDims, containerVisible]);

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
                                    onLoaded={() => handleImageLoad(page.url)}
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
