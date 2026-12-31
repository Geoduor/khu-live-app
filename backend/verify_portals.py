"""What an agent or the admin saves, followed to what the fans and the other page see."""
import os, sys, tempfile, logging
from datetime import timedelta
os.environ["ADMIN_TOKEN"] = "scratch-token"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main, matchday_push
from fastapi.testclient import TestClient
fails = []
def check(label, ok, got=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{'' if ok else f'  {got}'}")
    if not ok: fails.append(label)
db.init_db()
main.refresh_fixtures_results = lambda *a, **k: None
c, H = TestClient(main.app), {"x-admin-token": "scratch-token"}
# Noon, so that "later today" is today whenever this runs.
now = matchday_push.kenya_now().replace(hour=12, minute=0, second=0, microsecond=0)
real = matchday_push.kenya_now
matchday_push.kenya_now = lambda: now
d = lambda n, t="15:00": (now + timedelta(days=n)).strftime("%Y-%m-%d ") + t
B, K, S, J = "Butali Warriors", "Kenya Police", "Sikh Union Nairobi", "Western Jaguars"
row = lambda i, t: {"position": str(i + 1), "team": t, "team_url": "", "logo_url": "", "played": "4", "won": "2", "drawn": "1", "lost": "1", "goals_for": "8", "goals_against": "5", "goal_diff": "3", "points": "7"}
main.cache["standings"] = {"premier_league_men": {"league": "Premier League Men", "short": "PLM", "standings": [row(i, t) for i, t in enumerate((B, K, S, J))]}}
F = lambda h, a, dt: {"league_short": "PLM", "league": "Premier League Men", "home_team": h, "away_team": a, "date": dt, "state": "NS", "venue": "City Park", "home_score": None, "away_score": None}
games = [F(B, K, d(0, "23:59")), F(S, J, d(3)), F(K, S, d(-1)), F(J, B, d(-2)), F(S, B, d(-4))]
main.cache["fixtures_results"] = {"results": [], "live": [], "fixtures": games, "_cache_success": True}
db.archive_matches([(main._match_key(m), m) for m in games])
def agent(u):
    c.post("/api/admin/agents/create", headers=H, json={"username": u, "display_name": u.title(), "password": "made-up-1234"})
    return {"x-agent-token": c.post("/api/agent/login", json={"username": u, "password": "made-up-1234"}).json()["token"]}
ann, bob = agent("ann"), agent("bob")
def shown(kind, h, a):
    return [(m["home_score"], m["away_score"], m["date"], (m.get("status_info") or {}).get("status")) for m in c.get(f"/api/{kind}").json()[kind] if (m["home_team"], m["away_team"]) == (h, a)]
add = lambda who, h, a, x, y, dt, **k: c.post("/api/admin/results/add", headers=who, json={"league_short": "PLM", "home_team": h, "away_team": a, "home_score": x, "away_score": y, "date": dt, **k})
notice = lambda who, m, **k: c.post("/api/admin/matches/status", headers=who, json={"match_key": main._match_key(m), **k}).status_code
notices = lambda: [n["match_key"] for n in c.get("/api/match-notices").json()["notices"]]

print("Two people, one game")
goal = [{"team": "home", "player_name": "Festus Onyango", "minute": 3}]
check("the admin's result is in", add(H, S, J, 2, 1, d(-3), scorers=goal).status_code == 200)
r = add(ann, S, J, 0, 5, d(-3))
check("another score by an agent is asked about, with who and what", r.status_code == 409 and "Admin" in r.json()["detail"].title() and "2-1" in r.json()["detail"] and "1 scorer" in r.json()["detail"], r.text)
check("and nothing has changed", shown("results", S, J)[0][:2] == (2, 1))
check("the same score without the scorers is asked about too", add(ann, S, J, 2, 1, d(-3)).status_code == 409)
check("exactly the same again is fine", add(H, S, J, 2, 1, d(-3), scorers=goal).status_code == 200)
check("a yes replaces it", add(ann, S, J, 0, 5, d(-3), replace=True).status_code == 200 and shown("results", S, J)[0][:2] == (0, 5))
check("a result on a day to come is refused", add(ann, K, J, 1, 0, d(1)).status_code == 400)

print("A result and its fixture")
check("before: to come", len(shown("fixtures", B, K)) == 1)
r = add(ann, B, K, 1, 0, d(0, "23:59"))
check("after: a result only", (len(shown("results", B, K)), shown("fixtures", B, K)) == (1, []), r.text)
key = main._match_key(games[0])
check("another agent deletes it: to come again", c.delete(f"/api/admin/results/{key}", headers=bob).status_code == 200 and (shown("results", B, K), len(shown("fixtures", B, K))) == ([], 1))

print("Notices")
check("an agent's notice shows with the game", notice(ann, games[2], status="postponed", reason="Rain") == 200 and shown("fixtures", K, S)[0][3] == "postponed" and main._match_key(games[2]) in notices())
add(bob, K, S, 2, 2, d(-1))
check("the game was played after all: its score, no notice", shown("results", K, S) == [(2, 2, d(-1), None)] and shown("fixtures", K, S) == [] and main._match_key(games[2]) not in notices(), shown("results", K, S))
notice(H, games[3], status="rescheduled", new_date=d(0, "10:00"))
add(ann, J, B, 3, 0, d(0, "10:00"))
check("a moved game with a result on its new day shows once", (len(shown("results", J, B)), shown("fixtures", J, B)) == (1, []) and main._match_key(games[3]) not in notices(), (shown("results", J, B), shown("fixtures", J, B)))
notice(H, games[4], status="rescheduled", new_date=d(5))
add(ann, S, B, 1, 1, d(-4))
check("moved, but played on its first day: that day stays", shown("results", S, B) == [(1, 1, d(-4), None)], shown("results", S, B))
khu = {**F(S, J, d(-9)), "state": "FT", "home_score": 0, "away_score": 0}
main.cache["fixtures_results"]["results"].append(khu); db.archive_matches([(main._match_key(khu), khu)])
notice(H, khu, status="cancelled")
check("KHU's own 0-0 of a cancelled game keeps its notice", any(x[3] == "cancelled" for x in shown("results", S, J)))

print("A walkover")
row_of = lambda t: next(r for r in main.cache["standings"]["premier_league_men"]["standings"] if r["team"] == t)
main._pristine_standings["premier_league_men"] = [dict(r) for r in main.cache["standings"]["premier_league_men"]["standings"]]
main.recompute_league_standings("premier_league_men")
before = {t: (int(row_of(t)["points"]), int(row_of(t)["goals_for"])) for t in (K, J)}
r = add(ann, K, J, 0, 0, d(-6), walkover="away", scorers=[{**goal[0], "team": "away"}])
after = {t: (int(row_of(t)["points"]), int(row_of(t)["goals_for"])) for t in (K, J)}
check("an agent's walkover is always 5-0, and keeps the scorers of a game that began", r.status_code == 200 and shown("results", K, J) == [(0, 5, d(-6), "awarded")] and len(r.json()["result"]["scorers"]) == 1, r.text)
check("and counts in the table: 3 points and 5 goals", after == {K: before[K], J: (before[J][0] + 3, before[J][1] + 5)}, (before, after))
check("the reason says walkover", main._statuses()[main._match_key(F(K, J, d(-6)))]["reason"] == "Walkover")
check("a nonsense side is refused", add(ann, K, J, 0, 0, d(-6), walkover="both").status_code == 422)
r = add(H, K, J, 0, 5, d(-6), scorers=[{**goal[0], "team": "away"}])
check("the same score as a played game is asked about", r.status_code == 409 and "walkover" in r.json()["detail"], r.text)
check("a yes: it was played, the notice goes", add(H, K, J, 1, 2, d(-6), replace=True).status_code == 200 and shown("results", K, J) == [(1, 2, d(-6), None)], shown("results", K, J))
add(H, K, J, 9, 9, d(-6), walkover="home", replace=True)
check("the admin can enter one too", shown("results", K, J) == [(5, 0, d(-6), "awarded")])
check("deleted: the notice goes too", c.delete(f"/api/admin/results/{main._match_key(F(K, J, d(-6)))}", headers=H).status_code == 200 and shown("results", K, J) == [] and main._match_key(F(K, J, d(-6))) not in main._statuses())
wo = {**F(K, J, d(-1)), "home_score": 5, "away_score": 0, "status_info": {"status": "awarded", "reason": "Walkover"}}
art = main._rup.build(main._parse_match_date(d(-3)), [wo], [], [("PLM", "Premier League Men", [])], main._parse_match_date)
check("the round-up does not call it a thrashing", "walkover" in art["sections"][0]["sentences"][0] and art["sections"][0]["results"][0]["walkover"], art)
check("the pages for Google say it", "<b>Walkover</b>" in main._seo.matches_html([wo], main._parse_match_date, {}, True))
check("the alert says it", main.matchday_push.render({"kind": "ft", "match": {**wo, "walkover": "home"}, "score": (5, 0)})["title"].startswith("Walkover: "))
khu = {**F(J, K, d(-7)), "state": "FT", "home_score": 0, "away_score": 0}
main.cache["fixtures_results"]["results"].append(khu)
r = add(ann, J, K, 5, 0, d(-7), walkover="home")
check("when KHU has another score, whoever enters it is told", "KHU has 0-0" in r.json()["table_note"], r.text)

print("A wrong date")
mine = lambda h, a: [(r["date"], len(r["scorers"])) for r in db.load_manual_results() if (r["home_team"], r["away_team"]) == (h, a)]
khu = {**F(B, S, d(-20)), "state": "FT", "home_score": 2, "away_score": 0}
main.cache["fixtures_results"]["results"].append(khu)
before = int(row_of(B)["played"])
r = add(ann, B, S, 2, 0, d(-12, "11:00"), scorers=goal)
check("the same score on another day goes to KHU's day, and the agent is told", mine(B, S) == [(d(-20, "11:00"), 1)] and "saved under that date" in r.json()["table_note"], r.text)
check("the game shows once and is not counted again", len(shown("results", B, S)) == 1 and int(row_of(B)["played"]) == before, shown("results", B, S))
r = add(ann, B, S, 1, 0, d(-12))
check("another score on another day is refused, with KHU's date", r.status_code == 400 and "2-0" in r.json()["detail"], r.text)
check("the return game is another game", add(ann, S, B, 2, 0, d(-11), replace=True).status_code == 200)
db.delete_manual_result(main._match_key(khu))
old = {**{k: v for k, v in khu.items()}, "date": d(-30, "09:00"), "scorers": goal, "cards": [], "entered_by": "Ann"}
db.save_manual_result(old); db.save_manual_result({**old, "date": d(-31)})
check("those already saved under a wrong date move at the next refresh, once", main.put_results_on_khus_day(main.cache["fixtures_results"]) == 2 and len(mine(B, S)) == 1 and mine(B, S)[0][0][:10] == d(-20)[:10] and mine(B, S)[0][1] == 1, mine(B, S))
check("and then nothing more", main.put_results_on_khus_day(main.cache["fixtures_results"]) == 0)

print("An agent who is switched off")
def link(who, h):
    k = next(g["key"] for g in c.get("/api/admin/ground", headers=who).json()["games"] if g["home_team"] == h)
    return c.post("/api/admin/ground/link", headers=who, json={"key": k}).json()["token"]
opens = lambda t: c.get("/api/ground", headers={"x-score-key": t}).status_code
hers, his = link(ann, S), link(bob, B)
check("both links open", (opens(hers), opens(his)) == (200, 200))
r = c.post("/api/admin/agents/ann/deactivate", headers=H).json()
check("the agent and the link they made are out, the other's stays", (r["links_ended"], c.get("/api/admin/results/list", headers=ann).status_code, opens(hers) != 200, opens(his)) == (1, 401, True, 200), r)
check("what they entered stays", shown("results", S, J)[0][:2] == (0, 5) or (0, 5) in [x[:2] for x in shown("results", S, J)])

print("A tournament score")
tid = c.post("/api/admin/tournaments/save", headers=H, json={"name": "Test Cup", "status": "ongoing"}).json()["id"]
save = lambda who, **k: c.post(f"/api/admin/tournaments/{tid}/matches/save", headers=who, json={"stage": "Pool A", "home_team": K, "away_team": B, "date": "", "venue": "", **k})
mid = save(H, date=d(0)).json()["match_id"]
now_ = lambda: next((m["home_score"], m["away_score"]) for m in c.get(f"/api/tournaments/{tid}").json()["matches"])
none = [None] * 4
check("the admin's score", save(H, match_id=mid, home_score=3, away_score=1, seen=none).status_code == 200 and now_() == (3, 1))
r = save(bob, match_id=mid, seen=none)
check("a page opened before it cannot wipe it", r.status_code == 409 and "3-1" in r.json()["detail"] and now_() == (3, 1), r.text)
check("after a new look it can be corrected", save(bob, match_id=mid, home_score=3, away_score=2, seen=[3, 1, None, None]).status_code == 200 and now_() == (3, 2))
check("the same score by two people is fine", save(H, match_id=mid, home_score=3, away_score=2, seen=[3, 1]).status_code == 200)

print("The search")
found = lambda x: x in c.get("/api/search/index").text
check("a tournament is found at once", found("Test Cup"))
found("x"); pid = c.post("/api/admin/players/profile", headers=bob, json={"league_short": "PLM", "team_name": K, "player_name": "Brand Newplayer"}).json()["player_id"]
check("an agent's new player is found at once", found("Brand Newplayer"))
c.delete(f"/api/admin/players/profile/{pid}", headers=H)
check("and gone at once when the admin removes them", not found("Brand Newplayer"))

matchday_push.kenya_now = real
print(f"\n{'ALL PASSED' if not fails else 'FAILED: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
