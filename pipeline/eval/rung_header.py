"""The rung header: ruling 9 item 5, plus addendum 2 item 5's prompt sha.

Four things the lock requires to be recorded before a rung spends a cell, and
one of them is a refusal:

1. OPERATOR-SUPPLIED FREE DISK, as a required argument. `gpu-servers.md`: "The
   Ollama API exposes no disk field ... a run header's free-disk figure comes
   from the operator or not at all; it must be a required argument that fails
   loud when absent, never a default and never an estimate. An advisor estimate
   was wrong by 53 GB before Chris measured it. A run started with under 10 GB
   free is refused."
2. `/api/ps` AT THE START, recording what was resident. B3 is shared, and a run
   that overlaps another lane's large load is discarded rather than scored -- so
   the header has to say what was already in VRAM when the rung began.
3. The REALIZED `context_length`, beside the requested `num_ctx`.
4. The PROMPT sha256, per order and per rung.

The division of labour here is the point. `ps_snapshot` is the ONLY function
that touches the network. `build_rung_header` takes every single input as a
required argument behind a sentinel -- the two /api/ps snapshots, the canary
record, the orders, the disk figure and its basis -- and fetches nothing.

That is deliberate and it is this project's own law: "a function that DERIVES
ITS OWN INPUT fails silently -- make the count a required argument." A header
builder that fetched its own /api/ps would be reporting values it also produced,
so a wrong read would be invisible in the very record meant to witness it. The
caller reads; the builder records.

Two states that are NOT the same, and are not collapsed:
  * `ps_before = {"models": []}` -- read successfully, nothing resident.
  * `ps_before` not passed       -- RunFault. Nothing was read.
A system with no way to represent "nothing here" turns an honest empty into a
fabricated something, which is the p4 frontispiece failure one layer along.

RULING 14 (Chris, 2026-11-15) changed three things in this file:

* ITEM 2 -- `cells_planned` is no longer `k * item_count`. It is the sum over
  NAMED ARMS: an order arm of k draws per item and a NULL arm of k draws per item
  at one pre-registered order. The lock's old plan drew the null twice and the
  order arm eight times, and "not all draws agree" is monotone in the number of
  draws -- so the order count came in 2.6x to 3.9x the null count from a system
  with no order effect in it, and P1 would have been confirmed by noise. The arm
  plan is inside `config_sha256`, because a rung run with the null and one run
  without it must not hash identically.
* ITEM 3 -- the realized `context_length` is now a HARD REFUSAL. It was recorded
  and not gated because the field's semantics had never been read on this host;
  the rung-1 canary read them (4096 requested, 4096 realized, top-level on a load
  this code made itself), and Chris converted the record into a refusal on that
  reading. `enforce_rung_gate` raises; the header is WRITTEN FIRST, so a refused
  rung still leaves the record of what it refused and why. A refused rung leaves
  no RESULTS; it does leave its header.
* ITEM 4 -- the free-disk figure must be FRESH. The canary ran on a figure ~7
  hours old. `free_disk_asof` is now required beside the number and the basis,
  and a figure older than `MAX_FREE_DISK_AGE_S` is refused.

WHAT THIS MODULE STILL DOES NOT DO: it does not gate on positional imbalance.
That stays in `blocking` for the advisor, because ruling 14 named `context_length`
and nothing else, and a guard widened past its ruling is a guard nobody approved.
"""
import datetime
import io
import json
import os
import sys
import time

# Run with `python -I`, which implies -P: the script's own directory is not on
# sys.path, so the siblings have to be put there explicitly.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from systemone_client import (RunFault, ShapeChanged, _get_json, _git_dirty,
                              _git_head, code_repo_root, eval_out_root,
                              check_rate_floor, prompt_rate_tok_s)
from rubric_chat import LABELS, build_rubric, _sha

# gpu-servers.md, Chris: "A run started with under 10 GB free is refused."
MIN_FREE_DISK_GB = 10

# Ruling 14 item 4, Chris 2026-11-15: "free disk becomes a fresh operator read at
# rung start, not the stale 67 GB."
#
# This is a POLICY constant and it is labelled as one. It is not derived from two
# modes and it is not a measurement -- the midpoint-between-modes law does not
# apply to a number nothing was measured for. The reason for 30 minutes: it is
# shorter than the shortest plausible rung, so a figure inside it describes the
# disk the rung actually starts on rather than the disk some earlier hour had, and
# an operator who measures it while launching the rung is comfortably inside it.
# Move it on Chris's word. Nothing computes it.
MAX_FREE_DISK_AGE_S = 1800

# A figure dated in the FUTURE is a clock mismatch, not a fresh read. A little
# skew is tolerated and recorded; more is refused. This lane has already misread a
# UTC stamp as a host clock running ahead, so the direction is checked explicitly
# rather than by absolute value.
MAX_FREE_DISK_SKEW_S = 120

# Ruling of 2026-11-25 (the unattended block), Chris, item 1: "For this period
# the operator lines Chris pastes tonight stay valid for 72 hours, provided
# /api/tags is unchanged at each start, free disk was above 50 GB, and the
# per-request rate floor is active. Any cell under the floor stops everything."
#
# This is a THIRD validity, not a wider version of the asof gate. The figure it
# exists for CARRIES an instant, so `tags-invariant` -- which refuses a real
# timestamp on purpose -- is closed to it, and widening MAX_FREE_DISK_AGE_S
# would re-price every attended run that stands on the 30-minute gate. The
# ruling named three conditions; all three are enforced, and the validity is
# recorded by name so a later reader can see which claim a run stood on.
#
# POLICY constants, both of them. Nothing computes these and the
# midpoint-between-modes law does not apply: no two modes were measured.
UNATTENDED_MAX_AGE_S = 259200          # 72 h, Chris's word
UNATTENDED_MIN_FREE_DISK_GB = 50       # the BLOCK's floor, above the host's 10

# A validity may name a HIGHER disk floor than the host's. MIN_FREE_DISK_GB is
# a property of the machine (gpu-servers.md); this is a condition of a ruling.
# Kept as a mapping rather than an `if` so that a validity with no floor of its
# own cannot silently inherit someone else's.
VALIDITY_DISK_FLOOR_GB = {"unattended-72h": UNATTENDED_MIN_FREE_DISK_GB}

# Ruling 14 item 2, Chris 2026-11-15: the null arm is k draws at ONE order,
# pre-registered before any rung runs. Order 0 because order 0 is the canonical
# label order, whose prompt sha is `rubric_sha256` itself. Declared here, in code,
# so it cannot be chosen after seeing which order behaved most conveniently.
NULL_ARM_ORDER_INDEX = 0

# Ruling of 2026-11-15 (overnight), Chris, item 5: "if Chris gave a
# free-disk figure tonight, it is valid provided /api/tags on B3 shows the
# same model list at rung start; record both."
#
# Two ways a free-disk figure can be valid, and the run says WHICH:
#   "asof"            -- an instant is known, and MAX_FREE_DISK_AGE_S judges it.
#   "tags-invariant"  -- no instant is known, and the figure rests on the
#                        installed model list being unchanged at rung start.
# The second is not a weaker version of the first, it is a different claim,
# and it is recorded as one. Disk on B3 moves when models are pulled or
# deleted: the library is 69.4 GB of the 74 GB used. An unchanged library is
# therefore evidence ABOUT THE FIGURE, where a timestamp I invented for a
# paste that carried none would be evidence about nothing.
FREE_DISK_VALIDITIES = ("asof", "tags-invariant", "unattended-72h")

# The sentinel a tags-invariant run passes for free_disk_asof. It is a
# required, explicit statement that no read-instant is known -- not an empty
# string, not None, and not a timestamp. A real stamp in this mode is
# REFUSED (see _check_asof_for_validity): the mode exists for a figure whose
# instant is unknown, never as a way around the age gate for one whose
# instant is known.
ASOF_UNKNOWN = "unknown-no-timestamp-in-source"

# /api/tags carries a 64-char digest per model. The BASELINE this lane has
# (gpu-servers.md, B3 library table, read 2026-11-14) recorded 16 characters
# of each. So the comparison is over the 16-char prefix, and that is a WEAKER
# claim than a full-digest match -- named here rather than implied. The full
# observed digests go in the header, which is what a later baseline can be
# ratified from; this code does not promote its own read to a baseline.
TAGS_DIGEST_PREFIX = 16

# Which `blocking` entries are hard refusals rather than advisory. Ruling 14 item
# 3 named context_length and nothing else.
REFUSAL_CLASSES = ("context_length_absent", "context_length_mismatch",
                   "tags_changed")

# The rung's eight presentations, exactly as the ladder lock section 3 fixes them:
# two disjoint cyclic Latin squares, so each label appears in each of the four
# positions exactly TWICE. They live here rather than in a run script because
# "k must be the same on every rung" is a property of the ladder, not of one run,
# and a re-typed copy is a second thing to get wrong.
RUNG_ORDERS = (
    ("attribution", "locator", "own_voice", "unclear"),
    ("locator", "own_voice", "unclear", "attribution"),
    ("own_voice", "unclear", "attribution", "locator"),
    ("unclear", "attribution", "locator", "own_voice"),
    ("unclear", "own_voice", "locator", "attribution"),
    ("own_voice", "locator", "attribution", "unclear"),
    ("locator", "attribution", "unclear", "own_voice"),
    ("attribution", "unclear", "own_voice", "locator"),
)


def positional_balance(orders):
    """Per-label, per-position occupancy counts, and whether they are uniform.

    The lock's own words: positional balance "is asserted in the builder, not
    claimed in a comment". Over an unbalanced subset, "order stability" is
    measured across positions that favour some labels -- so the counts go into
    the header as a table, not as a boolean somebody has to trust.
    """
    counts = {}
    for lab in LABELS:
        counts[lab] = [0] * len(LABELS)
    for o in orders:
        for pos, lab in enumerate(o):
            counts[lab][pos] += 1
    flat = [n for lab in LABELS for n in counts[lab]]
    return {"counts": counts,
            "balanced": len(set(flat)) == 1,
            "per_position": flat[0] if len(set(flat)) == 1 else None,
            "k": len(orders)}


# Three states, not two: unset is a fault, and no argument here has a default.
_UNSET = object()

PS_KEYS = ("name", "model", "size", "size_vram", "digest", "expires_at",
           "context_length")


# ---------------------------------------------------------------------------
# The one networked function.
# ---------------------------------------------------------------------------
def ps_snapshot(endpoint, timeout=30, now=None):
    """GET /api/ps and return what was resident. Raises rather than degrading.

    No `except Exception: return "unknown"`. That branch is exactly the defect
    `version()` carried until 2026-11-14: a broad except turned an unreachable
    host into a plausible-looking string, and nothing downstream could tell a
    read from a failure. If the residency cannot be read, the rung has no header
    and does not start.

    An EMPTY `models` list is a successful read and is returned as one.
    """
    url = endpoint.rstrip("/") + "/api/ps"
    try:
        body = _get_json(url, timeout=timeout)
    except Exception as e:
        raise RunFault(
            "cannot read %s (%s). Refusing to record residency as unknown: B3 is "
            "shared, and a rung whose header cannot say what was in VRAM cannot "
            "be discarded later for overlapping another lane's load."
            % (url, e.__class__.__name__))
    if not isinstance(body, dict) or not isinstance(body.get("models"), list):
        raise ShapeChanged(
            "/api/ps at %s did not return {'models': [...]} (got keys %r). The "
            "residency record is read off that list, so a changed shape is a "
            "run-level fault, not a field to skip."
            % (endpoint, sorted(body.keys()) if isinstance(body, dict) else type(body)))
    models = []
    for m in body["models"]:
        if not isinstance(m, dict):
            raise ShapeChanged("/api/ps returned a non-dict model entry: %r" % (m,))
        row = {}
        for k in PS_KEYS:
            row[k] = m.get(k)
        # context_length is nested on some builds; read both places and record
        # which one answered, rather than silently preferring one.
        details = m.get("details")
        if row["context_length"] is None and isinstance(details, dict):
            row["context_length"] = details.get("context_length")
            row["context_length_from"] = "details"
        else:
            row["context_length_from"] = "top-level" if row["context_length"] is not None else None
        models.append(row)
    return {
        "endpoint": endpoint.rstrip("/"),
        "read_at": now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "models": models,
        "resident_count": len(models),
        "resident_names": [m.get("name") for m in models],
    }


def _resident_entry(ps, model):
    """The /api/ps entry for `model`, or None. Exact match first, then the
    `:latest` form, and NOTHING looser: a prefix match would report the wrong
    tag's context window as this rung's realized window."""
    if ps is None:
        return None
    cands = (model, model + ":latest")
    for m in ps.get("models", []):
        for field in ("name", "model"):
            if m.get(field) in cands:
                return m
    return None


# ---------------------------------------------------------------------------
# The pure builder.
# ---------------------------------------------------------------------------
def _require(value, name, why):
    if value is _UNSET:
        raise RunFault(
            "%s was not passed to build_rung_header. %s It is a required "
            "argument with no default: a header that omits it would claim the "
            "rung was checked for something nobody checked." % (name, why))
    return value


