# Security review: December 2026

A review of the whole codebase, done the way an attacker would look at it: the
FastAPI backend, the Cloudflare edge Worker, the React app and service worker,
the admin and agent pages, the hosting headers, and the third-party packages.

**Result:** nothing critical or high. 3 medium and 5 low issues, all fixed in
the same change, each with a test in `backend/verify_security_dec2026.py`
(plus the edge test in `edge/worker.test.mjs`).

**A second review on 29 December 2026 found more, four of them serious.** All are
fixed too: see [the end of this page](#second-review-29-december-2026).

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

## Second review, 29 December 2026

The question this time: what would an experienced attacker do with only the app's
address, or with one stolen agent login? Every attack was tried on a copy of the
app on one computer, never on the live site. The times below come from there.

**Result:** 4 high and 7 medium issues and a list of low ones, all fixed.
Tests: `backend/verify_security_dec2026b.py` (45 of its checks fail on the code
as it was before) and `edge/worker.test.mjs`.

### 1. A picture address could send our server anywhere (High)

**What it was:** the server fetches club crests from KHU's site, and first checks
that the address is KHU's. The check and the program that makes the request read
some addresses differently. In
`http://127.0.0.1:8000\@www.kenyahockeyunion.org/wp-content/x.png` the check saw
KHU, but the request went to `127.0.0.1`.

**How an attacker would use it:** without a login, make our server call any
machine it can reach, learn from the answers which ones exist, and show their own
pictures from our address.

**Fix:** both readings must name the same machine, and only the usual web ports
are allowed. An address with a backslash, a line break or a user name in it is
refused (`where_to`). File: `backend/scraper.py`.

### 2. One request could stop the whole app (High)

**What it was:** when a request does not have the right form, the web framework
answers with a list of what is wrong. That answer repeated the whole request once
for every mistake, and it was put together in the one place where everybody's
requests are served.

**How an attacker would use it:** send 0.9 MB of junk without a login. The app
stood still for 10 to 19 seconds for everyone. Repeat, and it never comes back.

**Fix:** the answer names the first 20 mistakes and repeats nothing. Fans can send
128 KB at most (it was 1 MB). File: `backend/main.py`.

### 3. The search-engine pages had no limit at all (High)

**What it was:** the pages for Google (`/api/seo/...`) are kept at the edge, so
they did not count against the limit per visitor. But a made-up option (`?x=1`)
or a cookie skipped the kept copy, and then nothing counted the request.

**How an attacker would use it:** one simple loop. The site map alone took the
server two thirds of a second, so two requests a second kept it fully busy.

**Fix:** options, cookies and logins are left out for these pages, so the kept
copy always answers. What does reach the API is counted (`RL_SEO`, 300 a minute
per address). Reading the same dates again and again was half of the work of the
slowest pages; they are remembered now. A list of 900 results takes 59 ms where it
took 458. Files: `edge/worker.js`, `edge/wrangler.toml`, `backend/scraper.py`,
`backend/main.py`.

### 4. Crests could fill the server's memory (High)

**What it was:** up to 500 crests were kept in memory, of up to 2 MB each. That is
1 GB, and the server has 512 MB. The same picture with `?x=1`, `?x=2` and so on
counted as a new one every time.

**How an attacker would use it:** ask for one big picture of KHU's again and again,
with a different ending each time. 150 requests kept 315 MB. At the 120 a minute
one visitor may send, the server would have run out of memory in about two minutes.

**Fix:** 40 MB for all crests together. Pictures that are in none of our tables
and lists are fetched 30 times a minute at most, for all visitors together.
Crests wait for KHU in threads of their own. File: `backend/main.py`.

### 5. Match pages held everybody up while KHU's site was slow (Medium)

**What it was:** a match page is read from KHU's site when a fan opens it. While
KHU is slow, or shows its "one moment" page, each of those waits holds one of the
40 threads that serve everybody.

**How an attacker would use it:** open 45 match pages at such a moment. The list of
leagues then took 21 seconds for all other visitors.

**Fix:** six match pages at once, 60 a minute, and none while KHU blocks us. A page
that just failed is not asked for again for a minute. Everybody else gets the page
of the last minute, or the game as it is in our own lists, at once.
File: `backend/main.py`.

### 6. Alerts could be sent to an attacker's machine (Medium)

**What it was:** the same trick as in 1, in the sign-up for alerts.
`https://evil.example\.push.apple.com/x` looked like Apple's address and led to
`evil.example`.

**Fix:** the same check (`where_to`). A key that no real phone can have is refused
as well. File: `backend/main.py`.

### 7. Agents' names could be read by anyone (Medium)

**What it was:** each score carries the name of the person who typed it in. The app
does not show it, but the data behind the app had it: in the results, a
tournament's page, the match history and the match notices.

**Fix:** only the admin and the agents get those names now. Backups still hold
them. Files: `backend/main.py`, `backend/database.py`, `admin.html`, `agent.html`.

### 8. A login written differently walked around the Worker's checks (Medium)

**What it was:** `/api/admin/logi%6e` is the same address as `/api/admin/login` to
the API, but not to the Worker. So its limit of 5 logins a minute and the human
check (Turnstile) were both skipped, and the same for shop orders. The API's own
limits still held: 5 tries per address, then the lockouts.

**Fix:** the Worker reads the address the way the API does before it decides.
File: `edge/worker.js`.

### 9. Anyone could send 30 MB to a staff address (Medium)

**What it was:** the size limit looked at the address, not at the login. All of the
30 MB was read and gone through before the login was checked.

**Fix:** 30 MB only with a valid admin login, 1 MB for agents, 128 KB for
everybody else. The Worker stops reading at the same sizes.
Files: `backend/main.py`, `edge/worker.js`.

### 10. One pasted line could stop the app for 17 seconds (Medium)

**What it was:** in "Paste results", a line with a letter, 5,990 spaces and another
letter took 17 seconds to read, and nobody else was served in that time. It needs
an agent's login. Audit 8 had tested long lines, but not this one.

**Fix:** spaces are reduced to one, and a line is cut at 200 characters.
File: `backend/tournament_ingest.py`.

### 11. KHU's site, once hijacked, could steer or stop our server (Medium)

**What it was:** the library that reads KHU's site (cloudscraper) still knew an old
browser check of Cloudflare's. For any page that looked like that check, it did
what the page said: it waited as long as the page named, and sent an answer to the
address the page named. Our own code read pages of any length.

**How an attacker would use it:** they need to take over KHU's site first. One page
then makes our server send a request to any machine it can reach, past the checks
of point 1, or keeps it waiting for hours. A score of 16,000 digits stopped the
whole app for 15 seconds, and a page without end filled its memory.

**Fix:** that part of the library is switched off (`khu_session`). Cloudflare gave
the old check up years ago. Reading stops at 10 MB, and a page of more than
100,000 tags is not taken apart (a list of 400 games has 14,000). Only the start of
a score or a name is read. One way of reading KHU's league pages followed
redirects to other sites; it stays on KHU's now.
Files: `backend/scraper.py`, `backend/league_seasons.py`, `backend/past_seasons.py`.

### 12. Smaller ones (Low)

- Switching an agent off and on again brought a copied login back to life. Their
  logins are now deleted when they are switched off.
- Phone numbers of shop customers and the addresses of alerts stood in the server's
  request log. They are masked now.
- A flood of other visitors, or a shorter limit with the same name, could reset the
  counter that stops password guessing.
- A table we do not have yet was read from KHU again for every visitor who asked.
- An odd letter in the payment address gave an error 500 instead of "not found".
- A line break in a team's name could add a line to a calendar file.
- A team's page for search engines repeated what a link had added to its address.

### Checked again and found safe

- `npm audit`: 0. `pip-audit`: nothing in the pinned packages. Pillow, which comes
  along with the PDF reader, has one known flaw (CVE-2026-137940) and no fixed
  version yet. It needs a program that does arithmetic on pictures, and the app
  never uses Pillow itself.
- Every line ever added to the repository was searched for keys and passwords
  again. Only the retired key of July 2026 is there, as found on 18 December.
- Every search pattern in the server's code (244 of them) was timed against text
  made to slow it down. The slow ones that are left only get short texts, or
  pages of FIH's and YouTube's.
- All tests pass on Python 3.11.9, the version on Render (two of them only with
  Windows' own way of writing dates, because this was a Windows computer). Those
  that `AGENT.md` asks for on Postgres pass there too, and so does the new one.

### Still open

- On the other kept pages, `?x=1` or a cookie still skips the copy. Those requests
  count against the 120 a minute per visitor, and each costs the API less now.
- An agent's password cannot be changed. To replace one, switch the agent off and
  make a new user name.
- Points 3, 8 and 9 are in the Worker. A merge into `main` updates it too, because
  Cloudflare builds it from there. If the check "Workers Builds: khu-edge" on `main`
  fails, the old Worker stays: run `wrangler deploy` in `edge/` then.

## Third review, 29 December 2026

What was added after the second review was tried in the same way: live scores from
the ground, predictions and groups, alerts about news, what-if tables, the weather,
play-offs, news pictures, the website's own `/api/` and the files for Google Play.
After that, every address anybody can open was measured for what it makes the
database send, and the shop, the logins, the backups and the Worker were read again.
All of it on a copy on one computer, never on the live site.

**Result:** 1 high and 5 medium issues and a list of low ones, all fixed.
Tests: `backend/verify_security_dec2026c.py` (29 of its checks fail on the code as
it was before), `sw.test.mjs`, `ga.test.mjs` and `Predict.test.jsx`.

### 1. One long address could stop the whole app (High)

**What it was:** a game without a page at KHU has an address of our own. It was
taken apart before its length was looked at, and that takes four times as long for
an address twice as long. One of 60,000 signs kept the server busy for 9 to 13
seconds, and nobody else got an answer. No login was needed.

**Fix:** the length is looked at first. An address with a day that does not exist
(2026-99-99) is a game we do not have, no longer an error 500.
Files: `backend/match_plan.py`, `backend/main.py`.

### 2. Addresses of games that do not exist (Medium)

**What it was:** for each such address the server worked out the address of every
game since 2009: a quarter of a second of its time for one small request.

**Fix:** games of other clubs are passed over at once.

### 3. Small requests that made the database send megabytes (Medium)

**What it was:** the database plan counts what is sent. With `?x=1`, `?x=2` and so on
the Worker's copy is skipped, and then these came out of the database every time:
the season's games without a score (600 KB), a news picture (230 KB), a player's
photo, a shop picture or a logo, and the logos of all stores and all sponsors, even
only to count one view of a sponsor. A small program could use up a month's
allowance in a day, and the app would stop.

**Fix:** the server keeps the list for a minute and pictures it was asked for in
memory (`backend/pictures.py`, at most 24 MB; a change on a staff page empties it),
lists are read without the logos, and pictures not yet in memory have a limit of
200 per 10 minutes for one visitor.

### 4. A link for the ground in the wrong hands (Medium)

**What it was:** whoever has the link of a game types the scorer's name. That name
went into the alert to everybody who follows the club, also when it was
"Free tickets: prize.example". Going back and forth between full time and the last
quarter made the Worker throw away all its copies, 240 times a minute.

**Fix:** only what looks like a person's name goes into an alert; the goal itself is
always told. The Worker is told once in ten seconds at most, and only when the
result is another one. 90 requests a minute are enough for one game.

### 5. "Watch live" could lead to another website (Medium)

**What it was:** an agent can add the video of a game. Every address at Facebook was
accepted, also those that lead on to any other website (`l.php?u=`, `dialog/oauth`).
With one stolen agent login, fans could be sent to a false login page.

**Fix:** those are refused, and only the video's own number stays in an address.

### 6. Goods given back twice in the shop (Medium)

**What it was:** when an unpaid order ran out and two people looked at the shop at
that moment, both requests gave its goods back: 3 in stock became 5, and the shop
could sell what it did not have. An order that was paid at the very moment it was
given up could be marked as failed.

**Fix:** whoever changes the order first gives the goods back; the other one sees that
it has changed. File: `backend/shop.py`.

### 7. Smaller ones (Low)

- A fan's predictions and groups were also saved among the app's offline copies and
  could still be seen there after "Delete my predictions". They are not saved now.
- Whoever opened somebody else's prediction link lost their own number, and with it
  their points and groups, without being asked if they had no open predictions.
- Google Analytics could have been told the key of a link for the ground, which
  stands in the page's address after the `#`. It is given the address without that.

### Checked again and found safe

- Codes of groups cannot be guessed (30 wrong tries in 10 minutes for 887 million
  codes). Players' numbers and links for the ground are kept as fingerprints only.
- The news pictures are opened with Pillow since #115, so what the second review said
  about it is no longer true. Its one known flaw (CVE-2026-137940) needs a TIFF
  picture and a function we do not use; the app opens only JPEG, PNG, WebP and GIF
  and looks at the size first. There is no fixed version yet.
- Known flaws in packages: `npm audit` 0, and nothing else in the pinned Python ones.

### Still open

- A link for the ground works from the moment it is made, up to 14 days before the
  game. Give it out on the day, and take it back on the staff page if it gets lost.
