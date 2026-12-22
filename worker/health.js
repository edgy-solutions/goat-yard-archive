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
//   recovered  on the UP_AFTER-th good round in a row after a down notice (never while WINDOW_DOWN of the last
//              WINDOW rounds failed), with how long it was down; when that leaves every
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
//   HEALTH_DAILY_SEARCH_QUERY  the fixed question of the daily real search (below); empty means no daily search
// Read only for the "it is back" reminder, and set with the sign-up (#13), not here:
//   KIT_API_KEY (secret), KIT_FORM_BACK_ONLINE and KIT_TAG_BACK_ONLINE_TOLD (vars). Without them the reminder
//   says the number is unknown.
//
// The daily real search (Chris, ruling 5009ec68b3f5cd8a: "Build the daily real search: once a day at a
// fixed hour, through the site check, spending the signed-in key, one hosted call. Its failure is reported in
// #gya-diagnostics like any other."; which key it spends is settled by ruling e1c14f877cd83a97, below).
// Once a day, in the 7:55 am Central round, one POST /api/search with the fixed question, through the same
// fetch handler as the other checks, so its result is in the 8 am line. The day is claimed
// in D1 before the call, by a write that only one round can win, so a day has at most one call and a failed call
// is never retried. If the 7:55 round does not run, the next round before 9 am makes the day's call;
// after 9 am a day without a call stays without one, and the 8 am line says so. A failure is told at once (one
// call a day, so there is no second round to wait for); while it keeps failing each day's failure is told; the
// first good day after a failure is told as recovered. A Slack post that fails is tried again next round.
// It is an ordinary anonymous search (Chris, ruling e1c14f877cd83a97, item 1: "It runs as an ordinary
// anonymous search, once a day, using one of the ten daily anonymous searches. No new secret and no new
// route."): it carries no sign-in, so the backend spends the key it gives any visitor who is not signed in.
//
// The signed-in key's use (Chris, ruling e1c14f877cd83a97, item 2: "the monitor reports the signed-in key's
// usage and warns at 80 percent, built into #19's switch to the search health check"). The search health check
// (#8, from 0.3.5) carries openrouter.keys.signed_in: { state, used_pct, warn }, read from OpenRouter by the API
// (Lane A1). Each round that the check's reply carries it, it is stored. Slack hears when the key reaches
// KEY_WARN_PCT (or the check flags it), when OpenRouter refuses the key, and when either clears; the 8 am line
// gives its use. Until the switch the check in use (/api/books) carries no such reading, and this says nothing.
// After the switch, if the readings stop, the 8 am line says since when. Only the fixed fields above are read;
// no text from the reply reaches Slack. The search health check's own result must also be fresh: a reply whose
// age_s is AGE_MAX_S or more fails the check (Lane A1: the API serves a stored result for up to 240 s).

export const PARTS = ["search", "scans"];
export const NAMES = { search: "Search", scans: "Page scans" };
export const DOWN_AFTER = 2;
export const WINDOW = 12;        // rounds kept per part: one hour at */5
export const WINDOW_DOWN = 4;    // a part is down when this many of the last WINDOW rounds failed, even if never in a row
export const UP_AFTER = 2;       // good rounds in a row before a down part is up again
export const REMIND_MS = 60 * 60 * 1000;
export const TIMEOUT_MS = 30000;   // #8 bounds itself at 20 s; Lane A1 asked for a 30 s limit on the fetch
export const KEEP_ROUNDS_MS = 8 * 24 * 60 * 60 * 1000;
export const DAILY_HOUR = 8;
const ZONE = "America/Chicago";
export const BODY_MAX = 65536;
export const CUT_NOTE = `reply longer than ${BODY_MAX} bytes; not read`;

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
  timeZone: ZONE, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
export function central(iso) {
  const p = Object.fromEntries(PARTS_FMT.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, hour: Number(p.hour), minute: Number(p.minute) };
}

// ---- One check ----

