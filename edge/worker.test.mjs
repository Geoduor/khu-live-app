// Run: node worker.test.mjs   (no install needed; Safaricom, Turnstile and the API are simulated)
import worker, { retryPending } from "./worker.js";

let fails = 0;
const check = (label, ok, detail = "") => { console.log(`  [${ok ? "PASS" : "FAIL"}] ${label}${detail ? " — " + detail : ""}`); if (!ok) fails++; };

const kvStore = new Map();
const savedReports = () => [...kvStore.keys()].filter((k) => k.startsWith("cb:")).length;
let listCalls = 0;
const RETRY = {
  async put(k, v) { kvStore.set(k, v); }, async get(k) { return kvStore.has(k) ? kvStore.get(k) : null; }, async delete(k) { kvStore.delete(k); },
  async list({ prefix }) { listCalls++; return { keys: [...kvStore.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) }; },
};
const counter = (limit) => { const seen = new Map(); return { async limit({ key }) { const n = (seen.get(key) || 0) + 1; seen.set(key, n); return { success: n <= limit }; } }; };
const mkEnv = (extra = {}) => ({ BACKEND_URL: "https://api.test", EDGE_KEY: "edge-key", CALLBACK_SECRET: "cb-secret", ALLOWED_ORIGINS: "https://app.test",
  RETRY, RL_LOGIN: counter(3), RL_ORDER: counter(2), RL_API: counter(10), ...extra });

let backendUp = true, turnstileOk = true;
const log = [];
globalThis.fetch = async (input, init) => {
  const req = input instanceof Request ? input : new Request(input, init);
  const u = new URL(req.url);
  if (u.host === "challenges.cloudflare.com") return new Response(JSON.stringify({ success: turnstileOk }));
  log.push({ path: u.pathname, key: req.headers.get("x-edge-key"), ip: req.headers.get("x-edge-client-ip"), fwd: req.headers.get("x-forwarded-for"), spoof: req.headers.get("x-edge-fake") });
  if (!backendUp) throw new Error("Render is restarting");
  return new Response(JSON.stringify({ ok: true }), { status: 200 });
};
const call = (env, path, { method = "GET", ip = "1.2.3.4", headers = {}, body } = {}) =>
  worker.fetch(new Request("https://edge.test" + path, { method, headers: { "CF-Connecting-IP": ip, ...headers }, body }), env);

console.log("Normal traffic");
let r = await call(mkEnv(), "/api/leagues");
check("a normal request reaches the API", r.status === 200);
check("the API is told the real visitor address and the secret key", log.at(-1).ip === "1.2.3.4" && log.at(-1).key === "edge-key");
r = await call(mkEnv(), "/api/leagues", { headers: { "x-edge-key": "forged", "x-edge-client-ip": "6.6.6.6", "x-forwarded-for": "7.7.7.7", "x-edge-fake": "1" } });
check("a visitor cannot forge the Worker's headers", log.at(-1).key === "edge-key" && log.at(-1).ip === "1.2.3.4" && log.at(-1).fwd === null && log.at(-1).spoof === null);
await call(mkEnv(), "/api/analytics/hit", { method: "POST", body: JSON.stringify({ view: "home" }), headers: { "Content-Type": "application/json" } });
check("visitor counting (POST /api/analytics/hit) reaches the API through the Worker", log.at(-1).path === "/api/analytics/hit" && log.at(-1).key === "edge-key" && log.at(-1).ip === "1.2.3.4");
check("anything outside /api is refused", (await call(mkEnv(), "/secret")).status === 404);
check("odd methods are refused", (await call(mkEnv(), "/api/leagues", { method: "PUT" })).status === 405);

console.log("Floods and password guessing");
let env = mkEnv();
let codes = [];
for (let i = 0; i < 5; i++) codes.push((await call(env, "/api/admin/login", { method: "POST", body: "{}" })).status);
check("login attempts are cut off after 3 a minute, before reaching the API", JSON.stringify(codes) === JSON.stringify([200, 200, 200, 429, 429]), codes.join(","));
const before = log.length;
await call(env, "/api/agent/login", { method: "POST", body: "{}", ip: "1.2.3.4" });
check("a blocked visitor costs the API nothing", log.length === before);
r = await call(env, "/api/admin/login", { method: "POST", body: "{}", ip: "5.5.5.5" });
check("other visitors are not affected", r.status === 200);
r = await call(mkEnv(), "/api/admin/login", { method: "POST", body: "{}", ip: "9.9.9.9" }); 
env = mkEnv(); codes = [];
for (let i = 0; i < 4; i++) codes.push((await call(env, "/api/shop/orders", { method: "POST", body: "{}" })).status);
check("shop orders are cut off after 2 a minute", JSON.stringify(codes) === JSON.stringify([200, 200, 429, 429]), codes.join(","));
env = mkEnv(); codes = [];
for (let i = 0; i < 12; i++) codes.push((await call(env, "/api/standings/all")).status);
check("general floods are cut off", codes.filter((c) => c === 429).length === 2, codes.join(","));
r = await call(env, "/api/standings/all", { headers: { Origin: "https://app.test" } });
check("blocked replies still carry CORS so the app can show the message", r.status === 429 && r.headers.get("access-control-allow-origin") === "https://app.test");
r = await call(env, "/api/standings/all", { headers: { Origin: "https://evil.test" } });
check("other websites get no CORS permission", r.headers.get("access-control-allow-origin") === null);

