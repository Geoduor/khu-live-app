"""Attach YouTube highlight videos to tournament games automatically.

Reads a channel's public video feed (no API key):
    https://www.youtube.com/feeds/videos.xml?channel_id=<UC...>
and, for each video, looks for a finished game whose BOTH team names (or codes,
e.g. KEN / POL) appear in the title, published within a few days after the game.
If the same pair met in Men and Women, the title must also say men/women/ladies.

Rules: never replaces a highlight that is already set (yours always win); a title
that fits no game, or more than one, is skipped and listed on the admin status page;
only the configured channel(s) are read; the feed is parsed with plain patterns
(no XML entity expansion) and capped in size.
"""
import os, re, html, logging
from datetime import datetime, timedelta, timezone
import requests
import tournament_ingest as ti

log = logging.getLogger("yt_highlights")
EAT = timezone(timedelta(hours=3))
# our tournament id -> channel ids allowed to supply its highlights (env override: "tid=UC..,UC..;tid2=UC..")
DEFAULT = {"fih-youth-hockey5s-world-cup-2026-cairo": ["UCmif2mzteszcA82yc0McxSQ"]}
CH_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
VID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
MAX_BYTES = 1_500_000
STATUS = {"last_run": None, "last_ok": None, "last_error": "", "attached": [], "skipped": []}


def channels() -> dict:
    raw = os.environ.get("YT_HIGHLIGHT_CHANNELS", "").strip()
    if not raw:
        return DEFAULT
    out = {}
    for part in raw.split(";"):
        if "=" in part:
            tid, chs = part.split("=", 1)
            ok = [c.strip() for c in chs.split(",") if CH_RE.match(c.strip())]
            if tid.strip() and ok:
                out[tid.strip()] = ok
    return out


def parse_feed(xml_text: str) -> list:
    """YouTube Atom feed -> [{video_id, title, published, author}] (plain regex, no entity expansion)."""
    out = []
    author = ""
    m = re.search(r"<author>\s*<name>(.*?)</name>", xml_text or "", re.S)
    if m:
        author = html.unescape(m.group(1)).strip()[:60]
    for e in re.findall(r"<entry>(.*?)</entry>", xml_text or "", re.S)[:50]:
        vid = re.search(r"<yt:videoId>([^<]+)</yt:videoId>", e)
        title = re.search(r"<title>(.*?)</title>", e, re.S)
        pub = re.search(r"<published>([^<]+)</published>", e)
        if not (vid and title and VID_RE.match(vid.group(1).strip())):
            continue
        out.append({"video_id": vid.group(1).strip(), "title": html.unescape(title.group(1)).strip()[:200],
                    "published": (pub.group(1).strip() if pub else ""), "author": author})
    return out


_ALIAS = sorted(((a, c) for a, c in ti._LOOKUP.items()), key=lambda x: -len(x[0]))  # longest first ("south africa" before "africa")


def teams_in(title: str) -> list:
    """Canonical team names mentioned in a title, in order of appearance (by names or 3-letter codes)."""
    t = " " + re.sub(r"[^a-z0-9]+", " ", (title or "").lower()) + " "
    found = []
    taken = []
    for alias, canon in _ALIAS:
        for mm in re.finditer(r"(?<= )" + re.escape(alias) + r"(?= )", t):
            span = (mm.start(), mm.end())
            if any(s < span[1] and span[0] < e for s, e in taken):
                continue
            taken.append(span)
            found.append((span[0], canon))
    seen, out = set(), []
    for _, c in sorted(found):
        if c not in seen:
            seen.add(c); out.append(c)
    return out


def gender_in(title: str):
    t = " " + re.sub(r"[^a-z]+", " ", (title or "").lower()) + " "
    w = any(f" {x} " in t for x in ("women", "womens", "woman", "ladies", "girls", "w"))
    m = any(f" {x} " in t for x in ("men", "mens", "boys", "m"))
    if w and not m:
        return "Women"
    if m and not w:
        return "Men"
    return None


def _day(s: str):
    try:
        return datetime.fromisoformat((s or "")[:19].replace("Z", "")).date()
    except ValueError:
        return None


