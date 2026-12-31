"""
roundups.py: the weekly "Kenya hockey round-up" article.

Every Monday morning a draft is written from the past week's real results
(Monday to Sunday, Kenya time): one section per league with the scores, a
few plain sentences about them (big wins, draws, surprise results, who leads
the table and by how much) and the coming week's fixtures. Every sentence is
built from the actual scores and table; nothing is made up. A week with no
results gets no article, so there are never empty pages.

The admin can add their own words (an editor's note, a new title or intro)
and publish straight away; otherwise the draft publishes itself a few hours
later (ROUNDUP_AUTO_PUBLISH_HOURS, default 8; 0 = never on its own). A
published article is frozen: the scores and table in it stay as they were
that week, even when the live table moves on.

Published round-ups appear at khulive.co.ke/news/<slug> (seo_pages.py), in
the sitemap, and as the "Weekend round-up" link on the app's home screen.
"""
import re
from datetime import datetime, timedelta, timezone

from seo_pages import off, walkover

EAT = timezone(timedelta(hours=3))
MAX_NOTE = 2000


def week_bounds(day: datetime):
    """Monday 00:00 to the next Monday 00:00 (naive, Kenya time) around `day`."""
    start = datetime(day.year, day.month, day.day) - timedelta(days=day.weekday())
    return start, start + timedelta(days=7)


def last_full_week(now: datetime = None):
    now = now or datetime.now(EAT).replace(tzinfo=None)
    start, _ = week_bounds(now)
    return week_bounds(start - timedelta(days=1))


def slug_for(week_end: datetime) -> str:
    return f"kenya-hockey-round-up-{(week_end - timedelta(days=1)).strftime('%Y-%m-%d')}"


def _days(dates: list) -> str:
    """'Sat 6 – Sun 7 Dec 2026' (or one day) for the days that had matches."""
    ds = sorted({d.date() for d in dates})
    if not ds:
        return ""
    a, b = ds[0], ds[-1]
    fmt = lambda d, year: f"{d.strftime('%a')} {d.day} {d.strftime('%b')}" + (f" {d.year}" if year else "")
    if a == b:
        return fmt(a, True)
    if a.month == b.month:
        return f"{a.strftime('%a')} {a.day} – {fmt(b, True)}"
    return f"{fmt(a, False)} – {fmt(b, True)}"


def _pick(options: list, seed: str) -> str:
    """The same choice every time for the same match, so a rebuilt draft reads the same."""
    return options[sum(map(ord, seed)) % len(options)]


