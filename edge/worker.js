/**
 * KHU edge Worker (Cloudflare). Sits in front of the Render API:
 *   - stops floods and password guessing before they reach Render (Cloudflare Rate Limiting bindings),
 *   - checks a Turnstile human-check on logins and shop orders (when TURNSTILE_SECRET is set),
 *   - always accepts Safaricom's M-Pesa payment report, saves it if Render is down, and retries until delivered,
 *   - tells the API the visitor's real address, signed with a secret key only this Worker and the API know.
 *   - keeps a short-lived copy of the PUBLIC read pages (table, fixtures, results...) so busy match days and
 *     slow moments on the API do not reach fans. Admin, agent, shop and push routes are never cached.
 *   - answers those same public pages for khulive.co.ke/api/..., which phones in Kenya reach much faster (SITE below).
 * Setup: docs/EDGE_SETUP.md. Nothing here decides prices, stock or who is logged in: that stays on the API.
 */

const LOGIN_PATHS = new Set(["/api/admin/login", "/api/agent/login"]);
// khulive.co.ke/api/... arrives here as /site/api/... (vercel.json). To a phone in Kenya the website is near and already
// connected, while this Worker's own address is answered from Europe. Only reading, and only what is kept for everybody
// (CACHE_RULES), can come this way: Vercel stands in between, so this Worker cannot tell who is asking.
const SITE = "/site";
const CALLBACK_PREFIX = "/api/shop/mpesa/callback/";
const MAX_CALLBACK_BYTES = 20000;
const RETRY_PREFIX = "cb:";
const KEEP_RETRYING_MS = 24 * 3600 * 1000;
// KV "list" is capped at 1,000 a day on Cloudflare's free plan, and the retry job runs 720 times a day.
// So the job only lists when a report is actually waiting: saving a report also sets this one small flag,
// which the job reads first (reads are allowed 100,000 a day). A sweep every 30 minutes lists anyway, so a
// report can never be stranded if the flag is missed. Worst case is 720 lists a day; a normal day is about 48.
const PENDING_KEY = "pending";
const SWEEP_EVERY_MIN = 30;

function allowedOrigins(env) {
  return String(env.ALLOWED_ORIGINS || "").split(",").map((s) => s.trim()).filter(Boolean);
}

function corsHeaders(request, env) {
  const origin = request.headers.get("Origin") || "";
  const ok = origin && allowedOrigins(env).includes(origin);
  return ok ? { "Access-Control-Allow-Origin": origin, Vary: "Origin" } : {};
}

// Headers that name the software behind the API (Render adds its own, the API server adds "server: uvicorn").
// They help someone pick an attack and help no fan, so they are dropped on the way out. Hiding them is not the
// real protection (keeping that software up to date is), but there is no reason to announce it.
const REVEALING = /^(server|x-powered-by|x-aspnet-version|x-aspnetmvc-version|x-render-.*|rndr-id|via|x-runtime|x-generator|x-served-by)$/;
function scrub(headers) {
  for (const k of [...headers.keys()]) if (REVEALING.test(k)) headers.delete(k);
  return headers;
}

function reply(request, env, status, detail, extra = {}) {
  return new Response(JSON.stringify({ detail }), {
    status,
    headers: { "Content-Type": "application/json", "X-Content-Type-Options": "nosniff", ...corsHeaders(request, env), ...extra },
  });
}

function timingSafeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

// One rate-limit key per connection owner. A single IPv6 connection owns a whole /64 (billions of addresses), so
// counting each address separately let one person rotate addresses to dodge every limit. IPv4 is unchanged.
function ipKey(ip) {
  let s = String(ip || "").toLowerCase();
  if (!s.includes(":")) return s;
  const zone = s.indexOf("%");
  if (zone >= 0) s = s.slice(0, zone);
  if (s.includes(".")) return s.slice(s.lastIndexOf(":") + 1); // ::ffff:1.2.3.4 is really IPv4
  const [head, tail] = s.split("::");
  const h = head ? head.split(":") : [];
  const t = tail ? tail.split(":") : [];
  const fill = tail === undefined ? 0 : Math.max(8 - h.length - t.length, 0);
  const groups = [...h, ...Array(fill).fill("0"), ...t];
  return groups.slice(0, 4).map((g) => g.padStart(4, "0")).join(":") + "::/64";
}

