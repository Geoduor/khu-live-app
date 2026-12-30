/* eslint-disable no-restricted-globals */

/**
 * service-worker.js — Offline-first caching for the KHU app
 *
 * IMPORTANT FIX (previously caused blank/dark screens on normal
 * refresh after a new deployment): the app shell (HTML/JS/CSS) now
 * uses NETWORK-FIRST instead of cache-first. Create React App
 * fingerprints every build with a new filename hash (e.g.
 * main.7851b279.js -> main.a92f1c3d.js), so a stale cached index.html
 * pointing at an old, no-longer-existent JS filename produced a
 * silent crash -> blank screen, only fixable by a hard refresh that
 * bypassed the service worker entirely. Fans would have hit this on
 * every single deployment without knowing to hard-refresh.
 *
 * Strategy now:
 *  - App shell (HTML/CSS/JS)  -> network-first: always try to fetch
 *    the latest version first; only fall back to cache if genuinely
 *    offline. This means online users ALWAYS get the current build.
 *  - Standings/table data     -> network-first, falls back to cache
 *    if offline (unchanged from before)
 *  - Live match data          -> network-only (unchanged — stale live
 *    data is worse than no data)
 *
 * SPEED (v10): the built files under /assets/ have the build's fingerprint in
 * their names (index-DTZBxMMC.js), so a given name never changes. Those are now
 * CACHE-FIRST: a returning fan's phone opens the app from its own copy instead
 * of downloading the script again on every visit (that was most of the wait on
 * a slow connection). The page itself (index.html) stays network-first, so a
 * new deployment is still picked up straight away, but if the network takes
 * longer than NAV_TIMEOUT_MS the saved page is shown instead of a white screen.
 * A saved old page only ever points at old /assets/ files that are also saved,
 * so it still works, and the next visit gets the new build.
 *
 * The page now arrives with the latest scores drawn into it (docs/HOME_PAGE.md), so the
 * saved copy also opens with the scores of the last visit when there is no connection.
 * (v12) If the site answers with a server error, the saved page is shown instead of it.
 *
 * (v14) The app first asks for data at this website's own /api/, later at the Worker's address (src/api.js). What it
 * gets is saved under one name, or offline it would find the older of two copies.
 *
 * (v15) Any page of this website opens without a connection: if it was never saved here, the app opens instead of it.
 *
 * (v16) What is for one person only is not saved any more.
 * (v17) A switch for each kind of alert about games.
 *
 * We also bump CACHE_VERSION on every meaningful change to this file,
 * which forces old cache buckets to be deleted on activate — the
 * previous version never actually changed, so old caches never got
 * cleaned up even when the strategy itself was supposed to do so.
 */

const CACHE_VERSION = "v17"; // bump this string whenever service-worker.js changes meaningfully
const CACHE_NAME = `khu-app-shell-${CACHE_VERSION}`;
const DATA_CACHE_NAME = `khu-app-data-${CACHE_VERSION}`;
const ASSET_CACHE_NAME = "khu-assets"; // fingerprinted files: kept across versions, trimmed by count
const ASSET_CACHE_MAX = 160;           // a few builds' worth of scripts, styles, fonts and flags
const NAV_TIMEOUT_MS = 3500;

const APP_SHELL_URLS = [
  "/",
  "/index.html",
  "/manifest.json",
  "/icon-192.png",
  "/icon-512.png",
  "/icon-maskable-512.png",
];

// ── Listen for the "activate now" signal from serviceWorkerRegistration.js ──
// This is what lets a new deployment take over immediately instead of
// waiting for every open tab to be closed first (which could otherwise
// leave fans stuck on a stale version indefinitely).
self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

// ── Install: pre-cache the app shell, activate immediately ──
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL_URLS))
  );
  self.skipWaiting(); // don't wait for old tabs to close before activating
});

// ── Activate: delete ANY cache bucket that isn't this exact version ──
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== CACHE_NAME && key !== DATA_CACHE_NAME && key !== ASSET_CACHE_NAME)
          .map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim(); // take control of already-open tabs immediately
});

// ── Fetch: route requests based on type ──
// Only GET requests are cached (the Cache API rejects everything else).
// Admin/agent calls, manual refresh and pictures are never cached here:
// they're private, one-off, or kept by the browser itself for a week.
const NEVER_CACHE = ["/api/admin/", "/api/agent/", "/api/push/", "/api/refresh", "/api/logo", "/api/yt-thumb/", "/api/news/pic/", "/api/live", "/api/shop/orders", "/api/ground"];
// What the server sends to one person only (a fan's predictions and groups) says so itself. It is never saved: the next
// one to use this phone would see it, also after "Delete my predictions".
const forOne = (response) => /no-store/i.test(response.headers.get("Cache-Control") || "");

// Without a connection: the copy of the last time. For a page that was never opened on this phone, the app itself with the
// last scores: in the app from Google Play the browser's own "no connection" page counts as a crash.
function offlineFallback(request) {
  return caches.match(request)
    .then((hit) => hit || (request.mode === "navigate" ? caches.match("/index.html").then((app) => app || caches.match("/")) : undefined))
    .then((hit) => hit || Response.error());
}

// Keep the asset cache from growing forever: drop the oldest entries past the cap.
function trimAssets() {
  return caches.open(ASSET_CACHE_NAME).then((cache) => cache.keys().then((keys) =>
    Promise.all(keys.slice(0, Math.max(0, keys.length - ASSET_CACHE_MAX)).map((k) => cache.delete(k)))
  )).catch(() => {});
}

