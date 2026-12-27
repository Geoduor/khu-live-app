"""
past_seasons.py: bring finished KHU seasons (2022 onwards) into the app's
permanent record. Final tables go to the Past seasons page, and every match
goes to the match archive (the "Past results" list).

How KHU's site is read (JoomSport on WordPress):
  * every season is a WordPress post of type joomsport_season. Its number is
    the "sid" that team pages accept (…/joomsport_team/<team>/?sid=37);
  * /?post_type=joomsport_season&p=<sid> opens that season's own page, which
    shows the season's name and its final table, with a link to each team;
  * a team page filtered with ?sid= lists that team's matches in that season.
    The page's own season dropdown says which season it is really showing, so
    a team that did not play that season is never mistaken for one that did.
    Each match row links to both teams, so the whole league is found by
    following opponents even when a season page has no table (playoffs).

What is never touched:
  * the current season: its season numbers are refused outright;
  * a match already in the archive keeps its score, teams and date (an import
    only fills blank details such as venue);
  * a league table saved by the end-of-season snapshot or a season file.
    Only tables this importer saved itself are refreshed by importing again.

Requests go one at a time with a pause between them (PAST_IMPORT_DELAY_SECONDS,
default 1.5, on top of the scraper's own polite delay), and a season stops
early when KHU's bot protection blocks three pages in a row.
"""
import logging
import os
import re
import threading
import time
from collections import deque
from datetime import datetime
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

import scraper as sc

logger = logging.getLogger("past_seasons")

MAX_NUMBERS_PER_CHECK = 60
MAX_SEASONS_PER_IMPORT = 30
MAX_TEAMS_PER_SEASON = 40
MAX_MATCHES_PER_SEASON = 400
EXTRA_DELAY = float(os.environ.get("PAST_IMPORT_DELAY_SECONDS", "1.5"))

# Leagues a past season can be filed under. Current leagues come from the
# scraper; the extra kinds only existed in past seasons. Up to 2015 the women's
# top league was called the National League (KHU's pages of 2009 to 2011, the
# newspapers in 2014 and 2015); in 2017 the men's National League was played in
# two pools.
_EXTRA_LEAGUES = {
    "NLW": {"name": "National League Women", "gender": "women", "tier": 1, "zone": None},
    "NLM": {"name": "National League Men", "gender": "men", "tier": 3, "zone": None},
    "NLM-A": {"name": "National League Men — Pool A", "gender": "men", "tier": 3, "zone": None},
    "NLM-B": {"name": "National League Men — Pool B", "gender": "men", "tier": 3, "zone": None},
    "NLM-PO": {"name": "National League Men — Playoffs", "gender": "men", "tier": 3, "zone": None},
}
ORDER = ["PLM", "PLW", "NLW", "SLM", "SLW", "NLM", "NLM-PO", "NLM-A", "NLM-B", "NLM-EZ", "NLM-CZ", "NLM-WZ", "NLM-SZ"]


def league_meta() -> dict:
    out = {lg["short"]: {"name": lg["name"], "gender": lg["gender"], "tier": lg.get("tier", 1),
                         "zone": lg.get("zone")} for lg in sc.LEAGUES.values()}
    out.update(_EXTRA_LEAGUES)
    return out


def current_sids() -> set:
    return {int(lg["sid"]) for lg in sc.LEAGUES.values() if str(lg.get("sid", "")).isdigit()}


