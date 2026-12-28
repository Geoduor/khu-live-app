"""
kenya.py: Kenya's national teams: every game on record, the squads, Kenya's finishes, and what comes next.

The past is in past_data/kenya.json, read once, on 28 December 2026, from the match system of FIH, the world hockey
federation (tms.fih.ch). All 1,960 competitions in it were looked through; Kenya played in 53 of them. FIH has the
Olympic Games and World Cups of old, and African tournaments since 2013. Finishes from before that come from the African
Hockey Federation's own list and from Wikipedia (`older`; the sources are named in seo_kenya.SOURCES).

What is new comes from the app's own tournaments, filled in while they are played by tms_feed.py and fih_feed.py. Kenya's place on
the world ranking is from rankings.py, the way to the Olympic Games and the Junior World Cup from kenya_road.py, and one game in
full (line-ups, scorers, umpires) from tms_games.py, by the game's number at FIH (`fih`).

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

import kenya_road
import match_plan
import tms_pages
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
RANKED = {"men": ("men", "men-5s"), "women": ("women", "women-5s"), "men-u21": ("men-u21",), "women-u21": ("women-u21",)}  # rankings.py: the eleven first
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


@functools.lru_cache(maxsize=2)
def _aliases(side: str) -> dict:
    """{a name as FIH has it: the name the player goes by at KHU}, for those who differ."""
    return {tms_pages.person(raw): name for raw, name in _past()["names"][side].items()}


def known_as(name: str, side: str) -> str:
    """The name a player of Kenya's goes by at KHU, for the one FIH has. side: "men" or "women"."""
    return _aliases(side).get(name, name)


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


def _game(m: dict, live: dict = None, number: int = 0) -> dict:
    """A game of one of the app's tournaments, seen from Kenya's side. for and against are left out until it is over. number: the one
    it has at FIH."""
    home = m["home_team"] == KENYA
    mine, theirs = ("home", "away") if home else ("away", "home")
    out = {"date": (m.get("date") or "")[:10], "stage": stage_label(split_stage(m)[1]), "opp": m[f"{theirs}_team"], "id": m["match_id"]}
    if len(m.get("date") or "") >= 16:
        out["time"] = m["date"][11:16]
    if m.get("venue"):
        out["venue"] = m["venue"]
    if number:
        out["fih"] = number
    if not home:
        out["away"] = True
    if m.get("home_score") is not None:
        out.update({"for": m[f"{mine}_score"], "against": m[f"{theirs}_score"]})
        if m.get("home_so") is not None and m.get("away_so") is not None:
            out["so"] = [m[f"{mine}_so"], m[f"{theirs}_so"]]
    elif live:
        out["live"] = {"for": live[f"{mine}_score"], "against": live[f"{theirs}_score"], "status": live.get("status") or "Live"}
    return out


def of_tournament(t: dict, games: list, today: str, extra: dict = None, live_of=None, number_of=None) -> list:
    """What one of the app's tournaments is for Kenya: one event for the men, one for the women, or nothing. Before the
    fixtures are out an event has no games. extra: {side: {squad, coach, pos, of, prizes}} from tms_feed.py. live_of(match id) -> score.
    number_of(tournament, match id) -> the game's number at FIH."""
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
                    "start": start, "end": end, "tid": t["id"], "games": [_game(m, live_of and live_of(m["match_id"]), number_of(t["id"], m["match_id"]) if number_of else 0) for m in sorted(mine, key=lambda m: m.get("date") or "9999")],
                    **({"pos": pos, "of": of} if pos and of else {}), **{k: more[k] for k in ("squad", "coach", "prizes") if more.get(k)}})
    return out


def events(tournaments: list, today: str, extra_of=None, live_of=None, number_of=None) -> list:
    """Every event of every Kenyan team, newest first. tournaments: [(tournament, its games)]."""
    past = _past()["events"]
    known = {e["tid"] for e in past if e.get("tid")}
    new = [e for t, games in tournaments if t["id"] not in known for e in of_tournament(t, games, today, extra_of and extra_of(t["id"]), live_of, number_of)]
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


def records(evs: list) -> dict:
    """The biggest win and defeat, and the most goals of one player at one tournament: {win, defeat: a game with its event, goals:
    {name, goals, games, khu, event}}; None for what there is not. Of equals the newest is named."""
    games = [{**g, "event": {"id": e["id"], "name": e["name"]}} for e in evs for g in played(e["games"])]
    pick = lambda sign: max((g for g in games if sign * (g["for"] - g["against"]) > 0), key=lambda g: (sign * (g["for"] - g["against"]), g["for"] + g["against"], g["date"]), default=None)
    squads = [{**p, "event": {"id": e["id"], "name": e["name"]}, "at": e["start"]} for e in evs if e["start"] >= SCORERS_SINCE for p in e.get("squad") or [] if p["goals"] > 1]
    top = max(squads, key=lambda p: (p["goals"], -p["games"], p["at"]), default=None)
    return {"win": pick(1), "defeat": pick(-1), "goals": top and {k: top[k] for k in ("name", "goals", "games", "event", "khu") if k in top}}


