"""Sheet feed: results from the organisers' Google Sheet (Gesoko 2026 layout), name matching,
manual-wins, knockout slots, hostile input, config, endpoints."""
import os, sys, tempfile, logging
from datetime import datetime
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main, sheet_feed as sf, tournaments as tn
from fastapi.testclient import TestClient
fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()
TID = "gesoko-test-2026"
db.save_tournament({"id": TID, "name": "Gesoko test", "start_date": "2026-12-19", "end_date": "2026-12-20", "venue": "Kisumu"})

# A slice of the real Gesoko fixtures, as saved on KHU Live (numbers, stages, team spellings).
G = [  # no, stage, home, away
    (1, "Men – Pool C", "AU", "Siaya Wazee"), (2, "Men – Pool A", "Basongo", "BMF"),
    (3, "Men – Pool B", "Chai-Na", "Kisumu Veterans"), (4, "Women – Pool A", "Ng'iya", "MMUST"),
    (5, "Men – Pool D", "MMUST", "Veterans Academy"), (6, "Men – Pool C", "The Boys", "Machindye HC"),
    (13, "Exhibition – Kids", "Mutumbu Development Girls", "Mutumbu Development Boys"),
    (18, "Men – Pool C", "Fishers", "HEHA"), (67, "Men – Pool C", "HEHA", "Fishers"),
    (73, "Exhibition – Kids", "Mutumbu Development Girls", "Mutumbu Development Boys"),
    (20, "Women – Pool B", "Tunza KE", "Gorilla"), (21, "Women – Pool B", "Tunza USA", "Legends"),
    (81, "Men – Quarter-final", "1st Pool A", "2nd Pool C"), (87, "Men – Semi-final", "Winner QF1", "Winner QF2"),
    (85, "Women – Semi-final", "1st Pool A", "2nd Pool B"),
]
for no, st, h, a in G:
    db.save_tournament_match({"match_id": f"gesoko-2026-m{no:02d}", "tournament_id": TID, "stage": st, "group_name": "",
                              "home_team": h, "away_team": a, "home_score": None, "away_score": None,
                              "date": "2026-12-19 09:00", "venue": "Pitch 1", "entered_by": "Fixtures sheet"})
games = lambda: {m["match_id"]: m for m in db.load_tournament_matches(TID)}
g = lambda no: games()[f"gesoko-2026-m{no:02d}"]

print("Sheet links")
check("edit link -> CSV export with tab", sf.csv_url("https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit#gid=12345")
      == "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/export?format=csv&gid=12345")
check("publish-to-web link -> CSV", (sf.csv_url("https://docs.google.com/spreadsheets/d/e/2PACX-1vQabcdefghijklmnopqrstuvwxyz/pubhtml") or "").endswith("/pub?output=csv"))
check("http, other hosts and look-alikes refused", all(sf.csv_url(u) is None for u in [
    "http://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit",
    "https://docs.google.com.evil.io/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit",
    "https://evil.io/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit", "javascript:alert(1)", "", None]))
check("bad gid ignored", "gid" not in sf.csv_url("https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit#gid=1;drop"))
f = sf.feeds(f"{TID}=https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit\nBAD ID=https://docs.google.com/x;"
             "other-cup=https://evil.io/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit")
check("SHEET_FEEDS: good entry kept, bad id and bad host dropped", list(f) == [TID])
check("no SHEET_FEEDS -> nothing to do", sf.feeds("") == {} and sf.run_once(db, env="") == {})

print("Team names")
men = sorted({h for _, st, h, a in G if st.startswith("Men")} | {a for _, st, h, a in G if st.startswith("Men")})
men = [t for t in men if not sf.is_slot(t)]
for raw, want in [("Bosongo", "Basongo"), ("Heha", "HEHA"), ("BMF HC", "BMF"), ("Chai_Na", "Chai-Na"),
                  ("Kisumu Vets", "Kisumu Veterans"), ("Vets Academy", "Veterans Academy"), ("Machindye", "Machindye HC"),
                  ("the boys", "The Boys"), ("A.U.", "AU"), ("Siaya wazee", "Siaya Wazee")]:
    check(f"'{raw}' -> {want}", sf.resolve(raw, men) == want)
check("unknown team -> no match", sf.resolve("Kenya Police", men) is None and sf.resolve("", men) is None)
check("slots are not teams", all(sf.is_slot(s) for s in ["Winner QF1", "1st Pool A", "2nd Pool C", "TBC", "Loser SF2"])
      and not any(sf.is_slot(s) for s in ["HEHA", "The Boys", "Basongo"]))
