"""
news_push.py: alerts that are not about one game, for the phones that asked for them on the page behind the bell.

  roundup  the weekend round-up is out
  khu      a new post on KHU's website
  videos   new highlights, once in the evening
  moves    players at new clubs, on Wednesdays
  predict  games to predict from tomorrow on, the evening before

So a few a week, and none at night (HOURS). Every one is about something the app already shows. Each thing is told once
(push.claim_event), and only while it is news: what is older than NEWS_DAYS is told to nobody, also when the server learns
of it late. MATCHDAY_PUSH_ENABLED=0 switches these off too. main.py has the times.
"""
from datetime import date, datetime, timedelta

import matchday_push
import push

TOPICS = ("roundup", "khu", "videos", "moves", "predict")
NEWS_DAYS = 3
HOURS = range(8, 21)  # of Kenya's day


def _new(topic: str, items: list, key) -> list:
    """Those of the items that nobody was told yet. From now on they count as told."""
    return [x for x in items if push.claim_event(f"news|{topic}|{key(x)}")]


def _recent(day: str, now: datetime) -> bool:
    try:
        return timedelta(0) <= now.date() - date.fromisoformat((day or "")[:10]) <= timedelta(days=NEWS_DAYS)
    except ValueError:
        return False


def _and_more(first: str, n: int) -> str:
    return first + (f", and {n - 1} more" if n > 1 else "")


def _send(topic: str, title: str, body: str, url: str) -> dict:
    return push.send_to_topic(topic, title, body[:160], url) if matchday_push.enabled() else {}


def roundup(view: dict, now: datetime):
    """view: the newest published round-up ({slug, title, published_at}), or None."""
    if view and _recent(view.get("published_at"), now) and _new("roundup", [view], lambda v: v["slug"]):
        _send("roundup", "Weekend round-up", view["title"].split(": ", 1)[-1], f"/news/{view['slug']}")  # without "Kenya hockey round-up, Sat 12 – Sun 13 Dec 2026"


def khu(posts: list, now: datetime):
    """posts: what the app shows of KHU's website, the newest first ({id, title, date})."""
    new = _new("khu", [p for p in posts if _recent(p.get("date"), now)], lambda p: p["id"])
    if new:
        _send("khu", "News from KHU", _and_more(new[0]["title"], len(new)), "/#/?o=news")


def videos(shown: list, now: datetime):
    """shown: the home page's videos ({youtube_id, title, published})."""
    new = _new("videos", [v for v in shown if _recent(v.get("published"), now)], lambda v: v["youtube_id"])
    if new:
        _send("videos", "New highlights", _and_more(new[0]["title"], len(new)), "/")


def moves(found: list):
    """found: every change of club of the seasons being played ({name, season, short, to}). The first time they are all old."""
    first = push.claim_event("news|moves|start")
    new = _new("moves", found, lambda m: f"{m['season']}|{m['short']}|{m['name']}|{m['to']}")
    if new and not first:
        _send("moves", "Players at new clubs", _and_more(", ".join(f"{m['name']} to {m['to']}" for m in new[:2]), len(new) - min(len(new), 2) + 1), "/#/table/premier_league_men/moves")


def predict(starts: list, now: datetime):
    """starts: [(start, home, away)] of the games that can be predicted. Told the evening before the first day with games, and
    then not for three days: a weekend, or the start of a tournament, is one thing."""
    days = {s.date() for s, _, _ in starts}
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    if tomorrow not in days or any(push.was_claimed(f"news|predict|{(today - timedelta(days=n)).isoformat()}") for n in range(3)):
        return
    end = tomorrow
    while end + timedelta(days=1) in days:
        end += timedelta(days=1)
    games = sorted(g for g in starts if tomorrow <= g[0].date() <= end)
    if _new("predict", [tomorrow.isoformat()], str):
        start, home, away = games[0]
        at = f" at {start:%H:%M}" if start.hour or start.minute else ""
        _send("predict", "Predict the scores", f"{home} v {away} tomorrow{at}" if len(games) == 1 else f"{len(games)} games from tomorrow. The first: {home} v {away}{at}", "/#/?o=predict")

