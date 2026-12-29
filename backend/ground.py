"""
ground.py: live scores from the ground.

KHU's website shows a score hours after the game. So the admin gives somebody at the game a link for that one game. On the
phone it opens a page (Ground.jsx) for the goals, the cards and the quarters. What is entered there shows in the app at once,
as a game that is on, with alerts. At full time it becomes a result entered by hand, which stays until KHU has the game.

The link is the key: 144 random bits, good for one game until the day after it, and it can be taken back. Only its
fingerprint is kept. The page sends small steps ("goal for the home side, 12 seconds ago"), each with a number the phone made
up. So a step that arrives twice counts once, a phone without a connection sends them later, and two phones at the same
game do not undo each other's work.

Everything here is worked out from the game's record and the time it is given, always Kenya's (clock()). main.py has the
addresses and the alerts.
"""
import hashlib
import json
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone

EAT = timezone(timedelta(hours=3))
QUARTER = 15  # minutes
PHASES = ("Q1", "E1", "Q2", "HT", "Q3", "E3", "Q4", "SO", "FT")  # E1 and E3: the short breaks; SO: the shoot-out of a play-off game
CARDS = ("green", "yellow", "red")
HOW = ("FG", "PC", "PS")  # field goal, penalty corner, penalty stroke
QUIET = timedelta(minutes=40)  # nothing heard for that long: the game is not shown as live any more
LONGEST = timedelta(hours=4)
KEEP_DAYS = 60
MOST_EVENTS, MOST_STEPS = 90, 600

_lock = threading.RLock()
_kept = None  # {key: record}, read from the database once
_seen = {}    # {key: when its page last asked for something}


def clock() -> datetime:
    return datetime.now(EAT)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


_time = datetime.fromisoformat


# ── The record of a game ──
def _open(db):
    conn = db.get_connection()
    conn.execute("CREATE TABLE IF NOT EXISTS ground_games (match_key TEXT PRIMARY KEY, link TEXT NOT NULL, data TEXT NOT NULL, updated_at TEXT NOT NULL)")
    return conn


def games(db) -> dict:
    """{key: record} of all games somebody has a link or a video for. A record is never changed, only replaced: see save()."""
    global _kept
    with _lock:
        if _kept is None:
            conn = _open(db)
            try:
                _kept = {r["match_key"]: json.loads(r["data"]) for r in conn.execute("SELECT match_key, data FROM ground_games").fetchall()}
                conn.commit()
            finally:
                conn.close()
        return dict(_kept)


def save(db, rec: dict) -> dict:
    with _lock:
        games(db)
        conn = _open(db)
        try:
            conn.execute("""INSERT INTO ground_games (match_key, link, data, updated_at) VALUES (?,?,?,?)
                            ON CONFLICT(match_key) DO UPDATE SET link=excluded.link, data=excluded.data, updated_at=excluded.updated_at""",
                         (rec["key"], rec["link"], json.dumps(rec), rec["changed"]))
            conn.commit()
        finally:
            conn.close()
        _kept[rec["key"]] = rec
    return rec


def tidy(db, now: datetime) -> int:
    """Forget games that are long over."""
    before = _iso(now - timedelta(days=KEEP_DAYS))
    with _lock:
        old = [k for k, r in games(db).items() if r["changed"] < before and r["until"] < before]
        conn = _open(db)
        try:
            for k in old:
                conn.execute("DELETE FROM ground_games WHERE match_key = ?", (k,))
                _kept.pop(k, None)
            conn.commit()
        finally:
            conn.close()
    return len(old)


GAME = ("league", "league_short", "home_team", "away_team", "home_team_url", "away_team_url", "home_logo_url", "away_logo_url", "date", "venue",
        "match_url", "matchday", "playoff")


def _blank() -> dict:
    return {"phase": "", "since": "", "starts": {}, "scored": "", "events": [], "done": []}


