interface WelcomeProps {
    onAsk: (q: string) => void;
}

// The empty state: what the page says before any question is asked.
// It scrolls by itself because .content-wrapper-responsive clips, and the bottom padding lets its last
// line clear the search bar, which floats over the lower part of this pane.
export default function Welcome({ onAsk }: WelcomeProps) {
    return (
        <div className="flex-1 min-h-0 overflow-y-auto flex flex-col">
            <div className="my-auto pt-10 pb-24 md:pb-12 flex flex-col items-center text-center opacity-60">
                <div className="text-4xl text-[#D7CCC8] mb-4">❦</div>
                <h2 className="text-xl font-bold text-[#5D4037] mb-2 font-display italic">The Library is Open</h2>
                <p className="text-sm text-[#8D6E63] max-w-xs mx-auto mb-8 font-ui">
                    Ask Dr. Gill a question about scripture, theology, or the history of redemption.
                </p>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 w-full max-w-4xl px-4">
                    {[
                        { q: "What does Gill say about the Word of God?", label: "Theology" },
                        { q: "What does Gill say about baptism?", label: "Ecclesiology" },
                        { q: "What does Gill say about the Garden?", label: "Genesis" }
                    ].map((item) => (
                        <button
                            key={item.q}
                            onClick={() => onAsk(item.q)}
                            className="bg-white border border-[#E5E0D8] p-6 rounded-xl text-[#5D4037] hover:bg-[#FAF9F5] hover:border-[#D7CCC8] hover:shadow-md transition-all text-left group h-full flex flex-col justify-between shadow-[0_2px_8px_-2px_rgba(0,0,0,0.05)]"
                        >
                            <div>
                                <span className="text-[10px] uppercase tracking-widest font-ui text-[#A1887F] mb-2 block">{item.label}</span>
                                <span className="font-serif font-medium text-lg leading-snug block">{item.q}</span>
                            </div>
                            <div className="mt-4 flex justify-end">
                                <span className="text-[#D7CCC8] group-hover:text-[#8D6E63] transition-colors">→</span>
                            </div>
                        </button>
                    ))}
                </div>

                <p className="text-sm text-[#8D6E63] max-w-md mx-auto mt-8 px-4 font-ui">
                    Dr. Voluminous searches John Gill's <em>Exposition of the Entire Bible</em> and links its citations to scans of the printed pages. The index does not yet cover every book; the ones available now are listed below the search box.
                </p>
            </div>
        </div>
    );
}
