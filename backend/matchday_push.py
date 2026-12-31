"""
matchday_push.py: match-day alerts for the teams, matches and players a fan follows.

Five alerts, each sent at most once per match (recorded in `push_events`):
  kickoff  "Starting soon"  about 30 minutes before a fixture's kick-off time
  live     "Live now"       the first time a match shows as live
  goal     "Goal"           a live match's score goes UP (one alert per new score); who and when, if somebody at the ground says so
  ft       "Full time"      a match from today appears in the results
  scorer   "… scored"       KHU's match sheet, an admin or an agent names a followed player as scorer

Who gets them: devices that follow one of the two teams or the match itself;
"scorer" goes to those who follow the player. Devices that follow nothing get
only the "live" alert (the app's original behaviour), so they are not flooded
with every goal in every league. A device can switch each of the five off.

Rules that keep it honest (see AGENT.md, "no hallucinated data"):
  - Every alert comes from a change between two snapshots of data the app
    already shows (live scrape + PDF + manual results). Nothing is guessed.
  - A score that goes DOWN or sideways (a correction) never sends a goal alert.
  - Full time is only sent for a match whose kick-off date is today (Kenya
    time), so a backfilled old result never alerts anyone.
  - Scorers are named late and for some games only: no alert once a game is
    more than SCORER_DAYS days old.
  - If one refresh produces more than MAX_EVENTS_PER_RUN alerts (e.g. the first
    scrape after a long outage), nothing is sent and it is logged instead.
  - MATCHDAY_PUSH_ENABLED=0 switches every alert off.

The detection functions are pure (no I/O) so they can be tested offline;
`send_events` does the recording and sending.
"""

import hashlib
import logging
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlparse

import match_plan
import push
from scraper import _parse_match_date, match_calendar_date_key

logger = logging.getLogger(__name__)

KICKOFF_LEAD_MINUTES = int(os.environ.get("MATCHDAY_KICKOFF_LEAD_MINUTES", "30"))
MAX_EVENTS_PER_RUN = int(os.environ.get("MATCHDAY_MAX_EVENTS_PER_RUN", "40"))
SCORER_DAYS = 4
# For how many minutes a phone that was asleep or offline should still get an alert. Later it is no news any more.
KEEP_MINUTES = {"kickoff": KICKOFF_LEAD_MINUTES, "live": 60, "goal": 60, "ft": 12 * 60, "scorer": 24 * 60}
KINDS = tuple(KEEP_MINUTES)


def enabled() -> bool:
    return os.environ.get("MATCHDAY_PUSH_ENABLED", "1").strip() != "0"


def kenya_now() -> datetime:
    """Naive datetime in Kenya time (UTC+3, no daylight saving), matching
    the naive kick-off times KHU publishes."""
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=3)


# ── Match identity ────────────────────────────────────────────────────────
def match_ids(m: dict) -> list:
    """What a match is known by: its page at KHU, and our own page of it, which it had before KHU made one."""
    return [x for x in dict.fromkeys(((m.get("match_url") or "").strip(), match_plan.own_page(m))) if x] or ["|".join([
        (m.get("league_short") or "").strip().lower(),
        (m.get("home_team") or "").strip().lower(),
        (m.get("away_team") or "").strip().lower(),
        match_calendar_date_key(m.get("date", "")),
    ])]


def match_id(m: dict) -> str:
    """Stable identity for one match across snapshots and sources."""
    return match_ids(m)[0]


def _index(data: dict, bucket: str) -> dict:
    return {match_id(m): m for m in (data or {}).get(bucket, []) or []}


def _has_time(date_str: str) -> bool:
    return ":" in (date_str or "")


def _score(m: dict):
    h, a = m.get("home_score"), m.get("away_score")
    return (h, a) if isinstance(h, int) and isinstance(a, int) else None


# ── Detection (pure) ──────────────────────────────────────────────────────
def detect_score_events(prev: dict, new: dict, now: datetime = None) -> list:
    """Compare two fixtures/results snapshots and return live/goal/ft events.
    Each event: {"kind", "match", "score"}. `prev` empty means no baseline:
    then nothing is reported (we cannot tell what is new)."""
    if not prev:
        return []
    now = now or kenya_now()
    today = now.strftime("%Y-%m-%d")
    prev_live, prev_results = _index(prev, "live"), _index(prev, "results")
    events = []

    for mid, m in _index(new, "live").items():
        before = prev_live.get(mid)
        if before is None:
            if mid not in prev_results:  # a finished match flickering back to live is not news
                events.append({"kind": "live", "match": m, "score": _score(m)})
            continue
        old, cur = _score(before), _score(m)
        if old and cur and cur[0] >= old[0] and cur[1] >= old[1] and sum(cur) > sum(old):
            events.append({"kind": "goal", "match": m, "score": cur})

    for mid, m in _index(new, "results").items():
        if mid in prev_results or not _score(m):
            continue
        if match_calendar_date_key(m.get("date", "")) != today:
            continue  # old results arriving late (backfill, PDF, manual) never alert
        events.append({"kind": "ft", "match": m, "score": _score(m)})

    return events


def detect_kickoff_events(data: dict, now: datetime = None, lead_minutes: int = None) -> list:
    """Fixtures kicking off within the next `lead_minutes` (and not yet started)."""
    now = now or kenya_now()
    lead = KICKOFF_LEAD_MINUTES if lead_minutes is None else lead_minutes
    events = []
    for m in (data or {}).get("fixtures", []) or []:
        if not _has_time(m.get("date", "")):
            continue  # date only: we do not know when it starts
        ko = _parse_match_date(m.get("date", ""))
        if ko == datetime.min:
            continue
        if now < ko <= now + timedelta(minutes=lead):
            events.append({"kind": "kickoff", "match": m, "score": None})
    return events


