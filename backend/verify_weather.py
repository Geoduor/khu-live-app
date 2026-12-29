"""Match-day weather: MET Norway is asked for nothing before the admin accepts its terms, then no more than its terms allow; and the hour a game starts gets its own weather."""
import json, logging, os, sys, tempfile
from datetime import datetime, timedelta, timezone
logging.disable(logging.CRITICAL)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import push
push.DB_PATH = db.DB_PATH
import main
import match_plan
import weather as w
from fastapi.testclient import TestClient

db.init_db()
main.scheduler.pause()
main._rate_limit = lambda *a, **k: None
c, fails = TestClient(main.app), []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ->  {str(why)[:400]}" if why and not ok else ""))
    if not ok: fails.append(label)
def raises(f):
    try: f()
    except Exception: return True
    return False

NOW = datetime(2027, 1, 22, 9, 40)  # Kenya's time: a Friday
SECONDS = NOW.replace(tzinfo=w.EAT).timestamp()
def sample(first=datetime(2027, 1, 22, 6), hourly=60, days=10, code=lambda t: "partlycloudy_day"):
    """In MET's own format (docs.api.met.no/doc/ForecastJSON): every hour for a while, then every six; the last step says nothing of the hours after it."""
    out, t, end = [], first, first + timedelta(days=days)
    while t <= end:
        hour = (t.hour + 3) % 24
        step = {"instant": {"details": {"air_pressure_at_sea_level": 1020.5, "air_temperature": 16.0 + min(hour, 24 - hour) * 0.8, "cloud_area_fraction": 40.1, "relative_humidity": 60.0, "wind_from_direction": 90.0, "wind_speed": 2.0 + hour / 10}}}
        if (t - first) < timedelta(hours=hourly): step["next_1_hours"] = {"summary": {"symbol_code": code(t)}, "details": {"precipitation_amount": 0.4}}
        if t < end: step["next_6_hours"] = {"summary": {"symbol_code": code(t)}, "details": {"precipitation_amount": 1.4}}
        out.append({"time": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "data": step})
        t += timedelta(hours=1) if t - first < timedelta(hours=hourly) else timedelta(hours=6 - t.hour % 6)
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [36.82, -1.27, 1700]}, "properties": {"meta": {"updated_at": "2027-01-22T05:00:00Z", "units": {"air_temperature": "celsius", "wind_speed": "m/s"}}, "timeseries": out}}

print("1. The grounds")
keys = [*match_plan.PLACES, *match_plan.ONLY_THE_TOWN]
check("every ground the app knows has a place", all(w.spot(k) in w.SPOTS for k in keys) and set(w.NEAR) <= set(keys), [k for k in keys if w.spot(k) not in w.SPOTS])
check("the places are in Kenya, with no more decimals than MET takes", all(-4.8 < la < 1.5 and 33.9 < lo < 40 and round(la, 4) == la and round(lo, 4) == lo for la, lo in w.SPOTS.values()))
check("as KHU writes them", [w.spot(v) for v in ("Utalii Sports Club", "KU Grounds", "Kitale", "Kisumu Simba Club", "Thika HS")] == ["Nairobi", "Kahawa", "Kitale", "Kisumu", "Thika"])
check("no weather for a ground we do not know, nor for a namesake", [w.spot(v) for v in ("", "H", "TBA", "Kitale Club", "Jovena Grounds", None)] == [""] * 6)

print("2. Nothing without the admin")
asked = []
def fetch(lat, lon, since=""):
    asked.append((lat, lon, since))
    return answer() if callable(answer) else answer
