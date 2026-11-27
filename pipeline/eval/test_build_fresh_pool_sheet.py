# -*- coding: utf-8 -*-
u"""Born-tests for build_fresh_pool_sheet.py. Lane A1 / session 2102d9d0.

Run: python -B pipeline/eval/test_build_fresh_pool_sheet.py

This file is INSIDE the builder's committed-blob gate. The builder checks
sha256 of itself AND of this file against their committed blobs, so the proof
that the gate refuses cannot be edited away after the gate has been satisfied.

Every guard is proved BY MUTATION, not by green: a declared count is moved and
the builder must refuse, a committed blob is made to differ and the build must
refuse, a forbidden token is planted in a sheet and the scan must refuse. A
guard that has only ever been observed passing has not been observed working.

An exception in a hand-rolled suite ENDS THE RUN SILENTLY, which has cost two
runs on this project. So each check runs inside its own try/except, every
result is recorded, and the last line asserts that the number of results equals
the number of REGISTERED checks -- a count derived from the registry in this
run, not a number pinned in a comment.

No model call, no network call, and no write outside a temporary directory.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_fresh_pool_sheet as B   # noqa: E402

CHECKS = []
ASSERTS = [0]


def check(fn):
    CHECKS.append(fn)
    return fn


def eq(got, want, what):
    ASSERTS[0] += 1
    if got != want:
        raise AssertionError("%s: got %r, want %r" % (what, got, want))


def truth(cond, what):
    ASSERTS[0] += 1
    if not cond:
        raise AssertionError("%s: false" % what)


def refuses(fn, needle, what):
    """fn() must raise Refused, and the message must name the cause."""
    ASSERTS[0] += 1
    try:
        fn()
    except B.Refused as e:
        if needle.lower() not in str(e).lower():
            raise AssertionError("%s: refused, but message %r lacks %r"
                                 % (what, str(e), needle))
        return
    raise AssertionError("%s: did NOT refuse" % what)


# ---- the exclusion parser. This is the pass-1 defect, born as a test. -----
SHEET_41_SYNTAX = u"""# A sheet

**Some bold header that is not a row**

Preamble prose.

**`3f9a1c`**

> First shown sentence, long enough to be a real one here.

**`b00b1e`**

> Second shown sentence, which runs
> across two blockquote lines.

