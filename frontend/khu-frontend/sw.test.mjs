// Offline checks for the service worker's request handling. Run: node sw.test.mjs
import fs from "node:fs";
import vm from "node:vm";
let fails = 0;
const check = (label, ok) => { console.log(`  [${ok ? "PASS" : "FAIL"}] ${label}`); if (!ok) fails++; };
const listeners = {};
const self_ = { location: { origin: "https://app.test" }, addEventListener: (t, f) => { listeners[t] = f; }, skipWaiting() {}, clients: { claim() {} }, registration: {} };
const ctx = vm.createContext({ self: self_, caches: { open: async () => ({ addAll: async () => {}, put: async () => {} }), keys: async () => [], match: async () => undefined, delete: async () => true }, fetch: async () => new Response("x"), URL, Response, console, setTimeout, clearTimeout });
vm.runInContext(fs.readFileSync(new URL("./public/service-worker.js", import.meta.url), "utf8"), ctx);
const handled = (url, method = "GET") => {
  let took = false;
  listeners.fetch({ request: { url, method }, respondWith: () => { took = true; } });
  return took;
};
console.log("Service worker request handling");
check("Cloudflare Turnstile script is left alone", !handled("https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"));
check("any other website's script is left alone", !handled("https://example.com/lib.js"));
check("our own pages and files are still handled", handled("https://app.test/") && handled("https://app.test/static/js/main.js"));
check("the API on the Worker address still gets the offline fallback", handled("https://khu-edge.x.workers.dev/api/standings/all"));
check("the API on the Render address still gets the offline fallback", handled("https://khu-backend.onrender.com/api/fixtures"));
check("orders are never touched", !handled("https://khu-edge.x.workers.dev/api/shop/orders/1"));
check("POST requests are never touched", !handled("https://app.test/api/analytics/hit", "POST"));
check("pictures are left to the browser, which keeps them itself", ["logo?url=x", "logo-data?url=x", "yt-thumb/abcdefghijk.jpg", "news/pic/7-0a1b2c3d-small.webp"]
  .every((p) => !handled(`https://app.test/api/${p}`) && !handled(`https://khu-edge.x.workers.dev/api/${p}`)));
{
  // The app asks at this website's address first, then at the Worker's. Only there does it get a saved copy, the newest one,
  // whichever of the two it came from: at the first address it would pass for a fresh answer and the Worker was never asked.
  const saved = new Map(), { open, match } = ctx.caches, name = (r) => (typeof r === "string" ? r : r.url);
  ctx.caches.open = async () => ({ put: async (r, answer) => { saved.set(name(r), await answer.text()); } });
  ctx.caches.match = async (r) => (saved.has(name(r)) ? new Response(saved.get(name(r))) : undefined);
  const ask = async (url, net) => { let given; ctx.fetch = net; listeners.fetch({ request: { url, method: "GET" }, respondWith: (p) => { given = p; } }); const r = await given; const t = r.type === "error" ? "no answer" : await r.text(); await new Promise((ok) => setTimeout(ok)); return t; };
  const path = "/api/match?url=x", offline = async () => { throw new Error("offline"); };
  const site = `https://app.test${path}`, edge = `https://khu-edge.x.workers.dev${path}`;
  await ask(edge, async () => new Response("first"));
  await ask(site, async () => new Response("newer"));
  const got = [await ask(site, offline), await ask(edge, offline)];
  check("without a connection: no saved copy at the first address, the newest one at the second", got.join() === "no answer,newer" && [...saved.keys()].filter((k) => k.endsWith(path)).length === 1, got.join());
  // What is for one person only must not be there for the next one who uses the phone.
  const mine = "https://khu-edge.x.workers.dev/api/predict", put = saved.size;
  await ask(mine, async () => new Response("my points", { headers: { "Cache-Control": "no-store" } }));
  check("one fan's predictions are never saved", saved.size === put && await ask(mine, offline) === "no answer");
  await ask(`${mine}/games`, async () => new Response("games", { headers: { "Cache-Control": "no-cache" } }));
  check("the games to predict, the same for everybody, still are", await ask(`${mine}/games`, offline) === "games");
  Object.assign(ctx.caches, { open, match });
}
check("a game being scored at the ground is never touched", !handled("https://khu-edge.x.workers.dev/api/ground"));
// The page itself: the site's answer, unless the site is failing or unreachable, then the copy saved last time.
async function openPage(answer, saved) {
  ctx.caches.match = async () => (saved ? new Response(saved) : undefined);
  ctx.fetch = async () => { if (answer instanceof Error) throw answer; return answer; };
  let given;
  listeners.fetch({ request: { url: "https://app.test/", method: "GET", mode: "navigate" }, respondWith: (p) => { given = p; } });
  const r = await given;
  return `${r.status} ${await r.text()}`;
}
check("the page comes from the site", await openPage(new Response("new"), "saved") === "200 new");
check("if the site answers with a server error, the saved page is shown", await openPage(new Response("oops", { status: 503 }), "saved") === "200 saved");
check("a server error with nothing saved is passed on", await openPage(new Response("oops", { status: 503 }), "") === "503 oops");
check("with no connection, the saved page is shown", await openPage(new Error("offline"), "saved") === "200 saved");
{
  // Another page of the website, without a connection: its own copy, else the app; for a file there is nothing to show instead.
  const ask = async (path, mode, saved) => { ctx.fetch = async () => { throw new Error("offline"); }; ctx.caches.match = async (r) => { const k = typeof r === "string" ? r : new URL(r.url).pathname; return saved.includes(k) ? new Response(k) : undefined; };
    let given; listeners.fetch({ request: { url: `https://app.test${path}`, method: "GET", mode }, respondWith: (p) => { given = p; } }); const r = await given; return r.type === "error" ? "no answer" : r.text(); };
  const got = [await ask("/privacy.html", "navigate", ["/index.html", "/privacy.html"]), await ask("/leagues/", "navigate", ["/index.html"]), await ask("/leagues/", "navigate", ["/"]), await ask("/x.png", "no-cors", ["/index.html"]), await ask("/leagues/", "navigate", [])];
  check("with no connection, a page that was never opened here gives way to the app", got.join() === "/privacy.html,/index.html,/,no answer,no answer", got.join());
}
// An alert arrives, and is tapped.
const shown = [];
self_.registration.showNotification = async (title, options) => shown.push([title, options]);
const push = (json) => { let w; listeners.push({ data: { json: () => json }, waitUntil: (p) => { w = p; } }); return w; };
await push({ title: "Goal: A 1–0 B", body: "Premier League Men · live", url: "/#/results?o=match&u=x", tag: "match-1" });
await push({ title: "Goal: A 2–0 B", body: "", url: "/", tag: "<b>" });
check("an alert is shown, and the next one of the same match takes its place", shown[0][0] === "Goal: A 1–0 B" && shown[0][1].tag === "match-1" && shown[0][1].renotify === true && shown[1][1].tag === undefined);
async function tap(data, open) {
  const did = [];
  const client = (url, ok = true) => ({ url, focus: async () => { did.push("focus"); return client(url, ok); }, navigate: async (to) => { if (!ok) throw new TypeError("not controlled"); did.push(`go ${to}`); } });
  self_.clients.matchAll = async () => open.map(([url, ok]) => client(url, ok));
  self_.clients.openWindow = async (url) => { did.push(`open ${url}`); };
  let w;
  listeners.notificationclick({ notification: { close() {}, data }, waitUntil: (p) => { w = p; } });
  await w;
  return did.join(", ");
}
const M = "https://app.test/#/results?o=match&u=x";
check("tapped with the app closed: it opens at the match", await tap("/#/results?o=match&u=x", []) === `open ${M}`);
check("tapped with the app open: that app goes there", await tap("/#/results?o=match&u=x", [["https://app.test/#/table"]]) === `focus, go ${M}`);
check("already there: it only comes to the front", await tap("/#/results?o=match&u=x", [["https://app.test/#/table"], [M]]) === "focus");
check("another page of the site is left alone, and so is an app this worker does not run", await tap("/#/results?o=match&u=x", [["https://app.test/admin.html"]]) === `open ${M}`
  && await tap("/#/results?o=match&u=x", [["https://app.test/", false]]) === `focus, open ${M}`);
check("an alert can never lead to another website", await tap("https://evil.example/x", []) === "open https://app.test/");
// The page that registers it (src/serviceWorkerRegistration.js): it loads again for a new version, not on a first visit.
{
  const src = fs.readFileSync(new URL("./src/serviceWorkerRegistration.js", import.meta.url), "utf8").replace(/export /g, "") + "\nregister();";
  const loads = (controller, changes) => {
    let load, change, n = 0;
    const serviceWorker = { controller, register: async () => ({ addEventListener() {} }), addEventListener: (t, f) => { if (t === "controllerchange") change = f; } };
    const win = { addEventListener: (t, f) => { if (t === "load") load = f; }, location: { reload: () => { n += 1; } } };
    vm.runInNewContext(src, { navigator: { serviceWorker }, window: win, console });
    load(); for (let i = 0; i < changes; i += 1) change();
    return n;
  };
  check("a first visit does not load the page twice", loads(null, 1) === 0);
  check("a new version loads it again, once", loads({}, 1) === 1 && loads({}, 3) === 1 && loads(null, 2) === 1);
}
console.log(fails ? `\n${fails} FAILED` : "\nall checks passed");
process.exit(fails ? 1 : 0);