console.log("Written another way, a login is still a login");
{
  // To the API %6e is the letter n and %2F a slash. Each of these reached the login or the checkout, and none was counted.
  const disguised = ["/api/admin/logi%6e", "/api/%61gent/login", "/api/admin%2Flogin", "/api//admin/login", "/api/admin/%6C%6F%67%69%6E", "/api/agent/log%69n"];
  for (const p of disguised) {
    const env = mkEnv(), codes = [];
    for (let i = 0; i < 4; i += 1) codes.push((await call(env, p, { method: "POST", body: "{}" })).status);
    check(p + " is counted as a login", codes.join() === "200,200,200,429", codes.join(","));
  }
  const env = mkEnv(), mixed = [];
  for (const p of ["/api/admin/login", ...disguised.slice(0, 3)]) mixed.push((await call(env, p, { method: "POST", body: "{}" })).status);
  check("changing the spelling does not start a new count", mixed.join() === "200,200,200,429", mixed.join(","));
  const orders = [], shop = mkEnv();
  for (const p of ["/api/shop/order%73", "/api/shop%2Forders", "/api/shop/orders"]) orders.push((await call(shop, p, { method: "POST", body: "{}" })).status);
  check("the same for shop orders", orders.join() === "200,200,429", orders.join(","));
  const human = mkEnv({ TURNSTILE_SECRET: "ts", RL_LOGIN: counter(99), RL_ORDER: counter(99) }), asked = [];
  for (const p of [...disguised, "/api/shop/order%73"]) asked.push((await call(human, p, { method: "POST", body: "{}" })).status);
  check("no spelling skips the human check", asked.every((c) => c === 403), asked.join(","));
  check("an address that cannot be read is refused", (await call(mkEnv(), "/api/admin/login%ff", { method: "POST", body: "{}" })).status === 404);
  const key = "/api/admin/fixtures/PLM%7Cbutali%2Fsikh%20union%7Cwazalendo%7C2026-01-10";
  r = await call(mkEnv(), key, { method: "DELETE", headers: { "x-admin-token": "t" } });
  check("a slash in a team's name still reaches the API as it was written", r.status === 200 && log.at(-1).path === key);
}

console.log("Big uploads");
{
  const send = (path, kb, headers = {}) => call(mkEnv(), path, { method: "POST", body: "x".repeat(kb * 1024), headers });
  check("a stranger cannot send more than 128 KB", (await send("/api/push/subscribe", 127)).status === 200 && (await send("/api/push/subscribe", 129)).status === 413);
  check("...nor 1 MB to a staff address without an admin login", (await send("/api/admin/results/add", 1000)).status === 200 && (await send("/api/admin/restore", 1025)).status === 413);
  check("a club with its key can send a photo, somebody without one cannot", (await send("/api/club/photo", 1000, { "x-club-key": "k" })).status === 200 && (await send("/api/club/photo", 129)).status === 413 && (await send("/api/club/photo", 1025, { "x-club-key": "k" })).status === 413);
  check("an admin can still send a backup", (await send("/api/admin/restore", 20 * 1024, { "x-admin-token": "t" })).status === 200);
  check("...of 25 MB at most", (await send("/api/admin/restore", 25 * 1024 + 1, { "x-admin-token": "t" })).status === 413);
  let read = 0;
  const endless = new ReadableStream({ pull(c) { read += 1; c.enqueue(new Uint8Array(64 * 1024)); } });
  r = await worker.fetch(new Request("https://edge.test/api/push/subscribe", { method: "POST", body: endless, duplex: "half", headers: { "CF-Connecting-IP": "1.2.3.4" } }), mkEnv());
  check("an upload that never says its size is cut off, not read to the end", r.status === 413 && read < 10, `${read} pieces of 64 KB read`);
}

console.log("Human check (Turnstile)");
env = mkEnv({ TURNSTILE_SECRET: "ts-secret" });
check("login without a token is refused", (await call(env, "/api/admin/login", { method: "POST", body: "{}" })).status === 403);
check("login with a good token passes", (await call(mkEnv({ TURNSTILE_SECRET: "ts" }), "/api/admin/login", { method: "POST", body: "{}", headers: { "x-turnstile-token": "tok" } })).status === 200);
turnstileOk = false;
check("login with a failed token is refused", (await call(mkEnv({ TURNSTILE_SECRET: "ts" }), "/api/admin/login", { method: "POST", body: "{}", headers: { "x-turnstile-token": "bad" } })).status === 403);
check("orders also need the human check", (await call(mkEnv({ TURNSTILE_SECRET: "ts" }), "/api/shop/orders", { method: "POST", body: "{}", headers: { "x-turnstile-token": "bad" } })).status === 403);
turnstileOk = true;
check("normal browsing never needs it", (await call(mkEnv({ TURNSTILE_SECRET: "ts" }), "/api/leagues")).status === 200);