---
"""


@check
def t_quoted_blocks_ignores_row_syntax():
    got = B.quoted_blocks(SHEET_41_SYNTAX)
    eq(len(got), 2, "blocks found in backtick-bold row syntax")
    eq(got[1], "Second shown sentence, which runs across two blockquote lines.",
       "multi-line block joined")
    # the pass-1 parser keyed on **ID**-headed rows and found ONE row in a
    # 41-row sheet, because the ids are wrapped in backticks. A parser that
    # matches nothing excludes nothing and reports success.
    truth("Some bold header" not in " ".join(got),
          "a bold header is not a shown text")


@check
def t_quoted_blocks_empty_and_trailing():
    eq(B.quoted_blocks(u"no quotes here\nat all\n"), [], "no blockquotes")
    eq(B.quoted_blocks(u"> trailing block at EOF"),
       ["trailing block at EOF"], "block ending at EOF is not dropped")


@check
def t_norm_and_key_shared_hash_space():
    # byte-identical rule to harvest_fresh.py: curly quotes and em dashes fold,
    # whitespace collapses, case folds. A different rule here would share no
    # hash space with the pool already drawn and would exclude nothing.
    a = u"The “Lord” — said  Gill’s note."
    b = u'the "lord" -- said gill\'s note.'
    eq(B.norm(a), b, "normaliser folds quotes, dashes, space, case")
    eq(B.tkey(a), B.tkey(b), "key is over the normalised form")
    eq(len(B.tkey(a)), 16, "key length")


@check
def t_sentences_rule():
    s = B.sentences(u"Short one. " + ("A" * 50) + u". " + ("B" * 50) + u".")
    eq(len(s), 2, "sentences under 40 chars are dropped")
    eq(B.sentences(u"12345678901234567890123456789012345678901234 ."), [],
       "a sentence with no letter is dropped")
    eq(B.sentences(u"- " + ("C" * 60) + u"."), [("C" * 60) + "."],
       "a leading bullet is stripped")


# ---- the committed-builder gate, proved by mutation ----------------------
@check
def t_gate_refuses_when_blob_differs():
    bad = B.committed_problems([B.ME], show=lambda n: b"not the file")
    eq(len(bad), 1, "a differing committed blob is one problem")
    truth("committed blob" in bad[0], "the problem names the blob")


@check
def t_gate_refuses_when_not_committed():
    def boom(n):
        raise RuntimeError("fatal: path does not exist")
    bad = B.committed_problems([B.ME], show=boom)
    eq(len(bad), 1, "an uncommitted builder is one problem")
    truth("not committed" in bad[0], "the problem says not committed")


@check
def t_gate_covers_the_test_file_too():
    def show(n):
        return io.open(os.path.join(B.HERE, n), "rb").read()
    eq(B.committed_problems([B.ME, B.MY_TEST], show=show), [],
       "both files clean when the blob matches disk")
    # and the builder asks for BOTH names, not just itself
    src = io.open(os.path.join(B.HERE, B.ME), encoding="utf-8").read()
    truth("committed_problems([ME, MY_TEST]" in src,
          "the builder's gate lists its test")


@check
def t_build_refuses_without_salt_through_main():
    # through the entry point, not by re-deriving the behaviour from source
    rc = B.main(["--build"], show=lambda n: b"")
    eq(rc, 2, "--build with no salt exits 2")
    rc = B.main(["--build", "--salt", "short"], show=lambda n: b"")
    eq(rc, 2, "--build with a 5-char salt exits 2")


@check
def t_build_refuses_and_writes_nothing_when_uncommitted():
    d = tempfile.mkdtemp(prefix="pool60_gate_")
    try:
        rc = B.main(["--build", "--salt", "0123456789abcdef",
                     "--out-dir", d], show=lambda n: b"not the file")
        eq(rc, 2, "uncommitted build exits 2")
        eq(os.listdir(d), [], "nothing written when the gate refuses")
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---- declared counts: move one, the builder must refuse ------------------
@check
def t_exclusion_count_mismatch_refuses():
    orig = B.SHEET_EXPECT
    try:
        B.SHEET_EXPECT = tuple(
            (n, w + 1 if n.startswith("recall_sheet_BLIND") else w)
            for n, w in orig)
        refuses(B.exclusion_set, "declared",
                "a wrong declared sheet count")
    finally:
        B.SHEET_EXPECT = orig


@check
def t_absent_exclusion_source_refuses():
    orig = B.SHEET_EXPECT
    try:
        B.SHEET_EXPECT = orig + (("no_such_sheet_at_all.md", 7),)
        refuses(B.exclusion_set, "absent", "an absent exclusion source")
    finally:
        B.SHEET_EXPECT = orig


@check
def t_fresh_digest_mismatch_refuses():
    excl, _ = B.exclusion_set()
    orig = B.FRESH_DIGEST
    try:
        B.FRESH_DIGEST = "0" * 16
        refuses(lambda: B.harvest(excl), "digest",
                "a moved fresh-population digest")
    finally:
        B.FRESH_DIGEST = orig


@check
def t_band_count_mismatch_refuses():
    fake = {("%016d" % i): {"k": "%016d" % i, "len": 100, "run": "r",
                            "qid": "q", "sentence": "s", "n": 1}
            for i in range(5)}
    refuses(lambda: B.in_band(fake), "declared", "a wrong band count")


# ---- the draw ------------------------------------------------------------
def synth(n_q, per_q, length=100):
    out = {}
    for q in range(n_q):
        for i in range(per_q):
            k = B.tkey(u"q%d-i%d" % (q, i))
            out[k] = {"k": k, "run": "run%d" % (q % 3), "qid": "QID%02d" % q,
                      "sentence": u"S" * length, "len": length, "n": 1}
    return out


@check
def t_draw_caps_per_question():
    rows, per_q = B.draw(synth(30, 10), "saltsaltsalt")
    eq(len(rows), B.N_ROWS, "drew exactly 60")
    eq(max(per_q.values()), B.CAP_PER_QUESTION, "cap honoured")
    truth(len(per_q) >= B.MIN_QUESTIONS, "question floor honoured")
    eq(len(set(r["k"] for r in rows)), B.N_ROWS, "distinct texts")
    eq(len(set(r["row_id"] for r in rows)), B.N_ROWS, "distinct ids")
    eq(set(len(r["row_id"]) for r in rows), {B.ID_LEN}, "id length")


@check
def t_draw_refuses_when_the_cap_starves_it():
    # 10 questions x 3 allowed = 30 < 60. A short draw must refuse, not
    # return 30 rows and let the caller discover it.
    refuses(lambda: B.draw(synth(10, 10), "saltsaltsalt"),
            "drew", "a cap-starved draw")


@check
def t_draw_refuses_below_the_question_floor():
    # 19 questions can supply 57 < 60, so this starves first; raise per_q so
    # the row count is met and the FLOOR is what bites.
    orig = B.CAP_PER_QUESTION
    try:
        B.CAP_PER_QUESTION = 4
        refuses(lambda: B.draw(synth(19, 10), "saltsaltsalt"),
                "questions", "a draw under the question floor")
    finally:
        B.CAP_PER_QUESTION = orig


@check
def t_draw_is_deterministic_in_the_salt():
    a, _ = B.draw(synth(30, 10), "saltsaltsalt")
    b, _ = B.draw(synth(30, 10), "saltsaltsalt")
    c, _ = B.draw(synth(30, 10), "a-different-salt")
    eq([r["row_id"] for r in a], [r["row_id"] for r in b],
       "same salt, same sheet")
    truth([r["k"] for r in a] != [r["k"] for r in c],
          "a different salt draws differently")
    truth(all(len(x["row_id"]) == B.ID_LEN for x in c), "ids still sized")


@check
def t_ids_are_not_derived_from_a_constant():
    # an id derived without the salt would be invertible by anyone holding
    # the question list, which is everyone who has read a report
    k = B.tkey(u"some text")
    truth(B.keyed(B.ID_DOMAIN, "s1", k) != B.keyed(B.ID_DOMAIN, "s2", k),
          "the salt enters the id")
    truth(B.keyed(B.ID_DOMAIN, "s1", k) != B.keyed(B.DRAW_DOMAIN, "s1", k),
          "the domains are separated")


# ---- the forbidden-token scan -------------------------------------------
@check
def t_scan_refuses_a_planted_token():
    rows, _ = B.draw(synth(30, 10), "saltsaltsalt")
    sheet = B.sheet_text(rows) + u"\n\nQID07\n"
    refuses(lambda: B.scan(sheet, rows, {"QID07", "own_voice"}),
            "row-identifying", "a planted question id on the sheet")


@check
def t_scan_refuses_a_boundary_match_on_an_id():
    rows, _ = B.draw(synth(30, 10), "saltsaltsalt")
    rid = rows[0]["row_id"]
    sheet = B.sheet_text(rows)
    # the id is INSIDE a token: the sheet never shows that token, so this
    # isolates the boundary check rather than the sheet scan
    refuses(lambda: B.scan(sheet, rows, {"prefix" + rid + "suffix"}),
            "boundary", "an id contained in a row-identifying token")
    # a token inside an id. Short tokens are in the sheet BY WAY OF the id
    # itself, so the sheet scan fires first; pass an empty sheet set to see
    # the boundary guard on its own. Both orders refuse; neither is silent.
    refuses(lambda: B.scan(sheet, rows, set(), {rid[:3]}),
            "boundary", "a token contained in an id")
    refuses(lambda: B.scan(sheet, rows, {rid[:3]}),
            "row-identifying", "a short token also caught by the sheet scan")


@check
def t_scan_passes_only_on_a_clean_sheet():
    rows, _ = B.draw(synth(30, 10), "saltsaltsalt")
    n_sheet, n_ids = B.scan(B.sheet_text(rows), rows, {"QID99", "QID98"},
                            {"QID99", "QID98", "attribution"})
    eq(n_sheet, 2, "scan reports the sheet set size")
    eq(n_ids, 3, "scan reports the id set size")


@check
def t_class_names_may_stand_in_the_rubric():
    # the regression. The first draft put the class names in the SHEET set and
    # refused to write its own standard: the rubric has to ask whether a
    # sentence is an attribution. A class name in the question identifies no
    # row; a class name attached to a row would, and no row carries one.
    rows, _ = B.draw(synth(30, 10), "saltsaltsalt")
    sheet = B.sheet_text(rows)
    truth("attribution" in sheet, "the rubric asks about attribution")
    sheet_toks, id_toks = B.forbidden_tokens(synth(30, 10), rows)
    for name in B.CLASS_NAMES:
        truth(name not in sheet_toks, "%s is not in the sheet set" % name)
        truth(name in id_toks, "%s is still checked against ids" % name)
    B.scan(sheet, rows, sheet_toks, id_toks)        # must not raise


@check
def t_rendered_sheet_shows_id_and_sentence_only():
    rows, _ = B.draw(synth(30, 10), "saltsaltsalt")
    sheet = B.sheet_text(rows)
    for r in rows:
        truth(("**`%s`**" % r["row_id"]) in sheet, "row id rendered")
        truth(r["qid"] not in sheet, "no question id on the sheet")
        truth(r["run"] not in sheet, "no run name on the sheet")
        truth(r["k"] not in sheet, "no text digest on the sheet")
    truth("yes" in sheet and "unclear" in sheet, "the rubric is carried")
    truth("never been labelled" in sheet, "the sheet states its blindness")


@check
def t_key_carries_provenance_and_no_label():
    rows, per_q = B.draw(synth(30, 10), "saltsaltsalt")
    kt = B.key_text(rows, per_q, "saltsaltsalt", "deadbeef" * 8,
                    {"in_band": B.N_IN_BAND})
    truth("saltsaltsalt" in kt, "the salt is recorded in the key")
    truth("no label column" in kt, "the key states there is no label")
    for r in rows[:5]:
        truth(r["k"] in kt, "the text digest is in the key")
        truth(r["qid"] in kt, "the question id is in the key")
    for name in B.CLASS_NAMES:
        truth(("| %s |" % name) not in kt, "no class column in the key")


@check
def t_write_once_refuses_an_overwrite():
    d = tempfile.mkdtemp(prefix="pool60_wo_")
    try:
        p = os.path.join(d, "x.md")
        B.write_once(p, u"first")
        refuses(lambda: B.write_once(p, u"second"), "exists",
                "a second write to the same path")
        eq(io.open(p, encoding="utf-8").read(), u"first", "content unchanged")
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---- the real population, read-only -------------------------------------
@check
def t_real_population_matches_every_declared_count():
    excl, rep = B.exclusion_set()
    eq(len(excl), B.N_EXCL_DISTINCT, "exclusion distinct texts")
    for name, got, want in rep:
        eq(got, want, "declared count for %s" % name)
    fresh, scanned, dig = B.harvest(excl)
    eq(scanned, B.N_SENTENCES_SCANNED, "sentences scanned")
    eq(len(fresh), B.N_FRESH_DISTINCT, "fresh distinct")
    eq(dig, B.FRESH_DIGEST, "fresh-population digest")
    eq(len(B.in_band(fresh)), B.N_IN_BAND, "in band")


@check
def t_real_draw_is_disjoint_from_every_exclusion():
    excl, _ = B.exclusion_set()
    fresh, _, _ = B.harvest(excl)
    rows, per_q = B.draw(B.in_band(fresh), "test-salt-not-the-build-salt")
    for r in rows:
        truth(r["k"] not in excl, "a drawn text is not excluded")
    eq(len(rows), B.N_ROWS, "60 drawn from the real band")
    truth(len(per_q) >= B.MIN_QUESTIONS, "real draw clears the floor")
    sheet_toks, id_toks = B.forbidden_tokens(fresh, rows)
    # a scan over an empty set passes on anything: assert the set is real
    truth(len(sheet_toks) > 100, "the forbidden sheet set is populated")
    truth(len(id_toks) == len(sheet_toks) + len(B.CLASS_NAMES),
          "the id set adds exactly the class names")
    B.scan(B.sheet_text(rows), rows, sheet_toks, id_toks)   # must not raise


@check
def t_dry_run_through_main_writes_nothing():
    d = tempfile.mkdtemp(prefix="pool60_dry_")
    try:
        rc = B.main(["--dry-run", "--out-dir", d])
        eq(rc, 0, "dry run exits 0")
        eq(os.listdir(d), [], "dry run writes nothing")
    finally:
        shutil.rmtree(d, ignore_errors=True)


@check
def t_no_network_or_model_call_in_the_source():
    src = io.open(os.path.join(B.HERE, B.ME), encoding="utf-8").read()
    body = "\n".join(l for l in src.splitlines()
                     if not l.lstrip().startswith("#"))
    for bad in ("requests", "urllib", "httpx", "socket", "ollama",
                "11434", "openai", "/api/chat"):
        truth(bad not in body, "no %s in the builder" % bad)
    truth("subprocess" in body, "git is the only subprocess")


def main():
    results = []
    for fn in CHECKS:
        try:
            fn()
            results.append((fn.__name__, "PASS", ""))
        except AssertionError as e:
            results.append((fn.__name__, "FAIL", str(e)))
        except Exception:
            results.append((fn.__name__, "ERROR",
                            traceback.format_exc().strip().splitlines()[-1]))
    print("=== Lane A1 / session 2102d9d0 -- build_fresh_pool_sheet tests ===")
    for name, verdict, msg in results:
        print("  %-7s %-48s %s" % (verdict, name, msg))
    bad = [r for r in results if r[1] != "PASS"]
    # the suite must account for every registered check: an exception that
    # ended the run early would show up here as a short denominator
    if len(results) != len(CHECKS):
        print("\nUNRUN: %d of %d checks produced no result"
              % (len(CHECKS) - len(results), len(CHECKS)))
        return 3
    print("\n%d checks, %d assertions, %d not passing"
          % (len(results), ASSERTS[0], len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
