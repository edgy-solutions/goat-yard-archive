import { useEffect, useRef, useState } from 'react';
import { useDialogFocus } from '../hooks/useDialogFocus';
import { useUser, useClerk } from '@clerk/clerk-react';
import { usePostHog } from 'posthog-js/react';
import { RECORDING_SENTENCE, TERMS_VERSION } from '../recordingTerms';
import { consentState } from '../consentState';
import { startPostHog, isPostHogStarted, clearPostHogStorage } from '../posthogStart';

// When this page load began: an account created after it was created through this build's sign-up.
const PAGE_LOADED_AT = performance.timeOrigin;

// paused: the Terms or Privacy text is showing (App.tsx), and the box must not cover what it asks the visitor to read.
export default function AnalyticsManager({ paused = false }: { paused?: boolean } = {}) {
    const { user, isSignedIn, isLoaded } = useUser();
    const { signOut } = useClerk();
    const posthog = usePostHog();
    const [showConsentModal, setShowConsentModal] = useState(false);
    const [submitting, setSubmitting] = useState(false);
    // The account whose sign-up acceptance this page load has written (consentState 'record'): written once.
    const recordedFor = useRef<string | null>(null);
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
            lastUserId.current = user.id;

            // Consent is valid only for this version of the terms (consentState.ts). An account that signed up
            // in this page load through this build's sign-up has accepted them there: record that once per account.
            const state = consentState(user as any, PAGE_LOADED_AT, TERMS_VERSION);
            if (state === 'record' && recordedFor.current !== user.id) {
                const id = user.id;
                recordedFor.current = id;
                const now = new Date().toISOString();
                user.update({
                    unsafeMetadata: { ...user.unsafeMetadata, legalTermsVersion: TERMS_VERSION, legalConsentDate: now }
                }).catch((err) => {
                    // Clear the marker only if it is still this account's: a newer account's must stay.
                    if (recordedFor.current === id) recordedFor.current = null;
                    console.error("Failed to save consent:", err);
                });
            }

            if (state !== 'ask') {
                // They accepted the terms -> start PostHog (first time only) and turn on tracking
                startPostHog();
                if (isPostHogStarted() && !posthog.has_opted_in_capturing()) {
                    // Every visit starts opted out (posthogStart.ts), so this runs once per visit: no $opt_in event each time.
                    posthog.opt_in_capturing({ captureEventName: false });

                    // Identify them now that it is safe
                    posthog.identify(user.id, {
                        email: user.primaryEmailAddress?.emailAddress,
                        role: user.publicMetadata?.role
                    });
                }
                // Ensure modal is closed if they have consented
                setShowConsentModal(false);
            } else {
                // Signed in, but has not accepted this version of the terms: ask once. PostHog is not started.
                console.warn("User logged in but has not accepted the current terms. Requesting consent.");
                // Ensure tracking is off until they consent
                if (isPostHogStarted() && posthog.has_opted_in_capturing()) {
                    posthog.opt_out_capturing();
                }
                // Storage an earlier build left (see posthogStart.ts): the Privacy page says no PostHog ID is kept.
                if (!isPostHogStarted()) clearPostHogStorage();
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
            // PostHog is not started for a visitor who is not signed in. If it was started earlier in this page
            // load (a sign-out), opt out and clear the identity; the loaded instance stays loaded until reload.
            // If it is not started, clear storage an earlier build left behind: the Privacy page says the site
            // "keeps no PostHog ID in your browser" while you are not signed in.
            if (!isPostHogStarted()) clearPostHogStorage();
            if (isPostHogStarted() && (posthog.has_opted_in_capturing() || posthog.get_property('$user_state') === 'identified')) {
                posthog.opt_out_capturing();
                posthog.reset(true); // Clear any old data, the device id included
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
                    legalTermsVersion: TERMS_VERSION,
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
                <p className="text-[#3E2723] font-bold mb-6 leading-relaxed">{RECORDING_SENTENCE}</p>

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