women = ["Tunza KE", "Tunza USA", "Gorilla", "Legends", "Ng'iya", "MMUST"]
check("'Ngiya' -> Ng'iya", sf.resolve("Ngiya", women) == "Ng'iya")
check("'Tunza' alone is ambiguous -> no match", sf.resolve("Tunza", women) is None)
kids = ["Mutumbu Development Girls", "Mutumbu Development Boys"]
check("kids teams kept apart (Dev Girls / Dev Boys)", sf.resolve("Mutumbu Dev Girls", kids) == kids[0] and sf.resolve("Mutumbu Dev Boys", kids) == kids[1])

print("Reading the sheet")
header_rows = "GESOKO MEMORIAL HOCKEY TOURNAMENT 4TH EDITION,,,,,,,,,\nNo.,Day,Time,Pitch,Stage,Category,Team A,Team B,Score A,Score B\n"
csv_two = header_rows + "\n".join([
    "1,Day 1,9:00-9:15,Pitch 1,Pool,Men C,AU,Siaya wazee,2,1",
    "2,Day 1,9:00-9:15,Pitch 2,Pool,Men A,Bosongo,BMF HC,0,0",
    "3,Day 1,9:20-9:35,Pitch 1,Pool,Men B,Kisumu Vets,Chai_Na,3,1",     # sheet has the teams the other way round
    "4,Day 1,9:20-9:35,Pitch 2,Pool,Ladies A,Ngiya,MMUST,,",             # not played yet
    "5,Day 1,9:40,Pitch 1,Pool,Men D,MMUST,Vets Academy,two,1",           # junk score
    "6,Day 1,10:00,Pitch 1,Pool,Men C,The Boys,Machindye,100,0",         # out of range
    "18,Day 1,10:00,Pitch 2,Pool,Men C,Fishers,Heha,1,1",
    "67,Day 1,18:20,Pitch 1,Pool,Men C,Heha,Fishers,4,2",
    "13,Day 1,11:00,Pitch 1,Exhibition,Kids,Mutumbu Dev Girls,Mutumbu Dev Boys,1,0",
    "20,Day 1,11:00,Pitch 2,Pool,Ladies B,Tunza KE,Gorilla,=IMPORTRANGE(\"x\"),1",
])
rows, probs = sf.parse_csv(csv_two)
check("title row skipped, header found, 10 games read", len(rows) == 10 and rows[0]["no"] == 1)
check("two score columns read", (rows[0]["home_score"], rows[0]["away_score"]) == (2, 1))
check("empty score = not played", rows[3]["home_score"] is None)
check("junk and out-of-range scores become no score, and are reported",
      rows[4]["home_score"] is None and rows[5]["home_score"] is None and any("Game 5" in p for p in probs) and any("Game 6" in p for p in probs))
check("a formula in a score cell is not a score", rows[9]["home_score"] is None)

csv_one = "No.,Category,Team A,Team B,Score\n1,Men C,AU,Siaya Wazee,2-1\n2,Men A,Basongo,BMF,1 - 1 (3-2)\n3,Men B,Chai-Na,Kisumu Veterans,1:3\n4,Ladies A,Ng'iya,MMUST,abc\n"
r1, p1 = sf.parse_csv(csv_one)
check("one score column '2-1' read", (r1[0]["home_score"], r1[0]["away_score"]) == (2, 1))
check("'1 - 1 (3-2)' read as a level game with shoot-out", (r1[1]["home_score"], r1[1]["away_score"], r1[1]["home_so"], r1[1]["away_so"]) == (1, 1, 3, 2))
check("'1:3' read", (r1[2]["home_score"], r1[2]["away_score"]) == (1, 3))
check("'abc' reported", any("abc" in p for p in p1))
r0, p0 = sf.parse_csv(header_rows.replace(",Score A,Score B", "") + "1,Day 1,9:00,Pitch 1,Pool,Men C,AU,Siaya Wazee\n")
check("sheet without score columns: games read, no scores, a clear note", r0 and r0[0]["home_score"] is None and any("No score column" in p for p in p0))
check("not a fixtures sheet -> nothing", sf.parse_csv("a,b,c\n1,2,3\n")[0] == [])
check("huge sheet capped", len(sf.parse_csv("No.,Team A,Team B,Score\n" + "1,AU,Siaya Wazee,1-0\n" * 5000)[0]) < sf.MAX_ROWS)

