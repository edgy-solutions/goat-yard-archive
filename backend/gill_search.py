
import asyncio
import os
import re
import json
import logging
import time
import litellm
import weaviate
import weaviate.classes as wvc
from typing import List, Dict, Any, Optional
from langfuse import observe
from .bible_mapping import BIBLE_BOOK_MAP
from .verse_ref_query import parse_verse_query, verse_sort_key
from .sid_collisions import disambiguate_sentence_ids
from . import printed_pages
from . import weaviate_copies
import httpx

# Per-attempt limits on the API's own call to LiteLLM (ruling 20f). Without
# them a hung or unreachable LiteLLM holds a search for the client default
# (600 s). The litellm SDK in uv.lock (1.82.0) makes 3 attempts per call
# whatever max_retries says (measured on loopback, 20 Dec 2026), each on a new
# connection, so the worst case is about 3 x these plus backoff. CONNECT is
# what bounds a dead node (SYNs unanswered); READ must exceed the proxy's own
# per-server timeout plus one normal embedding, so the proxy can fail over to
# its backup server inside one attempt. PROVISIONAL until the load leg is
# scored; the chart sets both explicitly.
EMBED_CONNECT_TIMEOUT_S = float(os.getenv("LITELLM_EMBED_CONNECT_TIMEOUT_S", "3"))
EMBED_READ_TIMEOUT_S = float(os.getenv("LITELLM_EMBED_READ_TIMEOUT_S", "40"))
from .collection_names import (
    CHUNK_ENV, ENTITY_ENV, CollectionSettingError, collection_names)
from .sentence_citation import add_sentence_citations

# A ceiling, not a budget: a direct lookup reads pages of page_size objects
# until a page comes back short, and stops at this ceiling.
DIRECT_LOOKUP_MAX_OBJECTS = 2000


async def fetch_direct_all(query, ref_filter, page_size, max_objects, **kwargs):
    """Read every object matching ref_filter, page by page.

    Returns (objects, complete). complete is False only when the collected
    count reached max_objects and one more probe fetch (limit=1 at offset
    max_objects) still found an object. Repeated objects (same uuid, which
    offset paging can produce when the corpus changes mid-lookup) are dropped,
    keeping the first.
    """
    if page_size < 1:
        raise ValueError("page_size must be >= 1, got %r" % (page_size,))
    collected = []
    seen = set()
    dropped = 0
    complete = True
    offset = 0
    while True:
        response = await query.fetch_objects(
            filters=ref_filter, limit=page_size, offset=offset, **kwargs)
        page = list(response.objects)
        for obj in page:
            if obj.uuid in seen:
                dropped += 1
            else:
                seen.add(obj.uuid)
                collected.append(obj)
        if len(page) < page_size:
            break
        if len(collected) >= max_objects:
            probe = await query.fetch_objects(
                filters=ref_filter, limit=1, offset=max_objects, **kwargs)
            complete = not list(probe.objects)
            break
        offset += page_size
    if dropped:
        print("[J1] dropped %d repeated object(s) across pages" % dropped)
    # A short last page can still carry the count past the ceiling (98 read,
    # then a short page of 5 with max 100): the trim below drops objects, so
    # the lookup is not complete.
    if len(collected) > max_objects:
        complete = False
    return collected[:max_objects], complete


def chunk_return_properties(has_position: bool) -> list:
    """Properties fetched for a CommentaryChunk. position_on_page (J2) is
    named only when the collection has it: Weaviate refuses a query that names
    a property the collection lacks."""
    props = ["content", "verse_ref", "page_number"]
    if has_position:
        props.append("position_on_page")
    props += ["volume", "scan_json", "footnotes", "sentence_data", "lemma"]
    return props