// /assets/<name>-<hash>.<ext>: the phone's own copy if it has one, else download and keep it.
function assetFirst(event, request) {
  event.respondWith(
    caches.open(ASSET_CACHE_NAME).then((cache) => cache.match(request).then((hit) => {
      if (hit) return hit;
      return fetch(request).then((response) => {
        if (response.ok && response.type === "basic") {
          cache.put(request, response.clone()).then(trimAssets).catch(() => {});
        }
        return response;
      });
    })).catch(() => fetch(request))
  );
}

// The page itself (and the tiny edge-config.js it waits for): the network's copy, unless it is slow
// or offline, then the saved one.
function pageNetworkFirst(event, request, key = "/index.html") {
  const network = fetch(request).then((response) => {
    if (response.ok) {
      const clone = response.clone();
      caches.open(CACHE_NAME).then((cache) => cache.put(key, clone)).catch(() => {});
    }
    return response;
  });
  const saved = () => caches.match(key).then((hit) => hit || (key === "/index.html" ? caches.match("/") : undefined));
  event.respondWith(new Promise((resolve) => {
    let done = false;
    const finish = (r) => { if (!done && r) { done = true; resolve(r); } };
    const timer = setTimeout(() => { saved().then(finish); }, NAV_TIMEOUT_MS);
    network.then((r) => { clearTimeout(timer); if (r.status < 500) finish(r); else saved().then((s) => finish(s || r)); })
      .catch(() => { clearTimeout(timer); saved().then((r) => (r ? finish(r) : finish(Response.error()))); });
  }));
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return; // let the browser handle POST/DELETE untouched

  const url = new URL(request.url);

  // Other websites' files (for example the Cloudflare "are you human" box) are none of our business.
  // Fetching them from here is blocked by our own security rules, which silently broke that box.
  // Only the API (on another address) is handled below, for the offline fallback.
  if (url.origin !== self.location.origin && !url.pathname.startsWith("/api/")) return;

  // API calls to the backend — network-first, cache as fallback
  if (url.pathname.startsWith("/api/")) {
    if (NEVER_CACHE.some((p) => url.pathname.startsWith(p))) {
      return; // straight to the network, no service-worker involvement
    }

    // The app asks at this website's own address first and then at the Worker's (src/api.js). The saved copy is for when
    // the Worker does not answer either: given out at the first address, it would pass for a fresh answer.
    const name = self.location.origin + url.pathname + url.search, firstTry = url.origin === self.location.origin;
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok && !forOne(response)) {
            const clone = response.clone();
            caches.open(DATA_CACHE_NAME).then((cache) => cache.put(name, clone)).catch(() => {});
          }
          return response;
        })
        .catch(() => (firstTry ? Response.error() : offlineFallback(name)))
    );
    return;
  }

  if (url.origin === self.location.origin && url.pathname.startsWith("/assets/")) {
    assetFirst(event, request);
    return;
  }
  if (url.origin === self.location.origin && url.pathname === "/edge-config.js") {
    pageNetworkFirst(event, request, "/edge-config.js");
    return;
  }
  // Only the app's own address (screens live after the #), never other pages saved under its name.
  if (request.mode === "navigate" && url.origin === self.location.origin && (url.pathname === "/" || url.pathname === "/index.html")) {
    pageNetworkFirst(event, request);
    return;
  }

  // Everything else on our site (icons, the about/privacy pages) — NETWORK-FIRST.
  // This is the actual fix: always prefer the live network version so
  // a fresh deployment is picked up on normal refresh, not just hard
  // refresh. Cache is only used as a fallback when genuinely offline.
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response.ok && url.origin === self.location.origin) {
          const clone = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, clone)).catch(() => {});
        }
        return response;
      })
      .catch(() => offlineFallback(request))
  );
});

// ── Push notifications (unchanged) ──
self.addEventListener("push", (event) => {
  let payload = { title: "KHU Update", body: "New match activity" };
  try {
    payload = event.data.json();
  } catch (e) {
    // fall back to default payload
  }

  const options = {
    body: payload.body,
    icon: "/icon-192.png",
    badge: "/icon-192.png",
    data: payload.url || "/",
  };
  // Alerts about the same match share a tag, so the 2-1 goal alert replaces
  // the 1-1 one instead of stacking; renotify makes the replacement buzz.
  if (typeof payload.tag === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(payload.tag)) {
    options.tag = payload.tag;
    options.renotify = true;
  }
  event.waitUntil(self.registration.showNotification(payload.title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  // Normalize to an ABSOLUTE URL — client.url is always absolute
  // (e.g. "https://app.example.com/"), while the payload carries a
  // relative path ("/"). Comparing them raw never matched, so every
  // click opened a brand-new window instead of focusing the tab the
  // user already had open.
  // Same-origin only: a notification can never send someone to another site.
  let target = new URL(event.notification.data || "/", self.location.origin);
  if (target.origin !== self.location.origin) target = new URL("/", self.location.origin);
  const targetUrl = target.href;
  // The app that is open already goes to the match; only without one a new window is opened.
  const fresh = () => (self.clients.openWindow ? self.clients.openWindow(targetUrl) : undefined);
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      const there = list.find((c) => c.url === targetUrl);
      if (there) return there.focus();
      const app = list.find((c) => new URL(c.url).pathname === "/" && "navigate" in c);
      return app ? app.focus().then((c) => c.navigate(targetUrl)).catch(fresh) : fresh();
    })
  );
});
