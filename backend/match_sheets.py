"""
match_sheets.py: who scored and who was carded, read from KHU's match pages.

For some games KHU fills in a match sheet: every goal and every green, yellow or red card with the player, the side
and usually the minute. Nothing says beforehand which games have one, and a sheet can appear weeks after the game,
so the server looks at each finished game of this season when it is over and again later, less and less often
(`due`). An empty sheet means "KHU has not said", never "nobody scored".

The sheets of 2022 to 2026 as they stood on 27 December 2026 are in past_data/sheets.json. What the server reads
itself is kept in the database and wins over the file. Scorers an admin or agent entered always win over KHU's.
"""
import collections
import json
import logging
import os
import re
import threading
from datetime import datetime, timedelta

import past_data
from playerprofiles import tidy_name

logger = logging.getLogger("match_sheets")
FILE = os.path.join(past_data.FOLDER, "sheets.json")
KINDS = {"goal": "goal", "green card": "green", "yellow card": "yellow", "red card": "red"}

_lock = threading.Lock()
_sheets = None  # {match page: [[side, kind, minute, name, player page]]}, built on first use and kept up to date by save()
_checked = {}  # {match page: when the server last read it}, built with it


# ── reading KHU's page ───────────────────────────────────────────────────────
def page_of(url: str) -> str:
    """…/joomsport_match/<this>/ of a match address, or ''."""
    m = re.search(r"/joomsport_match/([^/?#]+)", url or "")
    return m.group(1).lower() if m else ""


def _minute(text: str):
    m = re.match(r"\s*(\d{1,3})", text or "")
    return int(m.group(1)) if m and int(m.group(1)) <= 130 else None


def _kind(cell) -> str:
    icon = cell.find("img")
    return KINDS.get(((icon.get("title") or icon.get("alt") or "") if icon else cell.get_text(" ", strip=True)).strip().lower(), "")


def _who(cell) -> list:
    """[name, KHU player page] of a player's cell."""
    link = cell.find("a", href=re.compile("/joomsport_player/"))
    page = re.search(r"/joomsport_player/([^/?#]+)", link["href"]).group(1).lower() if link else ""
    return [" ".join((link or cell).get_text(" ", strip=True).split())[:80], page[:120]]


def _timeline(soup) -> list:
    """One table for both teams, a row for each event: player, icon, minute, icon, player. The side the event does not
    belong to is in the page but hidden."""
    out = []
    for tr in soup.select("table.jsTblVerticalTimeLine tr"):
        cells = tr.find_all("td", recursive=False)
        shown = lambda i, name: 0 <= i < len(cells) and name in (cells[i].get("class") or []) and "jsHidden" not in (cells[i].get("class") or [])
        when = tr.find("td", class_="jstimeevent")
        for i in range(len(cells)):
            if shown(i, "jsMatchEvent") and (shown(i - 1, "jsMatchPlayer") or shown(i + 1, "jsMatchPlayer")):
                home = shown(i - 1, "jsMatchPlayer")
                out.append(["home" if home else "away", _kind(cells[i]), _minute(when.get_text(strip=True) if when else ""),
                            *_who(cells[i - 1 if home else i + 1])])
    return out


def _two_tables(soup) -> list:
    """The older form (2024): a table for each team, a row for each player and kind, with how many. Seldom a minute."""
    out = []
    for table in soup.select("table.jsTblMatchTab"):
        side = "home" if "firstTeam" in (table.get("class") or []) else "away"
        for tr in table.select("tr.jsMatchTRevents"):
            who = tr.find("td", class_="evPlayerName")
            if not who:
                continue
            rest = [td for td in tr.find_all("td", recursive=False) if td is not who]
            texts = [td.get_text(strip=True) for td in rest]
            times = next((int(t) for t in texts if re.fullmatch(r"\d{1,2}", t)), 1)
            minute = _minute(next((t for t in texts if "'" in t), "")) if times == 1 else None
            out += [[side, next(filter(None, map(_kind, rest)), ""), minute, *_who(who)]] * times
    return out


def parse(soup) -> list:
    """The goals and cards on a KHU match page: [[side 'home'|'away', kind, minute or None, name, player page]]."""
    return [e for e in _timeline(soup) or _two_tables(soup) if e[1] and e[3]]


