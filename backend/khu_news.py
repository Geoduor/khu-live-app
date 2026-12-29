"""
khu_news.py: what KHU publishes on its own website: its magazine (Hockey Jamii, a PDF about once a month) and its news.

The app shows the title, the date and the picture, and the first lines of a news text; the rest opens on KHU's website.
Read every six hours from the public list of posts of KHU's site (WordPress). Our own weekend round-ups are something
else (roundups.py).

Websites like KHU's do get broken into to post advertising. So more than FLOOD new posts at once wait until the admin
has seen them and presses "Read KHU's website now", and the admin can hide any post.

KHU's website is slow and its pictures are large, so each post's picture is fetched once and kept here in the two sizes
the app shows (cut).
"""
import base64
import hashlib
import html
import io
import json
import logging
import re
import threading
from contextlib import contextmanager
from datetime import datetime
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup
from PIL import Image, ImageOps

import scraper as sc

logger = logging.getLogger("khu_news")
FEED = (f"{sc.BASE_URL}/wp-json/wp/v2/posts?per_page=100&_embed=wp:featuredmedia"
        "&_fields=id,date,link,title,content,featured_media,_links,_embedded")
FLOOD = 5
SHORTEST = 80  # a post with less text than this, and no PDF, has nothing to read
EXCERPT = 220
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "v", "vs", "with"}
CAPITALS = {"KHU", "FIH", "AFHF", "AGM", "USIU", "UON", "KCA", "UK", "USA"}  # and any word with a number or without a vowel
PLAIN = {"monthly", "hockey", "jamii", "issue", "edition", "magazine", "the", "of"}  # a magazine called no more than this has no headline
PICTURES = {"small": (288, 216), "cover": (720, 405)}  # in the list, and on top of the page
MOST_FILES = 60  # posts whose pictures stay in memory, about 150 KB each
MAX_PIXELS = 8_000_000  # a picture is opened whole, at 3 or 4 bytes each; WordPress itself makes none of more than 6.6 million

_items = None  # what the database holds, read once: [{…, hidden}]
_lock = threading.Lock()  # held while it is read or changed: visitors, a reading and the pictures come at the same time
_files = {}  # {pic: {small, cover}}: pictures already asked for, so that no visitor makes the database send one again
held = 0  # how many new posts the last reading left waiting


# ── reading a post ───────────────────────────────────────────────────────────
def headline(text: str) -> str:
    """KHU's title without its shouting: "EIGHTH IN THE WORLD." -> "Eighth in the World"."""
    text = " ".join(html.unescape(text or "").split())
    if not text.isupper():
        return text
    keep = lambda w: re.sub(r"\W", "", w) in CAPITALS or re.search(r"\d", w) or not re.search(r"[AEIOUY]", w)
    words = [w if keep(w) else w.lower() if i and w.lower() in SMALL else w.capitalize() for i, w in enumerate(text.split())]
    return " ".join(words).rstrip(".")


def _month(word: str):
    """0 for "january" or "jan", 11 for "december" or "dec"; None for another word."""
    return next((i for i, full in enumerate(MONTHS) if word in (full.lower(), full[:3].lower())), None)


def issue_of(name: str, posted: str) -> tuple:
    """(issue number or 0, "October 2026") of a magazine, from its file name; the date it was posted fills the gaps."""
    m = re.search(r"(?:issue|edition)[\W_]*0*(\d{1,3})(?!\d)", name, re.I) or re.search(r"(?<!\d)0(\d\d)(?!\d)", name)
    month = next((_month(w) for w in re.findall(r"[a-z]+", name.lower()) if _month(w) is not None), None)
    year, on = re.search(r"(?<!\d)(20\d\d)(?!\d)", name), datetime.fromisoformat(posted)
    if month is None:
        return int(m.group(1)) if m else 0, f"{MONTHS[on.month - 1]} {on.year}"
    return int(m.group(1)) if m else 0, f"{MONTHS[month]} {year.group(1) if year else on.year - (month >= on.month)}"


def picture(post: dict) -> tuple:
    """(small, large) address of a post's picture on KHU's site, or two blanks."""
    media = next(iter((post.get("_embedded") or {}).get("wp:featuredmedia") or []), {}) or {}
    sizes = (media.get("media_details") or {}).get("sizes") or {}
    pick = lambda *names: next((u for u in ((sizes.get(n) or {}).get("source_url") for n in names) if sc.is_allowed_khu_url(u or "")), "")
    return pick("medium", "thumbnail", "full"), pick("medium_large", "large", "full", "medium")


