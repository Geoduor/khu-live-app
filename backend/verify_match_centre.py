"""Match centre: parse FIH's match-centre data (shape + values of Kenya 3-4 Austria, 9 Dec 2026), link, fetch rules, endpoint."""
import os, sys, json, tempfile, logging
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main, fih_feed as ff, match_centre as mc
from fastapi.testclient import TestClient
fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()
seed = json.load(open(os.path.join(os.path.dirname(__file__), "tournaments_seed.json")))
db.import_tournaments_seed(seed["tournaments"], seed["matches"], seed.get("retired_tournament_ids"))
TID = "fih-youth-hockey5s-world-cup-2026-cairo"
c = TestClient(main.app)
KEN, AUT = "8c92c657-4727-11ef-af16-ffae7c73f6b4", "7efd645c-4727-11ef-bb99-ffae7c73f6b4"
SR = "be38c078-d2e0-11f1-92dd-29c9d4f4db16"
def ev(t, name, bib, ent, pid, clock, sub=None, success=True):
    return {"eventType": t, "eventSubType": sub, "name": name, "bib": bib, "entityId": ent, "periodId": pid, "clock": clock, "success": success}
payload = {"data": {
  "fixture": {"status": "CONFIRMED", "statusLabel": "Final", "competitors": [
     {"code": "KEN", "entityId": KEN, "name": "Kenya", "isHome": True, "score": "3"},
     {"code": "AUT", "entityId": AUT, "name": "Austria", "isHome": False, "score": "4"}]},
  "periodData": [
    {"periodId": 1, "durationMinutes": 12, "elapsedMinutesBeforePeriod": 0, "started": True, "ended": True, "labels": {"shortLabel": "Q1"},
     "teamScore": {AUT: 3, KEN: 1}, "bannerTimelineMatchEvents": [
        ev("goal", "RATHKOLB Oskar", 3, AUT, 1, "PT9M25S"), ev("goal", "FEDHA Godfrey", 3, KEN, 1, "PT7M12S"),
        ev("goal", "STEINER Fabian", 24, AUT, 1, "PT6M8S"), ev("penaltyStroke", "RATHKOLB Oskar", 3, AUT, 1, "PT3M18S", "missed", False),
        ev("goal", "BREITMEYER Leopold", 48, AUT, 1, "PT0M33S")]},
    {"periodId": 2, "durationMinutes": 12, "elapsedMinutesBeforePeriod": 12, "started": True, "ended": True, "labels": {"shortLabel": "Q2"},
     "teamScore": {AUT: 1, KEN: 2}, "bannerTimelineMatchEvents": [
        ev("goal", "KORIR Caleb", 16, KEN, 2, "PT5M14S"), ev("goal", "STEINER Fabian", 24, AUT, 2, "PT4M34S"),
        ev("goal", "MESHACH Reagan", 18, KEN, 2, "PT3M50S"), ev("greenCard", "ONYANGO Kelvine", 19, KEN, 2, "PT0M3S"),
        ev("substitution", "X", 1, KEN, 2, "PT1M0S"), ev("goal", "<script>alert(1)</script>", 9, "someone-else", 2, "PT1M0S")]}]}}
d = mc.parse(payload, "Kenya", "Austria")
check("parsed and marked final", d and d["is_final"] and d["status"] == "Final")
check("halves oriented to our home (Kenya): Q1 1-3, Q2 2-1", d["periods"] == [{"label": "Q1", "home": 1, "away": 3}, {"label": "Q2", "home": 2, "away": 1}])
times = [(e["time"], e["player"], e["kind"], e["team"]) for e in d["events"]]
check("minutes match FIH's page (clock counts down): Rathkolb 02:35, Fedha 04:48, Korir 18:46, Onyango 23:57",
      ("02:35", "RATHKOLB Oskar", "goal", "away") in times and ("04:48", "FEDHA Godfrey", "goal", "home") in times
      and ("18:46", "KORIR Caleb", "goal", "home") in times and ("23:57", "ONYANGO Kelvine", "green", "home") in times)
