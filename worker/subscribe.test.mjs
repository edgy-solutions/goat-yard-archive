// Tests for worker/subscribe.js and its route.  No packages needed:
//   node --test worker/subscribe.test.mjs   (run the file by name; count the tests)
// Kit is a fake fetch: no network call is made.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { handleSubscribe, KIT_BASE, BODY_MAX } from "./subscribe.js";
import worker from "../worker.js";

const KEY = "test-key-not-real";
let calls, env, realFetch, kit;

function limiter(allow = true) {
  return { keys: [], async limit({ key }) { this.keys.push(key); return { success: allow }; } };
}

// kit: list of statuses for successive calls, or a function (n) => Response | throws.
function fakeFetch() {
  return async (url, init) => {
    const n = calls.length;
    calls.push({ url: String(url), init, body: init && init.body ? JSON.parse(init.body) : null });
    if (typeof kit === "function") return kit(n);
    const status = kit[n] ?? 500;
    return new Response(JSON.stringify({ errors: ["PROVIDER_DETAIL secret-ish text"] }), { status });
  };
}

function post(body, headers = {}) {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return new Request("https://site.example/api/updates/subscribe", {
    method: "POST",
    headers: { "Content-Type": "application/json", "CF-Connecting-IP": "192.0.2.1", ...headers },
    body: text,
  });
}

async function json(r) {
  return JSON.parse(await r.text());
}

beforeEach(() => {
  calls = [];
  kit = [201, 201];
  env = {
    LIST_PROVIDER: "kit",
    KIT_API_KEY: KEY,
    KIT_FORM_UPDATES: "1111",
    KIT_FORM_BACK_ONLINE: "2222",
    KIT_FORM_GATHERING: "3333",
    SUBSCRIBE_LIMITER: limiter(true),
  };
  realFetch = globalThis.fetch;
  globalThis.fetch = fakeFetch();
});
afterEach(() => {
  globalThis.fetch = realFetch;
});

test("sign-up: subscriber created inactive, then added to the list's form; 202 check_your_email", async () => {
  const r = await handleSubscribe(post({ email: "  reader@example.org ", list: "updates" }), env);
  assert.equal(r.status, 202);
  assert.deepEqual(await json(r), { status: "check_your_email" });
  assert.equal(calls.length, 2);
  assert.equal(calls[0].url, KIT_BASE + "/v4/subscribers");
  assert.deepEqual(calls[0].body, { email_address: "reader@example.org", state: "inactive" });
  assert.equal(calls[1].url, KIT_BASE + "/v4/forms/1111/subscribers");
  assert.deepEqual(calls[1].body, { email_address: "reader@example.org" });
  assert.deepEqual(env.SUBSCRIBE_LIMITER.keys, ["192.0.2.1"]);
});

test("each list goes to its own form", async () => {
  for (const [list, form] of [["updates", "1111"], ["back_online", "2222"], ["gathering", "3333"]]) {
    calls = [];
    const r = await handleSubscribe(post({ email: "reader@example.org", list }), env);
    assert.equal(r.status, 202, list);
    assert.equal(calls[1].url, KIT_BASE + `/v4/forms/${form}/subscribers`, list);
  }
});

test("the key is sent only in X-Kit-Api-Key, never as Authorization, never in a reply", async () => {
  const r = await handleSubscribe(post({ email: "reader@example.org", list: "updates" }), env);
  for (const c of calls) {
    assert.equal(c.init.headers["X-Kit-Api-Key"], KEY);
    assert.equal(Object.keys(c.init.headers).some((h) => h.toLowerCase() === "authorization"), false);
    assert.equal(c.url.includes(KEY), false);
    assert.equal(c.init.body.includes(KEY), false);
  }
  assert.equal((await r.text()).includes(KEY), false);
});

test("already on the form (200) is still check_your_email", async () => {
  kit = [200, 200];
  const r = await handleSubscribe(post({ email: "reader@example.org", list: "updates" }), env);
  assert.equal(r.status, 202);
});

test("malformed address: 400 invalid_email, no call, no rate-limit spend", async () => {
  for (const email of ["", "no-at-sign", "a@b", "<x>@example.org", 42, null]) {
    calls = [];
    env.SUBSCRIBE_LIMITER = limiter(true);
    const r = await handleSubscribe(post({ email, list: "updates" }), env);
    assert.equal(r.status, 400, String(email));
    assert.deepEqual(await json(r), { status: "invalid_email" });
    assert.equal(calls.length, 0);
    assert.equal(env.SUBSCRIBE_LIMITER.keys.length, 0);
  }
});

