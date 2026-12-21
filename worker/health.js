// The site check, run by this Worker on a schedule (Chris, 2026-12-20: "No outside monitoring service. The check
// runs in the existing Worker on a schedule."; ruling 68c22b1884cab0e8).
//
// Every 5 minutes (wrangler.jsonc "triggers"), one round checks two parts:
//   search  GET <SITE_ORIGIN><HEALTH_SEARCH_PATH>: the search health check (#8, /api/health/search, once 0.3.5
//           is live; until then /api/books, which proves less: see wrangler.jsonc). A failure is said by #8's
//           fixed stage word or by the status, never with text from the reply (STAGE_WORDS, searchFailure).
//   scans   GET <SITE_ORIGIN><HEALTH_SCAN_PATH>?site_check=<time>, first 16 bytes: one fixed page scan, to prove
//           /scans and MinIO. The query makes every round miss Cloudflare's cache (scans are cached for 4 hours),
//           so a cached copy cannot pass for a working MinIO.
// The requests go to this Worker's own request handler with the public address, so they take the same path a
// visitor's request takes from the Worker onward: the Worker's routing, then the forward to the tunnel. They do
// not go out to the internet and back, so they do not prove DNS or Cloudflare's front door (see the PR).
//
// State is kept in D1 (FEEDBACK_DB, tables from migrations/0006). Slack hears only of a change:
//   down       after DOWN_AFTER failed rounds in a row, saying which part, since when, and the last error;
//   reminder   each hour while a part stays down;
//   recovered  on the first good round after a down notice, with how long it was down; when that leaves every
//              part working, one more line reminds Chris to send the "it is back" email by hand from Kit, with
//              the number of people on the back_online list (BACK_ONLINE below);
//   daily      one line at 8 am Central (the 8 o'clock round), all well or not, with the last 24 hours' counts.
// A notice counts as told only when Slack answers 2xx; otherwise the next round tries again. Without the
// webhook (SLACK_DIAGNOSTICS_WEBHOOK_URL, a secret Chris sets) checks still run and are stored, and nothing is
// told until it is set.
//
// Settings (wrangler.jsonc "vars"):
//   SITE_ORIGIN           the public address, e.g. https://goatyardarchive.org
//   HEALTH_SEARCH_PATH    path of the search health check
//   HEALTH_SEARCH_EXPECT  text the check's body must contain on success; empty means status 200 is enough
//   HEALTH_SCAN_PATH      path of the one fixed scan
// Read only for the "it is back" reminder, and set with the sign-up (#13), not here:
//   KIT_API_KEY (secret), KIT_FORM_BACK_ONLINE (var). Without them the reminder says the number is unknown.

export const PARTS = ["search", "scans"];
export const NAMES = { search: "Search", scans: "Page scans" };
export const DOWN_AFTER = 2;
export const REMIND_MS = 60 * 60 * 1000;
export const TIMEOUT_MS = 30000;   // #8 bounds itself at 20 s; Lane A1 asked for a 30 s limit on the fetch
export const KEEP_ROUNDS_MS = 8 * 24 * 60 * 60 * 1000;
export const DAILY_HOUR = 8;
const ZONE = "America/Chicago";
const BODY_MAX = 4096;

// ---- Words ----

const WHEN = new Intl.DateTimeFormat("en-US", {
  timeZone: ZONE, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  timeZoneName: "short",
});
export function when(iso) {
  // Newer ICU puts a narrow no-break space before AM/PM; Slack and tests get a plain one.
  return WHEN.format(new Date(iso)).replace(/[\u202f\u00a0]/g, " ");
}

export function duration(ms) {
  const min = Math.max(0, Math.round(ms / 60000));
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

// The Central date and hour of a moment, from the time zone database (so CST and CDT both come out right).
const PARTS_FMT = new Intl.DateTimeFormat("en-US", {
  timeZone: ZONE, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23",
});
export function central(iso) {
  const p = Object.fromEntries(PARTS_FMT.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, hour: Number(p.hour) };
}

// ---- One check ----

function timeout(ms) {
  let t;
  const p = new Promise((_, reject) => { t = setTimeout(() => reject(new Error("timeout")), ms); });
  return { p, clear: () => clearTimeout(t) };
}

async function firstBytes(res, n) {
  if (!res.body) return new Uint8Array(0);
  const reader = res.body.getReader();
  const chunks = [];
  let got = 0;
  try {
    while (got < n) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      got += value.length;
    }
  } finally {
    reader.cancel().catch(() => {});
  }
  const out = new Uint8Array(Math.min(got, n));
  let at = 0;
  for (const c of chunks) {
    const take = c.subarray(0, Math.min(c.length, out.length - at));
    out.set(take, at);
    at += take.length;
    if (at >= out.length) break;
  }
  return out;
}