async function limited(binding, key) {
  if (!binding) return false; // not configured: skip rather than block everyone
  try { return !(await binding.limit({ key })).success; } catch (e) { return false; }
}

async function turnstileOk(request, env, ip) {
  if (!env.TURNSTILE_SECRET) return true; // switched off until you add the secret
  const token = request.headers.get("x-turnstile-token") || "";
  if (!token || token.length > 2048) return false;
  const form = new URLSearchParams({ secret: env.TURNSTILE_SECRET, response: token, remoteip: ip });
  try {
    const r = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", { method: "POST", body: form });
    const j = await r.json();
    return !!j.success;
  } catch (e) { return false; }
}

// The most one request may carry, as in the API itself (backend/main.py, _body_limit).
function bodyLimit(request, url) {
  if (url.pathname.startsWith("/api/club/") && request.headers.has("x-club-key")) return 1024 * 1024; // a club's photo; the API looks at the key first
  if (!url.pathname.startsWith("/api/admin/")) return 128 * 1024;
  return request.headers.has("x-admin-token") ? 25 * 1024 * 1024 : 1024 * 1024; // backups and PDFs; an agent's photo
}

// The body, or null when it is bigger than that. Stops reading there: this Worker has 128 MB for everybody it serves.
async function readBody(request, most) {
  if (Number(request.headers.get("Content-Length") || 0) > most) return null;
  if (!request.body) return new ArrayBuffer(0);
  const parts = [], reader = request.body.getReader();
  for (let size = 0; ;) {
    const { done, value } = await reader.read();
    if (done) return new Blob(parts).arrayBuffer();
    size += value.byteLength;
    if (size > most) { reader.cancel().catch(() => {}); return null; }
    parts.push(value);
  }
}

// The path as the API reads it, or null if it cannot be read. To the API %6e is the letter n and %2F a slash, and a
// double slash can become one on the way there. "/api/admin/logi%6e" was a login that no limit counted and no human
// check stopped. The address itself is passed on as it came: the admin page writes a slash in a team's name as %2F.
function plainPath(url) {
  try { return decodeURIComponent(url.pathname).replace(/[\\/]+/g, "/"); } catch (e) { return null; }
}

// shared: the visitor came through Vercel, whose few addresses stand for everybody. The API's own limits allow for that.
function toBackend(request, env, url, ip, body, shared = false) {
  const headers = new Headers(request.headers);
  for (const h of [...headers.keys()]) if (h.startsWith("x-edge-") || h.startsWith("cf-") || h === "x-forwarded-for" || h === "host") headers.delete(h);
  headers.set("x-edge-key", env.EDGE_KEY);
  headers.set("x-edge-client-ip", ip);
  if (shared) headers.set("x-edge-shared", "1");
  const target = new URL(url.pathname + url.search, env.BACKEND_URL);
  return new Request(target, { method: request.method, headers, body, redirect: "manual" });
}

async function forwardCallback(env, secret, bodyText) {
  const target = new URL(CALLBACK_PREFIX + secret, env.BACKEND_URL);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 8000);
  try {
    const r = await fetch(target, { method: "POST", headers: { "Content-Type": "application/json", "x-edge-key": env.EDGE_KEY }, body: bodyText, signal: ctrl.signal });
    return r.status >= 200 && r.status < 300;
  } catch (e) { return false; } finally { clearTimeout(timer); }
}