def _parse_asof(value):
    """An ISO 8601 instant WITH an offset. Naive timestamps are refused.

    A naive stamp's age depends on which zone the reader assumes, and this lane
    has already read one wrong -- `2026-11-15T04:17:23Z` glossed as a host clock
    running ahead when the host is UTC-06:00. So the offset is required rather
    than defaulted, and "no offset" is a refusal and not an assumption.
    """
    if not isinstance(value, str) or not value.strip():
        raise RunFault(
            "free_disk_asof must be an ISO 8601 instant WITH an offset (e.g. "
            "2026-11-15T15:24:00-06:00 or ...Z), got %r." % (value,))
    s = value.strip()
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        raise RunFault(
            "free_disk_asof %r is not an ISO 8601 instant. It is parsed, not "
            "stored as prose, because a timestamp nothing parses cannot be "
            "compared to anything." % (value,))
    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        raise RunFault(
            "free_disk_asof %r carries no UTC offset. A naive timestamp's age "
            "depends on the zone the reader assumes; this lane has already "
            "misread one. Pass the offset." % (value,))
    return dt


def _check_free_disk_asof(free_disk_asof, now_epoch=None, max_age_s=None,
                          over_limit_rule=None):
    """Ruling 14 item 4: the figure must be a FRESH read, and its age is recorded.

    Returns (iso, age_seconds). The age goes in the header whether it passes or
    not -- a freshness gate that records nothing leaves no way to see how close a
    passing run was to the edge.

    `max_age_s` and `over_limit_rule` exist for the `unattended-72h` validity,
    which judges the SAME instant against a different bound under a different
    ruling. They default to the asof gate's own limit and its own message, so
    every existing caller is unchanged: a shared gate that silently reworded
    its refusal would make the tests that assert the asof text pass for the
    unattended reason.
    """
    dt = _parse_asof(free_disk_asof)
    now = time.time() if now_epoch is None else now_epoch
    age = now - dt.timestamp()
    if age < -MAX_FREE_DISK_SKEW_S:
        raise RunFault(
            "free_disk_asof is %.0f s in the FUTURE (%s). That is a clock "
            "mismatch between the operator's reading and this host, not a fresh "
            "measurement, and an age computed across it is meaningless."
            % (-age, free_disk_asof))
    limit = MAX_FREE_DISK_AGE_S if max_age_s is None else max_age_s
    if age > limit:
        if over_limit_rule is None:
            raise RunFault(
                "free_disk_asof %s is %.0f s old, over the %d s freshness limit. "
                "Ruling 14 item 4, Chris 2026-11-15: the free-disk figure is a fresh "
                "operator read at rung start. The rung-1 canary ran on a figure ~7 "
                "hours old and that is what this refuses."
                % (free_disk_asof, age, MAX_FREE_DISK_AGE_S))
        raise RunFault(
            "free_disk_asof %s is %.0f s old, over the %d s limit this validity "
            "allows. %s" % (free_disk_asof, age, limit, over_limit_rule))
    return free_disk_asof.strip(), round(age, 1)


def tags_snapshot(endpoint, timeout=30, now=None):
    """GET /api/tags: the INSTALLED library. Fails loud, like ps_snapshot.

    /api/ps is what is resident in VRAM; /api/tags is what is on disk. The
    free-disk figure depends on the second and not the first, so the ruling's
    "same model list" is read from here.
    """
    url = endpoint.rstrip("/") + "/api/tags"
    try:
        body = _get_json(url, timeout=timeout)
    except Exception as e:
        raise RunFault(
            "cannot read %s (%s). The free-disk figure for this rung is valid "
            "only while the installed library is unchanged, so a library that "
            "cannot be read is a rung that does not start."
            % (url, e.__class__.__name__))
    if not isinstance(body, dict) or not isinstance(body.get("models"), list):
        raise ShapeChanged(
            "/api/tags at %s did not return {'models': [...]} (got keys %r)."
            % (endpoint, sorted(body.keys()) if isinstance(body, dict) else type(body)))
    models, total = [], 0
    for m in body["models"]:
        if not isinstance(m, dict):
            raise ShapeChanged("/api/tags returned a non-dict entry: %r" % (m,))
        name, digest = m.get("name"), m.get("digest")
        if not name or not digest:
            raise ShapeChanged(
                "/api/tags entry carries no name or no digest: keys=%r. The "
                "comparison is name -> digest; an entry missing either cannot "
                "be compared, and skipping it would shrink the very list the "
                "check is over." % (sorted(m.keys()),))
        size = m.get("size")
        total += size if isinstance(size, int) else 0
        models.append({"name": name, "digest": digest,
                       "digest16": digest[:TAGS_DIGEST_PREFIX],
                       "size": size, "modified_at": m.get("modified_at")})
    models.sort(key=lambda r: r["name"])
    return {"endpoint": endpoint.rstrip("/"),
            "read_at": now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "models": models, "model_count": len(models),
            "names": [r["name"] for r in models],
            "library_bytes": total,
            "library_gb": round(total / 1e9, 2)}


def load_tags_baseline(path):
    """The recorded library this rung's free-disk figure belongs to.

    A required FILE, not a constant in this module: the baseline is an
    operator record (gpu-servers.md), and a baseline the checking code also
    carries would agree with itself by construction.
    """
    if not path or not os.path.isfile(path):
        raise RunFault(
            "tags baseline %r does not exist. The rung's free-disk figure is "
            "valid only against a RECORDED library, so there is no default and "
            "no skip." % (path,))
    with io.open(path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list) or not models:
        raise RunFault(
            "tags baseline %s has no non-empty `models` list. An empty baseline "
            "would compare EQUAL to an empty library and pass a host with "
            "nothing installed." % (path,))
    rows = []
    for m in models:
        if not isinstance(m, dict) or not m.get("name") or not m.get("digest"):
            raise RunFault(
                "tags baseline entry %r needs both `name` and `digest`." % (m,))
        rows.append({"name": m["name"],
                     "digest16": m["digest"][:TAGS_DIGEST_PREFIX],
                     "size_gb": m.get("size_gb")})
    rows.sort(key=lambda r: r["name"])
    return {"path": path, "models": rows, "model_count": len(rows),
            "names": [r["name"] for r in rows],
            "recorded": payload.get("recorded"),
            "source": payload.get("source")}


def compare_tags(baseline, observed):
    """name -> digest prefix, both ways. Returns the DIFF, raises nothing."""
    b = dict((r["name"], r["digest16"]) for r in baseline["models"])
    o = dict((r["name"], r["digest16"]) for r in observed["models"])
    added = sorted(set(o) - set(b))
    removed = sorted(set(b) - set(o))
    changed = sorted((n, b[n], o[n]) for n in (set(b) & set(o)) if b[n] != o[n])
    return {"equal": not (added or removed or changed),
            "added": added, "removed": removed,
            "changed": [list(c) for c in changed],
            "baseline_count": len(b), "observed_count": len(o),
            "baseline_path": baseline.get("path"),
            "baseline_recorded": baseline.get("recorded"),
            "basis": ("name -> %d-char digest prefix; the baseline recorded "
                      "16 characters, so this is a weaker claim than a "
                      "full-digest match and is named as one"
                      % TAGS_DIGEST_PREFIX)}


def enforce_tags_invariant(diff):
    """Raise unless the installed library is the one the figure belongs to.

    Called BEFORE the canary: a library that has moved invalidates the disk
    figure, and refusing after the canary would mean the refusal had already
    cost a model call and another lane its resident model.
    """
    if not isinstance(diff, dict) or "equal" not in diff:
        raise RunFault(
            "enforce_tags_invariant needs a compare_tags() diff, got %r. A gate "
            "handed the wrong object would pass every time." % (type(diff),))
    if diff["equal"]:
        return diff
    raise RunFault(
        "THE INSTALLED LIBRARY HAS MOVED since the baseline (%s, %s). "
        "added=%r removed=%r changed=%r. Ruling of 2026-11-15 item 5: the "
        "free-disk figure is valid provided /api/tags shows the same model "
        "list at rung start. A pull or a delete is exactly what moves free "
        "disk on this host, so the figure no longer describes the disk this "
        "rung would start on. Get a fresh figure."
        % (diff.get("baseline_path"), diff.get("baseline_recorded"),
           diff["added"], diff["removed"], diff["changed"]))


def _check_validity_disk_floor(fd, validity, free_disk_basis):
    """The floor the VALIDITY names, which is not always the host's floor.

    MIN_FREE_DISK_GB is a property of the machine. A validity can name a higher
    floor as one of its own conditions, and then that number -- not the host's
    -- is what the run stands on. The two are checked separately and the
    refusal says WHICH population it is enforcing: a guard that reports the
    global floor while a ruling set a different one has measured a superset.
    """
    floor = VALIDITY_DISK_FLOOR_GB.get(validity)
    if floor is None:
        return fd
    if fd < floor:
        raise RunFault(
            "free disk is %.1f GB, under the %d GB floor that validity %r "
            "names (basis: %s). The %d GB HOST floor is satisfied -- this is a "
            "different and higher bar, from the ruling of 2026-11-25, "
            "unattended block item 1: the operator lines are valid provided "
            "free disk was above %d GB. An unattended run has nobody to notice "
            "a disk filling up, which is why its floor is not the host's."
            % (fd, floor, validity, free_disk_basis, MIN_FREE_DISK_GB, floor))
    return fd


def _check_validity(validity, arg_name="free_disk_validity"):
    # arg_name, because the device gate stands on the same validity and a
    # refusal that names the wrong argument sends the reader to the wrong line.
    if validity not in FREE_DISK_VALIDITIES:
        raise RunFault(
            "%s %r is not one of %r. The run says on what "
            "basis its disk figure is valid; it is not inferred from whether "
            "the timestamp happened to parse."
            % (arg_name, validity, FREE_DISK_VALIDITIES))
    return validity


def _check_asof_for_validity(free_disk_asof, validity, now_epoch=None):
    """The age gate, or the explicit statement that no instant is known."""
    _check_validity(validity)
    if validity == "tags-invariant":
        if (free_disk_asof or "").strip() != ASOF_UNKNOWN:
            raise RunFault(
                "validity is tags-invariant but free_disk_asof is %r, not the "
                "sentinel %r. This mode is for a figure whose read-instant is "
                "UNKNOWN. If you have an instant, pass --free-disk-validity "
                "asof and let the %d s age gate judge it: a known instant "
                "routed through this mode would be a way around that gate, "
                "which is the opposite of what the ruling licensed."
                % (free_disk_asof, ASOF_UNKNOWN, MAX_FREE_DISK_AGE_S))
        return ASOF_UNKNOWN, None
    if validity == "unattended-72h":
        if (free_disk_asof or "").strip() == ASOF_UNKNOWN:
            raise RunFault(
                "validity is unattended-72h but free_disk_asof is the "
                "unknown-instant sentinel %r. The unattended block extends "
                "lines that CARRY an instant: a figure with no instant has no "
                "72 hours to be inside, and its basis is the tags invariant, "
                "so it belongs in tags-invariant. This mode is not the place "
                "to park a figure whose age cannot be computed."
                % (ASOF_UNKNOWN,))
        return _check_free_disk_asof(
            free_disk_asof, now_epoch=now_epoch,
            max_age_s=UNATTENDED_MAX_AGE_S,
            over_limit_rule=(
                "Ruling of 2026-11-25, unattended block item 1: the operator "
                "lines stay valid for 72 hours under three conditions. Past 72 "
                "hours they are not extended and nothing renews them but a "
                "fresh operator read -- an advisor estimate was once wrong by "
                "53 GB."))
    return _check_free_disk_asof(free_disk_asof, now_epoch=now_epoch)


def precheck_free_disk(free_disk_gb, free_disk_basis, free_disk_asof,
                       validity=_UNSET, now_epoch=None):
    """Both free-disk refusals, callable BEFORE anything touches the server.

    STANDING LAW: a gate belongs at the earliest point its inputs exist. These
    three arguments exist when the command line is parsed, and until this
    function existed the only caller of the checks was build_rung_header --
    which a runner reaches after snapshotting /api/ps and firing its canary.
    A stale figure was therefore refused only after the rung had already
    disturbed another lane's resident model and spent a model call.

    build_rung_header still runs both checks. This is not a replacement for
    that call: the header is where the figure and its age are RECORDED, and a
    guard moved out of the recording path would leave the record ungated.
    """
    if validity is _UNSET:
        raise RunFault(
            "free_disk_validity is required and has no default. The asof gate "
            "and the tags invariant are different claims about the same "
            "number, and a run that does not say which one it stands on has "
            "made neither.")
    validity = _check_validity(validity)
    fd = _check_free_disk(free_disk_gb, free_disk_basis)
    _check_validity_disk_floor(fd, validity, free_disk_basis)
    iso, age = _check_asof_for_validity(free_disk_asof, validity,
                                        now_epoch=now_epoch)
    return {"free_disk_gb": fd, "free_disk_asof": iso,
            "free_disk_age_s": age, "free_disk_basis": free_disk_basis,
            "free_disk_validity": validity}

