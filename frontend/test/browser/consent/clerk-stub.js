// Stand-in for @clerk/clerk-react: a signed-in user with no consent.  The first update() rejects (the save
// fails).  A later one succeeds the way Clerk's does: a NEW user object carrying the saved fields is handed to
// every useUser() caller, so the component re-renders and its effect sees the recorded consent.
import { useSyncExternalStore } from 'react';

const listeners = new Set();
const makeUser = (fields) => ({
    id: 'user_test', unsafeMetadata: {}, publicMetadata: {}, primaryEmailAddress: { emailAddress: 'a@b.test' },
    ...fields,
    update: (next) => {
        window.__updateCalls = (window.__updateCalls || 0) + 1;
        if (window.__updateCalls === 1) return Promise.reject(new Error('network down'));
        current = makeUser({ ...fields, ...next });
        listeners.forEach((f) => f());
        return Promise.resolve(current);
    },
});
let current = makeUser({});
const subscribe = (f) => { listeners.add(f); return () => listeners.delete(f); };

export const useUser = () => {
    const user = useSyncExternalStore(subscribe, () => current);
    return { user, isSignedIn: true, isLoaded: true };
};
// The box also offers Sign out (the consent sign-out change); this test does not press it, so signOut only counts.
export const useClerk = () => ({ signOut: () => { window.__signOutCalls = (window.__signOutCalls || 0) + 1; return Promise.resolve(); } });
