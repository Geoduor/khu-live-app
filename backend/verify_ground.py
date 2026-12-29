"""Checks of the live scores from the ground (ground.py): the rules of a game, the link, what everybody sees, the alerts and the result."""
import json, os, sys, tempfile, logging
from datetime import datetime, timedelta
logging.disable(logging.CRITICAL)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
db.init_db()
import push
push.DB_PATH = db.DB_PATH
import ground as g
import main
from fastapi.testclient import TestClient

main.scheduler.pause()
push.init_push_table()
c, ADMIN = TestClient(main.app), {"x-admin-token": "tok-123"}
fails = []


def check(name, ok, detail=""):
    print(("  [PASS] " if ok else "  [FAIL] ") + name + ("" if ok else f"  ->  {str(detail)[:500]}"))
    if not ok:
        fails.append(name)


T0 = datetime(2027, 1, 16, 10, 0, tzinfo=g.EAT)
at = lambda m, s=0: T0 + timedelta(minutes=m, seconds=s)
n = 0


def do(rec, what, when, **more):
    global n
    n += 1
    return g.step(rec, {"id": f"step{n:04d}", "do": what, **more}, when)


GAME = {"league": "Premier League Men", "league_short": "PLM", "home_team": "Butali Warriors", "away_team": "Kenya Police", "date": "16-01-2027 10:00", "venue": "City Park",
        "home_team_url": "https://www.kenyahockeyunion.org/joomsport_team/butali/", "away_team_url": "https://www.kenyahockeyunion.org/joomsport_team/police/",
        "match_url": "https://www.kenyahockeyunion.org/joomsport_match/butali-police/"}

print("1. The rules of a game")
r = g.new("k", GAME, T0)
try:
    do(r, "goal", at(0), team="home"); early = False
except ValueError:
    early = True
check("no goal before the game has started", early)
r = do(r, "phase", at(0), to="Q1")
undone = do(r, "phase", at(0, 20), to="", back=True)
check("started by mistake: it has not started", (undone["phase"], undone["since"], undone["starts"]) == ("", "", {}) and not g.is_on(undone, at(1)))
check("the minute counts from the start: the first one is 1, and a quarter ends on its last", [g.minute(r, at(*x)) for x in ((0,), (0, 59), (1,), (14, 30), (17,))] == [1, 1, 2, 15, 15])
r = do(r, "goal", at(7, 30), team="home"); goal = r["events"][0]["id"]
r = do(r, "goal", at(9), team="away", ago=75)
check("a goal has its minute; one sent late has the minute it was tapped", [e["minute"] for e in r["events"]] == [8, 8] and g.score(r) == (1, 1))
r = do(r, "phase", at(15), to="E1")
check("no minute in the break", g.minute(r, at(16)) is None)
back = do(r, "phase", at(16), to="Q1", back=True)
check("a quarter ended by mistake goes on where it was", g.minute(back, at(16, 10)) == 15 and back["since"] == at(0).isoformat())
r = do(r, "phase", at(18), to="Q2")
check("the second quarter begins with minute 16", g.minute(r, at(18, 20)) == 16)
r = do(r, "clock", at(20), by=1)
check("the clock can be put a minute on, and back, but never before its start", g.minute(r, at(20)) == 19 and g.minute(do(r, "clock", at(20), by=-1), at(20)) == 18
      and g.minute(do(do(do(do(r, "clock", at(20), by=-1), "clock", at(20), by=-1), "clock", at(20), by=-1), "clock", at(20), by=-1), at(20)) == 16)
r = do(r, "card", at(22), team="away", card="green")
r = do(r, "edit", at(23), event=goal, name="  Moses <b>  Ademba\n", how="PC", minute=9)
e = r["events"][0]
check("a goal gets its scorer, how it came and another minute", (e["name"], e["how"], e["minute"]) == ("Moses b Ademba", "PC", 9), e)
check("a card has no kind of goal", do(r, "edit", at(23), event=r["events"][2]["id"], how="PC")["events"][2]["how"] == "")
check("a step that comes twice counts once", g.step(r, {"id": r["done"][-1], "do": "goal", "team": "home"}, at(24)) is r)
less = do(r, "remove", at(24), event=goal)
check("a goal can be taken out; what was still to be said about it does no harm", g.score(less) == (0, 1) and g.score(do(less, "edit", at(24), event=goal, name="X")) == (0, 1))
bad = [{"do": "phase", "to": ""}, {"do": "goal", "team": "both"}, {"do": "card", "team": "home", "card": "blue"}, {"do": "phase", "to": "Q9"}, {"do": "win"}, {"do": "goal", "team": "home", "ago": -5}, {"do": "goal", "team": "home", "ago": "x"},
       {"do": "goal", "team": "home", "ago": 10 ** 9}, {"do": "goal", "team": "home", "id": "<b>"}, {"do": "goal", "team": "home", "id": 7}]
