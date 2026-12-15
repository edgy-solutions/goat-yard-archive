# -*- coding: utf-8 -*-
u"""Born-test: the localizer reads a tier lock named by --lock, and --arms must repeat it.

    uv run --frozen --extra pipeline python -X utf8 test_localizer45_tierlock.py

THE RULE (Chris, answer to Lane B's second report, item 1, 2026-12-13): "Add --lock/--arms to the
localizer; no separate driver.  The pre-call price check reads every arm's price from the lock and
refuses an arm with no price.  No model call in this work."

WHAT IS ASSERTED, each gate both ways (admits the good case, refuses the bad one BY ITS OWN NAME, so
a crash elsewhere cannot pass as a refusal):
  T0  the lock recomputes to its claimed sha16 and carries it in its name; kind and schema.
  T1  --arms equals the lock's arms exactly, in order; three distinct; none on the chat route.
  T2  every arm's price comes from the lock; an arm with no price, a zero or boolean price, a stray
      priced arm, or an opus price that differs from the module's is refused.
  T3  the ceiling is recomputed and must not be below its arithmetic.  The signed 39-crop lock's
      $1.47 is below its own basis ($1.471681) and is refused here.
  T4  the cap, effort, channel and prompt bytes are the ones the module sends.
  ROUTE  sonnet and haiku are refused by route_of until a lock admits them; a refused lock leaves
      the route and price tables unchanged; an admitted haiku reply is costed at haiku's price.
  T5  the crops are a subset of the approved population, held spans are not sent, sent + held is
      the population, and every crop's bytes hash to the lock's sha16.
  MAIN  through the entry point: --lock without --arms is refused before anything else; a
      mismatched --arms is refused by T1.  --lock with --send now enters the tier path (it was
      refused outright as "--dry-run only" before the send path was built) and is refused by
      GATE T5, BY NAME.  PRECONDITION: the fixture lock (mk_lock) lists no crops while it registers
      n_crops 39, so T5's count check refuses it.  That refusal comes before P1..P5 and
      before any route is resolved; the full precondition order of a send, with a socket block,
      is test_localizer45_tiersend.py part d, not this check.
WHAT IS NOT ASSERTED: a whole tier dry run.  It reads the approved sheets through the data root,
which cannot resolve on this machine until job 1 re-roots it.  No model call is made by anything here.

Every module global the subject rebinds (MESSAGES_ARMS, ARM_PRICES) is restored after each probe,
and sys.argv and sys.stdout after the entry-point probes.

THE COUNT IS ASSERTED: a raise outside `check` aborts; the final count must equal EXPECTED.
"""
import contextlib
import copy
import hashlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

import localizer45_run as L

EXPECTED = 38
N = 0
FAILS = []

OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"
ARMS = [OPUS, SONNET, HAIKU]
ORIG_MSGS, ORIG_PRICES = L.MESSAGES_ARMS, copy.deepcopy(L.ARM_PRICES)
ORIG_STDOUT, ORIG_ARGV = sys.stdout, list(sys.argv)


