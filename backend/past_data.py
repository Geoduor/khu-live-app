"""
past_data.py: older seasons that are kept in this repository (backend/past_data/).

KHU's site today only goes back to 2022, and some of its seasons were never
read by the importer (past_seasons.py). The files here fill those gaps:

  2009, 2016-2019   KHU's earlier websites, read from the copies kept by the
                    Internet Archive (web.archive.org);
  2023-2025         seasons still on KHU's site that were missing in the app.

One file per season. Every file names its source, and says for each league
whether the table is KHU's own ("khu"), worked out from the results
("results") or missing ("none"). `final: false` means the table stops part of
the way through the season, so its first club is not called champion.
A match is one line: [league, date, home, home goals, away goals, away,
ground, round, note, KHU's match page]. Trailing blanks are left out.

champions.json   who won the leagues of seasons that have no final table here,
                 each with the newspaper or KHU page that says so.
awards.json      players who won a season's awards (with their page on KHU's
                 site, if it has one), and where KHU named them.
sheets.json, players.json   goals and cards (match_sheets.py) and player
                 lists (player_lists.py) of 2022 to 2026.
clubs.json       each club's page and badge on KHU's site, and the club it
                 became if it changed its name.

At start-up `apply()` brings the database in step with the files. To correct an
old result, edit its file: the change reaches the app when the server restarts.
Matches read from KHU's site, results entered by hand and tables saved by hand
are never touched.
"""
import collections
import glob
import hashlib
import json
import logging
import os
import re
from datetime import date

import past_seasons as ps
import scraper as sc
from khusquads import is_placeholder

logger = logging.getLogger("past_data")
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "past_data")
UPLOADS = f"{sc.BASE_URL}/wp-content/uploads/"
ADDED = "2026-12-27T00:00:00"  # a fixed stamp, so an unchanged file never looks changed

_MATCH = ("league_short", "date", "home_team", "home_score", "away_score", "away_team", "venue", "matchday", "note", "page")


def _read(name: str):
    with open(os.path.join(FOLDER, name), encoding="utf-8") as f:
        return json.load(f)


_clubs = None


def clubs() -> dict:
    global _clubs
    if _clubs is None:
        _clubs = _read("clubs.json")
    return _clubs


def learn(snapshots: list):
    """Fill in the page and badge of clubs that clubs.json does not have, from the tables of saved seasons. So a club
    keeps them in old results and on player pages after it has left the leagues."""
    global _clubs
    new, pages = {}, {c.get("page") for c in clubs().values()}
    for r in (r for s in snapshots for lg in (s.get("data") or {}).get("leagues") or [] for _, rows in tables(lg) for r in rows):
        name, logo = (r.get("team") or "").strip(), r.get("team_logo_url") or ""
        had, link = new.get(name) or clubs().get(name) or {}, re.search(r"/joomsport_team/([^/?#]+)", r.get("team_url") or "")
        got = {}
        if link and not had.get("page") and link.group(1) not in pages:  # one page is one club, however old tables spell it
            got["page"] = link.group(1)
            pages.add(got["page"])
        if logo.startswith(UPLOADS) and not had.get("badge") and not is_placeholder(logo):
            got["badge"] = logo[len(UPLOADS):]
        if name and got:
            new[name] = {**had, **got}
    if new:
        _clubs = {**clubs(), **new}


def former_names() -> list:
    """[{'blazers hockey club', 'telkom orange'}]: the same club under two names."""
    return [{old.lower(), c["now"].lower()} for old, c in clubs().items() if c.get("now")]


def badge(club: str) -> str:
    b = (clubs().get(club) or {}).get("badge")
    return UPLOADS + b if b else ""


def page(club: str) -> str:
    p = (clubs().get(club) or {}).get("page")
    return f"{sc.BASE_URL}/joomsport_team/{p}/" if p else ""


def _khu_date(text: str) -> str:
    """'2017-03-11 15:00' -> '11-03-2017 15:00', the way KHU writes it. A bare year stays a year."""
    day, _, time = text.partition(" ")
    if len(day) != 10:
        return text
    y, m, d = day.split("-")
    return f"{d}-{m}-{y}" + (f" {time}" if time else "")


