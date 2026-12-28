"""
tms_new.py: tournaments and test matches of Kenya's national teams that the app does not have yet, found on FIH's match system.

Once a day the newest competitions there are looked through, and those that are on (tms.fih.ch/competitions). One with Kenya among its
teams is added to the app's tournaments, the men's and the women's together, under a plain name. From then on tms_feed.py fills in its
fixtures, live scores, squads, line-ups and places.

  - National teams only: seniors, under 21 and under 18, eleven-a-side and Hockey5s. No clubs, no masters, no indoor hockey.
  - Nothing that is over.
  - A tournament that is in the app already, typed in or from a poster, is recognised by its days, kind and name. It only gets its number.
  - What was added once is never added again, not even when an admin has deleted it since.
  - One page a minute, about fifteen a day.
TMS_FEED_ENABLED=0 switches this off too.
"""
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone

import kenya
import tms_feed
import tms_pages
import tournaments as tn

log = logging.getLogger("tms_new")
DAY = 24 * 3600
LISTS = ("/competitions?view=upcoming", "/competitions", "/competitions?view=all")
_KIND = re.compile(r"(?:Senior|Under (\d\d)) (Mens|Womens) (Outdoor|Hockey5s)", re.I)
_CLUBS = re.compile(r"\bclubs?\b", re.I)
_COMMON = {"hockey", "hockey5s", "fih", "cup", "the", "of", "in", "and", "international", "tournament", "v", "matches", "u21", "u18"}

STATUS = {"last_look": None, "looked_at": 0, "added": [], "last_error": ""}
_queue = None  # the pages still to be read in this look; None between two looks
_next = time.time() + 300  # when the next look starts
_decided = None  # {competition: the tournament of ours it belongs to}


