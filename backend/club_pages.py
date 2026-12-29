"""
club_pages.py: what a club tells about itself, and the key it does it with.

The admin gives somebody at a club a link. On the phone it opens a page (ClubDesk.jsx) for the club's photo, a few words about
it, training days, contacts, and its players' numbers, positions and photos. Nothing of that shows before the admin has
looked at it, unless the club is trusted. What a club takes away goes at once.

The link is the key: 144 random bits, of which only the fingerprint is kept, and it can be taken back. Words are plain text.
Pictures are drawn anew, so nothing that hides in a file, such as the place where a photo was taken, goes on.

A club's record: {id, name, league, link, by, given, seen, trusted, scores, live: what everybody sees, wait: {part: what waits
for the admin}, said: {part: why it was not taken}}. The parts: "info" (the words), "photo" (the club's), "numbers" (shirt
numbers, positions and captain) and "photo:<player>".
"""
import base64
import hashlib
import io
import json
import re
import secrets
import threading
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from PIL import Image, ImageOps

import match_plan
from playerprofiles import POSITIONS

ROLES = ("Coach", "Assistant coach", "Team manager", "Captain", "Chairperson", "Secretary", "Patron")
SHAPES = {"team": (1200, 675), "player": (400, 400)}  # as the app shows them
LEAST = {"team": 600, "player": 160}                  # pixels wide
MAX_PIXELS = 24_000_000
ABOUT, JOIN, PLACE, NAME = 600, 200, 60, 50  # letters
MOST_ADDED = 40  # players
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

_lock = threading.RLock()
_kept = None  # {id: record}, read from the database once
PHONES = "phones"  # the row with the admin's phones, which hear when something waits


# ── The record of a club ──
def club_id(gender: str, loose_name: str) -> str:
    """The same for a club in every season and league. The men's and women's teams of one club are two."""
    return hashlib.sha1(f"club|{gender}|{loose_name}".encode()).hexdigest()[:12]


def _open(db):
    conn = db.get_connection()
    conn.execute("CREATE TABLE IF NOT EXISTS club_pages (club TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS club_photos (name TEXT PRIMARY KEY, webp TEXT NOT NULL)")  # base64
    return conn


def clubs(db) -> dict:
    """{id: record} of the clubs that have, or had, a key. A record is never changed, only replaced: see save()."""
    global _kept
    with _lock:
        if _kept is None:
            conn = _open(db)
            try:
                _kept = {r["club"]: json.loads(r["data"]) for r in conn.execute("SELECT club, data FROM club_pages WHERE club <> ?", (PHONES,)).fetchall()}
                conn.commit()
            finally:
                conn.close()
        return dict(_kept)


def save(db, rec: dict, now: datetime) -> dict:
    with _lock:
        clubs(db)
        conn = _open(db)
        try:
            conn.execute("""INSERT INTO club_pages (club, data, updated_at) VALUES (?,?,?)
                            ON CONFLICT(club) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at""", (rec["id"], json.dumps(rec), now.isoformat(timespec="seconds")))
            conn.commit()
        finally:
            conn.close()
        _kept[rec["id"]] = rec
    return rec


def phones(db) -> list:
    """The push addresses of the admin's phones."""
    conn = _open(db)
    try:
        r = conn.execute("SELECT data FROM club_pages WHERE club = ?", (PHONES,)).fetchone()
        return json.loads(r["data"]) if r else []
    finally:
        conn.close()


