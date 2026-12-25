// Stand-in for @clerk/clerk-react: a signed-in user with no recorded consent, driven from the test page.
//   window.__signOut()          Clerk reports the visitor signed out (as from another tab; not through the button).
//   window.__signBackIn()       the same no-consent user signs in again, with a NEW user object, no reload.
//   user.update()               if window.__holdUpdates is true it returns a promise held until
//                               window.__releaseUpdate(true|false) resolves (true) or rejects (false) the OLDEST held call.
//                               Otherwise it resolves at once, or rejects at once when window.__failNext is set (then cleared).
//   window.__updateCalls        counts update() calls.
import { useSyncExternalStore } from 'react';

const held = [];
window.__holdUpdates = false;
window.__failNext = false;
window.__updateCalls = 0;
window.__heldCount = () => held.length;
window.__releaseUpdate = (ok) => {
    const h = held.shift();
    if (!h) throw new Error('no held update to release');
    if (ok) h.resolve(); else h.reject(new Error('save failed'));
};
const makeUser = () => ({
    id: 'user_test', unsafeMetadata: {}, publicMetadata: {}, primaryEmailAddress: { emailAddress: 'a@b.test' },
    update: () => {
        window.__updateCalls += 1;
        if (window.__holdUpdates) return new Promise((resolve, reject) => { held.push({ resolve, reject }); });
        if (window.__failNext) { window.__failNext = false; return Promise.reject(new Error('network down')); }
        return Promise.resolve();
    },
});
const listeners = new Set();
const signedOut = { user: null, isSignedIn: false, isLoaded: true };
let current = { user: makeUser(), isSignedIn: true, isLoaded: true };
const subscribe = (f) => { listeners.add(f); return () => listeners.delete(f); };
window.__signOut = () => { current = signedOut; listeners.forEach((f) => f()); };
window.__signBackIn = () => { current = { user: makeUser(), isSignedIn: true, isLoaded: true }; listeners.forEach((f) => f()); };

export const useUser = () => useSyncExternalStore(subscribe, () => current);
export const useClerk = () => ({ signOut: () => { window.__signOut(); return Promise.resolve(); } });
