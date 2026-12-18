# Security review: December 2026

A review of the whole codebase, done the way an attacker would look at it: the
FastAPI backend, the Cloudflare edge Worker, the React app and service worker,
the admin and agent pages, the hosting headers, and the third-party packages.

**Result:** nothing critical or high. 3 medium and 5 low issues, all fixed in
the same change, each with a test in `backend/verify_security_dec2026.py`
(plus the edge test in `edge/worker.test.mjs`).

Severity scale: **Critical** (anyone can take over or steal data now) ·
**High** (serious damage with little effort) · **Medium** (real damage, but
needs a condition or effort) · **Low** (small impact or hard to use).

---

## Findings

### 1. Agent logins kept for 30 days where ad scripts can read them (Medium)

**What it was:** when a volunteer (agent) logged in, the agent page saved the
login in the browser's permanent storage (`localStorage`) for 30 days. That
storage is shared by every page on khulive.co.ke, including the fan app, which
runs Google's ad and analytics scripts after a visitor accepts cookies. Any
script running on the site can read it.

**How an attacker would use it:** if one of those third-party scripts were
ever compromised (it has happened to big ad networks), it could quietly copy
the agent's login from the phone and use it for up to a month: post fake
results, or delete real ones (any agent may delete any manual result, by
design).

**Fix:** the login now lives in the tab only (`sessionStorage`) and ends when
the tab is closed; server sessions last 3 days instead of 30
(`database.AGENT_SESSION_DAYS`). A login saved the old way is ended on the
server and wiped from permanent storage the next time the page opens.
Files: `frontend/khu-frontend/public/agent.html`, `backend/database.py`.

### 2. Anyone could lock the admin out (Medium)

**What it was:** to stop password guessing from many computers at once, the
admin login locks for everyone after 30 wrong passwords in 15 minutes. But
that meant anyone could lock *you* out on purpose, and keep you out, with a
few addresses and a script. The admin page had no other way in.

**How an attacker would use it:** on a match day, send a wrong password every
30 seconds; the real admin can't log in to fix results.

**Fix:** an emergency way in: **"Locked out? Sign in with your admin token"**
on the admin login. The master `ADMIN_TOKEN` (a long random secret that can't
be guessed) is swapped once for an 8-hour session (`POST /api/admin/session`);
it is not kept in the browser. That route is not part of the password lockout,
but is limited to 10 tries per address per 15 minutes, and only the master
token works there. Files: `backend/main.py`, `frontend/khu-frontend/public/admin.html`.

### 3. The thumbnail route would fetch any YouTube picture (Medium)

**What it was:** the new home-screen thumbnails are fetched by our server
(`/api/yt-thumb/<id>.jpg`) so visitors' phones don't contact YouTube. But it
accepted *any* video id.

**How an attacker would use it:** request thousands of random video ids to
make the server download and hold up to ~60 MB of pictures (it runs on a small
Render instance), push our real thumbnails out of memory, and use our server
as a free image relay.

**Fix:** only videos currently on the home screen get a thumbnail (list kept
in memory for a minute); anything else is refused without fetching. Size cap
lowered to 200 KB (real thumbnails are 15–40 KB), redirects not followed,
connections always closed. File: `backend/home_videos.py`.

### 4. One old copy at the edge could start hundreds of refreshes (Low)

