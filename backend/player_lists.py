"""
player_lists.py: who plays for which club, season by season, and who changed clubs.

The source is the "Players" list of each KHU season page (…/?action=playerlist): one row per player, with the
club and sometimes a shirt number. A player has a page of their own on KHU's site, so the same person can be
followed from one season to the next even when the club changes.

What these lists are not: complete. For some clubs KHU names only those who scored or were carded. So the app never
says that somebody left a club. It says when a player was last listed for it, and that a player listed for one club
before is listed for another now. Where that is unclear (two clubs in one season, or two pages with one name at
different clubs) it says nothing.

The lists of 2022 to 2026 are kept in past_data/players.json. This season's are read again once a day; what was read
is saved in the database and wins over the file, so a finished season keeps its last list.

A player the admin removes stays off the app (player_hidden) even though KHU goes on naming them.
"""
import json
import logging
import os
import re
import threading
from datetime import datetime

import past_data
from playerprofiles import player_id, tidy_name
from team_history import league_gender

logger = logging.getLogger("player_lists")
FILE = os.path.join(past_data.FOLDER, "players.json")
QUERY = "?action=playerlist&jslimit=0"
KEEP_SHARE = 0.6  # a new list much shorter than the last one is a page that did not load, not a club that lost its players

_lock = threading.Lock()
_people = None  # built on first use, and again after a list has changed


# ── reading KHU's page ───────────────────────────────────────────────────────
def _slug(tr, kind: str) -> tuple:
    """(page name, text) of the link to a player or team in one table row."""
    links = [a for a in tr.find_all("a", href=True) if f"/{kind}/" in a["href"]]
    if not links:
        return "", ""
    m = re.search(rf"/{kind}/([^/?#]+)", links[0]["href"])
    return (m.group(1).lower() if m else ""), next((t for t in (" ".join(a.get_text(" ", strip=True).split()) for a in links) if t), "")


def parse(soup) -> dict:
    """A season's player list -> {club: [[player page, name, shirt number?]]}. Clubs get the app's own spelling."""
    by_page = {c["page"]: name for name, c in past_data.clubs().items() if c.get("page")}
    clubs = {}
    for table in soup.find_all("table"):
        heads = [th.get_text(" ", strip=True).lower() for th in table.find_all("th")]
        if heads[:2] != ["name", "team"]:
            continue
        shirt = next((i for i, h in enumerate(heads) if "shirt" in h), None)
        for tr in table.find_all("tr"):
            page, name = _slug(tr, "joomsport_player")
            club_page, club = _slug(tr, "joomsport_team")
            if not page or not name or not club:
                continue
            cells = tr.find_all("td")
            number = re.sub(r"\D", "", cells[shirt].get_text()) if shirt is not None and shirt < len(cells) else ""
            row = [page[:120], name[:80]] + ([int(number)] if number and int(number) <= 99 else [])
            players = clubs.setdefault(by_page.get(club_page, club[:120]), [])
            if row not in players:
                players.append(row)
        break
    return clubs


# ── storage ──────────────────────────────────────────────────────────────────
def _ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS player_lists (season TEXT NOT NULL, league_short TEXT NOT NULL,
                    data_json TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (season, league_short))""")
    conn.execute("CREATE TABLE IF NOT EXISTS player_hidden (player_id TEXT PRIMARY KEY, hidden_at TEXT NOT NULL)")
    conn.commit()


def saved(db) -> list:
    conn = db.get_connection()
    try:
        _ensure(conn)
        return [dict(r) for r in conn.execute("SELECT season, league_short, data_json, updated_at FROM player_lists").fetchall()]
    finally:
        conn.close()


def save(db, season: str, short: str, clubs: dict):
    global _people
    conn = db.get_connection()
    try:
        _ensure(conn)
        conn.execute("""INSERT INTO player_lists (season, league_short, data_json, updated_at) VALUES (?,?,?,?)
                        ON CONFLICT(season, league_short) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at""",
                     (season, short, json.dumps(clubs, ensure_ascii=False), datetime.now().isoformat()))
        conn.commit()
    finally:
        conn.close()
    _people = None


def hidden(db) -> set:
    """The ids of players the admin took off the app."""
    conn = db.get_connection()
    try:
        _ensure(conn)
        return {r["player_id"] for r in conn.execute("SELECT player_id FROM player_hidden").fetchall()}
    finally:
        conn.close()


def set_hidden(db, pid: str, hide: bool):
    """Keep a player KHU lists off the app, or show them again."""
    global _people
    conn = db.get_connection()
    try:
        _ensure(conn)
        conn.execute("DELETE FROM player_hidden WHERE player_id = ?", (pid,))
        if hide:
            conn.execute("INSERT INTO player_hidden (player_id, hidden_at) VALUES (?,?)", (pid, datetime.now().isoformat()))
        conn.commit()
    finally:
        conn.close()
    _people = None


def restore(db, items) -> int:
    """From a backup: lists the database does not have yet."""
    have, n = {(r["season"], r["league_short"]) for r in saved(db)}, 0
    for r in items if isinstance(items, list) else []:
        if (r.get("season"), r.get("league_short")) not in have:
            save(db, str(r["season"])[:10], str(r["league_short"])[:10], json.loads(r["data_json"]))
            n += 1
    return n


def lists(db) -> dict:
    """{(season, league code): {club: [[player page, name, shirt number?]]}}: the file, with the database on top."""
    with open(FILE, encoding="utf-8") as f:
        out = {(season, short): clubs for season, leagues in json.load(f).items() for short, clubs in leagues.items()}
    out.update({(r["season"], r["league_short"]): json.loads(r["data_json"]) for r in saved(db)})
    return out


def refresh(db, leagues, season: str, fetch, pause) -> dict:
    """Read this season's lists again. leagues: [{short, url}]; fetch(url) -> parsed page or None. {league: outcome}."""
    known, done = lists(db), {}
    size = lambda clubs: sum(len(p) for p in clubs.values())
    for lg in leagues:
        short, old = lg["short"], known.get((season, lg["short"]), {})
        try:
            soup = fetch(lg["url"].split("?")[0] + QUERY)
            new = parse(soup) if soup is not None else {}
        except Exception as e:  # noqa: BLE001 - one page must not stop the others
            logger.warning("Player list of %s: %s", short, type(e).__name__)
            new = {}
        if not new or size(new) < size(old) * KEEP_SHARE:
            done[short] = "kept the last one" if old else "none published"
        elif new == old:
            done[short] = "unchanged"
        else:
            save(db, season, short, new)
            done[short] = f"{size(new)} players"
        pause()
    return done


