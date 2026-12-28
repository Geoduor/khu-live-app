"""
kenya.py: Kenya's national teams: every game on record, the squads, Kenya's finishes, and what comes next.

The past is in past_data/kenya.json, read once, on 28 December 2026, from the match system of FIH, the world hockey
federation (tms.fih.ch). All 1,960 competitions in it were looked through; Kenya played in 53 of them. FIH has the
Olympic Games and World Cups of old, and African tournaments since 2013. Finishes from before that come from the African
Hockey Federation's own list and from Wikipedia (`older`; the sources are named in seo_kenya.SOURCES).

What is new comes from the app's own tournaments, filled in while they are played by tms_feed.py and fih_feed.py.

How things are counted:
  - A walkover is on the list of games, but in no total: nobody played.
  - A game level after full time counts as drawn, also when a shoot-out decided who went through.
  - Hockey5s is a different game, with five players and many more goals, so its numbers are always kept apart.

Pure functions: rows in, rows out. No database and no network here.
"""
import functools
import json
import os
import re

import match_plan
from seo_tournaments import placing, split_stage, stage_label

FILE = os.path.join(os.path.dirname(__file__), "past_data", "kenya.json")
KENYA = "Kenya"
TEAMS = {  # what a team is called on its page, and on the buttons
    "men": ("Kenya men", "Men"), "women": ("Kenya women", "Women"),
    "men-u21": ("Kenya under-21 men", "U21 men"), "women-u21": ("Kenya under-21 women", "U21 women"),
    "men-u18": ("Kenya under-18 men", "U18 men"), "women-u18": ("Kenya under-18 women", "U18 women"),
}
SIDES = {"men": {"men", "boys", ""}, "women": {"women", "ladies", "girls"}}
# Competitions whose finishes are listed, the biggest first. Qualifiers, test matches and the World League are not.
MAJOR = ("Olympic Games", "World Cup", "Commonwealth Games", "Africa Cup of Nations", "African Games", "Hockey5s World Cup", "Junior World Cup",
         "Junior Africa Cup", "Youth Olympic Games", "Youth Hockey5s World Cup", "African Youth Games", "Youth Africa Cup")
SCORERS_SINCE = "2013"  # from then on FIH names the scorers of all of Kenya's tournaments
_NATIONAL = re.compile(r"\b(africa cup|african games|african youth games|world cup|olympic|commonwealth|nations cup|test match)", re.I)
_CLUBS = re.compile(r"\bclubs?\b", re.I)


# ── the past ─────────────────────────────────────────────────────────────────
@functools.lru_cache(maxsize=1)
def _past() -> dict:
    with open(FILE, encoding="utf-8") as f:
        return json.load(f)


def caps(side: str, name: str) -> int:
    """How often FIH has this player in Kenya's senior eleven-a-side team; 0 when it does not say."""
    return _past()["caps"].get(side, {}).get(name, 0)


@functools.lru_cache(maxsize=1)
def _pages() -> dict:
    """{(men or women, name): KHU's page of the player}, from the squads so far."""
    return {(e["team"].split("-")[0], p["name"]): p["khu"] for e in _past()["events"] for p in e.get("squad") or [] if p.get("khu")}


def dress(squad: list, side: str, senior: bool, find=lambda name, side: "") -> list:
    """A new squad as FIH gives it (tms_feed.squad) with the names the players go by at KHU, and their pages there.
    find(name, side) -> KHU's page of a player who is new to the squad."""
    out = []
    for p in squad:
        name = _past()["names"][side].get(p["fih"], p["name"])
        khu, before = _pages().get((side, name)) or find(name, side), caps(side, name) if senior else 0
        n = max(p["caps"], before and before + p["games"]) if senior else 0  # FIH knows some players twice
        out.append({**{k: v for k, v in p.items() if k not in ("fih", "caps")}, "name": name, **({"caps": n} if n else {}), **({"khu": khu} if khu else {})})
    return out


# ── the app's tournaments ────────────────────────────────────────────────────
def age(name: str) -> str:
    return "-u18" if re.search(r"\bu-?18|youth", name, re.I) else "-u21" if re.search(r"\bu-?21|junior", name, re.I) else ""


def is_five(name: str) -> bool:
    return bool(re.search(r"5s\b|youth africa cup|african youth games|youth olympic", name, re.I))


def national(t: dict, games: list) -> bool:
    """Is this a tournament of countries, with Kenya in it or likely to be? (Not one of clubs.)"""
    if _CLUBS.search(t.get("name") or ""):
        return False
    return any(KENYA in (m["home_team"], m["away_team"]) for m in games) or (not games and bool(_NATIONAL.search(t.get("name") or "")))


