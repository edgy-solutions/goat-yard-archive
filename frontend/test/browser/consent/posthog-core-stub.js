// Stand-in for posthog-js itself, which src/posthogStart.ts imports: init records that PostHog was started and
// does nothing else, so nothing is sent and nothing is stored.  The component's calls go to posthog-stub.js.
export default {
    init() { window.__phInits = (window.__phInits || 0) + 1; },
};