def _ensure(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS tms_competitions (number INTEGER PRIMARY KEY, tournament_id TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.commit()


def decided(db) -> dict:
    global _decided
    if _decided is None:
        conn = db.get_connection()
        try:
            _ensure(conn)
            _decided = {r["number"]: r["tournament_id"] for r in conn.execute("SELECT number, tournament_id FROM tms_competitions").fetchall()}
        finally:
            conn.close()
    return _decided


def _decide(db, number: int, tid: str):
    known = decided(db)
    conn = db.get_connection()
    try:
        conn.execute("INSERT INTO tms_competitions (number, tournament_id, created_at) VALUES (?,?,?) ON CONFLICT(number) DO NOTHING", (number, tid, datetime.now().isoformat(timespec="seconds")))
        conn.commit()
    finally:
        conn.close()
    known[number] = tid


def kind(raw: str) -> dict:
    """"Under 21 Womens Outdoor" -> {side: "women", age: "-u21", five: False}; {} for what the app has no place for."""
    m = _KIND.fullmatch(raw.strip())
    if not m or m[1] and int(m[1]) > 23:
        return {}
    return {"side": "women" if m[2].lower() == "womens" else "men", "age": "" if not m[1] else "-u18" if int(m[1]) <= 18 else "-u21", "five": m[3].lower() == "hockey5s"}


def title(name: str, start: str, k: dict) -> str:
    """"Africa Cup of Nations (M) - 2027" -> "Africa Cup of Nations 2027", the same for the men's and the women's. The age group and
    Hockey5s are put in when the name does not say so, because the app goes by the name (kenya.age, kenya.is_five)."""
    s = re.sub(r"\[[^\]]*\]|\((?:M|W|U\d\d[MW]?|Men|Women|Boys|Girls|[A-Z]{3})\)", " ", name)
    s = re.sub(r"\b(?:Men|Women|Boys|Girls)(?:['’]?s)?\b", " ", s, flags=re.I)
    s = re.sub(r"\bHockey ?5 ?s\b", "Hockey5s", s, flags=re.I)
    s = re.sub(r"\b([A-Z]{3}) v ([A-Z]{3})\b", lambda m: f"{tms_pages.country(m[1])} v {tms_pages.country(m[2])}", s)
    s = re.sub(r"\s+[-–:,]\s+(?=20\d\d)", " ", " ".join(s.split()))
    s = re.sub(r"\s+[-–:]\s+\D+$|[\s:,–-]+$", "", s)  # "African Games 2023 - Accra , Ghana"
    s = re.sub(r"^\d{1,2}(?:st|nd|rd|th)\s+", "", s)
    s = re.sub(r"^(20\d\d(?:[-/]\d\d)?)\s+(.+)$", r"\2 \1", s)
    s = re.sub(r"^test match(?:es)? (.+ v .+?)(?= 20\d\d|$)", r"\1 Test Matches", s, flags=re.I)
    if not re.search(r"\b20\d\d", s):
        s = f"{s} {start[:4]}"
    plain = re.sub(r"\bhockey ", "", s, flags=re.I).lower()
    major = "" if re.search(r"qualif|road|test match|play-?off", s, re.I) else next((m for m in sorted(kenya.MAJOR, key=len, reverse=True) if m.lower() in plain), "")
    if major:  # "FIH Hockey5s World Cup Oman 2028": without the sponsor and the host, as the app has it
        s = f"{major} {re.findall(r'20[0-9][0-9]', s)[-1]}"
    year = re.search(r"\s*\b20\d\d\S*$", s)
    body, year = (s[:year.start()], year[0]) if year else (s, "")
    if k["age"] and kenya.age(s) != k["age"]:
        body += f" {k['age'][1:].upper()}"
    if k["five"] and not kenya.is_five(s):
        body += " Hockey5s"
    return " ".join(f"{body}{year}".split())[:120]


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z]+\d*[a-z]*", s.lower()) if w not in _COMMON}


def _same(t: dict, c: dict, k: dict, name: str) -> bool:
    """Is this tournament of ours that competition? The same kind, a start within five days, and half of the words in common."""
    if not t.get("start_date") or kenya.age(t["name"]) != k["age"] or kenya.is_five(t["name"]) != k["five"]:
        return False
    apart = abs((datetime.strptime(t["start_date"], "%Y-%m-%d") - datetime.strptime(c["start"], "%Y-%m-%d")).days)
    ours, theirs = _words(t["name"]), _words(name)
    return apart <= 5 and len(ours & theirs) * 2 >= max(1, min(len(ours), len(theirs)))


def place_name(s: str) -> str:
    """"Randburg (RSA)" -> "Randburg, South Africa", "PRETORIA" -> "Pretoria"."""
    s = re.sub(r"\s*\(([A-Z]{3})\)", lambda m: f", {tms_pages.country(m[1])}", s)
    s = re.sub(r"\s*,\s*", ", ", s).strip(" ,")
    return (s.title() if s.isupper() and len(s) > 3 else s)[:100]


def take(db, c: dict, k: dict, teams: list) -> str:
    """A competition with Kenya in it: find the tournament of ours it is, or add one. Returns the tournament's name when it is new."""
    name, side, number = title(c["name"], c["start"], k), k["side"], c["number"]
    line = f"Teams — {side.capitalize()}: {', '.join(sorted(teams))}"
    for t in db.load_tournaments():
        if _same(t, c, k, name) and tms_feed.links(db, t["id"]).get(side) in (None, number):
            _decide(db, number, t["id"])
            tms_feed.link(db, t["id"], side, number)
            if t["id"] in {x["id"] for x in STATUS["added"]}:  # the other half of one that was added in this look
                db.save_tournament({**t, "description": f"{t.get('description') or ''}\n{line}".strip()})
            log.info("%s is at FIH as competition %s", t["name"], number)
            return ""
    tid = tn.slugify(name)
    if db.get_tournament(tid):
        tid = f"{tid}-{number}"
    _decide(db, number, tid)
    tms_feed.forget(db, tid)
    db.save_tournament({"id": tid, "name": name, "start_date": c["start"], "end_date": c["end"] or c["start"], "venue": place_name(c["place"]), "status": "upcoming",
                        "description": f"Fixtures, scores and line-ups come from FIH, the world hockey federation.\n{line}"})
    tms_feed.link(db, tid, side, number)
    STATUS["added"] = [*STATUS["added"], {"id": tid, "name": name, "number": number, "at": datetime.now().isoformat(timespec="seconds")}][-10:]
    log.info("New: %s, competition %s at FIH", name, number)
    return name


def look(db, get=tms_pages.get, clock=time.time, today: str = "") -> bool:
    """Called every minute; reads one page. Once a day a look begins: first the lists, then the teams of every competition that could be
    one of Kenya's. Returns whether a page was read."""
    global _queue, _next
    if os.environ.get("TMS_FEED_ENABLED", "1") == "0":
        return False
    if _queue is None:
        if clock() < _next:
            return False
        _next, _queue = clock() + DAY, [(path, None) for path in LISTS]
        STATUS.update(looked_at=0, last_error="")
    today = today or datetime.now(timezone(timedelta(hours=3))).strftime("%Y-%m-%d")
    path, c = _queue.pop(0)
    try:
        if c is None:
            waiting = {x["number"] for _, x in _queue if x}
            for x in tms_pages.listed(get(path)):
                k = kind(x["type"])
                if k and x["start"] and x["end"] >= today and x["number"] not in decided(db) and x["number"] not in waiting and not _CLUBS.search(x["name"]):
                    _queue.append((f"/competitions/{x['number']}/teams", {**x, "kind": k}))
                    waiting.add(x["number"])
        else:
            teams = tms_pages.teams(get(path))
            STATUS["looked_at"] += 1
            if kenya.KENYA in teams:
                take(db, c, c["kind"], teams)
    except Exception as e:  # noqa: BLE001: the network, or a page that is not what it was; tomorrow is another day
        STATUS["last_error"] = f"{path}: {type(e).__name__}: {str(e)[:120]}"
        log.warning("Looking for new tournaments: %s", STATUS["last_error"])
    if not _queue:
        _queue = None
        STATUS["last_look"] = datetime.now().isoformat(timespec="seconds")
    return True


def look_now():
    """The next call of look() begins a new look."""
    global _next
    _next = 0.0
