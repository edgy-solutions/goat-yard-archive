// The one sentence that tells a visitor, at the point of accepting the terms, what signing in trades
// (Chris, ruling 16b1a0111da5adfe). The terms box at sign-up, the box for older accounts, and the
// Privacy page all show this same text, so they cannot drift apart.
export const RECORDING_SENTENCE =
    'Signing in gives you more searches on an AI model we pay for, and in return we record your visits while you are signed in.';

// Clerk's sign-up terms checkbox, with the sentence after the usual links. The {{ ... || link("...") }}
// form is Clerk's own template for these two links; it was not checked against Clerk's script offline
// (Clerk loads it from its own servers), so the sign-up box must be looked at before release.
export const clerkLocalization = {
    signUp: {
        legalConsent: {
            // Clerk shows one of three labels, depending on which of the two links are set in Clerk; each
            // carries the sentence.
            checkbox: {
                label__termsOfServiceAndPrivacyPolicy:
                    'I agree to the {{ termsOfServiceLink || link("Terms of Service") }} and the {{ privacyPolicyLink || link("Privacy Policy") }}. ' +
                    RECORDING_SENTENCE,
                label__onlyTermsOfService:
                    'I agree to the {{ termsOfServiceLink || link("Terms of Service") }}. ' + RECORDING_SENTENCE,
                label__onlyPrivacyPolicy:
                    'I agree to the {{ privacyPolicyLink || link("Privacy Policy") }}. ' + RECORDING_SENTENCE,
            },
        },
    },
};

// The version of the terms an account has accepted. An account is asked once, and again whenever this changes.
export const TERMS_VERSION = '2026-12-27';
