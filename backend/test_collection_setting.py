"""Born-tests for backend/collection_names.py and the way gill_search.connect()
uses it.

    python backend/test_collection_setting.py

The two Weaviate collection names come from GYA_CHUNK_COLLECTION and
GYA_ENTITY_COLLECTION. Unset means the old names; a set value is used exactly
as given or refused. No network: connect() is driven with a fake client put in
place of the one the engine built (building it opens no connection).
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import collection_names as cn  # noqa: E402
from backend.collection_names import CollectionSettingError, collection_names  # noqa: E402
from backend.gill_search import GillSearchEngine  # noqa: E402

CHUNK = "GYA_CHUNK_COLLECTION"
ENTITY = "GYA_ENTITY_COLLECTION"


def _refused(env, setting):
    try:
        collection_names(env)
    except CollectionSettingError as exc:
        assert setting in str(exc), "message does not name %s: %s" % (setting, exc)
        assert cn.RULE in str(exc), "message does not state the rule: %s" % exc
        return
    raise AssertionError("not refused: %r" % (env,))


def _refused_for_both_settings(value):
    _refused({CHUNK: value}, CHUNK)
    _refused({ENTITY: value}, ENTITY)


# --- collection_names -------------------------------------------------------

def test_unset_means_the_old_names():
    assert collection_names({}) == ("CommentaryChunk", "TheologicalEntity")


def test_chunk_name_set_alone():
    assert collection_names({CHUNK: "CommentaryChunkV2"}) == (
        "CommentaryChunkV2", "TheologicalEntity")


def test_entity_name_set_alone():
    assert collection_names({ENTITY: "TheologicalEntityV2"}) == (
        "CommentaryChunk", "TheologicalEntityV2")


def test_both_names_set():
    assert collection_names({CHUNK: "ChunkV2", ENTITY: "EntityV2"}) == (
        "ChunkV2", "EntityV2")


def test_empty_string_is_refused():
    _refused_for_both_settings("")


def test_value_with_a_space_is_refused():
    _refused_for_both_settings("Commentary Chunk")


def test_lower_case_first_letter_is_refused():
    _refused_for_both_settings("commentaryChunk")


def test_hyphen_is_refused():
    _refused_for_both_settings("Commentary-Chunk")


def test_more_than_100_characters_is_refused():
    _refused_for_both_settings("A" * 101)
    # the edge itself is allowed, so the limit is 100 and not 99
    assert collection_names({CHUNK: "A" * 100})[0] == "A" * 100


def test_value_is_not_stripped_or_re_cased():
    for bad in (" ChunkV2", "ChunkV2 ", "ChunkV2\n"):
        _refused_for_both_settings(bad)
    assert collection_names({CHUNK: "CHUNKV2"})[0] == "CHUNKV2"
    assert collection_names({CHUNK: "Chunk_v2"})[0] == "Chunk_v2"


def test_same_name_for_both_is_refused():
    for env in ({CHUNK: "Same", ENTITY: "Same"},
                {CHUNK: "TheologicalEntity"},      # chunk set to entity's default
                {ENTITY: "CommentaryChunk"}):      # entity set to chunk's default
        try:
            collection_names(env)
        except CollectionSettingError as exc:
            assert CHUNK in str(exc) and ENTITY in str(exc), str(exc)
        else:
            raise AssertionError("same name not refused: %r" % (env,))


# --- gill_search.connect() --------------------------------------------------

class _Collections:
    def __init__(self, existing=None, exists_error=None):
        self.asked = []
        self.exists_calls = []
        self.existing = existing      # None: every name exists
        self.exists_error = exists_error

    async def exists(self, name):
        self.exists_calls.append(name)
        if self.exists_error is not None:
            raise self.exists_error
        return self.existing is None or name in self.existing

    def get(self, name):
        self.asked.append(name)
        return ("collection", name)


class _FakeClient:
    def __init__(self, existing=None, exists_error=None):
        self.collections = _Collections(existing, exists_error)
        self.connected = 0

    async def connect(self):
        self.connected += 1


@contextlib.contextmanager
def _environ(**settings):
    saved = {k: os.environ.get(k) for k in (CHUNK, ENTITY)}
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


def _connect(_existing=None, _exists_error=None, **settings):
    """Run GillSearchEngine().connect() on a fake client; return (engine,
    client, printed text). Raises whatever connect() raises."""
    with _environ(**settings):
        engine = GillSearchEngine()
        engine.client = _FakeClient(_existing, _exists_error)
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                asyncio.run(engine.connect())
        finally:
            _connect.last = (engine.client, buf.getvalue())
        return engine, engine.client, buf.getvalue()


def test_connect_asks_for_the_old_names_when_unset():
    engine, client, _ = _connect()
    assert client.collections.asked == ["CommentaryChunk", "TheologicalEntity"], \
        client.collections.asked
    assert engine.chunks == ("collection", "CommentaryChunk")
    assert engine.entities == ("collection", "TheologicalEntity")


def test_connect_asks_for_the_set_names():
    engine, client, _ = _connect(**{CHUNK: "ChunkV2", ENTITY: "EntityV2"})
    assert client.collections.asked == ["ChunkV2", "EntityV2"], client.collections.asked
    assert engine.chunks == ("collection", "ChunkV2")
    assert engine.entities == ("collection", "EntityV2")


def test_connect_prints_the_one_line():
    _, _, out = _connect(**{CHUNK: "ChunkV2"})
    lines = [l for l in out.splitlines() if l.startswith("Weaviate collections:")]
    assert lines == ["Weaviate collections: chunks=ChunkV2 entities=TheologicalEntity"], out


def test_connect_with_a_refused_value_raises_and_gets_nothing():
    for settings in ({CHUNK: "bad-name"}, {ENTITY: ""}, {CHUNK: "Same", ENTITY: "Same"}):
        try:
            _connect(**settings)
        except CollectionSettingError:
            pass
        else:
            raise AssertionError("connect() did not raise for %r" % (settings,))
        client, _ = _connect.last
        assert client.collections.asked == [], (settings, client.collections.asked)


def test_unset_makes_no_exists_call():
    _, client, _ = _connect()
    assert client.collections.exists_calls == [], client.collections.exists_calls


def test_set_names_that_exist_pass_and_are_checked():
    engine, client, _ = _connect(_existing={"ChunkV2", "EntityV2"},
                                 **{CHUNK: "ChunkV2", ENTITY: "EntityV2"})
    assert client.collections.exists_calls == ["ChunkV2", "EntityV2"]
    assert engine.chunks == ("collection", "ChunkV2")


def test_one_setting_alone_checks_both_names():
    # the other name is the default; it must exist too
    _, client, _ = _connect(_existing={"ChunkV2", "TheologicalEntity"},
                            **{CHUNK: "ChunkV2"})
    assert client.collections.exists_calls == ["ChunkV2", "TheologicalEntity"]


def test_set_name_that_does_not_exist_raises_and_names_it():
    for settings, existing, missing in (
            ({CHUNK: "CommentaryChunkV3"}, {"TheologicalEntity"}, "CommentaryChunkV3"),
            ({ENTITY: "EntityV3"}, {"CommentaryChunk"}, "EntityV3")):
        try:
            _connect(_existing=existing, **settings)
        except CollectionSettingError as exc:
            assert missing in str(exc), str(exc)
        else:
            raise AssertionError("missing %s not refused" % missing)
        client, _ = _connect.last
        assert client.collections.asked == [], client.collections.asked


def test_exists_check_failure_is_not_a_setting_error():
    boom = ConnectionError("weaviate down")
    try:
        _connect(_exists_error=boom, **{CHUNK: "ChunkV2"})
    except CollectionSettingError:
        raise AssertionError("a Weaviate fault was reported as a setting error")
    except ConnectionError as exc:
        assert exc is boom
    else:
        raise AssertionError("fault swallowed")


# --- main.py start-up -------------------------------------------------------

def test_startup_fails_when_the_setting_is_refused():
    """Drive main.lifespan with a bad setting; the process must not start."""
    from backend import main as app_main
    saved = (app_main.init_db, app_main.GillSearchEngine)

    class _Engine(GillSearchEngine):
        def __init__(self):
            super().__init__()
            self.client = _FakeClient()

    app_main.init_db = lambda: None
    app_main.GillSearchEngine = _Engine
    try:
        with _environ(**{CHUNK: "bad-name"}):
            async def go():
                async with app_main.lifespan(app_main.app):
                    pass
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    asyncio.run(go())
            except CollectionSettingError:
                pass
            else:
                raise AssertionError("start-up survived a refused setting")
    finally:
        app_main.init_db, app_main.GillSearchEngine = saved


if __name__ == "__main__":
    EXPECTED_TEST_COUNT = 21
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  expected %d tests, collected %d -- a test silently disappeared"
              % (EXPECTED_TEST_COUNT, len(tests)))
        sys.exit(1)

    failed = 0
    ran = 0
    for name, fn in tests:
        try:
            ran += 1
            fn()
            print("  ok    %s" % name)
        except KeyboardInterrupt:
            raise
        except BaseException:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    if ran != EXPECTED_TEST_COUNT:
        print("FAIL  ran %d of %d" % (ran, EXPECTED_TEST_COUNT))
        sys.exit(1)
    print("")
    print("%d/%d passed" % (len(tests) - failed, len(tests)))
    sys.exit(1 if failed else 0)
