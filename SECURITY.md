# Security review — KHU Live App

Reviewed as an attacker would: every route, every input, every place the app
fetches or stores something. Re-run the checks any time with
`python backend/verify_security.py` (no network needed).

Severity: **High** = someone could take over admin or break the service ·
**Medium** = abuse or data tampering is realistic · **Low** = hardening.

## Fixed

| # | Severity | What was wrong (plain English) | Fix |
|---|---|---|---|
| 1 | High | **Login lockout could be skipped.** The server believed whatever "X-Forwarded-For" header the visitor sent, so an attacker could pretend to be a new person on every guess and try unlimited passwords. | Only the address added by Render's own proxy is trusted (`TRUSTED_PROXY_HOPS`). Added a per-agent-account lockout (10 fails) and a global admin cap (30 fails) so a botnet can't spread guesses across many IPs. |
| 2 | High | **The admin page stored the permanent master key in the browser.** Any script bug on the site, or anyone with the device, could copy a key that never expires. | Admin login now returns a signed 8-hour session token kept in `sessionStorage` (gone when the tab closes). The master `ADMIN_TOKEN` never reaches a browser. Changing `ADMIN_TOKEN` instantly kills every session. |
| 3 | High | **Text injection in admin/agent pages.** Team and player names were pasted into the page as HTML, so a crafted name could run a script inside an admin's browser. | Pages now build content with text nodes only (no `innerHTML`). Tested with hostile names. |
| 4 | High | **Anyone could send a notification to every subscriber** (`/api/push/test`) and **start a full scrape** (`/api/refresh`, which also held the request open for minutes). | Test push is admin-only. Refresh runs in the background, one at a time, once per 5 minutes. |
| 5 | Medium | **The server could be tricked into fetching other addresses.** Image/page fetches followed redirects anywhere; a redirect on the KHU site could point at internal addresses. | `safe_get()` follows redirects only while every hop is on kenyahockeyunion.org. Push subscriptions only accept real push services (Google, Mozilla, Microsoft, Apple). |
| 6 | Medium | **Logo proxy had no size limit and accepted SVG** (SVG can carry scripts). Many different URLs could fill server memory. | 2 MB cap, PNG/JPEG/GIF/WebP/ICO only, `nosniff` + sandbox CSP, rate-limited. |
| 7 | Medium | **`/api/match` would fetch any page on KHU's site** on request, so someone could make our server hammer KHU (and get our IP blocked). | Only matches already in our own fixtures/results are fetched; rate-limited. |
| 8 | Medium | **No rate limits on public endpoints.** | Per-IP limits on team, match, logo, push and login routes. |
| 9 | Medium | **An agent account could overwrite the standings table and player stats.** Agents only need to enter results. | Team-stats and player-stats routes are admin-only. |
| 10 | Medium | **No browser security headers** (no CSP, framing allowed → clickjacking, no HSTS). | `frontend/khu-frontend/vercel.json` adds CSP, frame-ancestors none, HSTS, nosniff, referrer and permissions policies; admin/agent pages are also `noindex` and uncacheable. The API sends nosniff/DENY/HSTS and `no-store` on admin routes. |
| 11 | Medium | **Outdated libraries with known CVEs**: FastAPI/Starlette (multipart DoS), python-multipart, pdfminer (unsafe pickle in crafted PDFs), requests, axios. | Upgraded and pinned in `requirements.txt` / `package.json`; all tests re-run on a clean install. |
| 12 | Medium | **Unlimited input sizes** (names, lists, scores) and **unlimited push subscriptions.** | Length/range limits on every input model; 5,000-subscription cap; max 60 favourites. |
| 13 | Low | Weak password handling: 100k PBKDF2 rounds, 6-character minimum. | 600k rounds for new passwords, old hashes upgrade automatically at next login; minimum 10 characters. |
| 14 | Low | `/docs` and `/openapi.json` listed every admin route publicly. | Off unless `KHU_ENABLE_DOCS=1`. |
| 15 | Low | CORS allowed credentials and every method/header. | No credentials (auth uses headers), only the methods/headers the app uses; a warning is logged if `ALLOWED_ORIGINS` is unset. |
| 16 | Low | A push payload could in theory open another website. | Notification clicks stay on the app's own origin. |
| 17 | Low | Raw scraped pages were written to disk on failures. | Only when `KHU_DEBUG_DUMP=1`. |
| 18 | Medium | **Session tokens were stored as-is** in the database. | Agent sessions are stored as SHA-256 hashes; a database leak no longer gives usable sessions. |
| 19 | Medium | **Player photos could carry scripts or be fake images.** | Photos are accepted only as PNG/JPEG/WebP judged by the file's own first bytes (SVG refused), capped at 300 KB, served with `nosniff` and a sandbox CSP. The admin/agent forms shrink photos in the browser first. Only admins can delete a profile. |
| 20 | Medium | **The squad importer could be pointed at other sites.** | It only fetches pages and images through `safe_get()` (KHU's own host, redirects checked), is admin-only, rate-limited, and runs one at a time. It never overwrites data an admin or agent entered. |

## Checked and found safe
SQL injection (every query is parameterised) · HTML injection in the React app
(no `dangerouslySetInnerHTML`, no raw `innerHTML`) · secrets in git history
(only a retired VAPID key from July 2026, no longer used; see
`docs/SECURITY_REVIEW_2026-12.md`; `.env` and the database are ignored) · constant-time secret
comparison · agent deactivation takes effect immediately · uploaded PDFs are
admin-only and size-capped.

## Still open — your decision
- **Player photos are personal data.** Only add a photo with the player's permission (a parent or guardian's for anyone under 18). Do not store dates of birth, addresses or phone numbers; the app has no field for them. Any profile or photo can be removed from the admin or agent Players form.
- **Page security policy:** `admin.html` and `agent.html` allow images only from the site itself and `data:` (no `blob:`). Code that previews uploads must read files with `FileReader`, not `URL.createObjectURL`.
- **Rotate `ADMIN_TOKEN` after deploying this.** Before the fix it lived in
  browsers; a new value also invalidates any old session. Use a 40+ character
  random string.