console.log("M-Pesa callback");
const cbBody = JSON.stringify({ Body: { stkCallback: { CheckoutRequestID: "ws_CO_1", ResultCode: 0 } } });
r = await call(mkEnv(), "/api/shop/mpesa/callback/wrong", { method: "POST", body: cbBody });
check("a wrong secret is refused", r.status === 404);
kvStore.clear();
r = await call(mkEnv(), "/api/shop/mpesa/callback/cb-secret", { method: "POST", body: cbBody });
check("Safaricom gets its acknowledgement and the API gets the report", r.status === 200 && log.at(-1).path === "/api/shop/mpesa/callback/cb-secret" && kvStore.size === 0);
backendUp = false;
r = await call(mkEnv(), "/api/shop/mpesa/callback/cb-secret", { method: "POST", body: cbBody });
check("when Render is down Safaricom is still answered and the report is saved", r.status === 200 && savedReports() === 1);
const res1 = await retryPending(mkEnv());
check("still down: the saved report is kept", savedReports() === 1 && res1.delivered === 0);
backendUp = true;
const res2 = await retryPending(mkEnv());
check("Render is back: the saved report is delivered and removed", kvStore.size === 0 && res2.delivered === 1 && log.at(-1).path === "/api/shop/mpesa/callback/cb-secret");
{
  // KV list is capped at 1,000 a day on the free plan: the job must not list when nothing is waiting.
  const NOT_SWEEP = 1_800_000_060_000; // a minute that is not on the 30-minute sweep
  kvStore.clear(); listCalls = 0;
  for (let i = 0; i < 100; i++) await retryPending(mkEnv(), NOT_SWEEP);
  check("nothing waiting: 100 runs make no KV list calls", listCalls === 0, `${listCalls} list calls`);
  const sweepRes = await retryPending(mkEnv(), 1_800_000_000_000 - (1_800_000_000_000 % (30 * 60000)));
  check("the 30-minute sweep still lists", listCalls === 1 && sweepRes.listed);
  kvStore.set("cb:" + Date.now() + ":stranded", cbBody); listCalls = 0;
  const strandedRes = await retryPending(mkEnv(), 1_800_000_000_000 - (1_800_000_000_000 % (30 * 60000)));
  check("a report saved without the flag is still delivered by the sweep", strandedRes.delivered === 1 && kvStore.size === 0);
  backendUp = false;
  await call(mkEnv(), "/api/shop/mpesa/callback/cb-secret", { method: "POST", body: cbBody });
  check("saving a report sets the waiting flag", kvStore.has("pending") && kvStore.size === 2);
  backendUp = true; listCalls = 0;
  const flagRes = await retryPending(mkEnv(), Date.now() + 60000);
  check("the flag makes the next run list and deliver, then the flag is cleared", listCalls === 1 && flagRes.delivered === 1 && kvStore.size === 0);
  const throwing = { ...RETRY, async get(k) { return "1"; }, async list() { throw new Error("429 daily limit"); } };
  check("a refused list call does not crash the job", (await retryPending(mkEnv({ RETRY: throwing }), NOT_SWEEP)).listed === false);
}
check("callbacks skip the flood limits (Safaricom must always get through)", (await call(mkEnv({ RL_API: counter(0) }), "/api/shop/mpesa/callback/cb-secret", { method: "POST", body: cbBody })).status === 200);

console.log("Short-lived cache for public pages");
const store = new Map();
globalThis.caches = { default: {
  async match(req) { const k = typeof req === "string" ? req : req.url; const v = store.get(k); return v ? v.clone() : undefined; },
  async put(req, res) { const k = typeof req === "string" ? req : req.url; store.set(k, res.clone()); }, async delete(req) { return store.delete(req.url); },
} };
let clock = 1_800_000_000_000; const realNow = Date.now; Date.now = () => clock;
let hits = {}, version = 1, apiDown = false, nextStatus = 200, nextHeaders = {};
globalThis.fetch = async (input, init) => {
  const req = input instanceof Request ? input : new Request(input, init);
  const u = new URL(req.url);
  hits[u.pathname] = (hits[u.pathname] || 0) + 1;
  if (apiDown) throw new Error("Render is down");
  return new Response(JSON.stringify({ v: version }), { status: nextStatus, headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "https://app.test", ...nextHeaders } });
};
const pending = [];
const ctx = { waitUntil: (p) => pending.push(p) };
const get = (path, headers = {}) => worker.fetch(new Request("https://edge.test" + path, { headers: { "CF-Connecting-IP": "1.1.1.1", ...headers } }), cenv, ctx);
const cenv = mkEnv({ RL_API: counter(1000) });
const state = (r) => r.headers.get("x-edge-cache");

let c1 = await get("/api/standings/all", { Origin: "https://app.test" });
check("first visit goes to the API and is kept", state(c1) === "MISS" && hits["/api/standings/all"] === 1);
let c2 = await get("/api/standings/all", { Origin: "https://app.test" });
check("second visit is served from the cache, the API is not asked", state(c2) === "HIT" && hits["/api/standings/all"] === 1 && (await c2.json()).v === 1);
let c3 = await get("/api/standings/all", { Origin: "https://evil.test" });
check("another website still gets no CORS permission from a cached copy", state(c3) === "HIT" && c3.headers.get("access-control-allow-origin") === null);
c2 = await get("/api/standings/all", { Origin: "https://app.test" });
check("our app gets its CORS permission on a cached copy", c2.headers.get("access-control-allow-origin") === "https://app.test" && c2.headers.get("vary") === "Origin");
await get("/api/team?name=a&x=1"); const k2 = await get("/api/team?x=1&name=a");
check("same page with the options in another order shares one copy", state(k2) === "HIT" && hits["/api/team"] === 1);
await get("/api/team?name=b");
check("a different question is a different copy", hits["/api/team"] === 2);

await get("/api/seo/leagues/premier-league-men"); const seo2 = await get("/api/seo/leagues/premier-league-men");
check("search-engine pages are kept at the edge", state(seo2) === "HIT" && hits["/api/seo/leagues/premier-league-men"] === 1);
for (const p of ["/api/seo/tournaments", "/api/seo/tournaments/nyota-hockey-fest-2026", "/api/seo/results", "/api/seo/fixtures", "/api/news", "/api/on-this-day", "/api/search/index", "/api/predict/games", "/api/whatif/super_league_men", "/api/roundups/latest", "/api/highlights/latest"]) {
  await get(p); check(p + " is kept at the edge", state(await get(p)) === "HIT" && hits[p] === 1);
}
await get("/api/seo/sitemap.xml"); check("the sitemap is kept at the edge", state(await get("/api/seo/sitemap.xml")) === "HIT");
check("odd search-engine addresses are not cached", state(await get("/api/seo/leagues/" + "x".repeat(120))) !== "HIT"
  && state(await get("/api/seo/leagues/" + "x".repeat(120))) !== "HIT");
{
  const tight = mkEnv({ RL_API: counter(1) });
  const codes = [];
  for (let i = 0; i < 4; i += 1) codes.push((await call(tight, "/api/seo/teams/x" + i, { ip: "76.76.21.21" })).status);
  check("crawlers arriving through Vercel's one address are not flood-limited on search-engine pages", codes.every((c) => c === 200), codes.join(","));
  const codes2 = [];
  for (let i = 0; i < 3; i += 1) codes2.push((await call(tight, "/api/health", { ip: "76.76.21.21" })).status);
  check("...but the rest of the API still is", codes2.includes(429), codes2.join(","));
}