def parse(posts: list) -> list:
    """KHU's posts -> [{id, kind: magazine or news, title, date, issue, url: KHU's page, pdf, image, cover, text}]. Posts
    with nothing to read are left out. All of it is plain text and addresses on KHU's own site."""
    out = []
    for p in posts:
        soup, url = BeautifulSoup((p.get("content") or {}).get("rendered") or "", "html.parser"), p.get("link") or ""
        pdf = next((a["href"] for a in soup.find_all("a", href=True) if urlparse(a["href"]).path.lower().endswith(".pdf") and sc.is_allowed_khu_url(a["href"])), "")
        text = re.sub(r"\s+([.,;:!?])", r"\1", " ".join(soup.get_text(" ").split()))
        title = headline(BeautifulSoup((p.get("title") or {}).get("rendered") or "", "html.parser").get_text())
        if not title or not sc.is_allowed_khu_url(url) or not (pdf or len(text) >= SHORTEST):
            continue
        name = unquote(pdf.rsplit("/", 1)[-1])
        item = {"id": int(p["id"]), "kind": "news", "title": title[:160], "date": str(p["date"])[:10], "issue": 0, "url": url, "pdf": pdf, "text": ""}
        item["image"], item["cover"] = picture(p)
        if pdf and "jamii" in f"{title} {name}".lower():
            item["kind"] = "magazine"
            item["issue"], month = issue_of(f"{name} {text}", item["date"])
            if all(w in PLAIN or _month(w) is not None for w in re.findall(r"[a-z]+", title.lower())):
                item["title"] = f"Hockey Jamii, {month}"
        elif not pdf:
            cut = text[:EXCERPT].rsplit(" ", 1)[0].rstrip(" ,;:.-–")
            item["text"] = text if len(text) <= EXCERPT else f"{cut}…"
        out.append(item)
    return out


def cut(raw: bytes) -> dict:
    """A JPEG, PNG, WebP or GIF -> {small, cover}: new WebP pictures in the shapes the app shows, cut from the top and never
    larger than the picture was. An error for anything else."""
    with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP", "GIF")) as picture:
        if picture.width * picture.height > MAX_PIXELS:
            raise ValueError(f"{picture.width} x {picture.height} is too large")
        whole = ImageOps.exif_transpose(picture).convert("RGBA")
    out = {}
    for name, (w, h) in PICTURES.items():
        less = min(1, whole.width / w, whole.height / h)
        part = ImageOps.fit(whole, (max(1, round(w * less)), max(1, round(h * less))), Image.Resampling.LANCZOS, centering=(0.5, 0))
        flat = Image.new("RGB", part.size, "white")
        flat.paste(part, mask=part.getchannel("A"))
        file = io.BytesIO()
        flat.save(file, "WEBP", quality=78, method=6)
        out[name] = file.getvalue()
    return out