def new(key: str, game: dict, now: datetime) -> dict:
    game = {**game, "match_url": game["match_url"] if (game.get("match_url") or "").startswith("http") else ""}  # our own page of it is no part of the record
    return {"key": key, "game": {f: game.get(f) or "" for f in GAME}, "link": "", "until": "", "by": "", "video": "", **_blank(), "changed": _iso(now)}


def _mark(token: str) -> str:
    return hashlib.sha256(f"ground|{token}".encode()).hexdigest()


def give_link(rec: dict, by: str, start: datetime, now: datetime) -> tuple:
    """(record, token): a new link for this game. One given before stops working; what was entered with it stays."""
    token = secrets.token_urlsafe(18)
    return {**rec, "link": _mark(token), "until": _iso(max(start + timedelta(hours=24), now + timedelta(hours=6))), "by": by, "changed": _iso(now)}, token


def take_back(rec: dict, now: datetime) -> dict:
    """The link stops working. A game that is not over loses what was entered: it is a game to come again."""
    return {**rec, "link": "", "until": "", **({} if rec["phase"] == "FT" else _blank()), "changed": _iso(now)}


def find(db, token: str, now: datetime):
    """The game a link is for, or None: wrong, taken back or too old."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token or ""):
        return None
    mark = _mark(token)
    rec = next((r for r in games(db).values() if r["link"] and secrets.compare_digest(r["link"], mark)), None)
    if not rec or rec["until"] < _iso(now):
        return None
    _seen[rec["key"]] = now
    return rec


# ── What is entered ──
def _name(value) -> str:
    return " ".join(re.sub(r"[\x00-\x1f\x7f<>]+", " ", str(value or "")).split())[:60]


def minute(rec: dict, at: datetime):
    """The minute of the game, 1 to 60, or None between the quarters. A quarter that runs over stays on its last one."""
    if not rec["phase"].startswith("Q"):
        return None
    gone = int((at - _time(rec["since"])).total_seconds() // 60)
    return (int(rec["phase"][1]) - 1) * QUARTER + min(max(gone, 0), QUARTER - 1) + 1


def score(rec: dict, what: str = "goal") -> tuple:
    """(home, away): the goals, or with "so" those of the shoot-out."""
    return tuple(sum(1 for e in rec["events"] if e["what"] == what and e["team"] == side) for side in ("home", "away"))


def shootout(rec: dict) -> dict:
    home, away = score(rec, "so")
    return {"home_so": home, "away_so": away} if "SO" in rec["starts"] and (rec["phase"] == "SO" or home or away) else {}


def step(rec: dict, s: dict, now: datetime) -> dict:
    """The record after one step. s: {id, do, ago (seconds), …}. A step that makes no sense any more, such as a name for a goal
    taken out on another phone, changes nothing; one that never makes sense raises ValueError."""
    sid, do = s.get("id"), s.get("do")
    if not isinstance(sid, str) or not re.fullmatch(r"[a-z0-9]{6,24}", sid):
        raise ValueError("A step needs its number.")
    if sid in rec["done"]:
        return rec
    ago = s.get("ago") or 0
    if isinstance(ago, bool) or not isinstance(ago, (int, float)) or not 0 <= ago <= 24 * 3600:
        raise ValueError("Bad time.")
    at = now - timedelta(seconds=ago)
    rec = {**rec, "events": [dict(e) for e in rec["events"]], "done": [*rec["done"][-MOST_STEPS:], sid], "changed": _iso(now)}
    followers_hear = do in ("phase", "goal", "remove", "so")
    if do == "phase":
        to = s.get("to")
        if to == "" and not rec["events"]:  # started by mistake
            rec.update(phase="", since="", starts={})
            return {**rec, "scored": _iso(now)}
        if to not in PHASES or (to == "SO" and not rec["game"].get("playoff")):
            raise ValueError("Unknown part of the game.")
        since = rec["starts"].get(to) if s.get("back") else None  # "End Q1" was a slip: its clock goes on as if nothing had happened
        rec.update(phase=to, since=since or _iso(at), starts={**rec["starts"], to: since or _iso(at)})
    elif do == "clock":  # a minute more or less
        if rec["phase"].startswith("Q") and s.get("by") in (1, -1):
            rec["since"] = _iso(min(_time(rec["since"]) - timedelta(minutes=s["by"]), now))
            rec["starts"] = {**rec["starts"], rec["phase"]: rec["since"]}
    elif do == "so":  # a goal in the shoot-out
        if s.get("team") not in ("home", "away") or rec["phase"] != "SO":
            raise ValueError("Which side, or no shoot-out?")
        if len(rec["events"]) < MOST_EVENTS:
            rec["events"].append({"id": sid, "what": "so", "team": s["team"], "name": "", "minute": None, "how": "", "phase": "SO"})
    elif do in ("goal", "card"):
        if s.get("team") not in ("home", "away") or (do == "card" and s.get("card") not in CARDS):
            raise ValueError("Which side, or which card?")
        if not rec["phase"]:
            raise ValueError("The game has not started.")
        if len(rec["events"]) < MOST_EVENTS:
            rec["events"].append({"id": sid, "what": "goal" if do == "goal" else s["card"], "team": s["team"], "name": "", "minute": minute(rec, at), "how": "", "phase": rec["phase"]})
    elif do == "edit":
        e = next((e for e in rec["events"] if e["id"] == s.get("event")), None)
        if e and "name" in s:
            e["name"] = _name(s["name"])
        if e and "how" in s and e["what"] == "goal":
            e["how"] = s["how"] if s["how"] in HOW else ""
        if e and "minute" in s:
            m = s["minute"]
            e["minute"] = m if type(m) is int and 1 <= m <= 4 * QUARTER else None
    elif do == "remove":
        rec["events"] = [e for e in rec["events"] if e["id"] != s.get("event")]
    else:
        raise ValueError("Unknown step.")
    if followers_hear:
        rec["scored"] = _iso(now)
    return rec


# ── What the app shows ──
def is_on(rec: dict, now: datetime) -> bool:
    if rec["phase"] in ("", "FT"):
        return False
    heard = max(_time(rec["changed"]), _seen.get(rec["key"]) or _time(rec["changed"]))
    return now - heard <= QUIET and now - min(_time(t) for t in rec["starts"].values()) <= LONGEST


def _entries(rec: dict, named: bool) -> dict:
    """Goals and cards as the app's lists have them; named: only those with a name, which is all a result keeps."""
    got = [e for e in rec["events"] if e["name"] or not named]
    return {"scorers": [{"team": e["team"], "player_name": e["name"], "minute": e["minute"], **({"how": e["how"]} if e["how"] else {})} for e in got if e["what"] == "goal"],
            "cards": [{"team": e["team"], "player_name": e["name"], "card_type": e["what"], "minute": e["minute"]} for e in got if e["what"] in CARDS]}


