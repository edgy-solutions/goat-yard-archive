// POST /api/feedback, answered by the Worker itself so a report is taken even while the home cluster is down.
//
// Order of work: check the report, rate-limit it, store it, and only then answer 202 {"status":"received"}.
// The page shows "thank you" only on that answer (Chris, 2026-12-20: "success shows only when the server
// confirms it").  After the answer, best effort and never changing it:
//   - forward the report to one Slack channel through an incoming webhook, visitor text escaped;
//   - when the report carries a trace id, pass it to the backend's Langfuse score.
//
// Bindings and settings (none of them in this file):
//   FEEDBACK_DB                D1 database holding the `feedback` table (migrations/0001_feedback.sql)
//   FEEDBACK_LIMITER           Workers rate-limiting binding
//   SLACK_FEEDBACK_WEBHOOK_URL secret; if unset, reports are stored and the forward is recorded as skipped
//   TUNNEL_HOST                where the backend is reached (already set for the /api/* forward)
// Without FEEDBACK_DB or FEEDBACK_LIMITER the endpoint answers 503 not_configured: it never claims to have
// kept a report it could not keep, and never takes reports without a limit.
//
// Replies never carry provider or exception text.
//
// The optional reply_email ("Your email, if you would like a reply", Chris 2026-12-20) is stored with the
// report and shown in Slack, and goes nowhere else: not to the backend, not to the email list.

import { isEmail } from "./email.js";

export const LIMITS = { bodyBytes: 16384, comment: 4000, query: 1000 };
export const ISSUE_TYPES = ["hallucination", "bad_citation", "formatting", "site_problem", "other"];
export const CONTEXTS = ["answer", "before_search", "after_failure", "who_we_are"];
const POSITIVE = "positive_feedback";
const TRACE_ID = /^[A-Za-z0-9_-]{1,100}$/;

function reply(status, obj) {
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

// Returns {ok: true, report} or {ok: false, status, error}.
export function validate(raw) {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) return { ok: false, status: 400, error: "invalid" };
  const { issue_type, comment = "", query = null, trace_id = null, context, reply_email = null } = raw;
  if (!ISSUE_TYPES.includes(issue_type)) return { ok: false, status: 400, error: "invalid" };
  if (!CONTEXTS.includes(context)) return { ok: false, status: 400, error: "invalid" };
  if (typeof comment !== "string") return { ok: false, status: 400, error: "invalid" };
  if (query !== null && typeof query !== "string") return { ok: false, status: 400, error: "invalid" };
  if (trace_id !== null && (typeof trace_id !== "string" || !TRACE_ID.test(trace_id)))
    return { ok: false, status: 400, error: "invalid" };
  if (reply_email !== null && typeof reply_email !== "string") return { ok: false, status: 400, error: "invalid" };
  const reply = reply_email === null ? "" : reply_email.trim();
  if (reply !== "" && !isEmail(reply)) return { ok: false, status: 400, error: "invalid_reply_email" };
  if (comment.length > LIMITS.comment || (query !== null && query.length > LIMITS.query))
    return { ok: false, status: 413, error: "too_long" };
  // A report with no words and nothing to point at says nothing.
  if (comment.trim() === "" && issue_type === "other" && !query && !trace_id)
    return { ok: false, status: 400, error: "invalid" };
  return {
    ok: true,
    report: { issue_type, comment, query: query || null, trace_id: trace_id || null, context,
              reply_email: reply || null },
  };
}

export function slackPayload(id, report) {
  const lines = [
    `*Site report* \`${report.issue_type}\` (${report.context}) — ${id}`,
    report.comment.trim() ? "> " + escapeSlack(report.comment).replace(/\n/g, "\n> ") : "_(no details given)_",
  ];
  if (report.query) lines.push("Query: " + escapeSlack(report.query));
  if (report.trace_id) lines.push("Trace: " + report.trace_id);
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
  }
  try {
    await env.FEEDBACK_DB.prepare("UPDATE feedback SET slack_status = ?1 WHERE id = ?2").bind(slack, id).run();
  } catch {
    // The report itself is stored; only its forward status is missing.
  }
  if (report.trace_id && env.TUNNEL_HOST) {
    try {
      await fetch(`https://${env.TUNNEL_HOST}/api/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trace_id: report.trace_id, score: 0, issue_type: report.issue_type, comment: report.comment }),
      });
    } catch {
      // Langfuse scoring is an extra; it never changes what the visitor was told.
    }
  }
  return { slack, receivedAt };
}

export async function handleFeedback(request, env, ctx) {
  if (request.method !== "POST") return reply(405, { error: "method_not_allowed" });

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
  // The answer's "Helpful" button is a Langfuse score, not a report: it goes on to the backend exactly as
  // before this endpoint existed, and is not stored or sent to Slack.
  if (raw && typeof raw === "object" && raw.issue_type === POSITIVE) {
    if (!env.TUNNEL_HOST) return reply(503, { error: "not_configured" });
    try {
      return await fetch(`https://${env.TUNNEL_HOST}/api/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: text,
      });
    } catch {
      return reply(502, { error: "unavailable" });
    }
  }
  if (!env.FEEDBACK_DB || !env.FEEDBACK_LIMITER) return reply(503, { error: "not_configured" });
  const v = validate(raw);
  if (!v.ok) return reply(v.status, { error: v.error });

  // Keyed on the visitor's network address: the only key an anonymous visitor has.  It is not stored.
  const key = request.headers.get("CF-Connecting-IP") || "unknown";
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
        "slack_status) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, 'pending')"
    )
      .bind(id, receivedAt, r.issue_type, r.comment, r.query, r.trace_id, r.context, r.reply_email)
      .run();
  } catch {
    return reply(503, { error: "not_stored" });
  }

  const after = forward(env, id, r, receivedAt);
  if (ctx && typeof ctx.waitUntil === "function") ctx.waitUntil(after);
  return reply(202, { status: "received", id });
}
