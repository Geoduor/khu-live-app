# AGENT.md — KHU Live App

Context file for anyone (human or AI) picking up work on this repo. Read
this before touching `scraper.py`, the fixtures/results pipeline, or the
matching system — most "why is this written so weirdly" questions are
answered below. See also `PRD.md`, `ARCHITECTURE.md`, and `API.md` for
deeper detail on each area.

---

## What this is

A personal fan project providing live scores, standings, fixtures, team
info, and now manual-entry tooling for **Kenya Hockey Union** leagues.
Not affiliated with KHU — clearly labeled "Unofficial Fan App"
everywhere a user would see it.

- **Backend:** FastAPI + BeautifulSoup, deployed on Render (paid instance)
- **Database:** Supabase Postgres when `DATABASE_URL` is set, otherwise
  local SQLite (same code; `dbconn.py` translates between them)
- **Frontend:** React 19 PWA built with Vite, deployed on Vercel
- **Edge:** optional Cloudflare Worker in front of the API (`edge/`)
- **Data sources:** live scrape of `kenyahockeyunion.org` (the calendar page
  of each league, see below), KHU's own published
  season-calendar PDFs, and manually-entered results from admin/agents
- **Repo:** `github.com/Geoduor/khu-live-app`

## Ground rule — read this first

**No hallucinated data. Ever.** Every score, standing, and fixture shown
in the app must trace back to something KHU actually published. If a
scraper can't find something, show an empty/error state — never guess,
interpolate, or carry over stale-looking-plausible data silently.

---

## Architecture (see ARCHITECTURE.md for full detail)

```
backend/
  main.py            FastAPI app, routes, scheduler, cache, merge/backfill logic, agent auth
  scraper.py         All kenyahockeyunion.org scraping — standings, team-page-based results, name corrections
  pdf_fixtures.py    KHU season-calendar PDF parsing
  database.py        All persistence — cache, PDF fixtures, manual results, agents, tournaments, shop...
  dbconn.py          Postgres (DATABASE_URL) or SQLite connection, with SQL translation
  push.py            Web Push (VAPID) notifications
  matchday_push.py   Match-day alerts: starting soon, live, goal, full time (followers only)
  tournaments.py     Pure tournament logic (validation, group tables, stages)
  tournament_ingest.py  Safe score ingest rules shared by paste-in and the FIH feed
  fih_feed.py / match_centre.py / yt_highlights.py   Automatic FIH scores, scorers/cards, highlights
  shop.py / mpesa.py Optional shop and M-Pesa payments
  ...                See ARCHITECTURE.md §2 for every module
  verify_*.py        Offline test scripts (run by hand before deploying)

edge/worker.js       Cloudflare Worker: rate limits, Turnstile, M-Pesa callback relay, short public cache
render.yaml          Render deploy config (repo root)

frontend/khu-frontend/          (Vite + React 19, tests with Vitest)
  src/App.jsx                       Main app shell, views, navigation
  src/api.js                        API client incl. logo-proxy rewriting
  src/components/                   MatchRows, MatchDetail, LeagueTable, TeamProfile, TeamLogo, TournamentsView, etc.
  src/hooks/                        useTheme, useFavorites, usePushNotifications, useInstallPrompt, useDiffedStandings
  src/utils/                        shareCard, tabHash, consent/ga/adsense, khuDate, festive...
  public/admin.html                 Master admin portal (PDF upload, manual results, agents, tournaments, shop)
  public/agent.html                 Agent login + result entry (no master token needed)
```

## The single most important thing to know: how results are actually scraped

Results come from each league's **calendar page**,
`{season_url}/?action=calendar&jslimit=0`: every game of the season on one
page. Without `jslimit=0` it has only the last 15. When the app was built this
page came without any games, so older notes and commits call it broken; since
28 December 2026 it has been checked game by game against the clubs' pages.

The clubs' own pages
(`kenyahockeyunion.org/joomsport_team/<slug>/?sid=<season_id>&jslimit=100&jscurtab=stab_matches`)
are the **second opinion**. They are read when a calendar page fails or lacks a
game the app has, because no game may disappear on the word of one page. That
takes a request per club (70 to 90 for all leagues) with a small courtesy delay,
so it is never done during the quick look every 2 minutes. The season ids are in
`LEAGUES` in `scraper.py`. The whole of it is in ARCHITECTURE.md §3.

## Multi-source fixtures/results — the merge rule