# ── people ───────────────────────────────────────────────────────────────────
def _build(every: dict) -> list:
    """[{name, rows: [{season, short, club, jersey}]}], oldest season first. KHU often makes a second page for somebody
    it already has ("festus-onyango-2"): the same name at the same club is taken as one person."""
    groups, owner = {}, {}
    for (season, short), clubs in sorted(every.items()):
        for club, players in clubs.items():
            for page, name, *number in players:
                keys = [page, (league_gender(short), club.lower(), name.lower())]
                found = {owner[k] for k in keys if k in owner} or {len(groups)}
                gid = min(found)
                g = groups.setdefault(gid, {"rows": []})
                for other in found - {gid}:
                    g["rows"] += groups.pop(other)["rows"]
                    owner.update({k: gid for k, v in owner.items() if v == other})
                owner.update({k: gid for k in keys})
                g["rows"].append({"season": season, "short": short, "club": club, "name": name, "jersey": number[0] if number else None})
    people = []
    for g in groups.values():
        women = sum(league_gender(r["short"]) == "women" for r in g["rows"])
        men = len(g["rows"]) - women
        # a woman filed once under a men's club (or the other way round) is a slip on KHU's page
        side = "" if women == men else "women" if women > men else "men"
        rows, seen = [], set()
        for r in sorted((r for r in g["rows"] if not side or league_gender(r["short"]) == side), key=lambda r: (r["season"], r["jersey"] is None)):
            if (r["season"], r["club"]) not in seen:
                seen.add((r["season"], r["club"]))
                rows.append(r)
        people.append({"name": tidy_name(rows[-1]["name"]), "rows": rows})
    return people


def ids(person: dict) -> set:
    """The addresses this person's page can have: one per club."""
    return {player_id(r["short"], r["club"], person["name"]) for r in person["rows"]}


def people(db) -> list:
    global _people
    if _people is None:
        with _lock:
            if _people is None:
                off = hidden(db)
                _people = [p for p in _build(lists(db)) if not (off and off & ids(p))]
    return _people


def changes(person: dict) -> list:
    """Every change of club that is certain: one club in a season, and one other club the season they were listed before."""
    by_season = {}
    for r in person["rows"]:
        by_season.setdefault(r["season"], []).append(r)
    seasons, out = sorted(by_season), []
    for a, b in zip(seasons, seasons[1:]):
        old, new = by_season[a], by_season[b]
        if len(old) == len(new) == 1 and old[0]["club"] != new[0]["club"]:
            out.append({"name": person["name"], "season": b, "short": new[0]["short"], "from": old[0]["club"], "from_season": a,
                        "from_short": old[0]["short"], "to": new[0]["club"]})
    return out


def moves(db, season: str = "") -> list:
    """The changes of club of one season (or all), by the new club and then by name."""
    every = [m for p in people(db) for m in changes(p) if not season or m["season"] == season]
    return sorted(every, key=lambda m: (m["season"], m["to"].lower(), m["name"].lower()))


def of_club(db, is_club, gender: str) -> list:
    """Everybody ever listed for a club. is_club(name) -> bool; gender 'men', 'women' or '' (unknown).
    [{name, person, season (when last listed for it), short, club, jersey}], newest season first."""
    out = []
    for p in people(db):
        rows = [r for r in p["rows"] if (not gender or league_gender(r["short"]) == gender) and is_club(r["club"])]
        if rows:
            last = rows[-1]
            out.append({"name": p["name"], "person": p, "season": last["season"], "short": last["short"], "club": last["club"],
                        "jersey": next((r["jersey"] for r in reversed(rows) if r["jersey"] is not None), None)})
    return sorted(out, key=lambda x: (-int(x["season"][:4]), x["name"].lower()))