def match(row: list, season: str) -> dict:
    r = dict(zip(_MATCH, list(row) + [""] * (len(_MATCH) - len(row))))
    meta = ps.league_meta()[r["league_short"]]
    out = {
        "matchday": r["matchday"], "date": _khu_date(r["date"]),
        "home_team": r["home_team"], "home_team_url": page(r["home_team"]), "home_logo_url": badge(r["home_team"]),
        "away_team": r["away_team"], "away_team_url": page(r["away_team"]), "away_logo_url": badge(r["away_team"]),
        "home_score": r["home_score"], "away_score": r["away_score"], "state": sc.MATCH_STATE_FINISHED,
        "match_url": f"{sc.BASE_URL}/joomsport_match/{r['page']}/" if r["page"] else "",
        "league": meta["name"], "league_short": r["league_short"], "venue": r["venue"], "season": season,
        "source": "past-data",
    }
    if r["note"]:
        out["score_note"] = r["note"]
    return out


def standings(table: list) -> list:
    """[club, played, won, drawn, lost, for, against, points, goal difference?] -> the app's table rows."""
    out = []
    for i, (club, pl, w, d, l, gf, ga, pts, *gd) in enumerate(table, start=1):
        out.append({"position": i, "team": club, "team_url": page(club), "team_logo_url": badge(club),
                    "played": pl, "won": w, "drawn": d, "lost": l, "goals_for": gf, "goals_against": ga,
                    "goal_diff": gd[0] if gd else gf - ga, "points": pts})
    return out


def league(lg: dict, source: str, results: int) -> dict:
    meta = ps.league_meta()[lg["short"]]
    entry = {"league": meta["name"], "short": lg["short"], "gender": meta["gender"], "tier": meta["tier"],
             "zone": meta.get("zone"), "sid": lg.get("khu_sid", 0), "khu_name": "", "imported": True, "imported_at": ADDED,
             "matches": results, "results": results, "standings": standings(lg.get("table") or []),
             "table_from": lg["table_from"], "final": lg["final"], "source": source}
    entry.update({k: lg[k] for k in ("champion", "champion_points", "by", "url", "note", "as_of", "games") if lg.get(k)})
    return entry


def load() -> list:
    """[{label, title, source, version, leagues: [entry], matches: [match]}], oldest season first."""
    out = []
    with open(os.path.join(FOLDER, "clubs.json"), "rb") as f:
        names = f.read()
    for path in sorted(glob.glob(os.path.join(FOLDER, "2*.json"))):
        with open(path, "rb") as f:
            raw = f.read()
        doc, version = json.loads(raw), hashlib.sha256(raw + names).hexdigest()[:12]
        ms, count = [match(r, doc["season"]) for r in doc["matches"]], collections.Counter(r[0] for r in doc["matches"])
        out.append({"label": doc["season"], "title": doc["title"], "source": doc["source"], "version": version, "matches": ms,
                    "leagues": [{**league(lg, doc["source"], count[lg["short"]]), "version": version} for lg in doc["leagues"]]})
    return out


def apply(db) -> dict:
    """Bring the database in step with the files. Safe to run at every start: a season whose files have not changed
    since the last time is left alone (its saved leagues carry the files' `version`)."""
    tally, saved = {"tables": 0, "matches": 0}, db.load_season_snapshots()
    learn(saved)
    for season in load():
        snap = next((s for s in saved if s["label"] == season["label"]), {})
        now = {(lg.get("short"), int(lg.get("sid") or 0)): lg for lg in (snap.get("data") or {}).get("leagues") or []}
        todo = [e for e in season["leagues"] if now.get((e["short"], e["sid"])) != e]
        if not todo:
            continue
        tally["matches"] += db.sync_past_matches(season["label"], [(ps.match_key(m), m) for m in season["matches"]])
        for entry in todo:  # last, so an interrupted start is finished by the next one
            if db.add_imported_league(season["label"], season["title"], entry, season["source"]) != "kept":
                tally["tables"] += 1
    return tally


# ── champions ────────────────────────────────────────────────────────────────
def champion_of(lg: dict):
    """(club, points) of a saved league, or None when it is not known who won it. Points only from a final table:
    one worked out from the results can miss a game, so it needs the figure in `champion_points`."""
    rows, final = lg.get("standings") or [], lg.get("final", True)
    name = lg.get("champion") or ""
    if not name and final and rows:
        name = next((r for r in rows if str(r.get("position")) == "1"), rows[0]).get("team", "")
    if not name:
        return None
    whole = final and lg.get("table_from") != "results"
    row = next((r for r in rows if r.get("team") == name), {}) if whole else {}
    return name, lg.get("champion_points") or row.get("points", "")


