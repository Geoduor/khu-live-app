"""
season_stats.py: what the results of one league in one season add up to: goals, clean sheets, unbeaten runs, the
biggest wins, and the players with the most goals and cards.

The clubs' goals are those of the league table. Clean sheets and unbeaten runs are counted from the games we hold, so
they are only given when we hold nearly all of them (2019 has 27 of 90); `complete` says whether we do. A club that
lacks a game has no unbeaten run (it may have lost it), and then there is no home or away table either: a point short.
"""

ENOUGH = 0.9  # share of a season's games we must hold before counting anything from them


def _order(g: dict) -> tuple:
    return (g["date"], g.get("time") or "")


def _teams(games: list) -> dict:
    """{club: [(goals for, goals against, game)]}, in the order played."""
    out = {}
    for g in sorted(games, key=_order):
        out.setdefault(g["home_team"], []).append((g["home_score"], g["away_score"], g))
        out.setdefault(g["away_team"], []).append((g["away_score"], g["home_score"], g))
    return out


def longest_run(results: list, keeps) -> dict:
    """The longest run of games for which keeps(goals for, against) holds: {value, first, last, on: still going}."""
    best, start = None, None
    for i, (gf, ga, _) in enumerate(results):
        if not keeps(gf, ga):
            start = None
            continue
        start = i if start is None else start
        if not best or i - start + 1 >= best[1] - best[0] + 1:
            best = (start, i)
    if not best:
        return None
    return {"value": best[1] - best[0] + 1, "first": results[best[0]][2]["date"], "last": results[best[1]][2]["date"],
            "on": best[1] == len(results) - 1}


def _ranked(rows: list, best=max) -> list:
    """[{team, value, …}] by value, best first; equal values in the order of the club's name."""
    return sorted(rows, key=lambda r: (-r["value"] if best is max else r["value"], r["team"].lower()))


def _ground(games: list, side: str) -> list:
    """The table of the home or the away games alone: [{team, value: points, games, won, drawn, lost, goal_diff}]."""
    other, out = "away" if side == "home" else "home", {}
    for g in games:
        r = out.setdefault(g[f"{side}_team"], {"team": g[f"{side}_team"], "value": 0, "games": 0, "won": 0, "drawn": 0, "lost": 0, "goal_diff": 0})
        by = g[f"{side}_score"] - g[f"{other}_score"]
        r["games"] += 1
        r["goal_diff"] += by
        r["won" if by > 0 else "lost" if by < 0 else "drawn"] += 1
        r["value"] = 3 * r["won"] + r["drawn"]
    return sorted(out.values(), key=lambda r: (-r["value"], -r["goal_diff"], r["team"].lower()))


def team_figures(games: list, table: list, season: int = 0) -> dict:
    """{complete, attack, defence, clean_sheets, unbeaten, home, away}: lists of {team, value, games} (unbeaten also first,
    last, on; home and away: see _ground).
    season: how many games the whole season had, where the table does not say. With neither, nothing says it is all."""
    num = lambda r, k: int(r.get(k) or 0)
    held, played = _teams(games), max(season, sum(num(r, "played") for r in table) / 2)
    complete = bool(games) and played > 0 and len(games) >= ENOUGH * played
    goals = [(r["team"], num(r, "goals_for"), num(r, "goals_against"), num(r, "played")) for r in table if num(r, "played")]
    if not any(gf or ga for _, gf, ga, _ in goals):
        goals = [(t, sum(r[0] for r in rs), sum(r[1] for r in rs), len(rs)) for t, rs in held.items()] if complete else []
    attack = [{"team": t, "value": gf, "games": n} for t, gf, _, n in goals]
    defence = [{"team": t, "value": ga, "games": n} for t, _, ga, n in goals]
    dated = complete and all(len(g["date"]) == 10 for g in games)
    each = 2 * season / len(table) if table else 0  # how many games a club has in a whole season
    lacks = {r["team"] for r in table if len(held.get(r["team"], ())) < max(each, num(r, "played"))}
    clean = [{"team": t, "value": sum(ga == 0 for _, ga, _ in rs), "games": len(rs)} for t, rs in held.items()] if complete else []
    runs = [{"team": t, "games": len(rs), **(longest_run(rs, lambda gf, ga: gf >= ga) or {"value": 0})} for t, rs in held.items() if t not in lacks] if dated else []
    return {"complete": complete, "attack": _ranked(attack), "defence": _ranked(defence, min),
            "clean_sheets": _ranked([r for r in clean if r["value"]]),
            "unbeaten": _ranked([r for r in runs if r["value"] > 1]),
            **{side: _ground(games, side) if complete and not lacks and len(games) >= season else [] for side in ("home", "away")}}


def game_figures(games: list) -> dict:
    """Totals, and the games that stand out: {games, goals, home_wins, draws, away_wins, biggest_wins, most_goals}."""
    margin = lambda g: abs(g["home_score"] - g["away_score"])
    total = lambda g: g["home_score"] + g["away_score"]
    pick = lambda key, least: [g for g in sorted(games, key=lambda g: (-key(g), -total(g), g["date"])) if key(g) >= least][:3]
    return {"games": len(games), "goals": sum(map(total, games)),
            "home_wins": sum(g["home_score"] > g["away_score"] for g in games),
            "draws": sum(g["home_score"] == g["away_score"] for g in games),
            "away_wins": sum(g["home_score"] < g["away_score"] for g in games),
            "biggest_wins": pick(margin, 3), "most_goals": pick(total, 5)}


def tally(games: list) -> list:
    """Goals and cards by player and club, from the games that name them; player_id where a game gives it."""
    people = {}
    for g in games:
        for x in (g.get("scorers") or []) + (g.get("cards") or []):
            club, name = g.get("home_team") if x.get("team") == "home" else g.get("away_team"), (x.get("player_name") or "").strip()
            if club and name:
                short = (g.get("league_short") or "").upper()
                p = people.setdefault((short, club.lower(), name.lower()), {
                    "league_short": short, "team_name": club, "player_name": name,
                    "goals": 0, "appearances": 0, "green_cards": 0, "yellow_cards": 0, "red_cards": 0})
                p[f"{x['card_type']}_cards" if x.get("card_type") else "goals"] += 1
                if x.get("player_id"):
                    p["player_id"] = x["player_id"]
    return list(people.values())


def by_goals(people: list) -> list:
    """Everybody with a goal, most first."""
    return sorted((p for p in people if p.get("goals")), key=lambda p: (-p["goals"], p["player_name"].lower()))


def by_cards(people: list) -> list:
    """Everybody with a card, the worst colour first."""
    count = lambda p: tuple(-(p.get(f"{c}_cards") or 0) for c in ("red", "yellow", "green"))
    return sorted((p for p in people if any(count(p))), key=lambda p: (count(p), p["player_name"].lower()))


def named(games: list) -> dict:
    """How much of the season the players' figures cover: {games: with a scorer or card named, goals: with a scorer}."""
    return {"games": sum(bool(g.get("scorers") or g.get("cards")) for g in games), "goals": sum(len(g.get("scorers") or []) for g in games)}
