# Edge setup: Cloudflare Worker in front of the API

The Worker (`edge/worker.js`) stands between the app and Render. It:

1. **Stops floods and password guessing** before they reach Render (limits per visitor address; an IPv6 visitor counts as one address per /64 network, so rotating through addresses does not dodge the limit).
2. **Adds a human check (Cloudflare Turnstile)** on admin login, agent login and shop ordering.
3. **Never misses an M-Pesa payment report.** It always answers Safaricom, saves the report if Render is restarting, and re-sends it every 2 minutes until Render accepts it.
4. **Locks Render so only the Worker can use the API.** Anyone calling the Render address directly gets "403".

Everything stays off until you do the steps below, so merging the code changes nothing by itself. Do the steps in this order. Everything runs on Cloudflare's free plan.

## 0. What you need

- A free Cloudflare account (you already have one for backups).
- Node installed on your computer (for the `wrangler` tool), or ask me for a click-through version using the dashboard.

## 1. Create the Turnstile human check

Cloudflare dashboard → **Turnstile** → **Add widget**. Name it `KHU`, add the domains `khu-live-app.vercel.app` (and `localhost` if you test locally), type **Managed**. You get two keys:

- **Site key**: public. It goes in `frontend/khu-frontend/public/edge-config.js`.
- **Secret key**: private. It goes only into the Worker (step 3). Never paste it in chat or commit it.

## 2. Create the retry store

In the `edge` folder:

```
npm install -g wrangler
wrangler login
wrangler kv namespace create RETRY
```

Paste the printed `id` into `edge/wrangler.toml` (replace `PASTE_KV_NAMESPACE_ID_HERE`).

## 3. Add the secrets and deploy

Make two long random strings (30+ characters each): one is the **edge key**, the other you already have as `MPESA_CALLBACK_SECRET`. Then:

```
wrangler secret put EDGE_KEY            # the new edge key
wrangler secret put CALLBACK_SECRET     # same value as MPESA_CALLBACK_SECRET on Render
wrangler secret put TURNSTILE_SECRET    # the Turnstile SECRET key (leave this out to keep the human check off)
wrangler deploy
```

Wrangler prints the Worker address, like `https://khu-edge.YOURNAME.workers.dev`. Check `BACKEND_URL` and `ALLOWED_ORIGINS` in `edge/wrangler.toml` match your Render and Vercel addresses.

That is for the first time. Since the Worker is connected to this repository (Worker → Settings → Build), a merge into `main` deploys it.

## 4. Point the app at the Worker

Edit `frontend/khu-frontend/public/edge-config.js`:

```js
window.KHU_EDGE = {
  apiBase: "https://khu-edge.YOURNAME.workers.dev",
  turnstileSiteKey: "YOUR_SITE_KEY"
};
```

Push to the branch Vercel deploys. The same file drives the fan app, the admin page and the agent page. Also tighten the two `https://*.workers.dev` entries in `frontend/khu-frontend/vercel.json` to your exact Worker address.

**Test before locking Render:** open the app, check standings load, log in on the admin page (you will see the human check), and place a sandbox order.

## 5. Make M-Pesa report to the Worker

On Render, set `MPESA_CALLBACK_BASE` to the Worker address (same value as `apiBase`). New payment prompts now tell Safaricom to report to the Worker. Orders already waiting keep their old address, which still works.

## 6. Lock Render (last step)

On Render, add `EDGE_KEY` with the **same** value as the Worker's `EDGE_KEY`. From then on only the Worker can use the API; Safaricom's secret-URL callback and `/api/health` stay open as a backup.

If something goes wrong, **delete `EDGE_KEY` on Render** and Render accepts direct calls again. You can also set `apiBase: ""` in `edge-config.js` to send the app straight to Render.

## Extra protection in the Cloudflare dashboard (no code)

- **Security → WAF → Rate limiting rules**, Cloudflare's own firewall in front of everything: for example 20 requests per 10 seconds per visitor on `/api/*`.
- **Security → Bots → Bot Fight Mode**: on.

## The page cache (already in the Worker; nothing to set up)

After you redeploy the Worker (`cd edge && wrangler deploy`) it keeps a short-lived copy of the PUBLIC read pages
(table, fixtures, results, team pages, history, tournaments, sponsors, notices) so busy match days and slow moments on
Render do not reach fans.

