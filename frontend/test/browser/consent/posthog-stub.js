// Stand-in for posthog-js/react: tracking stays off, nothing is sent.
const ph = { has_opted_in_capturing: () => false, opt_in_capturing() {}, opt_out_capturing() {}, identify() {}, reset() {} };
export const usePostHog = () => ph;
