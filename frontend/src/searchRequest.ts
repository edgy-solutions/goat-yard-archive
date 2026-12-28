// Sending a search.  Kept out of App.tsx so the wait below can be tested without a browser
// (frontend/test/searchRequest.test.mjs).
//
// A search never waits on sign-in without end (Chris, 2026-12-20).  Clerk's getToken waits, with no
// time limit, until Clerk has loaded; where Clerk never loads (its script blocked, its cookie refused,
// as on the workers.dev previews) the search used to show "Consulting the Expositor..." forever with
// no request sent.  Now: if sign-in has not answered after four seconds the search goes ahead as a
// signed-out visitor; if sign-in loads later, the next search simply carries the token.

export const SIGN_IN_WAIT_MS = 4_000;

// The whole search, sign-in wait included, ends by this time.  90s is generous (the backend caps LLM
// generation at 60s, and the BAML + retrieval pipeline can add 10-20s on a cold cache).
export const SEARCH_TIMEOUT_MS = 90_000;

export type GetToken = () => Promise<string | null>;
export type FetchFn = (input: string, init: RequestInit) => Promise<Response>;

/** The sign-in token if sign-in answers within `ms`; otherwise null.  Never rejects, never waits longer. */
export function tokenWithin(getToken: GetToken, ms: number = SIGN_IN_WAIT_MS): Promise<string | null> {
    return new Promise(resolve => {
        let settled = false;
        const finish = (token: string | null) => {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            resolve(token);
        };
        const timer = setTimeout(() => finish(null), ms);
        let pending: Promise<string | null>;
        try {
            pending = Promise.resolve(getToken());
        } catch {
            pending = Promise.resolve(null);
        }
        pending.then(t => finish(typeof t === 'string' && t ? t : null), () => finish(null));
    });
}

function abortError(): DOMException {
    return new DOMException('The search took too long.', 'AbortError');
}

/** Settles when `p` does, or rejects with an AbortError as soon as `signal` aborts, whichever is first. */
function untilAborted<T>(p: Promise<T>, signal: AbortSignal): Promise<T> {
    if (signal.aborted) return Promise.reject(abortError());
    return new Promise<T>((resolve, reject) => {
        const onAbort = () => reject(abortError());
        signal.addEventListener('abort', onAbort, { once: true });
        p.then(
            v => { signal.removeEventListener('abort', onAbort); resolve(v); },
            e => { signal.removeEventListener('abort', onAbort); reject(e); },
        );
    });
}

/**
 * POST /api/search.  The request is sent at most `signInWaitMs` after the call, whatever sign-in does,
 * and the returned promise settles (with the response, or an AbortError) by the time `signal` aborts,
 * even if the network never answers.  So the caller's loading state, cleared in its `finally`,
 * cannot outlive its timeout.
 */
export async function sendSearch(
    query: string,
    deps: { getToken: GetToken; fetchFn: FetchFn; signal: AbortSignal; signInWaitMs?: number },
): Promise<Response> {
    const token = await untilAborted(tokenWithin(deps.getToken, deps.signInWaitMs ?? SIGN_IN_WAIT_MS), deps.signal);
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    return untilAborted(
        deps.fetchFn('/api/search', { method: 'POST', headers, body: JSON.stringify({ query }), signal: deps.signal }),
        deps.signal,
    );
}