answer = (sample(), "Fri, 22 Jan 2027 07:12:18 GMT", "Fri, 22 Jan 2027 06:41:02 GMT")
at = lambda d, h, m=0: datetime(2027, 1, d, h, m)
games = [(at(24, 15), "Utalii Sports Club"), (at(24, 13), "City Park"), (at(29, 15), "Kitale"), (at(23, 11), "Nowhere Ground"), (at(31, 20), "KU Grounds"), (at(20, 11), "Thika HS")]
now = [SECONDS]
run = lambda when=None: w.run_once(db, games, when or NOW, fetch=fetch, clock=lambda: now[0], pause=0)
check("MET is asked for nothing while the weather is off, and it is off at the start", run() == 0 and not asked and not w.is_on(db))
H = {"x-admin-token": "tok-123"}
check("only the admin sees and moves the switch", [c.get("/api/admin/weather").status_code, c.post("/api/admin/weather", json={"on": True, "read_terms": True}).status_code] == [401, 401] and not w.is_on(db), c.get("/api/admin/weather").status_code)
r = c.post("/api/admin/weather", json={"on": True}, headers=H)
check("not on without having read the terms", r.status_code == 400 and "terms" in r.json()["detail"] and not w.is_on(db), r.text)
main._kenya_time = lambda: NOW
r = c.post("/api/admin/weather", json={"on": True, "read_terms": True}, headers=H).json()
check("on, with the day it was accepted and where the terms are", r["on"] and r["since"] == "2027-01-22" and r["terms"].startswith("https://docs.api.met.no/") and r["places"] == [], r)

print("3. As seldom as MET asks")
check("one look a place, for the games of the next nine days, the first game first", run() == 2 and asked == [(-1.27, 36.82, ""), (1.02, 35.0, "")], asked)
rec = w._all(db)
check("the next look at least three hours later, though it expires before that, and not at the same minute for all", all(3 * 3600 + 60 <= rec[p]["next"] - SECONDS <= 3 * 3600 + 1500 for p in ("Nairobi", "Kitale")), rec["Nairobi"]["next"] - SECONDS)
now[0] += 3 * 3600 - 5
check("nothing before that", run(NOW + timedelta(hours=2, minutes=59)) == 0 and len(asked) == 2)
now[0] += 1600; answer = (None, "Fri, 22 Jan 2027 13:20:00 GMT", ""); asked.clear()
check("nor after it while the game is more than two days away: twelve hours then", run(NOW + timedelta(hours=3, minutes=10)) == 0 and not asked)
now[0] = SECONDS + 5 * 3600
check("within two days of its game a place is looked at again, and only for something new", run(NOW + timedelta(hours=5)) == 1 and asked == [(-1.27, 36.82, "Fri, 22 Jan 2027 06:41:02 GMT")], asked)
check("no news: the forecast stays, and its date", len(w._all(db)["Nairobi"]["steps"]) > 60 and w._all(db)["Nairobi"]["modified"] == "Fri, 22 Jan 2027 06:41:02 GMT" and w._all(db)["Nairobi"]["read"] == int(now[0]))
late = "Sat, 23 Jan 2027 02:00:00 GMT"; answer = (sample(), late, ""); asked.clear(); now[0] = w._all(db)["Nairobi"]["next"] + 1; run(NOW + timedelta(hours=9))
check("a later \"Expires\" is waited for", w._all(db)["Nairobi"]["next"] >= w._http_time(late) + 60, w._all(db)["Nairobi"]["next"])

class Refused(Exception):
    def __init__(self, code): super().__init__("https://api.met.no/x?lat=1"); self.response = type("R", (), {"status_code": code})()
def refuse(code):
    def f(): raise Refused(code)
    return f