Three sources feed the same fixtures/results pool: **live scrape**
(primary), **PDF fixtures** (KHU's own calendar PDF, sometimes ahead of
the live site), and **manual entries** (admin/agent-confirmed). The rule
is consistent across all three: **whichever source has a given match
first is what's shown — no source overwrites another's existing entry.**
See `merge_pdf_fixtures_into_scraped()` and
`merge_manual_results_into_scraped()` in `main.py` — both implement the
identical philosophy, just for fixtures vs. results respectively.

This is why `refresh_fixtures_results()` re-applies both merges on
**every** refresh, not just once — without that, a scheduled scrape
would silently overwrite the cache with the live site's current state
(including nothing, during a genuine gap), wiping out PDF/manual data
that was only ever recorded elsewhere.

The same philosophy now applies to the **standings table itself**. It is
rebuilt on every refresh from the raw scrape as
`scraped row + effects of manual results KHU hasn't published yet +
explicit admin corrections` (see `recompute_league_standings` in
`main.py`). Recomputing from the pristine baseline is what keeps it
idempotent and stops either source from freezing or double-counting the
other: a manual result contributes only until the live scrape publishes
that same match (matched by league + teams + calendar date), at which
point the site's own numbers take back over automatically. Note the
matching deliberately EXCLUDES entries whose `source` is `"manual"` —
otherwise a manual result would look "already published" to itself and
never reach the table. When an overlay changes the numbers the table
re-sorts by points → goal difference → goals for, so positions can never
contradict the stats sitting beside them.

Once a full scrape has shown KHU agreeing with a manual result (same final
score) or a match correction (page already shows the corrected values) for
two refreshes in a row, `retire_caught_up_manual_edits` DELETES the stored
entry. It never acts on a quick look (`refresh_live_watch`), keeps entries KHU
contradicts (flagged as `khu_conflict`), and keeps results carrying
scorers/cards because KHU names those for some games only. See
ARCHITECTURE.md 5b.

Goals and cards come from KHU's match pages (`match_sheets.py`, a job every
15 minutes) and from hand-made entries; `add_match_sheets` puts them on
every result, hand-made ones first. A missing sheet means "KHU has not
said", never "nobody scored": the app must say how much it covers.

Never take a game's season from its date, and never write a year into the
code: leagues go on to KHU's next season one by one (`league_seasons.py`),
and a season can end in the next year. Use `_year_of`, `_season_of` and
`_is_over` in `main.py` (ARCHITECTURE.md 3b).

Count nothing from results with gaps. Goals of a club come from its table;
runs, home and away points and records come from our games, and only where
none is missing (`season_stats.team_figures`, `club_records.records`).

What is followed goes by KHU's page, or by name for the 20 or so clubs
without one: use `teamKey` in the app and `push.follow_key` on the server,
never the address alone. An alert needs a lifetime (`KEEP_MINUTES`): without
one the push services drop it when the phone is asleep.

Never send a fan to a ground we are not sure of: add a name to `PLACES` in
`match_plan.py` only after finding it on a map.

KHU's news (`khu_news.py`) is KHU's text: show the title, the first lines
and a link, never the whole article, and only as plain text.

## Persistence: Postgres, with seed files as a fallback

In production, data lives in Supabase Postgres (`DATABASE_URL`), which
survives restarts and deploys. Without `DATABASE_URL` the app falls back
to SQLite on local disk, and Render's disk is wiped on every deploy or
restart. That is why the older pattern still exists: persistent tables
are paired with git-committed JSON seed files (`pdf_fixtures_seed.json`,
`manual_results_seed.json`, `team_stats_seed.json`,
`player_stats_seed.json`, `tournaments_seed.json`), reloaded on every
startup when present. After adding data you want in the repo as a
backstop, hit the matching `/api/admin/.../export-seed` endpoint, save
the output over the seed file, and commit it. Nightly off-site backups
(`backup.py`, `docs/BACKUP_SETUP.md`) are the other safety net.

Older seasons are different: `backend/past_data/` is their source, not a
backstop. `past_data.py` brings the database in step with those files at
start-up (a season whose files have not changed is skipped), so a wrong old
score, date or table is corrected in the file. Never guess what a source does
not say: leave the date as a bare year, `table_from: "none"`, or the
champion out. `verify_past_data.py` checks that every table and result adds up.

Players per club and changes of club come from the "Players" list of each KHU
season page (`{season_url}/?action=playerlist&jslimit=0`), kept in
`backend/past_data/players.json` and read again every night
(`player_lists.py`). Those lists are partial, so the app says "last listed in
2024" or "now at X", never "left", and shows a move only when it is certain.
Never add a move that no list shows.

