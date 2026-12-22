// Single Worker that fronts goatyardarchive.org:
//   - POST /api/feedback → answered here (worker/feedback.js), so a report is taken even while the
//     home cluster is down
//   - /api/*   → forwarded to the home cluster via the cloudflared tunnel
//   - /scans/* → same (Gill scan PNGs come from MinIO behind the tunnel)
//   - anything else → served from the static SPA bundle in frontend/dist
//   - every 5 minutes (wrangler.jsonc "triggers") → the site check (worker/health.js), which sends its requests
//     through this same fetch handler with the public address
//
// TUNNEL_HOST is set in wrangler.jsonc and points at the public hostname
// the cloudflared tunnel exposes for the home cluster's ingress.
import { handleFeedback } from "./worker/feedback.js";
import { runRound, reportMonitorFailure } from "./worker/health.js";

const worker = {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    if (url.pathname === "/api/feedback") {
      return handleFeedback(request, env, ctx);
    }

    if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/scans/")) {
      const tunnelUrl = new URL(request.url);
      tunnelUrl.hostname = env.TUNNEL_HOST;
      return fetch(new Request(tunnelUrl, request));
    }

    return env.ASSETS.fetch(request);
  },

  async scheduled(controller, env, ctx) {
    const at = new Date(controller.scheduledTime || Date.now()).toISOString();
    try {
      await runRound(env, (request) => worker.fetch(request, env, ctx), at);
    } catch (err) {
      // The check itself could not run (no database, migration not applied, a bug): say so, at most once an hour.
      try { await reportMonitorFailure(env, err, controller.scheduledTime); } catch { /* the original error is the one to show */ }
      throw err;
    }
  },
};

export default worker;