# Season numbers read off KHU's own team-page dropdowns (December 2026).
# "short" is where the season is filed; "khu_name" is exactly what KHU calls it.
KNOWN = [
    {"sid": 37, "khu_name": "2022 PLM", "short": "PLM", "year": 2022},
    {"sid": 38, "khu_name": "2022 PLW", "short": "PLW", "year": 2022},
    {"sid": 39, "khu_name": "2020 SLM", "short": "SLM", "year": 2022,
     "note": "KHU's name says 2020, but it was created with the 2022 seasons."},
    {"sid": 35, "khu_name": "2020 NLM_WZ", "short": "NLM-WZ", "year": 2022,
     "note": "KHU's name says 2020, but it was created with the 2022 seasons."},
    {"sid": 476, "khu_name": "PLM 2023", "short": "PLM", "year": 2023},
    {"sid": 546, "khu_name": "PLW 2023", "short": "PLW", "year": 2023},
    {"sid": 550, "khu_name": "SLW 2023", "short": "SLW", "year": 2023},
    {"sid": 556, "khu_name": "NLM_EZ 2023", "short": "NLM-EZ", "year": 2023},
    {"sid": 557, "khu_name": "NLM_WZ 2023", "short": "NLM-WZ", "year": 2023},
    {"sid": 1509, "khu_name": "2024-2025", "short": "PLM", "year": 2024},
    {"sid": 1510, "khu_name": "2024-2025", "short": "PLW", "year": 2024},
    {"sid": 1511, "khu_name": "2024-2025", "short": "SLM", "year": 2024},
    {"sid": 1512, "khu_name": "2024-2025", "short": "SLW", "year": 2024},
    {"sid": 1599, "khu_name": "2024-2025", "short": "", "year": 2024,
     "note": "A National League season; which zone is still to be confirmed."},
    {"sid": 1600, "khu_name": "2024-2025", "short": "", "year": 2024,
     "note": "A National League season; which zone is still to be confirmed."},
    {"sid": 2116, "khu_name": "NLM Playoffs", "short": "NLM-PO", "year": None,
     "note": "The year is taken from the match dates."},
    {"sid": 2258, "khu_name": "PLM 2025", "short": "PLM", "year": 2025},
    {"sid": 2261, "khu_name": "PLW 2025", "short": "PLW", "year": 2025},
    {"sid": 2265, "khu_name": "NLM WZ 2025", "short": "NLM-WZ", "year": 2025},
    {"sid": 2553, "khu_name": "NLM-CZ 2025", "short": "NLM-CZ", "year": 2025},
]

# Numbers worth checking for the seasons still missing (2022 SLW and zones,
# 2023 SLM and zones, 2024 zones, 2025 SLM/SLW/EZ): KHU created each year's
# seasons together, so they sit next to the known ones.
SUGGESTED_CHECK = "36, 40-45, 547-549, 551-555, 558-560, 1513-1515, 1597-1598, 1601-1603, 2259-2264, 2266-2270"


# ── small helpers ────────────────────────────────────────────────────────────
def parse_numbers(text: str, limit: int = MAX_NUMBERS_PER_CHECK) -> list:
    """'36, 40-45 2259' -> [36, 40, 41, …]. Raises ValueError with a readable message."""
    out = []
    for part in re.split(r"[,\s;]+", (text or "").strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,7})(?:-(\d{1,7}))?", part)
        if not m:
            raise ValueError(f"'{part[:20]}' is not a number or a range like 40-45.")
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if b < a:
            a, b = b, a
        if b - a >= limit:
            raise ValueError(f"Check at most {limit} numbers at a time.")
        for n in range(a, b + 1):
            if n not in out:
                out.append(n)
        if len(out) > limit:
            raise ValueError(f"Check at most {limit} numbers at a time.")
    if not out:
        raise ValueError("Type at least one season number.")
    return out


def _pause():
    sc.polite_delay()
    if EXTRA_DELAY > 0:
        time.sleep(EXTRA_DELAY)


def _fetch(url: str):
    """(status, soup): 'ok' | 'missing' (404/410) | 'blocked' | 'error'. KHU's host only."""
    waits = (0,) + tuple(sc.CHALLENGE_RETRY_WAITS)
    last = "error"
    for wait in waits:
        if wait:
            time.sleep(wait)
        try:
            resp = sc.safe_get(sc._scraper, url, headers=sc.HEADERS, timeout=25)
        except requests.RequestException as e:
            logger.warning("Past seasons: fetch failed for %s: %s", url[:120], type(e).__name__)
            last = "error"
            continue
        if resp.status_code in (404, 410):
            return "missing", None
        if resp.status_code in (403, 429, 503):
            sc._mark_challenge_seen()
            last = "blocked"
            continue
        if resp.status_code >= 400:
            return "error", None
        soup = BeautifulSoup(resp.text, "lxml")
        if sc._looks_like_bot_challenge(soup):
            sc._mark_challenge_seen()
            last = "blocked"
            continue
        return "ok", soup
    return last, None


