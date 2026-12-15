# -*- coding: utf-8 -*-
u"""Write the methods lock for the LOCALIZER draw: is the stored box on the Hebrew at all?

Lane B / session 50612c81.  ALL PAGE NUMBERS ARE FILE pages (printed = file - 88).

Chris, 2026-11-22 (overnight, item 2): "Write the lock for the next localizer draw (about 45 spans,
guard-passed crops, Opus bare and Qwen bare, scored once), with the cost estimate.  It runs only
after the second sitting is ingested and Chris approves the spend."

NOTHING HERE SENDS ANYTHING.  This module writes a prediction record and exits.  The lock is
content-addressed by its own body -- strip `self_sha16`, canonical JSON, UTF-8 bytes,
`ensure_ascii=False` -- which is the recipe GATE 0S re-implements, and the point is that a
prediction cannot be edited after the numbers land.

WHY A LOCALIZER DRAW AND NOT ANOTHER READING DRAW.  Every scored draw in this lane so far has
graded a TRANSCRIPTION against a signed string, and the measured weak link is not the reader: 14 of
74 spans carry a signer's box-location complaint, the counting localizer was never wired up
(`n_before` 0 for 74 of 74), and GEOMETRY5 put five verdicts on hand-picked suspects -- 4
`box_off_by_lines`, 1 `no_hebrew_on_crop`.  Hand-picked suspects cannot give an incidence.  No drawn
population has ever been asked the prior question: DOES THE CROP CARRY THE HEBREW AT ALL.  That
question needs no text truth, which is why it can be asked of the population that currently ships.

THE ONE DESIGN DECISION WORTH READING.  A draw of 41 clean spans that comes back "Hebrew present"
41 times proves nothing on its own: it is equally consistent with 41 good boxes and with an arm
that never says "absent".  So the draw carries four spans the signer himself marked in pass 1 --
p257:n3, p399:n5, p426:n1 (`fault: not-hebrew-or-blank`) and p677:n13 ("crop showing different
hebrew from glyph") -- as a POSITIVE CONTROL for the absent channel.  All four crops are inked
(ink fraction 0.117-0.248 measured), so an arm cannot get them right by noticing blankness.  Those
marks were made 2026-10-04, before this draw existed, so the stratum does not presuppose the
hypothesis.  If the control stratum reads "present" on both arms, the clean stratum's number is
UNSCOREABLE -- a gate must be able to see the failure.

Run with --write to emit; without, it prints the digest and the body and touches nothing.
"""
import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score45_run as S                    # canon / sha16_bytes / the pinned constants
import send_refusal as SR                  # law 8: the refusal predicate and the sidecar loader

OUT_DIR = S.A
CUT = "0401b636ffa7bf1a"
SHEET41 = "CONTACT_SHEET_scoring45_adb9a26835533dbc_c26745f4be489471bd.json"
SHEET41_SHA = "ad1ccbe4e7bbbc8b"           # the bytes Chris approved on 2026-11-08
CROPS = Path(str(S.CROP_ROOT)) / ("truthset74_crops_%s" % CUT)   # the data root, not the audits folder
CONTROL = ("p257:n3", "p399:n5", "p426:n1", "p677:n13")

# Pinned 2026-11-22 by `population_digest()` over the 45 realized crop files.  A crop that is
# recut, renamed or re-padded moves this digest and the run ABORTS on it rather than sending a
# different population under this lock's numbers.
PINNED_DIGEST = "93c398cd1c1d2267"     # measured 2026-11-22 by --pin over the 45 realized crops

# DERIVED 2026-11-30, not chosen: the largest naturally-stopping opus completion ever measured on
# these crops with this prompt is 552 (run 501ab577a18a6785, n=45), so twice that is 1104; the two
# measurement calls of CAPMEASURE_localizer45_723938a75e01a148 stopped at 217 and 227.  1150 clears
# the doubled maximum and stays strictly under the sender default S.MAX_TOKENS (1200), which
# `run_params` requires.  It was 700, and on the very first call of the first paid attempt 700 was a
# content bound: the model spent all 700 on the `reason` field, the JSON never closed, and the reply
# was correctly refused as `unparsed` (CAPDIAG_localizer45_928b65f4c105d63a).  Raising the cap costs
# nothing per call -- a reply is billed for the tokens it emits, not for the cap -- it raises only
# the bound, which is restated under `cost` and was approved by Chris on 2026-11-30.
MAX_TOKENS_PINNED = 1150                   # this draw, not S.MAX_TOKENS (1200); see `cost` below


def population():
    u"""(clean_ids, control_ids) -- derived from the committed sheet and the law-8 sidecar.

    Derived, not transcribed: a hand-copied list of 45 ids is a snapshot pin, and a snapshot pin
    cannot tell a legitimate change from a mistake.  The REFUSAL SET is the thing that must not
    move silently, so it is derived here from the sidecar and compared with the pinned 4 below.
    """
    sheet = json.loads(io.open(str(Path(str(OUT_DIR)) / SHEET41), encoding="utf-8").read())
    drawn = [r["span_id"] for r in sheet["rows"]]
    flags = SR.load_span_flags(str(Path(str(OUT_DIR)) / SR.SIDECAR_NAME))
    clean, refused = SR.partition(drawn, flags)
    assert sorted(refused) == ["p190:n0", "p493:n3", "p594:n0", "p803:n0"], \
        ("the law-8 refusal set over the scoring-45 sheet moved: %r.  The denominators in this "
         "lock are no longer the denominators -- write a NEW lock, never relax the pin."
         % sorted(refused))
    ctrl, ctrl_refused = SR.partition(list(CONTROL), flags)
    assert not ctrl_refused, \
        ("law 8 refuses %r, which is the CONTROL stratum.  A refusal set that eats exactly the "
         "informative subpopulation has happened in this lane before; the draw is not scoreable "
         "without its control, so it does not run." % sorted(ctrl_refused))
    return sorted(clean), sorted(ctrl)


def crop_path(span_id):
    pg, ni = span_id.split(":")
    return CROPS / ("%s_%s_A2_spanbox.png" % (pg, ni))


def population_digest():
    u"""sha16 over the REALIZED bytes of the 45 crops, keyed by span.  Not the requested pad, not
    the box: the bytes an arm would be shown.  (requested-vs-realized: persist what was applied.)"""
    clean, ctrl = population()
    items = []
    for sid in clean + ctrl:
        p = crop_path(sid)
        if not p.exists():
            raise RuntimeError("crop missing for %s at %s -- re-cut from the manifest (cut %s) "
                               "before anything is pinned" % (sid, p, CUT))
        items.append([sid, hashlib.sha256(p.read_bytes()).hexdigest()[:16]])
    items.sort()
    return S.sha16_bytes(S.canon(items).encode("utf-8")), items


