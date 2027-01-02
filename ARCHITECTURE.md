# KHU Live App — Architecture

This document explains how the system is built and, more importantly,
**why** — several design decisions exist specifically because an earlier,
more obvious approach was tried first and found to be broken. Where that's
true, it's called out explicitly so nobody re-introduces the same bug.

---

## 1. High-level overview

```
┌─────────────────┐   ┌───────────────────┐   ┌──────────────────────┐   ┌─────────────────────┐
│  React PWA       │   │  Cloudflare Worker │   │  FastAPI backend      │   │  kenyahockeyunion.org │
│  (Vite, Vercel)  │◄─►│  (optional edge)   │◄─►│  (Render, paid)       │◄─►│  (JoomSport/WordPress)│
└─────────────────┘   └───────────────────┘   └──────────┬───────────┘   │  + fih.hockey, YouTube│
                                                          │               └─────────────────────┘
                                                          ▼
                                            ┌───────────────────────────┐
                                            │  Supabase Postgres         │
                                            │  (DATABASE_URL), or local  │
                                            │  SQLite fallback — see §4  │
                                            └───────────────────────────┘
```

- **Frontend**: React 19 PWA built with Vite (tests: Vitest), deployed on Vercel. `frontend/khu-frontend/`.
- **Edge**: optional Cloudflare Worker (`edge/worker.js`, see `docs/EDGE_SETUP.md`) — rate limits, Turnstile, M-Pesa callback relay, short cache of public pages. The website passes its own `/api/` on to it, for pictures and the first look at public data: phones in Kenya reach the website much faster.
- **Backend**: FastAPI + BeautifulSoup, deployed on Render (paid instance), with data in Supabase Postgres when `DATABASE_URL` is set.
  `backend/`.
- **Data sources**: KHU's live site (scraped), KHU's own published PDF
  season calendars (parsed), and manually-entered results (human-verified).

## 2. Backend structure

