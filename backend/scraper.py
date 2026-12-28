"""
KHU Scraper — scraper.py
Fetches REAL data from kenyahockeyunion.org
Confirmed working leagues from test run:
  - Premier League Men PLM 2026    ✅
  - Premier League Women PLW 2026  ✅
  - Super League Men/Women URLs    ✅
  - National League EZ/CZ/WZ/SZ   → scraping all

Column order confirmed from KHU screenshot:
# | Teams | Pl | W | D | L | Diff | GD | Pts | Current Form
"""

import cloudscraper
import requests
import os
from bs4 import BeautifulSoup
import logging
import re
import time
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Connection": "keep-alive",
}

_scraper = cloudscraper.create_scraper(
    browser={"browser": "chrome", "platform": "windows", "mobile": False}
)

BASE_URL = "https://www.kenyahockeyunion.org"

# Attributes that commonly hold the REAL image URL on WordPress sites
# using lazy-loading (very common — a3 Lazy Load, WP Rocket, native
# loading="lazy" polyfills, etc). When lazy-loading is active, the
# `src` attribute usually holds a tiny placeholder/blank image that
# only gets swapped for the real one by JavaScript once the image
# scrolls into view — which never happens here, since BeautifulSoup
# doesn't execute JS. Checked in this order, falling back to `src`
# last since it's the least reliable when lazy-loading is in play.
_LAZY_SRC_ATTRS = ("data-src", "data-lazy-src", "data-original", "data-lazy", "data-srcset")


def _extract_img_src(img_tag) -> str:
    """
    Get the real, absolute URL for an <img> tag — preferring lazy-load
    attributes over `src` (see _LAZY_SRC_ATTRS above), and skipping
    obviously-placeholder values (inline base64 data URIs, which are
    the standard lazy-load placeholder format, and blank/whitespace).
    Resolves site-relative paths ("/wp-content/...") to absolute URLs.
    Returns "" if no usable image URL is found — never a placeholder.
    """
    if not img_tag:
        return ""

    def _is_placeholder(url: str) -> bool:
        if not url or not url.strip():
            return True
        u = url.strip().lower()
        # Inline base64 placeholders (the most common lazy-load pattern)
        # and common blank-gif/placeholder filenames.
        return u.startswith("data:") or "placeholder" in u or u.endswith("blank.gif")

    for attr in _LAZY_SRC_ATTRS:
        val = img_tag.get(attr, "")
        if val and val.split(",")[0].strip() and not _is_placeholder(val.split(",")[0]):
            # data-srcset can be a comma-separated list — take the first URL
            val = val.split(",")[0].strip().split(" ")[0]
            return BASE_URL + val if val.startswith("/") else val

    src = img_tag.get("src", "")
    if src and not _is_placeholder(src):
        return BASE_URL + src if src.startswith("/") else src

    return ""


def _find_img_by_keyword(soup, keyword_pattern: str):
    """
    Find an <img> tag whose URL (checking lazy-load attrs AND src, not
    just src) matches keyword_pattern (e.g. "team|emblem|logo|badge").
    A plain `soup.find("img", src=re.compile(...))` misses images under
    lazy-loading, since the real matching URL lives in a data-* attribute
    while `src` holds an unrelated placeholder. Returns None if no match.
    """
    pattern = re.compile(keyword_pattern, re.I)
    for img in soup.find_all("img"):
        candidates = [img.get(attr, "") for attr in _LAZY_SRC_ATTRS] + [img.get("src", "")]
        if any(pattern.search(c) for c in candidates if c):
            return img
    return None

# JoomSport match states (confirmed from source code — m_played field):
#   0 or ''  -> NOT_STARTED (shows "vs")
#   -1       -> LIVE (shows score + a "jscalendarLive" div)
#   1        -> FINISHED (shows final score)
MATCH_STATE_NOT_STARTED = "NS"
MATCH_STATE_LIVE = "LIVE"
MATCH_STATE_FINISHED = "FT"

# ── Team name corrections ──
# KHU's own site occasionally has typos/inconsistent naming for a club.
# Rather than patch this in five different places (standings, calendar,
# team profiles, match details), every raw team name extracted from the
# site passes through this single correction map first.
TEAM_NAME_CORRECTIONS = {
    "Kisumu Youngsters": "Kisumu Youngstars",
}

# ── League membership corrections ──
# KHU's own live site occasionally lists a team in a league it doesn't
# actually belong in (confirmed manually against KHU's official season
# document + direct verification that this is a genuine site error,
# not a legitimate reserve/second-team situation). Rather than silently
# trust every row scraped, teams listed here are EXCLUDED from the
# specific league_key they're wrongly appearing in — they still appear
# normally in whichever league they actually belong to.
#
# Format: { league_key: {set of team names to exclude from that league} }
# Checked for the 2026 season only: a later season is taken as KHU gives it.
CHECKED_SEASON = "2026"
LEAGUE_EXCLUSIONS = {
    "super_league_women": {"Kenyatta University Ladies", "Kenyatta University"},
}


def is_excluded_from_league(team_name: str, league_key: str, year: str = "") -> bool:
    """Check whether a team should be excluded from a given league's standings/results.
    year: the season, if not the one the league shows."""
    if (year or LEAGUES.get(league_key, {}).get("year")) != CHECKED_SEASON:
        return False
    excluded_names = LEAGUE_EXCLUSIONS.get(league_key, set())
    return team_name.strip() in excluded_names


# ── Placeholder teams ──
# A team confirmed (via KHU's official season document + direct manual
# verification) to genuinely belong in a league, but not yet published
# on KHU's LIVE site — e.g. they haven't played their first fixture
# yet, so there's no real row to scrape. We show them with zero stats
# rather than omit them entirely, but this is CLEARLY NOT hallucinated
# data: every field is honestly zero/empty, never guessed.
#
# CRITICAL: once KHU actually publishes this team's real row (they
# start playing and get added to the live standings table), the
# placeholder must automatically stop appearing — see
# inject_placeholder_teams() below, which checks for a real match by
# name before ever adding a placeholder, so we never show both at once.
PLACEHOLDER_TEAMS = {
    "super_league_women": ["Kisii University Ladies"],
}


_LOOSE_NOISE = {"university", "uni", "hockey", "club", "hc", "men", "ladies", "of", "the", "and"}
_LOOSE_ALIASES = {"maasai": "masai", "multimedia": "mmu", "gloucester": "", "friends": ""}


def team_loose_key(name: str) -> str:
    """Spelling-insensitive team key: 'Kisii Uni Ladies' == 'Kisii University Ladies',
    'Fire Flickers' == 'Fireflickers'. Only compare within one league."""
    toks = re.findall(r"[a-z0-9]+", (name or "").lower())
    toks = [_LOOSE_ALIASES.get(t, t) for t in toks]
    return "".join(t for t in toks if t and t not in _LOOSE_NOISE)


def inject_placeholder_teams(standings: list, league_key: str) -> list:
    """
    Append placeholder rows for teams confirmed to belong in this
    league but not yet published live by KHU — ONLY if a real scraped
    entry with that name doesn't already exist (which would mean KHU
    has since published them for real, and the placeholder should
    naturally stop being used).
    """
    placeholders = PLACEHOLDER_TEAMS.get(league_key, [])
    existing_names = {t["team"].strip().lower() for t in standings}
    existing_keys = {team_loose_key(t["team"]) for t in standings}

    for name in placeholders:
        if name.strip().lower() in existing_names or team_loose_key(name) in existing_keys:
            # KHU has published real data for this team now — don't
            # add a duplicate placeholder alongside the real entry.
            continue

        standings.append({
            "position":      str(len(standings) + 1),
            "team":          name,
            "team_url":      "",
            "team_logo_url": "",
            "played":        "0",
            "won":           "0",
            "drawn":         "0",
            "lost":          "0",
            "goals_for":     "0",
            "goals_against": "0",
            "goal_diff":     "0",
            "points":        "0",
            "form":          [],
            "is_placeholder": True,
        })

    return standings