def match_video(v: dict, matches: list):
    """-> (match or None, reason)"""
    teams = teams_in(v["title"])
    if len(teams) < 2:
        return None, "doesn't name two teams"
    if len(teams) > 2:
        return None, "names more than two teams"
    a, b = teams
    g = gender_in(v["title"])
    pub = None
    try:
        pub = datetime.fromisoformat(v["published"].replace("Z", "+00:00")).astimezone(EAT).date()
    except (ValueError, AttributeError):
        pass
    cands = [m for m in matches if {m["home_team"], m["away_team"]} == {a, b}
             and m.get("home_score") is not None and m.get("away_score") is not None]
    if g:
        cands = [m for m in cands if ti._prefix(m) == g]
    if pub:   # played on the day the video went up, or up to 3 days before
        cands = [m for m in cands if not _day(m.get("date")) or pub - timedelta(days=3) <= _day(m["date"]) <= pub]
    if not cands:
        return None, f"no finished {a} v {b} game{' (' + g + ')' if g else ''} near that date"
    if len(cands) > 1:
        if not g and len({ti._prefix(m) for m in cands}) > 1:
            return None, f"{a} v {b} was played in Men and Women — title doesn't say which"
        cands.sort(key=lambda m: m.get("date") or "", reverse=True)   # the latest meeting (e.g. a knockout rematch)
    return cands[0], "ok"


def sync(videos: list, tournament_id: str, load_matches, load_highlights, save_highlight) -> dict:
    matches = load_matches(tournament_id)
    have = {h["match_id"] for h in load_highlights(tournament_id)}
    used = {h["youtube_id"] for h in load_highlights(tournament_id)}
    attached, skipped = [], []
    for v in videos:
        if v["video_id"] in used:
            continue
        m, why = match_video(v, matches)
        if not m:
            skipped.append({"title": v["title"][:120], "why": why}); continue
        if m["match_id"] in have:
            continue  # a highlight is already set (by you or earlier) — never replaced
        save_highlight({"match_id": m["match_id"], "tournament_id": tournament_id, "youtube_id": v["video_id"],
                        "credit": v.get("author") or "YouTube", "added_by": "youtube-auto"})
        have.add(m["match_id"]); used.add(v["video_id"])
        attached.append(f"{m['stage']}: {m['home_team']} v {m['away_team']} ← {v['title'][:80]}")
    return {"attached": attached, "skipped": skipped}


def fetch(channel_id: str) -> str:
    r = requests.get("https://www.youtube.com/feeds/videos.xml", params={"channel_id": channel_id}, timeout=12,
                     headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)"}, stream=True)
    r.raise_for_status()
    body = r.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(body) > MAX_BYTES:
        raise ValueError("feed too large")
    return body.decode("utf-8", "replace")


def run_once(db, force=False):
    STATUS["last_run"] = datetime.now(EAT).isoformat(timespec="seconds")
    if os.environ.get("YT_HIGHLIGHTS_ENABLED", "1") == "0":
        STATUS["last_error"] = "turned off (YT_HIGHLIGHTS_ENABLED=0)"; return STATUS
    today = datetime.now(EAT).date()
    attached, skipped = [], []
    try:
        for tid, chs in channels().items():
            t = db.get_tournament(tid)
            if not t:
                continue
            start, end = _day(t.get("start_date")), _day(t.get("end_date") or t.get("start_date"))
            if not force and (not start or not end or not (start <= today <= end + timedelta(days=3))):
                continue
            for ch in chs:
                res = sync(parse_feed(fetch(ch)), tid, db.load_tournament_matches, db.load_highlights, db.save_highlight)
                attached += res["attached"]; skipped += res["skipped"]
    except Exception as e:
        STATUS["last_error"] = f"{type(e).__name__}: {str(e)[:120]}"
        log.warning("YouTube highlights check failed: %s", STATUS["last_error"])
        return STATUS
    STATUS["attached"] = (attached + STATUS.get("attached", []))[:20]
    STATUS["skipped"] = skipped[:20]
    STATUS.update(last_ok=STATUS["last_run"], last_error="")
    if attached:
        log.info("YouTube highlights attached: %s", attached)
    return STATUS
