"""Pasted/feed tournament results: parsing, matching, 'manual wins', safety, auth."""
import os, sys, json, tempfile, logging
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main, tournament_ingest as ti
from fastapi.testclient import TestClient
fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()
seed = json.load(open(os.path.join(os.path.dirname(__file__), "tournaments_seed.json")))
TID = "fih-youth-hockey5s-world-cup-2026-cairo"
db.import_tournaments_seed(seed["tournaments"], seed["matches"], seed.get("retired_tournament_ids"))
H = {"x-admin-token": "tok-123"}
c = TestClient(main.app)
URL = f"/api/admin/tournaments/{TID}/paste-results"
post = lambda text, apply=False, **kw: c.post(URL, headers=H, json={"text": text, "apply": apply, **kw})
games = lambda: {m["match_id"]: m for m in db.load_tournament_matches(TID)}

# --- names
check("aliases: RSA / IR Iran / south africa", ti.normalize_team("RSA") == "South Africa" and ti.normalize_team("IR Iran") == "Iran" and ti.normalize_team(" south  africa ") == "South Africa")
check("FIH uses NGR for Nigeria", ti.normalize_team("NGR") == "Nigeria")
check("unknown team -> None", ti.normalize_team("Atlantis") is None and ti.normalize_team("") is None)
# --- parsing
rows, probs = ti.parse_pasted("Women\nKenya 3-1 Poland\nMen\nKenya 2 – 2 Austria\nrubbish line\nIran 1:0 Kenya (Women)")
check("parses 3 games, flags 1 unreadable", len(rows) == 3 and len(probs) == 1)
check("section + inline tag set the gender", [r["gender"] for r in rows] == ["Women", "Men", "Women"])
# --- auth
check("no token -> 401", c.post(URL, json={"text": "x"}).status_code == 401)
check("wrong token -> 401", c.post(URL, headers={"x-admin-token": "nope"}, json={"text": "x"}).status_code == 401)
check("unknown tournament -> 404", c.post("/api/admin/tournaments/nope/paste-results", headers=H, json={"text": "x"}).status_code == 404)
check("oversized text -> 422", post("a" * 7000).status_code == 422)
# --- preview does not save
r = post("Women\nKenya 3-1 Poland\nMen\nKenya 2-2 Austria").json()
check("preview: 2 would save, none saved", r["would_save"] == 2 and r["saved"] == 0 and not any(m["home_score"] is not None for m in games().values()))
# --- apply orients scores to OUR home/away (Kenya is home in both here, so also test a flipped one)
r = post("Women\nKenya 3-1 Poland\nMen\nKenya 2-2 Austria", apply=True).json()
g = {(m["stage"], m["home_team"], m["away_team"]): (m["home_score"], m["away_score"], m["entered_by"]) for m in games().values() if m["home_score"] is not None}
check("saved both with the right scores", g.get(("Women – Pool B", "Kenya", "Poland"))[:2] == (3, 1) and g.get(("Men – Pool C", "Kenya", "Austria"))[:2] == (2, 2))
check("attributed to the writer", g[("Women – Pool B", "Kenya", "Poland")][2] == "Admin")
flip = next(m for m in games().values() if m["stage"] == "Men – Pool A" and m["home_team"] == "Poland" and m["away_team"] == "South Africa")
post("Men\nSouth Africa 4-0 Poland", apply=True)
f2 = games()[flip["match_id"]]
check("score flipped to our order (Poland 0 - 4 South Africa)", (f2["home_score"], f2["away_score"]) == (0, 4))
# --- manual wins
r = post("Women\nKenya 0-5 Poland", apply=True).json()
check("existing score is never overwritten", r["saved"] == 0 and r["report"][0]["status"] == "conflict")
check("score unchanged in the database", next(m for m in games().values() if m["stage"] == "Women – Pool B" and "Kenya" in (m["home_team"], m["away_team"]) and "Poland" in (m["home_team"], m["away_team"]))["home_score"] == 3)
r = post("Women\nKenya 3-1 Poland").json()
check("same score again -> 'same', nothing to do", r["report"][0]["status"] == "same" and r["would_save"] == 0)
# --- ambiguity & unknowns (Iran v Kenya is in both Men C and Women B)
r = post("Iran 1-0 Kenya").json()
check("ambiguous pair without Men/Women is refused", r["report"][0]["status"] == "ambiguous" and r["would_save"] == 0)
r = post("Women\nIran 1-0 Kenya").json()
check("same line works once Women is given", r["would_save"] == 1)
check("unknown team reported, not created", post("Kenya 1-0 Atlantis").json()["report"][0]["status"] == "unknown_team")
check("pair that isn't scheduled reported", post("Women\nKenya 1-0 Brazil").json()["report"][0]["status"] == "no_game")
before = len(games())
post("Women\nKenya 1-0 Brazil\nKenya 1-0 Atlantis", apply=True)
check("never adds games or teams", len(games()) == before)
# --- bad scores
check("score over 99 refused", ti.plan_updates([{"home": "Kenya", "away": "Poland", "home_score": 100, "away_score": 0, "gender": "Women"}], list(games().values()))[0][0]["status"] == "bad_score")
check("non-integer score refused", ti.plan_updates([{"home": "Kenya", "away": "Poland", "home_score": "3", "away_score": 0, "gender": "Women"}], list(games().values()))[0][0]["status"] == "bad_score")
# --- hostile text stays text
r = post("<script>alert(1)</script> 3-1 <img src=x onerror=alert(1)>", apply=True).json()
check("markup in a line is just an unknown team", r["saved"] == 0 and r["report"][0]["status"] == "unknown_team")
# --- feed source may refresh only its own earlier write
fm = next(m for m in games().values() if m["stage"] == "Men – Pool B" and not m["home_score"] and m["home_score"] is None)
rowsF = [{"home": fm["home_team"], "away": fm["away_team"], "home_score": 1, "away_score": 0, "gender": "Men"}]
rep, ups = ti.plan_updates(rowsF, list(games().values()), source="feed"); ti.apply_updates(ups, "fih-feed", db.save_tournament_match)
rowsF[0]["home_score"] = 2
rep2, ups2 = ti.plan_updates(rowsF, list(games().values()), source="feed")
check("feed can correct its own earlier score", rep2[0]["status"] == "apply")
rep3, _ = ti.plan_updates([{"home": "Kenya", "away": "Poland", "home_score": 9, "away_score": 9, "gender": "Women"}], list(games().values()), source="feed")
check("feed can NOT touch a manual score", rep3[0]["status"] == "conflict")
# --- the group table picks it up
det = c.get(f"/api/tournaments/{TID}").json()
tab = {x["group"]: {r["team"]: r for r in x["rows"]} for x in det["group_tables"]}
check("Women Pool B table: Kenya 3 pts after 3-1 over Poland", tab["Women Pool B"]["Kenya"]["points"] >= 3 and tab["Women Pool B"]["Poland"]["lost"] == 1)
# --- agents can paste too (the agent portal's Tournament tab uses this)
db.create_agent("pastie", "a-long-password-1", "Pastie")
AH = {"x-agent-token": db.create_agent_session("pastie")}
open_game = next(m for m in games().values() if m["home_score"] is None and " – " in (m.get("stage") or ""))
gender = open_game["stage"].split(" – ")[0].strip()
line = f"{open_game['home_team']} 4-2 {open_game['away_team']} ({gender})"
r = c.post(URL, headers=AH, json={"text": line, "apply": False})
check("agent: preview works and saves nothing", r.status_code == 200 and r.json()["would_save"] == 1 and games()[open_game["match_id"]]["home_score"] is None)
r = c.post(URL, headers=AH, json={"text": line, "apply": True})
g = games()[open_game["match_id"]]
check("agent: save fills the score and records who entered it", r.status_code == 200 and r.json()["saved"] == 1
      and (g["home_score"], g["away_score"]) == (4, 2) and g.get("entered_by") == "Pastie")
