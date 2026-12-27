import { useEffect, useRef, useState } from 'react';
import { useUser } from '@clerk/clerk-react';
import { usePostHog } from 'posthog-js/react';
import { RECORDING_SENTENCE, TERMS_VERSION } from '../recordingTerms';
import { consentState } from '../consentState';
import { startPostHog, isPostHogStarted, clearPostHogStorage } from '../posthogStart';

// When this page load began: an account created after it was created through this build's sign-up.
const PAGE_LOADED_AT = performance.timeOrigin;

export default function AnalyticsManager() {
    const { user, isSignedIn, isLoaded } = useUser();
    const posthog = usePostHog();
    const [showConsentModal, setShowConsentModal] = useState(false);
    const [submitting, setSubmitting] = useState(false);
    const recordedFor = useRef<string | null>(null);

    useEffect(() => {
        // 1. Wait for Clerk to load
        if (!isLoaded) return;

        // 2. LOGGED IN STRATEGY (The "Partner")
        if (isSignedIn && user) {
            // Consent is valid only for this version of the terms (consentState.ts). An account that signed up
            // in this page load through this build's sign-up has accepted them there: record that once.
            const state = consentState(user as any, PAGE_LOADED_AT, TERMS_VERSION);
            if (state === 'record' && !recordedFor.current) {
                recordedFor.current = user.id;
                const now = new Date().toISOString();
                user.update({
                    unsafeMetadata: { ...user.unsafeMetadata, legalTermsVersion: TERMS_VERSION, legalConsentDate: now }
                }).catch((err) => {
                    recordedFor.current = null;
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
        try {
            // Update unsafeMetadata to record consent
            await user.update({
                unsafeMetadata: {
                    ...user.unsafeMetadata,
                    legalTermsVersion: TERMS_VERSION,
                    legalConsentDate: new Date().toISOString()
                }
            });
            // The useEffect will react to the user update and enable PostHog
            setShowConsentModal(false);
        } catch (err) {
            console.error("Failed to save consent:", err);
        } finally {
            setSubmitting(false);
        }
    };

    if (!showConsentModal) return null;

    // Force Consent Modal
    return (
        <div className="fixed inset-0 z-[200] flex items-center justify-center bg-black/80 backdrop-blur-sm p-4 animate-in fade-in duration-300">
            <div className="bg-[#FDFBF7] border border-[#8D6E63] rounded-lg shadow-2xl max-w-lg w-full p-6 text-center">
                <h2 className="text-xl font-bold text-[#3E2723] mb-4 uppercase tracking-wide font-serif">
                    Update to Legal Terms
                </h2>
                <p className="text-[#5D4037] mb-6 leading-relaxed">
                    We have updated our <strong>Terms of Use</strong> and <strong>Privacy Policy</strong> to better protect your data and explain our use of AI.
                    <br /><br />
                    To continue using Dr. Voluminous, you must acknowledge these updates.
                </p>
                <p className="text-[#3E2723] font-bold mb-6 leading-relaxed">{RECORDING_SENTENCE}</p>

                <div className="flex justify-center gap-4 text-sm mb-8">
                    <a href="/?view=terms" target="_blank" className="text-amber-800 underline hover:text-[#3E2723]">Read Terms</a>
                    <span className="text-[#D7CCC8]">|</span>
                    <a href="/?view=privacy" target="_blank" className="text-amber-800 underline hover:text-[#3E2723]">Read Privacy Policy</a>
                </div>

                <button
                    onClick={handleAccept}
                    disabled={submitting}
                    className="w-full bg-wood text-gold py-3 rounded font-bold uppercase tracking-wider hover:bg-[#2D1B18] transition-colors disabled:opacity-50 shadow-md"
                >
                    {submitting ? "Saving..." : "I Agree & Continue"}
                </button>
            </div>
        </div>
    );
}
