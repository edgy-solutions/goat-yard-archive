"""Lane A1: ingest.py refuses HTTP redirects from the embedding server, and a refusal stops the run (Chris 01-01).

A default requests.post follows a 307/308 and re-sends the POST body to the new address. get_ollama_embedding must
pass allow_redirects=False and raise EmbeddingRedirectRefused for any 3xx: one post, nothing followed. Every
try/except whose body reaches the embedding function must re-raise EmbeddingRedirectRefused as its first handler,
so a refusal is never retried, never logged as busy/timeout, never swallowed, and ends the run with a non-zero exit.

ingest.py is never imported (on import it reads a .env file): the code under test is taken out of the file with
ast and executed against fakes (requests, weaviate, logging, time, Path). No network, no server, no disk writes.

  .venv/bin/python -B -I -m pytest -p no:cacheprovider test/test_ingest_no_redirect.py
  .venv/bin/python -B -I test/test_ingest_no_redirect.py

What this does NOT solve: it covers only the embedding call and the try/except statements on its call path. The
Weaviate client and the BAML client in ingest.py send through their own libraries, whose redirect handling is not
checked here. process_page as a whole is not executed: only its chunk retry loop, lifted out by ast (see
chunk_retry_loop), is run with fakes.
"""
import ast
import builtins
import copy
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

INGEST = Path(__file__).resolve().parent.parent / "pipeline" / "scripts" / "ingest.py"
FUNC = "get_ollama_embedding"
EXC = "EmbeddingRedirectRefused"
ENGINE = "GillIngestionEngine"
KWARG = ", allow_redirects=False"
REDIRECTS = (300, 301, 302, 303, 304, 305, 307, 308)   # with allow_redirects=False each is an ordinary response
FOLLOWED = (301, 302, 303, 307, 308)                   # what requests follows by default when Location is set
URL = "http://stub.invalid/api/embeddings"
ELSEWHERE = "http://elsewhere.invalid/api/embeddings"

# Every try/except whose body reaches get_ollama_embedding, as (enclosing function, first line of the try body).
# The check fails if it finds fewer sites than this list names.
EXPECTED_SITES = (
    ("get_or_create_entity", "vector_text = safe_name"),
    ("process_page", "chunk_vector = get_ollama_embedding(vector_content, url=self.ollama_url, model_name=self.ollama_model) if use_client_vectorization else None"),
    ("run_batch", "chunks = self.process_page(page_name, data_path, alignment_path, qwen_path, volume_override, recycle_entities, cache_path)"),
)


# ---------------------------------------------------------------- source extraction (no import of ingest.py)

def source_text():
    return INGEST.read_text(encoding="utf-8")


def parse():
    return ast.parse(source_text())


def top_level(tree, name, kind=ast.FunctionDef):
    found = [n for n in tree.body if isinstance(n, kind) and n.name == name]
    assert len(found) == 1, f"{name} defined {len(found)} times at top level of {INGEST.name}"
    return found[0]


def method(tree, name):
    cls = top_level(tree, ENGINE, ast.ClassDef)
    found = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name]
    assert len(found) == 1, f"{ENGINE}.{name} defined {len(found)} times"
    return found[0]


def run_nodes(ns, nodes):
    mod = ast.fix_missing_locations(ast.Module(body=list(nodes), type_ignores=[]))
    exec(compile(mod, str(INGEST), "exec"), ns)
    return ns


# ---------------------------------------------------------------- fakes

class FakeHTTPError(Exception):
    pass


class FakeResponse:
    def __init__(self, status_code, body, headers=None):
        self.status_code, self._body, self.headers = status_code, body, headers or {}

    def raise_for_status(self):              # as requests does: only 4xx and 5xx raise
        if 400 <= self.status_code < 600:
            raise FakeHTTPError(f"{self.status_code} error")

    def json(self):
        return self._body


class FakeRequests:
    """Stands in for the requests module. Records every post. Like requests, it FOLLOWS a redirect (a second post to
    the Location, which answers 200 with an embedding) unless allow_redirects is False, so one post means refused."""

    def __init__(self, status_code=200, body=None, location=ELSEWHERE):
        self.status_code, self.body, self.location, self.posts = status_code, body, location, []

    def post(self, url, **kw):
        self.posts.append((url, kw))
        if url == self.location:
            return FakeResponse(200, {"embedding": [0.9]})
        headers = {"Location": self.location} if self.location and 300 <= self.status_code < 400 else {}
        reply = FakeResponse(self.status_code, self.body if self.body is not None else {}, headers)
        if kw.get("allow_redirects", True) is not False and self.status_code in FOLLOWED and "Location" in headers:
            return self.post(headers["Location"], **kw)
        return reply


