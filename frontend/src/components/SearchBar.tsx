import { useState, useEffect } from 'react';

// The search box keeps its own text. When the text lived in App, every letter typed redrew the whole page
// (the answer, the evidence pane, the gallery: about 340 components a keystroke once an answer is shown),
// which a visitor feels as lag on a slower phone. Only this box redraws now.
interface SearchBarProps {
    onSearch: (asked: string) => void;
    loading: boolean;
    // App counts the searches it starts. The box empties whenever that count moves, so it empties for a
    // search started from here and for one started elsewhere (an example question, Retry), as before.
    searchCount: number;
}

export default function SearchBar({ onSearch, loading, searchCount }: SearchBarProps) {
    const [query, setQuery] = useState("");

    useEffect(() => {
        setQuery("");
    }, [searchCount]);

    const submit = () => onSearch(query);

    return (
        <div role="search" className="max-w-3xl mx-auto shadow-[0_20px_40px_-12px_rgba(0,0,0,0.15)] rounded-full bg-white border border-[#E5E0D8]/50 p-1.5 flex items-center transition-all hover:shadow-[0_25px_50px_-12px_rgba(0,0,0,0.2)] pointer-events-auto ring-1 ring-[#E5E0D8]/50">
            <input
                className="flex-1 px-4 py-2 bg-transparent text-[#2C241B] placeholder-[#866C63] focus:outline-none font-ui text-sm sm:text-base leading-relaxed"
                placeholder="Ask a question..."
                aria-label="Ask a question"
                enterKeyHint="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                // Enter that confirms characters an input method is composing (Japanese, Chinese) is not a search;
                // Safari reports that Enter with isComposing false and keyCode 229.
                onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.nativeEvent.isComposing && e.keyCode !== 229) submit();
                }}
            />
            <button
                onClick={submit}
                disabled={loading}
                className="bg-[#2C241B] text-[#E6D5B8] px-6 py-2 rounded-full font-medium text-sm hover:bg-[#3E3226] disabled:opacity-50 transition-colors font-ui tracking-wide shadow-sm"
            >
                Search
            </button>
        </div>
    );
}
