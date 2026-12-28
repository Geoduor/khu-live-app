"""
officials.py: Kenya's umpires and officials at international tournaments: who they are, how many internationals they umpired, and
every tournament they worked at.

From FIH's match system, where each has a page (tms.fih.ch/people/<number>). What those pages said on 28 December 2026 is in
past_data/officials.json: everybody from Kenya at the tournaments and test matches with Kenya in them, and all on FIH's list of active
umpires of 24 December 2026 (`panel`). From then on one page is read every three hours, the one that was read longest ago, so a new
tournament shows within a few days. A Kenyan who is new among the officials of a game (tms_games.py) comes in by themselves.
`not_kenyan` in the file: 22402 stands under Kenya at the Africa Cup of 2013, but the page is that of South Africa's physiotherapist.

An "international" is a game between two senior eleven-a-side teams. TMS_FEED_ENABLED=0 switches the reading off.
"""
import functools
import json
import logging
import os
import time
from datetime import datetime

import kenya
import tms_new
import tms_pages

log = logging.getLogger("officials")
FILE = os.path.join(os.path.dirname(__file__), "past_data", "officials.json")
EVERY = 3 * 3600

STATUS = {"people": None, "last_ok": None, "last_error": ""}
_now = {}  # {number: what is shown}; empty until it is needed
_read_at = {}  # {number: when the page was read, as ISO time}
_next = time.time() + 900


@functools.lru_cache(maxsize=1)
def _file() -> dict:
    with open(FILE, encoding="utf-8") as f:
        return json.load(f)