{
  // One address can ask for as many search-engine pages as it likes only as long as they come from the copies kept here.
  const env = mkEnv({ RL_SEO: counter(2) }), page = "/api/seo/leagues/premier-league-women";
  const ask = (path, headers = {}) => worker.fetch(new Request("https://edge.test" + path, { headers: { "CF-Connecting-IP": "9.9.9.9", ...headers } }), env, ctx);
  const codes = [(await ask(page)).status];
  for (let i = 0; i < 20; i += 1) codes.push((await ask(`${page}?x=${i}`)).status);
  for (const h of ["cookie", "authorization", "x-admin-token", "x-push-key"]) codes.push((await ask(page, { [h]: "made-up" })).status);
  codes.push((await ask(`${page}?${"y".repeat(300)}`)).status);
  check("no made-up option, cookie or login makes the API draw a search-engine page again", hits[page] === 1 && codes.every((c) => c === 200), `${hits[page]} for ${codes.length} requests`);
  const made = [];
  for (let i = 0; i < 4; i += 1) made.push((await ask("/api/seo/teams/nobody" + i)).status);
  check("pages the API does have to draw are counted", made.join() === "200,429,429,429", made.join(","));
  const seen = [], real = globalThis.fetch;
  globalThis.fetch = async (input, init) => { const q = new Request(input, init); seen.push([new URL(q.url).search, q.headers.get("cookie"), q.headers.get("x-edge-client-ip")]); return real(q); };
  await ask("/api/seo/news?x=1", { cookie: "_ga=1", "CF-Connecting-IP": "9.9.9.8" }); globalThis.fetch = real;
  check("...and the API sees neither the option nor the cookie", seen.length === 1 && seen[0].join() === ",,9.9.9.8", JSON.stringify(seen));
}
{
  const env = mkEnv({ RL_API: counter(2) }), codes = [];
  for (let i = 0; i < 4; i += 1) codes.push((await call(env, "/api/votes", { method: "OPTIONS" })).status);
  check("a browser's question before a request is counted too, apart from the requests", codes.join() === "200,200,429,429" && (await call(env, "/api/health")).status === 200, codes.join(","));
}

{
  // khulive.co.ke/api/... comes in as /site/api/... through Vercel's few addresses.
  const env = mkEnv({ RL_SEO: counter(3), RL_API: counter(3) });
  const ask = (path, init = {}) => worker.fetch(new Request("https://edge.test" + path, { ...init, headers: { "CF-Connecting-IP": "76.76.21.9", ...init.headers } }), env, ctx);
  const n = () => Object.values(hits).reduce((a, b) => a + b, 0);
  await get("/api/teams/all");
  check("the website's way in and the direct one share one copy", state(await ask("/site/api/teams/all")) === "HIT" && hits["/api/teams/all"] === 1);
  let before = n(); const refused = [];
  for (const [path, init] of [
    ["/site/api/admin/results/list"], ["/site/api/agent/me"], ["/site/api/shop/stores"], ["/site/api/shop/orders/123"], ["/site/api/health"], ["/site/api/ground"],
    ["/site/api/push/favorites"], ["/site/api/players/0123456789ab/photo"], ["/site/api/seo/teams/butali"], ["/site/api/%61dmin/results/list"], ["/site/site/api/leagues"],
    ["/site/api/admin/login", { method: "POST", body: "{}" }], ["/site/api/shop/orders", { method: "POST", body: "{}" }], ["/site/api/votes", { method: "POST", body: "{}" }],
    ["/site/api/leagues", { method: "POST", body: "{}" }], ["/site/api/leagues", { method: "DELETE" }], ["/site/api/leagues", { method: "OPTIONS" }],
    ["/site/api/shop/mpesa/callback/cb-secret", { method: "POST", body: "{}" }],
  ]) refused.push([path, (await ask(path, init)).status]);
  check("only reading what is kept for everybody comes through the website, nothing else reaches the API", refused.every(([, c]) => c === 404) && n() === before, refused.filter(([, c]) => c !== 404).join(" "));
  const seen = [], real = globalThis.fetch;
  globalThis.fetch = async (input, init) => { const q = new Request(input, init); seen.push([new URL(q.url).pathname, ...["x-edge-shared", "cookie", "x-admin-token", "x-forwarded-for"].map((h) => q.headers.get(h))]); return real(q); };
  const first = await ask("/site/api/seasons", { headers: { cookie: "_ga=1", "x-admin-token": "t", "x-forwarded-for": "5.5.5.5" } });
  check("...without the visitor's cookie, login or a made-up address", state(first) === "MISS" && JSON.stringify(seen) === '[["/api/seasons","1",null,null,null]]', JSON.stringify(seen));
  await get("/api/seasons?direct=1", { "x-edge-shared": "1" }); await get("/api/health", { "x-edge-shared": "1" }); globalThis.fetch = real;
  check("the API learns who came through the website's few addresses, and nobody else can say so", seen.slice(1).map((x) => x.slice(0, 2).join()).join(" ") === "/api/seasons, /api/health,", JSON.stringify(seen));
  const codes = [];
  for (const p of ["/site/api/team?name=s1", "/site/api/team?name=s2", "/site/api/team?name=s3", "/site/api/teams/all"]) codes.push((await ask(p)).status);
  check("what the API has to answer is counted for the website, copies are not", codes.join() === "200,200,429,200", codes.join(","));
  check("...apart from the search-engine pages and from the direct way in, which the app then takes", (await ask("/api/seo/teams/apart")).status === 200 && (await ask("/api/team?name=s3")).status === 200);
}

