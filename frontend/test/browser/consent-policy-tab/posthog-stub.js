// Stand-in for posthog-js/react: nothing is sent.  It records every opt_in/opt_out/reset/identify call in window.__ph.
let optedIn = false;
const rec = (name) => { (window.__ph = window.__ph || []).push(name); };
const ph = {
    has_opted_in_capturing: () => optedIn,
    get_distinct_id: () => "anon-0", // a PostHog anonymous id: the N34 check reads it on every signed-in render
    opt_in_capturing() { optedIn = true; rec('opt_in'); },
    opt_out_capturing() { optedIn = false; rec('opt_out'); },
    identify() { rec('identify'); },
    reset() { rec('reset'); },
    capture() {},   // App sends events; none leave the page, and none are recorded (the test reads only the consent calls)
};
export const usePostHog = () => ph;
