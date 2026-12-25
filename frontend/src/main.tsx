
import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.tsx'
import './index.css'

import { ClerkProvider } from '@clerk/clerk-react'

import posthog from 'posthog-js'
import { PostHogProvider } from 'posthog-js/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const queryClient = new QueryClient()

// Import publishable key (Runtime first, then Build-time)
const PUBLISHABLE_KEY = window.__RUNTIME_CONFIG__?.VITE_CLERK_PUBLISHABLE_KEY || import.meta.env.VITE_CLERK_PUBLISHABLE_KEY

// Initialize PostHog
// We use a safe check for the key, defaulting to empty string if missing to avoid crash, 
// though PostHog might warn.
const POSTHOG_KEY = window.__RUNTIME_CONFIG__?.VITE_POSTHOG_KEY || import.meta.env.VITE_POSTHOG_KEY
const POSTHOG_HOST = window.__RUNTIME_CONFIG__?.VITE_POSTHOG_HOST || import.meta.env.VITE_POSTHOG_HOST || 'https://us.i.posthog.com'

if (POSTHOG_KEY) {
    posthog.init(POSTHOG_KEY, {
        api_host: POSTHOG_HOST,
        opt_out_capturing_by_default: true, // Strict Privacy: Defauts to OFF
        person_profiles: 'identified_only',
        // What a visitor types is hidden in session replays (Chris, ruling 16b1a0111da5adfe). Set here, in the
        // client: posthog-js lets the client's maskAllInputs win over the project setting in PostHog.
        // Every textarea is also blocked (shown as an empty box): posthog-js 1.311.0's recorder copies a
        // textarea's text into a "value" attribute change without masking it, so maskAllInputs alone lets
        // the "Write to us" message through. The client's blockSelector also wins over the project setting.
        session_recording: {
            maskAllInputs: true,
            blockSelector: 'textarea'
        }
    })
}

if (!PUBLISHABLE_KEY) {
    console.warn("Missing Publishable Key")
}

ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
        <ClerkProvider publishableKey={PUBLISHABLE_KEY}>
            <PostHogProvider client={posthog}>
                <QueryClientProvider client={queryClient}>
                    <App />
                </QueryClientProvider>
            </PostHogProvider>
        </ClerkProvider>
    </React.StrictMode>,
)
