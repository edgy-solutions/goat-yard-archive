import React, { useEffect, useState } from 'react';

// The sign-up box for the email lists (worker/subscribe.js; interface agreed with Lane A1):
//   <UpdatesBox list="updates" />      news about the library
//   <UpdatesBox list="back_online" />  one list for "tell me when it is back", for the failure page
//   <UpdatesBox list="gathering" />    the monthly gathering; Kit emails the call link to those who sign up
// It shows "check your email" only when the server answered 202; every other answer has its own message.
// The address goes only to /api/updates/subscribe, never to analytics.
//
// Shown only when sign-up is open (Chris, 2026-12-20: "No box may accept an address that goes nowhere"):
// on mount it asks GET /api/updates/subscribe?list=<list>, and until that answers 200 {"status":"open"}
// it renders nothing at all (not its heading, not its frame), or the closedNote if one is given.
// A failed or slow check counts as closed.

export type UpdatesList = 'updates' | 'back_online' | 'gathering';
type Shown = 'idle' | 'sending' | 'check_your_email' | 'invalid_email' | 'slow_down' | 'unavailable';

const MAX_EMAIL = 254; // worker/email.js EMAIL_MAX

const COPY: Record<UpdatesList, { button: string; note: string }> = {
    updates: {
        button: 'Sign up',
        note: 'We will email you when there is news about the library. Every email has an unsubscribe link.',
    },
    back_online: {
        button: 'Tell me when it is back',
        note: 'We will email you when the site is working again. Every email has an unsubscribe link.',
    },
    gathering: {
        button: 'Sign me up',
        note: 'We will email you the link before each gathering, and you will be on our email list. Every email has an unsubscribe link.',
    },
};

const MESSAGES: Record<Exclude<Shown, 'idle' | 'sending'>, string> = {
    check_your_email: 'Check your email: we have sent a link to confirm your address. You are signed up only after you click it.',
    invalid_email: "That email address doesn't look right.",
    slow_down: 'Too many tries just now. Please wait a minute and try again.',
    unavailable: "Sign-up isn't working right now. Please try again later.",
};

export async function signUpOpen(list: UpdatesList): Promise<boolean> {
    try {
        const res = await fetch(`/api/updates/subscribe?list=${encodeURIComponent(list)}`, { cache: 'no-store' });
        const body = await res.json().catch(() => null);
        return res.status === 200 && body?.status === 'open';
    } catch {
        return false;
    }
}

export async function subscribe(email: string, list: UpdatesList): Promise<Exclude<Shown, 'idle' | 'sending'>> {
    try {
        const res = await fetch('/api/updates/subscribe', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email.trim(), list }),
        });
        const body = await res.json().catch(() => null);
        const status = body?.status;
        if (res.status === 202 && status === 'check_your_email') return 'check_your_email';
        if (res.status === 400 && status === 'invalid_email') return 'invalid_email';
        if (res.status === 429) return 'slow_down';
    } catch {
        // Not reached the server: said plainly below.
    }
    return 'unavailable';
}

type UpdatesBoxProps = {
    list: UpdatesList;
    heading?: string;      // shown above the form, and hidden with it
    className?: string;    // the frame around heading and form, hidden with them
    closedNote?: string;   // shown instead of the form when sign-up is not open; nothing if absent
};

const UpdatesBox: React.FC<UpdatesBoxProps> = ({ list, heading, className, closedNote }) => {
    const [open, setOpen] = useState<boolean | null>(null); // null: still asking
    const [email, setEmail] = useState('');
    const [shown, setShown] = useState<Shown>('idle');
    const id = `updates-email-${list}`;

    useEffect(() => {
        let live = true;
        signUpOpen(list).then((answer) => { if (live) setOpen(answer); });
        return () => { live = false; };
    }, [list]);

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (shown === 'sending') return;
        setShown('sending');
        const result = await subscribe(email, list);
        setShown(result);
        if (result === 'check_your_email') setEmail('');
    };

    if (open !== true) {
        return open === false && closedNote ? <p className="text-sm text-[#6D4C41] font-serif">{closedNote}</p> : null;
    }

    return (
        <div className={className}>
        {heading && <p className="text-sm text-stone-700 mb-2">{heading}</p>}
        <form onSubmit={handleSubmit} className="space-y-2" noValidate>
            <label htmlFor={id} className="block text-xs font-bold uppercase text-[#5D4037] tracking-wider">Your email</label>
            <div className="flex flex-col sm:flex-row gap-2">
                <input
                    id={id}
                    type="email"
                    autoComplete="email"
                    required
                    maxLength={MAX_EMAIL}
                    value={email}
                    aria-describedby={`${id}-note ${id}-message`}
                    aria-invalid={shown === 'invalid_email'}
                    onChange={(e) => { setEmail(e.target.value); if (shown !== 'sending') setShown('idle'); }}
                    className="flex-1 p-3 border border-[#BCAAA4] rounded bg-white text-[#3E2723] placeholder-[#A1887F] focus:outline-none focus:ring-2 focus:ring-[#8D6E63] focus:border-transparent font-serif shadow-inner text-sm"
                />
                <button
                    type="submit"
                    disabled={shown === 'sending'}
                    className="disabled:opacity-60 bg-wood text-gold px-6 py-2 rounded font-bold uppercase tracking-wide hover:bg-[#2D1B18] transition-colors shadow-md border border-[#2D1B18] text-sm"
                >
                    {shown === 'sending' ? 'Sending…' : COPY[list].button}
                </button>
            </div>
            <p id={`${id}-note`} className="text-xs text-[#6D4C41] font-serif">
                {COPY[list].note} Your address goes to Kit, the service that sends our emails, and is used for this list only.
            </p>
            <p id={`${id}-message`} role="status" aria-live="polite" className={`text-sm font-serif ${shown === 'check_your_email' ? 'text-[#33691E]' : 'text-red-800'}`}>
                {shown !== 'idle' && shown !== 'sending' ? MESSAGES[shown] : ''}
            </p>
        </form>
        </div>
    );
};

export default UpdatesBox;