test("unknown list, non-JSON, non-object or oversized body: 400 invalid_request, no call", async () => {
  const bodies = [
    { email: "reader@example.org", list: "everything" },
    { email: "reader@example.org" },
    { email: "reader@example.org", list: "constructor" },
    { email: "reader@example.org", list: "toString" },
    "not json",
    "[1,2]",
    "null",
    JSON.stringify({ email: "reader@example.org", list: "updates", pad: "x".repeat(BODY_MAX) }),
  ];
  for (const b of bodies) {
    const r = await handleSubscribe(post(b), env);
    assert.equal(r.status, 400);
    assert.deepEqual(await json(r), { status: "invalid_request" });
  }
  assert.equal(calls.length, 0);
});

test("missing settings: 503 not_configured and no call", async () => {
  const missing = [
    { LIST_PROVIDER: undefined },
    { LIST_PROVIDER: "other" },
    { KIT_API_KEY: undefined },
    { KIT_API_KEY: "" },
    { KIT_FORM_UPDATES: "" },
    { KIT_FORM_UPDATES: "11/../x" },
    { KIT_FORM_UPDATES: "constructor" },
    { SUBSCRIBE_LIMITER: undefined },
  ];
  for (const m of missing) {
    calls = [];
    const r = await handleSubscribe(post({ email: "reader@example.org", list: "updates" }), { ...env, ...m });
    assert.equal(r.status, 503, JSON.stringify(m));
    assert.deepEqual(await json(r), { status: "not_configured" });
    assert.equal(calls.length, 0);
  }
});

test("our rate limit: 429 slow_down, no call", async () => {
  env.SUBSCRIBE_LIMITER = limiter(false);
  const r = await handleSubscribe(post({ email: "reader@example.org", list: "updates" }), env);
  assert.equal(r.status, 429);
  assert.deepEqual(await json(r), { status: "slow_down" });
  assert.equal(calls.length, 0);
});

test("Kit replies map to our words and never pass Kit's text", async () => {
  const cases = [
    [[401], 503, "not_configured"],
    [[403], 503, "not_configured"],
    [[422], 400, "invalid_email"],
    [[429], 429, "slow_down"],
    [[500], 503, "unavailable"],
    [[201, 404], 503, "not_configured"],
    [[201, 422], 503, "not_configured"],
    [[201, 401], 503, "not_configured"],
    [[201, 429], 429, "slow_down"],
    [[201, 502], 503, "unavailable"],
  ];
  for (const [statuses, http, word] of cases) {
    calls = [];
    kit = statuses;
    const r = await handleSubscribe(post({ email: "reader@example.org", list: "updates" }), env);
    const text = await r.text();
    assert.equal(r.status, http, statuses.join(","));
    assert.deepEqual(JSON.parse(text), { status: word });
    assert.equal(text.includes("PROVIDER_DETAIL"), false);
    assert.equal(calls.length, statuses.length, "stops at the first refusal");
  }
});

test("Kit unreachable (fetch throws): 503 unavailable, exception text not passed", async () => {
  kit = () => {
    throw new Error("PROVIDER_DETAIL network");
  };
  const r = await handleSubscribe(post({ email: "reader@example.org", list: "updates" }), env);
  const text = await r.text();
  assert.equal(r.status, 503);
  assert.deepEqual(JSON.parse(text), { status: "unavailable" });
  assert.equal(text.includes("PROVIDER_DETAIL"), false);
});

test("GET: 405, no call", async () => {
  const r = await handleSubscribe(new Request("https://site.example/api/updates/subscribe"), env);
  assert.equal(r.status, 405);
  assert.equal(calls.length, 0);
});

test("the Worker routes /api/updates/subscribe here, not to the tunnel", async () => {
  const r = await worker.fetch(post({ email: "reader@example.org", list: "updates" }), { ...env, TUNNEL_HOST: "tunnel.example.invalid" }, {});
  assert.equal(r.status, 202);
  assert.equal(calls.some((c) => c.url.includes("tunnel.example.invalid")), false);
});

test("a list whose form is unset is not configured, while the others still work", async () => {
  env.KIT_FORM_GATHERING = "";
  let r = await handleSubscribe(post({ email: "reader@example.org", list: "gathering" }), env);
  assert.equal(r.status, 503);
  assert.deepEqual(await json(r), { status: "not_configured" });
  assert.equal(calls.length, 0);
  r = await handleSubscribe(post({ email: "reader@example.org", list: "updates" }), env);
  assert.equal(r.status, 202);
});
