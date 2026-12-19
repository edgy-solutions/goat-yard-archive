# -*- coding: utf-8 -*-
"""Letter-name spellings for six public files, read from the private repo (ruling acedbef9).

Under ruling 55165e16 a Hebrew string spelled out in letter names counts as truth text, and truth
text lives only in the private repo.  Ruling acedbef9 (option b) keeps the six files public and
moves ONLY those spellings: where a file used to spell a word, it now carries a pointer token,
<<gloss:KEY>>, and the spelling sits in one content-addressed file under the private worktree.

  fill(text)     replaces every token in `text` with its spelling.  Text with no token comes back
                 unchanged and nothing is read, so prose that is only displayed costs nothing.
  spelling(key)  returns one spelling: a string, or a list for an entry whose use is "value".

REFUSES LOUDLY (GlossSpellingsAbsent) when:
  - the private-worktree setting (GYA_DV_WORKTREE, the same variable the paths setting reads) is
    unset or does not name a folder;
  - the pinned file is not under <worktree>/reextract_vol1/audits/;
  - its bytes do not hash to the pin, or its kind is not the one this module reads;
  - a token is malformed, names a key the file does not hold, or names a "value" entry.
There is no fallback.  A sheet or record built with the tokens left in, or with a remembered
spelling, would be wrong without saying so; the refusal is the only honest output.

What this does NOT do:
  - The old public history still holds the spellings.  The ruling leaves it as it is.
  - A single letter name and pair notation ("x -> y", "x/y") are not letter-name spellings
    under the rule the census used, and they stay where they are.  Hebrew code points stay too
    when they are text of a public sample span the hook allows (RATCHET_SET in
    hebrew_span_ceiling.py); the one that is not, a reader's extra word in a comment of
    hebrew_bind.py, moved here by the same method under ruling af5dc1f9.
  - Comments and docstrings keep the token: it is a pointer for a reader with the private
    worktree, and nothing at run time reads them.
  - The census that located the sites holds the spellings, so it is private too.
"""
import hashlib
import io
import json
import os
import re

DV_VAR = "GYA_DV_WORKTREE"
DATA_DIR_REL = ("reextract_vol1", "audits")
DATA_FILE = "GLOSSPRIV_six_f978b5cd6bbbf257.json"
DATA_SHA256 = "f978b5cd6bbbf257f7c095a8a598dd2e57c64279319b8599b4dc1f034432c578"
KIND = "gloss_private_spellings"
RULINGS = ("55165e1653d2e01d", "acedbef9a55b683f")

OPEN = "<<gloss:"
TOKEN = re.compile(r"<<gloss:([a-z0-9_.]+)>>")
KEY = re.compile(r"[a-z0-9_.]+")


class GlossSpellingsAbsent(RuntimeError):
    """A letter-name spelling was needed and the private file could not supply it."""


_CACHE = {}


def data_path():
    root = os.environ.get(DV_VAR)
    if not root:
        raise GlossSpellingsAbsent(
            "%s is not set.  The letter-name spellings these files use are private (rulings %s and "
            "%s) and are read only from the private worktree; set %s to it, or do not build this "
            "output." % (DV_VAR, RULINGS[0], RULINGS[1], DV_VAR))
    if not os.path.isdir(root):
        raise GlossSpellingsAbsent("%s names %r, which is not a folder." % (DV_VAR, root))
    p = os.path.join(root, *DATA_DIR_REL, DATA_FILE)
    if not os.path.isfile(p):
        raise GlossSpellingsAbsent(
            "%s is not in %s.  This module is pinned to that file; a worktree that does not hold "
            "it cannot supply the spellings." % (DATA_FILE, os.path.join(root, *DATA_DIR_REL)))
    return p


def _load():
    if "e" in _CACHE:
        return _CACHE["e"]
    p = data_path()
    raw = io.open(p, "rb").read()
    got = hashlib.sha256(raw).hexdigest()
    if got != DATA_SHA256:
        raise GlossSpellingsAbsent(
            "%s hashes to %s, but this module is pinned to %s.  A spelling file that changed "
            "without the pin changing is not the one these files were edited against."
            % (p, got, DATA_SHA256))
    d = json.loads(raw.decode("utf-8"))
    if d.get("kind") != KIND:
        raise GlossSpellingsAbsent("%s has kind %r, not %r." % (p, d.get("kind"), KIND))
    entries = d["entries"]
    for k, e in entries.items():
        if not KEY.fullmatch(k) or e.get("use") not in ("prose", "sheet_text", "value"):
            raise GlossSpellingsAbsent("%s holds a malformed entry %r." % (p, k))
    _CACHE["e"] = entries
    _CACHE["p"] = p
    return entries


def spelling(key):
    entries = _load()
    if key not in entries:
        raise GlossSpellingsAbsent("no spelling for key %r in %s." % (key, _CACHE["p"]))
    return entries[key]["value"]


def _one(m):
    key = m.group(1)
    v = spelling(key)
    if not isinstance(v, str):
        raise GlossSpellingsAbsent(
            "key %r is a value entry (%s), not text; read it with spelling(), not a token."
            % (key, type(v).__name__))
    return v


def fill(text):
    n = text.count(OPEN)
    if n == 0:
        return text
    if len(TOKEN.findall(text)) != n:
        raise GlossSpellingsAbsent(
            "%d gloss token(s) opened but %d well-formed; a malformed token would be left in the "
            "output as if it were text." % (n, len(TOKEN.findall(text))))
    return TOKEN.sub(_one, text)
