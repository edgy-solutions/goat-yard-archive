// Stand-in for posthog-js/react: nothing is sent.  It only records whether tracking was switched on, so the test
// can see the component's "consent recorded" path run.
let optedIn = false;
const ph = {
    has_opted_in_capturing: () => optedIn,
    // An opt-in before posthog-js init ran (posthog-core-stub.js) is counted apart, so a test can tell
    // "switched on after PostHog started" from "switched on with PostHog never started".
    opt_in_capturing() {
        optedIn = true; window.__optIns = (window.__optIns || 0) + 1;
        if (!window.__phInits) window.__optInsBeforeInit = (window.__optInsBeforeInit || 0) + 1;
    },
    opt_out_capturing() { optedIn = false; },
    identify() { window.__identified = (window.__identified || 0) + 1; },
    reset() {},
};
export const usePostHog = () => ph;