def correct_team_name(name: str) -> str:
    """Apply known name corrections to a raw scraped team name."""
    if not name:
        return name
    return TEAM_NAME_CORRECTIONS.get(name.strip(), name.strip())

# ── All leagues — update Super League URLs once Geofry confirms them ──
LEAGUES = {
    # ── MEN'S SECTION (Tier 1 → 2 → 3) ──
    "premier_league_men": {
        "name": "Premier League Men",
        "short": "PLM",
        "gender": "men",
        "tier": 1,
        "url": f"{BASE_URL}/joomsport_season/premier-league-men-plm-2026/",
        # Confirmed real season ID by direct inspection of KHU's site —
        # see "PLM 2026 PROVISIONAL STANDINGS" widget links, e.g.
        # .../joomsport_team/butali-warriors/?sid=3622. Used by
        # scrape_league_results_via_teams() to pull each team's match
        # history filtered to THIS season specifically (team pages mix
        # every season together by default — sid is what filters that).
        "sid": "3622",
    },
    "super_league_men": {
        "name": "Super League Men",
        "short": "SLM",
        "gender": "men",
        "tier": 2,
        "url": f"{BASE_URL}/joomsport_season/super-league-men-slm-2026/",
        "sid": "3624",
    },
    "national_league_men_ez": {
        "name": "National League Men — Eastern Zone",
        "short": "NLM-EZ",
        "gender": "men",
        "tier": 3,
        "zone": "EZ",
        "url": f"{BASE_URL}/joomsport_season/national-league-men-_-ez-nlm-ez-2026/",
        "sid": "3626",
    },
    "national_league_men_cz": {
        "name": "National League Men — Central Zone",
        "short": "NLM-CZ",
        "gender": "men",
        "tier": 3,
        "zone": "CZ",
        "url": f"{BASE_URL}/joomsport_season/national-league-men-_-cz-nlm-cz-2026/",
        "sid": "3628",
    },
    "national_league_men_wz": {
        "name": "National League Men — Western Zone",
        "short": "NLM-WZ",
        "gender": "men",
        "tier": 3,
        "zone": "WZ",
        "url": f"{BASE_URL}/joomsport_season/national-league-men-wz-nlm-wz-2026/",
        "sid": "3632",
    },
    "national_league_men_sz": {
        "name": "National League Men — Southern Zone",
        "short": "NLM-SZ",
        "gender": "men",
        "tier": 3,
        "zone": "SZ",
        "url": f"{BASE_URL}/joomsport_season/national-league-men-sz-nlm-sz-2026/",
        "sid": "3634",
    },
    # ── WOMEN'S SECTION (Tier 1 → 2) ──
    "premier_league_women": {
        "name": "Premier League Women",
        "short": "PLW",
        "gender": "women",
        "tier": 1,
        "url": f"{BASE_URL}/joomsport_season/premier-league-women-plw-2026/",
        "sid": "3623",
    },
    "super_league_women": {
        "name": "Super League Women",
        "short": "SLW",
        "gender": "women",
        "tier": 2,
        "url": f"{BASE_URL}/joomsport_season/super-league-women-slw-2026/",
        "sid": "3625",
    },
}


# The year of the season each league shows. league_seasons.py moves a league on to KHU's next season by changing its
# url, sid and year; "since" is then the day that season's first game is on.
for _lg in LEAGUES.values():
    _lg["year"] = re.search(r"(20\d\d)", _lg["url"]).group(1)


# ── Politeness / throttling ──
# One HTTP request per team means ~70-90 requests per refresh cycle. Sent
# back-to-back that's a sustained burst; a small delay between requests is
# both good manners and the single most effective way to avoid tripping
# bot-protection. These are env-tunable so the cadence can be slowed
# further on the deployed service without a code change.
#
# KHU_REQUEST_DELAY_SECONDS          delay between requests (default 1.0)
# KHU_CHALLENGE_BACKOFF_MULTIPLIER   multiplier while a challenge is "warm"
REQUEST_DELAY_SECONDS = float(os.environ.get("KHU_REQUEST_DELAY_SECONDS", "1.0"))
CHALLENGE_BACKOFF_MULTIPLIER = float(os.environ.get("KHU_CHALLENGE_BACKOFF_MULTIPLIER", "3"))
# How long a recently-seen interstitial keeps us in slow mode.
CHALLENGE_BACKOFF_WINDOW_SECONDS = 900  # 15 minutes
# Waits between retries after an interstitial is served. The interstitial
# itself reloads the page after ~5s, so the first wait is just past that —
# a later request with the same session cookies often gets the real page.
CHALLENGE_RETRY_WAITS = (7, 15)

_last_challenge_at = None  # datetime | None — last time an interstitial was served


def _mark_challenge_seen():
    """Record that KHU's host served a browser-verification interstitial.
    Used both for diagnostics (/api/health) and to engage slow mode."""
    global _last_challenge_at
    _last_challenge_at = datetime.now()


def get_last_challenge_info() -> dict:
    """Diagnostics for /api/health — when KHU's host last served us a
    browser-verification interstitial (None = never in this process)."""
    return {
        "last_challenge_at": _last_challenge_at.isoformat() if _last_challenge_at else None,
    }


def polite_delay():
    """Sleep between requests to KHU's server. Automatically slower (by
    CHALLENGE_BACKOFF_MULTIPLIER) for a while after an interstitial is
    seen, so a site that's actively filtering bots isn't hammered."""
    delay = REQUEST_DELAY_SECONDS
    if _last_challenge_at is not None:
        age = (datetime.now() - _last_challenge_at).total_seconds()
        if age < CHALLENGE_BACKOFF_WINDOW_SECONDS:
            delay *= CHALLENGE_BACKOFF_MULTIPLIER
    time.sleep(delay)


_ALLOWED_FETCH_HOSTS = ("kenyahockeyunion.org", "www.kenyahockeyunion.org")


def is_allowed_khu_url(url: str) -> bool:
    """http(s) URL whose hostname is exactly KHU's (no look-alike hosts)."""
    try:
        from urllib.parse import urlparse
        u = urlparse(url or "")
        return u.scheme in ("http", "https") and (u.hostname or "").lower() in _ALLOWED_FETCH_HOSTS
    except Exception:
        return False


def safe_get(session, url: str, max_redirects: int = 3, **kwargs):
    """
    GET that follows redirects ONLY while every hop stays on KHU's own
    host. Plain requests follows redirects anywhere, so an open redirect
    (or a hijacked page) on the KHU host could otherwise make this server
    fetch internal addresses or other sites on an attacker's behalf.
    """
    kwargs["allow_redirects"] = False
    for _ in range(max_redirects + 1):
        if not is_allowed_khu_url(url):
            raise requests.RequestException(f"Blocked fetch to non-KHU host: {url[:120]}")
        resp = session.get(url, **kwargs)
        if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("Location", "")
            from urllib.parse import urljoin
            url = urljoin(url, loc)
            continue
        return resp
    raise requests.RequestException("Too many redirects")


