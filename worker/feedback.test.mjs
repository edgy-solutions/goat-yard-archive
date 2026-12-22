// Tests for worker/feedback.js and the Worker's routing.  No packages needed:
//   node --test worker/feedback.test.mjs   (run the file by name; count the tests)
// Every outside service is a fake: no network call is made.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { handleFeedback, escapeSlack, slackPayload, sitePage, LIMITS, ISSUE_TYPES } from "./feedback.js";
import { isEmail } from "./email.js";
import worker from "../worker.js";

const HOOK = "https://hooks.example.invalid/feedback";
let calls, env, waits, realFetch;

function fakeDb({ failInsert = false } = {}) {
  const db = { rows: [], updates: [] };
  db.prepare = (sql) => ({
    bind: (...args) => ({
      run: async () => {
        if (sql.startsWith("INSERT")) {
          if (failInsert) throw new Error("SECRET_DETAIL from the database");
          db.rows.push(args);
        } else if (sql.startsWith("UPDATE")) {
          db.updates.push(args);
        }
        return { success: true };
      },
    }),
  });
  return db;
}

function req(body, { method = "POST", headers = {} } = {}) {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return new Request("https://site.example.invalid/api/feedback", {
    method,
    headers: { "Content-Type": "application/json", "CF-Connecting-IP": "192.0.2.1", ...headers },
    body: method === "POST" ? text : undefined,
  });
}

const ctx = { waitUntil: (p) => waits.push(p) };
const good = { issue_type: "site_problem", comment: "Search said unavailable", context: "after_failure" };

beforeEach(() => {
  calls = [];
  waits = [];
  realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    calls.push({ url: typeof url === "string" ? url : url.url, init });
    return new Response("ok", { status: 200 });
  };
  env = {
    FEEDBACK_DB: fakeDb(),
    FEEDBACK_LIMITER: { limit: async () => ({ success: true }) },
    SLACK_FEEDBACK_WEBHOOK_URL: HOOK,
    TUNNEL_HOST: "backend.example.invalid",
  };
});
afterEach(() => {
  globalThis.fetch = realFetch;
});

test("stores before it answers, then forwards to Slack", async () => {
  const r = await handleFeedback(req(good), env, ctx);
  assert.equal(r.status, 202);
  const body = await r.json();
  assert.equal(body.status, "received");
  assert.equal(env.FEEDBACK_DB.rows.length, 1, "row stored by the time the reply exists");
  assert.equal(env.FEEDBACK_DB.rows[0][0], body.id);
  await Promise.all(waits);
  const slack = calls.filter((c) => c.url === HOOK);
  assert.equal(slack.length, 1);
  assert.deepEqual(env.FEEDBACK_DB.updates, [["sent", body.id]]);
  assert.equal(calls.filter((c) => c.url.includes("backend.example.invalid")).length, 0, "no trace, no Langfuse call");
});

test("no database binding: 503 not_configured, nothing sent", async () => {
  delete env.FEEDBACK_DB;
  const r = await handleFeedback(req(good), env, ctx);
  assert.equal(r.status, 503);
  assert.deepEqual(await r.json(), { error: "not_configured" });
  assert.equal(calls.length, 0);
});

test("no rate limiter: 503 not_configured", async () => {
  delete env.FEEDBACK_LIMITER;
  const r = await handleFeedback(req(good), env, ctx);
  assert.equal(r.status, 503);
  assert.equal(env.FEEDBACK_DB.rows.length, 0);
});

test("store fails: 503 not_stored, no Slack, no exception text", async () => {
  env.FEEDBACK_DB = fakeDb({ failInsert: true });
  const r = await handleFeedback(req(good), env, ctx);
  assert.equal(r.status, 503);
  const t = await r.text();
  assert.ok(!t.includes("SECRET_DETAIL"));
  assert.deepEqual(JSON.parse(t), { error: "not_stored" });
  await Promise.all(waits);
  assert.equal(calls.length, 0);
});

test("rate limited: 429 slow_down, nothing stored", async () => {
  env.FEEDBACK_LIMITER = { limit: async () => ({ success: false }) };
  const r = await handleFeedback(req(good), env, ctx);
  assert.equal(r.status, 429);
  assert.deepEqual(await r.json(), { error: "slow_down" });
  assert.equal(env.FEEDBACK_DB.rows.length, 0);
});