async function handleCallback(request, env, url) {
  const secret = url.pathname.slice(CALLBACK_PREFIX.length);
  if (request.method !== "POST" || !env.CALLBACK_SECRET || !timingSafeEqual(secret, env.CALLBACK_SECRET)) {
    return new Response("Not found", { status: 404 });
  }
  const text = await request.text();
  if (text.length > MAX_CALLBACK_BYTES) return new Response(JSON.stringify({ ResultCode: 0, ResultDesc: "Accepted" }), { headers: { "Content-Type": "application/json" } });
  const delivered = await forwardCallback(env, secret, text);
  if (!delivered && env.RETRY) {
    // Render is restarting or busy: keep the report safely and let the every-2-minutes job deliver it.
    const key = `${RETRY_PREFIX}${Date.now()}:${crypto.randomUUID()}`;
    await env.RETRY.put(key, text, { expirationTtl: 2 * 24 * 3600 });
    await env.RETRY.put(PENDING_KEY, String(Date.now()), { expirationTtl: 2 * 24 * 3600 });
  }
  return new Response(JSON.stringify({ ResultCode: 0, ResultDesc: "Accepted" }), { headers: { "Content-Type": "application/json" } });
}

async function retryPending(env, now = Date.now()) {
  if (!env.RETRY || !env.CALLBACK_SECRET) return { tried: 0, delivered: 0, listed: false };
  const sweep = Math.floor(now / 60000) % SWEEP_EVERY_MIN === 0;
  const flag = await env.RETRY.get(PENDING_KEY);
  if (flag === null && !sweep) return { tried: 0, delivered: 0, listed: false }; // nothing waiting: no list call
  let list;
  try {
    list = await env.RETRY.list({ prefix: RETRY_PREFIX, limit: 50 });
  } catch (e) {
    return { tried: 0, delivered: 0, listed: false }; // e.g. the daily list limit: try again next run
  }
  let delivered = 0;
  for (const k of list.keys) {
    const ts = Number(k.name.split(":")[1] || 0);
    const text = await env.RETRY.get(k.name);
    if (text === null) continue;
    if (await forwardCallback(env, env.CALLBACK_SECRET, text) || Date.now() - ts > KEEP_RETRYING_MS) {
      await env.RETRY.delete(k.name);
      delivered += 1;
    }
  }
  // Clear the flag only when nothing is left AND no new report was saved after this run started.
  const nothingLeft = delivered === list.keys.length && list.list_complete !== false;
  if (flag !== null && nothingLeft && Number(flag) <= now) await env.RETRY.delete(PENDING_KEY);
  return { tried: list.keys.length, delivered, listed: true };
}