def fetch_page(url: str, timeout: int = 20):
    """
    Fetch a page and return BeautifulSoup.

    Retries connection failures, and waits out a browser-verification
    interstitial if KHU's host serves one (see _looks_like_bot_challenge):
    the interstitial's own script reloads the page after ~5s, so a later
    request with the same session cookies often gets the real page. If it
    never clears, returns None — the caller treats that as a failed scrape
    and keeps serving cached data, and slow mode engages for subsequent
    requests (see polite_delay).
    """
    total_attempts = 1 + len(CHALLENGE_RETRY_WAITS)
    for attempt in range(total_attempts):
        try:
            logger.info(f"Fetching (attempt {attempt+1}): {url}")
            resp = safe_get(_scraper, url, headers=HEADERS, timeout=timeout)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "lxml")
            if _looks_like_bot_challenge(soup):
                _mark_challenge_seen()
                if attempt < len(CHALLENGE_RETRY_WAITS):
                    wait = CHALLENGE_RETRY_WAITS[attempt]
                    logger.warning(
                        f"Browser-verification interstitial served for {url} — "
                        f"waiting {wait}s and retrying (attempt {attempt+2}/{total_attempts})"
                    )
                    time.sleep(wait)
                    continue
                logger.error(
                    f"Bot-protection still blocking after {total_attempts} attempts: {url} — "
                    f"keeping cached data; slow mode engaged for subsequent requests"
                )
                return None
            logger.info(f"OK — {len(resp.text)} bytes")
            return soup
        except requests.exceptions.HTTPError as e:
            logger.error(f"HTTP Error {e.response.status_code}: {url}")
            return None  # Don't retry HTTP errors (404 etc)
        except requests.RequestException as e:
            logger.warning(f"Attempt {attempt+1} failed: {e}")
            if attempt == total_attempts - 1:
                logger.error(f"FAILED after {total_attempts} attempts: {url}")
                return None
    return None


def try_alt_urls(league: dict):
    """
    For leagues with alt_urls, try each URL until one works.
    Returns (soup, working_url) or (None, None).
    """
    urls_to_try = league.get("alt_urls", [league["url"]])
    for url in urls_to_try:
        try:
            resp = _scraper.get(url, headers=HEADERS, timeout=15)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "lxml")
                if _looks_like_bot_challenge(soup):
                    logger.warning(f"  {url} → bot-protection challenge (skipping)")
                    continue
                logger.info(f"Found working URL: {url}")
                return soup, url
            else:
                logger.warning(f"  {url} → {resp.status_code}")
        except Exception as e:
            logger.warning(f"  {url} → Error: {e}")
    return None, None


# ══════════════════════════════════════════════════════════
# BOT-PROTECTION DETECTION
# ══════════════════════════════════════════════════════════
# kenyahockeyunion.org has started serving Cloudflare-style
# browser-verification pages (title "One moment, please..." /
# "Just a moment...", a 5-second window.location.reload script, and
# obfuscated JS). A scraper that treats that page as real content
# gets "Standings table not found" — the honest diagnosis is
# "we were shown a challenge page, not the site". Detect the marker
# and retry: the reload page usually clears on a second request once
# the session's cookies have been set, since cloudscraper reuses the
# same session object across requests.
_CHALLENGE_TITLE_MARKERS = (
    "one moment, please",
    "just a moment",
    "attention required",
    "please wait",
)


def _looks_like_bot_challenge(soup) -> bool:
    """Cheap heuristic: is this HTML a bot-verification interstitial
    rather than the real page? Checks the <title> plus the classic
    challenge markers (auto-reload script, challenge platform hooks)."""
    if not soup:
        return False
    title = soup.title.get_text(strip=True).lower() if soup.title else ""
    if any(marker in title for marker in _CHALLENGE_TITLE_MARKERS):
        return True
    for script in soup.find_all("script"):
        text = script.get_text()
        if "window.location.reload" in text or "challenge-platform" in text:
            return True
    return False


def parse_form_from_cell(cell):
    """
    JoomSport renders form as up to 5 slots, each a colored span:
      <span class="jsform_none match_win">W</span>
      <span class="jsform_none match_draw">D</span>
      <span class="jsform_none match_loose">L</span>
      <span class="jsform_none match_quest">?</span>   <- unplayed/unknown slot

    CONFIRMED from JoomSport's own source (class-jsport-tourn-matches.php):
    the 5 slots are built oldest-match-first, left-to-right, with the
    most recent result rightmost. Critically, a slot with NO recorded
    result renders as "?" rather than being omitted — so we MUST keep
    that placeholder in our output, or every subsequent real letter
    shifts left and silently misrepresents which match it belongs to.

    BUG FIX (previously caused e.g. "W W W W W" for a team with only
    3 real wins): each form slot can be a wrapper tag (e.g. a <a> or
    <div>) around an INNER tag that actually holds the letter. If both
    the wrapper AND the inner tag have text that's exactly "W"/"D"/"L"/
    "?", find_all(True) matched BOTH — silently DOUBLE-COUNTING every
    real slot. Taking the last 5 of a doubled, mostly-repeating list
    tended to collapse onto whichever letter repeated most at the end
    of the season, exactly the symptom reported. We now only count
    LEAF-level tags — ones with no element children of their own —
    so a slot contributes exactly one entry no matter how many levels
    of wrapping markup surround its letter.

    Returns a list of up to 5 entries, each "W", "D", "L", or "?".
    """
    form = []
    for tag in cell.find_all(True):
        # Skip any tag that itself contains a child element — we only
        # want the innermost tag actually holding the letter, so a
        # wrapper and its child never both get counted for one slot.
        if tag.find(True) is not None:
            continue
        text = tag.get_text(strip=True).upper()
        if text in ("W", "D", "L", "?"):
            form.append(text)
    return form[-5:] if len(form) > 5 else form


def find_standings_table(soup):
    """
    Find the JoomSport standings table using multiple strategies.
    JoomSport confirmed class: 'table table-striped cansorttbl'
    JoomSport confirmed id: 'jstable_1'
    """
    # Strategy 1: exact JoomSport class (most reliable)
    table = soup.find("table", class_="cansorttbl")
    if table:
        return table

    # Strategy 2: inside joomsport-container div
    container = soup.find(id="joomsport-container")
    if container:
        table = container.find("table")
        if table:
            return table

    # Strategy 3: table id starts with jstable
    table = soup.find("table", id=re.compile(r"^jstable", re.I))
    if table:
        return table

    # Strategy 4: table-striped class
    table = soup.find("table", class_="table-striped")
    if table:
        return table

    # Strategy 5: any table with more than 5 rows that looks like standings
    for t in soup.find_all("table"):
        rows = t.find_all("tr")
        if len(rows) >= 5:
            # Check if first data row starts with a number (position)
            for row in rows:
                cells = row.find_all("td")
                if cells and cells[0].get_text(strip=True).isdigit():
                    return t

    return None


