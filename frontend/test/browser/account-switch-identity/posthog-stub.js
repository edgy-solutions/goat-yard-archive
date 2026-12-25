// Stand-in for posthog-js/react: nothing is sent.  It records every call in window.__ph, each with its argument:
// 'identify:<id>', 'reset', 'opt_in', 'opt_out'.  get_distinct_id() returns the current id: identify(id) sets it, and
// reset() sets it to 'anon-<n>'.  The starting id is anon-0, or what window.__phStart(id) set before the app mounted
// (the test sets window.__phStartId before the page's scripts run, which calls the same function).
let optedIn = false, anon = 0, distinct = 'anon-0';
const rec = (name) => { (window.__ph = window.__ph || []).push(name); };
window.__phStart = (id) => { distinct = id; };
window.__phId = () => distinct;
if (window.__phStartId) window.__phStart(window.__phStartId);
const ph = {
    has_opted_in_capturing: () => optedIn,
    opt_in_capturing() { optedIn = true; rec('opt_in'); },
    opt_out_capturing() { optedIn = false; rec('opt_out'); },
    identify(id, ...rest) { distinct = id; rec('identify:' + id); (window.__identifyArgs = window.__identifyArgs || []).push(1 + rest.length); },
    reset() { distinct = 'anon-' + (++anon); rec('reset'); },
    get_distinct_id: () => distinct,
    capture() {},   // App sends events; none leave the page, and none are recorded (the test reads only the identity calls)
};
export const usePostHog = () => ph;
