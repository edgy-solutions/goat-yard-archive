// POST /api/feedback, answered by the Worker itself so a report is taken even while the home cluster is down.
//
// Order of work: check the report, rate-limit it, store it, and only then answer 202 {"status":"received"}.
// The page shows "thank you" only on that answer (Chris, 2026-12-20: "success shows only when the server
// confirms it").  After the answer, best effort and never changing it:
//   - forward the report to one Slack channel through an incoming webhook, visitor text escaped;
//   - when the report carries a trace id, pass it to the backend's Langfuse score.
//
// Bindings and settings (none of them in this file):
//   FEEDBACK_DB                D1 database holding the `feedback` table (migrations/0001 to 0003)
//   FEEDBACK_LIMITER           Workers rate-limiting binding
//   SLACK_FEEDBACK_WEBHOOK_URL secret; if unset, reports are stored and the forward is recorded as skipped
//   TUNNEL_HOST                where the backend is reached (already set for the /api/* forward)
//   ORIGIN_ACCESS_ID, ORIGIN_ACCESS_SECRET  secrets, sent to the backend only (worker/origin.js)
// Without FEEDBACK_DB or FEEDBACK_LIMITER the endpoint answers 503 not_configured: it never claims to have
// kept a report it could not keep, and never takes reports without a limit.
//
// Replies never carry provider or exception text.
//
// The optional reply_email ("Your email, if you would like a reply", Chris 2026-12-20) is stored with the
// report and shown in Slack, and goes nowhere else: not to the backend, not to the email list.
//
// Where the visitor was (Chris, 2026-12-20: "the page address, the verse or passage on screen if any, and the
// search text if they had searched. No address or other personal detail beyond the reply email"):
//   page_url   the site address with only its `view` parameter kept; every other parameter and the fragment
//              are dropped here, whatever the page sent, so a sign-in token or tracking tag never lands
//   page_view  which part of the site was showing (the address does not always say)
//   passage    the passage shown in the scan panel, as the page labels it
//   query      the search text, as before
//   error_detail  after a failed search, the error text the page received, one line (Chris, 2026-12-20: the
//              server's own error text is never displayed; "the detail may be sent with a feedback report").
//              Kept only when context is after_failure; dropped otherwise.
// The network address is used only as the rate-limit key and is never stored.

import { isEmail } from "./email.js";
import { originFetch } from "./origin.js";

export const LIMITS = { bodyBytes: 16384, comment: 4000, query: 1000, pageUrl: 2048, passage: 300, errorDetail: 500 };
// The choices under "What's wrong?" (Chris, 2026-12-20), in his order, with the words the form shows.
export const ISSUE_LABELS = {
  site_problem: "The site isn't working",
  gill_text: "A mistake in Gill's text",
  answer_problem: "A wrong or odd answer",
  question_or_hello: "A question, or just to say hello",
  other: "Other",
};
export const ISSUE_TYPES = Object.keys(ISSUE_LABELS);
// Messages that need words to say anything.
const NEEDS_WORDS = ["question_or_hello", "other"];
// A view name is checked by shape, not by a list, so a part of the site added later is not refused.
const VIEW = /^[a-z_]{1,30}$/;
export const CONTEXTS = ["answer", "before_search", "after_failure", "who_we_are"];
const POSITIVE = "positive_feedback";
const TRACE_ID = /^[A-Za-z0-9_-]{1,100}$/;

export function reply(status, obj) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

