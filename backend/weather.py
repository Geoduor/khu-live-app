"""
weather.py: the weather at the ground when a league game starts, from the forecast of MET Norway (Locationforecast 2.0: any
place on earth, ten days ahead, free for everybody under CC BY 4.0).

MET's terms (docs.api.met.no/doc/TermsOfService and its FAQ, read on 29 December 2026) shape this module:
- somebody in charge reads and accepts them before the service is used. So nothing is asked until the admin has said so and
  switched the weather on ("Backup and weather" on admin.html);
- a place outside the Nordic countries is asked for at most every three hours, never before "Expires", with
  If-Modified-Since, and never at a fixed minute of the hour;
- places have at most 4 decimals, the User-Agent says who we are, and only our server asks, never a fan's phone;
- where the weather is shown, MET Norway is named as the source, with the licence ("based on": we round and work out the hour).

The forecast is made for squares of about 9 km. So a ground here is its town, or its part of Nairobi.
"""
import json
import logging
import os
import random
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import requests

import match_plan

log = logging.getLogger("khu")

URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
TERMS = "https://docs.api.met.no/doc/TermsOfService"
AGENT = "KHU-Live/1.0 (+https://khulive.co.ke/about.html)"
EAT = timezone(timedelta(hours=3))
MAX_BYTES = 2_000_000
WAIT = 3 * 3600        # seconds between two looks at one place, at least
CALM = 12 * 3600       # and while its game is more than two days away
AFTER_ERROR = 3600
AFTER_REFUSAL = 6 * 3600  # 403 or 429: leave MET alone for a while, for every place
OLD = 36 * 3600        # a forecast that was read longer ago is not shown
AHEAD = timedelta(days=9)
AT_ONCE = 6            # places a run

# place: (latitude, longitude)
SPOTS = {
    "Nairobi": (-1.27, 36.82), "Karen": (-1.35, 36.76), "Kahawa": (-1.2, 36.91), "Athi River": (-1.45, 37.04), "Thika": (-1.04, 37.08),
    "Kisumu": (-0.1, 34.76), "Siaya": (0.06, 34.29), "Asumbi": (-0.62, 34.62), "Kisii": (-0.68, 34.77), "Rongo": (-0.76, 34.6), "Migori": (-1.06, 34.47),
    "Kakamega": (0.28, 34.75), "Musingu": (0.21, 34.77), "Eregi": (0.15, 34.7), "Kaimosi": (0.13, 34.85), "Mosoriot": (0.32, 35.17), "Kitale": (1.02, 35.0),
    "Kabianga": (-0.45, 35.14), "Njoro": (-0.37, 35.93), "Nakuru": (-0.34, 36.18), "Narok": (-1.08, 35.87), "Chuka": (-0.32, 37.66), "Mombasa": (-4.05, 39.67),
}
# a ground of match_plan.py: its place. The grounds of Nairobi not named here are in "Nairobi".
NEAR = {
    "kisumu simba": "Kisumu", "catholic uni": "Karen", "asumbi": "Asumbi", "cardinal otunga": "Kisii", "koitalel": "Mosoriot", "aryans": "Mombasa",
    "prisons ground siaya": "Siaya", "daystar uni": "Athi River", "st charles lwanga": "Mombasa", "chuka uni": "Chuka", "egerton uni": "Njoro", "eregi": "Eregi",
    "greensteds": "Nakuru", "kabianga uni": "Kabianga", "kaimosi uni": "Kaimosi", "kakamega hs": "Kakamega", "kisii uni": "Kisii", "kisumu boys": "Kisumu",
    "kisumu day": "Kisumu", "ku grounds": "Kahawa", "maasai girls": "Narok", "migori ttc": "Migori", "mombasa sports club": "Mombasa", "musingu": "Musingu",
    "rongo uni": "Rongo", "thika hs": "Thika", "usiu": "Kahawa", "kitale": "Kitale",
}

