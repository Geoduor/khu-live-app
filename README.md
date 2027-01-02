# Kenya Hockey Union — Live App

![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688)
![React](https://img.shields.io/badge/frontend-React-61DAFB)
![PWA](https://img.shields.io/badge/installable-PWA-5A0FC8)

An unofficial live scores, standings, and fixtures app for the Kenya Hockey Union (KHU), built to solve a real gap: KHU had no dedicated fan-facing app for live results, league tables, or fixtures.

Data is scraped directly and respectfully from [kenyahockeyunion.org](https://www.kenyahockeyunion.org) (a JoomSport-powered WordPress site) and served through a caching API layer, with a React PWA frontend.

> ⚠️ **This is an unofficial, fan-built project — not affiliated with or endorsed by the Kenya Hockey Union.** It reads publicly available data from KHU's own website. Requests are rate-limited and cached to minimize load on their server (see the circuit breaker section below), and this project will be taken down immediately if KHU raises any concern about it.

## Promo video

A 68-second tour of the whole app: live scores, fixtures and alerts, league tables (light and dark), team pages, and the FIH Youth Hockey5s World Cup — automatic results and live scores from the FIH feed, the match centre (goal scorers, cards, score by half), video highlights, flags and the team picker, pool tables and the floating score ticker. The screens are the real app; league screens show real KHU data, Hockey5s screens show real FIH results from 9 December 2026. The live league goal is a re-enactment and the live Hockey5s card is marked as an example.

<p align="center">
  <a href="docs/promo/KHU-Live-Promo.mp4">
    <img src="docs/promo/KHU-Live-Promo.gif" alt="KHU Live promo video: live scores, tables, team pages, Hockey5s World Cup with match centre, highlights and score ticker" width="300">
  </a>
</p>

<p align="center"><b><a href="docs/promo/KHU-Live-Promo.mp4">▶ Play the full video with sound (68 s, MP4)</a></b></p>

<p align="center">Try the app: <b><a href="https://khulive.co.ke">khulive.co.ke</a></b> (free, installable PWA — open it and tap Install). The old address <code>khu-live-app.vercel.app</code> redirects there.</p>

<details>
<summary>Embedded player</summary>

<video src="https://github.com/Geoduor/khu-live-app/raw/main/docs/promo/KHU-Live-Promo.mp4" poster="docs/promo/poster.jpg" controls muted playsinline width="300"></video>

</details>

## Database: SQLite or Supabase (PostgreSQL)

By default the backend stores data in a local SQLite file, which Render wipes on restart unless a disk is attached (the seed files restore the essentials). To keep data durably, set one environment variable on Render:

```
DATABASE_URL=postgresql://postgres.<project-ref>:<password>@<pooler-host>:5432/postgres
```

Use the Supabase **Session pooler** string (Project → Connect), with the Supabase Data API switched off since the backend connects directly. `GET /api/health` shows `"database": "postgres"` or `"sqlite"`. Remove the variable to go straight back to SQLite. On the free Supabase plan there are no automatic backups, so keep exporting the seed files from the admin page.

## Features

### Live data
- **Live standings** for all 8 KHU leagues — Premier League Men/Women, Super League Men/Women, and National League Men across all four zones (EZ, CZ, WZ, SZ)
- **Real match state machine** — Not Started / Live / Full Time, derived directly from JoomSport's own internal match-status logic (not guessed from score text)
- **Fixtures & results**, scraped per-league via JoomSport's calendar view (`?action=calendar`), not homepage guessing
- **KHU's season calendar** (a PDF, `pdf_fixtures_seed.json`) for what the site does not have: grounds, and games it lists late. Clubs are written as in KHU's tables (`CALENDAR_NAMES` in `pdf_fixtures.py`). *No score yet* on the Fixtures page lists the games that were due and have no result: not the days a game was moved from, nor a game played under another spelling
- **Team profile pages** — league position, last-5 form, every result this season with a season record (W/D/L, goals), upcoming fixtures
- **Results grouped by date** — newest day first
- **Live scores from the ground** — KHU's site shows a score hours after the game, so the admin or an agent makes a link for one game (*Live from the ground* on the staff pages) and sends it by WhatsApp to somebody who is there. The link opens a page with big buttons: Goal, Card, the quarters, and who scored and how (FG, PC, PS). Fans see it within seconds on the home page, in the fixtures, on the clubs' pages and with alerts, with the quarter and the minute. The page works without a connection and sends later. At full time the score counts in the table until KHU publishes its own (`backend/ground.py`)
- **The National League play-offs** — the bracket fills itself in: a club as soon as nobody can take its place in the zone's table, the winners as soon as a score is in. Scores come from the ground, with the shoot-out, or from the staff page (*Play-offs*), where a club, day or ground can also be put right (`backend/playoffs.py`)
- **Watch live** — a game's stream on YouTube or Facebook, on its page. Nothing of YouTube loads before a tap
- **A page for every game** — also before KHU makes one, which it does once a game has been played: preview, vote, alerts, calendar and directions, under an address of our own that goes on working (`match_plan.own_page`)
- **Match detail pages** — date, venue, logos, live/final score, a minute-by-minute events list (goals and cards, read from KHU's match sheets or entered by hand) and a Share button. Games of past seasons open too
- **Stats** — Table tab → Stats, for this season and past ones: top scorers (shareable as an image), cards, the clubs' goals, clean sheets, longest unbeaten runs, the points at home and away, the biggest wins and highest-scoring games. It says how many of the goals KHU has named scorers for
- **Places in the table** — a green or amber edge on the places that lead somewhere (Africa's club cup, promotion, play-offs, relegation) with a key under the table, and the champion above it as soon as nobody can catch the leader
- **What if?** — from a league's table: tap who wins each game that is left and see the table it makes, with its places for promotion, relegation and the play-offs. For all leagues; the picks stay on the phone (`utils/whatif.js`)
- **Match preview** — before a game: the two clubs side by side (place, points, last five, goals scored and let in a game, top scorer), above every earlier meeting. Also when two clubs are compared
- **Club honours and records** — a club's titles since 2009 (also those under an earlier name), biggest win and defeat, longest unbeaten and winning runs. *Champions* lists the titles by year or by club
- **On this day** — on the home page, games played on today's date in earlier years
- **Season awards** — best player and top scorer of each league, under the champions of a past season and on the player's page
- **Team page** — a header card (league position, W/D/L, goals for/against, recent form) with a star to follow the team, then three tabs: **This season** (upcoming first, then results), **All seasons** and **Players**
- **Players and player pages** — each team lists this season's players (photo, position, shirt number, goals, who is new and from where) and those of earlier seasons; a player's page shows photo, details, awards, this season's goals and cards with the games, and the clubs season by season with the goals and cards for each
- **Transfers** — Table tab → Transfers: who joined which club, league by league and season by season, worked out from KHU's player lists
- **News from KHU** — the Kenya Hockey Union's magazine (Hockey Jamii) and news, from its own website: picture, title, date and the size of the PDF. A tap opens it at KHU
- **A new season by itself** — each league goes on to KHU's next season when it is time, and the one before moves to the past seasons with its final table and champion
- **Row-diff animations** — standings visibly flash and show rank-change arrows on each live poll, so the table feels alive instead of just reloading

### Sharing & tournaments
- **Season in numbers** — a club's season, or a league's, as four or five pictures for WhatsApp Status (1080×1920): place, points and record, the place after every weekend, goals, biggest win and longest runs, scorers. From a club's page, *All seasons*, Stats, the search, and between two seasons from the home page. Counted on the phone from the games (`utils/seasonReview.js`), also for past seasons since 2022; one whose games don't add up to KHU's table is not shown
- **Weekend posters** — all results, or all games to come, of a weekend as one picture for each league, from *Share the weekend* on Results and Fixtures (`utils/weekendCards.js`)
- **Pick your eleven** — a club's players on a pitch in five formations, with a captain and up to seven substitutes, as a picture to share: a fan's own eleven, a club's starting eleven for its next game, or a team of the season with players of any club. From a club's *Players* and from Kenya's pages, there with the national squads. A name nobody has listed can be typed. The team stays on the phone (`utils/eleven.js`)
- **Share cards** — a "Share result" button on finished/live matches and a "Share table" button on league and tournament group tables. They render a clean 1080×1350 image on-device (Canvas, no extra dependency) carrying the app name and the "Unofficial Fan App" line, then open the native share sheet (WhatsApp, etc.) or fall back to a download.
- **Cups tab** — hosted tournaments (e.g. festivals, cups) with matches grouped by stage and computed group tables (3-1-0 points; tiebreak: points → goal difference → goals for). Tournament data is stored separately from league data and never affects league standings.
- **Tournament cards** — each tournament shows a date block, a colour-coded status (live red, upcoming amber, finished green), venue and a ring showing matches played
- **Postponed and stopped matches** — a postponed match shows **P-P** in place of the score; a match stopped midway shows its score with a ⛔/⏸ symbol and the minute, plus a plain-English note and the reason
- **Admin & agent entry** — `admin.html` has a Tournaments section to create tournaments and enter matches; the API also lets authorised agents enter tournament matches.

### Personalization
- **Search** — clubs (also under an earlier name, and those of earlier seasons), players, leagues, tournaments, years and screens, from the top bar. The phone keeps one small list and searches it itself, so results come while typing, without a connection too, and nothing typed is sent anywhere
- **Following** — the page behind the bell: every club, player and match the phone follows, Kenya's national teams, one switch for the alerts and one for each kind (starting soon, live, goals, full time, your players' goals), with what to do when a phone cannot get them
- **Favorites / "Your Teams"** — star any team from its page, or a player from theirs. No login required; favorites live on-device (localStorage), the same zero-friction pattern FotMob and SofaScore used before they added accounts.
- **Match-day push notifications** — Web Push (VAPID) alerts for the teams a device follows, or for a single match ("Alert me" on its page): starting soon, live, each goal and full time, each opening the match page. For a followed player: their goals, once KHU's sheet, an admin or an agent names the scorers. Devices that never followed anything get only the "live" alert. A phone that is asleep or offline still gets an alert while it is news (`KEEP_MINUTES` in `backend/matchday_push.py`)
- **News alerts** — the same page has a switch for each: the weekend round-up, KHU's news, new highlights, players at new clubs, and games to predict. Each thing once, between 8 in the morning and 9 in the evening (`backend/news_push.py`)
- **Match-day weather** — temperature, sky and wind at the ground when a league game starts, from nine days before, based on data from MET Norway. Off until the admin has read MET's terms and switched it on under *Backup and weather* (`backend/weather.py`)
- **Going to a match** — on the page of a game to come: *Calendar* (Google Calendar, or a calendar file on iPhones and Macs) and *Directions* to the ground. KHU's short names of grounds are translated in `backend/match_plan.py` (`PLACES`); a ground that is not in that list opens a map search instead

### Reliability & resilience
- **SQLite persistent cache** — the app loads instantly from the last successful scrape on startup, never a blank screen
- **Circuit breaker** — if kenyahockeyunion.org goes down, the app stops hammering it (CLOSED → OPEN → HALF_OPEN states, same pattern as Netflix's Hystrix), automatically resuming once the source recovers. Manual refresh always bypasses the breaker and tries for real, rate-limited to prevent abuse.
- **Scraper protection handling** — detects bot-protection pages, retries, stops asking after repeated blocks, and keeps previously scraped matches instead of overwriting them with partial data
- **Results within minutes** — a full refresh every 15 minutes reads two pages per league: the table and the calendar page, which lists every game of the season. While games are on, a **quick look** every 2 minutes (`KHU_LIVE_WATCH_MINUTES`, 0 turns it off) reads the calendar page of the leagues that play, however many games there are, and the table of a league with a new final score. When a calendar page fails or lacks a game the app has, the pages of that league's clubs are read as a second opinion before anything disappears. `/api/health` shows `last_live_watch`.
- **Self-cleaning manual edits** — a manual result or match correction is deleted automatically once KHU's own site shows the same thing for two full refreshes in a row. A different KHU score keeps the entry and flags it (`khu_conflict` in the admin results list); results with goal scorers or cards are kept. `KHU_AUTO_RETIRE=0` switches it off.
- **Stall alerts** — `/api/health?strict=1` answers 503 when the scraper is stuck, so a free uptime monitor can message you (setup in [docs/MONITORING.md](./docs/MONITORING.md))
- **Admin hardening** — constant-time credential check and login throttling (IPv6 visitors are limited per /64 network, and agent logout ends the session on the server)
- **Team name correction layer** — a single map in the scraper fixes known naming inconsistencies on KHU's own site (e.g. "Kisumu Youngsters" → "Kisumu Youngstars"), applied everywhere a team name is extracted

### Kenya's national teams
- **A page for each team** (men, women, under 21, under 18; Cups tab → Kenya): the next game with *Alert me* and *Directions*, every tournament with its games and squad, best finishes, top scorers and the record against each country. 263 games since the 1956 Olympic Games, read from FIH's records on 28 December 2026 (`backend/past_data/kenya.json`, `backend/kenya.py`). Walkovers count nowhere, a game decided by a shoot-out counts as drawn, and Hockey5s is kept apart
- **World ranking** — where Kenya's men, women and juniors stand on FIH's world ranking and in Africa, in eleven-a-side and Hockey5s, and what each game did to their points and place. Read from the files behind FIH's own ranking pages every six hours (`backend/rankings.py`)
- **The road to the next big tournament** — what Kenya must win to reach the Olympic Games of 2028 and the Junior World Cup of 2027, with dates, and how each step went once it is over. The rules are FIH's and are written down in `backend/kenya_road.py`
- **Records and prizes** — most caps, the biggest win and defeat, the most goals at one tournament, and the prizes Kenyans won at tournaments, which also show on the player's page
- **Every game in full** — tap a game for the scorers (and whether it was a penalty corner or a stroke), cards, the shoot-out one by one, line-ups with who came on and when, the coaches and the umpires. 185 past games have it, from FIH's own page of each game, read once and then kept (`backend/tms_games.py`, `backend/tms_pages.py`); new games as they are played, with the line-ups shortly before the start
- **Kenyan umpires abroad** — who is on FIH's list of umpires, how many internationals each has done, and every tournament that Kenya's umpires, judges, managers and delegates worked at; from a game, a Kenyan among the officials opens their own page. The start is `backend/past_data/officials.json` (28 December 2026); after that the server reads one person's page at FIH every three hours (`backend/officials.py`)
- **Kenyan clubs in Africa** — their medals at the Africa Cup for Club Champions since 1990 (2002 to 2005 are not known), by club and year by year, and among the honours on each club's page. FIH has no pages for this cup, so a new edition is added by hand to `backend/past_data/africa_clubs.json`, with its source
- **New tournaments add themselves** — once a day the server looks through the newest competitions at FIH; one with Kenya in it, a test match too, is added to the Cups tab, men's and women's together (`backend/tms_new.py`). One that an admin deletes does not come back
- **Their tournaments fill themselves in** — from 45 days before an African championship, qualifier or Africa Games in the app, the server looks for it on FIH's match system (tms.fih.ch) and then follows it: fixtures, live scores, results, goal scorers, cards, line-ups, umpires, squads, Kenya's final place and prizes (`backend/tms_feed.py`). What a person typed in stays. The admin page (*Tournaments*) shows what it found and takes the competition's number by hand
- **On the home screen** from a month before a tournament until it is over; a player's page lists the tournaments with Kenya; whoever follows Kenya gets alerts about all these games

### Fan votes
- **"Who will win?"** on the page of a game, from two weeks before it until it starts, and on Kenya's next game. One vote per phone, which can be changed; the shares show after voting, and for everybody once the game has started. The phone's random number is stored scrambled with the game, and after 45 days only totals are left (`backend/fan_votes.py`). It is a bit of fun: never show it as KHU's opinion or as odds

### Score predictions
- **Predict the scores** — from five weeks before a game until it starts, for the leagues, the play-offs and the tournaments in the app: 3 points for the exact score, 1 for the right result. It saves by itself, also after a time without a connection. Points come about a minute after a result and follow every correction; a game that KHU moves keeps its predictions
- **Groups of friends** — a group needs only a name; friends come in by a link or a code of six letters and digits. It has a table of the month and one of the year, and what everybody said once a game has started. Names are seen in that group only. Without an account: a random number on the phone is the key, and a personal link takes it to another phone (`backend/predictions.py`). For fun: never money, prizes or odds

### Fantasy hockey
- **Pick a team** — eleven players of the men's Premier League for 100 million, at most three of one club, and a captain. They score points in the real games: 3 for every player of a club that wins, 1 for a draw, more for goals and clean sheets, less for cards, and the captain's count double. KHU does not publish who played, so the result counts for the whole club; the app says so. The home page has the game beside the predictions, under *All fun and games*
- **Weeks** — a team is fixed when the first game of a week (Monday to Sunday) starts. For each week a fan can take three new players; before the first game of the season as many as he likes. A complete team saves by itself
- **The same groups of friends** as in the predictions, with a table of the season and of the week, and everybody's team once the week has started. For fun: never money, prizes or odds
- **One game per league** — the men's and women's Premier and Super Leagues can each have a game, with its own players, prices, teams and tables. The admin opens each one when it has players enough; the men's Premier League is the one the app shows by default
- **The admin decides who is in the game** (*Fantasy hockey* on the admin page): one tap on GK, DEF, MID or FWD puts a player in, at a price worked out from his points of the season before, which can be changed. Players whose profile has a position are in by themselves. The game opens for fans with a button, once there are players enough (`backend/fantasy.py`)

### International tournaments (FIH Youth Hockey5s World Cup, Cairo 2026)
- **Automatic results and live scores** — the server reads the public feed behind fih.hockey's schedule page every 20 seconds on tournament days (08:00–midnight Nairobi time). Finished games are saved; games in progress show a red **LIVE** badge with the running score, kept in memory only until FIH marks them finished. Knockout games are added when FIH lists them. Scores entered by a person are never overwritten (`backend/fih_feed.py`).
- **Match centre** — tap a game for goal scorers with the minute, green/yellow/red cards, penalty strokes and the score by half, from the match-centre data behind FIH's own match pages; live games refresh every 30 seconds (`backend/match_centre.py`).
- **Highlights** — a red **Highlights** button plays a YouTube video inside the app (privacy-enhanced player, loaded only on tap). The admin can attach a video per game, and videos from the permitted channel (Sports Cursor) are matched to games automatically by their titles every 10 minutes (`backend/yt_highlights.py`).
- **Flags and team picker** — real flags for every nation (bundled, no outside requests), an "All teams" dropdown to show one team's games, and the picked team's row highlighted in the pool tables, with W/D/L form.
- **Day picker** — chips for each match day; the page opens on today.
- **Paste results** — in the admin, paste lines like `Kenya 3-1 Poland` to fill a whole day's scores at once (preview first; never overwrites a score).

### Everywhere in the app
- **Score ticker** — a small floating card with **Live / Results / Next**, rotating through league and tournament games; tucks away into a red side tab (open by default on computers, tucked on phones).
- **Refresh keeps your place** — the address remembers the tab, league, open tournament, Men/Women, Matches/Tables and any open team, match or player page (`src/utils/tabHash.js`).
- **Legal pages** — Privacy, Terms, Refunds and About & contact, linked from the footer and the shop checkout.
- **Cookie consent** — Google Analytics and AdSense load only after a visitor accepts.

### Platform
- **Offline-first PWA** — installable to a phone home screen, works with cached data when offline
- **Kenyan flag–branded UI** — animated red/black/green stripe, official KHU crest in the header and onboarding screen

## Architecture

```
khu-app/
├── backend/                  FastAPI + BeautifulSoup scraper + SQLite cache
│   ├── main.py                 API endpoints, refresh scheduling, circuit breaker
│   ├── scraper.py               All KHU scraping logic (standings, fixtures,
│   │                            team/match pages, name corrections)
│   ├── database.py              Persistence (SQLite or Postgres) + circuit breaker state
│   ├── dbconn.py                Database connection layer / SQL translation
│   ├── backup.py                Backup file + nightly off-site upload
│   ├── insights.py              Private analytics + sponsor slot
│   ├── pictures.py              Photos, shop pictures and logos kept in memory once asked for
│   ├── playerprofiles.py        Player profiles and photos
│   ├── khusquads.py             Squad import from the KHU website
│   ├── player_lists.py          KHU's player lists by season: who plays where, who changed club
│   ├── match_sheets.py          Goals and cards from KHU's match pages, read by themselves
│   ├── season_stats.py          What a season's results add up to (Stats)
│   ├── club_records.py          Which places of a table lead where, who has won a league, a club's titles and records
│   ├── league_seasons.py        Which of KHU's seasons each league shows; the next one starts by itself
│   ├── khu_news.py              KHU's magazine and news, from its website
│   ├── past_data.py, past_data/ Older seasons: results, tables, champions, awards, player lists, match sheets
│   ├── tournaments.py           Tournament validation, group tables, stage ordering
│   ├── kenya.py                 Kenya's national teams: games, squads, finishes, what comes next
│   ├── kenya_road.py            What Kenya must win to reach the next Olympic Games and Junior World Cup
│   ├── rankings.py              FIH's world rankings
│   ├── officials.py             Kenya's umpires and officials abroad
│   ├── africa_clubs.py          Kenyan clubs at Africa's club cup
│   ├── tms_feed.py              Kenya's tournaments, filled in from FIH's match system
│   ├── tms_games.py             One of Kenya's games in full: scorers, line-ups, umpires
│   ├── tms_new.py               Kenya's new tournaments and test matches, found at FIH
│   ├── tms_pages.py             Reads the pages of FIH's match system
│   ├── ground.py                Live scores entered at the game
│   ├── playoffs.py              The National League play-offs
│   ├── fan_votes.py             "Who will win?"
│   ├── predictions.py           Score predictions, points and groups of friends
│   ├── fantasy.py               Fantasy hockey: the rules, players and prices, teams by week
│   ├── shop.py, mpesa.py        Optional in-app shop and M-Pesa (Daraja) payments
│   ├── verify_*.py              Offline test scripts (run before deploying)
│   ├── push.py                  Web Push: who follows what, and sending
│   ├── matchday_push.py         Which alert is sent when, and its words
│   ├── news_push.py             Alerts about news: the round-up, KHU's posts, highlights, players, predictions
│   ├── weather.py               The weather when a game starts, from MET Norway's forecast
│   ├── search_list.py           The list the app searches on the phone
│   ├── match_plan.py            Grounds on the map, and matches in a calendar
│   ├── requirements.txt
│   ├── .env.example              Template for required environment variables
│   └── .gitignore
├── edge/                     Cloudflare Worker: rate limits, page cache, human check, M-Pesa callback retry (docs/EDGE_SETUP.md)
├── scripts/
│   └── pr_risk_check.py        Read-only checker for a contributor's branch (docs/REVIEWING_PRS.md)
├── docs/                     Setup guides (edge, backups, shop, monitoring, Google Play) and the pull request review routine
├── .github/CODEOWNERS        Every change needs the owner's review
└── frontend/
    └── khu-frontend/           React PWA
        ├── public/
        │   ├── admin.html         Admin portal (menu: Games, People, App, Records)
        │   ├── agent.html         Agent portal (Results, Live, Notices, Players)
        │   ├── khu-crest.png       KHU crest (transparent background; icons are generated from it)
        │   ├── khu-crest-small.png The same, small, for the top bar and the pictures fans share
        │   ├── manifest.json
        │   └── service-worker.js
        ├── home/                  Draws the home page on the server with the latest scores in it (docs/HOME_PAGE.md)
        ├── scripts/
        │   ├── build-home.mjs     Second half of `npm run build`: bundles home/ and writes the site for Vercel
        │   └── generate_icons.py  Regenerates PWA icons from the real logo (kept out of public/ so it is never served)
        └── src/
            ├── App.js
            ├── api.js
            ├── components/
            │   ├── LeagueTable.js
            │   ├── MatchCard.js
            │   ├── TeamProfile.js
            │   ├── MatchDetail.js
            │   ├── TournamentsView.js
            │   ├── ShareButton.js
            │   └── OnboardingPicker.js  Team picker (opens from "Follow your club" on the home screen)
            ├── utils/
            │   └── shareCard.js        Canvas share-image generator
            └── hooks/
                ├── useDiffedStandings.js
                ├── usePushNotifications.js
                └── useFavorites.js      What the phone follows (clubs, players, matches, Kenya)
```

## Setup

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate   # Windows: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env       # then fill in your own VAPID keys — see push.py
uvicorn main:app --reload --port 8000
```

Test the scraper directly before starting the server:
```bash
python scraper.py
```

### Frontend

```bash
cd frontend/khu-frontend
npm install
npm start
```

Open `http://localhost:3000`. Make sure the backend is already running, or you'll see a "Backend Not Running" screen.

### Logo & PWA icons

1. Use a crest PNG with a **real transparent background** as `khu-crest.png` in `frontend/khu-frontend/public/` (a screenshot of a transparent image bakes the grey checkerboard into the pixels — that's what the old `khu-logo.png` was)
2. Regenerate the installable app icons from it:
   ```bash
   cd frontend/khu-frontend
   pip install pillow
   python scripts/generate_icons.py
   ```

### Tests

```bash
cd backend
python verify_robustness.py        # offline checks incl. tournaments, auth, seed restore, player profiles, squad import
python verify_manual_results_v2.py # manual results and table recalculation
python verify_security.py          # attacker-style checks (see SECURITY.md)
python verify_audit5.py            # security audit 5: IPv6 limits, login lockout, logo proxy, agent logout
python verify_live_watch.py        # how results are read from KHU, the second opinion, the quick look on match days
python verify_match_corrections.py # fixing KHU's own mistakes, incl. table effects
python verify_auto_retire.py       # manual edits deleted once KHU agrees
python verify_edge.py              # only the Worker may reach the API once EDGE_KEY is set
python verify_health_strict.py     # /api/health?strict=1 for uptime monitors
python verify_shop.py              # shop, stock and M-Pesa handling
python verify_redteam.py           # shop from an attacker's view
python verify_u18.py               # Hockey5s World Cup seed: pools, schedule, upgrade path
python verify_ingest.py            # paste-results rules (never overwrite, no new games/teams)
python verify_fih_feed.py          # FIH feed: finals, live scores, knockouts, manual-wins
python verify_match_centre.py      # match centre parsing (Kenya 3-4 Austria, minutes to the second)
python verify_highlights.py        # highlight links: YouTube only, admin only, backups
python verify_auto_highlights.py   # automatic highlights matched from video titles
python verify_add_fixture.py       # admin "Add a fixture" form
python verify_portals.py           # agent page, admin page and app: what one saves, the others see
python verify_calendar.py          # KHU's season calendar, the play-offs' games, games without a score
python verify_ground.py            # live scores entered at the ground: rules, link, alerts, the result
python verify_playoffs.py          # the National League play-offs: who is sure, scores, shoot-outs, who goes on
python verify_match_pages.py       # the page every game has, also without one at KHU
python verify_past_seasons.py      # past seasons from KHU's site: checks, crawling, never overwriting
python verify_past_data.py         # older seasons in backend/past_data/: files add up, reach the database once, shown right
python verify_player_lists.py      # players of each club and changes of club, from KHU's lists
python verify_match_sheets.py      # goals and cards from KHU's match sheets, Stats, old match pages
python verify_league_seasons.py    # the next season: when it starts, what happens to the old one, going back
python verify_club_records.py      # places of the table, champions, titles, records, home and away, on this day, what if
python verify_follow_search.py     # search, following players and matches, calendar and directions
python verify_kenya.py             # Kenya's national teams: the records add up, pages, alerts
python verify_rankings.py          # FIH's world rankings read right and kept up to date, and the road to the next big tournaments
python verify_tms_games.py         # one game in full: FIH's page read right, only the right game kept, players' names
python verify_tms_new.py           # Kenya's new tournaments from FIH's list: which ones, plain names, never twice
python verify_umpires_clubs.py     # Kenya's umpires abroad and Kenyan clubs in Africa: the files add up, a person's page at FIH read right
python verify_tms_feed.py          # Kenya's tournaments from FIH's match system: read right, manual entries win
python verify_predictions.py       # score predictions: which games, points, corrections, groups, what stays secret
python verify_fantasy.py           # fantasy hockey: players and prices, which teams can be saved, points, the week that is fixed, friends' tables
python verify_news_push.py         # news alerts: only who asked for the topic, each thing once, nothing old, nothing at night
python verify_weather.py           # the weather: nothing asked before the admin agrees to MET Norway's terms, as seldom as they say, the right hour
python verify_votes.py             # fan votes: one per phone, closed at the start, what is stored
python verify_khu_news.py          # KHU's magazine and news: read right, a flood of posts waits, hiding one, our own small pictures
python verify_seo.py               # search-engine pages: leagues, teams, seasons, sitemap
python verify_seo_tournaments.py   # search-engine pages: tournaments, latest results and fixtures
python verify_indexnow.py          # telling Bing about new and changed pages
python verify_roundups.py          # weekly round-up: real-results text, drafts, publishing, article pages
python verify_audit6.py            # security audit 6
python verify_security_dec2026.py  # security review of December 2026
python verify_security_dec2026b.py # the second one: each attack tried again
python verify_security_dec2026c.py # the third one: the features added after the second
cd .. && node edge/worker.test.mjs # Worker rate-limit keys, cache and retry (run from the repo root)
cd frontend/khu-frontend && node sw.test.mjs   # service worker rules
cd ../../backend
cd ../frontend/khu-frontend
npm run build                  # Vite production build into frontend/khu-frontend/build, plus the drawn home page
npm test                       # Vitest (App render, consent, remembered-place address)
```

## Deployment & data persistence

Backend on Render (paid instance), frontend on Vercel (Hobby). Without `DATABASE_URL`, Render's disk is **ephemeral**, so data entered through the admin portal is lost on a restart unless persisted:

- Public data (manual results, team/player stats, tournaments): export the seed JSON from the admin portal and commit it to `backend/` (`tournaments_seed.json`, etc.).
- Agent accounts contain password hashes, so they are **not** committed. Export them and store the value in the `AGENTS_SEED` environment variable.
- Set `ADMIN_TOKEN`, `ADMIN_USERNAME`, `ADMIN_PASSWORD` and `ALLOWED_ORIGINS` on Render (see `render.yaml` and `backend/env.example`).
- `admin.html` and `agent.html` hardcode the backend URL; update it if your Render service name differs.

## Important notes

- This is **not an official KHU product** — it's a fan-built tool that reads publicly available data from the KHU website.
- Data accuracy depends entirely on kenyahockeyunion.org staying online and unchanged in structure. If they redesign their site, the scraper's selectors may need updating.
- Before deploying publicly, generate your own VAPID keypair (instructions in `backend/push.py`) rather than reusing any example keys.
- Requests to KHU respect a 15-minute scheduled refresh of 16 pages (plus, while games are on, a quick look every 2 minutes at one page per league that plays) and a circuit breaker that stops all automatic requests if the site becomes unreachable, resuming automatically once it recovers.
- Favorites and push subscriptions are stored per-device, not per-account — there is no login system, and no personal data beyond a browser's push endpoint and what it follows is ever collected.

## Contributing

See [CONTRIBUTING.md](./CONTRIBUTING.md). `main` is protected: every change goes through a pull request that the owner approves (see `.github/CODEOWNERS`), and the owner reviews contributor branches with [docs/REVIEWING_PRS.md](./docs/REVIEWING_PRS.md).

## License

MIT — see [LICENSE](./LICENSE).


## Off-site backups and season history

- **Shop (optional, off until set up):** a Shop button appears in the app header once an admin adds a store. Several independent stores, each with logo, products (brand, type, up to 4 pictures, stock) and a delivery fee. Fans bag items, enter delivery details and pay by M-Pesa prompt; the order moves paid → preparing → shipped → delivered on the admin *Shop* tab. Prices and stock are decided on the server; an order counts as paid only when Safaricom confirms the right amount. Payments go to one paybill/till and the admin page shows what each store is owed. Setup and the business/legal checklist: [docs/SHOP_SETUP.md](docs/SHOP_SETUP.md).
- **Edge layer (optional):** a Cloudflare Worker in front of the API cuts off floods and password guessing, adds a Turnstile human check on logins and orders, and never misses an M-Pesa payment report; Render can be locked so only the Worker reaches it. Setup: [docs/EDGE_SETUP.md](docs/EDGE_SETUP.md). The server also settles any waiting shop order with Safaricom every minute.
- **Nightly off-site backup** (step-by-step: [docs/BACKUP_SETUP.md](docs/BACKUP_SETUP.md)): set `BACKUP_S3_ENDPOINT`, `BACKUP_S3_BUCKET`, `BACKUP_S3_KEY_ID`, `BACKUP_S3_SECRET` on Render (Cloudflare R2 or Backblaze B2 both work). A dated JSON copy is uploaded every night at 02:00 EAT and the app never deletes old ones. Turn on bucket versioning/object-lock and give the key write-only access if possible. The file restores through the admin page.
- **Season history:** the admin page has "Save season to history" (freezes the current tables, results and tournaments). Saved seasons are append-only, are included in backups, and are readable at `GET /api/seasons` and `GET /api/seasons/<label>`. Past seasons supplied as files go in through `POST /api/admin/seasons/import`.

## Past matches and match status notices

- **Permanent archive:** every fixture and result the app ever sees is copied into a `match_archive` table on every refresh and never deleted. A score, once archived, is never replaced by a score-less copy. Fans browse it under *Results → Past matches* (filter by league, season, team and dates); the API is `GET /api/matches/history`.
- **A result under a wrong date:** two clubs meet once at each one's home in a season. A result whose game KHU has on another day moves to that day (same score) or is refused with KHU's date (another score), so no game counts twice.
- **Walkovers:** admins and agents choose *How it ended* when they add a league result. A walkover is always 5–0, counts in the table, shows as W/O, and gives no points in the predictions and in fantasy hockey.
- **Status notices:** admins and agents can mark a match postponed, rescheduled (with the new date), suspended, abandoned (minute and score when it stopped), cancelled or awarded, with a reason. The notice shows on the match card for fans, rescheduled matches move to their new date, and a stopped match leaves the Live list. Notices never change the table: enter a real score the normal way if a result stands. Every change is logged in `match_status_log`.
- Both are included in backups and restores.

## Analytics, sponsor slot and past seasons

- **Analytics (private, no cookies):** the app counts screen views, installs and one visit per person per day. A person is counted from a one-way fingerprint that changes daily, so nobody can be followed across days; IP addresses are never stored, fingerprints are deleted after 3 days, and browsers that send Do Not Track / Global Privacy Control are not counted. Numbers are on the admin page under *Visitors & usage* (`GET /api/admin/analytics/summary`).
- **Sponsor slot:** the admin page's *Sponsor slot* card manages a sponsor (name, message, https link, PNG/JPEG/WebP logo up to 400 KB, optional dates). It shows on Home, Fixtures and Results, always labelled "Sponsored". Views (card at least half visible) and clicks are counted per sponsor, so you can show a sponsor real numbers. Links must be https; SVG logos are refused.
- **Past seasons:** the Table page has a season picker (this season back to 2009): each season shows its leagues, who won, the table and every result we hold. The Cups tab's *Champions* list opens the Table page at a year. Results → *Past seasons* searches old results by season, league and team. Seasons come from the files in `backend/past_data/`, *Save season to history*, *Add a past season* (file import) or *Past seasons from the KHU website* on the admin page, and are permanent.
- **Older seasons (`backend/past_data/`):** seasons KHU's site no longer shows (2009, 2016 to 2019, read from the Internet Archive's copies of its old websites) and leagues of 2023 to 2025 that were missing. One file per season says where it comes from and, for each league, whether the table is KHU's own, worked out from the results, or missing. `champions.json` names the winners of seasons with no final table, each with a newspaper or KHU link. At start-up the server adds what the database does not have and changes nothing else (`backend/past_data.py`). To correct an old result, edit the file and, if the wrong one is already saved, delete it on the admin page.
- **Search engines (SEO):** the app keeps its place after "#", which Google ignores, so `backend/seo_pages.py` also serves plain HTML pages with real addresses: `/leagues/` (the top five of every table, Premier to National League) and `/leagues/<league>` (full table, latest results, upcoming fixtures), `/teams/` and `/teams/<team>` (position, results, fixtures), `/seasons/` and `/seasons/<year>` (final tables, champions), `/tournaments/` and `/tournaments/<id>` (winners, knockouts, pool tables, every score, how Kenya did; built by `backend/seo_tournaments.py`), `/kenya/` and `/kenya/<team>` (the national teams, `backend/seo_kenya.py`; under-18 players are not named there), `/kenya/umpires` and `/kenya/clubs` (Kenyan umpires abroad, Kenyan clubs in Africa), `/results/` (latest scores from every league), `/fixtures/` (upcoming games by day and ground), plus a live `/sitemap.xml` listing them all. Once an hour the live server tells Bing which of those pages changed (`backend/indexnow.py`; Google reads the sitemap). A tournament added on the admin page gets its search page by itself. Vercel forwards these addresses to `/api/seo/...` through the edge Worker, which keeps each page for 5 minutes (sitemap 15). Each page has its own title, description, canonical address, schema.org data (breadcrumbs, teams, upcoming matches as SportsEvent), links to the other pages and a button into the live app. Logo images come from the website's own `/api/logo`.
- **Weekly round-up (`backend/roundups.py`):** every Monday 09:07 (Kenya time) a draft article is written from the past week's real results and tables: per league, the scores, a few sentences (big wins, draws, surprise results, who leads and by how much) and next week's fixtures. Weeks with no results get no article. On the admin page (*Visitors & sponsors*) the admin can add a title, intro or their own note, hold it, publish, hide, or write an earlier week. Unheld drafts publish on their own after `ROUNDUP_AUTO_PUBLISH_HOURS` (default 8; 0 = never). Published articles are frozen and live at `/news/<slug>` (NewsArticle schema, in the sitemap), with the newest linked from the app's home screen.
- **The next season (`backend/league_seasons.py`):** KHU makes a new page for every league each season. The server looks at KHU's list of seasons every six hours. A league goes on to its new season when that has at least three games with dates and either the old one has no games left (and the new one starts within 45 days) or a game of the new one has been played. Leagues go on one by one, so the Super League can finish 2026 while the Premier League starts 2027. The final table then goes to the past seasons, results and corrections entered by hand stay with the old season, and the table, games, players and match sheets come from the new one. The admin page (*Seasons*, "The season each league shows") says what each league shows and what a new season is waiting for, and can start it or go back. If KHU changes its pages so that this would not work, the log says so at the next start: "KHU's calendar page shows no games".
- **News from KHU (`backend/khu_news.py`):** every six hours the server reads the public list of posts of KHU's website: the magazine Hockey Jamii (a PDF about once a month) and news. The app shows title, date, picture and, for a news text, its first lines, and links to KHU for the rest. KHU's pictures are large and its website is slow, so the server keeps a small copy of each. More than five new posts at once are held back until the admin presses *Read KHU's website now* (*Visitors & sponsors*), because a WordPress site that was broken into usually fills up with advertising. The admin can hide any post.
- **Past seasons from the KHU website (2022 onwards):** on the admin page (*Seasons*), tick KHU season numbers, choose the league and year, and import. The server reads each season slowly in the background (`backend/past_seasons.py`): the season's own page for KHU's final table, then each team's page filtered to that season (following opponents, so playoffs with no table are found too) and, optionally, every match page for venue and matchday. Tables go into the season's history; matches go into the match archive, so they also appear in *Past results* with a season filter. The current season's numbers are refused, archived scores are never changed, and tables saved by hand are never replaced. *Find more season numbers* looks numbers up on KHU's site and names them without saving anything. Delay between pages: `PAST_IMPORT_DELAY_SECONDS` (default 1.5, on top of the scraper's own delay).
- Sponsors and daily analytics totals are included in backups and restores.

## Player profiles

- **What fans see:** a Players list on every team page and a page per player (photo, position, shirt number, nationality, captain badge, bio, clubs, season stats, goals log). Top-scorer and transfer rows open the same page.
- **Goals and cards from KHU's match sheets (`backend/match_sheets.py`):** for some games KHU names the scorers and the cards on the match page. Every 15 minutes the server looks at up to 30 pages of this season's finished games: first those it has never read, then again after 6 hours (in the first three days), a day (first three weeks), a week and later six weeks, because sheets often appear late. The sheets of 2022 to 2026 as they stood on 27 December 2026 are in `backend/past_data/sheets.json`; what the server reads is saved in the database (`match_sheets`, in the backups) and wins over the file. Scorers entered by an admin or agent always win over KHU's. A page without a sheet never empties one we have, and the app always says how many goals have a scorer named, because KHU fills in a sheet for part of the games only.
- **Players and transfers from KHU's lists (`backend/player_lists.py`):** every KHU season page has a list of its players with their club. The lists of 2022 to 2026 are in `backend/past_data/players.json`; this season's are read again every night and saved in the database, so a new signing shows a day after KHU lists it. A list that comes back empty or much shorter is ignored. KHU's lists are not complete (for some clubs only those who scored or were carded), so the app never says that a player left a club, only when they were last listed there and where they are listed now. A change of club is shown only when it is certain: one club in a season, another one before. The same name on two KHU pages at two clubs is left out, because it may be two people. KHU also names some players twice: at one club, a name in two spellings ("Dismas" and "Dismus Kimutai"), or one shirt number in one season with a name in common, is one player.
- **This season's players of a club** are those on KHU's list for this season, anyone with a goal recorded, and anyone an admin or agent added. Names that only came from KHU's site or from a file loaded with *Restore* do not count as added by hand unless they have a position, captain, nationality or bio, which KHU's site never gives. Somebody KHU lists for another club now is shown under *Players of earlier seasons* with "now at".
- **Photos KHU adds** come with the nightly player lists: a player without a photo here gets the one on KHU's site. Each address is used once, so a photo you take off does not come back; a new one from KHU does. Badges come with each league's table, and a club keeps its badge in old results after it has left the leagues.
- **How data gets in:** the admin page (*Players*) and the agent page (Players tab) have a form for shirt number, position, bio and photo; photos are shrunk in the browser first. The admin's *Players* section also has **Import squads from the KHU website**, which reads each team's public player list (names, shirt numbers, photos) in the background and only fills gaps: nothing an admin or agent entered is ever overwritten. Positions are not on the KHU site. **A shirt number identifies a player within a team**: two players of one team cannot share a number, the import completes whoever already wears that number instead of adding a second profile, and the admin form has a button to merge duplicates made earlier. The form also offers the players who are only on KHU's lists, so a photo or position can be added without typing the name.
- **Taking a player off the app:** pick them in the admin form and press *Remove this player from the app*. The name then stays off the team pages, the transfers and the player pages, even though KHU's website goes on listing it; saving the player again brings it back.
- **Privacy:** only add a photo with the player's permission (a parent or guardian's for anyone under 18). There is deliberately no field for date of birth, address or phone number. Photos and profiles are included in backups and restores; a file with just `player_profiles` can also be loaded through the admin Restore button.
- **Pages' security policy:** photo previews must use `FileReader` (data URLs); `blob:` images are blocked on `admin.html` and `agent.html`.