## Team name matching — layered, and deliberately conservative

KHU is not internally consistent about team names across its own pages
(e.g. "Warriors" on standings, "Butali Warriors" on fixtures). Handled
in `main.py` in this order: exact match → curated alias groups
(`LOGO_NAME_ALIAS_GROUPS`) → conservative fuzzy match requiring:

- **Gender agreement** (`_gender_bucket`) — "Daystar University" (men)
  must never match "Daystar University Ladies."
- **Squad-qualifier agreement** (`_squad_qualifier`) — "Western Jaguars"
  must never match "Western Jaguars Dev"; hyphen-glued suffixes like
  "Lakers Hockey Club - B" are also caught (with "-A" specifically
  excluded, since it's core to USIU-A's actual name, not a reserve
  marker).
- **Uniqueness** — only acts when exactly one candidate qualifies.

A missing logo/match is always preferred over a wrong one. Don't loosen
these guards to "fix" a missing match without first checking whether
it's genuinely two different teams.

## Team profiles — built from cache, not scraped fresh

An earlier version scraped a team's own page directly for its profile.
That page mixes every season together with zero filter — confirmed by
direct inspection (2022 and 2026 matches on the same page). Team
profiles are now built entirely from already-scraped, already-trusted
data: position/form/logo from standings, fixtures/results from the same
merged pool everything else uses. See `build_team_profile_from_cache()`.

## Logo proxy