- Agents can delete *any* manual result (a deliberate choice documented in the
  code). Say if you want agents limited to their own entries.
- One shared admin password, no 2-factor sign-in.
- Push subscribe/unsubscribe are public by design; the long subscription URL is
  the only secret, and they are now rate-limited and capped.
- Rate limits live in memory (reset on restart; fine for one Render instance).
- (Resolved November 2026: the frontend moved from Create React App to Vite; `npm audit` now reports 0 vulnerabilities.)
- This was a code review plus local attack simulations. It was not a test of the
  live Render/Vercel deployment.

## New settings (all optional)
`TRUSTED_PROXY_HOPS` (default 1) · `KHU_ENABLE_DOCS` · `KHU_DEBUG_DUMP`.
Keep `ALLOWED_ORIGINS` set to your Vercel address(es) only.


## Shop and payments

- Prices, totals and delivery fees are always computed on the server from the product list; quantities are capped, so a tampered request cannot change what is charged.
- Stock is reserved in one atomic step when an order is created and released if payment fails, times out (15 minutes) or the order is cancelled, so the last item cannot be sold twice.
- An order is marked paid only by Safaricom's callback (sent to a URL containing a secret, compared in constant time) or by the server's own query to Safaricom, and only when the amount matches. The browser can never mark an order paid. Repeated callbacks are harmless.
- Rate limits: 6 orders per 10 minutes per IP and 4 per hour per phone number; order status needs the order code and the phone number.
- Customer name, phone and address are personal data: shown only on the admin page, included in the nightly backup, and covered by the privacy notice. M-Pesa keys live only in Render environment variables.
- Admin store/product text is shown with `textContent`, never HTML; product pictures are checked by their bytes (no SVG).

### Shop review findings (attacker view) and fixes

| # | Weakness | Severity | Fix |
|---|---|---|---|
| 1 | Anyone could place unpaid orders (typing any phone number) to lock stock for 15 minutes each, or to flood a stranger's phone with M-Pesa prompts | Medium | A phone with a payment waiting cannot get another; 3 orders per phone per hour; one visitor can hold at most 2 unpaid orders at once |
| 2 | A "payment succeeded" callback with no amount would have been accepted as paid | Medium (needs the callback secret) | Callbacks without an amount are never marked paid; the admin is told to check M-Pesa |
| 3 | The secret callback URL appeared in the server's request log | Low | The secret is masked in logs |
| 4 | Existing: fresh Postgres could lose the match-notice tables | Low | Committed on creation |

Still your decision: a determined attacker with many phone numbers and IP addresses could still tie up a small catalogue for short periods. Keep stock counts honest, watch the *Waiting for payment* count on the Shop tab, and rotate `MPESA_CALLBACK_SECRET` if the logs were ever shared.

## Edge layer (optional Cloudflare Worker)

