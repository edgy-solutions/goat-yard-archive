// Tests for worker/health.js (the scheduled site check) and the Worker's scheduled handler. No packages needed:
//   node --test worker/health.test.mjs   (run the file by name; count the tests)
// Every outside service is a fake: no network call is made. The database is SQLite in memory with the real
// migrations applied (D1 is SQLite), behind a small adapter with D1's prepare/bind/run/all/first/batch.
import { test, beforeEach, afterEach, mock } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync, readdirSync } from "node:fs";
import {
  checkPart, step, notice, told, fresh, line, dailyLine, central, when, duration, runRound,
  DOWN_AFTER, WINDOW, WINDOW_DOWN, UP_AFTER, TIMEOUT_MS, BODY_MAX, monitorFailedDue, REMIND_MS, PARTS, KIT_BASE, backOnlineCount, backLine,
  answerFailure, dailySearch, searchDue, searchRecord, searchLine, searchDaily, DAILY_SEARCH_AT, SEARCH_TIMEOUT_MS,
  readKey, keyLevel, keyRecord, keyNotice, keyLine, keyDaily, KEY_WARN_PCT, AGE_MAX_S, resultAge,
} from "./health.js";
import worker from "../worker.js";

const HOOK = "https://hooks.example.invalid/diagnostics";
const PNG16 = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0x0d, 0x49, 0x48, 0x44, 0x52]);
let slack, realFetch, env, kit;
const KIT_KEY = "kit-key-not-real";
const KIT_URL = `${KIT_BASE}/v4/forms/2222/subscribers?status=active&include_total_count=true&per_page=1000&slim=true`;
const KIT_TAG_URL = `${KIT_BASE}/v4/tags/3333/subscribers?status=active&include_total_count=true&per_page=1000&slim=true`;
const kitCount = (n) => () => new Response(JSON.stringify({ subscribers: [], pagination: { has_next_page: n > 0, total_count: n } }), { status: 200 });
// Kit answering the form's count and the told tag's count: the list is the difference.
const kitBoth = (onForm, told) => (u) => (u.startsWith(KIT_BASE + "/v4/tags/") ? kitCount(told)() : kitCount(onForm)());

function d1() {
  const db = new DatabaseSync(":memory:");
  const dir = new URL("../migrations/", import.meta.url);
  const files = readdirSync(dir).filter((f) => /^\d{4}_.*\.sql$/.test(f)).sort();
  assert.ok(files.includes("0006_site_check.sql"), "migration 0006 is present");
  for (const f of files) db.exec(readFileSync(new URL(f, dir), "utf8"));
  const stmt = (sql, args = []) => ({
    sql, args,
    bind: (...a) => stmt(sql, a),
    // D1's run() reports the rows a write changed in meta.changes; the daily search's claim reads it.
    run: async () => ({ success: true, meta: { changes: Number(db.prepare(sql).run(...args).changes) } }),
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
  kit = { calls: [], answer: kitBoth(5, 2) };
  realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    const u = typeof url === "string" ? url : url.url;
    if (u === HOOK) { slack.posts.push(JSON.parse(init.body).text); return new Response("ok", { status: slack.ok ? 200 : 500 }); }
    if (u.startsWith(KIT_BASE + "/")) { kit.calls.push({ url: u, init }); return kit.answer(u); }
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
    KIT_TAG_BACK_ONLINE_TOLD: "3333",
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
  assert.deepEqual(central("2026-12-21T14:00:00Z"), { date: "2026-12-21", hour: 8, minute: 0 });
  assert.deepEqual(central("2026-07-01T13:00:00Z"), { date: "2026-07-01", hour: 8, minute: 0 });
  assert.deepEqual(central("2026-12-21T05:59:00Z"), { date: "2026-12-20", hour: 23, minute: 59 });
  assert.equal(duration(25 * 60000), "25 min");
  assert.equal(duration(67 * 60000), "1 h 7 min");
  assert.equal(duration(120 * 60000), "2 h");
});

// ---- One check ----

test("a check that answers in time leaves no timer behind to abort its request later", async () => {
  const seen = [];
  const r = await checkPart("search", env, fetcher(ok, seen), at(0), 50);
  assert.equal(r.ok, true);
  await new Promise((res) => setTimeout(res, 150));
  assert.equal(seen[0].signal.aborted, false, "the timeout was not cleared");
});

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
  const r1 = step(s, { ok: true }, at(121));
  assert.equal(notice(r1, at(121)), null, "one good round is not enough (UP_AFTER)");
  const r = step(r1, { ok: true }, at(123));
  assert.equal(notice(r, at(123)), "recovered");
  assert.equal(notice(told(r, "recovered", at(123)), at(130)), null);
});

test("state: no reminder while the latest round was good and the window has not cleared", () => {
  let s = fresh();
  for (let i = 0; i < 12; i++) s = step(s, { ok: false, detail: "x" }, at(i * 5));
  s = told(s, "down", at(55));
  s = step(s, { ok: true }, at(120));
  s = step(s, { ok: true }, at(125));
  assert.equal(s.status, "down", "the window still holds WINDOW_DOWN failures");
  assert.equal(notice(s, at(125)), null, "no reminder after a good round");
  s = step(s, { ok: false, detail: "x" }, at(130));
  assert.equal(notice(s, at(130)), "reminder", "a failed round brings the reminder back");
});

test("state: a recovered line Slack refused does not hide the next outage", () => {
  let s = step(step(fresh(), { ok: false, detail: "x" }, at(0)), { ok: false, detail: "x" }, at(5));
  s = told(s, "down", at(5));
  s = step(step(s, { ok: true }, at(10)), { ok: true }, at(15));
  assert.equal(notice(s, at(15)), "recovered");                       // Slack refuses it: told() is not called
  for (let i = 0; i < 12; i++) s = step(s, { ok: true }, at(20 + i * 5));   // a clean window: the first outage is gone
  s = step(step(s, { ok: false, detail: "y" }, at(200)), { ok: false, detail: "y" }, at(205));
  assert.equal(s.status, "down");
  assert.equal(s.failing_since, at(200));
  assert.equal(notice(s, at(205)), "down", "a new outage is told as down, not as a reminder of the old one");
  s = told(s, "down", at(205));
  assert.equal(s.told_since, at(200));
  assert.equal(notice(s, at(210)), null, "and is told once");
});

