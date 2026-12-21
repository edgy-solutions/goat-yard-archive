// Tests for worker/subscribe.js and its route.  No packages needed:
//   node --test worker/subscribe.test.mjs   (run the file by name; count the tests)
// Kit is a fake fetch: no network call is made.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { handleSubscribe, forgetAvailability, KIT_BASE, BODY_MAX, OPEN_KEEP_MS, CLOSED_KEEP_MS } from "./subscribe.js";
import worker from "../worker.js";

const KEY = "test-key-not-real";
let calls, env, realFetch, kit;

function limiter(allow = true) {
  return { keys: [], async limit({ key }) { this.keys.push(key); return { success: allow }; } };
}

// kit: list of statuses for successive calls, or a function (n, url) => Response | throws.
function fakeFetch() {
  return async (url, init) => {
    const n = calls.length;
    calls.push({ url: String(url), init, body: init && init.body ? JSON.parse(init.body) : null });
    if (typeof kit === "function") return kit(n, String(url));
    const status = kit[n] ?? 500;
    // 204 carries no body (a Response with one would throw).
    return new Response(status === 204 ? null : JSON.stringify({ errors: ["PROVIDER_DETAIL secret-ish text"] }), { status });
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
  forgetAvailability();
  calls = [];
  kit = [201, 201];
  env = {
    LIST_PROVIDER: "kit",
    KIT_API_KEY: KEY,
    KIT_FORM_UPDATES: "1111",
    KIT_FORM_BACK_ONLINE: "2222",
    KIT_FORM_GATHERING: "3333",
    KIT_TAG_BACK_ONLINE_TOLD: "4444",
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
    kit = list === "back_online" ? [201, 204, 201] : [201, 201];
    const r = await handleSubscribe(post({ email: "reader@example.org", list }), env);
    assert.equal(r.status, 202, list);
    assert.equal(calls[calls.length - 1].url, KIT_BASE + `/v4/forms/${form}/subscribers`, list);
  }
});

test("the back_online list goes to its own form", async () => {
  kit = [201, 204, 201];
  const r = await handleSubscribe(post({ email: "reader@example.org", list: "back_online" }), env);
  assert.equal(r.status, 202);
  assert.equal(calls[2].url, KIT_BASE + "/v4/forms/2222/subscribers");
});

// --- Off the list after the "it is back" email, and back on it by signing up again (ruling 5009ec68b3f5cd8a).

const UNTAG = (email) => `${KIT_BASE}/v4/tags/4444/subscribers?email_address=${encodeURIComponent(email)}`;

test("told tag: a back_online sign-up removes the told tag by address, by DELETE, before the form add", async () => {
  kit = [201, 204, 201];
  const r = await handleSubscribe(post({ email: " a+b@example.org ", list: "back_online" }), env);
  assert.equal(r.status, 202);
  assert.deepEqual(await json(r), { status: "check_your_email" });
  assert.equal(calls.length, 3);
  assert.equal(calls[0].url, KIT_BASE + "/v4/subscribers");
  assert.equal(calls[1].url, UNTAG("a+b@example.org"));
  assert.ok(calls[1].url.endsWith("email_address=a%2Bb%40example.org"));
  assert.equal(calls[1].init.method, "DELETE");
  assert.equal(calls[1].init.body, undefined);
  assert.equal(calls[1].init.headers["X-Kit-Api-Key"], KEY);
  assert.equal("Authorization" in calls[1].init.headers, false);
  assert.equal(calls[2].url, KIT_BASE + "/v4/forms/2222/subscribers");
});

test("told tag: 404 from the removal (not tagged) still signs up", async () => {
  kit = [201, 404, 201];
  const r = await handleSubscribe(post({ email: "reader@example.org", list: "back_online" }), env);
  assert.equal(r.status, 202);
  assert.equal(calls.length, 3);
});

test("told tag: a removal Kit refuses or cannot do takes no address, adds nothing to the form", async () => {
  const cases = [
    [[201, 401], 503, "not_configured"],
    [[201, 403], 503, "not_configured"],
    [[201, 422], 503, "not_configured"],
    [[201, 429], 429, "slow_down"],
    [[201, 500], 503, "unavailable"],
    [[201, 200], 503, "unavailable"],
  ];
  for (const [statuses, http, word] of cases) {
    calls = [];
    kit = statuses;
    const r = await handleSubscribe(post({ email: "reader@example.org", list: "back_online" }), env);
    const text = await r.text();
    assert.equal(r.status, http, statuses.join(","));
    assert.deepEqual(JSON.parse(text), { status: word }, statuses.join(","));
    assert.equal(text.includes("PROVIDER_DETAIL"), false);
    assert.equal(calls.length, 2, "no form add after a failed removal");
  }
});

test("told tag: the updates list never touches it, and does not need it set", async () => {
  const r = await handleSubscribe(post({ email: "reader@example.org", list: "updates" }), { ...env, KIT_TAG_BACK_ONLINE_TOLD: undefined });
  assert.equal(r.status, 202);
  assert.equal(calls.length, 2);
  assert.equal(calls.some((c) => c.url.includes("/v4/tags")), false);
});

