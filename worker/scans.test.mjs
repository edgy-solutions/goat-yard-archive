// Tests for what the Worker serves under /scans: page scans and the three
// portraits, read only.  No packages needed:
//   node --test worker/scans.test.mjs
// Every outside service is a fake: no network call is made.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import worker from "../worker.js";

const SITE = "https://site.example.invalid";
const BACKEND = "backend.example.invalid";
let calls, assetCalls, env, realFetch;

beforeEach(() => {
  calls = [];
  assetCalls = [];
  realFetch = globalThis.fetch;
  globalThis.fetch = async (request) => {
    calls.push(request);
    return new Response("picture-bytes", { status: 206 });
  };
  env = {
    TUNNEL_HOST: BACKEND,
    ASSETS: {
      fetch: async (request) => {
        assetCalls.push(request);
        return new Response("asset", { status: 200 });
      },
    },
  };
});
afterEach(() => {
  globalThis.fetch = realFetch;
});

const send = (path, init) => worker.fetch(new Request(SITE + path, init), env, {});

const SERVED = [
  "vol1_page1_image1.png",
  "vol7_page133_image7.png",
  "vol7_page133_image1.png",
  "vol1_page960_image1.png",
  "vol1_page1_image1.jpeg",
  "gill1.png",
  "gill2.png",
  "gill3.png",
];

const OTHER = [
  "/scans",
  "/scans/",
  "/scans//",
  "/scans/%2e/",
  "/scans/?x=1",
  "/scans/other.txt",
  "/scans/gill4.png",
  "/scans/gill1.png/",
  "/scans/gill1.PNG",
  "/scans/gill%31.png",
  "/scans/gill1xpng",
  "/scans/vol1/page1.png",
  "/scans/vol1_page1_image1xpng",
  "/scans/vol1_page1_image1.gif",
  "/scans/vol1_page1_image1.png.txt",
  "/scans/xvol1_page1_image1.png",
  "/scans/vol_page1_image1.png",
  "/scans/vol1_page1_image1.png%0a",
  "/scans/x%00.png",
  "/scans/a%2F..%2F..%2Fapi%2Ffeedback",
];

async function assertNotFound(res, label, body = "Not found") {
  assert.equal(res.status, 404, label);
  assert.equal(res.headers.get("Content-Type"), "text/plain; charset=utf-8", label);
  assert.equal(res.headers.get("Cache-Control"), "no-store", label);
  assert.equal(await res.text(), body, label);
  assert.equal(calls.length, 0, label);
  assert.equal(assetCalls.length, 0, label);
}

test("each served name is forwarded once, same path, and the response passes through", async () => {
  for (const name of SERVED) {
    calls = [];
    const res = await send(`/scans/${name}`);
    assert.equal(calls.length, 1, name);
    const target = new URL(calls[0].url);
    assert.equal(target.hostname, BACKEND, name);
    assert.equal(target.pathname, `/scans/${name}`, name);
    assert.equal(res.status, 206, name);
    assert.equal(await res.text(), "picture-bytes", name);
  }
  assert.equal(assetCalls.length, 0);
});

test("HEAD on a served name is forwarded as HEAD", async () => {
  await send("/scans/gill1.png", { method: "HEAD" });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "HEAD");
});

test("Range and If-None-Match reach the forwarded request", async () => {
  await send("/scans/vol1_page1_image1.png", {
    headers: { Range: "bytes=0-99", "If-None-Match": '"abc"' },
  });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].headers.get("Range"), "bytes=0-99");
  assert.equal(calls[0].headers.get("If-None-Match"), '"abc"');
});

test("the forwarded address of a picture carries no query", async () => {
  for (const query of ["?x=1", "?a=b&c=d", "?"]) {
    calls = [];
    await send(`/scans/vol1_page1_image1.png${query}`);
    assert.equal(calls.length, 1, query);
    assert.equal(calls[0].url, `https://${BACKEND}/scans/vol1_page1_image1.png`, query);
  }
});

test("any other name under /scans gets a 404 from the Worker", async () => {
  for (const path of OTHER) await assertNotFound(await send(path), path);
});

test("methods other than GET and HEAD get a 404 from the Worker", async () => {
  for (const method of ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"]) {
    for (const path of ["/scans/gill1.png", "/scans/"]) {
      await assertNotFound(await send(path, { method }), `${method} ${path}`);
    }
  }
});

test("HEAD on any other name gets a 404 with an empty body", async () => {
  for (const path of ["/scans", "/scans/", "/scans/gill4.png"]) {
    const res = await send(path, { method: "HEAD" });
    assert.equal(res.body, null, path);
    await assertNotFound(res, path, "");
  }
});

test("dot segments that resolve into /scans/ follow the same names", async () => {
  for (const path of ["/api/../scans/", "/api/%2e%2e/scans/", "/x/./../scans/other.txt"]) {
    await assertNotFound(await send(path), path);
  }
});

test("/api requests are forwarded with their query, method and body", async () => {
  await send("/api/search?q=grace");
  await send("/api/books", { method: "POST", body: "payload" });
  assert.equal(calls.length, 2);
  assert.equal(calls[0].url, `https://${BACKEND}/api/search?q=grace`);
  assert.equal(calls[1].url, `https://${BACKEND}/api/books`);
  assert.equal(calls[1].method, "POST");
  assert.equal(await calls[1].text(), "payload");
  assert.equal(assetCalls.length, 0);
});

test("other paths are answered by the static bundle", async () => {
  for (const path of ["/", "/scansomething"]) {
    const res = await send(path);
    assert.equal(await res.text(), "asset", path);
  }
  assert.equal(assetCalls.length, 2);
  assert.equal(calls.length, 0);
});