class Recorder:
    """Stands in for logging / time: records every call by name."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a, **k: self.calls.append((name, a, k))


class FakeStatusError(Exception):
    def __init__(self, status_code=500):
        super().__init__(f"status {status_code}")
        self.status_code = status_code


class FakeWeaviate:
    class util:
        @staticmethod
        def generate_uuid5(obj):
            return "uuid-" + json.dumps(obj, sort_keys=True)

    class exceptions:
        UnexpectedStatusCodeError = FakeStatusError


class _Cond:
    def __and__(self, other):
        return self

    def equal(self, value):
        return self


class FakeWvc:
    class query:
        class Filter:
            @staticmethod
            def by_property(name):
                return _Cond()


class FakeOs:
    @staticmethod
    def getenv(key, default=None):
        return default


class FakeData:
    def __init__(self, fail=None):
        self.inserts, self.fail = [], fail

    def insert(self, **kw):
        self.inserts.append(kw)
        if self.fail is not None:
            raise self.fail

    def replace(self, **kw):
        self.inserts.append(kw)


class FakeQuery:
    def fetch_object_by_id(self, uuid):
        return None

    def fetch_objects(self, **kw):
        class R:
            objects = []
        return R()


class FakeCollection:
    def __init__(self, fail=None):
        self.data, self.query = FakeData(fail), FakeQuery()


def fake_import(name, *a, **k):
    if name == "weaviate" or name.startswith("weaviate."):
        return FakeWeaviate
    if name == "traceback":
        return builtins.__import__(name, *a, **k)
    raise ImportError(f"test namespace refuses import of {name!r}")


def namespace(fake_requests, tree, log=None, clock=None):
    """A namespace holding the real EmbeddingRedirectRefused and get_ollama_embedding from the file, with fakes."""
    ns = {
        "__builtins__": dict(vars(builtins), __import__=fake_import),
        "requests": fake_requests,
        "logging": log if log is not None else Recorder(),
        "time": clock if clock is not None else Recorder(),
        "weaviate": FakeWeaviate,
        "wvc": FakeWvc,
        "os": FakeOs,
        "json": json,
        "Optional": Optional,
        "List": List,
        "Dict": Dict,
        "Any": Any,
        "Tuple": Tuple,
    }
    return run_nodes(ns, [top_level(tree, EXC, ast.ClassDef), top_level(tree, FUNC)])


def load(fake, src=None):
    """get_ollama_embedding (from src, or from the file) bound to the fake requests."""
    tree = ast.parse(src) if src is not None else parse()
    ns = namespace(fake, tree)
    return ns[FUNC], ns[EXC]


def function_source():
    text = source_text()
    return ast.get_source_segment(text, top_level(ast.parse(text), FUNC))


def mutate_function(old, new):
    """The whole file's source with one change made inside get_ollama_embedding only."""
    text, fsrc = source_text(), function_source()
    assert fsrc.count(old) == 1, f"anchor {old!r} found {fsrc.count(old)} times in {FUNC}"
    return text.replace(fsrc, fsrc.replace(old, new))


# ---------------------------------------------------------------- the embedding function

def check_allow_redirects_false(src=None):
    fake = FakeRequests(200, {"embedding": [0.5]})
    fn, _ = load(fake, src)
    fn("t", url=URL)
    assert len(fake.posts) == 1 and fake.posts[0][1].get("allow_redirects") is False, fake.posts


def check_each_redirect_refused(src=None):
    for code in REDIRECTS:
        for location in (ELSEWHERE, None):
            fake = FakeRequests(code, {}, location)
            fn, exc = load(fake, src)
            try:
                fn("t", url=URL)
            except exc as e:
                assert "redirect" in str(e) and str(code) in str(e), str(e)
            except Exception as e:  # noqa: BLE001 - any other outcome is a failed check, not an error
                raise AssertionError(f"{code} (Location {location}) raised {type(e).__name__}, not {EXC}: {e}")
            else:
                raise AssertionError(f"no {EXC} for {code} (Location {location})")
            assert [u for u, _ in fake.posts] == [URL], (code, location, fake.posts)


def test_allow_redirects_false_is_passed():
    check_allow_redirects_false()


def test_each_redirect_status_raises_after_one_post_and_is_not_followed():
    check_each_redirect_refused()


def test_refusal_class_is_a_runtime_error():
    _, exc = load(FakeRequests())
    assert issubclass(exc, RuntimeError) and exc is not RuntimeError


