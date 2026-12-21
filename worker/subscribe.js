// POST and GET /api/updates/subscribe, answered by the Worker itself so sign-up works while the home cluster is down
// (Chris, 2026-12-20: "Sign-up and 'tell me when it is back' endpoints run on the Cloudflare Worker").
//
// Body:    {"email": "<address>", "list": "updates" | "back_online" | "gathering"}
// Replies (the interface agreed with Lane A1; the page shows a message for each):
//   202 {"status":"check_your_email"}  the provider took the address and sends its confirmation email
//   400 {"status":"invalid_email"}     the address does not look like one (or the provider refused it as one)
//   400 {"status":"invalid_request"}   not JSON, too long, or an unknown list (a page fault, not a visitor's)
//   405 {"status":"method_not_allowed"}
//   429 {"status":"slow_down"}         our rate limit, or the provider's
//   503 {"status":"not_configured"}    a setting, secret, form id or binding is missing or refused
//   503 {"status":"unavailable"}       the provider failed or could not be reached
//
// GET /api/updates/subscribe?list=<list>: is sign-up open for this list?  (Chris, 2026-12-20: "The 'Want to
// know when it is back?' box is hidden unless sign-up is configured and the back_online form exists. No box
// may accept an address that goes nowhere.")  The page shows a box only after this answers open.
//   200 {"status":"open"}    every setting is present AND Kit lists the list's form as an active form
//   200 {"status":"closed"}  anything else: a missing setting (then no call is made), the form not among
//                            Kit's active forms, a Kit refusal, a Kit failure or a timeout
//   400 {"status":"invalid_request"}  an unknown list
// The answer is kept in this Worker instance's memory, OPEN_KEEP_MS when open and CLOSED_KEEP_MS otherwise,
// so most page loads make no Kit call.  The memory is per instance: each new instance asks Kit once.
//
// A reply never carries provider or exception text, and the address is never logged or stored by us: it
// goes to the provider and nowhere else.
//
// The provider is chosen by one setting, LIST_PROVIDER (Chris: "behind our own endpoint, so one setting
// changes the service").  The first and only provider is Kit, V4 API.
//
// Settings and bindings (none of their values in this file):
//   LIST_PROVIDER         var, "kit"
//   KIT_API_KEY           secret; Chris creates the key and sets it himself.  Sent only in X-Kit-Api-Key.
//   KIT_FORM_UPDATES      var, the numeric id of the Kit form for the updates list
//   KIT_FORM_BACK_ONLINE  var, the numeric id of the Kit form for "tell me when it is back"
//   KIT_FORM_GATHERING    var, the numeric id of the Kit form for the monthly gathering.  Its subscribers are on
//                         the list (Chris: "a sign-up that adds the person to the list"); the call link goes to
//                         them by email from Kit and is never in this repository or any reply.
//   KIT_TAG_BACK_ONLINE_TOLD  var, the numeric id of the Kit tag back_online_told (back_online only, below)
//   SUBSCRIBE_LIMITER     Workers rate-limiting binding, keyed on the visitor's network address
// Any of them missing: 503 not_configured, and no call is made.
//
// Taking people off the back_online list after the "it is back" email (Chris, ruling 5009ec68b3f5cd8a: "the
// people who got it come off the back_online list").  Kit's API cannot take a subscriber off a form, and
// unsubscribing is account-wide (it would end their Updates too).  So the list is "on the back_online form and
// not tagged back_online_told": Chris's broadcast excludes that tag, and he tags everyone it went to right after
// sending.  For a later outage, someone who signs up again must be on the list again, or the box would take an
// address that goes nowhere.  So a back_online sign-up first removes that tag from the address (DELETE, which
// cannot subscribe anyone), and the box is open only when Kit lists the tag as well as the form.
//
// Kit, as its V4 documentation describes it (read 2026-12-20):
//   1. POST /v4/subscribers {email_address, state:"inactive"}  creates the subscriber, or returns the one that
//      exists (an existing subscriber's state is not changed by this call).
//   2. POST /v4/forms/{form_id}/subscribers {email_address}    adds them to the form; a form with double opt-in
//      sends its confirmation email.  200 = already on the form, 201 = added.
//   For back_online, between 1 and 2:
//      DELETE /v4/tags/{tag_id}/subscribers?email_address=...   removes the tag; the subscriber keeps their
//      other tags.  204 = removed.  404 = "the tag doesn't exist or no subscriber matches"; the subscriber was
//      just created, and the tag was listed when the box was last found open, so 404 is taken as "was not
//      tagged" (Kit does not say what it answers for an untagged subscriber).
//   GET /v4/tags?per_page=1000   the account's tags; the box is open only if the told tag is among them.
// That a single add sends the confirmation email is unverified: it needs one test with Chris's own address.

