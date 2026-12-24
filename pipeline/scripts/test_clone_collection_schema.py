"""Born-tests for pipeline/scripts/clone_collection_schema.py.

    python pipeline/scripts/test_clone_collection_schema.py

Offline. The config dicts are built in the shape weaviate-client 4.18.3's
CollectionConfig.to_dict() returns: property entries come from the client's own
_Property / _ReferenceProperty dataclasses (to_dict), inside the verified outer
keys "class", "description", "moduleConfig", "properties". The client is a fake;
it raises if anything asks it to delete.
"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("clone_under_test", str(HERE / "clone_collection_schema.py"))
clone = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clone)

from weaviate.collections.classes.config import DataType, _Property, _ReferenceProperty  # noqa: E402


def _text(name):
    return _Property(name=name, description=None, data_type=DataType.TEXT,
                     index_filterable=True, index_range_filters=False,
                     index_searchable=True, nested_properties=None, tokenization=None,
                     vectorizer_config=None, vectorizer=None, vectorizer_configs=None).to_dict()


def _ref(name, target):
    return _ReferenceProperty(name=name, description=None,
                              target_collections=[target]).to_dict()


def chunk_cfg(link="TheologicalEntity", name="CommentaryChunk"):
    return {"class": name, "description": "chunks",
            "moduleConfig": {"none": {}},
            "properties": [_text("text"), _text("verse"), _ref("mentions_entity", link)]}


def entity_cfg(name="TheologicalEntity"):
    return {"class": name, "description": "entities", "moduleConfig": {"none": {}},
            "properties": [_text("name"), _text("search_key")]}


class _Cfg:
    def __init__(self, d):
        self.d = d

    def to_dict(self):
        return copy.deepcopy(self.d)


class FakeCollections:
    def __init__(self, existing):
        self.existing = dict(existing)   # name -> dict config
        self.log = []

    def exists(self, name):
        self.log.append(("exists", name))
        return name in self.existing

    def export_config(self, name):
        self.log.append(("export", name))
        return _Cfg(self.existing[name])

    def create_from_dict(self, cfg):
        self.log.append(("create", cfg["class"]))
        self.existing[cfg["class"]] = cfg

    def __getattr__(self, attr):
        if "delete" in attr or "drop" in attr or "reset" in attr:
            raise AssertionError("tool tried to %s" % attr)
        raise AttributeError(attr)


class FakeClient:
    def __init__(self, existing=None):
        if existing is None:
            existing = {"CommentaryChunk": chunk_cfg(), "TheologicalEntity": entity_cfg()}
        self.collections = FakeCollections(existing)
        self.closed = 0

    def close(self):
        self.closed += 1


def run(argv, client=None):
    client = client or FakeClient()
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = clone.main(argv, connect_fn=lambda: client)
    return code, client, out.getvalue(), err.getvalue()


BASE = ["--to-chunk", "ChunkV2", "--to-entity", "EntityV2"]


def creates(client):
    return [n for (k, n) in client.collections.log if k == "create"]


# --- pure functions ---------------------------------------------------------

def test_dict_shape_is_the_clients():
    d = chunk_cfg()
    assert d["properties"][2] == {"name": "mentions_entity", "dataType": ["TheologicalEntity"]}
    assert d["properties"][0]["dataType"] == ["text"]


def test_retarget_changes_class_and_the_link_only():
    src = chunk_cfg()
    out = clone.retarget_config(src, "ChunkV2", "TheologicalEntity", "EntityV2")
    assert out["class"] == "ChunkV2"
    assert out["properties"][2] == {"name": "mentions_entity", "dataType": ["EntityV2"]}
    assert out["properties"][0] == src["properties"][0]
    assert out["properties"][1] == src["properties"][1]
    assert out["description"] == "chunks" and out["moduleConfig"] == {"none": {}}


def test_retarget_leaves_other_targets_alone():
    src = chunk_cfg()
    src["properties"].append(_ref("cites", "Elsewhere"))
    out = clone.retarget_config(src, "ChunkV2", "TheologicalEntity", "EntityV2")
    assert out["properties"][3] == {"name": "cites", "dataType": ["Elsewhere"]}


def test_retarget_is_a_deep_copy_and_input_is_unchanged():
    src = chunk_cfg()
    before = copy.deepcopy(src)
    out = clone.retarget_config(src, "ChunkV2", "TheologicalEntity", "EntityV2")
    assert src == before, "input was changed"
    out["properties"][0]["name"] = "changed"
    out["moduleConfig"]["none"]["x"] = 1
    assert src == before, "output shares structure with input"


def test_retarget_raises_when_nothing_targets_the_old_entity():
    try:
        clone.retarget_config(chunk_cfg(link="Other"), "ChunkV2", "TheologicalEntity", "EntityV2")
    except clone.CloneRefused:
        return
    raise AssertionError("no raise")


def test_renamed_config_renames_and_deep_copies():
    src = entity_cfg()
    before = copy.deepcopy(src)
    out = clone.renamed_config(src, "EntityV2")
    assert out["class"] == "EntityV2" and out["properties"] == src["properties"]
    out["properties"][0]["name"] = "x"
    assert src == before


# --- main with a fake client -----------------------------------------------

def test_dry_run_creates_nothing_and_reports():
    code, client, out, err = run(BASE)
    assert code == 0, err
    assert creates(client) == [], client.collections.log
    assert "mentions_entity: TheologicalEntity -> EntityV2" in out, out
    assert "ChunkV2" in out and "EntityV2" in out
    assert "3 properties" in out and "2 properties" in out, out
    assert client.closed == 1


def test_create_makes_entity_first_then_chunk_retargeted():
    code, client, out, err = run(BASE + ["--create"])
    assert code == 0, err
    assert creates(client) == ["EntityV2", "ChunkV2"], client.collections.log
    made = client.collections.existing["ChunkV2"]
    assert made["properties"][2]["dataType"] == ["EntityV2"]
    # the sources are untouched
    assert client.collections.existing["CommentaryChunk"]["properties"][2]["dataType"] == ["TheologicalEntity"]


def test_existing_target_is_refused_with_no_create():
    for existing_name in ("ChunkV2", "EntityV2"):
        client = FakeClient()
        client.collections.existing[existing_name] = {"class": existing_name, "properties": []}
        code, client, out, err = run(BASE + ["--create"], client)
        assert code != 0 and "already exists" in err, (code, err)
        assert creates(client) == [], client.collections.log


def test_multi_target_list_only_rewrites_the_old_entity():
    src = chunk_cfg()
    src["properties"][2]["dataType"] = ["TheologicalEntity", "Other"]
    out = clone.retarget_config(src, "ChunkV2", "TheologicalEntity", "EntityV2")
    assert out["properties"][2]["dataType"] == ["EntityV2", "Other"], out["properties"][2]


def test_multi_target_source_link_is_refused_by_the_source_link_check():
    cfg = chunk_cfg()
    cfg["properties"][2]["dataType"] = ["TheologicalEntity", "Other"]
    client = FakeClient({"CommentaryChunk": cfg, "TheologicalEntity": entity_cfg()})
    code, client, out, err = run(BASE + ["--create"], client)
    assert code != 0 and "aims at" in err, (code, err)
    assert creates(client) == []


def test_target_equal_to_a_source_is_refused_for_that_reason():
    for argv in (["--to-chunk", "CommentaryChunk", "--to-entity", "EntityV2"],
                 ["--to-chunk", "ChunkV2", "--to-entity", "TheologicalEntity"]):
        code, client, out, err = run(argv + ["--create"])
        assert code != 0 and "equals a source name" in err, (argv, err)
        assert client.collections.log == [], "reached the server: %r" % client.collections.log


def test_bad_names_are_refused_before_any_create():
    cases = [
        ["--to-chunk", "CommentaryChunk", "--to-entity", "EntityV2"],      # equals source
        ["--to-chunk", "ChunkV2", "--to-entity", "TheologicalEntity"],     # equals source
        ["--to-chunk", "ChunkV2", "--to-entity", "ChunkV2"],               # targets equal
        ["--to-chunk", "chunk-v2", "--to-entity", "EntityV2"],             # fails the rule
        ["--to-chunk", "ChunkV2", "--to-entity", ""],                      # empty
    ]
    for argv in cases:
        client = FakeClient()
        code, client, out, err = run(argv + ["--create"], client)
        assert code != 0 and err.startswith("REFUSED"), (argv, code, err)
        assert creates(client) == [], argv


def test_source_link_missing_or_wrong_is_refused():
    no_link = chunk_cfg()
    no_link["properties"] = no_link["properties"][:2]
    for cfg in (no_link, chunk_cfg(link="Elsewhere")):
        client = FakeClient({"CommentaryChunk": cfg, "TheologicalEntity": entity_cfg()})
        code, client, out, err = run(BASE + ["--create"], client)
        assert code != 0 and "REFUSED" in err, (code, err)
        assert creates(client) == []


def test_missing_source_is_refused():
    client = FakeClient({"TheologicalEntity": entity_cfg()})
    code, client, out, err = run(BASE + ["--create"], client)
    assert code != 0 and "does not exist" in err, err
    assert creates(client) == []


def test_custom_sources_are_used():
    client = FakeClient({"OldChunk": chunk_cfg(link="OldEnt", name="OldChunk"),
                         "OldEnt": entity_cfg(name="OldEnt")})
    code, client, out, err = run(BASE + ["--from-chunk", "OldChunk", "--from-entity",
                                         "OldEnt", "--create"], client)
    assert code == 0, err
    assert client.collections.existing["ChunkV2"]["properties"][2]["dataType"] == ["EntityV2"]


def test_no_delete_method_is_ever_called():
    # the fake raises on any attribute containing delete/drop/reset; also the
    # tool's source has no such call and no flag for it
    src = (HERE / "clone_collection_schema.py").read_text(encoding="utf-8")
    for word in (".delete", ".drop", "--delete", "--force"):
        assert word not in src, word
    for argv in (BASE, BASE + ["--create"]):
        code, client, _, _ = run(argv)
        assert code == 0


if __name__ == "__main__":
    EXPECTED_CHECKS = 17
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
