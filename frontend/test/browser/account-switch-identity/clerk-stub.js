// Stand-in for @clerk/clerk-react: a signed-in user, who may be swapped for another account with no sign-out between.
//   useUser()   the current user.  It starts as window.__clerkStart = { id, consented } (set by the test before the page's
//               scripts run), or user_a, consented.  A consented user has unsafeMetadata.legalConsentDate; the other has none.
//   window.__switchTo(id, consented)   a signed-in user with that id, straight from the current one (no sign-out).
//   window.__signOut() / window.__signIn()   as consent-policy-tab/clerk-stub.js.
//   useClerk()  signOut() reports the visitor signed out.
//   useAuth()   what App needs: getToken() resolves null.
//   SignedIn, SignedOut, SignInButton, UserButton   what Header draws; the signed-in user sees SignedIn's children.
import { createElement, Fragment, useSyncExternalStore } from 'react';

const makeUser = (id, consented) => ({
    id, unsafeMetadata: consented ? { legalConsentDate: '2026-01-01' } : {}, publicMetadata: {},
    primaryEmailAddress: { emailAddress: id + '@b.test' }, update: () => Promise.resolve(),
});
const start = window.__clerkStart || { id: 'user_a', consented: true };
const listeners = new Set();
const signedOut = { user: null, isSignedIn: false, isLoaded: true };
const signedIn = (id, consented) => ({ user: makeUser(id, consented), isSignedIn: true, isLoaded: true });
let current = signedIn(start.id, start.consented);
const subscribe = (f) => { listeners.add(f); return () => listeners.delete(f); };
const set = (c) => { current = c; listeners.forEach((f) => f()); };
window.__signOut = () => set(signedOut);
window.__signIn = () => set(signedIn(start.id, start.consented));
window.__switchTo = (id, consented) => set(signedIn(id, consented));

export const useUser = () => useSyncExternalStore(subscribe, () => current);
export const useClerk = () => ({ signOut: () => { window.__signOut(); return Promise.resolve(); } });
export const useAuth = () => ({ getToken: () => Promise.resolve(null), isSignedIn: useUser().isSignedIn, isLoaded: true });
export const SignedIn = ({ children }) => (useUser().isSignedIn ? createElement(Fragment, null, children) : null);
export const SignedOut = ({ children }) => (useUser().isSignedIn ? null : createElement(Fragment, null, children));
export const SignInButton = ({ children }) => createElement(Fragment, null, children);
export const UserButton = () => createElement('span', { 'data-stub': 'user-button' });
