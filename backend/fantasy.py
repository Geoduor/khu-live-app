"""
fantasy.py: fantasy hockey. A fan picks eleven players of a league for at most BUDGET, and they score points for him in the
league's real games. Friends compare in the groups of the predictions. For fun only: no money, no prizes.

What gives points is what is published: the score of a game, and who scored or was shown a card where KHU's match sheet or an
agent names them. KHU does not say who played, so every player of a club gets the points of its result; the app says so.

A week goes from Monday to Sunday and is fixed when its first game starts. A team is kept under the first week it counts for,
and it counts until there is another one. Points are not stored but worked out from the games: they follow a corrected score.

The admin looks after the players who are in the game, their positions and prices. A fan is known as in predictions.py, by a
scrambled number. main.py has the addresses and knows the games.
"""
import collections
import json
from datetime import date, timedelta

import predictions
from predictions import Refused

LEAGUE = "PLM"           # the league a call is for when it names none: the game was for this league only at first
LEAGUES = ("PLM", "PLW", "SLM", "SLW")  # one game each, with its own players, teams, weeks and tables
BUDGET = 1000            # every price is in tenths of a million
LEAST, MOST = 30, 200    # that a player can cost
FROM_CLUB = 3            # players of one club in a team
CHANGES = 3              # new players a week, once a team has played
WORDS = {"GK": "Goalkeeper", "DEF": "Defender", "MID": "Midfielder", "FWD": "Forward"}
SHAPES = ("4-3-3", "3-4-3", "4-4-2", "3-5-2", "5-3-2")
WIN, DRAW = 3, 1
CLEAN = {"GK": 4, "DEF": 4, "MID": 1, "FWD": 0}
GOAL = {"GK": 6, "DEF": 6, "MID": 5, "FWD": 4}
CARD = {"green": -1, "yellow": -2, "red": -4}
ENOUGH = {"GK": 3, "DEF": 12, "MID": 12, "FWD": 6}  # players, of ENOUGH_CLUBS, before the game can open
ENOUGH_CLUBS = 5

# Kept beside the predictions, whose store it shares.
predictions.TABLES += (
    """CREATE TABLE IF NOT EXISTS fantasy_players (n INTEGER PRIMARY KEY, league TEXT NOT NULL, club TEXT NOT NULL, name TEXT NOT NULL, player_id TEXT NOT NULL,
       pos TEXT NOT NULL, price INTEGER NOT NULL, by_hand INTEGER NOT NULL, last INTEGER, inside INTEGER NOT NULL)""",
    "CREATE TABLE IF NOT EXISTS fantasy_teams (league TEXT NOT NULL, season TEXT NOT NULL, player TEXT NOT NULL, week TEXT NOT NULL, team TEXT NOT NULL, PRIMARY KEY (league, season, player, week))",
    "CREATE TABLE IF NOT EXISTS fantasy_game (league TEXT PRIMARY KEY, data TEXT NOT NULL)",
)
FIELDS = ("club", "name", "player_id", "pos", "price", "by_hand", "last", "inside")  # of a player: by_hand: the admin set the price; last: points of the season before
_run, _lock = predictions._run, predictions._lock
_kept = {}  # "<league> game", "<league> players" and "<league> teams <season>", read from the database once
version = 0  # goes up with every change of the admin's


# ── Rules ──
def rules() -> dict:
    return {"budget": BUDGET, "club": FROM_CLUB, "changes": CHANGES, "shapes": SHAPES, "win": WIN, "draw": DRAW, "clean": CLEAN, "goal": GOAL, "card": CARD}


def game_points(pos: str, ours: int, theirs: int, did=()) -> list:
    """What a player gets for one game of his club: [[what, how often, points]]. did: "goal", "green", ... for each time."""
    out = [["win", 1, WIN]] if ours > theirs else [["draw", 1, DRAW]] if ours == theirs else []
    if not theirs and CLEAN[pos]:
        out.append(["clean", 1, CLEAN[pos]])
    worth = {"goal": GOAL[pos], **CARD}
    return out + [[what, n, n * worth[what]] for what, n in collections.Counter(did).items() if what in worth]


def price_for(points: int) -> int:
    """The price of somebody who would have had so many points in the last season, in steps of half a million. Eleven who fit
    the budget exactly had about as many points together, whoever they are: the game is to know who does better this time."""
    return max(45, min(140, 5 * round((45 + 1.3 * points) / 5)))


def money(price: int) -> str:
    return f"{price // 10}.{price % 10}M".replace(".0M", "M")


def week_of(day: date) -> str:
    """The Monday of its week."""
    return (day - timedelta(days=day.weekday())).isoformat()


def after(week: str) -> str:
    return (date.fromisoformat(week) + timedelta(days=7)).isoformat()


