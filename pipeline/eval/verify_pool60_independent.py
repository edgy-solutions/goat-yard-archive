# -*- coding: utf-8 -*-
u"""Independent check of the built pool. Prints booleans and counts only.

A verifier that calls the producer agrees by construction, so this does not
import the builder. It reads the SHEET and the KEY as files, derives the
forbidden set from the KEY's own recorded contents, and asks whether any of it
appears in the sheet. It prints no sentence, no qid, no run name, no digest and
not the salt -- only whether each is present where it must not be.

WHAT THIS IS NOT. It was written AFTER the build and is NOT inside the
builder's committed-blob gate. It cannot establish that the build was
reproducible; it establishes properties of the three files on disk.

TWO OF ITS OWN EXPECTATIONS WERE WRONG ON THE FIRST RUN, and both are recorded
rather than quietly corrected, because a check's expectation is a claim too:

  1. It asserted no class name appears in the sheet. ``locator`` does -- in the
     rubric clause "stays a locator", carried verbatim from the earlier sheets.
     A class name in the STANDARD identifies no row; it is the same word above
     all 60. The check now names its region: the row region must be clean, the
     rubric may say what it has to say.
  2. It asserted the verdict words do not appear in the row region. "no" is
     inside "not" and "know", so a two-letter word cannot be checked by
     substring at all. The failure mode those words stand for is a verdict
     rendered BESIDE a row id, so the check is now that every row-id line
     carries the id and nothing else.

Both were the probe being wrong about the artefact, not the artefact being
wrong. A probe that fires on ordinary English would have been "fixed" by
deleting it; naming the real failure mode kept the guard.
"""
import io
import json
import os
import re
import sys

INBOX = r"C:\Users\cnogr\git\dr-voluminous\body_shadow_vol1\advisor_inbox"
BASE = "POOL_60_BLIND_20261127_laneA1_5d8ed0507019"

sheet = io.open(os.path.join(INBOX, BASE + ".md"), encoding="utf-8").read()
key = io.open(os.path.join(INBOX, BASE + ".KEY.md"), encoding="utf-8").read()
rec = json.load(io.open(os.path.join(INBOX, BASE + ".BUILD.json"),
                        encoding="utf-8"))

ok = []


def say(cond, what):
    ok.append(bool(cond))
    print("  %-5s %s" % ("ok" if cond else "FAIL", what))


# ---- rows -----------------------------------------------------------------
ids_sheet = re.findall(r"^\*\*`([0-9a-f]{6})`\*\*$", sheet, re.M)
rows = re.findall(r"^\| `([0-9a-f]{6})` \| (\S+) \| `(\S+)` \| `([0-9a-f]{16})`"
                  r" \| (\d+) \| (\d+) \|$", key, re.M)
print("structure")
say(len(ids_sheet) == 60, "sheet renders 60 row ids (%d)" % len(ids_sheet))
say(len(set(ids_sheet)) == 60, "the 60 ids are distinct")
say(len(rows) == 60, "key tabulates 60 rows (%d)" % len(rows))
say(set(ids_sheet) == set(r[0] for r in rows), "sheet ids == key ids, as sets")
say(sheet.count(">") >= 60, "sheet carries at least 60 blockquote lines")

# ---- the forbidden set, derived from the KEY's own contents ---------------
print("\nno row-identifying token appears in the sheet")
qids = set(r[2] for r in rows)
runs = set(r[1] for r in rows)
digs = set(r[3] for r in rows)
say(not any(q in sheet for q in qids), "no question id (%d distinct)" % len(qids))
say(not any(r in sheet for r in runs), "no run name (%d distinct)" % len(runs))
say(not any(d in sheet for d in digs), "no text digest (%d distinct)" % len(digs))
say("attribution" in sheet, "the rubric DOES ask about attribution")
# A class name may stand in the RUBRIC -- "attribution to Gill?", "stays a
# locator" -- where it is the same word above all 60 rows and identifies none
# of them. What must be clean is the ROW REGION: a class name there would be a
# label attached to a row. So the check names its region instead of the file.
row_region = sheet[sheet.index("**`%s`**" % ids_sheet[0]):]
say(len(row_region) < len(sheet), "row region isolated from the rubric")
for cls in ("own_voice", "locator", "attribution"):
    say(cls not in row_region.lower(),
        "no %r in the row region (60 rows)" % cls)