| File | Responsibility |
|---|---|
| `main.py` | FastAPI app, all routes, in-memory cache, scheduler, merge/backfill logic |
| `scraper.py` | Everything that talks to kenyahockeyunion.org — tables, calendar pages, club pages, match pages |
| `pdf_fixtures.py` | Parses KHU's season-calendar PDF into the same match schema as the live scraper |
| `database.py` | All persistence (through `dbconn.py`) — cache, PDF fixtures, manual results, agents/sessions, tournaments, shop, archive |
| `push.py` | Web Push (VAPID) subscriptions, favourites, and sending; `push_events` records alerts already sent |
| `matchday_push.py` | Match-day alerts from changes between two snapshots: starting soon (5-minute job), live, goal (score goes up), full time (today's matches only). Followers of either team; devices following nobody get "live" only. Sent once each; a burst over the limit is held back; `MATCHDAY_PUSH_ENABLED=0` switches off |
| `news_push.py` | Alerts about no game, for the phones that asked for a topic: the round-up and KHU's posts (looked at every 20 minutes), and at 18:10 new highlights, games to predict from tomorrow and, on Wednesdays, players at new clubs. Each thing once (`push.claim_event`), nothing older than three days |
| `weather.py` | The weather when a league game starts, from MET Norway's forecast for its town. Asks nothing until the admin has accepted MET's terms, then each place at most every three hours; the forecasts and the switch are in the table `weather` |
| `dbconn.py` | One connection layer: Postgres (`DATABASE_URL`, Supabase pooler) or SQLite, with SQL translation between them |
| `backup.py` | Builds the backup file; nightly upload to an S3-compatible bucket (see `docs/BACKUP_SETUP.md`) |
| `insights.py` | Private analytics counts and the sponsor slot |
| `pictures.py` | Pictures that live in the database (players' photos, shop pictures, logos), kept in memory once asked for, because the database is paid by what it sends. Every change on a staff page empties it. A new route that sends such a picture goes through `_image_response` in `main.py` |
| `playerprofiles.py` | Player profiles: shirt number, position, bio, photo (validated by file bytes) |
| `shop.py` / `mpesa.py` | Optional shop: stores, products, orders, stock; M-Pesa (Daraja) STK push and payment confirmation |
| `khusquads.py` | Reads a team's public squad list from kenyahockeyunion.org into profiles (fills blanks only) |
| `roundups.py` | Weekly round-up articles written from real results (drafts, auto-publish) |
| `seo_pages.py` | Plain HTML pages for search engines (leagues, teams, seasons, sitemap) served under real addresses |
| `past_seasons.py` | Reads finished KHU seasons (2022 onwards) by season number: final tables into season history, matches into the archive (never overwrites) |
| `tournaments.py` | Pure tournament logic (no I/O): validation, match state, group tables, stage order |
| `tournament_ingest.py` | Safe rules for filling tournament scores from pasted text or a feed (never overwrites a person's score, never invents teams) |
| `fih_feed.py` / `match_centre.py` / `yt_highlights.py` | Automatic FIH scores and live state, scorers/cards, YouTube highlights for FIH-covered tournaments (see §9) |
| `kenya.py` | Kenya's national teams (pure): the past from `past_data/kenya.json` plus the app's own tournaments; records, opponents, scorers, finishes, what comes next, and their games for the alerts |
| `rankings.py` | FIH's world rankings for Kenya's teams, from the data files behind its ranking pages; the last one read is kept in `fih_rankings` |
| `kenya_road.py` | The rules for reaching the next Olympic Games and Junior World Cup (pure), each with its source at FIH. When FIH changes a rule or a day, change `ROADS` there and nothing else |
| `officials.py` | Kenya's umpires and officials: what `past_data/officials.json` says and, from then on, one person's page at FIH every three hours; kept in `tms_people`. FIH's list of active umpires is a PDF, so the panels in the file are changed by hand |
| `africa_clubs.py` | Kenyan clubs at Africa's club cup (pure), from `past_data/africa_clubs.json`: medals by club under today's name, every edition, and a club's own medals for its page |
| `tms_feed.py` | Kenya's tournaments, read from FIH's match system (tms.fih.ch): fixtures, live and final scores, scorers, cards, squads, final place |
| `tms_pages.py` | Reads the pages of FIH's match system (a page in, plain values out). When FIH changes how a page looks, this is the only file to change |
| `tms_games.py` | One game in full from its page there: scorers, cards, shoot-out, line-ups, umpires; kept in `tms_games` under FIH's number of the game. Past games are read once each, one a minute until all 185 are here, or at once when a fan opens one |
| `tms_new.py` | Once a day: competitions at FIH with Kenya in them that the app does not have yet are added as tournaments; which competition is which tournament is kept in `tms_competitions` |
| `ground.py` | Live scores entered at the game: the record of a game, its link (only a fingerprint is kept), the rules of every step, and how it goes into the lists. `ground_game.json` is one example game that the server's test and the phone's test both read, because the phone has the same rules (`utils/ground.js`) |
| `playoffs.py` | The National League play-offs, for which KHU's site has no league: the games of a season from KHU's list (`GAMES`), the clubs from the zones' tables (`club_records.certain`), the winners from the results, and what the admin put in. Their results are kept with those entered by hand under NLM-PO, which is not one of `LEAGUES`: use `playoffs.LEAGUE` |
| `match_plan.py` | A game's own page in the app (`own_page`), the ground on a map, the calendar |
| `fan_votes.py` | "Who will win?": one vote per phone until the start, stored without anything that names the phone |
| `predictions.py` | Score predictions: what was said, points, groups of friends. A game is kept under its season, league and two clubs, not its day, because KHU moves games. A job looks every minute for games that are over, corrected or moved (`main._predictions_job`) |
| `fantasy.py` | Fantasy hockey, one game per league (`LEAGUES`: PLM, PLW, SLM, SLW; each table row carries its league, and a player's `n` is never used by two leagues): the rules, the players in the game with position and price (`fantasy_players`), the fans' teams by the week from which they count (`fantasy_teams`), and what the admin decided (`fantasy_game`). It shares the groups and the store of `predictions.py`. `main._fantasy_state` works out points, tables and the week from the games, at most once a minute |
| `team_history.py` | A team's matches across all seasons held, and head-to-head between two teams |
| `home_videos.py` | Highlight videos that rotate on the home screen (Kenyan games only) |
| `verify_*.py` | Offline test scripts, one per area; run by hand before deploying |

### Data flow per refresh cycle (every 15 minutes, plus on-demand)

While games are on, a **quick look** (`refresh_live_watch`, every 2 minutes) runs steps 2 to 7 with fresh calendar pages for ONLY the leagues that play (`_leagues_on`), one page per league. The other leagues go through the same steps with KHU's games as last read (`_khu_games`), so corrections, hidden games and hand-made results come out the same. A league with a new final score gets its table read again too. A quick look writes to the database only when something changed, leaves the archive to the full refresh and never retires manual edits (step 5b). It is skipped while a full refresh runs or the circuit breaker is open, and after two looks in a row that got nothing it waits for a full refresh that works.

1. **Standings** are scraped first, per league, from each league's
   season-specific URL (e.g. `.../premier-league-men-plm-2026/`). This
   also captures each team's real page URL and logo — both needed by
   later steps.
2. **Fixtures/results/live** come from each league's **calendar page**,
   which lists every game of the season (see §3).
3. **PDF-sourced fixtures** (if any have been uploaded) are merged in —
   filling gaps the live scrape hasn't caught, never overwriting a live
   match that's already present.
4. **Manually-entered results** (if any) are merged in the same way.
5. **Standings overlays are recomputed** from the raw scrape: the table
   users see is `scraped row + effects of manual results the site hasn't
   published yet + explicit admin corrections`, rebuilt from a pristine
   baseline every time (see `recompute_league_standings` in `main.py`).
   This is idempotent, so the two sources genuinely back each other up:
   while KHU's table lags, manual results carry it; the moment the site
   publishes a match, that match's manual effect drops out of the table
   and the site's own numbers take over — automatically, no cleanup.
5b. **Hand-made edits are retired once KHU agrees** (`retire_caught_up_manual_edits`).
   After a FULL, successful scrape of a league, a manual result is deleted
   when KHU shows the same final score, and a match correction is deleted
   when KHU's page already shows what it says. The agreement must hold for
   two refreshes in a row (`KHU_RETIRE_CYCLES`). A different KHU score keeps
   the entry and flags it (`khu_conflict`); results with scorers/cards and
   "hide match" corrections are kept. `KHU_AUTO_RETIRE=0` switches it off.
6. **Team logos** are backfilled from standings data wherever a fixture
   or result is missing one, using exact match → known-alias match →
   conservative fuzzy match (see §5).
6a. **Games scored at the ground** (`ground.lay_over`) go into the live list on
   top of all this, at every step entered and at every refresh. A final score,
   KHU's or one entered by hand, always wins. After 40 minutes without a word
   from the ground a game is no longer shown as live. Full time makes it a
   result entered by hand, with the rules of step 4 and 5b. Alerts wait ten
   seconds, so that a slip can be taken back.
6b. **Goal scorers and cards** are put on the results (`add_match_sheets`):
   those entered by hand, else KHU's match sheet. The sheets are read by a
   job of their own (`match_sheets.py`), never during a refresh, and kept in
   the database, so a refresh needs no extra pages.
7. Past-dated fixtures are filtered out of "upcoming" at request time
   (not just at refresh time), so staleness never depends on when the
   last scheduled refresh happened to run.

## 3. Where fixtures and results come from

`{season_url}/?action=calendar&jslimit=0` is the calendar page of a league:
every game of the season, played or not, on one page. Without `jslimit=0` it
has only the last 15. When the app was built that page came without any games,
so the app read the page of every club instead, 73 pages each time. On
28 December 2026 the eight calendar pages were compared with those 73 pages:
the same 490 games, and no difference in any field. Reading them takes
8 requests, and KHU's server makes them afresh for every request, so a result
is there as soon as KHU has saved it.

The calendar page is **not taken at its word** (`_read_league` in `main.py`).
If it cannot be read, or lacks a game the app has, a full refresh reads the
pages of that league's clubs (`scrape_league_results_via_teams`): one request
per club, independent of the calendar. What those say goes, so a game that KHU
really removed disappears, and one that only the calendar page lost stays. If
a club's page fails as well, nothing is removed. A quick look never asks the
clubs; it keeps the games it has until the next full refresh. When two leagues
in a row give nothing at all, KHU's site is not answering, and the clubs of the
others are not tried.

A club's page holds every season it ever played; `?sid=<season_id>` keeps it
to one. The season ids are in `scraper.py`'s `LEAGUES`, and
`league_seasons.py` moves them on when KHU starts a new season. Both kinds of
page use the same rows and are read by the same function
(`_parse_match_rows`). Games are recognised by their page on KHU's site
(`match_url`), so a game that is moved to another day is still the same game.

### 3b. The season is not the calendar year

Each league in `scraper.LEAGUES` has the `year`, `url` and `sid` of the
season it shows. `league_seasons.py` finds KHU's next one and
`main._start_season` switches a league to it; the database remembers it
(`league_seasons`), and `load_from_cache_on_boot` applies it before
anything else. Leagues switch one by one, and a season can end in the next
year, so code must ask:

- `_year_of(league)`: the season a league shows now;
- `_season_of(match)`: the season a game is filed under (the archive's
  `season` column), which is not always the year of its date;
- `_is_over(league, year)`: whether a season is a past one for a league.

Two rules are KHU's and not in its tables: which places lead where and when
a league is won. Both are in `club_records.py`, each with its source; when
KHU changes a rule, change `ZONES` there and nothing else.

What was entered by hand for a season that is over stays in its table with
`season_over` in the entry (`database.set_aside`); the loaders leave it out
unless asked with `over=True`, which backups and exports do.

## 4. Persistence: Postgres first, seed files as a backstop

In production the data lives in **Supabase Postgres** (`DATABASE_URL`,
session pooler string), so it survives restarts and deploys. `dbconn.py`
gives the rest of the code one interface and translates SQL, so the same
code also runs on local SQLite when `DATABASE_URL` is unset (local
development and tests).

Without `DATABASE_URL`, Render's local disk — including the SQLite
database — is wiped on every deploy and restart (the paid instance no
longer spins down from inactivity, but its disk is still not permanent).
That is documented Render behavior, not a bug, and it is why the seed
files below still exist. Nightly off-site backups (`backup.py`,
`docs/BACKUP_SETUP.md`) are a second safety net.

**Seed-file pattern**: pair the database table with a
git-committed JSON seed file (`pdf_fixtures_seed.json`,
`manual_results_seed.json`). On every startup, the seed file is loaded
back into the database automatically. After adding new PDF fixtures or
manual results, hit the matching `/api/admin/.../export-seed` endpoint,
save its output over the seed file, and commit it — that's what makes
the addition survive every restart.

Seed files in use: `pdf_fixtures_seed.json`, `manual_results_seed.json`,
`team_stats_seed.json`, `player_stats_seed.json`, `tournaments_seed.json`
— all public data, committed to git. **Agent accounts are the exception**:
they contain password hashes and the repo is public, so they persist via
the `AGENTS_SEED` environment variable (export from
`/api/admin/agents/export-seed`) instead.

## 5. Team name matching

KHU is not internally consistent about team names across different pages
of its own site — e.g. standings shows "Warriors," fixtures shows "Butali
Warriors." This is handled in layers, from most to least precise:

1. **Exact match** on the normalized name.
2. **Known alias groups** (`LOGO_NAME_ALIAS_GROUPS` in `main.py`) — a
   curated list of confirmed same-team name pairs.
3. **Conservative fuzzy match** — one name's significant words are a
   subset of the other's, **but only if**:
   - Gender matches (`_gender_bucket`) — "Daystar University" (men,
     unsuffixed) must never match "Daystar University Ladies."
   - Squad qualifier matches (`_squad_qualifier`) — "Western Jaguars"
     must never match "Western Jaguars Dev"; a trailing hyphenated
     letter like "Lakers Hockey Club - B" is also caught, with "-A"
     specifically excluded since it's core to some teams' actual names
     (USIU-A), not a reserve-team marker.
   - Exactly one candidate satisfies the match — if two different teams
     could both plausibly match, no logo is assigned rather than
     guessing.

This same matching system is reused for logo backfill, team profile
lookup, and manual/PDF/live result deduplication.

## 6. Team profiles — built from cache, not scraped fresh

An earlier version scraped each team's own page directly for its
profile. That page mixes every season together with no filter — a real
bug, not a hypothetical, confirmed by direct inspection (2022 and 2026
matches on the same page). Team profiles are now built entirely from
data already scraped and trusted elsewhere: position/form/logo from
standings, fixtures/results from the same merged pool the Fixtures and
Results tabs use. This guarantees a team's profile can never disagree
with what's shown elsewhere in the app, and avoids the season-mixing
problem entirely.

## 7. Image handling

Team crest URLs load through a backend proxy (`GET /api/logo`) rather
than directly from KHU's site. Direct browser loading was unreliable —
suspected referrer/hotlink protection on their WordPress host, though
this couldn't be conclusively proven from the development sandbox (whose
own network restrictions produced a similar-looking failure). The proxy
fetches server-side (where requests demonstrably work, since that's how
the scraper functions at all) and streams the image back under the app's
own domain, with a small in-memory cache. When no logo is available at
all, `TeamLogo.jsx` falls back to a generated initials avatar rather than
a broken-image icon.

The pictures of KHU's news are large (up to 700 KB) and took 2 to 25
seconds each through that proxy. So the server fetches each one once and
keeps two small WebP copies, cut to the shapes the app shows
(`khu_news.py`: `cut`, `keep_pictures`; `GET /api/news/pic/...`). Until a
copy is there, the app shows KHU's own.

## 8. Manual data entry & agents

Two admin surfaces, both static HTML files served alongside the React
build (no build-step dependency, zero risk to the main app bundle):

- `public/admin.html` — master control: add/edit/delete manual results,
  upload PDF calendars, create/deactivate agent accounts. Also
  manages tournaments and matches. Log in with `ADMIN_USERNAME` /
  `ADMIN_PASSWORD`; the page receives the `ADMIN_TOKEN` from the server.
- `public/agent.html` — a lightweight login for people helping enter
  results day-to-day, without the master token. Agent passwords are
  salted PBKDF2-SHA256 hashes (Python stdlib `hashlib`/`secrets` — no
  extra dependency). Deactivating an agent takes effect immediately,
  even for an already-issued session token, since every write re-checks
  the account's active status.

Every manually-entered result records `entered_by` (the agent's display
name, or "Admin"), giving a real accountability trail.

Scorer entry on both pages comes from one shared script,
`public/scorer-entry.js`: "Quick start" fills the form from a result of the
last 7 days (or a match that kicked off today), each team's squad shows as
tap-to-add buttons (one tap per goal, exact squad spelling, so a player's
goals never split across spellings), typed names get squad suggestions, and a
goal count warns (and asks before saving) when more scorers than goals are
listed. Adding scorers to a result KHU already published works through the
same form: the entry is kept because it carries scorers. Tested in
`src/utils/scorerEntry.test.js`.

## 9. Tournaments & share cards

**Tournaments** are deliberately separate from leagues: their own tables
(`tournaments`, `tournament_matches`), their own endpoints, and their own
tab ("Cups"). `backend/tournaments.py` holds the pure logic — validation,
match state (NS/LIVE/FT), group tables, and stage ordering — so it can
be tested without the web layer. Entry is through `admin.html` (admin) or
the API (agents).

**Share cards** are generated entirely in the browser
(`src/utils/shareCard.js`) with Canvas 2D — no dependency, no server
cost. Cards are 1080×1350 (result) or a variable-height table image,
include the app name and the "Unofficial Fan App" line, and are shared
through the Web Share API with files (`navigator.canShare({files})`),
falling back to a download. Team logos come from the website's own
`/api/logo`, so the canvas isn't tainted (from the Worker's address they
need `crossOrigin="anonymous"`), and each is loaded once for a whole set of
pictures (`loadImage`); initials are drawn when a logo is missing. The PNG
is made with `toDataURL` (`toBlob` in `shareCard.js`): Chrome's own
`canvas.toBlob` waits until nothing on the page moves, up to 4 seconds a
picture on a phone, and the score ticker always moves.

### International tournaments: FIH feed, match centre, highlights

Tournaments covered by FIH (currently the FIH Youth Hockey5s World Cup,
Cairo 2026) fill themselves in. Three background jobs run in the backend
scheduler, each only on the tournament's dates:

| Job | Every | Source | Writes |
|---|---|---|---|
| `fih_feed.run_once` | 20 s | fih.hockey `default.aspx?methodtype=3…` (the feed its schedule page polls) | finished scores (`entered_by = fih-feed`), live scores in memory (`fih_feed.LIVE`), new knockout games, and each game's match-centre id |
| `match_centre.run_once` | 30 s | FIH's match-centre data (`fixture_detail?fixtureId=<sr_game_id>`, the request fih.hockey's match pages make) | `tournament_match_details` — scorers, cards, strokes, score by half |
| `yt_highlights.run_once` | 10 min | the permitted YouTube channel's public video feed | `tournament_highlights` (`added_by = youtube-auto`) |

African championships are not in that feed. For every tournament of countries with Kenya in it `tms_feed.run_once` (called
every 60 s by `_kenya_job`, which then sends the alerts to whoever follows Kenya) reads FIH's match system instead and
writes the same tables: games (`entered_by = tms-feed`), `fih_feed.LIVE`, `tournament_match_details` (`source = tms`), and what only
Kenya's pages need in `tms_tournaments` and `tms_games`. The same job reads one page a minute for the look for new tournaments
(`tms_new.look`) and for past games that are not here yet (`tms_games.fill`), and every three hours one umpire's page
(`officials.look`).

All three go through the same rules as manual entry
(`backend/tournament_ingest.py`): only existing games are scored, a score a
person entered is never overwritten, team names must be in the alias table,
numbers must be small whole numbers, and a failed fetch changes nothing.
Admin status pages: `/api/admin/fih-feed/status`, `/api/admin/match-centre/status`,
`/api/admin/yt-highlights/status`. Each can be switched off with an env var
(`FIH_FEED_ENABLED=0`, `MATCH_CENTRE_ENABLED=0`, `YT_HIGHLIGHTS_ENABLED=0`).

**Live data and caches.** Live scores must reach fans within seconds, so the
Worker never serves an old copy of the tournament page, the match centre,
`/api/live` or `/api/match` (copies are kept 5–15 s and refetched straight
away once older). When a game scored at the ground is over, the API sends
`X-Edge-Refresh` and the Worker fetches the results and tables again. The app
asks for `/api/live` every 15 s while a game is on. Only its first look at a
page goes through the website (`docs/EDGE_SETUP.md`); later ones go straight to the
Worker. Results, fixtures and tables are never more than 45 s old, the time
between two looks, so what was just shown cannot change back. The Cups page refreshes every 10 s while a game is live
(20 s otherwise); the ticker does the same. Worst case behind FIH is about
30–35 s.

## 10. Frontend structure

| Path | Responsibility |
|---|---|
| `src/App.jsx` | Main app shell, all views (Home, Table, Fixtures, Results, Cups), navigation |
| `src/api.js` | Backend API client: the logo-proxy URL rewriter, the last good answer kept on the phone (`kept`), and the way through the website for pictures and the first look at public data (`read`) |
| `src/components/` | `MatchRows` (compact match rows grouped by day and league; a match that did not go as planned has a mark, PPD, MOVED, STOP, ABD, OFF or AWD, and a line that says the rest), `MatchDetail` (match page), `HomeView`, `HighlightsCarousel`, `HeadToHead`, `TeamHistory`, `TopScorers`, `ShopView`, `LeagueTable`, `TeamProfile` (with Squad), `PlayerProfile`, `PastMatches`, `CupsTab`, `SeasonsView`, `SponsorSlot`, `TeamLogo`, `TournamentsView` (tournament list, detail page, match sheet, highlights player), `ScoreTicker`, `Flag`, `ConsentBanner`, `ShareButton`, `PlayoffBracket`, `InstallBanner`, etc. |
| `src/utils/` | `shareCard.js` — canvas share-image generation; `poster.js` — the dark pictures with the pitch behind them, `seasonReview.js` and `reviewCards.js` — a season in numbers, `weekendCards.js` — a weekend's results or fixtures, `eleven.js` and `elevenCard.js` — a team somebody picks (`PictureSet` shows and shares them); `ground.js` and `hooks/useGround.js` — a game scored on this phone, also without a connection, `clock.js` — the quarter and minute of a live game; `tabHash.js` — the screen kept in the address; `flags.js` — bundled national flags; `consent.js`, `ga.js`, `adsense.js` — cookie consent and Google scripts |
| `src/hooks/` | `useTheme`, `useFavorites`, `usePushNotifications`, `useInstallPrompt`, `useDiffedStandings` |
| `public/` | Static assets, manifest, service worker, `admin.html`, `agent.html`, `privacy.html`, `terms.html`, `refunds.html`, `about.html`, `ads.txt` |

Fixtures and Results share the same components: `MatchRows` (groups
matches by day and league, in `components/MatchRows.jsx`) and the
`LeagueFilterSelect` dropdown (in `App.jsx`). Results passes
`newestFirst`, so the most recent day appears first.

Tests: Vitest runs `src/**/*.test.{js,jsx}` (`npm test`). A few plain-Node
checks sit beside `package.json` (`sw.test.mjs`, `ga.test.mjs`,
`moved.test.mjs`) and run with `node <file>`.

## 11. Known limitations

- Refresh cycles are heavier now (team-page-based) than the original
  calendar-based design was intended to be — acceptable for a 15-minute
  background job, but worth remembering if request volume ever becomes
  a concern with KHU's hosting.
- The gender/squad-qualifier matching guards are deliberately
  conservative — they will sometimes fail to match two names that really
  are the same team, rather than risk merging two that aren't. A missing
  logo is preferred over a wrong one.
- CI (`.github/workflows/ci.yml`) runs every offline check on each pull
  request and push to main: all `backend/verify_*.py` scripts
  (`verify_robustness.py` covers scraper block handling, auth, manual
  results, tournaments and seed restore), `npm test` (Vitest) and
  `npm run build` (Vite) for the frontend, and `node edge/worker.test.mjs`.
  It runs on SQLite only; checks against Postgres are still manual.
- Scraping can be blocked by KHU's bot protection. The scraper detects
  interstitials, aborts a league after 2 consecutive blocked pages and
  keeps previously scraped matches rather than replacing them with a
  partial result.