for (const [path, headers, why] of [
  ["/api/admin/results/list", {}, "admin pages"], ["/api/agent/me", {}, "agent pages"], ["/api/shop/orders/123", {}, "orders"],
  ["/api/shop/stores", {}, "the shop"], ["/api/push/favorites", {}, "push"], ["/api/health", {}, "the health check"],
  ["/api/standings/all", { "x-admin-token": "t" }, "a request carrying a login token"],
  ["/api/standings/all", { Authorization: "Bearer x" }, "a request carrying an Authorization header"],
  ["/api/ground", { "x-score-key": "k" }, "a game whose score is entered at the ground"], ["/api/live", { "x-score-key": "k" }, "a request carrying the key of such a game"],
  ["/api/club", { "x-club-key": "k" }, "the page a club keeps itself"], ["/api/team", { "x-club-key": "k" }, "a request carrying a club's key"], ["/api/club/waiting", {}, "a photo that waits for the admin"],
  ["/api/predict", { "x-player": "p" }, "somebody's predictions"], ["/api/predict/groups/K7M2QX", {}, "a group of friends"], ["/api/predict/games", { "x-player": "p" }, "a request carrying a player's number"],
]) {
  const b = hits[path] || 0; const r = await get(path, headers); const r2 = await get(path, headers);
  check(`never cached: ${why}`, state(r) === null && state(r2) === null && hits[path] === b + 2);
}
const bp = hits["/api/leagues"] || 0;
await worker.fetch(new Request("https://edge.test/api/leagues", { method: "POST", headers: { "CF-Connecting-IP": "1.1.1.1" }, body: "{}" }), cenv, ctx);
check("POST requests are never answered from the cache", hits["/api/leagues"] === bp + 1 && state(await get("/api/leagues")) === "MISS");

await get("/api/stats?old=1"); for (const p of ["/api/results", "/api/fixtures", "/api/standings/plm", "/api/team?name=old"]) await get(p);
clock += 10 * 60_000; version = 2;
let s1 = await get("/site/api/stats?old=1");
check("opening a page: an old copy is shown at once while a fresh one is fetched behind the scenes", state(s1) === "STALE" && (await s1.json()).v === 1);
await Promise.all(pending.splice(0));
let s2 = await get("/site/api/stats?old=1");
check("the next visitor gets the refreshed copy", state(s2) === "HIT" && (await s2.json()).v === 2);
const opened = await Promise.all(["/api/results", "/api/fixtures", "/api/standings/plm", "/api/team?name=old"].map((p) => get("/site" + p)));
check("...but never old results, fixtures, tables or teams", opened.every((r) => state(r) === "MISS") && (await opened[0].json()).v === 2, opened.map(state).join(","));
clock += 44_000; version = 21;
s2 = await get("/api/results");
check("looking again: a copy just past its time is shown while a fresh one is fetched", state(s2) === "STALE" && (await s2.json()).v === 2);
await Promise.all(pending.splice(0));
check("...and kept from then on", state(await get("/api/results")) === "HIT");
clock += 46_000; version = 22;
s2 = await get("/api/results");
check("results are never older than the 45 seconds between two looks of the app, so one just shown cannot disappear", state(s2) === "MISS" && (await s2.json()).v === 22);

clock += 3 * 60_000;
version = 3; await get("/api/live"); clock += 20_000; // live: 15s
const t0 = clock;
let live = await get("/api/live");
check("live scores: an old copy is never shown — refetched straight away", state(live) === "MISS" && (await live.json()).v === 3);
version = 31; clock += 4_000;
check("live scores: a copy under 10 s old is reused", state(await get("/api/live")) === "HIT");
clock += 90_000;
const tl = await get("/api/tournaments/fih-youth");
check("tournament page 90 s later: fetched fresh, not an old copy", state(tl) === "MISS" && (await tl.json()).v === 31);
clock += 6_000;
check("tournament page: copy older than 5 s is refetched (no stale serving)", state(await get("/api/tournaments/fih-youth")) === "MISS");
clock += 30_000;
check("match centre: no stale serving either", state(await get("/api/tournaments/fih-youth/match/m1")) === "MISS" && (clock += 30_000, state(await get("/api/tournaments/fih-youth/match/m1"))) === "MISS");
clock = t0; // put the test clock back for the checks below
await Promise.all(pending.splice(0));
clock += 35 * 60_000; // 35 minutes later: past the serve-and-refresh window, too old to show before refreshing
apiDown = true;
let e1 = await get("/api/standings/all");
check("API down: a recent copy is shown instead of an error", e1.status === 200 && state(e1) === "STALE-ERROR");
apiDown = false; nextStatus = 500;
let e2 = await get("/api/standings/all");
check("API answers 500: the copy is shown instead", e2.status === 200 && state(e2) === "STALE-ERROR");
nextStatus = 200;
clock += 2 * 3600_000; apiDown = true;
let threw = false; try { await get("/api/standings/all"); } catch (e) { threw = true; }
check("API down for hours: a very old copy is NOT shown", threw);
apiDown = false;