# ------------------------------------------------- the device witness
# Chris 2026-11-22 item 3: "refuse unless a device probe shows a physical
# GPU. Chris pastes the vulkaninfo line at the start of a session."
#
# The HTTP API has no device field -- /api/version returns a version,
# /api/tags disk sizes, /api/ps model memory. So the device has exactly the
# standing free disk has: it comes from the operator or not at all, it is a
# required argument that fails loud when absent, never a default and never
# an estimate.

# A POSITIVE device type is required, not merely the absence of a known bad
# name: a blocklist passes on the next rasterizer nobody has heard of.
#
# Matched against a SEPARATOR-NORMALISED copy of the witness, because
# vulkaninfo prints `deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU` with
# underscores while a human writes `discrete GPU` with a space. The first
# version of this gate accepted the human paraphrase and refused the actual
# probe output -- a gate on the summary of the evidence rather than on the
# evidence. Both spellings are born-tested below.
PHYSICAL_DEVICE_TOKENS = ("discrete gpu", "integrated gpu")


def _normalise_device_line(s):
    """Lowercase, and underscores/hyphens to spaces, so one token matches
    both `PHYSICAL_DEVICE_TYPE_DISCRETE_GPU` and `discrete GPU`."""
    return s.lower().replace("_", " ").replace("-", " ")

# ...and the known bad names are refused as well, because "llvmpipe" has
# appeared in a line that also said "GPU".
SOFTWARE_RASTERIZERS = ("llvmpipe", "lavapipe", "softpipe", "swiftshader",
                        "swrast")

# Tighter than MAX_FREE_DISK_AGE_S, and for a different reason. The vzdump
# of VM 206 runs every Saturday at 23:00 CST and claims the card; a witness
# read on the Friday would have passed on every one of the eight llvmpipe
# days. The witness bounds the START of the run and nothing more -- the
# per-request rate floor in systemone_client is what bounds the rest of it.
# POLICY, nothing computes it, moved on Chris's word.
MAX_DEVICE_WITNESS_AGE_S = 3600


def _parse_device_entries(witness):
    """[(name, type_string)] from a vulkaninfo-style blob, or [] for prose.

    Devices are delimited by a REPEATED key rather than by blank lines or
    indentation: `vulkaninfo --summary` piped through grep loses the blank
    lines, and the surviving order of deviceName/deviceType is not fixed --
    Chris's paste has Type before Name. Repetition is the one structural fact
    that survives both.
    """
    out = []
    cur = {}
    for raw in witness.splitlines():
        if "=" not in raw:
            continue
        key, _, val = raw.partition("=")
        key = key.strip().lower()
        if key not in ("devicename", "devicetype"):
            continue
        if key in cur:
            out.append(cur)
            cur = {}
        cur[key] = val.strip()
    if cur:
        out.append(cur)
    return [(d.get("devicename", ""), d.get("devicetype", "")) for d in out]

def precheck_device_witness(device_witness, device_basis, device_asof,
                            now_epoch=None, validity=_UNSET):
    """Refuse unless an operator-supplied probe shows a PHYSICAL GPU.

    Returns the witness, its age, and the device type it matched, all three
    for the record: a gate that records nothing leaves no way to see what it
    passed on.

    This gate cannot be derived from anything on the wire. That is the whole
    reason it exists -- see the llvmpipe note in systemone_client: /api/ps
    said "100.0% on GPU" for eight days while a CPU answered every request.
    """
    if not isinstance(device_witness, str) or not device_witness.strip():
        raise RunFault(
            "device_witness is required and has no default. Paste the "
            "vulkaninfo line: the HTTP API exposes no device field, so this "
            "comes from the operator or not at all.")
    if not isinstance(device_basis, str) or not device_basis.strip():
        raise RunFault(
            "device_basis must be a non-empty string -- who read the probe "
            "and on what host. An unattributed witness is a sentence, not "
            "evidence.")
    w = device_witness.strip()
    entries = _parse_device_entries(w)
    if not entries:
        # PROSE: one device described in words. There is nothing else the text
        # could be describing, so a rasterizer name in it is a refusal.
        entries = [(w, w)]
    physical = []
    rasterizers = []
    for name, typ in entries:
        nlow = _normalise_device_line(name)
        tlow = _normalise_device_line(typ)
        raster = [r for r in SOFTWARE_RASTERIZERS if r in nlow]
        hit = [t for t in PHYSICAL_DEVICE_TOKENS if t in tlow]
        if raster:
            # Named after a rasterizer. Recorded either way, because a device
            # that claims a GPU type under such a name is a fabrication and the
            # refusal message should be able to say so.
            rasterizers.append((name, typ, hit))
        elif hit:
            physical.append((name, typ, hit[0]))
    if not physical:
        liars = [(n, t) for n, t, h in rasterizers if h]
        if liars:
            raise RunFault(
                "device_witness claims a physical device type under a SOFTWARE "
                "RASTERIZER name: %r. No device in the probe is both typed as a "
                "GPU and named as hardware." % (liars[:2],))
        if rasterizers:
            raise RunFault(
                "device_witness enumerates ONLY software rasterizers (%s). This "
                "is what the eight-day window looked like from inside the "
                "container: the card was bound to vfio-pci on the host, so it "
                "was absent from the enumeration entirely and llvmpipe was all "
                "that remained -- at 1.21 tok/s, with /api/ps still reporting "
                "100%% on GPU."
                % ", ".join(repr(n) for n, _, _ in rasterizers[:3]))
        raise RunFault(
            "no device in device_witness is typed as a physical GPU. One "
            "deviceType must contain %r (vulkaninfo prints it as "
            "PHYSICAL_DEVICE_TYPE_DISCRETE_GPU). Parsed %d device(s): %r. A "
            "witness is refused for not SAYING the device, rather than passed "
            "for not saying anything wrong."
            % (list(PHYSICAL_DEVICE_TOKENS), len(entries), entries[:3]))
    # A rasterizer ALSO being enumerated is normal and carries no information:
    # Mesa's software fallback is listed whether or not the card is present. The
    # first version of this gate refused on its mere appearance, which would
    # have refused the real `vulkaninfo --summary` output and accepted only a
    # hand-trimmed line -- a gate on the operator's editing, not on the probe.
    hit = [physical[0][2]]
    # _parse_asof's messages are written for free_disk_asof. Re-raised with
    # the right field named: a bad device stamp reported as a disk problem
    # sends the operator to the wrong gate.
    try:
        dt = _parse_asof(device_asof)
    except RunFault as e:
        raise RunFault(str(e).replace("free_disk_asof", "device_asof"))
    now = time.time() if now_epoch is None else now_epoch
    age = now - dt.timestamp()
    if age < -MAX_FREE_DISK_SKEW_S:
        raise RunFault(
            "device_asof is %.0f s in the FUTURE (%s): a clock mismatch, not "
            "a fresh probe." % (-age, device_asof))
    # THE LIMIT IS NAMED BY THE VALIDITY, like the free-disk figure's. Both
    # figures come out of ONE operator paste, so a run that judged them under
    # different rules would hold two claims about one read.
    if validity is _UNSET:
        raise RunFault(
            "device_validity is required and has no default. The 1-hour gate "
            "and the unattended 72-hour extension are different claims about "
            "the same probe, and a run that does not say which one it stands "
            "on has made neither. precheck_free_disk has required this since "
            "the second validity existed; the device half of the same paste "
            "was left defaulted, which is how a header comes to record an "
            "unattended disk figure beside a device probe judged at 3600 s.")
    validity = _check_validity(validity, "device_validity")
    max_age = (UNATTENDED_MAX_AGE_S if validity == "unattended-72h"
               else MAX_DEVICE_WITNESS_AGE_S)
    if age > max_age:
        raise RunFault(
            "device_asof %s is %.0f s old, over the %d s limit for validity "
            "%r. The card can be claimed between a probe and a run: the "
            "vzdump of VM 206 took it at 2026-11-14 23:00:06 CST and a "
            "witness read earlier that day would have passed on every "
            "llvmpipe run that followed.%s"
            % (device_asof, age, max_age, validity,
               ("" if validity == "unattended-72h" else
                " The unattended block extends this to %d s, but only under "
                "its three conditions, and nothing renews an expired probe "
                "but a fresh operator read." % UNATTENDED_MAX_AGE_S)))
    rec = {"device_witness": w, "device_basis": device_basis,
            "device_asof": device_asof.strip(),
            "device_validity": validity, "device_max_age_s": max_age,
            "device_age_s": round(age, 1), "device_type": hit[0],
            # WHICH device passed, and how many were enumerated. A gate
            # that records only its verdict cannot be audited against the
            # probe it read.
            "device_name": physical[0][0],
            "device_count": len(entries),
            "device_rasterizers": [n for n, _, _ in rasterizers]}
    if validity == "unattended-72h":
        # Recorded, not assumed. A 70-hour-old probe is NOT evidence about the
        # device now, and this field says what is standing in for it.
        rec["device_staleness_licence"] = (
            "Accepted at %.0f s old under the unattended block (limit %d s). "
            "This probe is NOT evidence that the card is serving now: one "
            "read on 2026-11-14 would have passed every llvmpipe run that "
            "followed it. What carries that weight is the third condition of "
            "the 2026-11-25 ruling -- the per-request rate floor is active, "
            "so every request re-tests the device live and any cell under the "
            "floor stops everything. The paste is evidence that a physical "
            "GPU exists on the host; the floor answers which device served."
            % (age, max_age))
    return rec


def build_arm_plan(orders, item_count, null_draws, null_order_index):
    """Ruling 14 item 2: the cell plan, as a sum over NAMED arms.

    The old plan was `len(orders) * item_count` with no null in it at all, beside
    a lock that planned one extra draw per item. Both are withdrawn. The arms are
    MATCHED: the same number of draws each, so that "not all draws agree" means
    the same thing on both sides and the only difference between them is whether
    the order varied.

    `null_draws` is a required argument with no default, because an implicit
    number is exactly how the unmatched plan survived three documents.
    """
    k = len(orders)
    if not isinstance(null_draws, int) or isinstance(null_draws, bool) or null_draws <= 0:
        raise RunFault(
            "null_draws must be a positive int, got %r. It is the null arm's "
            "draws per item and it is not inferred." % (null_draws,))
    if null_draws != k:
        raise RunFault(
            "null_draws=%d against k=%d. Ruling 14 item 2 approved MATCHED arms: "
            "'not all draws agree' is monotone in the number of draws, so an "
            "unmatched null is a smaller sample of the same thing and not a "
            "floor -- it confirmed P1 by noise at 2.6x to 3.9x across every noise "
            "level. If the arms are to be unmatched again, that is a ruling and "
            "not a default." % (null_draws, k))
    if not isinstance(null_order_index, int) or isinstance(null_order_index, bool):
        raise RunFault("null_order_index must be an int, got %r" % (null_order_index,))
    if not (0 <= null_order_index < k):
        raise RunFault(
            "null_order_index %r is not in range(%d)." % (null_order_index, k))
    arms = [
        {"arm": "order",
         "order_indices": list(range(k)),
         "draws_per_item": k,
         "draws_per_item_per_order": 1,
         "cells": k * item_count,
         "what_varies": "the order. One draw at each of the k presentations."},
        {"arm": "null",
         "order_indices": [null_order_index],
         "draws_per_item": null_draws,
         "draws_per_item_per_order": null_draws,
         "cells": null_draws * item_count,
         "what_varies": ("nothing. %d draws at order %d, identical config, so the "
                         "disagreement it measures is the server's and not the "
                         "order's." % (null_draws, null_order_index))},
    ]
    total = sum(a["cells"] for a in arms)
    plan = {
        "arms": arms,
        "cells_planned": total,
        "matched": True,
        "basis": ("ruling 14 item 2, Chris 2026-11-15: option A, 944 cells per "
                  "rung at k=8 and 59 items; arms disjoint, because a null that "
                  "shares an arm with the effect it bounds biases toward silence"),
    }
    if total != sum(a["draws_per_item"] for a in arms) * item_count:
        raise RunFault("arm plan does not sum: %r" % (plan,))
    return plan


