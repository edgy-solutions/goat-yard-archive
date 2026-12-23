"""Offline tests for sentence_splitter, fetch_punkt_tab and ingest's use of them.

Run: .venv/bin/python -B -I pipeline/scripts/test_sentence_splitter.py
Set GYA_PUNKT_TAB_ZIP to a local punkt_tab.zip to also run the real-data test.
"""
import ast
import contextlib
import http.client
import hashlib
import io
import logging
import os
import re
import socket
import sys
import tempfile
import zipfile
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import nltk.data  # noqa: E402
import fetch_punkt_tab as fpt  # noqa: E402
import sentence_splitter as ss  # noqa: E402

INGEST = os.path.join(HERE, "ingest.py")
EXPECTED_TESTS = 16


def _parse_ingest():
    with open(INGEST, encoding="utf-8") as f:
        return ast.parse(f.read())


def _find_func(tree, cls, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    return item
    raise AssertionError("not found: %s.%s" % (cls, name))


def _sha(b):
    return hashlib.sha256(b).hexdigest()


# Synthetic zip: members are punkt_tab/<lang>/<file>, like the real one.
_FAKE_FILES = {
    "punkt_tab/english/abbrev_types.txt": b"abc\ndef\n",
    "punkt_tab/english/collocations.tab": b"a\tb\n",
    "punkt_tab/english/ortho_context.tab": b"x\t1\n",
    "punkt_tab/english/sent_starters.txt": b"the\n",
    "punkt_tab/README": b"synthetic\n",
}


def _english_pins(files):
    return {"tokenizers/" + k: _sha(v) for k, v in files.items() if "/english/" in k}


def _make_zip(files, extra=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
        for k, v in extra:
            z.writestr(k, v)
    return buf.getvalue()


def _install(zb, dest, files=_FAKE_FILES, zip_sha=None, size=None, pins=None):
    return fpt.install(
        zb, dest,
        zip_sha if zip_sha is not None else _sha(zb),
        size if size is not None else len(zb),
        pins if pins is not None else _english_pins(files),
    )


def _listing(root):
    out = []
    for d, _dirs, fs in os.walk(root):
        for f in fs:
            out.append(os.path.relpath(os.path.join(d, f), root))
    return sorted(out)


def test_missing_raises_without_network():
    old_path = list(nltk.data.path)
    old_connect = socket.socket.connect

    def no_net(self, *a, **k):
        raise AssertionError("network connect attempted")

    with tempfile.TemporaryDirectory() as empty:
        try:
            nltk.data.path[:] = [empty]
            ss.load_tokenizer.cache_clear()
            socket.socket.connect = no_net
            try:
                ss.load_tokenizer()
            except ss.PunktTabMissing as e:
                msg = str(e)
                assert "fetch_punkt_tab.py" in msg and "NLTK_DATA" in msg, msg
                assert "punkt_tab" in msg and "nltk.data.path" in msg
            else:
                raise AssertionError("PunktTabMissing not raised")
        finally:
            socket.socket.connect = old_connect
            nltk.data.path[:] = old_path
            ss.load_tokenizer.cache_clear()


def _load_with_path(folder):
    old_path = list(nltk.data.path)
    try:
        nltk.data.path[:] = [folder]
        ss.load_tokenizer.cache_clear()
        return ss.load_tokenizer()
    finally:
        nltk.data.path[:] = old_path
        ss.load_tokenizer.cache_clear()


def test_load_refuses_unpinned_folder():
    # A folder in the right place whose English files are not the pinned ones.
    with tempfile.TemporaryDirectory() as root:
        for k, v in _FAKE_FILES.items():
            p = os.path.join(root, "tokenizers", *k.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(v)
        try:
            _load_with_path(root)
        except ss.PunktTabMismatch as e:
            assert "pinned sha256" in str(e), str(e)
        else:
            raise AssertionError("PunktTabMismatch not raised for unpinned files")


def test_load_refuses_zipped_install():
    # Only tokenizers/punkt_tab.zip present: nltk can find inside it, but it is not an unpacked folder.
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "tokenizers"))
        with open(os.path.join(root, "tokenizers", "punkt_tab.zip"), "wb") as f:
            f.write(_make_zip(_FAKE_FILES))
        try:
            _load_with_path(root)
        except ss.PunktTabMissing as e:
            assert "not an unpacked folder" in str(e), str(e)
        else:
            raise AssertionError("PunktTabMissing not raised for a zipped install")


def test_pins_are_exactly_the_four_english_files():
    want = {"tokenizers/punkt_tab/english/" + n for n in
            ("abbrev_types.txt", "collocations.tab", "ortho_context.tab", "sent_starters.txt")}
    assert set(ss.PUNKT_TAB_ENGLISH_SHA256) == want, sorted(ss.PUNKT_TAB_ENGLISH_SHA256)
    assert all(len(v) == 64 and int(v, 16) >= 0 for v in ss.PUNKT_TAB_ENGLISH_SHA256.values())


def test_load_ok_offline_adds_abbreviations():
    # A synthetic install with its own pins: it loads, and every custom abbreviation is in the tokenizer.
    old_pins = ss.PUNKT_TAB_ENGLISH_SHA256
    with tempfile.TemporaryDirectory() as root:
        for k, v in _FAKE_FILES.items():
            p = os.path.join(root, "tokenizers", *k.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(v)
        try:
            ss.PUNKT_TAB_ENGLISH_SHA256 = _english_pins(_FAKE_FILES)
            tok = _load_with_path(root)
        finally:
            ss.PUNKT_TAB_ENGLISH_SHA256 = old_pins
    assert ss.ABBREVIATIONS <= set(tok._params.abbrev_types), "custom abbreviations not applied"
    assert "abc" in tok._params.abbrev_types, "the installed abbrev_types.txt was not read"


def test_fetch_installed_makes_no_request_and_io_errors_exit_2():
    old_urlopen = fpt.urllib.request.urlopen
    old_pins = fpt.ss.PUNKT_TAB_ENGLISH_SHA256

    def no_net(*a, **k):
        raise AssertionError("download attempted")

    with tempfile.TemporaryDirectory() as dest:
        try:
            fpt.urllib.request.urlopen = no_net
            # nothing installed, --zip names a missing file: refused with 2, not a traceback
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                assert fpt.main(["--dest", dest, "--zip", os.path.join(dest, "absent.zip")]) == 2
            assert err.getvalue().count("\n") == 1 and err.getvalue().startswith("refused: could not read the zip: FileNotFoundError"), err.getvalue()
            # a broken HTTP reply (not an OSError): refused with 2, one line, not a traceback
            def bad_status(*a, **k):
                raise http.client.BadStatusLine("x")
            fpt.urllib.request.urlopen = bad_status
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                assert fpt.main(["--dest", dest]) == 2
            assert err.getvalue().count("\n") == 1 and err.getvalue().startswith("refused: could not read the zip: BadStatusLine"), err.getvalue()
            fpt.urllib.request.urlopen = no_net
            # an installed, matching folder: 0 with no request
            for k, v in _FAKE_FILES.items():
                p = os.path.join(dest, "tokenizers", *k.split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(v)
            fpt.ss.PUNKT_TAB_ENGLISH_SHA256 = _english_pins(_FAKE_FILES)
            assert fpt.main(["--dest", dest]) == 0
            # an installed, mismatched folder: 2 with no request, left unchanged
            fpt.ss.PUNKT_TAB_ENGLISH_SHA256 = dict(old_pins)
            before = _listing(dest)
            assert fpt.main(["--dest", dest]) == 2
            assert _listing(dest) == before
        finally:
            fpt.urllib.request.urlopen = old_urlopen
            fpt.ss.PUNKT_TAB_ENGLISH_SHA256 = old_pins


def test_ingest_source_scan():
    tree = _parse_ingest()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr == "download":
                base = f.value
                assert not (isinstance(base, ast.Name) and base.id == "nltk"), "nltk.download call"
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "english.pickle" not in node.value
        if isinstance(node, ast.Attribute):
            assert node.attr != "sent_tokenize", "sent_tokenize attribute"
        if isinstance(node, ast.Name):
            assert node.id != "sent_tokenize"
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "sentence_splitter":
            imported |= {a.name for a in node.names if a.asname is None}
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            assert not any(m == "nltk" or m.startswith("nltk.") for m in mods), "ingest imports nltk"
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            assert node.name not in ("load_tokenizer", "split_sentences"), "ingest defines " + node.name
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            assert node.id not in ("load_tokenizer", "split_sentences", "ABBREVIATIONS"), "ingest rebinds " + node.id
        if isinstance(node, ast.Attribute):
            assert node.attr not in ("download", "downloader"), "download attribute"
        if isinstance(node, ast.Name):
            assert node.id not in ("download", "downloader"), "download name"
    assert {"ABBREVIATIONS", "load_tokenizer", "split_sentences"} <= imported, imported
    ps = _find_func(tree, "GillIngestionEngine", "process_sentences")
    calls = [n.func.id for n in ast.walk(ps)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    assert "split_sentences" in calls
    init = _find_func(tree, "GillIngestionEngine", "__init__")
    body = list(init.body)
    if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        body = body[1:]
    first = body[0]
    assert isinstance(first, ast.Expr) and isinstance(first.value, ast.Call), "first stmt not a call"
    fn = first.value.func
    assert isinstance(fn, ast.Name) and fn.id == "load_tokenizer"


def test_process_sentences_labels_and_merges():
    tree = _parse_ingest()
    fn = _find_func(tree, "GillIngestionEngine", "process_sentences")
    fn_copy = ast.FunctionDef(
        name=fn.name, args=fn.args, body=fn.body, decorator_list=[],
        returns=fn.returns, type_comment=None, type_params=[])
    mod = ast.Module(body=[fn_copy], type_ignores=[])
    ast.fix_missing_locations(mod)
    code = compile(mod, "<process_sentences>", "exec")
    fake = ["First sentence here.", "and a lowercase continuation.", "Second one vs.", "Third."]
    ns = {
        "re": re, "logging": logging, "List": List, "Dict": Dict, "Any": Any,
        "Tuple": Tuple, "Optional": Optional, "ABBREVIATIONS": ss.ABBREVIATIONS,
        "split_sentences": lambda text: list(fake),
    }
    exec(code, ns)
    data, lemma = ns["process_sentences"](None, "Gen 1:1", "plain text with no bracket")
    assert lemma == ""
    ids = [d["sentence_id"] for d in data]
    assert ids == ["Gen_1_1_S00", "Gen_1_1_S01"], ids
    assert [d["index"] for d in data] == [0, 1]
    assert data[0]["text"] == "First sentence here. and a lowercase continuation."
    # abbreviation rule ("ver." is 4 chars, over the <=3 limit, so "vs." is used): prev ends with an abbreviation, so "Third." merges into it.
    assert data[1]["text"] == "Second one vs. Third.", data[1]["text"]


def test_install_good_zip():
    zb = _make_zip(_FAKE_FILES)
    with tempfile.TemporaryDirectory() as dest:
        assert _install(zb, dest) == 0
        assert os.path.isfile(os.path.join(dest, "tokenizers", "punkt_tab", "english", "abbrev_types.txt"))
        assert fpt._english_ok(dest, _english_pins(_FAKE_FILES))
        assert not [n for n in os.listdir(os.path.join(dest, "tokenizers")) if n != "punkt_tab"]


def test_install_refuses_unsafe_members():
    with tempfile.TemporaryDirectory() as base:
        dest = os.path.join(base, "d")
        os.makedirs(dest)
        for bad in ("punkt_tab/../evil", "/abs/evil", "punkt_tab\\evil", "other/evil"):
            zb = _make_zip(_FAKE_FILES, extra=[(bad, b"x")])
            before = _listing(base)
            assert _install(zb, dest) == 2, bad
            assert _listing(base) == before, bad
            assert not os.path.exists(os.path.join(dest, "tokenizers", "punkt_tab"))
        # symlink entry
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for k, v in _FAKE_FILES.items():
                z.writestr(k, v)
            zi = zipfile.ZipInfo("punkt_tab/link")
            zi.create_system = 3
            zi.external_attr = (0o120777 << 16)
            z.writestr(zi, "/etc")
        assert _install(buf.getvalue(), dest) == 2
        assert not os.path.exists(os.path.join(dest, "tokenizers", "punkt_tab"))
        assert not os.path.exists(os.path.join(base, "evil"))


def test_install_refuses_wrong_shas_and_cleans_up():
    zb = _make_zip(_FAKE_FILES)
    with tempfile.TemporaryDirectory() as dest:
        assert _install(zb, dest, zip_sha="0" * 64) == 2
        assert _install(zb, dest, size=len(zb) + 1) == 2
        assert not os.path.exists(os.path.join(dest, "tokenizers"))
        pins = _english_pins(_FAKE_FILES)
        k = sorted(pins)[0]
        pins[k] = "0" * 64
        assert _install(zb, dest, pins=pins) == 2
        tok = os.path.join(dest, "tokenizers")
        assert not os.path.exists(os.path.join(tok, "punkt_tab"))
        assert os.listdir(tok) == [], os.listdir(tok)


def test_install_write_error_exits_2():
    # a pinned zip is accepted, then writing fails: DEST is a regular file
    zb = _make_zip(_FAKE_FILES)
    with tempfile.TemporaryDirectory() as base:
        dest = os.path.join(base, "plainfile")
        with open(dest, "wb") as f:
            f.write(b"keep\n")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            assert _install(zb, dest) == 2
        assert err.getvalue().count("\n") == 1 and err.getvalue().startswith("refused: could not write the install: "), err.getvalue()
        with open(dest, "rb") as f:
            assert f.read() == b"keep\n"
        assert sorted(os.listdir(base)) == ["plainfile"]


def test_install_cleanup_failure_is_a_note():
    # the temporary folder cannot be removed (rmtree fails): a refusal stays 2 and an install stays 0,
    # with a note, never a traceback; an install is never reported as refused
    zb = _make_zip(_FAKE_FILES)
    real_rmtree = fpt.shutil.rmtree

    def failing_rmtree(path, ignore_errors=False, **k):
        if ignore_errors:
            return  # the failure is swallowed, as the real one does with ignore_errors
        raise PermissionError(13, "denied", path)

    with tempfile.TemporaryDirectory() as dest:
        try:
            fpt.shutil.rmtree = failing_rmtree
            pins = _english_pins(_FAKE_FILES)
            pins[sorted(pins)[0]] = "0" * 64
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                assert _install(zb, dest, pins=pins) == 2
            lines = err.getvalue().splitlines()
            assert len(lines) == 2 and lines[0].startswith("refused: pinned file does not match") \
                and lines[1].startswith("note: could not remove the temporary folder"), lines
            assert not os.path.exists(os.path.join(dest, "tokenizers", "punkt_tab"))
            err = io.StringIO()
            out = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
                assert _install(zb, dest) == 0
            assert out.getvalue().startswith("installed: "), out.getvalue()
            lines = err.getvalue().splitlines()
            assert len(lines) == 1 and lines[0].startswith("note: could not remove the temporary folder"), lines
            assert fpt._english_ok(dest, _english_pins(_FAKE_FILES))
        finally:
            fpt.shutil.rmtree = real_rmtree


def test_install_idempotent_and_refuses_mismatched_existing():
    zb = _make_zip(_FAKE_FILES)
    with tempfile.TemporaryDirectory() as dest:
        assert _install(zb, dest) == 0
        target = os.path.join(dest, "tokenizers", "punkt_tab", "english", "abbrev_types.txt")
        mtime = os.stat(target).st_mtime_ns
        assert _install(zb, dest) == 0
        assert os.stat(target).st_mtime_ns == mtime
        with open(target, "wb") as f:
            f.write(b"changed\n")
        before = _listing(dest)
        assert _install(zb, dest) == 2
        assert _listing(dest) == before
        with open(target, "rb") as f:
            assert f.read() == b"changed\n"


def test_abbreviations():
    assert len(ss.ABBREVIATIONS) == ss.ABBREVIATIONS_COUNT == 120
    joined = "\n".join(sorted(ss.ABBREVIATIONS)).encode()
    assert _sha(joined) == ss.ABBREVIATIONS_SHA256, "abbreviation set changed"
    for a in ("ver", "ibid", "gen", "xlix", "l"):
        assert a in ss.ABBREVIATIONS, a


def test_real_data_if_provided():
    zpath = os.environ.get("GYA_PUNKT_TAB_ZIP")
    if not zpath:
        print("SKIP real-data: GYA_PUNKT_TAB_ZIP not set")
        return "skip"
    with open(zpath, "rb") as f:
        data = f.read()
    old_path = list(nltk.data.path)
    with tempfile.TemporaryDirectory() as dest:
        try:
            rc = fpt.install(data, dest, ss.PUNKT_TAB_ZIP_SHA256, ss.PUNKT_TAB_ZIP_SIZE,
                             ss.PUNKT_TAB_ENGLISH_SHA256)
            assert rc == 0
            nltk.data.path[:] = [dest]
            ss.load_tokenizer.cache_clear()
            assert ss.load_tokenizer() is not None
            out = ss.split_sentences(
                "He said this, ver. 3 of the same. See ibid. p. 4 for more. Then he left.")
            assert len(out) > 1, out
            for s in out:
                assert not s.endswith("ver."), out
                assert not s.endswith("ibid."), out
        finally:
            nltk.data.path[:] = old_path
            ss.load_tokenizer.cache_clear()


if __name__ == "__main__":
    import traceback
    fns = [v for k, v in sorted(globals().items())
           if k.startswith("test_") and callable(v)]
    assert len(fns) == EXPECTED_TESTS, \
        "collected %d tests, expected %d" % (len(fns), EXPECTED_TESTS)
    p = f = k = 0
    for fn in fns:
        try:
            if fn() == "skip":
                k += 1
                print("  SKIP %s" % fn.__name__)
                continue
            p += 1
            print("  PASS %s" % fn.__name__)
        except Exception:
            f += 1
            print("  FAIL %s" % fn.__name__)
            traceback.print_exc()
    assert p + f + k == EXPECTED_TESTS
    print("\n%d/%d passed, %d skipped" % (p, p + f, k))
    raise SystemExit(1 if f else 0)