print("Applying scores")
# A person already typed game 67 as 3-3 in admin: their score must win.
m67 = g(67); m67.update(home_score=3, away_score=3, entered_by="admin"); db.save_tournament_match(m67)
res = sf.sync(rows, db.load_tournament_matches(TID), db.save_tournament_match)
check("AU 2-1 Siaya Wazee saved by the sheet", (g(1)["home_score"], g(1)["away_score"], g(1)["entered_by"]) == (2, 1, sf.SOURCE))
check("Basongo 0-0 BMF saved (sheet spelling Bosongo / BMF HC)", (g(2)["home_score"], g(2)["away_score"]) == (0, 0))
check("teams the other way round: score turned to our home/away (Chai-Na 1-3 Kisumu Veterans)", (g(3)["home_score"], g(3)["away_score"]) == (1, 3))
check("unplayed, junk and out-of-range games left empty", all(g(n)["home_score"] is None for n in (4, 5, 6, 20)))
check("game 18 Fishers 1-1 HEHA found by its number", (g(18)["home_score"], g(18)["away_score"]) == (1, 1))
check("game 67 (same teams again) keeps the admin's 3-3, reported", (g(67)["home_score"], g(67)["away_score"], g(67)["entered_by"]) == (3, 3, "admin")
      and any("kept KHU Live" in p for p in res["problems"]))
check("kids game 13 saved, kids game 73 untouched", g(13)["home_score"] == 1 and g(73)["home_score"] is None)
check("dates and pitches untouched", g(1)["date"] == "2026-12-19 09:00" and g(1)["venue"] == "Pitch 1")
check("counts", res["saved"] == 5 and res["seen"] == 10)
before = len(db.load_tournament_matches(TID))

# The organisers correct a score they typed: the sheet may fix its own score, never a person's.
res2 = sf.sync(sf.parse_csv(csv_two.replace("1,Day 1,9:00-9:15,Pitch 1,Pool,Men C,AU,Siaya wazee,2,1",
                                            "1,Day 1,9:00-9:15,Pitch 1,Pool,Men C,AU,Siaya wazee,2,2"))[0],
               db.load_tournament_matches(TID), db.save_tournament_match)
check("sheet's own score corrected (2-1 -> 2-2)", (g(1)["home_score"], g(1)["away_score"]) == (2, 2) and res2["saved"] == 1)
res3 = sf.sync(rows, db.load_tournament_matches(TID), db.save_tournament_match)
check("running again with nothing new saves nothing", res3["saved"] == 1 and (g(1)["home_score"], g(1)["away_score"]) == (2, 1))
res4 = sf.sync(rows, db.load_tournament_matches(TID), db.save_tournament_match)
check("...and then nothing at all", res4["saved"] == 0 and res4["teams_filled"] == 0)

# Shoot-out added to a level game.
sf.sync(sf.parse_csv("No.,Team A,Team B,Score\n18,Fishers,Heha,1-1 (4-3)\n")[0], db.load_tournament_matches(TID), db.save_tournament_match)
check("shoot-out added to the level game 18", (g(18)["home_so"], g(18)["away_so"]) == (4, 3))

# Wrong teams on a number never land.
res5 = sf.sync(sf.parse_csv("No.,Team A,Team B,Score\n4,Basongo,BMF,5-0\n")[0], db.load_tournament_matches(TID), db.save_tournament_match)
check("game number with other teams: left alone and reported", g(4)["home_score"] is None and any("left alone" in p for p in res5["problems"]))
# No number: the pair must point to one game.
res6 = sf.sync(sf.parse_csv("Category,Team A,Team B,Score\nMen D,Vets Academy,MMUST,0-2\nMen C,Heha,Fishers,9-9\n")[0],
               db.load_tournament_matches(TID), db.save_tournament_match)
check("no number, one game for the pair: saved (MMUST 2-0 Veterans Academy)", (g(5)["home_score"], g(5)["away_score"]) == (2, 0))
check("no number, pair played twice: nothing saved, asks for the number", any("game number" in p for p in res6["problems"])
      and g(18)["home_score"] == 1 and g(67)["home_score"] == 3)
check("no game or team is ever created", len(db.load_tournament_matches(TID)) == before)

