// Tests for frontend/src/searchRequest.ts: the four-second sign-in wait (Chris, 2026-12-20).
//   node --test frontend/test/searchRequest.test.mjs   (run the file by name; count the tests)
// Node 22 strips the types from the .ts module.  No network: fetch and getToken are fakes.
// Times are shortened (the wait is a parameter); one test checks the real default is four seconds.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { tokenWithin, sendSearch, SIGN_IN_WAIT_MS, SEARCH_TIMEOUT_MS } from "../src/searchRequest.ts";

const never = () => new Promise(() => {});
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const WAIT = 120; // a shortened sign-in wait for the tests
const SLACK = 60; // timer tolerance

test("the sign-in wait is four seconds and inside the search timeout", () => {
  assert.equal(SIGN_IN_WAIT_MS, 4000);
  assert.ok(SEARCH_TIMEOUT_MS > SIGN_IN_WAIT_MS);
});

test("tokenWithin: sign-in that never answers gives null after the wait, not before", async () => {
  const t0 = Date.now();
  const token = await tokenWithin(never, WAIT);
  const took = Date.now() - t0;
  assert.equal(token, null);
  assert.ok(took >= WAIT - 5, `took ${took}ms, before the wait`);
  assert.ok(took < WAIT + SLACK, `took ${took}ms, well past the wait`);
});

test("tokenWithin: a quick token is returned at once; rejects, throws, null and empty give null", async () => {
  const t0 = Date.now();
  assert.equal(await tokenWithin(async () => "tok-1", WAIT), "tok-1");
  assert.ok(Date.now() - t0 < WAIT / 2, "did not wait out the timer");
  assert.equal(await tokenWithin(() => Promise.reject(new Error("clerk")), WAIT), null);
  assert.equal(await tokenWithin(() => { throw new Error("sync"); }, WAIT), null);
  assert.equal(await tokenWithin(async () => null, WAIT), null);
  assert.equal(await tokenWithin(async () => "", WAIT), null);
  assert.equal(await tokenWithin(async () => 42, WAIT), null);
});

test("tokenWithin: sign-in that loads late gives null now, and the token from then on", async () => {
  let loaded = false;
  let wake;
  const loadedAt = new Promise((r) => { wake = r; });
  // Like Clerk's getToken: waits until Clerk has loaded, then answers.
  const getToken = async () => { if (!loaded) await loadedAt; return "tok-late"; };
  assert.equal(await tokenWithin(getToken, WAIT), null, "first search goes ahead signed out");
  loaded = true;
  wake();
  await sleep(5);
  assert.equal(await tokenWithin(getToken, WAIT), "tok-late", "the next search is signed in");
});

function recorder(response = new Response("{}", { status: 200 })) {
  const calls = [];
  const fetchFn = (input, init) => { calls.push({ input, init, at: Date.now() }); return Promise.resolve(response); };
  return { calls, fetchFn };
}

test("sendSearch: sign-in never answers -> the request is sent once, within the wait, signed out", async () => {
  const { calls, fetchFn } = recorder();
  const signal = new AbortController().signal;
  const t0 = Date.now();
  const res = await sendSearch("Who was Melchizedek?", { getToken: never, fetchFn, signal, signInWaitMs: WAIT });
  assert.equal(res.status, 200);
  assert.equal(calls.length, 1);
  const c = calls[0];
  assert.ok(c.at - t0 < WAIT + SLACK, `sent after ${c.at - t0}ms`);
  assert.equal(c.input, "/api/search");
  assert.equal(c.init.method, "POST");
  assert.deepEqual(JSON.parse(c.init.body), { query: "Who was Melchizedek?" });
  assert.ok(!("Authorization" in c.init.headers), "no Authorization header when signed out");
  assert.equal(c.init.headers["Content-Type"], "application/json");
  assert.equal(c.init.signal, signal, "the fetch carries the caller's abort signal");
});

test("sendSearch: a token gives a Bearer header and no wait", async () => {
  const { calls, fetchFn } = recorder();
  const t0 = Date.now();
  await sendSearch("q", { getToken: async () => "tok-2", fetchFn, signal: new AbortController().signal, signInWaitMs: WAIT });
  assert.equal(calls[0].init.headers.Authorization, "Bearer tok-2");
  assert.ok(calls[0].at - t0 < WAIT / 2);
});

// The property Chris asked for: a search is never left with loading dots and no request sent.
// This drives sendSearch the way App.tsx's handleSearch does (loading on, an abort timer, loading off
// in finally) with the worst case: sign-in never answers AND the network never answers, even to the
// abort.  The request must go out within the wait, and loading must end by the timeout.
async function handleSearchLike({ getToken, fetchFn, timeoutMs, waitMs }) {
  const state = { loading: true, error: null };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const done = (async () => {
    try {
      await sendSearch("q", { getToken, fetchFn, signal: controller.signal, signInWaitMs: waitMs });
    } catch (e) {
      state.error = e;
    } finally {
      clearTimeout(timer);
      state.loading = false;
    }
  })();
  return { state, done };
}

test("never loading with no request sent: sign-in and network both hang, fetch ignores the abort", async () => {
  const sent = [];
  const deafFetch = (input, init) => { sent.push(Date.now()); return never(); }; // ignores init.signal
  const TIMEOUT = 300;
  const t0 = Date.now();
  const { state, done } = await handleSearchLike({ getToken: never, fetchFn: deafFetch, timeoutMs: TIMEOUT, waitMs: WAIT });
  await sleep(WAIT + 20);
  assert.equal(sent.length, 1, "the request was sent by the end of the sign-in wait");
  assert.ok(state.loading, "still loading while the request is out");
  await Promise.race([done, sleep(TIMEOUT + SLACK)]);
  assert.equal(state.loading, false, `still loading ${Date.now() - t0}ms in, past the ${TIMEOUT}ms timeout`);
  assert.equal(state.error?.name, "AbortError");
  assert.equal(sent.length, 1, "sent exactly once");
});

test("never loading with no request sent: the timeout falls inside the sign-in wait", async () => {
  // A timeout shorter than the wait (not the shipped numbers, but the bound must hold anyway).
  const sent = [];
  const fetchFn = () => { sent.push(1); return never(); };
  const { state, done } = await handleSearchLike({ getToken: never, fetchFn, timeoutMs: 50, waitMs: 1000 });
  await Promise.race([done, sleep(50 + SLACK)]);
  assert.equal(state.loading, false, "loading ended at the timeout, though sign-in never answered");
  assert.equal(state.error?.name, "AbortError");
  await sleep(1000);
  assert.equal(sent.length, 0, "an aborted search sends nothing afterwards");
});

test("App.tsx sends searches through sendSearch with the abort timer, and clears loading in finally", () => {
  const src = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");
  assert.ok(src.includes("sendSearch("), "App.tsx calls sendSearch");
  assert.ok(!src.includes("await getToken("), "no unbounded getToken wait left in App.tsx");
  assert.ok(!/fetch\(\s*['"`]\/api\/search/.test(src), "no direct fetch of /api/search");
  assert.match(src, /setTimeout\(\(\) => controller\.abort\(\), SEARCH_TIMEOUT_MS\)/);
  const handle = src.slice(src.indexOf("const handleSearch"), src.indexOf("const handleSearch") + 6000);
  assert.match(handle, /finally\s*\{[^}]*setLoading\(false\)/, "loading is cleared in finally");
  assert.match(handle, /signal: controller\.signal/);
});