# ── storage ──────────────────────────────────────────────────────────────────
def _ensure(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS khu_news (id INTEGER PRIMARY KEY, data_json TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS khu_news_pics (post_id INTEGER PRIMARY KEY, small TEXT NOT NULL, cover TEXT NOT NULL)")  # base64
    conn.commit()


def every(db) -> list:
    """Every post we hold, newest first, with `hidden`."""
    global _items
    items = _items
    if items is None:
        with _lock:
            conn = db.get_connection()
            try:
                _ensure(conn)
                rows = conn.execute("SELECT id, data_json, hidden FROM khu_news").fetchall()
            finally:
                conn.close()
            items = _items = sorted(({**json.loads(r["data_json"]), "hidden": bool(r["hidden"])} for r in rows), key=lambda x: (x["date"], x["id"]), reverse=True)
    return items


def shown(db) -> list:
    return [{k: v for k, v in x.items() if k != "hidden"} for x in every(db) if not x["hidden"]]


@contextmanager
def _changing(db):
    """A connection to change the posts with: all of it or nothing, and they are read again afterwards."""
    global _items
    with _lock:
        conn = db.get_connection()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()
            _items = None
            _files.clear()


def _write(db, changed: list, gone: list):
    with _changing(db) as conn:
        for x in changed:
            conn.execute("""INSERT INTO khu_news (id, data_json, updated_at) VALUES (?,?,?)
                            ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at""",
                         (x["id"], json.dumps(x, ensure_ascii=False), datetime.now().isoformat()))
        for i in gone:
            conn.execute("DELETE FROM khu_news WHERE id = ?", (i,))
            conn.execute("DELETE FROM khu_news_pics WHERE post_id = ?", (i,))


def hide(db, post_id: int, hidden: bool) -> bool:
    """Take a post off the app, or put it back."""
    if not any(x["id"] == post_id for x in every(db)):
        return False
    with _changing(db) as conn:
        conn.execute("UPDATE khu_news SET hidden = ? WHERE id = ?", (int(hidden), post_id))
    return True


def refresh(db, fetch, size_of, accept: bool = False) -> dict:
    """Read KHU's posts again. fetch(url) -> parsed JSON; size_of(pdf address) -> bytes or 0, asked once per PDF.
    accept: also take more than FLOOD new posts. Returns {new, changed, gone, held}."""
    global held
    have, found = {x["id"]: {k: v for k, v in x.items() if k != "hidden"} for x in every(db)}, parse(fetch(FEED))
    if not found or len(found) < len(have) / 2:
        raise ValueError(f"{len(found)} posts, expected about {len(have)}")
    new = [x for x in found if x["id"] not in have]
    held = len(new) if have and len(new) > FLOOD and not accept else 0
    if held:
        found = [x for x in found if x["id"] in have]
    for x in found:
        old = have.get(x["id"]) or {}
        x["bytes"] = old.get("bytes") if x["pdf"] and old.get("pdf") == x["pdf"] and old.get("bytes") else size_of(x["pdf"]) if x["pdf"] else 0
        if old.get("pic") and (old["image"], old["cover"]) == (x["image"], x["cover"]):
            x["pic"] = old["pic"]
    changed = [x for x in found if x != have.get(x["id"])]
    gone = [i for i in have if i not in {x["id"] for x in found}]
    if changed or gone:
        _write(db, changed, gone)
    return {"new": 0 if held else len(new), "changed": len(changed) - (0 if held else len(new)), "gone": len(gone), "held": held}


def keep_pictures(db, download) -> int:
    """Fetch the picture of every post shown that has none here yet, and keep it as `cut` makes it. Its name goes into the
    post as `pic`: the post's number and a fingerprint, so that another picture has another address. download(address) ->
    bytes. One that does not come or cannot be read is asked for again at the next reading; the app has KHU's own until then."""
    kept = 0
    for x in shown(db):
        address = x["cover"] or x["image"]
        if not address or x.get("pic"):
            continue
        try:
            made = cut(download(address))
        except Exception as e:  # noqa: BLE001 - whatever a strange file does to the library, the other pictures go on
            logger.info(f"KHU news: no picture for post {x['id']}: {type(e).__name__}: {e}")
            continue
        kept += _keep(db, x, made)
    return kept


def _keep(db, x: dict, made: dict) -> bool:
    """Write the picture of post x and its name, unless KHU changed the post or took it down while the picture was on the
    way. Asks the database itself: when a new version goes live, two servers read KHU's news side by side for a while."""
    named = {**x, "pic": f"{x['id']}-{hashlib.sha256(made['small'] + made['cover']).hexdigest()[:8]}"}
    with _changing(db) as conn:
        row = conn.execute("SELECT data_json FROM khu_news WHERE id = ?", (x["id"],)).fetchone()
        if not row or json.loads(row["data_json"]) != x or not conn.execute(
                "UPDATE khu_news SET data_json = ?, updated_at = ? WHERE id = ? AND data_json = ?",
                (json.dumps(named, ensure_ascii=False), datetime.now().isoformat(), x["id"], row["data_json"])).rowcount:
            return False
        conn.execute("""INSERT INTO khu_news_pics (post_id, small, cover) VALUES (?,?,?)
                        ON CONFLICT(post_id) DO UPDATE SET small=excluded.small, cover=excluded.cover""",
                     (x["id"], *(base64.b64encode(made[size]).decode("ascii") for size in ("small", "cover"))))
    return True


def picture_file(db, pic: str, size: str):
    """The WebP picture called `pic` in the size "small" or "cover"; None when no post that is shown has it."""
    post = next((x["id"] for x in shown(db) if x.get("pic") == pic), None)
    if post is None or size not in PICTURES:
        return None
    with _lock:
        if pic not in _files:
            conn = db.get_connection()
            try:
                row = conn.execute("SELECT small, cover FROM khu_news_pics WHERE post_id = ?", (post,)).fetchone()
            finally:
                conn.close()
            if not row:
                return None
            while len(_files) >= MOST_FILES:
                _files.pop(next(iter(_files)))
            _files[pic] = {name: base64.b64decode(row[name]) for name in PICTURES}
        return _files[pic][size]
