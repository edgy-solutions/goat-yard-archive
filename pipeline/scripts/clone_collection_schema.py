#!/usr/bin/env python3
"""Clone the chunk and entity collection schemas into a NEW pair of names.

    clone_collection_schema.py --to-chunk CommentaryChunk_v2 \\
        --to-entity TheologicalEntity_v2 [--from-chunk CommentaryChunk] \\
        [--from-entity TheologicalEntity] [--create]

Reads the two source collection configs from the server (the client's own
collections.export_config(name).to_dict()), then makes the two new collections
from them: the entity collection first, then the chunk collection with its
mentions_entity reference retargeted from the old entity collection to the new
one. Without --create it is a dry run: it prints what it would create and
writes nothing. It never deletes anything, and there is no flag that does.

It refuses when a target already exists, a target name equals a source name,
the two target names are equal, a name fails backend/collection_names.py's
rule, or the source chunk config has no mentions_entity reference aimed at the
source entity collection.

Connection uses the same environment variables as ingest.py (WEAVIATE_URL,
WEAVIATE_API_KEY, WEAVIATE_GRPC_HOST, WEAVIATE_GRPC_PORT). Nothing contacts a
server at import time; connection happens only in main().

Does NOT solve: it does not copy data (the new collections start empty); it
does not check that the vectorizer module named in the copied config exists on
the server it is created on; creating on live is a write and needs the
operator's word for that run.
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import os
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

REFERENCE = "mentions_entity"


def _load_collection_names_module():
    """Load backend/collection_names.py by path (standard library only)."""
    path = Path(__file__).resolve().parents[2] / "backend" / "collection_names.py"
    spec = importlib.util.spec_from_file_location("gya_collection_names", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_cn = _load_collection_names_module()
CollectionSettingError = _cn.CollectionSettingError


class CloneRefused(ValueError):
    """The clone is refused; nothing was created."""


def retarget_config(chunk_cfg: dict, new_name: str, old_entity: str,
                    new_entity: str) -> dict:
    """Deep copy of an exported chunk config (the client's to_dict form: key
    "class", and "properties" whose reference entries carry the target class
    names in "dataType"), with the class renamed and every reference target
    equal to old_entity changed to new_entity. Raises if none targeted
    old_entity. The input is not changed."""
    out = copy.deepcopy(chunk_cfg)
    out["class"] = new_name
    changed = 0
    for prop in out.get("properties", []):
        types = prop.get("dataType")
        if isinstance(types, list) and old_entity in types:
            prop["dataType"] = [new_entity if t == old_entity else t for t in types]
            changed += 1
    if changed == 0:
        raise CloneRefused(
            "no reference in %r targets %r; nothing to retarget"
            % (chunk_cfg.get("class"), old_entity))
    return out


def renamed_config(entity_cfg: dict, new_name: str) -> dict:
    """Deep copy of an exported entity config with the class renamed."""
    out = copy.deepcopy(entity_cfg)
    out["class"] = new_name
    return out


def _link_targets(cfg: dict) -> Optional[List[str]]:
    for prop in cfg.get("properties", []):
        if prop.get("name") == REFERENCE:
            return list(prop.get("dataType", []))
    return None


def validate_names(from_chunk, from_entity, to_chunk, to_entity) -> None:
    """Raise CloneRefused for a bad name, a repeated name, or a target that
    equals a source."""
    try:
        _cn.collection_names({_cn.CHUNK_ENV: from_chunk, _cn.ENTITY_ENV: from_entity})
        _cn.collection_names({_cn.CHUNK_ENV: to_chunk, _cn.ENTITY_ENV: to_entity})
    except CollectionSettingError as exc:
        raise CloneRefused(str(exc))
    for t in (to_chunk, to_entity):
        if t in (from_chunk, from_entity):
            raise CloneRefused("target name %r equals a source name" % t)


def connect():
    """Connect the way ingest.py does. Called only from main()."""
    import weaviate
    url = os.getenv("WEAVIATE_URL")
    key = os.getenv("WEAVIATE_API_KEY")
    if url:
        http_host = url.replace("http://", "").replace("https://", "").split(":")[0]
        http_port = int(url.split(":")[-1]) if ":" in url else 80
        return weaviate.connect_to_custom(
            http_host=http_host,
            http_port=http_port,
            http_secure=url.startswith("https"),
            grpc_host=os.getenv("WEAVIATE_GRPC_HOST", http_host),
            grpc_port=int(os.getenv("WEAVIATE_GRPC_PORT", "50051")),
            grpc_secure=url.startswith("https"),
            auth_credentials=weaviate.auth.AuthApiKey(key) if key else None,
            skip_init_checks=True,
        )
    return weaviate.connect_to_local(port=80, grpc_port=50051)


def plan(client, args) -> Dict[str, dict]:
    """Read the sources and build the two configs to create. Raises
    CloneRefused. Reads only."""
    validate_names(args.from_chunk, args.from_entity, args.to_chunk, args.to_entity)
    for name in (args.from_chunk, args.from_entity):
        if not client.collections.exists(name):
            raise CloneRefused("source collection %r does not exist" % name)
    for name in (args.to_chunk, args.to_entity):
        if client.collections.exists(name):
            raise CloneRefused("target collection %r already exists" % name)
    chunk_cfg = client.collections.export_config(args.from_chunk).to_dict()
    entity_cfg = client.collections.export_config(args.from_entity).to_dict()
    targets = _link_targets(chunk_cfg)
    if targets is None:
        raise CloneRefused("source chunk collection %r has no %s reference"
                           % (args.from_chunk, REFERENCE))
    if targets != [args.from_entity]:
        raise CloneRefused(
            "source %s of %r aims at %r, not at the source entity collection %r"
            % (REFERENCE, args.from_chunk, targets, args.from_entity))
    return {
        "entity": renamed_config(entity_cfg, args.to_entity),
        "chunk": retarget_config(chunk_cfg, args.to_chunk, args.from_entity,
                                 args.to_entity),
    }


def main(argv=None, connect_fn: Callable = None) -> int:
    ap = argparse.ArgumentParser(description="Clone collection schemas to new names")
    ap.add_argument("--to-chunk", required=True)
    ap.add_argument("--to-entity", required=True)
    ap.add_argument("--from-chunk", default=_cn.DEFAULT_CHUNK)
    ap.add_argument("--from-entity", default=_cn.DEFAULT_ENTITY)
    ap.add_argument("--create", action="store_true",
                    help="create the collections (default: dry run, writes nothing)")
    args = ap.parse_args(argv)

    try:  # names are checked before any connection
        validate_names(args.from_chunk, args.from_entity, args.to_chunk, args.to_entity)
    except CloneRefused as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 2

    client = (connect_fn or connect)()
    try:
        try:
            configs = plan(client, args)
        except CloneRefused as exc:
            print("REFUSED: %s" % exc, file=sys.stderr)
            return 2
        for kind, src, dst in (("entity", args.from_entity, args.to_entity),
                               ("chunk", args.from_chunk, args.to_chunk)):
            print("%s collection: %s -> %s (%d properties incl. references)"
                  % (kind, src, dst, len(configs[kind].get("properties", []))))
        print("reference %s: %s -> %s" % (REFERENCE, args.from_entity, args.to_entity))
        if not args.create:
            print("dry run: nothing created (add --create to create)")
            return 0
        client.collections.create_from_dict(configs["entity"])
        print("created %s" % args.to_entity)
        client.collections.create_from_dict(configs["chunk"])
        print("created %s" % args.to_chunk)
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
