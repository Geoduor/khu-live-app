"""
tms_feed.py: Kenya's tournaments, filled in by themselves from FIH's match system (tms.fih.ch) while they are played.

The African championships are run on that system: fixtures, live scores, results, goal scorers, squads and final places. The feed of
FIH's own website (fih_feed.py) does not carry them. For every tournament of countries in the app with Kenya in it, this looks for
the men's and the women's competition there, by name and dates, and then
  - adds its games, with their day, time, teams and pitch, and moves them when FIH does;
  - shows a game that is on as LIVE (in memory only, like fih_feed.py);
  - saves the final score, the goal scorers and the cards;
  - reads Kenya's squads and, when all is played, Kenya's final place, for the pages of Kenya's teams (kenya.py).

Rules:
  - What a person typed in stays: a score is only filled in where there is none, and a game entered by hand keeps its day and place.
  - A page that does not load, or has none of what is expected, changes nothing. No game is ever deleted.
  - Everything read is treated as untrusted: plain text, cut short; a score is a whole number up to 99.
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

import requests
from bs4 import BeautifulSoup

import fih_feed
import kenya
import tournament_ingest as ti
from seo_tournaments import split_stage

log = logging.getLogger("tms_feed")
BASE = "https://tms.fih.ch"
EAT = timezone(timedelta(hours=3))
FAR_AHEAD, LONG_AFTER = 45, 3
MAX_BYTES = 3_000_000
MINUTE = 60
WHO, FILLED = "tms-feed", "tms-feed (score)"  # who entered a game: this feed, or a person and only the score is from here
OURS = {WHO, "poster", ""}  # a game entered by one of these may be moved
SIDES = {"men": "Men", "women": "Women"}
ZONES = (("Nairobi", "kenya|nairobi|mombasa|kisumu|uganda|kampala|jinja|tanzania|dar es salaam"), ("Cairo", "egypt|cairo|ismailia|port said"),
         ("Johannesburg", "south africa|pretoria|johannesburg|randburg|cape town|stellenbosch|durban|zimbabwe|harare|bulawayo|namibia|windhoek|zambia|lusaka|"
                          "botswana|gaborone|malawi|blantyre|lilongwe|rwanda|kigali"),
         ("Lagos", "nigeria|abuja|lagos"), ("Accra", "ghana|accra"))
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_RANGE = re.compile(r"\b(\d{1,2})(?: ([A-Z][a-z]{2}))?(?: (\d{4}))? - (\d{1,2}) ([A-Z][a-z]{2}) (\d{4})\b")
_WAITING = re.compile(r"upcoming|schedul|line.?up|pending|not started|^$", re.I)
_OFF = re.compile(r"cancel|postpon|abandon|suspend", re.I)
_OVER = re.compile(r"official|complete|final|full.?time", re.I)

STATUS = {"last_run": None, "last_ok": None, "last_error": "", "tournaments": {}}
_state = {}  # {tournament: what is saved about it, see _load()}
_next, _read_at = {}, {}  # when to look at a tournament again; when a game's own page was last read
_others = set()  # competitions with the right name and other dates: an earlier edition


# ── reading FIH's pages ──────────────────────────────────────────────────────
def _text(el, n: int = 120) -> str:
    return re.sub(r"[\x00-\x1f<>]", "", " ".join(el.get_text(" ", strip=True).split()))[:n] if el is not None else ""


def dates(soup) -> tuple:
    """The days of a competition from the heading of its page ("22 - 30 Jan 2027"), as ("2027-01-22", "2027-01-30"); or ("", "")."""
    for h in soup.find_all(re.compile("^h[1-6]$")):
        m = _RANGE.search(_text(h))
        if m and m[5] in MONTHS and (m[2] or m[5]) in MONTHS:
            return (f"{m[3] or m[6]}-{MONTHS[m[2] or m[5]]:02d}-{int(m[1]):02d}", f"{m[6]}-{MONTHS[m[5]]:02d}-{int(m[4]):02d}")
    return "", ""


def competitions(soup) -> list:
    """[(number, name)] of every competition linked on a page."""
    out = {}
    for a in soup.find_all("a", href=True):
        m = re.search(r"/competitions/(\d{1,6})(?:[?#].*)?$", a["href"])
        if m and _text(a):
            out.setdefault(int(m[1]), _text(a))
    return sorted(out.items(), reverse=True)


def side_of(name: str) -> str:
    m = re.search(r"\((M|W|Men|Women)\)|\b(Men|Women)\b", name)
    word = (m[1] or m[2]) if m else ""
    return "men" if word.startswith("M") else "women" if word else ""


def in_kenya(when: str, place: str) -> str:
    """"2027-01-22 14:00" at a ground -> Kenya's time; only the day when it is not known what time it is there."""
    zone = next((z for z, words in ZONES if re.search(rf"\b({words})\b", place, re.I)), "")
    if len(when) < 16 or zone == "Nairobi":
        return when
    if not zone:
        return when[:10]
    there = datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(f"Africa/{zone}"))
    return there.astimezone(EAT).strftime("%Y-%m-%d %H:%M")


