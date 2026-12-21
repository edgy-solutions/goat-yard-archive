// Tests for worker/health.js (the scheduled site check) and the Worker's scheduled handler. No packages needed:
//   node --test worker/health.test.mjs   (run the file by name; count the tests)
// Every outside service is a fake: no network call is made. The database is SQLite in memory with the real
// migrations applied (D1 is SQLite), behind a small adapter with D1's prepare/bind/run/all/first/batch.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync, readdirSync } from "node:fs";
import {
  checkPart, step, notice, told, fresh, line, dailyLine, central, when, duration, runRound,
  DOWN_AFTER, REMIND_MS, PARTS, KIT_BASE, backOnlineCount, backLine,
} from "./health.js";
import worker from "../worker.js";

const HOOK = "https://hooks.example.invalid/diagnostics";
const PNG16 = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0x0d, 0x49, 0x48, 0x44, 0x52]);
let slack, realFetch, env, kit;
const KIT_KEY = "kit-key-not-real";
const KIT_URL = `${KIT_BASE}/v4/forms/2222/subscribers?status=active&include_total_count=true&per_page=1000&slim=true`;
const kitCount = (n) => () => new Response(JSON.stringify({ subscribers: [], pagination: { has_next_page: n > 0, total_count: n } }), { status: 200 });

function d1() {
  const db = new DatabaseSync(":memory:");
  const dir = new URL("../migrations/", import.meta.url);
  const files = readdirSync(dir).filter((f) => /^\d{4}_.*\.sql$/.test(f)).sort();
  assert.ok(files.includes("0006_site_check.sql"), "migration 0006 is present");
  for (const f of files) db.exec(readFileSync(new URL(f, dir), "utf8"));
  const stmt = (sql, args = []) => ({
    sql, args,
    bind: (...a) => stmt(sql, a),
    run: async () => { db.prepare(sql).run(...args); return { success: true }; },
    all: async () => ({ results: db.prepare(sql).all(...args) }),
    first: async () => db.prepare(sql).get(...args) ?? null,
  });
  return {
    db,
    prepare: (sql) => stmt(sql),
    batch: async (stmts) => {
      db.exec("BEGIN");
      try { for (const s of stmts) db.prepare(s.sql).run(...s.args); db.exec("COMMIT"); }
      catch (e) { db.exec("ROLLBACK"); throw e; }
      return stmts.map(() => ({ success: true }));
    },
  };
}

beforeEach(() => {
  slack = { posts: [], ok: true };
  kit = { calls: [], answer: kitCount(3) };
  realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    const u = typeof url === "string" ? url : url.url;
    if (u === HOOK) { slack.posts.push(JSON.parse(init.body).text); return new Response("ok", { status: slack.ok ? 200 : 500 }); }
    if (u.startsWith(KIT_BASE + "/")) { kit.calls.push({ url: u, init }); return kit.answer(); }
    throw new Error("unexpected network call to " + u);
  };
  env = {
    FEEDBACK_DB: d1(),
    SLACK_DIAGNOSTICS_WEBHOOK_URL: HOOK,
    SITE_ORIGIN: "https://site.example.invalid",
    HEALTH_SEARCH_PATH: "/api/health/search",
    HEALTH_SEARCH_EXPECT: '"status":"search ok"',
    HEALTH_SCAN_PATH: "/scans/vol1_page100_image1.png",
    KIT_API_KEY: KIT_KEY,
    KIT_FORM_BACK_ONLINE: "2222",
  };
});
afterEach(() => { globalThis.fetch = realFetch; });

// A fetcher standing in for the Worker's own handler: each part answers as told.
function fetcher(answers, seen = []) {
  return async (req) => {
    seen.push(req);
    const part = new URL(req.url).pathname.startsWith("/scans/") ? "scans" : "search";
    const a = answers[part];
    if (a === "throw") throw new Error("SECRET connection detail");
    if (a === "hang") return new Promise(() => {});
    if (a === "ok") return part === "scans" ? new Response(PNG16, { status: 206 }) : new Response('{"status":"search ok"}', { status: 200 });
    return a();
  };
}
const ok = { search: "ok", scans: "ok" };
const searchDown = { search: () => new Response("Bad gateway", { status: 502 }), scans: "ok" };
const allDown = { search: "throw", scans: () => new Response("<html>", { status: 200 }) };

