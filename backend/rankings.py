"""
rankings.py: FIH's world rankings, for Kenya's teams.

There are six with Kenya in them: men and women in eleven-a-side, under 21, and in Hockey5s. They come from the data files behind
the ranking pages of www.fih.hockey. Of each is kept: Kenya's place and points, the African countries on it and, for the senior
eleven-a-side teams, what each of Kenya's games did to its points and place.

Rules:
  - past_data/ranking.json is what the files said on 28 December 2026, so there is always something to show.
  - A file without Kenya in it, or that is not what is expected, changes nothing: the ranking read before it stays.
  - Everything read is treated as untrusted: numbers are checked, names cut short and written the way the app writes them.
  - FIH writes the files afresh about twice an hour, but only games change them, so each is read every six hours. One at a time: the
    two big ones are over 3 MB.
RANKINGS_ENABLED=0 switches it off.
"""
import json
import logging
import os
import re
import time
from datetime import datetime

import requests

import tournament_ingest as ti

log = logging.getLogger("rankings")
KENYA = "Kenya"
FILE = os.path.join(os.path.dirname(__file__), "past_data", "ranking.json")
BASE = "https://www.fih.hockey/datafeeds/static/json/en/"
FEEDS = {"men": "OutdoorRanking/outdoorranking_m.json", "women": "OutdoorRanking/outdoorranking_f.json",
         "men-u21": "JuniorRanking/juniorranking_m.json", "women-u21": "JuniorRanking/juniorranking_f.json",
         "men-5s": "ranking/hockey5s_ranking_m.json", "women-5s": "ranking/hockey5s_ranking_f.json"}
EVERY, AGAIN = 6 * 3600, 3600  # seconds until a file is read again: after one that worked, after one that did not
MAX_BYTES = 12_000_000
NAMES = {"USA": "United States", "Korea": "South Korea", "Republic of Korea": "South Korea", "Czechia": "Czech Republic"}

STATUS = {"last_ok": None, "last_error": "", "read": {}}
_now = {}   # {ranking: what is shown}
_next = {}  # {ranking: when to read it again}


# ── reading FIH's files ──────────────────────────────────────────────────────
def _name(code, name) -> str:
    """"RSA", "SOUTH AFRICA" -> "South Africa"."""
    plain = re.sub(r"[^\w .'()&-]", "", str(name or "")).strip()[:40]
    return ti.normalize_team(str(code or "")) or ti.normalize_team(plain) or NAMES.get(plain) or (plain.title() if plain.isupper() and len(plain) > 3 else plain)


def _int(v, low: int, high: int) -> int:
    n = int(v)
    if not low <= n <= high:
        raise ValueError(f"{n} is not between {low} and {high}")
    return n


def _game(year: int, g: dict) -> dict:
    """One of Kenya's games: the score from Kenya's side, the points won or lost, and the place before and after it."""
    a, b = ("home", "away") if g["home_team_short_code"] == "KEN" else ("away", "home")
    so = [_int(g.get(f"{x}ps") or 0, 0, 30) for x in (a, b)]
    day = datetime.strptime(f"{g['date']} {_int(year, 2015, 2100)}", "%d %b %Y")
    points = float(g[f"{a}_team_points"])
    if abs(points) > 2000:
        raise ValueError("points")
    return {"fih": _int(g["match_id"], 1, 10 ** 8), "date": day.strftime("%Y-%m-%d"), "opp": _name("", g["vs_team_name"]),
            "for": _int(g[f"{a}_team_score"], 0, 99), "against": _int(g[f"{b}_team_score"], 0, 99), **({"so": so} if so[0] != so[1] else {}),
            "points": round(points, 2), "before": _int(g[f"{a}_rank_before"], 1, 400), "after": _int(g[f"{a}_rank_after"], 1, 400)}


def parse(data) -> dict:
    """One file -> {updated, of, rank, points, africa: [{rank, name, points}], games?}. Raises when it is not what is expected."""
    ranks = data["ranks"]
    of = _int(len(ranks), 20, 400)
    africa = sorted(({"rank": _int(r["rank"], 1, of), "name": _name(r.get("team_short_code"), r.get("team")), "points": round(float(r["points"]), 2)}
                     for r in ranks if r.get("cf") == "Africa" or str(r.get("cf_code")).upper() == "AFHF" or r.get("team_short_code") == "KEN"), key=lambda r: r["rank"])
    mine = next((r for r in africa if r["name"] == KENYA), None)
    if not mine:
        raise ValueError("Kenya is not on it")
    out = {"updated": datetime.strptime(str(data["last_updated"]).split()[0], "%m/%d/%Y").strftime("%Y-%m-%d"),
           "of": of, "rank": mine["rank"], "points": mine["points"], "africa": africa}
    kenya = next((t for t in data.get("teams") or [] if t.get("team_short_code") == "KEN"), None)
    if kenya:
        games = [_game(v["year"], g) for v in kenya.get("vs") or [] for g in v.get("vs_teams") or []]
        out["games"] = sorted(games, key=lambda g: (g["date"], g["fih"]), reverse=True)[:60]
    return out


def _fetch(path: str):
    r = requests.get(BASE + path, timeout=30, stream=True, headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)", "Accept": "application/json"})
    r.raise_for_status()
    body = r.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(body) > MAX_BYTES:
        raise ValueError("file too large")
    return json.loads(body)


# ── what is shown ────────────────────────────────────────────────────────────
def _open(db):
    conn = db.get_connection()
    conn.execute("CREATE TABLE IF NOT EXISTS fih_rankings (name TEXT PRIMARY KEY, data_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.commit()
    return conn


def current(db) -> dict:
    """{ranking: {updated, of, rank, points, africa, games?}}: the last one read of each, else the one in the file."""
    if not _now:
        with open(FILE, encoding="utf-8") as f:
            found = json.load(f)["rankings"]
        conn = _open(db)
        try:
            for r in conn.execute("SELECT name, data_json FROM fih_rankings").fetchall():
                if r["name"] in FEEDS:
                    found[r["name"]] = json.loads(r["data_json"])
        finally:
            conn.close()
        _now.update(found)
    return _now


def run_once(db, force: bool = False, fetch=_fetch, clock=time.time) -> dict:
    """Called every ten minutes: reads the first ranking whose time has come (all six with force)."""
    if os.environ.get("RANKINGS_ENABLED", "1") == "0":
        STATUS["last_error"] = "turned off (RANKINGS_ENABLED=0)"
        return STATUS
    have = current(db)
    due = [k for k in FEEDS if force or clock() >= _next.get(k, 0)]
    for key in due if force else due[:1]:
        at = datetime.now().isoformat(timespec="seconds")
        try:
            new = parse(fetch(FEEDS[key]))
        except Exception as e:  # noqa: BLE001: the network, or a file that is not what it was
            STATUS["last_error"] = f"{key}: {type(e).__name__}: {str(e)[:120]}"
            log.warning("FIH ranking, %s", STATUS["last_error"])
            _next[key] = clock() + AGAIN
            continue
        _next[key] = clock() + EVERY
        STATUS["read"][key] = at
        STATUS.update(last_ok=at, last_error="")
        if new == have.get(key):
            continue
        if new["rank"] != have[key]["rank"]:
            log.info("FIH ranking, %s: Kenya %s, before %s", key, new["rank"], have[key]["rank"])
        conn = _open(db)
        try:
            conn.execute("INSERT INTO fih_rankings (name, data_json, updated_at) VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at",
                         (key, json.dumps(new, ensure_ascii=False), at))
            conn.commit()
        finally:
            conn.close()
        have[key] = new
    return STATUS