// What a failed search check says (Lane A1, 2026-12-20, on #8). #8's failure body names the failed stage by one
// fixed word; only words in this table are ever repeated, so no text from a reply reaches Slack.
export const STAGE_WORDS = {
  embedding: "the embedding step failed (LiteLLM or the embedding servers)",
  vector_search: "the database search failed (Weaviate)",
  empty: "the search found nothing",
  timeout: "the search took longer than its 20-second limit",
  not_initialized: "the API has no search engine loaded",
};
// Cloudflare's and the tunnel's own error pages: the request never reached the API.
const UNREACHABLE = new Set([502, 521, 522, 523, 524, 530]);

export function searchFailure(status, body) {
  let j = null;
  try { j = JSON.parse(body); } catch { j = null; }
  if (j && typeof j === "object" && Object.prototype.hasOwnProperty.call(STAGE_WORDS, j.stage))
    return `${STAGE_WORDS[j.stage]} (it answered ${status})`;
  if (status === 404 && j && j.detail === "Not Found") return "the check is not deployed on the API (it answered 404)";
  if (UNREACHABLE.has(status)) return `the cluster is unreachable (it answered ${status})`;
  return `it answered ${status} instead of 200`;
}

const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const JPEG = [0xff, 0xd8, 0xff];
const starts = (b, sig) => sig.every((x, i) => b[i] === x);

// fetcher(request) answers as the Worker does; it is the Worker's own fetch handler in production.
export async function checkPart(part, env, fetcher, nowIso, ms = TIMEOUT_MS) {
  const origin = env.SITE_ORIGIN;
  const path = part === "search" ? env.HEALTH_SEARCH_PATH : env.HEALTH_SCAN_PATH;
  if (!origin || !path) return { ok: false, detail: "the check is not configured" };
  const url = new URL(path, origin);
  const headers = { "User-Agent": "goat-yard-archive site check" };
  if (part === "scans") {
    url.searchParams.set("site_check", nowIso);
    headers.Range = "bytes=0-15";
  }
  const t = timeout(ms);
  const start = Date.now();
  try {
    const res = await Promise.race([fetcher(new Request(url, { headers })), t.p]);
    if (part === "search") {
      const body = new TextDecoder().decode(await Promise.race([firstBytes(res, BODY_MAX), t.p]));
      if (res.status !== 200) return { ok: false, detail: searchFailure(res.status, body) };
      const expect = env.HEALTH_SEARCH_EXPECT || "";
      if (expect && !body.includes(expect)) return { ok: false, detail: "it answered 200 but without the expected text" };
    } else {
      if (res.status !== 200 && res.status !== 206) return { ok: false, detail: `it answered ${res.status} instead of the picture` };
      const b = await Promise.race([firstBytes(res, 16), t.p]);
      if (!(starts(b, PNG) || starts(b, JPEG))) return { ok: false, detail: "it answered, but not with a picture" };
    }
    return { ok: true, detail: null, ms: Date.now() - start };
  } catch (e) {
    if (e && e.message === "timeout") return { ok: false, detail: `no answer within ${Math.round(ms / 1000)} seconds` };
    return { ok: false, detail: "the request could not be made (no connection)" };
  } finally {
    t.clear();
  }
}

// ---- State ----

export function fresh() {
  return { status: "up", fail_streak: 0, failing_since: null, last_detail: null, told: "up", told_at: null, told_since: null };
}

// The next state of one part after one round. Pure.
export function step(prev, result, nowIso) {
  const s = { ...fresh(), ...prev };
  if (result.ok) return { ...s, status: "up", fail_streak: 0, failing_since: null, last_detail: null };
  const streak = s.fail_streak + 1;
  return {
    ...s,
    fail_streak: streak,
    failing_since: s.fail_streak > 0 && s.failing_since ? s.failing_since : nowIso,
    last_detail: result.detail,
    status: streak >= DOWN_AFTER ? "down" : s.status,
  };
}

