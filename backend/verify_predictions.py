"""Score predictions: which games are open, points, corrected and moved games, groups of friends, and that nobody learns what he should not."""
import json, logging, os, sys, tempfile
from datetime import date, datetime, timedelta
logging.disable(logging.CRITICAL)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import push
push.DB_PATH = db.DB_PATH
import main
import predictions as pr
from fastapi.testclient import TestClient

db.init_db(); db.init_tournament_tables()
main.scheduler.pause()
main._playoff_fixtures = lambda: []
c, fails = TestClient(main.app), []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ->  {str(why)[:400]}" if why and not ok else ""))
    if not ok: fails.append(label)

NOW = datetime(2026, 10, 1, 12, 0)
main.datetime = type("Clock", (main.datetime,), {"now": classmethod(lambda cls, tz=None: cls(NOW.year, NOW.month, NOW.day, NOW.hour, NOW.minute, tzinfo=tz))})
KHU = "https://www.kenyahockeyunion.org"
def game(home, away, day, score=None, short="PLM", **k):
    return {"home_team": home, "away_team": away, "home_team_url": "", "away_team_url": "", "home_logo_url": f"{KHU}/{home[:3]}.png", "away_logo_url": "", "date": day, "venue": "City Park", "match_url": "", "league_short": short,
            "league": "Premier League Men", "home_score": score and score[0], "away_score": score and score[1], "state": "FT" if score else "NS", **k}
def lists(fixtures=(), results=(), live=()):
    main.cache["fixtures_results"] = {"fixtures": list(fixtures), "results": list(results), "live": list(live)}
    main._status_changed()
SAT, SUN = "2026-10-03", "2026-10-04"
A, B, C = game("Butali Warriors", "Kenya Police", f"{SAT} 15:00"), game("Strathmore Gladiators", "Greensharks", f"{SUN} 13:00"), game("Wazalendo", "USIU-A", SUN)
MORE = [game("Sailors", "KCA University", "2026-11-20 15:00"), game("Winner QF1", "Butali Warriors", f"{SUN} 15:00"), game("Kenya Police", "Wazalendo", "2026-10-01 11:00"), game("Greensharks", "Wazalendo", f"{SUN} 17:00")]
PLAYED = [game("Greensharks", "Wazalendo", "2026-05-02 15:00", (1, 1))]
lists([A, B, C, *MORE], PLAYED)
phone = lambda n: {"x-player": f"{n:032x}"}
public = lambda: c.get("/api/predict/games").json()
me = lambda n=1: c.get("/api/predict", headers=phone(n)).json()
def say(g, home, away, n=1): return c.post("/api/predict", json={"game": g, "home": home, "away": away}, headers=phone(n))
key = lambda m: main._prediction_key(m)
a, b, d = key(A), key(B), key(C)

print("1. Which games are open")
g = public()["games"]
check("the coming ones, soonest first; not one that started, names a place, is over a month away, or was played on another day", [x["game"] for x in g] == [a, d, b], [x["game"] for x in g])
check("with what a fan needs to see", (g[0]["home"], g[0]["away"], g[0]["date"], g[0]["venue"], g[0]["page"], g[0]["league"]) == ("Butali Warriors", "Kenya Police", f"{SAT} 15:00", "City Park", "game:plm-2026-10-03-butali-warriors-v-kenya-police", "Premier League Men"), g[0])
check("it closes at the start; one without a time at midnight before its day", [x["closes"] for x in g] == [int(datetime(2026, 10, 3, 12, tzinfo=__import__("datetime").timezone.utc).timestamp()), int(datetime(2026, 10, 3, 21, tzinfo=__import__("datetime").timezone.utc).timestamp()), int(datetime(2026, 10, 4, 10, tzinfo=__import__("datetime").timezone.utc).timestamp())])
lists([MORE[0]])
check("when there is none, the next one and the day it opens", public()["games"] == [] and public()["next"] == {"home": "Sailors", "away": "KCA University", "date": "2026-11-20 15:00", "opens": "2026-10-16"}, public())
main.cache["fixtures_results"] = None
check("nothing breaks before the first refresh", public()["games"] == [] and public()["next"] is None and me()["said"] == {})
lists([A, B, C, *MORE], PLAYED)

