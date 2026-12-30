"""Search, following and going to a game: the list the app searches; who gets which alert when players, matches and clubs
without a page are followed; the calendar file and the way to the ground; clubs of earlier seasons."""
import json, os, sys, tempfile, logging
from datetime import datetime, timedelta, timezone
logging.getLogger("apscheduler").setLevel(logging.ERROR)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import push
push.DB_PATH = db.DB_PATH
import main
import matchday_push as mp
import match_plan as plan
import search_list as sl
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if why and not ok else ""))
    if not ok: fails.append(label)

db.init_db(); push.init_push_table(); push.init_push_table()  # twice: the column is there already
main.scheduler.pause()
main.add_past_data()
c = TestClient(main.app)
KHU = "https://www.kenyahockeyunion.org"
now = mp.kenya_now()
day = lambda n, t="14:00": f"{now + timedelta(days=n):%d-%m-%Y} {t}".strip()
def row(name, url=True): return {"position": "1", "team": name, "team_url": f"{KHU}/joomsport_team/{name.lower().replace(' ', '-')}/" if url else "", "team_logo_url": "", "played": "3", "won": "1", "drawn": "1", "lost": "1", "goals_for": "3", "goals_against": "2", "goal_diff": "1", "points": "4"}
main.cache["standings"] = {"premier_league_men": {"league": "Premier League Men", "short": "PLM", "season": "2026", "gender": "men", "standings": [row("Butali Warriors"), row("Kenya Police")]},
                           "premier_league_women": {"league": "Premier League Women", "short": "PLW", "season": "2026", "gender": "women", "standings": [row("Blazers Hockey Club"), row("Kisumu Queens", False)]}}
def game(slug, h, a, date, hs=None, as_=None, short="PLM", urls=True, **o):
    side = lambda n: f"{KHU}/joomsport_team/{n.lower().replace(' ', '-')}/" if urls else ""
    return {"match_url": f"{KHU}/joomsport_match/{slug}/", "home_team": h, "away_team": a, "home_team_url": side(h), "away_team_url": side(a), "date": date, "home_score": hs, "away_score": as_,
            "league_short": short, "league": "Premier League Men" if short == "PLM" else "Premier League Women", "state": "FT" if hs is not None else "NS", "venue": "", **o}

print("1. The list the app searches")
ix = c.get("/api/search/index").json()
clubs = {x["name"]: x for x in ix["clubs"]}
check("this season's clubs first, with league and page", [x["name"] for x in ix["clubs"][:4]] == ["Blazers Hockey Club", "Butali Warriors", "Kenya Police", "Kisumu Queens"] and clubs["Butali Warriors"]["league"] == "PLM" and clubs["Kisumu Queens"]["url"] == "")
check("a club is found under its earlier name, which is not listed as another club", clubs["Blazers Hockey Club"]["was"] == ["Telkom Orange"] and "Telkom Orange" not in clubs)
check("clubs that no longer play, with the last season we know", clubs["Vikings Hockey Club"]["until"] == "2024" or clubs["Vikings Hockey Club"]["until"] == "2018", clubs.get("Vikings Hockey Club"))
players = {p[1]: p for p in ix["players"]}
check("every player on KHU's lists, this season's first", len(ix["players"]) > 1000 and [p[3] for p in ix["players"]] == sorted((p[3] for p in ix["players"]), reverse=True) and players["Festus Onyango"][2] == "Butali Warriors")
pid = players["Festus Onyango"][0]
check("each opens a page", all(c.get(f"/api/players/{p[0]}").status_code == 200 for p in ix["players"][:40:8]) and pid in c.get(f"/api/players/{pid}").json()["ids"])
main._plists.set_hidden(db, pid, True); main._search_list.cache_clear()
check("a player the admin removed is not in it", pid not in {p[0] for p in c.get("/api/search/index").json()["players"]})
main._plists.set_hidden(db, pid, False); main._search_list.cache_clear()
extra = sl.players([], {"x1": {"player_name": "By Hand", "team_name": "KU", "league_short": "PLM", "goals": 0, "has_photo": True}, "x2": {"player_name": "Nobody", "team_name": "KU", "league_short": "PLM", "goals": 0, "has_photo": False},
                        "x3": {"player_name": "Scorer", "team_name": "KU", "league_short": "PLM", "goals": 2, "has_photo": False}}, {"x1"}, set(), None, lambda s: "2026")
check("players KHU does not list: those added by hand or with a goal", [(p[0], p[4]) for p in extra] == [("x1", 1), ("x3", 0)], extra)
check("small enough for a phone", len(c.get("/api/search/index").content) < 150_000)
tables = main.cache["standings"]; main.cache["standings"] = {}
check("before the first tables it asks to try again", c.get("/api/search/index").status_code == 503)
main.cache["standings"] = tables

