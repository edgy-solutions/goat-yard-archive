"""Born-test: no script in this tree may inherit a default endpoint or reach the RESERVED pair.

    python test_endpoint_guard.py

THE HAZARD THIS EXISTS FOR (2026-09-20). Four scripts here defaulted to `192.168.1.179` — endpoint **E**,
which `gpu-servers.md` marks Closed: "No other project, agent, test, or ad hoc script may send requests to
.179 or .188." E and F are a characterized matched pair serving goatyardarchive PRODUCTION and goatyardtest
via LiteLLM round-robin. A stray request can evict a pinned production model, because `keep_alive: -1` only
disables the idle timer — it does not protect the weights.

Nothing had ever contradicted those defaults, because forgetting the env var FAILS SILENTLY: the run works,
it is simply pointed at production hardware. That is exactly the class of bug the full-width born-test was
written for — an invariant nobody had ever stated, so nothing could violate it noisily.

WHAT THIS ASSERTS, AND AT WHICH LAYER. Two layers, because passing one is not passing the other:

  (1) `endpoint_guard.resolve_host` raises on a missing endpoint and on either reserved address, in every
      spelling this tree passes hosts around in (bare IP, ip:port, http://, trailing /v1).
  (2) The SCRIPTS actually call it. A guard nothing imports is the `note_line_region` situation again — a
      correct module wired to no caller. So the two owned scripts are exercised as SUBPROCESSES with the
      reserved host set, and must exit non-zero, print the refusal, and NOT reach the network.

This test makes no network call and loads no page. It is pure CPU and runs in under a second.

SCOPE. It asserts refusal and requirement. It does NOT assert that a permitted host is reachable, holds the
model, or is the endpoint the caller meant. `endpoint_guard.py` here re-exports `pipeline/common/`; the rule
itself is tested there. Section (2) covers the two scripts Lane B owns and (2b) every entry point that
resolves a host through the guard. (3) asserts that the files whose .179/.188 defaults were removed on 2026-11-28 name
neither address."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from endpoint_guard import resolve_host, host_ip, EndpointMissing, EndpointRefused, RESERVED

# Lane B owns these two; the guard must be wired into both.
OWNED = ["build_truthset.py", "nikud_audit_run.py"]
# Every script that refuses through its own entry point, with the argv that reaches the send path.
# The unassigned probe is 192.0.2.1 (TEST-NET): if a guard is broken, the stray request goes nowhere.
_TMP = Path(tempfile.mkdtemp(prefix="endpoint_guard_"))
ENTRY_POINTS = {"build_truthset.py": ["--out", str(_TMP / "bt")], "nikud_audit_run.py": [],
                "hebrew_local_arms.py": ["run", "--out", str(_TMP / "hla.jsonl")], "vol7_run.py": [],
                "extract_apparatus.py": [str(_TMP / "absent.png")], "run_vol1.py": [],
                "two_model_corpus.py": ["--census", str(_TMP / "absent.jsonl"), "--out", str(_TMP / "tmc")],
                "../scripts/normalize_markdown.py --backend baml":
                    ["--backend", "baml", "--file", str(_TMP / "absent.md")],
                "../scripts/normalize_markdown.py --backend dspy":
                    ["--backend", "dspy", "--file", str(_TMP / "absent.md")]}
# Files that defaulted to E or F until 2026-11-28. They may not name either address again.
CLEARED = ["extract_apparatus.py", "run_vol1.py", "two_model_corpus.py", "vol7_run.py",
           "../scripts/normalize_markdown.py"]

SPELLINGS = ["{ip}", "{ip}:11434", "http://{ip}:11434", "http://{ip}:11434/v1", "  {ip}  ", "HTTP://{IP}:11434"]

fails = []
n_checks = 0


def check(name, cond, detail=""):
    global n_checks
    n_checks += 1
    print(f"  {'ok  ' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(f"{name}: {detail}")


print("(1) endpoint_guard.resolve_host")

# --- missing endpoint: no default, fail loud ---
for val in (None, "", "   "):
    try:
        got = resolve_host(val, env="_ENDPOINT_GUARD_TEST_UNSET_")
        check(f"missing({val!r}) raises", False, f"returned {got!r} instead of raising")
    except EndpointMissing as e:
        check(f"missing({val!r}) raises EndpointMissing", "NO DEFAULT" in str(e).upper() or "no default" in str(e))
    except Exception as e:
        check(f"missing({val!r}) raises EndpointMissing", False, f"raised {type(e).__name__}")

# --- reserved pair: refused in every spelling, explicit arg AND env ---
for ip, eid in RESERVED.items():
    for form in SPELLINGS:
        raw = form.format(ip=ip, IP=ip.upper())
        try:
            got = resolve_host(raw)
            check(f"refuse {raw!r}", False, f"RETURNED {got!r} - a reserved endpoint was allowed through")
        except EndpointRefused as e:
            msg = str(e)
            check(f"refuse {raw!r}", "gpu-servers.md" in msg and eid in msg,
                  "refused but the message does not cite gpu-servers.md and the endpoint ID")
        except Exception as e:
            check(f"refuse {raw!r}", False, f"raised {type(e).__name__}, expected EndpointRefused")

    os.environ["_EG_TEST_HOST"] = ip
    try:
        got = resolve_host(None, env="_EG_TEST_HOST")
        check(f"refuse {ip} via env", False, f"RETURNED {got!r}")
    except EndpointRefused:
        check(f"refuse {ip} via env", True)
    finally:
        os.environ.pop("_EG_TEST_HOST", None)

# --- the refusal must not be defeatable by a permitted host that merely CONTAINS a reserved string ---
check("host_ip('192.168.1.169') == 192.168.1.169", host_ip("192.168.1.169") == "192.168.1.169")
check("permitted host passes", resolve_host("192.168.1.169") == "192.168.1.169")
check("permitted host with port passes", resolve_host("192.168.1.169:11434") == "192.168.1.169:11434")

# --- allow-list: every unassigned address is refused, not only the reserved pair (ruling 2026-11-28) ---
for label, raw in (("B2, retired", "192.168.1.100:11434"), ("A", "192.168.1.126:11434"),
                   ("production corpus", "192.168.1.52:11434"), ("TEST-NET", "192.0.2.1:11434")):
    try:
        got = resolve_host(raw)
        check(f"refuse {label}", False, f"RETURNED {got!r}")
    except EndpointRefused as e:
        check(f"refuse {label}", "REFUSED" in str(e).upper(), str(e)[:200])
    except Exception as e:
        check(f"refuse {label}", False, f"raised {type(e).__name__}, expected EndpointRefused")

# --- one implementation: the names here ARE the common module's objects ---
import common.endpoint_guard as _common
import endpoint_guard as _here
for name in ("resolve_host", "host_ip", "set_resolver", "EndpointMissing", "EndpointRefused", "RESERVED"):
    check(f"{name} is common's object", getattr(_here, name) is getattr(_common, name))
try:
    resolve_host(None, env="_ENDPOINT_GUARD_TEST_UNSET_")
    check("missing message suggests an allowed endpoint", False, "did not raise")
except EndpointMissing as e:
    check("missing message suggests an allowed endpoint", "192.168.1.169" in str(e), str(e)[:300])
    check("missing message suggests no retired endpoint", "192.168.1.100" not in str(e), str(e)[:300])

# A path or userinfo must not be able to smuggle a reserved address past the check.
for sneaky in ("http://192.168.1.179:11434/../v1", "http://user@192.168.1.188:11434"):
    try:
        got = resolve_host(sneaky)
        check(f"refuse {sneaky!r}", False, f"RETURNED {got!r}")
    except EndpointRefused:
        check(f"refuse {sneaky!r}", True)

print("\n(2) the owned scripts actually call it (subprocess; no network reached)")

for script in OWNED:
    path = HERE / script
    if not path.exists():
        check(f"{script} exists", False, "not found")
        continue

    # Reserved endpoint via env -> must exit non-zero, must say REFUSED, must cite gpu-servers.md.
    env = dict(os.environ, OLLAMA_HOST="192.168.1.179", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=120,
                       cwd=str(HERE), env=env)
    out = (r.stdout or "") + (r.stderr or "")
    check(f"{script}: reserved host exits non-zero", r.returncode != 0, f"exit={r.returncode}")
    check(f"{script}: reserved host says REFUSED", "REFUSED" in out, out.strip()[-300:] or "(no output)")
    check(f"{script}: refusal cites gpu-servers.md", "gpu-servers.md" in out, out.strip()[-300:])

    # Missing endpoint -> must exit non-zero and say there is no default.
    env2 = {k: v for k, v in os.environ.items() if k != "OLLAMA_HOST"}
    env2["PYTHONIOENCODING"] = "utf-8"
    r2 = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=120,
                        cwd=str(HERE), env=env2)
    out2 = (r2.stdout or "") + (r2.stderr or "")
    check(f"{script}: missing host exits non-zero", r2.returncode != 0, f"exit={r2.returncode}")
    check(f"{script}: missing host says NO DEFAULT", "NO DEFAULT" in out2.upper(), out2.strip()[-300:])

print("\n(2b) every entry point refuses an unassigned and a missing endpoint (subprocess)")
for script, argv in ENTRY_POINTS.items():
    for label, host, want in (("unassigned", "192.0.2.1", "REFUSED"), ("missing", None, "NO DEFAULT")):
        env3 = {k: v for k, v in os.environ.items() if k != "OLLAMA_HOST"}
        env3["PYTHONIOENCODING"] = "utf-8"
        env3["VOL1_OUT"] = str(_TMP / "run_vol1.jsonl")
        env3["OLLAMA_HOST"] = host or ""     # blank counts as missing, and stops a .env file supplying one
        env3["OLLAMA_BASE_URL"] = ""
        try:
            r3 = subprocess.run([sys.executable, str(HERE / script.split(" ")[0])] + argv, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=60, cwd=str(HERE), env=env3)
            rc3, out3 = r3.returncode, (r3.stdout or "") + (r3.stderr or "")
        except subprocess.TimeoutExpired:
            rc3, out3 = None, "TIMEOUT: the script got past the guard"
        check(f"{script}: {label} exits 2", rc3 == 2, f"exit={rc3} {out3.strip()[-200:]}")
        check(f"{script}: {label} says {want}", want in out3.upper(), out3.strip()[-200:])
        check(f"{script}: {label} is a clean refusal", "Traceback" not in out3, out3.strip()[-200:])

print("\n(3) files whose E/F defaults were removed name neither address")
for script in CLEARED:
    txt = (HERE / script).read_text(encoding="utf-8")
    check(f"{script}: was read", len(txt) > 500, f"{len(txt)} chars")
    for ip in RESERVED:
        check(f"{script}: does not name {ip}", ip not in txt)

print("\n(4) normalize_markdown: the baml request goes to the supplied endpoint, not main.baml's (built, not sent)")
_probe = r"""
import sys
sys.path[:0] = [sys.argv[1] + '/pipeline/scripts', sys.argv[1]]
import normalize_markdown as N
from baml_client.sync_client import b
for base in ('192.168.1.169', '192.168.1.169:11434', 'http://192.168.1.169:11434/v1'):
    k = N.BAMLBackend(api_base=base)
    r = b.request.NormalizeGillMarkdown('x', baml_options=k._baml_options)
    d = r.body.json()
    print('REQ', r.url, d['model'], d['temperature'])