- Lifetimes: live data (a tournament page 5 seconds, a game's match centre 10, `/api/live` 10, `/api/match` 15) is never shown from an old copy — once older than that it is fetched fresh at once, so fans see live scores within seconds.
- Results, fixtures and tables are never more than 45 seconds old. The app looks at them again every 45 seconds, so a result it has just shown cannot disappear again. Teams, all tables together and past games: 75 seconds. The names of the leagues and clubs hardly change: whoever opens the app gets a copy up to half an hour old at once, and a new one is fetched behind it.
- Everything else lives 2 to 10 minutes. After that, somebody who opens a page (through the website, see below, or a search-engine page) gets a copy up to half an hour older at once while a new one is fetched behind the scenes; whoever comes next gets that one.
- Pictures are kept for a day, those of KHU's news for a month (a new picture has a new address).
- If Render errors or is down, a copy up to an hour old is shown instead of an error. When many phones share one address and its limit is used up, they get the last copy of a list, but never of a live score.
- Search-engine pages (`/api/seo/...`) are the same for everybody: options, cookies and logins are ignored for them. Those the API has to draw count against a limit of their own (`RL_SEO` in `edge/wrangler.toml`, 300 a minute per address), because they all come through Vercel's few addresses.
- Never cached: admin, agent, shop, push, health, any request carrying a login token, any non-GET request, any answer that is not a successful JSON page, anything Render marks `no-store`.
- When an admin or agent saves something through the Worker, copies made before that are ignored in that Cloudflare location. An app that is open asks there and shows your change at its next look. An app just opened comes through the website, which is another location, and may show the old result for up to 45 seconds; so may fans elsewhere.
- Each answer carries an `X-Edge-Cache` header: `HIT`, `MISS`, `STALE`, `STALE-ERROR` or `BYPASS`. Check it in the browser's Network tab. To turn the cache off, remove the `cachedGet` branch in `edge/worker.js` and redeploy.
- Cloudflare's cache is per location, so a fan in Nairobi and one in London keep separate copies.

## The way through the website (`khulive.co.ke/api/...`)

Phones in Kenya reach the Worker's own address through Europe. Measured on 29 December 2026: 1.7 to 3.3 seconds to
connect, then 0.2 to 1.6 seconds for each answer, even one the Worker had kept. The website is answered from Cape Town in
about 0.1 seconds, and the phone is connected to it already. So `vercel.json` passes `khulive.co.ke/api/...` on to the Worker
as `/site/api/...`, and the app (`src/api.js`) goes that way for:

- **pictures** (crests, video thumbnails, KHU's news): Vercel keeps them too, for up to a week;
- **public data, the first time it is asked for** after the app is opened (`read`). Later looks go straight to the Worker:
  the lists are looked at again every 45 seconds, and Vercel's plan has a limit on requests.

When that way does not work, the app asks the Worker directly, so it does not matter which part is deployed first.

What the Worker lets through this way:

- Only reading, and only the pages in `CACHE_RULES`; everything else is a 404. **A new public route needs a rule there**, or the
  app gets it the slow way.
- Never with a login or a cookie. Vercel stands in between, so the Worker cannot tell who is asking.
- Only JSON and plain pictures, never something a browser could run as a page of khulive.co.ke.
- What the API has to make counts against a limit of its own, as high as the one for search-engine pages (`RL_SEO`), because
  everybody arrives from Vercel's few addresses. When it is used up, the app goes directly. The Worker tells the API too
  (`x-edge-shared`), whose limits are three times higher for such requests (`SHARED_TIMES` in `backend/main.py`).

To switch it off, set `siteReads: false` in `edge-config.js`. To see it work, open `https://khulive.co.ke/api/news`.

## What this does not do

It does not decide prices, stock or who is logged in. That stays on the API. If Render is down, fans still can't load data, but payments are never lost.

## Checking it works

- Hit the Render address directly in a browser: you should see "Use the official app address." (after step 6).
- Try a wrong admin password 6 times quickly: you should be blocked for a minute.
- Place a sandbox order, then restart Render during the payment: the order should still turn paid within a minute or two.

## Testing the code

- Worker: `cd edge && node worker.test.mjs` (no setup).
- API side: `cd backend && python verify_edge.py`.