def detect_scorers(results: list, followed: set, pages_of, now: datetime = None) -> list:
    """Goals of followed players in games of the last days. followed: ids somebody follows. pages_of(match, scorer) -> every
    id that opens that player's page. One event for each player and game, with the number of goals named so far."""
    now, events = now or kenya_now(), []
    for m in (results or []) if followed else []:
        played = _parse_match_date(m.get("date", ""))
        if not m.get("scorers") or not _score(m) or played == datetime.min or not timedelta(0) <= now - played <= timedelta(days=SCORER_DAYS):
            continue
        found = {}
        for s in m["scorers"]:
            ids = frozenset(pages_of(m, s))
            if ids & followed:
                p = found.setdefault(ids, {"ids": ids, "name": s.get("player_name") or "", "goals": 0})
                p["goals"] += 1
        events += [{"kind": "scorer", "match": m, "score": _score(m), "player": p} for p in found.values()]
    return events


# ── Wording ───────────────────────────────────────────────────────────────
def _versus(m: dict, score) -> str:
    h, a = m.get("home_team", "?"), m.get("away_team", "?")
    return f"{h} {score[0]}–{score[1]} {a}" if score else f"{h} v {a}"


def render(event: dict) -> dict:
    m, s, kind = event["match"], event["score"], event["kind"]
    league = m.get("league") or "KHU"
    if kind == "kickoff":
        ko = _parse_match_date(m.get("date", ""))
        when = ko.strftime("%H:%M") if ko != datetime.min else ""
        title, body = f"Starting soon: {_versus(m, None)}", f"{league} · {when} kick-off".strip(" ·")
    elif kind == "live":
        title, body = f"Live now: {_versus(m, None)}", f"{league} · kicking off now"
    elif kind == "goal":
        title, body = f"Goal: {_versus(m, s)}", f"{league} · {m.get('news') or 'live'}"
    elif kind == "scorer":
        p = event["player"]
        many = "" if p["goals"] == 1 else f" {p['goals']} goals"
        title, body = f"{p['name']} scored{many}", f"{_versus(m, s)} · {league}"
    else:
        title, body = f"{'Walkover' if m.get('walkover') else 'Full time'}: {_versus(m, s)}", ". ".join(x for x in (m.get("score_note"), league) if x)
    tag = hashlib.sha1(f"{match_id(m)}{min(event['player']['ids']) if kind == 'scorer' else ''}".encode()).hexdigest()[:12]
    return {"title": title, "body": body, "url": match_link(m), "tag": f"{'player' if kind == 'scorer' else 'match'}-{tag}"}


def match_link(m: dict) -> str:
    """Open the match's page. A game of Kenya brings its own link."""
    if m.get("app_link"):
        return m["app_link"]
    url = (m.get("match_url") or "").strip()
    try:
        host = urlparse(url).hostname or ""
    except ValueError:
        host = ""
    page = url if host.lower() in ("kenyahockeyunion.org", "www.kenyahockeyunion.org") else match_plan.own_page(m)
    return "/#/results" + (f"?o=match&u={quote(page, safe='')}" if page else "")


def event_keys(event: dict) -> list:
    """An alert that went out under any of these has been sent: full time of a game that KHU only makes a page for later."""
    s = event["score"]
    tail = f"|{s[0]}-{s[1]}" if (event["kind"] == "goal" and s) else ""
    if event["kind"] == "scorer":
        tail = f"|{min(event['player']['ids'])}|{event['player']['goals']}"
    return [f"{event['kind']}|{mid}{tail}" for mid in match_ids(event["match"])]


def event_key(event: dict) -> str:
    return event_keys(event)[0]


# ── Sending ───────────────────────────────────────────────────────────────
def send_events(events: list, teams_of=None) -> dict:
    """Record and send each event once. Returns counts for the log. teams_of(match) -> what its two clubs can be
    followed by (KHU page or name); without it, their pages in the match."""
    out = {"events": len(events), "sent": 0, "skipped_seen": 0, "skipped_no_team": 0}
    if not events or not enabled():
        return out
    if len(events) > MAX_EVENTS_PER_RUN:
        logger.warning(f"Match-day push: {len(events)} alerts in one refresh (limit {MAX_EVENTS_PER_RUN}) "
                       "— none sent. This usually means a data jump (e.g. first scrape after an outage).")
        out["held_back"] = len(events)
        return out
    for ev in events:
        m = ev["match"]
        scorer = ev["kind"] == "scorer"
        team_urls = [] if scorer else [u for u in (teams_of(m) if teams_of else (m.get("home_team_url"), m.get("away_team_url"))) if u]
        if not team_urls and not scorer:
            out["skipped_no_team"] += 1  # e.g. a PDF/manual fixture without team pages: cannot target fans
            continue
        if not all([push.claim_event(key) for key in event_keys(ev)]):  # every one is taken, so that none goes out later
            out["skipped_seen"] += 1
            continue
        msg = render(ev)
        try:
            push.send_notification_to_favoriters(
                team_urls=team_urls, title=msg["title"], body=msg["body"], url=msg["url"],
                tag=msg["tag"], include_unscoped=(ev["kind"] == "live"),
                match=() if scorer else match_ids(m), players=ev["player"]["ids"] if scorer else (),
                keep=KEEP_MINUTES[ev["kind"]] * 60, urgent=not scorer, kind=ev["kind"],
            )
            out["sent"] += 1
        except Exception as e:  # noqa: BLE001 — one failed alert must not stop the rest or the refresh
            logger.error(f"Match-day push failed ({ev['kind']}): {type(e).__name__}")
    if out["sent"]:
        logger.info(f"Match-day push: {out}")
    return out