nextStatus = 404; const nf = await get("/api/team?name=nobody");
const nfCount = hits["/api/team"]; await get("/api/team?name=nobody");
check("errors from the API (404) are passed on and never cached", nf.status === 404 && state(nf) === "BYPASS" && hits["/api/team"] === nfCount + 1);
nextStatus = 200; nextHeaders = { "Cache-Control": "no-store" };
await get("/api/results"); const rc = hits["/api/results"]; await get("/api/results");
check("anything the API marks no-store is respected", hits["/api/results"] === rc + 1);
nextHeaders = {};

await get("/api/fixtures"); await get("/api/fixtures");
const fb = hits["/api/fixtures"]; clock += 1000; version = 9;
await worker.fetch(new Request("https://edge.test/api/admin/match-corrections/set", { method: "POST", headers: { "CF-Connecting-IP": "2.2.2.2", "x-admin-token": "t" }, body: "{}" }), cenv, ctx);
let af = await get("/api/fixtures");
check("after an admin saves something the next visit sees it (no waiting for the copy to expire)", state(af) === "MISS" && hits["/api/fixtures"] === fb + 1 && (await af.json()).v === 9);
nextStatus = 403;
await worker.fetch(new Request("https://edge.test/api/admin/results/set", { method: "POST", headers: { "CF-Connecting-IP": "2.2.2.2" }, body: "{}" }), cenv, ctx);
nextStatus = 200; clock += 1000;
check("a refused admin attempt does not throw the cache away", state(await get("/api/fixtures")) === "HIT");
{
  const step = () => worker.fetch(new Request("https://edge.test/api/ground", { method: "POST", headers: { "CF-Connecting-IP": "3.3.3.3", "x-score-key": "k" }, body: "{}" }), cenv, ctx);
  clock += 1000; await step(); clock += 1000;
  check("a goal entered at a ground leaves the copies alone", state(await get("/api/fixtures")) === "HIT");
  nextHeaders = { "X-Edge-Refresh": "1" }; const over = await step(); nextHeaders = {}; clock += 1000;
  check("full time there: the next visit gets the new result and table", state(await get("/api/fixtures")) === "MISS" && !over.headers.has("x-edge-refresh"));
}
{
  // The API is asked, an admin saves, and only then the answer comes: it may be from before.
  const real = globalThis.fetch, save = () => worker.fetch(new Request("https://edge.test/api/admin/results/add", { method: "POST", headers: { "CF-Connecting-IP": "2.2.2.2", "x-admin-token": "t" }, body: "{}" }), cenv, ctx);
  let answer; globalThis.fetch = (input, init) => (new URL(input.url).pathname === "/api/leagues" ? new Promise((ok) => { answer = () => ok(real(input, init)); }) : real(input, init));
  const slow = get("/api/leagues?slow=1"); while (!answer) await new Promise((ok) => setTimeout(ok, 1));
  clock += 1000; await save(); clock += 1000; answer(); await slow; globalThis.fetch = real;
  check("an answer that was on its way while an admin saved is not kept as the new one", state(await get("/api/leagues?slow=1")) === "MISS");
}