// Slack reads &, < and > as control characters; these three, and only these, are replaced.
// With < and > escaped a visitor cannot write a mention (<!channel>) or a disguised link.
export function escapeSlack(text) {
  return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// The site address reduced to origin, path and the `view` parameter.  undefined when it is not an
// http(s) address.
export function sitePage(raw) {
  let u;
  try {
    u = new URL(raw);
  } catch {
    return undefined;
  }
  if (u.protocol !== "https:" && u.protocol !== "http:") return undefined;
  const view = u.searchParams.get("view");
  return u.origin + u.pathname + (view !== null && VIEW.test(view) ? "?view=" + view : "");
}

// One line of plain text: runs of whitespace (newlines included) become one space.
function oneLine(text) {
  return text.replace(/\s+/g, " ").trim();
}

// Returns {ok: true, report} or {ok: false, status, error}.
export function validate(raw) {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) return { ok: false, status: 400, error: "invalid" };
  const { issue_type, comment = "", query = null, trace_id = null, context, reply_email = null,
          page_url = null, page_view = null, passage = null, error_detail = null } = raw;
  if (!ISSUE_TYPES.includes(issue_type)) return { ok: false, status: 400, error: "invalid" };
  if (!CONTEXTS.includes(context)) return { ok: false, status: 400, error: "invalid" };
  if (typeof comment !== "string") return { ok: false, status: 400, error: "invalid" };
  if (query !== null && typeof query !== "string") return { ok: false, status: 400, error: "invalid" };
  if (trace_id !== null && (typeof trace_id !== "string" || !TRACE_ID.test(trace_id)))
    return { ok: false, status: 400, error: "invalid" };
  if (reply_email !== null && typeof reply_email !== "string") return { ok: false, status: 400, error: "invalid" };
  const reply = reply_email === null ? "" : reply_email.trim();
  if (reply !== "" && !isEmail(reply)) return { ok: false, status: 400, error: "invalid_reply_email" };
  if (page_url !== null && typeof page_url !== "string") return { ok: false, status: 400, error: "invalid" };
  if (page_view !== null && (typeof page_view !== "string" || !VIEW.test(page_view)))
    return { ok: false, status: 400, error: "invalid" };
  if (passage !== null && typeof passage !== "string") return { ok: false, status: 400, error: "invalid" };
  if (error_detail !== null && typeof error_detail !== "string") return { ok: false, status: 400, error: "invalid" };
  if (comment.length > LIMITS.comment || (query !== null && query.length > LIMITS.query) ||
      (page_url !== null && page_url.length > LIMITS.pageUrl) || (passage !== null && passage.length > LIMITS.passage) ||
      (error_detail !== null && error_detail.length > LIMITS.errorDetail))
    return { ok: false, status: 413, error: "too_long" };
  const page = page_url === null || page_url.trim() === "" ? null : sitePage(page_url.trim());
  if (page === undefined) return { ok: false, status: 400, error: "invalid" };
  const shown = passage === null ? "" : oneLine(passage);
  const detail = error_detail === null || context !== "after_failure" ? "" : oneLine(error_detail);
  // A message with no words and nothing to point at says nothing.
  if (comment.trim() === "" && NEEDS_WORDS.includes(issue_type) && !query && !trace_id)
    return { ok: false, status: 400, error: "invalid" };
  return {
    ok: true,
    report: { issue_type, comment, query: query || null, trace_id: trace_id || null, context,
              reply_email: reply || null, page_url: page, page_view: page_view || null, passage: shown || null,
              error_detail: detail || null },
  };
}

export function slackPayload(id, report) {
  const lines = [
    `*Write to us:* ${ISSUE_LABELS[report.issue_type]} (${report.context}) — ${id}`,
    report.comment.trim() ? "> " + escapeSlack(report.comment.replace(/\r\n/g, "\n").replace(/\r/g, "\n")).replace(/\n/g, "\n> ") : "_(no details given)_",
  ];
  if (report.page_url || report.page_view)
    lines.push("Page: " + escapeSlack(report.page_url || "(no address)") +
      (report.page_view ? " (showing: " + report.page_view + ")" : ""));
  if (report.passage) lines.push("Passage on screen: " + escapeSlack(report.passage));
  if (report.query) lines.push("Search: " + escapeSlack(oneLine(report.query)));
  if (report.trace_id) lines.push("Trace: " + report.trace_id);
  if (report.error_detail) lines.push("Error the search returned: " + escapeSlack(report.error_detail));
  lines.push(report.reply_email ? "Reply to: " + escapeSlack(report.reply_email) : "No reply address given.");
  return { text: lines.join("\n") };
}

