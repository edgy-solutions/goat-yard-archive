// Stand-in for @clerk/clerk-react: a signed-in user with no consent.  The first update() rejects (the save
// fails); later ones resolve and record the answer, as a retry that gets through would.
const user = {
    id: 'user_test', unsafeMetadata: {}, publicMetadata: {}, primaryEmailAddress: { emailAddress: 'a@b.test' },
    update: (fields) => {
        window.__updateCalls = (window.__updateCalls || 0) + 1;
        if (window.__updateCalls === 1) return Promise.reject(new Error('network down'));
        Object.assign(user, fields);
        return Promise.resolve(user);
    },
};
export const useUser = () => ({ user, isSignedIn: true, isLoaded: true });
