"""Install NLTK's punkt_tab sentence data once, checked against pinned sha256.

Operator step; never run at import. One GET of the pinned URL (or --zip for a
local copy). Does not use nltk.download, whose index is not pinned.

    uv run --extra pipeline pipeline/scripts/fetch_punkt_tab.py --dest ~/nltk_data
    export NLTK_DATA=~/nltk_data
"""
import argparse
import hashlib
import http.client
import io
import os
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sentence_splitter as ss  # noqa: E402


class _Refused(Exception):
    pass


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _english_ok(root, english_sha256):
    """True when every pinned English file under root matches. Pins are keyed
    'tokenizers/punkt_tab/english/<file>' relative to the data folder."""
    for rel, want in english_sha256.items():
        p = os.path.join(root, *rel.split("/"))
        if not os.path.isfile(p) or _sha256_file(p) != want:
            return False
    return True


def _check_member(info):
    name = info.filename
    if name.startswith("/") or "\\" in name or (len(name) > 1 and name[1] == ":"):
        raise _Refused("refused zip member (absolute or backslash name): %r" % name)
    parts = name.split("/")
    if ".." in parts:
        raise _Refused("refused zip member (parent reference): %r" % name)
    if parts[0] != "punkt_tab":
        raise _Refused("refused zip member outside punkt_tab/: %r" % name)
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise _Refused("refused zip member (symlink): %r" % name)


def _remove_tmp(path):
    """Remove our temporary folder; never raises. Says so if it could not."""
    shutil.rmtree(path, ignore_errors=True)
    if os.path.lexists(path):
        print("note: could not remove the temporary folder %s" % path, file=sys.stderr)


def install(zip_bytes, dest, zip_sha256, size, english_sha256):
    """Install punkt_tab under dest/tokenizers. Returns 0 ok, 2 refused."""
    tmp = None
    try:
        if len(zip_bytes) != size:
            raise _Refused("zip size %d is not the pinned %d" % (len(zip_bytes), size))
        if hashlib.sha256(zip_bytes).hexdigest() != zip_sha256:
            raise _Refused("zip sha256 does not match the pin")

        tok_dir = os.path.join(dest, "tokenizers")
        final = os.path.join(tok_dir, "punkt_tab")
        if os.path.lexists(final):
            if _english_ok(dest, english_sha256):
                print("already installed: %s" % final)
                print("export NLTK_DATA=%s" % dest)
                return 0
            raise _Refused("%s exists and does not match the pins; left unchanged" % final)

        try:
            zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        except zipfile.BadZipFile:
            raise _Refused("not a valid zip file") from None
        with zf:
            infos = zf.infolist()
            for info in infos:
                _check_member(info)

            os.makedirs(tok_dir, exist_ok=True)
            tmp = tempfile.mkdtemp(prefix=".punkt_tab_tmp_", dir=tok_dir)
            tmp_real = os.path.realpath(tmp)
            for info in infos:
                target = os.path.realpath(os.path.join(tmp, *info.filename.split("/")))
                if target != tmp_real and not target.startswith(tmp_real + os.sep):
                    raise _Refused("refused zip member (escapes target): %r" % info.filename)
                if info.is_dir():
                    os.makedirs(target, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)

        # Pins are relative to the data folder; tmp plays that role's "tokenizers".
        for rel, want in english_sha256.items():
            sub = rel.split("/", 1)[1]
            p = os.path.join(tmp, *sub.split("/"))
            if not os.path.isfile(p):
                raise _Refused("pinned file missing in zip: %s" % rel)
            if _sha256_file(p) != want:
                raise _Refused("pinned file does not match its sha256: %s" % rel)

        os.replace(os.path.join(tmp, "punkt_tab"), final)
        left, tmp = tmp, None  # installed from here on: a cleanup failure is a note, not a refusal
        _remove_tmp(left)
        print("installed: %s" % final)
        print("export NLTK_DATA=%s" % dest)
        return 0
    except _Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    except OSError as e:  # e.g. DEST is a file, the disk is full or read-only
        print("refused: could not write the install: %s: %.200s" % (type(e).__name__, e), file=sys.stderr)
        return 2
    finally:
        if tmp is not None:
            _remove_tmp(tmp)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dest", required=True, help="NLTK data folder; result is DEST/tokenizers/punkt_tab")
    ap.add_argument("--zip", help="install from a local copy instead of downloading")
    args = ap.parse_args(argv)
    dest = os.path.abspath(os.path.expanduser(args.dest))

    final = os.path.join(dest, "tokenizers", "punkt_tab")
    if os.path.lexists(final):  # decided before any download: an installed machine makes no request
        if _english_ok(dest, ss.PUNKT_TAB_ENGLISH_SHA256):
            print("already installed: %s" % final)
            print("export NLTK_DATA=%s" % dest)
            return 0
        print("refused: %s exists and does not match the pins; left unchanged" % final, file=sys.stderr)
        return 2
    try:
        if args.zip:
            with open(args.zip, "rb") as f:
                data = f.read(ss.PUNKT_TAB_ZIP_SIZE + 1)
        else:
            with urllib.request.urlopen(ss.PUNKT_TAB_URL, timeout=60) as r:
                data = r.read(ss.PUNKT_TAB_ZIP_SIZE + 1)
    except (OSError, urllib.error.URLError, http.client.HTTPException) as e:  # URLError is an OSError; named for the reader
        print("refused: could not read the zip: %s: %.200s" % (type(e).__name__, e), file=sys.stderr)
        return 2
    return install(data, dest, ss.PUNKT_TAB_ZIP_SHA256, ss.PUNKT_TAB_ZIP_SIZE,
                   ss.PUNKT_TAB_ENGLISH_SHA256)


if __name__ == "__main__":
    sys.exit(main())