def set_phone(db, endpoint: str, on: bool, now: datetime):
    left = [p for p in phones(db) if p != endpoint]
    conn = _open(db)
    try:
        conn.execute("INSERT INTO club_pages (club, data, updated_at) VALUES (?,?,?) ON CONFLICT(club) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                     (PHONES, json.dumps(([endpoint] if on else []) + left[:4]), now.isoformat(timespec="seconds")))
        conn.commit()
    finally:
        conn.close()


def new(id_: str, name: str, league: str) -> dict:
    return {"id": id_, "name": name, "league": league, "link": "", "by": "", "given": "", "seen": "", "trusted": False, "scores": False, "live": {}, "wait": {}, "said": {}}


def _mark(token: str) -> str:
    return hashlib.sha256(f"club|{token}".encode()).hexdigest()


def give_link(rec: dict, by: str, now: datetime) -> tuple:
    """(record, token): a new key for the club. One given before stops working."""
    token = secrets.token_urlsafe(18)
    return {**rec, "link": _mark(token), "by": by, "given": now.isoformat(timespec="seconds"), "seen": ""}, token


def find(db, token: str):
    """The club a key is for, or None."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token or ""):
        return None
    mark = _mark(token)
    return next((r for r in clubs(db).values() if r["link"] and secrets.compare_digest(r["link"], mark)), None)


def seen(db, rec: dict, now: datetime) -> dict:
    """Notes, once an hour at most, that the key was used."""
    if rec["seen"] and now - datetime.fromisoformat(rec["seen"]) < timedelta(hours=1):
        return rec
    return save(db, {**rec, "seen": now.isoformat(timespec="seconds")}, now)


# ── What a club sends: checked, and put the way the app shows it ──
def _text(value, most: int, what: str, lines: int = 1) -> str:
    """Plain text in at most so many lines."""
    rows = [r for row in str(value or "").split("\n") if (r := " ".join(re.sub(r"[\x00-\x1f\x7f<>]+", " ", row).split()))]
    text = "\n".join([*rows[:lines - 1], " ".join(rows[lines - 1:])]).strip()
    if len(text) > most:
        raise ValueError(f"{what}: {most} letters at most, please.")
    if re.search(r"https?:|www\.|\b[a-z0-9-]+\.(?:com|co|org|net|ke|me|link|info)\b", text, re.I):
        raise ValueError(f"{what}: please put addresses of websites into the fields for links.")
    return text


def _phone(value) -> str:
    """"0712 345 678" -> "+254712345678"; a number of another country only with its +."""
    text = str(value or "").strip()
    if not text:
        return ""
    digits = re.sub(r"\D", "", text)
    if re.fullmatch(r"(?:254|0)?([17]\d{8})", digits):
        return "+254" + digits[-9:]
    if text.startswith("+") and 8 <= len(digits) <= 15 and not digits.startswith("254"):
        return "+" + digits
    raise ValueError("That phone number does not look right. Write it like 0712 345 678.")


def _email(value) -> str:
    text = str(value or "").strip()
    if text and (len(text) > 100 or not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", text)):
        raise ValueError("That e-mail address does not look right.")
    return text


# network: (its sites, how a name there looks, the address of a name)
NETS = {
    "instagram": (("instagram.com",), r"[A-Za-z0-9._]{2,30}", "https://www.instagram.com/{}/"),
    "facebook": (("facebook.com", "fb.com"), r"[A-Za-z0-9.-]{3,60}", "https://www.facebook.com/{}"),
    "tiktok": (("tiktok.com",), r"[A-Za-z0-9._]{2,24}", "https://www.tiktok.com/@{}"),
    "x": (("x.com", "twitter.com"), r"[A-Za-z0-9_]{2,15}", "https://x.com/{}"),
    "youtube": (("youtube.com",), r"[A-Za-z0-9._-]{3,30}", "https://www.youtube.com/@{}"),
}
SAID = {"instagram": "Instagram", "facebook": "Facebook", "tiktok": "TikTok", "x": "X", "youtube": "YouTube", "website": "Website"}


def _link(net: str, value) -> str:
    """The address of the club's page on a network, from its name there or an address; "" for none."""
    text = str(value or "").strip()
    if not text:
        return ""
    wrong = ValueError(f"{SAID[net]}: that address does not look right.")
    if len(text) > 200 or re.search(r"[\s<>\"'\\]", text):
        raise wrong
    if net != "website" and re.fullmatch(NETS[net][1], text.lstrip("@")) and not any(text.lower().endswith(s) for s in NETS[net][0]):
        return NETS[net][2].format(text.lstrip("@"))
    try:
        url = urlsplit(text if re.match(r"https?://", text, re.I) else f"https://{text}")
        host, port = (url.hostname or "").lower(), url.port
    except ValueError:
        raise wrong
    if url.username or url.password or port or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24}", host):
        raise wrong
    if net == "website":
        return f"{url.scheme.lower()}://{host}{url.path if url.path != '/' else ''}{'?' + url.query if url.query else ''}"
    if not any(host == s or host.endswith("." + s) for s in NETS[net][0]) or url.path in ("", "/"):
        raise wrong
    query = f"?{url.query}" if net == "facebook" and url.path == "/profile.php" else ""  # elsewhere it only says who shared the address
    return f"https://{host}{url.path}{query}"