import { isEmail } from "./email.js";

export const LISTS = ["updates", "back_online", "gathering"];
// Which setting holds each list's Kit form id.
export const KIT_FORM_VAR = { updates: "KIT_FORM_UPDATES", back_online: "KIT_FORM_BACK_ONLINE", gathering: "KIT_FORM_GATHERING" };
export const BODY_MAX = 2048;
export const KIT_BASE = "https://api.kit.com";
const FORM_ID = /^\d{1,15}$/;
const PROVIDER_TIMEOUT_MS = 8000;
export const OPEN_KEEP_MS = 10 * 60 * 1000;
export const CLOSED_KEEP_MS = 60 * 1000;

function reply(status, statusText) {
  return new Response(JSON.stringify({ status: statusText }), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

// Each provider returns one of the reply words above; it never returns provider text.
const PROVIDERS = {
  kit: {
    configured(env, list) {
      const form = env[KIT_FORM_VAR[list]];
      if (!(Boolean(env.KIT_API_KEY) && typeof form === "string" && FORM_ID.test(form))) return false;
      return list !== "back_online" || (typeof env.KIT_TAG_BACK_ONLINE_TOLD === "string" && FORM_ID.test(env.KIT_TAG_BACK_ONLINE_TOLD));
    },
    // True only when Kit lists the form among the account's active (not archived, not trashed) forms.
    // GET /v4/forms returns active forms by default; one page of up to 1000 is read.
    async formOpen(env, list) {
      const form = env[KIT_FORM_VAR[list]];
      const res = await fetch(`${KIT_BASE}/v4/forms?status=active&per_page=1000`, {
        method: "GET",
        headers: { Accept: "application/json", "X-Kit-Api-Key": env.KIT_API_KEY },
        signal: AbortSignal.timeout(PROVIDER_TIMEOUT_MS),
      });
      if (res.status !== 200) return false;
      const body = await res.json();
      const forms = body && Array.isArray(body.forms) ? body.forms : [];
      if (!forms.some((f) => f && String(f.id) === form && f.archived !== true)) return false;
      if (list !== "back_online") return true;
      // The told tag must exist too, or Chris's exclusion and the removal below would name nothing.
      const tagRes = await fetch(`${KIT_BASE}/v4/tags?per_page=1000`, {
        method: "GET",
        headers: { Accept: "application/json", "X-Kit-Api-Key": env.KIT_API_KEY },
        signal: AbortSignal.timeout(PROVIDER_TIMEOUT_MS),
      });
      if (tagRes.status !== 200) return false;
      const tagBody = await tagRes.json();
      const tags = tagBody && Array.isArray(tagBody.tags) ? tagBody.tags : [];
      return tags.some((t) => t && String(t.id) === env.KIT_TAG_BACK_ONLINE_TOLD);
    },
    async subscribe(env, list, email) {
      const form = env[KIT_FORM_VAR[list]];
      const headers = {
        "Content-Type": "application/json",
        Accept: "application/json",
        "X-Kit-Api-Key": env.KIT_API_KEY,
      };
      const call = (path, body) =>
        fetch(KIT_BASE + path, {
          method: "POST",
          headers,
          body: JSON.stringify(body),
          signal: AbortSignal.timeout(PROVIDER_TIMEOUT_MS),
        });

      const created = await call("/v4/subscribers", { email_address: email, state: "inactive" });
      if (![200, 201, 202].includes(created.status)) {
        if (created.status === 422) return "invalid_email"; // Kit's own check on the address
        return kitFault(created.status);
      }
      if (list === "back_online") {
        // Back on the list for the next "it is back" email (see the head of this file).  If the tag cannot be
        // removed, the address is not taken: it would go nowhere.
        const untag = await fetch(
          `${KIT_BASE}/v4/tags/${env.KIT_TAG_BACK_ONLINE_TOLD}/subscribers?email_address=${encodeURIComponent(email)}`,
          {
            method: "DELETE",
            headers: { Accept: "application/json", "X-Kit-Api-Key": env.KIT_API_KEY },
            signal: AbortSignal.timeout(PROVIDER_TIMEOUT_MS),
          },
        );
        if (untag.status !== 204 && untag.status !== 404) return kitFault(untag.status);
      }
      const added = await call(`/v4/forms/${form}/subscribers`, { email_address: email });
      if (added.status === 200 || added.status === 201) return "check_your_email";
      // 404 no such form, 422 form archived/deleted/restricted: a setting to fix, not the visitor's fault.
      return kitFault(added.status);
    },
  },
};

function kitFault(status) {
  if (status === 429) return "slow_down";
  if (status === 401 || status === 403 || status === 404 || status === 422) return "not_configured";
  return "unavailable";
}

const HTTP = { check_your_email: 202, invalid_email: 400, slow_down: 429, not_configured: 503, unavailable: 503 };

// list -> {open, until}; per Worker instance.
const kept = new Map();
export function forgetAvailability() {
  kept.clear();
}

async function availability(request, env, now) {
  const list = new URL(request.url).searchParams.get("list");
  if (!LISTS.includes(list)) return reply(400, "invalid_request");
  const provider = PROVIDERS[env.LIST_PROVIDER];
  if (!provider || !env.SUBSCRIBE_LIMITER || !provider.configured(env, list)) return reply(200, "closed");

  const hit = kept.get(list);
  if (hit && now < hit.until) return reply(200, hit.open ? "open" : "closed");
  let open = false;
  try {
    open = (await provider.formOpen(env, list)) === true;
  } catch {
    open = false; // network failure, timeout or a body that is not JSON; the exception text is not passed on
  }
  kept.set(list, { open, until: now + (open ? OPEN_KEEP_MS : CLOSED_KEEP_MS) });
  return reply(200, open ? "open" : "closed");
}

export async function handleSubscribe(request, env, now = Date.now()) {
  if (request.method === "GET") return availability(request, env, now);
  if (request.method !== "POST") return reply(405, "method_not_allowed");

  const provider = PROVIDERS[env.LIST_PROVIDER];
  if (!provider || !env.SUBSCRIBE_LIMITER) return reply(503, "not_configured");

  const declared = Number(request.headers.get("Content-Length") || "0");
  if (declared > BODY_MAX) return reply(400, "invalid_request");
  let raw;
  try {
    const text = await request.text();
    if (new TextEncoder().encode(text).length > BODY_MAX) return reply(400, "invalid_request");
    raw = JSON.parse(text);
  } catch {
    return reply(400, "invalid_request");
  }
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) return reply(400, "invalid_request");
  if (!LISTS.includes(raw.list)) return reply(400, "invalid_request");
  if (typeof raw.email !== "string") return reply(400, "invalid_email");
  const email = raw.email.trim();
  if (!isEmail(email)) return reply(400, "invalid_email");

  if (!provider.configured(env, raw.list)) return reply(503, "not_configured");

  // Keyed on the visitor's network address, which is not stored.
  const key = request.headers.get("CF-Connecting-IP") || "unknown";
  let allowed;
  try {
    ({ success: allowed } = await env.SUBSCRIBE_LIMITER.limit({ key }));
  } catch {
    return reply(503, "not_configured");
  }
  if (!allowed) return reply(429, "slow_down");

  let outcome;
  try {
    outcome = await provider.subscribe(env, raw.list, email);
  } catch {
    outcome = "unavailable"; // network failure or timeout; the exception text is not passed on
  }
  return reply(HTTP[outcome] ?? 503, HTTP[outcome] ? outcome : "unavailable");
}
