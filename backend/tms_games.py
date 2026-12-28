"""
tms_games.py: one of Kenya's games in full: who scored and how, the cards, the shoot-out, who played, the coaches and the umpires.

All of it is on the game's own page at FIH's match system (tms_pages.match()) and is kept in the table tms_games, under the number
the game has there.
  - The past: 185 games have such a page (past_data/kenya.json: `fih`): all since 2013, and the Olympic Games of 1984 and 1988. Each
    is read once and then kept: one a minute until all are here, and at once when a fan opens one that is not here yet.
  - New games are read by tms_feed.py, from an hour before the start until every goal has its scorer.

A page of a past game is only kept when it is the game we mean: the same two teams and the same score. Of two games of 1984 FIH has
the line-ups but not the result (0-0, and no goals); of those the line-ups, cards and umpires are kept.
TMS_FEED_ENABLED=0 switches this off too; what is kept still shows.
"""
import json
import logging
import os
import threading
import time
from datetime import datetime

import tms_pages

log = logging.getLogger("tms_games")
KENYA = "Kenya"
IN_MEMORY = 120
AGAIN = 10 * 60  # seconds until a page that failed is tried again

STATUS = {"kept": None, "last_ok": None, "last_error": ""}
KENYANS = set()  # the numbers at FIH of Kenyans among the officials of the games read since the server started, for officials.py
_kept = {}    # {number: what is kept of the game, {} for nothing}
_later = {}   # {number: when to try a page again that failed}
_known = None  # the numbers in the table
_one = threading.Lock()  # one page at a time
_start = time.time() + 120  # the past is not read in the first two minutes, while everything else starts up


def _ensure(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS tms_games (number INTEGER PRIMARY KEY, data_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.commit()


def _numbers(db) -> set:
    global _known
    if _known is None:
        conn = db.get_connection()
        try:
            _ensure(conn)
            _known = {r["number"] for r in conn.execute("SELECT number FROM tms_games").fetchall()}
        finally:
            conn.close()
        STATUS["kept"] = len(_known)
    return _known


def load(db, number) -> dict:
    """What is kept of a game, as tms_pages.match() gives it; {} when nothing is."""
    number = int(number)
    if number not in _numbers(db):
        return {}
    if number not in _kept:
        conn = db.get_connection()
        try:
            row = conn.execute("SELECT data_json FROM tms_games WHERE number = ?", (number,)).fetchone()
        finally:
            conn.close()
        while len(_kept) >= IN_MEMORY:
            _kept.pop(next(iter(_kept)), None)
        _kept[number] = json.loads(row["data_json"]) if row else {}
    return _kept[number]


def keep(db, number, sheet: dict):
    number = int(number)
    KENYANS.update(o["id"] for o in (sheet or {}).get("officials") or [] if o.get("country") == KENYA and o.get("id"))
    if not sheet or load(db, number) == sheet:
        return
    conn = db.get_connection()
    try:
        _ensure(conn)
        conn.execute("""INSERT INTO tms_games (number, data_json, updated_at) VALUES (?,?,?)
                        ON CONFLICT(number) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at""",
                     (number, json.dumps(sheet, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")))
        conn.commit()
    finally:
        conn.close()
    _kept.pop(number, None)
    _numbers(db).add(number)
    STATUS.update(kept=len(_numbers(db)), last_ok=datetime.now().isoformat(timespec="seconds"))


def checked(sheet: dict, game: dict) -> dict:
    """The page of a past game if it is this game (as kenya.py has it: opp, for, against); {} if not."""
    if not sheet or {sheet["home"], sheet["away"]} != {KENYA, game["opp"]} or not sheet["lineups"]:
        return {}
    score = [game["for"], game["against"]] if sheet["home"] == KENYA else [game["against"], game["for"]]
    if sheet["score"] == score:
        return sheet
    return {} if any(e["kind"] == "goal" for e in sheet["events"]) else {**sheet, "score": None, "so": None}


def _off() -> bool:
    return os.environ.get("TMS_FEED_ENABLED", "1") == "0"


def read(db, number: int, game: dict, get=tms_pages.get, clock=time.time) -> bool:
    """Read the page of one past game and keep it."""
    try:
        sheet = checked(tms_pages.match(get(f"/matches/{number}")), game)
        if not sheet:
            raise ValueError("not the game it should be")
        keep(db, number, sheet)
        return True
    except Exception as e:  # noqa: BLE001: the network, or a page that is not what it was
        _later[number] = clock() + (AGAIN if not isinstance(e, ValueError) else 36 * AGAIN)
        STATUS["last_error"] = f"Game {number}: {type(e).__name__}: {str(e)[:120]}"
        log.warning("FIH's page of game %s: %s", number, STATUS["last_error"])
        return False


def sheet(db, number: int, game: dict, get=None, clock=time.time) -> dict:
    """What there is to know about one game. A past one that is not here yet is read now; {} when that does not work out."""
    found = load(db, number)
    if found or _off() or game.get("id") or game.get("for") is None or clock() < _later.get(number, 0):
        return found  # a game of the app's own tournaments is read by tms_feed.py
    if not _one.acquire(timeout=6):
        return {}
    try:
        if not load(db, number) and clock() >= _later.get(number, 0):
            read(db, number, game, get or (lambda path: tms_pages.get(path, timeout=6)), clock)
    finally:
        _one.release()
    return load(db, number)


def fill(db, past: dict, get=tms_pages.get, clock=time.time) -> int:
    """Called every minute: reads the page of one past game that is not here yet, the newest first. past: {number: game}. Returns how many
    are missing."""
    missing = sorted(set(past) - _numbers(db), reverse=True)
    due = next((n for n in missing if clock() >= max(_start, _later.get(n, 0))), None)
    if due is not None and not _off() and _one.acquire(blocking=False):
        try:
            read(db, due, past[due], get, clock)
        finally:
            _one.release()
    return len(missing)
