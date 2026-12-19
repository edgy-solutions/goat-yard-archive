# -*- coding: utf-8 -*-
"""Born-test for gloss_private: the letter-name spellings read from the private repo (acedbef9).

RUN (needs GYA_DATA_ROOT and GYA_DV_WORKTREE, as every paths-setting consumer does):
    python -B -X utf8 pipeline/reextract/test_gloss_private.py

Every check is counted, never raised, and the CHECK COUNT is asserted against a pin at the end:
a check that stops existing is itself a failure.  It contacts no server.

What is proven:
 1 THE SETTING IS THE PATHS SETTING.  gloss_private reads the same variable as
   pipeline/common/paths_reader.py, read from the loaded module, not from its text.
 2 EVERY REFUSAL IS LIVE, by breaking its input on purpose: the variable unset, naming a file,
   naming a folder without the pinned file, a one-byte change to a true copy, a malformed token,
   an unknown key, a value entry used as a token.  The true copy in the same temp folder LOADS,
   so the guard admits as well as refuses.
 3 THE FILES AND THE PRIVATE FILE AGREE.  The keys the six files use (tokens plus spelling()
   calls) are exactly the private file's keys; each token sits once, in the file its entry
   names; filling every file leaves no token behind.
 4 NO JOINED LETTER-NAME WORD IS LEFT IN THE SIX FILES, by a detector that is shown to see:
   it finds planted joins, ignores a lone name, and finds the join in every private original
   that has one -- the real notation, not a fixture's.

What this does NOT prove: that no spelling survives in some other notation.  Comma lists, quoted
lists and space-joined names are judged by the private census (rule: contained in a signed
string), not here, because a public test cannot hold the signed strings.  Nor does it judge
Hebrew code points in these files: ruling af5dc1f9 kept those that are text of an allowed public
sample span and moved the one that is not (bind.p523_next_word), by the private census.
"""
import ast
import importlib.util
import io
import os
import pathlib
import re
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gloss_private as GP  # noqa: E402

SIX = ("hebrew_glyph_card.py", "classify45_sheet.py", "hebrew_bind.py", "glyph_abstention.py",
       "hebrew_point_and_name.py", "confusable_vocab.py")
# private originals the joined-name detector is NOT expected to see, and why:
#   abstention.note_example   a comma list ("x, y, z")
#   glyph_card.geometry_word  a quoted list beside code points
#   bind.p523_next_word       code points, not letter names (ruling af5dc1f9)
NOT_JOINED = {"abstention.note_example", "glyph_card.geometry_word", "bind.p523_next_word"}
N_CHECKS = 27  # 26 ck() call sites; the last runs twice (two files)

_n = {"ok": 0, "fail": 0}


def ck(cond, label, detail=""):
    if cond:
        _n["ok"] += 1
        print("  ok    %s" % label)
    else:
        _n["fail"] += 1
        print("  FAIL  %s   <- %s" % (label, detail))


def refuses(fn, frag):
    GP._CACHE.clear()
    try:
        fn()
    except GP.GlossSpellingsAbsent as e:
        return frag in str(e), str(e)[:160]
    except Exception as e:  # a different exception is not the loud refusal the module promises
        return False, "%s: %s" % (type(e).__name__, str(e)[:120])
    return False, "no refusal"


def letter_names():
    src = io.open(HERE / "hebrew_glyph_card.py", encoding="utf-8").read()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "LETTER":
            return sorted(ast.literal_eval(node.value))
    return []


def joined_detector(names):
    alts = sorted((n.replace("final_", r"final[\s_-]+") for n in names), key=len, reverse=True)
    name = "(?:%s)" % "|".join(alts)
    return re.compile(r"(?<![A-Za-z])%s(?:[ \t]*(?:-|\+)\s*(?:#\s*)?%s)+(?![A-Za-z])"
                      % (name, name), re.I)


