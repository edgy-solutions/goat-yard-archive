import React from 'react';
import UpdatesBox from '../components/UpdatesBox';
import GatheringBlock from '../components/GatheringBlock';

interface UpdatesProps {
    onClose: () => void;
}

const Updates: React.FC<UpdatesProps> = ({ onClose }) => {
    return (
        <div className="relative bg-[#FFFDF5] min-h-full">
            <div className="sticky top-0 z-10 bg-[#EFEBE9] px-6 py-4 border-b border-[#D7CCC8] flex justify-between items-center shadow-sm">
                <h1 className="text-[#3E2723] font-serif font-bold text-xl uppercase tracking-wide">Email Updates</h1>
                <button
                    onClick={onClose}
                    className="text-[#8D6E63] hover:text-[#3E2723] flex items-center gap-2 font-bold px-3 py-1 rounded hover:bg-[#D7CCC8]/30 transition-colors"
                    title="Close"
                >
                    <span className="text-lg">✕</span>
                    <span className="text-sm uppercase tracking-wider">Close</span>
                </button>
            </div>

            <div className="max-w-xl mx-auto px-6 py-12 space-y-6">
                <p className="text-[#3E2723] font-serif">
                    Leave your email address and we will write when there is news about the library.
                    We send a confirmation email first; nothing more comes unless you confirm.
                </p>
                <UpdatesBox list="updates" closedNote="Email sign-up isn't open right now. Please check back later." />
                <GatheringBlock />
            </div>
        </div>
    );
};

export default Updates;