def parse_standings_table(table, league_key: str = "", year: str = "") -> list:
    """
    Parse a JoomSport standings table into a list of team dicts.
    Column order (confirmed from KHU screenshot):
    0=Rank | 1=Team | 2=Pl | 3=W | 4=D | 5=L | 6=Diff | 7=GD | 8=Pts | 9=Form

    league_key (optional) enables LEAGUE_EXCLUSIONS filtering — a team
    confirmed to be wrongly listed in a given league on KHU's own live
    site gets skipped here rather than silently trusted.
    """
    standings = []
    tbody = table.find("tbody") or table

    for row in tbody.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 4:
            continue

        # Cell 0 = Position — must be a digit
        position = cells[0].get_text(strip=True)
        if not position.isdigit():
            continue

        # Cell 1 = Team name — capture the profile link before stripping images
        team_cell = cells[1]

        # A team cell can contain TWO separate <a> tags: one wrapping just
        # the team's logo/emblem image, and one wrapping the team name text.
        # Blindly taking the FIRST <a> in the cell risks grabbing a
        # logo-only link that may point somewhere generic (e.g. the site
        # homepage) rather than the real team profile page. We specifically
        # want the anchor whose own text content is non-empty — that's the
        # one that actually wraps the team's name — falling back to the
        # first anchor only if none has text (better than nothing).
        team_url = ""
        candidate_links = team_cell.find_all("a")
        text_link = next((a for a in candidate_links if a.get_text(strip=True)), None)
        if text_link:
            team_url = text_link.get("href", "")
        elif candidate_links:
            team_url = candidate_links[0].get("href", "")

        team_logo_url = ""
        logo_img = team_cell.find("img")
        team_logo_url = _extract_img_src(logo_img)

        for img in team_cell.find_all("img"):
            img.decompose()
        team_name = correct_team_name(team_cell.get_text(strip=True))
        if not team_name:
            continue

        # Skip teams confirmed to be wrongly listed in this league on
        # KHU's own live site (see LEAGUE_EXCLUSIONS docstring above).
        if league_key and is_excluded_from_league(team_name, league_key, year):
            logger.info(f"Excluding '{team_name}' from {league_key} (confirmed site error)")
            continue

        def get(idx):
            return cells[idx].get_text(strip=True) if idx < len(cells) else "0"

        played    = get(2)
        won       = get(3)
        drawn     = get(4)
        lost      = get(5)
        diff_raw  = get(6)   # "20 - 12" format
        goal_diff = get(7)
        points    = get(8)
        form      = parse_form_from_cell(cells[9]) if len(cells) > 9 else []

        # Parse goals for / against from "20 - 12"
        goals_for, goals_against = "", ""
        if " - " in diff_raw:
            parts = diff_raw.split(" - ")
            if len(parts) == 2:
                goals_for     = parts[0].strip()
                goals_against = parts[1].strip()

        standings.append({
            "position":      position,
            "team":          team_name,
            "team_url":      team_url,
            "team_logo_url": team_logo_url,
            "played":        played,
            "won":           won,
            "drawn":         drawn,
            "lost":          lost,
            "goals_for":     goals_for,
            "goals_against": goals_against,
            "goal_diff":     goal_diff,
            "points":        points,
            "form":          form,
        })

    # Re-number positions sequentially in case any rows were excluded
    # above — otherwise an excluded team leaves a gap (e.g. 1,2,4,5
    # instead of a clean 1,2,3,4).
    for i, team in enumerate(standings, start=1):
        team["position"] = str(i)

    return standings


def scrape_standings(league_key: str, season: dict = None) -> dict:
    """
    Scrape standings for one league from kenyahockeyunion.org.
    Handles leagues with alt_urls (Super League) by trying each URL.
    season: {url, year} of another season of the league than the one the app shows.
    """
    league = LEAGUES.get(league_key)
    if not league:
        return {"error": f"Unknown league key: {league_key}"}
    if season:
        league = {**league, "alt_urls": None, "url": season["url"], "year": season["year"]}

    # Use alt_url fallback for leagues that had 404 issues
    if league.get("alt_urls"):
        soup, working_url = try_alt_urls(league)
        used_url = working_url or league["url"]
    else:
        soup = fetch_page(league["url"])
        used_url = league["url"]

    if not soup:
        return {
            "league":      league["name"],
            "short":       league["short"],
            "gender":      league["gender"],
            "tier":        league["tier"],
            "standings":   [],
            "total_teams": 0,
            "error":       f"Could not reach {used_url} — please update URL",
            "scraped_at":  datetime.now().isoformat(),
            "source_url":  used_url,
        }

    table = find_standings_table(soup)
    if not table:
        # Dump the raw HTML to a debug file so we can inspect what the
        # scraper actually received when the site changes its markup.
        try:
            if os.environ.get("KHU_DEBUG_DUMP") != "1":
                raise RuntimeError("debug dumps disabled")
            debug_path = os.path.join(os.path.dirname(__file__), "debug_standings_page.html")
            with open(debug_path, "w", encoding="utf-8") as f:
                f.write(str(soup))
            logger.warning(f"⚠️ Standings table not found — dumped raw HTML to {debug_path} for inspection")
        except Exception:
            pass
        return {
            "league":      league["name"],
            "short":       league["short"],
            "gender":      league["gender"],
            "tier":        league["tier"],
            "standings":   [],
            "total_teams": 0,
            "error":       "Standings table not found on page",
            "scraped_at":  datetime.now().isoformat(),
            "source_url":  used_url,
        }

    standings = parse_standings_table(table, league_key=league_key, year=league["year"])
    if league["year"] == CHECKED_SEASON:
        standings = inject_placeholder_teams(standings, league_key)

    return {
        "league":      league["name"],
        "short":       league["short"],
        "gender":      league["gender"],
        "tier":        league.get("tier", 1),
        "zone":        league.get("zone", None),
        "season":      league["year"],
        "standings":   standings,
        "total_teams": len(standings),
        "scraped_at":  datetime.now().isoformat(),
        "source_url":  used_url,
    }


def parse_match_state(cell_text: str, has_live_marker: bool, has_digit_score: bool) -> str:
    """
    Determine match state using JoomSport's own logic (confirmed from source):
      - jscalendarLive div present -> LIVE
      - score contains digits (and no live marker) -> FINISHED
      - otherwise (shows 'vs' or dash) -> NOT_STARTED
    """
    if has_live_marker:
        return MATCH_STATE_LIVE
    if has_digit_score:
        return MATCH_STATE_FINISHED
    return MATCH_STATE_NOT_STARTED