def _training(rows) -> list:
    """[{days: [0 is Monday], from, to, place}], at most five."""
    out = []
    for r in rows if isinstance(rows, list) else []:
        r = r if isinstance(r, dict) else {}
        days = sorted({d for d in r.get("days") or [] if type(d) is int and 0 <= d <= 6})
        times = [str(r.get(k) or "") for k in ("from", "to")]
        place = _text(r.get("place"), PLACE, "Training ground")
        if not days and not any(times) and not place:
            continue
        if not days:
            raise ValueError("Training: tap the days, please.")
        if any(t and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t) for t in times) or (times[1] and not times[0]):
            raise ValueError("Training: write the time like 17:00.")
        out.append({"days": days, "from": times[0], "to": times[1], "place": place})
    return out[:5]


def clean_info(raw: dict, year: int) -> dict:
    """What the club wrote, only the fields that say something. ValueError says what is wrong, for the person who wrote it."""
    raw = raw if isinstance(raw, dict) else {}
    founded = str(raw.get("founded") or "").strip()
    if founded and not (founded.isdigit() and 1880 <= int(founded) <= year):
        raise ValueError(f"The year the club was founded: between 1880 and {year}.")
    people = []
    for p in (raw.get("people") if isinstance(raw.get("people"), list) else [])[:8]:
        name = _text(p.get("name") if isinstance(p, dict) else "", NAME, "Name")
        if name:
            people.append({"role": p.get("role") if p.get("role") in ROLES else ROLES[0], "name": name})
    links = raw.get("links") if isinstance(raw.get("links"), dict) else {}
    out = {"about": _text(raw.get("about"), ABOUT, "About the club", lines=6), "founded": int(founded or 0), "training": _training(raw.get("training")),
           "join": bool(raw.get("join")), "join_text": _text(raw.get("join_text"), JOIN, "Looking for players") if raw.get("join") else "", "people": people,
           "phone": _phone(raw.get("phone")), "email": _email(raw.get("email")), "links": {n: u for n in SAID if (u := _link(n, links.get(n)))}}
    out["whatsapp"] = bool(out["phone"] and raw.get("whatsapp", True))
    if out["join"] and not (out["phone"] or out["email"] or out["links"]):
        raise ValueError("You are looking for players: give a phone number, an e-mail address or a link, so that they can reach you.")
    return {k: v for k, v in out.items() if v}


def clean_numbers(raw: dict, squad: dict) -> dict:
    """{players?: {id: {jersey, position}}, captain?, add?: [{name, jersey, position}]}: only what is new. squad: {id: {name,
    jersey, position, captain}} as the app has it. add: players KHU does not list; for some clubs it lists nobody."""
    raw, changed, add = raw if isinstance(raw, dict) else {}, {}, []

    def details(name, p):
        number, position = p.get("jersey"), p.get("position") or ""
        if number is not None and not (type(number) is int and 0 <= number <= 99):
            raise ValueError(f"{name}: a shirt number is between 0 and 99.")
        if position and position not in POSITIONS:
            raise ValueError(f"{name}: that position is not known.")
        return {"jersey": number, "position": position}
    for pid, p in (raw.get("players") if isinstance(raw.get("players"), dict) else {}).items():
        now = squad.get(pid)
        new_ = details(now["name"], p if isinstance(p, dict) else {}) if now else {}  # None: gone from KHU's list in the meantime
        if now and (new_["jersey"], new_["position"]) != (now["jersey"], now["position"]):
            changed[pid] = new_
    names = {" ".join(p["name"].lower().split()) for p in squad.values()}
    for p in (raw.get("add") if isinstance(raw.get("add"), list) else [])[:MOST_ADDED + 1]:
        name = _text(p.get("name") if isinstance(p, dict) else "", NAME, "Name of a player")
        if not name:
            continue
        if len(name.split()) < 2 or max(len(w) for w in name.split()) < 3 or not re.fullmatch(r"[^\W\d_][^\d_/\\|@#*+=()\[\]{}]+", name):
            raise ValueError(f"{name}: write the first and the last name, letters only.")
        if name.lower() in names:
            raise ValueError(f"{name} is on the list already.")
        names.add(name.lower())
        add.append({"name": name, **details(name, p)})
    if len(add) > MOST_ADDED:
        raise ValueError(f"{MOST_ADDED} new players at a time, please.")
    worn = {}
    for name, number, is_new in [*((p["name"], changed.get(pid, p)["jersey"], pid in changed) for pid, p in squad.items()), *((p["name"], p["jersey"], True) for p in add)]:
        if number is not None and number in worn and (is_new or worn[number][1]):
            raise ValueError(f"Number {number} is there twice: {worn[number][0]} and {name}.")
        if number is not None:
            worn.setdefault(number, (name, is_new))
    out, captain = {**({"players": changed} if changed else {}), **({"add": add} if add else {})}, raw.get("captain")
    if captain in squad and not squad[captain]["captain"]:
        out["captain"] = captain
    return out