console.log("Pages, pictures and the shared-address allowance");
{
  // The fake API so far only spoke JSON; the real search-engine pages are HTML, the sitemap XML, crests PNG.
  const bodies = { "/api/seo/teams/butali": ["<!doctype html><h1>Butali</h1>", "text/html; charset=utf-8"],
    "/api/seo/sitemap.xml": ["<?xml version='1.0'?><urlset/>", "application/xml"],
    "/api/seo/llms.txt": ["# KHU Live\n", "text/plain; charset=utf-8"], "/api/seo/teams/plain": ["not html", "text/plain"],
    "/api/logo": ["PNGDATA", "image/png"], "/api/news/pic/4746-0a1b2c3d-small.webp": ["WEBPDATA", "image/webp"], "/api/yt-thumb/abcdefghijk.jpg": ["JPEGDATA", "image/jpeg"], "/api/clubs/0a1b2c3d4e5f/photo": ["WEBPDATA", "image/webp"],
    "/api/yt-thumb/svgsvgsvgsv.jpg": ["<svg onload=alert(1)>", "image/svg+xml"], "/api/team": ["<script>alert(1)</script>", "text/html"] };
  const realFetch = globalThis.fetch; const seen = {};
  globalThis.fetch = async (input, init) => {
    const req = input instanceof Request ? input : new Request(input, init);
    const u = new URL(req.url); seen[u.pathname] = (seen[u.pathname] || 0) + 1;
    const b = bodies[u.pathname];
    if (b) return new Response(b[0], { status: b[2] || 200, headers: { "Content-Type": b[1], "Cache-Control": "public, max-age=86400", "Content-Security-Policy": "default-src 'none'; sandbox" } });
    return realFetch(input, init);
  };
  await get("/api/seo/llms.txt"); const llms2 = await get("/api/seo/llms.txt");
  check("llms.txt is kept at the edge", state(llms2) === "HIT" && seen["/api/seo/llms.txt"] === 1);
  await get("/api/seo/teams/plain"); check("plain text is kept only for llms.txt", state(await get("/api/seo/teams/plain")) !== "HIT");
  await get("/api/seo/teams/butali"); const h2 = await get("/api/seo/teams/butali");
  check("a real HTML search-engine page is kept at the edge", state(h2) === "HIT" && seen["/api/seo/teams/butali"] === 1 && (await h2.text()).includes("<h1>Butali</h1>"));
  check("...served as HTML, and the browser may reuse it briefly", h2.headers.get("content-type").startsWith("text/html") && h2.headers.get("cache-control") === "public, max-age=300");
  await get("/api/seo/sitemap.xml?v=x"); const x2 = await get("/api/seo/sitemap.xml?v=x");
  check("the real XML sitemap is kept at the edge", state(x2) === "HIT" && x2.headers.get("content-type") === "application/xml");
  await get("/api/logo?url=https%3A%2F%2Fwww.kenyahockeyunion.org%2Fa.png"); const l2 = await get("/api/logo?url=https%3A%2F%2Fwww.kenyahockeyunion.org%2Fa.png");
  check("team crests are kept at the edge", state(l2) === "HIT" && seen["/api/logo"] === 1 && (await l2.text()) === "PNGDATA");
  check("...and the phone keeps them a week, unable to run as a page",
    l2.headers.get("cache-control") === "public, max-age=604800" && l2.headers.get("content-security-policy").includes("sandbox") && l2.headers.get("x-content-type-options") === "nosniff");
  const day0 = clock; await get("/site/api/news/pic/4746-0a1b2c3d-small.webp"); clock += 20 * 86400_000;
  const n2 = await get("/site/api/news/pic/4746-0a1b2c3d-small.webp"); clock = day0;
  check("a picture of KHU's news is kept for weeks", state(n2) === "HIT" && n2.headers.get("content-type") === "image/webp" && seen["/api/news/pic/4746-0a1b2c3d-small.webp"] === 1);
  await get("/api/yt-thumb/abcdefghijk.jpg"); const y2 = await get("/api/yt-thumb/abcdefghijk.jpg");
  check("video thumbnails are kept at the edge", state(y2) === "HIT" && seen["/api/yt-thumb/abcdefghijk.jpg"] === 1);
  await get("/site/api/clubs/0a1b2c3d4e5f/photo?v=1"); const c2 = await get("/site/api/clubs/0a1b2c3d4e5f/photo?v=1"); await get("/site/api/clubs/0a1b2c3d4e5f/photo?v=2");
  check("a club's photo is kept at the edge, a new one has its own copy", state(c2) === "HIT" && seen["/api/clubs/0a1b2c3d4e5f/photo"] === 2);
  bodies["/api/clubs/0a1b2c3d4e5f/photo"] = ['{"detail":"No photo."}', "application/json", 404]; await Promise.all(pending.splice(0)); clock += 61 * 60_000;
  await get("/site/api/clubs/0a1b2c3d4e5f/photo?v=2"); await Promise.all(pending.splice(0));
  check("a photo that the club took off is out of the copies after an hour", (await get("/site/api/clubs/0a1b2c3d4e5f/photo?v=2")).status === 404); clock -= 61 * 60_000;
  await get("/api/yt-thumb/svgsvgsvgsv.jpg"); await get("/api/yt-thumb/svgsvgsvgsv.jpg");
  check("an SVG (which can carry script) is never kept", seen["/api/yt-thumb/svgsvgsvgsv.jpg"] === 2);
  const page = await get("/site/api/team?name=page"), svg = await get("/site/api/yt-thumb/svgsvgsvgsv.jpg");
  check("nothing that could run as a page goes out under the website's own name", page.status === 404 && svg.status === 404 && !(await page.text()).includes("<") && !(await svg.text()).includes("<"));
  await get("/site/api/stats?fresh=1"); clock += 25 * 60_000; version = 77;
  const st = await get("/site/api/stats?fresh=1");
  check("a season's numbers 25 minutes old are shown at once while a fresh copy is fetched", state(st) === "STALE");
  await Promise.all(pending.splice(0));
  check("pictures are still kept a day later", (clock += 23 * 3600_000, state(await get("/api/logo?url=https%3A%2F%2Fwww.kenyahockeyunion.org%2Fa.png"))) === "HIT");

  const saved = seen["/api/logo"]; clock += 1000;
  await worker.fetch(new Request("https://edge.test/api/admin/results/add", { method: "POST", headers: { "CF-Connecting-IP": "2.2.2.2", "x-admin-token": "t" }, body: "{}" }), cenv, ctx); clock += 1000;
  check("...also after an admin has saved a result", state(await get("/api/logo?url=https%3A%2F%2Fwww.kenyahockeyunion.org%2Fa.png")) === "HIT" && seen["/api/logo"] === saved);
  const long = "/site/api/logo?url=https%3A%2F%2Fwww.kenyahockeyunion.org%2F" + "a".repeat(300);
  check("a crest with a long address comes through the website too, an endless one does not", (await get(long)).status === 200 && (await get(long + "a".repeat(300))).status === 404);

  // Everybody whose app is open looks again at the same list, all at about the same time.
  await get("/api/results?burst=1"); await Promise.all(pending.splice(0));
  clock += 40_000;
  const before = hits["/api/results"] || 0;
  const burst = await Promise.all(Array.from({ length: 25 }, () => get("/api/results?burst=1")));
  await Promise.all(pending.splice(0));
  check("25 requests for a list just past its time start just one refresh of the API", burst.every((r) => state(r) === "STALE") && hits["/api/results"] === before + 1, String(hits["/api/results"] - before));
  check("...and the next refresh can start once that one is done", (clock += 40_000, state(await get("/api/results?burst=1"))) === "STALE"
    && (await Promise.all(pending.splice(0)), hits["/api/results"] === before + 2));

  // Many phones behind one mobile-network address: reading kept copies must not use up the allowance.
  const shared = mkEnv({ RL_API: counter(3) });
  const callS = (path) => worker.fetch(new Request("https://edge.test" + path, { headers: { "CF-Connecting-IP": "41.90.1.1" } }), shared, ctx);
  const codes = [];
  for (let i = 0; i < 12; i += 1) codes.push((await callS("/api/logo?url=https%3A%2F%2Fwww.kenyahockeyunion.org%2Fa.png")).status);
  check("kept copies are answered without counting against a shared address", codes.every((c) => c === 200), codes.join(","));
  const codes2 = [];
  for (let i = 0; i < 5; i += 1) codes2.push((await callS("/api/team?name=fresh" + i)).status);
  check("...but requests that reach the API still count", codes2.includes(429), codes2.join(","));
  for (const p of ["/api/fixtures?last=1", "/api/live?last=1", "/api/match?url=last"]) await get(p);
  clock += 5 * 60_000; const last = [];
  for (const p of ["/api/fixtures?last=1", "/api/live?last=1", "/api/match?url=last", "/site/api/fixtures?last=1"]) last.push(await worker.fetch(new Request("https://edge.test" + p, { headers: { "CF-Connecting-IP": "41.90.1.1" } }), { ...shared, RL_SEO: counter(0) }, ctx));
  check("over the limit: the last copy of a list, but never of a live score, and nothing old through the website", last.map((x) => x.status + (state(x) || "")).join() === "200STALE,429,429,429", last.map((x) => x.status + (state(x) || "")).join());
  clock += 26 * 60_000;
  check("...nor a copy of half an hour ago", (await callS("/api/fixtures?last=1")).status === 429);
  globalThis.fetch = realFetch;
}