# FIH's count of caps has few players from before 2013. The one whose number FIH has written about:
LEGENDS = {"men": {"name": "Avtar Singh Sohal", "games": 167, "from": 1957, "to": 1972, "source": "https://www.fih.hockey/general/news/kenyan-legend-recalls-glory-days"}}


def most_caps(side: str, evs: list, limit: int = 10) -> list:
    """Who played most for the senior eleven, as FIH counts it: [{name, caps, khu}]. evs: the team's events, new ones too."""
    rows = {name: {"name": name, "caps": n} for name, n in _past()["caps"][side].items()}
    for p in (p for e in evs if not e.get("five") for p in e.get("squad") or []):
        r = rows.setdefault(p["name"], {"name": p["name"], "caps": 0})
        r["caps"] = max(r["caps"], p.get("caps") or 0)
        if p.get("khu"):
            r["khu"] = p["khu"]
    return sorted(rows.values(), key=lambda r: (-r["caps"], r["name"]))[:limit]


def prizes(evs: list) -> list:
    """Prizes Kenyans won at tournaments, newest first: [{name, what: ["Top scorer", ...], event, khu}]."""
    out = []
    for e in evs:
        won = {}
        for p in e.get("prizes") or []:
            won.setdefault(p["name"], []).append(p["what"])
        pages = {p["name"]: p["khu"] for p in e.get("squad") or [] if p.get("khu")}
        out += [{"name": n, "what": what, "event": {"id": e["id"], "name": e["name"]}, **({"khu": pages[n]} if n in pages else {})} for n, what in won.items()]
    return out


def ranking(team: str, rankings: dict, evs: list) -> list:
    """Kenya's places on FIH's world rankings (rankings.py), the eleven first: [{five, updated, of, rank, points, place: in Africa,
    africa, games: each with the tournament it was played at}]."""
    at = {(g["date"], g["opp"]): (e, g) for e in evs for g in e["games"]}
    where = lambda e, g: {"event": {"id": e["id"], "name": e["name"]}, **({"fih": g["fih"]} if g.get("fih") else {})}
    out = []
    for key in RANKED.get(team, ()):
        r = rankings.get(key)
        if not r:
            continue
        games = [{**{k: v for k, v in g.items() if k != "fih"}, **(where(*ours) if (ours := at.get((g["date"], g["opp"]))) else {})} for g in r.get("games") or []]
        out.append({"five": key.endswith("5s"), **{k: r[k] for k in ("updated", "of", "rank", "points", "africa")},
                    "place": next(i for i, a in enumerate(r["africa"], 1) if a["name"] == KENYA), **({"games": games} if games else {})})
    return out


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


def team_page(team: str, every: list, today: str, person=lambda khu: "", rankings: dict = None) -> dict:
    """Everything about one team. person(KHU's page of a player) -> the id of their page here, "" if none, None if they are hidden.
    rankings: rankings.current()."""
    mine = [e for e in every if e["team"] == team]
    side = team.split("-")[0]
    senior = team == side
    out = []
    for e in mine:
        squad = [{**p, **({"caps": n} if senior and not e.get("five") and (n := p.get("caps") or caps(side, p["name"])) else {})} for p in e.get("squad") or []]
        out.append({**{k: v for k, v in e.items() if k != "prizes"}, **record(e["games"]), **({"squad": _people(squad, person)} if squad else {})})
    best = {five: records([e for e in mine if bool(e.get("five")) == five]) for five in (False, True)}
    for r in best.values():
        r["goals"] = next(iter(_people([r["goals"]], person)), None) if r["goals"] else None
    kinds = [(five, [e for e in mine if bool(e.get("five")) == five]) for five in (False, True)]
    name, short = TEAMS[team]
    return {"team": team, "name": name, "short": short, "teams": [{"key": k, "name": n, "short": s} for k, (n, s) in TEAMS.items()],
            "next": coming(mine, today), "events": out, "finishes": finishes(team, mine),
            "ranking": ranking(team, rankings or {}, mine), "road": kenya_road.road(team, mine, today),
            "caps": _people(most_caps(side, mine), person) if senior else [], "legend": LEGENDS.get(team), "prizes": _people(prizes(mine), person),
            "kinds": [{"five": five, "record": record([g for e in evs for g in e["games"]]), "since": min(e["start"][:4] for e in evs if played(e["games"])),
                       "opponents": opponents(evs), "scorers": _people(scorers(evs), person), "records": best[five]} for five, evs in kinds if any(played(e["games"]) for e in evs)]}


