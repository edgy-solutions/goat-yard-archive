"""A fake Ollama on 127.0.0.1 for an offline run of time_f19_b4.py (inside unshare -rn only).

argv: PORT MODE. MODE: ok | ok_backlog5 | slow_canary | drop_digest | change_version | fail_embeds | tags_500 | canary_500
      | echo_addr (CF-B2: the address inside a model name and a details field the server returns)
      | version_not_json | duration_str (CX: malformed replies must be run faults, exit 2)
Embeddings are hash-derived (24 dims), so old and new see the same vector for the same text.
Each /api/embed sleeps 5 ms (holding the request), so concurrent requests overlap.
"""
import hashlib
import json
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, MODE = int(sys.argv[1]), sys.argv[2]
STATE = {"version_calls": 0, "posts": 0}
LOCK = threading.Lock()


def vec(text):
    r = random.Random(hashlib.sha256(text.encode()).digest())
    return [r.gauss(0, 1) for _ in range(24)]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/version":
            with LOCK:
                STATE["version_calls"] += 1
                n = STATE["version_calls"]
            if MODE == "version_not_json":
                # CX: a reply that is not JSON must be a run fault (exit 2), not a traceback with exit 1
                b = b"<html>not json</html>"
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            v = "0.40.16" if (MODE != "change_version" or n == 1) else "0.40.17"
            return self.send({"version": v})
        if self.path == "/api/tags":
            if MODE == "tags_500":
                return self.send({"error": "boom"}, 500)
            models = [] if MODE == "drop_digest" else [
                {"name": "qwen3-embedding:latest", "model": "qwen3-embedding:latest", "digest": "f" * 64,
                 "details": {"parameter_size": "fake"}}]
            if MODE == "echo_addr":
                models[0]["details"]["family"] = "via http://127.0.0.1:%d/api" % PORT
            return self.send({"models": models})
        if self.path == "/api/ps":
            models = [{"name": "qwen3-embedding:latest", "digest": "f" * 64}]
            if MODE == "echo_addr":
                models += [{"name": "other@127.0.0.1:%d" % PORT, "digest": "e" * 64},
                           {"name": "host 127.0.0.1 only", "digest": "d" * 64}]
            return self.send({"models": models})
        self.send({"error": "no"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(n))
        if self.path != "/api/embed":
            return self.send({"error": "no"}, 404)
        text = body["input"][0]
        time.sleep(0.005)
        with LOCK:
            STATE["posts"] += 1
            k = STATE["posts"]
        if MODE == "fail_embeds" and k > 6 and k % 4 == 0:
            return self.send({"error": "boom"}, 500)
        canary = "nonce" in text
        if canary and MODE == "canary_500":
            return self.send({"error": "boom"}, 500)
        toks = len(text.split())
        total = int(1e9 * (10.0 if (canary and MODE == "slow_canary") else 0.01))
        if MODE == "duration_str":
            total = "ten"  # CX: a string duration must be a run fault (exit 2)
        self.send({"embeddings": [vec(text)], "total_duration": total, "load_duration": 0,
                   "prompt_eval_count": toks})


class Big(ThreadingHTTPServer):
    request_queue_size = 128


(ThreadingHTTPServer if MODE == "ok_backlog5" else Big)(("127.0.0.1", PORT), H).serve_forever()
