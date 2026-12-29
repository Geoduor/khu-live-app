"""The National League play-offs: which clubs are sure, what the admin can put in, results by hand and from the ground, the shoot-out,
who goes through, and where all of it shows."""
import logging, os, re, sys, tempfile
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
import club_records as cr
import ground as g
import main
import matchday_push as mp
import playoffs as po
from fastapi.testclient import TestClient

main.scheduler.pause()
push.init_push_table()
main._rate_limit = lambda *a, **k: None
c, ADMIN = TestClient(main.app), {"x-admin-token": "tok-123"}
fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ->  {str(why)[:400]}" if why and not ok else ""))
    if not ok: fails.append(label)

row = lambda i, t, p, pts: {"position": str(i), "team": t, "team_url": f"https://www.kenyahockeyunion.org/joomsport_team/{t.lower().replace(' ', '-')}/", "team_logo_url": f"https://www.kenyahockeyunion.org/{t[:3]}.png",
                            "played": str(p), "won": "1", "drawn": "0", "lost": "0", "goals_for": "1", "goals_against": "0", "goal_diff": "1", "points": str(pts), "form": []}
def zone(key, *clubs):  # four clubs play six games each
    main.cache["standings"][f"national_league_men_{key}"] = {"short": f"NLM-{key.upper()}", "league": main.LEAGUES[f"national_league_men_{key}"]["name"], "gender": "men", "standings": [row(i, *x) for i, x in enumerate(clubs, 1)]}
def tables(east=(("Ulinzi", 6, 16), ("Black Tigers", 5, 10), ("Gorillas", 5, 9), ("Snippers", 6, 1))):
    main.cache["standings"] = {}
    zone("ez", *east)
    zone("cz", ("Pirates", 6, 15), ("Chuka", 6, 12), ("JKUAT", 6, 5), ("Rovers", 6, 1))
    zone("wz", ("Kitale", 6, 18), ("Flickers", 6, 9), ("Lakers", 6, 6), ("Kaimosi", 6, 0))
    zone("sz", ("Bay Club", 6, 18), ("Falcons", 6, 12), ("Kisii Uni", 6, 6), ("Oyugis", 6, 0))
def fresh():
    main.cache["fixtures_results"] = {"fixtures": [], "live": [], "results": []}
tables(); fresh()
NOW = datetime(2027, 1, 26, 12, 0)
main.datetime = type("Clock", (main.datetime,), {"now": classmethod(lambda cls, tz=None: cls(NOW.year, NOW.month, NOW.day, NOW.hour, NOW.minute, tzinfo=tz))})
mp.kenya_now = lambda: NOW
g.clock = lambda: NOW.replace(tzinfo=g.EAT)
bracket = lambda: c.get("/api/playoffs/nlm").json()
def games():
    b = bracket(); return {x["id"]: x for x in [*b["quarter_finals"], *b["semi_finals"], b["third_place"], b["final"]]}
pair = lambda x: (x["home"]["name"], x["away"]["name"])
save = lambda **k: c.post("/api/admin/playoffs", json=k, headers=ADMIN)
fixtures = lambda: [m for m in c.get("/api/fixtures").json()["fixtures"] if m.get("playoff")]
results = lambda: [m for m in c.get("/api/results").json()["results"] if m.get("playoff")]

