// The requests to the home cluster, driven through the Worker's own entry point with a fake fetch.
// No network: every host is .invalid and every token value is invented.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import worker from "../worker.js";

const SITE = "https://site.example.invalid";
const BACKEND = "backend.example.invalid";
const HOOK = "https://hooks.example.invalid/feedback";
const ID = "invented-id-1111";
const SECRET = "invented-secret-2222";
const TOKEN = { ORIGIN_ACCESS_ID: ID, ORIGIN_ACCESS_SECRET: SECRET };
const VISITOR = {
  "cf-access-client-id": "visitor-id",
  "CF-Access-Client-Secret": "visitor-secret",
  "cf-access-token": "visitor-token",
  "Cf-Access-Jwt-Assertion": "visitor-jwt",
};

function makeEnv(extra = {}) {
  const statement = { bind: () => ({ run: async () => ({}) }) };
  return {
    TUNNEL_HOST: BACKEND,
    FEEDBACK_DB: { prepare: () => statement },
    FEEDBACK_LIMITER: { limit: async () => ({ success: true }) },
    SLACK_FEEDBACK_WEBHOOK_URL: HOOK,
    ASSETS: { fetch: async () => new Response("asset") },
    ...extra,
  };
}

// Runs `fn` with a fake fetch and a captured console.error.  Each call is recorded as it would be sent,
// whether it was made with a Request or with an address and `init`.
async function withFetch(answer, fn) {
  const calls = [];
  const logs = [];
  const realFetch = globalThis.fetch;
  const realError = console.error;
  globalThis.fetch = async (input, init) => {
    const request = new Request(input, init);
    calls.push({
      url: request.url,
      method: request.method,
      headers: request.headers,
      redirect: request.redirect,
      body: await request.clone().text(),
    });
    return answer(request);
  };
  console.error = (...args) => logs.push(args.join(" "));
  try {
    await fn({ calls, logs });
  } finally {
    globalThis.fetch = realFetch;
    console.error = realError;
  }
}

async function send(env, request) {
  const waits = [];
  const res = await worker.fetch(request, env, { waitUntil: (p) => waits.push(p) });
  await Promise.all(waits);
  return res;
}

function post(path, body, headers = {}) {
  return new Request(SITE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "CF-Connecting-IP": "192.0.2.1", ...headers },
    body: JSON.stringify(body),
  });
}

const get = (path, headers = {}) => new Request(SITE + path, { headers });

// The three places that call the home cluster: the forward, the report's score and the "Helpful" score.
async function allThree(env, headers = {}) {
  await send(env, post("/api/search?q=grace&n=2", { q: "forwarded body" }, headers));
  await send(env, post("/api/feedback", { issue_type: "gill_text", comment: "c", context: "answer", trace_id: "t-1" }, headers));
  await send(env, post("/api/feedback", { issue_type: "positive_feedback", trace_id: "t-2" }, headers));
}

const toBackend = (calls) => calls.filter((c) => new URL(c.url).hostname === BACKEND);
const ok = () => new Response("{}", { headers: { "Content-Type": "application/json" } });

test("a: all three calls send both token headers when both are set", async () => {
  await withFetch(ok, async ({ calls }) => {
    await allThree(makeEnv(TOKEN));
    const origin = toBackend(calls);
    assert.equal(origin.length, 3);
    for (const c of origin) {
      assert.equal(c.headers.get("CF-Access-Client-Id"), ID, c.url);
      assert.equal(c.headers.get("CF-Access-Client-Secret"), SECRET, c.url);
    }
    const [forward, report, helpful] = origin;
    assert.equal(forward.method, "POST");
    assert.equal(forward.url, `https://${BACKEND}/api/search?q=grace&n=2`);
    assert.deepEqual(JSON.parse(forward.body), { q: "forwarded body" });
    assert.equal(JSON.parse(report.body).trace_id, "t-1");
    assert.equal(JSON.parse(helpful.body).trace_id, "t-2");
    for (const c of [report, helpful]) assert.equal(c.headers.get("Content-Type"), "application/json");
  });
});

test("b: neither token header is sent when only one or none is set", async () => {
  for (const extra of [{}, { ORIGIN_ACCESS_ID: ID }, { ORIGIN_ACCESS_SECRET: SECRET }]) {
    await withFetch(ok, async ({ calls }) => {
      await allThree(makeEnv(extra));
      const origin = toBackend(calls);
      assert.equal(origin.length, 3);
      for (const c of origin) {
        assert.equal(c.headers.get("CF-Access-Client-Id"), null, c.url);
        assert.equal(c.headers.get("CF-Access-Client-Secret"), null, c.url);
      }
    });
  }
});

test("c: a visitor's own cf-access headers never reach the origin", async () => {
  for (const extra of [{}, TOKEN]) {
    await withFetch(ok, async ({ calls }) => {
      await allThree(makeEnv(extra), VISITOR);
      const origin = toBackend(calls);
      assert.equal(origin.length, 3);
      for (const c of origin) {
        for (const value of [...c.headers.values()]) assert.doesNotMatch(value, /visitor-/, c.url);
        assert.equal(c.headers.get("cf-access-token"), null);
        assert.equal(c.headers.get("cf-access-jwt-assertion"), null);
      }
    });
  }
});

