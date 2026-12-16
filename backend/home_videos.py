"""
home_videos.py: the highlight videos that rotate at the top of the home screen.

Three sources, newest first, at most HOME_VIDEO_LIMIT:
  1. videos the admin added for the home screen (always first);
  2. highlights attached to tournament games (by hand or by yt_highlights.py),
     titled with the game ("Kenya 3–4 Austria");
  3. recent videos from the YouTube channel(s) we have permission to use
     (yt_highlights.channels()), kept only when the title is about hockey or
     names a team in the current tables, and no older than CHANNEL_MAX_AGE_DAYS.
A video the admin hides never shows, whichever source it came from.

Thumbnails are served through /api/yt-thumb/<id>.jpg so nothing loads from
YouTube until someone presses play (the privacy page promises that).
"""
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import requests

import yt_highlights as yth

log = logging.getLogger("home_videos")
EAT = timezone(timedelta(hours=3))
VID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
HOME_VIDEO_LIMIT = 8
CHANNEL_MAX_AGE_DAYS = 60
THUMB_MAX_BYTES = 400_000
THUMB_CACHE_MAX = 60

_lock = threading.Lock()
CHANNEL = {"videos": [], "fetched_at": None, "error": ""}
_THUMBS: dict = {}


def youtube_id_from(text: str) -> str:
    """A YouTube link or bare id -> the 11-character id, or ''."""
    t = (text or "").strip()
    if VID_RE.match(t):
        return t
    m = re.search(r"(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/))([A-Za-z0-9_-]{11})", t)
    return m.group(1) if m else ""


def _is_hockey(title: str, team_keys: set) -> bool:
    t = (title or "").lower()
    if "hockey" in t or "hockey5s" in t:
        return True
    words = re.sub(r"[^a-z0-9 ]+", " ", t)
    return any(k and (" " + k + " ") in (" " + words + " ") for k in team_keys)


def refresh_channels(team_names) -> dict:
    """Read the permitted channels' feeds and keep the recent hockey videos."""
    keys = set()
    for n in team_names or []:
        k = re.sub(r"[^a-z0-9 ]+", " ", str(n).lower()).strip()
        k = re.sub(r"\s+", " ", k)
        if len(k) >= 5:
            keys.add(k)
    chans = []
    for lst in yth.channels().values():
        for c in lst:
            if c not in chans:
                chans.append(c)
    cutoff = datetime.now(EAT) - timedelta(days=CHANNEL_MAX_AGE_DAYS)
    out, errors = [], []
    for ch in chans:
        try:
            for v in yth.parse_feed(yth.fetch(ch)):
                try:
                    pub = datetime.fromisoformat(v["published"].replace("Z", "+00:00"))
                except ValueError:
                    continue
                if pub < cutoff or not _is_hockey(v["title"], keys):
                    continue
                out.append({"youtube_id": v["video_id"], "title": v["title"], "subtitle": v.get("author") or "YouTube",
                            "published": pub.astimezone(EAT).isoformat(timespec="seconds"), "source": "channel",
                            "credit": v.get("author") or ""})
        except Exception as e:  # noqa: BLE001 - one bad feed must not stop the others
            errors.append(f"{ch}: {type(e).__name__}")
            log.warning("Home videos: channel %s failed: %s", ch, type(e).__name__)
    with _lock:
        if out or not errors:
            CHANNEL["videos"] = out
        CHANNEL["fetched_at"] = datetime.now(EAT).isoformat(timespec="seconds")
        CHANNEL["error"] = "; ".join(errors)[:200]
    return dict(CHANNEL)


def _score_title(m: dict) -> str:
    hs, as_ = m.get("home_score"), m.get("away_score")
    mid = f" {hs}–{as_} " if hs is not None and as_ is not None else " v "
    return f"{m.get('home_team', '')}{mid}{m.get('away_team', '')}"


def latest(db, limit: int = HOME_VIDEO_LIMIT) -> list:
    """The home screen's videos, newest first, admin picks on top, hidden ones left out."""
    rows = db.list_home_videos()
    hidden = {r["youtube_id"] for r in rows if r["hidden"]}
    picks = [{"youtube_id": r["youtube_id"], "title": r["title"] or "Highlights", "subtitle": r["subtitle"] or "Highlights",
              "published": r["created_at"], "source": "admin", "credit": r.get("credit") or ""}
             for r in rows if not r["hidden"]]
    auto = []
    try:
        tournaments = {t["id"]: t for t in db.load_tournaments()}
        matches = {m["match_id"]: m for m in db.load_tournament_matches()}
        for h in db.load_highlights():
            m = matches.get(h["match_id"])
            t = tournaments.get(h["tournament_id"], {})
            if not m:
                continue
            auto.append({"youtube_id": h["youtube_id"], "title": _score_title(m), "subtitle": t.get("name") or "Highlights",
                         "published": (m.get("date") or "")[:19], "source": "tournament", "credit": h.get("credit") or "",
                         "home_team": m.get("home_team"), "away_team": m.get("away_team")})
    except Exception as e:  # noqa: BLE001
        log.warning("Home videos: tournament highlights unavailable: %s", type(e).__name__)
    with _lock:
        auto += [dict(v) for v in CHANNEL["videos"]]
    auto.sort(key=lambda v: v.get("published") or "", reverse=True)
    out, seen = [], set(hidden)
    for v in picks + auto:
        if not VID_RE.match(v["youtube_id"]) or v["youtube_id"] in seen:
            continue
        seen.add(v["youtube_id"])
        out.append({**v, "thumb": f"/api/yt-thumb/{v['youtube_id']}.jpg"})
        if len(out) >= limit:
            break
    return out


def thumbnail(video_id: str):
    """(bytes, content_type) of a video's thumbnail from YouTube's image host; cached."""
    if not VID_RE.match(video_id or ""):
        raise ValueError("bad id")
    hit = _THUMBS.get(video_id)
    if hit and time.time() - hit[2] < 86400:
        return hit[0], hit[1]
    last = None
    for size in ("hqdefault", "mqdefault"):
        try:
            r = requests.get(f"https://i.ytimg.com/vi/{video_id}/{size}.jpg", timeout=8, stream=True,
                             headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)"})
            if r.status_code != 200:
                last = f"status {r.status_code}"
                continue
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype not in ("image/jpeg", "image/webp", "image/png"):
                last = "not an image"
                continue
            body = r.raw.read(THUMB_MAX_BYTES + 1, decode_content=True)
            if len(body) > THUMB_MAX_BYTES:
                last = "too large"
                continue
            if len(_THUMBS) >= THUMB_CACHE_MAX:
                _THUMBS.pop(next(iter(_THUMBS)))
            _THUMBS[video_id] = (body, ctype, time.time())
            return body, ctype
        except requests.RequestException as e:
            last = type(e).__name__
    raise LookupError(last or "no thumbnail")