def awards() -> list:
    """Every season award on record: [{season, short, award, player, page (the player's on KHU's site, or ""), by, url}]."""
    return [{"season": season, "short": short, "award": award, "player": player, "page": player_page, "by": doc["by"], "url": doc["url"]}
            for season, doc in _read("awards.json").items() for short, rows in doc["leagues"].items() for award, player, player_page in rows]


def about(lg: dict) -> str:
    """Where a saved table comes from, in a sentence or two. Empty for KHU's own final table."""
    said = []
    if lg.get("as_of"):
        said.append(f"The table as it stood on {date.fromisoformat(lg['as_of']):%-d %B %Y}.")
    elif lg.get("table_from") == "results":
        said.append(f"Worked out from the {lg['results']} of {lg['games']} results we could find.")
    return " ".join(said + [lg["note"]] if lg.get("note") else said)


def tables(lg: dict) -> list:
    """[(group name, rows)] of a saved league. A table where nobody has a point is left out: it is the small box beside
    KHU's pages, saved by an early importer for two leagues of 2022 that KHU itself never filled in."""
    groups = lg.get("groups") or [{"standings": lg.get("standings")}]
    return [(g.get("name") or "", g["standings"]) for g in groups
            if any(str(r.get("points") or "0") != "0" for r in g.get("standings") or [])]


def season_page(snap: dict) -> dict:
    """A saved season for the app: only leagues with something in them, each with a line about its table (`about`)."""
    leagues = []
    for lg in (snap.get("data") or {}).get("leagues") or []:
        found = tables(lg)
        if found or lg.get("results"):
            one = len(found) == 1
            leagues.append({**lg, "about": about(lg), "standings": found[0][1] if one else [],
                            "groups": [] if one else [{"name": name, "standings": rows} for name, rows in found]})
    return {**snap, "data": {**(snap.get("data") or {}), "leagues": leagues}}


def index(snapshots: list, counts: dict) -> list:
    """Every season the app knows something about, newest first, for the season picker and the champions list.
    snapshots: database.load_season_snapshots(); counts: database.archive_counts().
    [{label, title, note, leagues: [{short, name, gender, tier, table, results, won: {club, points, badge, by, url, now} or None}]}].
    now: the club's name today, if it has changed it since."""
    meta, seasons = ps.league_meta(), {}
    order = {short: i for i, short in enumerate(ps.ORDER)}

    def season(label, title=""):
        return seasons.setdefault(label, {"label": label, "title": title or f"{label} season", "note": "", "leagues": []})

    for snap in snapshots:
        s = season(snap["label"], snap.get("title", ""))
        for lg in (snap.get("data") or {}).get("leagues") or []:
            table, won, results = bool(tables(lg)), champion_of(lg), counts.get((snap["label"], lg.get("short")), 0)
            if not (table or won or results):
                continue  # KHU created the league but never put anything in it
            if won:
                row = next((r for r in lg.get("standings") or [] if r.get("team") == won[0]), {})
                won = {"club": won[0], "points": won[1], "badge": row.get("team_logo_url") or badge(won[0]),
                       "by": lg.get("by", ""), "url": lg.get("url", "")}
            m = meta.get(lg.get("short"), {})
            s["leagues"].append({"short": lg.get("short", ""), "name": lg.get("league", ""), "gender": lg.get("gender") or m.get("gender", ""),
                                 "tier": lg.get("tier") or m.get("tier", 1), "table": table, "results": results, "won": won})
    doc = _read("champions.json")
    for c in doc["champions"]:
        s, m = season(c["season"]), meta[c["short"]]
        lg = next((x for x in s["leagues"] if x["short"] == c["short"]), None)
        if not lg:
            lg = {"short": c["short"], "name": m["name"], "gender": m["gender"], "tier": m["tier"], "table": False, "results": 0, "won": None}
            s["leagues"].append(lg)
        lg["won"] = lg["won"] or {"club": c["club"], "points": "", "badge": badge(c["club"]), "by": c["by"], "url": c["url"]}
    for n in doc["not_played"]:
        season(n["season"])["note"] = n["note"]
    for lg in (lg for s in seasons.values() for lg in s["leagues"] if lg["won"]):
        lg["won"]["now"] = (clubs().get(lg["won"]["club"]) or {}).get("now", "")
    for s in seasons.values():
        s["leagues"].sort(key=lambda lg: order.get(lg["short"], 99))
    return [seasons[k] for k in sorted(seasons, reverse=True)]