- Flood and password-guess limits run on Cloudflare before traffic reaches Render; logins and shop orders can require a Turnstile human check.
- With `EDGE_KEY` set on Render, requests lacking the Worker's secret key get 403 (except `/api/health`, browser preflight and Safaricom's secret-URL callback). The visitor address is taken from the Worker only when that key matches, so nobody can fake it.
- The M-Pesa callback goes through the Worker, which saves a report if Render is down and re-sends it every minute (up to 24 hours). The API also checks waiting orders with Safaricom every minute, so a missed report cannot leave a paid order stuck.
- The secret keys (`EDGE_KEY`, Turnstile secret, callback secret) live only in Cloudflare and Render settings. The Turnstile *site key* in `edge-config.js` is public by design.
- Orders status lookups are no longer stored in the phone's offline cache.
- The website passes `khulive.co.ke/api/...` on to the Worker (since 29 December 2026). Only the public pages in the Worker's `CACHE_RULES` can be read that way: no orders, votes, admin or agent routes, no logins or cookies, and only JSON and plain pictures, never something a browser could run as a page of the website itself. See "The way through the website" in `docs/EDGE_SETUP.md`.

## Full audit (November 2026) — findings and fixes

Method: every one of the 101 API routes checked for an authorisation call in its handler (the only admin path without one is the login itself; agents can reach only the match-day routes); every database query checked for safe parameters; the pages checked for HTML injection (none: no `innerHTML`); Python libraries checked with `pip-audit` (no known flaws) and the packages shipped to browsers with `npm audit` (none flagged; the remaining warnings are build tooling that never reaches fans).

| # | Weakness | Severity | Fix |
|---|---|---|---|
| 1 | Anyone could send a huge request (60 MB tested) to a public address; the server read and parsed all of it before any check, a cheap way to exhaust memory and CPU | Medium | Body limits before anything is read: 1 MB for fans, 30 MB for admin/agent, also for chunked uploads with no declared size (413). Since 29 December 2026: 128 KB for fans, 1 MB for agents, 30 MB only with an admin login |
| 2 | Anyone could stuff the push-notification list with junk subscriptions (fake keys), crowding out real fans | Low | Subscription keys must have the real browser format (65-byte public key, 16-byte secret) |
| 3 | Anyone could inflate a sponsor's views and clicks (60 a minute from one connection) | Low | Per visitor and sponsor: at most 3 clicks and 40 views counted per hour |

Accepted risks, your decision:
- `POST /api/refresh` is public by design (pull-to-refresh). It is limited to one real scrape every 5 minutes for everyone, but a determined visitor can use up that slot. Impact: at worst slightly staler data. Make it admin-only if this ever matters.
- Agent logins lock an account for 15 minutes after 10 failed tries, so someone who knows an agent's username could keep that agent locked out. The Worker's per-visitor limit softens this.
- Push unsubscribe and favourites are keyed by the subscription address, which works like a password held only by that phone.

## Audit 3 (November 2026) — new code since audit 2: match corrections and the page cache

Method: attacker's-eye review of everything added since the last audit, plus a re-run of the full checks (all 6 test suites, `pip-audit` clean, `npm audit` for shipped packages clean, secrets scan of the repository clean, no `innerHTML`/`eval` anywhere in the pages, server-side fetches still limited to kenyahockeyunion.org images and pages the app already knows).

| # | Weakness | Severity | Fix |
|---|---|---|---|
| 1 | A damaged or hand-edited backup file could put a correction with nonsense values (for example a score of "abc") into the database. Every refresh would then fail on it, freezing fixtures and results at their last values until someone found and removed it. Needs the admin token to restore, so it is a safety net more than an attack, but one bad file would stop the live data. | Medium | Restore now checks every correction (league, date, names, lengths, scores 0-99 and both-or-neither, at least one real change), computes the storage key itself, and drops unknown fields. Invalid entries are skipped and counted. |
| 2 | Even with clean input, one failing correction could abort the whole refresh. | Medium | Each correction is applied on its own; a failing one is logged and skipped, the match stays as KHU shows it, and its archive record is kept. |
| 3 | The page cache kept live match details for 60 seconds, longer than the app's own 15-second rule for live matches. | Low | Match details are cached for 15 seconds, the same as live scores. |

