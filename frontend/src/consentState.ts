// Whether an account has accepted the current terms (Chris, 2026-12-27: ask existing accounts once).
// Pure, so it can be tested without a browser. TERMS_VERSION is repeated by the caller, not imported, so the
// module stays free of other imports.
export type ConsentState = 'valid' | 'record' | 'ask';

interface ConsentUser {
    createdAt?: Date | number | string | null;
    legalAcceptedAt?: Date | number | string | null;
    unsafeMetadata?: Record<string, unknown> | null;
}

// 'valid'  : the account recorded this version of the terms.
// 'record' : the account was created in this page load through this build's sign-up, which showed the terms
//            and has Clerk's legalAcceptedAt: write the version once, show no box.
// 'ask'    : anything else (legalConsentDate alone, or legalAcceptedAt from an older sign-up): show the box.
export function consentState(user: ConsentUser, pageLoadedAt: number, termsVersion: string): ConsentState {
    if (user.unsafeMetadata?.legalTermsVersion === termsVersion) return 'valid';
    const created = user.createdAt == null ? NaN : new Date(user.createdAt).getTime();
    if (user.legalAcceptedAt && Number.isFinite(created) && created > pageLoadedAt) return 'record';
    return 'ask';
}