print("2. Saying a score")
check("only a phone with its number", c.post("/api/predict", json={"game": a, "home": 1, "away": 0}).status_code == 401 and c.get("/api/predict", headers={"x-player": "me"}).status_code == 401)
check("nonsense is refused", [say(a, 1, None).status_code, say(a, -1, 0).status_code, say(a, 31, 0).status_code, say("2026 PLM nobody v noone", 1, 0).status_code, say(key(MORE[2]), 1, 0).status_code] == [400, 422, 422, 409, 409])
r = say(a, 2, 1)
check("saved, and there again on the next visit", r.status_code == 200 and r.json()["said"] == [2, 1] and me()["said"] == {a: [2, 1]}, r.text)
say(a, 3, 1); say(b, 0, 0); say(d, 1, 0)
check("changed until the start, or taken back", say(d, None, None).json()["said"] is None and me()["said"] == {a: [3, 1], b: [0, 0]})
check("an answer to one phone is kept by nobody", c.get("/api/predict", headers=phone(1)).headers["cache-control"] == "no-store")
say(a, 1, 0, 2); say(a, 0, 2, 3); say(a, 1, 1, 4); say(b, 2, 2, 2)
raw = json.dumps([dict(x) for x in db.get_connection().execute("SELECT * FROM predictions").fetchall()])
check("the number itself is not stored", phone(1)["x-player"] not in raw and pr.who(phone(1)["x-player"]) in raw)

print("3. Groups")
new = lambda name, nick, n=1: c.post("/api/predict/groups", json={"name": name, "nick": nick}, headers=phone(n))
r = new("  Office\u202e <b> ", "Geof")
G = r.json()
check("a group with a code and its first player", r.status_code == 200 and pr.CODE.fullmatch(G["code"]) and G["name"] == "Office b" and G["owner"] and G["people"] == 1 and G["month"][0]["nick"] == "Geof" and G["month"][0]["me"], G)
check("no names of nothing", [new("x", "Geof").status_code, new("Office", "!").status_code, new("\U0001f600\U0001f600", "Geof").status_code, new("O" * 81, "Geof").status_code] == [400, 400, 400, 422])
at = f"/api/predict/groups/{G['code']}"
join = lambda nick, n, path=at: c.post(path + "/join", json={"nick": nick}, headers=phone(n))
out = c.get(at).json()
check("from outside: its name and how many are in it, nothing else", out == {"code": G["code"], "name": "Office b", "people": 1, "inside": False}, out)
check("a name is taken once", join("GEOF", 2).status_code == 400 and join("Mary", 2).status_code == 200 and join("Otieno", 3, at.replace(G["code"], G["code"].lower())).status_code == 200)
check("another name later", join("Mary A", 2).json()["people"] == 3 and {x["nick"] for x in c.get(at, headers=phone(1)).json()["month"]} == {"Geof", "Mary A", "Otieno"})
view = lambda n=1: c.get(at, headers=phone(n)).json()
check("before a game starts nobody sees what the others said", view()["games"] == [] and "said" not in json.dumps(view()))
check("a wrong code finds nothing, and one cannot go on trying", c.get("/api/predict/groups/AAAAAA").status_code == 404 and c.get("/api/predict/groups/../x").status_code in (404, 405) and 429 in {c.get(f"/api/predict/groups/AAAA{x}{y}").status_code for x in "ABCDEF" for y in "ABCDEFGH"}
      and c.get(at).status_code == 429)
main._rate_hits.clear()