refused = 0
for i, s in enumerate(bad):
    try:
        g.step(r, {"id": f"bad{i:05d}", **s}, at(25))
    except ValueError:
        refused += 1
check("steps that make no sense are refused", refused == len(bad), refused)
many = r
for i in range(120):
    many = g.step(many, {"id": f"many{i:04d}", "do": "goal", "team": "home"}, at(25))
check("a phone gone wild cannot fill the database", len(many["events"]) == g.MOST_EVENTS and len(json.dumps(many)) < 20000)

# The page works without a connection, so the phone has the same rules (frontend: utils/ground.js). One game, read by both.
rec, wrong = g.new("k", {"playoff": "QF1"}, at(0)), []
for x in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ground_game.json"), encoding="utf-8")):
    now_ = at(0, x["at"]); rec = g.step(rec, x["step"], now_)
    is_ = {"phase": rec["phase"], "since": int((datetime.fromisoformat(rec["since"]) - at(0)).total_seconds()) if rec["since"] else None, "score": list(g.score(rec)), "so": list(g.score(rec, "so")), "minute": g.minute(rec, now_),
           "events": [{k: e[k] for k in ("what", "team", "name", "minute", "how")} for e in rec["events"]]}
    wrong += [(x["step"]["id"], k) for k in is_ if is_[k] != x[k]]
check("the example game, step by step as the phone has it too", not wrong, wrong)

print("2. What the app shows")
key = lambda m: main._match_key(m)
rec = {**r, "key": key(GAME), "game": {f: GAME.get(f) or "" for f in g.GAME}}
other = {**GAME, "home_team": "Wazalendo", "match_url": "u2"}
data = {"fixtures": [{**GAME, "state": "NS"}, {**other, "state": "NS"}], "results": [], "live": []}
changed = g.lay_over(data, [rec], key, at(26))
live = data["live"][0]
check("the game is live with its score, quarter, scorers and cards, and no fixture any more", changed and [m["home_team"] for m in data["fixtures"]] == ["Wazalendo"] and (live["state"], live["home_score"], live["away_score"]) == ("LIVE", 1, 1)
      and live["clock"] == {"phase": "Q2", "since": int(datetime.fromisoformat(r["since"]).timestamp())} and live["scorers"][0] == {"team": "home", "player_name": "Moses b Ademba", "minute": 9, "how": "PC"}
      and live["scorers"][1]["player_name"] == "" and live["cards"][0]["card_type"] == "green", live)
check("nothing new, nothing changed", not g.lay_over(data, [rec], key, at(26)))
quiet = dict(data)
check("nobody at the ground for forty minutes: it is a fixture again, without a score", g.lay_over(quiet, [rec], key, at(23 + 41)) and not quiet["live"] and quiet["fixtures"][-1]["home_score"] is None and quiet["fixtures"][-1]["match_url"] == GAME["match_url"])
fin = {"fixtures": [], "live": list(data["live"]), "results": [{**GAME, "state": "FT", "home_score": 2, "away_score": 1}]}
g.lay_over(fin, [rec], key, at(26))
check("a final score from KHU or the admin always wins", not fin["live"] and len(fin["results"]) == 1)
moved = {"fixtures": [{**GAME, "date": "16-01-2027 16:00", "home_team": "Butali"}], "results": [], "live": []}
g.lay_over(moved, [rec], key, at(26))
check("known by its page at KHU when the name or the time changes", not moved["fixtures"] and len(moved["live"]) == 1)
vid = {"fixtures": [{**other}], "results": [], "live": []}
g.lay_over(vid, [{**g.new(key(other), other, T0), "video": "https://www.youtube.com/watch?v=abcdefghijk"}], key, at(0))
check("the address of a live stream goes with the game", vid["fixtures"][0]["video"].endswith("abcdefghijk"))
g.lay_over(vid, [g.new(key(other), other, T0)], key, at(0))
check("and goes away with it", "video" not in vid["fixtures"][0])
ok_ = {"https://youtu.be/abcdefghijk?t=3": "https://www.youtube.com/watch?v=abcdefghijk", "youtube.com/live/abcdefghijk?feature=share": "https://www.youtube.com/watch?v=abcdefghijk",
       "https://www.youtube.com/watch?app=desktop&v=abcdefghijk": "https://www.youtube.com/watch?v=abcdefghijk", "https://www.facebook.com/KHU/videos/123/": "https://www.facebook.com/KHU/videos/123/", "fb.watch/abc_1/": "https://fb.watch/abc_1/", "": ""}
