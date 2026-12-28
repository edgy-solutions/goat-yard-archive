import { useEffect, useRef } from 'react';

// Keyboard focus for an overlay that covers the page (About, Contact, Privacy, Terms, the feedback form).
// While it is open: focus moves into it, Tab and Shift+Tab go round inside it and never reach the page behind, and when
// it closes focus goes back to whatever had it before (the button that opened it), if that is still on the page.
// Overlays can stack (the feedback form opens over Contact); only the top one handles Tab.

const FOCUSABLE = 'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

const stack: object[] = [];

function focusables(box: HTMLElement): HTMLElement[] {
    return Array.from(box.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((e) => e.getClientRects().length > 0);
}

/**
 * Give the returned ref to the overlay's box, which should also carry tabIndex={-1}.  `open` is whether the overlay is
 * shown.  When `contentKey` changes while it is open (one page replaced by another in the same box), focus moves to the
 * box again unless it is already inside.
 */
export function useDialogFocus<T extends HTMLElement>(open: boolean, contentKey?: unknown) {
    const ref = useRef<T>(null);

    useEffect(() => {
        if (!open) return;
        const box = ref.current;
        if (!box) return;
        const token = {};
        stack.push(token);
        const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        // Focus moves in from the effect below, which runs right after this one (the opener is read first).

        const onKey = (e: KeyboardEvent) => {
            if (e.key !== 'Tab' || stack[stack.length - 1] !== token) return;
            const items = focusables(box);
            const active = document.activeElement;
            if (items.length === 0) { e.preventDefault(); box.focus(); return; }
            const first = items[0], last = items[items.length - 1];
            const at = active instanceof HTMLElement ? items.indexOf(active) : -1;
            // Focus not on one of the box's controls (on the page behind after a click on the backdrop, on the box
            // itself, or on a control just disabled, such as Send while a report is sending) goes to the first one, or
            // the last with Shift.
            if (at < 0) {
                e.preventDefault(); (e.shiftKey ? last : first).focus();
            } else if (e.shiftKey && at === 0) {
                e.preventDefault(); last.focus();
            } else if (!e.shiftKey && at === items.length - 1) {
                e.preventDefault(); first.focus();
            }
        };
        document.addEventListener('keydown', onKey, true);

        return () => {
            document.removeEventListener('keydown', onKey, true);
            const i = stack.indexOf(token);
            if (i >= 0) stack.splice(i, 1);
            if (opener && opener.isConnected) opener.focus();
        };
    }, [open]);

    useEffect(() => {
        const box = ref.current;
        if (!open || !box) return;
        const active = document.activeElement;
        if (!(active instanceof Node) || !box.contains(active)) box.focus();
    }, [open, contentKey]);

    return ref;
}
