"""
home_videos.py: the highlight videos that rotate at the top of the home screen.

Only KENYAN GAMES (the fans asked for every one of them, and nothing else):
  1. videos the admin added for the home screen (always first);
  2. highlights attached to tournament games (by hand or by yt_highlights.py),
     titled with the game ("Kenya 3–4 Austria"): every game of a Kenyan
     competition (Nyota, Gesoko: all teams are Kenyan clubs), and in an
     international one (any team is another country) only Kenya's games;
  3. videos from the YouTube channel(s) we have permission to use
     (yt_highlights.channels()) whose title names Kenya or a team in the
     current tables. A channel's feed only lists its latest 15 videos, so each
     Kenyan one found is saved (db.save_channel_videos) and keeps showing after
     it drops off the feed, for CHANNEL_MAX_AGE_DAYS.
All of them show (newest first), up to a safety cap of HOME_VIDEO_LIMIT.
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
from tournament_ingest import normalize_team

log = logging.getLogger("home_videos")
EAT = timezone(timedelta(hours=3))
VID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
HOME_VIDEO_LIMIT = 60          # a safety cap, not a choice: every Kenyan game's video shows
CHANNEL_MAX_AGE_DAYS = 365
THUMB_MAX_BYTES = 200_000      # YouTube's hqdefault is 15–40 KB; anything bigger is not a thumbnail
KNOWN_TTL_S = 60
THUMB_CACHE_MAX = 150

_lock = threading.Lock()
CHANNEL = {"videos": [], "fetched_at": None, "error": ""}
_THUMBS: dict = {}
_KNOWN = {"at": 0.0, "ids": set()}


def youtube_id_from(text: str) -> str:
    """A YouTube link or bare id -> the 11-character id, or ''."""
    t = (text or "").strip()
    if VID_RE.match(t):
        return t
    m = re.search(r"(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/))([A-Za-z0-9_-]{11})", t)
    return m.group(1) if m else ""


_KENYA_WORD = re.compile(r"\bkenyan?\b", re.I)
_KEN_CODE = re.compile(r"\bKEN\b")  # the FIH code; uppercase only, so "Ken" the name doesn't count


def is_kenyan_team(name: str) -> bool:
    """Kenya's national sides: 'Kenya', 'Kenya U18 Women', 'KEN'."""
    n = name or ""
    return bool(_KENYA_WORD.search(n) or _KEN_CODE.search(n) or normalize_team(n) == "Kenya")


def _is_foreign_team(name: str) -> bool:
    c = normalize_team(name or "")
    return bool(c) and c != "Kenya"


def is_kenyan_title(title: str, team_keys: set) -> bool:
    """A channel video is about a Kenyan game when its title names Kenya or a team in our tables."""
    t = title or ""
    if _KENYA_WORD.search(t) or _KEN_CODE.search(t):
        return True
    words = " " + re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", t.lower())) + " "
    return any(k and (" " + k + " ") in words for k in team_keys)


def refresh_channels(team_names, db=None) -> dict:
    """Read the permitted channels' feeds, keep the Kenyan games' videos and save them (db) so they
    still show once they drop off the feed (it lists only a channel's latest 15)."""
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
                if pub < cutoff or not is_kenyan_title(v["title"], keys):
                    continue
                out.append({"youtube_id": v["video_id"], "title": v["title"], "subtitle": v.get("author") or "YouTube",
                            "published": pub.astimezone(EAT).isoformat(timespec="seconds"), "source": "channel",
                            "credit": v.get("author") or ""})
        except Exception as e:  # noqa: BLE001 - one bad feed must not stop the others
            errors.append(f"{ch}: {type(e).__name__}")
            log.warning("Home videos: channel %s failed: %s", ch, type(e).__name__)
    if db is not None and out:
        try:
            db.save_channel_videos(out)
        except Exception as e:  # noqa: BLE001 - saving is a nicety; the feed copy still shows
            log.warning("Home videos: could not save channel videos: %s", type(e).__name__)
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
        all_matches = db.load_tournament_matches()
        matches = {m["match_id"]: m for m in all_matches}
        # International competition = another country takes part; there only Kenya's games count.
        international = {m["tournament_id"] for m in all_matches
                         if _is_foreign_team(m.get("home_team")) or _is_foreign_team(m.get("away_team"))}
        for h in db.load_highlights():
            m = matches.get(h["match_id"])
            t = tournaments.get(h["tournament_id"], {})
            if not m:
                continue
            if h["tournament_id"] in international and not (is_kenyan_team(m.get("home_team")) or is_kenyan_team(m.get("away_team"))):
                continue
            auto.append({"youtube_id": h["youtube_id"], "title": _score_title(m), "subtitle": t.get("name") or "Highlights",
                         "published": (m.get("date") or "")[:19], "source": "tournament", "credit": h.get("credit") or "",
                         "home_team": m.get("home_team"), "away_team": m.get("away_team")})
    except Exception as e:  # noqa: BLE001
        log.warning("Home videos: tournament highlights unavailable: %s", type(e).__name__)
    cutoff = (datetime.now(EAT) - timedelta(days=CHANNEL_MAX_AGE_DAYS)).isoformat(timespec="seconds")
    try:
        saved = [v for v in db.list_channel_videos() if (v.get("published") or "") >= cutoff]
    except Exception as e:  # noqa: BLE001
        log.warning("Home videos: saved channel videos unavailable: %s", type(e).__name__)
        saved = []
    with _lock:
        auto += [dict(v) for v in CHANNEL["videos"]] + saved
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


def is_shown(db, video_id: str) -> bool:
    """Only videos on the home screen get a thumbnail. Without this anyone could make our server download and keep
    the picture of ANY YouTube video (filling its memory, and using it as a free image relay)."""
    now = time.time()
    if now - _KNOWN["at"] > KNOWN_TTL_S or (video_id not in _KNOWN["ids"] and now - _KNOWN["at"] > 10):
        try:
            _KNOWN["ids"] = {v["youtube_id"] for v in latest(db)}
            _KNOWN["at"] = now
        except Exception as e:  # noqa: BLE001 - fail closed: no list, no thumbnails
            log.warning("Home videos: could not list videos for thumbnails: %s", type(e).__name__)
            return False
    return video_id in _KNOWN["ids"]


def thumbnail(video_id: str, db=None):
    """(bytes, content_type) of a video's thumbnail from YouTube's image host; cached. Only for videos we show."""
    if not VID_RE.match(video_id or ""):
        raise ValueError("bad id")
    if db is not None and not is_shown(db, video_id):
        raise ValueError("not one of ours")
    hit = _THUMBS.get(video_id)
    if hit and time.time() - hit[2] < 86400:
        return hit[0], hit[1]
    last = None
    for size in ("hqdefault", "mqdefault"):
        try:
            r = requests.get(f"https://i.ytimg.com/vi/{video_id}/{size}.jpg", timeout=8, stream=True, allow_redirects=False,
                             headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)"})
            try:
                if r.status_code != 200:
                    last = f"status {r.status_code}"
                    continue
                ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype not in ("image/jpeg", "image/webp", "image/png"):
                    last = "not an image"
                    continue
                body = r.raw.read(THUMB_MAX_BYTES + 1, decode_content=True)
            finally:
                r.close()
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