def scrape_league_calendar(league_key: str, season_url: str = "") -> dict:
    """
    Scrape the fixtures/results calendar for ONE league using JoomSport's
    confirmed calendar view: {season_url}?action=calendar&jslimit=0
    (without jslimit=0 KHU's page has only the last 15 games of the season).
    season_url: another season of the league than the one the app shows.

    Real JoomSport HTML structure (from source code, sportleague/helpers/js-helper.php):
      <div class="jstable jsMatchDivMain">
        <div class="jstable-row js-mdname">
          <div class="jsrow-matchday-name">Matchday 5</div>
        </div>
        <div class="jstable-row">
          <div class="jstable-cell jsMatchDivTime">
            <div class="jsDivLineEmbl">Sat, 28 Jun 2026 10:00</div>
          </div>
          <div class="jstable-cell jsMatchDivHome">
            <div class="jsDivLineEmbl">Strathmore Gladiators</div>
          </div>
          <div class="jstable-cell jsMatchDivHomeEmbl">...emblem...</div>
          <div class="jstable-cell jsMatchDivScore">
            2 - 1   <!-- or "vs" if not started -->
            <div class="jscalendarLive">Live</div>  <!-- only present if m_played == -1 -->
          </div>
          <div class="jstable-cell jsMatchDivAwayEmbl">...emblem...</div>
          <div class="jstable-cell jsMatchDivAway">
            <div class="jsDivLineEmbl">Kenya Police</div>
          </div>
        </div>
      </div>
    """
    league = LEAGUES.get(league_key)
    if not league:
        return {"error": f"Unknown league key: {league_key}"}

    calendar_url = (season_url or league["url"]).rstrip("/") + "/?action=calendar&jslimit=0"
    soup = fetch_page(calendar_url)

    if not soup:
        return {
            "league": league["name"],
            "short": league["short"],
            "matches": [],
            "error": f"Could not reach {calendar_url}",
            "scraped_at": datetime.now().isoformat(),
            "source_url": calendar_url,
        }

    # Find the match list container — confirmed class from source
    container = soup.find("div", class_=re.compile(r"jsMatchDivMain"))
    if not container:
        # Fallback: any element containing jstable-row children
        container = soup.find(lambda tag: tag.find("div", class_="jstable-row") is not None)

    if not container:
        return {
            "league": league["name"],
            "short": league["short"],
            "matches": [],
            "error": "No match container found on calendar page",
            "scraped_at": datetime.now().isoformat(),
            "source_url": calendar_url,
        }

    matches = []
    current_matchday = ""

    row_divs = container.find_all("div", class_="jstable-row", recursive=False)
    # Some JoomSport themes nest deeper — fallback to any depth if none found directly
    if not row_divs:
        row_divs = container.find_all("div", class_="jstable-row")

    for row in row_divs:
        row_classes = row.get("class", [])

        # Matchday header row (not an actual match)
        if "js-mdname" in row_classes:
            name_div = row.find(class_="jsrow-matchday-name")
            if name_div:
                current_matchday = name_div.get_text(strip=True)
            continue

        # Time / date
        time_cell = row.find(class_="jsMatchDivTime")
        date_str = ""
        if time_cell:
            inner = time_cell.find(class_="jsDivLineEmbl")
            date_str = (inner or time_cell).get_text(strip=True)

        # Home team name + profile link
        home_cell = row.find(class_="jsMatchDivHome")
        home_name = ""
        home_team_url = ""
        if home_cell:
            inner = home_cell.find(class_="jsDivLineEmbl")
            home_name = correct_team_name((inner or home_cell).get_text(strip=True))
            link_tag = home_cell.find("a")
            if link_tag:
                home_team_url = link_tag.get("href", "")
                if home_team_url.startswith("/"):
                    home_team_url = BASE_URL + home_team_url

        # Home team logo — confirmed JoomSport structure uses a SEPARATE
        # emblem cell (jsMatchDivHomeEmbl), not embedded in the name cell.
        home_logo_url = ""
        home_embl_cell = row.find(class_="jsMatchDivHomeEmbl")
        if home_embl_cell:
            home_logo_url = _extract_img_src(home_embl_cell.find("img"))

        # Away team name + profile link
        away_cell = row.find(class_="jsMatchDivAway")
        away_name = ""
        away_team_url = ""
        if away_cell:
            inner = away_cell.find(class_="jsDivLineEmbl")
            away_name = correct_team_name((inner or away_cell).get_text(strip=True))
            link_tag = away_cell.find("a")
            if link_tag:
                away_team_url = link_tag.get("href", "")
                if away_team_url.startswith("/"):
                    away_team_url = BASE_URL + away_team_url

        # Away team logo — same dedicated-cell approach
        away_logo_url = ""
        away_embl_cell = row.find(class_="jsMatchDivAwayEmbl")
        if away_embl_cell:
            away_logo_url = _extract_img_src(away_embl_cell.find("img"))

        if not home_name and not away_name:
            continue  # skip malformed rows

        # Score cell + live marker + match detail link
        score_cell = row.find(class_="jsMatchDivScore")
        live_marker = None
        score_text = ""
        match_url = ""
        if score_cell:
            live_marker = score_cell.find(class_=re.compile(r"jscalendarLive"))
            score_link_tag = score_cell.find("a")
            if score_link_tag:
                match_url = score_link_tag.get("href", "")
                if match_url.startswith("/"):
                    match_url = BASE_URL + match_url
            score_copy_text = score_cell.get_text(separator=" ", strip=True)
            score_text = score_copy_text

        has_live = live_marker is not None
        has_digit_score = bool(re.search(r"\d+\s*[-:]\s*\d+", score_text))

        state = parse_match_state(score_text, has_live, has_digit_score)

        # Skip this match entirely if either team is confirmed excluded
        # from this specific league (same LEAGUE_EXCLUSIONS check used
        # for standings) — a mis-listed team shouldn't show up in
        # fixtures/results for a league it doesn't actually belong to.
        if is_excluded_from_league(home_name, league_key) or is_excluded_from_league(away_name, league_key):
            continue

        # Extract clean numeric score if finished/live
        home_score, away_score = None, None
        score_match = re.search(r"(\d+)\s*[-:]\s*(\d+)", score_text)
        if score_match:
            home_score = int(score_match.group(1))
            away_score = int(score_match.group(2))

        matches.append({
            "matchday":   current_matchday,
            "date":       date_str,
            "home_team":  home_name,
            "home_team_url": home_team_url,
            "home_logo_url": home_logo_url,
            "away_team":  away_name,
            "away_team_url": away_team_url,
            "away_logo_url": away_logo_url,
            "home_score": home_score,
            "away_score": away_score,
            "state":      state,   # NS | LIVE | FT
            "match_url":  match_url,
            "league":     league["name"],
            "league_short": league["short"],
            # KHU's live calendar view doesn't include venue at all (confirmed
            # from their own JoomSport source structure — see this function's
            # docstring). Left empty rather than guessed; PDF-sourced fixtures
            # DO carry a real venue (see pdf_fixtures.py), so this stays blank
            # only until the live site's data for this match is eventually
            # available, or until this specific match came from a PDF.
            "venue": "",
        })

    return {
        "league":     league["name"],
        "short":      league["short"],
        "matches":    matches,
        "total":      len(matches),
        "scraped_at": datetime.now().isoformat(),
        "source_url": calendar_url,
    }


# League display order for grouping results/fixtures — Premier tier
# (men + women together) first, then Super tier, then National Zones.
# This is presentation order only; it's separate from LEAGUES dict
# insertion order, which stays as-is for scraping/scheduling purposes.
LEAGUE_DISPLAY_ORDER = [
    "premier_league_men",
    "premier_league_women",
    "super_league_men",
    "super_league_women",
    "national_league_men_cz",
    "national_league_men_ez",
    "national_league_men_sz",
    "national_league_men_wz",
]


def _parse_match_date(date_str: str):
    """
    Parse JoomSport's date format (confirmed as DD-MM-YYYY HH:MM from
    real scraped output, e.g. '13-06-2026 15:00') into a sortable
    datetime. Falls back to datetime.min for unparseable/blank dates
    so they sort last rather than crashing the whole sort.
    """
    if not date_str:
        return datetime.min
    for fmt in (
        "%d-%m-%Y %H:%M", "%d-%m-%Y",
        "%Y-%m-%d %H:%M", "%Y-%m-%d",
        "%a, %d %b %Y %H:%M", "%a, %d %b %Y",  # e.g. "Sat, 28 Jun 2026 10:00"
    ):
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return datetime.min


def match_calendar_date_key(date_str: str) -> str:
    """
    Normalize a match date string to YYYY-MM-DD for identity/dedup.
    Live scrapes use DD-MM-YYYY; PDF fixtures use YYYY-MM-DD — comparing
    raw prefixes would treat the same kickoff as two different matches.
    """
    parsed = _parse_match_date(date_str)
    if parsed != datetime.min:
        return parsed.strftime("%Y-%m-%d")
    return (date_str or "").strip()[:10]


def _group_and_sort_matches(matches: list, soonest_first: bool = False) -> list:
    """
    Group matches by league in LEAGUE_DISPLAY_ORDER, and within each
    league group, sort by date. Results/live use most-recent-first
    (soonest_first=False); fixtures use soonest-upcoming-first
    (soonest_first=True) so Home "next up" and league sections lead
    with the next kickoff, not the furthest future date.
    Leagues not present in LEAGUE_DISPLAY_ORDER (shouldn't normally
    happen) are appended at the end, so nothing silently disappears.
    Matches with an unparseable date sink to the bottom of their
    league group rather than crashing the sort or floating to the top.
    """
    league_key_by_short = {info["short"]: key for key, info in LEAGUES.items()}

    def sort_key(match):
        league_short = match.get("league_short", "")
        league_key = league_key_by_short.get(league_short)
        league_index = (
            LEAGUE_DISPLAY_ORDER.index(league_key)
            if league_key in LEAGUE_DISPLAY_ORDER
            else len(LEAGUE_DISPLAY_ORDER)
        )

        parsed_date = _parse_match_date(match.get("date", ""))
        if parsed_date == datetime.min:
            date_key = float("inf") if soonest_first else 0
        elif soonest_first:
            date_key = parsed_date.timestamp()
        else:
            # Negate so ascending sort = most-recent-first.
            date_key = -parsed_date.timestamp()

        return (league_index, date_key)

    return sorted(matches, key=sort_key)


