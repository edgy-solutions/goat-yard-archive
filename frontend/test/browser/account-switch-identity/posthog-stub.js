// Stand-in for posthog-js/react: nothing is sent.  It records every call in window.__ph, each with its argument:
// 'identify:<id>', 'reset', 'opt_in', 'opt_out'.  get_distinct_id() returns the current id: identify(id) sets it, and
// reset() sets it to 'anon-<n>'.  The starting id is anon-0, or what window.__phStart(id) set before the app mounted
// (the test sets window.__phStartId before the page's scripts run, which calls the same function).
// Two behaviours of posthog-js 1.311.0 that the fix relies on are copied here:
//   - reset() clears the opt-in too (posthog-core.js reset() calls consent.reset(), consent.js removes the stored
//     choice), and main.tsx sets opt_out_capturing_by_default, so after a reset the visitor is opted out;
//   - the opt-in is kept across page loads (it is stored), so a page can load already opted in under an old id:
//     window.__phStartOptedIn = true sets that before the app mounts.
// identify() while opted out still sets the id in real posthog-js, but its $identify event is a capture and is dropped;
// the stub records that call as 'identify-while-opted-out:<id>', so a check that expects 'identify:<id>' fails on it.
let optedIn = window.__phStartOptedIn === true, anon = 0, distinct = 'anon-0';
const rec = (name) => { (window.__ph = window.__ph || []).push(name); };
window.__phStart = (id) => { distinct = id; };
window.__phId = () => distinct;
window.__phOptedIn = () => optedIn;
if (window.__phStartId) window.__phStart(window.__phStartId);
const ph = {
    has_opted_in_capturing: () => optedIn,
    opt_in_capturing() { optedIn = true; rec('opt_in'); },
    opt_out_capturing() { optedIn = false; rec('opt_out'); },
    identify(id, ...rest) { distinct = id; rec((optedIn ? 'identify:' : 'identify-while-opted-out:') + id); (window.__identifyArgs = window.__identifyArgs || []).push(1 + rest.length); },
    reset() { distinct = 'anon-' + (++anon); optedIn = false; rec('reset'); },
    get_distinct_id: () => distinct,
    capture() {},   // App sends events; none leave the page, and none are recorded (the test reads only the identity calls)
};
export const usePostHog = () => ph;
