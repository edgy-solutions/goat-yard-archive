// Stand-in for posthog-js/react: nothing is sent.  It only records whether tracking was switched on, so the test
// can see the component's "consent recorded" path run.
let optedIn = false;
const ph = {
    has_opted_in_capturing: () => optedIn,
    opt_in_capturing() { optedIn = true; window.__optIns = (window.__optIns || 0) + 1; },
    opt_out_capturing() { optedIn = false; },
    identify() { window.__identified = (window.__identified || 0) + 1; },
    reset() {},
};
export const usePostHog = () => ph;