def test_200_with_embedding_returns_it():
    fake = FakeRequests(200, {"embedding": [0.25, 0.75]})
    fn, _ = load(fake)
    assert fn("t", url=URL) == [0.25, 0.75] and len(fake.posts) == 1


def test_500_still_raises_through_raise_for_status():
    fake = FakeRequests(500, {})
    fn, _ = load(fake)
    try:
        fn("t", url=URL)
    except FakeHTTPError:
        pass
    else:
        raise AssertionError("a 500 did not raise")
    assert len(fake.posts) == 1


def test_mutant_without_allow_redirects_fails_the_checks():
    src = mutate_function(KWARG, "")
    for check in (check_allow_redirects_false, check_each_redirect_refused):
        try:
            check(src)
        except AssertionError:
            continue
        raise AssertionError(f"the mutant without allow_redirects=False passed {check.__name__}")


def test_mutant_without_the_3xx_check_fails_the_redirect_check():
    src = mutate_function("if 300 <= response.status_code < 400:", "if False:")
    try:
        check_each_redirect_refused(src)
    except AssertionError:
        return
    raise AssertionError("the mutant without the 3xx check passed the redirect check")


# ---------------------------------------------------------------- AST check: every try on the path re-raises first

def functions_with_scope(tree):
    """(name, node) for every function and method, plus ('<module>', stmts) for module-level code."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.name, node))
    module_code = [n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    out.append(("<module>", ast.Module(body=module_code, type_ignores=[])))
    return out


def called_names(node):
    names = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Name):
                names.add(n.func.id)
            elif isinstance(n.func, ast.Attribute):
                names.add(n.func.attr)
    return names


def reaching_names(tree):
    """Names of the functions that call get_ollama_embedding, directly or through another such function."""
    scopes = functions_with_scope(tree)
    reach, changed = {FUNC}, True
    while changed:
        changed = False
        for name, node in scopes:
            if name not in reach and called_names(node) & reach:
                reach.add(name)
                changed = True
    return reach


def enclosing_function(tree, target):
    best = "<module>"
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(n is target for n in ast.walk(node)):
            best = node.name   # ast.walk is breadth-first, so the last match is the innermost
    return best


def first_line(stmt):
    return ast.unparse(stmt).splitlines()[0]


def redirect_sites(tree):
    """Every Try whose body calls a function that reaches get_ollama_embedding."""
    reach = reaching_names(tree)
    sites = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            body_calls = set().union(*(called_names(s) for s in node.body))
            if body_calls & reach:
                sites.append(node)
    return sites


def reraises_first(try_node):
    if not try_node.handlers:
        return True    # try/finally with no handler lets every exception through
    h = try_node.handlers[0]
    return (isinstance(h.type, ast.Name) and h.type.id == EXC and h.name is None
            and len(h.body) == 1 and isinstance(h.body[0], ast.Raise) and h.body[0].exc is None)


def check_sites(tree):
    sites = redirect_sites(tree)
    found = [(enclosing_function(tree, t), first_line(t.body[0]), t.lineno) for t in sites]
    bad = [f for f, t in zip(found, sites) if not reraises_first(t)]
    assert not bad, f"try/except without 'except {EXC}: raise' first: {bad}"
    assert len(found) >= len(EXPECTED_SITES), f"found {len(found)} sites, expected at least {len(EXPECTED_SITES)}: {found}"
    missing = [e for e in EXPECTED_SITES if e not in [(f, l) for f, l, _ in found]]
    assert not missing, f"expected sites not found: {missing}; found {found}"
    return found


def test_every_try_on_the_embedding_path_reraises_the_refusal_first():
    found = check_sites(parse())
    for func, line, lineno in found:
        print(f"     site: {func} try at line {lineno}: {line[:70]}")


def test_in_memory_mutants_fail_the_site_check():
    tree = parse()
    n = len(redirect_sites(tree))
    assert n >= len(EXPECTED_SITES), n
    kinds = {
        "handler removed": lambda t: t.handlers.pop(0),
        "handler moved second": lambda t: t.handlers.append(t.handlers.pop(0)),
        "handler body 'pass'": lambda t: t.handlers[0].body.__setitem__(0, ast.Pass()),
    }
    for index in range(n):
        for kind, change in kinds.items():
            mutant = copy.deepcopy(tree)
            change(redirect_sites(mutant)[index])
            try:
                check_sites(mutant)
            except AssertionError:
                continue
            raise AssertionError(f"site {index} mutant '{kind}' passed the site check")


# ---------------------------------------------------------------- behaviour at each call site (executed with fakes)

class EntitySelf:
    ollama_url, ollama_model = URL, "m"

    def __init__(self, fail=None):
        self.entity_cache, self.entities, self.ensured = {}, FakeCollection(fail), []

    @staticmethod
    def compute_search_key(name):
        return name.lower()

    @staticmethod
    def compute_display_normalized_name(name):
        return name

    def _ensure_category_on_entity(self, uuid, category):
        self.ensured.append((uuid, category))


def entity_function(fake, tree=None, log=None):
    tree = tree or parse()
    ns = namespace(fake, tree, log=log)
    run_nodes(ns, [method(tree, "get_or_create_entity")])
    return ns["get_or_create_entity"], ns[EXC]


def check_entity_redirect(tree=None):
    for code in REDIRECTS:
        fake, me = FakeRequests(code, {}), EntitySelf()
        fn, exc = entity_function(fake, tree)
        try:
            fn(me, "Abram", "Person", None, "d", "OT", None)
        except exc:
            pass
        else:
            raise AssertionError(f"get_or_create_entity did not raise {EXC} on {code}")
        assert [u for u, _ in fake.posts] == [URL], fake.posts
        assert me.entities.data.inserts == [] and me.entity_cache == {}, "entity written after a refused redirect"


def test_entity_path_raises_the_refusal_and_writes_nothing():
    check_entity_redirect()


def test_entity_path_controls_200_creates_and_500_still_returns_none():
    fn, _ = entity_function(FakeRequests(200, {"embedding": [0.5]}))
    me = EntitySelf()
    assert fn(me, "Abram", "Person", None, "d", "OT", None) is not None and len(me.entities.data.inserts) == 1
    fn, _ = entity_function(FakeRequests(500, {}))
    me = EntitySelf()
    assert fn(me, "Abram", "Person", None, "d", "OT", None) is None   # other errors keep the old path


def test_entity_mutant_without_reraise_fails_the_behaviour_check():
    tree = parse()
    t = [s for s in redirect_sites(tree) if enclosing_function(tree, s) == "get_or_create_entity"]
    assert len(t) == 1, t
    t[0].handlers.pop(0)
    try:
        check_entity_redirect(tree)
    except AssertionError:
        return
    raise AssertionError("entity path without the re-raise passed the behaviour check")


LOOP_TEMPLATE = """
def chunk_retry_loop(self, vector_content, use_client_vectorization, verse_ref, volume, page_num, i, lemma,
                     scan_data_to_store, sentence_data, footnotes, cross_refs, needs_resolution, serialized_ents,
                     entity_uuids, chunks_ingested, inserted_successfully, MAX_RETRIES, chunk_uuid_key):
    pass
    return chunks_ingested