no = ["https://evil.example/watch?v=abcdefghijk", "javascript:alert(1)", "https://youtube.com.evil.example/live/abcdefghijk", "https://www.facebook.com/x\" onclick=1", "https://facebook.com.evil.example/v", "https://evil.example/https://youtu.be/abcdefghijk"]
check("only YouTube and Facebook", {k: g.video_of(k) for k in ok_} == ok_ and all(g.video_of(x) is None for x in no), [x for x in no if g.video_of(x) is not None])

print("3. The link")
now = g.clock()
soon = now + timedelta(minutes=5)
fx = {**GAME, "date": soon.strftime("%d-%m-%Y %H:%M"), "state": "NS", "home_score": None, "away_score": None, "home_logo_url": "h.png", "away_logo_url": "a.png"}
far = {**other, "date": (now + timedelta(days=40)).strftime("%d-%m-%Y 10:00"), "state": "NS"}
main.cache["standings"] = {"premier_league_men": {"league": "Premier League Men", "short": "PLM", "standings": [
    {"position": str(i + 1), "team": t, "team_url": u, "played": "0", "won": "0", "drawn": "0", "lost": "0", "goals_for": "0", "goals_against": "0", "goal_diff": "0", "points": "0", "team_logo_url": ""}
    for i, (t, u) in enumerate([("Butali Warriors", GAME["home_team_url"]), ("Kenya Police", GAME["away_team_url"])])]}}
main._pristine_standings["premier_league_men"] = json.loads(json.dumps(main.cache["standings"]["premier_league_men"]["standings"]))
main.LEAGUES["premier_league_men"].update(year=str(now.year), since=f"{now.year}-01-01")
main.cache["fixtures_results"] = {"fixtures": [fx, far], "results": [], "live": [], "_cache_scraped_at": datetime.now().isoformat()}
K = key(fx)
check("nobody without a login makes one", c.post("/api/admin/ground/link", json={"key": K}).status_code == 401 and c.get("/api/admin/ground").status_code == 401 and c.post("/api/admin/ground/stop", json={"key": K}).status_code == 401
      and c.post("/api/admin/ground/video", json={"key": K, "url": ""}).status_code == 401)
rows = c.get("/api/admin/ground", headers=ADMIN).json()["games"]
check("the games of the next days can be chosen", [(x["home_team"], x["link"], x["phase"]) for x in rows] == [("Butali Warriors", False, "")], rows)
check("no other game", c.post("/api/admin/ground/link", json={"key": key(far)}, headers=ADMIN).status_code == 404)
first = c.post("/api/admin/ground/link", json={"key": K}, headers=ADMIN).json()["token"]
token = c.post("/api/admin/ground/link", json={"key": K}, headers=ADMIN).json()["token"]
H = {"x-score-key": token}
conn = db.get_connection(); stored = json.dumps([dict(x) for x in conn.execute("SELECT * FROM ground_games").fetchall()]); conn.close()
check("long, and kept only as a fingerprint", len(token) >= 24 and token not in stored and token not in c.get("/api/admin/ground", headers=ADMIN).text)
check("a new link ends the old one", c.get("/api/ground", headers={"x-score-key": first}).status_code == 401 and c.get("/api/ground", headers=H).status_code == 200)
check("wrong, empty or odd keys open nothing", all(c.get("/api/ground", headers={"x-score-key": x}).status_code == 401 for x in ("", "x", "a" * 24, "../../etc/passwd-0000000", "a" * 5000)) and c.get("/api/ground").status_code == 401)
r = c.get("/api/ground", headers=H)
check("its page has the game and players to choose from, and is never kept by a cache", r.json()["game"]["home_team"] == "Butali Warriors" and set(r.json()["players"]) == {"home", "away"} and r.headers["cache-control"] == "no-store")