def _game(m: dict, live: dict = None) -> dict:
    """A game of one of the app's tournaments, seen from Kenya's side. for and against are left out until it is over."""
    home = m["home_team"] == KENYA
    mine, theirs = ("home", "away") if home else ("away", "home")
    out = {"date": (m.get("date") or "")[:10], "stage": stage_label(split_stage(m)[1]), "opp": m[f"{theirs}_team"], "id": m["match_id"]}
    if len(m.get("date") or "") >= 16:
        out["time"] = m["date"][11:16]
    if m.get("venue"):
        out["venue"] = m["venue"]
    if not home:
        out["away"] = True
    if m.get("home_score") is not None:
        out.update({"for": m[f"{mine}_score"], "against": m[f"{theirs}_score"]})
        if m.get("home_so") is not None and m.get("away_so") is not None:
            out["so"] = [m[f"{mine}_so"], m[f"{theirs}_so"]]
    elif live:
        out["live"] = {"for": live[f"{mine}_score"], "against": live[f"{theirs}_score"], "status": live.get("status") or "Live"}
    return out


def of_tournament(t: dict, games: list, today: str, extra: dict = None, live_of=None) -> list:
    """What one of the app's tournaments is for Kenya: one event for the men, one for the women, or nothing. Before the
    fixtures are out an event has no games. extra: {side: {squad, coach, pos, of}} from tms_feed.py. live_of(match id) -> score."""
    if not national(t, games):
        return []
    out, name = [], (t.get("name") or "").strip()
    start, end = t.get("start_date") or "", t.get("end_date") or t.get("start_date") or ""
    year = start[:4]
    for side, words in SIDES.items():
        division = [m for m in games if split_stage(m)[0].lower() in words]
        mine = [m for m in division if KENYA in (m["home_team"], m["away_team"])]
        if not mine and (division or not start or end < today):
            continue  # Kenya is not in it, or nothing is known about how it went
        more = (extra or {}).get(side) or {}
        teams = {n for m in division if (m.get("group_name") or "").strip() for n in (m["home_team"], m["away_team"])}
        pos, of = more.get("pos") or placing(KENYA, mine), more.get("of") or len(teams)
        out.append({"id": f"{t['id']}.{side}", "team": side + age(name), **({"five": True} if is_five(name) else {}),
                    "name": name if re.search(r"\b(19|20)\d\d\b", name) else f"{name} {year}".strip(), "place": (t.get("venue") or "").split(",")[-1].strip(), "venue": t.get("venue") or "",
                    "start": start, "end": end, "tid": t["id"], "games": [_game(m, live_of and live_of(m["match_id"])) for m in sorted(mine, key=lambda m: m.get("date") or "9999")],
                    **({"pos": pos, "of": of} if pos and of else {}), **{k: more[k] for k in ("squad", "coach") if more.get(k)}})
    return out


def events(tournaments: list, today: str, extra_of=None, live_of=None) -> list:
    """Every event of every Kenyan team, newest first. tournaments: [(tournament, its games)]."""
    past = _past()["events"]
    known = {e["tid"] for e in past if e.get("tid")}
    new = [e for t, games in tournaments if t["id"] not in known for e in of_tournament(t, games, today, extra_of and extra_of(t["id"]), live_of)]
    return sorted(new + past, key=lambda e: (e["start"], e["end"]), reverse=True)


# ── counting ─────────────────────────────────────────────────────────────────
def played(games: list) -> list:
    return [g for g in games if g.get("for") is not None and not g.get("forfeit")]


def record(games: list) -> dict:
    games = played(games)
    return {"played": len(games), "won": sum(g["for"] > g["against"] for g in games), "drawn": sum(g["for"] == g["against"] for g in games),
            "lost": sum(g["for"] < g["against"] for g in games), "for": sum(g["for"] for g in games), "against": sum(g["against"] for g in games)}


def opponents(evs: list) -> list:
    """Kenya's record against every country, the most played first."""
    games = {}
    for e in evs:
        for g in played(e["games"]):
            games.setdefault(g["opp"], []).append(g)
    rows = [{"opp": opp, **record(gs)} for opp, gs in games.items()]
    return sorted(rows, key=lambda r: (-r["played"], r["opp"]))


def scorers(evs: list, limit: int = 10) -> list:
    """Goals for Kenya at these events, from the squads: [{name, goals, games, khu}]. One goal is not listed."""
    rows = {}
    for e in evs:
        for p in e.get("squad") or [] if e["start"] >= SCORERS_SINCE else []:
            r = rows.setdefault(p["name"], {"name": p["name"], "goals": 0, "games": 0})
            r["goals"] += p["goals"]
            r["games"] += p["games"]
            if p.get("khu"):
                r["khu"] = p["khu"]
    return sorted((r for r in rows.values() if r["goals"] > 1), key=lambda r: (-r["goals"], r["games"], r["name"]))[:limit]


def finishes(team: str, evs: list) -> list:
    """Kenya's places at the big competitions: [{name, places: [[year, place]], best, years (of the best)}]."""
    places = {name: {y: p for y, p in rows} for name, rows in _past()["older"].get(team, {}).items()}
    for e in evs:
        name = re.sub(r"^FIH\s+|\s+\d{4}$", "", e["name"])
        if e.get("pos") and name in MAJOR:
            places.setdefault(name, {})[int(e["name"][-4:]) if e["name"][-4:].isdigit() else int(e["start"][:4])] = e["pos"]
    out = []
    for name in MAJOR:
        if name in places:
            best = min(places[name].values())
            out.append({"name": name, "places": sorted(([y, p] for y, p in places[name].items()), reverse=True), "best": best,
                        "years": sorted(y for y, p in places[name].items() if p == best)})
    return out