**What it was:** since the last update, copies kept at the edge are served
without counting against the per-address limit (so fans sharing a mobile
network don't block each other). But each request for an *old* copy started
its own background refresh of the API.

**How an attacker would use it:** wait for a page's copy to go old, then send
a burst of requests: each one makes the edge call the backend.

**Fix:** at most one background refresh per page every 10 seconds.
File: `edge/worker.js`.

### 5. Push alerts could be sent to a Google storage address (Low)

**What it was:** alert subscriptions were accepted for any address ending in
`googleapis.com`. That includes Google Cloud Storage upload links, not just
Chrome's push service.

**How an attacker would use it:** register such a link; our server then POSTs
to an address the attacker controls on every live-match alert (wasted work,
and it reveals the server's address).

**Fix:** only the exact push services: `fcm.googleapis.com`,
`android.googleapis.com`, Mozilla's, Apple's and Microsoft's push hosts;
https only, no login part, no unusual port. File: `backend/main.py`.

### 6. A visitor's refresh could override "KHU is blocking us" (Low)

**What it was:** `POST /api/refresh` (pull to refresh) forced a scrape even
when the circuit breaker was open because KHU's site was blocking our server.
One forced scrape every 5 minutes could keep that block going.

**Fix:** while the breaker is open, only the admin can force a scrape;
visitors get a plain message. File: `backend/main.py`.

### 7. Restoring a backup skipped the sponsor-logo check (Low)

**What it was:** uploaded sponsor logos are checked to be real PNG/JPEG/WebP
images, but logos coming back from a backup file were stored with whatever
type the file said (e.g. a web page). It needs the admin login, and the
picture route is locked down so a browser won't run it, so the impact is small.

**Fix:** restored logos get the same check as uploads; anything else is
dropped. File: `backend/insights.py`.

### 8. Admin and agent pages missed some protective headers (Low)

**What it was:** the fan app's pages send headers such as "don't guess file
types", "never send this address to other sites" and "always use HTTPS"; the
admin and agent pages had their own rule without them.

**Fix:** added `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`,
`Strict-Transport-Security`, `Permissions-Policy` and
`Cross-Origin-Opener-Policy` to them. File: `frontend/khu-frontend/vercel.json`.

---

## Checked and found safe

- **Secrets:** no keys, passwords or databases in the repository; `.env` and
  `*.db` are ignored.
- **Logins:** constant-time comparisons; admin browser sessions are signed,
  8-hour tokens (never the master token); agent passwords salted PBKDF2 with
  600,000 rounds; agent session tokens stored hashed; deactivating an agent
  ends their sessions immediately; same error for wrong user / wrong password;
  lockouts per address and per account; IPv6 addresses grouped per /64.
- **Every admin/agent route** requires a valid admin or agent token (all 149
  routes listed and checked).
- **Visitor address** can't be faked: only the edge's secret key unlocks its
  address header; direct calls to Render are refused when `EDGE_KEY` is set.
- **Server fetching other sites (SSRF):** KHU fetches only follow redirects
  that stay on KHU; the logo proxy only accepts KHU image paths; FIH feed
  addresses are locked to fih.hockey; YouTube hosts are fixed.
- **Script injection (XSS):** no raw HTML insertion anywhere in the app, admin
  or agent pages (text only); the search-engine and news pages escape every
  value, including the structured data; sponsor links must be full https
  addresses; uploaded pictures are checked by their actual bytes and served so
  they can never run as a page.
- **Database injection:** every query uses placeholders; the few built from
  names only use the app's own column names.
- **Payments:** M-Pesa callbacks only at a secret address; the amount paid
  must equal the order total; order lookups need the random order code *and*
  the phone number; prices come from the server, never the browser.
- **Edge Worker:** only `/api/...` paths are forwarded (no way to send the
  secret key elsewhere), redirects not followed, visitor headers cleaned,
  login tokens never cached, CORS limited to the app's own addresses.
- **Headers:** strict content security policy, clickjacking blocked, HTTPS
  enforced; API docs and schema off in production.
- **Packages:** `npm audit` 0 vulnerabilities; `pip-audit` no known
  vulnerabilities (December 2026).

## Things only you can do (settings, not code)

1. **Turn on the human check for logins** if it isn't already: set
   `TURNSTILE_SECRET` on the Cloudflare Worker (see `docs/EDGE_SETUP.md`). It
   makes password guessing and lock-out attempts much harder.
2. **Keep `ADMIN_TOKEN` long and private.** It is now also the emergency key.
   If it was ever pasted into a chat, email or screenshot, change it on Render
   (existing admin sessions end when it changes).
3. **Check `EDGE_KEY` and `ALLOWED_ORIGINS` are set on Render.** The server
   logs a warning at start-up if either is missing.

---

## Follow-up, 16 December 2026 (launch checklists)

Checked again against the "make no mistakes" security list and the launch
videos (framework headers, webhook signatures, preview deployments). Changes:

- **Payment reports are confirmed with Safaricom (Medium).** Safaricom does not
  sign M-Pesa callbacks, so the secret address was the only proof a report was
  real: anyone who learned it could mark their own order paid. Now a report
  changes nothing by itself. The API asks Safaricom about that payment (at
  once, then after 4 and 10 seconds; after that the every-minute check takes
  over) and applies only Safaricom's answer. Forged "paid" and forged "failed"
  reports are both ignored. Tests: `verify_shop.py`, `verify_redteam.py`.
- **No double charge after a lost answer (Low).** If the reply to "place order"
  was lost on a bad connection and Pay was tapped again, a second order and a
  second PIN prompt could follow once the first was paid. The app now names
  each checkout (`attempt_id`, kept with the bag) and the server hands back
  the order it already made for that name. Tests: `verify_shop.py` 8b.
- **Server software not announced (Low).** The edge drops `server`,
  `x-powered-by` and Render's `x-render-*`/`rndr-id` headers, and the API
  starts with `--no-server-header`. Hiding this is not the protection itself:
  packages were re-checked (npm: 0 vulnerabilities; every pinned Python
  package checked against PyPI's advisories: none known) and patch updates
  applied.
- **A build script was served publicly (Low).** `generate_icons.py` sat in
  `public/` and was downloadable from the live site; it now lives in
  `frontend/khu-frontend/scripts/`.

Checked and fine: API docs off; no debug output or source maps in the build;
preview deployments need a Vercel sign-in (all but the khulive.co.ke address)
and Render previews are off; no AI model reads user input, so prompt injection
does not apply.

## Git history secret scan, 18 December 2026

Every line ever added in the repo's history was checked: all 357 commits on
every branch, plus the commits of all 73 pull requests (including those whose
branches were deleted, which GitHub keeps public). The gitleaks download was
again stopped by an automatic safety check, so this was a pattern scan instead:
private key blocks; AWS, GitHub, Slack, Google, Stripe and OpenAI/Anthropic
keys; JWTs; addresses with a password in them; Turnstile secrets; and any
`SECRET` / `PASSWORD` / `TOKEN` / `KEY` / `PASSKEY` style value. Matches were
printed masked.

- **An old VAPID private key is in the public history (Low, retired).** The
  first commit (`5eb1f94`, 4 July 2026) hard-coded the push-signing key in
  `backend/push.py`; it was removed on 11 July (`c3d1027`). Its public half was
  derived and compared with the key the live app serves through the edge
  Worker: they differ, so it does not sign today's notifications. No rotation
  needed. Rewriting `main`'s history to remove it is not worth it for a dead
  key. If that key was ever used anywhere else, generate fresh keys there.
- Placeholders only: `VAPID_PRIVATE_KEY_PEM` in `backend/.env.example`
  (`YOUR_KEY_HERE`) and `ADMIN_PASSWORD` in `backend/env.example`.
- No `.env`, key file or agent-account export was ever committed. The
  Turnstile key in `edge-config.js` is the public site key.

Limit: a pattern scan only finds strings shaped like known secrets. A tool
such as gitleaks also flags high-entropy strings in unusual formats; run
`gitleaks git -v` from the repo root to add that check.
