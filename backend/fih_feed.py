"""Automatic results (and live scores) for tournaments that FIH covers, from the
public feed that fih.hockey's own schedule page polls:

    https://www.fih.hockey/default.aspx?methodtype=3&client=8696669363&sport=5&league=0&timezone=0530&language=en&gamestate=4

Each item looks like {series_name, gender "M"/"F", pool "Pool A", event_stage,
event_state "U"/"L"/"R", event_status "Yet to begin"/"Match Completed",
start_date "2026-12-09T12:00+05:30", participants: [{name, short_name, value}]}.

What it does (all through tournament_ingest's rules):
  * Finished games ("R" / "Match Completed") fill the matching game's score —
    only if it has none, or if the earlier score was written by this feed.
    Scores entered by a person always win.
  * Games in progress are kept as LIVE scores in memory only (never saved as a
    result), shown with a LIVE badge until they finish.
  * Knockout games (no pool, an event_stage like "Semi-final") that aren't in
    our schedule yet are added, so playoffs appear on their own.
Everything from FIH is treated as untrusted text: scores must be 0-99, team
names must be in the alias table, sizes are capped, and a failed or odd fetch
changes nothing.
"""
import os, re, time, logging
from datetime import datetime, timedelta, timezone
import requests
import tournament_ingest as ti

log = logging.getLogger("fih_feed")
DEFAULT_URL = ("https://www.fih.hockey/default.aspx?methodtype=3&client=8696669363&sport=5&league=0"
               "&timezone=0530&language=en&gamestate=4")
FEED_URLS = [u.strip() for u in os.environ.get("FIH_FEED_URLS", DEFAULT_URL).split(",") if u.strip().startswith("https://www.fih.hockey/")]
# Our tournament id -> text that must appear in FIH's series_name
TOURNAMENTS = {"fih-youth-hockey5s-world-cup-2026-cairo": "Youth Hockey5s World Cup 2026"}
MAX_BYTES = 2_000_000
LIVE_TTL = 5 * 60           # safety net: forget a live score not refreshed for 5 minutes
EAT = timezone(timedelta(hours=3))

LIVE = {}                   # match_id -> {"home_score", "away_score", "status", "at"}
STATUS = {"last_run": None, "last_ok": None, "last_error": "", "saved": 0, "added": 0, "live": 0, "seen": 0, "conflicts": []}


def _state(item) -> str:
    s = str(item.get("event_state") or "").upper()
    txt = str(item.get("event_status") or "").lower()
    if s in ("R", "C", "F") or any(w in txt for w in ("complete", "full time", "full-time", "ended", "end of match", "finished", "final result")) or txt in ("ft", "result"):
        return "final"
    if any(w in txt for w in ("abandon", "postpone", "cancel", "suspend")):
        return "other"
    if s == "U" or "yet to" in txt or "scheduled" in txt:
        return "upcoming"
    if s == "L" or any(w in txt for w in ("progress", "live", "half", "quarter", "break", "shoot")):
        return "live"
    return "other"


def _score(v):
    v = str(v if v is not None else "").strip()
    return int(v) if re.fullmatch(r"\d{1,2}", v) else None


def _eat_time(start: str) -> str:
    try:
        return datetime.fromisoformat(start).astimezone(EAT).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return ""


def parse_feed(payload, series_text: str) -> list:
    """FIH JSON -> rows for one tournament. Ignores anything malformed."""
    items = payload.get("matches") if isinstance(payload, dict) else None
    out = []
    for it in (items or [])[:500]:
        if not isinstance(it, dict) or series_text.lower() not in str(it.get("series_name") or "").lower():
            continue
        ps = it.get("participants")
        if not isinstance(ps, list) or len(ps) != 2 or not all(isinstance(p, dict) for p in ps):
            continue
        g = str(it.get("gender") or "").upper()
        gender = "Men" if g == "M" else "Women" if g in ("F", "W") else None
        out.append({
            "fih_id": re.sub(r"[^0-9A-Za-z-]", "", str(it.get("game_id") or ""))[:20],
            "sr_id": str(it.get("sr_game_id") or "") if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", str(it.get("sr_game_id") or "")) else "",
            "home": str(ps[0].get("name") or ps[0].get("short_name") or "")[:60],
            "away": str(ps[1].get("name") or ps[1].get("short_name") or "")[:60],
            "home_alt": str(ps[0].get("short_name") or "")[:10], "away_alt": str(ps[1].get("short_name") or "")[:10],
            "home_score": _score(ps[0].get("value")), "away_score": _score(ps[1].get("value")),
            "gender": gender, "state": _state(it),
            "status": str(it.get("event_status") or "")[:40],
            "pool": str(it.get("pool") or "")[:30], "stage": str(it.get("event_stage") or "")[:40],
            "date": _eat_time(it.get("start_date")),
        })
    return out


