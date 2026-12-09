"""FIH feed: parsing the real feed shape, finals, live scores, knockouts, manual-wins, hostile data, endpoints."""
import os, sys, json, tempfile, logging, time
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main, fih_feed as ff, tournament_ingest as ti
from fastapi.testclient import TestClient
fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()
seed = json.load(open(os.path.join(os.path.dirname(__file__), "tournaments_seed.json")))
db.import_tournaments_seed(seed["tournaments"], seed["matches"], seed.get("retired_tournament_ids"))
TID = "fih-youth-hockey5s-world-cup-2026-cairo"
H = {"x-admin-token": "tok-123"}
c = TestClient(main.app)

def item(gid, series, g, pool, state, status, start, a, asn, av, b, bsn, bv, stage=""):
    return {"game_id": gid, "series_name": series, "gender": g, "pool": pool, "event_stage": stage, "event_state": state,
            "event_status": status, "start_date": start, "participants": [
                {"name": a, "short_name": asn, "value": av, "is_home": "0"}, {"name": b, "short_name": bsn, "value": bv, "is_home": "1"}]}
W, M = "FIH Youth Hockey5s World Cup 2026 (W)", "FIH Youth Hockey5s World Cup 2026 (M)"
# The six real results from the feed on 9 Dec 2026 (values exactly as FIH sent them), plus others.
feed = {"matches": [
    item("23437", W, "F", "Pool A", "R", "Match Completed", "2026-12-09T12:00+05:30", "India", "IND", "4", "Brazil", "BRA", "3"),
    item("23441", W, "F", "Pool A", "R", "Match Completed", "2026-12-09T12:40+05:30", "Egypt", "EGY", "1", "Kazakhstan", "KAZ", "2"),
    item("23467", M, "M", "Pool A", "R", "Match Completed", "2026-12-09T14:00+05:30", "Nigeria", "NGR", "9", "Uruguay", "URU", "0"),
    item("23468", M, "M", "Pool A", "R", "Match Completed", "2026-12-09T13:20+05:30", "Poland", "POL", "4", "South Africa", "RSA", "3"),
    item("23443", W, "F", "Pool B", "R", "Match Completed", "2026-12-09T14:40+05:30", "Poland", "POL", "4", "Kenya", "KEN", "4"),
    item("23445", W, "F", "Pool B", "R", "Match Completed", "2026-12-09T15:20+05:30", "Ukraine", "UKR", "10", "Iran", "IRI", "0"),
    item("23470", M, "M", "Pool B", "L", "In Progress", "2026-12-09T15:30+05:30", "India", "IND", "2", "Bangladesh", "BAN", "1"),
    item("23480", M, "M", "Pool C", "U", "Yet to begin", "2026-12-09T20:20+05:30", "Kenya", "KEN", "", "Austria", "AUT", ""),
    item("23599", M, "M", "", "U", "Yet to begin", "2026-12-12T15:00+05:30", "Kenya", "KEN", "", "Nigeria", "NGR", "", stage="Semi-final"),
    item("1", "2026 Hockey 5s Pan American Cup - Men", "M", "", "R", "Match Completed", "2026-12-07T02:30+05:30", "Curacao", "CUW", "4", "Mexico", "MEX", "7"),
    item("x", W, "F", "Pool B", "R", "Match Completed", "", "<script>", "KEN", "3", "Poland", "POL", "1"),
    item("y", W, "F", "Pool B", "R", "Match Completed", "", "Iran", "IRI", "100", "Kenya", "KEN", "0"),
    item("z", W, "F", "Pool B", "R", "Match Completed", "", "Iran", "IRI", "-1", "Kenya", "KEN", "0"),
    "garbage", {"participants": "nope", "series_name": W},
]}
rows = ff.parse_feed(feed, "Youth Hockey5s World Cup 2026")
check("only Youth Hockey5s items parsed (Pan Am ignored, junk skipped)", all("Curacao" not in (r["home"], r["away"]) for r in rows) and len(rows) == 12)
check("states read: final / live / upcoming", [r["state"] for r in rows[:8]] == ["final"] * 6 + ["live", "upcoming"])
check("start time converted to Nairobi time (12:00 IST -> 09:30 EAT)", rows[0]["date"] == "2026-12-09 09:30")
check("bad scores (100, -1) become no score", rows[10]["home_score"] is None and rows[11]["home_score"] is None)

