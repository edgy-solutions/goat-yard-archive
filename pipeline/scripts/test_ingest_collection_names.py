"""Born-tests for the collection names and link check in ingest.py.

    python pipeline/scripts/test_ingest_collection_names.py

ingest.py pulls BAML, dotenv, nltk and network clients at the top, so it is not
imported. Its source is parsed and only the pieces under test (the name loader,
check_named_collections and the GillIngestionEngine class) are executed, with a
fake `weaviate` module and a fake client. No network, no .env, no baml_client.
"""
from __future__ import annotations

import ast
import contextlib
import io
import logging
import os
import sys
import traceback
import types
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
INGEST = HERE / "ingest.py"
CHUNK = "GYA_CHUNK_COLLECTION"
ENTITY = "GYA_ENTITY_COLLECTION"


class FakeRef:
    def __init__(self, name, targets):
        self.name = name
        self.target_collections = targets


class FakeCollections:
    def __init__(self, owner):
        self.owner = owner

    def exists(self, name):
        self.owner.calls.append(("exists", name))
        return self.owner.existing is None or name in self.owner.existing

    def get(self, name):
        self.owner.calls.append(("get", name))
        return FakeColl(name, self.owner)

    def __getattr__(self, attr):
        if attr.startswith(("delete", "create")):
            raise AssertionError("ingest touched collections.%s" % attr)
        raise AttributeError(attr)


class FakeConfigApi:
    def __init__(self, coll):
        self.coll = coll

    def get(self):
        owner = self.coll.owner
        owner.calls.append(("config", self.coll.name))
        targets = owner.link
        if targets is None:
            targets = [owner.entity_in_force()]
        return types.SimpleNamespace(
            references=[FakeRef("other", ["Elsewhere"]), FakeRef("mentions_entity", targets)])


class FakeColl:
    def __init__(self, name, owner):
        self.name = name
        self.owner = owner
        self.config = FakeConfigApi(self)


class FakeClient:
    def __init__(self, existing=None, link=None):
        self.calls: List[Tuple[str, str]] = []
        self.existing = existing
        self.link = link
        self.closed = 0
        self.collections = FakeCollections(self)

    def entity_in_force(self):
        return os.environ.get(ENTITY, "TheologicalEntity")

    def close(self):
        self.closed += 1


class FakeWeaviate(types.ModuleType):
    def __init__(self):
        super().__init__("weaviate")
        self.connects = 0
        self.client = FakeClient()
        self.auth = types.SimpleNamespace(AuthApiKey=lambda k: k)

    def connect_to_local(self, **kw):
        self.connects += 1
        return self.client

    connect_to_custom = connect_to_local


def load_ingest(fake_weaviate):
    tree = ast.parse(INGEST.read_text(encoding="utf-8"))
    keep = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_load_collection_names_module":
            keep.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name == "check_named_collections":
            keep.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "GillIngestionEngine":
            keep.append(node)
        elif isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in (
                    "_collection_names_mod", "CollectionSettingError", "collection_names",
                    "CHUNK_ENV", "ENTITY_ENV") for t in node.targets):
            keep.append(node)
    assert len(keep) == 8, "ingest.py no longer has the pieces under test: %d" % len(keep)
    ns = {"__file__": str(INGEST), "__name__": "ingest_under_test",
          "os": os, "Path": Path, "logging": logging, "weaviate": fake_weaviate,
          "Dict": Dict, "List": List, "Tuple": Tuple, "Any": Any, "Optional": Optional,
          "wvc": types.SimpleNamespace(), "requests": types.SimpleNamespace(),
          "nx": types.SimpleNamespace(), "plt": types.SimpleNamespace(),
          "sys": sys, "time": __import__("time"), "json": __import__("json"),
          "re": __import__("re"),
          # GillIngestionEngine.__init__ calls load_tokenizer() first (from
          # sentence_splitter, outside this slice). The tokenizer has its own
          # tests; here it is a stand-in so the collection checks are reached.
          "load_tokenizer": lambda: None}
    module = ast.Module(body=keep, type_ignores=[])
    exec(compile(module, str(INGEST), "exec"), ns)
    return ns


@contextlib.contextmanager
def _environ(**settings):
    saved = {k: os.environ.get(k) for k in (CHUNK, ENTITY, "WEAVIATE_URL")}
    try:
        for k in saved:
            os.environ.pop(k, None)
        os.environ.update(settings)
        yield
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def build(existing=None, link=None, **settings):
    """Construct the engine on a fake client. Returns (engine_or_None, error,
    client, fake_weaviate, printed text)."""
    fw = FakeWeaviate()
    fw.client = FakeClient(existing, link)
    ns = load_ingest(fw)
    buf = io.StringIO()
    engine = error = None
    with _environ(**settings), contextlib.redirect_stdout(buf):
        try:
            engine = ns["GillIngestionEngine"]()
        except Exception as exc:  # the test inspects it
            error = exc
    return engine, error, fw.client, fw, buf.getvalue(), ns