print("Knockout slots")
ko = "No.,Category,Team A,Team B,Score A,Score B\n81,Men QF,Basongo,Heha,,\n87,Men SF,Winner QF1,Winner QF2,,\n85,Ladies SF,Ngiya,Kisumu Queens,,\n"
res7 = sf.sync(sf.parse_csv(ko)[0], db.load_tournament_matches(TID), db.save_tournament_match)
check("QF1 slots take the real names from the sheet", (g(81)["home_team"], g(81)["away_team"]) == ("Basongo", "HEHA") and res7["teams_filled"] == 2)
check("slot left alone while the sheet still has slots", (g(87)["home_team"], g(87)["away_team"]) == ("Winner QF1", "Winner QF2"))
check("a team not in that competition is not added (Kisumu Queens isn't in this test)", g(85)["away_team"] == "2nd Pool B")
check("...but the known one is (Ng'iya, women's Pool A)", g(85)["home_team"] == "Ng'iya")
sf.sync(sf.parse_csv("No.,Team A,Team B,Score\n81,Basongo,Heha,2-0\n")[0], db.load_tournament_matches(TID), db.save_tournament_match)
check("then the QF score lands", (g(81)["home_score"], g(81)["away_score"]) == (2, 0))
m81 = g(81); m81.update(home_team="Basongo", away_team="AU", entered_by="admin"); db.save_tournament_match(m81)
sf.sync(sf.parse_csv("No.,Team A,Team B,Score\n81,Basongo,Heha,2-0\n")[0], db.load_tournament_matches(TID), db.save_tournament_match)
check("an admin's own knockout names are never overwritten", g(81)["away_team"] == "AU")

# A sheet whose rows shift for a moment (pool games under knockout numbers) can't fill knockout slots.
for no, st, h, a in [(76, "Men – Quarter-final", "1st Pool A", "2nd Pool C"), (77, "Men – Quarter-final", "1st Pool B", "2nd Pool D"),
                     (82, "Men – Semi-final", "Winner QF1", "Winner QF2")]:
    db.save_tournament_match({"match_id": f"gesoko-2026-m{no:02d}", "tournament_id": TID, "stage": st, "group_name": "",
                              "home_team": h, "away_team": a, "home_score": None, "away_score": None,
                              "date": "2026-12-20 11:00", "venue": "Kisumu Simba", "entered_by": "Fixtures sheet"})
shift = "No.,Category,Team A,Team B,Score A,Score B\n76,Men QF,BMF HC,Bosongo,,\n77,Men QF,AU,Kisumu Vets,,\n"
res8 = sf.sync(sf.parse_csv(shift)[0], db.load_tournament_matches(TID), db.save_tournament_match)
check("two Pool A teams can't fill '1st Pool A v 2nd Pool C': BMF fits 1st Pool A, Basongo isn't Pool C so that slot stays",
      (g(76)["home_team"], g(76)["away_team"]) == ("BMF", "2nd Pool C"))
check("teams from the wrong pools are refused and reported", (g(77)["home_team"], g(77)["away_team"]) == ("1st Pool B", "2nd Pool D")
      and sum("can't be" in p for p in res8["problems"]) == 3)
check("'1st Pool A' only takes a Pool A team", sf.slot_fits("1st Pool A", "Basongo", g(76), db.load_tournament_matches(TID))
      and not sf.slot_fits("1st Pool A", "AU", g(76), db.load_tournament_matches(TID)))
check("'1st Ladies Pool B' reads as women's Pool B", sf.slot_fits("1st Ladies Pool B", "Tunza KE", g(85), db.load_tournament_matches(TID)))
check("'Winner QF1' only takes a team from the first quarter-final",
      sf.slot_fits("Winner QF1", "BMF", g(82), db.load_tournament_matches(TID))
      and not sf.slot_fits("Winner QF1", "Chai-Na", g(82), db.load_tournament_matches(TID)))

print("Fetching and running")
class R:
    def __init__(s, url, body, ct="text/csv"):
        s.url, s.headers, s._b = url, {"Content-Type": ct}, body.encode()
        s.raw = s
    def raise_for_status(s): pass
    def read(s, n, decode_content=True): return s._b[:n]