r = b.request.NormalizeGillMarkdown('x')
d = r.body.json()
print('BARE', r.url, d['model'], d['temperature'])
"""
_env = dict(os.environ, PYTHONIOENCODING="utf-8", BAML_LOG="off", OLLAMA_BASE_URL="http://192.0.2.1:11434/v1")
_r = subprocess.run([sys.executable, "-c", _probe, str(HERE.parents[1])], capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=120, env=_env)
_req = [l.split()[1:] for l in _r.stdout.splitlines() if l.startswith("REQ ")]
_bare = [l.split()[1:] for l in _r.stdout.splitlines() if l.startswith("BARE ")]
check("three requests and one control were built", len(_req) == 3 and len(_bare) == 1, _r.stderr[-300:])
check("every spelling resolves to the supplied endpoint",
      all(x[0] == "http://192.168.1.169:11434/v1/chat/completions" for x in _req) and _req, str(_req))
check("model and temperature equal the client main.baml declares",
      all(x[1:] == y[1:] for x in _req for y in _bare) and _bare, f"{_req} {_bare}")
# main.baml either names an address (before 7b98a10) or reads OLLAMA_BASE_URL unguarded (after it). Either way
# the request without the override must go elsewhere, or the three checks above prove nothing.
check("control: without the override the request does not go to the supplied endpoint",
      bool(_bare) and all("192.168.1.169" not in y[0] for y in _bare), str(_bare))

print()
# 32 before the swap + 4 allow-list + 6 identity + 2 message + 54 entry point + 15 cleared files + 4 request. A check that stops being
# reached must fail, not shrink the tally.
EXPECTED_CHECKS = 117
if n_checks != EXPECTED_CHECKS:
    fails.append(f"check count: {n_checks} ran, {EXPECTED_CHECKS} expected")
if fails:
    print(f"FAIL: {len(fails)} assertion(s)")
    for f in fails:
        print(f"  - {f}")
    sys.exit(1)
print("PASS: no default endpoint, and the reserved pair is refused in the guard AND at every entry point.")
sys.exit(0)
