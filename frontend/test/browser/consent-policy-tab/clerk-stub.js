// Stand-in for @clerk/clerk-react: a signed-in user with no recorded consent, the same user for the whole page.
//   useUser()   the user (no legalAcceptedAt, no legalConsentDate), as consent-focus/clerk-stub.js.
//   useClerk()  signOut() reports the visitor signed out.
//   window.__signOut() / window.__signIn()   a test signs the visitor out, or in again (the same user, still no consent).
//   useAuth()   what App needs: getToken() resolves null.
//   SignedIn, SignedOut, SignInButton, UserButton   what Header draws; the signed-in user sees SignedIn's children.
import { createElement, Fragment, useSyncExternalStore } from 'react';

const makeUser = () => ({
    id: 'user_test', unsafeMetadata: {}, publicMetadata: {}, primaryEmailAddress: { emailAddress: 'a@b.test' },
    update: () => Promise.resolve(),
});
const listeners = new Set();
const signedOut = { user: null, isSignedIn: false, isLoaded: true };
let current = { user: makeUser(), isSignedIn: true, isLoaded: true };
const subscribe = (f) => { listeners.add(f); return () => listeners.delete(f); };
window.__signOut = () => { current = signedOut; listeners.forEach((f) => f()); };
window.__signIn = () => { current = { user: makeUser(), isSignedIn: true, isLoaded: true }; listeners.forEach((f) => f()); };

export const useUser = () => useSyncExternalStore(subscribe, () => current);
export const useClerk = () => ({ signOut: () => { window.__signOut(); return Promise.resolve(); } });
export const useAuth = () => ({ getToken: () => Promise.resolve(null), isSignedIn: useUser().isSignedIn, isLoaded: true });
export const SignedIn = ({ children }) => (useUser().isSignedIn ? createElement(Fragment, null, children) : null);
export const SignedOut = ({ children }) => (useUser().isSignedIn ? null : createElement(Fragment, null, children));
export const SignInButton = ({ children }) => createElement(Fragment, null, children);
export const UserButton = () => createElement('span', { 'data-stub': 'user-button' });