// What Slack should hear about one part now, or null. Pure.
export function notice(s, nowIso) {
  if (s.status === "down" && s.told !== "down") return "down";
  if (s.status === "up" && s.told === "down") return "recovered";
  if (s.status === "down" && s.told === "down" && Date.parse(nowIso) - Date.parse(s.told_at) >= REMIND_MS) return "reminder";
  return null;
}

// The state after Slack has been told. Pure.
export function told(s, kind, nowIso) {
  if (kind === "down") return { ...s, told: "down", told_at: nowIso, told_since: s.failing_since };
  if (kind === "reminder") return { ...s, told_at: nowIso };
  if (kind === "recovered") return { ...s, told: "up", told_at: nowIso, told_since: null };
  return s;
}

export function line(part, kind, s, nowIso) {
  const name = NAMES[part];
  if (kind === "down")
    return `DOWN: ${name} is not working, since ${when(s.failing_since)} (${s.fail_streak} checks in a row failed). ` +
      `Last check: ${s.last_detail}.`;
  if (kind === "reminder")
    return `STILL DOWN: ${name} has not worked since ${when(s.told_since)}, for ${duration(Date.parse(nowIso) - Date.parse(s.told_since))}. ` +
      `Last check: ${s.last_detail}.`;
  if (kind === "recovered")
    return `RECOVERED: ${name} works again, as of ${when(nowIso)}. It was down from ${when(s.told_since)}, ` +
      `for ${duration(Date.parse(nowIso) - Date.parse(s.told_since))}.`;
  return "";
}

export function dailyLine(states, counts) {
  const down = PARTS.filter((p) => states[p].status === "down");
  const head = down.length === 0
    ? "Daily site check: all well."
    : "Daily site check: NOT all well. " + down.map((p) => `${NAMES[p]} down since ${when(states[p].failing_since)}.`).join(" ");
  const tally = PARTS.map((p) => `${NAMES[p]}: ${counts[p].checks} checks, ${counts[p].failed} failed`).join("; ");
  return `${head} Last 24 hours: ${tally}.`;
}

// ---- Store (D1) ----

const COLS = ["status", "fail_streak", "failing_since", "last_detail", "told", "told_at", "told_since"];

async function loadStates(db) {
  const { results } = await db.prepare("SELECT part, " + COLS.join(", ") + " FROM health_state").all();
  const out = Object.fromEntries(PARTS.map((p) => [p, fresh()]));
  for (const r of results || []) if (PARTS.includes(r.part)) out[r.part] = Object.fromEntries(COLS.map((c) => [c, r[c]]));
  return out;
}

function saveState(db, part, s) {
  return db.prepare(
    "INSERT OR REPLACE INTO health_state (part, " + COLS.join(", ") + ") VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)"
  ).bind(part, ...COLS.map((c) => s[c]));
}

async function getMeta(db, k) {
  const r = await db.prepare("SELECT v FROM health_meta WHERE k = ?1").bind(k).first();
  return r ? r.v : null;
}

async function counts24(db, nowIso) {
  const since = new Date(Date.parse(nowIso) - 24 * 60 * 60 * 1000).toISOString();
  const { results } = await db.prepare(
    "SELECT part, COUNT(*) AS checks, SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS failed " +
    "FROM health_rounds WHERE at > ?1 GROUP BY part"
  ).bind(since).all();
  const out = Object.fromEntries(PARTS.map((p) => [p, { checks: 0, failed: 0 }]));
  for (const r of results || []) if (PARTS.includes(r.part)) out[r.part] = { checks: r.checks, failed: r.failed || 0 };
  return out;
}

