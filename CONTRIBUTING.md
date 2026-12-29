# Contributing to KHU Live App

## Ground rule — read this first

**No hallucinated data. Ever.** Every score, standing, and fixture shown
in the app must trace back to something KHU actually published — scraped
from their live site, extracted from their own PDF, or entered by a
person who verified it. If a scraper can't find something, the correct
behavior is an empty/error state, never a guess.

## Local setup

### Backend
```bash
cd backend
pip install -r requirements.txt --break-system-packages   # or use a venv
cp env.example .env    # fill in real values — never commit .env
uvicorn main:app --reload
```

### Frontend
```bash
cd frontend/khu-frontend
npm install
npm start
```

Set `REACT_APP_API_URL` in a `.env.local` file if your backend isn't at
`http://localhost:8000`.

## Before opening a PR

1. **Backend**: verify `python3 -c "import main"` succeeds cleanly and
   run `python verify_robustness.py` and `python verify_security.py`,
   plus the script for the area you touched (`verify_manual_results_v2.py`
   and `verify_auto_retire.py` for manual results, `verify_match_corrections.py`
   for corrections, `verify_live_watch.py` for the scraper schedule,
   `verify_shop.py` for the shop). If you changed `edge/`, also run
   `node edge/worker.test.mjs` from the repo root. CI runs every
   `verify_*.py` script on each pull request too, but running the
   relevant ones first saves a round trip.
2. **Frontend**: run `npm test` and `npm run build` (and `node sw.test.mjs`
   if you touched the service worker) before pushing. The build uses Vite,
   the same as Vercel; CI runs these as well.
3. If you touched anything in `scraper.py` that targets a specific KHU
   URL or HTML structure, verify against the *real* site — this
   codebase has more than one bug already caused by assuming a URL or
   selector worked without checking (see ARCHITECTURE.md §3 for the
   most significant example).

## If you have Write access

1. Never push to `main`. It is protected and every change needs the owner's approval.
2. Work on your own branch (`fix/short-description` or `feat/short-description`) and open a pull request with a clear description. Add a screenshot for visual changes.
3. Keep each pull request small and focused: one fix or one feature.
4. Ask before touching payments (`backend/mpesa.py`, `backend/shop.py`), the admin or agent pages, or anything in `backend/`.
5. Never put a password, key or token in code, issues, pull requests or chat.
6. Report a suspected security problem privately to the owner, not in a public issue.

Reviewers: see `docs/REVIEWING_PRS.md`.

## Conventions this codebase already follows

- **Team name corrections** live in dedicated, well-commented dicts
  (`TEAM_NAME_CORRECTIONS`, `PDF_NAME_CORRECTIONS`,
  `LOGO_NAME_ALIAS_GROUPS`) rather than scattered inline fixes. If you
  find a new name mismatch, add it there with a comment explaining the
  evidence (which pages showed which name).
- **Never guess a fuzzy match**. The matching system in `main.py`
  (`fuzzy_match_logo`, `_find_standings_entry_for_team`) requires gender
  and squad-qualifier agreement, and only acts when exactly one
  candidate qualifies. If you're tempted to loosen this to "fix" a
  missing match, first check whether it's actually two different teams
  (development squad, reserve team, different gender) before assuming
  it's a bug.
- **Anything that must survive a Render restart** needs a
  git-committed seed file, not just a database row — see
  ARCHITECTURE.md §4. If you add a new persistent data type, follow the
  existing pattern (`pdf_fixtures_seed.json`,
  `manual_results_seed.json`).
- **Multiple data sources merge, never overwrite.** If you're adding a
  new source of fixtures/results, follow `merge_pdf_fixtures_into_scraped`
  / `merge_manual_results_into_scraped`'s pattern: an existing entry for
  a match always wins, a new source only fills genuine gaps.

## How a screen should look

Check a new or changed screen against these before opening a PR.

1. **One main button.** At most one solid red button (`.btn-main`, or `.ma-main` on match pages): the thing most fans
   need there right now. The others are quiet (`.btn-quiet`). What is needed once in a while goes one tap deeper.
2. **Hockey's own terms** for the game itself: P, W, D, L, GF, GA, GD, Pts, H, A, FT, PPD, Form, "W7 D1 L1"
   (`wdl` in `utils/record.js`). Don't spell them out as "won" or "let in" (Geofry, 29 December 2026). Everything
   around the game, such as an order or a setting, is said in ordinary words.
3. **Show how far it is**, for anything that takes time: an order, a cup that is on.
4. **Show the thing itself**: a club's crest, a product's picture.
5. **Names, not codes.** Leagues go through `pillLabel` or `cardLabel` (LeaguePills.jsx), so KHU's "PLM" never reaches a
   fan. An order is called by what was bought; its code is in the details.
6. **No button twice.** The whole row opens the page; nothing repeats what the page already shows.
7. **Colour only for what matters**: live, something you have to do, places that lead somewhere, links. Finished things
   are grey.

Sizes, corners and the 4 px grid are set at the top of `App.css`.

## Verifying against the real site

Several past bugs in this project came from assuming a URL or HTML
structure worked without checking it directly. Before changing scraping
logic:

1. Fetch the actual page (a browser, or a tool with real network access —
   note that some sandboxed dev environments block `kenyahockeyunion.org`
   entirely, which can produce a false "it's broken" signal that's
   actually just a network restriction).
2. Compare the real HTML/structure against what the parser expects.
3. If you're changing a class name or URL pattern the scraper depends
   on, document the real evidence in a comment, the same way existing
   code does (e.g. `scraper.py`'s "TEAM-PAGE-BASED RESULTS SCRAPING"
   section explains exactly what was tested and found).

## Copyright / attribution

All data originates from `kenyahockeyunion.org`. This app is not
affiliated with or endorsed by Kenya Hockey Union. Keep the "Unofficial
Fan App" labeling intact in the UI, manifest, and page metadata unless
KHU has explicitly granted official recognition — see PRD.md §7.