def _num(v):
    """A score or table position as a whole number; None when it is not one.
    KHU's tables give positions as text ("3"), manual results may too."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    s = str(v if v is not None else "").strip()
    return int(s) if re.fullmatch(r"\d{1,3}", s) else None


def ordinal(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _result_options(m: dict, pos: dict) -> tuple:
    """(importance, kind, [ways to say it]) for one finished match."""
    h, a, hs, as_ = m["home_team"], m["away_team"], m["home_score"], m["away_score"]
    if hs == as_:
        if hs == 0:
            return 1, "nil", [f"{h} and {a} could not be separated in a goalless draw.",
                              f"Neither {h} nor {a} could find a goal in a 0–0 draw."]
        return 2, "draw", [f"{h} and {a} shared the points in a {hs}–{as_} draw.",
                           f"{h} and {a} finished level at {hs}–{as_}.",
                           f"It ended {hs}–{as_} between {h} and {a}."]
    w, l, ws, ls = (h, a, hs, as_) if hs > as_ else (a, h, as_, hs)
    if walkover(m):
        return 0, "walkover", [f"{w} were given a {ws}–{ls} walkover against {l}.", f"{w} won {ws}–{ls} by walkover against {l}."]
    margin = ws - ls
    where = "" if w == h else " away from home"
    pw, pl = pos.get(w), pos.get(l)
    if pw and pl and pw >= pl + 3:
        return 5, "upset", [
            f"The surprise of the week: {w}, {ordinal(pw)} in the table, beat {ordinal(pl)}-placed {l} {ws}–{ls}{where}.",
            f"Another upset as {w} ({ordinal(pw)}) beat {l} ({ordinal(pl)}) {ws}–{ls}{where}.",
            f"{ordinal(pw).capitalize()}-placed {w} also caught out {l}, {ordinal(pl)} in the table, winning {ws}–{ls}{where}."]
    if margin >= 4:
        return 4, "big", [f"{w} ran riot against {l}, winning {ws}–{ls}{where}.",
                          f"{w} thrashed {l} {ws}–{ls}{where}.",
                          f"A big day for {w}, who beat {l} {ws}–{ls}{where}.",
                          f"{w} put {ws} past {l} without reply{where}." if ls == 0 else f"{w} scored {ws} against {l}, winning {ws}–{ls}{where}."]
    if margin == 1:
        return 3, "close", [f"{w} edged {l} {ws}–{ls}{where}.",
                            f"{w} held on to beat {l} {ws}–{ls}{where}.",
                            f"Just one goal in it as {w} beat {l} {ws}–{ls}{where}.",
                            f"{w} squeezed past {l} {ws}–{ls}{where}."]
    return 2, "win", [f"{w} beat {l} {ws}–{ls}{where}.",
                      f"{w} saw off {l} {ws}–{ls}{where}.",
                      f"{w} were too strong for {l}, winning {ws}–{ls}{where}.",
                      f"A {ws}–{ls} win for {w} over {l}{where}."]


def _result_sentence(m: dict, pos: dict) -> tuple:
    """(importance, sentence): the first way of saying it (kept for single use)."""
    imp, _, opts = _result_options(m, pos)
    return imp, _pick(opts, f"{m['home_team']}{m['away_team']}{m.get('date', '')}")


def _section_sentences(scored: list) -> list:
    """Sentences for one league, never repeating the same wording twice: each
    kind of result (upset, big win, close game...) uses its phrasings in turn."""
    used, out = {}, []
    for (imp, kind, opts), m in scored:
        seed = sum(map(ord, f"{m['home_team']}{m['away_team']}{m.get('date', '')}"))
        n = used.get(kind, 0)
        start = 0 if kind == "upset" else seed % len(opts)
        out.append(opts[(start + n) % len(opts)])
        used[kind] = n + 1
    return out


def _table_sentence(rows: list) -> str:
    if not rows:
        return ""
    top = rows[0]
    if len(rows) == 1 or not rows[1].get("team"):
        return f"{top['team']} lead the table on {top.get('points')} points."
    nxt = rows[1]
    a, b = _num(top.get("points")), _num(nxt.get("points"))
    gap = a - b if a is not None and b is not None else None
    if gap == 0:
        return f"{top['team']} and {nxt['team']} are level at the top on {top.get('points')} points, {top['team']} ahead on goal difference."
    if gap is None:
        return f"{top['team']} lead the table, with {nxt['team']} second."
    return (f"{top['team']} lead the table on {top.get('points')} points, "
            f"{gap} point{'s' if gap != 1 else ''} clear of {nxt['team']}.")


def build(week_start: datetime, results: list, fixtures: list, leagues: list, parse_date) -> dict:
    """The round-up for one week, or {} when no results were played.

    results/fixtures: the app's match dicts. leagues: [(short, name, standings rows)] in
    display order. parse_date: the scraper's KHU date reader."""
    week_end = week_start + timedelta(days=7)
    played = []
    for m in results:
        d = parse_date(m.get("date", ""))
        hs, as_ = _num(m.get("home_score")), _num(m.get("away_score"))
        if week_start <= d < week_end and hs is not None and as_ is not None:
            played.append((d, {**m, "home_score": hs, "away_score": as_}))
    if not played:
        return {}
    upcoming = []
    for m in fixtures:
        d = parse_date(m.get("date", ""))
        if week_end <= d < week_end + timedelta(days=7) and not off(m):
            upcoming.append((d, m))

    sections, headline = [], (0, "", "")
    for short, name, rows in leagues:
        mine = sorted([(d, m) for d, m in played if (m.get("league_short") or "").upper() == short], key=lambda x: x[0])
        if not mine:
            continue
        pos = {r.get("team"): _num(r.get("position")) for r in rows if r.get("team")}
        scored = [(_result_options(m, pos), m) for _, m in mine]
        best = sorted(scored, key=lambda x: -x[0][0])
        sentences = _section_sentences(best[:4])
        if best and best[0][0][0] > headline[0]:
            m = best[0][1]
            headline = (best[0][0][0], short, f"{m['home_team']} {m['home_score']}–{m['away_score']} {m['away_team']}")
        goals = sum(m["home_score"] + m["away_score"] for _, m in mine)
        summary = (f"{len(mine)} match{'es' if len(mine) != 1 else ''} and {goals} goal{'s' if goals != 1 else ''} "
                   f"in the {name} this week.")
        next_up = sorted([(d, m) for d, m in upcoming if (m.get("league_short") or "").upper() == short], key=lambda x: x[0])
        sections.append({
            "short": short, "league": name, "summary": summary, "sentences": sentences,
            "table_sentence": _table_sentence(rows),
            "results": [{**{k: m.get(k) for k in ("date", "home_team", "away_team", "home_score", "away_score", "venue")}, **({"walkover": True} if walkover(m) else {})}
                        for _, m in mine],
            "table": [{k: r.get(k) for k in ("position", "team", "played", "won", "drawn", "lost", "goal_diff", "points", "team_logo_url")}
                      for r in rows[:6]],
            "next": [{k: m.get(k) for k in ("date", "home_team", "away_team", "venue")} for _, m in next_up[:6]],
        })

    n = len(played)
    goals = sum(m["home_score"] + m["away_score"] for _, m in played)
    days = _days([d for d, _ in played])
    title = f"Kenya hockey round-up, {days}: {headline[2]}" if headline[2] else f"Kenya hockey round-up, {days}"
    intro = (f"{n} match{'es' if n != 1 else ''} and {goals} goal{'s' if goals != 1 else ''} across "
             f"{len(sections)} league{'s' if len(sections) != 1 else ''} ({days}). Here are all the results, "
             f"what they mean for the tables, and the fixtures coming up next.")
    return {"slug": slug_for(week_end), "week_start": week_start.strftime("%Y-%m-%d"),
            "title": title[:160], "intro": intro, "days": days, "sections": sections,
            "matches": n, "goals": goals}


def clean_text(text: str, limit: int = MAX_NOTE) -> str:
    """Admin-written text: plain text only, sensible length, no control characters."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text or "")
    return text.strip()[:limit]