test("d: the Slack call carries no cf-access header", async () => {
  await withFetch(ok, async ({ calls }) => {
    await allThree(makeEnv(TOKEN), VISITOR);
    const slack = calls.filter((c) => c.url === HOOK);
    assert.equal(slack.length, 1);
    assert.deepEqual([...slack[0].headers.keys()].filter((k) => k.startsWith("cf-access-")), []);
  });
});

const MARK = "ORIGINAL-PAGE-BODY";
const answer = (status, type, body, headers = {}) =>
  () => new Response(body, { status, headers: { ...(type ? { "Content-Type": type } : {}), ...headers } });

test("e: a refusal or a sign-in page is shown to the visitor as unavailable", async () => {
  const cookie = { "Set-Cookie": "CF_Authorization=invented; Path=/" };
  const cases = {
    "302 to the team's sign-in": answer(302, null, MARK, { ...cookie, Location: "https://team.cloudflareaccess.com/cdn-cgi/access/login/x" }),
    "302 to a sign-in path on a custom host": answer(302, null, MARK, { ...cookie, Location: "https://login.example.invalid/cdn-cgi/access/login/x" }),
    "401 JSON": answer(401, "application/json", JSON.stringify({ detail: MARK }), cookie),
    "403 HTML": answer(403, "text/html", `<p>${MARK}</p>`, cookie),
    "403 JSON without detail": answer(403, "application/json", JSON.stringify({ message: MARK }), cookie),
    "403 broken JSON": answer(403, "application/json", `{"detail": "${MARK}`, cookie),
    "200 HTML": answer(200, "text/html; charset=utf-8", `<p>${MARK}</p>`, cookie),
  };
  for (const [name, respond] of Object.entries(cases)) {
    await withFetch(respond, async () => {
      const res = await send(makeEnv(TOKEN), get("/api/books"));
      assert.equal(res.status, 503, name);
      assert.equal(res.headers.get("Cache-Control"), "no-store", name);
      assert.equal(res.headers.get("Location"), null, name);
      assert.equal(res.headers.get("Set-Cookie"), null, name);
      const text = await res.text();
      assert.deepEqual(JSON.parse(text), { error: "unavailable" }, name);
      assert.ok(!text.includes(MARK), name);
    });
  }
});

test("f: the backend's own answers pass through unchanged", async () => {
  const png = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 0, 255]);
  const cases = [
    [200, "application/json", '{"a":1}'],
    [200, "image/png", png],
    [304, null, null],
    [404, "application/json", '{"detail":"Not Found"}'],
    [404, "application/xml", "<Error/>"],
    [307, null, null, { Location: `${SITE}/api/books` }],
    [403, "application/json", '{"detail":"not allowed"}'],
    [500, "text/html", "<p>error</p>"],
  ];
  for (const [status, type, body, headers = {}] of cases) {
    const name = `${status} ${type}`;
    await withFetch(answer(status, type, body, headers), async ({ logs }) => {
      const res = await send(makeEnv(TOKEN), get("/api/books/"));
      assert.equal(res.status, status, name);
      assert.equal(res.headers.get("Content-Type"), type, name);
      assert.equal(res.headers.get("Location"), headers.Location ?? null, name);
      const expected = body === null ? new Uint8Array() : new Uint8Array(await new Response(body).arrayBuffer());
      assert.deepEqual(new Uint8Array(await res.arrayBuffer()), expected, name);
      assert.deepEqual(logs, [], name);
    });
  }
});

test("g: a cookie from the origin does not reach the visitor, other headers do", async () => {
  const respond = answer(200, "application/json", "{}", { "Set-Cookie": "CF_Authorization=invented", "X-Kept": "yes" });
  await withFetch(respond, async () => {
    const res = await send(makeEnv(TOKEN), get("/api/books"));
    assert.equal(res.status, 200);
    assert.equal(res.headers.get("Set-Cookie"), null);
    assert.equal(res.headers.get("X-Kept"), "yes");
  });
});

test("h: all three calls are made without following redirects", async () => {
  await withFetch(ok, async ({ calls }) => {
    await allThree(makeEnv(TOKEN));
    const origin = toBackend(calls);
    assert.equal(origin.length, 3);
    for (const c of origin) assert.equal(c.redirect, "manual", c.url);
  });
});

test("i: the log line for a refusal holds neither token value", async () => {
  await withFetch(answer(401, "text/plain", "no"), async ({ logs }) => {
    await allThree(makeEnv(TOKEN));
    const lines = logs.filter((l) => l.startsWith("origin:"));
    assert.equal(lines.length, 3);
    for (const l of lines) assert.equal(l, "origin: request refused 401, access token set");
    for (const l of logs) assert.ok(!l.includes(ID) && !l.includes(SECRET));
  });
  await withFetch(answer(401, "text/plain", "no"), async ({ logs }) => {
    await send(makeEnv(), get("/api/books"));
    assert.deepEqual(logs, ["origin: request refused 401, access token not set"]);
  });
});

test("j: no source line passes a backend address to a bare fetch", () => {
  const call = /\b(originFetch|fetch)\([^\n]*(?:TUNNEL_HOST|tunnelUrl)/g;
  const names = ["../worker.js", "./feedback.js"].flatMap((file) =>
    [...readFileSync(new URL(file, import.meta.url), "utf8").matchAll(call)].map((m) => m[1]));
  assert.equal(names.filter((n) => n === "originFetch").length, 3, "the pattern finds the three calls");
  assert.deepEqual(names.filter((n) => n === "fetch"), []);
});
