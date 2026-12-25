// Single Worker that fronts goatyardarchive.org:
//   - POST /api/feedback → answered here (worker/feedback.js), so a report is taken even while the
//     home cluster is down
//   - /api/*   → forwarded to the home cluster via the cloudflared tunnel
//   - /scans/* → same (Gill scan PNGs come from MinIO behind the tunnel)
//   - anything else → served from the static SPA bundle in frontend/dist
//
// TUNNEL_HOST is set in wrangler.jsonc and points at the public hostname
// the cloudflared tunnel exposes for the home cluster's ingress.
// Requests to it are sent through worker/origin.js.
import { handleFeedback, reply } from "./worker/feedback.js";
import { originFetch } from "./worker/origin.js";

// Served under /scans: page scans and the three portraits, read only.
const SCAN_PATH = /^\/scans\/(?:vol\d+_page\d+_image\d+\.(?:png|jpeg)|gill[123]\.png)$/;

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    if (url.pathname === "/api/feedback") {
      return handleFeedback(request, env, ctx);
    }

    const isScan = url.pathname === "/scans" || url.pathname.startsWith("/scans/");
    const isRead = request.method === "GET" || request.method === "HEAD";
    if (isScan && (!isRead || !SCAN_PATH.test(url.pathname))) {
      return new Response(request.method === "HEAD" ? null : "Not found", {
        status: 404,
        headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
      });
    }

    // Other spellings of the feedback path (trailing slash, percent-encoding, ";" suffix, doubled "/")
    // must not slip past handleFeedback's checks to the backend's own endpoint, so compare a normal form.
    if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/scans/")) {
      let normal;
      try {
        normal = decodeURIComponent(url.pathname);
      } catch {
        return reply(400, { error: "invalid" });
      }
      // A control character has no place in any path here, and a trailing newline would match the backend's
      // route pattern ("$" in Python matches before a final "\n"), so refuse them outright. A space is allowed:
      // the verse lookup sends references such as "Genesis 1:1" in the path.
      if (/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/.test(normal)) return reply(400, { error: "invalid" });
      // The path is forwarded as received, so the check must not depend on what decodes or resolves it later.
      // A percent-escape left after one decoding (double encoding, "%2566") or a "." or ".." segment made with
      // an encoded "/" ("%2F..%2F") is refused: no caller of this site sends either.
      normal = normal.replace(/\/+/g, "/");
      if (/%[0-9A-Fa-f]{2}/.test(normal) || normal.split("/").some((seg) => seg === "." || seg === ".."))
        return reply(400, { error: "invalid" });
      // Refuse by prefix, not by an exact pattern: nothing that starts like the feedback path may be forwarded.
      if (normal.startsWith("/api/feedback")) return reply(404, { error: "not_found" });
    }

    if (url.pathname.startsWith("/api/") || isScan) {
      const tunnelUrl = new URL(request.url);
      tunnelUrl.hostname = env.TUNNEL_HOST;
      if (isScan) tunnelUrl.search = "";
      return originFetch(env, new Request(tunnelUrl, request));
    }

    return env.ASSETS.fetch(request);
  },
};