def clean_team_url(url: str) -> str:
    """A KHU team page address without its query string; '' for anything else."""
    if not url:
        return ""
    if url.startswith("/"):
        url = sc.BASE_URL + url
    if not sc.is_allowed_khu_url(url):
        return ""
    u = urlparse(url)
    path = u.path if u.path.endswith("/") else u.path + "/"
    if "/joomsport_team/" not in path:
        return ""
    return f"https://{u.hostname}{path}"


def team_season_url(team_url: str, sid: int) -> str:
    return f"{team_url}?sid={int(sid)}&jslimit=100&jscurtab=stab_matches"


def season_page_urls(sid: int) -> list:
    return [f"{sc.BASE_URL}/?post_type=joomsport_season&p={int(sid)}", f"{sc.BASE_URL}/?p={int(sid)}"]


def _text(node) -> str:
    return " ".join(node.get_text(" ", strip=True).split()) if node else ""


def guess_league(text: str) -> str:
    """Best guess at where a season belongs, from its name or address."""
    t = " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()) + " "
    if "playoff" in t or " play off" in t:
        return "NLM-PO"
    women = any(w in t for w in (" women ", " ladies ", " plw ", " slw ", " nlw "))
    if " plw " in t or (women and " premier " in t):
        return "PLW"
    if " slw " in t or (women and " super " in t):
        return "SLW"
    if women:
        return ""
    if " plm " in t or " premier " in t:
        return "PLM"
    if " slm " in t or " super " in t:
        return "SLM"
    if " nlm " in t or " national " in t:
        for code, words in (("EZ", (" ez ", " east ", " eastern ")), ("CZ", (" cz ", " central ")),
                            ("WZ", (" wz ", " west ", " western ")), ("SZ", (" sz ", " south ", " southern "))):
            if any(w in t for w in words):
                return "NLM-" + code
        return "NLM"
    return ""


def guess_year(text: str):
    m = re.search(r"\b(20\d\d)\b", text or "")
    return int(m.group(1)) if m else None


# ── KHU pages ────────────────────────────────────────────────────────────────
_HEAD_MAP = {
    "team": ("team", "teams", "club", "name"),
    "played": ("pl", "p", "played", "mp", "gp", "games"),
    "won": ("w", "won", "win", "wins"),
    "drawn": ("d", "draw", "drawn", "draws", "t", "tie", "tied", "ties"),
    "lost": ("l", "lost", "loss", "losses"),
    "diff": ("diff", "goals", "score", "f-a", "gf-ga"),
    "goals_for": ("gf", "f", "for", "goals for"),
    "goals_against": ("ga", "a", "against", "goals against"),
    "goal_diff": ("gd", "+/-", "goal difference", "goal diff"),
    "points": ("pts", "points", "pt", "point"),
}


def _header_map(table) -> dict:
    heads = []
    row = table.find("thead")
    row = row.find("tr") if row else None
    if not row:
        row = next((tr for tr in table.find_all("tr") if tr.find("th")), None)
    if not row:
        return {}
    for th in row.find_all(["th", "td"]):
        span = th.find(attrs={"title": True})
        heads.append(((span.get("title") if span else "") or "", _text(th)))
    found = {}
    for i, (title, txt) in enumerate(heads):
        for key, names in _HEAD_MAP.items():
            if key not in found and (txt.lower() in names or title.lower() in names):
                found[key] = i
                break
    return found


def _int(s):
    s = (s or "").strip().replace("−", "-")
    return int(s) if re.fullmatch(r"-?\d+", s) else None


