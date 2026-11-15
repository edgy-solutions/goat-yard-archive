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

WHAT THIS MODULE DOES NOT DO: it does not gate on the realized
`context_length`. A mismatch is recorded, named in `blocking`, and surfaced via
`rung_may_start = False` for the advisor to rule on. It is not converted into a
refusal here, because I cannot yet distinguish "the server capped my window" from
"the field reports the model's trained maximum" -- and a gate whose input
semantics have never been read once is the failure mode this file is otherwise
built against.
"""
import io
import json
import os
import sys
import time

# Run with `python -I`, which implies -P: the script's own directory is not on
# sys.path, so the siblings have to be put there explicitly.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from systemone_client import (RunFault, ShapeChanged, _get_json, _git_dirty,
                              _git_head, code_repo_root, eval_out_root)
from rubric_chat import LABELS, build_rubric, _sha

# gpu-servers.md, Chris: "A run started with under 10 GB free is refused."
MIN_FREE_DISK_GB = 10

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
                      ps_before=_UNSET, ps_after=_UNSET, canary=_UNSET,
                      item_list_sha256=_UNSET, item_count=_UNSET, notes=None):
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
        "context_length_gated": False,
        "context_length_gate_note": (
            "RECORDED, NOT GATED. A mismatch appears in `blocking` and sets "
            "rung_may_start False for the advisor to rule on; it is not converted "
            "into a local refusal, because whether this field reports the window "
            "the server granted or the window the model was trained with has never "
            "been read once on this host. A gate whose input semantics are "
            "unverified refuses the wrong runs."),
        "free_disk_gb": free_disk_gb,
        "free_disk_basis": free_disk_basis,
        "free_disk_min_gb": MIN_FREE_DISK_GB,
        "free_disk_source": "operator-supplied; the Ollama API exposes no disk field",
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
        "cells_planned": len(orders) * item_count,
        "blocking": blocking,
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
    })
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
EXPECTED_CHECKS = 46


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
                item_count=59)
    base.update(over)
    return base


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


    # ---- the prompt sha, per order and per rung ----
    h8 = build_rung_header(**_kw(orders=orders8))
    shas = [p["prompt_sha256"] for p in h8["prompt_sha256_per_order"]]
    assert len(shas) == 8 and len(set(shas)) == 8, shas
    names.append("eight orders give eight DISTINCT per-order prompt shas")
    assert h8["k"] == 8 and h8["cells_planned"] == 8 * 59
    names.append("k and cells_planned come from the arguments, not a constant")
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
    assert h["context_length_gated"] is False and "RECORDED, NOT GATED" in h[
        "context_length_gate_note"]
    names.append("the header says in words that the context check is recorded, not gated")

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
    finally:
        _g["_get_json"] = real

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