test("state: a part that recovers before Slack heard it was down says nothing", () => {
  let s = step(step(fresh(), { ok: false, detail: "x" }, at(0)), { ok: false, detail: "x" }, at(5));
  s = step(step(s, { ok: true }, at(10)), { ok: true }, at(15));     // the down notice was never told
  assert.equal(notice(s, at(15)), null);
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
  // Recovery needs UP_AFTER good rounds in a row and fewer than WINDOW_DOWN failures among the last WINDOW rounds:
  // 15 rounds failed, so the window is clear enough only at the 9th good round, minute 120.
  for (let m = 80; m < 120; m += 5) assert.deepEqual((await round(m, ok)).posts, [], `minute ${m}`);
  const back = await round(120, ok);
  assert.deepEqual(back.posts, ["RECOVERED: Search works again, as of Sun, Dec 20, 11:00 PM CST. It was down from Sun, Dec 20, 9:05 PM CST, for 1 h 55 min.\n" +
    'Send the "it is back" email from Kit by hand: 3 people are on the back_online list.']);
  assert.equal(kit.calls.length, 2, "Kit is asked only for the recovered notice");
  assert.deepEqual((await round(125, ok)).posts, []);
  const rows = env.FEEDBACK_DB.db.prepare("SELECT COUNT(*) AS n, SUM(ok) AS good FROM health_rounds").get();
  assert.deepEqual([rows.n, rows.good], [52, 26 + 11]);   // 26 rounds x 2 parts; scans always good, search good 11 times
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

test("it is back: Kit is asked, by GET, for confirmed subscribers of the form and of the told tag", async () => {
  const c = await backOnlineCount(env);
  assert.deepEqual(c, { n: 3 });
  assert.deepEqual(kit.calls.map((k) => k.url), [KIT_URL, KIT_TAG_URL]);
  for (const k of kit.calls) {
    assert.equal((k.init.method || "GET").toUpperCase(), "GET");
    assert.equal(k.init.body, undefined);
    assert.equal(k.init.headers["X-Kit-Api-Key"], KIT_KEY);
    assert.equal("Authorization" in k.init.headers, false);
  }
});

test("it is back: the list is the form less the told tag (ruling 5009ec68b3f5cd8a)", async () => {
  for (const [onForm, told, want] of [[5, 2, { n: 3 }], [4, 0, { n: 4 }], [4, 4, { n: 0 }], [0, 0, { n: 0 }],
    [2, 3, { why: "Kit's counts do not agree: 3 told, 2 on the form" }]]) {
    kit.answer = kitBoth(onForm, told);
    assert.deepEqual(await backOnlineCount(env), want, `${onForm} on form, ${told} told`);
  }
  assert.equal(backLine({ why: "Kit's counts do not agree: 3 told, 2 on the form" }),
    "Send the \"it is back\" email from Kit by hand. The number on the back_online list could not be read (Kit's counts do not agree: 3 told, 2 on the form).");
});

test("it is back: the told tag's count failing is said, and no number is given", async () => {
  const tagOnly = (r) => (u) => (u.startsWith(KIT_BASE + "/v4/tags/") ? r() : kitCount(5)());
  kit.answer = tagOnly(() => new Response("KIT_DETAIL", { status: 404 }));
  assert.deepEqual(await backOnlineCount(env), { why: "Kit answered 404" });
  kit.answer = tagOnly(() => new Response("<html>KIT_DETAIL</html>", { status: 200 }));
  assert.deepEqual(await backOnlineCount(env), { why: "Kit gave no count" });
  kit.answer = tagOnly(() => { throw new Error("KIT_DETAIL"); });
  assert.deepEqual(await backOnlineCount(env), { why: "Kit could not be reached" });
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
    kit.answer = (u) => (u.startsWith(KIT_BASE + "/v4/tags/") ? kitCount(0)() : reply(body)());
    assert.deepEqual(await backOnlineCount(env), want, JSON.stringify(body));
  }
  kit.answer = () => new Response("<html>KIT_DETAIL</html>", { status: 200 });
  assert.deepEqual(await backOnlineCount(env), { why: "Kit gave no count" });
});

test("it is back: missing settings ask nothing; Kit refusing or unreachable is said without its text", async () => {
  for (const m of [{ KIT_API_KEY: undefined }, { KIT_API_KEY: "" }, { KIT_FORM_BACK_ONLINE: undefined }, { KIT_FORM_BACK_ONLINE: "22/../x" },
    { KIT_TAG_BACK_ONLINE_TOLD: undefined }, { KIT_TAG_BACK_ONLINE_TOLD: "" }, { KIT_TAG_BACK_ONLINE_TOLD: "33/../x" }]) {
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
  assert.equal((await round(10, { search: "ok", scans: allDown.scans })).posts.length, 0, "one good round is not recovery");
  const half = await round(15, { search: "ok", scans: allDown.scans });
  assert.equal(half.posts.length, 1);
  assert.match(half.posts[0], /^RECOVERED: Search works again/);
  assert.doesNotMatch(half.posts[0], /it is back/);
  assert.equal(kit.calls.length, 0, "Kit is not asked while a part is down");
  // Scans failed 4 times (minutes 0..15): it is not up again while all 4 are in the window of 12 rounds, so not before minute 60.
  for (let m = 20; m < 60; m += 5) assert.equal((await round(m, ok)).posts.length, 0, `minute ${m}`);
  const all = await round(60, ok);
  assert.deepEqual(all.posts[0].split("\n").map((l) => l.slice(0, 30)),
    ["RECOVERED: Page scans works ag", 'Send the "it is back" email fr']);
  assert.equal(kit.calls.length, 2);
});

test("it is back: a recovered post that Slack refused is sent again with the reminder, and Kit is asked again", async () => {
  await round(0, searchDown);
  await round(5, searchDown);
  slack.ok = false;
  await round(10, ok);
  await round(15, ok);
  slack.ok = true;
  const again = await round(20, ok);
  assert.equal(again.posts.length, 1);
  assert.match(again.posts[0], /^RECOVERED: Search works again[^\n]*\nSend the "it is back" email from Kit by hand: 3 people are on the back_online list\.$/);
  assert.equal(kit.calls.length, 4);
  assert.deepEqual((await round(25, ok)).posts, []);
});

// ---- The daily real search (Chris, ruling 5009ec68b3f5cd8a: "once a day at a fixed hour, through the site check,
// ... one hosted call. Its failure is reported in #gya-diagnostics like any other.") ----

const Q = "Why did God rest on the seventh day?";
const J = (o) => JSON.stringify(o);
const ANSWER = () => new Response(J({ answer: "Gill says", refused: false, answer_unavailable: false, citations: [] }), { status: 200 });
const cst = (d, h, m) => new Date(Date.UTC(2026, 11, d, h + 6, m)).toISOString();   // Central (CST) wall time, Dec d
// The fetcher above, with /api/search answered by searchAnswer and every search request kept in calls.
function withSearch(answers, searchAnswer, calls) {
  const base = fetcher(answers);
  return async (req) => {
    if (new URL(req.url).pathname === "/api/search") { calls.push(req); return searchAnswer(req); }
    return base(req);
  };
}

test("daily search: an answer is 200, readable, not unavailable, not refused and not empty; else fixed words", () => {
  assert.equal(answerFailure(200, J({ answer: "text", refused: false, answer_unavailable: false })), null);
  assert.equal(answerFailure(200, J({ answer: "text" })), null, "main's reply has no answer_unavailable field");
  for (const [st, body, words] of [
    [429, "SECRET limit text", "it was refused as over the search limit (it answered 429)"],
    [502, "SECRET", "the cluster is unreachable (it answered 502)"],
    [530, "SECRET", "the cluster is unreachable (it answered 530)"],
    [500, J({ detail: "SECRET Search Engine not initialized" }), "it answered 500 instead of 200"],
    [200, "<html>SECRET</html>", "it answered 200, but not with a readable answer"],
    [200, "[1]", "it answered 200, but not with a readable answer"],
    [200, "null", "it answered 200, but not with a readable answer"],
    [200, J({ answer: "SECRET degraded text", answer_unavailable: true }), "it answered 200, but no answer could be written (answer_unavailable)"],
    [200, J({ answer: "SECRET", refused: true }), "it answered 200, but declined the question (refused)"],
    [200, J({ answer: " \n " }), "it answered 200 with an empty answer"],
    [200, J({ answer: null }), "it answered 200 with an empty answer"],
    [200, J({}), "it answered 200 with an empty answer"],
  ]) assert.equal(answerFailure(st, body), words, `${st} ${body}`);
});

test("daily search: an answer in time leaves no timer behind to abort its request later", async () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  const calls = [];
  const r = await dailySearch(env, withSearch(ok, ANSWER, calls), 50);
  assert.equal(r.ok, true);
  await new Promise((res) => setTimeout(res, 150));
  assert.equal(calls[0].signal.aborted, false, "the timeout was not cleared");
});

test("daily search: one POST of the fixed question to the public /api/search, not signed in; failures in fixed words", async () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  const calls = [];
  const r = await dailySearch(env, withSearch(ok, ANSWER, calls));
  assert.equal(r.ok, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "https://site.example.invalid/api/search");
  assert.equal(calls[0].headers.get("Content-Type"), "application/json");
  assert.equal(calls[0].headers.get("Authorization"), null);
  assert.deepEqual(JSON.parse(await calls[0].text()), { query: Q });
  assert.equal(SEARCH_TIMEOUT_MS, 120000);
  const thrown = await dailySearch(env, async () => { throw new Error("SECRET connection detail"); });
  assert.deepEqual([thrown.ok, thrown.detail], [false, "the request could not be made (no connection)"]);
  const slow = await dailySearch(env, () => new Promise(() => {}), 2000);
  assert.deepEqual([slow.ok, slow.detail], [false, "no answer within 2 seconds"]);
  const big = await dailySearch(env, async () => new Response(" ".repeat((1 << 20) + 1) + J({ answer: "x" }), { status: 200 }));
  assert.deepEqual([big.ok, big.detail], [false, "it answered, but the reply was over 1 MB"]);
  const edge = await dailySearch(env, async () => new Response(" ".repeat((1 << 20) - 14) + J({ answer: "x" }), { status: 200 }));
  assert.equal(edge.ok, true, "a reply of exactly 1 MB is read whole");
});