def parse_table(table) -> list:
    """Rows of one KHU standings table, by column name (old seasons may order
    columns differently). Falls back to the scraper's fixed-order reader."""
    cols = _header_map(table)
    if not all(k in cols for k in ("team", "played", "won", "lost")):
        rows = sc.parse_standings_table(table, league_key="")
        return [_tidy_row(r) for r in rows]
    out = []
    body = table.find("tbody") or table
    for tr in body.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) <= max(cols.values()):
            continue

        def cell(key):
            return _text(cells[cols[key]]) if key in cols else ""

        tcell = cells[cols["team"]]
        links = tcell.find_all("a")
        link = next((a for a in links if a.get_text(strip=True)), links[0] if links else None)
        logo = sc._extract_img_src(tcell.find("img")) if tcell.find("img") else ""
        name = sc.correct_team_name(_text(tcell))
        if not name:
            continue
        gf, ga = _int(cell("goals_for")), _int(cell("goals_against"))
        if (gf is None or ga is None) and "diff" in cols:
            m = re.search(r"(\d+)\s*[-:]\s*(\d+)", cell("diff"))
            if m:
                gf, ga = int(m.group(1)), int(m.group(2))
        gd = _int(cell("goal_diff"))
        if gd is None and gf is not None and ga is not None:
            gd = gf - ga
        pl, w, l = _int(cell("played")) or 0, _int(cell("won")) or 0, _int(cell("lost")) or 0
        d = _int(cell("drawn")) if "drawn" in cols else max(0, pl - w - l)
        pts = _int(cell("points")) if "points" in cols else None
        out.append({
            "team": name, "team_url": (link.get("href", "") if link else ""), "team_logo_url": logo,
            "played": pl, "won": w, "drawn": d or 0, "lost": l,
            "goals_for": gf, "goals_against": ga, "goal_diff": gd if gd is not None else 0,
            # KHU's older tables can hide the points column: 3 for a win, 1 for a draw
            "points": pts if pts is not None else 3 * w + (d or 0),
        })
    for i, r in enumerate(out, start=1):
        r["position"] = i
    return out


def _tidy_row(r: dict) -> dict:
    return {
        "position": _int(str(r.get("position", ""))) or 0, "team": r.get("team", ""), "team_url": r.get("team_url", ""),
        "team_logo_url": r.get("team_logo_url", ""),
        "played": _int(str(r.get("played", ""))) or 0, "won": _int(str(r.get("won", ""))) or 0,
        "drawn": _int(str(r.get("drawn", ""))) or 0, "lost": _int(str(r.get("lost", ""))) or 0,
        "goals_for": _int(str(r.get("goals_for", ""))), "goals_against": _int(str(r.get("goals_against", ""))),
        "goal_diff": _int(str(r.get("goal_diff", ""))) or 0, "points": _int(str(r.get("points", ""))) or 0,
    }


def _in_sidebar(node) -> bool:
    """True for tables inside a sidebar or widget: KHU's pages carry small
    "top 3" tables of OTHER leagues there, which are not this season's table."""
    for p in node.parents:
        if p.name == "aside":
            return True
        ident = " ".join(p.get("class") or []) + " " + (p.get("id") or "")
        if re.search(r"\b(widget|sidebar|secondary)", ident, re.I):
            return True
    return False


def _main_tables(soup) -> list:
    """Standings tables of the season itself: inside JoomSport's own container
    when there is one, never in a sidebar or widget."""
    box = soup.find(id="joomsport-container")
    found = (box or soup).find_all("table", class_="cansorttbl")
    return [t for t in found if not _in_sidebar(t)]