db.set_agent_active("pastie", False)
check("deactivated agent -> 401", c.post(URL, headers=AH, json={"text": line}).status_code == 401)
r = post("Kenya 1-0 " + "Z" * 3000).json()
check("echoed unknown name is cut short", len(r["report"][0]["why"]) < 120)
codes = [post("Kenya 1-0 Poland").status_code for _ in range(32)]
check("paste is rate limited (429 after 30/min)", 429 in codes)
# --- shoot-outs: FIH's "CHN 4 – 4 IND (SO: 1-3)"
so = {"match_id": "so-test", "tournament_id": TID, "stage": "Women – SF", "group_name": "", "home_team": "China",
      "away_team": "India", "home_score": 4, "away_score": 4, "home_so": 1, "away_so": 3, "date": "2026-12-11 12:50", "entered_by": "Admin"}
db.save_tournament_match(so)
g = games()["so-test"]
check("shoot-out: saved and loaded with a level score", (g["home_score"], g["away_score"], g["home_so"], g["away_so"]) == (4, 4, 1, 3))
db.save_tournament_match({k: v for k, v in so.items() if k not in ("home_so", "away_so")} | {"venue": "Cairo"})
g = games()["so-test"]
check("shoot-out: a save without it (same score) keeps it", (g["home_so"], g["away_so"]) == (1, 3) and g["venue"] == "Cairo")
db.save_tournament_match({**g, "home_score": 5, "away_score": 4})
g = games()["so-test"]
check("shoot-out: a new score clears it, even if the old one is passed along", (g["home_score"], g["home_so"], g["away_so"]) == (5, None, None))
for bad in ({"home_so": 3, "away_so": 3}, {"home_so": -1, "away_so": 2}, {"home_so": "2", "away_so": 1}, {"home_so": True, "away_so": 0}):
    db.save_tournament_match({**so, **bad, "home_score": 2, "away_score": 2})
    g = games()["so-test"]
    if (g["home_so"], g["away_so"]) != (None, None):
        break
