"""
fan_votes.py: "Who will win?", asked about a game from two weeks before it until it starts.

One phone, one vote, and it can be changed until the start. For that the phone makes up a random number once and sends it along
with each vote. It is saved mixed with the game and scrambled, so the table does not show which votes came from one phone, or
whose they are. KEEP_DAYS after a vote its row goes, and only the game's totals are left.

It is a bit of fun among fans: it decides nothing, and no page may show it as the opinion of KHU or as odds.
"""
import hashlib
import threading
from datetime import date, datetime, timedelta

ANSWERS = ("home", "draw", "away")
OPEN_DAYS, KEEP_DAYS = 14, 45
MANY = 5000  # games of which the counts are kept in memory

_lock = threading.Lock()
_kept = {}  # {game: {home, draw, away}}
_ready = False  # the tables are there


def is_open(start: datetime, timed: bool, now: datetime, days: int = OPEN_DAYS) -> bool:
    """Can one still vote? A game of which only the day is known closes at the midnight before it."""
    return start > datetime.min and now < (start if timed else datetime.combine(start.date(), datetime.min.time())) <= now + timedelta(days=days)


def _open(db):
    global _ready
    conn = db.get_connection()
    if not _ready:
        conn.execute("CREATE TABLE IF NOT EXISTS fan_votes (game TEXT NOT NULL, voter TEXT NOT NULL, answer TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY (game, voter))")
        conn.execute("CREATE TABLE IF NOT EXISTS fan_vote_totals (game TEXT PRIMARY KEY, home INTEGER NOT NULL, draw INTEGER NOT NULL, away INTEGER NOT NULL)")
        conn.commit()
        _ready = True
    return conn


def _count(conn, game: str) -> dict:
    out = dict.fromkeys(ANSWERS, 0)
    old = conn.execute("SELECT home, draw, away FROM fan_vote_totals WHERE game = ?", (game,)).fetchone()
    for r in conn.execute("SELECT answer, COUNT(*) AS n FROM fan_votes WHERE game = ? GROUP BY answer", (game,)).fetchall():
        out[r["answer"]] = r["n"]
    out = {a: n + (old[a] if old else 0) for a, n in out.items()}
    if len(_kept) >= MANY:
        _kept.clear()
    _kept[game] = out
    return dict(out)


def counts(db, game: str) -> dict:
    """The votes for a game so far: {home, draw, away}."""
    with _lock:
        if game not in _kept:
            conn = _open(db)
            try:
                return _count(conn, game)
            finally:
                conn.close()
        return dict(_kept[game])


def vote(db, game: str, voter: str, answer: str, today: date) -> dict:
    """Count this phone's vote, in place of the one it gave before. Returns the counts."""
    who = hashlib.sha256(f"{game}|{voter}".encode()).hexdigest()[:32]
    with _lock:
        conn = _open(db)
        try:
            conn.execute("""INSERT INTO fan_votes (game, voter, answer, day) VALUES (?,?,?,?)
                            ON CONFLICT(game, voter) DO UPDATE SET answer=excluded.answer, day=excluded.day""", (game, who, answer, today.isoformat()))
            conn.commit()
            return _count(conn, game)
        finally:
            conn.close()


def tidy(db, today: date) -> int:
    """Votes older than KEEP_DAYS become a part of their game's totals, and their rows go. Returns how many games that were."""
    before = (today - timedelta(days=KEEP_DAYS)).isoformat()
    with _lock:
        conn = _open(db)
        try:
            games = {}
            for r in conn.execute("SELECT game, answer, COUNT(*) AS n FROM fan_votes WHERE day < ? GROUP BY game, answer", (before,)).fetchall():
                games.setdefault(r["game"], dict.fromkeys(ANSWERS, 0))[r["answer"]] = r["n"]
            for game, n in games.items():
                conn.execute("""INSERT INTO fan_vote_totals (game, home, draw, away) VALUES (?,?,?,?) ON CONFLICT(game) DO UPDATE SET
                                home=fan_vote_totals.home+excluded.home, draw=fan_vote_totals.draw+excluded.draw, away=fan_vote_totals.away+excluded.away""",
                             (game, n["home"], n["draw"], n["away"]))
            conn.execute("DELETE FROM fan_votes WHERE day < ?", (before,))
            conn.commit()
            return len(games)
        finally:
            conn.close()