def read_season_page(soup) -> dict:
    """What a KHU season page says about itself: name, address, tables, teams."""
    canon = soup.find("link", rel="canonical")
    og = soup.find("meta", property="og:url")
    url = (canon.get("href") if canon else "") or (og.get("content") if og else "") or ""
    body_cls = (soup.body.get("class") or []) if soup.body else []
    is_season = "/joomsport_season/" in url or "single-joomsport_season" in body_cls
    post_id = next((int(c[7:]) for c in body_cls if re.fullmatch(r"postid-\d+", c)), None)
    name = ""
    for sel in ("h1.entry-title", "h1.page-title", "h1"):
        node = soup.select_one(sel)
        if node and _text(node):
            name = _text(node)
            break
    if not name and soup.title:
        name = re.split(r"\s+[|–—-]\s+", _text(soup.title))[0]
    tables = []
    for t in _main_tables(soup) or ([sc.find_standings_table(soup)] if is_season else []):
        if t is None or _in_sidebar(t):
            continue
        rows = parse_table(t)
        if rows:
            tables.append(rows)
    teams, seen = [], set()
    for rows in tables:
        for r in rows:
            u = clean_team_url(r.get("team_url", ""))
            if u and u not in seen:
                seen.add(u)
                teams.append({"team": r["team"], "team_url": u})
    return {"is_season": is_season, "post_id": post_id, "name": name[:120], "url": url[:300],
            "tables": tables, "teams": teams}


def selected_season(soup):
    """The sid a team page is showing, from its season dropdown; None when the
    page has no dropdown."""
    sel = soup.find("select", attrs={"name": "sid"})
    if not sel:
        return None
    opt = sel.find("option", selected=True)
    return (opt.get("value") or "").strip() if opt else ""


def season_name_on_team_page(soup, sid: int) -> str:
    sel = soup.find("select", attrs={"name": "sid"})
    opt = sel.find("option", attrs={"value": str(sid)}) if sel else None
    return _text(opt)[:120] if opt else ""


# ── turning rows into the app's match records ────────────────────────────────
def build_match(row: dict, short: str, league_name: str, year, sid: int) -> dict:
    text = row.get("score_text", "") or ""
    m = re.search(r"(\d+)\s*[-:]\s*(\d+)", text)
    hs, as_ = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    if hs is not None and (hs > 99 or as_ > 99):
        hs = as_ = None
    rest = re.sub(r"\s+", " ", text.replace(m.group(0), "", 1) if m else text).strip(" -:")
    out = {
        "matchday": "", "date": row.get("date_str", ""),
        "home_team": row.get("home_name", ""), "home_team_url": row.get("home_team_url", ""),
        "home_logo_url": row.get("home_logo", ""),
        "away_team": row.get("away_name", ""), "away_team_url": row.get("away_team_url", ""),
        "away_logo_url": row.get("away_logo", ""),
        "home_score": hs, "away_score": as_,
        "state": sc.MATCH_STATE_FINISHED if hs is not None else sc.MATCH_STATE_NOT_STARTED,
        "match_url": row.get("match_url", ""), "league": league_name, "league_short": short,
        "venue": (row.get("venue") or "")[:120], "season": str(year) if year else "", "khu_sid": int(sid), "source": "khu-import",
    }
    if rest and re.search(r"[A-Za-z0-9+]", rest) and rest.lower() not in ("vs", "v", "vs."):
        out["score_note"] = rest[:40]
    return out


def table_from_results(matches: list) -> list:
    """A final table computed from results (3 points a win, 1 a draw)."""
    tally, form = {}, {}
    played = sorted((m for m in matches if m.get("home_score") is not None),
                    key=lambda m: sc._parse_match_date(m.get("date", "")))
    for m in played:
        for me, them, a, b in ((m["home_team"], m["away_team"], m["home_score"], m["away_score"]),
                               (m["away_team"], m["home_team"], m["away_score"], m["home_score"])):
            t = tally.setdefault(me, {"team": me, "played": 0, "won": 0, "drawn": 0, "lost": 0,
                                      "goals_for": 0, "goals_against": 0, "points": 0})
            t["played"] += 1
            t["goals_for"] += a
            t["goals_against"] += b
            res = "W" if a > b else ("L" if a < b else "D")
            t[{"W": "won", "L": "lost", "D": "drawn"}[res]] += 1
            t["points"] += {"W": 3, "D": 1, "L": 0}[res]
            form.setdefault(me, []).append(res)
    rows = list(tally.values())
    for r in rows:
        r["goal_diff"] = r["goals_for"] - r["goals_against"]
        r["form"] = form.get(r["team"], [])[-5:]
    rows.sort(key=lambda r: (-r["points"], -r["goal_diff"], -r["goals_for"], r["team"].lower()))
    for i, r in enumerate(rows, start=1):
        r["position"] = i
    return rows