const T0 = Date.parse("2026-12-21T03:00:00Z");        // Sun Dec 20, 9:00 PM CST
const at = (min) => new Date(T0 + min * 60000).toISOString();

// ---- Words and time ----

test("times are said in Central time, CST in winter and CDT in summer", () => {
  assert.equal(when("2026-12-21T03:05:00Z"), "Sun, Dec 20, 9:05 PM CST");
  assert.equal(when("2026-07-01T13:00:00Z"), "Wed, Jul 1, 8:00 AM CDT");
  assert.deepEqual(central("2026-12-21T14:00:00Z"), { date: "2026-12-21", hour: 8 });
  assert.deepEqual(central("2026-07-01T13:00:00Z"), { date: "2026-07-01", hour: 8 });
  assert.deepEqual(central("2026-12-21T05:59:00Z"), { date: "2026-12-20", hour: 23 });
  assert.equal(duration(25 * 60000), "25 min");
  assert.equal(duration(67 * 60000), "1 h 7 min");
  assert.equal(duration(120 * 60000), "2 h");
});

// ---- One check ----

test("search check: 200 with the expected text passes; the request is a GET of the public address", async () => {
  const seen = [];
  const r = await checkPart("search", env, fetcher(ok, seen), at(0));
  assert.equal(r.ok, true);
  assert.equal(seen[0].method, "GET");
  assert.equal(seen[0].url, "https://site.example.invalid/api/health/search");
});

test("search check failures are said in plain words, never with exception text", async () => {
  const cases = [
    [() => new Response("x", { status: 503 }), "it answered 503 instead of 200"],
    [() => new Response("Bad gateway", { status: 502 }), "the cluster is unreachable (it answered 502)"],
    [() => new Response("<html>origin down</html>", { status: 530 }), "the cluster is unreachable (it answered 530)"],
    [() => new Response('{"detail":"Not Found"}', { status: 404 }), "the check is not deployed on the API (it answered 404)"],
    [() => new Response("<html>Not Found</html>", { status: 404 }), "it answered 404 instead of 200"],
    // #8's failure bodies: the stage is said in plain words; an unknown stage is never repeated.
    [() => new Response('{"status":"failed","stage":"embedding","results":0,"took_ms":5,"age_s":0}', { status: 503 }),
     "the embedding step failed (LiteLLM or the embedding servers) (it answered 503)"],
    [() => new Response('{"status":"failed","stage":"vector_search","results":0}', { status: 503 }),
     "the database search failed (Weaviate) (it answered 503)"],
    [() => new Response('{"status":"failed","stage":"empty"}', { status: 503 }), "the search found nothing (it answered 503)"],
    [() => new Response('{"status":"failed","stage":"timeout"}', { status: 503 }),
     "the search took longer than its 20-second limit (it answered 503)"],
    [() => new Response('{"status":"failed","stage":"not_initialized"}', { status: 503 }),
     "the API has no search engine loaded (it answered 503)"],
    [() => new Response('{"status":"failed","stage":"SECRET internal detail"}', { status: 503 }), "it answered 503 instead of 200"],
    [() => new Response('{"status":"failed","stage":"toString"}', { status: 503 }), "it answered 503 instead of 200"],
    // The interim /api/books answers 200 with a fallback list when Weaviate fails (Lane A1).
    [() => new Response('{"books":["Genesis","Matthew"]}', { status: 200 }), "it answered 200 but without the expected text"],
    [() => new Response("something else", { status: 200 }), "it answered 200 but without the expected text"],
    ["throw", "the request could not be made (no connection)"],
  ];
  for (const [a, words] of cases) {
    const r = await checkPart("search", env, fetcher({ search: a }), at(0));
    assert.deepEqual([r.ok, r.detail], [false, words]);
  }
  const slow = await checkPart("search", env, fetcher({ search: "hang" }), at(0), 2000);
  assert.deepEqual([slow.ok, slow.detail], [false, "no answer within 2 seconds"]);
});