def coming(evs: list, today: str):
    """The event that is on now or comes next, with its next game (live, or the first one without a score) and the way to
    the ground; None if nothing is planned. out: are the fixtures out?"""
    ahead = sorted((e for e in evs if e["end"] >= today), key=lambda e: e["start"])
    if not ahead:
        return None
    e = ahead[0]
    todo = [g for g in e["games"] if g.get("for") is None]
    game, ground = next((g for g in todo if g.get("live")), todo[0] if todo else None), match_plan.ground(e.get("venue"))
    return {**{k: e[k] for k in ("id", "team", "name", "place", "venue", "start", "end", "tid") if e.get(k)}, **({"ground": ground} if ground else {}),
            "out": bool(e["games"]), "game": game}


# ── the pages ────────────────────────────────────────────────────────────────
def _people(rows: list, person) -> list:
    """Squad rows with `player` (the id of the player's page here) instead of KHU's page. Players the admin took off the app are left out."""
    out = []
    for p in rows:
        pid = person(p["khu"]) if p.get("khu") else ""
        if pid is not None:
            out.append({**{k: v for k, v in p.items() if k != "khu"}, **({"player": pid} if pid else {})})
    return out


def team_page(team: str, every: list, today: str, person=lambda khu: "") -> dict:
    """Everything about one team. person(KHU's page of a player) -> the id of their page here, "" if none, None if they are hidden."""
    mine = [e for e in every if e["team"] == team]
    side = team.split("-")[0]
    senior = team == side
    out = []
    for e in mine:
        squad = [{**p, **({"caps": n} if senior and not e.get("five") and (n := p.get("caps") or caps(side, p["name"])) else {})} for p in e.get("squad") or []]
        out.append({**e, **record(e["games"]), **({"squad": _people(squad, person)} if squad else {})})
    kinds = [(five, [e for e in mine if bool(e.get("five")) == five]) for five in (False, True)]
    name, short = TEAMS[team]
    return {"team": team, "name": name, "short": short, "teams": [{"key": k, "name": n, "short": s} for k, (n, s) in TEAMS.items()],
            "next": coming(mine, today), "events": out, "finishes": finishes(team, mine),
            "kinds": [{"five": five, "record": record([g for e in evs for g in e["games"]]), "since": min(e["start"][:4] for e in evs if played(e["games"])),
                       "opponents": opponents(evs), "scorers": _people(scorers(evs), person)} for five, evs in kinds if any(played(e["games"]) for e in evs)]}


def front(every: list, today: str) -> dict:
    """For the home screen and the list of teams: which teams there are, and what each plays next."""
    nexts = {k: coming([e for e in every if e["team"] == k], today) for k in TEAMS}
    ahead = sorted((n for n in nexts.values() if n), key=lambda n: ((n["game"] or {}).get("date") or n["start"], (n["game"] or {}).get("time") or ""))
    return {"teams": [{"key": k, "name": n, "short": s, "next": nexts[k]} for k, (n, s) in TEAMS.items()], "next": ahead[0] if ahead else None}


def of_player(pages: set, every: list) -> list:
    """Where a player was in Kenya's squad, newest first: [{id, team, short, event, start, games, goals, captain}]. pages: every KHU page of theirs."""
    out = []
    for e in every:
        for p in e.get("squad") or []:
            if p.get("khu") in pages:
                out.append({"id": e["id"], "team": e["team"], "short": TEAMS[e["team"]][1], "event": e["name"], "start": e["start"], "games": p["games"], "goals": p["goals"],
                            **({"captain": True} if p.get("captain") else {}), "name": p["name"]})
    return out


# ── alerts ───────────────────────────────────────────────────────────────────
def alert_data(every: list) -> dict:
    """Kenya's games of the app's own tournaments in the shape matchday_push.py compares: {fixtures, live, results}."""
    out = {"fixtures": [], "live": [], "results": []}
    for e in every:
        for g in (g for g in e["games"] if g.get("id")):
            score = g if g.get("for") is not None else g.get("live")
            home, away = (g["opp"], KENYA) if g.get("away") else (KENYA, g["opp"])
            hs, as_ = (None, None) if not score else (score["against"], score["for"]) if g.get("away") else (score["for"], score["against"])
            row = {"home_team": home, "away_team": away, "home_score": hs, "away_score": as_, "date": f"{g['date']} {g.get('time', '')}".strip(),
                   "league": f"{e['name']}, {TEAMS[e['team']][1]}", "league_short": g["id"], "match_url": "",
                   "app_link": f"/#/tournaments/t/{e['tid']}/{e['team'].split('-')[0]}/matches"}
            out["results" if g.get("for") is not None else "live" if g.get("live") else "fixtures"].append(row)
    return out