def main():
    root = os.environ.get(GP.DV_VAR)
    repo = next(d for d in HERE.parents if (d / ".git").exists())
    spec = importlib.util.spec_from_file_location("paths_reader",
                                                  repo / "pipeline/common/paths_reader.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)

    print("(1) the setting")
    ck(GP.DV_VAR == pr.DV_VAR, "gloss_private reads the paths setting's private-worktree variable",
       (GP.DV_VAR, pr.DV_VAR))
    GP._CACHE.clear()
    entries = GP._load()
    ck(GP._CACHE["p"] == os.path.join(root, *GP.DATA_DIR_REL, GP.DATA_FILE),
       "the pinned file loads from under that worktree", GP._CACHE.get("p"))
    ck(len(entries) > 0, "the private file holds entries", len(entries))

    print("(2) every refusal, by breaking its input")
    real = GP.data_path()
    tmp = tempfile.mkdtemp()
    try:
        aud = os.path.join(tmp, *GP.DATA_DIR_REL)
        os.makedirs(aud)
        saved = os.environ.get(GP.DV_VAR)
        try:
            os.environ.pop(GP.DV_VAR, None)
            r = refuses(lambda: GP.fill("<<gloss:%s>>" % sorted(entries)[0]), "is not set")
            ck(r[0], "variable unset: a token refuses", r[1])
            GP._CACHE.clear()
            ck(GP.fill("no token here") == "no token here",
               "variable unset: text with no token comes back unchanged, nothing read")
            os.environ[GP.DV_VAR] = str(HERE / "gloss_private.py")
            r = refuses(GP._load, "is not a folder")
            ck(r[0], "variable names a file: refuses", r[1])
            os.environ[GP.DV_VAR] = tmp
            r = refuses(GP._load, "is not in")
            ck(r[0], "worktree without the pinned file: refuses", r[1])
            dst = os.path.join(aud, GP.DATA_FILE)
            shutil.copyfile(real, dst)
            GP._CACHE.clear()
            try:
                GP._load()
                admitted = True
            except GP.GlossSpellingsAbsent as e:
                admitted = str(e)[:160]
            ck(admitted is True, "a true copy in the same temp worktree LOADS (the guard admits)",
               admitted)
            b = bytearray(io.open(dst, "rb").read())
            i = b.index(b'"kind"')
            b[i + 1] = ord("K")
            io.open(dst, "wb").write(bytes(b))
            r = refuses(GP._load, "is pinned to")
            ck(r[0], "one byte changed: refuses on the pin", r[1])
        finally:
            if saved is None:
                os.environ.pop(GP.DV_VAR, None)
            else:
                os.environ[GP.DV_VAR] = saved
            GP._CACHE.clear()
    finally:
        shutil.rmtree(tmp)
    r = refuses(lambda: GP.fill("x <<gloss:Not A Key>> y"), "well-formed")
    ck(r[0], "a malformed token refuses rather than staying in the text", r[1])
    r = refuses(lambda: GP.fill("<<gloss:no.such_key>>"), "no spelling for key")
    ck(r[0], "an unknown key refuses", r[1])
    vals = sorted(k for k, e in entries.items() if e["use"] == "value")
    ck(len(vals) == 1, "exactly one value entry", vals)
    r = refuses(lambda: GP.fill("<<gloss:%s>>" % vals[0]), "is a value entry")
    ck(r[0], "a value entry used as a token refuses", r[1])
    GP._CACHE.clear()
    entries = GP._load()

    print("(3) the six files and the private file agree")
    text = {f: io.open(HERE / f, encoding="utf-8").read() for f in SIX}
    ck(all(len(t) > 1000 for t in text.values()), "all six files read",
       {f: len(t) for f, t in text.items()})
    tok = {}
    for f, t in text.items():
        for k in GP.TOKEN.findall(t):
            tok.setdefault(k, []).append(f)
    calls = {}
    for f, t in text.items():
        for k in re.findall(r'gloss_private\.spelling\("([a-z0-9_.]+)"\)', t):
            calls.setdefault(k, []).append(f)
    ck(set(tok) | set(calls) == set(entries),
       "keys used by the files == keys in the private file",
       (sorted(set(entries) - set(tok) - set(calls)), sorted((set(tok) | set(calls)) - set(entries))))
    ck(all(len(v) == 1 and "pipeline/reextract/" + v[0] == entries[k]["file"]
           for k, v in tok.items()),
       "each token sits once, in the file its entry names",
       {k: v for k, v in tok.items() if len(v) != 1})
    ck(all(entries[k]["use"] != "value" for k in tok) and all(entries[k]["use"] == "value"
                                                              for k in calls),
       "tokens name text entries; spelling() calls name value entries")
    filled = {}
    bad = []
    for f, t in text.items():
        try:
            filled[f] = GP.fill(t)
        except GP.GlossSpellingsAbsent as e:
            bad.append((f, str(e)[:100]))
    ck(not bad and all(GP.OPEN not in t for t in filled.values()),
       "every file fills, and no token is left behind", bad)
    ck(text["confusable_vocab.py"].count(GP.OPEN) == 0,
       "confusable_vocab.py carries no token (it had no spelling to move)")

    print("(4) no joined letter-name word is left, by a detector shown to see")
    names = letter_names()
    ck(len(names) == 27, "the letter table read from hebrew_glyph_card (22 + 5 finals)", len(names))
    det = joined_detector(names)
    plain = [n for n in names if not n.startswith("final_")]
    ck(bool(det.search("x %s y" % "-".join(plain[:3]))), "a planted hyphen join is found")
    finals = [n[len("final_"):] for n in names if n.startswith("final_")]
    ck(bool(det.search("x %s + final %s y" % (plain[0], finals[0]))),
       "a planted plus join with a final form is found")
    ck(not det.search("x %s y, and %s -> %s" % (plain[0], plain[1], plain[2])),
       "a lone name and pair notation are not")
    missed = {k for k, e in entries.items() if not det.search(e["original"])}
    ck(missed == NOT_JOINED, "it finds the join in every private original that has one",
       sorted(missed ^ NOT_JOINED))
    hits = [(f, t[:m.start()].count("\n") + 1) for f, t in text.items() for m in det.finditer(t)]
    ck(hits == [], "no joined letter-name word remains in the six files", hits)
    for f in ("gloss_private.py", "test_gloss_private.py"):
        s = io.open(HERE / f, encoding="utf-8").read()
        ck(not re.search("[%s-%s]" % (chr(0x0590), chr(0x05FF)), s) and not det.search(s),
           "%s holds no Hebrew code point and no joined letter name" % f)

    total = _n["ok"] + _n["fail"]
    print("")
    if total != N_CHECKS:
        print("FAIL: %d checks ran, pinned %d" % (total, N_CHECKS))
        return 1
    print("%s: %d/%d checks" % ("PASS" if _n["fail"] == 0 else "FAIL", _n["ok"], total))
    return 0 if _n["fail"] == 0 else 1


sys.exit(main())