def team_for(mine: dict, week: str):
    """The team that counts in a week, out of somebody's {week: team}; None before the first."""
    first = max((w for w in mine if w <= week), default=None)
    return None if first is None else mine[first]


def points_of(team: dict, got: dict) -> int:
    """got: {player: points} of a week. The captain counts twice."""
    return sum(got.get(n, 0) * (2 if n == team["captain"] else 1) for n in team["players"])


def table(teams: dict, weeks: dict) -> tuple:
    """(the season, the last week): each {fan: (points, 0, weeks played)}, as predictions.standing() reads them.
    weeks: {week: {player: points}} of the weeks in which a game has started."""
    season, last = {}, {}
    for fan, mine in teams.items():
        had = [points_of(team, weeks[w]) for w in sorted(weeks) if (team := team_for(mine, w))]
        if had:
            season[fan], last[fan] = (sum(had), 0, len(had)), (had[-1], 0, 1)
    return season, last


def check(team: dict, players: dict, clubs, was: dict = None, base: dict = None):
    """Raises Refused, with the reason in words for the fan, when a team cannot be saved. clubs: those in the game; was: the
    team saved before; base: the one that played last, from which the changes of a week are counted."""
    inside = lambda n: players[n]["inside"] and players[n]["club"] in clubs
    cost = lambda t: sum(players[n]["price"] for n in t["players"])
    ids = team["players"]
    if len(set(ids)) != 11 or len(ids) != 11 or not all(n in players for n in ids):
        raise Refused("Choose eleven different players.")
    gone = next((n for n in ids if not inside(n)), None)
    if gone:
        raise Refused(f"{players[gone]['name']} is not in the game any more. Choose somebody else.")
    lines = collections.Counter(players[n]["pos"] for n in ids)
    if lines["GK"] != 1 or "{DEF}-{MID}-{FWD}".format(**{p: lines[p] for p in WORDS}) not in SHAPES:
        raise Refused("A team is one goalkeeper and ten players in one of the formations.")
    club, most = collections.Counter(players[n]["club"] for n in ids).most_common(1)[0]
    if most > FROM_CLUB:
        raise Refused(f"You have {most} players of {club}. {FROM_CLUB} of one club is the most.")
    if team["captain"] not in ids:
        raise Refused("Choose your captain.")
    if cost(team) > max(BUDGET, cost(was) if was else 0):  # a team whose players became dearer can stay
        raise Refused(f"This team costs {money(cost(team))}. You have {money(BUDGET)}.")
    if base:
        new, free = len(set(ids) - set(base["players"])), CHANGES + sum(not inside(n) for n in base["players"])
        if new > free:
            raise Refused(f"This team has {new} new players. You can change {free} a week.")


# ── What is kept ──
def _read(db, what: str, load):
    with _lock:
        if what not in _kept:
            _kept[what] = _run(db, load)
        return _kept[what]


def about(db, league: str = LEAGUE) -> dict:
    """What the admin decided for a league: {open, season, clubs: {club: in the game or not, where the league's table does
    not say it}}."""
    def load(conn):
        r = conn.execute("SELECT data FROM fantasy_game WHERE league = ?", (league,)).fetchone()
        return json.loads(r["data"]) if r else {}
    return {"open": False, "season": "", "clubs": {}, **_read(db, f"{league} game", load)}


def decide(db, league: str = LEAGUE, **what) -> dict:
    global version
    now = {**about(db, league), **what}
    _run(db, lambda conn: conn.execute("INSERT INTO fantasy_game (league, data) VALUES (?,?) ON CONFLICT(league) DO UPDATE SET data=excluded.data",
                                       (league, json.dumps(now, ensure_ascii=False))), write=True)
    with _lock:
        _kept[f"{league} game"] = now
        version += 1
    return now


def players(db, league: str = LEAGUE) -> dict:
    """{n: {n, club, name, player_id, pos, price, by_hand, last, inside}} of everybody who is or was in a league's game. n
    stays the same whatever is corrected, and is never used twice, in no league: the teams know a player by it."""
    load = lambda conn: {r["n"]: {"n": r["n"], **{k: r[k] for k in FIELDS}} for r in conn.execute("SELECT * FROM fantasy_players WHERE league = ?", (league,)).fetchall()}
    with _lock:
        return dict(_read(db, f"{league} players", load))


def position(db, ids) -> str:
    """Where a game says that somebody plays, by any id of his page in the app: "Defender", or ""."""
    return next((WORDS[r["pos"]] for league in LEAGUES for r in players(db, league).values() if r["player_id"] in ids and r["inside"]), "")