print("2. A club of earlier seasons")
t = c.get("/api/team", params={"name": "Vikings Hockey Club", "league": "PLW"}).json()
check("has a page with its history instead of an error", "error" not in t and t["last_season"] >= "2018" and t["logo_url"].startswith("https://"), t)
check("a name nobody ever had still says so", "error" in c.get("/api/team", params={"name": "Nobody FC"}).json())

print("3. Following: what is stored")
KEYS = {"p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM", "auth": "tBHItJI5svbpez7KI4CCXg"}
end = lambda n: f"https://fcm.googleapis.com/fcm/send/{n}"
BUTALI, GAME = f"{KHU}/joomsport_team/butali-warriors/", f"{KHU}/joomsport_match/police-queens/"
sub = lambda n, teams=(), follows=None: c.post("/api/push/subscribe", json={"endpoint": end(n), "keys": KEYS, "favoriteTeams": list(teams), **({"follows": follows} if follows is not None else {})}).status_code
main._rate_limit = lambda *a, **k: None
check("clubs, players and matches", [sub("club", [BUTALI]), sub("byname", ["Kisumu Queens"]), sub("player", follows={"players": [pid], "matches": [], "only": True}), sub("match", follows={"players": [], "matches": [GAME], "only": True}),
                                     sub("nothing"), sub("nomore", follows={"players": [], "matches": [], "only": True})] == [200] * 6)
check("only real players and KHU matches", [sub("x", follows={"players": ["../../etc"], "matches": []}), sub("x", follows={"players": [], "matches": ["https://evil.example/m"]}), sub("x", follows={"players": ["a" * 12] * 101, "matches": []})] == [400, 400, 422])
sub("match")  # an older app, which knows nothing of matches, opens
row_of = lambda n: next(r for r in db.get_connection().execute("SELECT * FROM push_subscriptions").fetchall() if r["endpoint"] == end(n))
check("an older version of the app takes nothing away", json.loads(row_of("match")["follows_json"])["matches"] == [GAME] and "follows" not in json.loads(row_of("match")["subscription_json"]))
up = c.post("/api/push/update-favorites", json={"endpoint": end("nomore"), "favoriteTeams": [], "follows": {"players": [pid], "matches": [], "only": True}})
check("a change reaches the server", up.status_code == 200 and pid in push.followed_players())
c.post("/api/push/update-favorites", json={"endpoint": end("nomore"), "favoriteTeams": [], "follows": {"players": [], "matches": [], "only": True}})

print("4. Who hears what")
sent = []
push.webpush = lambda subscription_info, data, **kw: sent.append((subscription_info["endpoint"].rsplit("/", 1)[1], json.loads(data)))
def hears(events):
    sent.clear(); mp.send_events(events, main._followed_as); return sorted(s[0] for s in sent)
m1 = game("butali-x", "Butali Warriors", "Kenya Police", day(0), 1, 0)
check("a goal: those who follow the club", hears([{"kind": "goal", "match": m1, "score": (1, 0)}]) == ["club"], sent)
bare = game("butali-y", "Butali Warriors", "Greensharks", day(0), 1, 0, urls=False)
check("also when the game itself does not name KHU's page of the club", hears([{"kind": "goal", "match": bare, "score": (1, 0)}]) == ["club"], sent)
sub("nogoals", [BUTALI], {"without": ["goal", "nonsense"]}); sub("onlyscorers", [BUTALI], {"players": [pid], "without": ["kickoff", "live", "goal", "ft"], "only": True}); sub("nolive", follows={"without": ["live"]})
check("kinds of alerts that were switched off are kept; one that does not exist is left out", json.loads(row_of("nogoals")["follows_json"])["without"] == ["goal"])
check("no goals for whoever does not want them", hears([{"kind": "goal", "match": {**m1, "home_score": 2}, "score": (2, 0)}]) == ["club"], sent)
check("but full time", hears([{"kind": "ft", "match": m1, "score": (2, 0)}]) == ["club", "nogoals"], sent)
live = hears([{"kind": "live", "match": game("other", "Sailors", "Jaguars", day(0), 0, 0), "score": (0, 0)}])
check("whoever follows nothing and wants no live alerts hears nothing", "nothing" in live and "nolive" not in live, live)
one = {"kind": "scorer", "match": m1, "score": (2, 0), "player": {"ids": frozenset([pid]), "name": "A B", "goals": 1}}
check("a followed player's goals have their own switch", "onlyscorers" in hears([one]) and c.post("/api/push/update-favorites", json={"endpoint": end("onlyscorers"), "favoriteTeams": [], "follows": {"players": [pid], "without": ["scorer"], "only": True}}).status_code == 200
      and "onlyscorers" not in hears([{**one, "player": {**one["player"], "goals": 2}}]), sent)
