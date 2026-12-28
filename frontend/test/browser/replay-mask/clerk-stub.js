// Stand-in for @clerk/clerk-react in test/browser/replay-mask.test.mjs: one signed-in user who has already agreed to the
// terms (unsafeMetadata.legalTermsVersion is this build's TERMS_VERSION, as consentState.ts requires, with a
// legalConsentDate), so AnalyticsManager starts PostHog and no consent box covers the page.
//   ClerkProvider  renders its children (main.tsx).
//   useUser()      the user, signed in, loaded.   useAuth()  getToken() resolves null (a signed-out search).
//   SignedIn, SignedOut, SignInButton, UserButton   what Header draws.
import { createElement, Fragment } from 'react';
import { TERMS_VERSION } from '../../../src/recordingTerms';

const user = {
    id: 'user_replaymask',
    unsafeMetadata: { legalTermsVersion: TERMS_VERSION, legalConsentDate: '2026-01-01T00:00:00.000Z' },
    publicMetadata: {},
    primaryEmailAddress: { emailAddress: 'account@replaymask.example' },
    update: () => Promise.resolve(),
};
const state = { user, isSignedIn: true, isLoaded: true };

export const ClerkProvider = ({ children }) => createElement(Fragment, null, children);
export const useUser = () => state;
export const useClerk = () => ({ signOut: () => Promise.resolve() });
export const useAuth = () => ({ getToken: () => Promise.resolve(null), isSignedIn: true, isLoaded: true });
export const SignedIn = ({ children }) => createElement(Fragment, null, children);
export const SignedOut = () => null;
export const SignInButton = ({ children }) => createElement(Fragment, null, children);
export const UserButton = () => createElement('span', { 'data-stub': 'user-button' });