def _canon(row, side):
    """Team from FIH's name; fall back to its 3-letter code only when the name is a plain word
    (a spelling we don't know, e.g. 'IR Iran'), never when the name looks like junk."""
    name = row[side]
    canon = ti.normalize_team(name)
    if canon:
        return canon
    if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,58}", name or ""):
        return ti.normalize_team(row[side + "_alt"])
    return None


def sync(rows: list, tournament_id: str, load_matches, save_match, now=None, link=None) -> dict:
    """Apply parsed rows to one tournament. Returns counts."""
    now = now or time.time()
    matches = load_matches(tournament_id)
    saved = added = live = 0
    finals, conflicts = [], []
    live_now = set()
    for r in rows:
        h, a = _canon(r, "home"), _canon(r, "away")
        if not h or not a or h == a or not r["gender"]:
            continue
        cands = [m for m in matches if {m["home_team"], m["away_team"]} == {h, a}
                 and ti._prefix(m) == r["gender"]]
        knockout = not r["pool"] and r["stage"] and not re.search(r"pool|group|round robin|rr", r["stage"], re.I)
        if knockout:   # the same pair can meet twice (pool + knockout): only match a game in the same stage
            cands = [m for m in cands if ti._prefix(m) == r["gender"] and m["stage"].split(" – ", 1)[-1].lower() == r["stage"].lower()]
        if link and r.get("sr_id") and len(cands) == 1:
            link(cands[0]["match_id"], r["sr_id"])   # for the match centre (scorers, cards, halves)
        if r["state"] == "live" and r["home_score"] is not None and r["away_score"] is not None and len(cands) == 1:
            m = cands[0]
            hs, as_ = (r["home_score"], r["away_score"]) if m["home_team"] == h else (r["away_score"], r["home_score"])
            LIVE[m["match_id"]] = {"home_score": hs, "away_score": as_, "status": r["status"] or "Live", "at": now}
            live_now.add(m["match_id"])
            live += 1
        elif r["state"] == "final" and r["home_score"] is not None and r["away_score"] is not None:
            if cands:
                LIVE.pop(cands[0]["match_id"], None) if len(cands) == 1 else None
                finals.append({"home": h, "away": a, "home_score": r["home_score"], "away_score": r["away_score"], "gender": r["gender"],
                               "_stage": cands[0]["stage"] if len(cands) == 1 else None})
            elif knockout:
                new = {"match_id": f"fih-{r['fih_id']}" if r["fih_id"] else f"fih-{h}-{a}-{r['stage']}"[:80],
                       "tournament_id": tournament_id, "stage": f"{r['gender']} – {r['stage']}", "group_name": "",
                       "home_team": h, "away_team": a, "home_score": r["home_score"], "away_score": r["away_score"],
                       "date": r["date"], "venue": "", "entered_by": "fih-feed"}
                save_match(new); matches.append(new); added += 1
        elif r["state"] in ("upcoming", "live") and not cands and knockout:
            new = {"match_id": f"fih-{r['fih_id']}" if r["fih_id"] else f"fih-{h}-{a}-{r['stage']}"[:80],
                   "tournament_id": tournament_id, "stage": f"{r['gender']} – {r['stage']}", "group_name": "",
                   "home_team": h, "away_team": a, "home_score": None, "away_score": None,
                   "date": r["date"], "venue": "", "entered_by": "fih-feed"}
            save_match(new); matches.append(new); added += 1
    if finals:
        # restrict each final to its own game when we know the stage (pool vs knockout)
        for f in finals:
            pool = [m for m in matches if not f["_stage"] or m["stage"] == f["_stage"]]
            rep, ups = ti.plan_updates([f], pool, source="feed")
            saved += ti.apply_updates(ups, "fih-feed", save_match)
            conflicts += [f"{f['gender']}: {f['home']} {f['home_score']}-{f['away_score']} {f['away']} — {x['why']}" for x in rep if x["status"] == "conflict"]
    # The moment FIH stops calling a game live (finished, abandoned, or gone from the feed), it stops
    # being LIVE here too — no waiting for a timeout. Only for this tournament's games, and only after a
    # successful fetch (this function is never called when the fetch failed).
    ours = {m["match_id"] for m in matches}
    for k in [k for k in LIVE if k in ours and k not in live_now]:
        LIVE.pop(k, None)
    # safety net: forget anything not refreshed for a long time
    for k in [k for k, v in LIVE.items() if now - v["at"] > LIVE_TTL]:
        LIVE.pop(k, None)
    return {"saved": saved, "added": added, "live": live, "seen": len(rows), "conflicts": conflicts[:10]}


