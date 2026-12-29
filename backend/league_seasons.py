"""
league_seasons.py: which of KHU's seasons each league shows, and going on to the next one by itself.

KHU makes a new page for every league each season ("Premier League Men PLM 2027"). WordPress lists the newest ones in
a feed, with the number (sid) that the team pages need. The server looks at that feed every few hours. A new season
takes over, league by league, when it has at least FEW games with dates and either
  * the old season has no games left and the first new one is at most SOON days away, or
  * a game of the new season has been played.
Until then the app goes on showing the season that is being played: the Super and National Leagues of 2026 went on
into 2027.

What happens then is in main._start_season: the final table goes to the past seasons, entries made by hand for the old
season are set aside, and the table, games, players and match sheets come from the new one. The admin page can start a
season that is waiting, or go back to the one before.
"""
import html
import json
import logging
import re
from datetime import date, datetime, timedelta

import past_seasons as ps
import scraper as sc

logger = logging.getLogger("league_seasons")
FEED = f"{sc.BASE_URL}/feed/?post_type=joomsport_season"
SOON = 45  # days before its first game that a new season may start in the app
FEW = 3  # a page with fewer dated games is still being made, or a test
KEYS = ("sid", "url", "year", "since", "before")  # what a season changes in scraper.LEAGUES
BASE = {key: {k: lg.get(k, "") for k in KEYS} for key, lg in sc.LEAGUES.items()}  # the seasons written in scraper.py


# ── KHU's list of seasons ────────────────────────────────────────────────────
def parse_feed(text: str) -> list:
    """The seasons in KHU's feed, newest first: [{sid, name, url, year, short}]. Only those of a league and a year we
    can tell from the name; a test league or a cup is left out."""
    out = []
    # Cut apart by hand and kept short: a search from every <item> to the end of a hostile feed took minutes
    for item in (text or "").split("<item>")[1:101]:
        item = item.split("</item>")[0][:4000]  # name, address and number are at the start; the text of the post follows
        def field(tag):
            m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", item, re.S)
            return html.unescape(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1), flags=re.S)).strip() if m else ""
        name, url, sid = " ".join(field("title").split()), field("link"), re.search(r"[?&]p=(\d{1,8})\b", field("guid"))
        short, year = ps.guess_league(name), ps.guess_year(name)
        if sid and short and year and sc.is_allowed_khu_url(url) and re.search(r"/joomsport_season/[^/?#]+/?$", url):
            out.append({"sid": int(sid.group(1)), "name": name[:120], "url": url, "year": str(year), "short": short})
    return out


def newer(feed: list, league: dict, skip=()) -> dict:
    """KHU's next season of a league: the newest page for the first year after the one it shows, or None."""
    later = [s for s in feed if s["short"] == league["short"] and int(s["year"]) > int(league["year"])
             and s["sid"] > int(league["sid"]) and s["sid"] not in skip]
    return min(later, key=lambda s: (s["year"], -s["sid"])) if later else None


# ── when it starts ───────────────────────────────────────────────────────────
def look(season: dict, matches: list, today: date) -> dict:
    """The season with what its page shows: how many games have a date, how many of them are played, and the first day."""
    days = [(sc.match_calendar_date_key(m.get("date", "")) or "", m.get("state")) for m in matches]
    days = [(d, state) for d, state in days if re.fullmatch(r"20\d\d-\d\d-\d\d", d)]
    return {**season, "games": len(days), "first": min(days)[0] if days else "",
            "played": sum(state != sc.MATCH_STATE_NOT_STARTED and d <= today.isoformat() for d, state in days)}


def waits_for(season: dict, left: int, today: date) -> str:
    """Why a season does not start yet, or '' when it can. left: games the league still has to play in the old one."""
    if season["games"] < FEW:
        return "KHU has hardly any games with dates in it yet"
    if season["played"]:
        return ""
    if left:
        return f"{left} {'game' if left == 1 else 'games'} left in the season before"
    if date.fromisoformat(season["first"]) - today > timedelta(days=SOON):
        return f"its first game is on {season['first']}, more than {SOON} days away"
    return ""


# ── storage ──────────────────────────────────────────────────────────────────
def _ensure(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS league_seasons (league_key TEXT PRIMARY KEY, data_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.commit()


def load(db) -> dict:
    """{league key: {now: the season it shows if it is not the one in scraper.py, old: the one before, found: a newer one
    that waits, skip: [sids the admin went back from]}}."""
    conn = db.get_connection()
    try:
        _ensure(conn)
        rows = {r["league_key"]: json.loads(r["data_json"]) for r in conn.execute("SELECT league_key, data_json FROM league_seasons").fetchall()}
    finally:
        conn.close()
    return {key: {"now": None, "old": None, "found": None, "skip": [], **rows.get(key, {})} for key in sc.LEAGUES}


def save(db, key: str, state: dict):
    conn = db.get_connection()
    try:
        _ensure(conn)
        conn.execute("""INSERT INTO league_seasons (league_key, data_json, updated_at) VALUES (?,?,?)
                        ON CONFLICT(league_key) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at""",
                     (key, json.dumps(state, ensure_ascii=False), datetime.now().isoformat()))
        conn.commit()
    finally:
        conn.close()


# ── what the app shows ───────────────────────────────────────────────────────
def of(league: dict) -> dict:
    """The season a league of scraper.LEAGUES shows now."""
    return {k: league.get(k, "") for k in KEYS}


def show(key: str, season: dict, *copies):
    """Make a league show a season. copies: other dicts of the same league to change with it."""
    for league in (sc.LEAGUES[key], *copies):
        league.update({k: season.get(k, "") for k in KEYS}, sid=str(season["sid"]))


def restore(db, by_short: dict):
    """After a restart: the seasons the leagues had gone on to. A newer season written into scraper.py wins."""
    for key, state in load(db).items():
        league = sc.LEAGUES[key]
        if state["now"] and int(state["now"]["sid"]) > int(league["sid"]):
            show(key, state["now"], by_short[league["short"]])
            logger.info("%s shows the %s season", league["short"], league["year"])


def read_feed() -> list:
    """KHU's 20 newest seasons (two pages of the feed), those of our leagues."""
    out = []
    for page in ("", "&paged=2"):
        resp = sc.safe_get(sc._scraper, FEED + page, headers=sc.HEADERS, timeout=25)
        if resp.status_code != 200 or "<rss" not in resp.text[:2000]:
            if page:
                break  # there is no second page
            raise ValueError(f"no feed (status {resp.status_code})")
        out += parse_feed(resp.text)
        sc.polite_delay()
    return out
