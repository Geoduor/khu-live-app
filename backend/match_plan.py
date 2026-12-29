"""
match_plan.py: what a fan needs to go to a game: its page in the app, the ground on a map, the game in the phone's calendar.

KHU makes a game's page once it has been played. Before that, and for a result entered by hand, the game's page in the app
has an address of our own: "game:nlm-ez-2027-01-24-gorillas-v-black-tigers" (own_page). It goes on working when KHU has one.

KHU's fixture lists give short names of grounds ("Thika HS"). A map needs the whole name and the town, or it sends people
to a namesake: "Simba Club" in Kisumu is a sports club in Ogada Street and also a nightclub. PLACES has the names that
are certain. For any other name the app opens a map search instead of directions, so the fan sees what was found.

Times are Kenya's (UTC+3, no summer time). Calendars get them in UTC, so they are right on every phone.
"""
import hashlib
import re
import unicodedata
from datetime import date, datetime, timedelta
from functools import lru_cache
from urllib.parse import quote, urlencode

from scraper import match_calendar_date_key

SITE = "https://khulive.co.ke"
LENGTH = timedelta(minutes=90)  # four quarters of 15 minutes with the breaks
NOWHERE = {"", "h", "a", "tba", "tbc", "tbd", "home", "away"}

# How a ground's name starts in KHU's lists -> its name on the map. Checked on Google Maps on 28 and 29 December 2026: the
# first sixteen (Utalii is the ground beside the ABSA Sports Club, as Geofry says). The others are schools, universities and
# clubs with one address in their town.
PLACES = {
    "dashmesh": "Sikh Union Club, Forest Road, Nairobi",
    "sikh union": "Sikh Union Club, Forest Road, Nairobi",
    "kisumu simba": "Simba Club, Ogada Street, Kisumu",
    "catholic uni": "Catholic University of Eastern Africa, Bogani East Road, Nairobi",
    "asumbi": "Asumbi Teachers Training College, Asumbi",
    "cardinal otunga": "Cardinal Otunga High School, Mosocho",
    "koitalel": "Koitaleel Samoei University College, Nandi",
    "city park": "Kenya Hockey Union, City Park Drive, Nairobi",
    "mathare depot": "Mathare Police Depot, Nairobi",
    "aryans": "Aryans Ground, Mji Mpya Road, Mombasa",
    "uon grounds": "University of Nairobi Sports Ground, Nairobi",
    "prisons ground siaya": "Siaya G.K. Prison, Siaya",
    "utalii": "Utalii Sports Grounds, Thika Road, Nairobi",
    "strathmore": "Strathmore University Sports Complex, Nairobi",
    "daystar uni": "Daystar University, Mombasa Road, Athi River",
    "st charles lwanga": "St Charles Lwanga Secondary School, Mombasa",
    "chuka uni": "Chuka University, Chuka",
    "egerton uni": "Egerton University, Njoro",
    "eregi": "Eregi Teachers Training College, Eregi",
    "greensteds": "Greensteds International School, Nakuru",
    "impala club": "Impala Club, Ngong Road, Nairobi",
    "jamhuri hs": "Jamhuri High School, Nairobi",
    "kabianga uni": "University of Kabianga, Kericho",
    "kaimosi uni": "Kaimosi Friends University, Kaimosi",
    "kakamega hs": "Kakamega High School, Kakamega",
    "kisii uni": "Kisii University, Kisii",
    "kisumu boys": "Kisumu Boys High School, Kisumu",
    "kisumu day": "Kisumu Day High School, Kisumu",
    "ku grounds": "Kenyatta University, Kahawa, Nairobi",
    "maasai girls": "Maasai Girls High School, Narok",
    "migori ttc": "Migori Teachers Training College, Migori",
    "mombasa sports club": "Mombasa Sports Club, Mombasa",
    "musingu": "Musingu High School, Kakamega",
    "parklands sports club": "Parklands Sports Club, Ojijo Road, Nairobi",
    "rongo uni": "Rongo University, Rongo",
    "thika hs": "Thika High School, Thika",
    "usiu": "United States International University Africa, Nairobi",
}
# KHU gives only the town, and one ground is meant (checked on the map too). "Kitale Club" would be another place.
ONLY_THE_TOWN = {"kitale": "St. Anthony's Boys High School, Kitale"}


@lru_cache(maxsize=2000)
def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def own_page(m: dict) -> str:
    """The address of a league game's page in the app when KHU has none, "" for a game without a day or without its teams.
    A game that was moved keeps the one with its first day."""
    day, home, away = match_calendar_date_key(m.get("original_date") or m.get("date") or ""), _plain(m.get("home_team")), _plain(m.get("away_team"))
    return f"game:{_plain(m.get('league_short'))}-{day}-{home}-v-{away}"[:OWN_LONGEST] if re.fullmatch(r"\d{4}-\d\d-\d\d", day) and home and away else ""


