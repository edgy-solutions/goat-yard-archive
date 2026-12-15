# -*- coding: utf-8 -*-
"""Born-test for sig_corrections: the five overturned signed strings.

RUN: python -I -X utf8 pipeline/reextract/test_sig_corrections.py

Every check is counted, never raised.  A raise in a test file ABORTS the suite and leaves its own
ok/fail tally computed over a truncated population -- a harness that cannot tell an abort from a
pass lies in the reassuring direction.  So the tally is printed with the CHECK COUNT asserted
against a pin at the end: if a check stops existing, that is itself a failure.

Four things are proven here, and the last one is what makes the rest worth anything:

 1 THE SHEET IS UNEDITED.  Its stream hash must still be the value Chris's approval is filed
   under.  This test fails the moment someone "fixes" the signature in place -- which is the
   failure mode this module exists to prevent, so it is the first check.

 2 THE TABLE AGREES WITH THE SHEET, BYTE FOR BYTE.  Each `was` must be the exact string the sheet
   carries for that span, and `also_signature_full` must match whether the sheet's row populates
   that field.  A correction whose `was` has drifted would refuse at run time rather than mis-fire
   -- but it would refuse for the whole population, so it is caught here instead.

 3 THE STRINGS AND THE LETTER NAMES AGREE, by a table taken from Unicode and not from this
   module.  Chris reads and answers these by LETTER SHAPE, so the gloss is not decoration: it is
   the form the ruling arrived in, and a gloss that disagrees with its own string means one of the
   two was typed wrong.  The `position` field is checked the same way -- against where the two
   strings actually differ, derived, not trusted.

 4 EVERY GUARD IS PROVEN BY MUTATION.  Each refusal branch is driven by breaking something on
   purpose and asserting the refusal.  A test that only walks the happy path passes identically
   against an apply() whose checks were all deleted, and the checks are the entire point: this
   module's job is to refuse, not to substitute.
"""
import importlib.util as _ilu, pathlib as _pl  # the paths setting: pipeline/common/paths_reader.py reads the dv roots file through GYA_DV_WORKTREE
_prs = _ilu.spec_from_file_location('paths_reader', next(d for d in _pl.Path(__file__).resolve().parents if (d / '.git').exists()) / 'pipeline/common/paths_reader.py')
_prm = _ilu.module_from_spec(_prs); _prs.loader.exec_module(_prm); _R = _prm.for_file(__file__)
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sig_corrections as SC  # noqa: E402

A = _R("C:/Users/cnogr/git/dr-voluminous/reextract_vol1/audits")
SHEET = os.path.join(A, "CONTACT_SHEET_scoring45_adb9a26835533dbc_c26745f4be489471bd.json")

OK = []
FAIL = []


