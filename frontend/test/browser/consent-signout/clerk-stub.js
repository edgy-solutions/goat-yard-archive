// Stand-in for @clerk/clerk-react: a signed-in user with no recorded consent.  signOut() counts its calls in
// window.__signOutCalls.  With ?fail=1 in the page URL (read into window.__signOutFails) the first call rejects;
// otherwise it resolves and every useUser() caller is handed { user: null, isSignedIn: false, isLoaded: true }.
// user.update() (how the box records consent) counts its calls in window.__updateCalls; with ?updatefail=1 (read into
// window.__updateFails) the FIRST call rejects, on a user signed in again too (the count is shared).  window.__signBackIn() signs
// the same no-consent user in again, as a visitor who signs in again without reloading the page.  window.__signOutElsewhere() signs the
// visitor out without the box.  With ?updatehang=1 (read into window.__updateHangs) update() returns a promise that stays
// pending until window.__rejectUpdate() rejects it (Error 'late save failure'), a save that fails after the session ended.
// window.__switchAccount() makes the current state a signed-in, no-consent user with a different id ('user_other'), with no
// signed-out state in between.
import { useSyncExternalStore } from 'react';

window.__signOutFails = new URLSearchParams(location.search).get('fail') === '1';
// With ?flipfail=1 the first call signs the visitor out and THEN rejects (Clerk cleared the session, the request failed).
window.__signOutFlipFails = new URLSearchParams(location.search).get('flipfail') === '1';
// ?late=<ms>: how long after signing out that late rejection comes (default 100 ms).
window.__signOutLateMs = Number(new URLSearchParams(location.search).get('late') || 100);
// ?slow=1: every signOut() call that would succeed waits 1500 ms first, so its pending state can be seen.
window.__signOutSlow = new URLSearchParams(location.search).get('slow') === '1';
// ?updatefail=1: the first user.update() call rejects, as when saving the visitor's answer fails.
window.__updateFails = new URLSearchParams(location.search).get('updatefail') === '1';
window.__updateHangs = new URLSearchParams(location.search).get('updatehang') === '1';
const hung = [];
window.__rejectUpdate = () => { hung.splice(0).forEach((no) => no(new Error('late save failure'))); };
const update = () => {
    window.__updateCalls = (window.__updateCalls || 0) + 1;
    if (window.__updateHangs) return new Promise((_, no) => hung.push(no));
    if (window.__updateFails && window.__updateCalls === 1) return Promise.reject(new Error('save failed'));
    return Promise.resolve();
};
const listeners = new Set();
const signedIn = {
    user: { id: 'user_test', unsafeMetadata: {}, publicMetadata: {}, primaryEmailAddress: { emailAddress: 'a@b.test' }, update },
    isSignedIn: true, isLoaded: true,
};
const signedOut = { user: null, isSignedIn: false, isLoaded: true };
let current = signedIn;
const subscribe = (f) => { listeners.add(f); return () => listeners.delete(f); };
// A new user object each time, as Clerk hands back after a fresh sign-in.
window.__signBackIn = () => { current = { ...signedIn, user: { ...signedIn.user, unsafeMetadata: {}, update } }; listeners.forEach((f) => f()); };
// The visitor is signed out from outside the box (another tab, an expired session), without the Sign out button.
window.__signOutElsewhere = () => { current = signedOut; listeners.forEach((f) => f()); };
// Clerk swaps to another account: still signed in, never signed out in between.
window.__switchAccount = () => { current = { ...signedIn, user: { ...signedIn.user, id: 'user_other', unsafeMetadata: {}, update } }; listeners.forEach((f) => f()); };

export const useUser = () => useSyncExternalStore(subscribe, () => current);
export const useClerk = () => ({
    signOut: () => {
        window.__signOutCalls = (window.__signOutCalls || 0) + 1;
        if (window.__signOutFails && window.__signOutCalls === 1) return Promise.reject(new Error('network down'));
        const finish = () => {
            current = signedOut;
            listeners.forEach((f) => f());
            if (window.__signOutFlipFails && window.__signOutCalls === 1) return new Promise((_, no) => setTimeout(() => no(new Error('late failure')), window.__signOutLateMs));
            return Promise.resolve();
        };
        if (window.__signOutSlow) return new Promise((r) => setTimeout(r, 1500)).then(finish);
        return finish();
    },
});