OWN_PAGE = re.compile(r"game:([a-z0-9-]*?)-(\d{4}-\d\d-\d\d)-([a-z0-9-]+)")
OWN_LONGEST = 200  # look at the length first: a long address full of days kept OWN_PAGE, and with it the whole server, busy for seconds


def is_own(page: str) -> bool:
    return len(page or "") <= OWN_LONGEST and bool(OWN_PAGE.fullmatch(page or ""))


def on_page(games, page: str):
    """The game a page is about, or None. KHU moves games: when no game of that day is left, the nearest day the two meet."""
    if not is_own(page):
        return next((m for m in games if page and m.get("match_url") == page), None)
    asked = OWN_PAGE.fullmatch(page)
    try:
        day = date.fromisoformat(asked[2])
    except ValueError:  # "2026-99-99"
        return None
    best, off = None, 200  # days; the same clubs a season later are another game
    for m in games:
        if not f"{_plain(m.get('home_team'))}-v-{_plain(m.get('away_team'))}".startswith(asked[3]):
            continue  # other clubs: seen at once, where own_page for every game since 2009 takes a quarter of a second
        has = OWN_PAGE.fullmatch(own_page(m))
        if has and has[1] == asked[1] and has[3] == asked[3]:
            days = abs((date.fromisoformat(has[2]) - day).days)
            if days < off:
                best, off = m, days
    return best


def known(venue: str) -> str:
    """The ground's name in PLACES or ONLY_THE_TOWN, "" for one that is in neither."""
    plain = " ".join(re.sub(r"[^a-z0-9]+", " ", (venue or "").lower()).split())
    return plain if plain in ONLY_THE_TOWN else next((start for start in PLACES if plain == start or plain.startswith(start + " ")), "")


def ground(venue: str) -> dict:
    """{place: its full name for a map, sure: whether we know it, url: directions, or a search when not sure}, or None."""
    name, key = " ".join((venue or "").split()), known(venue)
    if " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split()) in NOWHERE:
        return None
    place = ONLY_THE_TOWN.get(key) or PLACES.get(key, "")
    if place:
        return {"place": f"{place}, Kenya", "sure": True, "url": "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "destination": f"{place}, Kenya"})}
    place = name if "," in name else f"{name}, Kenya"
    return {"place": place, "sure": False, "url": "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": place})}


def _span(when: datetime, timed: bool) -> tuple:
    """(start, end) the way calendars write them: UTC, or whole days when KHU gives no kick-off time."""
    if not timed:
        return f"{when:%Y%m%d}", f"{when + timedelta(days=1):%Y%m%d}"
    return tuple(f"{t - timedelta(hours=3):%Y%m%dT%H%M%SZ}" for t in (when, when + LENGTH))


def _about(m: dict, link: str) -> str:
    return ". ".join(x for x in (m.get("league") or "", "Times and grounds can change", f"Live score: {link}") if x)


def link(m: dict) -> str:
    """The game's page in the app."""
    page = m.get("match_url") or own_page(m)
    return f"{SITE}/#/?o=match&u={quote(page, safe='')}" if page else SITE + "/#/fixtures"


def google(m: dict, when: datetime, timed: bool) -> str:
    """The address that opens Google Calendar with the game filled in."""
    where = ground(m.get("venue"))
    return "https://calendar.google.com/calendar/render?" + urlencode({
        "action": "TEMPLATE", "text": f"{m['home_team']} v {m['away_team']}", "dates": "/".join(_span(when, timed)),
        "details": _about(m, link(m)), "location": where["place"] if where else ""})


def _text(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")  # a bare \r also begins a new line for some calendars
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """No line of a calendar file may be longer than 75 bytes; the rest goes on after a space."""
    out, now = [], ""
    for ch in line:
        if len((now + ch).encode()) > (75 if not out else 74):
            out.append(now)
            now = ""
        now += ch
    return "\r\n ".join([*out, now])


def ics(m: dict, when: datetime, timed: bool, stamp: datetime) -> str:
    """The game as a calendar file, for iPhones and Macs. stamp: now, in UTC."""
    start, end = _span(when, timed)
    day = "" if timed else ";VALUE=DATE"
    where = ground(m.get("venue"))
    who = hashlib.sha1(f"{m.get('match_url') or ''}|{m['home_team']}|{m['away_team']}|{m.get('league_short')}".encode()).hexdigest()[:20]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//KHU Live//khulive.co.ke//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "BEGIN:VEVENT", f"UID:{who}@khulive.co.ke", f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}", f"DTSTART{day}:{start}", f"DTEND{day}:{end}",
             f"SUMMARY:{_text(m['home_team'] + ' v ' + m['away_team'])}", *([f"LOCATION:{_text(where['place'])}"] if where else []),
             f"DESCRIPTION:{_text(_about(m, link(m)))}", f"URL:{link(m)}", "END:VEVENT", "END:VCALENDAR", ""]
    return "\r\n".join(_fold(x) for x in lines)