Checked and found safe (attacker view):
- **Cache poisoning:** the cache key is the full address with options sorted, so two different questions never share an answer. Only one cached page changes with who is asking: a tournament's own page tells the admin and the agents who entered a score (since 29 December 2026). Requests carrying a token, cookie or Authorization header are never cached or served from the cache. Only successful JSON answers are stored; 404s, errors and anything marked `no-store` are not.
- **Cross-site reads of cached copies:** the stored copy carries no CORS permission; permission is added per request, only for our own sites.
- **Forging the "someone saved a change" signal:** it is only set after a successful admin or agent write through the Worker, and its storage address is not reachable by any visitor request.
- **Match corrections:** admin-only (401 without the token, tested on set, list, delete and export); agents cannot use them; replacement teams must exist in the league table; text is shown with `textContent` only.

Accepted risks, your decision:
- A visitor can add random options (`?x=1`, `?x=2`, ...) to a cached address to skip the cache. That costs no more than having no cache, and the per-visitor rate limits still apply. I did not restrict which options are allowed, because forgetting one real option would show fans the wrong data. (The search-engine pages had no such limit. Since 29 December 2026 they ignore options and cookies.)
- Cached pages can be up to 2 minutes old for fans (15 seconds for live data), and up to an hour old if Render is failing.

## Audit 4 (November 2026) — shop attacked as a buyer, a forger and a snooper

Method: a dedicated attacker script (`backend/verify_redteam.py`, 120 checks, passes on SQLite and Postgres) run against a full local copy of the shop, plus a re-read of the ordering and payment code. The live site, the Worker and Render could not be reached from the build environment, so everything below was tested locally; the "Check these on the live site" list at the end covers the part only you can test.

| # | Weakness | Severity | Fix |
|---|---|---|---|
| 1 | A payment report with an amount that is not a number ("abc", NaN, infinity) crashed the handler with a server error instead of being ignored. Only the sender of a report to the secret callback address could trigger it, but a crash on every retry is noise at best and a nuisance at worst. | Low | The amount is now converted safely; anything that is not a clean number counts as a mismatch, the order stays unpaid and is flagged for a human check. |

Attacks tried that were stopped (all passing): negative, zero, fractional, text and huge quantities; the same item split across lines to beat the per-item limit; a bad line late in an order keeping earlier stock; buyer-supplied price, total, status and delivery fee (ignored); another store's product, hidden products, closed stores; SQL injection and script text in every field and in the order lookup; path tricks and over-long ids on every public shop address; Arabic-Indic digits and letters in phone numbers; wrong, near-miss, empty and over-long callback secrets; forged payment reports with wrong, missing, negative, huge, text, NaN, null and list amounts, malformed bodies and oversized bodies; replays of a genuine report and of a failure after payment; twelve buyers grabbing the last item at once (exactly one wins, stock never below zero); visitors and guessed tokens against every admin shop address; customer details leaking in public or customer views; broken JSON, form posts, other HTTP methods, cross-site permission requests.

Accepted risks (your decision):
- Anyone can type any phone number at checkout, so a stranger can make that person's phone show an M-Pesa prompt. This is limited by the human check, one waiting payment per number, three per number per hour, a couple of unpaid orders per visitor and the Worker's flood limits. It cannot be removed completely without making buyers log in.
- A payment that arrives after the 15-minute hold is still honoured (the customer really paid). If the stock was sold meanwhile, the order is flagged "refund or fulfil by hand" in the admin page.

### Check these on the live site (5 minutes, no tools needed)
1. Open `https://khu-backend.onrender.com/api/standings/all` in a browser. Expected: an error page or "forbidden", NOT table data. If you see data, `EDGE_KEY` is not set on Render and the Worker's protection can be walked around.
2. Open `https://khu-backend.onrender.com/docs` and `/openapi.json`. Expected: not found.
3. Open `https://khu-edge.geoduor.workers.dev/api/admin/shop/overview`. Expected: "Missing or invalid admin token".
4. Open `https://khu-live-app.vercel.app/admin.html` without logging in. Expected: only a login box, no data.
5. At checkout the "I am not a robot" box must appear and the order must be refused if you skip it.
6. After Daraja go-live: place one small real order, confirm it turns "paid" in the admin page, then refund it.

## Audit 5 (November 2026) — whole codebase re-read as an attacker: logins, uploads, restore, importers, Worker, admin pages

Method: a fresh read of the sign-in and session code, the request middleware, every restore/import path, the file and image handlers, the server-side fetchers, the Cloudflare Worker and the admin/agent pages, looking for things the first four audits did not cover. New regression tests: `backend/verify_audit5.py` (28 checks; they fail on the old code and pass now) and four more in `edge/worker.test.mjs`. All earlier suites still pass. As before, this was a code review plus local attack simulations; the live Render, Vercel and Worker deployments could not be reached from the build environment.