print("1. Which clubs are sure")
rows = lambda *x: [{"played": p, "points": n} for p, n in x]
check("a place nobody can take, and one that can still change", [cr.certain(rows((6, 16), (5, 10), (5, 9), (6, 1)), n) for n in (1, 2, 3, 4)] == [True, False, False, True])
check("level on points at the end of all games: the table's order counts", [cr.certain(rows((6, 9), (6, 9), (6, 9), (6, 0)), n) for n in (1, 2, 3)] == [True] * 3)
check("a club below that can still come level is reason enough to wait", not cr.certain(rows((5, 10), (5, 7), (6, 3), (6, 0)), 1))
check("no table, no place", [cr.certain([], 1), cr.certain(rows((0, 0), (0, 0), (0, 0), (0, 0)), 1), cr.certain(rows((6, 1), (6, 1), (6, 1), (6, 1)), 5)] == [False] * 3)
x = games()
check("the bracket names who stands there now, and says who is sure", pair(x["QF1"]) == ("Ulinzi", "Chuka") and pair(x["QF2"]) == ("Black Tigers", "Pirates") and not x["QF2"]["home"]["sure"] and x["QF2"]["away"]["sure"], x["QF2"])
check("later rounds name how a place is won", pair(x["SF1"]) == ("Winner QF1", "Winner QF2") and pair(x["3RD"]) == ("Loser SF1", "Loser SF2") and x["SF1"]["match_url"] == "")
f = {m["playoff"]: m for m in fixtures()}
check("the fixtures name a sure club, and the place of the others", (f["QF1"]["home_team"], f["QF1"]["away_team"], f["QF2"]["home_team"], f["QF2"]["away_team"]) == ("Ulinzi", "Chuka", "2nd, Eastern Zone", "Pirates"), f["QF2"])
check("a game of two sure clubs has its page, one of places has none", f["QF1"]["match_url"] == "game:nlm-po-2027-01-29-ulinzi-v-chuka" and f["QF2"]["match_url"] == "" and x["QF1"]["match_url"] == f["QF1"]["match_url"])
m = c.get("/api/match", params={"url": f["QF1"]["match_url"]})
check("the page: round, day, ground, crests, calendar", m.status_code == 200 and (m.json()["matchday"], m.json()["venue"], m.json()["state"]) == ("Quarter-final", "Impala Club", "NS") and m.json()["home_logo_url"] and "calendar" in m.json(), m.text[:300])
check("the calendar file of such a game", "SUMMARY:Ulinzi v Chuka" in c.get(m.json()["calendar"]["file"]).text)
v = lambda a: c.post("/api/votes", json={"game": f["QF1"]["match_url"], "answer": a, "voter": "a" * 32}).status_code
check("nobody can vote for a draw", (v("draw"), v("home")) == (422, 200))
check("it stands on the club's page, under its round", [(u["opponent"], u.get("round")) for u in main.build_team_profile_from_cache("Ulinzi", "", "NLM-EZ")["upcoming_fixtures"]] == [("Chuka", "Quarter-final")])

events = lambda path: re.findall(r'"@type": ?"SportsEvent", ?"name": ?"([^"]*)"', c.get(path).text)
check("Google gets a game as an event only when both clubs are sure", "Ulinzi vs Chuka" in events("/api/seo/fixtures") and not [e for e in events("/api/seo/fixtures") if "Zone" in e or "Winner" in e], events("/api/seo/fixtures"))
check("and it stands on the club's page for Google", events("/api/seo/teams/ulinzi") == ["Ulinzi vs Chuka"] and "Ulinzi against Chuka in the National League Men \u2014 Play-offs" in c.get("/api/seo/teams/ulinzi").text and events("/api/seo/teams/black-tigers") == [], c.get("/api/seo/teams/ulinzi").text[:200])

print("2. What the admin can put in")
check("only the admin", c.get("/api/admin/playoffs").status_code == 401 and c.post("/api/admin/playoffs", json={"game": "QF1"}).status_code == 401)
a = c.get("/api/admin/playoffs", headers=ADMIN).json()
check("all clubs of the four zones to choose from", len(a["clubs"]) == 16 and a["season"] == "2026" and [q["id"] for q in a["games"]] == ["QF1", "QF2", "QF3", "QF4", "SF1", "SF2", "3RD", "FINAL"])
bad = [{"game": "QF9"}, {"game": "QF1", "home": "Arsenal"}, {"game": "QF1", "home": "Chuka", "away": "Chuka"}, {"game": "QF1", "date": "29.1."}, {"game": "QF1", "home_score": 1}, {"game": "QF1", "home_score": 1, "away_score": 1},
       {"game": "QF1", "home_score": 1, "away_score": 1, "home_so": 2, "away_so": 2}, {"game": "QF1", "home_score": 2, "away_score": 1, "home_so": 3, "away_so": 2}, {"game": "SF1", "home_score": 2, "away_score": 1}]
check("nonsense is refused, and leaves nothing behind", [save(**b).status_code for b in bad] == [422] + [400] * 8 and not results(), [save(**b).status_code for b in bad])
r = save(game="QF2", home="Gorillas", date="2027-01-29 11:00", venue="City Park")
x = games()["QF2"]
check("a club, a day and a ground", r.status_code == 200 and pair(x) == ("Gorillas", "Pirates") and x["home"]["sure"] and (x["date"], x["venue"]) == ("2027-01-29 11:00", "City Park") and x["home"]["logo_url"], x)
po._kept.clear()
check("they are there after a restart", pair(games()["QF2"]) == ("Gorillas", "Pirates"))
save(game="QF2")
check("empty again: as KHU's list and the tables have it", (pair(games()["QF2"]), games()["QF2"]["date"], po.changes(db, "2026")) == (("Black Tigers", "Pirates"), "2027-01-29 15:00", {}))

save(game="QF2", home="Gorillas", home_score=2, away_score=0)
r = save(game="QF2", home_score=2, away_score=0, venue="City Park")
check("a score without a sure club is refused before anything is touched", r.status_code == 400 and "home club" in r.json()["detail"] and pair(games()["QF2"]) == ("Gorillas", "Pirates") and games()["QF2"]["home_score"] == 2 and games()["QF2"]["venue"] == "UoN Grounds", r.text)
save(game="QF2")

