// Test page: renders the REAL src/components/AnalyticsManager.tsx on its own.  Only its two imports are
// replaced (see the aliases in consent-modal-save.test.mjs): @clerk/clerk-react and posthog-js/react.
import React from 'react';
import { createRoot } from 'react-dom/client';
import AnalyticsManager from '../../../src/components/AnalyticsManager';

createRoot(document.getElementById('root')).render(<AnalyticsManager />);
