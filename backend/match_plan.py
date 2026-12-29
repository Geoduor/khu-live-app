"""
match_plan.py: what a fan needs to go to a game: the ground on a map and the game in the phone's calendar.

KHU's fixture lists give short names of grounds ("Thika HS"). A map needs the whole name and the town, or it sends people
to a namesake: "Simba Club" in Kisumu is a sports club in Ogada Street and also a nightclub. PLACES has the names that
are certain. For any other name the app opens a map search instead of directions, so the fan sees what was found.

Times are Kenya's (UTC+3, no summer time). Calendars get them in UTC, so they are right on every phone.
"""
import hashlib
import re
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

SITE = "https://khulive.co.ke"
LENGTH = timedelta(minutes=90)  # four quarters of 15 minutes with the breaks
NOWHERE = {"", "h", "a", "tba", "tbc", "tbd", "home", "away"}

# How a ground's name starts in KHU's lists -> its name on the map. Checked on Google Maps on 28 December 2026: the first
# twelve. The others are schools, universities and clubs with one address in their town.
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
    "strathmore complex": "Strathmore University, Madaraka, Nairobi",
    "thika hs": "Thika High School, Thika",
    "usiu": "United States International University Africa, Nairobi",
}
# KHU gives only the town, and one ground is meant (checked on the map too). "Kitale Club" would be another place.
ONLY_THE_TOWN = {"kitale": "St. Anthony's Boys High School, Kitale"}


def ground(venue: str) -> dict:
    """{place: its full name for a map, sure: whether we know it, url: directions, or a search when not sure}, or None."""
    name = " ".join((venue or "").split())
    plain = " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())
    if plain in NOWHERE:
        return None
    place = ONLY_THE_TOWN.get(plain) or next((full for start, full in PLACES.items() if plain == start or plain.startswith(start + " ")), "")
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
    return f"{SITE}/#/?o=match&u={quote(m['match_url'], safe='')}" if m.get("match_url") else SITE + "/#/fixtures"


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