print("4. Points")
NOW = datetime(2026, 10, 3, 15, 30)
check("closed when it has started", say(a, 5, 0).status_code == 409 and a not in [x["game"] for x in public()["games"]])
v = view()
check("now the group sees who said what", [(x["nick"], x["said"], x["points"]) for x in v["games"][0]["said"]] == [("Geof", [3, 1], None), ("Mary A", [1, 0], None), ("Otieno", [0, 2], None)] and v["games"][0]["score"] is None, v["games"])
main._predictions_job()
check("no points while it is being played", me()["played"][0]["points"] is None and me()["month"] == {"points": 0, "exact": 0, "games": 0, "place": 0, "of": 0}, me())
over = {**A, "home_score": 3, "away_score": 1, "state": "FT", "match_url": f"{KHU}/joomsport_match/x/"}
NOW = datetime(2026, 10, 3, 18, 0)
lists([B, C], [*PLAYED, over]); main._predictions_job()
check("3 for the exact score, 1 for the winner, 0 for the rest", [me(n)["played"][0]["points"] for n in (1, 2, 3, 4)] == [3, 1, 0, 0] and me()["month"] == {"points": 3, "exact": 1, "games": 1, "place": 1, "of": 4} and me(3)["month"]["place"] == 3, me())
check("the group's table, best first, who is level shares the place", [(x["place"], x["nick"], x["points"], x["exact"]) for x in view(2)["month"]] == [(1, "Geof", 3, 1), (2, "Mary A", 1, 0), (3, "Otieno", 0, 0)] and view(2)["month"][1]["me"], view(2)["month"])
check("and among my groups my place in it", [(x["name"], x["month"]["place"], x["month"]["of"]) for x in me(2)["groups"]] == [("Office b", 2, 3)], me(2)["groups"])
lists([B, C], [*PLAYED, {**over, "home_score": 1, "away_score": 0}]); main._predictions_job()
check("KHU corrects the score: the points follow", [me(n)["played"][0]["points"] for n in (1, 2, 3)] == [1, 3, 0] and view()["month"][0]["nick"] == "Mary A")
main.cache["fixtures_results"]["results"] = []; main._predictions_job()
check("a list that is empty for a moment changes nothing", me(2)["played"][0]["points"] == 3)
main.cache["fixtures_results"]["results"] = [game("Kenya Police", "Butali Warriors", "2026-05-10 15:00", (4, 4))]; main._predictions_job()
check("the other way round on another day it is another game", me(2)["played"][0]["points"] == 3)
main.cache["fixtures_results"]["results"] = [game("Kenya Police", "Butali Warriors", SAT, (1, 3))]; main._predictions_job()
check("on the same day it is the same game: KHU's list had the other club at home", me(1)["played"][0]["points"] == 3 and me(1)["played"][0]["score"] == [3, 1], me(1)["played"][0])
lists([B, C], [*PLAYED, {**over, "home_score": 1, "away_score": 0}]); main._predictions_job()

print("5. Moved, taken out, awarded")
NOW = datetime(2026, 10, 4, 13, 30)
check("the second game has started; what was said shows in the group", [len(x["said"]) for x in view()["games"]] == [2, 3] and view()["games"][0]["home"] == "Strathmore Gladiators", view()["games"])
moved = {**B, "date": "2026-10-18 11:00"}
lists([moved, C], [*PLAYED, {**over, "home_score": 1, "away_score": 0}])
check("moved to another day: secret again at once, still there, and open", [x["game"] for x in view()["games"]] == [a] and me()["said"] == {b: [0, 0]} and b in [x["game"] for x in public()["games"]])
main._predictions_job()
check("its new day is known", pr.games(db)[b]["start"] == "2026-10-18T11:00")
NOW = datetime(2026, 10, 18, 14, 0)
lists([], [*PLAYED, {**over, "home_score": 1, "away_score": 0}, {**moved, "home_score": 2, "away_score": 2, "state": "FT"}]); main._predictions_job()
check("a draw said and played: 1 point, or 3", [me(n)["played"][0]["points"] for n in (1, 2)] == [1, 3] and me()["played"][0]["date"] == "2026-10-18 11:00", me()["played"][0])
lists([moved], [*PLAYED, {**over, "home_score": 1, "away_score": 0}]); NOW = datetime(2026, 10, 18, 10, 0); main._predictions_job()
check("a result entered by mistake and taken out: no points for it", pr.games(db)[b]["score"] is None and me(2)["month"]["points"] == 3 and me(2)["said"] == {b: [2, 2]}, me(2))
real_status = main._statuses
won = {**moved, "home_score": 3, "away_score": 0, "state": "FT"}
main._statuses = lambda: {main._match_key(won): {"status": "awarded"}}
NOW = datetime(2026, 10, 19, 10, 0); lists([], [*PLAYED, {**over, "home_score": 1, "away_score": 0}, won]); main._predictions_job()
check("a game that was awarded gives nobody points, and says why", me(2)["played"][0]["points"] is None and me(2)["played"][0]["note"] == "awarded" and me(2)["month"]["games"] == 1, me(2)["played"][0])
main._statuses = real_status

