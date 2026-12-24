# Small register of answer-path faults F9-F11 and F13 (the page half is frontend/test/answerPathFaultsBC.test.mjs).
#
# Run from the tree root, as a plain script (no pytest):
#   unshare -rn sh -c "ip link set lo up && .venv/bin/python -B -E -s backend/test_answer_path_faults_bc.py"
# The network namespace (unshare -rn) is the real guarantee that nothing leaves the machine. This file
# also records any socket or subprocess audit event; an event during the backend imports ends the run.
#
# Exit codes: 0 every F check passes; 1 one or more F checks fail (faults present) and every PRE passes;
#             2 could not judge (a PRE failed, a wrong check count, an import opened a connection, or a raise).
# Each F check asserts the CORRECT behaviour, so it FAILS until its fix lands. A PRE must always pass:
# it shows the machinery can see the fault, so an F check cannot pass or fail on nothing.
#
# Visitor-facing notes sit above each check. Ruling 20261222b: no fixes outside the 0.4.0 drafts.
import json
import os
import sys
import tempfile
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXPECTED_CHECKS = 4
EXPECTED_PRES = 7
results = {"pre": [], "check": []}
events = []


def _hook(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "subprocess.Popen"):
        events.append(event + " " + repr(args)[:120])


sys.addaudithook(_hook)


def _report(kind, name, ok, detail):
    word = ("PRE-" if kind == "pre" else "") + ("PASS" if ok else "FAIL")
    print(word + " " + name + ("" if ok else " :: " + str(detail)))
    results[kind].append((name, bool(ok)))


def pre(name, ok, detail=""):
    _report("pre", name, ok, detail)


def check(name, ok, detail=""):
    _report("check", name, ok, detail)


