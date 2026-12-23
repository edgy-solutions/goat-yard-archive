// Stand-in for @clerk/clerk-react: a signed-in user with no recorded consent.  signOut() counts its calls in
// window.__signOutCalls.  With ?fail=1 in the page URL (read into window.__signOutFails) the first call rejects;
// otherwise it resolves and every useUser() caller is handed { user: null, isSignedIn: false, isLoaded: true }.
import { useSyncExternalStore } from 'react';

window.__signOutFails = new URLSearchParams(location.search).get('fail') === '1';
const listeners = new Set();
const signedIn = {
    user: { id: 'user_test', unsafeMetadata: {}, publicMetadata: {}, primaryEmailAddress: { emailAddress: 'a@b.test' }, update: () => Promise.resolve() },
    isSignedIn: true, isLoaded: true,
};
const signedOut = { user: null, isSignedIn: false, isLoaded: true };
let current = signedIn;
const subscribe = (f) => { listeners.add(f); return () => listeners.delete(f); };

export const useUser = () => useSyncExternalStore(subscribe, () => current);
export const useClerk = () => ({
    signOut: () => {
        window.__signOutCalls = (window.__signOutCalls || 0) + 1;
        if (window.__signOutFails && window.__signOutCalls === 1) return Promise.reject(new Error('network down'));
        current = signedOut;
        listeners.forEach((f) => f());
        return Promise.resolve();
    },
});