def _table(soup, *heads) -> tuple:
    """(rows, {heading: column}) of the first table with these headings."""
    for table in soup.find_all("table"):
        first = table.find("tr")
        names = [_text(c).lower() for c in first.find_all(["th", "td"])] if first else []
        if all(h in names for h in heads):
            return [tr for tr in table.find_all("tr")[1:] if tr.find("td")], {n: i for i, n in enumerate(names)}
    return [], {}


def stage(raw: str) -> str:
    """FIH's word for a round -> the app's: "Pool A", "Round robin", "Quarter-final", "Semi-final", "3/4", "Final", "5/8"."""
    s = " ".join(raw.split())
    pool = re.fullmatch(r"(?:Pool |Group )?([A-H])", s, re.I)
    if pool:
        return f"Pool {pool[1].upper()}"
    if not s or re.fullmatch(r"RR|round robin|one pool|pool|\d", s, re.I):
        return "Round robin"
    if re.match(r"QF|quarter", s, re.I):
        return "Quarter-final"
    if re.match(r"SF|semi", s, re.I):
        return "Semi-final"
    if re.match(r"bronze", s, re.I):
        return "3/4"
    if re.match(r"gold|final$", s, re.I):
        return "Final"
    pair = re.search(r"(\d+)\D+(\d+)", s)
    if pair:
        return "Final" if (pair[1], pair[2]) == ("1", "2") else f"{pair[1]}/{pair[2]}"
    return s[:40]


def games(soup) -> list:
    """Every game on a competition's page of matches: [{id, date, home, away, stage, state, hs, as_, so, status, venue}]."""
    rows, col = _table(soup, "date/time", "details", "scoreline", "status")
    out = []
    for tr in rows:
        cells = tr.find_all("td")
        cell = lambda name: cells[col[name]] if name in col and col[name] < len(cells) else None
        link = cell("details").find("a", href=True) if cell("details") else None
        number = re.search(r"/matches/(\d{1,8})", link["href"]) if link else None
        who = re.match(r"(.+?) v (.+?)(?: \(([^()]*)\))?$", _text(cell("details")))
        when = re.match(r"(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})(?: (\d\d:\d\d))?", _text(cell("date/time")))
        if not number or not who or not when or when[2] not in MONTHS:
            continue
        team = lambda s: ti.normalize_team(s) or s.strip()[:40]
        score = re.match(r"(\d{1,2}) - (\d{1,2})(?: \((\d{1,2}) - (\d{1,2}) SO\))?", _text(cell("scoreline")))
        status, venue = _text(cell("status"), 40), _text(cell("venue"), 80)
        state = ("off" if _OFF.search(status) else "final" if score and _OVER.search(status) else
                 "live" if score and not _WAITING.search(status) else "upcoming")
        out.append({"id": number[1], "home": team(who[1]), "away": team(who[2]), "stage": stage(who[3] or ""),
                    "date": f"{when[3]}-{MONTHS[when[2]]:02d}-{int(when[1]):02d}" + (f" {when[4]}" if when[4] and when[4] != "00:00" else ""),
                    "hs": int(score[1]) if score else None, "as_": int(score[2]) if score else None,
                    "so": (int(score[3]), int(score[4])) if score and score[3] and score[3] != score[4] else None,
                    "state": state, "status": status, "venue": "" if re.fullmatch(r"(pitch|field)?\W*\w?", venue, re.I) else venue})
    return out