test("daily search: due from the 7:55 am Central round until 9 am, in CST and CDT, and only with a question set", () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  assert.equal(DAILY_SEARCH_AT, 7 * 60 + 55);
  assert.equal(searchDue(env, cst(21, 7, 50)), false);
  assert.equal(searchDue(env, cst(21, 7, 55)), true);
  assert.equal(searchDue(env, cst(21, 8, 55)), true);
  assert.equal(searchDue(env, cst(21, 9, 0)), false);
  assert.equal(searchDue(env, "2026-07-01T12:55:00.000Z"), true, "7:55 CDT");
  assert.equal(searchDue(env, "2026-07-01T11:55:00.000Z"), false, "6:55 CDT");
  env.HEALTH_DAILY_SEARCH_QUERY = "  ";
  assert.equal(searchDue(env, cst(21, 7, 55)), false);
  delete env.HEALTH_DAILY_SEARCH_QUERY;
  assert.equal(searchDue(env, cst(21, 7, 55)), false);
});

test("daily search round: one call at 7:55 and none after; the 8 am line says it answered; nothing else is posted", async () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  const calls = [];
  const f = withSearch(ok, ANSWER, calls);
  await runRound(env, f, cst(21, 7, 50));
  assert.equal(calls.length, 0);
  const r = await runRound(env, f, cst(21, 7, 55));
  assert.deepEqual([calls.length, r.search.ran, slack.posts], [1, true, []]);
  for (const t of [cst(21, 8, 0), cst(21, 8, 5), cst(21, 8, 55), cst(21, 9, 0)]) await runRound(env, f, t);
  assert.equal(calls.length, 1, "one call a day");
  assert.deepEqual(slack.posts, [
    "Daily site check: all well. Last 24 hours: Search: 3 checks, 0 failed; Page scans: 3 checks, 0 failed. Daily search: answered in 0 s.",
  ]);
  const rows = env.FEEDBACK_DB.db.prepare("SELECT at, ok FROM health_rounds WHERE part = 'daily_search'").all().map((x) => [x.at, x.ok]);
  assert.deepEqual(rows, [[cst(21, 7, 55), 1]]);
  await runRound(env, f, cst(22, 7, 55));
  assert.equal(calls.length, 2, "the next day has its own call");
});

