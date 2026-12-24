import React from 'react';
import { DECLARATION } from '../content/declaration';

interface DeclarationProps {
    onClose: () => void;
    onBack: () => void;
}

const Declaration: React.FC<DeclarationProps> = ({ onClose, onBack }) => {
    return (
        <div className="min-h-full bg-[#FDFBF7] text-[#3E2723] font-serif">
            <div className="sticky top-0 z-50 bg-[#FDFBF7] border-b border-[#D7CCC8] px-6 py-4 flex justify-between items-center shadow-sm gap-4">
                <h1 className="text-xl font-bold text-[#3E2723]">{DECLARATION.title}</h1>
                <div className="flex gap-2">
                    <button onClick={onBack} className="text-[#8D6E63] hover:text-[#3E2723] text-sm font-bold px-3 py-1 bg-[#EFEBE9] rounded hover:bg-[#D7CCC8] transition-colors">
                        Back
                    </button>
                    <button onClick={onClose} className="text-[#8D6E63] hover:text-[#3E2723] text-sm font-bold px-3 py-1 bg-[#EFEBE9] rounded hover:bg-[#D7CCC8] transition-colors">
                        Close
                    </button>
                </div>
            </div>

            <div className="p-8">
                <div className="prose prose-brown prose-lg max-w-none text-[#3E2723] space-y-4">
                    {DECLARATION.paragraphs !== null
                        ? DECLARATION.paragraphs.map((p, i) => <p key={i} className="whitespace-pre-line">{p}</p>)
                        : (
                            <p>
                                <span className="bg-amber-100 text-amber-900 italic px-1 rounded" data-placeholder="true">
                                    {DECLARATION.placeholder}
                                </span>
                            </p>
                        )}
                </div>
            </div>
        </div>
    );
};

export default Declaration;
