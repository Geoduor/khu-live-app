"""Fan votes: one per phone, changed until the start, closed after it; what is stored says nothing about the phone; the votes come with
the pages of league games, tournament games and Kenya's next game; old votes become totals."""
import logging, os, sys, tempfile
from datetime import date, datetime, timedelta
for noisy in ("apscheduler", "httpx", "httpx2"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import push
push.DB_PATH = db.DB_PATH
import main
import fan_votes as fv
import matchday_push as mp
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if why and not ok else ""))
    if not ok: fails.append(label)

db.init_db(); db.init_tournament_tables()
main.scheduler.pause()
c = TestClient(main.app)
KHU = "https://www.kenyahockeyunion.org"
now = mp.kenya_now().replace(tzinfo=None)
at = lambda **k: f"{now + timedelta(**k):%d-%m-%Y %H:%M}"
page = lambda slug: f"{KHU}/joomsport_match/{slug}/"
def game(slug, date, hs=None, as_=None, h="Butali Warriors", a="Kenya Police"):
    return {"match_url": page(slug), "home_team": h, "away_team": a, "home_team_url": "", "away_team_url": "", "date": date, "home_score": hs, "away_score": as_, "league_short": "PLM", "league": "Premier League Men",
            "state": "FT" if hs is not None else "NS", "venue": ""}
NEXT = game("next", at(days=3))
main.cache["fixtures_results"] = {"fixtures": [NEXT, game("far", at(days=20)), game("begun", at(minutes=-5)), game("tbc", at(days=2), h="TBC"), game("someday", "")],
                                  "live": [game("on", at(minutes=10), 1, 0)], "results": [game("over", at(days=-1), 2, 1)]}
main.scrape_match_detail = lambda url: {k: v for m in [x for key in ("fixtures", "live", "results") for x in main.cache["fixtures_results"][key]] if m["match_url"] == url for k, v in m.items()}
phone = lambda n: f"{n:032x}"
def vote(game, answer, n=1, **k): return c.post("/api/votes", json={"game": game, "answer": answer, "voter": phone(n), **k})
rows = lambda: [dict(r) for r in db.get_connection().execute("SELECT * FROM fan_votes ORDER BY game, voter").fetchall()]

print("1. When one can vote")
d = datetime(2027, 1, 22, 14, 0)
check("from two weeks before until the start", [fv.is_open(d, True, x) for x in (d - timedelta(days=15), d - timedelta(days=14), d - timedelta(minutes=1), d)] == [False, True, True, False])
check("a day without a time closes at midnight", [fv.is_open(d, False, x) for x in (datetime(2027, 1, 21, 23, 59), datetime(2027, 1, 22))] == [True, False] and not fv.is_open(datetime.min, True, d))

print("2. Voting")
r = vote(page("next"), "home")
check("a vote counts, and the answer has all of them", r.status_code == 200 and r.json() == {"game": page("next"), "open": True, "home": 1, "draw": 0, "away": 0}, r.text)
vote(page("next"), "home")
check("one phone counts once, and can change its mind", vote(page("next"), "away").json()["away"] == 1 and vote(page("next"), "away").json()["home"] == 0)
check("another phone counts too", {k: vote(page("next"), "draw", 2).json()[k] for k in fv.ANSWERS} == {"home": 0, "draw": 1, "away": 1})
check("closed: too early, begun, on, over", [vote(page(s), "home").status_code for s in ("far", "begun", "on", "over", "someday", "tbc")] == [409] * 6)
check("a game that does not exist", [vote(g, "home").status_code for g in (page("made-up"), "tms-nothing", "x' OR 1=1 --")] == [404] * 3)
check("nonsense is refused", [c.post("/api/votes", json=j).status_code for j in ({"game": page("next"), "answer": "both", "voter": phone(1)}, {"game": page("next"), "answer": "home", "voter": "me"}, {"game": page("next"), "answer": "home"},
                              {"game": "x" * 501, "answer": "home", "voter": phone(1)})] == [422] * 4)
kept = rows()
check("the phone's number is not stored, nor anything else about it", len(kept) == 2 and set(kept[0]) == {"game", "voter", "answer", "day"} and not {phone(1), phone(2)} & {r["voter"] for r in kept})