// ── Short-lived cache for public read pages ───────────────────────────────
// [fresh seconds] a copy younger than this is served without asking the API.
// The third value: for how many seconds more an older copy is still served at once, while a new one is fetched behind the scenes.
//   LIVE  never: a fan must get the current score, not the one from whoever asked last (that made live scores minutes behind).
//   SOON  just long enough that not every phone looking at that moment asks the API.
//   none  STALE_OK_S for pictures and for somebody who opens a page (SITE, search-engine pages), SOON for later looks.
// Results, fixtures and tables: the app looks again every 45 seconds, often in another place with other copies. None of
// them gets older than that (30 + SOON), so what was just shown cannot change back.
// If the API errors or is unreachable, a copy up to ERROR_OK_S old is served instead of an error.
const LIVE = 0, SOON = 15;
const CACHE_RULES = [
  [/^\/api\/live$/, 10, LIVE],
  [/^\/api\/(match|playoffs\/nlm)$/, 15, LIVE],
  [/^\/api\/(match-notices|team|matches\/history|matches\/h2h|teams\/history|teams\/all|standings\/all|leagues|players\/[0-9a-f]{12})$/, 60, SOON],
  [/^\/api\/(fixtures|results|standings\/[A-Za-z0-9_-]+)$/, 30, SOON],     // every table but standings/all, which is above
  [/^\/api\/tournaments\/[A-Za-z0-9_-]+$/, 5, LIVE],                         // one tournament: FIH live scores
  [/^\/api\/tournaments\/[A-Za-z0-9_-]+\/match\/[A-Za-z0-9_-]+$/, 10, LIVE], // one game's match centre
  [/^\/api\/(tournaments|seasons|seasons\/[^/]+|history\/honours|sponsors\/active|stats|players\/top-scorers|players\/moves)$/, 120],
  [/^\/api\/kenya\/(umpires|clubs)$/, 600],                 // Kenya's umpires abroad, Kenyan clubs at Africa's club cup
  [/^\/api\/kenya(\/(?!umpires$|clubs$)[a-z0-9-]{1,20}|\/game\/\d{1,8})?$/, 15, LIVE],   // Kenya's national teams and single games, with the score of one that is on
  [/^\/api\/seo\/(leagues|teams|seasons|news|tournaments|kenya|results|fixtures)(\/[A-Za-z0-9_-]{1,90})?$/, 300],    // search-engine pages
  [/^\/api\/(roundups\/latest|highlights\/latest|news|on-this-day)$/, 300],
  [/^\/api\/whatif\/[a-z_]{1,40}$/, 60, SOON],            // a league's table with the games that are left
  [/^\/api\/predict\/games$/, 60, SOON],                  // the games to predict; everything about one player comes from the API alone
  [/^\/api\/search\/index$/, 600],                          // the list the app searches on the phone
  [/^\/api\/seo\/sitemap\.xml$/, 900],
  [/^\/api\/seo\/llms\.txt$/, 900],                        // summary for AI answer tools
  [/^\/api\/logo(-data)?$/, 86400],                          // team crests (fetched from KHU by the API); as text for the pictures fans share
  [/^\/api\/news\/pic\/\d{1,9}-[0-9a-f]{8}-(small|cover)\.webp$/, 2592000],   // the pictures of KHU's posts: a new picture has a new address
  [/^\/api\/clubs\/[0-9a-f]{12}\/photo$/, 3600],           // a club's own photo: a new one has a new address (?v=). One that was taken off must be gone soon
  [/^\/api\/yt-thumb\/[A-Za-z0-9_-]{11}\.jpg$/, 86400],     // video thumbnails for the home screen
];
const STALE_OK_S = 1800;      // serve-and-refresh window beyond "fresh" (see the third value above)
const ERROR_OK_S = 3600;      // serve an old copy if the API is failing
const MAX_CACHED_BYTES = 2 * 1024 * 1024;
const EPOCH_KEY = "https://edge.internal/epoch";
const SECRET_HEADERS = ["x-admin-token", "x-agent-token", "x-score-key", "x-player", "x-club-key", "authorization", "cookie", "x-turnstile-token", "x-push-key"];

// The same question from nobody in particular: without a login or a cookie.
function anonymous(request) {
  const headers = new Headers(request.headers);
  for (const h of SECRET_HEADERS) headers.delete(h);
  return new Request(request, { headers });
}

function freshSeconds(request, url) {
  if (request.method !== "GET") return 0;
  if (url.search.length > (url.pathname.startsWith("/api/logo") ? 500 : 200)) return 0; // a crest's address on KHU's site can be long
  for (const h of SECRET_HEADERS) if (request.headers.has(h)) return 0;
  for (const [re, ttl] of CACHE_RULES) if (re.test(url.pathname)) return ttl;
  return 0;
}

// What may be kept: the API's JSON everywhere; the search-engine pages' HTML and the sitemap's XML
// under /api/seo/ (and llms.txt's plain text); plain pictures (no SVG, which can carry script) for crests and video thumbnails.
const IMAGE_PATH = /^\/api\/(logo$|yt-thumb\/|news\/pic\/|clubs\/)/;
function storable(url, type) {
  const t = type.toLowerCase();
  if (t.includes("application/json")) return true;
  if (url.pathname === "/api/seo/llms.txt") return t.startsWith("text/plain");
  if (url.pathname.startsWith("/api/seo/")) return t.startsWith("text/html") || t.startsWith("application/xml") || t.startsWith("text/xml");
  if (IMAGE_PATH.test(url.pathname)) return /^image\/(png|jpeg|webp|gif)$/.test(t.split(";")[0].trim());
  return false;
}

