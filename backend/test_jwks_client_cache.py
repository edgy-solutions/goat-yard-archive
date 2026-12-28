# F10: the sign-in key set must be fetched once, not once per signed-in request.
# Plain asserts, run as a script with the project venv: .venv/bin/python -B backend/test_jwks_client_cache.py
# (exit 0 pass, 1 fail). No network: urlopen is replaced, so PyJWT's own fetch_data and key-set cache run.
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXPECTED_CHECKS = 9
count = [0]


def ok(cond, msg):
    count[0] += 1
    assert cond, msg
    print("PASS " + msg)


def run():
    os.chdir(tempfile.mkdtemp())
    with open("kjv_fast_lookup.json", "w") as fh:
        fh.write("{}")
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    issuer = "https://issuer-f10.invalid"
    os.environ["CLERK_ISSUER"] = issuer

    import jwt
    import jwt.jwks_client
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update({"kid": "k1", "use": "sig", "alg": "RS256"})
    fetches = [0]
    served = {"keys": [jwk]}  # what the provider's key-set URL returns now
    urls = []

    class _Resp:
        def __init__(self, body):
            self._body = body

        def read(self, *a):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None, context=None):
        fetches[0] += 1
        urls.append(req.full_url)
        return _Resp(json.dumps(served).encode())

    jwt.jwks_client.urllib.request.urlopen = fake_urlopen
    now = int(time.time())
    tok = jwt.encode({"iss": issuer, "sub": "user_f10", "iat": now, "exp": now + 600}, pem,
                     algorithm="RS256", headers={"kid": "k1"})

    from backend import auth
    from backend import main as bmain
    from starlette.requests import Request
    from starlette.testclient import TestClient
    from fastapi.security import HTTPAuthorizationCredentials

    # (1) one client per issuer
    a1 = auth.jwks_client("https://one-f10.invalid")
    a2 = auth.jwks_client("https://one-f10.invalid")
    b = auth.jwks_client("https://two-f10.invalid")
    ok(a1 is a2, "jwks_client returns the same object twice for one issuer")
    ok(a1 is not b, "jwks_client returns a different object for another issuer")

    # (2) the real middleware, three requests, one fetch
    seen = []

    async def probe(request: Request):
        seen.append(request.state.user_id)
        return {"ok": True}

    bmain.app.add_api_route("/__probe_f10", probe, methods=["GET"])
    client = TestClient(bmain.app)  # no `with`: the lifespan would connect to databases
    fetches[0] = 0
    statuses = []
    for _ in range(3):
        statuses.append(client.get("/__probe_f10", headers={"Authorization": "Bearer " + tok}).status_code)
    ok(statuses == [200, 200, 200], "middleware: three requests served 200 (%r)" % statuses)
    ok(seen == ["user_f10"] * 3, "middleware: each request served as the token's user (%r)" % seen)
    ok(fetches[0] == 1, "middleware: key set fetched once for three requests (%d)" % fetches[0])

    # (3) get_current_user_id, three calls
    getattr(auth, "_JWKS_CLIENTS", {}).clear()
    fetches[0] = 0
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=tok)
    users = [auth.get_current_user_id(creds) for _ in range(3)]
    ok(users == ["user_f10"] * 3 and fetches[0] == 1,
       "get_current_user_id: three calls as the user with one fetch (%r, %d)" % (users, fetches[0]))
    ok(set(urls) == {issuer + "/.well-known/jwks.json"},
       "key set fetched from the issuer's own URL (%r)" % sorted(set(urls)))

    # (4) the provider replaces k1 with k2 (EB item 3). Once the cached key set is older than its
    # lifespan, a k1 token is refused and a k2 token is accepted, without a restart.
    key2 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem2 = key2.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption())
    jwk2 = jwt.algorithms.RSAAlgorithm.to_jwk(key2.public_key(), as_dict=True)
    jwk2.update({"kid": "k2", "use": "sig", "alg": "RS256"})
    tok2 = jwt.encode({"iss": issuer, "sub": "user_f10_k2", "iat": now, "exp": now + 600}, pem2,
                      algorithm="RS256", headers={"kid": "k2"})
    served["keys"] = [jwk2]
    cache = auth.jwks_client(issuer).jwk_set_cache
    cache.jwk_set_with_timestamp.timestamp -= cache.lifespan + 1  # age the cached set past its lifespan
    creds2 = HTTPAuthorizationCredentials(scheme="Bearer", credentials=tok2)
    ok(auth.get_current_user_id(creds) is None,
       "a k1 token is refused once the provider has removed k1 and the cached set has aged")
    ok(auth.get_current_user_id(creds2) == "user_f10_k2", "a k2 token is accepted after the change")


try:
    run()
except Exception as e:
    print("FAIL %s: %s" % (type(e).__name__, e))
    sys.exit(1)
if count[0] != EXPECTED_CHECKS:
    print("check count %d, expected %d" % (count[0], EXPECTED_CHECKS))
    sys.exit(1)
print("%d/%d passed" % (count[0], EXPECTED_CHECKS))
sys.exit(0)