def put(db, rows: list, league: str = LEAGUE) -> list:
    """Save players of a league, new ones without an n. Returns them as they are now."""
    global version
    with _lock:
        mine = _read(db, f"{league} players", lambda conn: {r["n"]: {"n": r["n"], **{k: r[k] for k in FIELDS}} for r in conn.execute("SELECT * FROM fantasy_players WHERE league = ?", (league,)).fetchall()})
        taken = _run(db, lambda conn: conn.execute("SELECT MAX(n) AS n FROM fantasy_players").fetchone()["n"]) or 0  # n is shared by all leagues
        last, out = max(taken, max(mine, default=0)), []
        for r in rows:
            last += not r.get("n")
            out.append({"n": r.get("n") or last, **{k: r[k] for k in FIELDS}, "by_hand": int(r["by_hand"]), "inside": int(r["inside"])})
        sets = ", ".join(f"{k}=excluded.{k}" for k in FIELDS)
        _run(db, lambda conn: [conn.execute(f"INSERT INTO fantasy_players (n, league, {', '.join(FIELDS)}) VALUES (?,?{',?' * len(FIELDS)}) ON CONFLICT(n) DO UPDATE SET {sets}",
                                            (r["n"], league, *(r[k] for k in FIELDS))) for r in out], write=True)
        mine.update({r["n"]: r for r in out})
        version += 1
    return out


def teams(db, season: str, league: str = LEAGUE) -> dict:
    """{fan: {the week from which it counts, "" for the start of the season: {players, captain}}} of a league's game."""
    def load(conn):
        out = {}
        for r in conn.execute("SELECT player, week, team FROM fantasy_teams WHERE league = ? AND season = ?", (league, season)).fetchall():
            out.setdefault(r["player"], {})[r["week"]] = json.loads(r["team"])
        return out
    with _lock:
        return {fan: dict(mine) for fan, mine in _read(db, f"{league} teams {season}", load).items()}


def team_of(db, season: str, player: str, league: str = LEAGUE) -> dict:
    teams_ = _kept.get(f"{league} teams {season}")
    return dict((teams(db, season, league) if teams_ is None else teams_).get(player) or {})


def save(db, season: str, player: str, week: str, team: dict, league: str = LEAGUE):
    """Keep somebody's team from this week on, in place of the one kept for it before."""
    team = {"players": team["players"], "captain": team["captain"]}
    team_of(db, season, player, league)  # the teams of the season are read
    _run(db, lambda conn: conn.execute("""INSERT INTO fantasy_teams (league, season, player, week, team) VALUES (?,?,?,?,?)
                                          ON CONFLICT(league, season, player, week) DO UPDATE SET team=excluded.team""",
                                       (league, season, player, week, json.dumps(team, separators=(",", ":")))), write=True)
    with _lock:
        _kept[f"{league} teams {season}"].setdefault(player, {})[week] = team


def forget(db, player: str):
    """Everything of a fan, in every league."""
    _run(db, lambda conn: conn.execute("DELETE FROM fantasy_teams WHERE player = ?", (player,)), write=True)
    with _lock:
        for what in _kept:
            if " teams " in what:
                _kept[what].pop(player, None)


def tidy(db, today: date):
    """The teams of a season go a year after it, in every league."""
    before = str(today.year - 1)
    _run(db, lambda conn: conn.execute("DELETE FROM fantasy_teams WHERE season < ?", (before,)), write=True)
    with _lock:
        for what in [w for w in _kept if " teams " in w and w.rsplit(" ", 1)[1] < before]:
            del _kept[what]


# ── Backup: what the admin entered. The fans' teams are not in it, as their predictions are not. ──
def export_all(db) -> dict:
    """{league: {game, players}} of every league the admin has started. A backup from before the leagues holds the one
    game as {game, players}: restore() reads both."""
    return {league: {"game": about(db, league), "players": list(players(db, league).values())} for league in LEAGUES if players(db, league) or about(db, league)["season"]}


def restore(db, data) -> int:
    """Each league only into a game that has no players yet. Returns how many players came back."""
    data = data if isinstance(data, dict) else {}
    parts = {LEAGUE: data} if "players" in data else {lg: data.get(lg) for lg in LEAGUES}
    back = 0
    for league, part in parts.items():
        part = part if isinstance(part, dict) else {}
        rows = [r for r in part.get("players") or [] if isinstance(r, dict) and r.get("pos") in WORDS and isinstance(r.get("n"), int) and all(k in r for k in FIELDS)]
        if not rows or players(db, league):
            continue
        put(db, rows, league)
        game = part.get("game") or {}
        decide(db, league, open=bool(game.get("open")), season=str(game.get("season") or "")[:4], clubs={str(c)[:120]: bool(on) for c, on in (game.get("clubs") or {}).items()})
        back += len(rows)
    return back
