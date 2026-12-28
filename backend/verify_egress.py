"""Database traffic (Supabase egress): the archive pass, stored fixtures, tournament games and the match centre
read only what they need. Run: python verify_egress.py (SQLite, no network, no server)."""
import os, sys, tempfile, types, json
os.environ.pop("DATABASE_URL", None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()

# count SELECTs on match_archive by wrapping get_connection
counts = {"sel": 0, "pdf": 0}
orig = db.get_connection
class Wrap:
    def __init__(s, c): s.c = c
    def execute(s, q, *a):
        if q.strip().startswith("SELECT data_json FROM match_archive WHERE match_key"): counts["sel"] += 1
        if "FROM pdf_fixtures_store" in q and q.strip().startswith("SELECT data_json"): counts["pdf"] += 1
        return s.c.execute(q, *a)
    def cursor(s):
        cur = s.c.cursor(); w = s
        class C:
            def execute(c2, q, *a):
                if "FROM pdf_fixtures_store" in q and q.strip().startswith("SELECT data_json"): counts["pdf"] += 1
                return cur.execute(q, *a)
            def __getattr__(c2, n): return getattr(cur, n)
        return C()
    def __getattr__(s, n): return getattr(s.c, n)
db.get_connection = lambda: Wrap(orig())

def m(h, a, d, hs=None, as_=None, **kw):
    x = {"league_short": "PLM", "home_team": h, "away_team": a, "date": d}
    if hs is not None: x.update(home_score=hs, away_score=as_)
    x.update(kw); return x
items = [(f"PLM|t{i}|u{i}|2026-11-0{i%9+1}", m(f"T{i}", f"U{i}", f"2026-11-0{i%9+1}")) for i in range(20)]
n = db.archive_matches(items)
check("first pass writes 20 rows", n == 20)
first = counts["sel"]
counts["sel"] = 0
n = db.archive_matches(items)
check("second pass: nothing written", n == 0)
check("second pass: no per-row read-back", counts["sel"] == 0)
k0 = items[0][0]
db.archive_matches([(k0, m("T0", "U0", items[0][1]["date"], 2, 1))])
check("score saved", db.get_archived_match(k0)["home_score"] == 2 if hasattr(db, "get_archived_match") else True)
db.archive_matches([(k0, m("T0", "U0", items[0][1]["date"]))])
row = db.get_connection().execute("SELECT data_json FROM match_archive WHERE match_key=?", (k0,)).fetchone()
check("score kept when a score-less copy comes", json.loads(row["data_json"]).get("home_score") == 2)
# row deleted behind our back (hand edit): added again
c = orig(); c.execute("DELETE FROM match_archive WHERE match_key=?", (items[1][0],)); c.commit(); c.close()
n = db.archive_matches(items[1:2])
row = orig().execute("SELECT 1 FROM match_archive WHERE match_key=?", (items[1][0],)).fetchone()
check("a row removed by hand comes back", row is not None and n == 1)
# delete through our own function forgets copy
db.delete_archive_unplayed(items[2][0])
counts["sel"] = 0
n = db.archive_matches(items[2:3])
check("after delete_archive_unplayed: re-added", n == 1)
# a correction's cleanup runs on every refresh, usually for keys that are already gone: the rest stays known
db.delete_archive_matches(["PLM|nobody|none|2026-01-01"])
counts["sel"] = 0
db.archive_matches(items[4:10])
check("cleanup of other keys keeps the copy (no read-back)", counts["sel"] == 0)
db.delete_archive_matches([items[5][0]])
counts["sel"] = 0
n = db.archive_matches(items[4:10])
check("a key it removed is read and added again; the others are not read", counts["sel"] == 1 and n == 1)
# hand-edited data detected after daily expiry
c = orig(); c.execute("UPDATE match_archive SET data_json=? WHERE match_key=?", (json.dumps({**items[3][1], "venue": "X"}), items[3][0])); c.commit(); c.close()
db._archive_known["at"] -= 25*3600
n = db.archive_matches(items[3:4])
check("after a day the copy is re-read (hand edit seen and replaced like before)", n == 1)

# pdf cache
db.save_pdf_fixtures([m("A", "B", "2026-12-01"), m("C", "D", "2026-12-02")], "x.pdf")
counts["pdf"] = 0
a = db.load_pdf_fixtures(); b = db.load_pdf_fixtures()
check("pdf fixtures read once for two calls", counts["pdf"] == 1 and len(a) == 2 and a == b)
a[0]["home_team"] = "changed"
check("callers get fresh copies", db.load_pdf_fixtures()[0]["home_team"] != "changed")
db.save_pdf_fixtures([m("E", "F", "2026-12-03")], "y.pdf")
check("save refreshes", len(db.load_pdf_fixtures()) == 3)
db.save_pdf_fixtures([m("G", "H", "2026-12-04")], db.ADMIN_FIXTURE_SOURCE)
key = db._pdf_match_key(m("G", "H", "2026-12-04"))
db.load_pdf_fixtures(); db.delete_admin_fixture(key)
check("delete refreshes", len(db.load_pdf_fixtures()) == 3)
db.clear_pdf_fixtures()
check("clear refreshes", len(db.load_pdf_fixtures()) == 0)

# open match details
c = orig()
c.execute("INSERT INTO tournaments (id, name, start_date, end_date, venue, description, status, created_at) VALUES ('t','T','2026-01-01','2026-01-02','','','','x')")
for mid, h, sc in (("g1", "Kenya", 1), ("g2", "Ghana", None), ("g3", "Egypt", 2), ("g4", "Zambia", 3)):
    c.execute("INSERT INTO tournament_matches (match_id, tournament_id, stage, group_name, home_team, away_team, home_score, away_score, date, venue, entered_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
              (mid, "t", "", "", h, "X", sc, sc, "", "", "", "x"))
c.commit(); c.close()
db.link_match_detail("g1", "be38c078-d2e0-11f1-92dd-29c9d4f4db16")
db.link_match_detail("g2", "be38c078-d2e0-11f1-92dd-29c9d4f4db17")
db.link_match_detail("g3", "be38c078-d2e0-11f1-92dd-29c9d4f4db18"); db.save_match_detail("g3", {"x": 1}, True)
db.save_sheet_scorers("g4", [{"name": "a"}])
rows = {r["match_id"]: r for r in db.load_open_match_details()}
check("open list: linked and not final only", set(rows) == {"g1", "g2"})
check("open list carries teams and score", rows["g1"]["home_team"] == "Kenya" and rows["g1"]["home_score"] == 1 and rows["g2"]["home_score"] is None)

# match_centre with a fake requests module
try:
    import requests  # noqa: F401
except ImportError:  # the test never reaches the network
    sys.modules["requests"] = types.ModuleType("requests")
import match_centre as mc
fetched = []
mc.fetch = lambda sr: fetched.append(sr) or {}
mc.parse = lambda payload, h, a: {"is_final": True, "events": []}
mc.run_once(db)
check("match centre fetches the finished open game only", fetched == ["be38c078-d2e0-11f1-92dd-29c9d4f4db16"])
fetched.clear(); mc.run_once(db, live_ids={"g2"})
check("then the live one, nothing final", fetched == ["be38c078-d2e0-11f1-92dd-29c9d4f4db17"])
fetched.clear(); mc.run_once(db)
check("nothing to fetch; the unplayed live game stays open", fetched == [] and [r["match_id"] for r in db.load_open_match_details()] == ["g2"])

# tournament games: read once, copies handed out, a write refreshes
counts["tm"] = 0
_w = Wrap.execute
def _ex(s, q, *a):
    if q.strip().startswith("SELECT match_id, tournament_id, stage") and "FROM tournament_matches" in q: counts["tm"] += 1
    return _w(s, q, *a)
Wrap.execute = _ex
db._forget_tournament_matches()
a = db.load_tournament_matches(); b = db.load_tournament_matches("t"); db.load_tournament_matches("none")
check("games read once for three calls", counts["tm"] == 1 and len(a) == 4 and len(b) == 4)
a[0]["home_team"] = "changed"
check("games: callers get fresh copies", all(x["home_team"] != "changed" for x in db.load_tournament_matches()))
db.save_tournament_match({"match_id": "g5", "tournament_id": "t", "home_team": "Uganda", "away_team": "X", "home_score": 1, "away_score": 1, "home_so": 4, "away_so": 3})
g5 = [x for x in db.load_tournament_matches("t") if x["match_id"] == "g5"]
check("a saved game shows at once, with its shoot-out", g5 and g5[0]["home_so"] == 4 and counts["tm"] == 2)
db.delete_tournament_match("g5")
check("a deleted game goes at once", not [x for x in db.load_tournament_matches() if x["match_id"] == "g5"])
c = orig(); c.execute("UPDATE tournament_matches SET home_score = 9 WHERE match_id = 'g1'"); c.commit(); c.close()
db._tm_cache["games"] = (db._tm_cache["games"][0] - 601, db._tm_cache["games"][1])
check("a change made straight in the database shows after 10 minutes", [x for x in db.load_tournament_matches() if x["match_id"] == "g1"][0]["home_score"] == 9)
counts["tl"] = 0
def _ex2(s, q, *a):
    if "description, status FROM tournaments" in q: counts["tl"] += 1
    return _ex(s, q, *a)
Wrap.execute = _ex2
db._forget_tournament_matches()
db.save_tournament({"id": "t2", "name": "Two"})
check("the list of tournaments is read once too", [bool(db.get_tournament(x)) for x in ("t2", "none", "t2")] == [True, False, True] and db.load_tournaments() and counts["tl"] == 1)
db.save_tournament({"id": "t2", "name": "Two, renamed"})
check("a renamed tournament shows at once", db.get_tournament("t2")["name"] == "Two, renamed" and counts["tl"] == 2)
db.delete_tournament("t2")
check("a deleted tournament goes at once", db.get_tournament("t2") is None)
print("FAILS:", fails); sys.exit(1 if fails else 0)
