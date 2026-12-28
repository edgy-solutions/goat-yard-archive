// Single Worker that fronts goatyardarchive.org:
//   - POST /api/feedback → answered here (worker/feedback.js), so a report is taken even while the
//     home cluster is down
//   - /api/updates/subscribe → answered here (worker/subscribe.js), for the same reason: POST signs up,
//     GET ?list= says whether sign-up is open
//   - /api/*   → forwarded to the home cluster via the cloudflared tunnel
//   - /scans/* → same (Gill scan PNGs come from MinIO behind the tunnel)
//   - anything else → served from the static SPA bundle in frontend/dist
//
// TUNNEL_HOST is set in wrangler.jsonc and points at the public hostname
// the cloudflared tunnel exposes for the home cluster's ingress.
import { handleFeedback } from "./worker/feedback.js";
import { handleSubscribe } from "./worker/subscribe.js";

// Served under /scans: page scans and the three portraits, read only.
const SCAN_PATH = /^\/scans\/(?:vol\d+_page\d+_image\d+\.(?:png|jpeg)|gill[123]\.png)$/;

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    if (url.pathname === "/api/feedback") {
      return handleFeedback(request, env, ctx);
    }

    if (url.pathname === "/api/updates/subscribe") {
      return handleSubscribe(request, env);
    }

    const isScan = url.pathname === "/scans" || url.pathname.startsWith("/scans/");
    const isRead = request.method === "GET" || request.method === "HEAD";
    if (isScan && (!isRead || !SCAN_PATH.test(url.pathname))) {
      return new Response(request.method === "HEAD" ? null : "Not found", {
        status: 404,
        headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
      });
    }

    if (url.pathname.startsWith("/api/") || isScan) {
      const tunnelUrl = new URL(request.url);
      tunnelUrl.hostname = env.TUNNEL_HOST;
      if (isScan) tunnelUrl.search = "";
      return fetch(new Request(tunnelUrl, request));
    }

    return env.ASSETS.fetch(request);
  },
};
