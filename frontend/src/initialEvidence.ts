// Which evidence chunk the "Primary Source Evidence" pane opens on after a search.
// A failed answer (answer_unavailable) chose no passage, so the pane opens on none: showing the first
// retrieved chunk would present an unchosen chunk as the source. Otherwise the chunk the answer cited
// (firstCited), else the first retrieved.
export function initialEvidence<E>(
    data: { answer_unavailable?: boolean; evidence?: E[] | null },
    firstCited: E | undefined,
): E | null {
    if (data.answer_unavailable === true) return null;
    const evidence = data.evidence;
    if (!evidence || evidence.length === 0) return null;
    return firstCited || evidence[0];
}
