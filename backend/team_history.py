"""
team_history.py: every played match of a team across all seasons we hold, and
the past meetings of two teams (head-to-head).

The source is the permanent match archive (this season's matches are copied in
on every refresh, past seasons by the importer), kept in memory so a team page
or match page never waits on the database. The whole archive is read once a
day; in between, only a count, and only the newest rows when that has changed.

Telling teams apart is strict, the same way the rest of the app does it: the
names must be the same team by the app's own rule (passed in as `same_team`),
and the league must be for the same gender. KHU's convention is that a name
without "Ladies"/"Men" is the men's side, but some women's clubs are called
just "Lakers Hockey Club"; the league's gender keeps them apart from
"Lakers Hockey Club Men".
"""
import logging
import re
import threading
import time

from scraper import team_loose_key

log = logging.getLogger("team_history")
INDEX_TTL = 600
FULL_EVERY = 24 * 3600  # read everything again this often, to pick up a corrected old score
H2H_LIMIT = 20

_lock = threading.Lock()
_INDEX = {"at": 0.0, "full_at": 0.0, "rows": {}, "newest": "", "by_key": {}, "matches": 0}


def league_gender(short: str) -> str:
    """'PLW' -> women, 'NLM-EZ' -> men, '' / cups -> '' (unknown)."""
    base = (short or "").upper().split("-")[0].strip()
    if base.endswith("W"):
        return "women"
    if base.endswith("M"):
        return "men"
    return ""


def _score(v):
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= 99 else None


def _row(match_key: str, season: str, league_short: str, match_date: str, m: dict):
    m = m or {}
    hs, as_ = _score(m.get("home_score")), _score(m.get("away_score"))
    home, away = (m.get("home_team") or "").strip(), (m.get("away_team") or "").strip()
    if hs is None or as_ is None or not home or not away:
        return None
    short = (league_short or m.get("league_short") or "").upper()
    return {"key": match_key, "season": str(season or match_date[:4])[:4], "league_short": short,
            "league": m.get("league") or "", "date": match_date, "time": _time_of(m.get("date")),
            "home_team": home, "away_team": away, "home_score": hs, "away_score": as_,
            "venue": m.get("venue") or "", "match_url": m.get("match_url") or "",
            "note": m.get("score_note") or "", "gender": league_gender(short), "home_team_url": m.get("home_team_url") or "",
            "away_team_url": m.get("away_team_url") or "", "scorers": m.get("scorers") or [], "cards": m.get("cards") or [],
            "scorers_from": m.get("scorers_from") or ""}


def _time_of(raw) -> str:
    t = re.search(r"(\d{1,2}:\d{2})", str(raw or ""))
    return t.group(1) if t else ""


def build_index(rows) -> dict:
    """rows: _row() results (None for a match without a usable score). -> {loose key: [row, ...]}"""
    by_key, n = {}, 0
    for r in rows:
        if not r:
            continue
        n += 1
        for k in {team_loose_key(r["home_team"]), team_loose_key(r["away_team"])} - {""}:
            by_key.setdefault(k, []).append(r)
    return {"by_key": by_key, "matches": n}


def refresh(load_rows, count_rows=None) -> dict:
    """Bring the index up to date. load_rows(since) -> database.load_played_archive rows; count_rows() -> how many there
    are. With a count, only what is new is read: old seasons never change, and reading thousands of them again every
    few minutes would eat the database's monthly traffic. Keeps the old index if reading fails."""
    try:
        kept, total = _INDEX["rows"], count_rows() if count_rows else -1
        if _INDEX["full_at"] and time.time() - _INDEX["full_at"] < FULL_EVERY and total >= 0:
            if total == len(kept):
                _INDEX["at"] = time.time()
                return _INDEX
            fresh = load_rows(_INDEX["newest"])
            rows = {**kept, **{r[0]: _row(*r[:5]) for r in fresh}}
        else:
            fresh, rows = [], {}
        full = len(rows) != total or not fresh  # first read, a day has passed, or something was deleted
        if full:
            fresh = load_rows("")
            rows = {r[0]: _row(*r[:5]) for r in fresh}
        built = build_index(rows.values())
    except Exception as e:  # noqa: BLE001 - a failed read must never empty the pages
        log.warning("Team history: archive read failed: %s", type(e).__name__)
        return _INDEX
    with _lock:
        newest = max([r[5] for r in fresh if len(r) > 5] + [_INDEX["newest"] if not full else ""])
        _INDEX.update(built, rows=rows, newest=newest, at=time.time(), full_at=time.time() if full else _INDEX["full_at"])
    return _INDEX


def _index(load_rows) -> dict:
    if not _INDEX["at"] or time.time() - _INDEX["at"] > INDEX_TTL * 3:
        refresh(load_rows)  # first use, or the background refresh has stopped: read it now
    return _INDEX


def games(load_rows) -> list:
    """Every played game we hold, in every season."""
    return [r for r in _index(load_rows)["rows"].values() if r]


def game(load_rows, match_url: str):
    """The played game with this page on KHU's site, or None."""
    return next((r for r in games(load_rows) if r["match_url"] == match_url), None) if match_url else None


def on_day(load_rows, day: str, before: str) -> list:
    """The games played on one day of the year ("01-07") in the years before `before` ("2027")."""
    return [r for r in games(load_rows) if len(r["date"]) == 10 and r["date"][5:] == day and r["date"] < before]


def drop(keys):
    """Forget games just deleted from the archive, so nothing has to be read again."""
    with _lock:
        rows = {k: r for k, r in _INDEX["rows"].items() if k not in keys}
        _INDEX.update(build_index(rows.values()), rows=rows)


