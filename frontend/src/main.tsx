
import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.tsx'
import './index.css'

import { ClerkProvider } from '@clerk/clerk-react'
import { clerkLocalization } from './recordingTerms'

import posthog from 'posthog-js'
import { PostHogProvider } from 'posthog-js/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const queryClient = new QueryClient()

// Import publishable key (Runtime first, then Build-time)
const PUBLISHABLE_KEY = window.__RUNTIME_CONFIG__?.VITE_CLERK_PUBLISHABLE_KEY || import.meta.env.VITE_CLERK_PUBLISHABLE_KEY

// PostHog is started by AnalyticsManager (posthogStart.ts) only after sign-in and acceptance of the terms.
// Importing posthog-js here does not start it.

if (!PUBLISHABLE_KEY) {
    console.warn("Missing Publishable Key")
}

ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
        <ClerkProvider publishableKey={PUBLISHABLE_KEY} localization={clerkLocalization}>
            <PostHogProvider client={posthog}>
                <QueryClientProvider client={queryClient}>
                    <App />
                </QueryClientProvider>
            </PostHogProvider>
        </ClerkProvider>
    </React.StrictMode>,
)