// For how many seconds beyond "fresh" a copy of this page may still be served.
function mayBeOld(url, opening) {
  const rule = CACHE_RULES.find(([re]) => re.test(url.pathname));
  return rule[2] ?? (opening || IMAGE_PATH.test(url.pathname) ? STALE_OK_S : SOON);
}

// How old a kept copy is, in seconds.
const ageOf = (copy) => (Date.now() - Number(copy.headers.get("x-edge-cached-at") || 0)) / 1000;

function cacheKey(url) {
  const params = [...url.searchParams.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const u = new URL(url.origin + url.pathname);
  for (const [k, v] of params) u.searchParams.append(k, v);
  return new Request(u.toString(), { method: "GET" });
}

async function lastWriteTime(store) {
  try {
    const r = await store.match(EPOCH_KEY);
    return r ? Number(await r.text()) || 0 : 0;
  } catch (e) { return 0; }
}

// An admin or agent saved something through this Worker: copies made before now are out of date here.
async function noteWrite(store) {
  try { await store.put(EPOCH_KEY, new Response(String(Date.now()), { headers: { "Cache-Control": "max-age=86400" } })); } catch (e) { /* best effort */ }
}

function withCors(request, env, copy, state, url) {
  const h = new Headers(copy.headers);
  for (const k of [...h.keys()]) if (k.startsWith("access-control-") || k === "vary" || k === "x-edge-cached-at" || k === "set-cookie") h.delete(k);
  for (const [k, v] of Object.entries(corsHeaders(request, env))) h.set(k, v);
  if (url && IMAGE_PATH.test(url.pathname)) {
    // Pictures never change at an address: let the phone keep them a week, and they can never run as a page.
    h.set("Cache-Control", "public, max-age=604800");
    h.set("Content-Security-Policy", "default-src 'none'; sandbox");
  } else if (url && url.pathname.startsWith("/api/seo/")) {
    h.set("Cache-Control", "public, max-age=300");
  } else {
    h.set("Cache-Control", "no-cache");
  }
  h.set("X-Edge-Cache", state);
  h.set("X-Content-Type-Options", "nosniff");
  return new Response(copy.body, { status: copy.status, headers: h });
}

async function fetchAndStore(request, env, url, ip, store, key, ttl = 0, shared = false) {
  const asked = Date.now(); // a copy counts from here: what an admin saves while the API is answering may not be in it
  const upstream = await fetch(toBackend(request, env, url, ip, undefined, shared));
  const type = upstream.headers.get("content-type") || "";
  const cc = (upstream.headers.get("cache-control") || "").toLowerCase();
  if (upstream.status === 404 && url.pathname.startsWith("/api/clubs/")) await store.delete(key).catch(() => {}); // the club took its photo off
  const cacheable = upstream.status === 200 && storable(url, type) && !upstream.headers.has("set-cookie")
    && !cc.includes("no-store") && !cc.includes("private");
  if (!cacheable) return { upstream, stored: null };
  const bytes = await upstream.arrayBuffer();
  if (bytes.byteLength > MAX_CACHED_BYTES) return { upstream: new Response(bytes, upstream), stored: null };
  const keep = Math.max(ERROR_OK_S, ttl + STALE_OK_S);
  const headers = new Headers({ "Content-Type": type, "x-edge-cached-at": String(asked), "Cache-Control": `max-age=${keep}` });
  const copy = new Response(bytes, { status: 200, headers });
  try { await store.put(key, copy.clone()); } catch (e) { /* a failed save must never break the page */ }
  return { upstream: null, stored: copy };
}

// A kept copy that may be shown now (fresh, or old-but-recent while a new one is fetched behind the
// scenes). These cost the API nothing, so they are answered before the flood limit is counted:
// many phones in Kenya share one address through the mobile network, and they must not use up
// each other's allowance just by reading the same tables.
// At most one background refresh per page every REFRESH_GAP_MS: kept copies skip the flood limit, so without this
// every request for an old copy (say a burst of 500 for the same table) would each start its own refresh of the API.
const REFRESH_GAP_MS = 10_000;
const lastRefresh = new Map();

async function keptCopy(request, env, ctx, url, ip, ttl, store, shared) {
  const key = cacheKey(url);
  const hit = await store.match(key).catch(() => null);
  if (!hit) return { hit: null, answer: null };
  const age = ageOf(hit);
  // An admin's save changes no picture: another picture has another address.
  const edited = !IMAGE_PATH.test(url.pathname) && Number(hit.headers.get("x-edge-cached-at") || 0) < (await lastWriteTime(store));
  if (!edited && age < ttl) return { hit, answer: withCors(request, env, hit, "HIT", url) };
  if (!edited && age < ttl + mayBeOld(url, shared)) {
    const now = Date.now();
    if (ctx && ctx.waitUntil && !(now - (lastRefresh.get(key.url) || 0) < REFRESH_GAP_MS)) {
      lastRefresh.set(key.url, now);
      if (lastRefresh.size > 2000) lastRefresh.delete(lastRefresh.keys().next().value);
      ctx.waitUntil(fetchAndStore(request, env, url, ip, store, key, ttl, shared).catch(() => {}));
    }
    return { hit, answer: withCors(request, env, hit, "STALE", url) };
  }
  return { hit, answer: null, edited };
}

async function cachedGet(request, env, url, ip, ttl, store, hit, shared) {
  const key = cacheKey(url);
  try {
    const { upstream, stored } = await fetchAndStore(request, env, url, ip, store, key, ttl, shared);
    if (stored) return withCors(request, env, stored, "MISS", url);
    if (upstream.status >= 500 && hit && ageOf(hit) < ERROR_OK_S) return withCors(request, env, hit, "STALE-ERROR", url);
    const out = new Response(upstream.body, upstream);
    scrub(out.headers);
    out.headers.set("X-Content-Type-Options", "nosniff");
    out.headers.set("X-Edge-Cache", "BYPASS");
    return out;
  } catch (e) {
    if (hit && ageOf(hit) < ERROR_OK_S) return withCors(request, env, hit, "STALE-ERROR", url);
    throw e;
  }
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const ip = request.headers.get("CF-Connecting-IP") || "";
    const viaSite = url.pathname.startsWith(`${SITE}/api/`);
    if (viaSite) {
      url.pathname = url.pathname.slice(SITE.length);
      request = anonymous(request);
      // The search-engine pages have addresses of their own on the website, and one is enough.
      if (!freshSeconds(request, url) || url.pathname.startsWith("/api/seo/")) return reply(request, env, 404, "Not found.");
    }
    const path = plainPath(url);
    if (path === null || !url.pathname.startsWith("/api/")) return new Response("Not found", { status: 404 });
    if (!env.BACKEND_URL || !env.EDGE_KEY) return reply(request, env, 503, "The app is being set up. Try again shortly.");

    if (url.pathname.startsWith(CALLBACK_PREFIX)) return handleCallback(request, env, url);

    if (!["GET", "HEAD", "POST", "DELETE", "OPTIONS"].includes(request.method)) return reply(request, env, 405, "Not allowed.");

    // Cheapest checks first: flood limits, then the human check, so bad traffic never costs Render anything.
    if (request.method === "POST" && LOGIN_PATHS.has(path)) {
      if (await limited(env.RL_LOGIN, ipKey(ip))) return reply(request, env, 429, "Too many login attempts. Wait a minute and try again.", { "Retry-After": "60" });
      if (!(await turnstileOk(request, env, ip))) return reply(request, env, 403, "Please complete the human check and try again.");
    } else if (request.method === "POST" && path === "/api/shop/orders") {
      if (await limited(env.RL_ORDER, ipKey(ip))) return reply(request, env, 429, "Too many orders from this connection. Wait a minute and try again.", { "Retry-After": "60" });
      if (!(await turnstileOk(request, env, ip))) return reply(request, env, 403, "Please complete the human check and try again.");
    }
    // Search-engine pages are the same for everybody, so options, cookies and logins are left out. With ?x=1 or a cookie
    // the kept copy was skipped, the API had to draw the page again (up to half a second), and nothing counted that.
    const seoPage = request.method === "GET" && url.pathname.startsWith("/api/seo/");
    if (seoPage) {
      url.search = "";
      request = anonymous(request);
    }
    const shared = viaSite || seoPage; // these came through Vercel
    // A copy kept here is answered first: it costs the API nothing, so it is not counted below.
    const store = globalThis.caches && globalThis.caches.default;
    const ttl = store ? freshSeconds(request, url) : 0;
    const known = ttl ? await keptCopy(request, env, ctx, url, ip, ttl, store, shared) : null;
    if (known && known.answer) return known.answer;

    // Everything that reaches the API is counted. Search-engine pages and the website's /api/ arrive through Vercel (a few
    // addresses for everybody), so each has a limit of its own, far above what crawlers and fans need; the app comes here
    // directly when that is used up. A browser's question (OPTIONS) whether it may send a request is counted apart.
    const asks = request.method === "OPTIONS" ? "ask:" : "";
    if (shared ? await limited(env.RL_SEO, (viaSite ? "site:" : "") + ipKey(ip)) : await limited(env.RL_API, asks + ipKey(ip))) {
      // Rather the last copy than nothing: in Kenya's mobile networks many phones share one address. But no live score, and
      // no data for the website's way in: the app then asks here directly and gets the current answer.
      const { hit, edited } = known || {};
      if (hit && (IMAGE_PATH.test(url.pathname) || (!viaSite && !edited && mayBeOld(url, shared) && ageOf(hit) < ttl + STALE_OK_S))) return withCors(request, env, hit, "STALE", url);
      return reply(request, env, 429, "Too many requests. Slow down and try again shortly.", { "Retry-After": "60" });
    }

    if (ttl) {
      const answer = await cachedGet(request, env, url, ip, ttl, store, known.hit, shared);
      // Under the website's own name only data and plain pictures go out, never something a browser could run as a page.
      return viaSite && !storable(url, answer.headers.get("content-type") || "") ? reply(request, env, 404, "Not found.") : answer;
    }

    const hasBody = request.method === "POST" || request.method === "DELETE";
    const body = hasBody ? await readBody(request, bodyLimit(request, url)) : undefined;
    if (body === null) return reply(request, env, 413, "That upload is too large.");
    const upstream = await fetch(toBackend(request, env, url, ip, body));
    if (store && request.method !== "GET" && request.method !== "HEAD" && request.method !== "OPTIONS"
        && upstream.status < 400 && (url.pathname.startsWith("/api/admin/") || url.pathname.startsWith("/api/agent/") || upstream.headers.has("x-edge-refresh"))) {
      await noteWrite(store); // so an admin's own change is not hidden behind a copy made a moment ago; or a game's full time
    }
    const out = new Response(upstream.body, upstream);
    scrub(out.headers);
    out.headers.delete("x-edge-refresh");
    out.headers.set("X-Content-Type-Options", "nosniff");
    return out;
  },

  async scheduled(event, env, ctx) {
    ctx.waitUntil(retryPending(env, event.scheduledTime || Date.now()));
  },
};

export { retryPending, handleCallback, freshSeconds, ipKey, scrub, PENDING_KEY };
