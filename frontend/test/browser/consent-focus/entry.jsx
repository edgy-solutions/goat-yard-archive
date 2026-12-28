// Test page: renders the REAL src/components/AnalyticsManager.tsx, after one page control (a search box, as the site has)
// so a test can give the page focus before the consent box opens.  Only the component's two imports are replaced (see the
// aliases in consent-focus.test.mjs): @clerk/clerk-react and posthog-js/react.
import React from 'react';
import { createRoot } from 'react-dom/client';
import '../../../src/index.css';   // the site's own stylesheet, so sizes and positions are the real ones
import AnalyticsManager from '../../../src/components/AnalyticsManager';

createRoot(document.getElementById('root')).render(
    <>
        <main>
            <input id="page-search" type="text" placeholder="Search" aria-label="Search" />
            <a id="page-link" href="#top">A page link</a>
        </main>
        <AnalyticsManager />
    </>
);