// signal: aborted when the time is up, so the fetch it is given to is cancelled, not left running.
function timeout(ms) {
  let t;
  const ctl = new AbortController();
  const p = new Promise((_, reject) => {
    t = setTimeout(() => { reject(new Error("timeout")); ctl.abort(); }, ms);
  });
  return { p, clear: () => clearTimeout(t), signal: ctl.signal };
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

const parse = (body) => { try { return JSON.parse(body); } catch { return null; } };
const isObj = (x) => x !== null && typeof x === "object" && !Array.isArray(x);

// The search health check serves a stored result for up to 240 s (Lane A1); a result this old or older means
// the API is not running new checks, so the check fails. A reply without a top-level numeric age_s (the interim
// /api/books) is not judged by age.
export const AGE_MAX_S = 300;
export function resultAge(body) {
  const j = parse(body);
  return isObj(j) && typeof j.age_s === "number" && Number.isFinite(j.age_s) ? j.age_s : null;
}

// ---- The signed-in key's use (ruling e1c14f877cd83a97, item 2) ----

export const KEY_WARN_PCT = 80;
// The fixed states the API gives a key (Lane A1, #8). Any other value is not read.
const KEY_STATES = new Set(["ok", "no_limit", "not_configured", "refused", "unreachable", "bad_reply"]);
const KEY_STATE_WORDS = {
  not_configured: "not set on the API",
  unreachable: "its use could not be read (OpenRouter did not answer the API)",
  bad_reply: "its use could not be read (OpenRouter's reply to the API was not understood)",
};

// openrouter.keys.signed_in from the check's reply, or null when the reply has none in the fixed shape.
export function readKey(body) {
  const j = parse(body);
  const k = isObj(j) && isObj(j.openrouter) && isObj(j.openrouter.keys) ? j.openrouter.keys.signed_in : null;
  if (!isObj(k) || !KEY_STATES.has(k.state)) return null;
  const pct = typeof k.used_pct === "number" && Number.isFinite(k.used_pct) && k.used_pct >= 0 ? k.used_pct : null;
  return { state: k.state, used_pct: pct, warn: k.warn === true };
}

// What Slack is told about: "refused", "warn" (at KEY_WARN_PCT or more, or flagged by the API), "ok", or
// "unknown" (its use could not be read; said in the 8 am line only). Pure.
export function keyLevel(r) {
  if (r.state === "refused") return "refused";
  if (r.warn || (r.used_pct !== null && r.used_pct >= KEY_WARN_PCT)) return "warn";
  if (r.state === "ok" || r.state === "no_limit") return "ok";
  return "unknown";
}

const pctText = (p) => `${Math.floor(p)}%`;   // floor: 79.9 shows as 79%, never as a false 80%

// The stored record after one round's reading (or none). Pure. told: the level Slack last heard of.
export function keyRecord(prev, reading, nowIso) {
  const told = prev && prev.told ? prev.told : "ok";
  if (!reading) return prev ? { ...prev, told } : null;
  return { ...reading, level: keyLevel(reading), at: nowIso, told, told_at: prev ? prev.told_at || null : null };
}

// What Slack should hear now, or null. A level of "unknown" changes nothing that was told. Pure.
export function keyNotice(rec) {
  if (!rec || rec.level === "unknown" || rec.level === rec.told) return null;
  if (rec.level === "ok" && rec.told === "ok") return null;
  return rec.level === "ok" ? "cleared" : rec.level;
}

export function keyLine(kind, rec, nowIso) {
  const used = rec.used_pct !== null ? `${pctText(rec.used_pct)} of its limit used` : "no figure given";
  if (kind === "warn")
    return `KEY WARNING: the signed-in OpenRouter key is at ${used}, as of ${when(nowIso)} ` +
      `(the warning is at ${KEY_WARN_PCT}%).`;
  if (kind === "refused")
    return `KEY REFUSED: OpenRouter refuses the signed-in key, as of ${when(nowIso)}. Searches that spend it cannot be answered.`;
  if (kind === "cleared")
    return `KEY CLEARED: the signed-in key is ${rec.told === "refused" ? "accepted again" : "under the warning again"}, ` +
      `at ${used}, as of ${when(nowIso)}.`;
  return "";
}

// The key's part of the 8 am line: { ok, text }, or undefined when no reading has ever been stored (the check in
// use does not carry one). Pure.
export function keyDaily(rec, nowIso) {
  if (!rec || !rec.at) return undefined;
  if (Date.parse(nowIso) - Date.parse(rec.at) > 24 * 60 * 60 * 1000)
    return { ok: false, text: `Signed-in key: no reading since ${when(rec.at)}.` };
  if (rec.level === "refused") return { ok: false, text: "Signed-in key: REFUSED by OpenRouter." };
  if (rec.level === "warn")
    return { ok: false, text: `Signed-in key: ${rec.used_pct !== null ? pctText(rec.used_pct) + " of its limit used" : "flagged by the API, no figure given"}, at or over the ${KEY_WARN_PCT}% warning.` };
  if (rec.level === "unknown") return { ok: false, text: `Signed-in key: ${KEY_STATE_WORDS[rec.state]}.` };
  if (rec.state === "no_limit") return { ok: true, text: "Signed-in key: no limit is set on it, so there is nothing to warn against." };
  if (rec.used_pct === null) return { ok: true, text: "Signed-in key: working; the API gave no figure for its use." };
  return { ok: true, text: `Signed-in key: ${pctText(rec.used_pct)} of its limit used.` };
}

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
    const res = await Promise.race([fetcher(new Request(url, { headers, signal: t.signal })), t.p]);
    if (part === "search") {
      // One byte more than BODY_MAX is asked for, to tell a reply that was cut from one that just fits.
      const raw = await Promise.race([firstBytes(res, BODY_MAX + 1), t.p]);
      const cut = raw.length > BODY_MAX;
      const body = new TextDecoder().decode(cut ? raw.subarray(0, BODY_MAX) : raw);
      // A cut reply has no reading of the key or the age: those are absent, not zero or missing-as-fine.
      const key = cut ? null : readKey(body);
      const note = cut ? "; " + CUT_NOTE : "";
      if (res.status !== 200) return { ok: false, detail: searchFailure(res.status, body) + note, key };
      const expect = env.HEALTH_SEARCH_EXPECT || "";
      if (expect && !body.includes(expect)) return { ok: false, detail: "it answered 200 but without the expected text" + note, key };
      const age = cut ? null : resultAge(body);
      if (age !== null && age >= AGE_MAX_S)
        return { ok: false, detail: `it answered with a stored result ${Math.floor(age)} s old (the limit is ${AGE_MAX_S} s)`, key };
      return { ok: true, detail: cut ? CUT_NOTE : null, ms: Date.now() - start, key };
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
  return {
    status: "up", fail_streak: 0, ok_streak: 0, recent: "", failing_since: null, last_detail: null,
    told: "up", told_at: null, told_since: null,
  };
}

// The next state of one part after one round. Pure.
// recent: the last WINDOW rounds, "1" good and "0" failed, newest last. A part goes down after DOWN_AFTER failed
// rounds in a row, or when WINDOW_DOWN of the last WINDOW failed (so fail, ok, fail, ok... is caught); a down part
// is up again only after UP_AFTER good rounds in a row with fewer than WINDOW_DOWN failures in the window (so
// fail, fail, ok repeated cannot post a down line and a recovered line every few rounds).
export function step(prev, result, nowIso) {
  const s = { ...fresh(), ...prev };
  const recent = ((typeof s.recent === "string" ? s.recent : "") + (result.ok ? "1" : "0")).slice(-WINDOW);
  const windowFails = recent.split("0").length - 1;
  const failStreak = result.ok ? 0 : (Number(s.fail_streak) || 0) + 1;
  const okStreak = result.ok ? (Number(s.ok_streak) || 0) + 1 : 0;
  let status = s.status;
  if (status === "down") {
    if (okStreak >= UP_AFTER && windowFails < WINDOW_DOWN) status = "up";
  } else if (failStreak >= DOWN_AFTER || windowFails >= WINDOW_DOWN) {
    status = "down";
  }
  const out = { ...s, status, fail_streak: failStreak, ok_streak: okStreak, recent };
  if (!result.ok) {
    // The time the current trouble began: set at the first failed round, kept while the part is down, cleared when it is up.
    out.failing_since = s.failing_since || nowIso;
    out.last_detail = result.detail;
  } else if (status === "up") {
    out.failing_since = null;
    out.last_detail = null;
  }
  return out;
}

// What Slack should hear about one part now, or null. Pure.
export function notice(s, nowIso) {
  // A down line is owed for each outage, so compare the outage's start with the one Slack was told about: if a
  // "recovered" line was refused by Slack, told stays "down", and the next outage would otherwise post nothing.
  if (s.status === "down" && (s.told !== "down" || s.told_since !== s.failing_since)) return "down";
  if (s.status === "up" && s.told === "down") return "recovered";
  // No "still down" while the latest round was good: the part is on its way back (waiting for UP_AFTER good rounds
  // and a clear window), and the reminder would say it is not working when the last check passed.
  if (s.status === "down" && s.told === "down" && !(Number(s.ok_streak) > 0) &&
      Date.parse(nowIso) - Date.parse(s.told_at) >= REMIND_MS) return "reminder";
  return null;
}

// The state after Slack has been told. Pure.
export function told(s, kind, nowIso) {
  if (kind === "down") return { ...s, told: "down", told_at: nowIso, told_since: s.failing_since };
  if (kind === "reminder") return { ...s, told_at: nowIso };
  if (kind === "recovered") return { ...s, told: "up", told_at: nowIso, told_since: null };
  return s;
}

// "2 checks in a row failed", or, when it went down through the window rule, how many of the recent checks failed.
function downCount(s) {
  if (s.fail_streak >= DOWN_AFTER) return `${s.fail_streak} checks in a row failed`;
  const recent = typeof s.recent === "string" ? s.recent : "";
  return `${recent.split("0").length - 1} of the last ${recent.length} checks failed`;
}

export function line(part, kind, s, nowIso) {
  const name = NAMES[part];
  if (kind === "down")
    return `DOWN: ${name} is not working, since ${when(s.failing_since)} (${downCount(s)}). ` +
      `Last check: ${s.last_detail}.`;
  if (kind === "reminder")
    return `STILL DOWN: ${name} has not worked since ${when(s.told_since)}, for ${duration(Date.parse(nowIso) - Date.parse(s.told_since))}. ` +
      `Last check: ${s.last_detail}.`;
  if (kind === "recovered")
    return `RECOVERED: ${name} works again, as of ${when(nowIso)}. It was down from ${when(s.told_since)}, ` +
      `for ${duration(Date.parse(nowIso) - Date.parse(s.told_since))}.`;
  return "";
}

// search: the daily search's part, { text, ok }, or absent when there is no daily search.
// key: the signed-in key's part, { text, ok }, or absent when no reading has been stored (keyDaily).
export function dailyLine(states, counts, search, key) {
  const down = PARTS.filter((p) => states[p].status === "down");
  const head = down.length === 0 && (!search || search.ok) && (!key || key.ok)
    ? "Daily site check: all well."
    : ["Daily site check: NOT all well.", ...down.map((p) => `${NAMES[p]} down since ${when(states[p].failing_since)}.`)].join(" ");
  const tally = PARTS.map((p) => `${NAMES[p]}: ${counts[p].checks} checks, ${counts[p].failed} failed`).join("; ");
  return `${head} Last 24 hours: ${tally}.` + (search ? ` ${search.text}` : "") + (key ? ` ${key.text}` : "");
}

// ---- Store (D1) ----

const COLS = ["status", "fail_streak", "ok_streak", "recent", "failing_since", "last_detail", "told", "told_at", "told_since"];

async function loadStates(db) {
  const { results } = await db.prepare("SELECT part, " + COLS.join(", ") + " FROM health_state").all();
  const out = Object.fromEntries(PARTS.map((p) => [p, fresh()]));
  // fresh() under each row: a column that is null or missing (a row written before migration 0007) gets its default.
  for (const r of results || [])
    if (PARTS.includes(r.part)) out[r.part] = { ...fresh(), ...Object.fromEntries(COLS.filter((c) => r[c] != null).map((c) => [c, r[c]])) };
  return out;
}

function saveState(db, part, s) {
  return db.prepare(
    "INSERT OR REPLACE INTO health_state (part, " + COLS.join(", ") + ") VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10)"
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

export async function postSlack(env, text) {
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
// the back_online list.'  Nothing here writes to Kit: two GETs, made only when that reminder is due.
// After he sends that email, the people who got it come off the list (ruling 5009ec68b3f5cd8a); Kit cannot take
// anyone off a form, so they are tagged back_online_told instead, and the list is "on the form, not tagged told"
// (#13 removes the tag when someone signs up again).  So the number is Kit's count of confirmed (status active)
// subscribers of the back_online form, less its count of confirmed subscribers with the told tag.  That
// subtraction is right only while everyone tagged told is on the form, which Chris's steps keep (he tags from the
// form's own list); a tag count above the form count is said as a disagreement, never as a number.
// The settings are the sign-up's own (#13): KIT_API_KEY (secret), KIT_FORM_BACK_ONLINE and
// KIT_TAG_BACK_ONLINE_TOLD (vars).  Kit puts the count in the reply when include_total_count=true; where in the
// reply its documentation does not show, so both places are read, and a reply with no count but every
// subscriber on its one page is counted by length.
export const KIT_BASE = "https://api.kit.com";
const KIT_TIMEOUT_MS = 8000;
const FORM_ID = /^\d{1,15}$/;
const COUNT = (x) => (Number.isInteger(x) && x >= 0 ? x : null);

export async function backOnlineCount(env) {
  const form = env.KIT_FORM_BACK_ONLINE;
  const told = env.KIT_TAG_BACK_ONLINE_TOLD;
  if (!env.KIT_API_KEY || typeof form !== "string" || !FORM_ID.test(form) || typeof told !== "string" || !FORM_ID.test(told))
    return { why: "sign-up is not set up" };
  const onForm = await activeCount(env, `/v4/forms/${form}/subscribers`);
  if (!("n" in onForm)) return onForm;
  const tagged = await activeCount(env, `/v4/tags/${told}/subscribers`);
  if (!("n" in tagged)) return tagged;
  if (tagged.n > onForm.n) return { why: `Kit's counts do not agree: ${tagged.n} told, ${onForm.n} on the form` };
  return { n: onForm.n - tagged.n };
}

async function activeCount(env, path) {
  let res;
  try {
    res = await fetch(`${KIT_BASE}${path}?status=active&include_total_count=true&per_page=1000&slim=true`, {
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

// ---- The daily real search ----

export const DAILY_SEARCH_AT = 7 * 60 + 55;     // minutes after midnight, Central: the 7:55 am round
export const DAILY_SEARCH_UNTIL_HOUR = 9;        // a missed 7:55 round is made up only before 9 am
export const SEARCH_TIMEOUT_MS = 120000;
export const SEARCH_PATH = "/api/search";
const ANSWER_MAX = 1 << 20;

// What a daily search's reply means, in fixed words; null when it is an answer. The reply's own text never
// reaches Slack. The backend does not put why an answer could not be written in the reply (it goes to the
// operator channels), so answer_unavailable is said as one fixed phrase.
export function answerFailure(status, body) {
  if (status === 429) return "it was refused as over the search limit (it answered 429)";
  if (UNREACHABLE.has(status)) return `the cluster is unreachable (it answered ${status})`;
  if (status !== 200) return `it answered ${status} instead of 200`;
  let j = null;
  try { j = JSON.parse(body); } catch { j = null; }
  if (!j || typeof j !== "object" || Array.isArray(j)) return "it answered 200, but not with a readable answer";
  if (j.answer_unavailable === true) return "it answered 200, but no answer could be written (answer_unavailable)";
  if (j.refused === true) return "it answered 200, but declined the question (refused)";
  if (typeof j.answer !== "string" || !j.answer.trim()) return "it answered 200 with an empty answer";
  return null;
}

export async function dailySearch(env, fetcher, ms = SEARCH_TIMEOUT_MS) {
  const url = new URL(SEARCH_PATH, env.SITE_ORIGIN);
  const req = new Request(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "User-Agent": "goat-yard-archive site check" },
    body: JSON.stringify({ query: env.HEALTH_DAILY_SEARCH_QUERY }),
  });
  const t = timeout(ms);
  const start = Date.now();
  try {
    const res = await Promise.race([fetcher(new Request(req, { signal: t.signal })), t.p]);
    const b = await Promise.race([firstBytes(res, ANSWER_MAX + 1), t.p]);
    if (b.length > ANSWER_MAX) return { ok: false, detail: "it answered, but the reply was over 1 MB" };
    const detail = answerFailure(res.status, new TextDecoder().decode(b));
    return detail ? { ok: false, detail } : { ok: true, detail: null, ms: Date.now() - start };
  } catch (e) {
    if (e && e.message === "timeout") return { ok: false, detail: `no answer within ${Math.round(ms / 1000)} seconds` };
    return { ok: false, detail: "the request could not be made (no connection)" };
  } finally {
    t.clear();
  }
}

export function searchEnabled(env) {
  return typeof env.HEALTH_DAILY_SEARCH_QUERY === "string" && env.HEALTH_DAILY_SEARCH_QUERY.trim() !== "" && !!env.SITE_ORIGIN;
}

export function searchDue(env, nowIso) {
  const c = central(nowIso);
  return searchEnabled(env) && c.hour * 60 + c.minute >= DAILY_SEARCH_AT && c.hour < DAILY_SEARCH_UNTIL_HOUR;
}

// The day's record after one search. Pure. down_since: the first failed search of the current run of failures.
export function searchRecord(prev, result, date, nowIso) {
  const was = prev && prev.down_since ? prev.down_since : null;
  return {
    date, at: nowIso, ok: result.ok, detail: result.detail, ms: result.ok ? result.ms : null,
    down_since: result.ok ? null : (was || nowIso),
    was_down_since: result.ok ? was : null,
    notice: result.ok ? (was ? "recovered" : null) : "failed",
    told: false,
  };
}

export function searchLine(r) {
  if (r.notice === "failed")
    return `SEARCH FAILED: the daily search gave no answer at ${when(r.at)}. Last check: ${r.detail}.` +
      (r.down_since !== r.at ? ` Every daily search since ${when(r.down_since)} has failed.` : "");
  if (r.notice === "recovered")
    return `RECOVERED: the daily search answered again at ${when(r.at)}, in ${Math.round(r.ms / 1000)} s. ` +
      `It had failed since ${when(r.was_down_since)}.`;
  return "";
}

// The daily search's part of the 8 am line: { text, ok }. Anything but an answer today is not all well.
export function searchDaily(claimedDate, r, date) {
  if (claimedDate !== date) return { ok: false, text: "Daily search: did not run today." };
  if (!r || r.date !== date) return { ok: false, text: "Daily search: no result today (the day was claimed, but no result was stored)." };
  if (r.ok) return { ok: true, text: `Daily search: answered in ${Math.round(r.ms / 1000)} s.` };
  return { ok: false, text: `Daily search: FAILED (${r.detail}).` };
}

async function getJson(db, k) {
  const v = await getMeta(db, k);
  if (v === null) return null;
  try { return JSON.parse(v); } catch { return null; }
}

function putMeta(db, k, v) {
  return db.prepare("INSERT OR REPLACE INTO health_meta (k, v) VALUES (?1, ?2)").bind(k, v).run();
}

// Claim the day before the call: the write succeeds for exactly one round per Central date. A reply without a
// count of changed rows is not a claim, so the search does not run (and the 8 am line says it did not run).
async function claimDay(db, date) {
  const r = await db.prepare(
    "INSERT INTO health_meta (k, v) VALUES ('daily_search_day', ?1) " +
    "ON CONFLICT(k) DO UPDATE SET v = excluded.v WHERE health_meta.v <> excluded.v"
  ).bind(date).run();
  return !!(r && r.meta && r.meta.changes === 1);
}

async function searchStep(env, fetcher, nowIso) {
  const db = env.FEEDBACK_DB;
  const c = central(nowIso);
  let rec = await getJson(db, "daily_search");
  let ran = false;
  if (searchDue(env, nowIso) && (await claimDay(db, c.date))) {
    const result = await dailySearch(env, fetcher);
    rec = searchRecord(rec, result, c.date, nowIso);
    ran = true;
    await db.batch([
      db.prepare("INSERT OR REPLACE INTO health_meta (k, v) VALUES ('daily_search', ?1)").bind(JSON.stringify(rec)),
      db.prepare("INSERT INTO health_rounds (at, part, ok, detail) VALUES (?1, 'daily_search', ?2, ?3)")
        .bind(nowIso, result.ok ? 1 : 0, result.detail),
    ]);
  }
  let told = null;
  if (rec && rec.notice && !rec.told && (await postSlack(env, searchLine(rec)))) {
    told = rec.notice;
    rec = { ...rec, told: true };
    await putMeta(db, "daily_search", JSON.stringify(rec));
  }
  return { ran, told, rec };
}

// ---- A round that could not run ----

const slackText = (x) => String(x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function monitorFailedLine(err) {
  const name = err && err.name ? err.name : "Error";
  const msg = String(err && err.message !== undefined ? err.message : err).replace(/\s+/g, " ").trim().slice(0, 120);
  return `MONITOR FAILED: the site check could not run (${slackText(name)}: ${slackText(msg)}). Search and page scans are not being checked.`;
}

// No stored state, because the store may be what failed: post only in the first 5 minutes of the hour (UTC),
// which is once an hour at */5. Pure.
export function monitorFailedDue(scheduledTime) {
  const t = Number(scheduledTime);
  const d = new Date(Number.isFinite(t) && t > 0 ? t : Date.now());
  return d.getUTCMinutes() < 5;
}

export async function reportMonitorFailure(env, err, scheduledTime) {
  if (monitorFailedDue(scheduledTime)) await postSlack(env, monitorFailedLine(err));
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

  const keyPrev = await getJson(db, "signed_in_key");
  let keyRec = keyRecord(keyPrev, results.search.key || null, nowIso);
  const keyDue = keyNotice(keyRec);
  let keyTold = null;
  if (keyDue && (await postSlack(env, keyLine(keyDue, keyRec, nowIso)))) {
    keyTold = keyDue;
    keyRec = { ...keyRec, told: keyRec.level, told_at: nowIso };
  }

  const writes = PARTS.map((p) => saveState(db, p, states[p]));
  if (keyRec && (results.search.key || keyTold))
    writes.push(db.prepare("INSERT OR REPLACE INTO health_meta (k, v) VALUES ('signed_in_key', ?1)").bind(JSON.stringify(keyRec)));
  for (const p of PARTS)
    writes.push(db.prepare("INSERT INTO health_rounds (at, part, ok, detail) VALUES (?1, ?2, ?3, ?4)")
      .bind(nowIso, p, results[p].ok ? 1 : 0, results[p].detail));
  writes.push(db.prepare("DELETE FROM health_rounds WHERE at < ?1")
    .bind(new Date(Date.parse(nowIso) - KEEP_ROUNDS_MS).toISOString()));
  await db.batch(writes);

  const search = await searchStep(env, fetcher, nowIso);

  let daily = false;
  const c = central(nowIso);
  if (c.hour === DAILY_HOUR && (await getMeta(db, "daily_sent")) !== c.date) {
    const sd = searchEnabled(env) ? searchDaily(await getMeta(db, "daily_search_day"), search.rec, c.date) : undefined;
    daily = await postSlack(env, dailyLine(states, await counts24(db, nowIso), sd, keyDaily(keyRec, nowIso)));
    if (daily) await putMeta(db, "daily_sent", c.date);
  }
  return { results, states, told: sent ? due : [], daily, search, key: { rec: keyRec, told: keyTold } };
}
