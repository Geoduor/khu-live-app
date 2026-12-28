"""
tms_feed.py: Kenya's tournaments, filled in by themselves from FIH's match system (tms.fih.ch) while they are played.

The African championships are run on that system: fixtures, live scores, results, goal scorers, line-ups, squads and final places.
The feed of FIH's own website (fih_feed.py) does not carry them. For every tournament of countries in the app with Kenya in it, this looks for
the men's and the women's competition there, by name and dates, and then
  - adds its games, with their day, time, teams and pitch, and moves them when FIH does;
  - shows a game that is on as LIVE (in memory only, like fih_feed.py);
  - saves the final score, the goal scorers, the cards, the line-ups and the umpires (tms_games.py);
  - reads Kenya's squads and, when all is played, Kenya's final place, for the pages of Kenya's teams (kenya.py).

Rules:
  - What a person typed in stays: a score is only filled in where there is none, and a game entered by hand keeps its day and place.
  - A page that does not load, or has none of what is expected, changes nothing. No game is ever deleted. The pages are read by
    tms_pages.py, which treats everything on them as untrusted.
  - FIH gives the time at the ground. Of a ground whose time zone is not known here only the day is used.
  - The site is read gently: every minute while a game is on, every five minutes on the other hours of a match day, and every three
    hours before and after. From FAR_AHEAD days before a tournament until LONG_AFTER days after it, then never again.
TMS_FEED_ENABLED=0 switches it off.
"""
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

import fih_feed
import kenya
import tms_games
import tms_pages
from seo_tournaments import split_stage
from tms_pages import competitions, dates, games, place, prizes, side_of, squad, text

log = logging.getLogger("tms_feed")
EAT = timezone(timedelta(hours=3))
FAR_AHEAD, LONG_AFTER = 45, 3
MINUTE = 60
WHO, FILLED = "tms-feed", "tms-feed (score)"  # who entered a game: this feed, or a person and only the score is from here
OURS = {WHO, "poster", ""}  # a game entered by one of these may be moved
SIDES = {"men": "Men", "women": "Women"}
ZONES = (("Nairobi", "kenya|nairobi|mombasa|kisumu|uganda|kampala|jinja|tanzania|dar es salaam"), ("Cairo", "egypt|cairo|ismailia|port said"),
         ("Johannesburg", "south africa|pretoria|johannesburg|randburg|cape town|stellenbosch|durban|zimbabwe|harare|bulawayo|namibia|windhoek|zambia|lusaka|"
                          "botswana|gaborone|malawi|blantyre|lilongwe|rwanda|kigali"),
         ("Lagos", "nigeria|abuja|lagos"), ("Accra", "ghana|accra"))

STATUS = {"last_run": None, "last_ok": None, "last_error": "", "tournaments": {}}
_state = {}  # {tournament: what is saved about it, see _load()}
_next, _read_at = {}, {}  # when to look at a tournament again; when a game's own page was last read
_others = set()  # competitions with the right name and other dates: an earlier edition


def in_kenya(when: str, place: str) -> str:
    """"2027-01-22 14:00" at a ground -> Kenya's time; only the day when it is not known what time it is there."""
    zone = next((z for z, words in ZONES if re.search(rf"\b({words})\b", place, re.I)), "")
    if len(when) < 16 or zone == "Nairobi":
        return when
    if not zone:
        return when[:10]
    there = datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(f"Africa/{zone}"))
    return there.astimezone(EAT).strftime("%Y-%m-%d %H:%M")


