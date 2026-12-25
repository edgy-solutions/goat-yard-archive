"""Offline test: setup_weaviate_schema.py must not delete unless asked.

    python pipeline/scripts/test_setup_schema_no_delete.py

A FAKE weaviate module is put in sys.modules before the script is loaded, so no
server is ever contacted. Does NOT cover: the real Weaviate client or schema
validity on a real server.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
_TARGET = os.path.join(_HERE, "setup_weaviate_schema.py")

EXPECTED_CHECKS = 33

CHECKS = 0
FAILURES = 0


def check(cond, label):
    global CHECKS, FAILURES
    CHECKS += 1
    if not cond:
        FAILURES += 1
        print("FAIL: " + label)


class _Permissive:
    """Stand-in for Configure/Property/DataType/...: any attribute or call works."""

    def __getattr__(self, name):
        return _Permissive()

    def __call__(self, *a, **k):
        return _Permissive()


class FakeCollections:
    def __init__(self, existing, log):
        self.present = set(existing)
        self.log = log

    def exists(self, name):
        self.log.append(("exists", name))
        return name in self.present

    def delete(self, name):
        self.log.append(("delete", name))
        self.present.discard(name)

    def create(self, name=None, **kwargs):
        self.log.append(("create", name))
        self.present.add(name)

    def list_all(self):
        self.log.append(("list_all",))
        return sorted(self.present)


class FakeClient:
    def __init__(self, existing):
        self.log = []
        self.collections = FakeCollections(existing, self.log)

    def close(self):
        self.log.append(("close",))

    def count(self, kind):
        return sum(1 for e in self.log if e[0] == kind)

    def names(self, kind):
        return [e[1] for e in self.log if e[0] == kind]


CLIENTS = []
EXISTING = set()


def _connect(*a, **k):
    c = FakeClient(EXISTING)
    CLIENTS.append(c)
    return c


def _install_fakes():
    wv = types.ModuleType("weaviate")
    wv.connect_to_local = _connect
    wv.connect_to_custom = _connect
    classes = types.ModuleType("weaviate.classes")
    config = types.ModuleType("weaviate.classes.config")
    for n in ("Configure", "Property", "DataType", "ReferenceProperty", "Tokenization"):
        setattr(config, n, _Permissive())
    classes.config = config
    wv.classes = classes
    sys.modules["weaviate"] = wv
    sys.modules["weaviate.classes"] = classes
    sys.modules["weaviate.classes.config"] = config
    dot = types.ModuleType("dotenv")
    dot.load_dotenv = lambda *a, **k: None
    sys.modules["dotenv"] = dot


def _load():
    spec = importlib.util.spec_from_file_location("setup_weaviate_schema_under_test", _TARGET)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(mod, existing, **kwargs):
    global EXISTING
    EXISTING = set(existing)
    CLIENTS.clear()
    for k in ("WEAVIATE_URL", "WEAVIATE_PORT", "OPENROUTER_API_KEY"):
        os.environ.pop(k, None)
    mod.setup_weaviate_schema(**kwargs)
    check(len(CLIENTS) == 1, "one client connected")
    return CLIENTS[0]


def main():
    _install_fakes()
    mod = _load()
    both = {"TheologicalEntity", "CommentaryChunk"}

    # (1) both exist, no flag
    c = _run(mod, both)
    check(c.count("delete") == 0, "1: no deletes")
    check(c.count("create") == 0, "1: no creates")
    check(c.count("close") == 1, "1: closed")

    # (2) neither exists, no flag
    c = _run(mod, set())
    check(c.count("delete") == 0, "2: no deletes")
    check(c.names("create") == ["TheologicalEntity", "CommentaryChunk"], "2: two creates, entity first")
    check(c.count("close") == 1, "2: closed")

    # (3) both exist, flag True: deletes, then creates because exists now False
    c = _run(mod, both, reset_delete_all_data=True)
    check(c.names("delete") == ["TheologicalEntity", "CommentaryChunk"], "3: two deletes")
    check(c.names("create") == ["TheologicalEntity", "CommentaryChunk"], "3: two creates after delete")
    kinds = [e[0] for e in c.log if e[0] in ("delete", "create")]
    check(kinds == ["delete", "delete", "create", "create"], "3: deletes precede creates")
    check(c.count("close") == 1, "3: closed")

    # (3b) flag True, only one exists
    c = _run(mod, {"CommentaryChunk"}, reset_delete_all_data=True)
    check(c.count("delete") == 2 and c.count("create") == 2, "3b: flag recreates both")

    # (3c) flag explicitly False behaves like default
    c = _run(mod, both, reset_delete_all_data=False)
    check(c.count("delete") == 0 and c.count("create") == 0, "3c: explicit False deletes nothing")

    # (3d) default value of the parameter is False
    import inspect
    default = inspect.signature(mod.setup_weaviate_schema).parameters["reset_delete_all_data"].default
    check(default is False, "3d: default is False")

    # (3e) remote path (connect_to_custom) also never deletes by default
    os.environ["WEAVIATE_URL"] = "http://example.invalid:8080"
    EXISTING = set(both)
    CLIENTS.clear()
    mod.setup_weaviate_schema()
    os.environ.pop("WEAVIATE_URL", None)
    check(len(CLIENTS) == 1 and CLIENTS[0].count("delete") == 0 and CLIENTS[0].count("create") == 0,
          "3e: remote path no delete")

    # (3f) close called even when schema code raises
    class Boom(FakeClient):
        def __init__(self, existing):
            super().__init__(existing)
            def bad(name):
                raise RuntimeError("boom")
            self.collections.exists = bad
    EXISTING = set()
    CLIENTS.clear()
    mod_connect = sys.modules["weaviate"].connect_to_local
    sys.modules["weaviate"].connect_to_local = lambda *a, **k: CLIENTS.append(Boom(set())) or CLIENTS[-1]
    try:
        mod.setup_weaviate_schema()
        raised = False
    except RuntimeError:
        raised = True
    sys.modules["weaviate"].connect_to_local = mod_connect
    check(raised and CLIENTS[0].count("close") == 1, "3f: closed after error")

    # (4) argument parsing
    check(mod.parse_args([]).reset_delete_all_data is False, "4: no args -> False")
    check(mod.parse_args(["--reset-delete-all-data"]).reset_delete_all_data is True, "4: flag -> True")
    try:
        mod.parse_args(["--bogus"])
        got = False
    except SystemExit:
        got = True
    check(got, "4: unknown flag -> SystemExit")

    # (5) the __main__ wiring: flag reaches setup_weaviate_schema
    src = open(_TARGET, encoding="utf-8").read()
    tail = src.split('if __name__ == "__main__":', 1)[1]
    seen = []
    ns = {"__name__": "__main__", "parse_args": mod.parse_args,
          "setup_weaviate_schema": lambda **k: seen.append(k)}
    for argv, want in ((["x"], False), (["x", "--reset-delete-all-data"], True)):
        old = sys.argv
        sys.argv = argv
        try:
            exec(compile("if True:" + tail, _TARGET, "exec"), ns)
        finally:
            sys.argv = old
        check(seen and seen[-1] == {"reset_delete_all_data": want}, "5: main passes %s" % want)
    check(len(seen) == 2, "5: two main runs")

    # (6) what the run prints: a no-op run must not claim it set anything up
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _run(mod, both)
    out = buf.getvalue()
    check("Nothing created" in out and "setup complete" not in out, "6: both exist -> 'Nothing created', no banner")
    check(out.count("exists: left untouched") == 2, "6: both exist -> two 'left untouched' lines")
    check(out.count("run evolve_schema.py") == 2, "6: both exist -> each note points to evolve_schema.py")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _run(mod, {"TheologicalEntity"})
    out = buf.getvalue()
    lines = out.splitlines()
    check(any(l.startswith("TheologicalEntity exists: left untouched") for l in lines)
          and not any(l.startswith("CommentaryChunk exists") for l in lines), "6: one exists -> only it is 'left untouched'")
    check("Created: CommentaryChunk" in out and "Nothing created" not in out, "6: one exists -> banner names what was created")

    print("checks %d, failures %d" % (CHECKS, FAILURES))
    if CHECKS != EXPECTED_CHECKS:
        print("EXPECTED_CHECKS mismatch: ran %d, expected %d" % (CHECKS, EXPECTED_CHECKS))
        return 1
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