def _check_free_disk(free_disk_gb, free_disk_basis):
    if isinstance(free_disk_gb, bool) or not isinstance(free_disk_gb, (int, float)):
        raise RunFault(
            "free_disk_gb must be a number measured by the operator, got %r. "
            "gpu-servers.md: the Ollama API exposes no disk field, so this figure "
            "comes from the operator or not at all." % (free_disk_gb,))
    fd = float(free_disk_gb)
    if fd != fd:  # NaN compares false against every threshold, including the floor
        raise RunFault(
            "free_disk_gb is NaN. A NaN passes `< 10` as False, so this would be "
            "recorded as a satisfied floor that was never compared.")
    if fd < 0:
        raise RunFault("free_disk_gb is negative (%r)." % (free_disk_gb,))
    if not isinstance(free_disk_basis, str) or not free_disk_basis.strip():
        raise RunFault(
            "free_disk_basis must be a non-empty string naming WHO measured the "
            "figure and WHEN, got %r. A bare number with no as-of time reads as a "
            "live measurement, and this one never is." % (free_disk_basis,))
    if fd < MIN_FREE_DISK_GB:
        raise RunFault(
            "free disk is %.1f GB, under the %d GB floor (basis: %s). The rung is "
            "refused -- gpu-servers.md, Chris: a run started with under 10 GB free "
            "is refused." % (fd, MIN_FREE_DISK_GB, free_disk_basis))
    return fd


def _check_canary(canary):
    if not isinstance(canary, dict):
        raise RunFault("canary must be the record returned by "
                       "canary_thinking_off, got %r" % (type(canary),))
    if canary.get("canary") != "thinking_off":
        raise RunFault(
            "canary record is not a thinking-off canary (canary=%r). The header "
            "would otherwise record a passed gate for a gate that did not run."
            % (canary.get("canary"),))
    # canary_thinking_off already raises on both of these. They are re-checked
    # here because this is the record that goes in front of the advisor: a gate
    # that trusts its caller to have refused is not a gate.
    if canary.get("thinking_chars") != 0:
        raise RunFault(
            "canary record carries thinking_chars=%r. A thinking-off rung does "
            "not start on a canary that thought." % (canary.get("thinking_chars"),))
    if not isinstance(canary.get("answer_chars"), int) or canary["answer_chars"] <= 0:
        raise RunFault(
            "canary record carries answer_chars=%r. An empty answer is the "
            "measured shape of a closed answer channel on this model."
            % (canary.get("answer_chars"),))
    return canary


def _check_ps(ps, name):
    if not isinstance(ps, dict) or not isinstance(ps.get("models"), list):
        raise RunFault(
            "%s must be a ps_snapshot() record, got %r. An empty models list is "
            "fine -- that is 'nothing was resident', which is data. A missing "
            "list is 'nothing was read', which is not." % (name, ps))
    return ps


def _check_orders(orders):
    if not isinstance(orders, (list, tuple)) or not orders:
        raise RunFault(
            "orders must be a non-empty sequence of label orders, got %r. The "
            "rung's k is not inferred from anything." % (orders,))
    norm = [tuple(o) for o in orders]
    if len(set(norm)) != len(norm):
        raise RunFault(
            "orders contains a duplicate presentation: %d given, %d distinct. A "
            "repeated order is a second draw of one cell masquerading as the "
            "order axis." % (len(norm), len(set(norm))))
    for o in norm:
        build_rubric(o)  # raises RunFault on a non-permutation; not re-typed here
    return norm


def build_rung_header(rung=_UNSET, client=_UNSET, orders=_UNSET,
                      free_disk_gb=_UNSET, free_disk_basis=_UNSET,
                      free_disk_asof=_UNSET, ps_before=_UNSET, ps_after=_UNSET,
                      canary=_UNSET, item_list_sha256=_UNSET, item_count=_UNSET,
                      null_draws=_UNSET, free_disk_validity=_UNSET,
                      tags_at_start=_UNSET, tags_diff=_UNSET,
                      notes=None, _now=None):
    """Assemble the rung header. Makes NO network calls. Every input required.

    `ps_before` is the start-of-rung read; `ps_after` is read AFTER the canary,
    because the canary is what makes the model resident -- a context_length read
    before the first request would be a read of whatever the previous lane left
    behind.
    """
    rung = _require(rung, "rung", "It names which rung this header belongs to.")
    client = _require(client, "client", "The config hash comes off it.")
    orders = _check_orders(_require(
        orders, "orders", "The prompt sha is computed per order."))
    free_disk_basis = _require(
        free_disk_basis, "free_disk_basis",
        "A disk figure with no named measurer and no as-of time reads as live.")
    free_disk_gb = _check_free_disk(
        _require(free_disk_gb, "free_disk_gb",
                 "gpu-servers.md requires it from the operator, never estimated."),
        free_disk_basis)
    free_disk_validity = _check_validity(_require(
        free_disk_validity, "free_disk_validity",
        "Ruling of 2026-11-15 item 5: a header records WHICH basis its disk "
        "figure stands on, because the two are different claims."))
    _check_validity_disk_floor(free_disk_gb, free_disk_validity,
                               free_disk_basis)
    free_disk_asof, free_disk_age_s = _check_asof_for_validity(
        _require(free_disk_asof, "free_disk_asof",
                 "Ruling 14 item 4: the figure must be a FRESH read, and an age "
                 "cannot be computed from prose."),
        free_disk_validity, now_epoch=_now)
    tags_at_start = _require(
        tags_at_start, "tags_at_start",
        "Ruling of 2026-11-15 item 5: RECORD BOTH. A rung whose header cannot "
        "say what was installed cannot be judged later against the figure it "
        "ran on.")
    tags_diff = _require(
        tags_diff, "tags_diff",
        "The comparison against the baseline, not only the observed list: a "
        "record of what was installed, with nothing it was compared to, "
        "asserts nothing about the disk figure.")
    if not isinstance(tags_at_start, dict) or "models" not in tags_at_start:
        raise RunFault(
            "tags_at_start must be a tags_snapshot() record, got %r."
            % (type(tags_at_start),))
    if not isinstance(tags_diff, dict) or "equal" not in tags_diff:
        raise RunFault(
            "tags_diff must be a compare_tags() diff, got %r." % (type(tags_diff),))
    if free_disk_validity == "unattended-72h" and not tags_diff.get("equal"):
        raise RunFault(
            "validity is unattended-72h but the tags diff is NOT equal "
            "(added=%r removed=%r changed=%r). The 72 hours are conditional on "
            "/api/tags being unchanged at each start, so this header must not "
            "record a satisfied unattended validity over a moved library. "
            "enforce_tags_invariant refuses this before the canary; this is the "
            "RECORDING path, and a guard moved out of it would leave the record "
            "ungated."
            % (tags_diff.get("added"), tags_diff.get("removed"),
               tags_diff.get("changed")))
    ps_before = _check_ps(_require(
        ps_before, "ps_before", "/api/ps at the START of the rung, ruling 9 item 5."),
        "ps_before")
    ps_after = _check_ps(_require(
        ps_after, "ps_after", "The realized context_length is read off it."),
        "ps_after")
    canary = _check_canary(_require(
        canary, "canary", "Addendum 2 item 4: every rung fires its own canary."))
    item_list_sha256 = _require(
        item_list_sha256, "item_list_sha256",
        "It pins WHICH 59 items the rung ran over.")
    item_count = _require(item_count, "item_count",
                          "The cell count is checked against it, not inferred.")
    null_draws = _require(
        null_draws, "null_draws",
        "Ruling 14 item 2: the null arm's draws per item. An implicit number is "
        "how the unmatched plan survived three documents.")
    if not isinstance(item_count, int) or isinstance(item_count, bool) or item_count <= 0:
        raise RunFault("item_count must be a positive int, got %r" % (item_count,))

    # ---- the prompt sha, per order and per rung (addendum 2 item 5) ----
    per_order = []
    for i, o in enumerate(orders):
        per_order.append({"order_index": i, "order": list(o),
                          "prompt_sha256": _sha(build_rubric(o))})
    rung_prompt_sha = _sha("\n".join(sorted(p["prompt_sha256"] for p in per_order)))
    bal = positional_balance(orders)

    # ---- the realized context window ----
    entry = _resident_entry(ps_after, client.model)
    realized = entry.get("context_length") if entry else None
    requested = client.num_ctx
    blocking = []
    arm_plan = build_arm_plan(orders, item_count, null_draws, NULL_ARM_ORDER_INDEX)
    if not bal["balanced"]:
        blocking.append(
            "positional_imbalance: the %d orders do not put each label in each "
            "position the same number of times (%r). Order stability over an "
            "unbalanced set is measured across positions that favour some "
            "labels." % (len(orders), bal["counts"]))
    if entry is None:
        cl_basis = ("the model was NOT resident in the post-canary /api/ps read; "
                    "something evicted it between the canary and the read")
        blocking.append("context_length_absent: %s is not in %r"
                        % (client.model, ps_after.get("resident_names")))
    elif realized is None:
        cl_basis = ("resident, but /api/ps carried no context_length field for it "
                    "-- the field is absent on this build, not zero")
        blocking.append("context_length_absent: field missing for %s" % client.model)
    elif realized != requested:
        cl_basis = "read from /api/ps %s after the canary" % (
            entry.get("context_length_from"),)
        blocking.append(
            "context_length_mismatch: requested num_ctx=%r, realized=%r"
            % (requested, realized))
    else:
        cl_basis = "read from /api/ps %s after the canary" % (
            entry.get("context_length_from"),)

    # Ruling of 2026-11-15 item 5. The runner also raises on this BEFORE the
    # canary, which is where the model call is saved; this second net is in
    # the RECORD, so a header can never say a rung may start while its own
    # tags comparison says the library moved.
    if not tags_diff["equal"]:
        blocking.append(
            "tags_changed: added=%r removed=%r changed=%r"
            % (tags_diff["added"], tags_diff["removed"], tags_diff["changed"]))

    header = {
        "header": "rung",
        "rung": rung,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "endpoint_id": client.endpoint_id,
        "hostport": client.hostport,
        "model_requested": client.model,
        "think": client.think,
        "temperature": client.temperature,
        "num_ctx_requested": requested,
        "context_length_realized": realized,
        "context_length_matches": (realized == requested),
        "context_length_basis": cl_basis,
        "context_length_gated": True,
        "context_length_gate_note": (
            "HARD REFUSAL, ruling 14 item 3 (Chris, 2026-11-15). A mismatch or "
            "an absent field goes in `refusals`, and `enforce_rung_gate` raises on "
            "it: realized must equal requested or the rung does not start. It was "
            "recorded and not gated until 2026-11-14 because the field's semantics "
            "had never been read on this host; the rung-1 canary read them -- 4096 "
            "requested, 4096 realized, top-level, on a load this code made itself "
            "with options.num_ctx sent explicitly -- and the gate rests on that "
            "reading and on nothing else. One reading on one model is what licenses "
            "it, and that is stated rather than implied."),
        "free_disk_gb": free_disk_gb,
        "free_disk_basis": free_disk_basis,
        "free_disk_asof": free_disk_asof,
        "free_disk_age_s": free_disk_age_s,
        "free_disk_max_age_s": MAX_FREE_DISK_AGE_S,
        "free_disk_min_gb": MIN_FREE_DISK_GB,
        "free_disk_source": "operator-supplied; the Ollama API exposes no disk field",
        "free_disk_validity": free_disk_validity,
        "free_disk_validity_note": (
            "asof: an instant is known and the %d s age gate judged it. "
            "tags-invariant: no instant is known, and the figure stands on "
            "/api/tags being unchanged from the recorded baseline at rung "
            "start -- ruling of 2026-11-15 item 5, Chris."
            % MAX_FREE_DISK_AGE_S),
        "tags_at_start": tags_at_start,
        "tags_diff": tags_diff,
        "tags_baseline_path": tags_diff.get("baseline_path"),
        "ps_at_start": ps_before,
        "ps_after_canary": ps_after,
        "canary": canary,
        "orders": [list(o) for o in orders],
        "k": len(orders),
        "prompt_sha256_per_order": per_order,
        "prompt_sha256_rung": rung_prompt_sha,
        "positional_balance": bal,
        "item_list_sha256": item_list_sha256,
        "item_count": item_count,
        "library_gb": tags_at_start.get("library_gb"),
        "arm_plan": arm_plan,
        "cells_planned": arm_plan["cells_planned"],
        "null_arm_order_index": NULL_ARM_ORDER_INDEX,
        "blocking": blocking,
        "refusals": [b for b in blocking
                     if b.split(":", 1)[0] in REFUSAL_CLASSES],
        "rung_may_start": not blocking,
        "notes": notes or [],
    }
    header["config"] = client.config_hash(extra={
        "rung": rung,
        "k": len(orders),
        "prompt_sha256_rung": rung_prompt_sha,
        "item_list_sha256": item_list_sha256,
        "free_disk_gb": free_disk_gb,
        "free_disk_basis": free_disk_basis,
        "free_disk_asof": free_disk_asof,
        "free_disk_validity": free_disk_validity,
        # The observed library, by name and digest prefix, is IN the hash: a
        # rung that ran against a moved library must not hash identically to
        # one that ran against the baseline.
        "tags_at_start": json.dumps(
            [[r["name"], r["digest16"]] for r in tags_at_start["models"]],
            sort_keys=True),
        # Ruling 14 item 2: the arm plan is IN the hash. Without it a rung run
        # with the null arm and one run without it hash identically -- the same
        # defect `think` and `seed` were each already fixed for: a hash that does
        # not move across a change in what is sent records nothing.
        "arm_plan": json.dumps(arm_plan["arms"], sort_keys=True),
        "cells_planned": arm_plan["cells_planned"],
    })
    return header


