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
console.log(fails ? `\n${fails} FAILED` : "\nall checks passed");
process.exit(fails ? 1 : 0);