Team crests load through `GET /api/logo`, not directly from KHU's site —
direct browser loading was unreliable (suspected hotlink protection,
though this couldn't be conclusively proven from the dev sandbox, whose
own network restrictions produced a similar-looking failure). The
backend fetches server-side (proven to work — that's how the scraper
functions at all) and streams the image back under the app's own domain
(`khulive.co.ke/api/...`, see "The way through the website" in
`docs/EDGE_SETUP.md`; the Worker's own address is slow to reach from Kenya).
`TeamLogo.jsx` falls back to a generated initials avatar when no logo is
available — never a broken-image icon.

## Manual entry & agents

Two static HTML admin surfaces, served alongside the React build with
zero build-step coupling:

- `public/admin.html` — master control (PDF upload, manual results,
  agent account management, tournaments). Log in with `ADMIN_USERNAME` /
  `ADMIN_PASSWORD`; the server returns `ADMIN_TOKEN`.
- `public/agent.html` — lightweight login for people helping enter
  results. Passwords are salted PBKDF2-SHA256 (stdlib only, no new
  dependency). Deactivating an agent takes effect immediately, even for
  an already-issued session — every write re-checks `agents.active`.
  Its Tournament tab scores existing games one by one, or several at once
  with "Paste several results" (Save only after "Check first" on the same
  text). Agents can never add games or change a game's stage, date or
  venue; that is admin-only on the server.

Every manual result records `entered_by`.

*Play-offs* on the admin page comes from `public/playoff-form.js`. For a new
season add its games to `GAMES` in `playoffs.py`; everything else follows.

*Live from the ground* on both pages comes from `public/ground-links.js`: a link
for one game, sent by WhatsApp to somebody who is there, and the address of the
game's live video. The link is the key to that game: it is told once, only its
fingerprint is stored, and it never stays in an address (`utils/tabHash.js`).

Scorer entry on both pages comes from one shared script,
`public/scorer-entry.js`: "Quick start" fills the form from a result of the
last 7 days (or a match that kicked off today), each team's squad shows as
tap-to-add buttons (one tap per goal, exact squad spelling, so a player's
goals never split across spellings), typed names get squad suggestions, and a
goal count warns (and asks before saving) when more scorers than goals are
listed. Adding scorers to a result KHU already published works through the
same form: the entry is kept because it carries scorers. Tested in
`src/utils/scorerEntry.test.js`.

## Tournaments & share cards

- Tournaments are **separate from league data** (own tables/endpoints/tab).
  Never merge them into standings. Logic lives in `backend/tournaments.py`;
  group tables use 3-1-0 and tiebreak points → GD → GF → name.
- Tournament data persists via `tournaments_seed.json` (export from
  admin, commit). Agent accounts persist via `AGENTS_SEED` env var, never
  committed (password hashes, public repo).
- Share cards are canvas-generated client-side (`src/utils/shareCard.js`).
  Every card must keep the app name and "Unofficial Fan App" line.
  Logos load with `loadImage`, PNGs are made with `toBlob`, both of that file.
  Never use the canvas's own `toBlob`: in Chrome it waits for a moment when
  nothing on the page moves, seconds for every picture.
- FIH-covered tournaments fill themselves: `fih_feed.py` (scores + live, 20 s),
  `match_centre.py` (scorers/cards, 30 s), `yt_highlights.py` (videos, 10 min).
  All writes go through `tournament_ingest.py` rules — never overwrite a score
  a person entered, never invent teams. Add a new FIH tournament by mapping our
  id to its `series_name` in `fih_feed.TOURNAMENTS` (and the YouTube channel in
  `yt_highlights.DEFAULT` or `YT_HIGHLIGHT_CHANNELS`).
- Kenya's national teams: `kenya.py` counts, `tms_feed.py` fills in their tournaments from FIH's match system, `tms_games.py` has
  single games in full, `tms_new.py` adds new tournaments, and `tms_pages.py` is the only file that knows how FIH's pages look. The past is
  a file (`past_data/kenya.json`); new tournaments come from the app's own. Under-18 players may be named in the app but
  not on the pages for search engines (`seo_kenya.py`).
- Two things about Kenya have no source a program can read and are changed by hand: a new edition of Africa's club cup
  (`past_data/africa_clubs.json`, with its source) and the panels on FIH's list of umpires, a PDF (`panel` in `past_data/officials.json`).
- Fan votes (`fan_votes.py`) store no phone number, name, address or unscrambled id. Keep it so, and never present them as odds.
- Score predictions (`predictions.py`): the player's number is a key. It travels in the header `x-player` only, is stored scrambled, and
  no answer may hold it or the scrambled copy. What somebody said is told to the group only once the game has started. Never money, prizes or odds.
- The clubs' own pages (`club_pages.py`): the key travels in the header `x-club-key` only and is kept as a fingerprint; nothing a club sends shows before
  the admin has looked at it, unless the club is `trusted`; taking something away needs nobody's yes. Words are plain text, addresses lead only to the
  network they are for, photos are drawn anew (no place or phone in the file). A club's phone number and e-mail are not on the pages for search engines.
- The weather (`weather.py`) follows MET Norway's terms: a person in charge accepts them (never a program, never by default), each place is asked
  at most every three hours and only by the server, and MET Norway and its licence are named where the weather shows. Keep all three.
- News alerts (`news_push.py`): only for topics a phone asked for, each thing once, never at night. A new topic goes into `TOPICS` there and in `TopicSwitch.jsx`.
- Live data must not be served stale: in `edge/worker.js` live routes carry the
  `LIVE` flag in `CACHE_RULES`. Keep it on any new live endpoint. Every new
  public read needs a rule there, and `read` or `kept` in `src/api.js`: without
  them it cannot come through the website, which is the fast way.
- Match-centre data comes from FIH's provider (Sportradar). Keep it light and
  credited; `MATCH_CENTRE_ENABLED=0` stops it at once if anyone objects.
- The frontend builds with Vite (`npm run build`) and tests with Vitest
  (`npm test`). There is no ESLint step, so lint warnings no longer break
  the Vercel build; run both before pushing.
- Git: work on a branch and **do not push to main without the owner's
  explicit permission**.

## Known gotchas / hard-won fixes

- **JoomSport table selectors:** class `cansorttbl`, id `jstable_1` on
  standings; team-page match rows use `jstable-row` /
  `jsMatchDivTime` / `jsMatchDivHome(Embl)` / `jsMatchDivScore` /
  `jsMatchDivAway(Embl)`.
- **Form-parsing double-count bug:** use leaf-only tag matching — nested
  wrapper + inner span tags will double-count form results otherwise.
- **VAPID keys:** must be raw base64url, not PEM-armored. The Render env
  var is still named `VAPID_PRIVATE_KEY_PEM` for historical reasons even
  though it holds a raw value — don't let the name mislead you.
- **Render + Python version:** pin `PYTHON_VERSION` explicitly in
  `render.yaml` — Render ignores `runtime.txt` (a Heroku convention).
- **Vite migration:** the frontend moved from Create React App to Vite.
  Files with JSX must end in `.jsx`, and old notes about
  `CI=true npm run build` failing on lint warnings no longer apply. After
  pulling the migration, run `npm install` again so `node_modules`
  matches the new `package.json`.
- **Team name corrections were originally guessed from the PDF's own
  roster page** and several were wrong — always prefer the *live site's*
  exact display text over the PDF's wording when the two disagree (see
  `pdf_fixtures.py`'s `PDF_NAME_CORRECTIONS` comments for the specific
  corrections this caused: Kenyatta University Ladies, UON Ladies,
  Strathmore University Ladies, Daystar University Ladies, Lakers
  Hockey Club).