real_get = sf.requests.get
U = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/export?format=csv"
try:
    sf.requests.get = lambda *a, **k: R("https://accounts.google.com/ServiceLogin", "<!DOCTYPE html><html>", "text/html")
    try: sf.fetch(U); ok = False
    except ValueError as e: ok = "other than Google" in str(e)
    check("redirect off Google refused", ok)
    sf.requests.get = lambda *a, **k: R("https://docs.google.com/x", "<!DOCTYPE html><html>sign in", "text/html; charset=utf-8")
    try: sf.fetch(U); ok = False
    except ValueError as e: ok = "Anyone with the link" in str(e)
    check("private sheet (sign-in page) explained", ok)
    sf.requests.get = lambda *a, **k: R("https://doc-0s-1c-sheets.googleusercontent.com/x", "x" * (sf.MAX_BYTES + 5))
    try: sf.fetch(U); ok = False
    except ValueError as e: ok = "too large" in str(e)
    check("oversized sheet refused", ok)

    env = f"{TID}=https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit"
    sf.requests.get = lambda *a, **k: R("https://doc-0s-1c-sheets.googleusercontent.com/x", "No.,Team A,Team B,Score\n4,Ngiya,MMUST,1-1\n")
    # Move the test tournament into the past for this check, so it doesn't depend on today's date
    # (on the real Gesoko days the clock is inside 19-20 Dec and the feed would rightly run).
    t0 = db.get_tournament(TID)
    db.save_tournament({**t0, "start_date": "2020-01-01", "end_date": "2020-01-02"})
    out = sf.run_once(db, env=env, force=False)
    db.save_tournament(t0)
    check("outside the tournament days nothing is fetched", out[TID]["last_run"] is None and g(4)["home_score"] is None)
    check("on the day it runs", sf.in_window({"start_date": "2026-12-19", "end_date": "2026-12-20"}, datetime(2026, 12, 20, 15, 0, tzinfo=sf.EAT))
          and not sf.in_window({"start_date": "2026-12-19", "end_date": "2026-12-20"}, datetime(2026, 12, 20, 6, 0, tzinfo=sf.EAT))
          and not sf.in_window({"start_date": "2026-12-19", "end_date": "2026-12-20"}, datetime(2026, 12, 21, 12, 0, tzinfo=sf.EAT)))
    out = sf.run_once(db, env=env, force=True)
    check("forced run saves Ng'iya 1-1 MMUST", (g(4)["home_score"], g(4)["away_score"]) == (1, 1) and out[TID]["last_ok"])
    def boom(*a, **k): raise sf.requests.ConnectionError("down")
    sf.requests.get = boom
    out = sf.run_once(db, env=env, force=True)
    check("network failure: error noted, scores kept", "ConnectionError" in out[TID]["last_error"] and g(4)["home_score"] == 1)
    check("unknown tournament id noted", "No tournament" in sf.run_once(db, env="nope-cup=" + env.split("=", 1)[1], force=True)["nope-cup"]["last_error"])
finally:
    sf.requests.get = real_get

print("Admin endpoints")
c = TestClient(main.app)
H = {"x-admin-token": "tok-123"}
check("status needs the admin token", c.get("/api/admin/sheet-feed/status").status_code == 401)
check("run needs the admin token", c.post("/api/admin/sheet-feed/run").status_code == 401)
os.environ["SHEET_FEEDS"] = ""
s = c.get("/api/admin/sheet-feed/status", headers=H)
check("status answers with the admin token", s.status_code == 200 and "feeds" in s.json())
check("run answers with the admin token", c.post("/api/admin/sheet-feed/run", headers=H).status_code == 200)
check("sheet feed is on the scheduler every minute", any(j.id == "sheet_feed" for j in main.scheduler.get_jobs()))

print()

print("Goal scorers")
SC = "sc-test-2026"
db.save_tournament({"id": SC, "name": "Scorers test", "start_date": "2026-12-19", "end_date": "2026-12-20", "venue": "Kisumu"})
for no, st, h, a in [(1, "Men – Pool C", "AU", "Siaya Wazee"), (2, "Men – Pool D", "K-KAS", "Gorilla"), (3, "Men – Pool C", "Fishers", "The Boys"),
                     (4, "Women – Pool B", "Meximed", "Ng'iya"), (5, "Men – Pool C", "HEHA", "Fishers")]:
    db.save_tournament_match({"match_id": f"sc-2026-m{no:02d}", "tournament_id": SC, "stage": st, "group_name": "",
                              "home_team": h, "away_team": a, "home_score": None, "away_score": None,
                              "date": "2026-12-19 09:00", "venue": "Kisumu Simba", "entered_by": "Fixtures sheet"})