def enforce_rung_gate(header):
    """Ruling 14 item 3: raise on a hard refusal. Call this AFTER writing.

    Order matters and it is the whole design. The header is written first so that
    a refused rung still leaves the record of what it refused and why; what a
    refused rung must not leave behind is RESULTS, and it leaves none, because
    this raises before the first cell.

    A gate nobody calls is a flag with no consumer, which on this project is its
    own named defect -- so this is called by the canary entry point and by the
    runner, and the born-tests assert the refusal, not merely that the field was
    populated.
    """
    if not isinstance(header, dict) or "refusals" not in header:
        raise RunFault(
            "enforce_rung_gate needs a header built by build_rung_header (no "
            "`refusals` key in %r). A gate handed the wrong object would pass "
            "every time." % (type(header),))
    bad = header["refusals"]
    if bad:
        raise RunFault(
            "RUNG REFUSED, %d hard refusal(s): %s\n"
            "Ruling 14 item 3, Chris 2026-11-15: the realized context_length must "
            "equal the requested num_ctx or the rung does not start. The header "
            "has been written; no cell has run."
            % (len(bad), " | ".join(bad)))
    return header


def write_header(header, path):
    """One JSON object per file. The header is written BEFORE any cell runs, so
    that an aborted rung still leaves the record of what it was about to do."""
    io.open(path, "w", encoding="utf-8").write(
        json.dumps(header, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    return path


# ---------------------------------------------------------------------------
# Self-test. No network calls: `_get_json` is replaced in THIS module's globals,
# and the happy path runs against a fake client, so nothing reaches an endpoint.
#
# The assertion COUNT is asserted at the end. In a hand-rolled suite an exception
# ends the run silently, and a partial run that printed no failure looks exactly
# like a pass (this project has lost 40 assertions that way, twice).
# ---------------------------------------------------------------------------
# 46 before ruling 14 (Chris, 2026-11-15); +39 for items 2, 3 and 4; +27 for
# the tags invariant (ruling of 2026-11-15 overnight, item 5), of which 4
# came from the mutation run reporting load_tags_baseline's guards unnamed.
# The
# constant is bumped DELIBERATELY, in the same commit as the checks it counts:
# a count that is recomputed from the suite could not catch the thing it
# exists for (an exception ending the run early and reading as a pass).
EXPECTED_CHECKS = 160


class _FakeClient(object):
    def __init__(self, model="gemma4:e4b", num_ctx=4096):
        self.endpoint = "http://192.168.1.198:11434"
        self.hostport = "192.168.1.198:11434"
        self.endpoint_id = "B3"
        self.model = model
        self.num_ctx = num_ctx
        self.think = False
        self.temperature = 0.0
        self.calls = []

    def config_hash(self, extra=None):
        self.calls.append(extra)
        d = {"endpoint_id": self.endpoint_id, "model_requested": self.model,
             "num_ctx": self.num_ctx}
        d.update(extra or {})
        d["config_sha256"] = _sha(json.dumps(d, sort_keys=True))
        return d


def _ok_canary():
    return {"canary": "thinking_off", "sentence": "s", "http": 200,
            "outcome": "LABEL", "label": "locator", "answer_chars": 8,
            "thinking_chars": 0, "eval_count": 4, "elapsed_s": 1.0,
            "done_reason": "stop", "basis": "explicit"}


def _ps(names, context_length=4096, field="name"):
    models = []
    for n in names:
        models.append({"name": n if field == "name" else None,
                       "model": n if field == "model" else None,
                       "size": 1, "size_vram": 1, "digest": "d",
                       "expires_at": "x", "context_length": context_length,
                       "context_length_from": "top-level"})
    return {"endpoint": "http://192.168.1.198:11434", "read_at": "t",
            "models": models, "resident_count": len(models),
            "resident_names": [m.get("name") for m in models]}


def _tags(pairs=None, now="t"):
    """A tags_snapshot()-shaped record. Default = the gpu-servers.md baseline."""
    pairs = _BASELINE_PAIRS if pairs is None else pairs
    models = [{"name": n, "digest": d + "0" * 48, "digest16": d,
               "size": 1000000000, "modified_at": "2026-11-14T00:00:00"}
              for n, d in pairs]
    models.sort(key=lambda r: r["name"])
    return {"endpoint": "http://192.168.1.198:11434", "read_at": now,
            "models": models, "model_count": len(models),
            "names": [r["name"] for r in models],
            "library_bytes": 1000000000 * len(models),
            "library_gb": round(len(models), 2)}


_BASELINE_PAIRS = [("clef-flash:9b", "73e026ff389b2846"),
                   ("gemma4:31b", "17ba34c06c801ba2"),
                   ("gemma4:e4b", "dc35e8d9c6061baa"),
                   ("nimble:9b", "6aa3fde96874d5d9"),
                   ("qwen3.8:27b", "aaee06c39dcf2437"),
                   ("tev1:4b", "7954dce22bc6c29c")]


def _base(pairs=None):
    """A load_tags_baseline()-shaped record, without touching the disk."""
    pairs = _BASELINE_PAIRS if pairs is None else pairs
    rows = sorted(({"name": n, "digest16": d, "size_gb": 1.0}
                   for n, d in pairs), key=lambda r: r["name"])
    return {"path": "<fixture>", "models": rows, "model_count": len(rows),
            "names": [r["name"] for r in rows],
            "recorded": "2026-11-14", "source": "gpu-servers.md B3 library"}


def _fresh_asof(age_s=60):
    """An ISO instant `age_s` seconds ago, with an explicit UTC offset."""
    return (datetime.datetime.fromtimestamp(
        time.time() - age_s, datetime.timezone.utc).isoformat())


def _kw(**over):
    base = dict(rung="rung1-e4b-thinkoff", client=_FakeClient(),
                orders=RUNG_ORDERS, free_disk_gb=67,
                free_disk_basis="Chris, 2026-11-14 ~15:24 (74/148 GB used, 53%)",
                # The DEFAULT start-of-rung residency is another lane's model,
                # not an empty list. B3 is shared, so that is the ordinary case --
                # and a default of [] would make every check in this suite depend
                # on empty-is-accepted, so the one check that NAMES that behaviour
                # could not be the first to fail when it is broken.
                ps_before=_ps(["someone-elses:70b"]),
                ps_after=_ps(["gemma4:e4b"]),
                canary=_ok_canary(), item_list_sha256="f5b91eac61fe4bda",
                item_count=59,
                # The default must be FRESH, and it must be fresh in a way that
                # does not rot: a literal timestamp here would pass today and
                # refuse tomorrow, turning the whole suite red for a reason that
                # has nothing to do with the code. Computed, and the staleness and
                # future cases are passed explicitly by the checks that NAME them,
                # so no check depends on the fixture being the special case.
                free_disk_asof=_fresh_asof(),
                # The ordinary case is a library that MATCHES its baseline,
                # and an asof figure. The checks that name the tags refusal
                # and the sentinel mode pass theirs explicitly.
                free_disk_validity="asof",
                tags_at_start=_tags(),
                tags_diff=compare_tags(_base(), _tags()))
    base.update(over)
    # null_draws DEFAULTS TO MATCHED, derived from whatever `orders` the caller
    # ended up with -- so a check that varies k (the balance and subset checks
    # do) does not trip the matched-arms refusal for a reason it is not about.
    # The checks that NAME that refusal pass null_draws explicitly, which is the
    # rule this suite has already learned twice: the fixture is the ordinary
    # case, never the special case a check names.
    #  may be a sentinel here (the check that names the unset-orders
    # refusal passes one). A len() on it would raise TypeError from inside the
    # FIXTURE, and an exception in a test helper ends the run instead of
    # failing a check -- this suite has lost 40 assertions that way before.
    _o = base["orders"]
    base.setdefault("null_draws",
                    len(_o) if isinstance(_o, (list, tuple)) else len(RUNG_ORDERS))
    return base


def _iso_epoch(s):
    """An ISO instant -> epoch seconds, for pinning `_now` in a check."""
    return datetime.datetime.fromisoformat(
        s.replace("Z", "+00:00")).timestamp()


def _raises(name, names, fn, msg):
    """A callable must raise RunFault AND say why.

    Separate from `_refuses`, which builds a header. These check a function that
    is handed an already-built header, and the message is required because a
    refusal for the wrong reason is how a gate passes for free.
    """
    try:
        fn()
    except RunFault as e:
        if msg not in str(e):
            raise AssertionError(
                "%s: raised, but the message does not contain %r: %s"
                % (name, msg, e))
        names.append(name)
        return
    raise AssertionError("%s: did NOT raise" % name)


def _refuses(name, names, exc=RunFault, msg=None, **over):
    """Refuse, AND refuse for the reason the check names.

    `msg` is not decoration. An `_UNSET` sentinel that got past `_require` would
    reach the type check below it and be refused as "not a number" -- so a check
    that only asserts "something raised" would pass with the required-argument
    mechanism deleted. The unset cases therefore require the message to say the
    argument was not passed.
    """
    try:
        build_rung_header(**_kw(**over))
    except exc as e:
        if msg is not None and msg not in str(e):
            raise AssertionError(
                "%s: refused, but for the wrong reason -- %r is not in %r"
                % (name, msg, str(e)))
        names.append(name)
        return
    raise AssertionError("%s: no refusal" % name)


def selftest():
    names = []
    orders8 = list(RUNG_ORDERS)

    # ---- positional balance (lock section 3), asserted not claimed ----
    bal8 = positional_balance(RUNG_ORDERS)
    assert bal8["balanced"] and bal8["per_position"] == 2 and bal8["k"] == 8, bal8
    names.append("RUNG_ORDERS puts each label in each position exactly TWICE")
    bal4 = positional_balance(RUNG_ORDERS[:4])
    assert bal4["balanced"] and bal4["per_position"] == 1, bal4
    names.append("the first square alone is balanced too, which is what k=4 compares on")
    unbal = [RUNG_ORDERS[0], RUNG_ORDERS[1]]
    assert positional_balance(unbal)["balanced"] is False
    h = build_rung_header(**_kw(orders=unbal))
    assert h["rung_may_start"] is False and any(
        "positional_imbalance" in b for b in h["blocking"]), h["blocking"]
    names.append("an UNBALANCED order set is named in blocking and stops the rung")
    assert h["positional_balance"]["counts"]["attribution"] == [1, 0, 0, 1]
    names.append("the balance TABLE is in the header, not a boolean to be trusted")

    # ---- free disk: the required argument, in every direction ----
    _refuses("free_disk unset refuses", names, msg="was not passed", free_disk_gb=_UNSET)
    _refuses("free_disk bool refuses", names, free_disk_gb=True)
    _refuses("free_disk string refuses", names, free_disk_gb="67 GB")
    _refuses("free_disk NaN refuses", names, free_disk_gb=float("nan"))
    _refuses("free_disk negative refuses", names, free_disk_gb=-1)
    _refuses("free_disk under the 10 GB floor refuses", names, free_disk_gb=9.9)
    _refuses("free_disk_basis unset refuses", names, msg="was not passed", free_disk_basis=_UNSET)
    _refuses("free_disk_basis blank refuses", names, free_disk_basis="   ")
    h = build_rung_header(**_kw(free_disk_gb=10))
    assert h["free_disk_gb"] == 10.0 and h["free_disk_min_gb"] == 10, "floor is inclusive"
    names.append("free_disk exactly at the floor is accepted (the gate is <, not <=)")

    # ---- /api/ps: read-but-empty vs never-read ----
    _refuses("ps_before unset refuses", names, msg="was not passed", ps_before=_UNSET)
    _refuses("ps_after unset refuses", names, msg="was not passed", ps_after=_UNSET)
    _refuses("ps_before without a models list refuses", names,
             ps_before={"resident_count": 0})
    h = build_rung_header(**_kw(ps_before=_ps([])))
    assert h["ps_at_start"]["resident_count"] == 0 and h["rung_may_start"] is True, h["blocking"]
    names.append("an EMPTY ps models list is accepted and recorded as resident_count 0")

    # ---- the canary record ----
    _refuses("canary unset refuses", names, msg="was not passed", canary=_UNSET)
    c = _ok_canary(); c["thinking_chars"] = 12
    _refuses("canary with thinking refuses", names, canary=c)
    c = _ok_canary(); c["answer_chars"] = 0
    _refuses("canary with an empty answer refuses", names, canary=c)
    c = _ok_canary(); c["canary"] = "something_else"
    _refuses("a non-thinking-off canary record refuses", names, canary=c)

    # ---- orders ----
    _refuses("orders unset refuses", names, msg="was not passed", orders=_UNSET)
    _refuses("orders empty refuses", names, orders=[])
    _refuses("a non-permutation order refuses", names,
             orders=[("attribution", "locator", "own_voice", "own_voice")])
    _refuses("a duplicated order refuses", names, orders=[LABELS, LABELS])

    # ---- the item list ----
    _refuses("item_list_sha256 unset refuses", names, msg="was not passed", item_list_sha256=_UNSET)
    _refuses("item_count unset refuses", names, msg="was not passed", item_count=_UNSET)
    _refuses("item_count zero refuses", names, item_count=0)


    # ---- ruling 14 item 4: the free-disk figure must be FRESH ----
    _refuses("free_disk_asof unset refuses", names, msg="was not passed",
             free_disk_asof=_UNSET)
    _refuses("free_disk_asof blank refuses", names, free_disk_asof="   ")
    _refuses("free_disk_asof non-ISO refuses", names,
             free_disk_asof="yesterday afternoon", msg="not an ISO 8601")
    _refuses("free_disk_asof WITHOUT an offset refuses", names,
             free_disk_asof="2026-11-15T15:24:00", msg="no UTC offset")
    _refuses("free_disk_asof over the age limit refuses", names,
             free_disk_asof=_fresh_asof(MAX_FREE_DISK_AGE_S + 60),
             msg="over the %d s freshness limit" % MAX_FREE_DISK_AGE_S)
    _refuses("free_disk_asof ~7 h old -- the canary's own figure -- refuses", names,
             free_disk_asof=_fresh_asof(7 * 3600), msg="freshness limit")
    _refuses("free_disk_asof in the FUTURE beyond the skew refuses", names,
             free_disk_asof=_fresh_asof(-(MAX_FREE_DISK_SKEW_S + 60)),
             msg="in the FUTURE")
    hf = build_rung_header(**_kw(free_disk_asof=_fresh_asof(90)))
    assert 80 <= hf["free_disk_age_s"] <= 100, hf["free_disk_age_s"]
    names.append("a fresh figure is accepted and its AGE is recorded, not just its pass")
    assert hf["free_disk_max_age_s"] == MAX_FREE_DISK_AGE_S
    names.append("the freshness limit the run was judged against is in the header")
    hz = build_rung_header(**_kw(free_disk_asof=_fresh_asof(-30)))
    assert hz["free_disk_age_s"] < 0
    names.append("a small negative skew is accepted and recorded as negative, not clamped")
    hl = build_rung_header(**_kw(free_disk_asof="2026-11-15T15:24:00-06:00",
                                 _now=_iso_epoch("2026-11-15T15:30:00-06:00")))
    assert hl["free_disk_age_s"] == 360.0, hl["free_disk_age_s"]
    names.append("the age is computed across the OFFSET, not off the naive digits")
    assert build_rung_header(**_kw(
        free_disk_asof="2026-11-15T21:24:00Z",
        _now=_iso_epoch("2026-11-15T15:30:00-06:00")))["free_disk_age_s"] == 360.0
    names.append("a Z stamp and the same instant with an offset give the same age")

    # ---- ruling 14 item 2: the arm plan ----
    _refuses("null_draws unset refuses", names, msg="was not passed", null_draws=_UNSET)
    _refuses("null_draws zero refuses", names, null_draws=0)
    _refuses("null_draws bool refuses", names, null_draws=True)
    _refuses("the LOCK's unmatched null (1 draw) is REFUSED", names,
             null_draws=1, msg="approved MATCHED arms")
    _refuses("an over-matched null (k+1) is refused too, not just an under-matched one",
             names, null_draws=len(RUNG_ORDERS) + 1, msg="MATCHED arms")
    ha = build_rung_header(**_kw())
    assert ha["cells_planned"] == 944, ha["cells_planned"]
    names.append("cells_planned is 944 -- ruling 14 item 2, NOT 472 and NOT 531")
    assert ha["cells_planned"] == sum(a["cells"] for a in ha["arm_plan"]["arms"])
    names.append("cells_planned is the SUM OVER ARMS, not k * item_count")
    assert [a["arm"] for a in ha["arm_plan"]["arms"]] == ["order", "null"]
    names.append("both arms are NAMED in the plan, so a plan with no null cannot "
                 "present itself as a complete plan")
    nullarm = [a for a in ha["arm_plan"]["arms"] if a["arm"] == "null"][0]
    orderarm = [a for a in ha["arm_plan"]["arms"] if a["arm"] == "order"][0]
    assert nullarm["draws_per_item"] == orderarm["draws_per_item"] == 8
    names.append("the arms are MATCHED at 8 draws per item each")
    assert nullarm["order_indices"] == [NULL_ARM_ORDER_INDEX] == [0]
    names.append("the null arm sits at the PRE-REGISTERED order 0, from a constant")
    assert ha["null_arm_order_index"] == 0
    names.append("the null arm's order index is in the header, not only in the plan")
    h4a = build_rung_header(**_kw(orders=orders8[:4], null_draws=4))
    assert h4a["cells_planned"] == 4 * 59 + 4 * 59 == 472
    names.append("k=4 gives a matched 472, so the ceiling rung's plan is matched too")
    assert h4a["config"]["config_sha256"] != ha["config"]["config_sha256"]
    names.append("a different arm plan MOVES config_sha256")
    assert json.dumps(ha["arm_plan"]["arms"], sort_keys=True) == ha["config"]["arm_plan"]
    names.append("the arm plan is INSIDE the config hash, not only beside it")

    # ---- ruling 14 item 3: context_length is a hard refusal ----
    assert ha["context_length_gated"] is True
    names.append("context_length_gated is True -- the field says the gate is live")
    assert ha["refusals"] == [] and ha["rung_may_start"] is True
    names.append("a matching window produces NO refusal and the rung may start")
    assert enforce_rung_gate(ha) is ha
    names.append("enforce_rung_gate PASSES a clean header through unchanged")
    hm = build_rung_header(**_kw(ps_after=_ps(["gemma4:e4b"], context_length=2048)))
    assert len(hm["refusals"]) == 1 and hm["refusals"][0].startswith(
        "context_length_mismatch"), hm["refusals"]
    names.append("a realized window that differs from the requested one is a REFUSAL")
    _raises("enforce_rung_gate RAISES on a context_length mismatch", names,
            lambda: enforce_rung_gate(hm), "RUNG REFUSED")
    _raises("the refusal names the ruling that licensed it", names,
            lambda: enforce_rung_gate(hm), "Ruling 14 item 3")
    hx = build_rung_header(**_kw(ps_after=_ps(["someone-elses:70b"])))
    assert any(r.startswith("context_length_absent") for r in hx["refusals"])
    names.append("the model NOT being resident after the canary is a refusal too")
    _raises("enforce_rung_gate RAISES when the model was not resident", names,
            lambda: enforce_rung_gate(hx), "RUNG REFUSED")
    hn = build_rung_header(**_kw(ps_after=_ps(["gemma4:e4b"], context_length=None)))
    assert any(r.startswith("context_length_absent") for r in hn["refusals"])
    names.append("an ABSENT context_length field is a refusal, distinct from a mismatch")
    hb = build_rung_header(**_kw(orders=orders8[:3], null_draws=3))
    assert hb["blocking"] and hb["refusals"] == [], (hb["blocking"], hb["refusals"])
    names.append("positional imbalance BLOCKS but does not REFUSE -- ruling 14 "
                 "named context_length and a guard is not widened past its ruling")
    assert enforce_rung_gate(hb) is hb
    names.append("so enforce_rung_gate lets an imbalanced set through to the advisor")
    _raises("enforce_rung_gate refuses an object that is not a header", names,
            lambda: enforce_rung_gate({"blocking": []}), "no `refusals` key")

    # ---- the prompt sha, per order and per rung ----
    h8 = build_rung_header(**_kw(orders=orders8))
    shas = [p["prompt_sha256"] for p in h8["prompt_sha256_per_order"]]
    assert len(shas) == 8 and len(set(shas)) == 8, shas
    names.append("eight orders give eight DISTINCT per-order prompt shas")
    assert h8["k"] == 8
    names.append("k comes from the arguments, not a constant")
    # This check used to read "cells_planned == 8 * 59". Ruling 14 item 2
    # (Chris, 2026-11-15) withdrew that plan: cells_planned is a SUM OVER
    # NAMED ARMS, so the assertion has to be the decomposition. An assertion
    # over the total alone would pass for a plan with no null arm in it.
    assert h8["cells_planned"] == sum(a["cells"] for a in h8["arm_plan"]["arms"])
    assert sorted(a["arm"] for a in h8["arm_plan"]["arms"]) == ["null", "order"]
    assert h8["cells_planned"] == 8 * 59 + 8 * 59
    names.append("cells_planned is the arm DECOMPOSITION at k=8, not k * item_count")
    h8r = build_rung_header(**_kw(orders=list(reversed(orders8))))
    assert h8r["prompt_sha256_rung"] == h8["prompt_sha256_rung"]
    names.append("the rung sha is over the SORTED set, so argument order cannot move it")
    h4 = build_rung_header(**_kw(orders=orders8[:4]))
    assert h4["prompt_sha256_rung"] != h8["prompt_sha256_rung"]
    names.append("a different order SUBSET moves the rung sha")
    assert h8["config"]["prompt_sha256_rung"] == h8["prompt_sha256_rung"]
    names.append("the rung prompt sha is inside the config hash, not only beside it")
    assert h8["config"]["config_sha256"] != h4["config"]["config_sha256"]
    names.append("config_sha256 MOVES when the prompt set changes")

    # ---- the realized context window: all four branches ----
    h = build_rung_header(**_kw(ps_after=_ps(["gemma4:e4b"], context_length=4096)))
    assert h["context_length_realized"] == 4096 and h["context_length_matches"] is True
    assert h["blocking"] == [] and h["rung_may_start"] is True
    names.append("a matching context_length leaves blocking empty and the rung startable")
    h = build_rung_header(**_kw(ps_after=_ps(["gemma4:e4b"], context_length=262144)))
    assert h["context_length_matches"] is False and h["rung_may_start"] is False
    assert any("mismatch" in b for b in h["blocking"]), h["blocking"]
    names.append("a mismatched context_length is NAMED in blocking and stops the rung")
    h = build_rung_header(**_kw(ps_after=_ps(["other:9b"])))
    assert h["context_length_realized"] is None and h["rung_may_start"] is False
    assert any("absent" in b for b in h["blocking"]), h["blocking"]
    names.append("the model missing from the post-canary ps read stops the rung")
    h = build_rung_header(**_kw(ps_after=_ps(["gemma4:e4b"], context_length=None)))
    assert h["context_length_realized"] is None and h["rung_may_start"] is False
    names.append("resident but with no context_length field stops the rung too")
    h = build_rung_header(**_kw(ps_after=_ps(["gemma4:e4b:latest"])))
    assert h["context_length_realized"] == 4096
    names.append("the ':latest' form of the requested tag matches")
    h = build_rung_header(**_kw(ps_after=_ps(["gemma4:e4b-q4"])))
    assert h["context_length_realized"] is None
    names.append("a PREFIX of the requested tag does NOT match (no loose matching)")
    # This check USED to assert the opposite: gated is False, the note says
    # RECORDED, NOT GATED. Ruling 14 item 3 (Chris, 2026-11-15) made the
    # context_length check a HARD REFUSAL, so a check pinned to the old
    # behaviour fails the day the behaviour is fixed -- which is what it just
    # did. It is rewritten to the new contract rather than deleted, so the
    # words in the header are still asserted to match what the code does.
    assert h["context_length_gated"] is True
    assert "HARD REFUSAL" in h["context_length_gate_note"]
    assert "ruling 14 item 3" in h["context_length_gate_note"].lower()
    names.append("the header says IN WORDS that the context check is a hard "
                 "refusal, and names the ruling that licensed it")

    # ---- the builder makes no network calls ----
    # Patched through globals(), NOT through `import rung_header as _self`. Run as
    # __main__ this file is a DIFFERENT module object from the importable
    # `rung_header`, so patching the import left the running code on the real
    # getter -- and the first version of this suite made one live GET to B3's
    # /api/ps while claiming to make none. Reported, not hidden: it is the same
    # defect version() carried, found the same way.
    _g = globals()
    real = _g["_get_json"]

    def _boom(*a, **k):
        raise AssertionError("build_rung_header made a network call")

    def _boom_rt(*a, **k):
        raise IOError("unreachable")
    _g["_get_json"] = _boom
    try:
        build_rung_header(**_kw())
        names.append("build_rung_header makes NO network calls (_get_json patched to raise)")
        # ---- ps_snapshot: fails loud, and its shape check ----
        try:
            ps_snapshot("http://192.168.1.198:11434")
            raise AssertionError("ps_snapshot did not fail loud")
        except RunFault:
            names.append("ps_snapshot FAILS LOUD on an unreadable endpoint (no 'unknown')")
        _g["_get_json"] = lambda *a, **k: {"running": []}
        try:
            ps_snapshot("http://192.168.1.198:11434")
            raise AssertionError("ps_snapshot accepted a changed shape")
        except ShapeChanged:
            names.append("ps_snapshot refuses a body with no 'models' list")
        _g["_get_json"] = lambda *a, **k: {"models": []}
        snap = ps_snapshot("http://192.168.1.198:11434", now="T")
        assert snap["resident_count"] == 0 and snap["models"] == [] and snap["read_at"] == "T"
        names.append("ps_snapshot returns an empty residency as data, not as a failure")
        _g["_get_json"] = lambda *a, **k: {"models": [
            {"name": "gemma4:e4b", "size": 1, "size_vram": 1,
             "details": {"context_length": 8192}}]}
        snap = ps_snapshot("http://192.168.1.198:11434")
        assert snap["models"][0]["context_length"] == 8192
        assert snap["models"][0]["context_length_from"] == "details"
        names.append("ps_snapshot reads a NESTED context_length and records which place answered")
        # ---- tags_snapshot: the library read, same fail-loud discipline ----
        _g["_get_json"] = _boom_rt
        try:
            tags_snapshot("http://192.168.1.198:11434")
            raise AssertionError("tags_snapshot did not fail loud")
        except RunFault:
            names.append("tags_snapshot FAILS LOUD on an unreadable endpoint -- an "
                         "unreadable library is a rung that does not start")
        _g["_get_json"] = lambda *a, **k: {"tags": []}
        try:
            tags_snapshot("http://192.168.1.198:11434")
            raise AssertionError("tags_snapshot accepted a changed shape")
        except ShapeChanged:
            names.append("tags_snapshot refuses a body with no 'models' list")
        _g["_get_json"] = lambda *a, **k: {"models": [{"name": "a:1", "size": 2}]}
        try:
            tags_snapshot("http://192.168.1.198:11434")
            raise AssertionError("tags_snapshot accepted an entry with no digest")
        except ShapeChanged:
            names.append("tags_snapshot refuses an entry with NO DIGEST rather than "
                         "skipping it -- a skip would shrink the compared list")
        _g["_get_json"] = lambda *a, **k: {"models": [
            {"name": "b:2", "digest": "b" * 64, "size": 2000000000},
            {"name": "a:1", "digest": "a" * 64, "size": 1000000000}]}
        snap = tags_snapshot("http://192.168.1.198:11434", now="T")
        assert snap["names"] == ["a:1", "b:2"], snap["names"]
        names.append("tags_snapshot SORTS by name, so the record does not depend "
                     "on the order the server happened to list them in")
        assert snap["library_bytes"] == 3000000000 and snap["library_gb"] == 3.0
        assert snap["models"][0]["digest16"] == "a" * 16
        names.append("tags_snapshot records the FULL digest and the prefix, and "
                     "sums the library -- 69.4 GB of B3's 74 GB used is models")
    finally:
        _g["_get_json"] = real

    # ---- precheck_free_disk: the same two refusals, before the network ----
    pre = precheck_free_disk(67.0, "Chris, measured now", _fresh_asof(30),
                             validity="asof")
    assert pre["free_disk_gb"] == 67.0 and pre["free_disk_age_s"] <= 31
    names.append("precheck_free_disk accepts a fresh figure and returns its AGE")
    _raises("precheck refuses a figure under the 10 GB floor", names,
            lambda: precheck_free_disk(5.0, "Chris", _fresh_asof(30), validity="asof"),
            "under the %d GB floor" % MIN_FREE_DISK_GB)
    _raises("precheck refuses a tz-NAIVE stamp before any network call", names,
            lambda: precheck_free_disk(67.0, "Chris", "2026-11-15T12:00:00",
                                       validity="asof"),
            "carries no UTC offset")
    _raises("precheck refuses a STALE figure before any network call", names,
            lambda: precheck_free_disk(67.0, "Chris", _fresh_asof(99999),
                                       validity="asof"),
            "over the %d s freshness limit" % MAX_FREE_DISK_AGE_S)
    _raises("precheck refuses an empty basis", names,
            lambda: precheck_free_disk(67.0, "  ", _fresh_asof(30), validity="asof"),
            "non-empty string")


    # ---- precheck_device_witness: Chris 2026-11-22 item 3 ----
    # Born-tested in BOTH directions. A gate asserted only on the happy
    # path asserts that it does not crash, which is not what it is for.
    # The RAW probe output, underscores and all. The first version of this
    # gate refused exactly this string while accepting the prose summary.
    GOOD = "GPU0: deviceName = AMD Radeon RX 7900 XT (RADV NAVI31), deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU"

    # The cases below were written before this gate took a validity and every
    # one of them is about the 1-hour rule, so the wrapper supplies "asof" and
    # they keep testing what they were written to test. The wrapper does NOT
    # stand in for the requirement: the bare call is pinned separately, so
    # deleting the requirement cannot hide behind this default.
    def _pdw(*a, **kw):
        kw.setdefault("validity", "asof")
        return precheck_device_witness(*a, **kw)

    _raises("precheck_device_witness REQUIRES a validity, as the free-disk "
            "gate does: one paste judged under an unstated rule is a claim "
            "nobody made", names,
            lambda: precheck_device_witness(GOOD, "Chris", _fresh_asof(30)),
            "device_validity is required")
    _raises("a validity outside the three is refused, and the refusal names "
            "the DEVICE argument rather than the disk one", names,
            lambda: precheck_device_witness(GOOD, "Chris", _fresh_asof(30),
                                            validity="unattended"),
            "device_validity 'unattended' is not one of")
    # The OLD rule still refuses a probe the new one accepts. Asserted FIRST,
    # because an extension that quietly loosened the 1-hour gate would make
    # everything below it pass for the wrong reason.
    _raises("the asof validity still refuses a 4000 s probe, so the extension "
            "did not widen the gate it was added beside", names,
            lambda: precheck_device_witness(GOOD, "Chris", _fresh_asof(4000),
                                            validity="asof"),
            "over the %d s limit for validity" % MAX_DEVICE_WITNESS_AGE_S)
    _u = precheck_device_witness(GOOD, "Chris", _fresh_asof(4000),
                                 validity="unattended-72h")
    assert _u["device_validity"] == "unattended-72h", _u
    assert _u["device_max_age_s"] == UNATTENDED_MAX_AGE_S, _u
    assert "rate floor" in _u["device_staleness_licence"], _u
    names.append("the unattended validity accepts a 4000 s device probe, "
                 "records the 72 h limit it was judged under, and names the "
                 "live rate floor as what licenses the staleness")
    _a = precheck_device_witness(GOOD, "Chris", _fresh_asof(30),
                                 validity="asof")
    assert _a["device_max_age_s"] == MAX_DEVICE_WITNESS_AGE_S, _a
    assert "device_staleness_licence" not in _a, _a
    names.append("...and the asof validity records the 3600 s limit with NO "
                 "staleness licence: a licence on a fresh probe is a field "
                 "that excuses nothing")
    _raises("the unattended validity refuses a probe past 72 hours -- nothing "
            "renews an expired one but a fresh operator read", names,
            lambda: precheck_device_witness(
                GOOD, "Chris", _fresh_asof(UNATTENDED_MAX_AGE_S + 60),
                validity="unattended-72h"),
            "over the %d s limit for validity" % UNATTENDED_MAX_AGE_S)
    dev = _pdw(GOOD, "Chris, vulkaninfo on the LXC",
                                  _fresh_asof(30))
    assert dev["device_type"] == "discrete gpu" and dev["device_age_s"] <= 31
    names.append("precheck_device_witness accepts RAW vulkaninfo output (PHYSICAL_DEVICE_TYPE_DISCRETE_GPU) and records its AGE and the matched type")
    dev2 = _pdw(
        "AMD Radeon RX 7900 XT (RADV NAVI31), discrete GPU",
        "Chris, pasted at session start", _fresh_asof(30))
    assert dev2["device_type"] == "discrete gpu"
    names.append("...and the spaced spelling a human pastes, so the gate is not a gate on one transcription")
    _raises("the witness that was TRUE for eight days is refused by name", names,
            lambda: _pdw(
                "GPU0: deviceName = llvmpipe (LLVM 17.0.6, 256 bits), deviceType = PHYSICAL_DEVICE_TYPE_CPU",
                "Chris", _fresh_asof(30)),
            "ONLY software rasterizers")
    _raises("a rasterizer is refused even in a line that also says GPU", names,
            lambda: _pdw(
                "GPU0: deviceName = llvmpipe, deviceType = DISCRETE_GPU",
                "Chris", _fresh_asof(30)),
            "SOFTWARE RASTERIZER")
    _raises("a witness that states NO device type is refused, not passed", names,
            lambda: _pdw("Vulkan 1.3.255", "Chris",
                                            _fresh_asof(30)),
            "typed as a physical GPU")
    _raises("an ABSENT witness is refused, never defaulted", names,
            lambda: _pdw("", "Chris", _fresh_asof(30)),
            "required and has no default")
    _raises("an unattributed witness is refused", names,
            lambda: _pdw(GOOD, "   ", _fresh_asof(30)),
            "non-empty string")
    _raises("a STALE witness is refused -- the card can go between probe and run", names,
            lambda: _pdw(GOOD, "Chris", _fresh_asof(99999)),
            "over the %d s limit" % MAX_DEVICE_WITNESS_AGE_S)
    _raises("a tz-NAIVE witness stamp is refused", names,
            lambda: _pdw(GOOD, "Chris",
                                            "2026-11-22T12:00:00"),
            "carries no UTC offset")

    # ---- the REAL probe output, which the first version of this gate refused -
    # Chris's paste, 2026-11-22T18:36:37Z, verbatim. Vulkan enumerates the card
    # AND Mesa's software fallback; scanning the blob for "llvmpipe" refused the
    # true witness and would have accepted only a hand-trimmed one.
    REAL = ("        deviceType         = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU\n"
            "        deviceName         = AMD Radeon RX 7900 XT (RADV NAVI31)\n"
            "        deviceType         = PHYSICAL_DEVICE_TYPE_CPU\n"
            "        deviceName         = llvmpipe (LLVM 20.1.2, 256 bits)")
    rp = _pdw(REAL, "Chris, vulkaninfo --summary on the LXC",
                                 _fresh_asof(30))
    assert rp["device_type"] == "discrete gpu", rp
    assert "7900 XT" in rp["device_name"], rp
    assert rp["device_count"] == 2 and rp["device_rasterizers"], rp
    names.append("precheck_device_witness accepts the REAL two-device probe: "
                 "the card passes and the software fallback beside it is "
                 "recorded, not refused")
    # Type-before-Name in the paste, so the parser must not assume an order.
    rp2 = _pdw(
        "deviceName = AMD Radeon RX 7900 XT (RADV NAVI31)\n"
        "deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU",
        "Chris", _fresh_asof(30))
    assert rp2["device_type"] == "discrete gpu" and rp2["device_count"] == 1
    names.append("...in either key order, since grep does not fix it")
    _raises("a probe enumerating ONLY rasterizers is refused -- that is what "
            "the eight-day window looked like from inside the container", names,
            lambda: _pdw(
                "        deviceType         = PHYSICAL_DEVICE_TYPE_CPU\n"
                "        deviceName         = llvmpipe (LLVM 20.1.2, 256 bits)",
                "Chris", _fresh_asof(30)),
            "ONLY software rasterizers")
    _raises("a device claiming a GPU type under a rasterizer NAME is refused",
            names,
            lambda: _pdw(
                "deviceName = llvmpipe (LLVM 20.1.2)\n"
                "deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU",
                "Chris", _fresh_asof(30)),
            "under a SOFTWARE RASTERIZER name")
    _raises("a structured probe with no GPU-typed device is refused", names,
            lambda: _pdw(
                "deviceName = Some Thing\ndeviceType = PHYSICAL_DEVICE_TYPE_OTHER",
                "Chris", _fresh_asof(30)),
            "typed as a physical GPU")

    # ---- the third validity: unattended-72h (Chris 2026-11-25, item 1) ----
    # Every one of these is a mutation of a real input. The mode exists because
    # the two older ones both refuse tonight's figure, so the first check is
    # that they still do: a new mode that quietly loosened an old one would
    # make this whole block pass for the wrong reason.
    _raises("the asof gate still refuses a figure older than 30 minutes, so "
            "the new mode did not widen the old one", names,
            lambda: _check_asof_for_validity(_fresh_asof(4000), "asof",
                                             now_epoch=time.time()),
            "freshness limit")
    _raises("tags-invariant still refuses a REAL instant, so the new mode is "
            "not reachable by discarding a timestamp", names,
            lambda: _check_asof_for_validity(_fresh_asof(60), "tags-invariant"),
            "way around that gate")
    _iso, _age = _check_asof_for_validity(_fresh_asof(4000), "unattended-72h",
                                          now_epoch=time.time())
    assert 3900 < _age < 4100, _age
    names.append("unattended-72h accepts a figure the 30-minute asof gate "
                 "refuses, and records its age")
    _raises("unattended-72h refuses a figure past 72 hours: nothing renews the "
            "lines but a fresh operator read", names,
            lambda: _check_asof_for_validity(_fresh_asof(259201),
                                             "unattended-72h",
                                             now_epoch=time.time()),
            "not extended")
    _raises("unattended-72h refuses the unknown-instant sentinel: the block "
            "extends lines that CARRY an instant", names,
            lambda: _check_asof_for_validity(ASOF_UNKNOWN, "unattended-72h"),
            "no 72 hours to be inside")
    _raises("unattended-72h still refuses a FUTURE figure: a 72-hour window is "
            "not a licence to accept a clock mismatch", names,
            lambda: _check_asof_for_validity(_fresh_asof(-3600),
                                             "unattended-72h",
                                             now_epoch=time.time()),
            "in the FUTURE")
    # The block's floor is 50 GB and the host's is 10. The gap between them is
    # the whole point, so it is tested IN the gap: a figure that passes the
    # host floor and fails the block's.
    assert _check_free_disk(30.0, "operator, test") == 30.0
    names.append("30 GB free passes the 10 GB HOST floor")
    _raises("...and is refused under unattended-72h, which names 50 GB -- the "
            "refusal says which population it is enforcing", names,
            lambda: _check_validity_disk_floor(30.0, "unattended-72h",
                                               "operator, test"),
            "HOST floor is satisfied")
    assert _check_validity_disk_floor(67.0, "unattended-72h", "op") == 67.0
    names.append("67 GB free (tonight's figure) passes the block's 50 GB floor")
    assert _check_validity_disk_floor(30.0, "asof", "op") == 30.0
    names.append("a validity with no floor of its own does not inherit the "
                 "block's 50 GB")
    _raises("an unknown validity is still refused after a third was added",
            names, lambda: _check_validity("72h"), "is not one of")

    # ---- check_rate_floor: the floor must be able to discriminate ----
    assert abs(check_rate_floor(18.1) - 18.1) < 1e-9
    names.append("check_rate_floor accepts a value between the two measured modes")
    _raises("a floor at the llvmpipe mode is refused: it gates nothing", names,
            lambda: check_rate_floor(1.0), "gates nothing")
    _raises("a floor above the slowest GPU reading is refused: it would abort a healthy rung", names,
            lambda: check_rate_floor(400.0), "abort a healthy rung")
    _raises("a non-numeric floor is refused", names,
            lambda: check_rate_floor("fast"), "must be a number")

    # ---- prompt_rate_tok_s: "no signal" is not "passed" ----
    _r, _n, _why = prompt_rate_tok_s({"prompt_eval_count": 355,
                                      "prompt_eval_duration": 738000000})
    assert _why is None and 470 < _r < 490 and _n == 355
    names.append("prompt_rate_tok_s computes the B4 reading (355 tok / 0.738 s = 481 tok/s)")
    _r, _n, _why = prompt_rate_tok_s({"prompt_eval_count": 2,
                                      "prompt_eval_duration": 1000})
    assert _r is None and "sample floor" in _why
    names.append("a cache hit yields NO rate and a stated reason, not a pass")
    _r, _n, _why = prompt_rate_tok_s({"prompt_eval_count": 355,
                                      "prompt_eval_duration": 0})
    assert _r is None and "non-positive" in _why
    names.append("a zero duration yields no rate instead of dividing by it")
    _r, _n, _why = prompt_rate_tok_s({"prompt_eval_count": 355,
                                      "prompt_eval_duration": 293000000000})
    assert _r is not None and _r < 1.3
    names.append("the LLVMPIPE reading (355 tok / 293 s) is computed, and is under every admissible floor")

    # ---- ruling of 2026-11-15 item 5: the tags invariant ----
    _raises("precheck refuses an UNKNOWN validity rather than guessing one", names,
            lambda: precheck_free_disk(67.0, "Chris", _fresh_asof(30),
                                       validity="whatever"),
            "is not one of")
    _raises("precheck refuses a MISSING validity -- the basis is never defaulted",
            names,
            lambda: precheck_free_disk(67.0, "Chris", _fresh_asof(30)),
            "free_disk_validity is required")
    pre = precheck_free_disk(67.0, "Chris, df -h / pasted, no timestamp",
                             ASOF_UNKNOWN, validity="tags-invariant")
    assert pre["free_disk_age_s"] is None and pre["free_disk_asof"] == ASOF_UNKNOWN
    names.append("tags-invariant mode records age None and the UNKNOWN sentinel "
                 "-- it does not invent an instant for a paste that carried none")
    assert pre["free_disk_validity"] == "tags-invariant"
    names.append("the validity basis comes back from the precheck, so the caller "
                 "records the claim it actually made")
    _raises("tags-invariant REFUSES a real timestamp -- the mode is for an "
            "unknown instant, not a way around the age gate", names,
            lambda: precheck_free_disk(67.0, "Chris", _fresh_asof(99999),
                                       validity="tags-invariant"),
            "If you have an instant")
    _raises("tags-invariant still refuses a figure under the 10 GB floor", names,
            lambda: precheck_free_disk(5.0, "Chris", ASOF_UNKNOWN,
                                       validity="tags-invariant"),
            "under the %d GB floor" % MIN_FREE_DISK_GB)

    assert compare_tags(_base(), _tags())["equal"] is True
    names.append("an unchanged library compares EQUAL on the 16-char prefix basis")
    d = compare_tags(_base(), _tags(_BASELINE_PAIRS + [("new:7b", "ffffffffffffffff")]))
    assert d["equal"] is False and d["added"] == ["new:7b"]
    names.append("a PULLED model is named in `added` -- a pull is what moves free "
                 "disk on this host, which is what the figure rests on")
    d = compare_tags(_base(), _tags(_BASELINE_PAIRS[:-1]))
    assert d["equal"] is False and d["removed"] == ["tev1:4b"]
    names.append("a DELETED model is named in `removed`, and a delete is caught "
                 "even though it makes free disk LARGER, not smaller")
    d = compare_tags(_base(), _tags([(n, ("0" * 16) if n == "gemma4:e4b" else g)
                                     for n, g in _BASELINE_PAIRS]))
    assert d["equal"] is False and d["changed"] == [["gemma4:e4b", "dc35e8d9c6061baa",
                                                     "0" * 16]]
    names.append("a RE-PULLED tag at the same name is caught by its DIGEST, both "
                 "values reported, not by the name alone")
    assert compare_tags(_base(), _tags())["basis"].startswith("name -> 16-char")
    names.append("the diff NAMES its own basis as a prefix match, which is a "
                 "weaker claim than a full-digest match")
    _raises("enforce_tags_invariant RAISES on a moved library and says what moved",
            names,
            lambda: enforce_tags_invariant(compare_tags(_base(), _tags(_BASELINE_PAIRS[:-1]))),
            "THE INSTALLED LIBRARY HAS MOVED")
    _raises("enforce_tags_invariant refuses an object that is not a diff -- a "
            "gate handed the wrong thing would pass every time", names,
            lambda: enforce_tags_invariant({"models": []}),
            "needs a compare_tags() diff")
    assert enforce_tags_invariant(compare_tags(_base(), _tags()))["equal"] is True
    names.append("enforce_tags_invariant PASSES an equal comparison through")

    h7 = build_rung_header(**_kw(
        tags_diff=compare_tags(_base(), _tags(_BASELINE_PAIRS[:-1]))))
    assert any(b.startswith("tags_changed:") for b in h7["refusals"])
    assert h7["rung_may_start"] is False
    names.append("a MOVED library is a hard refusal in the header too, so a "
                 "header cannot say the rung may start while its own "
                 "comparison says the library moved")
    _raises("enforce_rung_gate REFUSES that header -- the second net is a "
            "gate, not a flag with no consumer", names,
            lambda: enforce_rung_gate(h7), "RUNG REFUSED")
    h5 = build_rung_header(**_kw(free_disk_validity="tags-invariant",
                                 free_disk_asof=ASOF_UNKNOWN))
    assert h5["free_disk_validity"] == "tags-invariant"
    assert h5["free_disk_asof"] == ASOF_UNKNOWN and h5["free_disk_age_s"] is None
    assert h5["rung_may_start"] is True
    names.append("a tags-invariant header is startable with NO instant, and says "
                 "in words which basis it stood on")
    assert h5["tags_at_start"]["model_count"] == 6 and h5["tags_diff"]["equal"]
    names.append("RECORD BOTH: the observed library AND its comparison are in the "
                 "header, not only the figure they license")
    h6 = build_rung_header(**_kw(
        tags_at_start=_tags(_BASELINE_PAIRS[:-1]),
        tags_diff=compare_tags(_base(_BASELINE_PAIRS[:-1]), _tags(_BASELINE_PAIRS[:-1]))))
    assert (h6["config"]["config_sha256"]
            != build_rung_header(**_kw())["config"]["config_sha256"])
    names.append("the observed library is INSIDE config_sha256 -- a rung run "
                 "against a different library cannot hash the same")
    _raises("the header refuses a tags record that is not a snapshot", names,
            lambda: build_rung_header(**_kw(tags_at_start={"nope": 1})),
            "must be a tags_snapshot() record")
    _raises("the header refuses a MISSING tags record -- record both is not "
            "optional", names,
            lambda: build_rung_header(**_kw(tags_at_start=_UNSET)),
            "tags_at_start was not passed to build_rung_header")
    # load_tags_baseline reads a FILE, so these three write one. The suite
    # writes into the eval-out root, never the repo.
    _bdir = eval_out_root(__file__)
    _bad = os.path.join(_bdir, "_selftest_baseline_empty.json")
    with io.open(_bad, "w", encoding="utf-8") as _fh:
        _fh.write(u'{"models": []}')
    _raises("load_tags_baseline refuses an EMPTY baseline -- an empty list "
            "compares EQUAL to an empty library and would pass a host with "
            "nothing installed", names,
            lambda: load_tags_baseline(_bad), "no non-empty `models` list")
    _raises("load_tags_baseline refuses a MISSING file rather than treating an "
            "absent baseline as nothing to check", names,
            lambda: load_tags_baseline(os.path.join(_bdir, "_no_such_baseline.json")),
            "does not exist")
    _bad2 = os.path.join(_bdir, "_selftest_baseline_nodigest.json")
    with io.open(_bad2, "w", encoding="utf-8") as _fh:
        _fh.write(u'{"models": [{"name": "a:1"}]}')
    _raises("load_tags_baseline refuses an entry with no digest -- a name-only "
            "baseline would compare equal to a re-pulled tag", names,
            lambda: load_tags_baseline(_bad2), "needs both `name` and `digest`")
    _good = os.path.join(_bdir, "_selftest_baseline_ok.json")
    with io.open(_good, "w", encoding="utf-8") as _fh:
        _fh.write(u'{"recorded": "r", "models": [{"name": "b:2", "digest": "%s"}, '
                  u'{"name": "a:1", "digest": "%s"}]}' % ("b" * 64, "a" * 64))
    _b = load_tags_baseline(_good)
    assert _b["names"] == ["a:1", "b:2"] and _b["models"][0]["digest16"] == "a" * 16
    names.append("load_tags_baseline sorts by name and truncates to the prefix "
                 "the baseline table recorded, so the two sides compare like "
                 "for like")

    _raises("the header refuses an observed list with NO comparison behind it",
            names,
            lambda: build_rung_header(**_kw(tags_diff=_UNSET)),
            "tags_diff was not passed to build_rung_header")

    assert len(set(names)) == len(names), (
        "two checks share a name: %r -- a duplicate name means one of them is "
        "not the check the count thinks it is"
        % sorted(n for n in set(names) if names.count(n) > 1))
    assert len(names) == EXPECTED_CHECKS, (
        "ran %d checks, expected %d -- the count is asserted because an exception "
        "in a hand-rolled suite ends the run silently and a partial run looks like "
        "a pass" % (len(names), EXPECTED_CHECKS))
    return names


if __name__ == "__main__":
    if "--self-test" not in sys.argv:
        print("usage: rung_header.py --self-test")
        raise SystemExit(2)
    out_path = os.path.join(eval_out_root(__file__), "rung_header_selftest.txt")
    out = io.open(out_path, "w", encoding="utf-8")
    out.write("Lane A1 / session 2102d9d0 -- rung_header.py self-test, %s\n"
              % time.strftime("%Y-%m-%d"))
    out.write("No network calls: the happy path runs against a fake client, and\n"
              "_get_json is replaced in this module's own globals for both the\n"
              "ps_snapshot checks and the assertion that the BUILDER never calls\n"
              "out. Guards and refusals only; nothing here measures a model.\n\n")
    try:
        ran = selftest()
    except AssertionError as e:
        out.write("FAILED: %s\n" % e)
        out.close()
        raise
    for i, n in enumerate(ran, 1):
        out.write("%2d. ok  %s\n" % (i, n))
    out.write("\n%d/%d checks passed.\n" % (len(ran), EXPECTED_CHECKS))
    out.close()
    print("%d/%d checks passed -> %s" % (len(ran), EXPECTED_CHECKS, out_path))
