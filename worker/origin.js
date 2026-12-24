// Every request to the home cluster goes through here. ORIGIN_ACCESS_ID and ORIGIN_ACCESS_SECRET are Worker
// secrets, set by the owner, in no file; with neither set, requests go as before.

const REDIRECTS = [301, 302, 303, 307, 308];

function mediaType(res) {
  return (res.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
}

// Whether the answer is a refusal or a sign-in page rather than the backend's own answer.
async function refused(res, requestUrl) {
  if (res.status === 401) return true;
  if (res.status === 403) {
    // The backend's own refusal is JSON with a string `detail`.
    if (mediaType(res) !== "application/json") return true;
    try {
      const body = await res.clone().json();
      return typeof body?.detail !== "string";
    } catch {
      return true;
    }
  }
  if (REDIRECTS.includes(res.status)) {
    const location = res.headers.get("Location");
    if (location !== null) {
      try {
        const to = new URL(location, res.url || requestUrl);
        if (to.pathname.startsWith("/cdn-cgi/access/") || to.hostname === "cloudflareaccess.com" ||
            to.hostname.endsWith(".cloudflareaccess.com")) return true;
      } catch {
        // An address that cannot be parsed is not refused.
      }
    }
  }
  // Nothing under /api or /scans is ever a web page, so this is a sign-in page.
  return res.status < 500 && mediaType(res) === "text/html";
}

// `input` is a Request (the forward), or an address string with `init` (the feedback calls).
export async function originFetch(env, input, init) {
  const address = typeof input === "string" ? input : input.url;
  const headers = new Headers(init ? init.headers : input.headers);
  // A visitor's own copies never go on.
  for (const name of [...headers.keys()]) if (name.toLowerCase().startsWith("cf-access-")) headers.delete(name);
  const token = Boolean(env.ORIGIN_ACCESS_ID && env.ORIGIN_ACCESS_SECRET);
  if (token) {
    headers.set("CF-Access-Client-Id", env.ORIGIN_ACCESS_ID);
    headers.set("CF-Access-Client-Secret", env.ORIGIN_ACCESS_SECRET);
  }
  const res = init
    ? await fetch(input, { ...init, headers, redirect: "manual" })
    : await fetch(new Request(input, { headers, redirect: "manual" }));
  if (await refused(res, address)) {
    // Fixed words and a status only.
    console.error(`origin: request refused ${res.status}, access token ${token ? "set" : "not set"}`);
    res.body?.cancel().catch(() => {});
    return new Response(JSON.stringify({ error: "unavailable" }), {
      status: 503,
      headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
    });
  }
  // The backend sets no cookies, and an Access session cookie answered to the Worker must never reach a visitor.
  const out = new Response(res.body, res);
  out.headers.delete("Set-Cookie");
  return out;
}