"""


def chunk_loop_node(tree):
    fn = method(tree, "process_page")
    loops = [n for n in ast.walk(fn) if isinstance(n, ast.For) and isinstance(n.target, ast.Name)
             and n.target.id == "attempt" and FUNC in called_names(n)]
    assert len(loops) == 1, f"chunk retry loop found {len(loops)} times in process_page"
    return loops[0]


class ChunkSelf:
    ollama_url, ollama_model = URL, "m"

    def __init__(self, fail=None):
        self.chunks, self.has_failures = FakeCollection(fail), False

    @staticmethod
    def parse_verse_ref(ref):
        return "GENESIS", "1:1"


def chunk_loop(fake, tree=None):
    """process_page's own 'for attempt in range(MAX_RETRIES)' statement, lifted out by ast and run with fakes."""
    tree = tree or parse()
    log, clock = Recorder(), Recorder()
    ns = namespace(fake, tree, log=log, clock=clock)
    shell = ast.parse(LOOP_TEMPLATE)
    shell.body[0].body[0] = chunk_loop_node(tree)
    run_nodes(ns, shell.body)

    def call(me):
        return ns["chunk_retry_loop"](me, "text", True, "GENESIS 1:1", 1, 5, 0, "", None, [], [], [], False, [],
                                      [], 0, False, 5, lambda *a: list(a))
    return call, ns[EXC], log, clock


def check_chunk_redirect(tree=None):
    for code in REDIRECTS:
        fake, me = FakeRequests(code, {}), ChunkSelf()
        call, exc, log, clock = chunk_loop(fake, tree)
        try:
            call(me)
        except exc:
            pass
        else:
            raise AssertionError(f"chunk retry loop did not raise {EXC} on {code}")
        assert [u for u, _ in fake.posts] == [URL], f"{code}: {len(fake.posts)} posts"
        assert clock.calls == [], f"{code}: slept {clock.calls}"
        assert not any("busy/timeout" in str(a) for _, a, _ in log.calls), f"{code}: logged as busy/timeout"
        assert me.chunks.data.inserts == [], f"{code}: chunk written after a refused redirect"