# A person already pasted one of them with a DIFFERENT score -> must win.
c.post(f"/api/admin/tournaments/{TID}/paste-results", headers=H, json={"apply": True, "text": "Women\nUkraine 9-0 Iran"})
res = ff.sync(rows, TID, db.load_tournament_matches, db.save_tournament_match)
g = {(m["stage"], frozenset((m["home_team"], m["away_team"]))): m for m in db.load_tournament_matches(TID)}
get = lambda st, a, b: g[(st, frozenset((a, b)))]
k = get("Women – Pool B", "Kenya", "Poland")
check("Kenya Women 4-4 Poland saved from FIH", (k["home_score"], k["away_score"]) == (4, 4) and k["entered_by"] == "fih-feed")
ng = get("Men – Pool A", "Nigeria", "Uruguay")
check("Nigeria 9-0 Uruguay saved", (ng["home_score"], ng["away_score"]) == (9, 0))
pr = get("Men – Pool A", "Poland", "South Africa")
check("Poland 4-3 South Africa oriented to our home/away", (pr["home_score"], pr["away_score"]) == (4, 3))
ui = get("Women – Pool B", "Ukraine", "Iran")
uk = ui["home_score"] if ui["home_team"] == "Ukraine" else ui["away_score"]
check("manual 9-0 NOT overwritten by FIH's 10-0", uk == 9 and ui["entered_by"] == "Admin")
check("the refusal is reported for the admin", any("Ukraine" in x for x in res["conflicts"]))
check("6 results considered, 5 saved", res["saved"] == 5)
ib = get("Men – Pool B", "India", "Bangladesh")
check("live game NOT saved as a result", ib["home_score"] is None)
lv = ff.live_for(ib["match_id"])
check("live score kept in memory, oriented (Bangladesh v India -> 1-2)", lv and (lv["home_score"], lv["away_score"]) == ((1, 2) if ib["home_team"] == "Bangladesh" else (2, 1)))
check("junk team name never falls back to its code (no fake Kenya 3-1)", (k["home_score"], k["away_score"]) == (4, 4))
check("hostile / bad rows saved nothing", not any(m["home_team"] == "<script>" for m in db.load_tournament_matches(TID)))
semi = [m for m in db.load_tournament_matches(TID) if m["stage"] == "Men – Semi-final"]
check("playoff game added from FIH (Men – Semi-final, Kenya v Nigeria, 18:30 EAT)", len(semi) == 1 and semi[0]["date"] == "2026-12-12 12:30" and semi[0]["home_score"] is None)
check("Kenya v Nigeria pool game untouched by the semi-final", all(m["home_score"] is None for m in db.load_tournament_matches(TID) if m["stage"] == "Men – Pool C"))

# second run: idempotent; then the live game finishes
res2 = ff.sync(rows, TID, db.load_tournament_matches, db.save_tournament_match)
check("second run saves/adds nothing new", res2["saved"] == 0 and res2["added"] == 0)
fin = dict(feed["matches"][6]); fin.update(event_state="R", event_status="Match Completed")
fin["participants"] = [dict(fin["participants"][0], value="3"), dict(fin["participants"][1], value="1")]
ff.sync(ff.parse_feed({"matches": [fin]}, "Youth Hockey5s World Cup 2026"), TID, db.load_tournament_matches, db.save_tournament_match)
ib2 = get("Men – Pool B", "India", "Bangladesh"); ib2 = next(m for m in db.load_tournament_matches(TID) if m["match_id"] == ib["match_id"])
check("when FIH says finished, the result is saved and LIVE cleared", ib2["home_score"] is not None and ff.live_for(ib["match_id"]) is None)
# FIH corrects its own earlier result -> allowed; manual still protected
corr = dict(feed["matches"][2]); corr["participants"] = [dict(corr["participants"][0], value="8"), dict(corr["participants"][1], value="0")]
ff.sync(ff.parse_feed({"matches": [corr]}, "Youth Hockey5s World Cup 2026"), TID, db.load_tournament_matches, db.save_tournament_match)
check("FIH can correct its own result (9-0 -> 8-0)", next(m for m in db.load_tournament_matches(TID) if m["match_id"] == ng["match_id"])["home_score"] == 8)
# stale live expires
ff.LIVE["zzz"] = {"home_score": 1, "away_score": 0, "status": "Live", "at": time.time() - 3600}
check("live scores expire after 15 minutes without news", ff.live_for("zzz") is None)

