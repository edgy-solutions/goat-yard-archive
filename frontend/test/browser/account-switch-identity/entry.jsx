// Test page: renders the REAL src/App.tsx (which renders AnalyticsManager, the Terms and Privacy overlays and the rest).
// Only the Clerk and PostHog imports are replaced (see the aliases in account-switch-identity.test.mjs), and, as in
// consent-focus, the page has no ClerkProvider and no PostHogProvider.  QueryClientProvider is the real one, as main.tsx has it.
import React from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import '../../../src/index.css';   // the site's own stylesheet, so sizes and positions are the real ones
import App from '../../../src/App';

createRoot(document.getElementById('root')).render(
    <QueryClientProvider client={new QueryClient()}>
        <App />
    </QueryClientProvider>
);