def match_key(m: dict) -> str:
    """Same identity rule as the rest of the app: LEAGUE|home|away|YYYY-MM-DD."""
    return "|".join([m.get("league_short", "").strip().upper(), m.get("home_team", "").strip().lower(),
                     m.get("away_team", "").strip().lower(), sc.match_calendar_date_key(m.get("date", ""))])


# ── the work ─────────────────────────────────────────────────────────────────
def check_one(sid: int) -> dict:
    """What season number `sid` is on KHU's site."""
    out = {"sid": int(sid), "status": "", "name": "", "url": "", "guess_short": "", "guess_year": None,
           "teams": 0, "team_names": [], "groups": 0}
    if int(sid) in current_sids():
        out.update(status="current", name="This season is the current one")
        return out
    seen = set()
    for url in season_page_urls(sid):
        status, soup = _fetch(url)
        _pause()
        if status != "ok":
            seen.add(status)
            if status == "blocked":
                break
            continue
        page = read_season_page(soup)
        if not page["is_season"] or page["post_id"] not in (None, int(sid)):
            seen.add("not-season")
            continue
        out.update(status="season", name=page["name"], url=page["url"], groups=len(page["tables"]),
                   teams=len(page["teams"]), team_names=[t["team"] for t in page["teams"]][:40])
        clue = f"{page['name']} {page['url']}"
        out["guess_short"] = guess_league(clue)
        out["guess_year"] = guess_year(page["name"]) or guess_year(page["url"])
        return out
    last = next((s for s in ("blocked", "not-season", "error") if s in seen), "missing")
    out["status"] = last
    return out


