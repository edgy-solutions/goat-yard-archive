import React, { useEffect, useState } from 'react';

// Where the report was made from; the server accepts exactly these (worker/feedback.js CONTEXTS).
export type ReportContextKind = 'answer' | 'before_search' | 'after_failure' | 'who_we_are';

interface ReportModalProps {
    isOpen: boolean;
    kind: ReportContextKind;
    onClose: () => void;
    // Resolves true only when the server confirmed the report was received.
    onSubmit: (issueType: string, description: string) => Promise<boolean>;
}

const ANSWER_TYPES = [
    { id: 'hallucination', label: 'Hallucination / Incorrect Info' },
    { id: 'bad_citation', label: 'Bad Citation / Wrong Page' },
    { id: 'formatting', label: 'Formatting Issue' },
];
const SITE_TYPE = { id: 'site_problem', label: "The site isn't working" };
const OTHER_TYPE = { id: 'other', label: 'Other' };
const MAX_DETAILS = 4000;

const ReportModal: React.FC<ReportModalProps> = ({ isOpen, kind, onClose, onSubmit }) => {
    const types = (kind === 'answer' || kind === 'who_we_are') ? [...ANSWER_TYPES, SITE_TYPE, OTHER_TYPE] : [SITE_TYPE, OTHER_TYPE];
    const firstType = types[0].id;
    const [issueType, setIssueType] = useState(firstType);
    const [description, setDescription] = useState('');
    const [sending, setSending] = useState(false);
    const [failed, setFailed] = useState(false);

    // Each opening starts from the first type that fits where it was opened.
    useEffect(() => {
        if (isOpen) {
            setIssueType(firstType);
            setFailed(false);
        }
    }, [isOpen, firstType]);

    if (!isOpen) return null;

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (sending) return;
        setSending(true);
        setFailed(false);
        const ok = await onSubmit(issueType, description);
        setSending(false);
        if (ok) {
            setDescription('');
            onClose();
        } else {
            // Keep what they wrote; say plainly that it did not arrive.
            setFailed(true);
        }
    };

    return (
        <div className="fixed inset-0 z-[200] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-200">
            <div className="bg-[#FFFDF5] w-full max-w-md rounded-lg shadow-2xl border border-[#8D6E63] overflow-hidden animate-in zoom-in-95 duration-200">
                <div className="bg-[#EFEBE9] px-6 py-4 border-b border-[#D7CCC8] flex justify-between items-center">
                    <h3 className="text-[#3E2723] font-bold uppercase tracking-wide">Report Issue</h3>
                    <button onClick={onClose} className="text-[#8D6E63] hover:text-[#3E2723] transition-colors">✕</button>
                </div>

                <form onSubmit={handleSubmit} className="p-6 space-y-4">
                    <div>
                        <label className="block text-xs font-bold uppercase text-[#5D4037] mb-2 tracking-wider">What's wrong?</label>
                        <div className="grid grid-cols-1 gap-2">
                            {types.map(type => (
                                <label key={type.id} className={`
                                    flex items-center p-3 rounded border cursor-pointer transition-all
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
                                        className="hidden"
                                    />
                                    <span className="text-sm font-serif">{type.label}</span>
                                </label>
                            ))}
                        </div>
                    </div>

                    <div>
                        <label className="block text-xs font-bold uppercase text-[#5D4037] mb-2 tracking-wider">Details (Optional)</label>
                        <textarea
                            className="w-full p-3 border border-[#BCAAA4] rounded bg-white text-[#3E2723] placeholder-[#A1887F] focus:outline-none focus:ring-2 focus:ring-[#8D6E63] focus:border-transparent font-serif shadow-inner resize-none h-24 text-sm"
                            placeholder="Tell us more about what happened..."
                            value={description}
                            maxLength={MAX_DETAILS}
                            onChange={(e) => setDescription(e.target.value)}
                        />
                    </div>

                    {failed && (
                        <p role="alert" className="text-sm text-red-800 font-serif">
                            Your report did not reach us. Please try again in a moment.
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
                            disabled={sending}
                            className="disabled:opacity-60 bg-wood text-gold px-6 py-2 rounded font-bold uppercase tracking-wide hover:bg-[#2D1B18] transition-colors shadow-md border border-[#2D1B18] text-sm"
                        >
                            {sending ? 'Sending…' : 'Submit Report'}
                        </button>
                    </div>
                </form>
            </div>
        </div>
    );
};

export default ReportModal;