def ck(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print("%-5s %s%s" % ("ok" if cond else "FAIL", name, ("  -- " + detail) if detail else ""))


def ck_raises(name, fn, detail=""):
    """The mutation form: the check PASSES only when the call refuses."""
    try:
        fn()
    except SC.SignatureCorrectionError:
        ck(name, True, detail)
        return
    except Exception as e:                     # a different exception is not the guard firing
        ck(name, False, "raised %s, not SignatureCorrectionError: %s" % (type(e).__name__, e))
        return
    ck(name, False, "returned without refusing -- the guard is not there " + detail)


# ---------------------------------------------------------------- the Unicode letter table
# Built from unicodedata NAMES, not from a list typed here, so the gloss is checked against the
# standard rather than against a second copy of the same belief.
LETTER = {}
for cp in range(0x05D0, 0x05EB):
    ch = chr(cp)
    try:
        n = unicodedata.name(ch)
    except ValueError:
        continue
    if not n.startswith("HEBREW LETTER "):
        continue
    # Unicode spells the five word-final forms "FINAL KAF" etc., which is how Chris names them,
    # so no alias table is needed and none is defined: an alias map is a second place for the
    # spelling to drift, and the point of reading the names from unicodedata is to have one.
    LETTER[n[len("HEBREW LETTER "):].lower()] = ch


def gloss_to_string(gloss):
    """A space-separated list of Hebrew letter names -> the string.  None on an unknown name.

    No example is written here, and that is deliberate: any real six-name gloss IS one of the
    signed strings, and this file is in the public repository.
    """
    toks = gloss.split()
    out, i = [], 0
    while i < len(toks):
        t = toks[i]
        if t == "final" and i + 1 < len(toks):
            t = "final " + toks[i + 1]
            i += 1
        i += 1
        ch = LETTER.get(t)
        if ch is None:
            return None
        out.append(ch)
    return "".join(out)


def positions_of(spec):
    """2 -> {2};  '1 and 3' -> {1, 3}."""
    if isinstance(spec, int):
        return {spec}
    return set(int(x) for x in spec.replace("and", " ").replace(",", " ").split())


# ---------------------------------------------------------------- 1. the sheet is unedited
raw = io.open(SHEET, "rb").read()
sheet_sha = hashlib.sha256(raw).hexdigest()[:16]
ck("sheet_bytes_unedited", sheet_sha == SC.SHEET_BYTES_SHA16,
   "on disk %s, approval filed under %s" % (sheet_sha, SC.SHEET_BYTES_SHA16))
sheet = json.loads(raw.decode("utf-8"))
srows = dict((r["span_id"], r) for r in sheet["rows"])
ck("sheet_has_45_rows", len(sheet["rows"]) == 45, "%d" % len(sheet["rows"]))

# ---------------------------------------------------------------- 2. table vs sheet, byte for byte
for sid in sorted(SC.CORRECTIONS):
    c = SC.CORRECTIONS[sid]
    r = srows.get(sid)
    ck("sheet_has_%s" % sid, r is not None)
    if r is None:
        continue
    ck("was_matches_sheet_%s" % sid, r.get("signature") == c["was"],
       "sheet %r vs table %r" % (r.get("signature"), c["was"]))
    ck("full_flag_matches_sheet_%s" % sid,
       bool(r.get("signature_full") == c["was"]) == bool(c["also_signature_full"]),
       "sheet full=%r, flag=%r" % (r.get("signature_full"), c["also_signature_full"]))
    ck("correction_changes_something_%s" % sid, c["was"] != c["now"])

# ---------------------------------------------------------------- 3. glosses and positions derived
ck("unicode_table_loaded", len(LETTER) >= 27, "%d names" % len(LETTER))
for sid in sorted(SC.CORRECTIONS):
    c = SC.CORRECTIONS[sid]
    for side in ("was", "now"):
        g = gloss_to_string(c[side + "_letters"])
        ck("gloss_%s_%s" % (side, sid), g == c[side],
           "%r glosses to %r, string is %r" % (c[side + "_letters"], g, c[side]))
    if len(c["was"]) == len(c["now"]):
        diff = set(i + 1 for i in range(len(c["was"])) if c["was"][i] != c["now"][i])
        ck("positions_%s" % sid, diff == positions_of(c["position"]),
           "strings differ at %s, field says %s" % (sorted(diff), sorted(positions_of(c["position"]))))
    else:
        ck("positions_%s" % sid, False, "lengths differ; position field cannot be checked")
    ck("provenance_names_a_source_%s" % sid,
       ("card" in c["provenance"] and SC.CARD_SHA16 in c["provenance"])
       or "audit_overlay_20261025" in c["provenance"], c["provenance"][:60])
    ck("qualifier_present_%s" % sid, bool(c["qualifier"].strip()))

ck("p233n4_marked_poor_crop", "poor crop" in SC.CORRECTIONS["p233:n4"]["qualifier"],
   "Chris's item 1 asks for this span to carry that mark")

# ---------------------------------------------------------------- the happy path, from the sheet
for sid in sorted(SC.CORRECTIONS):
    c = SC.CORRECTIONS[sid]
    row = dict(srows[sid])
    out, applied = SC.apply(row)
    ck("apply_corrects_signature_%s" % sid, out["signature"] == c["now"])
    ck("apply_does_not_mutate_input_%s" % sid, row["signature"] == c["was"])
    ck("apply_records_the_old_string_%s" % sid,
       out["signature_corrected"]["from"] == c["was"]
       and out["signature_corrected"]["to"] == c["now"],
       "Chris: 'the old string kept in the record'")
    ck("apply_records_provenance_%s" % sid,
       out["signature_corrected"]["provenance"] == c["provenance"])
    if c["also_signature_full"]:
        ck("apply_corrects_signature_full_%s" % sid, out["signature_full"] == c["now"],
           "the secondary comparison must not keep scoring the superseded string")
    else:
        ck("apply_leaves_absent_full_alone_%s" % sid, out.get("signature_full") is None)

uncorrected = [r for r in sheet["rows"] if r["span_id"] not in SC.CORRECTIONS]
ck("uncorrected_population_is_40", len(uncorrected) == 40, "%d" % len(uncorrected))
u0, uap = SC.apply(dict(uncorrected[0]))
ck("uncorrected_passes_through", uap is None and "signature_corrected" not in u0)

allrows = SC.apply_all([dict(r) for r in sheet["rows"]])
ck("apply_all_returns_the_population", len(allrows) == 45)
ck("apply_all_corrected_exactly_5",
   sum(1 for r in allrows if "signature_corrected" in r) == 5,
   "%d" % sum(1 for r in allrows if "signature_corrected" in r))

# ---------------------------------------------------------------- 4. every guard, by mutation
ck_raises("refuses_already_corrected",
          lambda: SC.apply({"span_id": "p233:n4",
                            "signature": SC.CORRECTIONS["p233:n4"]["now"],
                            "signature_full": SC.CORRECTIONS["p233:n4"]["now"]}),
          "a double join must not silently no-op")

ck_raises("refuses_a_third_string",
          lambda: SC.apply({"span_id": "p233:n4", "signature": u"\u05d0\u05d1\u05d2"}),
          "two edits fighting")

ck_raises("refuses_none_signature",
          lambda: SC.apply({"span_id": "p233:n4", "signature": None}))

ck_raises("refuses_full_not_carrying_superseded",
          lambda: SC.apply({"span_id": "p831:n2",
                            "signature": SC.CORRECTIONS["p831:n2"]["was"],
                            "signature_full": u"\u05d0\u05d1"}),
          "primary corrected, secondary left scoring the overturned string")

ck_raises("refuses_full_present_when_flag_says_primary_only",
          lambda: SC.apply({"span_id": "p254:n1",
                            "signature": SC.CORRECTIONS["p254:n1"]["was"],
                            "signature_full": SC.CORRECTIONS["p254:n1"]["was"]}),
          "the marking is wrong, not the data")

ck_raises("apply_all_refuses_a_short_population",
          lambda: SC.apply_all([dict(r) for r in sheet["rows"]
                                if r["span_id"] != "p798:n0"]),
          "a correction whose span is absent would be dropped, and the count would look right")

# the mutation that proves check 2 is not vacuous: break the table, show the sheet check sees it
_saved = SC.CORRECTIONS["p233:n4"]["was"]
SC.CORRECTIONS["p233:n4"]["was"] = _saved + u"\u05d0"
try:
    ck("sheet_check_is_not_vacuous",
       srows["p233:n4"].get("signature") != SC.CORRECTIONS["p233:n4"]["was"],
       "with `was` mutated, the sheet comparison must now disagree")
    ck_raises("mutated_table_refuses_the_real_row",
              lambda: SC.apply(dict(srows["p233:n4"])),
              "a drifted table refuses rather than mis-fires")
finally:
    SC.CORRECTIONS["p233:n4"]["was"] = _saved
ck("table_restored_after_mutation", SC.CORRECTIONS["p233:n4"]["was"] == _saved)

# The mutation that proves check 3 is not vacuous.
#
# THIS CHECK USED TO CARRY THE SUPERSEDED GLOSS AS A LITERAL: six letter names, typed here in the
# public repository.  They ARE p233:n4's superseded signed string in another encoding (verified:
# glossing them reproduced the table's `was` exactly), so the file this test belongs to
# was split for carrying the strings while the test kept one of them.  The code-point scan I ran
# over the public files returned zero and was true and useless: a gloss has no Hebrew code points.
# The gloss now comes from the PRIVATE table's own `was_letters`, which makes the check stronger
# as well as clean -- it proves the recorded gloss of the superseded string does not produce the
# corrected one, rather than that a string typed here does not.
_wl = SC.CORRECTIONS["p233:n4"]["was_letters"]
ck("gloss_check_is_not_vacuous",
   gloss_to_string(_wl) == SC.CORRECTIONS["p233:n4"]["was"]
   and gloss_to_string(_wl) != SC.CORRECTIONS["p233:n4"]["now"],
   "the superseded gloss must gloss to `was` and NOT to the corrected string")
ck("gloss_rejects_an_unknown_name", gloss_to_string("lamed wibble") is None)

# ---------------------------------------------------------------- the provenance block
rec = SC.record()
ck("record_n_is_5", rec["n"] == 5)
ck("record_sittings_partition",
   sorted(rec["from_cards_20261206"] + rec["from_sitting_20261025"]) == sorted(SC.CORRECTIONS),
   "every correction is tagged with exactly one sitting")
ck("record_cards_are_the_three", rec["from_cards_20261206"] == ["p233:n4", "p254:n1", "p831:n2"],
   "%r" % (rec["from_cards_20261206"],))
ck("record_scores_as_chris_quoted",
   rec["scores_after"]["claude-opus-5-5"] == "33/38"
   and rec["scores_after"]["qwen/qwen3.7-plus"] == "28/38")
ck("record_names_the_sheet_it_does_not_edit",
   rec["sheet_whose_bytes_are_NOT_edited"] == sheet_sha)

# ---------------------------------------------------------------- 5. the split's own guards
# The table moved to dr-voluminous and the module now loads it under a sha256 pin.  A pin nothing
# tests is decoration, so every refusal branch of the loader is driven by breaking a COPY of the
# real file -- never the file itself -- and the real table is asserted back at the end.
_HERE = os.path.dirname(os.path.abspath(__file__))
_src = io.open(os.path.join(_HERE, "sig_corrections.py"), "rb").read().decode("utf-8")
_mine = io.open(os.path.abspath(__file__), "rb").read().decode("utf-8")


def script_cps(text):
    return [c for c in text
            if 0x0590 <= ord(c) <= 0x05FF or 0x0370 <= ord(c) <= 0x03FF
            or 0x1F00 <= ord(c) <= 0x1FFF]


def gloss_pairs(text):
    """Two ADJACENT Hebrew letter names is a two-letter signed string in another encoding."""
    # The tokenizer is the whole check.  A first version split on WHITESPACE only, and a
    # gloss in this repository is as often hyphen-joined, so a six-letter leak written with
    # hyphens would have passed it.  [A-Za-z]+ treats every non-letter as a separator, which
    # is the only tokenizing that punctuation cannot defeat.
    toks = [t.lower() for t in re.findall(r"[A-Za-z]+", text)]
    return [(a, b) for a, b in zip(toks, toks[1:]) if a in LETTER and b in LETTER]


# the code-point scan, which the pre-commit hook also makes
ck("public_module_has_no_hebrew_or_greek", not script_cps(_src),
   "%d code points" % len(script_cps(_src)))
ck("this_test_file_has_no_hebrew_or_greek", not script_cps(_mine),
   "%d code points" % len(script_cps(_mine)))

# the GLOSS scan, which the hook cannot make: it scans code points, and a gloss has none.  This
# block exists because the leak it catches was in THIS file -- the vacuity check above carried six
# letter names that reproduced p233:n4's superseded string exactly, while the code-point scan I ran
# over the same file returned zero and was true and useless.
ck("public_module_has_no_letter_gloss", not gloss_pairs(_src), "%r" % (gloss_pairs(_src)[:2],))
ck("this_test_file_has_no_letter_gloss", not gloss_pairs(_mine), "%r" % (gloss_pairs(_mine)[:2],))
_planted = " ".join(sorted(LETTER)[:3])          # from unicodedata, NOT typed here
ck("the_gloss_scan_can_see_a_planted_gloss", len(gloss_pairs("x " + _planted + " y")) == 2,
   "a scan that cannot find a planted gloss passes on nothing")
ck("the_gloss_scan_sees_a_HYPHEN_joined_gloss",
   len(gloss_pairs("x " + "-".join(sorted(LETTER)[:3]) + " y")) == 2,
   "whitespace-only tokenising would have missed every hyphen-joined gloss")
ck("the_gloss_scan_does_not_fire_on_one_name",
   not gloss_pairs("x " + sorted(LETTER)[0] + " y"),
   "a single letter name is not a string")

# the pin
_p = SC.data_path()
ck("private_table_is_found", os.path.exists(_p), _p)
_praw = io.open(_p, "rb").read()
ck("private_table_matches_the_pin",
   hashlib.sha256(_praw).hexdigest() == SC.DATA_SHA256,
   "on disk %s" % hashlib.sha256(_praw).hexdigest()[:16])
ck("module_records_where_it_loaded_from", SC.record()["private_table_loaded_from"] == _p)

# ---- the loader's refusals, each driven by a broken COPY in the scratchpad
_TMP = os.path.join(os.environ.get("TEMP", "."), "sigcorr_split_guards")
if not os.path.isdir(_TMP):
    os.makedirs(_TMP)
_real_dirs = SC.DATA_DIRS


def with_table(obj_or_bytes):
    """Point DATA_DIRS at a scratch copy and force a reload.  Returns a thunk for ck_raises."""
    raw = (obj_or_bytes if isinstance(obj_or_bytes, bytes)
           else json.dumps(obj_or_bytes, ensure_ascii=False, indent=1,
                           sort_keys=True).encode("utf-8"))
    io.open(os.path.join(_TMP, SC.DATA_FILE), "wb").write(raw)

    def go():
        SC.DATA_DIRS = (_TMP,)
        SC._CACHE.clear()
        return SC._load()
    return go


_d = json.loads(_praw.decode("utf-8"))
try:
    ck_raises("refuses_a_table_whose_bytes_changed",
              with_table(_praw + b"\n"),
              "one appended byte breaks the sha256 pin")
    _short = dict(_d)
    _short["corrections"] = dict((k, v) for k, v in _d["corrections"].items()
                                 if k != SC.CORRECTED_SPANS[0])
    ck_raises("refuses_a_table_with_a_different_span_list", with_table(_short),
              "the span list is public SO THAT this disagreement is visible")
    _drift = dict(_d)
    _drift["provenance_record"] = "SOMETHING_ELSE"
    ck_raises("refuses_a_table_whose_provenance_disagrees", with_table(_drift))
    _scores = dict(_d)
    _scores["scores_after"] = {"claude-opus-5-5": "38/38", "qwen/qwen3.7-plus": "38/38"}
    ck_raises("refuses_a_table_whose_scores_disagree", with_table(_scores),
              "a score drifting between the two copies is the queued-correction failure")

    def absent():
        SC.DATA_DIRS = (os.path.join(_TMP, "no_such_dir"),)
        SC._CACHE.clear()
        return SC._load()
    ck_raises("refuses_when_the_private_tree_is_absent", absent,
              "and the message names the file, so the operator knows what to fetch")
    try:
        absent()
    except SC.SignatureCorrectionError as e:
        ck("the_absent_message_names_the_file", SC.DATA_FILE in str(e))
finally:
    SC.DATA_DIRS = _real_dirs
    SC._CACHE.clear()

# the restore, asserted -- a substitution that is not proven restored leaves the rest of the suite
# measuring a subject nobody chose
ck("DATA_DIRS_restored", SC.DATA_DIRS == _real_dirs)
ck("the_real_table_reloads_after_the_mutations",
   tuple(sorted(SC._load())) == SC.CORRECTED_SPANS)
ck("reload_came_from_the_pinned_path", SC._CACHE.get("p") == _p)

# ---- the laziness claim in the module docstring: it must IMPORT with no private tree beside it,
# and fail loud only at the point of use.  In-process this cannot be shown (the table is cached and
# the module is already imported), so it is run in a child.
_probe = (
    "import sys, os; sys.path.insert(0, %r); import sig_corrections as S;"
    "S.DATA_DIRS = (os.path.join(%r, 'no_such_dir'),); S._CACHE.clear();"
    "print('IMPORTED');"
    "\ntry:\n S.CORRECTIONS\n print('NO_REFUSAL')\n"
    "except S.SignatureCorrectionError as e:\n print('REFUSED', %r in str(e))\n"
) % (_HERE, _TMP, SC.DATA_FILE)
_out = subprocess.run([sys.executable, "-X", "utf8", "-c", _probe],
                      capture_output=True, text=True)
_lines = _out.stdout.split()
ck("imports_with_no_private_tree", "IMPORTED" in _lines,
   "stderr: %s" % _out.stderr.strip()[:200])
ck("CORRECTIONS_refuses_loud_at_point_of_use", "REFUSED" in _lines and "True" in _lines,
   "stdout: %r" % _out.stdout.strip()[:200])

# ---------------------------------------------------------------- the tally, with the count pinned
N_EXPECTED = 115
print("")
print("%d ok, %d fail, %d checks" % (len(OK), len(FAIL), len(OK) + len(FAIL)))
if len(OK) + len(FAIL) != N_EXPECTED:
    print("FAIL check-count: ran %d, pinned %d.  A check that stops existing is a failure: a "
          "tally cannot audit its own population." % (len(OK) + len(FAIL), N_EXPECTED))
if FAIL:
    print("failed: %s" % ", ".join(FAIL))
sys.exit(1 if (FAIL or len(OK) + len(FAIL) != N_EXPECTED) else 0)