delete globalThis.caches; Date.now = realNow;
const { freshSeconds } = await import("./worker.js");
check("live match detail is kept only 15 seconds", freshSeconds(new Request("https://x/api/match?url=a"), new URL("https://x/api/match?url=a")) === 15);
check("rules: only public read pages have a lifetime", freshSeconds(new Request("https://x/api/shop/orders/1"), new URL("https://x/api/shop/orders/1")) === 0
  && freshSeconds(new Request("https://x/api/live"), new URL("https://x/api/live")) === 10);
const fresh = (p) => freshSeconds(new Request(`https://x${p}`), new URL(`https://x${p}`));
check("Kenya's teams and single games are kept for a few seconds, nothing else under that address", fresh("/api/kenya") === 15 && fresh("/api/kenya/men-u21") === 15 && fresh("/api/kenya/game/21793") === 15 && fresh("/api/kenya/game/x") === 0 && fresh("/api/kenya/game/1/2") === 0);
check("Kenya's umpires and clubs change rarely: kept for ten minutes", fresh("/api/kenya/umpires") === 600 && fresh("/api/kenya/clubs") === 600 && fresh("/api/kenya/umpires/1") === 0);

console.log("IPv6 rotation");
const { ipKey } = await import("./worker.js");
check("addresses in one /64 share a rate-limit key", ipKey("2001:db8:1:2::1") === ipKey("2001:db8:1:2:ffff:ffff:ffff:ffff"));
check("a different /64 gets its own key", ipKey("2001:db8:1:2::1") !== ipKey("2001:db8:1:3::1"));
check("IPv4 and IPv4-mapped IPv6 are keyed by the IPv4 address", ipKey("1.2.3.4") === "1.2.3.4" && ipKey("::ffff:1.2.3.4") === "1.2.3.4");
{
  const env = mkEnv({ RL_LOGIN: counter(3) });
  const codes = [];
  for (let i = 1; i <= 6; i++) codes.push((await call(env, "/api/admin/login", { method: "POST", ip: `2001:db8:9:9::${i}`, body: "{}" })).status);
  check("rotating IPv6 addresses cannot dodge the login limit", codes.slice(3).every((c) => c === 429), codes.join(","));
}

console.log("Software names stay hidden");
{
  // Render and the API server name themselves in every answer; none of that should reach a visitor.
  const realFetch = globalThis.fetch; let status = 200;
  const loud = { "Content-Type": "application/json", Server: "uvicorn", "X-Powered-By": "FastAPI", "x-render-origin-server": "uvicorn",
    "rndr-id": "abc-123", Via: "1.1 render", "x-render-routing": "khu" };
  globalThis.fetch = async () => new Response(JSON.stringify({ ok: true }), { status, headers: loud });
  const mem = new Map();
  globalThis.caches = { default: { async match(req) { const v = mem.get(req.url); return v ? v.clone() : undefined; }, async put(req, res) { mem.set(req.url, res.clone()); } } };
  const quiet = (r) => ["server", "x-powered-by", "x-render-origin-server", "rndr-id", "via", "x-render-routing"].every((h) => !r.headers.has(h));
  const env = mkEnv({ RL_API: counter(1000) });
  let r = await call(env, "/api/shop/stores");
  check("a page that is never kept does not name the server software", r.status === 200 && quiet(r));
  r = await call(env, "/api/admin/login", { method: "POST", body: "{}" });
  check("a login answer does not name it either", quiet(r));
  r = await worker.fetch(new Request("https://edge.test/api/leagues", { headers: { "CF-Connecting-IP": "8.8.8.8" } }), env, { waitUntil() {} });
  check("a kept public page does not name it", r.headers.get("x-edge-cache") === "MISS" && quiet(r));
  status = 500;
  r = await worker.fetch(new Request("https://edge.test/api/fixtures", { headers: { "CF-Connecting-IP": "8.8.8.8" } }), env, { waitUntil() {} });
  check("an error passed straight through does not name it", r.status === 500 && r.headers.get("x-edge-cache") === "BYPASS" && quiet(r));
  check("ordinary headers survive", r.headers.get("content-type") === "application/json" && r.headers.get("x-content-type-options") === "nosniff");
  globalThis.fetch = realFetch; delete globalThis.caches;
}

console.log("\nRESULT:", fails ? `${fails} FAILURE(S)` : "all checks passed");
process.exit(fails ? 1 : 0);
