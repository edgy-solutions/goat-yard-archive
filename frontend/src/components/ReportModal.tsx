import React, { useEffect, useRef, useState } from 'react';
import { useDialogFocus } from '../hooks/useDialogFocus';

// Where the report was made from; the server accepts exactly these (worker/feedback.js CONTEXTS).
export type ReportContextKind = 'answer' | 'before_search' | 'after_failure' | 'who_we_are';

interface ReportModalProps {
    isOpen: boolean;
    kind: ReportContextKind;
    onClose: () => void;
    // 'received' only when the server confirmed the report was stored; 'invalid_reply_email' when the
    // server refused the reply address (nothing was stored); 'failed' for anything else.
    onSubmit: (issueType: string, description: string, replyEmail: string) => Promise<ReportResult>;
    // True when the report carries a search or an answer to point at (App's reportContext query or trace id).
    hasContext: boolean;
}

export type ReportResult = 'received' | 'invalid_reply_email' | 'failed';

// The choices under "What's wrong?" (Chris, 2026-12-20), in his order.  The server accepts exactly these ids
// (worker/feedback.js ISSUE_LABELS, which carries the same words for the Slack message).
const TYPES = [
    { id: 'site_problem', label: "The site isn't working" },
    { id: 'gill_text', label: "A mistake in Gill's text" },
    { id: 'answer_problem', label: 'A wrong or odd answer' },
    { id: 'question_or_hello', label: 'A question, or just to say hello' },
    { id: 'other', label: 'Other' },
];
// Which choice starts selected, by where the form was opened from.  The visitor can change it.
const FIRST_TYPE: Record<ReportContextKind, string> = {
    answer: 'answer_problem',
    before_search: 'site_problem',
    after_failure: 'site_problem',
    who_we_are: 'question_or_hello',
};
// The server refuses a message with no words for these choices when it has no search or answer to point at
// (worker/feedback.js NEEDS_WORDS).  The form asks for the words itself, so the visitor is not told their
// message "did not reach us" and to try again, which could never work.
const NEEDS_WORDS = ['question_or_hello', 'other'];
const MAX_DETAILS = 4000;
const MAX_EMAIL = 254; // worker/email.js EMAIL_MAX