def check(name, cond, detail=""):
    global N
    N += 1
    print("%s  %s%s" % ("ok  " if cond else "FAIL", name, ("  -- " + detail) if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def restore():
    L.MESSAGES_ARMS, L.ARM_PRICES = ORIG_MSGS, copy.deepcopy(ORIG_PRICES)


def refused(needle, fn, *a):
    u"""True only if fn raises an AssertionError whose message carries `needle`."""
    try:
        fn(*a)
    except AssertionError as e:
        return needle in str(e)
    finally:
        restore()
    return False


def sha16(b):
    return hashlib.sha256(b).hexdigest()[:16]


def mk_lock():
    u"""The signed 39-crop lock's own numbers, with the ceiling registered at $1.48 (the recomputed
    $1.471681, rounded UP to the cent)."""
    per = {OPUS: 0.965037, SONNET: 0.482518, HAIKU: 0.024126}
    return {
        "kind": L.TIER_LOCK_KIND, "sender_schema": L.TIER_SCHEMA,
        "supersedes": {"its_sha16": L.TIER_SUPERSEDES},
        "run": {"arms": list(ARMS), "wire": "messages", "channels": ["bare"], "draws_per_item": 1,
                "max_tokens": L.LOCK.MAX_TOKENS_PINNED, "effort": L.REQUESTED_EFFORT,
                "calls_per_arm": 39, "calls": 117,
                "prompt_sha16": sha16(L.PROMPT.encode("utf-8"))},
        "population": {"n_crops": 39, "crops": [], "held_and_therefore_NOT_sent": []},
        "outputs": {"replies_dir_in_dv": "reextract_vol1/audits/TIER39_fixture",
                    "large_files_dir": "@data/tier39_fixture", "segments": list(ARMS),
                    "commit_rule": "commit the journal to the private repo by path after each segment"},
        "cost": {"list_prices_usd_per_mtok": {OPUS: {"in": 4.0, "out": 20.0},
                                              SONNET: {"in": 2.0, "out": 10.0},
                                              HAIKU: {"in": 0.1, "out": 0.5}},
                 "input_tokens_measured": 13084, "input_headroom": 1.3,
                 "per_arm_ceiling_usd": per, "ceiling_usd": 1.48, "expected_usd": 0.1971,
                 "spend_to_date_usd": 0.497486, "allowed_total_usd": 2.0, "remaining_usd": 1.502514},
    }


def write_lock(d, rec, name_sha=True):
    body = dict((k, v) for k, v in rec.items() if k != "self_sha16")
    rec = dict(body, self_sha16=L.sha16(body))
    p = Path(d) / ("TIERLOCK_fixture_%s.json" % (rec["self_sha16"] if name_sha else "nosha"))
    p.write_text(json.dumps(rec, ensure_ascii=False, sort_keys=True, indent=1), encoding="utf-8")
    return p


def with_(rec, path, value):
    u"""A deep copy of rec with rec[path...] = value (value None deletes)."""
    r = copy.deepcopy(rec)
    o = r
    for k in path[:-1]:
        o = o[k]
    if value is None:
        del o[path[-1]]
    else:
        o[path[-1]] = value
    return r


tmp = tempfile.TemporaryDirectory()
D = tmp.name
good = mk_lock()

# ---- T0
gp = write_lock(D, good)
try:
    rec0 = L.load_tier_lock(gp)
    ok0 = rec0["self_sha16"] in gp.name
except AssertionError as e:
    ok0 = False
check("ADMIT T0: a content-addressed tier lock loads", ok0)
_ed = json.loads(gp.read_text(encoding="utf-8"))
_ed["cost"]["ceiling_usd"] = 9.99
_ep = Path(D) / ("TIERLOCK_edited_%s.json" % _ed["self_sha16"])
_ep.write_text(json.dumps(_ed, indent=1), encoding="utf-8")
check("T0 refuses an edited body", refused("has been edited", L.load_tier_lock, _ep))
check("T0 refuses a name without its sha16",
      refused("in its name", L.load_tier_lock, write_lock(D, good, name_sha=False)))
check("T0 refuses another schema",
      refused("this sender reads", L.load_tier_lock, write_lock(D, with_(good, ["sender_schema"], "tierlock/1"))))

check("T0 refuses a tierlock/2 lock (no outputs block): this sender reads /3",
      refused("this sender reads", L.load_tier_lock, write_lock(D, with_(good, ["sender_schema"], "tierlock/2"))))

# ---- T1
check("ADMIT T1: --arms equal to the lock", L.gate_tier_arms(good, list(ARMS)) == ARMS)
restore()
check("T1 refuses --arms reordered", refused("GATE T1", L.gate_tier_arms, good, [SONNET, OPUS, HAIKU]))
check("T1 refuses --arms missing one", refused("GATE T1", L.gate_tier_arms, good, [OPUS, SONNET]))
_two = with_(good, ["run", "arms"], [OPUS, SONNET])
check("T1 refuses a lock of two arms (three-arm shape)",
      refused("3 distinct arms", L.gate_tier_arms, _two, [OPUS, SONNET]))
_q = with_(good, ["run", "arms"], [OPUS, SONNET, "qwen/qwen3.7-plus"])
check("T1 refuses an arm already on the chat route",
      refused("chat route", L.gate_tier_arms, _q, [OPUS, SONNET, "qwen/qwen3.7-plus"]))

# ---- T2
_pr = L.gate_tier_prices(good, ARMS)
check("ADMIT T2: haiku priced per token from the lock",
      abs(_pr[HAIKU]["prompt_usd_per_token"] - 1e-7) < 1e-18
      and abs(_pr[HAIKU]["completion_usd_per_token"] - 5e-7) < 1e-18, repr(_pr.get(HAIKU)))
check("T2 refuses an arm with no price, by name",
      refused("arm %r has no price" % HAIKU, L.gate_tier_prices,
              with_(good, ["cost", "list_prices_usd_per_mtok", HAIKU], None), ARMS))
check("T2 refuses a zero price",
      refused("has no price", L.gate_tier_prices,
              with_(good, ["cost", "list_prices_usd_per_mtok", SONNET], {"in": 0, "out": 10.0}), ARMS))
check("T2 refuses a boolean price",
      refused("has no price", L.gate_tier_prices,
              with_(good, ["cost", "list_prices_usd_per_mtok", SONNET], {"in": True, "out": 10.0}), ARMS))
check("T2 refuses a priced arm the run does not send",
      refused("the lock prices", L.gate_tier_prices,
              with_(good, ["cost", "list_prices_usd_per_mtok", "claude-other"], {"in": 1.0, "out": 1.0}), ARMS))
check("T2 refuses an opus price that is not the module's",
      refused("and this module at", L.gate_tier_prices,
              with_(good, ["cost", "list_prices_usd_per_mtok", OPUS], {"in": 5.0, "out": 25.0}), ARMS))

# ---- T3
_c = L.tier_ceiling(good, ARMS, _pr)
check("ADMIT T3: the signed basis recomputes to $1.471681", abs(_c["recomputed_usd"] - 1.471681) < 1e-9,
      repr(_c["recomputed_usd"]))
check("T3 refuses the signed lock's own $1.47 (below its arithmetic)",
      refused("bounds nothing", L.tier_ceiling, with_(good, ["cost", "ceiling_usd"], 1.47), ARMS, _pr))
check("T3 refuses spend + ceiling over the allowed total",
      refused("exceeds the", L.tier_ceiling, with_(with_(good, ["cost", "ceiling_usd"], 1.6),
                                                       ["cost", "remaining_usd"], 1.502514), ARMS, _pr))
check("T3 refuses a remaining figure that is not allowed - spent",
      refused("remains", L.tier_ceiling, with_(good, ["cost", "remaining_usd"], 1.6), ARMS, _pr))

# ---- T4
check("T4 refuses another prompt", refused("GATE T4: the lock's prompt", L.gate_tier_held_fixed,
                                           with_(good, ["run", "prompt_sha16"], "0" * 16)))
check("T4 refuses another effort", refused("effort", L.gate_tier_held_fixed,
                                           with_(good, ["run", "effort"], "high")))

# ---- ROUTE and price tables
try:
    L.route_of(SONNET)
    _pre = False
except L.UnknownArmError:
    _pre = True
check("ROUTE: before admission, route_of refuses sonnet", _pre)
_bad = with_(good, ["cost", "list_prices_usd_per_mtok", HAIKU], None)
try:
    L.admit_tier_arms(_bad, ARMS)
except AssertionError:
    pass
check("ATOMIC: a lock refused at T2 leaves both tables untouched",
      L.MESSAGES_ARMS == ORIG_MSGS and L.ARM_PRICES == ORIG_PRICES)
restore()
_adm = L.admit_tier_arms(good, list(ARMS))
check("ADMIT: sonnet and haiku now route to the messages wire at the Anthropic URL",
      all(L.route_of(a)["wire"] == "messages" and L.route_of(a)["url"] == L.ANTHROPIC_URL
          for a in (SONNET, HAIKU)) and _adm["arms"] == ARMS)
_ph = L.parse_api_response(HAIKU, {"id": "m", "model": HAIKU, "stop_reason": "end_turn",
                                   "content": [{"type": "text", "text": "{}"}],
                                   "usage": {"input_tokens": 1000, "output_tokens": 100}})
check("PRICE: an admitted haiku reply is costed at haiku's price, not opus's",
      abs(_ph["cost_usd"] - (1000 * 1e-7 + 100 * 5e-7)) < 1e-12, repr(_ph["cost_usd"]))
restore()
try:
    L.price_of(HAIKU)
    _np = False
except L.UnknownArmError:
    _np = True
check("PRICE: after restore, haiku has no price and is refused", _np)

# ---- T5
cd = Path(D) / "crops"
cd.mkdir()
rows_all = []
for i in range(5):
    fn = "p%d_n1_A2_spanbox.png" % (100 + i)
    (cd / fn).write_bytes(b"crop-bytes-%d" % i)
    rows_all.append({"span_id": "p%d:n1" % (100 + i), "crop_file": fn, "page_file": 100 + i})
small = with_(with_(good, ["run", "calls_per_arm"], 3), ["population"], {
    "n_crops": 3, "held_and_therefore_NOT_sent": ["p103:n1", "p104:n1"],
    "crops": [{"span_id": r["span_id"], "crop_file": r["crop_file"],
               "crop_sha16_sent": sha16((cd / r["crop_file"]).read_bytes())} for r in rows_all[2::-1]]})
_rows = L.gate_tier_population(small, rows_all, cd)
check("ADMIT T5: three crops, in the lock's order",
      [r["span_id"] for r in _rows] == ["p102:n1", "p101:n1", "p100:n1"], repr([r["span_id"] for r in _rows]))
(cd / "p101_n1_A2_spanbox.png").write_bytes(b"crop-bytes-1 recut")
check("T5 refuses a crop whose bytes moved", refused("the RUN aborts", L.gate_tier_population, small, rows_all, cd))
(cd / "p101_n1_A2_spanbox.png").write_bytes(b"crop-bytes-1")
check("T5 refuses a held span in the sent list",
      refused("held spans in the sent list", L.gate_tier_population,
              with_(small, ["population", "held_and_therefore_NOT_sent"], ["p100:n1", "p104:n1"]), rows_all, cd))
os.rename(str(cd / "p100_n1_A2_spanbox.png"), str(cd / "moved.png"))
check("T5 refuses a missing crop file", refused("the RUN aborts", L.gate_tier_population, small, rows_all, cd))
os.rename(str(cd / "moved.png"), str(cd / "p100_n1_A2_spanbox.png"))
check("T5 refuses when sent + held is not the population",
      refused("sent + held", L.gate_tier_population, small,
              rows_all + [{"span_id": "p200:n1", "crop_file": "x.png", "page_file": 200}], cd))
_ren = copy.deepcopy(small)
_ren["population"]["crops"][0]["crop_file"] = "other.png"
check("T5 refuses a crop file name that is not the approved row's",
      refused("the RUN aborts", L.gate_tier_population, _ren, rows_all, cd))


# ---- MAIN, through the entry point
def run_main(argv):
    sys.argv = ["localizer45_run.py"] + argv
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            try:
                rc = L.main()
            except AssertionError as e:
                rc = "AssertionError: %s" % e
            except Exception as e:  # a crash is reported as a named failure, never an abort
                rc = "%s: %s" % (type(e).__name__, e)
    finally:
        sys.argv = list(ORIG_ARGV)
        restore()
    return rc, buf.getvalue()


_rc, _out = run_main(["--dry-run", "--lock", str(gp)])
check("MAIN: --lock without --arms is refused", _rc == 2 and "go together" in _out, repr((_rc, _out[:120])))
_rc, _out = run_main(["--send", "--lock", str(gp), "--arms", ",".join(ARMS)])
check("MAIN: --send --lock on the fixture is refused inside the tier path by GATE T5 (the fixture "
      "lists 0 crops and registers 39), before P1..P5 and any route",
      isinstance(_rc, str) and _rc.startswith("AssertionError: GATE T5: 0 crops"), repr((_rc, _out[:120])))
_rc, _out = run_main(["--dry-run", "--lock", str(gp), "--arms", ",".join([SONNET, OPUS, HAIKU])])
check("MAIN: a reordered --arms is refused by T1 through the entry point",
      isinstance(_rc, str) and "GATE T1" in _rc, repr(_rc)[:200])
check("MAIN: sys.stdout and sys.argv are restored", sys.stdout is ORIG_STDOUT and sys.argv == ORIG_ARGV)
check("SHAPE: after every probe the route tables hold only the stored run's arms",
      L.MESSAGES_ARMS == frozenset([OPUS]) and sorted(L.ARM_PRICES) == [OPUS] and L.TIER_N_ARMS == 3)

tmp.cleanup()
print("")
if N != EXPECTED:
    print("CHECK COUNT %d != %d" % (N, EXPECTED))
    sys.exit(1)
if FAILS:
    print("FAIL: %d of %d" % (len(FAILS), N))
    sys.exit(1)
print("%d checks, all ok" % N)
