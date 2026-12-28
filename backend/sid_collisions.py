"""F44: two retrieved chunks that carry the same sentence ids.

Ingest builds a sentence id from the verse label alone
(pipeline/scripts/ingest.py: f"{safe_ref}_S{i:02d}"), and F28 lets two chunks
with one label both be stored. Both then carry EXODUS_36_8_S01, and every
consumer that keys on the id (bot._build_chunks_by_sid keeps the LAST chunk,
the frontend's evidence.find opens the FIRST) disagrees about whose it is.

`disambiguate_sentence_ids` runs once over the final result list of
search_gill. Owners are chunks, keyed by chunk_id (a non-empty string) or, when
there is none, by list position; two entries with one chunk_id are ONE owner.
A chunk COLLIDES if any of its sentence ids is also owned by another owner.
Every colliding chunk (all of them, so the rule does not depend on order) has
each id rewritten from <prefix>_S<nn> to <prefix>_V<vol>P<page>_S<nn>, the page
padded to four digits so a string sort orders by page; two colliding chunks on
the same vol and page get a letter after the page (A, B, ... in page order:
sorted by the stored position_on_page, ties by chunk_id, when every chunk in
the group has an int position_on_page (J2); otherwise in sorted chunk_id order
and one "[J2] order unknown" line is printed). The new segment is upper-case letters and digits only.

It never raises in the answer path. If an id is still shared by two owners
afterwards (a legacy id not shaped <prefix>_S<digits>, say) it prints one
"[F44] ERROR" line naming the ids and chunk_ids and returns the list: no worse
than before the fix. An id repeated inside ONE chunk is not a collision.

Only field that holds sentence ids: sentence_data[*]["sentence_id"]. (scan,
footnotes, lemma, content, entities carry no ids; checked against ingest.py.)

Chunks that do not collide are returned as the same objects, untouched. Input
dicts are never mutated.
"""
import re
from typing import Any, Dict, List, Optional, Tuple

_SID_SHAPE = re.compile(r"^(.+)_S(\d+)$")


def _ids_of(chunk: Dict[str, Any]) -> Optional[List[str]]:
    """The chunk's sentence ids, or None if sentence_data is not the shape
    ingest writes (a list of dicts, ids as non-empty strings)."""
    sd = chunk.get("sentence_data") if isinstance(chunk, dict) else None
    if not isinstance(sd, list) or not sd:
        return None
    ids = []
    for s in sd:
        if not isinstance(s, dict):
            return None
        sid = s.get("sentence_id")
        if not isinstance(sid, str) or not sid:
            return None
        ids.append(sid)
    return ids


def _owner(idx: int, chunk: Dict[str, Any]) -> Tuple[int, Any]:
    cid = chunk.get("chunk_id")
    if isinstance(cid, str) and cid:
        return (0, cid)
    return (1, idx)


def _seg(value: Any, pad: int = 0) -> str:
    """Upper-case letters and digits only; X when there is nothing. An
    all-digit value is zero-padded to `pad` digits."""
    out = re.sub(r"[^A-Z0-9]", "", str(value).upper()) if value is not None else ""
    if not out:
        return "X"
    if out.isdigit():
        out = out.zfill(pad)
    return out


def _letters(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _shared(results: List[dict]) -> Dict[str, set]:
    """{sid: owners} for every id owned by two or more distinct owners."""
    owners: Dict[str, set] = {}
    for idx, chunk in enumerate(results):
        ids = _ids_of(chunk)
        if ids is None:
            continue
        key = _owner(idx, chunk)
        for sid in ids:
            owners.setdefault(sid, set()).add(key)
    return {sid: o for sid, o in owners.items() if len(o) > 1}


def _report_leftovers(out: List[dict]) -> None:
    left = _shared(out)
    if left:
        chunk_ids = sorted({str(k[1]) if k[0] == 0 else "index:%d" % k[1]
                            for o in left.values() for k in o})
        print("[F44] ERROR sentence ids shared by distinct chunks after "
              "disambiguation: ids=%s chunk_ids=%s"
              % (sorted(left), chunk_ids))


def disambiguate_sentence_ids(results: List[dict]) -> List[dict]:
    shared = _shared(results)
    out = results
    if shared:
        colliding: Dict[Tuple[int, Any], List[int]] = {}
        for idx, chunk in enumerate(results):
            ids = _ids_of(chunk)
            if ids is not None and any(sid in shared for sid in ids):
                colliding.setdefault(_owner(idx, chunk), []).append(idx)

        # Letters only where two colliding owners share vol AND page.
        groups: Dict[tuple, List[Tuple[int, Any]]] = {}
        for key, idxs in colliding.items():
            c = results[idxs[0]]
            groups.setdefault((_seg(c.get("vol")), _seg(c.get("page"), 4)),
                              []).append(key)
        segment: Dict[Tuple[int, Any], str] = {}
        for (v, p), keys in groups.items():
            keys.sort()
            if len(keys) > 1:
                positions = [results[colliding[k][0]].get("position_on_page")
                             for k in keys]
                known = [isinstance(x, int) and not isinstance(x, bool)
                         for x in positions]
                if all(known):
                    if len(set(positions)) < len(positions):
                        dup = sorted(x for x in set(positions)
                                     if positions.count(x) > 1)[0]
                        print("[J2] ERROR two chunks claim position %s on "
                              "vol %s page %s" % (dup, v, p))
                    pos_of = dict(zip(keys, positions))
                    keys.sort(key=lambda k: (pos_of[k], k))
                else:
                    print("[J2] order unknown on vol %s page %s: "
                          "position_on_page missing for %d of %d chunks; "
                          "letters follow chunk_id"
                          % (v, p, known.count(False), len(keys)))
            for rank, key in enumerate(keys):
                letter = _letters(rank) if len(keys) > 1 else ""
                segment[key] = f"V{v}P{p}{letter}"

        out = list(results)
        for key, idxs in colliding.items():
            for idx in idxs:
                new_sd = []
                for s in results[idx]["sentence_data"]:
                    m = _SID_SHAPE.match(s["sentence_id"])
                    if m:
                        s = dict(s)
                        s["sentence_id"] = (
                            f"{m.group(1)}_{segment[key]}_S{m.group(2)}")
                    new_sd.append(s)
                new_chunk = dict(results[idx])
                new_chunk["sentence_data"] = new_sd
                out[idx] = new_chunk

    _report_leftovers(out)
    return out
