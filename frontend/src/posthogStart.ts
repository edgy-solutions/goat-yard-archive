import posthog from 'posthog-js'

// PostHog is not started at page load. The site makes no contact with PostHog, and keeps no PostHog ID in the
// browser, until AnalyticsManager sees a signed-in visitor who has accepted the terms and calls startPostHog().
const POSTHOG_KEY = window.__RUNTIME_CONFIG__?.VITE_POSTHOG_KEY || import.meta.env.VITE_POSTHOG_KEY
const POSTHOG_HOST = window.__RUNTIME_CONFIG__?.VITE_POSTHOG_HOST || import.meta.env.VITE_POSTHOG_HOST || 'https://us.i.posthog.com'

let started = false

export function isPostHogStarted(): boolean {
    return started
}

// Idempotent. Does nothing when no key is configured.
export function startPostHog(): void {
    if (started || !POSTHOG_KEY) return
    started = true
    posthog.init(POSTHOG_KEY, {
        api_host: POSTHOG_HOST,
        opt_out_capturing_by_default: true, // Strict Privacy: Defauts to OFF
        person_profiles: 'identified_only',
        // What a visitor types is hidden in session replays (Chris, ruling 16b1a0111da5adfe). Set here, in the
        // client: posthog-js lets the client's maskAllInputs win over the project setting in PostHog.
        session_recording: {
            maskAllInputs: true
        },
        // posthog-js keeps a visitor's opt-in in the browser between visits. A visit must not be recorded on
        // that alone: whoever opens the page may have signed out elsewhere, or Clerk may never load. So every
        // visit starts opted out, and AnalyticsManager opts in again only once Clerk says this visitor is
        // signed in and has accepted the terms. `loaded` runs before the first pageview and before any queued
        // event is sent.
        // An identity left from an earlier sign-in (distinct_id, and the email in person_properties) is cleared
        // here too: posthog-js sends /flags right after `loaded`, and its body carries the stored identity.
        // reset(true) also replaces $device_id: plain reset() keeps the device id the earlier sign-in used.
        // A signed-in visitor is identified again by AnalyticsManager on every visit.
        loaded: (ph) => {
            if (ph.has_opted_in_capturing()) ph.opt_out_capturing()
            if (ph.get_property('$user_state') === 'identified') ph.reset(true)
        }
    })
}