def import_one(spec: dict, seeds: list, details: bool, progress: dict, stop_event=None) -> dict:
    """Read one past season. spec = {sid, short, year}. seeds = team page
    addresses to try when the season page lists no teams. Returns
    {entry, matches, notes, name}. Saving is the caller's job."""
    sid, short = int(spec["sid"]), spec["short"]
    meta = league_meta()[short]
    year = spec.get("year")
    progress.update(state="reading", step="season page")
    notes = []

    page = {"name": "", "url": "", "tables": [], "teams": []}
    for url in season_page_urls(sid):
        status, soup = _fetch(url)
        _pause()
        if status == "ok":
            p = read_season_page(soup)
            if p["is_season"] and p["post_id"] in (None, sid):
                page = p
                break
        if status == "blocked":
            notes.append("KHU's site blocked the season page; teams were found from their own pages instead.")
            break

    trusted = deque(t["team_url"] for t in page["teams"])
    seed_q = deque(u for u in (clean_team_url(s) for s in seeds) if u)
    visited, rows_by_key = set(), {}
    team_names, found_any, khu_name = set(), bool(trusted), ""
    consecutive_blocked = 0
    progress.update(step="team pages", teams_read=0)
    while (trusted or (seed_q and not found_any)) and len(visited) < MAX_TEAMS_PER_SEASON:
        if stop_event is not None and stop_event.is_set():
            notes.append("Stopped early.")
            break
        from_seed = not trusted
        url = trusted.popleft() if trusted else seed_q.popleft()
        if url in visited:
            continue
        visited.add(url)
        status, soup = _fetch(team_season_url(url, sid))
        _pause()
        if status != "ok":
            consecutive_blocked = consecutive_blocked + 1 if status == "blocked" else 0
            if consecutive_blocked >= 3:
                notes.append("KHU's site blocked three pages in a row, so this season stopped early. Import it again later.")
                break
            continue
        consecutive_blocked = 0
        shown = selected_season(soup)
        if shown is not None and shown != str(sid):
            continue  # this team did not play that season
        if shown is None and from_seed:
            continue  # cannot tell which season an unknown team's page shows
        khu_name = khu_name or season_name_on_team_page(soup, sid)
        rows = sc._parse_match_rows(soup)
        progress["teams_read"] = progress.get("teams_read", 0) + 1
        if not rows:
            continue
        found_any = True
        for r in rows:
            k = r.get("match_url") or (r.get("home_name"), r.get("away_name"), r.get("date_str"))
            if k not in rows_by_key and len(rows_by_key) < MAX_MATCHES_PER_SEASON:
                rows_by_key[k] = r
            for side in ("home", "away"):
                if r.get(f"{side}_name"):
                    team_names.add(r[f"{side}_name"])
                u = clean_team_url(r.get(f"{side}_team_url", ""))
                if u and u not in visited and u not in trusted:
                    trusted.append(u)

    if year is None:
        years = sorted(d.year for d in (sc._parse_match_date(r.get("date_str", "")) for r in rows_by_key.values())
                       if d != datetime.min)
        year = years[0] if years else (guess_year(page["name"]) or None)
    matches, no_date = [], 0
    for r in rows_by_key.values():
        if sc._parse_match_date(r.get("date_str", "")) == datetime.min:
            no_date += 1
            continue
        matches.append(build_match(r, short, meta["name"], year, sid))
    if no_date:
        notes.append(f"{no_date} match(es) had no readable date and were left out.")

    if details and matches:
        progress.update(step="match details", details_done=0, details_total=sum(1 for m in matches if m["match_url"]))
        blocked = 0
        for m in matches:
            if stop_event is not None and stop_event.is_set():
                break
            if not m["match_url"] or not sc.is_allowed_khu_url(m["match_url"]):
                continue
            d = sc.scrape_match_detail(m["match_url"])
            _pause()
            progress["details_done"] = progress.get("details_done", 0) + 1
            if d.get("error"):
                blocked += 1
                if blocked >= 3:
                    notes.append("Match details stopped early (KHU's site did not answer); scores and dates are complete.")
                    break
                continue
            blocked = 0
            for f in ("venue", "matchday"):
                if d.get(f) and not m.get(f):
                    m[f] = d[f][:120]
            if m["home_score"] is None and d.get("home_score") is not None and d.get("away_score") is not None:
                m["home_score"], m["away_score"] = d["home_score"], d["away_score"]
                m["state"] = sc.MATCH_STATE_FINISHED

    computed = table_from_results(matches)
    tables = page["tables"]
    if matches and tables:
        # keep only tables whose teams actually played in this season's matches
        played_in = {sc.team_loose_key(n) for m in matches for n in (m["home_team"], m["away_team"])}
        tables = [rows for rows in tables
                  if sum(sc.team_loose_key(r["team"]) in played_in for r in rows) * 2 > len(rows)]
    logos = {}
    for m in matches:
        for side in ("home", "away"):
            if m.get(f"{side}_logo_url"):
                logos.setdefault(sc.team_loose_key(m[f"{side}_team"]), m[f"{side}_logo_url"])
    for rows in tables + [computed]:
        for r in rows:
            if not r.get("team_logo_url"):
                r["team_logo_url"] = logos.get(sc.team_loose_key(r["team"]), "")
    groups = [{"name": f"Group {i}", "standings": rows} for i, rows in enumerate(tables, start=1)]
    entry = {"league": meta["name"], "short": short, "gender": meta["gender"], "tier": meta["tier"],
             "zone": meta.get("zone"), "sid": sid, "khu_name": khu_name or page["name"] or spec.get("khu_name", ""),
             "imported": True, "imported_at": datetime.now().isoformat(timespec="seconds"),
             "matches": len(matches), "results": sum(1 for m in matches if m["home_score"] is not None)}
    if len(groups) == 1:
        entry.update(standings=groups[0]["standings"], table_from="khu")
    elif len(groups) > 1:
        entry.update(standings=[], groups=groups, table_from="khu")
    elif short == "NLM-PO":
        entry.update(standings=[], table_from="none")
    else:
        entry.update(standings=computed, table_from="results")
        if computed:
            notes.append("KHU's page showed no table, so the table was worked out from the results.")
    return {"entry": entry, "matches": matches, "notes": notes, "year": year,
            "team_names": sorted(team_names), "name": entry["khu_name"]}