def gets(client):
    return [n for (k, n) in client.calls if k == "get"]


def test_unset_uses_the_old_names_and_makes_no_check():
    engine, err, client, fw, out, _ = build()
    assert err is None, err
    assert gets(client) == ["TheologicalEntity", "CommentaryChunk"], client.calls
    assert not [c for c in client.calls if c[0] in ("exists", "config")], client.calls
    assert engine.chunks.name == "CommentaryChunk" and engine.entities.name == "TheologicalEntity"


def test_unset_does_not_check_even_a_wrong_link():
    engine, err, client, _, _, _ = build(link=["Anything"])
    assert err is None and not [c for c in client.calls if c[0] == "config"]


def test_set_names_are_the_ones_fetched():
    engine, err, client, _, _, _ = build(**{CHUNK: "ChunkV2", ENTITY: "EntityV2"})
    assert err is None, err
    assert gets(client)[-2:] == ["EntityV2", "ChunkV2"], client.calls
    assert "CommentaryChunk" not in gets(client) and "TheologicalEntity" not in gets(client)
    assert engine.chunks.name == "ChunkV2" and engine.entities.name == "EntityV2"


def test_multi_target_link_holding_the_entity_is_refused():
    for link in (["EntityV2", "Other"], ["Other", "EntityV2"]):
        engine, err, client, _, _, ns = build(link=link, **{CHUNK: "ChunkV2", ENTITY: "EntityV2"})
        assert engine is None and isinstance(err, ns["CollectionSettingError"]), (link, repr(err))


def test_set_names_are_checked_before_they_are_used_for_writes():
    _, err, client, _, _, _ = build(**{CHUNK: "ChunkV2", ENTITY: "EntityV2"})
    assert ("config", "ChunkV2") in client.calls, client.calls
    # the check (exists, exists, config) comes before the engine takes its handles
    assert client.calls.index(("config", "ChunkV2")) < client.calls.index(("get", "EntityV2")), \
        client.calls
    assert client.calls[0] == ("exists", "ChunkV2"), client.calls


def test_names_printed_once_at_start():
    _, _, _, _, out, _ = build(**{CHUNK: "ChunkV2", ENTITY: "EntityV2"})
    lines = [l for l in out.splitlines() if l.startswith("Weaviate collections:")]
    assert lines == ["Weaviate collections: chunks=ChunkV2 entities=EntityV2"], out


def test_link_to_old_entity_is_refused_and_client_closed():
    engine, err, client, fw, _, ns = build(link=["TheologicalEntity"],
                                           **{CHUNK: "ChunkV2", ENTITY: "EntityV2"})
    assert engine is None
    assert isinstance(err, ns["CollectionSettingError"]), repr(err)
    assert "ChunkV2" in str(err) and "EntityV2" in str(err), str(err)
    assert client.closed == 1
    assert "EntityV2" not in gets(client), client.calls  # no handle was taken for writing


def test_missing_collection_is_refused():
    for existing in ({"EntityV2"}, {"ChunkV2"}):
        engine, err, client, _, _, ns = build(existing=existing,
                                              **{CHUNK: "ChunkV2", ENTITY: "EntityV2"})
        assert engine is None and isinstance(err, ns["CollectionSettingError"]), repr(err)
        assert not [c for c in client.calls if c[0] == "config"], client.calls


def test_refused_setting_exits_before_any_connection():
    for settings in ({CHUNK: "bad-name"}, {ENTITY: ""}, {CHUNK: "Same", ENTITY: "Same"}):
        engine, err, client, fw, out, ns = build(**settings)
        assert engine is None and isinstance(err, ns["CollectionSettingError"]), repr(err)
        assert fw.connects == 0, "connected despite a refused setting %r" % (settings,)
        assert client.calls == [], client.calls


def test_one_setting_alone_checks_the_link_too():
    _, err, client, _, _, ns = build(link=["Elsewhere"], **{CHUNK: "ChunkV2"})
    assert isinstance(err, ns["CollectionSettingError"]), repr(err)


def test_no_other_literal_collection_name_is_used_for_reads_or_writes():
    src = INGEST.read_text(encoding="utf-8")
    for lit in ('collections.get("CommentaryChunk")', 'collections.get("TheologicalEntity")'):
        assert lit not in src, "hard-coded %s is back" % lit


if __name__ == "__main__":
    EXPECTED_CHECKS = 11
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if len(tests) != EXPECTED_CHECKS:
        print("FAIL  expected %d tests, collected %d" % (EXPECTED_CHECKS, len(tests)))
        sys.exit(1)
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("  ok    %s" % name)
        except BaseException:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    print("")
    print("%d/%d passed, %d failed" % (len(tests) - failed, len(tests), failed))
    sys.exit(1 if failed else 0)