test("limiter key is the network address, which is not stored", async () => {
  let seen;
  env.FEEDBACK_LIMITER = { limit: async ({ key }) => ((seen = key), { success: true }) };
  await handleFeedback(req(good), env, ctx);
  assert.equal(seen, "192.0.2.1");
  assert.ok(!JSON.stringify(env.FEEDBACK_DB.rows).includes("192.0.2.1"));
});

test("Slack failure still answers received and records the failure", async () => {
  globalThis.fetch = async (url, init) => {
    calls.push({ url: typeof url === "string" ? url : url.url, init });
    return new Response("no", { status: 500 });
  };
  const r = await handleFeedback(req(good), env, ctx);
  assert.equal(r.status, 202);
  const { id } = await r.json();
  await Promise.all(waits);
  assert.deepEqual(env.FEEDBACK_DB.updates, [["failed_500", id]]);
});

test("no webhook set: stored, forward recorded as skipped", async () => {
  delete env.SLACK_FEEDBACK_WEBHOOK_URL;
  const r = await handleFeedback(req(good), env, ctx);
  assert.equal(r.status, 202);
  const { id } = await r.json();
  await Promise.all(waits);
  assert.deepEqual(env.FEEDBACK_DB.updates, [["skipped_no_webhook", id]]);
  assert.equal(calls.length, 0);
});

test("a trace id also goes to the backend's Langfuse score", async () => {
  const r = await handleFeedback(req({ ...good, issue_type: "answer_problem", context: "answer", trace_id: "abc-123" }), env, ctx);
  assert.equal(r.status, 202);
  await Promise.all(waits);
  const back = calls.filter((c) => c.url === "https://backend.example.invalid/api/feedback");
  assert.equal(back.length, 1);
  assert.equal(JSON.parse(back[0].init.body).trace_id, "abc-123");
});

test("refusals: bad type, bad context, bad trace, too long, oversize body, not JSON, GET", async () => {
  const cases = [
    [{ ...good, issue_type: "praise" }, 400],
    [{ ...good, context: "elsewhere" }, 400],
    [{ ...good, trace_id: "../../etc" }, 400],
    [{ ...good, comment: "x".repeat(LIMITS.comment + 1) }, 413],
    [{ ...good, query: "q".repeat(LIMITS.query + 1) }, 413],
    [{ issue_type: "other", comment: "   ", context: "before_search" }, 400],
    ["{not json", 400],
    ['"just a string"', 400],
  ];
  for (const [body, status] of cases) {
    const r = await handleFeedback(req(body), env, ctx);
    assert.equal(r.status, status, JSON.stringify(body).slice(0, 60));
  }
  const big = await handleFeedback(req("x".repeat(LIMITS.bodyBytes + 1)), env, ctx);
  assert.equal(big.status, 413);
  const get = await handleFeedback(req(null, { method: "GET" }), env, ctx);
  assert.equal(get.status, 405);
  assert.equal(env.FEEDBACK_DB.rows.length, 0);
  assert.equal(calls.length, 0);
});

test("the comment limit admits exactly the limit", async () => {
  const r = await handleFeedback(req({ ...good, comment: "x".repeat(LIMITS.comment) }), env, ctx);
  assert.equal(r.status, 202);
});