def moved_copies(current: list) -> list:
    """Archive keys of old copies of a game that KHU has since moved to another day, or shows with home and away swapped.
    The key holds the date and the teams, so the game is written again under the new one. current: [(key, match)] as KHU
    shows them now."""
    keys, pages = {k for k, _ in current}, {m["match_url"] for _, m in current if m.get("match_url")}
    return [k for k, r in _INDEX["rows"].items() if r and k not in keys and (r["match_url"] in pages or _swapped_copy(r, current))]


def _swapped_copy(r: dict, current: list) -> bool:
    """An old copy without KHU's page of a game that KHU now shows on the same day with home and away the other way round.
    Two clubs never meet twice in a day, so the copy is the same game and would count it twice (tables, head-to-heads,
    fantasy points). A copy entered by hand is only dropped against KHU's own copy, never against another hand entry."""
    if r["match_url"]:
        return False
    flipped = "|".join([r["league_short"].upper(), r["away_team"].strip().lower(), r["home_team"].strip().lower(), r["date"]])
    return any(k == flipped and m.get("match_url") for k, m in current)


def _is(team: str, side: str, gender: str, row_gender: str, same_team) -> bool:
    if gender and row_gender and gender != row_gender:
        return False
    return team.strip().lower() == side.strip().lower() or bool(same_team(team, side))


def _summary(rows, team, gender, same_team):
    s = {"played": 0, "won": 0, "drawn": 0, "lost": 0, "goals_for": 0, "goals_against": 0}
    for r in rows:
        home = _is(team, r["home_team"], gender, r["gender"], same_team)
        gf, ga = (r["home_score"], r["away_score"]) if home else (r["away_score"], r["home_score"])
        s["played"] += 1
        s["goals_for"] += gf
        s["goals_against"] += ga
        s["won" if gf > ga else "lost" if gf < ga else "drawn"] += 1
    return s


def team_matches(load_rows, team: str, gender: str, same_team, extra=(), aliases=()) -> list:
    """Every played match of `team` (newest first). `extra`: rows from the live cache not yet archived.
    `aliases`: other names KHU uses for the same team ("Warriors" for "Butali Warriors"), looked up too."""
    keys = {team_loose_key(n) for n in (team, *aliases)} - {""}
    if not keys:
        return []
    by_key = _index(load_rows)["by_key"]
    cands = [r for r in extra if r] + [r for k in keys for r in by_key.get(k, [])]  # the live copy of a match comes first
    seen, out = set(), []
    for r in cands:
        if r["key"] in seen:
            continue
        if _is(team, r["home_team"], gender, r["gender"], same_team) or _is(team, r["away_team"], gender, r["gender"], same_team):
            seen.add(r["key"])
            out.append(r)
    out.sort(key=lambda r: (r["date"], r["time"]), reverse=True)
    return out


def team_history(load_rows, team: str, gender: str, same_team, extra=(), aliases=()) -> dict:
    """{team, total: {...}, seasons: [{season, played, won, ..., matches: [...]}]} newest season first."""
    rows = team_matches(load_rows, team, gender, same_team, extra, aliases)
    seasons = {}
    for r in rows:
        seasons.setdefault(r["season"], []).append(r)
    out = []
    for season in sorted(seasons, reverse=True):
        ms = []
        for r in seasons[season]:
            home = _is(team, r["home_team"], gender, r["gender"], same_team)
            gf, ga = (r["home_score"], r["away_score"]) if home else (r["away_score"], r["home_score"])
            ms.append({"date": r["date"], "time": r["time"], "league_short": r["league_short"], "league": r["league"],
                       "opponent": r["away_team"] if home else r["home_team"], "home": home,
                       "goals_for": gf, "goals_against": ga, "outcome": "W" if gf > ga else "L" if gf < ga else "D",
                       "home_team": r["home_team"], "away_team": r["away_team"],
                       "home_score": r["home_score"], "away_score": r["away_score"],
                       "venue": r["venue"], "match_url": r["match_url"], "note": r["note"]})
        out.append({"season": season, **_summary(seasons[season], team, gender, same_team), "matches": ms})
    return {"team": team, "total": _summary(rows, team, gender, same_team), "seasons": out}


def head_to_head(load_rows, a: str, b: str, gender: str, same_team, before: str = "", extra=(), limit: int = H2H_LIMIT,
                 aliases=()) -> dict:
    """Past meetings of a and b (newest first, at most `limit`), with wins/draws/goals counted from a's side.
    `before` (YYYY-MM-DD): only meetings before that day, e.g. before the match being looked at."""
    rows = []
    for r in team_matches(load_rows, a, gender, same_team, extra, aliases):
        a_home = _is(a, r["home_team"], gender, r["gender"], same_team)
        other = r["away_team"] if a_home else r["home_team"]
        if not _is(b, other, gender, r["gender"], same_team):
            continue
        if before and r["date"] >= before:
            continue
        rows.append((r, a_home))
    s = {"played": 0, "a_wins": 0, "draws": 0, "b_wins": 0, "a_goals": 0, "b_goals": 0}
    for r, a_home in rows:
        ag, bg = (r["home_score"], r["away_score"]) if a_home else (r["away_score"], r["home_score"])
        s["played"] += 1
        s["a_goals"] += ag
        s["b_goals"] += bg
        s["a_wins" if ag > bg else "b_wins" if bg > ag else "draws"] += 1
    matches = [{k: r[k] for k in ("date", "time", "season", "league_short", "league", "home_team", "away_team",
                                  "home_score", "away_score", "venue", "match_url", "note")} for r, _ in rows[:limit]]
    return {"a": a, "b": b, **s, "matches": matches}