| # | Weakness (plain English) | Severity | Fix |
|---|---|---|---|
| 1 | **One person could look like billions of visitors.** Every phone or home connection on IPv6 is given a whole block of about 18 quintillion addresses. The login lockout and every rate limit counted each address separately, so an attacker could change address on every try and never be locked out or slowed (on the API and on the Worker). | Medium | Both now count an IPv6 connection by its /64 block (the unit one connection owns); IPv4 is unchanged. `_ip_bucket()` in `main.py`, `ipKey()` in `edge/worker.js`. |
| 2 | **The admin lockout could be wiped out of memory.** When the failed-login table reached 20,000 entries the server threw away the *oldest* one, which is exactly the "admin account" counter. An attacker flooding it with fresh addresses could reset the counter and keep guessing. Merely *checking* an address also added an entry, which made the flood cheap. | Medium | Expired entries are dropped first, then address entries; the admin counter is never dropped, and checking an address no longer creates entries. |
| 3 | **The image proxy would fetch any page on KHU's site**, not only images (home page, search results, feeds, `wp-admin`), up to 240 a minute per visitor, and failed requests were never remembered. Every one is a real request to KHU from our server's address, which KHU already blocks when it sees too much (the "scraper stalled" problem). Audit 1 closed the same hole on `/api/match`; this one was missed. | Medium | Only `https://kenyahockeyunion.org/wp-content/...` is accepted (no `..`, no encoded dots, 300 characters at most), and an address that failed is not requested again for 10 minutes. |
| 4 | **Agent "Log out" only forgot the token on that phone.** The token itself stayed valid for 30 days on the server, so one copied from a shared or lost phone kept working. | Medium | New `POST /api/agent/logout` deletes the session on the server; the agent page calls it. Other sessions of the same agent are unaffected. |
| 5 | A season label ending in a newline slipped past the format check (`$` allows a trailing newline). | Low | Whole-string match. |
| 6 | A broken PDF upload returned the raw Python error text to the browser. | Low | Plain message; the detail goes to the server log only. |
| 7 | If `EDGE_KEY` is missing on Render the API quietly accepts direct traffic and the Worker's flood and password limits can be walked around. | Low | A loud warning is now written to the Render log at start-up when `EDGE_KEY` is unset. |

Checked and found safe (attacker view): admin session signing and expiry (constant-time, forged and expired tokens refused); master-token and password comparisons (constant-time); the "no such user" login path spends the same time as a real one; agent sessions are stored hashed and a deactivated agent loses access at once; every `/api/admin/*` write route checks the admin token (agents reach only the match-day routes); request-size limits run before any body is read; sponsor links must be `https://` with no embedded password and are shown as text and a plain link; sponsor and shop pictures are checked by their first bytes and served with `nosniff` and a sandbox policy; the Worker strips any `x-edge-*`, `cf-*` and `x-forwarded-for` headers a visitor sends, never caches anything carrying a token or cookie, and only echoes our own sites in CORS; no `innerHTML`, `eval` or `document.write` in the admin, agent or React code.

Still open — your decision (not changed, because each is a trade-off or needs a deliberate choice):
- **Locking out the real admin.** Thirty wrong passwords in 15 minutes lock admin sign-in for everyone, so an attacker can keep you out of the login page (not out of a session you already hold, which lasts 8 hours). The Worker's per-visitor limit and Turnstile make it costly; keep Turnstile switched on.
- **Admin sessions cannot be ended one at a time.** They are signed, not stored. To end all of them, change `ADMIN_TOKEN` on Render.
- **Agent logins** were kept in the phone's `localStorage` for 30 days. Changed in December 2026: they live in the tab only and last 3 days.
- **Restore trusts a backup file.** Only an admin can restore, and corrections are re-checked, but shop rows (prices, image types, order status) and season data are loaded as they come. Keep backup files private and only restore files you made. The bucket's own access keys (`BACKUP_S3_*`) are the thing to protect.
- **The admin and agent pages allow inline scripts** (`'unsafe-inline'` in their security policy) because the pages are single files. Nothing injects markup today (no `innerHTML`); moving the script to its own file would let that be tightened.
- **Turnstile is off until `TURNSTILE_SECRET` is set** in the Worker (by design, documented in `docs/EDGE_SETUP.md`).