check("shoot-out: level or bad shoot-out scores are not stored", (g["home_so"], g["away_so"]) == (None, None))
db.save_tournament_match({**so, "home_score": 3, "away_score": 1})
check("shoot-out: never stored for a game with a winner", (games()["so-test"]["home_so"], games()["so-test"]["away_so"]) == (None, None))
db.save_tournament_match(so)
pub = c.get(f"/api/tournaments/{TID}").json()
row = next((m for m in pub["matches"] if m["match_id"] == "so-test"), {})
check("shoot-out: in the public tournament payload", (row.get("home_so"), row.get("away_so")) == (1, 3))
db.delete_tournament_match("so-test")

# --- club tournaments (Gesoko): paste by club name, and shoot-outs from the paste box and the score editor
CT = "club-cup-test"
db.save_tournament({"id": CT, "name": "Club Cup", "start_date": "2026-12-19", "end_date": "2026-12-20", "venue": "Kisumu Simba", "description": "", "status": "upcoming"})
def club(no, home, away, stage="Men – QF", hs=None, as_=None, by="Fixtures sheet"):
    db.save_tournament_match({"match_id": f"cc-m{no}", "tournament_id": CT, "stage": stage, "group_name": "", "home_team": home, "away_team": away,
                              "home_score": hs, "away_score": as_, "date": "2026-12-20 11:40", "venue": "Kisumu Simba", "entered_by": by})
club(81, "BMF", "HEHA"); club(82, "AU", "Fishers", hs=1, as_=1, by="sheet-feed"); club(83, "Chai-Na", "Maseno"); club(84, "K-KAS", "Gorilla")
cg = lambda: {m["match_id"]: m for m in db.load_tournament_matches(CT)}
CURL = f"/api/admin/tournaments/{CT}/paste-results"
main._rate_hits.clear()   # the rate-limit check above used up this minute's pastes
db.create_agent("scorer2", "a-long-password-2", "Scorer Two")   # the first test agent was switched off above
AH = {"x-agent-token": db.create_agent_session("scorer2")}
r = c.post(CURL, headers=AH, json={"text": "BMF HC 2-2 Heha (4-3)\nFishers 1-1 AU (SO 5-4)\nChai-Na 3-1 Maseno\nK-KAS 1-1 Gorilla (2-2)", "apply": True})
g = cg()
check("paste: club names match the tournament's own teams ('BMF HC', 'Heha')", r.status_code == 200 and g["cc-m81"]["home_score"] == 2)
check("paste: shoot-out saved with a level score, in our home/away order", (g["cc-m81"]["home_so"], g["cc-m81"]["away_so"]) == (4, 3))
check("paste: shoot-out added to a level game the sheet already scored, turned to our order", (g["cc-m82"]["home_score"], g["cc-m82"]["home_so"], g["cc-m82"]["away_so"]) == (1, 4, 5))
check("paste: a plain club result still saves", (g["cc-m83"]["home_score"], g["cc-m83"]["away_score"]) == (3, 1))
check("paste: a level shoot-out is refused", g["cc-m84"]["home_score"] is None and any("winner" in (x.get("why") or "") or "different" in (x.get("why") or "") for x in r.json()["report"]))
check("paste: an unknown club is still refused", ti.plan_updates(ti.parse_pasted("Atlantis 1-0 BMF")[0], list(cg().values()))[0][0]["status"] == "unknown_team")
SURL = f"/api/admin/tournaments/{CT}/matches/save"
body = {"match_id": "cc-m84", "stage": "Men – QF", "home_team": "K-KAS", "away_team": "Gorilla", "home_score": 0, "away_score": 0, "home_so": 3, "away_so": 4}
r = c.post(SURL, headers=AH, json=body)
check("score editor (agent): level game saved with its shoot-out", r.status_code == 200 and (cg()["cc-m84"]["home_so"], cg()["cc-m84"]["away_so"]) == (3, 4))
r = c.post(SURL, headers=AH, json={**body, "home_score": 2, "away_score": 1})
check("score editor: shoot-out with a winner in normal time is refused", r.status_code == 400 and "level" in r.json()["detail"])
r = c.post(SURL, headers=AH, json={**body, "home_so": 3, "away_so": 3})
check("score editor: a level shoot-out is refused", r.status_code == 400)
r = c.post(SURL, headers=AH, json={**body, "away_so": None})
check("score editor: only one shoot-out number is refused", r.status_code == 400)
r = c.post(SURL, headers=H, json={**body, "home_so": 5, "away_so": 4})
check("score editor (admin): shoot-out corrected", r.status_code == 200 and (cg()["cc-m84"]["home_so"], cg()["cc-m84"]["away_so"]) == (5, 4))
pub = {m["match_id"]: m for m in c.get(f"/api/tournaments/{CT}").json()["matches"]}
check("shoot-out shows in the public payload for the club game", (pub["cc-m84"].get("home_so"), pub["cc-m84"].get("away_so")) == (5, 4))

print("\nRESULT:", "all checks passed" if not fails else f"{len(fails)} FAILURE(S): {fails}")
sys.exit(1 if fails else 0)