test("daily search round: a missed 7:55 round is made up at 8:00, before the 8 am line; after 9 am it is not", async () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  const calls = [];
  const f = withSearch(ok, ANSWER, calls);
  await runRound(env, f, cst(21, 8, 0));
  assert.equal(calls.length, 1);
  assert.match(slack.posts[0], /^Daily site check: all well\. .* Daily search: answered in 0 s\.$/);
  await runRound(env, f, cst(22, 9, 0));
  await runRound(env, f, cst(22, 13, 0));
  assert.equal(calls.length, 1, "a day whose window passed gets no call");
});

test("daily search: the day is claimed before the call; two rounds at once make one call; a lost result is said", async () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  const claimSeen = [];
  const calls = [];
  const claimNow = () => env.FEEDBACK_DB.db.prepare("SELECT v FROM health_meta WHERE k = 'daily_search_day'").get()?.v;
  const f = withSearch(ok, () => { claimSeen.push(claimNow()); return ANSWER(); }, calls);
  await Promise.all([runRound(env, f, cst(21, 7, 55)), runRound(env, f, cst(21, 7, 55))]);
  assert.equal(calls.length, 1);
  assert.deepEqual(claimSeen, ["2026-12-21"], "claimed before the call was made");
  // A round that dies during the call leaves the claim and no result: no retry, and the 8 am line says so.
  env.FEEDBACK_DB.db.exec("UPDATE health_meta SET v = '2026-12-22' WHERE k = 'daily_search_day'");
  await runRound(env, f, cst(22, 7, 55));
  await runRound(env, f, cst(22, 8, 0));
  assert.equal(calls.length, 1);
  assert.match(slack.posts.at(-1), /^Daily site check: NOT all well\. Last 24 hours: .* Daily search: no result today \(the day was claimed, but no result was stored\)\.$/);
});

test("daily search: a store that does not report the claim makes no call, and the 8 am line says there is no result", async () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  const inner = env.FEEDBACK_DB;
  const strip = (st) => ({ ...st, bind: (...a) => strip(st.bind(...a)), run: async () => { await st.run(); return { success: true }; } });
  env.FEEDBACK_DB = { ...inner, prepare: (sql) => strip(inner.prepare(sql)) };
  const calls = [];
  const f = withSearch(ok, ANSWER, calls);
  await runRound(env, f, cst(21, 7, 55));
  await runRound(env, f, cst(21, 8, 0));
  assert.equal(calls.length, 0);
  assert.equal(slack.posts.length, 1);
  assert.match(slack.posts[0], /^Daily site check: NOT all well\. Last 24 hours: .* Daily search: no result today \(the day was claimed, but no result was stored\)\.$/);
});

test("daily search: a failure is told at once and in the 8 am line; each failed day is told; the first good day is told as recovered", async () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  let answer = () => new Response(J({ answer: "SECRET degraded text", answer_unavailable: true }), { status: 200 });
  const calls = [];
  const f = withSearch(ok, () => answer(), calls);
  await runRound(env, f, cst(21, 7, 55));
  assert.deepEqual(slack.posts, [
    "SEARCH FAILED: the daily search gave no answer at Mon, Dec 21, 7:55 AM CST. Last check: it answered 200, but no answer could be written (answer_unavailable).",
  ]);
  await runRound(env, f, cst(21, 8, 0));
  assert.equal(slack.posts[1], "Daily site check: NOT all well. Last 24 hours: Search: 2 checks, 0 failed; Page scans: 2 checks, 0 failed. " +
    "Daily search: FAILED (it answered 200, but no answer could be written (answer_unavailable)).");
  answer = () => new Response("SECRET", { status: 502 });
  await runRound(env, f, cst(22, 7, 55));
  assert.equal(slack.posts[2], "SEARCH FAILED: the daily search gave no answer at Tue, Dec 22, 7:55 AM CST. Last check: the cluster is unreachable (it answered 502). " +
    "Every daily search since Mon, Dec 21, 7:55 AM CST has failed.");
  answer = ANSWER;
  await runRound(env, f, cst(23, 7, 55));
  assert.equal(slack.posts[3], "RECOVERED: the daily search answered again at Wed, Dec 23, 7:55 AM CST, in 0 s. It had failed since Mon, Dec 21, 7:55 AM CST.");
  await runRound(env, f, cst(24, 7, 55));
  assert.equal(slack.posts.length, 4, "a good day after a good day says nothing until 8 am");
  assert.equal(calls.length, 4);
  assert.ok(!slack.posts.some((p) => p.includes("SECRET")), "no text from a reply reaches Slack");
});

test("daily search: a failure notice Slack refused is sent next round, once", async () => {
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  const f = withSearch(ok, () => new Response("x", { status: 500 }), []);
  slack.ok = false;
  await runRound(env, f, cst(21, 7, 55));
  slack.ok = true;
  await runRound(env, f, cst(21, 8, 0));
  await runRound(env, f, cst(21, 8, 5));
  assert.equal(slack.posts.length, 3);
  assert.equal(slack.posts[0], slack.posts[1]);
  assert.match(slack.posts[1], /^SEARCH FAILED: .* Last check: it answered 500 instead of 200\.$/);
  assert.match(slack.posts[2], /^Daily site check: NOT all well\. .* Daily search: FAILED \(it answered 500 instead of 200\)\.$/);
});

test("daily search: with no question set there is no call and the 8 am line has no search part", async () => {
  const calls = [];
  const f = withSearch(ok, ANSWER, calls);
  await runRound(env, f, cst(21, 7, 55));
  await runRound(env, f, cst(21, 8, 0));
  assert.equal(calls.length, 0);
  assert.deepEqual(slack.posts, ["Daily site check: all well. Last 24 hours: Search: 2 checks, 0 failed; Page scans: 2 checks, 0 failed."]);
});

