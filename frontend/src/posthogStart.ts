import posthog from 'posthog-js'

// PostHog is not started at page load. The site makes no contact with PostHog, and keeps no PostHog ID in the
// browser, until AnalyticsManager sees a signed-in visitor who has accepted the terms and calls startPostHog().
const POSTHOG_KEY = window.__RUNTIME_CONFIG__?.VITE_POSTHOG_KEY || import.meta.env.VITE_POSTHOG_KEY
const POSTHOG_HOST = window.__RUNTIME_CONFIG__?.VITE_POSTHOG_HOST || import.meta.env.VITE_POSTHOG_HOST || 'https://us.i.posthog.com'

let started = false

export function isPostHogStarted(): boolean {
    return started
}

// Storage an earlier build left behind: it started PostHog at page load, so a browser that visited then holds
// ph_<token>_posthog, ph_<token>_primary_window_exists, __ph_opt_in_out_<token> and maybe cookies. The Privacy page
// says the site "keeps no PostHog ID in your browser" while you are not signed in; for those browsers that is
// untrue until this runs. It touches only storage and never calls posthog. Does nothing once started.
const PH_PREFIXES = ['ph_', '__ph_opt_in_out_']
const isPhName = (n: string) => PH_PREFIXES.some((p) => n.startsWith(p))

export function clearPostHogStorage(): void {
    if (started) return
    for (const getStore of [() => window.localStorage, () => window.sessionStorage]) {
        try {
            const store = getStore()
            const names: string[] = []
            for (let i = 0; i < store.length; i++) {
                const k = store.key(i)
                if (k !== null && isPhName(k)) names.push(k)
            }
            for (const k of names) store.removeItem(k)
        } catch {
            // storage may be blocked
        }
    }
    try {
        const host = location.hostname
        const isIp = /^[0-9.]+$/.test(host) || host.includes(':')
        const labels = host.split('.')
        const domains: (string | null)[] = [null]
        if (!isIp) {
            // posthog-js tries domain=.<suffix> for every suffix, the full host included (an apex such as
            // example.com gets domain=.example.com). So for a.example.com: .a.example.com, .example.com.
            for (let i = 0; i <= labels.length - 2; i++) domains.push('.' + labels.slice(i).join('.'))
        }
        const names = document.cookie
            .split(';')
            .map((c) => c.split('=')[0].trim())
            .filter((n) => n && isPhName(n))
        for (const n of names) {
            for (const d of domains) {
                document.cookie = `${n}=; path=/; max-age=0` + (d ? `; domain=${d}` : '')
            }
        }
    } catch {
        // cookies may be blocked
    }
}

// Idempotent. Does nothing when no key is configured.
export function startPostHog(): void {
    if (started || !POSTHOG_KEY) return
    started = true
    posthog.init(POSTHOG_KEY, {
        api_host: POSTHOG_HOST,
        opt_out_capturing_by_default: true, // Strict Privacy: Defauts to OFF
        // While opted out, posthog-js keeps nothing in the browser and removes what it kept (posthog-js 1.311:
        // opt_out_capturing() re-checks persistence and calls remove()). So a sign-out later in the same page
        // load clears the PostHog ID, as the Privacy page says. Only the opt-out flag itself stays.
        opt_out_persistence_by_default: true,
        person_profiles: 'identified_only',
        // What a visitor types is hidden in session replays (Chris, ruling 16b1a0111da5adfe). Set here, in the
        // client: posthog-js lets the client's maskAllInputs win over the project setting in PostHog.
        // Every textarea is also blocked (shown as an empty box): posthog-js 1.311.0's recorder copies a
        // textarea's text into a "value" attribute change without masking it, so maskAllInputs alone lets
        // the "Write to us" message through. The client's blockSelector also wins over the project setting.
        session_recording: {
            maskAllInputs: true,
            blockSelector: 'textarea'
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
