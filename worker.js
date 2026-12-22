// Single Worker that fronts goatyardarchive.org:
//   - POST /api/feedback → answered here (worker/feedback.js), so a report is taken even while the
//     home cluster is down
//   - /api/*   → forwarded to the home cluster via the cloudflared tunnel
//   - /scans/* → same (Gill scan PNGs come from MinIO behind the tunnel)
//   - anything else → served from the static SPA bundle in frontend/dist
//
// TUNNEL_HOST is set in wrangler.jsonc and points at the public hostname
// the cloudflared tunnel exposes for the home cluster's ingress.
import { handleFeedback, reply } from "./worker/feedback.js";

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    if (url.pathname === "/api/feedback") {
      return handleFeedback(request, env, ctx);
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
      normal = normal.replace(/\/+/g, "/").split(";")[0];
      if (/^\/api\/feedback(\/.*)?$/.test(normal)) return reply(404, { error: "not_found" });
    }

    if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/scans/")) {
      const tunnelUrl = new URL(request.url);
      tunnelUrl.hostname = env.TUNNEL_HOST;
      return fetch(new Request(tunnelUrl, request));
    }

    return env.ASSETS.fetch(request);
  },
};