SKY = {  # MET's symbol: (in words, the picture in the app)
    "clearsky": ("clear sky", "sun"), "fair": ("fair", "sun"), "partlycloudy": ("partly cloudy", "suncloud"), "cloudy": ("cloudy", "cloud"), "fog": ("fog", "fog"),
    "lightrainshowers": ("light showers", "rain"), "rainshowers": ("showers", "rain"), "heavyrainshowers": ("heavy showers", "rain"),
    "lightrain": ("light rain", "rain"), "rain": ("rain", "rain"), "heavyrain": ("heavy rain", "rain"),
}

_lock = threading.Lock()
_kept = None    # {place: {read, next, modified, steps}} and {"": {on, since}}, read from the database once
_quiet = 0.0    # no request before then: MET has refused one
STATUS = {"last_error": ""}


def spot(venue: str) -> str:
    """The place of a ground as KHU names it, "" for a ground we do not know."""
    known = match_plan.known(venue)
    return known and NEAR.get(known, "Nairobi")


# ── What is kept ──
def _open(db):
    conn = db.get_connection()
    conn.execute("CREATE TABLE IF NOT EXISTS weather (place TEXT PRIMARY KEY, data TEXT NOT NULL)")
    return conn


def _all(db) -> dict:
    global _kept
    with _lock:
        if _kept is None:
            conn = _open(db)
            try:
                _kept = {r["place"]: json.loads(r["data"]) for r in conn.execute("SELECT place, data FROM weather").fetchall()}
                conn.commit()
            finally:
                conn.close()
        return _kept


def _keep(db, place: str, data: dict):
    _all(db)
    with _lock:
        conn = _open(db)
        try:
            conn.execute("INSERT INTO weather (place, data) VALUES (?, ?) ON CONFLICT(place) DO UPDATE SET data = excluded.data", (place, json.dumps(data, separators=(",", ":"))))
            conn.commit()
        finally:
            conn.close()
        _kept[place] = data


def is_on(db) -> bool:
    return bool((_all(db).get("") or {}).get("on")) and os.environ.get("WEATHER_ENABLED", "1") != "0"


def switch(db, on: bool, now: datetime) -> dict:
    """on: the admin has read MET's terms and accepts them."""
    _keep(db, "", {"on": bool(on), "since": now.strftime("%Y-%m-%d")})
    return about(db)


def about(db) -> dict:
    """For the admin: {on, since, terms, places: [{place, read: "2027-01-23 14:05"}], error}."""
    have = _all(db)
    return {"on": is_on(db), "since": (have.get("") or {}).get("since", ""), "terms": TERMS, "error": STATUS["last_error"],
            "places": [{"place": p, "read": datetime.fromtimestamp(r["read"], EAT).strftime("%Y-%m-%d %H:%M")} for p, r in sorted(have.items()) if p and r.get("steps")]}