class GillSearchEngine:
    # J2: how long a "no" from _has_position_on_page stands before the copies
    # are read again (a failed read, or a collection loaded again later).
    POSITION_RECHECK_S = 300.0

    def __init__(self):
        headers = {}
        if os.getenv("OPENROUTER_API_KEY"):
            headers["X-OpenAI-Api-Key"] = os.getenv("OPENROUTER_API_KEY")

        # ADR-0016 option 1 (0.4.0): an ordered list of copies, one retry on the
        # next copy when the active one cannot be reached. With WEAVIATE_COPIES
        # unset this is the one copy WEAVIATE_URL names, parsed as before.
        addresses = weaviate_copies.copies_from_env(os.environ)
        for a in addresses:
            if a.local:
                print("Connecting to Weaviate Local")
            else:
                print(f"Weaviate copy {a.name}: HTTP:{a.http_host}:{a.http_port} / gRPC:{a.grpc_host}:{a.grpc_port}")
        self.copies = weaviate_copies.CopySet(
            addresses, lambda a: weaviate_copies.make_async_client(a, headers))
        # Handles that route every call through the copies. They exist before
        # connect(), so a copy that comes up after a failed start is used then.
        self.chunks = weaviate_copies.CollectionOnCopies(self.copies, "CommentaryChunk")
        self.entities = weaviate_copies.CollectionOnCopies(self.copies, "TheologicalEntity")

    async def connect(self):
        # Names first: a refused setting stops start-up before any connection.
        chunk_name, entity_name = collection_names(os.environ)
        print(f"Weaviate collections: chunks={chunk_name} entities={entity_name}")
        # The handles take the configured names before any copy is reached, so
        # a copy that comes up after a failed start serves the same names.
        self.chunks = weaviate_copies.CollectionOnCopies(self.copies, chunk_name)
        self.entities = weaviate_copies.CollectionOnCopies(self.copies, entity_name)
        self._has_position = None  # new collection handles: check the property again
        await self.copies.connect()
        # Weaviate's collections.get is lazy, so a typo would start fine and
        # fail on every search. Check existence and the mentions_entity link,
        # only when a name was set, on every copy that connected: a backup
        # without the collection, or with its link aimed elsewhere, would fail
        # or return wrong entities after a switch-over. A copy that was down at
        # start is checked for neither.
        #
        # A plain fault on one copy (an exists() that raises or times out) is
        # not a setting error, and the API's start-up prints it and goes on
        # serving. So it must not stop the other copies being checked: they
        # serve too. The first such fault is raised after every copy has been
        # checked, and only if no copy gave a setting error. The faulted copy
        # itself stays unchecked, like a copy that was down at start.
        if CHUNK_ENV in os.environ or ENTITY_ENV in os.environ:
            fault = None
            for address, client in self.copies.connected_clients():
                try:
                    await self._check_copy(address, client, chunk_name, entity_name)
                except CollectionSettingError:
                    raise
                except Exception as exc:
                    if fault is None:
                        fault = exc
            if fault is not None:
                raise fault

    async def _check_copy(self, address, client, chunk_name, entity_name):
        """Both collections exist on this copy and the chunk collection's link
        aims at the entity collection; else CollectionSettingError. A plain
        fault in exists() propagates as itself."""
        for var, name in ((CHUNK_ENV, chunk_name), (ENTITY_ENV, entity_name)):
            if not await asyncio.wait_for(
                    client.collections.exists(name), self.copies.deadline_s):
                how = "set by %s" % var if var in os.environ else (
                    "the default, as %s is unset" % var)
                raise CollectionSettingError(
                    "collection %r (%s) does not exist in Weaviate copy %s"
                    % (name, how, address.name))
        # A chunk collection whose link aims at another entity
        # collection would start fine and return the wrong entities.
        try:
            chunk_cfg = await asyncio.wait_for(
                client.collections.get(chunk_name).config.get(),
                self.copies.deadline_s)
            targets = [list(ref.target_collections) for ref in chunk_cfg.references
                       if ref.name == "mentions_entity"]
        except Exception as exc:
            # type name only: the message must not quote the exception
            raise CollectionSettingError(
                "collection %r in Weaviate copy %s: its mentions_entity "
                "link could not be verified (%s); refusing to start"
                % (chunk_name, address.name, type(exc).__name__)) from None
        if targets != [[entity_name]]:
            raise CollectionSettingError(
                "collection %r in Weaviate copy %s: its mentions_entity "
                "link aims at %r, but the entity collection is %r "
                "(%s / %s); refusing to start"
                % (chunk_name, address.name, targets, entity_name,
                   CHUNK_ENV, ENTITY_ENV))

    async def close(self):
        await self.copies.close()

    async def _has_position_on_page(self) -> bool:
        """Does every connected copy of the CommentaryChunk collection have
        position_on_page? Cached per set of connected copies; never raises.
        A "yes" stands while that set is unchanged. A "no" (a copy lacks the
        property, or its read failed) stands for POSITION_RECHECK_S seconds,
        then the copies are read again.

        Limits: a copy that first connects inside a search (CopySet.run
        connects lazily) was not checked; if it lacks the property, that one
        search fails, and the next search sees the changed set of copies and
        checks again. CopySet never drops a copy from the connected set, so a
        dead copy keeps the answer "no" (each recheck fails on it)."""
        try:
            connected = self.copies.connected_clients()
            key = tuple(address.name for address, _ in connected)
            now = time.monotonic()
            cached = getattr(self, "_has_position", None)
            if cached is not None and cached[0] == key and (
                    cached[1] or now - cached[2] < self.POSITION_RECHECK_S):
                return cached[1]
            if not connected:
                print("[J2] no Weaviate copy connected; not requesting "
                      "position_on_page")
                return False
            found = True
            for address, client in connected:
                try:
                    cfg = await asyncio.wait_for(
                        client.collections.get(self.chunks.name).config.get(),
                        self.copies.deadline_s)
                    names = {p.name for p in cfg.properties}
                    if "position_on_page" not in names:
                        found = False
                        print("[J2] copy %s: %s has no position_on_page; "
                              "same-page order unknown, checked again in "
                              "%d s" % (address.name, self.chunks.name,
                                        self.POSITION_RECHECK_S))
                except Exception as e:
                    found = False
                    print("[J2] copy %s: could not read the properties of %s "
                          "(%s); not requesting position_on_page"
                          % (address.name, self.chunks.name,
                             type(e).__name__))
            self._has_position = (key, found, now)
            return found
        except Exception as e:
            print("[J2] could not check position_on_page (%s); not "
                  "requesting it" % type(e).__name__)
            return False

    @observe(as_type="span", name="embedding-generation")
    async def _get_embedding(self, text: str) -> List[float]:
        import litellm
        import time
        
        t0 = time.perf_counter()
        api_base = os.getenv("LITELLM_PROXY_URL", "http://localhost:4000")
        
        try:
            response = await litellm.aembedding(
                model="openai/qwen3-embedding",
                api_key="anything",
                input=[text],
                api_base=api_base,
                timeout=httpx.Timeout(EMBED_READ_TIMEOUT_S, connect=EMBED_CONNECT_TIMEOUT_S),
                metadata={
                    "generation_name": "gill-search-query",
                    "environment": os.getenv("APP_ENV", "development")
                }
            )
            t1 = time.perf_counter()
            print(f"[TIMING] Embedding via LiteLLM: {t1-t0:.3f}s")
            return response.data[0]['embedding']
        except Exception as e:
            logging.error(f"LiteLLM Gateway Failure: {e}")
            raise Exception("Theology Vector Engine is currently offline")

    async def extract_potential_entities(self, query: str) -> List[str]:
        """
        Identify potential entities in the query.
        Look for words that match entities in the DB, handling case sensitivity.
        """
        # Capture all word sequences (potential names)
        # We'll split by spaces and check grams or just individual keys.
        # Simplest approach: Check title-cased words from query.
        
        words = re.findall(r'\b[a-z]+\b', query, re.IGNORECASE)
        verified_entities = []
        
        for w in words:
            if len(w) < 3: continue
            
            # Check original and title-cased (e.g. "abraham" -> "Abraham")
            candidates = set([w, w.capitalize(), w.lower()])
            
            for cand in candidates:
                try:
                    # We accept partial match or exact match? Exact is safer for "Name" lookup.
                    # Using LIKE or EQUAL
                    response = await self.entities.query.fetch_objects(
                        filters=wvc.query.Filter.by_property("name").equal(cand),
                        limit=1
                    )
                    if response.objects:
                        # Found one! Use the stored name (correct casing)
                        stored_name = response.objects[0].properties.get("name")
                        if stored_name and stored_name not in verified_entities:
                            verified_entities.append(stored_name)
                except Exception as e:
                    pass
        
        return verified_entities

    async def search_gill(
        self,
        query: str,
        entities: List[str] = None,
        limit: int = 5,
        volume_filter: int = None,
        original_query: str = None,
        _debug_capture: dict = None,
        ref_order_out: list = None,
    ) -> List[Dict[str, Any]]:
        """
        Perform Hybrid Search + Graph Boost.

        `query` is the BAML-expanded search text. `original_query` is the user's
        literal words. Both contribute to BOTH the BM25 side and the dense vector
        side of the hybrid so that rare keywords (e.g. "scapegoat", "Logos") survive
        even when BAML's synonym expansion replaced them with broader paraphrases.
        Entity names are added ONLY to the BM25 side — repeating entity tokens in
        the embedding input dilutes the dense vector's semantic signal.
        """
        print(f"Searching for: {query}")

        # 1. Entity Extraction (Fallback if not provided)
        detected_entities = entities if entities is not None else await self.extract_potential_entities(query)
        print(f"Detected entities: {detected_entities}")

        # 2. Build search inputs.
        # BM25 string: original_query + BAML expansion + entity names. Entity names
        # belong here because they boost via the `entities^3` query property.
        # Embedding input: original_query + BAML expansion (NO entity names). The
        # user's literal words give the dense vector a rare-keyword anchor; BAML's
        # expansion gives it paraphrase coverage.
        original_clean = original_query.strip() if original_query else ""
        include_original = bool(original_clean) and original_clean != query.strip()

        bm25_parts = []
        if include_original:
            bm25_parts.append(original_clean)
        bm25_parts.append(query)
        if detected_entities:
            bm25_parts.append(" ".join(detected_entities))
        enhanced_query = " ".join(bm25_parts)
        if len(bm25_parts) > 1:
            print(f"Enhanced query for boost: {enhanced_query}")

        embed_parts = []
        if include_original:
            embed_parts.append(original_clean)
        embed_parts.append(query)
        embedding_input = " ".join(embed_parts)
        query_vector = await self._get_embedding(embedding_input)

        if _debug_capture is not None:
            import hashlib as _h
            _debug_capture["embedding_input"] = embedding_input
            _debug_capture["enhanced_query"] = enhanced_query
            vec_for_hash = list(query_vector) if query_vector is not None else []
            _debug_capture["embedding_hash"] = _h.sha256(
                json.dumps(vec_for_hash).encode()
            ).hexdigest()[:16]
            _debug_capture["embedding_first_5"] = (
                [round(float(x), 8) for x in vec_for_hash[:5]] if vec_for_hash else []
            )
            _debug_capture["embedding_len"] = len(vec_for_hash)

        weaviate_filters = None
        if volume_filter:
            weaviate_filters = wvc.query.Filter.by_property("volume").equal(volume_filter)
        
        # 2b. Verse Reference Detection (Exact Lookup).
        # Run the regex on the ORIGINAL user query, not the BAML expansion.
        # BAML often adds synonyms like "Leviticus 16" to broaden BM25 recall, and
        # those should be treated as search hints (keyword material), not as a
        # navigation signal that switches us to direct verse lookup. The user
        # knows when they're typing a verse reference.
        #
        # 2026-06-21: switched from re.search to re.fullmatch. The previous
        # search-anywhere behavior matched verse refs embedded INSIDE question
        # text (e.g. "Why did God have Ishmael circumcised when (according to
        # Genesis 17:19-21)...") and triggered direct-verse-lookup mode,
        # starving retrieval to the 3 sentences of that one verse. Sophisticated
        # users who cite the verse they're asking about — the Puritan Board
        # audience — were the worst affected. fullmatch only fires on bare
        # verse-ref queries; embedded refs fall through to hybrid retrieval.
        ref_source = original_query if original_query and original_query.strip() else query
        # D-010, 2026-11-29. The parse moved to backend/verse_ref_query.py,
        # where it is a pure function with a born-test and seven mutation arms
        # -- gill_search cannot be imported without a Weaviate client, so a
        # parse living here could only be tested through the thing it is meant
        # to constrain.
        #
        # It returns THREE outcomes where this code had two:
        #   None          not a bare reference -> hybrid retrieval, unchanged.
        #                 The 2026-06-21 fullmatch behaviour is preserved and
        #                 has its own mutation arm.
        #   VerseQuery    serve these exact refs, in this order. One verse, or
        #                 a range inside one chapter.
        #   raises        VerseQueryRefused -- a reference this release does
        #                 not serve, carrying a message for the reader.
        #
        # The third outcome is the point. "num 6" used to take the None path by
        # accident: it satisfied the old regex, became the equality filter
        # "NUMBERS 6", matched nothing because every chunk is "NUMBERS 6:4",
        # and fell through to hybrid. Measured on gya-test 2026-11-29 that
        # returned twelve chunks from eight OTHER books and refused: true,
        # which reads to the user as "Gill has nothing on this". The refusal is
        # allowed to propagate to the caller on purpose.
        verse_query = parse_verse_query(ref_source)

        import time
        t_weaviate_start = time.perf_counter()
        has_position = await self._has_position_on_page()

        async def _do_hybrid():
            return await self.chunks.query.hybrid(
                query=enhanced_query,
                vector=query_vector,
                alpha=0.35,
                query_properties=["content", "verse_ref", "entities^3"],
                filters=weaviate_filters,
                limit=limit,
                return_properties=chunk_return_properties(has_position),
                return_references=[wvc.query.QueryReference(link_on="mentions_entity")],
                return_metadata=wvc.query.MetadataQuery(score=True, explain_score=True)
            )

        used_hybrid_fallback = False
        ref_order = []
        if verse_query is not None:
            ref_order = list(verse_query.refs)
            # Handed BACK to the caller through a list it owns, one per
            # request. An attribute on the engine would be shared by every
            # concurrent request on this process, so two users asking at once
            # could sort each other's results.
            if ref_order_out is not None:
                ref_order_out.extend(ref_order)
            print("Detected verse reference(s): %s" % ", ".join(ref_order))

            if len(ref_order) == 1:
                ref_filter = wvc.query.Filter.by_property("verse_ref").equal(
                    ref_order[0])
            else:
                # any_of over exact equals, NOT contains_any. verse_ref is a
                # text property, so contains_any token-matches: asking for
                # "NUMBERS 6:4" that way also returns 6:40 through 6:49.
                ref_filter = wvc.query.Filter.any_of([
                    wvc.query.Filter.by_property("verse_ref").equal(r)
                    for r in ref_order
                ])

            # Since F27/F28 a verse may have several chunks (it was one per
            # verse on the 2026-11-29 gya-test corpus), so a range of N
            # verses can hold more than N objects. The lookup therefore reads
            # pages until one comes back short, instead of trusting one fetch
            # of a guessed size.
            direct_limit = max(limit, len(ref_order))

            print("Executing Direct Lookup for %d ref(s), page size %d"
                  % (len(ref_order), direct_limit))
            direct_objects, direct_complete = await fetch_direct_all(
                self.chunks.query,
                ref_filter,
                page_size=direct_limit,
                max_objects=DIRECT_LOOKUP_MAX_OBJECTS,
                return_properties=chunk_return_properties(has_position),
                return_references=[wvc.query.QueryReference(link_on="mentions_entity")]
            )
            print("[J1] direct lookup read %d object(s), complete=%s"
                  % (len(direct_objects), direct_complete))
            if not direct_complete:
                print("[J1] ERROR direct lookup stopped at the ceiling of %d "
                      "objects; missing verses will not be reported as silent"
                      % DIRECT_LOOKUP_MAX_OBJECTS)
            if _debug_capture is not None:
                _debug_capture["direct_lookup_complete"] = direct_complete
            result_objects = direct_objects

            # The old "safety net" fell back to hybrid whenever the exact
            # lookup came back empty, and its comment claimed the user "still
            # gets relevant content instead of an empty response". Measured,
            # that was false: for "num 6" the user got eight unrelated books
            # and a refusal. It only ever fired for the chapter-only case,
            # which verse_ref_query now refuses by name, so what is left is a
            # real absence -- Gill does not comment on every verse. An absence
            # is reported, never papered over with unrelated retrieval.
            if not result_objects:
                print("Direct lookup empty for %s -- no Gill commentary on "
                      "these verses. NOT falling back to hybrid: a reference "
                      "query that found nothing is an absence, and hybrid "
                      "would answer a question nobody asked."
                      % ", ".join(ref_order))
        else:
            response = await _do_hybrid()
            result_objects = response.objects
            if _debug_capture is not None:
                _debug_capture["direct_lookup_complete"] = True

        t_weaviate_end = time.perf_counter()
        print(f"[TIMING] Weaviate query: {t_weaviate_end-t_weaviate_start:.3f}s")

        # Post-filter target: only enforce strict verse-ref equality when we
        # actually ran the direct-lookup path (not when we fell back to hybrid,
        # since hybrid returns related per-verse chunks like "LEVITICUS 16:9"
        # that we WANT to keep for a chapter-only query like "Leviticus 16").
        # A SET now, because a range has more than one legitimate ref. Still
        # only enforced on the direct-lookup path, for the reason the original
        # comment gives.
        if ref_order and not used_hybrid_fallback:
            target_refs = set(ref_order)
        else:
            target_refs = None

        results = []
        for obj in result_objects:
            # Post-filter for Exact Reference Match (if active)
            extracted_ref = obj.properties.get("verse_ref")
            
            if target_refs is not None:
                if extracted_ref not in target_refs:
                     continue

            # Parse scan_json safety
            scan_box = None
            if obj.properties.get("scan_json"):
                try:
                    scan_box = json.loads(obj.properties["scan_json"])
                except:
                    pass
            
            # Extract referenced entities
            entity_names = []
            if obj.references and "mentions_entity" in obj.references:
                # Safe access for v4 client
                ref_val = obj.references["mentions_entity"]
                if hasattr(ref_val, 'objects'):
                    for ref_obj in ref_val.objects:
                       name = ref_obj.properties.get("name")
                       if name:
                           entity_names.append(name)
            
            # Deduplicate
            entity_names = list(set(entity_names))

            # Format output
            # Format output
            # DEBUG KEYS
            print(f"DEBUG: Chunk keys: {list(obj.properties.keys())}")
            vol_val = obj.properties.get('volume')
            page_val = obj.properties.get('page_number')
            try:
                if vol_val is not None: vol_val = int(vol_val)
                if page_val is not None: page_val = int(page_val)
            except:
                pass

            # Parse sentence_data (JSON blob)
            s_data = []
            if obj.properties.get("sentence_data"):
                try:
                    s_data = json.loads(obj.properties["sentence_data"])
                except:
                    pass
            s_data = add_sentence_citations(s_data, vol_val)  # F45

            results.append({
                "chunk_id": str(obj.uuid),
                "position_on_page": obj.properties.get("position_on_page"),
                "sentence_data": s_data,
                "content": obj.properties.get("content"),
                "verse_ref": extracted_ref,
                # D-009. `citation` carries the PRINTED page, or no page
                # number at all for a leaf that has none. `page` stays the scan
                # FILE page: the scan URL and the gallery element ids resolve
                # from it. The two numbers travel under distinct names so no
                # consumer has to do the arithmetic at the call site.
                "citation": printed_pages.citation(vol_val, page_val),
                "vol": vol_val,
                "page": page_val,
                "printed_page": printed_pages.printed_page(vol_val, page_val),
                "printed_page_basis": printed_pages.resolve(
                    vol_val, page_val).basis,
                "scan": scan_box,
                "footnotes": obj.properties.get("footnotes", []),
                "entities": entity_names,
                "lemma": obj.properties.get("lemma"),
                "score": obj.metadata.score if (obj.metadata and obj.metadata.score is not None) else 1.0 # Boost score for lookup
            })

        # Verse order is decided HERE as well as in main.py's determinism
        # sort. Measured on gya-test 2026-11-29: the patched direct lookup
        # for "num 6:4-5" returned NUMBERS 6:5 before NUMBERS 6:4, because
        # fetch_objects returns objects in its own order. main.py sorts, so
        # the API was already right -- but this function's contract is "each
        # verse in order", and any other caller would have got Weaviate's
        # order. One rule (verse_sort_key) at both layers: it is stable, so
        # main.py's sort re-affirms this one instead of competing with it.
        if ref_order and not used_hybrid_fallback:
            results.sort(
                key=lambda c: verse_sort_key(c.get("verse_ref") or "",
                                             ref_order))

        # F44: two chunks with one label carry identical sentence ids; give
        # each colliding chunk ids of its own before anyone keys on them.
        results = disambiguate_sentence_ids(results)
        return results

    async def get_available_books(self) -> List[str]:
        """Fetch distinct books from the database."""
        try:
            # Aggregate distinct 'book' values
            # Using Weaviate v4 syntax
            response = await self.chunks.aggregate.over_all(group_by="book")
            books = []
            if response.groups:
                for grp in response.groups:
                    val = grp.grouped_by.value
                    if val:
                        books.append(val.title()) # normalize case
            
            return sorted(list(set(books)))
        except Exception as e:
            print(f"Error fetching books: {e}")
            # Fallback if aggregation fails or not supported on this version yet
            return ["Genesis", "Matthew"]

    # Common English stopwords / interrogatives that should never trigger a substring
    # entity lookup (otherwise "how" matches "Howe", "are" matches "Aaron", etc.).
    _ENTITY_LOOKUP_STOPWORDS = {
        "how", "many", "what", "when", "where", "which", "who", "whom", "why",
        "the", "and", "are", "was", "were", "for", "with", "that", "this",
        "from", "did", "does", "have", "has", "had", "been", "into", "out",
        "over", "than", "then", "there", "their", "they", "them", "those",
        "these", "your", "yours", "you", "his", "her", "him", "she", "all",
        "any", "one", "two", "but", "not", "can", "will", "should", "could",
        "would", "about", "say", "said", "tell", "told", "make", "made",
        "mean", "means", "meaning", "give", "given", "gives", "name", "names",
        "named", "between", "within", "without", "before", "after", "such",
        "some", "much", "more", "most", "less", "least", "very", "still",
        "only", "also", "ever", "even", "just", "really", "actually",
    }

    # Vector-tier constants — DERIVED from E-6 diagnostic probe (2026-07-07).
    # See ADR-0010 for the probe methodology and the score distributions
    # these numbers came from. Do not tune without re-running E-6.
    #
    #   VECTOR_CONFIDENT_DIST_MAX — cosine distance ceiling for "the vector
    #     is confident this entity is a match." Sanity + strong in-domain
    #     top-1s land 0.16-0.22; the observed vector-side false-positive
    #     (`exclusive psalmody` -> `music` at 0.252) sits just above 0.25,
    #     so 0.25 excludes it for free. Consequence: some in-domain queries
    #     with dilute phrasing land above 0.25 and get NO vector boost.
    #     Intentional — silence is safer than admitting middle-band noise.
    #
    #   VECTOR_TIER_CAP — top-K within the confident tier. E-6 found the
    #     genuinely-adjacent hits are the first 1-3 with a visible score
    #     cliff after; anything past 3 in the confident tier is tail noise.
    #
    #   MANIFEST_TOTAL_CAP — union across substring / vector / BM25 tiers
    #     after dedup. Lower than the pre-fix limit of 50 to prevent the
    #     manifest flood that caused the 2026-06-21 universal_atonement bug.
    VECTOR_CONFIDENT_DIST_MAX = 0.25
    VECTOR_TIER_CAP = 3
    MANIFEST_TOTAL_CAP = 5

    @staticmethod
    def _rank_candidates(per_candidate: "dict[str, List[str]]") -> List[str]:
        """Order substring candidates DISTINCTIVE-FIRST, as a total order.

        A candidate matching 2 entities carries more information than one
        matching 23, and only the first MANIFEST_TOTAL_CAP names survive, so
        the generic token must not be allowed to spend the cap. The
        alphabetical tie-break keeps the order total, which makes the manifest
        a pure function of (query, corpus) -- no process, clock or seed in it.
        """
        return sorted(per_candidate, key=lambda c: (len(per_candidate[c]), c))

    def _substring_candidates(self, query: str) -> List[str]:
        """Tier-2 candidate keys, deduped in FIRST-APPEARANCE order.

        A list, deliberately, not a set: see the incident note in
        get_relevant_entities. Order here is only the stable starting point --
        _rank_candidates decides what actually reaches the cap.
        """
        candidates: List[str] = []

        def add(key: str) -> None:
            if key and key not in candidates:
                candidates.append(key)

        for tok in re.findall(r"[A-Za-z]{5,}", query):
            t_lower = tok.lower()
            if t_lower in self._ENTITY_LOOKUP_STOPWORDS:
                continue
            t_key = "".join(c for c in t_lower if c.isalnum())
            if not t_key:
                continue
            add(t_key)
            if t_key.endswith("s") and len(t_key) > 5:
                add(t_key[:-1])
        return candidates

    async def get_relevant_entities(
        self, query: str, limit: int | None = None
    ) -> tuple[List[str], str]:
        """
        Fetch relevant entities for query routing, and report the lookup MODE.

        Returns (names, mode) where mode is one of:
          "full"                — the vector tier (Tier 1) executed. The
                                  manifest reflects the full three-tier
                                  lookup and is trustworthy.
          "degraded_no_vector"  — the vector-tier embedding failed (litellm
                                  enrichment infra unavailable for this
                                  call). Tiers 2/3 (substring/BM25) still
                                  ran, but the manifest is NOT the same
                                  algorithm — it is missing the concept-
                                  disambiguation the vector tier provides,
                                  and E-9/E-11 established this degraded
                                  manifest is materially different and
                                  worse (the 2026-07 ceremonial-homonym
                                  collapse: 'atonement' -> Leviticus ritual
                                  because the vector tier that would have
                                  found gospel-preaching entities was down).

        The mode exists to obey the ADR-0014 design law: fail loud or fail
        closed, never fail different. The vector tier is ENRICHMENT infra
        (unlike Weaviate + the query embedding in search_gill, which are
        LOAD-BEARING and fail the request closed). When enrichment degrades,
        the caller must degrade to the deterministic floor (suppress the
        entity boost) rather than silently boosting on a different-worse
        manifest. The mode carries that decision to the caller and into the
        trace, so an infra blip announces itself instead of surfacing as a
        theological error weeks later.

        Three tiers merged in confidence order (ADR-0010):

          Tier 1 — near_vector on qwen3-embedding, distance <= 0.25, cap 3.
          Tier 2 — Substring canonical-key match (ADR-0005 Phase 4).
          Tier 3 — BM25 name-token match.

        Total union capped at MANIFEST_TOTAL_CAP after dedup. `limit`, when
        provided, overrides the total cap.
        """
        total_cap = limit if limit is not None else self.MANIFEST_TOTAL_CAP

        # Tier 1 — confident vector. Its success/failure IS the mode signal.
        vector_names: List[str] = []
        vector_tier_ok = True
        try:
            query_vec = await self._get_embedding(query)
            resp = await self.entities.query.near_vector(
                near_vector=query_vec,
                limit=self.VECTOR_TIER_CAP,
                distance=self.VECTOR_CONFIDENT_DIST_MAX,
                return_properties=["name"],
            )
            vector_names = [
                obj.properties.get("name")
                for obj in resp.objects
                if obj.properties.get("name")
            ]
        except Exception as e:
            # Distinguish "vector engine offline" (enrichment infra down ->
            # degraded mode) from a Weaviate near_vector error. Both leave
            # vector_names empty, but only the embedding failure means the
            # lookup ran a different algorithm. _get_embedding raises the
            # sentinel string "Theology Vector Engine is currently offline".
            vector_tier_ok = False
            print(f"[ENTITY LOOKUP] vector tier degraded (mode=degraded_no_vector): {e}")

        # Tier 2 — substring canonical-key.
        #
        # Length floor is 5, not 4, since the 2026-07-13 psalmist
        # incident. At 4, common short theological tokens ("book",
        # "life", "word", "name", "day", "way", "son", "law", "sin",
        # "god", "lord", "holy", "faith") substring-flood the results.
        # A query or BAML expansion containing "Book of Psalms" produced
        # `*book*` matches against every `book of X` entity in the
        # corpus — bookofpsalms (right), bookofwisdom, bookoflife,
        # sealedbook, authorsofaneditionofthebookofzohar (all noise),
        # then unioned into the boost until the load-bearing signal
        # was drowned. Real query targets are distinctive by design:
        # 'psalms' (6), 'wisdom' (6), 'atonement' (9), 'covenant' (8),
        # 'scapegoat' (9). Single-word 4-char entity names (Cain, Adam,
        # Ruth, Paul, Mary) are covered by Tier 3 BM25 via word-token
        # match on the entity name field — no substring path needed.
        # See ADR-0013 amendment 2026-07-13 for the incident trace.
        substring_names: List[str] = []
        seen_lower = {n.lower() for n in vector_names if n}

        # Candidate ORDER is load-bearing, so it must never be a set's.
        #
        # 2026-09-28 incident. `candidates` was a set, iterated directly.
        # Iteration order over a set of str is randomized per PROCESS
        # (PYTHONHASHSEED), so the same question returned a different
        # manifest from one server process to the next while being
        # perfectly stable inside any one process -- the shape that reads
        # as "flaky eval" and that no in-process retry can ever surface.
        # "What is the spiritual meaning of the scapegoat?" yields the
        # candidates {scapegoat, spiritual}. Substring matches: scapegoat
        # -> 2 names, spiritual -> 23. With MANIFEST_TOTAL_CAP at 5 the
        # order alone decided the answer. scapegoat-first produced
        # [scape-goat, antitypical scape-goat, + 3 spiritual*], Leviticus
        # 16 reached the answer LM and the eval question scored 6/6.
        # spiritual-first produced five spiritual* entities, Leviticus 16
        # never reached the answer LM, and the question scored 0/6 with
        # the model honestly reporting the corpus did not contain it.
        # Measured over 7 processes x 10 calls: 30/30 with the good order,
        # 0/30 with the bad one, zero variation inside any process.
        #
        # The fix is two things, not one. Determinism alone would only
        # freeze the coin -- sorted() happens to put scapegoat first here
        # and would put the generic token first for some other query. The
        # reason order MATTERED is that a generic token floods the cap
        # (limit 25 per candidate) and evicts a distinctive token's exact
        # matches. That is the ADR-0013 2026-07-13 psalmist failure one
        # layer further in: the length floor stopped SHORT tokens from
        # matching; this stops a long but GENERIC one from crowding out a
        # precise one.
        candidates = self._substring_candidates(query)

        per_candidate: dict[str, List[str]] = {}
        for cand in candidates:
            try:
                resp = await self.entities.query.fetch_objects(
                    filters=wvc.query.Filter.by_property("search_key").like(f"*{cand}*"),
                    limit=25,
                    return_properties=["name"],
                )
            except Exception as e:
                print(f"Substring entity lookup failed for '{cand}': {e}")
                continue
            per_candidate[cand] = [
                obj.properties.get("name")
                for obj in resp.objects
                if obj.properties.get("name")
            ]

        for cand in self._rank_candidates(per_candidate):
            for name in per_candidate[cand]:
                if name.lower() not in seen_lower:
                    seen_lower.add(name.lower())
                    substring_names.append(name)

        # Tier 3 — BM25.
        bm25_names: List[str] = []
        try:
            resp = await self.entities.query.bm25(
                query=query,
                limit=self.VECTOR_TIER_CAP,
                return_properties=["name"],
            )
            for obj in resp.objects:
                name = obj.properties.get("name")
                if name and name.lower() not in seen_lower:
                    seen_lower.add(name.lower())
                    bm25_names.append(name)
        except Exception as e:
            print(f"Error fetching entities (BM25): {e}")

        mode = "full" if vector_tier_ok else "degraded_no_vector"

        combined = vector_names + substring_names + bm25_names
        # ADR-0014 (fifth "fail different", closed): when NO tier matched,
        # the honest signal is "no entity anchor exists for this query."
        # The old behavior injected a fabricated manifest
        # (["Jesus Christ", "Apostle Paul", "Old Testament saints"]) which
        # then boosted retrieval toward Jesus/Paul-anchored chunks exactly
        # when the system knew least — a synthetic boost on the drought
        # case. Its fingerprint was visible in the pre-fix 'pxlusive
        # psalmoly' trace (Jesus/Paul apocalyptic material at the top).
        # Same law, same E-9 logic: empty lookup -> empty manifest -> no
        # boost, not fake boost. The caller retrieves on the raw query +
        # expansion floor.
        return (combined[:total_cap], mode)

if __name__ == "__main__":
    # Test
    import asyncio
    from dotenv import load_dotenv
    load_dotenv()
    
    async def test():
        engine = GillSearchEngine()
        await engine.connect()
        results = await engine.search_gill("What does he say about Cain?")
        for r in results:
            print(f"\n{r['verse_ref']} {r['citation']}")
            print(r['content'][:100] + "...")
        await engine.close()
    
    asyncio.run(test())