### Check these on the live site after deploying (2 minutes)
1. Render log at start-up must NOT contain "EDGE_KEY is not set". If it does, set `EDGE_KEY` (same value as in the Worker).
2. In the agent page, log in, press Log out, then press the browser Back button: you should be asked to log in again.
3. Team logos still show on Home, Table and Fixtures (if a logo is missing, send me its address; it means KHU serves it from outside `/wp-content/`).

## Audit 6 (November 2026) — everything added since audit 5, attacked again

Method: re-read the new code (custom domain and old-address redirect, "we moved" screen, Google Analytics, table-mode admin routes, delete-a-manual-result purge, live-watch, restore of table modes) plus the full set of checks: every earlier test suite passes, `pip-audit` clean, `npm audit --omit=dev` shows only the known build-tool packages (none ship to visitors), secrets scan clean, no `innerHTML`/`eval`/`document.write` anywhere. New test: `backend/verify_audit6.py`. The live site could not be reached from the build environment.

| # | Weakness (plain English) | Severity | Fix |
|---|---|---|---|
| 1 | **Deleting a manual result (or uploading a fixtures PDF) stamped old data as "freshly scraped".** If the scraper was stalled, one edit made the saved copy look new, so after a restart the stalled-scraper monitor (`/api/health?strict=1`) could stay quiet while fans saw stale scores. | Low | These edits now save the data without touching the "scraped at" time or the success flag (`keep_timestamp` in `save_fixtures_results`). |
| 2 | `robots.txt` listed `/admin` and `/agent`, pointing strangers at the login pages. | Low | Removed. Both pages already send `noindex, nofollow` (header and meta tag), which is the correct way to keep them out of Google. |

Checked and found safe: the new `/api/admin/table-mode/*` routes need the admin token (401 otherwise) and accept only known league names; restore filters table-mode names the same way; the old-address redirect always goes to `https://khulive.co.ke` plus the visitor's path, so it cannot be used to send people to another site; the Google Analytics loader only accepts an ID shaped like `G-XXXX`, honours Do Not Track, and the page's security policy allows only Google's own analytics addresses; the Worker still echoes only the three listed origins.

Follow-up (headers hardening): the security policy now allows only your exact Worker address (`khu-edge.geoduor.workers.dev`) instead of any `*.workers.dev`, on the public site and the admin/agent pages. If the Worker is ever renamed or moved to your own domain, update `vercel.json` and `edge-config.js` together. The public pages also now send `Access-Control-Allow-Origin: https://khulive.co.ke` (instead of `*`), `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Resource-Policy: same-site`. COEP is deliberately not set because it breaks Turnstile and Analytics.

Still open:
- (Resolved: the frontend now builds with Vite, so the old build-tool alerts are gone.)

## Cookie consent and AdSense (November 2026)

Google Analytics and Google AdSense now load **only after the visitor taps Accept** (`src/utils/consent.js`). Before a choice, after Decline, and for browsers sending Do Not Track / Global Privacy Control, no request goes to Google. Revoking after Accept removes Google's cookies and reloads the app. AdSense also needs `REACT_APP_ADSENSE_ID` (public Publisher ID) set in Vercel; without it nothing ad-related loads. Site ownership is shown with a meta tag and `public/ads.txt` (no script, no cookies). The public pages' security policy was widened for Google's ad domains (script, frame, image and connect sources, each limited to named Google hosts); the admin, agent and shop-checkout pages carry no ads. This was tested with stubbed Google responses only: after approval, check the browser console on a real ad page for any blocked address and tell the developer.

## Reviews of December 2026

All three are written up in [docs/SECURITY_REVIEW_2026-12.md](docs/SECURITY_REVIEW_2026-12.md). The second one (29 December) tried the app as an experienced attacker would. It found 4 high and 7 medium issues, all fixed: a picture address that sent our server to other machines, one request that stopped the whole app, search-engine pages without a limit, crests that filled the memory, match pages that held everybody up, alerts sent to an attacker's address, agents' names in public data, a login that walked around the Worker, 30 MB without a login, a pasted line that took 17 seconds, and pages of a hijacked KHU site that could steer or stop our server.

The third one, the same day, tried the features added after the second. It found 1 high and 5 medium issues, all fixed: one long address that stopped the whole app, game addresses that made it search the whole archive, small requests that made the database send megabytes, a link for the ground that could put advertising into fans' alerts, a "Watch live" button that led to other websites, and shop goods that could be given back twice.

## Since audit 8 (10–12 December 2026)

New outside sources were added after audit 8, built with the same rules (checked by their own tests):

