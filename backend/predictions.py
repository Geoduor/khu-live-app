"""
predictions.py: fans predict the scores of games to come, and friends compare their points in a group. For fun only: no
money, no prizes, no odds.

EXACT points for the exact score, RIGHT for the winner or for a draw. A game is known by its season, league and two clubs,
so a prediction stays when KHU gives the game another day. Points are worked out when a game has its final score, and
again when that score is corrected.

A player is a random number that the phone made up and sends along (the header x-player). It is the key to somebody's
predictions, so only a scrambled copy is kept, and nobody is ever told it. The name people give themselves in a group is
told to that group only, and what they predicted only once the game has started.

main.py has the addresses, and says which games are to come and which are over.
"""
import hashlib
import json
import re
import secrets
import threading
import unicodedata
from datetime import date, datetime, timedelta

EXACT, RIGHT = 3, 1
OPEN_DAYS = 35    # a game can be predicted so long before its day: KHU's fixtures come about a month ahead
CORRECTED = 45    # days after a game in which a changed score still changes the points
KEEP_DAYS = 400   # then a game goes, with what was predicted
MOST_GOALS = 30
MOST_PEOPLE, MOST_GROUPS = 100, 20  # in a group; that one player is in
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # none that looks like another one
CODE = re.compile(f"[{LETTERS}]{{6}}")
NICK, NAME = 20, 30  # the longest name of a player and of a group

TABLES = (
    "CREATE TABLE IF NOT EXISTS predict_games (game TEXT PRIMARY KEY, start TEXT NOT NULL, about TEXT NOT NULL, home INTEGER, away INTEGER)",
    "CREATE TABLE IF NOT EXISTS predictions (game TEXT NOT NULL, player TEXT NOT NULL, home INTEGER NOT NULL, away INTEGER NOT NULL, points INTEGER, day TEXT, PRIMARY KEY (game, player))",
    "CREATE INDEX IF NOT EXISTS predictions_player ON predictions (player)",
    "CREATE TABLE IF NOT EXISTS predict_groups (code TEXT PRIMARY KEY, name TEXT NOT NULL, made TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS predict_members (code TEXT NOT NULL, player TEXT NOT NULL, n INTEGER NOT NULL, nick TEXT NOT NULL, PRIMARY KEY (code, player))",
    "CREATE INDEX IF NOT EXISTS predict_members_player ON predict_members (player)",
)

_lock = threading.RLock()
_ready = False   # the tables are there
_games = None    # {game: {start, about, score: (home, away) or None}}, read from the database once
_tables = {}     # {(since, until): {player: (points, exact scores, games)}}: they change only when a game is settled


class Refused(ValueError):
    """Something that cannot be done, with the reason in words for the fan."""


# ── Rules ──
def who(number: str) -> str:
    """The name of a player's rows: the phone's number, scrambled."""
    return hashlib.sha256(f"player|{number}".encode()).hexdigest()[:32]


def _way(score) -> int:
    return (score[0] > score[1]) - (score[0] < score[1])


def points(said, real) -> int:
    return EXACT if tuple(said) == tuple(real) else RIGHT if _way(said) == _way(real) else 0


def clean_name(text: str, most: int) -> str:
    """A name as it is shown, on one line and without signs that are not writing. "" when nothing is left of it."""
    text = "".join(c if unicodedata.category(c)[0] in "LMNP" else " " for c in unicodedata.normalize("NFC", text or ""))
    text = " ".join(text.split())[:most].strip()
    return text if any(c.isalnum() for c in text) else ""


def periods(today: date) -> dict:
    """{month, year}: (first day, the day after the last) of the tables that are shown."""
    first = today.replace(day=1)
    return {"month": (first.isoformat(), (first + timedelta(days=32)).replace(day=1).isoformat()),
            "year": (f"{today.year}-01-01", f"{today.year + 1}-01-01")}


# ── Storage ──
def _open(db):
    global _ready
    conn = db.get_connection()
    if not _ready:
        for sql in TABLES:
            conn.execute(sql)
        conn.commit()
        _ready = True
    return conn


def _run(db, work, *, write=False):
    """work(conn), with the connection given back whatever happens. Everything that writes goes one after the other."""
    if write:
        _lock.acquire()
    try:
        conn = _open(db)
        try:
            out = work(conn)
            if write:
                conn.commit()
            return out
        finally:
            conn.close()
    finally:
        if write:
            _lock.release()


def games(db) -> dict:
    """{game: {start: "2027-01-24T15:00", about: what the app shows of it, score}} of every game somebody predicted."""
    global _games
    with _lock:
        if _games is None:
            rows = _run(db, lambda conn: conn.execute("SELECT game, start, about, home, away FROM predict_games").fetchall())
            _games = {r["game"]: {"start": r["start"], "about": json.loads(r["about"]), "score": None if r["home"] is None else (r["home"], r["away"])} for r in rows}
        return dict(_games)


def _put_game(conn, game: str, start: str, about: dict, score):
    conn.execute("""INSERT INTO predict_games (game, start, about, home, away) VALUES (?,?,?,?,?) ON CONFLICT(game) DO UPDATE SET
                    start=excluded.start, about=excluded.about, home=excluded.home, away=excluded.away""",
                 (game, start, json.dumps(about, ensure_ascii=False), *(score or (None, None))))


