import React from 'react';
import UpdatesBox from './UpdatesBox';
import { GATHERING, nextGathering, formatGathering } from '../content/gathering';

// The monthly gathering block: the next date and a sign-up.  It renders nothing when no future date is set
// (frontend/src/content/gathering.ts), so a page can include it before the first date exists.
// The call link is never shown here; it goes by email only to those who sign up.

const GatheringBlock: React.FC = () => {
    const next = nextGathering(new Date());
    if (!next) return null;

    return (
        <section aria-labelledby="gathering-heading" className="space-y-3 border border-[#D7CCC8] rounded-lg bg-[#FFFDF5] p-5">
            <h2 id="gathering-heading" className="text-[#3E2723] font-serif font-bold text-lg">Monthly gathering</h2>
            <p className="text-[#3E2723] font-serif">
                Next: <strong>{formatGathering(next)}</strong>, for about {GATHERING.durationMinutes} minutes, online.
            </p>
            <p className="text-sm text-[#5D4037] font-serif">
                Sign up and we will email you the link to join. The link goes only to those who sign up.
            </p>
            <UpdatesBox list="gathering" closedNote="Sign-up for the gathering isn't open right now. Please check back later." />
        </section>
    );
};

export default GatheringBlock;
