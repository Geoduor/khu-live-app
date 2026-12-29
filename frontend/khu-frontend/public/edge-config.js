// Settings for the Cloudflare edge layer (see docs/EDGE_SETUP.md). Safe to publish: nothing here is secret.
// Leave both empty to keep calling the API directly with no human check.
window.KHU_EDGE = {
  apiBase: "https://khu-edge.geoduor.workers.dev",            // e.g. "https://khu-edge.YOURNAME.workers.dev" once the Worker is live
  siteReads: true,    // public pages and pictures come through this website's own /api/ first (vercel.json), which is faster in Kenya; false: all straight from apiBase
  turnstileSiteKey: "0x4AAAAAAFxqYBKAOYuQxpGE"    // the Turnstile *site key* (public). The secret key goes in the Worker, never here.
};