# A game FIH stops calling live (any reason) stops being LIVE here on the very next poll.
lv_row = item("23490", M, "M", "Pool C", "L", "In Progress", "2026-12-09T22:20+05:30", "Egypt", "EGY", "1", "Iran", "IRI", "0")
ff.sync(ff.parse_feed({"matches": [lv_row]}, "Youth Hockey5s World Cup 2026"), TID, db.load_tournament_matches, db.save_tournament_match)
ei = next(m for m in db.load_tournament_matches(TID) if m["stage"] == "Men – Pool C" and {m["home_team"], m["away_team"]} == {"Egypt", "Iran"})
check("Egypt v Iran shows LIVE", ff.live_for(ei["match_id"]) is not None)
ff.sync([], TID, db.load_tournament_matches, db.save_tournament_match)
check("next poll without it: LIVE cleared at once (no 15-minute wait)", ff.live_for(ei["match_id"]) is None)
ab = dict(lv_row, event_state="X", event_status="Abandoned")
ff.sync(ff.parse_feed({"matches": [lv_row]}, "Youth Hockey5s World Cup 2026"), TID, db.load_tournament_matches, db.save_tournament_match)
ff.sync(ff.parse_feed({"matches": [ab]}, "Youth Hockey5s World Cup 2026"), TID, db.load_tournament_matches, db.save_tournament_match)
check("abandoned game: not LIVE and no result saved", ff.live_for(ei["match_id"]) is None and next(m for m in db.load_tournament_matches(TID) if m["match_id"] == ei["match_id"])["home_score"] is None)
ft = dict(lv_row, event_state="", event_status="Full Time")
ff.sync(ff.parse_feed({"matches": [ft]}, "Youth Hockey5s World Cup 2026"), TID, db.load_tournament_matches, db.save_tournament_match)
check("'Full Time' wording counts as finished and is saved", next(m for m in db.load_tournament_matches(TID) if m["match_id"] == ei["match_id"])["home_score"] is not None)
check("server checks FIH every 20 s", main.scheduler.get_job("fih_feed").trigger.interval.total_seconds() == 20)

# endpoints
ff.LIVE[semi[0]["match_id"]] = {"home_score": 1, "away_score": 1, "status": "In Progress", "at": time.time()}
det = c.get(f"/api/tournaments/{TID}").json()
check("public detail shows live score + live_count", det["live_count"] >= 1 and any(m.get("live") for m in det["matches"]))
check("finished games never carry a live block", all(not m.get("live") for m in det["matches"] if m.get("home_score") is not None))
check("status needs admin", c.get("/api/admin/fih-feed/status").status_code == 401 and c.get("/api/admin/fih-feed/status", headers=H).status_code == 200)
check("run-now needs admin", c.post("/api/admin/fih-feed/run").status_code == 401)
ff.fetch = lambda url: feed
r = c.post("/api/admin/fih-feed/run", headers=H).json()
check("run-now works (feed stubbed)", r["last_error"] == "" and r["seen"] == 12)
def boom(url): raise ConnectionError("FIH down")
ff.fetch = boom
before = [(m["match_id"], m["home_score"]) for m in db.load_tournament_matches(TID)]
r = c.post("/api/admin/fih-feed/run", headers=H).json()
check("FIH down: error recorded, nothing changed", "FIH down" in r["last_error"] and before == [(m["match_id"], m["home_score"]) for m in db.load_tournament_matches(TID)])
check("only fih.hockey addresses are ever fetched", all(u.startswith("https://www.fih.hockey/") for u in ff.FEED_URLS))
from datetime import datetime
check("polling window: not before 08:00 EAT, not outside tournament dates",
      ff.in_window(db.get_tournament, datetime(2026, 12, 9, 7, 0, tzinfo=ff.EAT)) == [] and ff.in_window(db.get_tournament, datetime(2026, 12, 20, 12, 0, tzinfo=ff.EAT)) == []
      and ff.in_window(db.get_tournament, datetime(2026, 12, 9, 12, 0, tzinfo=ff.EAT)) == [TID])
print("\nRESULT:", "all checks passed" if not fails else f"{len(fails)} FAILURE(S): {fails}")
sys.exit(1 if fails else 0)