def as_live(rec: dict) -> dict:
    home, away = score(rec)
    return {**rec["game"], "state": "LIVE", "home_score": home, "away_score": away, "source": "ground", "scorers_from": "", **_entries(rec, False), **shootout(rec),
            "clock": {"phase": rec["phase"], "since": int(_time(rec["since"]).timestamp())}}


FROM_HERE = "From the ground"  # how the name behind such a result begins


def as_result(rec: dict, date: str) -> dict:
    """The game once it is over, as a result entered by hand. date: "2027-01-16 10:00", as those have it."""
    home, away = score(rec)
    return {**rec["game"], "home_logo_url": "", "away_logo_url": "", "date": date, "state": "FT", "home_score": home, "away_score": away, "source": "manual",
            "entered_by": f"{FROM_HERE} (link by {rec['by'] or 'the admin'})", **_entries(rec, True), **shootout(rec)}


_PERSON = re.compile(r"[^\W\d_]+(?:(?:[ '’-]|\. ?)[^\W\d_]+){0,4}\.?")
_SITE = re.compile(r"[^\W\d_]{2}\.[^\W\d_]")  # "prize.example"; "J.K. Otieno" is a name


def _said(name: str) -> str:
    """A name typed at the ground, if it can go out in an alert: a link in wrong hands must not send a web address or a
    phone number to every phone that follows the club."""
    return name if len(name) <= 40 and _PERSON.fullmatch(name) and not _SITE.search(name) else ""


