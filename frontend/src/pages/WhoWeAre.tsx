import React from 'react';
import { WHO_WE_ARE as W, STAY_IN_TOUCH, type Linked } from '../content/whoWeAre';

interface WhoWeAreProps {
    onClose: () => void;
    onOpenDeclaration: () => void;
    onTellUs: () => void;
    // Supplied by the email-list and gathering pull requests; each link shows only when its flag is on
    // and its handler is given.
    onGetUpdates?: () => void;
    onJoinGathering?: () => void;
}

const linkClass = 'text-amber-800 hover:text-amber-600 hover:underline';
const buttonLinkClass = `${linkClass} bg-transparent border-0 p-0 cursor-pointer font-serif`;

// A value Chris has not supplied yet, shown in the words of his draft so the page cannot pass for finished.
const Placeholder: React.FC<{ text: string }> = ({ text }) => (
    <span className="bg-amber-100 text-amber-900 italic px-1 rounded" data-placeholder="true">{text}</span>
);

const External: React.FC<{ link: Linked }> = ({ link }) => (
    <a href={link.href} target="_blank" rel="noopener noreferrer" className={linkClass}>{link.text}</a>
);

const WhoWeAre: React.FC<WhoWeAreProps> = ({ onClose, onOpenDeclaration, onTellUs, onGetUpdates, onJoinGathering }) => {
    const showUpdates = STAY_IN_TOUCH.updatesSignup && !!onGetUpdates;
    const showGathering = STAY_IN_TOUCH.monthlyGathering && !!onJoinGathering;

    return (
        <div className="min-h-full bg-[#FDFBF7] text-[#3E2723] font-serif">
            <div className="sticky top-0 z-50 bg-[#FDFBF7] border-b border-[#D7CCC8] px-6 py-4 flex justify-between items-center shadow-sm">
                <h1 className="text-xl font-bold text-[#3E2723]">{W.title}</h1>
                <button onClick={onClose} className="text-[#8D6E63] hover:text-[#3E2723] text-sm font-bold px-3 py-1 bg-[#EFEBE9] rounded hover:bg-[#D7CCC8] transition-colors">
                    Close
                </button>
            </div>

            <div className="p-8">
                <div className="prose prose-brown prose-lg max-w-none text-[#3E2723] space-y-5">
                    <p>{W.intro}</p>

                    <p>
                        {W.reasonBefore}
                        {W.reason !== null ? W.reason : <Placeholder text={W.reasonPlaceholder} />}
                        {W.reasonAfter}
                    </p>

                    <p>
                        <strong>{W.believeLead}</strong> {W.believe}{' '}
                        <button type="button" onClick={onOpenDeclaration} className={buttonLinkClass}>{W.readDeclaration}</button>
                    </p>

                    <p>
                        <strong>{W.churchLead}</strong> {W.churchBefore}<External link={W.church} />{W.churchAfter}
                    </p>

                    <p>
                        <strong>{W.printLead}</strong> {W.print}
                    </p>

                    <p>
                        <strong>{W.writeLead}</strong> {W.writeBefore}
                        {W.writeAddress !== null
                            ? <a href={`mailto:${W.writeAddress}`} className={linkClass}>{W.writeAddress}</a>
                            : <Placeholder text={W.writeAddressPlaceholder} />}
                        {W.writeAfter}
                    </p>

                    {(showUpdates || showGathering) && (
                        <p>
                            <strong>{W.stayLead}</strong>{' '}
                            {showUpdates && (
                                <button type="button" onClick={onGetUpdates} className={buttonLinkClass}>{W.getUpdates}</button>
                            )}
                            {showUpdates && showGathering && ' · '}
                            {showGathering && (
                                <button type="button" onClick={onJoinGathering} className={buttonLinkClass}>{W.joinGathering}</button>
                            )}
                        </p>
                    )}

                    <p className="text-base text-[#5D4037]">
                        {W.mistakeBefore}
                        <button type="button" onClick={onTellUs} className={buttonLinkClass}>{W.tellUs}</button>
                        {W.builtBy}<External link={W.builder} />{W.builtByEnd}
                    </p>
                </div>
            </div>
        </div>
    );
};

export default WhoWeAre;