print("4. A game")
sent = []
push.send_notification_to_favoriters = lambda **k: sent.append((k["title"], k["body"]))
main.matchday_push.enabled = lambda: True
G = lambda *steps, **h: c.post("/api/ground", json={"steps": list(steps)}, headers={**H, **h})


def s(what, **more):
    global n
    n += 1
    return {"id": f"step{n:04d}", "do": what, **more}


def told():
    """The alerts that go out once everything has stood long enough."""
    hold, main.GROUND_HOLD = main.GROUND_HOLD, -1
    main._ground_tell()
    main.GROUND_HOLD = hold
    out = list(sent); sent.clear()
    return out


page = G(s("phase", to="Q1")).json()
check("started: live for everybody", page["phase"] == "Q1" and [m["home_score"] for m in c.get("/api/live").json()["live"]] == [0] and not c.get("/api/fixtures").json()["fixtures"][0].get("source"))
check("the alert waits a little, then goes out once", not main._ground_tell() and not sent and told() == [("Live now: Butali Warriors v Kenya Police", "Premier League Men · kicking off now")] and told() == [])
slip = s("goal", team="away"); G(slip); G(s("remove", event=slip["id"]))
check("a goal taken out in time is never told", told() == [])
one = s("goal", team="home", ago=5); G(one); page = G(one, s("edit", event=one["id"], name="Moses Ademba", how="FG")).json()
got = told()
check("a goal with its scorer reaches the followers", len(page["events"]) == 1 and got == [("Goal: Butali Warriors 1–0 Kenya Police", "Premier League Men · Moses Ademba, Q1 1'")], got)
m = c.get("/api/match", params={"url": GAME["match_url"]}).json()
check("the match page is live, with the goal, without asking KHU", m["is_live"] and (m["home_score"], m["away_score"]) == (1, 0) and m["scorers"][0]["player_name"] == "Moses Ademba" and m["clock"]["phase"] == "Q1", m)
check("the archive waits for the end", main.archive_current_matches() is None and not [x for x in db.load_match_archive() if x.get("state") == "LIVE"])
ok_one = G({"id": "strange1", "do": "nonsense"}, s("card", team="away", card="yellow")).json()
check("one bad step does not stop the others", len(ok_one["events"]) == 2)
fr = main.cache["fixtures_results"]
keep = main._read_league, main._held_games, main.polite_delay
main._read_league = lambda key_, held, ask_clubs: {"matches": [{**fx}] if key_ == "premier_league_men" else [], "complete": True, "why": ""}
main._held_games = lambda key_: [{**fx}] if key_ == "premier_league_men" else []
main.polite_delay = lambda *a, **k: None
main.refresh_fixtures_results()
fr = main.cache["fixtures_results"]
check("KHU's list, read again with no score yet, changes nothing", [(m["home_score"], m["source"]) for m in fr["live"]] == [(1, "ground")] and not [m for m in fr["fixtures"] if m.get("match_url") == GAME["match_url"]], fr["live"])
check("and sends nothing twice", told() == [] and not sent)
G(s("goal", team="away"), s("phase", to="FT"))
res = [m for m in c.get("/api/results").json()["results"] if m["home_team"] == "Butali Warriors"]
check("full time: a result with its named scorer, live no more", [(m["home_score"], m["away_score"], [x["player_name"] for x in m["scorers"]]) for m in res] == [(1, 1, ["Moses Ademba"])] and c.get("/api/live").json()["total"] == 0, res)
check("nobody learns from it who entered it", "ground" not in json.dumps(res).lower() and "entered_by" not in json.dumps(res))
row = main.cache["standings"]["premier_league_men"]["standings"][0]
check("it counts in the table", str(row["points"]) == "1" and str(row["played"]) == "1", row)
got = told()
check("full time is told", got == [("Full time: Butali Warriors 1–1 Kenya Police", "Premier League Men")], got)
G(s("phase", to="Q4", back=True), s("goal", team="home"))
check("ended by mistake: it is live again and the result has gone", c.get("/api/live").json()["live"][0]["home_score"] == 2 and not [m for m in c.get("/api/results").json()["results"] if m["home_team"] == "Butali Warriors"]
      and str(main.cache["standings"]["premier_league_men"]["standings"][0]["played"]) == "0")