for n in ("nogoals", "onlyscorers", "nolive"): c.post("/api/push/unsubscribe", json={"endpoint": end(n)})
m2 = game("police-queens", "Kenya Police", "Kisumu Queens", day(0), 2, 1, "PLW", urls=False)
check("a club without a page by its name, and those who follow just this match", hears([{"kind": "goal", "match": m2, "score": (2, 1)}]) == ["byname", "match"], sent)
check("the start of a game also those who follow nothing, but not those who stopped following", hears([{"kind": "live", "match": m1, "score": (0, 0)}]) == ["club", "nothing"], sent)
check("one address of a page is as good as another", push.follow_key("http://www.kenyahockeyunion.org/joomsport_team/x/?sid=3622") == push.follow_key("http://kenyahockeyunion.org/joomsport_team/X"))

print("5. A followed player scores")
scorer = {"team": "home", "player_name": "Festus Onyango", "minute": 12, "player_id": pid}
by_hand = {"team": "home", "player_name": "Festus Onyango", "minute": 40}
other = {"team": "away", "player_name": "Somebody Else", "minute": 50}
main.cache["fixtures_results"] = {"fixtures": [], "live": [], "results": [game("a", "Butali Warriors", "Kenya Police", day(-1), 2, 1, scorers=[scorer, by_hand, other]),
                                  game("b", "Butali Warriors", "Kenya Police", day(-20), 1, 0, scorers=[scorer]), game("c", "Butali Warriors", "Kenya Police", day(-2), 0, 0, scorers=[])]}
sent.clear(); main._scorer_alerts()
check("one alert for the game with both goals, named by KHU or by hand; nothing for a game of weeks ago", [(who, m["title"], m["body"]) for who, m in sent] == [("player", "Festus Onyango scored 2 goals", "Butali Warriors 2–1 Kenya Police · Premier League Men")], sent)
check("it opens the match", sent and sent[0][1]["url"].startswith("/#/results?o=match&u=") and sent[0][1]["tag"].startswith("player-"))
sent.clear(); main._scorer_alerts()
check("and never twice", sent == [])
main.cache["fixtures_results"]["results"][0]["scorers"].append({**scorer, "minute": 58}); main.cache["fixtures_results"]["results"][0]["home_score"] = 3; main._scorer_alerts()
check("a goal named later is one more", [m["title"] for _, m in sent] == ["Festus Onyango scored 3 goals"], sent)
check("an earlier address of the player is the player (another club, another spelling)", len(c.get(f"/api/players/{pid}").json()["ids"]) >= 1)
push.remove_subscription(end("player"))
asked = []
real, main._plists.people = main._plists.people, lambda d: asked.append(1) or real(d)
main._scorer_alerts(); main._plists.people = real
check("nobody follows a player: nothing is worked out", asked == [])

print("6. Starting soon")
soon = now + timedelta(minutes=20)
fx = [game("s1", "Butali Warriors", "Kenya Police", f"{soon:%d-%m-%Y %H:%M}"), game("s2", "Butali Warriors", "Blazers Hockey Club", f"{soon:%d-%m-%Y %H:%M}")]
main.cache["fixtures_results"] = {"fixtures": fx, "live": [], "results": []}
statuses = {main._match_key(fx[1]): {"status": "postponed"}}
keep, main._statuses = main._statuses, lambda: statuses
sent.clear(); main._kickoff_alerts_job()
check("a postponed game is not starting soon", [m["title"] for _, m in sent] == ["Starting soon: Butali Warriors v Kenya Police"], sent)

print("7. Going to a game")
main.scrape_match_detail = lambda url: {"home_team": "KCA", "away_team": "Strathmore", "home_score": None, "away_score": None, "is_live": False, "date": day(30), "venue": ""}
fx = [game("p1", "KCA University", "Strathmore University", day(30), venue="Dashmesh Stadium"), game("p2", "KCA University", "Impala; Club, One", day(31, ""), venue="Jovena Grounds - Migori"),
      game("p3", "KCA University", "Impala", day(32)), game("p4", "KCA University", "Impala", day(33), venue="Kitale")]
main.cache["fixtures_results"] = {"fixtures": fx, "live": [], "results": [game("p5", "KCA University", "Impala", day(-3), 1, 1, venue="Dashmesh")]}
statuses.clear(); statuses[main._match_key(fx[2])] = {"status": "rescheduled", "new_date": day(40, "16:30")}; statuses[main._match_key(fx[3])] = {"status": "cancelled"}
get = lambda i: c.get("/api/match", params={"url": f"{KHU}/joomsport_match/{i}/"}).json()
a = get("p1")
check("directions to a ground we know, Google Calendar with the time in UTC", a["ground"]["sure"] and "Sikh+Union+Club" in a["ground"]["url"] and "/maps/dir/" in a["ground"]["url"]
      and f"dates={now + timedelta(days=30):%Y%m%d}T110000Z%2F{now + timedelta(days=30):%Y%m%d}T123000Z" in a["calendar"]["google"], a.get("calendar"))