async function forward(env, id, report, receivedAt) {
  let slack = "skipped_no_webhook";
  if (env.SLACK_FEEDBACK_WEBHOOK_URL) {
    try {
      const r = await fetch(env.SLACK_FEEDBACK_WEBHOOK_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(slackPayload(id, report)),
      });
      slack = r.ok ? "sent" : "failed_" + r.status;
    } catch {
      slack = "failed_network";
    }
    // Fixed words, the report id and a status only: never the visitor's text.
    if (slack !== "sent") console.error(`feedback ${id}: slack ${slack}`);
  }
  try {
    await env.FEEDBACK_DB.prepare("UPDATE feedback SET slack_status = ?1 WHERE id = ?2").bind(slack, id).run();
  } catch {
    // The report itself is stored; only its forward status is missing.
    console.error(`feedback ${id}: slack_status not saved`);
  }
  if (report.trace_id && env.TUNNEL_HOST) {
    // Langfuse scoring is an extra; it never changes what the visitor was told.
    try {
      const r = await originFetch(env, `https://${env.TUNNEL_HOST}/api/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trace_id: report.trace_id, score: 0, issue_type: report.issue_type, comment: report.comment }),
      });
      if (!r.ok) console.error(`feedback ${id}: langfuse score failed ${r.status}`);
    } catch {
      console.error(`feedback ${id}: langfuse score failed network`);
    }
  }
  return { slack, receivedAt };
}

export async function handleFeedback(request, env, ctx) {
  if (request.method !== "POST") return reply(405, { error: "method_not_allowed" });
  // A cross-site page can only send a JSON content type after a CORS preflight, which this Worker does
  // not grant, so this also stops cross-site form posts.  No Origin check is added.
  const mediaType = (request.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
  if (mediaType !== "application/json") return reply(415, { error: "unsupported_media_type" });

  const declared = Number(request.headers.get("Content-Length") || "0");
  if (declared > LIMITS.bodyBytes) return reply(413, { error: "too_long" });
  let text;
  try {
    text = await request.text();
  } catch {
    return reply(400, { error: "invalid" });
  }
  if (new TextEncoder().encode(text).length > LIMITS.bodyBytes) return reply(413, { error: "too_long" });
  let raw;
  try {
    raw = JSON.parse(text);
  } catch {
    return reply(400, { error: "invalid" });
  }
  // Keyed on the visitor's network address: the only key an anonymous visitor has.  It is not stored.
  const key = request.headers.get("CF-Connecting-IP") || "unknown";
  // The answer's "Helpful" button is a Langfuse score, not a report: it is not stored or sent to Slack.
  // It is checked and limited like a report, and only a body built here goes to the backend.
  if (raw && typeof raw === "object" && raw.issue_type === POSITIVE) {
    if (!env.FEEDBACK_LIMITER || !env.TUNNEL_HOST) return reply(503, { error: "not_configured" });
    if (typeof raw.trace_id !== "string" || !TRACE_ID.test(raw.trace_id)) return reply(400, { error: "invalid" });
    let ok;
    try {
      ({ success: ok } = await env.FEEDBACK_LIMITER.limit({ key }));
    } catch {
      return reply(503, { error: "not_configured" });
    }
    if (!ok) return reply(429, { error: "slow_down" });
    const body = JSON.stringify({ trace_id: raw.trace_id, score: 1, issue_type: POSITIVE, comment: "" });
    const sent = (async () => {
      try {
        const r = await originFetch(env, `https://${env.TUNNEL_HOST}/api/feedback`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body,
        });
        if (!r.ok) console.error(`positive feedback: langfuse score failed ${r.status}`);
      } catch {
        console.error("positive feedback: langfuse score failed network");
      }
    })();
    if (ctx && typeof ctx.waitUntil === "function") ctx.waitUntil(sent);
    return reply(202, { status: "received" });
  }
  if (!env.FEEDBACK_DB || !env.FEEDBACK_LIMITER) return reply(503, { error: "not_configured" });
  const v = validate(raw);
  if (!v.ok) return reply(v.status, { error: v.error });

  let allowed;
  try {
    ({ success: allowed } = await env.FEEDBACK_LIMITER.limit({ key }));
  } catch {
    return reply(503, { error: "not_configured" });
  }
  if (!allowed) return reply(429, { error: "slow_down" });

  const id = crypto.randomUUID();
  const receivedAt = new Date().toISOString();
  const r = v.report;
  try {
    await env.FEEDBACK_DB.prepare(
      "INSERT INTO feedback (id, received_at, issue_type, comment, query, trace_id, context, reply_email, " +
        "page_url, page_view, passage, error_detail, slack_status) " +
        "VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, 'pending')"
    )
      .bind(id, receivedAt, r.issue_type, r.comment, r.query, r.trace_id, r.context, r.reply_email,
            r.page_url, r.page_view, r.passage, r.error_detail)
      .run();
  } catch {
    return reply(503, { error: "not_stored" });
  }

  const after = forward(env, id, r, receivedAt);
  if (ctx && typeof ctx.waitUntil === "function") ctx.waitUntil(after);
  return reply(202, { status: "received", id });
}