test("daily search: pure parts: the record, its line and its part of the 8 am line", () => {
  const r1 = searchRecord(null, { ok: false, detail: "d" }, "2026-12-21", cst(21, 7, 55));
  assert.deepEqual([r1.notice, r1.down_since, r1.told], ["failed", cst(21, 7, 55), false]);
  const r2 = searchRecord(r1, { ok: false, detail: "e" }, "2026-12-22", cst(22, 7, 55));
  assert.equal(r2.down_since, cst(21, 7, 55));
  const r3 = searchRecord(r2, { ok: true, detail: null, ms: 41500 }, "2026-12-23", cst(23, 7, 55));
  assert.deepEqual([r3.notice, r3.down_since, r3.was_down_since, r3.ms], ["recovered", null, cst(21, 7, 55), 41500]);
  assert.match(searchLine(r3), / in 42 s\. /);
  const r4 = searchRecord(r3, { ok: true, detail: null, ms: 5 }, "2026-12-24", cst(24, 7, 55));
  assert.deepEqual([r4.notice, searchLine(r4)], [null, ""]);
  assert.deepEqual(searchDaily("2026-12-23", r3, "2026-12-23"), { ok: true, text: "Daily search: answered in 42 s." });
  assert.deepEqual(searchDaily("2026-12-22", r3, "2026-12-23"), { ok: false, text: "Daily search: did not run today." });
  assert.deepEqual(searchDaily("2026-12-24", r3, "2026-12-24"), { ok: false, text: "Daily search: no result today (the day was claimed, but no result was stored)." });
});

test("scheduled(): at 7:55 am Central the daily search goes through the Worker's own handler to the tunnel, as a POST", async () => {
  const out = [];
  globalThis.fetch = async (url, init) => {
    const req = url instanceof Request ? url : new Request(url, init);
    if (req.url === HOOK) { slack.posts.push(JSON.parse(await req.text()).text); return new Response("ok"); }
    out.push({ url: req.url, method: req.method, body: req.method === "POST" ? await req.text() : null });
    const p = new URL(req.url).pathname;
    if (p === "/api/search") return ANSWER();
    return p.startsWith("/scans/") ? new Response(PNG16, { status: 206 }) : new Response('{"status":"search ok"}', { status: 200 });
  };
  env.TUNNEL_HOST = "backend.example.invalid";
  env.HEALTH_DAILY_SEARCH_QUERY = Q;
  env.ASSETS = { fetch: async () => { throw new Error("a check reached the static pages"); } };
  await worker.scheduled({ scheduledTime: Date.parse(cst(21, 7, 55)), cron: "*/5 * * * *" }, env, { waitUntil() {} });
  const s = out.filter((x) => x.url === "https://backend.example.invalid/api/search");
  assert.deepEqual(s, [{ url: "https://backend.example.invalid/api/search", method: "POST", body: J({ query: Q }) }]);
  assert.deepEqual(slack.posts, []);
  const rec = JSON.parse(env.FEEDBACK_DB.db.prepare("SELECT v FROM health_meta WHERE k = 'daily_search'").get().v);
  assert.equal(rec.ok, true);
});

test("wrangler.jsonc: the daily search's question is set, and is a question, not a bare reference", () => {
  const raw = readFileSync(new URL("../wrangler.jsonc", import.meta.url), "utf8").replace(/^\s*\/\/.*$/gm, "");
  const q = JSON.parse(raw).vars.HEALTH_DAILY_SEARCH_QUERY;
  assert.equal(typeof q, "string");
  assert.ok(q.trim().length > 10, q);
  assert.ok(!/\d/.test(q), "no chapter or verse numbers: a bare reference takes another path in the backend");
});

// ---- The signed-in key's use (Chris, ruling e1c14f877cd83a97, item 2: "the monitor reports the signed-in key's
// usage and warns at 80 percent, built into #19's switch to the search health check") ----

// The search health check's reply as Lane A1 gave it for 0.3.5 (#8), with the signed-in key as given.
const healthReply = (key, extra = {}, status = 200) => () => new Response(JSON.stringify({
  status: status === 200 ? "search ok" : "error", stage: "ok", results: 3, took_ms: 812, age_s: 12.5, ...extra,
  detail: "SECRET reply text",
  answer: { last: "ok", age_s: 412.3, last_ok_age_s: 412.3, last_failed_age_s: null },
  openrouter: { keys: { signed_in: key, anonymous: { state: "no_limit", used_pct: null, reset: "never", warn: false } },
                warn: !!(key && key.warn), age_s: 95.0 },
}), { status });
const keyAt = (pct, state = "ok", warn = pct !== null && pct >= 80) => ({ state, used_pct: pct, reset: "monthly", warn, note: "SECRET key text" });
const withKey = (key, extra, status) => ({ search: healthReply(key, extra, status), scans: "ok" });

test("search check: a stored result AGE_MAX_S old or more fails; younger passes; a reply without age_s is not judged by age", async () => {
  assert.equal(AGE_MAX_S, 300);
  const run = (extra) => checkPart("search", env, fetcher(withKey(keyAt(10), extra)), at(0));
  assert.equal((await run({ age_s: 299.9 })).ok, true);
  assert.deepEqual(await run({ age_s: 300 }), { ok: false, detail: "it answered with a stored result 300 s old (the limit is 300 s)", key: { state: "ok", used_pct: 10, warn: false } });
  assert.equal((await run({ age_s: 4000.7 })).detail, "it answered with a stored result 4000 s old (the limit is 300 s)");
  assert.equal((await run({ age_s: "999" })).ok, true, "only a number is an age");
  assert.equal((await checkPart("search", env, fetcher(ok), at(0))).ok, true, "no age_s: not judged");
  assert.equal(resultAge('{"answer":{"age_s":999}}'), null, "only the top-level age_s is the check's own");
});

test("key: read only from the fixed shape; anything else is no reading", () => {
  const body = (k) => JSON.stringify({ openrouter: { keys: { signed_in: k } } });
  assert.deepEqual(readKey(body(keyAt(41.2))), { state: "ok", used_pct: 41.2, warn: false });
  assert.deepEqual(readKey(body({ state: "ok", used_pct: 85, warn: true, note: "SECRET text" })), { state: "ok", used_pct: 85, warn: true });
  assert.deepEqual(readKey(body({ state: "no_limit", used_pct: null, warn: false })), { state: "no_limit", used_pct: null, warn: false });
  assert.deepEqual(readKey(body({ state: "ok", used_pct: "85", warn: "true" })), { state: "ok", used_pct: null, warn: false });
  assert.deepEqual(readKey(body({ state: "ok", used_pct: -1, warn: false })), { state: "ok", used_pct: null, warn: false });
  for (const bad of [body({ state: "melted", used_pct: 10 }), body(null), body([1]), JSON.stringify({ openrouter: { keys: [] } }),
                     JSON.stringify({ status: "ok" }), '{"genesis":', "", '[{"name":"Genesis-Numbers"}]'])
    assert.equal(readKey(bad), null, bad);
});