# ── what is remembered: the two competitions, whose game is whose, Kenya's squads and places ──
def _ensure(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS tms_tournaments (tournament_id TEXT PRIMARY KEY, data_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.commit()


def _load(db, tid: str) -> dict:
    """{links: {side: number at FIH}, games: {number at FIH: our id, for games that were here first}, teams: {side: {squad, coach, pos, of, prizes}}}"""
    if tid not in _state:
        conn = db.get_connection()
        try:
            _ensure(conn)
            row = conn.execute("SELECT data_json FROM tms_tournaments WHERE tournament_id = ?", (tid,)).fetchone()
        finally:
            conn.close()
        _state[tid] = {"links": {}, "games": {}, "teams": {}, **(json.loads(row["data_json"]) if row else {})}
    return _state[tid]


def _save(db, tid: str):
    conn = db.get_connection()
    try:
        _ensure(conn)
        conn.execute("""INSERT INTO tms_tournaments (tournament_id, data_json, updated_at) VALUES (?,?,?)
                        ON CONFLICT(tournament_id) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at""",
                     (tid, json.dumps(_state[tid], ensure_ascii=False), datetime.now().isoformat()))
        conn.commit()
    finally:
        conn.close()


def extra(db, tid: str) -> dict:
    """{side: {squad, coach, pos, of, prizes}} for kenya.py."""
    return _load(db, tid)["teams"]


def number(db, tid: str, match_id: str) -> int:
    """The number one of our games has at FIH; 0 when it is not known there."""
    if re.fullmatch(r"tms-\d{1,8}", match_id):
        return int(match_id[4:])
    return next((int(n) for n, ours in _load(db, tid)["games"].items() if ours == match_id), 0)


def links(db, tid: str) -> dict:
    """{side: number} of the competitions at FIH that fill in this tournament."""
    return _load(db, tid)["links"]


def linked(db, tid: str) -> bool:
    """Is this tournament filled in from FIH's match system?"""
    return bool(links(db, tid))


def forget(db, tid: str):
    """A tournament was deleted, or a new one gets its name: nothing is known about it."""
    conn = db.get_connection()
    try:
        _ensure(conn)
        conn.execute("DELETE FROM tms_tournaments WHERE tournament_id = ?", (tid,))
        conn.commit()
    finally:
        conn.close()
    _state.pop(tid, None)
    _next.pop(tid, None)


def link(db, tid: str, side: str, number: int):
    """Say by hand which competition at FIH is this tournament's (0: look for it again)."""
    links = _load(db, tid)["links"]
    links.pop(side, None)
    if number:
        links[side] = int(number)
    _next.pop(tid, None)
    _save(db, tid)


# ── one tournament ───────────────────────────────────────────────────────────
def find(t: dict, have: dict, get) -> dict:
    """The competitions at FIH with this tournament's name and dates that are not known yet: {side: number}."""
    core = next((n for n in sorted(kenya.MAJOR, key=len, reverse=True) if n.lower() in t["name"].lower()), "")
    words = (core or re.sub(r"\bFIH\b|\b20\d\d\b", "", t["name"])).split()
    start = datetime.strptime(t["start_date"], "%Y-%m-%d")
    out = {}
    for number, name in competitions(get("/search?q=" + quote_plus(" ".join(words))))[:12]:
        side = side_of(name)
        if not side or side in have or side in out or (t["id"], number) in _others or not all(w.lower() in name.lower() for w in words):
            continue
        first, _ = dates(get(f"/competitions/{number}"))
        if first and abs((datetime.strptime(first, "%Y-%m-%d") - start).days) <= 5:
            out[side] = number
        elif first:
            _others.add((t["id"], number))
    return out


def _ours(row: dict, side: str, mine: list, known: dict):
    """The game of ours that this row is: the one it was before, else one entered by hand or from a poster: the same two teams on
    the same day, or in the same pool."""
    mid = known.get(row["id"], f"tms-{row['id']}")
    game = next((m for m in mine if m["match_id"] == mid), None)
    if game:
        return game
    taken = set(known.values())
    same = [m for m in mine if split_stage(m)[0].lower() == side and {m["home_team"], m["away_team"]} == {row["home"], row["away"]}
            and m["match_id"] not in taken and not m["match_id"].startswith("tms-")]
    day = [m for m in same if (m.get("date") or "")[:10] == row["date"][:10]]
    pool = [m for m in same if row["stage"].startswith("Pool ") and split_stage(m)[1] == row["stage"]]
    return day[0] if len(day) == 1 else pool[0] if len(pool) == 1 else None


def apply(tid: str, side: str, rows: list, mine: list, state: dict, save, now: float, where: str = "") -> int:
    """Bring our games of one competition in step with FIH's. Returns how many were saved. mine is kept up to date too.
    where: the ground, for its time zone."""
    saved, on = 0, set()
    for r in rows:
        if r["home"] == r["away"]:  # "TBC v TBC"
            continue
        old = _ours(r, side, mine, state["games"])
        if r["state"] == "off" and not old:
            continue
        pool = r["stage"] if r["stage"].startswith("Pool ") or r["stage"] == "Round robin" else ""
        new = dict(old or {"match_id": f"tms-{r['id']}", "tournament_id": tid, "home_score": None, "away_score": None, "home_so": None, "away_so": None, "entered_by": WHO})
        by = new.get("entered_by") or ""
        by_hand = by not in OURS
        if not by_hand:
            new.update(stage=f"{SIDES[side]} – {r['stage']}", group_name=f"{SIDES[side]} {pool}" if pool else "", home_team=r["home"], away_team=r["away"],
                       date=in_kenya(r["date"], where), venue=(old or {}).get("venue") or r["venue"])
        flip = new["home_team"] != r["home"]
        order = lambda pair: tuple(reversed(pair)) if flip else tuple(pair)
        if old and old["match_id"] != f"tms-{r['id']}" and state["games"].get(r["id"]) != old["match_id"]:
            state["games"][r["id"]] = old["match_id"]
            state["changed"] = True
        if r["state"] == "final" and (new.get("home_score") is None or not by_hand or by == FILLED):
            new["home_score"], new["away_score"] = order((r["hs"], r["as_"]))
            new["home_so"], new["away_so"] = order(r["so"]) if r["so"] and r["hs"] == r["as_"] else (None, None)
            new["entered_by"] = FILLED if by_hand else WHO
        elif r["state"] == "live" and new.get("home_score") is None:
            hs, as_ = order((r["hs"], r["as_"]))
            fih_feed.LIVE[new["match_id"]] = {"home_score": hs, "away_score": as_, "status": r["status"] or "Live", "at": now}
            on.add(new["match_id"])
        keys = ("stage", "group_name", "home_team", "away_team", "date", "venue", "home_score", "away_score", "home_so", "away_so")
        if not old or any(old.get(k) != new.get(k) for k in keys):
            save(new)
            saved += 1
            if old:
                old.update(new)
            else:
                mine.append(new)
    for m in mine:  # no longer on: finished, called off, or taken back
        if split_stage(m)[0].lower() == side and m["match_id"] not in on:
            fih_feed.LIVE.pop(m["match_id"], None)
    return saved


def pace(t: dict, mine: list, now: datetime) -> int:
    """Seconds until this tournament is looked at again; 0 when it is not looked at (any more)."""
    first, last = (datetime.strptime(t[k] or t["start_date"], "%Y-%m-%d") for k in ("start_date", "end_date"))
    if not first - timedelta(days=FAR_AHEAD) <= now < last + timedelta(days=LONG_AFTER + 1):
        return 0
    for m in mine:
        if m.get("home_score") is None and len(m.get("date") or "") >= 16:
            start = datetime.strptime(m["date"][:16], "%Y-%m-%d %H:%M")
            if start - timedelta(minutes=20) <= now <= start + timedelta(hours=3):
                return MINUTE
    return 5 * MINUTE if first <= now < last + timedelta(days=1) and 7 <= now.hour < 23 else 180 * MINUTE


def _starting(m: dict, today: datetime) -> bool:
    """Does this game start within the hour? The line-ups are in by then."""
    try:
        start = datetime.strptime(m["date"][:16], "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return False
    return start - timedelta(minutes=60) <= today <= start + timedelta(minutes=30)


def _details(db, side: str, state: dict, rows: list, mine: list, get, now: float, today: datetime):
    """The pages of single games: scorers, cards, line-ups and umpires of the games that have ended, and of Kenya's while they are on
    and in the hour before. Two pages at a time; again after ten minutes while goals are missing, for as long as the tournament is
    looked at."""
    by_id = {m["match_id"]: m for m in mine}
    todo = 0
    for r in rows:
        m = by_id.get(state["games"].get(r["id"], f"tms-{r['id']}"))
        kenyan = kenya.KENYA in (r["home"], r["away"])
        if not m or not (r["state"] == "final" or kenyan and (r["state"] == "live" or r["state"] == "upcoming" and _starting(m, today))):
            continue
        if state["done"].get(r["id"]) == [r["hs"], r["as_"]] or now - _read_at.get(r["id"], 0) < (2 if r["state"] == "live" else 10) * MINUTE:
            continue
        todo += 1
        if todo > 2:
            return
        _read_at[r["id"]] = now
        page = get(f"/matches/{r['id']}")
        sheet = tms_pages.match(page)
        found = [{**e, "player": kenya.known_as(e["player"], side)} if m[f"{e['team']}_team"] == kenya.KENYA else e for e in tms_pages.events(page, m["home_team"], m["away_team"])]
        if sheet and {sheet["home"], sheet["away"]} == {r["home"], r["away"]} and sheet["lineups"]:
            tms_games.keep(db, r["id"], sheet)
        if found:
            db.save_sheet_scorers(m["match_id"], found, source="tms")
        if r["state"] == "final" and sum(e["kind"] == "goal" for e in found) >= r["hs"] + r["as_"]:
            state["done"][r["id"]] = [r["hs"], r["as_"]]
            state["changed"] = True


def _team(tid: str, side: str, number: int, state: dict, rows: list, get, now: float):
    """Kenya's squad: every six hours, and soon after each game."""
    over = sum(r["state"] == "final" for r in rows if kenya.KENYA in (r["home"], r["away"]))
    known = state["teams"].setdefault(side, {})
    key = f"{tid}.{side}"
    if now - _read_at.get(key, 0) >= (360 if known.get("after") == over else 15) * MINUTE:
        _read_at[key] = now
        page = get(f"/competitions/{number}/teams")
        team = next((m[1] for a in page.find_all("a", href=True) if tms_pages.country(text(a)) == kenya.KENYA and (m := re.search(r"/teams/(\d+)", a["href"]))), "")
        new = squad(get(f"/teams/{team}")) if team else {}
        if new and {**new, "after": over} != {k: known.get(k) for k in (*new, "after")}:
            known.update(new, after=over)
            state["changed"] = True


def _end(tid: str, side: str, number: int, state: dict, rows: list, get, now: float):
    """When every game is over: Kenya's place, and the prizes Kenyans won. FIH may write those down later, so they are looked for every
    hour until the tournament is no longer followed."""
    known, key = state["teams"].setdefault(side, {}), f"{tid}.{side}"
    if rows and not (known.get("pos") and known.get("prizes")) and all(r["state"] in ("final", "off") for r in rows) and now - _read_at.get(f"{key}.end", 0) >= 60 * MINUTE:
        page = get(f"/competitions/{number}")
        found, won = place(page, kenya.KENYA), prizes(page, kenya.KENYA)
        if found:
            _read_at[f"{key}.end"] = now
        if found and found != (known.get("pos"), known.get("of")) or won and won != known.get("prizes"):
            known.update({**({"pos": found[0], "of": found[1]} if found else {}), **({"prizes": won} if won else {})})
            state["changed"] = True


def follow(db, t: dict, mine: list, get, now: float, today: datetime) -> dict:
    """One look at one tournament. Returns what the admin page shows about it. A page that fails does not keep the others from
    being read."""
    tid, trouble = t["id"], []
    state = _load(db, tid)
    state.setdefault("done", {})

    def attempt(what, *args):
        try:
            return what(*args)
        except Exception as e:  # noqa: BLE001: the network, or a page that is not what it was
            trouble.append(f"{type(e).__name__}: {str(e)[:120]}")
            log.warning("FIH's match system, %s: %s", t["name"], trouble[-1])

    if len(state["links"]) < 2 and now - _read_at.get(f"{tid}.find", 0) >= 170 * MINUTE:
        _read_at[f"{tid}.find"] = now
        new = attempt(find, t, state["links"], get)
        if new:
            state["links"].update(new)
            state["changed"] = True
            log.info("%s is at FIH as %s", t["name"], new)
    saved = read = 0
    for side, number in list(state["links"].items()):
        rows = attempt(lambda: games(get(f"/competitions/{number}/matches")))
        if not rows:
            continue
        read += 1
        saved += apply(tid, side, rows, mine, state, db.save_tournament_match, now, t.get("venue") or "")
        attempt(_details, db, side, state, rows, mine, get, now, today)
        attempt(_team, tid, side, number, state, rows, get, now)
        attempt(_end, tid, side, number, state, rows, get, now)
    if state.pop("changed", False):
        _save(db, tid)
    if saved:
        log.info("%s: %s game(s) saved from FIH", t["name"], saved)
    return {"links": dict(state["links"]), "read": read, "games": len(mine), "saved": saved, "trouble": trouble[-1] if trouble else "",
            "squads": {s: len(x.get("squad") or []) for s, x in state["teams"].items()}}


def run_once(db, force: bool = False, now: datetime = None, get=tms_pages.get) -> dict:
    """Called every minute; looks at each tournament when its time has come."""
    if os.environ.get("TMS_FEED_ENABLED", "1") == "0":
        STATUS["last_error"] = "turned off (TMS_FEED_ENABLED=0)"
        return STATUS
    now = now or datetime.now(EAT).replace(tzinfo=None)
    clock = time.time()
    for t in db.load_tournaments():
        if t["id"] in fih_feed.TOURNAMENTS or not t.get("start_date") or not force and clock < _next.get(t["id"], 0):
            continue
        mine = [dict(m) for m in db.load_tournament_matches(t["id"])]
        wait = pace(t, mine, now) if kenya.national(t, mine) or links(db, t["id"]) else 0
        if force:
            _read_at.pop(f"{t['id']}.find", None)
        _next[t["id"]] = clock + (wait or 360 * MINUTE)
        if not wait:
            continue
        seen = follow(db, t, mine, get, clock, now)
        at = now.isoformat(timespec="seconds")
        STATUS["tournaments"][t["id"]] = {"name": t["name"], "at": at, **seen}
        STATUS.update(last_run=at, last_error=seen["trouble"], **({} if seen["trouble"] else {"last_ok": at}))
        _next[t["id"]] = clock + ((pace(t, mine, now) or wait) if seen["read"] else max(wait, 5 * MINUTE))
    return STATUS