test("search check with no expected text set: status 200 is enough", async () => {
  env.HEALTH_SEARCH_EXPECT = "";
  const r = await checkPart("search", env, fetcher({ search: () => new Response("anything", { status: 200 }) }), at(0));
  assert.equal(r.ok, true);
});

test("scan check: first 16 bytes by Range, a unique query to miss the cache, and a picture's signature", async () => {
  const seen = [];
  assert.equal((await checkPart("scans", env, fetcher(ok, seen), at(0))).ok, true);
  const u = new URL(seen[0].url);
  assert.equal(u.pathname, "/scans/vol1_page100_image1.png");
  assert.equal(u.searchParams.get("site_check"), at(0));
  assert.equal(seen[0].headers.get("Range"), "bytes=0-15");
  const jpeg = await checkPart("scans", env, fetcher({ scans: () => new Response(new Uint8Array([0xff, 0xd8, 0xff, 0xe0]), { status: 200 }) }), at(0));
  assert.equal(jpeg.ok, true);
  for (const [a, words] of [
    [() => new Response("<html>not found</html>", { status: 200 }), "it answered, but not with a picture"],
    [() => new Response("nope", { status: 404 }), "it answered 404 instead of the picture"],
  ]) {
    const r = await checkPart("scans", env, fetcher({ scans: a }), at(0));
    assert.deepEqual([r.ok, r.detail], [false, words]);
  }
});

test("a missing setting is a failed check that says so", async () => {
  delete env.HEALTH_SCAN_PATH;
  const r = await checkPart("scans", env, fetcher(ok), at(0));
  assert.deepEqual([r.ok, r.detail], [false, "the check is not configured"]);
});

// ---- State changes, pure ----

test("state: one failure is not down; DOWN_AFTER failures in a row are, since the first", () => {
  assert.equal(DOWN_AFTER, 2);
  const s1 = step(fresh(), { ok: false, detail: "x" }, at(0));
  assert.deepEqual([s1.status, s1.fail_streak, s1.failing_since], ["up", 1, at(0)]);
  assert.equal(notice(s1, at(0)), null);
  const s2 = step(s1, { ok: false, detail: "y" }, at(5));
  assert.deepEqual([s2.status, s2.fail_streak, s2.failing_since, s2.last_detail], ["down", 2, at(0), "y"]);
  assert.equal(notice(s2, at(5)), "down");
});

test("state: a failure then a success clears the streak and says nothing", () => {
  const s = step(step(fresh(), { ok: false, detail: "x" }, at(0)), { ok: true }, at(5));
  assert.deepEqual([s.status, s.fail_streak, s.failing_since], ["up", 0, null]);
  assert.equal(notice(s, at(5)), null);
});

test("state: reminder exactly each hour after the last word to Slack; recovered after a down notice", () => {
  let s = step(step(fresh(), { ok: false, detail: "x" }, at(0)), { ok: false, detail: "x" }, at(5));
  s = told(s, "down", at(5));
  assert.equal(notice(step(s, { ok: false, detail: "x" }, at(60)), at(60)), null);
  s = step(s, { ok: false, detail: "x" }, at(65));
  assert.equal(REMIND_MS, 3600000);
  assert.equal(notice(s, at(65)), "reminder");
  s = told(s, "reminder", at(65));
  assert.equal(notice(step(s, { ok: false, detail: "x" }, at(120)), at(120)), null);
  const r = step(s, { ok: true }, at(130));
  assert.equal(notice(r, at(130)), "recovered");
  assert.equal(notice(told(r, "recovered", at(130)), at(135)), null);
});

test("state: a part that recovers before Slack heard it was down says nothing", () => {
  let s = step(step(fresh(), { ok: false, detail: "x" }, at(0)), { ok: false, detail: "x" }, at(5));
  s = step(s, { ok: true }, at(10));     // the down notice was never told
  assert.equal(notice(s, at(10)), null);
});