def fetch(url: str):
    r = requests.get(url, timeout=12, headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)",
                                                "Accept": "application/json"}, stream=True)
    r.raise_for_status()
    # How fresh is FIH's own copy? (their CDN may hold it for a while — shown on the admin status page)
    STATUS["source"] = {k: r.headers.get(h, "")[:80] for k, h in (("age", "Age"), ("cache_control", "Cache-Control"),
                        ("last_modified", "Last-Modified"), ("cdn", "X-Cache"), ("date", "Date"))}
    body = r.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(body) > MAX_BYTES:
        raise ValueError("FIH feed too large")
    import hashlib
    h = hashlib.sha1(body).hexdigest()
    if h != STATUS.get("_hash"):
        STATUS["_hash"] = h
        STATUS["feed_changed_at"] = datetime.now(EAT).isoformat(timespec="seconds")
    import json
    return json.loads(body)


def in_window(get_tournament, now=None) -> list:
    """Tournaments whose dates cover today (EAT), 08:00-23:59 — the only time we poll."""
    now = now or datetime.now(EAT)
    if now.hour < 8:
        return []
    today = now.strftime("%Y-%m-%d")
    out = []
    for tid in TOURNAMENTS:
        t = get_tournament(tid)
        if t and (t.get("start_date") or "") <= today <= (t.get("end_date") or t.get("start_date") or ""):
            out.append(tid)
    return out


def run_once(db, force=False):
    STATUS["last_run"] = datetime.now(EAT).isoformat(timespec="seconds")
    if os.environ.get("FIH_FEED_ENABLED", "1") == "0":
        STATUS["last_error"] = "turned off (FIH_FEED_ENABLED=0)"; return STATUS
    tids = list(TOURNAMENTS) if force else in_window(db.get_tournament)
    if not tids:
        return STATUS
    try:
        payloads = [fetch(u) for u in FEED_URLS]
    except Exception as e:  # network, HTTP, JSON — keep what we have
        STATUS["last_error"] = f"{type(e).__name__}: {str(e)[:120]}"
        log.warning("FIH feed fetch failed: %s", STATUS["last_error"])
        return STATUS
    tot = {"saved": 0, "added": 0, "live": 0, "seen": 0, "conflicts": []}
    for tid in tids:
        if not db.get_tournament(tid):
            continue
        rows = []
        for p in payloads:
            rows += parse_feed(p, TOURNAMENTS[tid])
        res = sync(rows, tid, db.load_tournament_matches, db.save_tournament_match, link=db.link_match_detail)
        for k in tot: tot[k] = tot[k] + res[k]
    tot["conflicts"] = tot["conflicts"][:10]
    STATUS.update(tot, last_ok=STATUS["last_run"], last_error="")
    if tot["saved"] or tot["added"]:
        log.info("FIH feed: saved %s result(s), added %s game(s), %s live", tot["saved"], tot["added"], tot["live"])
    return STATUS


def live_for(match_id: str, now=None):
    v = LIVE.get(match_id)
    if not v or (now or time.time()) - v["at"] > LIVE_TTL:
        return None
    return {"home_score": v["home_score"], "away_score": v["away_score"], "status": v["status"]}