told()
G(s("phase", to="FT"))
check("the final score is told once more only because it is a new one", [t for t, _ in told()] in ([], ["Full time: Butali Warriors 2–1 Kenya Police"]))
one_more = c.get("/api/ground", headers=H).json()["events"][0]["id"]
G(s("edit", event=one_more, name="Edson Ndombi"))
check("a name put right after the end reaches the result", [m["scorers"][0]["player_name"] for m in c.get("/api/results").json()["results"] if m["home_team"] == "Butali Warriors"] == ["Edson Ndombi"])

print("5. Other people's results")
khu = {**fx, "state": "FT", "home_score": 3, "away_score": 1}
main._read_league = lambda key_, held, ask_clubs: {"matches": [khu] if key_ == "premier_league_men" else [], "complete": True, "why": ""}
main._held_games = lambda key_: [khu] if key_ == "premier_league_men" else []
main.refresh_fixtures_results()
res = [m for m in c.get("/api/results").json()["results"] if m["home_team"] == "Butali Warriors"]
check("KHU's own score takes over, and the page at the ground says so", [(m["home_score"], m["away_score"]) for m in res] == [(3, 1)] and c.get("/api/ground", headers=H).json()["khu"] == [3, 1], res)
main._read_league, main._held_games, main.polite_delay = keep
c.post("/api/admin/ground/stop", json={"key": K}, headers=ADMIN)
check("a link taken back opens nothing any more", c.get("/api/ground", headers=H).status_code == 401 and G(s("goal", team="home")).status_code == 401)
main.cache["fixtures_results"] = {"fixtures": [fx], "results": [], "live": []}
for x in db.load_manual_results(over=True):
    db.delete_manual_result(x["match_key"])
c.post("/api/admin/ground/video", json={"key": K, "url": "https://youtu.be/abcdefghijk"}, headers=ADMIN)
check("Watch live: on the fixture, and refused for other sites", c.get("/api/fixtures").json()["fixtures"][0].get("video", "").endswith("abcdefghijk")
      and main._enrich_match_detail({f: GAME[f] for f in ("home_team", "away_team", "date")}, GAME["match_url"])["video"].endswith("abcdefghijk")
      and c.post("/api/admin/ground/video", json={"key": K, "url": "https://evil.example/x"}, headers=ADMIN).status_code == 400)
g._kept = {**g.games(db), K: g.new(K, fx, now)}
token = c.post("/api/admin/ground/link", json={"key": K}, headers=ADMIN).json()["token"]; H = {"x-score-key": token}
G(s("phase", to="Q4"), s("goal", team="home"))
admin = {"league_short": "PLM", "home_team": "Butali Warriors", "away_team": "Kenya Police", "home_score": 4, "away_score": 4, "date": soon.strftime("%Y-%m-%d %H:%M")}
c.post("/api/admin/results/add", json=admin, headers=ADMIN)
page = G(s("phase", to="FT")).json()
check("a result the admin entered is not overwritten", [(x["home_score"], x["away_score"]) for x in db.load_manual_results()] == [(4, 4)] and page["admin"] == [4, 4], page)
g._kept = None
check("everything is there after a restart", g.games(db)[K]["phase"] == "FT" and c.get("/api/ground", headers=H).status_code == 200)
old = {**g.games(db)[K], "until": g._iso(now - timedelta(seconds=1))}
g.save(db, old)
check("a link ends by itself", c.get("/api/ground", headers=H).status_code == 401)
check("old games are forgotten after two months", g.tidy(db, now + timedelta(days=59)) == 0 and g.tidy(db, now + timedelta(days=61)) == 1 and not g.games(db))
codes = {c.get("/api/ground", headers={"x-score-key": f"guess{i:020d}"}).status_code for i in range(40)}
check("guessing is slowed down", 429 in codes)

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