print("3. Results by hand")
NOW = datetime(2027, 1, 29, 18, 0)
r = save(game="QF1", home_score=2, away_score=1)
x = games()
check("the winner goes on by itself", r.status_code == 200 and x["QF1"]["status"] == "FT" and x["QF1"]["winner"] == "home" and x["SF1"]["home"]["name"] == "Ulinzi" and x["SF1"]["home"]["sure"] and x["SF1"]["away"]["name"] == "Winner QF2", x["SF1"])
save(game="QF2", home="Black Tigers", home_score=1, away_score=1, home_so=2, away_so=3)
x = games(); m = next(q for q in results() if q["playoff"] == "QF2")
check("a level game goes to the winner of the shoot-out, which stands under the result", pair(x["SF1"]) == ("Ulinzi", "Pirates") and x["QF2"]["winner"] == "away" and m["score_note"] == "Pirates won 3-2 on shoot-outs" and m["matchday"] == "Quarter-final" and m["league"] == po.LEAGUE["name"], m)
check("the semi-final has its two clubs and its page now", next(q for q in fixtures() if q["playoff"] == "SF1")["match_url"] == "game:nlm-po-2027-01-30-ulinzi-v-pirates")
check("no name of who entered it goes out", "entered_by" not in str(results()) and "entered_by" not in str(bracket()))
check("the zones' tables do not change", main.cache["standings"]["national_league_men_ez"]["standings"][0]["points"] == "16" and main.cache["standings"]["national_league_men_ez"]["standings"][0]["played"] == "6")
t = main.build_team_profile_from_cache("Black Tigers", "", "NLM-EZ")
check("on the club's page with its round, lost, and not counted in the season's record", [(q["result"], q["outcome"], q["round"]) for q in t["recent_results"]] == [("1 - 1", "L", "Quarter-final. Pirates won 3-2 on shoot-outs")] and t["season_summary"]["matches_listed"] == 0, t["recent_results"])
check("the pages for Google say how it was decided", "<em>Pirates won 3-2 on shoot-outs</em>" in c.get("/api/seo/results").text and "Black Tigers 1\u20131 Pirates (Pirates won 3-2 on shoot-outs)" in c.get("/api/seo/teams/pirates").text)
save(game="QF1", home_score=0, away_score=1)
check("a score put right: the other club goes on, and there is one result", games()["SF1"]["home"]["name"] == "Chuka" and len(results()) == 2)
save(game="QF1")
check("taken out again", games()["QF1"]["status"] == "TBA" and games()["SF1"]["home"]["name"] == "Winner QF1" and len(results()) == 1)
save(game="QF1", home_score=2, away_score=1)

print("4. From the ground")
NOW = datetime(2027, 1, 30, 12, 55)
key = next(q for q in c.get("/api/admin/ground", headers=ADMIN).json()["games"] if q["league_short"] == "NLM-PO" and q["home_team"] == "Ulinzi")["key"]
token = c.post("/api/admin/ground/link", json={"key": key}, headers=ADMIN).json()["token"]
n = [0]
def step(do, **k):
    n[0] += 1
    return c.post("/api/ground", json={"steps": [{"id": f"playoff{n[0]:04d}", "do": do, **k}]}, headers={"x-score-key": token}).json()