- **Sandbox/CI network allowlists:** a sandboxed dev environment
  blocking `kenyahockeyunion.org` produces a 403 that looks identical to
  a real site-side block. Don't conclude the live site is broken without
  testing from an environment that can actually reach it (e.g. the
  deployed Render backend, or a tool with real external network access).
- **Browser-verification interstitials — NOT Cloudflare:** KHU's host
  sometimes serves a "One moment, please..." page that runs JS checks
  (webdriver / headless user-agent / plugin & mime spoofing / zero outer
  dimensions) and expects the browser to auto-submit a computed
  `wsidchk` token back to a per-site path before the real page is
  served. A Python scraper never runs that JS, so it only ever sees the
  interstitial. `scraper.py` detects it (`_looks_like_bot_challenge`),
  retries up to 3 times spaced past the page's own ~5s self-reload, and
  logs loudly if it persists; `/api/health`'s `scraper.last_challenge_at`
  reports when it last happened. While it persists, the app serves cached
  data + manual entries (which is exactly why the standings-overlay /
  backup design exists). Politeness knobs, no code change needed:
  `KHU_REQUEST_DELAY_SECONDS`, `KHU_CHALLENGE_BACKOFF_MULTIPLIER`,
  `KHU_REFRESH_INTERVAL_MINUTES`. The durable fix is KHU's cooperation
  (see PRD §6/§8) — not escalating an arms race with the filter.

- **Page security policy (admin.html / agent.html):** `img-src 'self' data:`. A preview built with `URL.createObjectURL` (`blob:`) is blocked, so the image never loads and the form reports "photo could not be read". Read uploads with `FileReader.readAsDataURL`.
- **Sandbox shell:** never `pkill -f <name>` when that name appears in the same command line; it kills your own shell (exit 144). Start long-running test servers with `nohup`, and stop them by PID.
- **Stale installed PWA:** after shipping a frontend change, bump `CACHE_VERSION` in `public/service-worker.js` so installed apps drop their old saved copy.
- **Hook warnings about "unpushed commits"** are often stale: confirm with `git ls-remote origin <branch>` against `git rev-parse HEAD`.
- **Player identity:** a player is `sha1(league|team|name)[:12]`. Renaming a player creates a new profile, so decide full names before bulk-loading.
- **Squad import** (`khusquads.py`) was built and tested against a saved KHU team page, not the live site; verify one league first after a deploy.

## Deployment checklist

1. Backend changes → push → Render auto-deploys from `backend/`
   (`rootDir` in `render.yaml`).
2. Frontend changes → push → Vercel auto-deploys.
3. New env vars → add to both `render.yaml` (`sync: false` if secret)
   and the Render dashboard directly (Render won't auto-populate a
   `sync: false` value — you type it in once).
4. After changing `scraper.py` or `pdf_fixtures.py`'s output schema,
   re-check `main.py`'s merge functions and the frontend's `MatchRows` /
   `MatchDetail` still agree on field names.
5. After adding PDF fixtures, manual results, stats or tournaments you
   want to persist permanently, export and commit the matching seed file
   (see above). Agents: export to the `AGENTS_SEED` env var instead.
6. Before deploying, run `verify_robustness.py`, `verify_manual_results_v2.py` and `verify_security.py` (backend, on SQLite and, when touching SQL, on Postgres with a fresh database each), plus the
   `verify_*.py` script for the area you touched, and `npm test` and
   `npm run build` (frontend; also `node sw.test.mjs`, `node ga.test.mjs`
   and `node moved.test.mjs`, which Vitest does not pick up). For
   `edge/worker.js`, run `node edge/worker.test.mjs`. CI
   (`.github/workflows/ci.yml`) runs all of these on every PR and push to
   main, on SQLite only, so still run the Postgres check yourself when
   touching SQL. On Windows, run the backend scripts with `PYTHONUTF8=1`,
   and note that a local `backend/.env` with `BACKUP_S3_*` set makes
   `verify_robustness.py` report "backup not configured by default".
7. Bump `CACHE_VERSION` in `service-worker.js` when the shipped screens change.

---

*Last updated: December 2026, after the Vite migration, Postgres as the
main store, the edge Worker, the FIH feed / match centre, and the shop.*