def picture(data_url: str, shape: str) -> str:
    """A photo as the phone sends it (data:image/…;base64,…) -> a new WebP picture in one of the SHAPES, base64."""
    m = re.fullmatch(r"data:image/(?:jpeg|png|webp);base64,([A-Za-z0-9+/=]+)", data_url or "")
    try:
        raw = base64.b64decode(m[1], validate=True)
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as file:
            if file.width * file.height > MAX_PIXELS:
                raise ValueError
            whole = ImageOps.exif_transpose(file).convert("RGB")
    except Exception:  # noqa: BLE001: whatever is wrong with it, it is no picture for us
        raise ValueError("That file is not a photo the app can use. Choose a JPEG or PNG picture.")
    if whole.width < LEAST[shape]:
        raise ValueError(f"That photo is too small: it must be at least {LEAST[shape]} pixels wide.")
    w, h = SHAPES[shape]
    less = min(1, whole.width / w, whole.height / h)
    out = io.BytesIO()
    ImageOps.fit(whole, (max(1, round(w * less)), max(1, round(h * less))), Image.Resampling.LANCZOS, centering=(0.5, 0.3)).save(out, "WEBP", quality=78, method=6)
    return base64.b64encode(out.getvalue()).decode()


# ── Pictures: "<club>|photo", with "?" at the end while it waits, and "<club>|photo:<player>?" (a player's own is in player_profiles) ──
def _put_photo(db, name: str, webp: str):
    conn = _open(db)
    try:
        conn.execute("DELETE FROM club_photos WHERE name = ?", (name,))
        if webp:
            conn.execute("INSERT INTO club_photos (name, webp) VALUES (?, ?)", (name, webp))
        conn.commit()
    finally:
        conn.close()


def photo(db, club: str, part: str = "photo", waiting: bool = False) -> str:
    """The picture as base64, "" for none."""
    conn = _open(db)
    try:
        r = conn.execute("SELECT webp FROM club_photos WHERE name = ?", (f"{club}|{part}{'?' if waiting else ''}",)).fetchone()
    finally:
        conn.close()
    return r["webp"] if r else ""


# ── From the club to the page ──
def _without(d: dict, part: str) -> dict:
    return {k: v for k, v in d.items() if k != part}


def _said(rec: dict, part: str) -> dict:
    return {**rec, "said": _without(rec["said"], part)}


def send(db, rec: dict, part: str, value, now: datetime) -> dict:
    """Something new from the club waits for the admin. value: the words or numbers, or a picture() for the parts that are one."""
    if part.startswith("photo"):
        _put_photo(db, f"{rec['id']}|{part}?", value)
        value = hashlib.sha1(value.encode()).hexdigest()[:8]
    return save(db, {**_said(rec, part), "wait": {**rec["wait"], part: {"at": now.isoformat(timespec="seconds"), "is": value}}}, now)


def take(db, rec: dict, part: str, now: datetime, put_players) -> dict:
    """What waits becomes what everybody sees. put_players(changes, add): writes to the players' profiles. changes: {id: {jersey?,
    position?, captain?, photo?}}; add: [{name, jersey, position}]."""
    value, live = rec["wait"][part]["is"], dict(rec["live"])
    if part == "info":
        live = {**({"photo": live["photo"]} if live.get("photo") else {}), **value}
    elif part == "photo":
        _put_photo(db, f"{rec['id']}|photo", photo(db, rec["id"], "photo", True))
        live["photo"] = value
    elif part == "numbers":
        changes = {pid: dict(p) for pid, p in value.get("players", {}).items()}
        if value.get("captain"):
            changes.setdefault(value["captain"], {})["captain"] = True
        put_players(changes, value.get("add", []))
    else:
        put_players({part.split(":")[1]: {"photo": photo(db, rec["id"], part, True)}}, [])
    if part.startswith("photo"):
        _put_photo(db, f"{rec['id']}|{part}?", "")
    return save(db, {**_said(rec, part), "live": live, "wait": _without(rec["wait"], part)}, now)