CSV = ("MATCH,DAY,TIME,PITCH,GENDER,STAGE,CATEGORY,HOME TEAM,,AWAY TEAM,HOME GOALS,AWAY GOALS,HOME SCORERS,AWAY SCORERS,SCORER CHECK\n"
       "1,Day 1,9:00,Kisumu Simba,MEN,POOL,MEN C,AU,VS,Siaya Wazee,2,0,\"Orlando,Willis\",,OK\n"
       "2,Day 1,9:00,Kisumu Boys,MEN,POOL,MEN D,K-KAS,VS,Gorilla,3,0,\"Nagide,Billy\",,OK\n"
       "3,Day 1,9:15,Kisumu Simba,MEN,POOL,MEN C,The Boys,VS,Fishers,0,3,,\"Danskie, Danskie ,Danskie\",OK\n"
       "4,Day 1,9:45,Kisumu Boys,LADIES,POOL,LADIES B,Meximed,VS,Ngiya,1,0,\"GRACE,Alice\",,OK\n"
       "5,Day 1,9:30,Kisumu Simba,MEN,POOL,MEN C,Heha,VS,Fishers,0,1,<b>x</b>,Victor,OK\n")
rows, probs = sf.parse_csv(CSV)
check("scorer columns read, 'SCORER CHECK' ignored", rows[0]["home_scorers"] == ["Orlando", "Willis"] and rows[0]["away_scorers"] == [])
check("walkover marks (W.O) are not taken as scorers", sf._names("W.O, W.O ,W.O") == [] and sf._names("Paul, W.O") == ["Paul"])
check("names trimmed; ALL-CAPS longer names turned into normal case", rows[2]["away_scorers"] == ["Danskie"] * 3 and rows[3]["home_scorers"] == ["Grace", "Alice"])
check("every walkover spelling is caught, real names kept",
      all(sf.is_walkover(x) for x in ["W.O", "w.o.", "WO", "W/O", "W. O", "Walkover", "walk-over"])
      and not any(sf.is_walkover(x) for x in ["Wole", "Owino", "Willis", "W.Otieno"]))
check("angle brackets stripped from names", rows[4]["home_scorers"] == ["bx/b"])
stored = {}
res = sf.sync(rows, db.load_tournament_matches(SC), db.save_tournament_match, save_scorers=lambda mid, ev: stored.__setitem__(mid, ev), scorers_now={})
check("scores saved as before", (games_sc := {m["match_id"]: m for m in db.load_tournament_matches(SC)})["sc-2026-m01"]["home_score"] == 2)
check("scorers stored per game, one event per goal", [e["player"] for e in stored["sc-2026-m01"]] == ["Orlando", "Willis"])
check("fewer names than goals is fine (K-KAS 3, two named)", len(stored["sc-2026-m02"]) == 2)
check("sheet order flipped to ours: Fishers' goals are KHU Live's home side", all(e["team"] == "home" for e in stored["sc-2026-m03"]) and len(stored["sc-2026-m03"]) == 3)
check("more names than goals: left out and reported", "sc-2026-m04" not in stored and any("more scorers named than goals" in p for p in res["problems"]))
for mid, ev in stored.items():
    db.save_sheet_scorers(mid, ev)
check("saved and loaded back from the database", db.load_sheet_scorers(SC)["sc-2026-m01"][0]["player"] == "Orlando")
calls = []
sf.sync(rows, db.load_tournament_matches(SC), db.save_tournament_match, save_scorers=lambda mid, ev: calls.append(mid), scorers_now=db.load_sheet_scorers(SC))
check("unchanged scorers aren't written again", calls == [])
db.link_match_detail("sc-2026-m05", "sr:sport_event:12345")
db.save_sheet_scorers("sc-2026-m05", [{"team": "away", "kind": "goal", "player": "Victor", "time": ""}])
check("a game linked to FIH's match centre is never overwritten", "sc-2026-m05" not in db.load_sheet_scorers(SC))
d = c.get(f"/api/tournaments/{SC}").json()
top = d.get("top_scorers") or []
check("top scorers in the tournament page leave walkovers out", top and not any(r["player"].upper().startswith("W.O") for r in top))
check("top scorers skip walkover marks already stored",
      tn.top_scorers([{"match_id": "x", "stage": "Men – Pool C", "home_team": "A", "away_team": "B"}],
                     {"x": [{"team": "home", "kind": "goal", "player": "W.O", "time": ""}] * 3}) == [])
check("top scorers keep team and division", any(r["player"] == "Nagide" and r["team"] == "K-KAS" and r["division"] == "Men" for r in top))
m1 = c.get(f"/api/tournaments/{SC}/match/sc-2026-m01").json()["details"]
check("the game sheet gets the scorers, marked as from the sheet", m1["source"] == "sheet" and len(m1["events"]) == 2)

if fails:
    print(f"FAILED {len(fails)}:", *fails, sep="\n  ")
    sys.exit(1)
print("All sheet feed checks passed.")