print("6. Tournaments, months and years")
TEAMS = {"c1": ("Pool A", "Pool A", "Kenya", "Egypt", "2026-12-30 16:00"), "c2": ("Final", "", "Kenya", "Ghana", "2027-01-02 16:00")}
db.import_tournaments_seed([{"id": "cup", "name": "Test Cup", "start_date": "2026-12-28", "end_date": "2027-01-03"}],
                           [{"match_id": i, "tournament_id": "cup", "stage": s, "group_name": g, "home_team": h, "away_team": w, "date": d, "venue": "City Park"} for i, (s, g, h, w, d) in TEAMS.items()])
def cup_score(match, **score):
    conn = db.get_connection()
    conn.execute(f"UPDATE tournament_matches SET {', '.join(k + ' = ?' for k in score)} WHERE match_id = ?", (*score.values(), match))
    conn.commit(); conn.close(); db._forget_tournament_matches()
NOW = datetime(2026, 12, 29, 12, 0); lists()
main.cache["fixtures_results"]["results"] = PLAYED
cup = public()["games"]
check("games of a tournament too, a final as a knockout game", [(x["home"], x["away"], x["league"], x.get("knockout", False), x["cup"]["match"]) for x in cup] == [("Kenya", "Egypt", "Test Cup", False, "c1"), ("Kenya", "Ghana", "Test Cup", True, "c2")], cup)
k1, k2 = cup[0]["game"], cup[1]["game"]
say(k1, 2, 0); say(k2, 1, 1); say(k1, 4, 0, 2)
cup_score("c1", home_score=2, away_score=0)
NOW = datetime(2026, 12, 31, 12, 0); main._predictions_job()
check("points in December and in 2026", me()["month"]["points"] == 3 and me()["year"]["points"] == 4 and me(2)["year"]["points"] == 4, (me()["month"], me()["year"]))
cup_score("c2", home_score=1, away_score=1, home_so=3, away_so=2)
NOW = datetime(2027, 1, 3, 12, 0); main._predictions_job()
check("January starts from nothing; the score counts, not the shoot-out", me()["month"] == me()["year"] == {"points": 3, "exact": 1, "games": 1, "place": 1, "of": 1}, me()["month"])
check("the days of a month and a year", pr.periods(date(2026, 12, 31)) == {"month": ("2026-12-01", "2027-01-01"), "year": ("2026-01-01", "2027-01-01")})

print("7. Leaving")
check("only who made the group takes people out", c.post(at + "/remove", json={"n": 1}, headers=phone(2)).status_code == 403 and c.post(at + "/remove", json={"n": 3}, headers=phone(1)).json()["people"] == 2 and c.post(at + "/remove", json={"n": 1}, headers=phone(1)).json()["people"] == 2)
c.post(at + "/leave", headers=phone(1))
check("when that one goes, the next looks after it", view(2)["owner"] and view(1) == {"code": G["code"], "name": "Office b", "people": 1, "inside": False})
c.post(at + "/leave", headers=phone(2))
check("the last one closes it", c.get(at).status_code == 404)
many = [new(f"Group {i}", "Geof").status_code for i in range(pr.MOST_GROUPS + 1)]
check("not more groups than one can look after", many == [200] * pr.MOST_GROUPS + [400], many[-2:])
check("everything of a player can be deleted", c.post("/api/predict/forget", headers=phone(1)).status_code == 200 and me()["said"] == {} and me()["played"] == [] and me()["groups"] == [] and me()["year"]["games"] == 0
      and not db.get_connection().execute("SELECT 1 FROM predictions WHERE player = ?", (pr.who(phone(1)["x-player"]),)).fetchone())
code = new("Old", "Mary", 2).json()["code"]
check("old games go after a year with what was said, and so do groups where nobody plays any more", pr.tidy(db, date(2027, 1, 3)) == 0 and pr.tidy(db, date(2028, 3, 1)) == 5 and pr.games(db) == {} and pr.group(db, code) is None
      and not db.get_connection().execute("SELECT 1 FROM predictions").fetchone(), pr.games(db))
check("what goes out never names a player's row", not any(pr.who(f"{n:032x}") in json.dumps([v, out, G]) for n in (1, 2, 3)))

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: " + "; ".join(fails)); sys.exit(bool(fails))