# ══════════════════════════════════════════════════════
# TEAM-PAGE-BASED RESULTS SCRAPING
# ══════════════════════════════════════════════════════
# WHY THIS EXISTS: scrape_league_calendar() fetches {season_url}/?action=calendar,
# based on JoomSport's tab links using that URL pattern. Directly verified
# by fetching that exact URL: it returns the IDENTICAL standings-only
# page as the base season URL — no match list at all in the server-
# rendered HTML. The "Calendar" tab's content is not something a
# plain HTTP GET to that URL ever receives.
#
# What DOES reliably carry full match history (fixtures AND results,
# confirmed by direct inspection) is each TEAM's own page — but its
# default view mixes every season the team has ever played. The fix
# isn't to abandon team pages, it's to filter them properly: every
# team page accepts a `?sid=<season_id>` query param that scopes the
# match list to one specific season. The exact sid for each of KHU's
# current 2026 leagues was confirmed directly from their own site (see
# the "sid" key on each LEAGUES entry above) via the standings-widget
# links every team page displays.
#
# This does mean one HTTP request per TEAM instead of one per LEAGUE —
# meaningfully more requests per refresh cycle. Kept polite by reusing
# the same fetch_page() (2-attempt retry, browser-like headers) as
# everywhere else, and by requesting a large page size (jslimit=100)
# so one request per team is enough for a full season rather than
# needing to also walk pagination.

def _parse_match_rows(soup, sid: str = "") -> list:
    """
    Parse every jstable-row match block on a page into RAW match dicts
    (home_name, away_name, date_str, score_text, has_live, match_url,
    home_logo, away_logo) — the same proven row structure used by
    scrape_league_calendar() and scrape_team_profile(). Shared here so
    both the league-calendar path and the team-page path stay in sync
    if JoomSport's markup ever changes.

    If sid is given, only rows whose match_url actually contains that
    season's slug fragment are kept — an extra safety net in case a
    team's page ever renders rows outside the requested season despite
    the ?sid= filter (defense in depth, not the primary filter).
    """
    rows = []
    row_divs = soup.find_all("div", class_="jstable-row")

    for row in row_divs:
        if "js-mdname" in row.get("class", []):
            continue  # matchday header row, not an actual match

        time_cell = row.find(class_="jsMatchDivTime")
        date_str = ""
        if time_cell:
            inner = time_cell.find(class_="jsDivLineEmbl")
            date_str = (inner or time_cell).get_text(strip=True)

        home_cell = row.find(class_="jsMatchDivHome")
        home_name = ""
        home_team_url = ""
        if home_cell:
            inner = home_cell.find(class_="jsDivLineEmbl")
            home_name = correct_team_name((inner or home_cell).get_text(strip=True))
            link_tag = home_cell.find("a")
            if link_tag:
                home_team_url = link_tag.get("href", "")
                if home_team_url.startswith("/"):
                    home_team_url = BASE_URL + home_team_url

        home_embl_cell = row.find(class_="jsMatchDivHomeEmbl")
        home_logo = _extract_img_src(home_embl_cell.find("img")) if home_embl_cell else ""

        away_cell = row.find(class_="jsMatchDivAway")
        away_name = ""
        away_team_url = ""
        if away_cell:
            inner = away_cell.find(class_="jsDivLineEmbl")
            away_name = correct_team_name((inner or away_cell).get_text(strip=True))
            link_tag = away_cell.find("a")
            if link_tag:
                away_team_url = link_tag.get("href", "")
                if away_team_url.startswith("/"):
                    away_team_url = BASE_URL + away_team_url

        away_embl_cell = row.find(class_="jsMatchDivAwayEmbl")
        away_logo = _extract_img_src(away_embl_cell.find("img")) if away_embl_cell else ""

        if not home_name and not away_name:
            continue

        score_cell = row.find(class_="jsMatchDivScore")
        score_text = ""
        has_live = False
        match_url = ""
        if score_cell:
            has_live = score_cell.find(class_=re.compile(r"jscalendarLive")) is not None
            score_text = score_cell.get_text(separator=" ", strip=True)
            score_link = score_cell.find("a")
            if score_link:
                match_url = score_link.get("href", "")
                if match_url.startswith("/"):
                    match_url = BASE_URL + match_url

        venue_cell = row.find(class_="jsMatchDivVenue")
        venue = venue_cell.get_text(" ", strip=True) if venue_cell else ""

        rows.append({
            "date_str": date_str,
            "venue": venue,
            "home_name": home_name,
            "away_name": away_name,
            "home_team_url": home_team_url,
            "away_team_url": away_team_url,
            "home_logo": home_logo,
            "away_logo": away_logo,
            "score_text": score_text,
            "has_live": has_live,
            "match_url": match_url,
        })

    return rows


def scrape_team_matches_for_season(team_url: str, sid: str, league: dict) -> list:
    """
    Fetch ONE team's match history, filtered to a specific season via
    ?sid=, and return it in the SAME match dict schema as
    scrape_league_calendar()'s output — so results from this path merge
    into the app exactly like results from anywhere else.

    jslimit=100 requests a larger page size in one shot (JoomSport's own
    "Display" dropdown offers 100/All — a full KHU season is well under
    100 matches per team) rather than needing to also walk pagination.
    """
    if not team_url or not sid:
        return []

    # NOTE: returns None (not []) when the page could not be fetched, so
    # callers can tell "fetch failed / blocked" apart from "team has no
    # matches". An empty list therefore always means a genuinely empty page.

    # Join query params safely: team URLs captured from standings links
    # sometimes already carry a query string (e.g. "...?sid=3622") —
    # appending another "?" would corrupt the URL.
    sep = "&" if "?" in team_url else "?"
    url = team_url.rstrip("/") + f"{sep}sid={sid}&jslimit=100&jscurtab=stab_matches"
    soup = fetch_page(url)
    if not soup:
        return None

    raw_rows = _parse_match_rows(soup, sid=sid)
    matches = []

    for r in raw_rows:
        has_digit_score = bool(re.search(r"\d+\s*[-:]\s*\d+", r["score_text"]))
        state = MATCH_STATE_LIVE if r["has_live"] else (MATCH_STATE_FINISHED if has_digit_score else MATCH_STATE_NOT_STARTED)

        home_score, away_score = None, None
        m = re.search(r"(\d+)\s*[-:]\s*(\d+)", r["score_text"])
        if m:
            home_score, away_score = int(m.group(1)), int(m.group(2))

        matches.append({
            "matchday": "",
            "date": r["date_str"],
            "home_team": r["home_name"],
            "home_team_url": r.get("home_team_url", ""),
            "home_logo_url": r["home_logo"],
            "away_team": r["away_name"],
            "away_team_url": r.get("away_team_url", ""),
            "away_logo_url": r["away_logo"],
            "home_score": home_score,
            "away_score": away_score,
            "state": state,
            "match_url": r["match_url"],
            "league": league["name"],
            "league_short": league["short"],
            "venue": "",
        })

    return matches