def person(raw: str) -> str:
    """"ONYANGO Kelvine (C)" -> "Kelvine Onyango"."""
    words = re.sub(r"\([A-Z, ]*\)|\bInactive\b", "", raw).split()
    last = [w for w in words if len(w) > 1 and w == w.upper()]
    first = [w for w in words if w not in last]
    if not first:
        last, first = words[:1], words[1:]
    return " ".join("-".join(p.capitalize() for p in w.split("-")) for w in first + last)[:60]


def events(soup, home: str, away: str) -> list:
    """Goals and cards of one game, in order: [{kind, team, player, bib, time, how?}]."""
    out = []
    for where, headings in (("goals", ("team", "minute", "player")), ("cards", ("team", "minute", "person", "type"))):
        box = soup.find(id=where)
        rows, col = _table(box, *headings) if box else ([], {})
        for tr in rows:
            c = [_text(x, 60) for x in tr.find_all("td")]
            if len(c) < len(col):
                continue
            team = ti.normalize_team(c[col["team"]])
            minute = int(c[col["minute"]]) if re.fullmatch(r"\d{1,3}", c[col["minute"]]) else None
            what = c[col["action" if where == "goals" else "type"]].lower() if where == "cards" or "action" in col else ""
            kind = "goal" if where == "goals" else next((k for k in ("green", "yellow", "red") if k in what), "")
            if team not in (home, away) or not kind:
                continue
            bib = c[col["shirt #"]] if "shirt #" in col else ""
            how = next((k for k in ("penalty corner", "penalty stroke") if k in what), "")
            out.append({"kind": kind, "team": "home" if team == home else "away", "player": person(c[col["player" if where == "goals" else "person"]]),
                        "bib": int(bib) if bib.isdigit() else None, "time": f"{minute}'" if minute is not None else None, **({"how": how} if how else {}),
                        "_t": minute if minute is not None else 999})
    out.sort(key=lambda x: x["_t"])
    return [{k: v for k, v in x.items() if k != "_t"} for x in out[:80]]


def squad(soup) -> dict:
    """A team's page -> {"squad": [{no, name, fih, goals, games, caps, gk?, captain?}], "coach"}."""
    rows, col = _table(soup, "shirt #", "player", "goals", "games played")
    out = {"squad": []}
    for tr in rows:
        c = [_text(x, 60) for x in tr.find_all("td")]
        if len(c) < len(col) or not c[col["player"]]:
            continue
        number = lambda name: int(c[col[name]]) if name in col and c[col[name]].isdigit() else 0
        raw = c[col["player"]]
        flags = {f.strip() for m in re.findall(r"\(([A-Z, ]+)\)", raw) for f in m.split(",")}
        out["squad"].append({"no": number("shirt #"), "name": person(raw), "fih": re.sub(r"\s*\([A-Z, ]*\)|\s*\bInactive\b", "", raw).strip(),
                             "goals": number("goals"), "games": number("games played"), "caps": number("current caps"),
                             **({"gk": True} if "GK" in flags else {}), **({"captain": True} if "C" in flags else {})})
    staff, col = _table(soup, "name", "role")
    coach = next((_text(tr.find_all("td")[col["name"]], 60) for tr in staff if _text(tr.find_all("td")[col["role"]]).lower() == "head coach"), "")
    if coach:
        out["coach"] = person(coach)
    return out if out["squad"] else {}


def place(soup) -> tuple:
    """Kenya's place in the final standing: (place, number of teams), or None while there is none."""
    box = soup.find(id="competitions_standings")
    rows, col = _table(box, "team", "standing") if box else ([], {})
    table = [(ti.normalize_team(_text(tr.find_all("td")[col["team"]])), _text(tr.find_all("td")[col["standing"]])) for tr in rows]
    mine = next((p for team, p in table if team == kenya.KENYA and p.isdigit()), None)
    return (int(mine), len(table)) if mine else None


def _get(path: str):
    r = requests.get(BASE + path, timeout=15, stream=True,
                     headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)", "Accept": "text/html"})
    r.raise_for_status()
    body = r.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(body) > MAX_BYTES:
        raise ValueError("page too large")
    return BeautifulSoup(body, "html.parser")