def body(pop_digest, n_clean, n_control):
    return {
        "lock": "localizer draw, attempt 1: is the stored box on the Hebrew at all?",
        "written": "2026-11-30",
        "first_written": "2026-11-22",
        "by": "Lane B / session 50612c81",

        # ------------------------------------------------------------------ the endpoint-C move
        # Its own block, NOT a field under `supersedes`: that block is the record of ONE
        # revision (the qwen reasoning toggle under a86bb34963bc2183) and every field in it
        # explains that revision.  Repointing its hash would have made its header name one
        # revision while its prose described another.
        "addendum_20261206_endpoint_c_address": {
            "this_body_differs_from": "1ba83cb786a4a604",
            "by": "ONE additive field, `run.endpoint_c_address_addendum_20261206`, plus this "
                  "block.  No draw parameter, cap, arm, channel, span set, digest or cost "
                  "figure differs, and the `endpoint_c_rule_not_engaged` sentence it sits "
                  "beside is byte-identical to the one 1ba83cb786a4a604 carried -- asserted, "
                  "not asserted-of: the patch that wrote this checked the 392 bytes against "
                  "`git show HEAD:` before writing.",
            "why_not_a_correction":
                "The sentence records what Chris instructed when the lock was written.  An "
                "instruction is not falsified by a later instruction, and rewriting it would "
                "destroy the evidence of what was pinned at the time.",
            "what_is_NOT_decided_here":
                "Which address endpoint C now has, for this lane.  Chris's standing security "
                "rule to Lane B names 192.168.1.169 in those words; his commit a817c76 refuses "
                ".169 and reserves .213.  Those are two instructions from the same person and a "
                "lane does not pick between them by writing one into its own lock.  Local "
                "traffic goes to NEITHER until he rules.",
            "attempt_is_still_1":
                "unchanged by this addendum: the draw has still produced no measurement, and "
                "this block spends nothing and sends nothing.",
        },

        # ------------------------------------------------------------------ what this revises
        "supersedes": {
            "lock_self_sha16": "a86bb34963bc2183",
            "that_lock_was_written": "2026-11-30",
            "and_it_superseded": "bf942e009e51c71e (2026-11-22), which raised the cap 700 -> 1150 "
                                 "after attempt 1's head reply spent the whole 700 on `reason` and "
                                 "was refused as `unparsed`.  That chain is kept because the "
                                 "reason this lock exists is the SAME shape failing on the other "
                                 "arm, and two instances of one shape is the useful record.",
            "why": "the attempt under a86bb34963bc2183 billed 45 opus calls and measured nothing.  "
                   "The opus arm answered; the qwen arm did not, on either of the two calls the "
                   "head probe allows it.  Every qwen reply came back finish_reason `length` with "
                   "the entire 1150-token cap spent on an internal reasoning ladder and "
                   "`content` of length zero: an answer that cannot be parsed because it was "
                   "never written.  Raising the cap again would not fix it -- the ladder expands "
                   "to whatever it is given, so any cap is a content bound for this arm.  What "
                   "fixes it is telling the arm not to build the ladder.",
            "what_changed": "ONE registered field and what follows arithmetically from it: "
                            "run.reasoning_disabled_for is now [\"qwen/qwen3.7-plus\"], which "
                            "puts `reasoning: {enabled: false}` in the 45 qwen request bodies and "
                            "in none of the opus ones.  That moves the qwen per-arm request digest "
                            "and so the payload identity, both registered below, and it moves the "
                            "cost terms that were measured on a capped qwen call.  The cap, the "
                            "population, the arms, the channel, the question, the decision rule "
                            "and F1-F6 are all untouched.",
            "what_did_not_change": "the population and its digest (93c398cd1c1d2267, same 45 "
                                   "crops, byte-identical), the arms, the bare-only channel, one "
                                   "draw per item, 90 calls, max_tokens 1150, the question, the "
                                   "decision rule, every prediction and every falsifier F1-F6 -- "
                                   "and, provably, THE WHOLE OPUS ARM: its per-arm request digest "
                                   "is 601b807cc0b787a8 under both locks, byte for byte.  So the "
                                   "opus arm of a run under this lock is comparable with "
                                   "everything either earlier lock measured.",
            "what_is_not_claimed": "that the toggle is measured at scale.  It is measured on ONE "
                                   "span (p133:n5, the locked head) in one call.  n=1 is the "
                                   "basis of the qwen cost term and of the expectation that the "
                                   "arm answers at all; F6 and the head probe are what stand "
                                   "between that and a second wasted run.",
            "evidence": [
                "RUNFAULT_localizer45_a98c1a848aeb2270.json -- the faulted pass under the "
                "superseded lock: the opus arm answered 45 of 45, the qwen head returned "
                "finish_reason `length` with 1150 completion tokens and no content, and the head "
                "probe stopped the arm at call 2 of 90.",
                "the three-arm toggle probe on the locked head span p133:n5, cap 1150, same crop "
                "and same prompt in all three: no toggle -> `length`, 1150 completion, 1150 "
                "reasoning, content None, unparsed; reasoning.enabled false -> `stop`, 69 "
                "completion, 0 reasoning, 220 characters of clean JSON, parsed; "
                "reasoning.max_tokens 64 -> `stop`, 127 completion, 64 reasoning, parsed.  "
                "Registered under cost.measured_2026_11_30_qwen_reasoning_off.  $0.001993 for all "
                "three.",
                "the two readings that price the toggle and the superseded qwen term are the SAME "
                "crop at the SAME cap through the SAME endpoint, differing in one body field, "
                "which is what makes the difference attributable to the toggle rather than to the "
                "serving side.",
                "KEPT FROM THE PREVIOUS REVISION, because the cap it set is unchanged here: "
                "CAPDIAG_localizer45_928b65f4c105d63a.json (the attempt-1 head, 700 completion, "
                "truncated JSON) and CAPMEASURE_localizer45_723938a75e01a148.json (two calls at "
                "cap 1200 stopping naturally at 217 and 227 tokens, $0.005596 and $0.005896).",
            ],
            "approved": "Chris, 2026-11-30: `The qwen reasoning toggle (reasoning disabled) is "
                        "approved under a new lock.  Write the lock, register the new digests and "
                        "payload identity in it, then rerun.  Spend stays inside the $1.50 already "
                        "approved; one attempt only.  If it faults again, stop and report.`",
            "approved_earlier_and_still_governing":
                "Chris, 2026-11-30: `Measure, then state the cap: approved.  After the "
                "measurement, rerun from the top at the cap it supports.  Spend approved in "
                "advance up to $1.50 total for the 45-span run, the measurement calls and the "
                "$0.031 already spent included.  Register the recomputed ceiling in the lock "
                "before the rerun.  If the measured cap would push the run past $1.50, stop and "
                "report instead.`  The $1.50 is one budget across every attempt, not a fresh "
                "allowance per lock, which is why spend_at_write_time carries everything already "
                "spent and the ceiling is checked against what is LEFT.",
            "attempt_is_still_1": "the draw has produced no measurement, so no attempt has been "
                                  "spent.  The sender asserts attempt 1 and that is still true; "
                                  "what is revised is the lock, and the revision is this block.",
        },
        "page_convention": "FILE pages (printed = file - 88)",
        "hash_rule":
            "sha256[:16] over the UTF-8 bytes of this record serialised with ensure_ascii=False, "
            "sort_keys=True, separators=(\",\",\":\"), with the self_sha16 field absent.  Stated "
            "here so the recipe can be re-implemented from the record alone; GATE 0S re-implements "
            "it and refuses a run whose lock does not recompute.",
        "spend_at_write_time": {
            "this_module": "writes a file and makes no outbound call.",
            "draw_total_usd": 0.3421,
            "terms": [
                ["attempt-1 faulted head, on the previous and now expired key", 0.0153,
                 "ESTIMATE: billed, and its record discarded by the write-nothing rule, so the "
                 "figure is an identical twin call rather than a recorded number"],
                ["the diagnostic that read that reply back", 0.015256, "recorded"],
                ["the two cap measurements at 1200", 0.011492, "recorded"],
                ["the discarded rerun under a86bb34963bc2183: 45 opus answered, 2 qwen capped",
                 0.296486, "account-usage DELTA; see how_this_was_measured"],
                ["the qwen diagnosis and the three think-toggle probes", 0.003555,
                 "account-usage DELTA; the probes' own reported costs sum to $0.001993"],
            ],
            "how_this_was_measured":
                "the two large terms are DELTAS between two readings of `total_usage` from GET "
                "/api/v1/credits, not per-call records -- the discarded run's 45 billed replies "
                "were deleted by the write-nothing rule, which is precisely the cost of that rule "
                "and precisely what the journal ruled in on 2026-11-30 now prevents.  CORRECTION "
                "to my own report of earlier today, which called the $0.296486 `per-key usage, "
                "measured`: it is not per-key.  That endpoint read $311.296010 today, an account "
                "lifetime figure, and $311 of usage is not this draw's.  A delta on a shared "
                "account is only this draw's spend while nothing else bills the account in the "
                "window, which I cannot verify.  The error direction is the safe one for a budget "
                "-- a delta can only OVER-count this draw -- and there is evidence it does: across "
                "the probe window the delta was $0.003555 against $0.001993 of self-reported call "
                "cost.  So $0.3421 is a conservative upper figure for the draw, not an exact one, "
                "and it is the one checked against the approval.",
            "baseline_for_the_next_attempt": 311.296010,
            "baseline_is":
                "`total_usage` read immediately before this lock was written, registered so the "
                "coming attempt's own cost is a clean delta against a stated starting point rather "
                "than a number reconstructed afterwards.  The attempt's journal also carries every "
                "reply's self-reported cost, so there will be two figures for the same spend from "
                "two sources; they are expected to differ in the direction above, and if the delta "
                "comes in BELOW the sum of the replies' own costs, one of the two is wrong and "
                "neither should be cited until that is resolved.",
            "against_the_approval":
                "$0.3421 counts against the $1.50 Chris approved, which leaves $1.1579 for this "
                "attempt against a registered ceiling of $1.13.  See cost.ceiling_against_the_"
                "approval, and cost.ceiling_if_both_arms_at_cap for the figure that does not fit.",
        },

        "run": {
            "attempt": 1,
            "attempt_counts_scored_passes_not_paid_ones":
                "this counter is 1 because the draw has produced no scored measurement.  It has "
                "cost two paid passes to stay at 1: the attempt-1 head under bf942e009e51c71e, and "
                "the 45-opus pass under a86bb34963bc2183 whose records the write-nothing rule "
                "deleted.  Both numbers are real and the distinction is worth $0.34, so it is "
                "written down rather than inferred from a 1.",
            "paid_passes_before_this_one": 2,
            "mode": "localizer presence draw",
            "arms": ["anthropic/claude-opus-5.5", "qwen/qwen3.7-plus"],
            "arm_variants_forbidden": ":batch variants are not used in this run",
            "channels": ["bare"],
            "why_bare_only":
                "Two reasons, both measured.  (1) The context channel carries the Latin note text, "
                "which names the note the box is supposed to sit in -- it would hand the arm the "
                "answer to the question being asked.  (2) The no-pixel floor is 0 answered of 41 "
                "on BARE in both arms, measured twice (blank45 and its replicate); the one "
                "non-zero cell in that control was qwen|context, 5 answered of 40 with 1 exact.  "
                "So a `present` answer on bare is evidence about pixels, and the same answer on "
                "context would not be.",
            "draws_per_item": 1,
            "endpoint": "openrouter.ai, remote arms only",
            "endpoint_c_rule_not_engaged":
                "No local arm runs here, so the standing rule that local reads compared with "
                "signed verdicts stay on endpoint C (192.168.1.169:11434) is not engaged.  If a "
                "local arm is ever added to this draw it goes on endpoint C and nowhere else.  "
                "192.168.1.179 and 192.168.1.188 are never contacted.",
            "endpoint_c_ruling_20261206": {
                "status": "RULED BY CHRIS DIRECTLY, 2026-12-06, in session 50612c81.  The two "
                          "fields above are left byte-identical: the first records what was "
                          "instructed when this lock was written, the second records why this "
                          "lane declined to act on a commit on the day it saw one.  Neither is "
                          "falsified by a ruling that came later through a channel they both "
                          "named as the one that would settle it.",
                "ruling": "C = 192.168.1.213:11434, D = 192.168.1.213:11435.  192.168.1.169 "
                          "\"now belongs to a network switch and another device\"; \"nothing is "
                          "ever to be sent to .169 again; this replaces any earlier rule of mine "
                          "that named .169\".  Word for word in dr-voluminous/reextract_vol1/"
                          "audits/RULING_endpoint_20261206_919b41cea2b62bbb.json.",
                "adoption": "BY PINNED BYTES, as the ruling directs: do not merge, do not edit. "
                            "Lane A1's guard is loaded from a clean detached checkout of main at "
                            "a817c76 and its bytes are checked against the sha256 below BEFORE "
                            "import.  pipeline/reextract/guard_pin.py is the mechanism; its "
                            "GUARD_SHA256 constant must equal the value here.",
                "guard_path": "pipeline/common/endpoint_guard.py",
                "guard_tree": "a817c763c79dbf66ecde047067defcf229c20c81",
                "guard_sha256": "8316a81808c3b0f86d03ccdaeca355c083e771d41e3f40d69281abd9169724d1",
                "guard_bytes": 59603,
                "three_checks_none_implying_the_others":
                    "(1) BYTES: sha256 against the value above.  (2) PROVENANCE: the module that "
                    "answers must have __file__ under the pinned checkout -- a digest cannot "
                    "audit which module answers a call, and sys.modules is mutable.  (3) "
                    "BEHAVIOUR: the guard is CALLED -- .169 refused, .213 allowed, C and D "
                    "resolving -- because schema validity is not behaviour and a file can hash "
                    "correctly while allowing a refused address.  Each of the three is proven in "
                    "test_run_header.py BY MUTATION: broken on purpose, with the refusal "
                    "asserted, because a born-test that only walks the happy path passes "
                    "identically against a guard_pin that checks nothing.",
                "what_the_retired_copy_DOES": {
                    "measured_how": "executed, not read: resolve_host() called on five addresses "
                                    "x two ports through the shim run_header.py:132 imports.",
                    "retired": "pipeline/common/endpoint_guard.py on apparatus-next ALLOWS "
                               "192.168.1.169 on both ports and REFUSES 192.168.1.213 as "
                               "UnassignedEndpointError.",
                    "pinned": "a817c76 REFUSES .169 both ports as RefusedDestinationError and "
                              "ALLOWS .213 both ports.",
                    "the_other_three_agree": ".126 Unassigned, .179 and .188 Closed, in both.  So "
                              "the divergence is exactly the two addresses the ruling is about, "
                              "and it is an INVERSION on both of them, not a gap.",
                },
                "A_FINDING_THIS_ADOPTION_DOES_NOT_CLOSE":
                    "the retired copy is still in the IMPORT GRAPH of every Lane B run that "
                    "writes a header.  run_header.py:132 does `from endpoint_guard import "
                    "host_ip`; pipeline/reextract/endpoint_guard.py is a shim that re-exports "
                    "from pipeline/common/endpoint_guard.py at its line 70.  So the table that "
                    "allows the switch is loaded, under the name "
                    "`pipeline.common.endpoint_guard`, in the same process as the pinned one.  "
                    "The born-test records this as a FAIL rather than raising, because a raise "
                    "in a test file aborts the suite and leaves its own ok/fail count computed "
                    "over a truncated population.  THE FIX IS NOT LANE B'S TO MAKE "
                    "UNILATERALLY: the shim is in neither lane's write list, and repointing it "
                    "changes which table every script resolving through it obeys, this lane's "
                    "and not-this-lane's alike.  The pinned guard is name-compatible (it exports "
                    "resolve_host, host_ip, EndpointMissing, EndpointRefused and RESERVED, as a "
                    "superset), so the repoint is a one-line change and not a translation -- "
                    "which is why it is a question for Chris and not a project.",
                "a_refusal_ADOPTED_WITH_THE_BYTES_and_disclosed":
                    "a817c76's REFUSED_DESTINATIONS is ['192.168.1.169', '192.168.1.52'].  Chris "
                    "told this lane not to union .52 into its own refused set and that the "
                    "stricter shared allow-list at its five call sites was intended.  Loading "
                    "A1's bytes whole brings the .52 refusal with them.  That is stricter, not "
                    "looser, and it is a consequence of the adoption mechanism the ruling "
                    "chose, not a lane adding a rule -- but it is a change in what this lane's "
                    "guard refuses, so it is named here rather than absorbed silently.",
                "a_pre_existing_mismatch_NOT_fixed_here":
                    "ENDPOINT_IDS maps 192.168.1.126:11434 to letter A, and BOTH guards refuse "
                    ".126 as UnassignedEndpointError.  So the table names a letter for an "
                    "address no guard will send to.  Pre-dates this ruling, is not what the "
                    "ruling is about, and is recorded rather than quietly corrected.",
                "run_records": "every run record stores the REAL ADDRESS sent to as well as the "
                               "letter; a past run's address is NEVER rebuilt from its letter.  "
                               "ENDPOINT_IDS is address -> letter with no inverse anywhere in "
                               "the module, and the born-test asserts the absence of an "
                               "inverse, so this is enforced by construction and not by care.",
            },
            "endpoint_c_address_addendum_20261206":
                "ADDENDUM, not a correction: the sentence above is byte-identical to what this "
                "lock carried when it was written, because it records what Chris instructed at "
                "that time, and an instruction is not falsified by a later instruction.  What is "
                "in question is the ADDRESS, not the rule.  Commit a817c76 (origin/main, "
                "2026-12-06) refuses 192.168.1.169 by name and reserves 192.168.1.213 for C "
                "(:11434) and D (:11435); the lane that wrote it reports that as Chris's ruling "
                "after the ollama host on ai2 failed to return at .169 following a power cut.  "
                "WHOSE WORDS THAT COMMIT REPORTS CANNOT BE CHECKED FROM INSIDE THIS REPO, and "
                "an earlier version of this addendum wrongly called a817c76 Chris's own artifact "
                "on the strength of its author field: every commit on this machine, this lane's "
                "own included, is authored `Chris Nogradi <cnogradi@gmail.com>` because that is "
                "the machine's git identity, and %G? is N.  One channel does bear on it and an "
                "earlier version of this addendum also omitted that: a817c76's body carries "
                "`Co-Authored-By: Claude Opus 5`, which is positive evidence it is agent-written "
                "and so CORROBORATES this conclusion instead of weakening it.  It discriminates "
                "nothing within the current regime -- 150 of the 150 commits on origin/main since "
                "6f34c9d (2026-07-07) carry it, this lane's own included, against 18 of the 465 "
                "before -- so what a lane can establish is that an agent wrote the commit, and "
                "what it cannot establish is whose words the commit reports.  Signing would not "
                "fix the second half; signing with this machine's Chris-identity key would make "
                "agent commits more convincingly his.  The commit's author has since said it is "
                "that lane's implementation of a ruling rather than the ruling itself.  Nor does "
                "gpu-servers.md settle it: that register still lists C and D at .169 and was "
                "last modified 2026-11-22, before the claimed move, so it is silent rather than "
                "corroborating.  Hence this lock decides NOTHING about the address.  Chris's "
                "standing security rule to Lane B names 192.168.1.169 as endpoint C in those "
                "words; a lane does not overwrite that with a claim it cannot authenticate, and "
                "it does not repoint a security pin on one source.  Separately, the guard loaded "
                "on this branch (pipeline/common/endpoint_guard.py, bf4c09f) still ALLOWS .169 "
                "and REFUSES .213 as unassigned -- measured by executing it, and that file is "
                "Lane A's.  So this lane sends local traffic to NEITHER address until Chris says "
                "directly, or gpu-servers.md carries the move.  Nothing about this draw changes: "
                "it has no local arm, every call goes to openrouter.ai, and the two arms and 90 "
                "calls registered above are untouched.",
            "calls": 90,
            "composition": "2 arms x 45 spans x 1 channel x 1 draw",
            "max_tokens": MAX_TOKENS_PINNED,
            "reasoning_disabled_for": ["qwen/qwen3.7-plus"],
            "why_reasoning_disabled":
                "MEASURED on the locked head span p133:n5 at this cap, three arms of one probe.  "
                "(A) no toggle: finish `length`, 1150 completion tokens, 1150 of them reasoning, "
                "`content` None, 3731 characters of ladder in `message.reasoning`, parse "
                "`unparsed`.  (B) reasoning.enabled false: finish `stop`, 69 completion tokens, 0 "
                "reasoning, 220 characters of clean JSON, parsed.  (C) reasoning.max_tokens 64: "
                "finish `stop`, 127 completion tokens, 64 reasoning, parsed as well.  B is what "
                "Chris approved and B is what is registered; C is recorded because a bounded "
                "ladder also works and a later reader should not have to rediscover that.  The "
                "toggle is only PROVED by reasoning_tokens falling to 0 while content arrives: "
                "content alone would not separate a working toggle from a lucky short think.  It "
                "goes in the request body and not in a model setting, because on this "
                "OpenAI-shaped route a model-level think setting is dropped.",
            "why_the_opus_arm_is_not_touched":
                "it answered.  45 of 45 opus calls came back parseable under the superseded lock, "
                "and its request digest 601b807cc0b787a8 is unchanged here on purpose: a lock that "
                "fixed one arm by also perturbing the one that worked could not say afterwards "
                "which change did what.",
            "population_digest_required": pop_digest,
            "payload_identity_required": "aa3161de75316496",
            "request_digests_per_arm": {
                "anthropic/claude-opus-5.5": "601b807cc0b787a8",
                "qwen/qwen3.7-plus": "fcc86f73e84235ac",
            },
            "payload_identity_superseded": "35c7196f89f32384",
            "request_digests_per_arm_superseded": {
                "anthropic/claude-opus-5.5": "601b807cc0b787a8",
                "qwen/qwen3.7-plus": "326414e8725c412d",
            },
            "what_the_digests_are":
                "payload_identity is sha16 over every (span, arm, request digest) and every (span, "
                "crop digest) in the draw; a per-arm digest is sha16 over that arm's 45 sorted "
                "request digests.  Registering all four is what makes `what_changed` checkable "
                "rather than asserted: opus identical (601b807cc0b787a8 = 601b807cc0b787a8), qwen "
                "moved (326414e8725c412d -> fcc86f73e84235ac), and the draw moved with it "
                "(35c7196f89f32384 -> aa3161de75316496).  The sender recomputes these from the "
                "bodies it is about to send and `--expect-payload-digest` refuses on a mismatch, "
                "so a run cannot quietly send the superseded payload under this lock's numbers.",
            "and_what_they_cost":
                "the superseded payload identity is also the key of the journal written on "
                "2026-11-30, so that journal correctly STOPS APPLYING here: its replies answered a "
                "different request.  Nothing is reused and nothing is skipped; this attempt pays "
                "for 90 calls.  That is the designed behaviour, not a loss -- a reply reused "
                "across a payload change would be a fabricated measurement.",
        },

        # ------------------------------------------------------------------ the question
        "question": {
            "asks":
                "For each guard-passed A2 span-box crop, does the crop carry HEBREW SCRIPT at "
                "all, and if it does, which consonants?  The endpoint is the presence verdict, "
                "not the transcription.",
            "why_it_matters":
                "The finder is the measured weak link and nothing has ever measured it over a "
                "population that was not selected for being suspect.  14 of 74 spans carry a "
                "signer's location complaint; the counting localizer was never wired up, so every "
                "stored box is the note region's FIRST line by construction; GEOMETRY5 adjudicated "
                "six hand-picked spans and found four boxes off by lines and one crop with no "
                "Hebrew on it at all.  A rate cannot be read off six chosen rows.",
            "what_this_is_NOT":
                "Not a re-score of any read run, not a re-score of a signed verdict, and not an "
                "opening of a sealed page: 0 of the 45 spans sit on the eleven sealed pages "
                "(measured 2026-11-22).  The alignment gate is untouched.  No model verdict "
                "becomes a layer -- the output is a standoff queue in GEOMETRY5's vocabulary, and "
                "only a human sitting signs.",
        },

        # ------------------------------------------------------------------ the population
        "population": {
            "named_before_the_run": True,
            "n_spans": n_clean + n_control,
            "strata": {
                "clean": {
                    "n": n_clean,
                    "definition":
                        "the rows of %s (bytes sha16 %s, approved by Chris 2026-11-08) that law 8 "
                        "does not refuse.  Derived from the sidecar at run time, not transcribed."
                        % (SHEET41, SHEET41_SHA),
                    "pixels_already_approved": True,
                    "bytes_match_the_approved_sheet": "41 of 41, measured 2026-11-22",
                },
                "control": {
                    "n": n_control,
                    "ids": list(CONTROL),
                    "definition":
                        "spans the SIGNER marked in pass 1 (2026-10-04) as the crop not showing "
                        "the Hebrew: `fault: not-hebrew-or-blank` on p257:n3, p399:n5, p426:n1, "
                        "and `abstain_candidate_short` with the note \"crop showing different "
                        "hebrew from glyph and missing letters\" on p677:n13.",
                    "role":
                        "positive control for the ABSENT channel.  Without it, 45 `present` "
                        "answers are consistent with 45 good boxes and with an arm that cannot "
                        "say absent, and the draw could not tell those apart.",
                    "label_predates_the_hypothesis":
                        "the four marks were made on 2026-10-04, seven weeks before this lock; "
                        "the stratum is not drawn from the thing under test.",
                    "ink_fraction_measured": {"p257:n3": 0.11681, "p399:n5": 0.21768,
                                              "p426:n1": 0.21441, "p677:n13": 0.24785},
                    "why_ink_matters":
                        "all four crops are INKED, so an arm cannot answer `absent` correctly by "
                        "noticing blank paper.  A blank positive control would license the wrong "
                        "inference.",
                    "pixels_are_new_disclosure": True,
                },
            },
            "law_8": {
                "refused_in_this_draw": 0,
                "pinned_refusal_set_of_the_sheet": ["p190:n0", "p493:n3", "p594:n0", "p803:n0"],
                "rule":
                    "The four spans law 8 refuses on the scoring-45 sheet are NOT in this draw and "
                    "are not replaced by substitutes.  If the sidecar's refusal set moves, the "
                    "population moves and the run ABORTS on the count: re-measure free, write a "
                    "new lock, never relax a pin.",
                "what_is_therefore_outside_this_draw":
                    "every span with a RECORDED box fault.  Law 8 forbids a paid call on a box "
                    "that failed a geometry check, so the incidence this draw measures is the "
                    "incidence over the boxes nobody has faulted -- the residual that currently "
                    "ships.  It is NOT the corpus-wide fault rate and must never be quoted as one.",
            },
            "guard": {
                "name": "hebrew_aperture_diag.gate_outbound(..., offnet=True)",
                "checks": "A2 span-box aperture by filename, then uniform / near-uniform / "
                          "no-line / clamp-loss / beyond-strip over the pixels",
                "measured_2026_11_22": "45 of 45 pass; 0 refused, 0 absent",
                "guard_that_does_NOT_exist":
                    "core-at-edge.  The 923R instance (\"Transcriber's Note:\") showed that a crop "
                    "straddling two printed lines passes blank, uniform and clamp, and no "
                    "implementation of a core-at-edge check exists in this tree (grep, "
                    "2026-11-22).  So `guard-passed` in this lock means the five checks named "
                    "above and not more than that.",
            },
            "sealed_pages_intersected": 0,
        },

        # ------------------------------------------------------------------ what the arm is asked
        "task": {
            "image": "exactly one image per call: the A2 span-box crop, native pixels, no upscale",
            "prompt_carries":
                "the question and the answer shape only.  No note text, no candidate string, no "
                "signed form, no verse reference, no page number, no neighbouring span.",
            "required_answer_shape": [
                "hebrew_present: yes | no",
                "consonants: the Hebrew consonants in order, or empty when hebrew_present is no",
                "a one-line reason",
            ],
            "the_absent_channel_is_required":
                "`no` is a first-class answer with its own field, not an empty string.  A system "
                "with no way to say `nothing here` turns an honest component into a fabricator: "
                "p4 shipped a frontispiece's \"no footnotes\" as a footnote.",
            "no_reasoning_ladder":
                "the reasoning ladder is for hard glyph reads; presence is not one, and a ladder "
                "step would change the payload and the cost without changing the endpoint.",
        },

        # ------------------------------------------------------------------ the decision rule
        "decision_rule": {
            "primary":
                "Per span, the pair of presence verdicts.  BOTH `present` -> `present`; BOTH "
                "`absent` -> `absent_candidate`, queued for a human sitting in GEOMETRY5's "
                "vocabulary as a candidate `no_hebrew_on_crop`; DISAGREE -> `disputed`, queued.  "
                "The headline is three counts over the clean stratum and three over the control "
                "stratum, reported separately and never pooled.",
            "agreement_is_not_confidence":
                "two arms on the same pixels share priors, so AGREEMENT is not evidence of "
                "correctness and is not reported as confidence.  Disagreement is the signal, and "
                "its only use is the queue.",
            "secondary_reported_never_primary":
                "for `present` reads in the clean stratum, base-consonant comparison against the "
                "row's signed in-crop signature, and -- where it misses -- against the census "
                "Hebrew of the OTHER notes on the same page.  A match to another note's Hebrew is "
                "positive evidence of MISLOCATION; a miss against everything is evidence of "
                "nothing in particular and is reported as unattributed, never as a misread.",
            "secondary_is_undefined_for_the_control":
                "the four control spans have no signed string (pass 1 recorded `complete: false`), "
                "so no string comparison is defined for them.  Their endpoint is presence only, "
                "and a transcription from them is reported as text without a verdict.",
            "no_model_verdict_ships":
                "nothing in this draw writes an apparatus byte, a box, or a signed layer.  The "
                "deliverable is a queue and a standoff record.",
            "no_reformulation":
                "the rule above is fixed by this lock's hash.  If the result is awkward, the "
                "result is reported awkward.",
        },

        # ------------------------------------------------------------------ predictions
        "predictions": {
            "informed_not_blind":
                "I have read the pass-1 marks, GEOMETRY5's five verdicts and the scoring-45 rows.  "
                "These predictions are informed; their value is that they carry a hash from before "
                "the run.",
            "clean_stratum_n": n_clean,
            "clean": {"present_both": "37-41, point 40",
                      "absent_both": "0-2, point 0",
                      "disputed": "0-4, point 1"},
            "control_stratum_n": n_control,
            "control": {"absent_both_on_the_three_not_hebrew_spans": "2-3 of 3, point 3",
                        "p677:n13": "`present` on both arms, with consonants that do NOT match its "
                                    "census candidate -- it is the mislocation control, not an "
                                    "absence control"},
            "secondary": {"clean_present_reads_matching_their_own_signature": "30-39 of about 40",
                          "clean_present_reads_matching_ANOTHER_note_on_the_page": "0-2, point 0"},
        },

        "falsifiers": [
            {"id": "F1",
             "fires_if": "all three not-Hebrew control spans read `present` with a Hebrew string "
                         "on both arms",
             "then": "the absent channel does not work on this corpus, and the clean stratum's "
                     "presence count is UNSCOREABLE -- not clean.  Report it as unscoreable and "
                     "do not convert it into a box-quality statement."},
            {"id": "F2",
             "fires_if": "any control span returns the span's own census or signed Hebrew string",
             "then": "that is fabrication on inked non-Hebrew pixels.  The whole draw is withdrawn "
                     "as a measurement of pixels and reported as a measurement of priors.  A "
                     "zero-pixel crop has already returned an exact signed string once in this "
                     "lane, so this is a live mode and not a hypothetical."},
            {"id": "F3",
             "fires_if": "the clean stratum yields more than 6 `absent_both`",
             "then": "the shipping population's boxes are worse than 1 in 7 and the apparatus "
                     "geometry layer is not publication-grade.  That is a tier statement, so it "
                     "needs a CLEAN run under the clean-run rule or it cannot be cited at all."},
            {"id": "F4",
             "fires_if": "`disputed` exceeds 10 of 45",
             "then": "presence is not a stable read at one draw per item.  The draw yields a queue "
                     "only; no incidence is reported from it."},
            {"id": "F5",
             "fires_if": "the population digest, the law-8 refusal set, or any cell's n differs "
                         "from what this lock registers",
             "then": "the run is UNSCOREABLE against this lock.  Write a new lock; never rescore "
                     "against a different denominator."},
            {"id": "F6",
             "fires_if": "more than 2 calls finish on the token cap",
             "then": "the cap chosen here is wrong for the task.  The run is rerun from the top "
                     "with a stated cap -- never spliced, and the capped items are not scored as "
                     "reads."},
        ],

        "scoreability_preconditions": [
            {"id": "P1",
             "precondition": "This draw CANNOT test the counting-localizer defect.",
             "why": "The defect can only be expressed where the Hebrew does not open its note.  "
                    "Census `start` is 0 for 39 of the 41 clean spans and 2 for the other two "
                    "(p274:n0, p526:n0), so the un-wired path is accidentally right by "
                    "construction across the whole clean stratum.  The four spans in the cut where "
                    "`start` is 55/37/21/12 are p257:n3, p399:n5, p426:n1 and p677:n13 -- which is "
                    "the control stratum, already marked faulted by the signer.  Measured "
                    "2026-11-22, before the run, so the report cannot later present a clean clean "
                    "stratum as evidence that the counting defect is harmless."},
            {"id": "P2",
             "precondition": "A presence count at one draw per item is a count, not a rate.",
             "why": "A one-draw-per-item estimator has already manufactured a regression out of "
                    "flake in this lane.  The honest unit is the ITEM and the deliverable is the "
                    "queue; any rate reported from this run carries `one draw per item` in the "
                    "same sentence."},
            {"id": "P3",
             "precondition": "The bare no-pixel floor licenses the pixel inference.",
             "why": "0 answered of 41 on bare in both arms, twice.  Without that measurement a "
                    "`present` answer would be a prior rather than a read, and no output-side "
                    "check could tell the difference."},
            {"id": "P4",
             "precondition": "The control stratum's crops are NEW disclosure and need their own "
                             "contact-sheet approval before the run.",
             "why": "The 41 clean crops are the bytes Chris approved on 2026-11-08 and the "
                    "approval is content-addressed over exactly those pixels.  The four control "
                    "crops have never been shown to him, so the sheet for this run is a new sheet "
                    "with new bytes and a new approval record naming attempt 1."},
        ],

        # ------------------------------------------------------------------ cost
        "cost": {
            "basis":
                "DERIVED from measurement, not predicted: run 501ab577a18a6785 sent 45 bare calls "
                "per arm over these same crops, and its cost recompute "
                "(COST_RECOMPUTE_501ab577a18a6785_ee6d6da46f4279d1, self_sha16 "
                "ee6d6da46f4279d1) records every call's native tokens at live list price.",
            "measured_bare_per_arm": {
                "anthropic/claude-opus-5.5": {
                    "n": 45, "prompt_tokens_min_med_max": [229, 244, 442],
                    "completion_tokens_min_med_max": [14, 68, 552],
                    "usd_mean_per_call": 0.003118, "usd_max_per_call": 0.01214,
                    "usd_total": 0.140328},
                "qwen/qwen3.7-plus": {
                    "n": 45, "prompt_tokens_min_med_max": [210, 220, 305],
                    "completion_tokens_min_med_max": [8, 10, 20],
                    "usd_mean_per_call": 0.000085, "usd_max_per_call": 0.000112,
                    "usd_total": 0.003813},
            },
            "list_prices_2026_11_30": {
                "source": "GET https://openrouter.ai/api/v1/models, a free call, read on "
                          "2026-11-30.  The superseded lock's qwen ceiling term was `qwen's "
                          "measured $0.0038`, which is a basis TOTAL and not a bound, and solving "
                          "per-token prices out of two noisy means is the kind of derivation that "
                          "looks like a measurement.  So the prices are ASKED FOR.",
                "anthropic/claude-opus-5.5": {"prompt_usd_per_token": 4e-6,
                                              "completion_usd_per_token": 2e-5},
                "qwen/qwen3.7-plus": {"prompt_usd_per_token": 3.2e-7,
                                      "completion_usd_per_token": 1.28e-6},
            },
            "measured_2026_11_30_qwen_reasoning_off": {
                "n": 1, "span": "p133:n5",
                "prompt_tokens": 283, "completion_tokens": 69, "reasoning_tokens": 0,
                "finish_reason": "stop", "usd_per_call": 0.000179, "parsed": True,
                "control_same_crop_no_toggle": {
                    "completion_tokens": 1150, "reasoning_tokens": 1150, "finish_reason": "length",
                    "usd_per_call": 0.001562, "parsed": False},
                "what_it_says":
                    "with the ladder off the arm costs about an eighth of what the capped failure "
                    "cost and returns an answer; the capped failure was dearer AND unparseable.  "
                    "n=1.  The prompt-token figure is reconstructed from the billed cost at list "
                    "price (69 completion tokens leaves $0.00009068 of prompt, which is 283 "
                    "tokens) rather than read from a stored field, because this was a probe and "
                    "its record is a log, not an artifact.  It is in the band the basis run "
                    "measured (210-305) and is not load-bearing: the ceiling below uses 305.",
            },
            "measured_2026_11_30_at_cap_1200": {
                "anthropic/claude-opus-5.5": {
                    "n": 2, "spans": ["p133:n5", "p233:n4"],
                    "completion_tokens": [217, 227], "finish_reason": ["stop", "stop"],
                    "usd_per_call": [0.005596, 0.005896],
                    "record": "CAPMEASURE_localizer45_723938a75e01a148.json"},
                "what_it_says":
                    "opus is about three times as verbose on these crops as it was in the basis "
                    "run (217 and 227 against a median of 68) and about twice as dear per call "
                    "($0.0057 against $0.0031), at temperature 0 on byte-identical crops with an "
                    "unchanged prompt.  What moved is on the serving side.  n is 2: this is the "
                    "basis of an expectation, not a rate.",
            },
            "expected_usd": 0.27,
            "expected_is":
                "45 opus calls at the $0.005746 mean of the two 2026-11-30 measurement calls "
                "($0.258570) plus 45 qwen calls at the $0.000179 measured with reasoning off "
                "($0.008055), which is $0.266625.  The basis run's own total over the same 90 "
                "calls was $0.144141 and is now the LOWER of the two estimates rather than the "
                "live one.  n=2 for the opus mean and n=1 for the qwen one: this is an expectation "
                "with a thin basis, and it is not a bound.",
            "ceiling_usd": 1.13,
            "ceiling_is":
                "every opus call running to the pinned cap, plus qwen at its measured rate: 45 x "
                "(442 prompt x $4e-6 + %d completion x $2e-5) = $1.114560, plus 45 x $0.000179 = "
                "$0.008055, which is $1.122615.  Registered at $1.13, so the sender's independent "
                "recompute has to come out at or under the registered number rather than equal to "
                "it by construction.  Reported because an expected value is not a bound.  THIS "
                "BOUND IS MIXED: one arm at its cap, one at an expectation.  It is the convention "
                "the superseded lock used and Chris approved, kept so this attempt is priced the "
                "way the approval was given -- and its weakness is registered immediately below "
                "rather than left for a reader to find." % MAX_TOKENS_PINNED,
            "ceiling_if_both_arms_at_cap": 1.19,
            "ceiling_if_both_arms_at_cap_is":
                "the only FULLY honest bound, and it does not fit.  45 x (442 x $4e-6 + %d x "
                "$2e-5) + 45 x (305 x $3.2e-7 + %d x $1.28e-6) = $1.114560 + $0.070632 = "
                "$1.185192, which with the $0.3421 already spent is $1.527292 -- about $0.027 past "
                "the $1.50 Chris approved.  Stated plainly: the registered $1.13 bounds one arm at "
                "its cap and the other at an n=1 expectation, so a run in which all 45 qwen "
                "replies ran to the cap WOULD breach the approval by about three cents.  That "
                "branch is largely self-limiting -- a capped qwen reply is `length` and unparsed, "
                "and the head probe stops the arm after 2 such calls for about $0.003 -- but "
                "`largely` is not `cannot`, since a reply can run to the cap and still parse, and "
                "the honest thing is to say so in the record rather than to lean on the guard."
                % (MAX_TOKENS_PINNED, MAX_TOKENS_PINNED),
            "what_would_remove_the_weakness":
                "a qwen-specific cap, derived by the SAME rule that gave opus 1150 (twice the "
                "largest naturally-stopping completion, rounded up): 2 x 69 = 138 -> 150.  Then "
                "both arms at their caps is $1.114560 + 45 x (305 x $3.2e-7 + 150 x $1.28e-6) = "
                "$1.114560 + $0.013032 = $1.127592, which still registers at $1.13 and leaves the "
                "fully honest bound INSIDE the approval.  NOT DONE HERE, and not a judgement call "
                "I get to make: the sender has one cap, read out of this lock and checked against "
                "a module pin in `run_params`, so a per-arm cap means turning one knob in several "
                "places -- under an instruction that allows one attempt and no further spend.  It "
                "is Chris's to approve, and the arithmetic is here so the decision costs him "
                "nothing to make.",
            "ceiling_against_the_approval":
                "$1.13 registered + $0.3421 already spent = $1.4721 committed against the $1.50 "
                "Chris approved on 2026-11-30, leaving $0.0279.  The bound is what is checked "
                "against the approval, not the expectation: a budget met only in the expected case "
                "is not met.  His rule was `if the measured cap would push the run past $1.50, "
                "stop and report instead`, and under the registered convention it does not.  Under "
                "the both-arms-at-cap figure it does, by $0.027, which is why that number is "
                "registered beside it and not instead of it.",
            "why_this_cap":
                "the answer is a flag, a short consonant string and one line of reason, and 700 "
                "was set as a cost bound on that shape.  On the first paid call it was a CONTENT "
                "bound as well -- the whole 700 went into `reason`, the JSON never closed, and the "
                "reply was refused as `unparsed`.  The cap is now derived: twice the largest "
                "naturally-stopping completion ever measured here (552 -> 1104), rounded up to "
                "1150, which is strictly under the sender default of %d as `run_params` requires. "
                " F6 is unchanged and still fires if more than 2 calls finish on this cap; if it "
                "does, the cap is wrong again and the remedy is another measurement, not another "
                "round number." % S.MAX_TOKENS,
            "what_the_cap_does_not_buy":
                "a truncated reply is still refused, and must be: the verdict and the consonants "
                "arrive before the cut, but nothing says the `consonants` field FINISHED, and a "
                "cut Hebrew string reads as a shorter word with no sign that anything was lost.  "
                "So no parser here accepts a truncated prefix, at any cap.",
            "wall_clock":
                "about 4 minutes.  Derived from the scored run's 443 s over 162 calls (2.7 s per "
                "call, 0 retries), at 90 calls.",
            "retries_do_not_change_the_bound":
                "RETRIES is %d and fires only on transient upstream 429/5xx; a retried call is "
                "counted and reported, and %d consecutive dead items aborts the run."
                % (S.RETRIES, S.CONSECUTIVE_FAIL_ABORT),
        },

        "run_level_fault": {
            "law": "errors out of the denominator is not enough.  A 429, or %d consecutive dead "
                   "items, is a RUN-LEVEL fault: the run aborts, writes nothing, and is rerun from "
                   "the top.  Never spliced." % S.CONSECUTIVE_FAIL_ABORT,
            "a_faulted_head_poisons_the_load":
                "a `done: false` as the FIRST reply of a load leaves every later item UNMEASURED, "
                "not fine.  If the first call of either arm faults, the arm's whole pass is "
                "discarded, not patched around.",
            "retries": "%d, transient upstream only; every retry is counted and reported, and a "
                       "retried call's tokens are in the cost." % S.RETRIES,
        },

        "check_count_gates": {
            "rule":
                "the run asserts its own internal check count and aborts on a mismatch, and the "
                "count is pinned by a FREE --dry-run before the paid pass -- a header-scoped guard "
                "must never be discovered by spending.",
            "no_number_is_pinned_here":
                "this draw's sender mode does not exist yet, so a count written into this lock "
                "would be a number invented before the thing it counts.  The dry-run pins it, the "
                "pin is recorded in the run header, and a later rerun compares against that.",
            "assert_the_check_count_itself":
                "the suite that checks this run asserts how many checks it ran: an exception in a "
                "hand-rolled suite ends the run silently, and that has cost this lane 40 "
                "assertions once already.",
        },

        # ------------------------------------------------------------------ gates
        "gates_before_the_first_paid_call": [
            "the second sitting is INGESTED.  Chris's condition, and it is also the honest order: "
            "the sitting's verdicts change which spans carry a signed string.",
            "a contact sheet for all 45 crops, native size, each beside its signed text where one "
            "exists, with the four control crops marked as new disclosure; Chris eyeballs the "
            "crops and approves them on what they SHOW.",
            "an approval record named by the new sheet's BYTES, naming the cut, an approver, a "
            "date, and licensing attempt 1 only.  A yes to attempt 1 is not a yes to attempt 2.",
            "GATE 0S: this lock recomputes to its own pinned hash and the approval record exists "
            "and licenses this attempt.",
            "law 8: the sidecar is present and refuses none of the 45; the refusal set over the "
            "scoring-45 sheet is still exactly the pinned four.",
            "the outbound guard admits all 45 crops, and the population digest equals %s." %
            pop_digest,
            "a --dry-run that builds all 90 payloads, writes nothing, and pins the pre-call check "
            "count free, so no header-scoped guard is discovered by spending.",
            "the clean-run rule: git_state() over both repos clean at start and at end and "
            "identical, or the run is provisional and cannot be cited in an ADR or a tier change.",
        ],

        "what_this_cannot_settle": [
            "The corpus-wide box fault rate.  Law 8 keeps every recorded fault out of the draw, so "
            "the number is an incidence over the unfaulted residual.",
            "The counting-localizer defect -- see precondition P1.  It is latent across the whole "
            "clean stratum.",
            "Whether an `absent` verdict is right.  Two arms agreeing that a crop carries no "
            "Hebrew is a queue entry, not a verdict; GEOMETRY5's five rows were signed by a human "
            "looking at marked crops and this draw changes none of them.",
            "Anything about the 29 spans of the 74-set that are outside the scoring-45 sheet, the "
            "sealed 19, or any span on the eleven sealed pages.",
            "Where a box IS when it is wrong.  Presence does not give a displacement; the "
            "secondary analysis can only say `this looks like another note on the page`.",
            "Whether the apparatus text for a span is right.  No signed string is re-scored.",
        ],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true", help="emit the lock; default is to print it")
    ap.add_argument("--pin", action="store_true",
                    help="print the population digest and exit (what PINNED_DIGEST is set from)")
    a = ap.parse_args()

    dig, items = population_digest()
    if a.pin:
        print("population_digest: %s over %d crops" % (dig, len(items)))
        for sid, sha in items:
            print("  %-10s %s" % (sid, sha))
        return 0
    if dig != PINNED_DIGEST:
        print("REFUSED: the population digest is %s, not the pinned %s.  Something about the 45 "
              "crops changed since this lock was written.  Look at what moved, then write a NEW "
              "lock -- do not repin this one." % (dig, PINNED_DIGEST))
        return 1

    clean, ctrl = population()
    b = body(dig, len(clean), len(ctrl))
    d = S.sha16_bytes(S.canon(b).encode("utf-8"))
    rec = dict(b, self_sha16=d)
    back = {k: v for k, v in rec.items() if k != "self_sha16"}
    assert S.sha16_bytes(S.canon(back).encode("utf-8")) == d, "the recipe does not round-trip"

    out = Path(str(OUT_DIR)) / ("PREDICTIONS_localizer45_%s.json" % d)
    print("population:  %d clean + %d control = %d spans, 90 calls"
          % (len(clean), len(ctrl), len(clean) + len(ctrl)))
    print("pop digest:  %s" % dig)
    print("self_sha16:  %s" % d)
    print("path:        %s" % out)
    if not a.write:
        print("\n-- not written (pass --write).  Body follows --")
        print(json.dumps(rec, ensure_ascii=False, indent=1))
        return 0
    if out.exists():
        print("REFUSED: %s already exists.  A lock is content-addressed; identical bytes mean "
              "nothing to do, and different bytes would be a different file." % out.name)
        return 0
    io.open(str(out), "w", encoding="utf-8", newline="\n").write(
        json.dumps(rec, ensure_ascii=False, indent=1) + "\n")
    print("WROTE %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
