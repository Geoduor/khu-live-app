import { lazy } from "react";

const RELOAD_KEY = "khu_chunk_reload_at";

/**
 * A page loaded only when first opened (so the first download is smaller). If its file is gone
 * because a new version was published while the app was open, reload once to get the new version
 * instead of showing a broken screen.
 */
export function lazyPage(load) {
  const page = lazy(() => load().catch((err) => {
    let last = 0;
    try { last = Number(sessionStorage.getItem(RELOAD_KEY) || 0); } catch { /* storage blocked */ }
    if (Date.now() - last > 30000) {
      try { sessionStorage.setItem(RELOAD_KEY, String(Date.now())); } catch { /* storage blocked */ }
      window.location.reload();
      return new Promise(() => {}); // the reload takes over
    }
    throw err;
  }));
  page.preload = () => load().catch(() => {});
  return page;
}

/** Fetch these pages quietly once the app has settled, so opening them later is instant. */
export function preloadWhenIdle(pages, delayMs = 3000) {
  if (typeof window === "undefined") return () => {};
  let idle = null;
  const run = () => pages.forEach((p) => p.preload && p.preload());
  const t = setTimeout(() => {
    if ("requestIdleCallback" in window) idle = window.requestIdleCallback(run, { timeout: 5000 });
    else run();
  }, delayMs);
  return () => { clearTimeout(t); if (idle && "cancelIdleCallback" in window) window.cancelIdleCallback(idle); };
}