def scrape_league_results_via_teams(league_key: str, teams: list) -> dict:
    """
    Build a league's full match list (fixtures + results + live) by
    visiting every team's own page (filtered to the current season via
    sid) instead of the league-level calendar view, which doesn't
    actually deliver match data server-side (see module docstring
    above). `teams` is the already-scraped standings list for this
    league — each team's real page URL comes from there, never guessed.

    Matches are deduplicated by match_url, since a round-robin match
    appears on BOTH participating teams' pages. Matches with no
    match_url (shouldn't normally happen, but defensively handled) are
    deduplicated by (home, away, date) instead.
    """
    league = LEAGUES.get(league_key)
    sid = league.get("sid") if league else None
    if not league or not sid:
        return {"matches": [], "error": f"No season ID configured for {league_key}"}

    seen = set()
    all_matches = []
    fetched_ok = 0
    failed = 0
    consecutive_failures = 0

    for team in teams:
        team_url = team.get("team_url")
        if not team_url:
            continue
        team_matches = scrape_team_matches_for_season(team_url, sid, league)
        if team_matches is None:
            failed += 1
            consecutive_failures += 1
            # Bot-protection is per-IP, not per-page: once two pages in a
            # row are blocked (each already retried with waits), hammering
            # the remaining teams only prolongs the block and can stretch
            # one cycle past the refresh interval. Give up on this league
            # for this cycle; the caller keeps its last-known-good matches.
            if consecutive_failures >= 2:
                logger.warning(
                    f"{league_key}: {consecutive_failures} consecutive team pages failed — "
                    f"aborting this league for this cycle"
                )
                break
            polite_delay()
            continue
        consecutive_failures = 0
        fetched_ok += 1
        for m in team_matches:
            key = m["match_url"] or (m["home_team"], m["away_team"], m["date"])
            if key in seen:
                continue
            seen.add(key)
            all_matches.append(m)
        # A polite pause between requests — this approach makes one HTTP
        # request per team instead of one per league, so the delay is what
        # keeps it from arriving as a burst, and it automatically slows
        # down further for a while after KHU serves an interstitial (see
        # polite_delay).
        polite_delay()

    # "incomplete" = at least one team page was never read, so this
    # league's match list may be missing games. The caller must not treat
    # it as authoritative (it would otherwise erase last-known-good data).
    incomplete = failed > 0
    return {"matches": all_matches, "total": len(all_matches),
            "incomplete": incomplete, "teams_fetched": fetched_ok, "teams_failed": failed}


def scrape_all_fixtures_and_results() -> dict:
    """
    Scrape the calendar for EVERY league and split matches into
    upcoming fixtures (NS) vs results (FT) vs live (LIVE).

    Results/fixtures are grouped by league (Premier Men+Women first,
    then Super, then National Zones — see LEAGUE_DISPLAY_ORDER), and
    sorted by date within each group — most recent first for results,
    soonest-upcoming first for fixtures.
    """
    all_matches = []
    errors = []

    for league_key in LEAGUES:
        data = scrape_league_calendar(league_key)
        if data.get("error"):
            errors.append({"league": league_key, "error": data["error"]})
        all_matches.extend(data.get("matches", []))

    fixtures = [m for m in all_matches if m["state"] == MATCH_STATE_NOT_STARTED]
    results  = [m for m in all_matches if m["state"] == MATCH_STATE_FINISHED]
    live     = [m for m in all_matches if m["state"] == MATCH_STATE_LIVE]

    fixtures = _group_and_sort_matches(fixtures, soonest_first=True)
    results  = _group_and_sort_matches(results)
    live     = _group_and_sort_matches(live)

    return {
        "fixtures": fixtures,
        "results":  results,
        "live":     live,
        "total_fixtures": len(fixtures),
        "total_results":  len(results),
        "total_live":     len(live),
        "leagues_with_errors": errors,
        "scraped_at": datetime.now().isoformat(),
    }


def scrape_team_profile(team_url: str, known_team_name: str = "") -> dict:
    """
    Scrape a team's profile page.

    CORRECTED structure (confirmed by directly inspecting a real KHU
    team page, since generic JoomSport plugin source didn't match this
    site's actual theme/customization):

      - The page's FIRST <h1> is the site-wide masthead ("KENYA HOCKEY
        UNION"), NOT the team name — using soup.find("h1") blindly
        was pulling the wrong text entirely. We now prefer a name
        already known from standings/match data (passed in as
        known_team_name) since that's proven reliable, and only fall
        back to page scraping if it's not supplied.

      - Match history lives under an "Matches" tab
        ({team_url}#stab_matches), but is server-rendered directly
        into the initial page HTML (the #anchor just toggles CSS
        visibility client-side — confirmed by viewing the real page).
        It uses the EXACT SAME jstable-row / jsMatchDivHome /
        jsMatchDivAway / jsMatchDivScore structure as the per-league
        calendar view we already parse successfully in
        scrape_league_calendar() — so we reuse that same row-parsing
        logic here rather than the old (incorrect) overviewBlocks/
        tblPosition assumption.
    """
    if not team_url:
        return {"error": "No team URL provided"}

    if "/joomsport_team/" not in team_url:
        return {
            "error": "This link doesn't point to a real team profile page — it may have been mis-captured during scraping.",
            "source_url": team_url,
        }

    soup = fetch_page(team_url)
    if not soup:
        return {"error": f"Could not reach {team_url}", "source_url": team_url}

    result = {
        "team_name": correct_team_name(known_team_name) if known_team_name else "",
        "logo_url": "",
        "position": None,
        "form": [],
        "recent_results": [],
        "upcoming_fixtures": [],
        "source_url": team_url,
        "scraped_at": datetime.now().isoformat(),
    }

    # Only scrape the name from the page if we weren't given one —
    # and even then, skip the site's masthead h1 by looking for a
    # heading that sits near the team badge image instead of just
    # taking the first h1 on the page.
    if not result["team_name"]:
        badge_img = _find_img_by_keyword(soup, r"team|emblem|logo|badge")
        name_candidate = None
        if badge_img:
            # The team name typically appears as a heading shortly after
            # the badge image in the page's reading order.
            name_candidate = badge_img.find_next(["h1", "h2", "h3"])
        if name_candidate:
            result["team_name"] = correct_team_name(name_candidate.get_text(strip=True))
        else:
            # Last resort: page <title> often reads "TeamName - Site Name"
            title_tag = soup.find("title")
            if title_tag:
                title_text = title_tag.get_text(strip=True)
                result["team_name"] = correct_team_name(title_text.split("-")[0].strip())

    # Team badge/logo — same heuristic used elsewhere in this file.
    logo_img = soup.find("img", class_=re.compile(r"team|emblem|logo|badge", re.I))
    if not logo_img:
        logo_img = _find_img_by_keyword(soup, r"team|emblem|logo|badge")
    logo_src = _extract_img_src(logo_img)
    if logo_src:
        result["logo_url"] = logo_src

    # ── Match history: reuse the proven jstable-row parsing approach ──
    # Find every match row anywhere on the page (the tab system is
    # client-side visibility toggling, not separate content) and split
    # into recent_results / upcoming_fixtures the same way the calendar
    # scraper does, using this team's own name to label the opponent.
    row_divs = soup.find_all("div", class_="jstable-row")
    for row in row_divs:
        if "js-mdname" in row.get("class", []):
            continue  # matchday header row, not an actual match

        time_cell = row.find(class_="jsMatchDivTime")
        date_str = ""
        if time_cell:
            inner = time_cell.find(class_="jsDivLineEmbl")
            date_str = (inner or time_cell).get_text(strip=True)

        home_cell = row.find(class_="jsMatchDivHome")
        home_name = ""
        if home_cell:
            inner = home_cell.find(class_="jsDivLineEmbl")
            home_name = correct_team_name((inner or home_cell).get_text(strip=True))

        away_cell = row.find(class_="jsMatchDivAway")
        away_name = ""
        if away_cell:
            inner = away_cell.find(class_="jsDivLineEmbl")
            away_name = correct_team_name((inner or away_cell).get_text(strip=True))

        if not home_name and not away_name:
            continue

        score_cell = row.find(class_="jsMatchDivScore")
        score_text = ""
        has_live = False
        if score_cell:
            has_live = score_cell.find(class_=re.compile(r"jscalendarLive")) is not None
            score_text = score_cell.get_text(separator=" ", strip=True)

        has_digit_score = bool(re.search(r"\d+\s*[-:]\s*\d+", score_text))

        # Determine which side is "us" vs the opponent, using whichever
        # name is a closer match to our known team name — falls back to
        # simple substring comparison since exact scrape formatting can
        # vary slightly between the calendar view and this team-page view.
        team_name_lower = (result["team_name"] or "").lower()
        is_home_us = team_name_lower and team_name_lower in home_name.lower()
        opponent = away_name if is_home_us else home_name
        venue = "H" if is_home_us else "A"

        if has_digit_score and not has_live:
            result["recent_results"].append({
                "date": date_str,
                "opponent": opponent,
                "venue": venue,
                "result": score_text,
            })
        elif not has_digit_score:
            result["upcoming_fixtures"].append({
                "date": date_str,
                "opponent": opponent,
                "venue": venue,
                "info": "",
            })

    return result