def save(db, player: str, game: str, start: str, about: dict, said):
    """Keep somebody's prediction, (home, away), in place of the one before. said None takes it back."""
    known = games(db).get(game)

    def work(conn):
        if said is None:
            conn.execute("DELETE FROM predictions WHERE game = ? AND player = ?", (game, player))
            return
        if not known or (known["start"], known["about"]) != (start, about):
            _put_game(conn, game, start, about, None)
        conn.execute("""INSERT INTO predictions (game, player, home, away) VALUES (?,?,?,?)
                        ON CONFLICT(game, player) DO UPDATE SET home=excluded.home, away=excluded.away""", (game, player, *said))
    _run(db, work, write=True)
    if said is not None:
        with _lock:
            _games[game] = {"start": start, "about": about, "score": None}


def said_by(db, player: str) -> dict:
    """{game: {said: (home, away), points}} of a player; points None while the game has no final score."""
    rows = _run(db, lambda conn: conn.execute("SELECT game, home, away, points FROM predictions WHERE player = ?", (player,)).fetchall())
    return {r["game"]: {"said": (r["home"], r["away"]), "points": r["points"]} for r in rows}


# ── Points ──
def settle(db, game: str, score, start: str = "", note: str = ""):
    """The final score of a game: everybody's points for it. None: it has none after all (a wrong entry was taken out).
    start: the day and time it was played, when it was moved. note: why it gives no points ("awarded", "cancelled")."""
    rec = games(db)[game]
    start, about = start or rec["start"], {k: v for k, v in {**rec["about"], "note": note}.items() if v}

    def work(conn):
        _put_game(conn, game, start, about, score)
        if score is None:
            conn.execute("UPDATE predictions SET points = NULL, day = NULL WHERE game = ?", (game,))
        else:
            conn.execute(f"""UPDATE predictions SET day = ?, points = CASE WHEN home = ? AND away = ? THEN {EXACT}
                             WHEN CASE WHEN home > away THEN 1 WHEN home < away THEN -1 ELSE 0 END = ? THEN {RIGHT} ELSE 0 END WHERE game = ?""",
                         (start[:10], *score, _way(score), game))
    _run(db, work, write=True)
    with _lock:
        _games[game] = {"start": start, "about": about, "score": score and tuple(score)}
        _tables.clear()


def table(db, since: str, until: str) -> dict:
    """{player: (points, exact scores, games)} from the games of these days."""
    with _lock:
        if (since, until) not in _tables:
            rows = _run(db, lambda conn: conn.execute(f"""SELECT player, SUM(points) AS points, SUM(CASE WHEN points = {EXACT} THEN 1 ELSE 0 END) AS exact, COUNT(*) AS n
                                                          FROM predictions WHERE points IS NOT NULL AND day >= ? AND day < ? GROUP BY player""", (since, until)).fetchall())
            if len(_tables) > 6:
                _tables.clear()
            _tables[(since, until)] = {r["player"]: (int(r["points"]), int(r["exact"]), int(r["n"])) for r in rows}
        return _tables[(since, until)]


def standing(of: dict, player: str, among=None) -> dict:
    """{points, exact, games, place, of} of a player in a table, among all or among some. Level on points: the exact scores
    decide, and who is level on those too shares the place. place 0: no game of theirs has a result yet."""
    mine, all_ = of.get(player, (0, 0, 0)), [of.get(p, (0, 0, 0)) for p in among] if among is not None else list(of.values())
    return {"points": mine[0], "exact": mine[1], "games": mine[2], "place": 1 + sum(x[:2] > mine[:2] for x in all_) if mine[2] or among is not None else 0, "of": len(all_)}


# ── Groups ──
def group(db, code: str) -> dict:
    """{code, name, people: [{n, nick, player}]}, the one who made it first; or None."""
    if not CODE.fullmatch(code or ""):
        return None

    def work(conn):
        g = conn.execute("SELECT name FROM predict_groups WHERE code = ?", (code,)).fetchone()
        return g and {"code": code, "name": g["name"], "people": [dict(r) for r in conn.execute("SELECT n, nick, player FROM predict_members WHERE code = ? ORDER BY n", (code,)).fetchall()]}
    return _run(db, work)


def groups_of(db, player: str) -> list:
    """The groups somebody is in: [{code, name, players}]."""
    rows = _run(db, lambda conn: conn.execute("""SELECT g.code, g.name, o.player FROM predict_members m JOIN predict_groups g ON g.code = m.code
                                                 JOIN predict_members o ON o.code = m.code WHERE m.player = ? ORDER BY g.made, g.code""", (player,)).fetchall())
    out = {}
    for r in rows:
        out.setdefault(r["code"], {"code": r["code"], "name": r["name"], "players": []})["players"].append(r["player"])
    return list(out.values())


def _nick(text: str) -> str:
    nick = clean_name(text, NICK)
    if len(nick) < 2:
        raise Refused("Choose a name with at least two letters.")
    return nick


