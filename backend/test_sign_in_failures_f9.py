# F9: a sign-in token that is not honoured is still served as anonymous, but never silently:
# one WARNING on "gya.sign_in" (reason word only), a per-word count, and the counts in /api/health/search.
# Plain asserts, run as a script with the project venv: .venv/bin/python -B backend/test_sign_in_failures_f9.py
# (exit 0 pass, 1 fail). No network: urlopen is replaced (PyJWT's own fetch runs), and in the health check
# the search check and the key-usage check are replaced by stubs (they would reach Weaviate / OpenRouter);
# the route itself, its merge of the bodies and the "sign_in" key are the real ones.
import json
import logging
import os
import sys
import tempfile
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXPECTED_CHECKS = 50
count = [0]


def ok(cond, msg):
    count[0] += 1
    assert cond, msg
    print("PASS " + msg)


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


def run():
    os.chdir(tempfile.mkdtemp())
    with open("kjv_fast_lookup.json", "w") as fh:
        fh.write("{}")
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    issuer = "https://issuer-f9.invalid"
    os.environ["CLERK_ISSUER"] = issuer

    import jwt
    import jwt.jwks_client
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization

    def mk():
        k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption())
        return k, pem

    key, pem = mk()
    _, other_pem = mk()
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update({"kid": "k1", "use": "sig", "alg": "RS256"})
    state = {"fail": False}

    class _Resp:
        def read(self, *a):
            return json.dumps({"keys": [jwk]}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None, context=None):
        if state["fail"]:
            raise urllib.error.URLError("sign-in key set unreachable SECRET-FETCH-TEXT")
        return _Resp()

    jwt.jwks_client.urllib.request.urlopen = fake_urlopen
    now = int(time.time())

    def tok(sub, iss=issuer, exp=now + 600, signer=pem):
        return jwt.encode({"iss": iss, "sub": sub, "iat": now - 1000, "exp": exp}, signer,
                          algorithm="RS256", headers={"kid": "k1"})

    from backend import main as bmain
    from backend import sign_in_status
    from starlette.requests import Request
    from starlette.testclient import TestClient

    seen = []

    async def probe(request: Request):
        seen.append(request.state.user_id)
        return {"ok": True}

    bmain.app.add_api_route("/__probe_f9", probe, methods=["GET"])
    client = TestClient(bmain.app)  # no `with`: the lifespan would connect to databases
    # an injected clock: the throttle is exercised without sleeping
    clk = {"t": 1000.0}
    sign_in_status.status = sign_in_status.SignInStatus(clock=lambda: clk["t"])
    cap = _Capture()
    log = logging.getLogger("gya.sign_in")
    log.addHandler(cap)
    log.setLevel(logging.DEBUG)

    def counts():
        return dict(sign_in_status.status.body()["not_honoured"])

    def go(headers):
        del seen[:]
        del cap.records[:]
        before = counts()
        r = client.get("/__probe_f9", headers=headers)
        after = counts()
        warns = [x for x in cap.records if x.levelno == logging.WARNING]
        delta = {w: after[w] - before[w] for w in after}
        return r.status_code, list(seen), warns, delta

    zero = {"expired": 0, "invalid": 0, "key_fetch": 0, "other": 0}

    def plus(w):
        d = dict(zero)
        d[w] = 1
        return d

    # valid token
    good = tok("user_f9_good")
    st, got, warns, delta = go({"Authorization": "Bearer " + good})
    ok(st == 200 and got == ["user_f9_good"], "valid token: served as the token's user (%r %r)" % (st, got))
    ok(not warns, "valid token: no WARNING on gya.sign_in")
    ok(delta == zero, "valid token: counts unchanged")

    # no header, non-Bearer header
    for label, hdr in (("no header", {}), ("Basic header", {"Authorization": "Basic x"})):
        st, got, warns, delta = go(hdr)
        ok(st == 200 and got == [None], "%s: served as anonymous (%r %r)" % (label, st, got))
        ok(not warns, "%s: no WARNING" % label)
        ok(delta == zero, "%s: counts unchanged" % label)

    msgs = []

    def failing(label, token, word, cls, setup=None, teardown=None):
        clk["t"] += 61.0  # outside the throttle window of any earlier failure
        if setup:
            setup()
        try:
            st, got, warns, delta = go({"Authorization": "Bearer " + token})
        finally:
            if teardown:
                teardown()
        ok(st == 200 and got == [None], "%s: served (200) as anonymous (%r %r)" % (label, st, got))
        ok(len(warns) == 1 and "(%s: " % word in warns[0].getMessage(),
           "%s: exactly one WARNING containing (%s: (%d)" % (label, word, len(warns)))
        ok("(%s: %s)" % (word, cls) in warns[0].getMessage(),
           "%s: the WARNING carries the exception's class name %s" % (label, cls))
        ok(delta == plus(word), "%s: count %s +1 and no other (%r)" % (label, word, delta))
        msgs.append((token, warns[0].getMessage(), warns[0].getMessage()))
        return warns

    failing("expired token", tok("user_f9_exp", exp=now - 100), "expired", "ExpiredSignatureError")
    failing("bad signature", tok("user_f9_sig", signer=other_pem), "invalid", "InvalidSignatureError")
    failing("wrong issuer", tok("user_f9_iss", iss="https://elsewhere.invalid"), "invalid", "InvalidIssuerError")

    def fail_on():
        state["fail"] = True
        auth_clients = getattr(sys.modules["backend.auth"], "_JWKS_CLIENTS", None)
        if auth_clients is not None:
            auth_clients.clear()

    def fail_off():
        state["fail"] = False

    w = failing("key set fetch fails", tok("user_f9_fetch"), "key_fetch", "PyJWKClientConnectionError", fail_on, fail_off)
    msgs.append(("SECRET-FETCH-TEXT", w[0].getMessage(), None))

    orig = jwt.PyJWKClient.get_signing_key_from_jwt

    def boom(self, token):
        raise ValueError("SECRET-VALUE-TEXT")

    def boom_on():
        jwt.PyJWKClient.get_signing_key_from_jwt = boom

    def boom_off():
        jwt.PyJWKClient.get_signing_key_from_jwt = orig

    w = failing("non-jwt error in verification", tok("user_f9_other"), "other", "ValueError", boom_on, boom_off)
    msgs.append(("SECRET-VALUE-TEXT", w[0].getMessage(), None))

    # the WARNING text holds none of the token, its sub, or the exception message
    clk["t"] += 61.0
    bad_token = tok("user_f9_leak", exp=now - 100)
    _, _, warns, _ = go({"Authorization": "Bearer " + bad_token})
    text = warns[0].getMessage() if warns else ""
    ok(bool(warns) and bad_token not in text and bad_token.split(".")[1] not in text,
       "WARNING text does not hold the token")
    ok("user_f9_leak" not in text, "WARNING text does not hold the token's sub")
    ok(text == "sign-in token not honoured (expired: ExpiredSignatureError); served as anonymous",
       "WARNING text is exactly the fixed sentence (%r)" % text)
    ok(all("SECRET-FETCH-TEXT" not in m[1] and "SECRET-VALUE-TEXT" not in m[1] for m in msgs),
       "WARNING texts of the fetch and non-jwt failures hold no exception message")
    ok(all("user_f9_" not in m[1] for m in msgs) and all(m[0] not in m[1] for m in msgs),
       "no WARNING text holds a token or a sub")
    rec = cap.records[-1]
    ok(rec.name == "gya.sign_in" and rec.exc_info is None, "record is on gya.sign_in with no traceback attached")

    # /api/health/search: real route, stubbed search check and key-usage check
    async def fake_result():
        return ({"status": "ok"}, True)

    async def fake_usage():
        return {"stub": True}

    bmain._search_check.result = fake_result
    bmain._key_usage.body = fake_usage
    r = client.get("/api/health/search")
    body = r.json()
    si = body.get("sign_in", {})
    ok(r.status_code == 200 and "answer" in body and "openrouter" in body and "sign_in" in body,
       "health/search: body has answer, openrouter and sign_in (%r)" % sorted(body))
    ok(set(si.get("not_honoured", {})) == set(zero), "health/search: sign_in has the four counts")
    ok(isinstance(si.get("since"), str) and si["since"].endswith("+00:00"), "health/search: sign_in has a UTC 'since'")
    ok(si["not_honoured"] == counts() and si["not_honoured"] == {"expired": 2, "invalid": 2, "key_fetch": 1, "other": 1},
       "health/search: counts are the ones recorded (%r)" % si["not_honoured"])
    ok(body["openrouter"] == {"stub": True} and body["status"] == "ok",
       "health/search: the other keys are unchanged")

    # throttle: the log, not the count. The clock is injected; nothing sleeps.
    clk["t"] += 61.0
    c0 = counts()
    burst = []
    for _ in range(5):
        _, _, ws, _ = go({"Authorization": "Bearer " + tok("user_f9_b", exp=now - 100)})
        burst.append(ws)
    ok(sum(len(ws) for ws in burst) == 1 and len(burst[0]) == 1,
       "burst of 5 failures with one word: exactly 1 WARNING (%r)" % [len(ws) for ws in burst])
    ok(counts()["expired"] - c0["expired"] == 5, "burst of 5: the count rose by 5")
    ok("not logged" not in burst[0][0].getMessage(), "burst: the first WARNING carries no (+N not logged)")
    # a different word inside the window still logs
    clk["t"] += 10.0
    _, _, ws, _ = go({"Authorization": "Bearer " + tok("user_f9_b2", signer=other_pem)})
    ok(len(ws) == 1 and "(invalid: " in ws[0].getMessage(), "a different word inside the window still logs")
    # past 60 s since the burst's WARNING: the next failure logs and says how many were suppressed
    clk["t"] += 51.0
    _, _, ws, _ = go({"Authorization": "Bearer " + tok("user_f9_b3", exp=now - 100)})
    ok(len(ws) == 1 and ws[0].getMessage().endswith("served as anonymous (+4 not logged)"),
       "after 60 s the next failure logs with (+4 not logged) (%r)" % [w_.getMessage() for w_ in ws])
    clk["t"] += 61.0
    _, _, ws, _ = go({"Authorization": "Bearer " + tok("user_f9_b4", exp=now - 100)})
    ok(len(ws) == 1 and "not logged" not in ws[0].getMessage(), "the suppressed number resets after it is reported")
    ok(counts()["expired"] - c0["expired"] == 7, "throttled or not, every failure was counted")

    # sign_in_status itself
    s =sign_in_status.SignInStatus()
    s.record("nonsense")
    s.record("expired")
    b = s.body()
    ok(b["not_honoured"] == {"expired": 1, "invalid": 0, "key_fetch": 0, "other": 1},
       "sign_in_status: record('nonsense') counts as other (%r)" % b["not_honoured"])
    ok(sign_in_status.status is bmain.sign_in_status.status, "main.py uses the module-level instance")
    ok(set(b) == {"not_honoured", "since"}, "sign_in_status: body has exactly not_honoured and since")


try:
    run()
except BaseException as e:
    print("FAIL %s: %s" % (type(e).__name__, e))
    sys.exit(1)
if count[0] != EXPECTED_CHECKS:
    print("check count %d, expected %d" % (count[0], EXPECTED_CHECKS))
    sys.exit(1)
print("%d/%d passed" % (count[0], EXPECTED_CHECKS))
sys.exit(0)