sent = []
push.send_notification_to_favoriters = lambda **k: sent.append((k["title"], k["body"], k["url"]))
s = step("phase", to="Q1")
check("the page at the ground knows it is a play-off game", s["game"]["playoff"] == "SF1" and s["game"]["matchday"] == "Semi-final")
step("goal", team="home"); step("goal", team="away")
x = games()["SF1"]
check("live in the bracket, and no longer among the fixtures", (x["status"], x["home_score"], x["away_score"], x["clock"]["phase"]) == ("LIVE", 1, 1, "Q1") and "SF1" not in {q["playoff"] for q in fixtures()}, x)
check("nobody has won yet, so nobody goes on", games()["FINAL"]["home"]["name"] == "Winner SF1")
check("the admin cannot overwrite a game that is on", save(game="SF1", home_score=5, away_score=0).status_code == 409)
live = lambda: c.get("/api/live").json()["live"][0]
check("a goal of the shoot-out only in the shoot-out", step("so", team="home")["events"] == step("phase", to="Q4")["events"] and "home_so" not in live())
step("phase", to="SO")
check("the shoot-out starts at 0-0", (live()["home_so"], live()["away_so"], live()["clock"]["phase"]) == (0, 0, "SO"))
for side in ("home", "away", "home", "home"): s = step("so", team=side)
step("remove", event=s["events"][-1]["id"])
check("its goals are counted apart, and a slip can be taken out", (live()["home_score"], live()["away_score"], live()["home_so"], live()["away_so"]) == (1, 1, 2, 1) and len(live()["scorers"]) == 2, live())
NOW = NOW + timedelta(minutes=2)
main._ground_told.clear(); main._ground_tell(); sent.clear()
step("phase", to="FT")
x, m = games(), next(q for q in results() if q["playoff"] == "SF1")
check("full time: the result with its shoot-out, and the finalist", (m["home_score"], m["away_score"], m["score_note"]) == (1, 1, "Ulinzi won 2-1 on shoot-outs") and x["FINAL"]["home"]["name"] == "Ulinzi" and x["3RD"]["home"]["name"] == "Pirates", m)
NOW = NOW + timedelta(seconds=30); main._ground_tell()
check("the alert says who won", ("Full time: Ulinzi 1\u20131 Pirates", "Ulinzi won 2-1 on shoot-outs. National League Men \u2014 Play-offs") in [q[:2] for q in sent], (sent, main._ground_told))
check("a league game has no shoot-out", g.step({**g.new("k", {}, g.clock()), "phase": "Q4", "since": "2027-01-30T12:00:00+03:00", "starts": {"Q4": "x"}}, {"id": "abcdef01", "do": "phase", "to": "FT"}, g.clock())["phase"] == "FT")
try: g.step(g.new("k", {}, g.clock()), {"id": "abcdef02", "do": "phase", "to": "SO"}, g.clock()); ok = False
except ValueError: ok = True
check("...not even when asked for one", ok)

print("5. Seasons")
save(game="QF3", home_score=3, away_score=0); save(game="QF4", home_score=0, away_score=2); save(game="SF2", home_score=1, away_score=2); save(game="FINAL", home_score=2, away_score=0)
x = games()
check("to the end", pair(x["SF2"]) == ("Kitale", "Bay Club") and pair(x["FINAL"]) == ("Ulinzi", "Bay Club") and x["FINAL"]["winner"] == "home" and pair(x["3RD"]) == ("Pirates", "Kitale"), x["FINAL"])
check("played in 2027, but filed under the season of 2026", {main._season_of(m) for m in results()} == {"2026"} and main._season_of({"league_short": "NLM-PO", "date": "2017-12-02 10:00"}) == "2017")
won = next(s for s in c.get("/api/seasons").json()["decided"] if s["label"] == "2026")["leagues"]
check("the winner of the final has a title", [(lg["short"], lg["won"]["club"]) for lg in won if lg["short"] == "NLM-PO"] == [("NLM-PO", "Ulinzi")] and next(lg for lg in won if lg["short"] == "NLM-PO")["won"]["badge"], won)
main.archive_current_matches()
h = c.get("/api/matches/history", params={"season": "2026", "league": "NLM-PO"}).json()
check("so they are in the history of 2026", h["total"] == 7, h["total"])
main.scrape_fixtures_results = None
NOW = datetime(2027, 3, 20, 12, 0)
real = {k: main.LEAGUES[k]["year"] for k in main.LEAGUES if k.startswith("national_league_men")}
for k in real: main.LEAGUES[k]["year"] = main.LEAGUES_BY_SHORT[main.LEAGUES[k]["short"]]["year"] = "2027"
check("in the next season they are gone from the app's lists", main._playoff_season() == "" and c.get("/api/playoffs/nlm").status_code == 404 and not fixtures())
kept = [q for q in db.load_manual_results() if q.get("league_short") != po.SHORT or main._season_of(q) == main._playoff_season()]
check("and are not merged into the new season's results", not [q for q in kept if q.get("league_short") == po.SHORT])
db.add_imported_league("2026", "2026 season", {"league": "National League Men \u2014 Eastern Zone", "short": "NLM-EZ", "gender": "men", "tier": 3, "sid": 1, "standings": [row(1, "Ulinzi", 6, 16)], "table_from": "khu", "final": True}, "khu-live")
main._season_index["at"] = 0
s = c.get("/api/seasons").json(); past = next(q for q in s["seasons"] if q["label"] == "2026")["leagues"]
check("in the past seasons the play-offs stand before the zones, with their winner and games", [(lg["short"], lg["won"]["club"], lg["results"]) for lg in past] == [("NLM-PO", "Ulinzi", 7), ("NLM-EZ", "Ulinzi", 0)]
      and not any(lg["short"] == "NLM-PO" for q in s["decided"] for lg in q["leagues"]), past)
main._season_index["at"] = 0
for k, y in real.items(): main.LEAGUES[k]["year"] = main.LEAGUES_BY_SHORT[main.LEAGUES[k]["short"]]["year"] = y

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: " + "; ".join(fails)); sys.exit(bool(fails))