# ── what is remembered: the two competitions, whose game is whose, Kenya's squads and places ──
def _ensure(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS tms_tournaments (tournament_id TEXT PRIMARY KEY, data_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.commit()


def _load(db, tid: str) -> dict:
    """{links: {side: number at FIH}, games: {number at FIH: our id, for games that were here first}, teams: {side: {squad, coach, pos, of}}}"""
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
    """{side: {squad, coach, pos, of}} for kenya.py."""
    return _load(db, tid)["teams"]


def linked(db, tid: str) -> bool:
    """Is this tournament filled in from FIH's match system?"""
    return bool(_load(db, tid)["links"])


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


def _details(db, tid: str, state: dict, rows: list, mine: list, get, now: float):
    """Goal scorers and cards of the games that have ended, and of Kenya's while they are on. Two pages at a time; again after ten
    minutes while goals are missing, for as long as the tournament is looked at."""
    by_id = {m["match_id"]: m for m in mine}
    todo = 0
    for r in rows:
        m = by_id.get(state["games"].get(r["id"], f"tms-{r['id']}"))
        kenyan = kenya.KENYA in (r["home"], r["away"])
        if not m or r["state"] not in ("final", "live") or r["state"] == "live" and not kenyan:
            continue
        if state["done"].get(r["id"]) == [r["hs"], r["as_"]] or now - _read_at.get(r["id"], 0) < (2 if r["state"] == "live" else 10) * MINUTE:
            continue
        todo += 1
        if todo > 2:
            return
        _read_at[r["id"]] = now
        found = events(get(f"/matches/{r['id']}"), m["home_team"], m["away_team"])
        if found:
            db.save_sheet_scorers(m["match_id"], found, source="tms")
        if r["state"] == "final" and sum(e["kind"] == "goal" for e in found) >= r["hs"] + r["as_"]:
            state["done"][r["id"]] = [r["hs"], r["as_"]]
            state["changed"] = True


def _team(db, tid: str, side: str, number: int, state: dict, rows: list, get, now: float):
    """Kenya's squad (every six hours, and soon after each game) and, when every game is over, Kenya's place."""
    over = sum(r["state"] == "final" for r in rows if kenya.KENYA in (r["home"], r["away"]))
    known = state["teams"].setdefault(side, {})
    key = f"{tid}.{side}"
    if now - _read_at.get(key, 0) >= (360 if known.get("after") == over else 15) * MINUTE:
        _read_at[key] = now
        page = get(f"/competitions/{number}/teams")
        team = next((m[1] for a in page.find_all("a", href=True) if ti.normalize_team(_text(a)) == kenya.KENYA and (m := re.search(r"/teams/(\d+)", a["href"]))), "")
        new = squad(get(f"/teams/{team}")) if team else {}
        if new and {**new, "after": over} != {k: known.get(k) for k in (*new, "after")}:
            known.update(new, after=over)
            state["changed"] = True
    if rows and not known.get("pos") and all(r["state"] in ("final", "off") for r in rows):
        found = place(get(f"/competitions/{number}"))
        if found:
            known["pos"], known["of"] = found
            state["changed"] = True


def follow(db, t: dict, mine: list, get, now: float) -> dict:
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

    if len(state["links"]) < 2:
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
        attempt(_details, db, tid, state, rows, mine, get, now)
        attempt(_team, db, tid, side, number, state, rows, get, now)
    if state.pop("changed", False):
        _save(db, tid)
    if saved:
        log.info("%s: %s game(s) saved from FIH", t["name"], saved)
    return {"links": dict(state["links"]), "read": read, "games": len(mine), "saved": saved, "trouble": trouble[-1] if trouble else "",
            "squads": {s: len(x.get("squad") or []) for s, x in state["teams"].items()}}


def run_once(db, force: bool = False, now: datetime = None, get=_get) -> dict:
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
        wait = pace(t, mine, now) if kenya.national(t, mine) else 0
        _next[t["id"]] = clock + (wait or 360 * MINUTE)
        if not wait:
            continue
        seen = follow(db, t, mine, get, clock)
        at = now.isoformat(timespec="seconds")
        STATUS["tournaments"][t["id"]] = {"name": t["name"], "at": at, **seen}
        STATUS.update(last_run=at, last_error=seen["trouble"], **({} if seen["trouble"] else {"last_ok": at}))
        _next[t["id"]] = clock + ((pace(t, mine, now) or wait) if seen["read"] else max(wait, 5 * MINUTE))
    return STATUS