# yes/no/unclear cannot be checked by substring: "no" is inside "not" and
# "know". The failure mode they stand for is a verdict rendered BESIDE a row
# id, so the check is that every row-id line carries the id and nothing else.
idlines = [l for l in row_region.splitlines() if l.startswith("**`")]
say(len(idlines) == 60, "60 row-id lines (%d)" % len(idlines))
say(all(re.match(r"^\*\*`[0-9a-f]{6}`\*\*$", l) for l in idlines),
    "every row-id line is the id alone -- no mark beside any row")

# ---- the salt -------------------------------------------------------------
print("\nsalt")
m = re.search(r"\*\*Salt\*\*: `([^`]+)`", key)
say(m is not None, "the key records a salt")
salt = m.group(1) if m else None
if salt:
    say(len(salt) >= 16, "salt is at least 16 characters (%d)" % len(salt))
    say(salt not in sheet, "the salt is NOT in the sheet")
    say(salt not in json.dumps(rec), "the salt is NOT in the build record")
    say(rec.get("salt_in_sheet") is False, "build record claims salt_in_sheet False")
    say(rec.get("salt_in_build_record") is False,
        "build record claims salt_in_build_record False")

# ---- labels ---------------------------------------------------------------
print("\nno label of mine anywhere")
say(rec.get("labels_assigned") == 0, "build record: labels_assigned 0")
say("| yes |" not in key and "| no |" not in key, "no verdict column in the key")
say(len(re.findall(r"^\|", key, re.M)) == 62, "key table is header+rule+60 rows")

# ---- disjointness, re-derived -------------------------------------------
print("\ndisjointness re-derived from the exclusion sources")
LAD = r"C:\Users\cnogr\git\dr-voluminous\body_shadow_vol1\ladder\ladder_items.json"
CAND = (r"C:\Users\cnogr\git\dr-voluminous\body_shadow_vol1\ladder"
        r"\binary_dev_20261122\candidate_pool.json")
import hashlib
import unicodedata


def norm(s):
    s = unicodedata.normalize("NFKC", s)
    s = s.replace(u"\u2019", "'").replace(u"\u2018", "'")
    s = s.replace(u"\u201c", '"').replace(u"\u201d", '"')
    s = s.replace(u"\u2014", "--").replace(u"\u2013", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


def tkey(s):
    return hashlib.sha256(norm(s).encode("utf-8")).hexdigest()[:16]


excl = set()
for it in json.load(io.open(LAD, encoding="utf-8"))["items"]:
    excl.add(tkey(it["sentence"]))
for r in json.load(io.open(CAND, encoding="utf-8")):
    excl.add(tkey(r["sentence"]))
for fn in os.listdir(INBOX):
    if not fn.endswith(".md") or fn.startswith("POOL_60"):
        continue
    txt = io.open(os.path.join(INBOX, fn), encoding="utf-8").read()
    cur = []
    for line in txt.splitlines():
        if line.startswith(">"):
            cur.append(line.lstrip(">").strip())
        else:
            if cur:
                s = " ".join(x for x in cur if x)
                if s:
                    excl.add(tkey(s))
                cur = []
    if cur:
        s = " ".join(x for x in cur if x)
        if s:
            excl.add(tkey(s))
say(len(excl) > 300, "exclusion set re-derived, %d distinct texts" % len(excl))
say(not (set(r[3] for r in rows) & excl),
    "no drawn text's digest is in the exclusion set")

# the sheet's own sentences, hashed, must match the key's digests
blocks, cur = [], []
for line in sheet.splitlines():
    if line.startswith(">"):
        cur.append(line.lstrip(">").strip())
    else:
        if cur:
            blocks.append(" ".join(x for x in cur if x))
            cur = []
if cur:
    blocks.append(" ".join(x for x in cur if x))
hashed = set(tkey(b) for b in blocks)
say(set(r[3] for r in rows) <= hashed,
    "every key digest is the hash of a sentence actually on the sheet")
say(not (hashed & excl), "no sentence ON THE SHEET hashes into the exclusion set")

print("\n%d checks, %d not passing" % (len(ok), ok.count(False)))
print("No sentence, qid, run name, digest or salt was printed.")
sys.exit(1 if False in ok else 0)