def _ensure(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS tms_people (number INTEGER PRIMARY KEY, data_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.commit()


def _from_file() -> dict:
    """{number: {name, jobs, totals}} as tms_pages.official() gives it, but with the app's names of the tournaments."""
    d, out = _file(), {}
    for p in d["people"]:
        out[p["id"]] = {"name": p["name"], "totals": p["totals"], "jobs": [{"number": n, **{k: v for k, v in d["competitions"][str(n)].items() if k != "side"}, "role": role, "games": games} for n, role, *games in p["jobs"]]}
    return out


def _load(db) -> dict:
    if not _now:
        _now.update(_from_file())
        _read_at.update({n: _file()["read"] for n in _now})
        conn = db.get_connection()
        try:
            _ensure(conn)
            for r in conn.execute("SELECT number, data_json, updated_at FROM tms_people").fetchall():
                _now[r["number"]], _read_at[r["number"]] = json.loads(r["data_json"]), r["updated_at"]
        finally:
            conn.close()
        STATUS["people"] = len(_now)
    return _now


# ── keeping it up to date ────────────────────────────────────────────────────
def _named(job: dict) -> dict:
    """A tournament on a person's page, under the name and place the app has for it."""
    known = _file()["competitions"].get(str(job["number"])) or next(({k: e[k] for k in ("name", "start", "end", "place")} for e in kenya._past()["events"] if e["id"] == job["number"]), None)
    where = {k: known[k] for k in ("name", "start", "end", "place")} if known else {"name": tms_new.title(job["name"], job["start"], {"age": "", "five": False}), "start": job["start"], "end": job["end"], "place": tms_new.place_name(job["place"])}
    return {"number": job["number"], **where, "role": job["role"], "games": job["games"]}


def look(db, new=(), get=tms_pages.get, clock=time.time) -> bool:
    """Called every minute; every three hours it reads one page. new: numbers of Kenyans seen among the officials of games."""
    global _next
    if clock() < _next or os.environ.get("TMS_FEED_ENABLED", "1") == "0":
        return False
    _next = clock() + EVERY
    people = _load(db)
    number = next((n for n in sorted(new) if n not in people and n not in _read_at and n not in _file()["not_kenyan"]), None) or min(_read_at, key=_read_at.get)
    at = datetime.now().isoformat(timespec="seconds")
    _read_at[number] = at  # also when it fails, so that the others get their turn
    try:
        page = tms_pages.official(get(f"/people/{number}"))
        if not page or number in people and len(page["jobs"]) < len({j["number"] for j in people[number]["jobs"]}):
            raise ValueError("not what it was")  # nobody loses a tournament because a page came half
        jobs = [_named(j) for j in page["jobs"] if j["start"]]
        fresh = {"name": people[number]["name"] if number in people else page["name"], "jobs": jobs, "totals": page["totals"]}
        conn = db.get_connection()
        try:
            conn.execute("""INSERT INTO tms_people (number, data_json, updated_at) VALUES (?,?,?)
                            ON CONFLICT(number) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at""", (number, json.dumps(fresh, ensure_ascii=False), at))
            conn.commit()
        finally:
            conn.close()
        people[number] = fresh
        STATUS.update(people=len(people), last_ok=at, last_error="")
    except Exception as e:  # noqa: BLE001: the network, or a page that is not what it was
        STATUS["last_error"] = f"{number}: {type(e).__name__}: {str(e)[:120]}"
        log.warning("The page of an official, %s", STATUS["last_error"])
    return True


# ── what is shown ────────────────────────────────────────────────────────────
def _job(role: str, games: list) -> tuple:
    """(what they were there, in words; whether as an umpire). games: [umpire, video umpire, judge, technical officer]."""
    n = lambda k, one: f"{k} {one}{'' if k == 1 else 's'}"
    umpire, video, judge, officer = games
    if umpire or video:
        return " and ".join(x for x in (umpire and f"umpire of {n(umpire, 'game')}", video and f"video umpire of {video if umpire else n(video, 'game')}") if x), True
    if judge or officer:
        return " and ".join(x for x in (judge and f"judge at {n(judge, 'game')}", officer and f"technical officer at {officer if judge else n(officer, 'game')}") if x), False
    word = role.lower()
    return ("umpire" if word.endswith("umpire") else "technical official" if word in ("technical official", "technical officer", "judge") else word), word.endswith("umpire")


def _view(number: int, p: dict) -> dict:
    total = lambda role, senior=True: sum(t[4] for t in p["totals"] if t[3].lower() == role and (not senior or t[0].lower() == "senior" and t[1].lower() == "outdoor"))
    events = {}  # the men's and the women's tournament are one line
    for j in p["jobs"]:
        key = (j["name"], j["place"])
        e = events.setdefault(key, {"name": j["name"], "place": j["place"], "start": j["start"], "end": j["end"], "roles": {}})
        e["start"], e["end"] = min(e["start"], j["start"]), max(e["end"], j["end"])
        same = "umpire" if j["role"].lower().endswith("umpire") else "official" if j["role"].lower() in ("technical official", "technical officer", "judge") else j["role"].lower()
        e["roles"][same] = [a + b for a, b in zip(e["roles"].get(same) or [0, 0, 0, 0], j["games"])]
    rows, umpired = [], False
    for e in sorted(events.values(), key=lambda e: (e["start"], e["name"]), reverse=True):
        words = [_job({"official": "technical official"}.get(r, r), g) for r, g in e["roles"].items()]
        did = [w for w, _ in words if len(words) == 1 or w != "umpire"] or ["umpire"]
        umpired = umpired or any(u for _, u in words)
        rows.append({**{k: e[k] for k in ("name", "place", "start", "end")}, "did": (lambda s: s[0].upper() + s[1:])(" and ".join(dict.fromkeys(did)))})
    umpired = umpired or total("umpire", False) > 0
    panel = _file()["panel"]["people"].get(str(number), "")
    return {"id": number, "name": p["name"], **({"panel": panel} if panel else {}), "umpire": umpired, "caps": total("umpire"), "video": total("video umpire"), "umpired": max(total("umpire", False), sum(j["games"][0] for j in p["jobs"])),
            "judge": total("judge", False), "officer": total("technical officer", False), "since": rows[-1]["start"][:4], "last": rows[0]["start"], "events": rows}


def page(db) -> dict:
    """{panel: the day of FIH's list, people: the umpires on that list first, by their internationals, then the other umpires, then the
    officials, by how many tournaments}."""
    people = [_view(n, p) for n, p in _load(db).items() if p["jobs"]]
    people.sort(key=lambda p: (not p.get("panel"), not p["umpire"], -p["caps"] if p["umpire"] else 0, -p["umpired"] if p["umpire"] else 0, -len(p["events"]), p["name"]))
    return {"panel": _file()["panel"]["on"], "source": tms_pages.BASE, "people": people}