def refuse(db, rec: dict, part: str, why: str, now: datetime) -> dict:
    """The admin does not take it, and may say why."""
    if part.startswith("photo"):
        _put_photo(db, f"{rec['id']}|{part}?", "")
    return save(db, {**rec, "wait": _without(rec["wait"], part), "said": {**rec["said"], part: " ".join((why or "").split())[:200]}}, now)


def take_photo_off(db, rec: dict, part: str, now: datetime) -> dict:
    """The club takes a photo away: the one that waits, and the club's own that everybody sees. At once, nobody has to agree."""
    _put_photo(db, f"{rec['id']}|{part}?", "")
    if part == "photo":
        _put_photo(db, f"{rec['id']}|photo", "")
    return save(db, {**_said(rec, part), "wait": _without(rec["wait"], part), "live": _without(rec["live"], "photo") if part == "photo" else rec["live"]}, now)


def forget_player(db, rec: dict, pid: str, now: datetime) -> dict:
    """Nothing about a player who was taken out waits any more."""
    rec = take_photo_off(db, rec, f"photo:{pid}", now)
    waits = (rec["wait"].get("numbers") or {}).get("is")
    if not waits or (pid not in waits.get("players", {}) and waits.get("captain") != pid):
        return rec
    left = {k: v for k, v in {**waits, "players": _without(waits.get("players", {}), pid), "captain": "" if waits.get("captain") == pid else waits.get("captain")}.items() if v}
    return save(db, {**rec, "wait": {**_without(rec["wait"], "numbers"), **({"numbers": {**rec["wait"]["numbers"], "is": left}} if left else {})}}, now)


def days_of(days: list) -> str:
    """"Tuesday and Thursday", "Monday to Friday"."""
    names = [DAYS[d] for d in days]
    if len(days) > 2 and days == list(range(days[0], days[-1] + 1)):
        return f"{names[0]} to {names[-1]}"
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def training_in_words(t: dict) -> str:
    """"Tuesday and Thursday, 17:00 to 19:00, at City Park"."""
    time = " to ".join(x for x in (t["from"], t["to"]) if x)
    return ", ".join(x for x in (days_of(t["days"]), time, t["place"] and f"at {t['place']}") if x)


def public(rec: dict) -> dict:
    """What a club tells about itself, for its page in the app; {} for nothing."""
    live = (rec or {}).get("live") or {}
    out = {k: v for k, v in live.items() if k != "photo"}
    if live.get("photo"):
        out["photo"] = f"/api/clubs/{rec['id']}/photo?v={live['photo']}"
    if live.get("training"):
        out["training"] = [{**t, "ground": g if g and g["sure"] else None} for t in live["training"] for g in [match_plan.ground(t["place"])]]
    return out


# ── Backup ──
def export_all(db) -> dict:
    conn = _open(db)
    try:
        return {"clubs": list(clubs(db).values()), "photos": {r["name"]: r["webp"] for r in conn.execute("SELECT name, webp FROM club_photos").fetchall()}}
    finally:
        conn.close()


def import_all(db, data, now: datetime) -> int:
    """Restore the clubs that are not here."""
    n, data = 0, data if isinstance(data, dict) else {}
    photos = data.get("photos") if isinstance(data.get("photos"), dict) else {}
    for r in data.get("clubs") or []:
        if isinstance(r, dict) and re.fullmatch(r"[0-9a-f]{12}", str(r.get("id"))) and r["id"] not in clubs(db):
            save(db, {**new(r["id"], "", ""), **r}, now)
            for name, webp in photos.items():
                if name.startswith(r["id"] + "|") and re.fullmatch(r"[A-Za-z0-9+/=]+", str(webp)):
                    _put_photo(db, name, webp)
            n += 1
    return n