test("lines say which part, since when, how long, and the last error", () => {
  let s = step(step(fresh(), { ok: false, detail: "the cluster is unreachable (it answered 502)" }, at(5)),
               { ok: false, detail: "the cluster is unreachable (it answered 502)" }, at(10));
  assert.equal(line("search", "down", s, at(10)),
    "DOWN: Search is not working, since Sun, Dec 20, 9:05 PM CST (2 checks in a row failed). Last check: the cluster is unreachable (it answered 502).");
  s = told(s, "down", at(10));
  assert.equal(line("search", "reminder", s, at(70)),
    "STILL DOWN: Search has not worked since Sun, Dec 20, 9:05 PM CST, for 1 h 5 min. Last check: the cluster is unreachable (it answered 502).");
  assert.equal(line("search", "recovered", s, at(72)),
    "RECOVERED: Search works again, as of Sun, Dec 20, 10:12 PM CST. It was down from Sun, Dec 20, 9:05 PM CST, for 1 h 7 min.");
});

// ---- Rounds, with the database ----

async function round(min, answers) {
  const before = slack.posts.length;
  const r = await runRound(env, fetcher(answers), at(min));
  return { r, posts: slack.posts.slice(before) };
}

test("round timeline: up, one failure, down, quiet, hourly reminder, recovered", async () => {
  assert.deepEqual((await round(0, ok)).posts, []);
  assert.deepEqual((await round(5, searchDown)).posts, []);
  const down = await round(10, searchDown);
  assert.equal(down.posts.length, 1);
  assert.match(down.posts[0], /^DOWN: Search is not working, since Sun, Dec 20, 9:05 PM CST \(2 checks in a row failed\)\. Last check: the cluster is unreachable \(it answered 502\)\.$/);
  for (let m = 15; m < 70; m += 5) assert.deepEqual((await round(m, searchDown)).posts, [], `minute ${m}`);
  const remind = await round(70, searchDown);
  assert.deepEqual(remind.posts, ["STILL DOWN: Search has not worked since Sun, Dec 20, 9:05 PM CST, for 1 h 5 min. Last check: the cluster is unreachable (it answered 502)."]);
  assert.deepEqual((await round(75, searchDown)).posts, []);
  const back = await round(80, ok);
  assert.deepEqual(back.posts, ["RECOVERED: Search works again, as of Sun, Dec 20, 10:20 PM CST. It was down from Sun, Dec 20, 9:05 PM CST, for 1 h 15 min.\n" +
    'Send the "it is back" email from Kit by hand: 3 people are on the back_online list.']);
  assert.equal(kit.calls.length, 1, "Kit is asked only for the recovered notice");
  assert.deepEqual((await round(85, ok)).posts, []);
  const rows = env.FEEDBACK_DB.db.prepare("SELECT COUNT(*) AS n, SUM(ok) AS good FROM health_rounds").get();
  assert.deepEqual([rows.n, rows.good], [36, 18 + 3]);   // 18 rounds x 2 parts; scans always good, search good 3 times
});

test("round: Slack failing on the down notice is retried next round, not lost", async () => {
  await round(0, searchDown);
  slack.ok = false;
  const first = await round(5, searchDown);
  assert.equal(first.posts.length, 1, "it tried");
  slack.ok = true;
  const again = await round(10, searchDown);
  assert.equal(again.posts.length, 1);
  assert.match(again.posts[0], /^DOWN: Search .* since Sun, Dec 20, 9:00 PM CST \(3 checks in a row failed\)/);
  assert.deepEqual((await round(15, searchDown)).posts, []);
});

test("round: both parts down at once is one post with one line for each", async () => {
  await round(0, allDown);
  const { posts } = await round(5, allDown);
  assert.equal(posts.length, 1);
  const lines = posts[0].split("\n");
  assert.equal(lines.length, 2);
  assert.match(lines[0], /^DOWN: Search .*Last check: the request could not be made \(no connection\)\.$/);
  assert.match(lines[1], /^DOWN: Page scans .*Last check: it answered, but not with a picture\.$/);
  assert.doesNotMatch(posts[0], /SECRET/);
});