test("key: the level: refused; warn at 80% or more, or when the API flags it; ok; unknown when its use cannot be read", () => {
  assert.equal(KEY_WARN_PCT, 80);
  const lv = (state, used_pct, warn = false) => keyLevel({ state, used_pct, warn });
  assert.equal(lv("ok", 79.99), "ok");
  assert.equal(lv("ok", 80), "warn");
  assert.equal(lv("ok", 100), "warn");
  assert.equal(lv("ok", 12, true), "warn");
  assert.equal(lv("ok", null), "ok");
  assert.equal(lv("no_limit", null), "ok");
  assert.equal(lv("refused", 99, true), "refused");
  for (const s of ["not_configured", "unreachable", "bad_reply"]) assert.equal(lv(s, null), "unknown", s);
});

test("key round timeline: quiet while under 80%; warned once; cleared; refused; an unreadable round changes nothing told; accepted again", async () => {
  assert.deepEqual((await round(0, withKey(keyAt(41.2)))).posts, []);
  assert.deepEqual((await round(5, withKey(keyAt(79.9)))).posts, []);
  assert.deepEqual((await round(10, withKey(keyAt(82.4)))).posts,
    ["KEY WARNING: the signed-in OpenRouter key is at 82% of its limit used, as of Sun, Dec 20, 9:10 PM CST (the warning is at 80%)."]);
  assert.deepEqual((await round(15, withKey(keyAt(85)))).posts, [], "told once, not each round");
  assert.deepEqual((await round(20, withKey(keyAt(79.9)))).posts,
    ["KEY CLEARED: the signed-in key is under the warning again, at 79% of its limit used, as of Sun, Dec 20, 9:20 PM CST."]);
  assert.deepEqual((await round(25, withKey(keyAt(null, "refused", false)))).posts,
    ["KEY REFUSED: OpenRouter refuses the signed-in key, as of Sun, Dec 20, 9:25 PM CST. Searches that spend it cannot be answered."]);
  assert.deepEqual((await round(30, withKey(keyAt(null, "unreachable", false)))).posts, [], "unknown: nothing told");
  assert.deepEqual((await round(35, withKey(keyAt(null, "refused", false)))).posts, [], "still refused: told already");
  assert.deepEqual((await round(40, withKey(keyAt(50)))).posts,
    ["KEY CLEARED: the signed-in key is accepted again, at 50% of its limit used, as of Sun, Dec 20, 9:40 PM CST."]);
  const rec = JSON.parse(env.FEEDBACK_DB.db.prepare("SELECT v FROM health_meta WHERE k = 'signed_in_key'").get().v);
  assert.deepEqual([rec.level, rec.told, rec.used_pct, rec.at], ["ok", "ok", 50, at(40)]);
  const sent = await healthReply(keyAt(82.4))().text();
  assert.ok(sent.includes("SECRET reply text") && sent.includes("SECRET key text"), "the replies carry text that must not reach Slack");
  assert.ok(!slack.posts.join("\n").includes("SECRET"));
});

test("key: the reading is taken from a failing search check's reply too, and a warning is told while search is failing", async () => {
  const r = await round(0, withKey(keyAt(90), {}, 503));
  assert.equal(r.r.results.search.ok, false);
  assert.deepEqual(r.posts, ["KEY WARNING: the signed-in OpenRouter key is at 90% of its limit used, as of Sun, Dec 20, 9:00 PM CST (the warning is at 80%)."]);
});

test("key: a warning Slack refused is sent next round, once", async () => {
  slack.ok = false;
  assert.equal((await round(0, withKey(keyAt(81)))).posts.length, 1);
  slack.ok = true;
  assert.deepEqual((await round(5, withKey(keyAt(81)))).posts,
    ["KEY WARNING: the signed-in OpenRouter key is at 81% of its limit used, as of Sun, Dec 20, 9:05 PM CST (the warning is at 80%)."]);
  assert.deepEqual((await round(10, withKey(keyAt(81)))).posts, []);
});

test("key: before the switch (no reading ever) nothing is stored, told or added to the 8 am line", async () => {
  for (let m = 0; m < 30; m += 5) assert.deepEqual((await round(m, ok)).posts, []);
  assert.equal(env.FEEDBACK_DB.db.prepare("SELECT v FROM health_meta WHERE k = 'signed_in_key'").get(), undefined);
  assert.equal(keyDaily(null, at(0)), undefined);
});

test("key: the 8 am line gives its use; a warning, a refusal, an unread use or a stale reading is not all well", async () => {
  const eight = new Date(Date.UTC(2026, 11, 21, 14, 0)).toISOString();
  await runRound(env, fetcher(withKey(keyAt(41.2))), eight);
  assert.deepEqual(slack.posts, ["Daily site check: all well. Last 24 hours: Search: 1 checks, 0 failed; Page scans: 1 checks, 0 failed. Signed-in key: 41% of its limit used."]);
  const rec = (o) => ({ state: "ok", used_pct: 10, warn: false, level: "ok", told: "ok", at: eight, ...o });
  assert.deepEqual(keyDaily(rec({ used_pct: 83.5, warn: true, level: "warn" }), eight), { ok: false, text: "Signed-in key: 83% of its limit used, at or over the 80% warning." });
  assert.deepEqual(keyDaily(rec({ used_pct: null, warn: true, level: "warn" }), eight), { ok: false, text: "Signed-in key: flagged by the API, no figure given, at or over the 80% warning." });
  assert.deepEqual(keyDaily(rec({ state: "refused", level: "refused" }), eight), { ok: false, text: "Signed-in key: REFUSED by OpenRouter." });
  assert.deepEqual(keyDaily(rec({ state: "unreachable", used_pct: null, level: "unknown" }), eight), { ok: false, text: "Signed-in key: its use could not be read (OpenRouter did not answer the API)." });
  assert.deepEqual(keyDaily(rec({ state: "not_configured", used_pct: null, level: "unknown" }), eight), { ok: false, text: "Signed-in key: not set on the API." });
  assert.deepEqual(keyDaily(rec({ state: "no_limit", used_pct: null }), eight), { ok: true, text: "Signed-in key: no limit is set on it, so there is nothing to warn against." });
  assert.deepEqual(keyDaily(rec({ used_pct: null }), eight), { ok: true, text: "Signed-in key: working; the API gave no figure for its use." });
  const old = new Date(Date.parse(eight) - 24 * 3600000 - 60000).toISOString();
  assert.deepEqual(keyDaily(rec({ at: old }), eight), { ok: false, text: "Signed-in key: no reading since Sun, Dec 20, 7:59 AM CST." });
  assert.deepEqual(keyDaily(rec({ at: new Date(Date.parse(eight) - 24 * 3600000).toISOString() }), eight).ok, true, "exactly 24 hours is still a reading");
  const st = { search: fresh(), scans: fresh() }, c = { search: { checks: 1, failed: 0 }, scans: { checks: 1, failed: 0 } };
  assert.match(dailyLine(st, c, undefined, keyDaily(rec({ used_pct: 90, level: "warn" }), eight)), /^Daily site check: NOT all well\. .* Signed-in key: 90% of its limit used, at or over the 80% warning\.$/);
});