test("Slack escaping: no mention or link survives from visitor text", () => {
  assert.equal(escapeSlack("a & <b> c"), "a &amp; &lt;b&gt; c");
  const p = slackPayload("id-1", {
    issue_type: "other",
    context: "before_search",
    comment: "<!channel> look <https://evil.example|click> & more",
    query: "<@U123>",
    trace_id: null,
  });
  assert.ok(!/<[!@#h]/.test(p.text), p.text);
  assert.ok(p.text.includes("&lt;!channel&gt;"));
  assert.ok(p.text.includes("&amp; more"));
});

test("routing: /api/feedback is answered by the Worker, other /api/ goes to the tunnel", async () => {
  const assets = { fetch: async () => new Response("asset") };
  const e = { ...env, ASSETS: assets };
  const r1 = await worker.fetch(req(good), e, ctx);
  assert.equal(r1.status, 202);
  assert.equal(calls.filter((c) => c.url.includes("/api/feedback") && c.url.includes("backend")).length, 0);
  await worker.fetch(new Request("https://site.example.invalid/api/search?q=x"), e, ctx);
  assert.ok(calls.some((c) => c.url === "https://backend.example.invalid/api/search?q=x"), "search forwarded to the tunnel");
  const r3 = await worker.fetch(new Request("https://site.example.invalid/"), e, ctx);
  assert.equal(await r3.text(), "asset");
});

test("Helpful (positive_feedback): 202 at once, a fresh body goes to the backend, nothing stored", async () => {
  const body = { trace_id: "t-1", score: 99, issue_type: "positive_feedback", comment: "hello", reply_email: "a@b.example", extra: 1 };
  const r = await handleFeedback(req(body), env, ctx);
  assert.equal(r.status, 202);
  assert.deepEqual(await r.json(), { status: "received" });
  await Promise.all(waits);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "https://backend.example.invalid/api/feedback");
  assert.deepEqual(JSON.parse(calls[0].init.body), { trace_id: "t-1", score: 1, issue_type: "positive_feedback", comment: "" });
  assert.equal(env.FEEDBACK_DB.rows.length, 0);
});

test("Helpful: limiter refusal 429 with no forward; missing or throwing limiter 503", async () => {
  env.FEEDBACK_LIMITER = { limit: async () => ({ success: false }) };
  const p = { trace_id: "t-1", score: 1, issue_type: "positive_feedback", comment: "" };
  const r = await handleFeedback(req(p), env, ctx);
  assert.equal(r.status, 429);
  delete env.FEEDBACK_LIMITER;
  assert.equal((await handleFeedback(req(p), env, ctx)).status, 503);
  env.FEEDBACK_LIMITER = { limit: async () => { throw new Error("x"); } };
  assert.equal((await handleFeedback(req(p), env, ctx)).status, 503);
  await Promise.all(waits);
  assert.equal(calls.length, 0);
});

test("Helpful: bad or missing trace_id is 400, nothing forwarded", async () => {
  for (const t of [undefined, null, 5, "", "a b", "x".repeat(101), "a/../b"]) {
    const r = await handleFeedback(req({ trace_id: t, issue_type: "positive_feedback" }), env, ctx);
    assert.equal(r.status, 400, String(t));
  }
  assert.equal(calls.length, 0);
});

test("Helpful: the reply is 202 received even when the backend answers 500 with text; the failure is logged", async () => {
  const errs = [];
  const realErr = console.error;
  console.error = (...a) => errs.push(a.join(" "));
  try {
    globalThis.fetch = async () => new Response("SECRET backend text", { status: 500 });
    const r = await handleFeedback(req({ trace_id: "t-1", issue_type: "positive_feedback" }), env, ctx);
    assert.equal(r.status, 202);
    assert.deepEqual(await r.json(), { status: "received" });
    await Promise.all(waits);
  } finally {
    console.error = realErr;
  }
  assert.deepEqual(errs, ["positive feedback: langfuse score failed 500"]);
});

test("Helpful with no backend setting: 503, nothing sent", async () => {
  delete env.TUNNEL_HOST;
  const r = await handleFeedback(req({ trace_id: "t-1", score: 1, issue_type: "positive_feedback", comment: "" }), env, ctx);
  assert.equal(r.status, 503);
  assert.equal(calls.length, 0);
  assert.equal(env.FEEDBACK_DB.rows.length, 0);
});

test("reply email: stored with the report and shown in Slack, escaped; never sent to the backend", async () => {
  const email = "reader@example.org";
  const body = { ...good, trace_id: "abc123", reply_email: "  " + email + " " };
  const r = await handleFeedback(req(body), env, ctx);
  assert.equal(r.status, 202);
  assert.equal(env.FEEDBACK_DB.rows[0][7], email, "stored trimmed, in the reply_email column");
  await Promise.all(waits);
  const slack = calls.filter((c) => c.url === HOOK);
  assert.equal(slack.length, 1);
  assert.match(JSON.parse(slack[0].init.body).text, /Reply to: reader@example\.org/);
  const backend = calls.filter((c) => c.url.includes("backend.example.invalid"));
  assert.equal(backend.length, 1, "the trace still goes to Langfuse");
  assert.ok(!backend[0].init.body.includes(email), "the email does not go to the backend");
  assert.ok(!("reply_email" in JSON.parse(backend[0].init.body)));
});

test("reply email absent or empty: stored as null, Slack says none given", async () => {
  for (const extra of [{}, { reply_email: "" }, { reply_email: "   " }, { reply_email: null }]) {
    env.FEEDBACK_DB = fakeDb();
    calls = [];
    waits = [];
    const r = await handleFeedback(req({ ...good, ...extra }), env, ctx);
    assert.equal(r.status, 202, JSON.stringify(extra));
    assert.equal(env.FEEDBACK_DB.rows[0][7], null, JSON.stringify(extra));
    await Promise.all(waits);
    assert.match(JSON.parse(calls.find((c) => c.url === HOOK).init.body).text, /No reply address given\./);
  }
});

test("reply email refused when malformed: 400 invalid_reply_email, nothing stored or sent", async () => {
  for (const bad of ["not-an-email", "a@b", "a b@example.org", "<!channel>@example.org", "x@example.org>",
                     "a".repeat(250) + "@e.org"]) {
    const r = await handleFeedback(req({ ...good, reply_email: bad }), env, ctx);
    assert.equal(r.status, 400, bad);
    assert.deepEqual(await r.json(), { error: "invalid_reply_email" }, bad);
  }
  const r = await handleFeedback(req({ ...good, reply_email: 42 }), env, ctx);
  assert.equal(r.status, 400);
  assert.equal(env.FEEDBACK_DB.rows.length, 0);
  assert.equal(calls.length, 0);
});

test("isEmail: plain addresses pass, the 254-character limit is exact", () => {
  for (const ok of ["a@b.co", "first.last+tag@sub.example.org"]) assert.ok(isEmail(ok), ok);
  const at254 = "a".repeat(254 - "@example.org".length) + "@example.org";
  assert.equal(at254.length, 254);
  assert.ok(isEmail(at254));
  assert.ok(!isEmail("a" + at254));
  for (const no of ["", "@example.org", "a@", "a@.org", "a@example.", "a@@example.org", 7, null])
    assert.ok(!isEmail(no), String(no));
});

// Chris, 2026-12-20: five choices under "What's wrong?", and where the visitor was.
test("the five choices are accepted, in Chris's order; the old ones are refused", async () => {
  assert.deepEqual(ISSUE_TYPES, ["site_problem", "gill_text", "answer_problem", "question_or_hello", "other"]);
  for (const t of ISSUE_TYPES) {
    env.FEEDBACK_DB = fakeDb();
    const r = await handleFeedback(req({ ...good, issue_type: t, comment: "words" }), env, ctx);
    assert.equal(r.status, 202, t);
  }
  for (const t of ["hallucination", "bad_citation", "formatting", "constructor", "toString"]) {
    const r = await handleFeedback(req({ ...good, issue_type: t }), env, ctx);
    assert.equal(r.status, 400, t);
  }
});

test("a question or hello needs words; a site problem does not", async () => {
  const hello = { issue_type: "question_or_hello", comment: "  ", context: "before_search" };
  assert.equal((await handleFeedback(req(hello), env, ctx)).status, 400);
  assert.equal((await handleFeedback(req({ ...hello, comment: "Hello" }), env, ctx)).status, 202);
  assert.equal((await handleFeedback(req({ ...hello, issue_type: "site_problem" }), env, ctx)).status, 202);
});

test("where the visitor was: stored and shown in Slack; the address keeps only its view", async () => {
  const body = {
    ...good, query: "who is the angel\nof the covenant",
    page_url: "https://site.example.invalid/?utm_source=x&view=about&__clerk_db_jwt=tok#frag",
    page_view: "about", passage: "Mark 1:2\n— Vol. 7, page 451 <b>",
  };
  const r = await handleFeedback(req(body), env, ctx);
  assert.equal(r.status, 202);
  const row = env.FEEDBACK_DB.rows[0];
  assert.equal(row[8], "https://site.example.invalid/?view=about");
  assert.equal(row[9], "about");
  assert.equal(row[10], "Mark 1:2 — Vol. 7, page 451 <b>");
  await Promise.all(waits);
  const text = JSON.parse(calls.find((c) => c.url === HOOK).init.body).text;
  assert.match(text, /^\*Write to us:\* The site isn't working \(after_failure\)/);
  assert.match(text, /\nPage: https:\/\/site\.example\.invalid\/\?view=about \(showing: about\)\n/);
  assert.match(text, /\nPassage on screen: Mark 1:2 — Vol\. 7, page 451 &lt;b&gt;\n/);
  assert.match(text, /\nSearch: who is the angel of the covenant\n/);
  assert.ok(!text.includes("tok") && !text.includes("utm") && !text.includes("frag"));
  assert.ok(!text.includes("192.0.2.1") && !row.includes("192.0.2.1"), "the network address goes nowhere");
});

test("where the visitor was, absent: stored as null and no Page line", async () => {
  const r = await handleFeedback(req({ ...good, page_url: "", passage: "  " }), env, ctx);
  assert.equal(r.status, 202);
  assert.deepEqual(env.FEEDBACK_DB.rows[0].slice(8, 11), [null, null, null]);
  await Promise.all(waits);
  const text = JSON.parse(calls.find((c) => c.url === HOOK).init.body).text;
  assert.ok(!/Page:|Passage on screen:|Search:/.test(text));
});

test("page fields refused: not http(s), unparsable, odd view, wrong types, too long", async () => {
  const cases = [
    [{ page_url: "javascript:alert(1)" }, 400],
    [{ page_url: "not a url" }, 400],
    [{ page_url: 7 }, 400],
    [{ page_view: "Bad View" }, 400],
    [{ page_view: "a".repeat(31) }, 400],
    [{ passage: ["x"] }, 400],
    [{ passage: "x".repeat(LIMITS.passage + 1) }, 413],
    [{ page_url: "https://site.example.invalid/" + "a".repeat(LIMITS.pageUrl) }, 413],
  ];
  for (const [extra, status] of cases) {
    env.FEEDBACK_DB = fakeDb();
    const r = await handleFeedback(req({ ...good, ...extra }), env, ctx);
    assert.equal(r.status, status, JSON.stringify(extra).slice(0, 60));
    assert.equal(env.FEEDBACK_DB.rows.length, 0);
  }
  const ok = await handleFeedback(req({ ...good, passage: "x".repeat(LIMITS.passage) }), env, ctx);
  assert.equal(ok.status, 202, "the passage limit admits exactly the limit");
});

test("sitePage drops every parameter but a well-formed view", () => {
  assert.equal(sitePage("http://localhost:5173/x?q=secret"), "http://localhost:5173/x");
  assert.equal(sitePage("https://a.example.invalid/?view=privacy"), "https://a.example.invalid/?view=privacy");
  assert.equal(sitePage("https://a.example.invalid/?view=<x>"), "https://a.example.invalid/");
  assert.equal(sitePage("https://user:pw@a.example.invalid/"), "https://a.example.invalid/");
  assert.equal(sitePage("ftp://a.example.invalid/"), undefined);
});

test("error detail: stored and shown in Slack after a failed search, on one line, escaped", async () => {
  const detail = "Backend Error: 502\n  upstream <!channel> timed out";
  const r = await handleFeedback(req({ ...good, error_detail: detail }), env, ctx);
  assert.equal(r.status, 202);
  const row = env.FEEDBACK_DB.rows[0];
  assert.equal(row.length, 12, "the INSERT binds twelve values");
  assert.equal(row[11], "Backend Error: 502 upstream <!channel> timed out", "stored on one line, in error_detail");
  await Promise.all(waits);
  const text = JSON.parse(calls.find((c) => c.url === HOOK).init.body).text;
  assert.match(text, /\nError the search returned: Backend Error: 502 upstream &lt;!channel&gt; timed out\n/);
  assert.ok(!text.includes("<!channel>"), "no mention survives");
});

test("error detail: dropped unless the report follows a failed search; absent or empty is null", async () => {
  for (const [extra, why] of [
    [{ context: "answer", error_detail: "Backend Error: 502" }, "answer context"],
    [{ context: "before_search", error_detail: "Backend Error: 502" }, "before_search context"],
    [{}, "absent"], [{ error_detail: null }, "null"], [{ error_detail: "  \n " }, "blank"],
  ]) {
    env.FEEDBACK_DB = fakeDb();
    calls = [];
    waits = [];
    const r = await handleFeedback(req({ ...good, ...extra }), env, ctx);
    assert.equal(r.status, 202, why);
    assert.equal(env.FEEDBACK_DB.rows[0][11], null, why);
    await Promise.all(waits);
    assert.doesNotMatch(JSON.parse(calls.find((c) => c.url === HOOK).init.body).text, /Error the search returned/, why);
  }
});

test("error detail refused: not a string 400, over the limit 413; the limit itself is admitted", async () => {
  for (const [bad, status] of [[42, 400], [["x"], 400], [{ a: 1 }, 400], ["x".repeat(LIMITS.errorDetail + 1), 413]]) {
    const r = await handleFeedback(req({ ...good, error_detail: bad }), env, ctx);
    assert.equal(r.status, status, JSON.stringify(bad).slice(0, 40));
  }
  assert.equal(env.FEEDBACK_DB.rows.length, 0);
  assert.equal(calls.length, 0);
  assert.equal(LIMITS.errorDetail, 500, "matches ERROR_DETAIL_MAX in frontend/src/visibleText.ts");
  const ok = await handleFeedback(req({ ...good, error_detail: "x".repeat(LIMITS.errorDetail) }), env, ctx);
  assert.equal(ok.status, 202);
});

test("route guard: non-canonical spellings of /api/feedback are 404 and never forwarded", async () => {
  const e = { ...env, ASSETS: { fetch: async () => new Response("asset") } };
  for (const p of ["/api/feedback/", "/api/%66eedback", "/api/feedback;x", "/api//feedback", "/api/feedback/x", "/scans/../api/feedback/", "/api/%2Ffeedback", "/api/feedbackx", "/api/feedback.json", "/api/feedback%20"]) {
    const r = await worker.fetch(new Request("https://site.example.invalid" + p, { method: "POST", body: "{}" }), e, ctx);
    assert.equal(r.status, 404, p);
    assert.deepEqual(await r.json(), { error: "not_found" }, p);
    assert.equal(r.headers.get("Cache-Control"), "no-store");
  }
  assert.equal(calls.length, 0);
});

test("route guard: control characters in a path are 400 and never forwarded", async () => {
  const e = { ...env, ASSETS: { fetch: async () => new Response("asset") } };
  for (const p of ["/api/feedback%0A", "/api/feedback%0D", "/api/feedback%0D%0A", "/api/feedback%09",
                   "/api/feedback%00", "/api/feedback%E2%80%A8", "/api/books%0A", "/scans/x%00.png",
                   "/api/verse/%C2%85", "/api/verse/%C2%9F", "/api/verse/%7F"]) {
    const r = await worker.fetch(new Request("https://site.example.invalid" + p, { method: "POST", body: "{}" }), e, ctx);
    assert.equal(r.status, 400, p);
    assert.deepEqual(await r.json(), { error: "invalid" }, p);
  }
  assert.equal(calls.length, 0);
});

test("route guard: double encoding and encoded dot segments are 400 and never forwarded", async () => {
  const e = { ...env, ASSETS: { fetch: async () => new Response("asset") } };
  for (const p of ["/api/%2566eedback", "/api/%2566eedback/", "/api/books%2500", "/api/x%2F..%2Ffeedback",
                   "/api/x%2F.%2Ffeedback", "/scans/a%2F..%2F..%2Fapi%2Ffeedback", "/api/verse/Genesis%25201%253A1",
                   "/api/x%25aa", "/api/x%25AA", "/api/x%25eF"]) {
    const r = await worker.fetch(new Request("https://site.example.invalid" + p, { method: "POST", body: "{}" }), e, ctx);
    assert.equal(r.status, 400, p);
    assert.deepEqual(await r.json(), { error: "invalid" }, p);
  }
  assert.equal(calls.length, 0);
  // A dot inside a segment is not a dot segment: still forwarded.
  await worker.fetch(new Request("https://site.example.invalid/api/verse/" + encodeURIComponent("Gen. 1:1")), e, ctx);
  await worker.fetch(new Request("https://site.example.invalid/scans/volume1/page100_image1.png"), e, ctx);
  assert.equal(calls.length, 2, calls.map((c) => c.url).join("|"));
});

test("route guard: exact path reaches handleFeedback; other /api/ and /scans/ are still forwarded; bad encoding is 400", async () => {
  const e = { ...env, ASSETS: { fetch: async () => new Response("asset") } };
  assert.equal((await worker.fetch(req(good), e, ctx)).status, 202);
  await worker.fetch(new Request("https://site.example.invalid/api/books"), e, ctx);
  await worker.fetch(new Request("https://site.example.invalid/scans/x.png"), e, ctx);
  assert.ok(calls.some((c) => c.url === "https://backend.example.invalid/api/books"));
  assert.ok(calls.some((c) => c.url === "https://backend.example.invalid/scans/x.png"));
  // The verse lookup (frontend TextWithVerses) puts a reference with spaces and a colon in the path.
  await worker.fetch(new Request("https://site.example.invalid/api/verse/" + encodeURIComponent("Genesis 1:1")), e, ctx);
  assert.ok(calls.some((c) => c.url === "https://backend.example.invalid/api/verse/Genesis%201%3A1"), calls.map((c) => c.url).join("|"));
  const n = calls.length;
  const r = await worker.fetch(new Request("https://site.example.invalid/api/%E0%A4%A"), e, ctx);
  assert.equal(r.status, 400);
  assert.deepEqual(await r.json(), { error: "invalid" });
  assert.equal(calls.length, n);
});

test("report: the score forwarded to Langfuse is 0", async () => {
  await handleFeedback(req({ ...good, trace_id: "t-9" }), env, ctx);
  await Promise.all(waits);
  const c = calls.find((x) => x.url === "https://backend.example.invalid/api/feedback");
  assert.equal(JSON.parse(c.init.body).score, 0);
});

test("Content-Type: text/plain is 415; application/json with parameters is accepted", async () => {
  const r = await handleFeedback(req(good, { headers: { "Content-Type": "text/plain" } }), env, ctx);
  assert.equal(r.status, 415);
  assert.deepEqual(await r.json(), { error: "unsupported_media_type" });
  assert.equal(env.FEEDBACK_DB.rows.length, 0);
  const ok = await handleFeedback(req(good, { headers: { "Content-Type": " Application/JSON ; charset=utf-8" } }), env, ctx);
  assert.equal(ok.status, 202);
});

test("Slack: a lone CR and CRLF each quote as two lines", () => {
  for (const c of ["a\rb", "a\r\nb"]) {
    const t = slackPayload("id1", { issue_type: "other", context: "answer", comment: c, reply_email: null }).text;
    assert.equal(t.split("\n").filter((l) => l.startsWith("> ")).length, 2, JSON.stringify(c));
    assert.ok(!t.includes("\r"));
  }
});

test("the insert names the 12 report columns (plus slack_status) and binds 12 values in order", async () => {
  let sql, bound;
  env.FEEDBACK_DB = { prepare: (q) => ({ bind: (...a) => { if (q.startsWith("INSERT")) { sql = q; bound = a; } return { run: async () => ({}) }; } }) };
  const full = { ...good, query: "q", trace_id: "t-1", reply_email: "a@b.example", page_url: "https://site.example.invalid/?view=x&t=1",
                 page_view: "x", passage: "P", error_detail: "E" };
  const r = await handleFeedback(req(full), env, ctx);
  const { id } = await r.json();
  const cols = sql.slice(sql.indexOf("(") + 1, sql.indexOf(")")).split(",").map((c) => c.trim());
  assert.deepEqual(cols, ["id", "received_at", "issue_type", "comment", "query", "trace_id", "context", "reply_email",
    "page_url", "page_view", "passage", "error_detail", "slack_status"]); // slack_status is the literal 'pending', not bound
  assert.equal(bound.length, 12);
  assert.equal(bound[0], id);
  assert.deepEqual(bound.slice(2), ["site_problem", good.comment, "q", "t-1", "after_failure", "a@b.example",
    "https://site.example.invalid/?view=x", "x", "P", "E"]);
});

test("console.error is called on a Slack 500 and on a Langfuse 500, without visitor text", async () => {
  const errs = [];
  const realErr = console.error;
  console.error = (...a) => errs.push(a.join(" "));
  try {
    globalThis.fetch = async () => new Response("boom", { status: 500 });
    await handleFeedback(req({ ...good, comment: "PRIVATE words", trace_id: "t-1" }), env, ctx);
    await Promise.all(waits);
  } finally {
    console.error = realErr;
  }
  assert.ok(errs.some((e) => /^feedback \S+: slack failed_500$/.test(e)), errs.join("|"));
  assert.ok(errs.some((e) => /^feedback \S+: langfuse score failed 500$/.test(e)), errs.join("|"));
  assert.ok(!errs.join("").includes("PRIVATE"));
});