# ── storage ──────────────────────────────────────────────────────────────────
def _ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS match_sheets (page TEXT PRIMARY KEY, data_json TEXT NOT NULL,
                    checked_at TEXT NOT NULL)""")
    conn.commit()


def saved(db) -> list:
    conn = db.get_connection()
    try:
        _ensure(conn)
        return [dict(r) for r in conn.execute("SELECT page, data_json, checked_at FROM match_sheets").fetchall()]
    finally:
        conn.close()


def save(db, page: str, events: list, when: datetime = None):
    """Keep what a page says now. A sheet that had goals or cards is never replaced by an empty one: KHU's page
    sometimes loads without its table."""
    global _sheets
    known, when = load(db).get(page) or [], when or datetime.now()
    events = events or known
    conn = db.get_connection()
    try:
        _ensure(conn)
        conn.execute("""INSERT INTO match_sheets (page, data_json, checked_at) VALUES (?,?,?)
                        ON CONFLICT(page) DO UPDATE SET data_json=excluded.data_json, checked_at=excluded.checked_at""",
                     (page, json.dumps(events, ensure_ascii=False), when.isoformat()))
        conn.commit()
    finally:
        conn.close()
    with _lock:
        _sheets, _checked[page] = {**_sheets, page: events}, when


def restore(db, items) -> int:
    """From a backup: sheets the database does not have yet."""
    have, n = {r["page"] for r in saved(db)}, 0
    for r in items if isinstance(items, list) else []:
        if r.get("page") and r["page"] not in have:
            save(db, str(r["page"])[:200], [e for e in json.loads(r["data_json"]) if isinstance(e, list) and len(e) == 5
                                            and e[0] in ("home", "away") and e[1] in KINDS.values()], datetime.fromisoformat(r["checked_at"]))
            n += 1
    return n


def load(db) -> dict:
    """{match page: its goals and cards}: the file, with the database on top."""
    global _sheets
    if _sheets is None:
        with _lock:
            if _sheets is None:
                with open(FILE, encoding="utf-8") as f:
                    sheets = {page: events for leagues in json.load(f).values() for games in leagues.values() for page, events in games.items()}
                rows = saved(db)
                sheets.update({r["page"]: json.loads(r["data_json"]) for r in rows})
                _checked.update({r["page"]: datetime.fromisoformat(r["checked_at"]) for r in rows})
                _sheets = sheets
    return _sheets


# ── use ──────────────────────────────────────────────────────────────────────
def events(db, game: dict) -> list:
    """What KHU's sheet says about a played game (rows like parse()). Where it names more goals for a side than that
    side scored, one of the two is wrong and we cannot tell which: that side's goals are left out."""
    found, score = load(db).get(page_of(game.get("match_url"))) or [], lambda side: int(game.get(f"{side}_score") or 0)
    named = collections.Counter(e[0] for e in found if e[1] == "goal")
    return [e for e in found if e[1] != "goal" or named[e[0]] <= score(e[0])]


def of(db, game: dict, players: dict) -> dict:
    """A game's sheet the way the app stores scorers and cards, with player_id where the player has a page in the app,
    or None when KHU has none. players: player_lists.by_page()."""
    found, out = events(db, game), {"scorers": [], "cards": []}
    for side, kind, minute, name, page in found:
        if page in players and not players[page]:
            continue  # taken off the app
        name, pid = players.get(page) or (tidy_name(name), "")
        who = {"team": side, "player_name": name, "minute": minute, **({"player_id": pid} if pid else {})}
        out["scorers" if kind == "goal" else "cards"].append(who if kind == "goal" else {**who, "card_type": kind})
    return out if found else None


def _again_after(age: timedelta, complete: bool) -> timedelta:
    """How long to leave a game alone after looking at its page: KHU fills in most sheets within days, some much later."""
    if complete:
        return timedelta(days=30)
    if age < timedelta(days=3):
        return timedelta(hours=6)
    if age < timedelta(days=21):
        return timedelta(days=1)
    return timedelta(days=7) if age < timedelta(days=120) else timedelta(days=45)


def due(db, games: list, now: datetime = None) -> list:
    """Which of these finished games to look at now, never-read ones first, then the newest.
    games: [{match_url, home_score, away_score, played: datetime}]."""
    now, sheets, out = now or datetime.now(), load(db), []
    for g in games:
        page = page_of(g.get("match_url"))
        if not page or g.get("home_score") is None or g.get("away_score") is None:
            continue
        goals = sum(e[1] == "goal" for e in sheets.get(page) or [])
        complete = bool(sheets.get(page)) and goals >= int(g["home_score"]) + int(g["away_score"])
        seen = _checked.get(page)
        if seen is None and page in sheets and complete:
            continue  # in the file, with every goal named
        if seen is None or now - seen >= _again_after(now - g["played"], complete):
            out.append((seen is not None, now - g["played"], g["match_url"]))
    return [url for _, _, url in sorted(out)]


def refresh(db, games: list, fetch, pause, limit: int = 30) -> dict:
    """Read the sheets that are due, at most `limit` pages. fetch(url) -> parsed page or None. {read, new, failed}."""
    done = {"read": 0, "new": 0, "failed": 0}
    for url in due(db, games)[:limit]:
        try:
            soup = fetch(url)
            if soup is None or not soup.find(class_="jsMatchHeader"):
                raise ValueError("not a match page")
            events, page = parse(soup), page_of(url)
            done["new"] += bool(events) and events != load(db).get(page)
            save(db, page, events)
            done["read"] += 1
        except Exception as e:  # noqa: BLE001 - one page must not stop the others
            logger.warning("Match sheet %s: %s", page_of(url)[:80], type(e).__name__)
            done["failed"] += 1
            if done["failed"] >= 5 and not done["read"]:
                break  # KHU's site is down
        pause()
    return done
