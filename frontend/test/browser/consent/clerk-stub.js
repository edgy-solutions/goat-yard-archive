// Stand-in for @clerk/clerk-react: a signed-in user with no consent whose update() always rejects.
const user = {
    id: 'user_test', unsafeMetadata: {}, publicMetadata: {}, primaryEmailAddress: { emailAddress: 'a@b.test' },
    update: () => { window.__updateCalls = (window.__updateCalls || 0) + 1; return Promise.reject(new Error('network down')); },
};
export const useUser = () => ({ user, isSignedIn: true, isLoaded: true });