def _room_for(conn, player: str):
    if conn.execute("SELECT COUNT(*) AS n FROM predict_members WHERE player = ?", (player,)).fetchone()["n"] >= MOST_GROUPS:
        raise Refused(f"You are in {MOST_GROUPS} groups already. Leave one first.")


def make_group(db, player: str, name: str, nick: str, today: date) -> str:
    """A new group with its first player. Returns its code."""
    name, nick = clean_name(name, NAME), _nick(nick)
    if len(name) < 2:
        raise Refused("Give the group a name with at least two letters.")

    def work(conn):
        _room_for(conn, player)
        code = "".join(secrets.choice(LETTERS) for _ in range(6))
        while conn.execute("SELECT 1 FROM predict_groups WHERE code = ?", (code,)).fetchone():
            code = "".join(secrets.choice(LETTERS) for _ in range(6))
        conn.execute("INSERT INTO predict_groups (code, name, made) VALUES (?,?,?)", (code, name, today.isoformat()))
        conn.execute("INSERT INTO predict_members (code, player, n, nick) VALUES (?,?,1,?)", (code, player, nick))
        return code
    return _run(db, work, write=True)


def join(db, code: str, player: str, nick: str):
    """Come into a group, or take another name in it."""
    nick = _nick(nick)

    def work(conn):
        people = conn.execute("SELECT player, n, nick FROM predict_members WHERE code = ?", (code,)).fetchall()
        inside = any(p["player"] == player for p in people)
        if any(p["nick"].casefold() == nick.casefold() and p["player"] != player for p in people):
            raise Refused("Somebody in this group has that name already. Choose another one.")
        if not inside:
            if len(people) >= MOST_PEOPLE:
                raise Refused(f"This group is full: it has {MOST_PEOPLE} people.")
            _room_for(conn, player)
        conn.execute("INSERT INTO predict_members (code, player, n, nick) VALUES (?,?,?,?) ON CONFLICT(code, player) DO UPDATE SET nick=excluded.nick",
                     (code, player, max((p["n"] for p in people), default=0) + 1, nick))
    _run(db, work, write=True)


def _out(conn, code: str, player: str):
    conn.execute("DELETE FROM predict_members WHERE code = ? AND player = ?", (code, player))
    if not conn.execute("SELECT 1 FROM predict_members WHERE code = ?", (code,)).fetchone():
        conn.execute("DELETE FROM predict_groups WHERE code = ?", (code,))


def leave(db, code: str, player: str):
    """Go out of a group. The last one closes it; when the one who made it goes, the next in line looks after it."""
    _run(db, lambda conn: _out(conn, code, player), write=True)


def said_in(db, players: list, which: list) -> list:
    """[{game, player, said, points}]: what these players predicted for these games."""
    if not players or not which:
        return []
    marks = lambda x: ",".join("?" * len(x))  # noqa: E731
    rows = _run(db, lambda conn: conn.execute(f"SELECT game, player, home, away, points FROM predictions WHERE game IN ({marks(which)}) AND player IN ({marks(players)})", (*which, *players)).fetchall())
    return [{"game": r["game"], "player": r["player"], "said": (r["home"], r["away"]), "points": r["points"]} for r in rows]


# ── Going ──
def forget(db, player: str):
    """Everything of a player: the predictions, the points and the names in groups."""
    def work(conn):
        for r in conn.execute("SELECT code FROM predict_members WHERE player = ?", (player,)).fetchall():
            _out(conn, r["code"], player)
        conn.execute("DELETE FROM predictions WHERE player = ?", (player,))
    _run(db, work, write=True)
    with _lock:
        _tables.clear()


def tidy(db, today: date, busy=()) -> int:
    """Games go KEEP_DAYS after their day with everything predicted for them, and so do groups in which nobody predicted
    anything for so long. busy: who plays the other game of the groups (fantasy.py). Returns how many games went."""
    before = (today - timedelta(days=KEEP_DAYS)).isoformat()
    old = [game for game, g in games(db).items() if g["start"][:10] < before]

    def work(conn):
        for game in old:
            conn.execute("DELETE FROM predictions WHERE game = ?", (game,))
            conn.execute("DELETE FROM predict_games WHERE game = ?", (game,))
        for r in conn.execute("""SELECT code FROM predict_groups WHERE made < ? AND code NOT IN
                                 (SELECT m.code FROM predict_members m JOIN predictions p ON p.player = m.player)""", (before,)).fetchall():
            if any(p["player"] in busy for p in conn.execute("SELECT player FROM predict_members WHERE code = ?", (r["code"],)).fetchall()):
                continue
            conn.execute("DELETE FROM predict_members WHERE code = ?", (r["code"],))
            conn.execute("DELETE FROM predict_groups WHERE code = ?", (r["code"],))
    _run(db, work, write=True)
    with _lock:
        for game in old:
            _games.pop(game, None)
    return len(old)


def to_settle(db, now: datetime) -> dict:
    """The games to come, which can get another day, and those of the last CORRECTED days."""
    first = (now - timedelta(days=CORRECTED)).isoformat()
    return {game: g for game, g in games(db).items() if g["start"] >= first}
