"""Automatic YouTube highlights: feed parsing, title matching, never-replace, ambiguity, safety."""
import os, sys, json, tempfile, logging
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main, fih_feed as ff, yt_highlights as yh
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
# today's real results
W, M = "FIH Youth Hockey5s World Cup 2026 (W)", "FIH Youth Hockey5s World Cup 2026 (M)"
it = lambda s, g, p, a, av, b, bv: {"series_name": s, "gender": g, "pool": p, "event_state": "R", "event_status": "Match Completed", "participants": [{"name": a, "value": av}, {"name": b, "value": bv}]}
ff.sync(ff.parse_feed({"matches": [it(W, "F", "Pool B", "Poland", "4", "Kenya", "4"), it(M, "M", "Pool A", "Nigeria", "9", "Uruguay", "0"),
    it(W, "F", "Pool A", "India", "4", "Brazil", "3"), it(M, "M", "Pool A", "Poland", "4", "South Africa", "3"), it(W, "F", "Pool B", "Ukraine", "10", "Iran", "0")]},
    "Youth Hockey5s World Cup 2026"), TID, db.load_tournament_matches, db.save_tournament_match)

def entry(vid, title, pub="2026-12-09T16:00:00+00:00"):
    return f"<entry><id>yt:video:{vid}</id><yt:videoId>{vid}</yt:videoId><title>{title}</title><published>{pub}</published></entry>"
feed = ('<?xml version="1.0"?><feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"><title>Sports Cursor</title>'
        '<author><name>Sports Cursor</name></author>'
        + entry("AAAAAAAAAA1", "KENYA vs POLAND | Women | FIH Youth Hockey5s World Cup 2026 Highlights")
        + entry("AAAAAAAAAA2", "Nigeria 9-0 Uruguay (Men) – Hockey5s Cairo highlights")
        + entry("AAAAAAAAAA3", "IND v BRA Women&#39;s Pool A | Hockey 5s")
        + entry("AAAAAAAAAA4", "POL vs RSA - Men Pool A Highlights")
        + entry("AAAAAAAAAA5", "Day 1 recap | Youth Hockey5s World Cup")
        + entry("AAAAAAAAAA6", "Kenya vs Austria highlights")                     # not played yet
        + entry("AAAAAAAAAA7", "Ukraine vs Iran Women highlights", "2026-12-20T10:00:00+00:00")  # 11 days later
        + entry("bad<script>", "Kenya vs Poland")
        + "<entry><title>no id</title></entry>"
        + '<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">]>&a;&a;'
        + "</feed>")
vids = yh.parse_feed(feed)
check("feed parsed: 7 valid videos, junk ids dropped, channel name read", len(vids) == 7 and vids[0]["author"] == "Sports Cursor")
check("HTML entities decoded in titles", vids[2]["title"] == "IND v BRA Women's Pool A | Hockey 5s")
check("teams found by names and codes", yh.teams_in("IND v BRA Women's") == ["India", "Brazil"] and yh.teams_in("POL vs RSA") == ["Poland", "South Africa"])
check("'South Africa' isn't also read as another team", yh.teams_in("South Africa vs Nigeria") == ["South Africa", "Nigeria"])
check("gender words", yh.gender_in("KENYA vs POLAND | Women") == "Women" and yh.gender_in("Nigeria (Men)") == "Men" and yh.gender_in("Kenya v Iran") is None)