test("key: after the switch, readings that stop are said in the 8 am line with since when", async () => {
  await round(0, withKey(keyAt(30)));                          // Sun 9:00 PM CST: the last reading
  const nextNext8 = new Date(Date.UTC(2026, 11, 22, 14, 0)).toISOString();   // Tue 8 am CST, over 24 h later
  await runRound(env, fetcher(ok), nextNext8);
  assert.match(slack.posts.at(-1), /^Daily site check: NOT all well\. .* Signed-in key: no reading since Sun, Dec 20, 9:00 PM CST\.$/);
});

test("key: pure parts: the record keeps what was told; the notice follows the level", () => {
  const r1 = keyRecord(null, { state: "ok", used_pct: 85, warn: true }, at(0));
  assert.deepEqual(r1, { state: "ok", used_pct: 85, warn: true, level: "warn", at: at(0), told: "ok", told_at: null });
  assert.equal(keyNotice(r1), "warn");
  const r2 = keyRecord({ ...r1, told: "warn", told_at: at(0) }, null, at(5));
  assert.deepEqual([r2.told, r2.at, keyNotice(r2)], ["warn", at(0), null]);
  assert.equal(keyRecord(null, null, at(0)), null);
  assert.equal(keyNotice(keyRecord(null, { state: "unreachable", used_pct: null, warn: false }, at(0))), null);
  assert.equal(keyLine("nothing", r1, at(0)), "");
});

// ---- Flapping, the silent monitor, long replies, timeouts (ruling 3d7d4f849b6d51f6, item 2) ----

// Steps one part through rounds ("0" failed, "1" good), telling Slack each notice as runRound does.
function drive(pattern, start = fresh()) {
  let st = start;
  const kinds = [];
  [...pattern].forEach((c, i) => {
    st = step(st, { ok: c === "1", detail: "it answered 502" }, at(i * 5));
    const k = notice(st, at(i * 5));
    if (k) { kinds.push(k); st = told(st, k, at(i * 5)); }
  });
  return { st, kinds };
}

test("flapping: the constants, and the state a part starts with", () => {
  assert.deepEqual([WINDOW, WINDOW_DOWN, UP_AFTER], [12, 4, 2]);
  const f = fresh();
  assert.deepEqual([f.ok_streak, f.recent], [0, ""]);
});

test("flapping: fail, fail, ok repeated 8 times is one down notice and no recovered", () => {
  const { kinds, st } = drive("001".repeat(8));
  assert.deepEqual(kinds.filter((k) => k !== "reminder"), ["down"]);
  assert.equal(st.status, "down");
  assert.ok(st.recent.length <= WINDOW);
});

test("flapping: fail, ok alternating for 12 rounds goes down by the window rule, and the line says how many failed", () => {
  const { kinds, st } = drive("01".repeat(6));
  assert.deepEqual(kinds, ["down"]);
  assert.equal(st.status, "down");
  assert.ok(st.fail_streak < DOWN_AFTER);
  assert.match(line("search", "down", st, at(55)), /\(\d+ of the last 12 checks failed\)\. Last check: it answered 502\.$/);
  assert.equal(st.last_detail, "it answered 502");
  assert.notEqual(st.failing_since, null);
});

test("flapping: after down, ok, ok with fewer than WINDOW_DOWN failures in the window is recovered", () => {
  const { kinds, st } = drive("00" + "1".repeat(9));
  // 2 failures, then the window holds 2 of them while the good rounds count up
  assert.deepEqual(kinds, ["down", "recovered"]);
  assert.equal(st.status, "up");
  assert.deepEqual([st.failing_since, st.last_detail], [null, null]);
  const two = drive("000", fresh());
  const r = drive("11", two.st);
  assert.deepEqual(r.kinds, ["recovered"]);
});

test("flapping: ok, ok while WINDOW_DOWN or more of the window failed is not recovered", () => {
  const down = drive("0000");
  assert.equal(down.st.status, "down");
  const r = drive("1111", down.st);
  assert.deepEqual(r.kinds, []);
  assert.equal(r.st.status, "down");
  assert.ok(r.st.ok_streak >= UP_AFTER);
  assert.ok(r.st.recent.split("0").length - 1 >= WINDOW_DOWN);
  // once the failures leave the window it is recovered
  assert.deepEqual(drive("1".repeat(8), r.st).kinds, ["recovered"]);
});

test("flapping: a state without ok_streak or recent (the 608d204 shape) steps correctly", () => {
  const old = { status: "down", fail_streak: 3, failing_since: at(0), last_detail: "x", told: "down", told_at: at(10), told_since: at(0) };
  const a = step(old, { ok: true }, at(15));
  assert.deepEqual([a.status, a.ok_streak, a.recent], ["down", 1, "1"]);
  const b = step(a, { ok: true }, at(20));
  assert.equal(notice(b, at(20)), "recovered");
  const c = step({ status: "up", fail_streak: 1, failing_since: at(0), last_detail: "x", told: "up", told_at: null, told_since: null }, { ok: false, detail: "y" }, at(5));
  assert.deepEqual([c.status, c.recent], ["down", "0"]);
});

