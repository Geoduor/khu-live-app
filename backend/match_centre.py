"""Match centre for tournament games: goal scorers with the minute, cards, penalty
strokes and the score by half — from the match-centre data behind FIH's match pages
(fih.hockey links each game to it with the `sr_game_id` the scores feed gives us).

Only games we can link are fetched: finished games once (until the data says it is
final), live games every minute while live. Everything is treated as untrusted:
names are cut to 60 plain characters, numbers must be small whole numbers, and only
the event types below are kept. A failed fetch changes nothing.
"""
import os, re, logging
from datetime import datetime, timedelta, timezone
import requests
import tournament_ingest as ti

log = logging.getLogger("match_centre")
EAT = timezone(timedelta(hours=3))
URL = "https://embed-api.eui.connect.sportradar.com/v1/embed/250/fixture_detail"
SR_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
MAX_BYTES = 1_000_000
PER_RUN = 8
STATUS = {"last_run": None, "last_ok": None, "last_error": "", "fetched": 0}
KINDS = {"goal": "goal", "greencard": "green", "yellowcard": "yellow", "redcard": "red", "penaltystroke": "stroke"}


def _txt(v, n=60):
    return re.sub(r"[\x00-\x1f<>]", "", str(v or "")).strip()[:n]


def _int(v):
    try:
        i = int(v)
        return i if 0 <= i <= 999 else None
    except (TypeError, ValueError):
        return None


def _secs(iso):
    m = re.fullmatch(r"PT(?:(\d{1,3})M)?(?:(\d{1,2})(?:\.\d+)?S)?", str(iso or ""))
    if not m or not (m.group(1) or m.group(2)):
        return None
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)


def parse(payload: dict, home_team: str, away_team: str):
    """FIH match-centre JSON -> {status, live, periods:[{label, home, away}], events:[...]} oriented to OUR home/away.
    Returns None if the two teams don't match our game."""
    d = (payload or {}).get("data") if isinstance(payload, dict) else None
    if not isinstance(d, dict):
        return None
    fx = d.get("fixture") or {}
    comps = fx.get("competitors") if isinstance(fx, dict) else None
    if not isinstance(comps, list) or len(comps) != 2:
        return None
    side = {}
    for c in comps:
        if not isinstance(c, dict):
            return None
        canon = ti.normalize_team(c.get("name")) or ti.normalize_team(c.get("code"))
        if canon == home_team:
            side[str(c.get("entityId"))] = "home"
        elif canon == away_team:
            side[str(c.get("entityId"))] = "away"
    if set(side.values()) != {"home", "away"}:
        return None
    status = _txt(fx.get("status"), 30).upper()
    out = {"status": _txt(fx.get("statusLabel") or status, 30), "periods": [], "events": []}
    for p in (d.get("periodData") or [])[:10]:
        if not isinstance(p, dict):
            continue
        pid = _int(p.get("periodId"))
        dur = _int(p.get("durationMinutes")) or 12
        before = _int(p.get("elapsedMinutesBeforePeriod")) or 0
        label = _txt(((p.get("labels") or {}).get("shortLabel")) or (f"Q{pid}" if pid else ""), 8)
        ts = p.get("teamScore") or {}
        sc = {side[k]: _int(v) for k, v in ts.items() if k in side} if isinstance(ts, dict) else {}
        if p.get("started") is not False and pid:
            out["periods"].append({"label": label, "home": sc.get("home"), "away": sc.get("away")})
        evs = p.get("bannerTimelineMatchEvents") or p.get("bannerMatchEvents") or []
        for e in evs[:60] if isinstance(evs, list) else []:
            if not isinstance(e, dict) or str(e.get("entityId")) not in side:
                continue
            kind = KINDS.get(str(e.get("eventType") or "").lower())
            if not kind:
                continue
            sub = str(e.get("eventSubType") or "").lower()
            if kind == "stroke":
                kind = "stroke_missed" if (sub == "missed" or e.get("success") is False) else "stroke_scored"
            left = _secs(e.get("clock"))   # the clock counts DOWN in each period
            el = None if left is None else before * 60 + max(0, dur * 60 - left)
            out["events"].append({"kind": kind, "team": side[str(e.get("entityId"))], "player": _txt(e.get("name")),
                                  "bib": _int(e.get("bib")), "period": label,
                                  "time": None if el is None else f"{el // 60:02d}:{el % 60:02d}", "_t": el if el is not None else 99999})
    out["events"].sort(key=lambda x: x["_t"])
    for x in out["events"]:
        x.pop("_t", None)
    out["is_final"] = status in ("CONFIRMED", "FINISHED", "ENDED", "COMPLETED") or "final" in out["status"].lower()
    return out


def fetch(sr_id: str):
    if not SR_RE.match(sr_id or ""):
        raise ValueError("bad id")
    r = requests.get(URL, params={"fixtureId": sr_id}, timeout=12, stream=True,
                     headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)", "Accept": "application/json",
                              "Origin": "https://www.fih.hockey", "Referer": "https://www.fih.hockey/"})
    r.raise_for_status()
    body = r.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(body) > MAX_BYTES:
        raise ValueError("too large")
    import json
    return json.loads(body)


def run_once(db, live_ids=(), force=False):
    STATUS["last_run"] = datetime.now(EAT).isoformat(timespec="seconds")
    if os.environ.get("MATCH_CENTRE_ENABLED", "1") == "0":
        STATUS["last_error"] = "turned off (MATCH_CENTRE_ENABLED=0)"; return STATUS
    open_rows = db.load_open_match_details()  # only FIH-linked games whose details are not final yet
    if not open_rows:
        return STATUS
    todo = []
    for l in open_rows:
        m = {k: l[k] for k in ("match_id", "home_team", "away_team", "home_score", "away_score")}
        if not SR_RE.match(l["sr_id"] or ""):
            continue
        finished = m.get("home_score") is not None
        if l["match_id"] in live_ids or (finished and not l["is_final"]) or force and not l["is_final"]:
            todo.append((l, m))
    n = 0
    try:
        for l, m in todo[:PER_RUN]:
            data = parse(fetch(l["sr_id"]), m["home_team"], m["away_team"])
            if data is None:
                continue
            db.save_match_detail(l["match_id"], {k: v for k, v in data.items() if k != "is_final"},
                                 bool(data["is_final"] and m.get("home_score") is not None))
            n += 1
    except Exception as e:
        STATUS["last_error"] = f"{type(e).__name__}: {str(e)[:120]}"
        log.warning("Match centre fetch failed: %s", STATUS["last_error"])
        return STATUS
    STATUS.update(last_ok=STATUS["last_run"], last_error="", fetched=n)
    return STATUS