test("round: without the webhook, checks are stored and nothing is told; once set, the down notice goes", async () => {
  delete env.SLACK_DIAGNOSTICS_WEBHOOK_URL;
  await round(0, searchDown);
  await round(5, searchDown);
  assert.equal(slack.posts.length, 0);
  assert.equal(env.FEEDBACK_DB.db.prepare("SELECT status FROM health_state WHERE part = 'search'").get().status, "down");
  env.SLACK_DIAGNOSTICS_WEBHOOK_URL = HOOK;
  const { posts } = await round(10, searchDown);
  assert.equal(posts.length, 1);
  assert.match(posts[0], /^DOWN: Search/);
});

test("round: rounds older than 8 days are removed", async () => {
  env.FEEDBACK_DB.db.exec("INSERT INTO health_rounds (at, part, ok) VALUES ('2026-12-01T00:00:00.000Z', 'search', 1), ('2026-12-19T00:00:00.000Z', 'search', 1)");
  await round(0, ok);
  const ats = env.FEEDBACK_DB.db.prepare("SELECT at FROM health_rounds WHERE part = 'search' ORDER BY at").all().map((r) => r.at);
  assert.deepEqual(ats, ["2026-12-19T00:00:00.000Z", at(0)]);
});

// ---- The daily line ----

test("daily: one line in the 8 am Central round, with the last 24 hours' counts, once a day", async () => {
  // 7:55 am CST on Dec 21 = 13:55Z; 8:00 = 14:00Z.
  const morning = (h, m) => new Date(Date.UTC(2026, 11, 21, h, m)).toISOString();
  env.FEEDBACK_DB.db.exec(`INSERT INTO health_rounds (at, part, ok) VALUES
    ('2026-12-21T10:00:00.000Z', 'search', 0), ('2026-12-21T10:00:00.000Z', 'scans', 1),
    ('2026-12-20T13:00:00.000Z', 'search', 0)`);   // the last is over 24 hours before 8 am: not counted
  await runRound(env, fetcher(ok), morning(13, 55));
  assert.deepEqual(slack.posts, []);
  await runRound(env, fetcher(ok), morning(14, 0));
  assert.deepEqual(slack.posts, ["Daily site check: all well. Last 24 hours: Search: 3 checks, 1 failed; Page scans: 3 checks, 0 failed."]);
  await runRound(env, fetcher(ok), morning(14, 5));
  assert.equal(slack.posts.length, 1, "once a day");
});

test("daily: in summer the 8 am Central round is 13:00 UTC", async () => {
  await runRound(env, fetcher(ok), "2026-07-01T12:55:00.000Z");
  assert.equal(slack.posts.length, 0);
  await runRound(env, fetcher(ok), "2026-07-01T13:00:00.000Z");
  assert.equal(slack.posts.length, 1);
  assert.match(slack.posts[0], /^Daily site check: all well\./);
});

test("daily: while a part is down the line says not all well, and since when", () => {
  const states = { search: { ...fresh(), status: "down", failing_since: at(5) }, scans: fresh() };
  const counts = { search: { checks: 288, failed: 20 }, scans: { checks: 288, failed: 0 } };
  assert.equal(dailyLine(states, counts),
    "Daily site check: NOT all well. Search down since Sun, Dec 20, 9:05 PM CST. Last 24 hours: Search: 288 checks, 20 failed; Page scans: 288 checks, 0 failed.");
});

test("daily: a failed Slack post is retried in the next round of the same hour", async () => {
  slack.ok = false;
  await runRound(env, fetcher(ok), "2026-12-21T14:00:00.000Z");
  slack.ok = true;
  await runRound(env, fetcher(ok), "2026-12-21T14:05:00.000Z");
  assert.deepEqual(slack.posts, [
    "Daily site check: all well. Last 24 hours: Search: 1 checks, 0 failed; Page scans: 1 checks, 0 failed.",
    "Daily site check: all well. Last 24 hours: Search: 2 checks, 0 failed; Page scans: 2 checks, 0 failed.",
  ]);
  await runRound(env, fetcher(ok), "2026-12-21T14:10:00.000Z");
  assert.equal(slack.posts.length, 2);
});