- **Match centre** (`match_centre.py`): reads FIH's match-centre data only for ids that came from FIH's own feed and match a strict UUID pattern; names are cut to 60 plain characters, only known event types are kept, numbers must be small whole numbers, and the data must name the same two teams as our game or it is ignored. Public endpoint is read-only.
- **Automatic highlights** (`yt_highlights.py`): reads one configured channel's public feed with plain patterns (no XML entity expansion, size-capped); only 11-character video ids are stored; never replaces a highlight already set.
- **Live-score caching**: the Worker no longer serves old copies of live routes; this changes freshness only, not who can reach what.
- **Data provider**: match-centre data belongs to FIH's provider (Sportradar). It is fetched sparingly and credited; `MATCH_CENTRE_ENABLED=0` stops it at once if FIH or the provider objects.

## Audit 8 (9 December 2026) — paste-results, FIH team codes, Cups redesign

Scope: `POST /api/admin/tournaments/{id}/paste-results` and `tournament_ingest.py`, the NGR alias, and the new Cups screens. **No high or medium issues.** Two low ones fixed.

| # | Severity | Attacker's idea | Result |
|---|---|---|---|
| 1 | Info | Paste without a token, a wrong token, or a deactivated agent's token. | 401. Same check as every other score write. |
| 2 | Info | Use paste to change a final score, create a fake game, or invent a team. | Refused. Paste only fills empty scores of games that already exist; it never overwrites, never creates games or teams. Stricter than the single-score editor. |
| 3 | Info | Slow-regex attack: one huge line built to make the parser hang (6,000 characters of spaces/digits/dashes). | Each case parses in about a millisecond. Text is capped at 6,000 characters and 200 lines. **Not enough:** a line with 5,990 spaces between two letters took 17 seconds. Fixed on 29 December 2026. |
| 4 | Info | Put HTML or script in a pasted line so it runs in the admin page. | The report is shown with text nodes only (never `innerHTML`); a browser test confirms no element is created. |
| 5 | **Low — fixed** | Hammer the endpoint with a stolen agent token to load the server. | Now rate-limited to 30 calls a minute per address (429 after that). |
| 6 | **Low — fixed** | Paste a 6,000-letter "team name" so it is echoed back in the report. | The echoed name is now cut to 40 characters. |
| 7 | Info | Cups redesign: team names, descriptions and badges. | All rendered as React text; the badge colour is a number computed in the app, not taken from data. No new network calls or third-party content. |
| 8 | Info | Seed re-import on restart wiping pasted scores. | It only refreshes games that have no score and were never edited by a person. |

Tests: `verify_ingest.py` (now 33 checks, including the two fixes) and the existing security, red-team and robustness suites pass.

## Audit 7 (December 2026) — everything added since audit 6, attacked again

Scope: the Vite build, admin redesign, cookie consent + AdSense, address-based tabs (`#/results`), the Terms / Refunds / About pages and contact email, the Hockey5s World Cup data, and a re-run of every test. **No new vulnerabilities found.**

| # | Severity | What was checked (attacker's view) | Result |
|---|---|---|---|
| 1 | Info | **Address tricks.** `#/table/<anything>` is read from the web address. A hostile value (`<script>`, `../../`, 80 letters, `javascript:`) could try to inject markup or call a strange API path. | Safe. Only five known tab names are accepted and a league must match `[a-z0-9_-]{1,60}`; anything else opens Home. Covered by `tabHash.test.js` and a browser test. |
| 2 | Info | **Markup injection.** Searched all pages and code for `innerHTML`, `outerHTML`, `document.write`, `eval`, `new Function`, `dangerouslySetInnerHTML`. | None used. The only hits are comments saying "never innerHTML". |
| 3 | Info | **Secrets in the built site.** Searched the production build for keys, tokens and `.map` source maps. | None. The only matches were the words "secret key" in help text. No source maps are published. |
| 4 | Info | **New pages.** `terms`, `refunds`, `about`, `privacy`. | Plain HTML, no scripts, no inline handlers. They sit behind the strict public security policy. External links use `rel="noopener"`. |
| 5 | Low | **Contact email is public** (geofryoduor108@gmail.com), so it will attract spam and phishing. | Accepted. Use a separate address for the site when the new domain mailbox exists. |
| 6 | Low | **Every `REACT_APP_*` variable set in Vercel is copied into the public site** (that is how Create React App always worked). | By design. Only put public values there (API address, GA ID, AdSense publisher ID). Never put a secret in a `REACT_APP_` variable. |
| 7 | Info | **Tournament writes.** Hockey5s and other tournament endpoints. | Admin-only to add, edit or delete. Agents can only score an existing fixture, with team names limited to that tournament's roster; stage, date and venue are locked. |
| 8 | Info | **Seed data.** The tournament seed is loaded with parameterised SQL and never overwrites a game that has a score or was edited by a person. Retiring an old event id only removes it if no score was entered. | Safe. `verify_u18.py` tests the upgrade path. |
| 9 | Info | **Dependencies.** `npm audit` (frontend) and `pip-audit` (backend). | 0 known vulnerabilities in both. |