test("flapping: a stored row with null ok_streak or recent loads with the defaults; the columns round-trip", async () => {
  const db = env.FEEDBACK_DB.db;
  db.exec("INSERT INTO health_state (part, status, fail_streak, told) VALUES ('search', 'up', 1, 'up')");
  await round(0, searchDown);
  const row = db.prepare("SELECT status, fail_streak, ok_streak, recent FROM health_state WHERE part = 'search'").get();
  assert.deepEqual({ ...row }, { status: "down", fail_streak: 2, ok_streak: 0, recent: "0" });
  await round(5, ok);
  const row2 = db.prepare("SELECT ok_streak, recent FROM health_state WHERE part = 'search'").get();
  assert.deepEqual({ ...row2 }, { ok_streak: 1, recent: "01" });
});

test("migration 0007 adds the two columns and does not edit 0006", () => {
  const dir = new URL("../migrations/", import.meta.url);
  const m = readFileSync(new URL("0007_site_check_window.sql", dir), "utf8");
  assert.match(m, /ADD COLUMN ok_streak INTEGER NOT NULL DEFAULT 0/);
  assert.match(m, /ADD COLUMN recent TEXT NOT NULL DEFAULT ''/);
});

test("scheduled(): when the round cannot run, one MONITOR FAILED line at minutes 0 to 4 of the hour, none at 5; the error is rethrown", async () => {
  delete env.FEEDBACK_DB;
  const hour = Date.parse("2026-12-21T04:00:00Z");
  for (const m of [0, 1, 4, 5, 30, 59]) {
    const before = slack.posts.length;
    await assert.rejects(
      worker.scheduled({ scheduledTime: hour + m * 60000 }, env, { waitUntil() {} }),
      /no FEEDBACK_DB binding/);
    const posted = slack.posts.slice(before);
    if (m < 5) {
      assert.equal(posted.length, 1, `minute ${m}`);
      assert.equal(posted[0], "MONITOR FAILED: the site check could not run (Error: site check: no FEEDBACK_DB binding). Search and page scans are not being checked.");
    } else assert.deepEqual(posted, [], `minute ${m}`);
  }
  assert.equal(monitorFailedDue(hour + 4 * 60000 + 59999), true);
  assert.equal(monitorFailedDue(hour + 5 * 60000), false);
});

test("scheduled(): the MONITOR FAILED line is one line, cut at 120 characters, and Slack-escaped; no webhook is no post", async () => {
  env.FEEDBACK_DB = { prepare() { throw Object.assign(new TypeError("bad <b>\nline</b> & " + "x".repeat(300)), {}); } };
  await assert.rejects(worker.scheduled({ scheduledTime: Date.parse("2026-12-21T04:02:00Z") }, env, { waitUntil() {} }), TypeError);
  assert.equal(slack.posts.length, 1);
  assert.doesNotMatch(slack.posts[0], /\n|<b>/);
  assert.match(slack.posts[0], /^MONITOR FAILED: the site check could not run \(TypeError: bad &lt;b&gt; line&lt;\/b&gt; &amp; x+\)\. Search and page scans are not being checked\.$/);
  assert.ok(slack.posts[0].length < 120 + 200);
  slack.posts.length = 0;
  delete env.SLACK_DIAGNOSTICS_WEBHOOK_URL;
  await assert.rejects(worker.scheduled({ scheduledTime: Date.parse("2026-12-21T04:02:00Z") }, env, { waitUntil() {} }), TypeError);
  assert.deepEqual(slack.posts, []);
});

test("search check: a reply over BODY_MAX is counted by its status, says it was not read, and gives no age or key", async () => {
  assert.equal(BODY_MAX, 65536);
  const note = "reply longer than 65536 bytes; not read";
  const filler = " ".repeat(70000);
  const good = '{"status":"search ok","age_s":9999,"openrouter":{"keys":{"signed_in":{"state":"ok","used_pct":95}}}}' + filler;
  const r = await checkPart("search", env, fetcher({ search: () => new Response(good, { status: 200 }) }), at(0));
  assert.deepEqual([r.ok, r.detail, r.key], [true, note, null]);
  const bad = await checkPart("search", env, fetcher({ search: () => new Response(filler, { status: 502 }) }), at(0));
  assert.deepEqual([bad.ok, bad.detail, bad.key], [false, "the cluster is unreachable (it answered 502); " + note, null]);
  // exactly BODY_MAX bytes is not a cut reply
  const exact = '{"status":"search ok","age_s":9999}';
  const fit = await checkPart("search", env, fetcher({ search: () => new Response(exact + " ".repeat(BODY_MAX - exact.length), { status: 200 }) }), at(0));
  assert.equal(fit.ok, false);
  assert.match(fit.detail, /stored result 9999 s old/);
});

test("search check: each of 502, 521, 522, 523, 524 and 530 says the cluster is unreachable", async () => {
  for (const st of [502, 521, 522, 523, 524, 530]) {
    const r = await checkPart("search", env, fetcher({ search: () => new Response("x", { status: st }) }), at(0));
    assert.equal(r.detail, `the cluster is unreachable (it answered ${st})`);
  }
});

test("timeout: TIMEOUT_MS is 30000; a check with no ms of its own gives up at 30 seconds, and the fetch is aborted", async () => {
  assert.equal(TIMEOUT_MS, 30000);
  mock.timers.enable({ apis: ["setTimeout"] });
  try {
    let signal;
    const hang = async (req) => { signal = req.signal; return new Promise(() => {}); };
    const p = checkPart("search", env, hang, at(0));
    await Promise.resolve();
    assert.equal(signal.aborted, false);
    mock.timers.tick(29999);
    assert.equal(signal.aborted, false);
    mock.timers.tick(1);
    const r = await p;
    assert.deepEqual([r.ok, r.detail], [false, "no answer within 30 seconds"]);
    assert.equal(signal.aborted, true);
  } finally {
    mock.timers.reset();
  }
});

test("timeout: the scan check's and the daily search's fetch is aborted too, with the same words", async () => {
  for (const [name, run, words] of [
    ["scans", (f) => checkPart("scans", env, f, at(0), 50), "no answer within 0 seconds"],
    ["daily", (f) => dailySearch({ ...env, HEALTH_DAILY_SEARCH_QUERY: "q" }, f, 50), "no answer within 0 seconds"],
  ]) {
    let signal;
    const r = await run(async (req) => { signal = req.signal; return new Promise(() => {}); });
    assert.deepEqual([r.ok, r.detail], [false, words], name);
    assert.equal(signal.aborted, true, name);
  }
});