def last_goal(rec: dict) -> str:
    """For an alert: "Moses Ademba, Q3 38'"."""
    e = next((e for e in reversed(rec["events"]) if e["what"] == "goal"), None)
    return ", ".join(x for x in (_said(e["name"]), f"{e['phase']} {e['minute']}'" if e["minute"] else "") if x) if e else ""


def lay_over(data: dict, recs, key_of, now: datetime) -> bool:
    """Put the games that are on into the lists of a snapshot (its lists are replaced, not changed): such a game is live and
    no fixture; one that has gone quiet, or whose link was taken back, is a fixture again. A final score, KHU's or one
    entered by hand, always wins. The address of a game's video goes with it wherever it is. True when something changed."""
    lists = {b: [(key_of(m), m) for m in data.get(b) or []] for b in ("fixtures", "results", "live")}
    changed = False
    for rec in recs:
        page = rec["game"]["match_url"]

        def same(x, key=rec["key"], page=page):
            return x[0] == key or bool(page and x[1].get("match_url") == page)

        over = any(same(x) and x[1].get("home_score") is not None for x in lists["results"])
        now_there = [x for x in lists["live"] if same(x)]
        mine = [x for x in now_there if x[1].get("source") == "ground"]
        if is_on(rec, now) and not over:
            live = {**as_live(rec), **({"video": rec["video"]} if rec["video"] else {})}
            if [x[1] for x in now_there] != [live] or any(same(x) for x in lists["fixtures"]):
                lists["fixtures"] = [x for x in lists["fixtures"] if not same(x)]
                lists["live"] = [x for x in lists["live"] if not same(x)] + [(rec["key"], live)]
                changed = True
        elif mine:
            lists["live"] = [x for x in lists["live"] if x not in mine]
            if not over and not rec["game"].get("playoff") and not any(same(x) for b in ("fixtures", "live") for x in lists[b]):  # playoffs.py has those
                lists["fixtures"].append((rec["key"], {**rec["game"], "state": "NS", "home_score": None, "away_score": None}))
            changed = True
        for some in lists.values():
            for i, x in enumerate(some):
                if same(x) and (x[1].get("video") or "") != rec["video"]:
                    some[i] = (x[0], {**{k: v for k, v in x[1].items() if k != "video"}, **({"video": rec["video"]} if rec["video"] else {})})
                    changed = True
    if changed:
        data.update({b: [m for _, m in v] for b, v in lists.items()})
    return changed


def video_of(text: str):
    """The address of a live stream as it is kept: YouTube or Facebook only. "" for none, None for anything else."""
    text = (text or "").strip()
    if not text:
        return ""
    m = re.fullmatch(r"(?:https?://)?(?:www\.|m\.)?(?:youtube\.com/(?:watch\?(?:[^#\s]*&)?v=|live/|embed/|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})(?:[?&#/]\S*)?", text)
    if m:
        return f"https://www.youtube.com/watch?v={m.group(1)}"
    # Of what follows the "?" only the video's own number stays: facebook.com/l.php?u=… leads on to any other website.
    m = re.fullmatch(r"(?:https?://)?((?:(?:www\.|m\.|web\.)?facebook\.com|fb\.watch)/[A-Za-z0-9._/-]{3,200})(?:\?([A-Za-z0-9._=&%-]{0,300}))?", text)
    if not m or re.search(r"/(?:l|sharer|login)\.php|/(?:flx|dialog|login|sharer|plugins)(?:/|$)", m[1], re.I):
        return None
    kept = [x for x in (m[2] or "").split("&") if re.fullmatch(r"(?:v|id|fbid|story_fbid)=[A-Za-z0-9._-]+", x)]
    return f"https://{m[1]}" + (f"?{'&'.join(kept)}" if kept else "")