// ---- The Worker's scheduled handler ----

test("scheduled(): the checks go through the Worker's own fetch handler to the tunnel, by the public paths", async () => {
  const out = [];
  globalThis.fetch = async (url, init) => {
    const req = url instanceof Request ? url : new Request(url, init);
    if (req.url === HOOK) { slack.posts.push(JSON.parse(await req.text()).text); return new Response("ok"); }
    out.push(req);
    return new URL(req.url).pathname.startsWith("/scans/")
      ? new Response(PNG16, { status: 206 }) : new Response('{"status":"search ok"}', { status: 200 });
  };
  env.TUNNEL_HOST = "backend.example.invalid";
  env.ASSETS = { fetch: async () => { throw new Error("a check reached the static pages"); } };
  await worker.scheduled({ scheduledTime: T0, cron: "*/5 * * * *" }, env, { waitUntil() {} });
  const urls = out.map((r) => r.url).sort();
  assert.deepEqual(urls, [
    "https://backend.example.invalid/api/health/search",
    `https://backend.example.invalid/scans/vol1_page100_image1.png?site_check=${encodeURIComponent(at(0))}`,
  ]);
  const st = env.FEEDBACK_DB.db.prepare("SELECT part, status FROM health_state ORDER BY part").all().map((r) => [r.part, r.status]);
  assert.deepEqual(st, [["scans", "up"], ["search", "up"]]);
  assert.deepEqual(PARTS, ["search", "scans"]);
});

test("wrangler.jsonc: every 5 minutes, and the settings the check reads", () => {
  const raw = readFileSync(new URL("../wrangler.jsonc", import.meta.url), "utf8").replace(/^\s*\/\/.*$/gm, "");
  const cfg = JSON.parse(raw);
  assert.deepEqual(cfg.triggers, { crons: ["*/5 * * * *"] });
  for (const k of ["SITE_ORIGIN", "HEALTH_SEARCH_PATH", "HEALTH_SEARCH_EXPECT", "HEALTH_SCAN_PATH"]) assert.ok(k in cfg.vars, k);
  assert.equal(cfg.vars.SITE_ORIGIN, "https://goatyardarchive.org");
  // Lane A1: the interim /api/books answers 200 even when Weaviate fails, so a 200 alone proves nothing for either
  // path; the expected text is never empty, and is the one A1 named for the path in use.
  const pair = [cfg.vars.HEALTH_SEARCH_PATH, cfg.vars.HEALTH_SEARCH_EXPECT];
  assert.ok(JSON.stringify(pair) === JSON.stringify(["/api/books", '"Genesis-Numbers"']) ||
            JSON.stringify(pair) === JSON.stringify(["/api/health/search", '"status":"ok"']), JSON.stringify(pair));
  assert.ok(!("SLACK_DIAGNOSTICS_WEBHOOK_URL" in cfg.vars), "the webhook is a secret, never a var");
});

// ---- The "it is back" reminder (Chris, 2026-12-20: the recovered line reminds him and gives the number) ----

test("it is back: Kit is asked once, by GET, for confirmed subscribers of the back_online form", async () => {
  const c = await backOnlineCount(env);
  assert.deepEqual(c, { n: 3 });
  assert.equal(kit.calls.length, 1);
  assert.equal(kit.calls[0].url, KIT_URL);
  assert.equal((kit.calls[0].init.method || "GET").toUpperCase(), "GET");
  assert.equal(kit.calls[0].init.body, undefined);
  assert.equal(kit.calls[0].init.headers["X-Kit-Api-Key"], KIT_KEY);
  assert.equal("Authorization" in kit.calls[0].init.headers, false);
});