def main(workdir):
    os.chdir(workdir)
    with open("kjv_fast_lookup.json", "w") as fh:
        fh.write("{}")
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["CLERK_ISSUER"] = "https://issuer.invalid"
    issuer = os.environ["CLERK_ISSUER"]

    import jwt
    import jwt.jwks_client
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    other_pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update({"kid": "k1", "use": "sig", "alg": "RS256"})
    fetches = [0]

    # Fake the network call, not PyJWKClient.fetch_data: fetch_data's own finally puts the key set into
    # PyJWT's cache, so faking it would hide a fix that relies on that cache (R17).
    class _Resp:
        def __init__(self, body):
            self._body = body

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(req, timeout=None, context=None):
        fetches[0] += 1
        return _Resp(json.dumps({"keys": [jwk]}).encode())

    jwt.jwks_client.urllib.request.urlopen = fake_urlopen

    def token(exp_offset, signer=None):
        now = int(time.time())
        return jwt.encode({"iss": issuer, "sub": "user_probe", "iat": now, "exp": now + exp_offset},
                          signer or pem, algorithm="RS256", headers={"kid": "k1"})

    from backend import main as bmain
    from backend import bot, bible_api
    if events:
        print("import opened a connection; not judged: " + "; ".join(events))
        return 2

    from starlette.requests import Request
    from starlette.testclient import TestClient
    seen = []

    async def probe(request: Request):
        seen.append(request.state.user_id)
        return {"ok": True}

    bmain.app.add_api_route("/__probe_bc", probe, methods=["GET"])
    client = TestClient(bmain.app)  # no `with`: the lifespan would connect to databases

    def call(tok):
        seen.clear()
        hdr = {"Authorization": "Bearer " + tok} if tok else {}
        r = client.get("/__probe_bc", headers=hdr)
        return r.status_code, list(seen)

    # F9 (sign-in). backend/main.py auth_middleware: a bare `except: pass` serves a signed-in visitor whose
    # token fails verification as an anonymous one. Visitor sees: still signed in on the page, but gets the
    # 10-a-day anonymous allowance and the "sign in" wording, with no sign the sign-in was not honoured.
    st, got = call(token(300))
    pre("F9 valid token reaches the probe as user_probe", st == 200 and got == ["user_probe"], (st, got))
    st, got = call(None)
    pre("F9 no header reaches the probe as anonymous", st == 200 and got == [None], (st, got))
    # F9 (decision F9 option A, 20261224, taken without Chris under ruling 24c; refusal still accepted).
    # F9 passes when, for EACH failing token (expired, bad signature), EITHER it is refused with a 4xx before
    # the route runs (kept: a later decision may choose refusal), OR it is served as anonymous (got == [None])
    # AND one WARNING on "gya.sign_in" names the reason AND backend.sign_in_status's count for that reason
    # rose by exactly 1: served as anonymous is no longer silent. Served as the signed-in user always fails
    # (an expired or forged token honoured is not a fix, cold review BF-1); a crash raises in the test client
    # and exits 2. If backend.sign_in_status cannot be imported, that is a FAIL with the reason, never a crash.
    import logging

    class _Warn(logging.Handler):
        def __init__(self):
            super().__init__(level=logging.WARNING)
            self.msgs = []

        def emit(self, record):
            self.msgs.append(record.getMessage())

    def _counts():
        try:
            from backend import sign_in_status
            return dict(sign_in_status.status.body()["not_honoured"]), None
        except Exception as exc:
            return None, "%s: %s" % (type(exc).__name__, exc)

    sign_in_log = logging.getLogger("gya.sign_in")
    warn_h = _Warn()
    sign_in_log.addHandler(warn_h)
    problems = []
    for label, word, tok in (("expired", "expired", token(-3600)),
                             ("bad signature", "invalid", token(300, other_pem))):
        del warn_h.msgs[:]
        before, err = _counts()
        st, got = call(tok)
        after, err2 = _counts()
        if 400 <= st < 500 and got == []:
            continue  # refused before the route ran
        if got != [None]:
            problems.append("%s: status %s, recorded user_id %s (neither refused nor anonymous)" % (label, st, got))
        elif before is None or after is None:
            problems.append("%s: served as anonymous, and backend.sign_in_status cannot be used (%s)" % (label, err or err2))
        else:
            named = [m for m in warn_h.msgs if "(%s)" % word in m or "(%s:" % word in m]
            if len(named) != 1:
                problems.append("%s: served as anonymous with %d WARNING(s) on gya.sign_in naming (%s)" % (label, len(named), word))
            elif after[word] - before[word] != 1:
                problems.append("%s: served as anonymous; count %s rose by %d, not 1" % (label, word, after[word] - before[word]))
    sign_in_log.removeHandler(warn_h)
    check("F9 a token that fails verification is refused, or served as anonymous and never silently",
          not problems, "; ".join(problems))

    # F10 (sign-in speed). main.py builds a new PyJWKClient per request, so its key cache is discarded.
    # Visitor sees: every signed-in search waits on a fetch to the sign-in provider, and the call blocks the
    # async middleware, so other visitors' requests stall too.
    pre("F10 the patched fetch ran for the valid request above", fetches[0] >= 1, fetches[0])
    fetches[0] = 0
    tok = token(300)
    served = [call(tok) for _ in range(3)]
    all_signed_in = all(s == (200, ["user_probe"]) for s in served)
    check("F10 three signed-in requests fetch the key set at most once, and each is served as the user",
          fetches[0] <= 1 and all_signed_in, "key set fetched %d times; served %r" % (fetches[0], served))

    # F11 (Hebrew quotes). bot._NON_WORD_RE = [^\w\s] turns Hebrew points (combining marks) into spaces, so a
    # quote whose points differ from Gill's is "verified" with no repair and no failure. Visitor sees: a Hebrew
    # word with wrong pointing inside a verified Gill quote. The string is synthetic and not a Hebrew word:
    # gimel+qamats, qof+patah, tet+sheva, written as escapes so no Hebrew is typed in this file.
    word = "\u05d2\u05b8\u05e7\u05b7\u05d8\u05b0"
    variant = word.replace("\u05b8", "\u05b7", 1)  # one point changed: qamats -> patah
    consonant = word.replace("\u05e7", "\u05db", 1)  # one letter changed: qof -> kaf
    diff = [(a, b) for a, b in zip(word, variant) if a != b]
    pre("F11 the variant differs by exactly one code point, a Hebrew point",
        len(word) == len(variant) and len(diff) == 1 and "\u0591" <= diff[0][0] <= "\u05c7"
        and "\u0591" <= diff[0][1] <= "\u05c7", [(hex(ord(a)), hex(ord(b))) for a, b in diff])

    def run(quote_word):
        src = ("The name %s is spoken of in the text, and it signifies the word as it stands in the place."
               % word)
        quote = "The name %s is spoken of in the text, and it signifies the word" % quote_word
        chunks = [{"verse_ref": "", "sentence_data": [{"sentence_id": "GENESIS_1_1_S01", "text": src}]}]
        by = bot._build_chunks_by_sid(chunks)
        ans = '"%s" [GENESIS_1_1_S01]' % quote
        out, repairs, fails = bot._repair_quotes_in_answer(ans, by)
        return out, ans, repairs, fails

    out, ans, repairs, fails = run(word)
    pre("F11 control: the identical quote verifies unchanged", out == ans and not repairs and not fails,
        (len(repairs), len(fails)))
    out, ans, repairs, fails = run(consonant)
    pre("F11 control: one changed consonant gives a repair or a failure", bool(repairs or fails),
        "no repair, no failure")
    out, ans, repairs, fails = run(variant)
    check("F11 a one-point variant is repaired to the source spelling or reported",
          (word in out and variant not in out) or bool(fails),
          "unchanged=%s repairs=%d failures=%d" % (out == ans, len(repairs), len(fails)))

    # F13 (verse hover, backend half). References the page underlines map to no book here, so the hover says
    # "Verse text not found". Census over Gill: 1/2 Chron. 631, Esth. 82, Levit. 70, Hagg. 33, Eccles. 18,
    # Nehem. 8, Philem. 4.
    pre("F13 Matt. v. 3 maps to MAT 5:3", bible_api.normalize_reference("Matt. v. 3") == ["MAT 5:3"],
        bible_api.normalize_reference("Matt. v. 3"))
    # The exact reference each must give (book code, chapter, verse); a map to the wrong book fails (BF-3).
    want = {"1 Chron. xvi. 8": ["1CH 16:8"], "2 Chron. vii. 14": ["2CH 7:14"], "Esth. iv. 16": ["EST 4:16"],
            "Levit. xvi. 8": ["LEV 16:8"], "Hagg. ii. 7": ["HAG 2:7"], "Eccles. xii. 1": ["ECC 12:1"],
            "Nehem. i. 1": ["NEH 1:1"], "Philem. i. 7": ["PHM 1:7"]}
    bad = ["%s -> %r" % (ref, bible_api.normalize_reference(ref)) for ref, exp in want.items()
           if bible_api.normalize_reference(ref) != exp]
    check("F13 every underlined spelling maps to its own book, chapter and verse", not bad, "; ".join(bad))

    if len(results["check"]) != EXPECTED_CHECKS or len(results["pre"]) != EXPECTED_PRES:
        print("wrong count: %d checks (expected %d), %d pres (expected %d)" % (
            len(results["check"]), EXPECTED_CHECKS, len(results["pre"]), EXPECTED_PRES))
        return 2
    if not all(ok for _, ok in results["pre"]):
        print("a PRE failed; not judged")
        return 2
    if events:
        print("note: network or subprocess events after import: " + "; ".join(events))
    return 0 if all(ok for _, ok in results["check"]) else 1


if __name__ == "__main__":
    tmp = tempfile.TemporaryDirectory()
    try:
        code = main(tmp.name)
    except BaseException:
        traceback.print_exc()
        print("unexpected exception; not judged")
        code = 2
    os.chdir(ROOT)
    tmp.cleanup()
    sys.exit(code)