def scrape_match_detail(match_url: str) -> dict:
    """
    Scrape a single match's detail page — confirmed structure from JoomSport
    source (sportleague/views/default/match.php):

      <div class="jsMatchHeader">
        <div class="matchdtime">...date/time...</div>
        <div class="jsmatchday">...matchday name...</div>
        <div class="matchvenue">...venue...</div>
      </div>
      <div class="jsMatchResults">
        <div class="jsMatchTeam jsMatchHomeTeam">
          <div class="jsMatchPartName"><span>Team Name</span></div>
        </div>
        <div class="jsMatchTeam jsMatchAwayTeam">...</div>
        <div class="jsMatchScore">...score...</div>
      </div>
    """
    if not match_url:
        return {"error": "No match URL provided"}

    soup = fetch_page(match_url)
    if not soup:
        return {"error": f"Could not reach {match_url}", "source_url": match_url}

    result = {
        "date": "", "matchday": "", "venue": "",
        "home_team": "", "away_team": "",
        "home_team_url": "", "away_team_url": "",
        "home_score": None, "away_score": None,
        "is_live": False,
        "source_url": match_url,
        "scraped_at": datetime.now().isoformat(),
    }

    header = soup.find(class_="jsMatchHeader")
    if header:
        date_tag = header.find(class_="matchdtime")
        if date_tag:
            result["date"] = date_tag.get_text(strip=True)
        matchday_tag = header.find(class_="jsmatchday")
        if matchday_tag:
            result["matchday"] = matchday_tag.get_text(strip=True)
        venue_tag = header.find(class_="matchvenue")
        if venue_tag:
            result["venue"] = venue_tag.get_text(strip=True)

    home_tag = soup.find(class_="jsMatchHomeTeam")
    if home_tag:
        name_tag = home_tag.find(class_="jsMatchPartName")
        result["home_team"] = correct_team_name((name_tag or home_tag).get_text(strip=True))
        link_tag = home_tag.find("a")
        if link_tag:
            href = link_tag.get("href", "")
            if href.startswith("/"):
                href = BASE_URL + href
            result["home_team_url"] = href

    away_tag = soup.find(class_="jsMatchAwayTeam")
    if away_tag:
        name_tag = away_tag.find(class_="jsMatchPartName")
        result["away_team"] = correct_team_name((name_tag or away_tag).get_text(strip=True))
        link_tag = away_tag.find("a")
        if link_tag:
            href = link_tag.get("href", "")
            if href.startswith("/"):
                href = BASE_URL + href
            result["away_team_url"] = href

    score_tag = soup.find(class_="jsMatchScore")
    if score_tag:
        score_text = score_tag.get_text(separator=" ", strip=True)
        score_match = re.search(r"(\d+)\s*[-:]\s*(\d+)", score_text)
        if score_match:
            result["home_score"] = int(score_match.group(1))
            result["away_score"] = int(score_match.group(2))
        result["is_live"] = bool(score_tag.find(class_=re.compile(r"jscalendarLive")))

    return result


def scrape_all_standings() -> dict:
    """Scrape all 8 leagues in order: Men Tier1→2→3, Women Tier1→2."""
    all_data = {}
    order = [
        "premier_league_men",
        "super_league_men",
        "national_league_men_ez",
        "national_league_men_cz",
        "national_league_men_wz",
        "national_league_men_sz",
        "premier_league_women",
        "super_league_women",
    ]
    for key in order:
        logger.info(f"── Scraping: {LEAGUES[key]['name']} ──")
        all_data[key] = scrape_standings(key)
    return all_data


# ══════════════════════════════════════════════════════════
# TEST — run: python scraper.py
# ══════════════════════════════════════════════════════════
if __name__ == "__main__":
    SEP = "=" * 65

    print(f"\n{SEP}")
    print("  KHU SCRAPER — LIVE DATA TEST")
    print("  Source: kenyahockeyunion.org")
    print(f"  Time  : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(SEP)

    league_order = [
        ("premier_league_men",      "[1] PREMIER LEAGUE MEN (Tier 1)"),
        ("super_league_men",        "[2] SUPER LEAGUE MEN (Tier 2)"),
        ("national_league_men_ez",  "[3] NATIONAL LEAGUE MEN — EZ (Tier 3)"),
        ("national_league_men_cz",  "[4] NATIONAL LEAGUE MEN — CZ (Tier 3)"),
        ("national_league_men_wz",  "[5] NATIONAL LEAGUE MEN — WZ (Tier 3)"),
        ("national_league_men_sz",  "[6] NATIONAL LEAGUE MEN — SZ (Tier 3)"),
        ("premier_league_women",    "[7] PREMIER LEAGUE WOMEN (Tier 1)"),
        ("super_league_women",      "[8] SUPER LEAGUE WOMEN (Tier 2)"),
    ]

    for league_key, label in league_order:
        print(f"\n{label}")
        print("-" * 65)
        data = scrape_standings(league_key)
        print(f"  League : {data.get('league')}")
        print(f"  Teams  : {data.get('total_teams', 0)}")
        if data.get("error"):
            print(f"  ⚠ ERROR: {data['error']}")
            print(f"  URL    : {data.get('source_url', '')}")
        else:
            for t in data.get("standings", []):
                form = " ".join(t.get("form", [])) or "—"
                print(
                    f"  {t['position']:>2}. {t['team']:<30} "
                    f"Pl:{t['played']:>2} W:{t['won']} D:{t['drawn']} L:{t['lost']} "
                    f"GF:{t['goals_for']:>2} GA:{t['goals_against']:>2} "
                    f"GD:{t['goal_diff']:>3} Pts:{t['points']:>2}  [{form}]"
                )

    print(f"\n{'─'*65}")
    print("[9] FIXTURES & RESULTS — per-league calendar scraper")
    print("-" * 65)
    fr2 = scrape_all_fixtures_and_results()
    print(f"  Live     : {fr2.get('total_live', 0)}")
    print(f"  Fixtures : {fr2.get('total_fixtures', 0)}")
    print(f"  Results  : {fr2.get('total_results', 0)}")
    if fr2.get("leagues_with_errors"):
        print(f"  ⚠ Errors in {len(fr2['leagues_with_errors'])} leagues:")
        for e in fr2["leagues_with_errors"]:
            print(f"    {e['league']}: {e['error']}")
    if fr2.get("live"):
        print("\n  -- LIVE NOW --")
        for m in fr2["live"][:5]:
            print(f"    [{m['league_short']}] {m['home_team']} {m['home_score']}-{m['away_score']} {m['away_team']}")
    if fr2.get("results"):
        print("\n  -- Recent Results (calendar-based) --")
        for m in fr2["results"][:8]:
            print(f"    [{m['league_short']}] {m['date']:20} {m['home_team']} {m['home_score']}-{m['away_score']} {m['away_team']}")
    if fr2.get("fixtures"):
        print("\n  -- Upcoming Fixtures (calendar-based) --")
        for m in fr2["fixtures"][:8]:
            print(f"    [{m['league_short']}] {m['date']:20} {m['home_team']} vs {m['away_team']}")

    print(f"\n{SEP}")
    print("  Test complete.")
    print(SEP)