test("it is back: the count is read where Kit puts it, or by length when one page holds everyone", async () => {
  const reply = (body) => () => new Response(JSON.stringify(body), { status: 200 });
  const cases = [
    [{ subscribers: [], pagination: { has_next_page: true, total_count: 1200 } }, { n: 1200 }],
    [{ subscribers: [], pagination: { has_next_page: true }, total_count: 7 }, { n: 7 }],
    [{ subscribers: [{}, {}], pagination: { has_next_page: false } }, { n: 2 }],
    [{ subscribers: [{}, {}], pagination: { has_next_page: true } }, { why: "Kit gave no count" }],
    [{ subscribers: [{}], pagination: {} }, { why: "Kit gave no count" }],
    [{ subscribers: [], pagination: { has_next_page: true, total_count: -1 } }, { why: "Kit gave no count" }],
    [{ subscribers: [], pagination: { has_next_page: true, total_count: "5" } }, { why: "Kit gave no count" }],
  ];
  for (const [body, want] of cases) {
    kit.answer = reply(body);
    assert.deepEqual(await backOnlineCount(env), want, JSON.stringify(body));
  }
  kit.answer = () => new Response("<html>KIT_DETAIL</html>", { status: 200 });
  assert.deepEqual(await backOnlineCount(env), { why: "Kit gave no count" });
});

test("it is back: missing settings ask nothing; Kit refusing or unreachable is said without its text", async () => {
  for (const m of [{ KIT_API_KEY: undefined }, { KIT_API_KEY: "" }, { KIT_FORM_BACK_ONLINE: undefined }, { KIT_FORM_BACK_ONLINE: "22/../x" }]) {
    assert.deepEqual(await backOnlineCount({ ...env, ...m }), { why: "sign-up is not set up" }, JSON.stringify(m));
  }
  assert.equal(kit.calls.length, 0);
  kit.answer = () => new Response("KIT_DETAIL", { status: 401 });
  assert.deepEqual(await backOnlineCount(env), { why: "Kit answered 401" });
  kit.answer = () => { throw new Error("KIT_DETAIL timeout"); };
  assert.deepEqual(await backOnlineCount(env), { why: "Kit could not be reached" });
});

test("it is back: the line, with one person, many, and an unknown number", () => {
  assert.equal(backLine({ n: 1 }), 'Send the "it is back" email from Kit by hand: 1 person is on the back_online list.');
  assert.equal(backLine({ n: 0 }), 'Send the "it is back" email from Kit by hand: 0 people are on the back_online list.');
  assert.equal(backLine({ why: "Kit answered 401" }),
    'Send the "it is back" email from Kit by hand. The number on the back_online list could not be read (Kit answered 401).');
});

test("it is back: no reminder while another part is still down; it comes with the last recovery", async () => {
  await round(0, allDown);
  assert.equal((await round(5, allDown)).posts.length, 1);
  const half = await round(10, { search: "ok", scans: allDown.scans });
  assert.equal(half.posts.length, 1);
  assert.match(half.posts[0], /^RECOVERED: Search works again/);
  assert.doesNotMatch(half.posts[0], /it is back/);
  assert.equal(kit.calls.length, 0, "Kit is not asked while a part is down");
  const all = await round(15, ok);
  assert.deepEqual(all.posts[0].split("\n").map((l) => l.slice(0, 30)),
    ["RECOVERED: Page scans works ag", 'Send the "it is back" email fr']);
  assert.equal(kit.calls.length, 1);
});

test("it is back: a recovered post that Slack refused is sent again with the reminder, and Kit is asked again", async () => {
  await round(0, searchDown);
  await round(5, searchDown);
  slack.ok = false;
  await round(10, ok);
  slack.ok = true;
  const again = await round(15, ok);
  assert.equal(again.posts.length, 1);
  assert.match(again.posts[0], /^RECOVERED: Search works again[^\n]*\nSend the "it is back" email from Kit by hand: 3 people are on the back_online list\.$/);
  assert.equal(kit.calls.length, 2);
  assert.deepEqual((await round(20, ok)).posts, []);
});