# a highlight you set yourself must never be replaced
kp = next(m for m in db.load_tournament_matches(TID) if m["stage"] == "Women – Pool B" and {m["home_team"], m["away_team"]} == {"Kenya", "Poland"})
pu = next(m for m in db.load_tournament_matches(TID) if m["stage"] == "Men – Pool A" and {m["home_team"], m["away_team"]} == {"Poland", "South Africa"})
db.save_highlight({"match_id": pu["match_id"], "tournament_id": TID, "youtube_id": "MANUALxxxxx", "credit": "mine", "added_by": "Admin"})
res = yh.sync(vids, TID, db.load_tournament_matches, db.load_highlights, db.save_highlight)
hl = {h["match_id"]: h for h in db.load_highlights(TID)}
check("Kenya v Poland (Women) got its video", hl.get(kp["match_id"], {}).get("youtube_id") == "AAAAAAAAAA1")
check("credit is the channel name, marked automatic", hl[kp["match_id"]]["credit"] == "Sports Cursor" and hl[kp["match_id"]]["added_by"] == "youtube-auto")
check("Nigeria v Uruguay and IND v BRA matched", sum(1 for h in hl.values() if h["youtube_id"] in ("AAAAAAAAAA2", "AAAAAAAAAA3")) == 2)
check("your own video on Poland v South Africa NOT replaced", hl[pu["match_id"]]["youtube_id"] == "MANUALxxxxx")
check("4 attached in total (incl. yours untouched)", len(res["attached"]) == 3)
why = {s["title"][:12]: s["why"] for s in res["skipped"]}
check("'Day 1 recap' skipped (no two teams)", any("two teams" in s["why"] for s in res["skipped"]))
check("Kenya v Austria skipped (not played yet)", any("Kenya v Austria" in s["why"] or "Austria" in s["why"] for s in res["skipped"]))
check("video posted 11 days later doesn't match", any("Ukraine" in s["title"] for s in res["skipped"]))
check("second run attaches nothing new", yh.sync(vids, TID, db.load_tournament_matches, db.load_highlights, db.save_highlight)["attached"] == [])
# ambiguity: Iran v Kenya exists in Men and Women — finish both, then a title without gender
ff.sync(ff.parse_feed({"matches": [it(W, "F", "Pool B", "Iran", "1", "Kenya", "2"), it(M, "M", "Pool C", "Iran", "0", "Kenya", "1")]}, "Youth Hockey5s World Cup 2026"),
        TID, db.load_tournament_matches, db.save_tournament_match)
r2 = yh.sync(yh.parse_feed(entry("BBBBBBBBBB1", "Kenya vs Iran highlights", "2026-12-10T20:00:00+00:00")), TID, db.load_tournament_matches, db.load_highlights, db.save_highlight)
check("Kenya v Iran without Men/Women is skipped, not guessed", r2["attached"] == [] and "Men and Women" in r2["skipped"][0]["why"])
r3 = yh.sync(yh.parse_feed(entry("BBBBBBBBBB2", "Kenya Men vs Iran highlights", "2026-12-10T20:00:00+00:00")), TID, db.load_tournament_matches, db.load_highlights, db.save_highlight)
check("…and placed once the title says Men", len(r3["attached"]) == 1 and "Men" in r3["attached"][0])
# endpoints + channel config
check("status needs admin", c.get("/api/admin/yt-highlights/status").status_code == 401)
st = c.get("/api/admin/yt-highlights/status", headers=H).json()
check("status lists the Sports Cursor channel", st["channels"][TID] == ["UCmif2mzteszcA82yc0McxSQ"])
check("run-now needs admin", c.post("/api/admin/yt-highlights/run").status_code == 401)
yh.fetch = lambda ch: feed
check("run-now works (feed stubbed)", c.post("/api/admin/yt-highlights/run", headers=H).json()["last_error"] == "")
def boom(ch): raise ConnectionError("YouTube down")
yh.fetch = boom
before = db.load_highlights(TID)
check("YouTube down: error recorded, nothing changed", "YouTube down" in c.post("/api/admin/yt-highlights/run", headers=H).json()["last_error"] and db.load_highlights(TID) == before)
os.environ["YT_HIGHLIGHT_CHANNELS"] = "x=UCbad;y=notachannel"
check("bad channel ids in settings are ignored", yh.channels() == {})
os.environ.pop("YT_HIGHLIGHT_CHANNELS")
check("public page now shows the auto video", any(m.get("highlight", {}).get("youtube_id") == "AAAAAAAAAA1" for m in c.get(f"/api/tournaments/{TID}").json()["matches"]))
print("\nRESULT:", "all checks passed" if not fails else f"{len(fails)} FAILURE(S): {fails}")
sys.exit(1 if fails else 0)