w._kept = {"": {"on": True}}; asked.clear(); answer = refuse(429); now[0] = SECONDS
check("refused: MET is left alone for every place, for six hours", run() == 1 and len(asked) == 1 and run() == 0 and w._quiet == SECONDS + 6 * 3600, asked)
check("the admin sees why, without the address asked for", w.about(db)["error"] == "Nairobi: Refused 429", w.about(db)["error"])
now[0] += 6 * 3600 + 1; answer = refuse(500); asked.clear()
check("another trouble: that place again after an hour, the others go on", run(NOW + timedelta(hours=6)) == 2 and len(asked) == 2 and run(NOW + timedelta(hours=6)) == 0 and 3600 < w._all(db)["Kitale"]["next"] - now[0] < 3600 + 901, asked)
w._kept = None
check("the switch is kept through a restart", w.is_on(db))
os.environ["WEATHER_ENABLED"] = "0"; check("WEATHER_ENABLED=0 on the server switches it off too", not w.is_on(db)); del os.environ["WEATHER_ENABLED"]

print("4. How it is asked")
calls = []
class Raw:
    def __init__(self, body): self.body = body
    def read(self, n, decode_content=False): return self.body[:n]
class Answer:
    def __init__(self, code=200, body=b"{}", headers=None): self.status_code, self.raw, self.headers = code, Raw(body), headers or {}
    def raise_for_status(self):
        if self.status_code >= 400: raise w.requests.HTTPError("no", response=self)
    def close(self): calls.append("closed")
def get(url, **k): calls.append((url, k)); return reply
real, w.requests.get = w.requests.get, get
reply = Answer(body=json.dumps(sample()).encode(), headers={"Expires": "x", "Last-Modified": "Fri, 22 Jan 2027 06:41:02 GMT"})
data, exp, mod = w._fetch(-1.27, 36.82)
check("over https, from the app under its own name, with a page that says who we are", calls[0][0] == "https://api.met.no/weatherapi/locationforecast/2.0/compact" and "https://khulive.co.ke/about.html" in calls[0][1]["headers"]["User-Agent"] and calls[0][1]["params"] == {"lat": -1.27, "lon": 36.82} and "If-Modified-Since" not in calls[0][1]["headers"] and calls[-1] == "closed", calls)
reply = Answer(304); r = w._fetch(-1.27, 36.82, "Fri, 22 Jan 2027 06:41:02 GMT")
check("with the date of what we have; \"not modified\" is no error", r == (None, "", "Fri, 22 Jan 2027 06:41:02 GMT") and calls[-2][1]["headers"]["If-Modified-Since"] == "Fri, 22 Jan 2027 06:41:02 GMT", r)
reply = Answer(body=b"x" * (w.MAX_BYTES + 5)); check("an answer that is far too large is not read to the end", raises(lambda: w._fetch(0, 0)))
reply = Answer(403); check("a refusal says its number", raises(lambda: w._fetch(0, 0)))
w.requests.get = real
broken = sample(); broken["properties"]["timeseries"][3]["data"]["instant"]["details"]["air_temperature"] = 400
check("an answer that is not what it was is not taken", raises(lambda: w.parse(broken)) and raises(lambda: w.parse({"properties": {"timeseries": []}})) and raises(lambda: w.parse({})) and raises(lambda: w.parse("x")))

print("5. The weather when a game starts")
def with_sky(code, **k):
    w._kept = {"": {"on": True}, "Nairobi": {"read": SECONDS, "next": 0, "modified": "", "steps": w.parse(sample(code=lambda t: code, **k))}}