const ReportModal: React.FC<ReportModalProps> = ({ isOpen, kind, onClose, onSubmit, hasContext }) => {
    const types = TYPES;
    const firstType = FIRST_TYPE[kind];
    const [issueType, setIssueType] = useState(firstType);
    const [description, setDescription] = useState('');
    const [sending, setSending] = useState(false);
    const [failed, setFailed] = useState(false);
    const [replyEmail, setReplyEmail] = useState('');
    const [badEmail, setBadEmail] = useState(false);
    const [noWords, setNoWords] = useState(false);

    // Each opening starts from the first type that fits where it was opened.
    useEffect(() => {
        if (isOpen) {
            setIssueType(firstType);
            setFailed(false);
            setBadEmail(false);
            setNoWords(false);
        }
    }, [isOpen, firstType]);

    // Counts openings and closings, so a reply can tell whether the form it was sent from is still the one showing.
    const openingRef = useRef(0);
    useEffect(() => { openingRef.current += 1; }, [isOpen]);

    // Send is disabled while sending, so the browser drops focus to the page body; after a refusal, put it where the visitor must act, once Send is enabled again.
    const [focusAfter, setFocusAfter] = useState<'email' | 'send' | null>(null);
    const emailRef = useRef<HTMLInputElement>(null);
    const sendRef = useRef<HTMLButtonElement>(null);
    useEffect(() => {
        if (!isOpen) { setFocusAfter(null); return; }
        if (focusAfter && !sending) {
            (focusAfter === 'email' ? emailRef : sendRef).current?.focus();
            setFocusAfter(null);
        }
    }, [focusAfter, sending, isOpen]);

    const boxRef = useDialogFocus<HTMLDivElement>(isOpen);

    if (!isOpen) return null;

    const wordsNeeded = NEEDS_WORDS.includes(issueType) && !hasContext;

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (sending) return;
        if (wordsNeeded && description.trim() === '') {
            setNoWords(true);
            return;
        }
        setSending(true);
        setFailed(false);
        setBadEmail(false);
        const opening = openingRef.current;
        const sentDescription = description;
        const sentReplyEmail = replyEmail;
        const result = await onSubmit(issueType, description, replyEmail);
        setSending(false);
        if (result === 'received') {
            // The reply may land in a later opening of the form: clear only what was sent, close only the same opening.
            setDescription(d => d === sentDescription ? '' : d);
            setReplyEmail(m => m === sentReplyEmail ? '' : m);
            if (openingRef.current === opening) onClose();
        } else if (result === 'invalid_reply_email') {
            // Nothing was stored; keep what they wrote and point at the address.
            setBadEmail(true);
            if (openingRef.current === opening) setFocusAfter('email');
        } else {
            // Keep what they wrote; say plainly that it did not arrive.
            setFailed(true);
            if (openingRef.current === opening) setFocusAfter('send');
        }
    };

    return (
        <div className="fixed inset-0 z-[200] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-200">
            {/* max-h-full + overflow-y-auto: on a short screen (a phone held sideways) the box scrolls, so Send can be reached. */}
            <div ref={boxRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="report-modal-title" className="bg-[#FFFDF5] w-full max-w-md max-h-full overflow-y-auto rounded-lg shadow-2xl border border-[#8D6E63] animate-in zoom-in-95 duration-200 outline-none">
                <div className="bg-[#EFEBE9] px-6 py-4 border-b border-[#D7CCC8] flex justify-between items-center">
                    <h3 id="report-modal-title" className="text-[#3E2723] font-bold uppercase tracking-wide">Write to us</h3>
                    <button onClick={onClose} aria-label="Close" title="Close" className="text-[#81645A] hover:text-[#3E2723] transition-colors">✕</button>
                </div>

                <form onSubmit={handleSubmit} className="p-6 space-y-4">
                    <div>
                        <p id="report-type-question" className="block text-xs font-bold uppercase text-[#5D4037] mb-2 tracking-wider">What's wrong?</p>
                        <div role="radiogroup" aria-labelledby="report-type-question" className="grid grid-cols-1 gap-2">
                            {types.map(type => (
                                <label key={type.id} className={`
                                    flex items-center p-3 rounded border cursor-pointer transition-all
                                    has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-[#8D6E63] has-[:focus-visible]:ring-offset-2
                                    ${issueType === type.id
                                        ? 'bg-[#5D4037] text-white border-[#3E2723] shadow-md'
                                        : 'bg-white text-[#5D4037] border-[#D7CCC8] hover:bg-[#D7CCC8]/20'
                                    }
                                `}>
                                    <input
                                        type="radio"
                                        name="issueType"
                                        value={type.id}
                                        checked={issueType === type.id}
                                        onChange={(e) => setIssueType(e.target.value)}
                                        className="sr-only"
                                    />
                                    <span className="text-sm font-serif">{type.label}</span>
                                </label>
                            ))}
                        </div>
                    </div>

                    <div>
                        <label htmlFor="report-message" className="block text-xs font-bold uppercase text-[#5D4037] mb-2 tracking-wider">Your message{wordsNeeded ? '' : ' (Optional)'}</label>
                        <textarea
                            id="report-message"
                            aria-invalid={noWords}
                            className="w-full p-3 border border-[#BCAAA4] rounded bg-white text-[#3E2723] placeholder-[#866C63] focus:outline-none focus:ring-2 focus:ring-[#8D6E63] focus:border-transparent font-serif shadow-inner resize-none h-24 text-sm"
                            placeholder="Tell us what happened, or what is on your mind..."
                            value={description}
                            maxLength={MAX_DETAILS}
                            onChange={(e) => { setDescription(e.target.value); setNoWords(false); }}
                        />
                        {noWords && wordsNeeded && (
                            <p role="alert" className="mt-1 text-sm text-red-800 font-serif">
                                Please write a few words, so we know what you would like to say.
                            </p>
                        )}
                    </div>

                    <div>
                        <label htmlFor="report-reply-email" className="block text-xs font-bold uppercase text-[#5D4037] mb-2 tracking-wider">Your email, if you would like a reply (Optional)</label>
                        <input
                            id="report-reply-email"
                            ref={emailRef}
                            type="email"
                            autoComplete="email"
                            className="w-full p-3 border border-[#BCAAA4] rounded bg-white text-[#3E2723] placeholder-[#866C63] focus:outline-none focus:ring-2 focus:ring-[#8D6E63] focus:border-transparent font-serif shadow-inner text-sm"
                            value={replyEmail}
                            maxLength={MAX_EMAIL}
                            aria-describedby="report-reply-email-note"
                            aria-invalid={badEmail}
                            onChange={(e) => { setReplyEmail(e.target.value); setBadEmail(false); }}
                        />
                        <p id="report-reply-email-note" className="mt-1 text-xs text-[#6D4C41] font-serif">
                            Used only to answer you about this message. It is stored with your message and shown to us
                            in our private Slack channel. It is never added to our email list.
                        </p>
                        {badEmail && (
                            <p role="alert" className="mt-1 text-sm text-red-800 font-serif">
                                That email address doesn't look right. Correct it, or leave it empty.
                            </p>
                        )}
                    </div>

                    <p className="text-xs text-[#6D4C41] font-serif">
                        With your message we also send the page you were on, the passage on screen, and your search,
                        if there are any{kind === 'after_failure' ? ', and the error message the failed search returned' : ''}.
                        Nothing else about you.
                    </p>

                    {failed && (
                        <p role="alert" className="text-sm text-red-800 font-serif">
                            Your message did not reach us. Please try again in a moment.
                        </p>
                    )}

                    <div className="flex justify-end gap-3 pt-2">
                        <button
                            type="button"
                            onClick={onClose}
                            className="px-4 py-2 rounded text-[#5D4037] hover:bg-[#D7CCC8]/30 font-serif text-sm"
                        >
                            Cancel
                        </button>
                        <button
                            type="submit"
                            ref={sendRef}
                            disabled={sending}
                            className="disabled:opacity-60 bg-wood text-gold px-6 py-2 rounded font-bold uppercase tracking-wide hover:bg-[#2D1B18] transition-colors shadow-md border border-[#2D1B18] text-sm"
                        >
                            {sending ? 'Sending…' : 'Send'}
                        </button>
                    </div>
                </form>
            </div>
        </div>
    );
};

export default ReportModal;