def past_games() -> dict:
    """{number at FIH: game} of every past game that has a page there."""
    return {g["fih"]: g for e in _past()["events"] for g in e["games"] if g.get("fih")}


def find_game(every: list, number: int) -> tuple:
    """The event and the game with this number at FIH, or None."""
    return next(((e, g) for e in every for g in e["games"] if g.get("fih") == number), None)


def named(sheet: dict, e: dict, person=lambda khu: "") -> dict:
    """A game as tms_games.py has it, with Kenya's players under the names they go by at KHU, and `player`, their page here. A player
    the admin took off the app is not named."""
    side, squad = e["team"].split("-")[0], {p["name"]: p["khu"] for p in e.get("squad") or [] if p.get("khu")}
    kenya = "home" if sheet["home"] == KENYA else "away" if sheet["away"] == KENYA else ""

    def who(name: str) -> dict:
        name = known_as(name, side)
        khu = squad.get(name) or _pages().get((side, name))
        pid = person(khu) if khu else ""
        return {"name": "" if pid is None else name, **({"player": pid} if pid else {})}

    def line(row: dict) -> dict:
        if row["team"] != kenya or not row["player"]:
            return row
        w = who(row["player"])
        return {**row, "player": w["name"], **({"id": w["player"]} if "player" in w else {})}

    lineups = {k: {**v, "players": [p for p in ({**p, **who(p["name"])} for p in v["players"]) if p["name"]]} if k == kenya else v for k, v in sheet["lineups"].items()}
    return {**sheet, "events": [line(x) for x in sheet["events"]], "kicks": [line(x) for x in sheet["kicks"]], "lineups": lineups}


def game_page(e: dict, g: dict, sheet: dict, person=lambda khu: "", rankings: dict = None) -> dict:
    """One game: the tournament, the two teams in the order they were listed, the score or the live one, what it did to Kenya's points
    and place on the world ranking, and `sheet`: what tms_games.py has of it, or None."""
    home, away = (g["opp"], KENYA) if g.get("away") else (KENYA, g["opp"])
    listed = lambda mine, theirs: [theirs, mine] if g.get("away") else [mine, theirs]
    if sheet:
        sheet = named(sheet if sheet["home"] == home else tms_pages.turned(sheet), e, person)
    moved = next((x for r in ranking(e["team"], rankings or {}, [e]) for x in r.get("games", ()) if (x["date"], x["opp"]) == (g["date"], g["opp"])), None)
    return {"number": g["fih"], "team": e["team"], "name": TEAMS[e["team"]][0], "event": {k: e[k] for k in ("id", "name", "place", "five", "tid") if e.get(k)},
            "home": home, "away": away, **{k: g[k] for k in ("date", "time", "stage", "aet") if g.get(k)}, "venue": g.get("venue") or (sheet or {}).get("venue") or "",
            "score": listed(g["for"], g["against"]) if g.get("for") is not None else None, "so": listed(*g["so"]) if g.get("so") else None,
            "live": {"score": listed(g["live"]["for"], g["live"]["against"]), "status": g["live"]["status"]} if g.get("live") else None,
            "ranking": {k: moved[k] for k in ("points", "before", "after")} if moved else None,
            "sheet": {k: sheet[k] for k in ("events", "kicks", "lineups", "officials")} if sheet else None, "source": f"{tms_pages.BASE}/matches/{g['fih']}"}


def front(every: list, today: str) -> dict:
    """For the home screen and the list of teams: which teams there are, and what each plays next."""
    nexts = {k: coming([e for e in every if e["team"] == k], today) for k in TEAMS}
    ahead = sorted((n for n in nexts.values() if n), key=lambda n: ((n["game"] or {}).get("date") or n["start"], (n["game"] or {}).get("time") or ""))
    return {"teams": [{"key": k, "name": n, "short": s, "next": nexts[k]} for k, (n, s) in TEAMS.items()], "next": ahead[0] if ahead else None}


def of_player(pages: set, every: list) -> list:
    """Where a player was in Kenya's squad, newest first: [{id, team, short, event, start, games, goals, captain, prizes}]. pages: every KHU page of theirs."""
    out = []
    for e in every:
        for p in e.get("squad") or []:
            if p.get("khu") in pages:
                won = [x["what"] for x in e.get("prizes") or [] if x["name"] == p["name"]]
                out.append({"id": e["id"], "team": e["team"], "short": TEAMS[e["team"]][1], "event": e["name"], "start": e["start"], "games": p["games"], "goals": p["goals"],
                            **({"captain": True} if p.get("captain") else {}), **({"prizes": won} if won else {}), "name": p["name"]})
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