print("3. On the pages")
m = c.get("/api/match", params={"url": page("next")}).json()
check("a game to come carries its votes", m["votes"] == {"game": page("next"), "open": True, "home": 0, "draw": 1, "away": 1}, m.get("votes"))
main.cache["fixtures_results"]["fixtures"].remove(NEXT); main.cache["fixtures_results"]["results"].append({**NEXT, "home_score": 1, "away_score": 1, "state": "FT", "date": at(hours=-3)}); main._match_cache.clear()
m = c.get("/api/match", params={"url": page("next")}).json()
check("and keeps them after it, closed", m["votes"] == {"game": page("next"), "open": False, "home": 0, "draw": 1, "away": 1} and vote(page("next"), "home").status_code == 409, m.get("votes"))
check("nothing to show for a game nobody voted on", "votes" not in c.get("/api/match", params={"url": page("over")}).json())
iso = lambda **k: f"{now + timedelta(**k):%Y-%m-%d %H:%M}"
db.save_tournament({"id": "jac", "name": "Junior Africa Cup 2027", "start_date": iso(days=1)[:10], "end_date": iso(days=9)[:10], "venue": "Nairobi", "description": "", "status": "upcoming"})
for i, stage, group, h, a, when in (("tms-1", "Men – Pool A", "Men Pool A", "Kenya", "Egypt", iso(days=1)), ("tms-9", "Men – Semi-final", "", "Kenya", "Ghana", iso(days=7)), ("tms-10", "Men – Final", "", "Winner SF1", "Winner SF2", iso(days=9))):
    db.save_tournament_match({"match_id": i, "tournament_id": "jac", "stage": stage, "group_name": group, "home_team": h, "away_team": a, "home_score": None, "away_score": None, "home_so": None, "away_so": None, "date": when, "venue": "", "entered_by": "tms-feed"})
check("a tournament's game", vote("tms-1", "home").json()["home"] == 1 and c.get("/api/tournaments/jac/match/tms-1").json()["votes"]["home"] == 1)
check("Kenya's next game, on the team's page", c.get("/api/kenya/men-u21").json()["next"]["game"]["votes"] == {"game": "tms-1", "open": True, "home": 1, "draw": 0, "away": 0})
check("a knockout game cannot be a draw", vote("tms-9", "draw").status_code == 422 and vote("tms-9", "away").json() == {"game": "tms-9", "open": True, "knockout": True, "home": 0, "draw": 0, "away": 1})
check("no vote before the teams are known", vote("tms-10", "home").status_code == 409 and "votes" not in c.get("/api/tournaments/jac/match/tms-10").json())
main.fih_feed.LIVE["tms-1"] = {"home_score": 0, "away_score": 0, "status": "Q1", "at": __import__("time").time()}
check("a game that began early is closed", vote("tms-1", "away").status_code == 409 and c.get("/api/tournaments/jac/match/tms-1").json()["votes"]["open"] is False)
main.fih_feed.LIVE.clear()
m = next(x for x in db.load_tournament_matches("jac") if x["match_id"] == "tms-1")
db.save_tournament_match({**m, "home_team": "Egypt", "away_team": "Kenya"})
check("when the two teams change sides in the list, no vote moves to the wrong one", vote("tms-1", "away", 7).json() == {"game": "tms-1", "open": True, "home": 0, "draw": 0, "away": 1})
db.save_tournament_match(m)
check("and the votes of before are still there when they change back", c.get("/api/tournaments/jac/match/tms-1").json()["votes"]["home"] == 1)

print("4. After a restart, and after six weeks")
fv._kept.clear()
check("the counts come back from the database", fv.counts(db, page("next")) == {"home": 0, "draw": 1, "away": 1})
today = now.date()
fv.vote(db, "old", phone(1), "home", today - timedelta(days=60)); fv.vote(db, "old", phone(2), "away", today - timedelta(days=60)); fv.vote(db, "old", phone(3), "home", today)
check("old votes become totals", fv.tidy(db, today) == 1 and [r["game"] for r in rows()].count("old") == 1 and fv.tidy(db, today) == 0)
fv._kept.clear()
check("and nothing is lost or counted twice", fv.counts(db, "old") == {"home": 2, "draw": 0, "away": 1}, fv.counts(db, "old"))
fv.vote(db, "old", phone(3), "draw", today - timedelta(days=50)); fv.tidy(db, today); fv._kept.clear()
check("a second round adds to them", fv.counts(db, "old") == {"home": 1, "draw": 1, "away": 1}, fv.counts(db, "old"))

print("5. Too many, and a database that fails")
limit = main._rate_limit
main._rate_limit = lambda request, bucket, *a: None if bucket == "vote" else limit(request, bucket, *a)  # not the one for each minute
answers = [vote("tms-9", "home", n).status_code for n in range(100, 100 + main.VOTES_PER_ADDRESS + 5)]
check("one address cannot flood a game", answers.count(200) == main.VOTES_PER_ADDRESS - 1 and answers[-1] == 429, (answers.count(200), answers[-1]))
real, fv.counts = fv.counts, lambda *a: 1 / 0
check("the page opens without votes", c.get("/api/match", params={"url": page("next")}).status_code == 200 and "votes" not in c.get("/api/match", params={"url": page("next")}).json())
fv.counts = real

print("FAILS:", fails)
sys.exit(1 if fails else 0)
