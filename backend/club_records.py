"""
club_records.py: which places of a table lead where, who has won a league, and a club's titles and records.

The titles are those of the seasons we know (2009 on). The records come from the results we hold, so runs of games are
only counted through seasons of which we have every game of the club.
"""
from season_stats import longest_run

# Places of a table that lead to something: (first, last, up or down, what), counted from the bottom when negative.
# Confirmed by Geofry, who has played in these leagues since 2016, on 28 December 2026.
# - Africa's club cup: "a top-three finish guarantees qualification" (KHU's magazine Hockey Jamii, December 2026, p. 13).
# - Up and down: the last two of each Premier League went down and two came up after every season since 2022 (our own
#   tables; Hockey Jamii of February and November 2026). The Super League Men works the same way; there is no women's
#   league below the Super League.
# - National League: the first two of each zone play for promotion (KHU's calendar of 2026).
ZONES = {
    "PLM": [(1, 3, "up", "Africa club cup"), (-2, -1, "down", "Relegation")],
    "PLW": [(1, 3, "up", "Africa club cup"), (-2, -1, "down", "Relegation")],
    "SLM": [(1, 2, "up", "Promotion"), (-2, -1, "down", "Relegation")],
    "SLW": [(1, 2, "up", "Promotion")],
    **{f"NLM-{zone}": [(1, 2, "up", "Play-offs")] for zone in ("EZ", "CZ", "WZ", "SZ")},
}


def zones(short: str, teams: int) -> list:
    """[{from, to, kind: up or down, label}] of a league's table with that many teams; nothing for a tiny table."""
    at = lambda n: n if n > 0 else teams + 1 + n
    return [{"from": at(a), "to": at(b), "kind": kind, "label": label} for a, b, kind, label in ZONES.get(short, [])] if teams >= 6 else []


_int = lambda r, k: int(r.get(k) or 0)


def champion(rows: list, listed: int = 0) -> dict:
    """The table row of the club that has won the league, or None while another can still catch it. Everybody plays
    everybody twice, unless KHU lists more games than that for a club (listed: the most it lists for one)."""
    if len(rows) < 4 or not _int(rows[0], "played"):
        return None
    season = max(2 * (len(rows) - 1), listed)
    left = [max(0, season - _int(r, "played")) for r in rows]
    best = max(_int(r, "points") + 3 * n for r, n in list(zip(rows, left))[1:])
    return rows[0] if best < _int(rows[0], "points") or not any(left) else None


def certain(rows: list, place: int) -> bool:
    """Does the club in this place (1: the first) keep it, whatever still happens? Everybody plays everybody twice."""
    if len(rows) < 4 or not 1 <= place <= len(rows) or not _int(rows[0], "played"):
        return False
    left = [max(0, 2 * (len(rows) - 1) - _int(r, "played")) for r in rows]
    now, most, i = [_int(r, "points") for r in rows], [_int(r, "points") + 3 * n for r, n in zip(rows, left)], place - 1
    return not any(left) or max(most[place:], default=-1) < now[i] and most[i] < min(now[:i], default=10 ** 6)


def titles(seasons: list, is_club) -> list:
    """A club's titles, the highest league first: [{league, short, tier, club: the name it had then, years: newest first}].
    seasons: past_data.index()."""
    found = {}
    for s in seasons:
        for lg in s["leagues"]:
            if lg["won"] and is_club(lg["won"]["club"], lg["gender"]):
                t = found.setdefault((lg["short"], lg["won"]["club"]), {"league": lg["name"], "short": lg["short"], "tier": lg["tier"], "club": lg["won"]["club"], "years": []})
                t["years"].append(s["label"])
    for t in found.values():
        t["years"].sort(reverse=True)
    return sorted(found.values(), key=lambda t: (t["tier"], -int(t["years"][0]), -len(t["years"])))


def best_finish(places: list) -> dict:
    """places: [(season, league name, tier, position)] -> {position, league, tier, years: newest first} of the best, or None."""
    if not places:
        return None
    tier, position = min((t, p) for _, _, t, p in places)
    best = [(season, league) for season, league, t, p in places if (t, p) == (tier, position)]
    return {"position": position, "league": max(best)[1], "tier": tier, "years": sorted({s for s, _ in best}, reverse=True)}


def records(games: list, whole: set, now: set = frozenset()) -> dict:
    """games: a club's games as team_history gives them, each with its season. whole: the seasons of which we hold all of
    them. {biggest_win, biggest_defeat, most_goals: a game or None; unbeaten, winning: {value, first, last, on} or None}.
    on: the run is still going, up to the club's last game, in a season being played now."""
    margin = lambda g: g["goals_for"] - g["goals_against"]
    total = lambda g: g["goals_for"] + g["goals_against"]
    pick = lambda key, least: max((g for g in games if key(g) >= least), key=lambda g: (key(g), total(g), g["date"]), default=None)
    # games in the order played, cut wherever a season is missing or has gaps
    spells, last = [], None
    for g in sorted((g for g in games if g["season"] in whole and len(g["date"]) == 10), key=lambda g: (g["season"], g["date"], g["time"])):
        if last is None or int(g["season"]) - int(last) > 1:
            spells.append([])
        spells[-1].append((g["goals_for"], g["goals_against"], g))
        last = g["season"]
    newest = max((g["date"] for g in games if g["season"] in now), default="")
    runs = lambda keeps: [{**r, "on": r["on"] and r["last"] == newest} for r in (longest_run(s, keeps) for s in spells) if r and r["value"] > 2]
    run = lambda keeps: max(runs(keeps), key=lambda r: (r["value"], r["last"]), default=None)
    return {"biggest_win": pick(margin, 1), "biggest_defeat": pick(lambda g: -margin(g), 1), "most_goals": pick(total, 1),
            "unbeaten": run(lambda gf, ga: gf >= ga), "winning": run(lambda gf, ga: gf > ga)}
