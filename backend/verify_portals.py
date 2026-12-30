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