at_ = lambda when, venue="City Park", clock=SECONDS: w.at_start(db, venue, when, clock=lambda: clock)
with_sky("lightrainshowers_day")
check("in Kenya's time: the hour of the start, not three hours off", at_(at(23, 15)) == {"temp": 23, "wind": 13, "sky": "light showers", "icon": "rain"}, at_(at(23, 15)))  # 15:00: 16 + 9 x 0.8 = 23.2; wind 3.5 m/s
check("half past the hour: between the two", at_(at(23, 9, 30))["temp"] == round(16 + 9.5 * 0.8), at_(at(23, 9, 30)))
check("later in the forecast, where the steps are six hours apart", at_(at(28, 12)) == {"temp": round((23.2 + 23.2) / 2), "wind": round((2.9 + 3.5) / 2 * 3.6), "sky": "light showers", "icon": "rain"}, at_(at(28, 12)))
check("nothing before the forecast begins, after it ends, or for a ground we do not know", [at_(at(22, 8)), at_(datetime(2027, 2, 2, 15)), at_(at(23, 15), "Nowhere Ground")] == [None] * 3, [at_(at(22, 8)), at_(datetime(2027, 2, 2, 15))])
check("a forecast that has not been read for a day and a half is not shown", at_(at(23, 15), clock=SECONDS + 35 * 3600) and at_(at(23, 15), clock=SECONDS + 37 * 3600) is None)
says = {}
for code in ("clearsky_night", "fair_day", "cloudy", "fog", "heavyrainandthunder", "rainshowersandthunder_day", "lightssnowshowersandthunder_day", "somethingnew"):
    with_sky(code); says[code] = (at_(at(23, 15))["sky"], at_(at(23, 15))["icon"])
check("in words, by day and by night, with thunder; a sky we have no word for is left out, the rest stays", list(says.values()) == [("clear sky", "sun"), ("fair", "sun"), ("cloudy", "cloud"), ("fog", "fog"), ("heavy rain and thunder", "storm"), ("showers and thunder", "storm"), ("", ""), ("", "")], says)

print("6. On the game's page")
with_sky("cloudy")
page = "game:nlm-ez-2027-01-24-gorillas-v-black-tigers"
game = {"home_team": "Gorillas", "away_team": "Black Tigers", "date": "2027-01-24 15:00", "venue": "Utalii Sports Club", "league": "National League Men - Eastern Zone", "league_short": "NLM-EZ", "home_score": None, "away_score": None, "match_url": ""}
class Clock(datetime):
    @classmethod
    def now(cls, tz=None): return NOW.replace(tzinfo=w.EAT).astimezone(tz) if tz else NOW
main.datetime = Clock
w.time = type("T", (), {"time": staticmethod(lambda: SECONDS), "sleep": staticmethod(lambda s: None)})
plan = lambda **k: main._match_plan({**game, "match_url": page, **k})
real_at = w.at_start
w.at_start = lambda d, v, s: real_at(d, v, s, clock=lambda: SECONDS)
check("a game to come has the weather of its start", plan().get("weather") == {"temp": 23, "wind": 13, "sky": "cloudy", "icon": "cloud"} and plan()["calendar"], plan())
main.cache["fixtures_results"] = {"live": [], "results": [], "fixtures": [game]}
r = c.get("/api/match", params={"url": page}).json()
check("as the phone gets it", r.get("weather", {}).get("temp") == 23, r)
check("not a game without a time, one that is on, one that was put off, nor one that was played", not any("weather" in plan(**k) for k in ({"date": "2027-01-24"}, {"is_live": True, "home_score": 0, "away_score": 0}, {"status_info": {"status": "postponed"}}, {"home_score": 1, "away_score": 0})))
def bang(*a, **k): raise RuntimeError("x")
w.at_start = bang
check("trouble with the weather keeps no page from opening", "calendar" in plan() and "weather" not in plan())
w.at_start = lambda d, v, s: real_at(d, v, s, clock=lambda: SECONDS)
seen = []
w.run_once = lambda d, g, n: seen.extend(g)
main.cache["fixtures_results"]["fixtures"] = [game, {**game, "date": "2027-01-25"}]
main._weather_job()
check("the job looks at the league's games with a time, and at the play-offs", (datetime(2027, 1, 24, 15), "Utalii Sports Club") in seen and len([g for g in seen if g[1] == "Utalii Sports Club"]) == 1 and (datetime(2027, 1, 31, 11), "Impala Club") in seen, seen)
check("off again: gone from the page", c.post("/api/admin/weather", json={"on": False}, headers=H).json()["on"] is False and "weather" not in plan())

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: " + "; ".join(fails)); sys.exit(bool(fails))
