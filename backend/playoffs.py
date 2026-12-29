"""
playoffs.py: the National League play-offs. The first two clubs of each zone play for promotion: Eastern against Central
and Western against Southern, then semi-finals, a game for third place and the final (GAMES, from KHU's fixture list).

KHU's website has no league for them. So the app finds the clubs in the zones' tables, each as soon as nobody can take its
place any more, and in the results: whoever wins QF1 stands in SF1 by itself. The admin can put in another club, day or
ground (`changes`). A score comes from the ground (ground.py) or by hand and stays, with the hand-made results, under the
league code NLM-PO. A level game goes to a shoot-out.
"""
import json
from datetime import date

from club_records import certain

SHORT = "NLM-PO"
LEAGUE = {"key": "", "short": SHORT, "name": "National League Men \u2014 Play-offs", "gender": "men", "tier": 3}

# season: [(game, round, home, away, start, ground)]. (1, "Eastern"): the club that is first in the Eastern Zone.
GAMES = {"2026": [
    ("QF1", "Quarter-final", (1, "Eastern"), (2, "Central"), "2027-01-29 15:00", "Impala Club"),
    ("QF2", "Quarter-final", (2, "Eastern"), (1, "Central"), "2027-01-29 15:00", "UoN Grounds"),
    ("QF3", "Quarter-final", (1, "Western"), (2, "Southern"), "2027-01-29 15:00", "Jamhuri HS"),
    ("QF4", "Quarter-final", (2, "Western"), (1, "Southern"), "2027-01-29 15:00", "Mathare Depot"),
    ("SF1", "Semi-final", "Winner QF1", "Winner QF2", "2027-01-30 13:00", "Impala Club"),
    ("SF2", "Semi-final", "Winner QF3", "Winner QF4", "2027-01-30 15:00", "Impala Club"),
    ("3RD", "Third place", "Loser SF1", "Loser SF2", "2027-01-31 09:00", "Impala Club"),
    ("FINAL", "Final", "Winner SF1", "Winner SF2", "2027-01-31 11:00", "Impala Club"),
]}
SIDES = ("home", "away")


def season_of(day: str) -> str:
    """The season whose play-offs are around that day ("2027-01-29"): they can be in the year after it. "" when none are."""
    try:
        asked = date.fromisoformat(day)
    except ValueError:
        return ""
    return next((s for s, games in GAMES.items() if abs((date.fromisoformat(games[-1][4][:10]) - asked).days) <= 60), "")


def winner(r: dict) -> str:
    """"home" or "away", by goals or by the shoot-out; "" while nobody has won."""
    for h, a in ((r.get("home_score"), r.get("away_score")), (r.get("home_so"), r.get("away_so"))):
        if h is None or a is None:
            return ""
        if h != a:
            return "home" if h > a else "away"
    return ""


def shootout_note(r: dict) -> str:
    """"Kitale Hockey Club won 3-2 on shoot-outs", or "" for a game without one."""
    h, a, won = r.get("home_so"), r.get("away_so"), winner(r)
    return f"{r[won + '_team']} won {max(h, a)}-{min(h, a)} on shoot-outs" if won and h is not None and a is not None and r.get("home_score") == r.get("away_score") else ""


def label(club) -> str:
    return club if isinstance(club, str) else f"{'1st' if club[0] == 1 else '2nd'}, {club[1]} Zone"


def games(season: str, table, find, changes: dict, played: dict) -> dict:
    """{game: {id, round, date, venue, home, away, match}} in their order. table(zone): its rows, the first club first.
    find(name): that club's page and badge. changes: what the admin put in. played: {game: the match that is on or over}.
    A side: {name, team_url, logo_url, label, sure}. name is "" while nobody can be named; sure: it is that club."""
    out = {}
    for id_, round_, home, away, start, venue in GAMES.get(season) or []:
        change, match = changes.get(id_) or {}, played.get(id_)

        def side(at, place):
            who = (match or {}).get(f"{at}_team") or change.get(at)
            if who:
                return {"name": who, **find(who), "label": label(place), "sure": True}
            if isinstance(place, str):
                how, of = place.split(" ")
                won = winner(out[of]["match"] or {})
                if won:
                    return {**out[of][won if how == "Winner" else "away" if won == "home" else "home"], "label": place}
                return {"name": "", "team_url": "", "logo_url": "", "label": place, "sure": False}
            rows = table(place[1])
            row = rows[place[0] - 1] if len(rows) >= place[0] else {}
            return {"name": row.get("team") or "", "team_url": row.get("team_url") or "", "logo_url": row.get("team_logo_url") or "", "label": label(place), "sure": certain(rows, place[0])}

        out[id_] = {"id": id_, "round": round_, "date": (match or {}).get("date") or change.get("date") or start, "venue": (match or {}).get("venue") or change.get("venue") or venue,
                    "home": side("home", home), "away": side("away", away), "match": match}
    return out


def fixture(g: dict) -> dict:
    """A game to come as a row of the fixtures. A club that is not sure yet is named by its place: "2nd, Central Zone"."""
    row = {"date": g["date"], "home_score": None, "away_score": None, "state": "NS", "match_url": "", "matchday": g["round"], "league": LEAGUE["name"], "league_short": SHORT,
           "venue": g["venue"], "source": "pdf", "playoff": g["id"]}
    for at in SIDES:
        s = g[at]
        row.update({f"{at}_team": s["name"] if s["sure"] else s["label"], f"{at}_team_url": s["team_url"] if s["sure"] else "", f"{at}_logo_url": s["logo_url"] if s["sure"] else ""})
    return row


def known(g: dict) -> bool:
    """Both clubs are sure: the game has its page, and its score can be entered."""
    return g["home"]["sure"] and g["away"]["sure"]


# ── What the admin put in ──
def _open(db):
    conn = db.get_connection()
    conn.execute("CREATE TABLE IF NOT EXISTS playoff_changes (season TEXT PRIMARY KEY, data TEXT NOT NULL)")
    return conn


_kept = {}  # {season: {game: {home, away, date, venue}}}


def changes(db, season: str) -> dict:
    if season not in _kept:
        conn = _open(db)
        try:
            row = conn.execute("SELECT data FROM playoff_changes WHERE season = ?", (season,)).fetchone()
            conn.commit()
        finally:
            conn.close()
        _kept[season] = json.loads(row["data"]) if row else {}
    return _kept[season]


def change(db, season: str, game: str, what: dict):
    """what: {home, away, date, venue}; whatever is empty is as KHU's list and the tables have it."""
    now = {**changes(db, season), game: {k: v for k, v in what.items() if v}}
    now = {k: v for k, v in now.items() if v}
    conn = _open(db)
    try:
        conn.execute("INSERT INTO playoff_changes (season, data) VALUES (?, ?) ON CONFLICT(season) DO UPDATE SET data = excluded.data", (season, json.dumps(now)))
        conn.commit()
    finally:
        conn.close()
    _kept[season] = now