# ── The forecast ──
def parse(data) -> list:
    """MET's answer -> [[start, air temperature, wind in m/s, hours the sky is for, symbol]]. Raises when it is not what is expected."""
    out = []
    for step in data["properties"]["timeseries"]:
        at, d = datetime.strptime(step["time"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp(), step["data"]
        now, hours = d["instant"]["details"], next((h for h in (1, 6) if f"next_{h}_hours" in d), 0)
        if hours:  # the very last steps have no weather of their own
            temp, wind = float(now["air_temperature"]), float(now["wind_speed"])
            if not (-60 <= temp <= 60 and 0 <= wind <= 120):
                raise ValueError("temperature or wind")
            out.append([int(at), round(temp, 1), round(wind, 1), hours, re.sub(r"[^a-z_]", "", str(d[f"next_{hours}_hours"]["summary"]["symbol_code"]))[:60]])
    if len(out) < 10:
        raise ValueError(f"only {len(out)} steps")
    return sorted(out)[:300]


def _fetch(lat: float, lon: float, since: str = "") -> tuple:
    """(the answer or None when nothing is new, "Expires", "Last-Modified")."""
    r = requests.get(URL, params={"lat": lat, "lon": lon}, timeout=20, stream=True, headers={"User-Agent": AGENT, "Accept": "application/json", **({"If-Modified-Since": since} if since else {})})
    try:
        r.raise_for_status()
        if r.status_code == 304:
            return None, r.headers.get("Expires", ""), r.headers.get("Last-Modified", "") or since
        body = r.raw.read(MAX_BYTES + 1, decode_content=True)
        if len(body) > MAX_BYTES:
            raise ValueError("file too large")
        return json.loads(body), r.headers.get("Expires", ""), r.headers.get("Last-Modified", "")
    finally:
        r.close()


def _http_time(text: str) -> float:
    try:
        return datetime.strptime(text, "%a, %d %b %Y %H:%M:%S GMT").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0.0


def places_for(games, now: datetime) -> dict:
    """{place: start of its next game}, for the games of the next nine days with a time and a ground we know. games: [(start, venue)]."""
    out = {}
    for start, venue in games:
        place = now - timedelta(hours=2) <= start <= now + AHEAD and spot(venue)
        if place and start < out.get(place, datetime.max):
            out[place] = start
    return out


def run_once(db, games, now: datetime, fetch=_fetch, clock=time.time, pause=1.0) -> int:
    """Reads the forecasts that are due; returns how many were read. now: Kenya's time, as the games have it."""
    global _quiet
    if not is_on(db) or clock() < _quiet:
        return 0
    have, done = _all(db), 0
    for place, start in sorted(places_for(games, now).items(), key=lambda x: x[1]):
        old = have.get(place) or {}
        if clock() < max(old.get("next", 0), old.get("read", 0) + (WAIT if start - now < timedelta(days=2) else CALM) if old.get("steps") else 0):
            continue
        if done == AT_ONCE:
            break
        done += 1
        if done > 1:
            time.sleep(pause)
        at = clock()
        try:
            data, expires, modified = fetch(*SPOTS[place], since=old.get("modified", "") if old.get("steps") else "")
            steps, modified = (old["steps"], modified or old["modified"]) if data is None else (parse(data), modified)
            later = max(at + WAIT, min(_http_time(expires), at + 24 * 3600)) + random.randint(60, 1500)
            _keep(db, place, {"read": int(at), "next": int(later), "modified": modified[:60], "steps": steps})
            STATUS["last_error"] = ""
        except Exception as e:  # noqa: BLE001: the network, a refusal, or an answer that is not what it was
            code = getattr(getattr(e, "response", None), "status_code", 0)
            STATUS["last_error"] = f"{place}: {type(e).__name__}{f' {code}' if code else ''}"
            log.warning("Weather, %s", STATUS["last_error"])
            if code in (403, 429):
                _quiet = at + AFTER_REFUSAL
                break
            _keep(db, place, {**old, "next": int(at + AFTER_ERROR + random.randint(60, 900))})
    return done


def at_start(db, venue: str, start: datetime, clock=time.time):
    """{temp: °C, wind: km/h, sky: "light showers", icon} when a game starts, or None. start: Kenya's time."""
    place = spot(venue)
    rec = place and is_on(db) and _all(db).get(place)
    if not rec or not rec.get("steps") or clock() - rec["read"] > OLD:
        return None
    when, steps = start.replace(tzinfo=EAT).timestamp(), rec["steps"]
    i = max((n for n, s in enumerate(steps) if s[0] <= when), default=-1)
    if i < 0 or when >= steps[i][0] + steps[i][3] * 3600:
        return None
    (t, temp, wind, _, code), after = steps[i], steps[i + 1] if i + 1 < len(steps) else None
    if after:  # between two steps, which later in the forecast are six hours apart
        share = (when - t) / (after[0] - t)
        temp, wind = temp + (after[1] - temp) * share, wind + (after[2] - wind) * share
    symbol = re.sub(r"_(day|night|polartwilight)$", "", code)
    sky, icon = SKY.get(symbol.replace("andthunder", ""), ("", ""))
    if sky and symbol.endswith("andthunder"):
        sky, icon = f"{sky} and thunder", "storm"
    return {"temp": round(temp), "wind": round(wind * 3.6), "sky": sky, "icon": icon}
