import { useEffect, useRef, useState } from 'react';
import { useDialogFocus } from '../hooks/useDialogFocus';
import { useUser, useClerk } from '@clerk/clerk-react';
import { usePostHog } from 'posthog-js/react';

// paused: the Terms or Privacy text is showing (App.tsx), and the box must not cover what it asks the visitor to read.
export default function AnalyticsManager({ paused = false }: { paused?: boolean } = {}) {
    const { user, isSignedIn, isLoaded } = useUser();
    const { signOut } = useClerk();
    const posthog = usePostHog();
    const [showConsentModal, setShowConsentModal] = useState(false);
    const [submitting, setSubmitting] = useState(false);
    const [saveFailed, setSaveFailed] = useState(false);
    const [signingOut, setSigningOut] = useState(false);
    const [signOutFailed, setSignOutFailed] = useState(false);
    // Keyboard focus: into the box when it opens, kept inside it, and back to where it was when it closes.
    const boxRef = useDialogFocus<HTMLDivElement>(showConsentModal && !paused);
    // Which sign-out attempt is current.  Clerk reporting the visitor signed out ends every attempt so far, so a
    // signOut() that rejects after that (even after the visitor has signed in again) is not shown as a failure.
    const signOutAttempt = useRef(0);
    // Which save attempt is current.  The same rule for user.update(): a save that settles after the session ended (or
    // the account changed) is not shown as a failure to whoever is signed in now.
    const saveAttempt = useRef(0);
    // The account the box was last asked about, to notice Clerk swapping accounts while still signed in.
    const lastUserId = useRef<string | null>(null);

    useEffect(() => {
        // 1. Wait for Clerk to load
        if (!isLoaded) return;

        // 2. LOGGED IN STRATEGY (The "Partner")
        if (isSignedIn && user) {
            // A different account than the box last asked: whatever the old account was doing no longer applies.
            if (lastUserId.current !== null && lastUserId.current !== user.id) {
                setSaveFailed(false);
                setSignOutFailed(false);
                setSigningOut(false);
                setSubmitting(false);
                signOutAttempt.current += 1;
                saveAttempt.current += 1;
            }
            // The old account's analytics identity goes too (ruling 24m: an account switch must clear it).  A switch is
            // Clerk swapping accounts in this tab, or a page that loads signed in as this account while PostHog's
            // storage still holds another account's id, and that account's opt-in: PostHog keeps both across loads.
            // Only a Clerk id (user_...) counts as an old identity: PostHog's own anonymous ids never start with
            // "user_", and those are kept.  This runs on every signed-in render, before the consent branches below,
            // because posthog.reset() also clears the opt-in (opt_out_capturing_by_default then opts the visitor out):
            // a reset after opt_in_capturing() would leave a consented account opted out, and its identify unsent.
            const stored = posthog.get_distinct_id();
            const swapped = lastUserId.current !== null && lastUserId.current !== user.id;
            const storedOther = typeof stored === 'string' && stored.startsWith('user_') && stored !== user.id;
            if (swapped || storedOther) {
                if (posthog.has_opted_in_capturing()) posthog.opt_out_capturing();
                posthog.reset();
            }
            lastUserId.current = user.id;

            // Check if they actually agreed (Clerk's Native Field or our Backfill)
            // Note: casting user to any because legalAcceptedAt might not be in the strict type yet
            const nativeConsent = (user as any).legalAcceptedAt;
            // Backfill check for existing users
            const backfillConsent = (user.unsafeMetadata as any)?.legalConsentDate;

            if (nativeConsent || backfillConsent) {
                // ✅ They signed the contract -> Turn on Tracking
                if (!posthog.has_opted_in_capturing()) {
                    posthog.opt_in_capturing();

                    // Identify them now that it is safe
                    posthog.identify(user.id, {
                        email: user.primaryEmailAddress?.emailAddress,
                        role: user.publicMetadata?.role
                    });
                }
                // Ensure modal is closed if they have consented
                setShowConsentModal(false);
            } else {
                // ⚠️ Edge Case: Old user (you) who created account BEFORE you enabled the setting.
                // Option B: Show a modal forcing them to accept.
                console.warn("User logged in but has no legal acceptance date. Requesting consent.");
                // Ensure tracking is off until they consent
                if (posthog.has_opted_in_capturing()) {
                    posthog.opt_out_capturing();
                }
                setShowConsentModal(true);
            }
        }

        // 3. ANONYMOUS STRATEGY (The "Visitor")
        else if (!isSignedIn) {
            // Signed out (for instance from the consent box): the box has no one to ask.  Reset the sign-out state and
            // both alerts ("could not be saved", "Could not sign out"), so a visitor who signs in again without consent
            // gets a box whose buttons work and no old alert.
            setShowConsentModal(false);
            setSigningOut(false);
            setSignOutFailed(false);
            setSaveFailed(false);
            signOutAttempt.current += 1;
            saveAttempt.current += 1;
            setSubmitting(false);
            lastUserId.current = null;
            // Ensure we are NOT tracking anonymous users (as per your compromise)
            if (posthog.has_opted_in_capturing()) {
                posthog.opt_out_capturing();
                posthog.reset(); // Clear any old data
            }
        }
    }, [isLoaded, isSignedIn, user, posthog]);

    const handleAccept = async () => {
        if (!user) return;
        setSubmitting(true);
        setSignOutFailed(false);
        setSaveFailed(false);
        const attempt = ++saveAttempt.current;
        try {
            // Update unsafeMetadata to record consent
            await user.update({
                unsafeMetadata: {
                    ...user.unsafeMetadata,
                    legalConsentDate: new Date().toISOString()
                }
            });
            if (saveAttempt.current !== attempt) return;   // the session ended or changed while saving
            // The useEffect will react to the user update and enable PostHog
            setShowConsentModal(false);
        } catch (err) {
            console.error("Failed to save consent:", err);
            if (saveAttempt.current !== attempt) return;   // the session ended or changed while saving
            setSaveFailed(true);
        } finally {
            if (saveAttempt.current === attempt) setSubmitting(false);
        }
    };

    const handleSignOut = async () => {
        const attempt = ++signOutAttempt.current;
        setSigningOut(true);
        setSaveFailed(false);
        setSignOutFailed(false);
        try {
            await signOut();
            // The effect above closes the box once Clerk reports the visitor signed out.
        } catch (err) {
            console.error("Failed to sign out:", err);
            if (signOutAttempt.current !== attempt) return;   // the visitor was signed out after all
            setSignOutFailed(true);
            setSigningOut(false);
        }
    };

    // While the box shows, Escape must not close the page behind it (App's listener skips a key already handled);
    // capture phase so this runs first.
    useEffect(() => {
        if (!showConsentModal || paused) return;
        const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') e.preventDefault(); };
        window.addEventListener('keydown', onKey, true);
        return () => window.removeEventListener('keydown', onKey, true);
    }, [showConsentModal, paused]);

    // Paused: nothing drawn, but showConsentModal and the effect above are untouched, so the box returns when paused ends.
    if (!showConsentModal || paused) return null;

    // Force Consent Modal
    // z-[210], above the feedback form (z-[200], rendered after this): if the box opens while the form is open (a
    // sign-in from another tab), the box the keyboard is in is also the one on top.
    return (
        <div className="fixed inset-0 z-[210] flex items-center justify-center bg-black/80 backdrop-blur-sm p-4 animate-in fade-in duration-300">
            {/* max-h-full + overflow-y-auto: on a short screen (a phone held sideways) the box scrolls, so both buttons can be reached. */}
            <div ref={boxRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="consent-title" className="bg-[#FDFBF7] border border-[#8D6E63] rounded-lg shadow-2xl max-w-lg w-full max-h-full overflow-y-auto p-6 text-center outline-none">
                <h2 id="consent-title" className="text-xl font-bold text-[#3E2723] mb-4 uppercase tracking-wide font-serif">
                    Update to Legal Terms
                </h2>
                <p className="text-[#5D4037] mb-6 leading-relaxed">
                    We have updated our <strong>Terms of Use</strong> and <strong>Privacy Policy</strong> to better protect your data and explain our use of AI.
                    <br /><br />
                    To stay signed in, you must acknowledge these updates. You can also sign out and keep using Dr. Voluminous without an account.
                </p>

                <div className="flex justify-center gap-4 text-sm mb-8">
                    <a href="/?view=terms" target="_blank" className="text-amber-800 underline hover:text-[#3E2723]">Read Terms</a>
                    <span className="text-[#D7CCC8]">|</span>
                    <a href="/?view=privacy" target="_blank" className="text-amber-800 underline hover:text-[#3E2723]">Read Privacy Policy</a>
                </div>

                {saveFailed && (
                    <p role="alert" className="text-red-800 text-sm mb-4">
                        Your answer could not be saved. Check your connection and try again.
                    </p>
                )}

                <button
                    onClick={handleAccept}
                    disabled={submitting || signingOut}
                    className="w-full bg-wood text-gold py-3 rounded font-bold uppercase tracking-wider hover:bg-[#2D1B18] transition-colors disabled:opacity-50 shadow-md"
                >
                    {submitting ? "Saving..." : "I Agree & Continue"}
                </button>
                <button
                    type="button"
                    onClick={handleSignOut}
                    disabled={submitting || signingOut}
                    className="w-full mt-3 border border-[#8D6E63] text-[#5D4037] py-3 rounded font-bold uppercase tracking-wider hover:text-[#3E2723] hover:border-[#3E2723] transition-colors disabled:opacity-50"
                >
                    {signingOut ? "Signing out..." : "Sign out"}
                </button>
                {signOutFailed && (
                    <p role="alert" className="mt-3 text-sm font-bold text-[#3E2723]">Could not sign out. Please try again.</p>
                )}
            </div>
        </div>
    );
}