async function postSlack(env, text) {
  if (!env.SLACK_DIAGNOSTICS_WEBHOOK_URL) return false;
  try {
    const r = await fetch(env.SLACK_DIAGNOSTICS_WEBHOOK_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    return r.ok;
  } catch {
    return false;
  }
}

// ---- The "it is back" reminder ----
// Chris, 2026-12-20 (ruling df7a8183ecdda1dd): 'The "it is back" email is sent by me, by hand, from Kit. Nothing
// sends it automatically. The monitor's "recovered" line in Slack reminds me and gives the number of people on
// the back_online list.'  Nothing here writes to Kit: one GET, made only when that reminder is due.
// The number is Kit's count of confirmed (status active) subscribers of the back_online form. The settings are
// the sign-up's own (#13): KIT_API_KEY (secret) and KIT_FORM_BACK_ONLINE (var). Kit puts the count in the reply
// when include_total_count=true; where in the reply its documentation does not show, so both places are read,
// and a reply with no count but every subscriber on its one page is counted by length.
export const KIT_BASE = "https://api.kit.com";
const KIT_TIMEOUT_MS = 8000;
const FORM_ID = /^\d{1,15}$/;
const COUNT = (x) => (Number.isInteger(x) && x >= 0 ? x : null);

export async function backOnlineCount(env) {
  const form = env.KIT_FORM_BACK_ONLINE;
  if (!env.KIT_API_KEY || typeof form !== "string" || !FORM_ID.test(form)) return { why: "sign-up is not set up" };
  let res;
  try {
    res = await fetch(`${KIT_BASE}/v4/forms/${form}/subscribers?status=active&include_total_count=true&per_page=1000&slim=true`, {
      method: "GET",
      headers: { Accept: "application/json", "X-Kit-Api-Key": env.KIT_API_KEY },
      signal: AbortSignal.timeout(KIT_TIMEOUT_MS),
    });
  } catch {
    return { why: "Kit could not be reached" };
  }
  if (res.status !== 200) return { why: `Kit answered ${res.status}` };
  let j = null;
  try { j = await res.json(); } catch { j = null; }
  const pg = j && typeof j === "object" && j.pagination && typeof j.pagination === "object" ? j.pagination : {};
  const n = COUNT(pg.total_count) ?? COUNT(j && j.total_count);
  if (n !== null) return { n };
  if (j && Array.isArray(j.subscribers) && pg.has_next_page === false) return { n: j.subscribers.length };
  return { why: "Kit gave no count" };
}

export function backLine(c) {
  if ("n" in c)
    return `Send the "it is back" email from Kit by hand: ${c.n} ${c.n === 1 ? "person is" : "people are"} on the back_online list.`;
  return `Send the "it is back" email from Kit by hand. The number on the back_online list could not be read (${c.why}).`;
}

// ---- One round ----

export async function runRound(env, fetcher, nowIso = new Date().toISOString()) {
  const db = env.FEEDBACK_DB;
  if (!db) throw new Error("site check: no FEEDBACK_DB binding");
  const results = Object.fromEntries(await Promise.all(PARTS.map(async (p) => [p, await checkPart(p, env, fetcher, nowIso)])));
  const before = await loadStates(db);
  let states = Object.fromEntries(PARTS.map((p) => [p, step(before[p], results[p], nowIso)]));

  const due = PARTS.map((p) => [p, notice(states[p], nowIso)]).filter(([, k]) => k);
  let sent = false;
  if (due.length) {
    let text = due.map(([p, k]) => line(p, k, states[p], nowIso)).join("\n");
    if (due.some(([, k]) => k === "recovered") && PARTS.every((p) => states[p].status === "up"))
      text += "\n" + backLine(await backOnlineCount(env));
    sent = await postSlack(env, text);
    if (sent) for (const [p, k] of due) states[p] = told(states[p], k, nowIso);
  }

  const writes = PARTS.map((p) => saveState(db, p, states[p]));
  for (const p of PARTS)
    writes.push(db.prepare("INSERT INTO health_rounds (at, part, ok, detail) VALUES (?1, ?2, ?3, ?4)")
      .bind(nowIso, p, results[p].ok ? 1 : 0, results[p].detail));
  writes.push(db.prepare("DELETE FROM health_rounds WHERE at < ?1")
    .bind(new Date(Date.parse(nowIso) - KEEP_ROUNDS_MS).toISOString()));
  await db.batch(writes);

  let daily = false;
  const c = central(nowIso);
  if (c.hour === DAILY_HOUR && (await getMeta(db, "daily_sent")) !== c.date) {
    daily = await postSlack(env, dailyLine(states, await counts24(db, nowIso)));
    if (daily) await db.prepare("INSERT OR REPLACE INTO health_meta (k, v) VALUES ('daily_sent', ?1)").bind(c.date).run();
  }
  return { results, states, told: sent ? due : [], daily };
}
