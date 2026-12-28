"""FIH's world rankings (rankings.py) against stand-ins for its files, and the road to the next big tournaments (kenya_road.py)."""
import copy, json, logging, os, sys, tempfile
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR); logging.getLogger("rankings").setLevel(logging.ERROR)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
from datetime import date
from fastapi.testclient import TestClient
import kenya as k, kenya_road as kr, main, rankings as r
fails = []
def check(label, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{f' ({detail})' if detail and not ok else ''}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()

# ── a file as FIH writes it ──
def row(rank, code, team, cf, points): return {"rank": rank, "team_id": rank, "team_short_code": code, "team": team, "cf": cf, "cf_code": "x", "points": points}
def game(mid, day, opp, a, b, points, before, after, so=(0, 0), **x):
    return {"date": day, "match_id": mid, "competition_id": 1, "home_team_short_code": "KEN", "vs_team_short_code": opp[:3].upper(), "vs_team_name": opp, "home_team_points": points, "away_team_points": -points,
            "home_rank_before": str(before), "home_rank_after": str(after), "away_rank_before": "30", "away_rank_after": "31", "home_team_score": a, "away_team_score": b, "homeps": so[0], "awayps": so[1], **x}
RANKS = [row(1, "BEL", "BELGIUM", "Europe", 3738.67), row(2, "RSA", "SOUTH AFRICA", "Africa", 2531.456), *[row(i, f"X{i}", f"LAND {i}", "Asia", 2000 - i) for i in range(3, 22)],
         row(22, "KEN", "KENYA", "Africa", 1445.774), row(23, "CIV", "Côte d'Ivoire", "Africa", 90), row(24, "XAF", "NEW LAND", "Africa", 80)]
FILE = {"last_updated": "12/30/2026 7:08:08 PM", "ranks": RANKS, "teams": [{"team_short_code": "BEL", "vs": []}, {"team_short_code": "KEN", "rank": 22, "vs": [
    {"year": 2025, "vs_teams": [game(3, "18 Oct", "Nigeria", 1, 3, -50.819, 50, 64), game(2, "17 Oct", "Zambia", 2, 2, 22.4, 64, 50, so=(3, 2))]}, {"year": 2023, "vs_teams": [game(1, "04 Nov", "USA", 0, 4, 0.0, 42, 42)]}, {"year": 2022, "vs_teams": []}]}]}

print("── reading FIH's file ──")
p = r.parse(copy.deepcopy(FILE))
check("Kenya's place, points and the day", (p["rank"], p["of"], p["points"], p["updated"]) == (22, 24, 1445.77, "2026-12-30"))
check("the African countries, named as the app names them", [(a["rank"], a["name"]) for a in p["africa"]] == [(2, "South Africa"), (22, "Kenya"), (23, "Ivory Coast"), (24, "New Land")], p["africa"])
check("the games, newest first, with the points and the places", [(g["date"], g["opp"], g["for"], g["against"], g["points"], g["before"], g["after"], g.get("so")) for g in p["games"]] ==
      [("2025-10-18", "Nigeria", 1, 3, -50.82, 50, 64, None), ("2025-10-17", "Zambia", 2, 2, 22.4, 64, 50, [3, 2]), ("2023-11-04", "United States", 0, 4, 0.0, 42, 42, None)], p["games"])
turned = copy.deepcopy(FILE); g = turned["teams"][1]["vs"][0]["vs_teams"][0]
g.update(home_team_short_code="NGR", away_team_short_code="KEN", home_team_score=3, away_team_score=1, home_team_points=50.819, away_team_points=-50.819, home_rank_before="37", home_rank_after="36", away_rank_before="50", away_rank_after="64")
check("a game written from the other side is turned round", r.parse(turned)["games"][0] == p["games"][0])
def broken(change):
    f = copy.deepcopy(FILE); change(f)
    try: r.parse(f)
    except Exception: return True
    return False
check("a file that is not what is expected is refused", all(broken(c) for c in (
    lambda f: f.pop("ranks"), lambda f: f.update(ranks=f["ranks"][:5]), lambda f: f["ranks"].remove(next(x for x in f["ranks"] if x["team_short_code"] == "KEN")),
    lambda f: f["ranks"][1].update(rank=99), lambda f: f["ranks"][1].update(points="many"), lambda f: f.update(last_updated="today"),
    lambda f: f["teams"][1]["vs"][0]["vs_teams"][0].update(home_team_score=150), lambda f: f["teams"][1]["vs"][0]["vs_teams"][0].update(home_rank_after="first"), lambda f: f["teams"][1]["vs"][0].update(year=1800))))
bad = copy.deepcopy(FILE); bad["ranks"][-1]["team"] = "<script>alert(1)</script>" + "x" * 90
check("markup in a name does not get through, and it is cut short", (lambda n: "<" not in n and len(n) <= 40)(r.parse(bad)["africa"][-1]["name"]))

print("── the file in the repository ──")
F = json.load(open(r.FILE, encoding="utf-8"))["rankings"]
check("all six rankings, Kenya on each", set(F) == set(r.FEEDS) and [(F[x]["rank"], F[x]["of"]) for x in r.FEEDS] == [(48, 104), (31, 88), (43, 56), (39, 51), (7, 46), (22, 44)])
check("in order, and nobody twice", all([a["rank"] for a in v["africa"]] == sorted(a["rank"] for a in v["africa"]) and len({a["name"] for a in v["africa"]}) == len(v["africa"]) for v in F.values()))
ours = {(e["team"], g["date"], g["opp"]): g for e in k.events([], "2026-12-28") for g in e["games"]}
check("every game on it is one of ours, with the same score", all((o := ours.get((t, g["date"], g["opp"]))) and (o["for"], o["against"], o.get("so")) == (g["for"], g["against"], g.get("so")) for t in ("men", "women") for g in F[t]["games"]))
flags = open(os.path.join(HERE, "../frontend/khu-frontend/src/utils/flags.js"), encoding="utf-8").read().lower()
check("the app has a flag for every country on it", not [a["name"] for v in F.values() for a in v["africa"] if f'{a["name"].lower()}: "' not in flags and f'"{a["name"].lower()}": "' not in flags])

print("── keeping them up to date ──")
now, asked = [1000.0], []
def fetch(path):
    asked.append(path)
    if "_f." in path: raise ValueError("503")
    f = copy.deepcopy(FILE)
    if "Outdoor" not in path: f.pop("teams")
    return f
check("before the first look: what is in the file", r.current(db)["men"]["rank"] == 48)
for _ in range(6): r.run_once(db, fetch=fetch, clock=lambda: now[0])
check("one file at a time, each once", asked == list(r.FEEDS.values()))
check("the new ranking shows; one that could not be read stays as it was", (r.current(db)["men"]["rank"], r.current(db)["women"]["rank"], r.current(db)["men-u21"]["rank"]) == (22, 31, 22))
check("the trouble is there for the admin", "women-5s" in r.STATUS["last_error"] and set(r.STATUS["read"]) == {"men", "men-u21", "men-5s"})
r.run_once(db, fetch=fetch, clock=lambda: now[0] + 1800); n = len(asked)
for _ in range(9): r.run_once(db, fetch=fetch, clock=lambda: now[0] + 4000)
check("what failed is tried again after an hour, the others not yet", n == 6 and len(asked) == 9 and all("_f." in a for a in asked[6:]))
r._now.clear()
check("after a restart the last ranking read is there", r.current(db)["men"]["rank"] == 22 and r.current(db)["women"]["rank"] == 31)
os.environ["RANKINGS_ENABLED"] = "0"; n = len(asked); r.run_once(db, force=True, fetch=fetch); del os.environ["RANKINGS_ENABLED"]
check("it can be switched off", len(asked) == n and "RANKINGS_ENABLED" in r.STATUS["last_error"])

print("── the road ──")
def ev(name, pos=None, team="men"): return {"id": 1, "team": team, "name": name, "start": "2027-08-22", "end": "2027-09-03", "games": [], **({"pos": pos, "of": 8} if pos else {})}
road = lambda team, day, *evs: (lambda x: ([s["state"] for s in x.get("steps", [])], x.get("reached")))(kr.road(team, list(evs), day))
check("before it starts everything is open", road("men", "2026-12-28") == (["open"] * 3, False) and road("women", "2026-12-28") == (["open"] * 2, False))
check("African champions: straight to the Olympic Games, the last qualifiers are not needed", road("men", "2027-09-10", ev("African Games 2027", 1)) == (["through", "off", "through"], True))
check("second: the men have a last chance, the women do not", (road("men", "2027-09-10", ev("African Games 2027", 2)), road("women", "2027-09-10", ev("African Games 2027", 2))) == ((["next", "open", "open"], False), (["out", "off"], False)))
check("the last qualifiers: two of eight", [road("men", "2027-12-22", ev("African Games 2027", 2), ev("Olympic Qualifiers 2027", n))[1] for n in (2, 3)] == [True, False])
check("fourth is out", road("men", "2027-09-10", ev("African Games 2027", 4)) == (["out", "off", "off"], False))
check("over without a word about how it ended: nothing is claimed", road("women", "2027-10-01") == (["done", "open"], False))
check("the juniors: the best three", [road("men-u21", "2027-02-01", ev("Junior Africa Cup 2027", n))[1] for n in (1, 3, 4)] == [True, True, False])
check("the under-18s have none, and a road that is over is gone", kr.road("men-u18", [], "2027-01-01") == {} and kr.road("men", [], "2028-08-01") == {})
check("every step that decides something has its days, in order", all(s["start"] <= s["end"] for x in kr.ROADS for t in x["teams"].values() for s in t[:-1]) and all([s["start"] for s in t if s.get("start")] == sorted(s["start"] for s in t if s.get("start")) for x in kr.ROADS for t in x["teams"].values()))

print("── on the pages ──")
seed = json.load(open(os.path.join(HERE, "tournaments_seed.json")))
db.import_tournaments_seed(seed["tournaments"], seed["matches"], seed.get("retired_tournament_ids"))
main._seo_today = lambda: date(2026, 12, 28)
conn = r._open(db); conn.execute("DELETE FROM fih_rankings"); conn.commit(); conn.close(); r._now.clear()
c = TestClient(main.app)
m, w, u, y = (c.get(f"/api/kenya/{t}").json() for t in ("men", "women", "men-u21", "women-u18"))
check("the eleven first, then Hockey5s; the place in Africa", [(x["five"], x["rank"], x["place"]) for x in m["ranking"]] == [(False, 48, 5), (True, 7, 2)] and [(x["rank"], x["place"]) for x in w["ranking"]] == [(31, 2), (22, 5)])
check("a game leads to its tournament", m["ranking"][0]["games"][0]["event"] == {"id": 1815, "name": "Africa Cup of Nations 2025"} and all(x.get("event") for t in (m, w) for x in t["ranking"][0]["games"]))
check("the juniors have a ranking without games, the under-18s none", [(x["rank"], "games" in x) for x in u["ranking"]] == [(43, False)] and y["ranking"] == [] and y["road"] == {})
check("the road of each team", [t["road"]["title"] for t in (m, w, u)] == ["Road to Los Angeles 2028"] * 2 + ["Road to the Junior World Cup 2027"] and [len(t["road"]["steps"]) for t in (m, w, u)] == [3, 2, 2])
check("the junior step is a tournament of the app, by the same name", u["next"]["name"] == u["road"]["steps"][0]["name"] and (u["next"]["start"], u["next"]["end"]) == (u["road"]["steps"][0]["start"], u["road"]["steps"][0]["end"]))
page = lambda t: c.get(f"/api/seo/kenya{t}").text
check("the web page answers the question about the ranking", "Kenya&#x27;s men are 48th of 104 countries on FIH&#x27;s world ranking and 5th in Africa, with 1,446 points (28 December 2026). In Hockey5s they are 7th of 46." in page("/men"))
check("and how to get to the Olympic Games", "It is the only way there: African women have no place in the last qualifiers." in page("/women") and "reach the Olympic Games in Los Angeles?" in page("/men") and "reach the Junior World Cup?" in page("/men-u21"))
check("the front page has both rankings", "What is Kenya&#x27;s world ranking in hockey?" in page("") and "Kenya&#x27;s women are 31st of 88" in page(""))
check("nothing about a ranking or a road where there is none", "world ranking of Kenya" not in page("/men-u18") and "How can Kenya" not in page("/men-u18"))
check("the admin's status needs the token", c.get("/api/admin/rankings/status").status_code == 401 and c.post("/api/admin/rankings/run").status_code == 401 and c.get("/api/admin/rankings/status", headers={"X-Admin-Token": "tok-123"}).json()["shown"]["men"]["rank"] == 48)
print("FAILS:", fails); sys.exit(1 if fails else 0)