test("told tag: back_online without a usable tag setting is not_configured, with no call", async () => {
  for (const m of [{ KIT_TAG_BACK_ONLINE_TOLD: undefined }, { KIT_TAG_BACK_ONLINE_TOLD: "" }, { KIT_TAG_BACK_ONLINE_TOLD: "33/../x" }]) {
    calls = [];
    const r = await handleSubscribe(post({ email: "reader@example.org", list: "back_online" }), { ...env, ...m });
    assert.equal(r.status, 503, JSON.stringify(m));
    assert.deepEqual(await json(r), { status: "not_configured" });
    assert.equal(calls.length, 0);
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

test("PUT or DELETE: 405, no call", async () => {
  for (const method of ["PUT", "DELETE"]) {
    const r = await handleSubscribe(new Request("https://site.example/api/updates/subscribe", { method }), env);
    assert.equal(r.status, 405, method);
  }
  assert.equal(calls.length, 0);
});

// --- GET ?list=: is sign-up open?  (Chris, 2026-12-20: no box may accept an address that goes nowhere.)

function ask(list) {
  return new Request(`https://site.example/api/updates/subscribe?list=${encodeURIComponent(list)}`);
}
// Answers GET /v4/forms with `list`, and GET /v4/tags with `tagList` (the told tag 4444 by default).
function forms(list, status = 200, tagList = [{ id: 4444, name: "back_online_told" }], tagStatus = 200) {
  return (n, url) =>
    url.includes("/v4/tags")
      ? new Response(JSON.stringify({ tags: tagList, pagination: { has_next_page: false } }), { status: tagStatus })
      : new Response(JSON.stringify({ forms: list, pagination: { has_next_page: false } }), { status });
}
const FORM = (id, archived = false) => ({ id, name: "x", type: "embed", archived });

test("open only when every setting is present and Kit lists the form as active", async () => {
  kit = forms([FORM(9), FORM(2222)]);
  const r = await handleSubscribe(ask("back_online"), env, 1000);
  assert.equal(r.status, 200);
  assert.deepEqual(await json(r), { status: "open" });
  assert.equal(calls.length, 2);
  assert.equal(calls[0].url, `${KIT_BASE}/v4/forms?status=active&per_page=1000`);
  assert.equal(calls[1].url, `${KIT_BASE}/v4/tags?per_page=1000`);
  for (const c of calls) {
    assert.equal((c.init.method || "GET").toUpperCase(), "GET");
    assert.equal(c.init.headers["X-Kit-Api-Key"], KEY);
    assert.equal("Authorization" in c.init.headers, false);
  }
});

test("told tag: back_online is closed unless Kit lists the told tag", async () => {
  const cases = [
    ["tag not listed", forms([FORM(2222)], 200, [{ id: 9, name: "x" }])],
    ["id only as a prefix", forms([FORM(2222)], 200, [{ id: 44440, name: "x" }])],
    ["no tags field", (n, url) => new Response(url.includes("/v4/tags") ? "{}" : JSON.stringify({ forms: [FORM(2222)] }), { status: 200 })],
    ["tags not JSON", (n, url) => new Response(url.includes("/v4/tags") ? "<html>PROVIDER_DETAIL</html>" : JSON.stringify({ forms: [FORM(2222)] }), { status: 200 })],
    ["tags 401", forms([FORM(2222)], 200, [{ id: 4444 }], 401)],
    ["tags 500", forms([FORM(2222)], 200, [{ id: 4444 }], 500)],
    ["tags throws", (n, url) => { if (url.includes("/v4/tags")) throw new Error("PROVIDER_DETAIL"); return new Response(JSON.stringify({ forms: [FORM(2222)] })); }],
  ];
  for (const [name, k] of cases) {
    forgetAvailability();
    calls = [];
    kit = k;
    const text = await (await handleSubscribe(ask("back_online"), env, 1000)).text();
    assert.deepEqual(JSON.parse(text), { status: "closed" }, name);
    assert.equal(text.includes("PROVIDER_DETAIL"), false, name);
    assert.equal(calls.length, 2, name);
  }
});

test("closed with no Kit call when any setting is missing", async () => {
  const missing = [
    { LIST_PROVIDER: undefined },
    { LIST_PROVIDER: "other" },
    { KIT_API_KEY: undefined },
    { KIT_API_KEY: "" },
    { KIT_FORM_BACK_ONLINE: undefined },
    { KIT_FORM_BACK_ONLINE: "" },
    { KIT_FORM_BACK_ONLINE: "22/../x" },
    { KIT_TAG_BACK_ONLINE_TOLD: undefined },
    { KIT_TAG_BACK_ONLINE_TOLD: "" },
    { KIT_TAG_BACK_ONLINE_TOLD: "33/../x" },
    { SUBSCRIBE_LIMITER: undefined },
  ];
  kit = forms([FORM(2222)]);
  for (const m of missing) {
    forgetAvailability();
    calls = [];
    const r = await handleSubscribe(ask("back_online"), { ...env, ...m }, 1000);
    assert.equal(r.status, 200, JSON.stringify(m));
    assert.deepEqual(await json(r), { status: "closed" }, JSON.stringify(m));
    assert.equal(calls.length, 0, JSON.stringify(m));
  }
});

test("closed when the form is not among Kit's active forms, or Kit refuses, fails or times out", async () => {
  const cases = [
    ["no such form", forms([FORM(9), FORM(1111)])],
    ["form archived", forms([FORM(2222, true)])],
    ["id only as a prefix", forms([FORM(22220)])],
    ["no forms field", () => new Response("{}", { status: 200 })],
    ["not JSON", () => new Response("<html>PROVIDER_DETAIL</html>", { status: 200 })],
    ["401", forms([FORM(2222)], 401)],
    ["429", forms([FORM(2222)], 429)],
    ["500", forms([FORM(2222)], 500)],
    ["throws", () => { throw new Error("PROVIDER_DETAIL timeout"); }],
  ];
  for (const [name, k] of cases) {
    forgetAvailability();
    calls = [];
    kit = k;
    const r = await handleSubscribe(ask("back_online"), env, 1000);
    const text = await r.text();
    assert.equal(r.status, 200, name);
    assert.deepEqual(JSON.parse(text), { status: "closed" }, name);
    assert.equal(text.includes("PROVIDER_DETAIL"), false, name);
    assert.equal(calls.length, 1, name);
  }
});

test("each list is checked against its own form", async () => {
  const own = { updates: 1111, back_online: 2222, gathering: 3333 };
  for (const [list, id] of Object.entries(own)) {
    forgetAvailability();
    kit = forms([FORM(id)]);
    for (const asked of Object.keys(own)) {
      const want = asked === list ? "open" : "closed";
      assert.deepEqual(await json(await handleSubscribe(ask(asked), env, 1000)), { status: want }, `${list} open; ${asked}`);
    }
  }
  forgetAvailability();
  calls = [];
  const noTag = { ...env, KIT_TAG_BACK_ONLINE_TOLD: undefined };
  for (const list of ["updates", "gathering"]) {
    forgetAvailability();
    calls = [];
    kit = forms([FORM(own[list])]);
    assert.deepEqual(await json(await handleSubscribe(ask(list), noTag, 1000)), { status: "open" }, `${list} needs no tag`);
    assert.equal(calls.length, 1, `${list} asks for forms only`);
  }
});

test("an unknown list: 400 invalid_request, no call", async () => {
  for (const list of ["", "other", "updates,back_online"]) {
    const r = await handleSubscribe(ask(list), env, 1000);
    assert.equal(r.status, 400, list);
    assert.deepEqual(await json(r), { status: "invalid_request" });
  }
  const bare = await handleSubscribe(new Request("https://site.example/api/updates/subscribe"), env, 1000);
  assert.equal(bare.status, 400);
  assert.equal(calls.length, 0);
});

test("the answer is kept: open for OPEN_KEEP_MS, closed for CLOSED_KEEP_MS, then asked again", async () => {
  kit = forms([FORM(2222)]);
  await handleSubscribe(ask("back_online"), env, 0);
  await handleSubscribe(ask("back_online"), env, OPEN_KEEP_MS - 1);
  assert.equal(calls.length, 2, "kept while open (forms and tags asked once)");
  kit = forms([]);
  const r = await handleSubscribe(ask("back_online"), env, OPEN_KEEP_MS);
  assert.deepEqual(await json(r), { status: "closed" }, "asked again after OPEN_KEEP_MS");
  assert.equal(calls.length, 3);
  kit = forms([FORM(2222)]);
  await handleSubscribe(ask("back_online"), env, OPEN_KEEP_MS + CLOSED_KEEP_MS - 1);
  assert.equal(calls.length, 3, "kept while closed");
  const again = await handleSubscribe(ask("back_online"), env, OPEN_KEEP_MS + CLOSED_KEEP_MS);
  assert.deepEqual(await json(again), { status: "open" });
  assert.equal(calls.length, 5);
  assert.ok(CLOSED_KEEP_MS < OPEN_KEEP_MS);
});

test("the GET answer is not cached by the browser", async () => {
  kit = forms([FORM(2222)]);
  const r = await handleSubscribe(ask("back_online"), env, 1000);
  assert.equal(r.headers.get("Cache-Control"), "no-store");
});

test("the Worker routes GET /api/updates/subscribe here, not to the tunnel", async () => {
  kit = forms([FORM(2222)]);
  const r = await worker.fetch(ask("back_online"), { ...env, TUNNEL_HOST: "tunnel.example.invalid" }, {});
  assert.deepEqual(await json(r), { status: "open" });
  assert.equal(calls.some((c) => c.url.includes("tunnel.example.invalid")), false);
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