**A flaky test, not a hole.** `verify_security.py` failed about 1 run in 256 on "tampered session rejected": it "tampered" a login token by writing `00` over its last two characters, and when the token already ended in `00` nothing changed. It now changes the last character to a different one every time.

**Still your decisions (unchanged):** rotate `ADMIN_TOKEN` on Render; put `TURNSTILE_SECRET` in the **Cloudflare Worker** (not Render) and the public site key in the frontend; get a parent's permission before showing a player's photo (under-18s); and test M-Pesa callbacks on the live Daraja set-up before taking real payments.

## Contributor access (November 2026)

A contributor was added with the **Write** role. What that role can and cannot do, and the settings that keep it safe.

**He can:** create and delete his own branches, push to them, open pull requests, comment, open issues.
**He cannot:** change `main` (the "Protect main" ruleset requires a pull request, one approval and a code-owner review), change repository settings or rulesets, see Render, Vercel or Cloudflare, or read any secret. No secrets are stored in the repository or its history (checked: current files and every commit on every branch, November 2026).

Settings that must stay as they are:
1. Ruleset "Protect main" is **Active**, and its bypass list contains only the owner (Repository admin).
2. His role is **Write**, never Maintain or Admin (Admin could switch the ruleset off).
3. `CODEOWNERS` has `* @Geoduor`, so every file needs the owner's approval. Only the owner may be a code owner.
4. There is **one GitHub Actions workflow**, `.github/workflows/ci.yml`. It only runs the tests, has read-only rights and uses no secrets. Any other file under `.github/workflows/`, or a change to this one, is a red flag. In Settings → Actions → General keep "Require approval for all outside collaborators" and set Workflow permissions to **Read repository contents**.
5. Render: Pull Request Previews **Disabled**; auto-deploy tracks `main` only.
6. Vercel: the `khu-live-app` project holds one variable (`REACT_APP_API_URL`, the public backend address). Do not add secrets to it. Other Vercel projects (`buddy`, `off-pitch`) are separate and not reachable from this repository.
7. Cloudflare builds and deploys the Worker from `main` at every merge (Workers Builds). Builds for all other branches must be **off** (Cloudflare → `khu-edge` → Settings → Build → Branch control): such a build runs the branch's own code with a key that may change the Worker.
8. Secret scanning and push protection are on (free for public repositories).
9. Uptime monitor on `/api/health?strict=1` (docs/MONITORING.md) so a stalled scraper is noticed within minutes.

How a takeover could still happen: only by the owner approving a pull request that hides something. Use `docs/REVIEWING_PRS.md` and run `python3 scripts/pr_risk_check.py origin/main origin/<branch>` before approving.

### Frontend dependency audit (November 2026)

**Update: the frontend now builds with Vite instead of Create React App. `npm audit` reports 0 vulnerabilities and the notes below are kept only as history.**

`npm audit` lists known issues in the frontend's packages. What matters is whether the vulnerable code reaches visitors.

- Packages that ship to visitors' phones: `react`, `react-dom`, `axios`, `web-vitals` and their dependencies. Checked: **none of the flagged packages appears in the built JavaScript** (searched `build/static/js` for each one).
- The flagged packages are build and dev-server tools that come with `react-scripts` (webpack-dev-server, svgo, postcss, workbox and similar). They run on the developer's machine and on Vercel's build machine, never in a visitor's browser.
- `npm audit fix` (no `--force`) took the count from 51 to 36 and removed both critical findings, with the build and tests passing. The rest need `npm audit fix --force`, which downgrades `react-scripts` and breaks the build. They go away only by moving off Create React App (for example to Vite), a bigger job that is not urgent.
- `@testing-library/user-event` was unused and has been removed. `@testing-library/dom` stays: `@testing-library/react` requires it.
- Re-run `npm audit` before approving any pull request that touches `package.json` or the lock file.