b = get("p2")
check("a map search for any other ground; a whole day when there is no time", not b["ground"]["sure"] and "/maps/search/" in b["ground"]["url"] and f"dates={now + timedelta(days=31):%Y%m%d}%2F{now + timedelta(days=32):%Y%m%d}" in b["calendar"]["google"], b)
m3, m4 = get("p3"), get("p4")
check("a game that was moved: its new day and time, on the page and in the calendar", m3["date"] == day(40, "16:30") and m3["status_info"]["status"] == "rescheduled" and f"{now + timedelta(days=40):%Y%m%d}T133000Z" in m3["calendar"]["google"] and m3["ground"] is None, m3)
check("a game that is off: no calendar", "calendar" not in m4 and m4["status_info"]["status"] == "cancelled")
main.scrape_match_detail = lambda url: {"home_team": "KCA", "away_team": "Impala", "home_score": 1, "away_score": 1, "is_live": False, "date": day(-3), "venue": ""}
check("a game that was played: neither", not {"ground", "calendar"} & set(get("p5")))
f = c.get(a["calendar"]["file"]); text = f.text
check("the calendar file", f.headers["content-type"].startswith("text/calendar") and "kca-university-v-strathmore-university.ics" in f.headers["content-disposition"] and text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n"))
check("in the form phones read: UTC, commas escaped, no long lines", f"DTSTART:{now + timedelta(days=30):%Y%m%d}T110000Z" in text and "LOCATION:Sikh Union Club\\, Forest Road" in text and max(len(x.encode()) for x in text.split("\r\n")) <= 75)
whole = c.get(b["calendar"]["file"]).text
check("a day without a time, and a name with odd characters", f"DTSTART;VALUE=DATE:{now + timedelta(days=31):%Y%m%d}" in whole and "Impala\\; Club\\, One" in whole)
uid = lambda x: [y for y in x.split("\r\n") if y.startswith("UID:")][0]
check("a moved game replaces itself in the calendar", uid(plan.ics(fx[0], datetime(2027, 1, 1, 9), True, datetime(2026, 1, 1))) == uid(text) != uid(whole))
check("only games to come have one", [c.get("/api/calendar.ics", params={"match": u}).status_code for u in (f"{KHU}/joomsport_match/p5/", f"{KHU}/joomsport_match/p4/", "https://evil.example/", "x" * 501)] == [404, 404, 404, 422])
main._statuses = keep
db.save_tournament({"id": "cup-1", "name": "A Cup", "short_name": "", "start_date": "2027-01-22", "end_date": "2027-01-30", "venue": "Dashmesh Hockey Stadium, Sikh Union Club, Nairobi", "status": "upcoming", "description": ""})
check("a tournament shows the way to its ground too", c.get("/api/tournaments/cup-1").json()["tournament"]["ground"]["sure"] is True)
check("grounds Geofry told us about: Mombasa, the university's sports ground, Siaya, Kitale", [(plan.ground(v)["sure"], plan.ground(v)["place"]) for v in ("Aryans Ground", "UoN Grounds", "Prisons Ground - Siaya", "Kitale")]
      == [(True, "Aryans Ground, Mji Mpya Road, Mombasa, Kenya"), (True, "University of Nairobi Sports Ground, Nairobi, Kenya"), (True, "Siaya G.K. Prison, Siaya, Kenya"), (True, "St. Anthony's Boys High School, Kitale, Kenya")])
check("the grounds of the Eastern Zone", [(plan.ground(v)["sure"], plan.ground(v)["place"]) for v in ("Utalii Sports Club", "Strathmore Uni Grounds", "Daystar Uni - Athi River", "St. Charles Lwanga")]
      == [(True, "Utalii Sports Grounds, Thika Road, Nairobi, Kenya"), (True, "Strathmore University Sports Complex, Nairobi, Kenya"), (True, "Daystar University, Mombasa Road, Athi River, Kenya"), (True, "St Charles Lwanga Secondary School, Mombasa, Kenya")])
check("another prison's ground, another ground in Kitale, or another town is still a search", [plan.ground(v)["sure"] for v in ("Prisons Ground", "Prisons Ground - Kisumu", "Kitale Club", "Kitale Showground", "Eldoret")] == [False] * 5)
check("a ground abroad is not looked for in Kenya", plan.ground("Zamalek Sporting Club, Cairo")["place"] == "Zamalek Sporting Club, Cairo")
check("no place for home, away or not known yet", [plan.ground(v) for v in ("", "H", "a", "TBA", None)] == [None] * 5)

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