# ── background job (one at a time) ───────────────────────────────────────────
JOB = {"running": False}
_lock = threading.Lock()
_stop = threading.Event()


def status() -> dict:
    with _lock:
        out = dict(JOB)
        if "seasons" in out:
            out["seasons"] = [dict(s) for s in out["seasons"]]
        if "checked" in out:
            out["checked"] = list(out["checked"])
        return out


def claim(kind: str) -> bool:
    with _lock:
        if JOB.get("running"):
            return False
        JOB.clear()
        JOB.update({"running": True, "kind": kind, "started": datetime.now().isoformat(timespec="seconds"),
                    "finished": "", "message": ""})
        _stop.clear()
        return True


def request_stop():
    _stop.set()


def run_check(numbers: list):
    try:
        JOB.update(total=len(numbers), done=0, checked=[])
        for n in numbers:
            if _stop.is_set():
                JOB["message"] = "Stopped."
                break
            try:
                JOB["checked"].append(check_one(n))
            except Exception as e:  # noqa: BLE001 - keep going with the next number
                logger.warning("Past seasons check %s failed: %s", n, type(e).__name__)
                JOB["checked"].append({"sid": n, "status": "error"})
            JOB["done"] += 1
        found = sum(1 for c in JOB["checked"] if c.get("status") == "season")
        JOB["message"] = JOB["message"] or f"Finished: {found} season(s) found."
    finally:
        JOB["running"] = False
        JOB["finished"] = datetime.now().isoformat(timespec="seconds")


def run_import(specs: list, details: bool, seeds_for, save, known_names):
    """seeds_for(gender) -> team page addresses; save(result) -> 'added'|'replaced'|'kept'
    plus match counts; known_names() -> loose keys of the teams in the current leagues."""
    JOB["seasons"] = [{"sid": s["sid"], "short": s["short"], "year": s.get("year"), "state": "waiting"} for s in specs]
    try:
        for i, spec in enumerate(specs):
            prog = JOB["seasons"][i]
            if _stop.is_set():
                prog["state"] = "skipped"
                continue
            try:
                res = import_one(spec, seeds_for(league_meta()[spec["short"]]["gender"]), details, prog, _stop)
                if not res["matches"] and not res["entry"].get("standings") and not res["entry"].get("groups"):
                    prog.update(state="failed", note=" ".join(res["notes"]) or "Nothing was found for this season number.")
                    continue
                if not res["year"]:
                    prog.update(state="failed", note="Could not tell which year this season was. Type the year and import it again.")
                    continue
                saved = save(res)
                current = known_names()
                prog.update(state="done", name=res["name"], year=res["year"], teams=len(res["team_names"]),
                            matches=len(res["matches"]), results=res["entry"]["results"],
                            table=res["entry"]["table_from"], saved=saved.get("season", ""),
                            added=saved.get("added", 0), completed=saved.get("completed", 0),
                            new_names=[n for n in res["team_names"] if sc.team_loose_key(n) not in current][:30],
                            note=" ".join(res["notes"]))
            except Exception as e:  # noqa: BLE001 - one bad season must not stop the rest
                logger.warning("Past season %s import failed: %s", spec.get("sid"), type(e).__name__)
                prog.update(state="failed", note="Something went wrong reading this season. Try it again later.")
            finally:
                prog.pop("step", None)
        done = sum(1 for s in JOB["seasons"] if s["state"] == "done")
        JOB["message"] = ("Stopped. " if _stop.is_set() else "Finished: ") + f"{done} of {len(specs)} season(s) saved."
    finally:
        JOB["running"] = False
        JOB["finished"] = datetime.now().isoformat(timespec="seconds")