check("missed penalty stroke kept as stroke_missed (08:42)", ("08:42", "RATHKOLB Oskar", "stroke_missed", "away") in times)
check("in time order", [e["time"] for e in d["events"]] == sorted(e["time"] for e in d["events"]))
check("7 goals total (3 Kenya, 4 Austria)", sum(1 for e in d["events"] if e["kind"] == "goal" and e["team"] == "home") == 3 and sum(1 for e in d["events"] if e["kind"] == "goal" and e["team"] == "away") == 4)
check("unknown event types and other teams' events dropped", not any("script" in e["player"] or e["player"] == "X" for e in d["events"]))
check("works when our home/away is the other way round", mc.parse(payload, "Austria", "Kenya")["periods"][0] == {"label": "Q1", "home": 3, "away": 1})
check("refuses data for a different pair of teams", mc.parse(payload, "Kenya", "Iran") is None)
check("junk payloads are ignored", mc.parse({"data": "x"}, "Kenya", "Austria") is None and mc.parse(None, "Kenya", "Austria") is None)
long = json.loads(json.dumps(payload)); long["data"]["periodData"][0]["bannerTimelineMatchEvents"][0]["name"] = "A" * 500 + "\x00<b>"
check("names cut to 60 plain characters", len(mc.parse(long, "Kenya", "Austria")["events"][0]["player"]) == 60)

# feed links our game to the match-centre id, then the job fetches it
W, M = "FIH Youth Hockey5s World Cup 2026 (W)", "FIH Youth Hockey5s World Cup 2026 (M)"
item = {"series_name": M, "gender": "M", "pool": "Pool C", "event_state": "R", "event_status": "Match Completed", "sr_game_id": SR,
        "participants": [{"name": "Kenya", "value": "3"}, {"name": "Austria", "value": "4"}]}
bad = dict(item, sr_game_id="../../etc/passwd", participants=[{"name": "Egypt", "value": "1"}, {"name": "Iran", "value": "1"}])
ff.sync(ff.parse_feed({"matches": [item, bad]}, "Youth Hockey5s World Cup 2026"), TID, db.load_tournament_matches, db.save_tournament_match, link=db.link_match_detail)
links = db.load_match_detail_links()
check("feed linked Kenya v Austria to its match-centre id (and ignored a junk id)", len(links) == 1 and links[0]["sr_id"] == SR)
calls = []
mc.fetch = lambda sr: (calls.append(sr), payload)[1]
mc.run_once(db)
mid = links[0]["match_id"]
check("finished game fetched once and saved as final", calls == [SR] and db.load_match_detail(mid)["final"] is True)
mc.run_once(db)
check("final game not fetched again", calls == [SR])
r = c.get(f"/api/tournaments/{TID}/match/{mid}").json()
check("public endpoint returns scorers", r["details"] and any(e["player"] == "KORIR Caleb" for e in r["details"]["events"]))
check("unknown game -> 404", c.get(f"/api/tournaments/{TID}/match/nope").status_code == 404)
check("game from another tournament -> 404", c.get(f"/api/tournaments/other/match/{mid}").status_code == 404)
check("game without data -> details null", c.get(f"/api/tournaments/{TID}/match/{db.load_tournament_matches(TID)[0]['match_id']}").json()["details"] is None)
def boom(sr): raise ConnectionError("down")
mc.fetch = boom
db.save_match_detail(mid, {"status": "x", "periods": [], "events": []}, False)
before = db.load_match_detail(mid)
mc.run_once(db)
check("source down: error recorded, saved data kept", "down" in mc.STATUS["last_error"] and db.load_match_detail(mid)["status"] == before["status"])
check("status needs admin", c.get("/api/admin/match-centre/status").status_code == 401)
db.delete_tournament_match(mid)
check("deleting the game deletes its match centre", not db.load_match_detail_links())
print("\nRESULT:", "all checks passed" if not fails else f"{len(fails)} FAILURE(S): {fails}")
sys.exit(1 if fails else 0)