def test_chunk_loop_raises_the_refusal_after_one_post_no_retry():
    check_chunk_redirect()


def test_chunk_loop_controls_200_inserts_once_and_other_errors_still_retry():
    call, _, _, clock = chunk_loop(FakeRequests(200, {"embedding": [0.5]}))
    me = ChunkSelf()
    assert call(me) == 1 and len(me.chunks.data.inserts) == 1 and clock.calls == []
    fake = FakeRequests(200, {"embedding": [0.5]})
    call, _, _, clock = chunk_loop(fake)
    me = ChunkSelf(fail=RuntimeError("weaviate down"))
    assert call(me) == 0 and len(fake.posts) == 5 and len(clock.calls) == 4 and me.has_failures


def test_chunk_mutant_without_reraise_fails_the_behaviour_check():
    tree = parse()
    loop = chunk_loop_node(tree)
    tries = [n for n in ast.walk(loop) if isinstance(n, ast.Try) and n in redirect_sites(tree)]
    assert len(tries) == 1, tries
    tries[0].handlers.pop(0)
    try:
        check_chunk_redirect(tree)
    except AssertionError:
        return
    raise AssertionError("chunk loop without the re-raise passed the behaviour check")


class FakePath:
    def __init__(self, *parts):
        self.name = str(parts[-1]) if parts else ""

    def __truediv__(self, other):
        return FakePath(other)

    def exists(self):
        return True

    def mkdir(self, **kw):
        raise AssertionError("run_batch tried to create a folder")

    def glob(self, pattern):
        return [FakePath("p001_alignment.json"), FakePath("p002_alignment.json")]


class BatchSelf:
    def __init__(self, exc_factory):
        self.pages, self.has_failures, self.note_label_refusals = [], False, []
        self.sentences_located = self.sentences_not_located = 0
        self.exc_factory = exc_factory

    def process_page(self, page_name, *a):
        self.pages.append(page_name)
        raise self.exc_factory()


def batch_function(tree=None):
    tree = tree or parse()
    ns = namespace(FakeRequests(), tree)
    ns.update(Path=FakePath, NoteLabelRefused=type("NoteLabelRefused", (ValueError,), {}))
    run_nodes(ns, [method(tree, "run_batch")])
    return ns["run_batch"], ns[EXC]


def check_batch_redirect(tree=None):
    fn, exc = batch_function(tree)
    me = BatchSelf(lambda: exc("redirect status 307; not followed"))
    try:
        fn(me, "d", "a")
    except exc:
        pass
    else:
        raise AssertionError(f"run_batch did not raise {EXC}")
    assert me.pages == ["p001"], f"pages tried after a refused redirect: {me.pages}"


def test_run_batch_stops_on_the_refusal():
    check_batch_redirect()


def test_run_batch_control_other_errors_go_on_to_the_next_page():
    fn, _ = batch_function()
    me = BatchSelf(lambda: RuntimeError("other"))
    assert fn(me, "d", "a") == 0 and me.pages == ["p001", "p002"]


def test_batch_mutant_without_reraise_fails_the_behaviour_check():
    tree = parse()
    t = [s for s in redirect_sites(tree) if enclosing_function(tree, s) == "run_batch"]
    assert len(t) == 1, t
    t[0].handlers.pop(0)
    try:
        check_batch_redirect(tree)
    except AssertionError:
        return
    raise AssertionError("run_batch without the re-raise passed the behaviour check")


def test_engine_exit_does_not_swallow_the_refusal():
    """main() runs the batch inside 'with GillIngestionEngine(...)': __exit__ must not suppress the exception, so it
    reaches the interpreter and the process exits non-zero."""
    tree = parse()
    ns = run_nodes(namespace(FakeRequests(), tree), [method(tree, "__exit__")])

    class Me:
        class client:
            @staticmethod
            def close():
                pass
    _, exc = load(FakeRequests())
    assert not ns["__exit__"](Me(), exc, exc("x"), None)


EXPECTED_TESTS = 19

if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = []
    for name, fn in tests:
        try:
            fn()
            print(f"ok   {name}")
        except Exception as e:  # noqa: BLE001
            failed.append(name)
            print(f"FAIL {name}: {type(e).__name__}: {e}")
    print(f"{len(tests)} checks run, {len(failed)} failed (expected {EXPECTED_TESTS})")
    sys.exit(1 if failed or len(tests) != EXPECTED_TESTS else 0)
