"""Match highlights: YouTube link checking, admin-only writes, public detail, delete cascade, backup/restore."""
import os, sys, json, tempfile, logging
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main, backup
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
MID = db.load_tournament_matches(TID)[0]["match_id"]
OTHER = next(m["match_id"] for m in db.load_tournament_matches() if m["tournament_id"] != TID)

yt = main.youtube_id_from
good = {"https://www.youtube.com/watch?v=dQw4w9WgXcQ": "dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?si=abc": "dQw4w9WgXcQ",
        "youtube.com/shorts/dQw4w9WgXcQ": "dQw4w9WgXcQ", "https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=30": "dQw4w9WgXcQ",
        "https://www.youtube.com/live/dQw4w9WgXcQ": "dQw4w9WgXcQ", "dQw4w9WgXcQ": "dQw4w9WgXcQ",
        "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ": "dQw4w9WgXcQ"}
check("accepts the usual YouTube link shapes", all(yt(k) == v for k, v in good.items()))
bad = ["https://evil.com/watch?v=dQw4w9WgXcQ", "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ", "javascript:alert(1)",
       "https://www.youtube.com/watch?v=short", "https://www.youtube.com/watch?v=dQw4w9WgXcQ%22%3E", "https://youtu.be/<script>xxxx",
       "ftp://youtube.com/watch?v=dQw4w9WgXcQ", "", "https://www.youtube.com/@channel", "https://vimeo.com/123"]
check("refuses other sites, fake hosts, scripts and junk", all(yt(b) is None for b in bad))

URL = f"/api/admin/tournaments/{TID}/highlights"
check("no token -> 401", c.post(URL, json={"match_id": MID, "url": "https://youtu.be/dQw4w9WgXcQ"}).status_code == 401)
check("agent-style/wrong token -> 401", c.post(URL, headers={"x-admin-token": "nope"}, json={"match_id": MID, "url": "https://youtu.be/dQw4w9WgXcQ"}).status_code == 401)
check("game from another tournament -> 404", c.post(URL, headers=H, json={"match_id": OTHER, "url": "https://youtu.be/dQw4w9WgXcQ"}).status_code == 404)
check("non-YouTube link -> 400", c.post(URL, headers=H, json={"match_id": MID, "url": "https://evil.com/x"}).status_code == 400)
r = c.post(URL, headers=H, json={"match_id": MID, "url": "https://youtu.be/dQw4w9WgXcQ?si=x", "credit": "<b>Hockey TV</b>\n"})
check("save ok, stores only the video id", r.status_code == 200 and r.json()["youtube_id"] == "dQw4w9WgXcQ")
det = c.get(f"/api/tournaments/{TID}").json()
m = next(x for x in det["matches"] if x["match_id"] == MID)
check("public detail carries {youtube_id, credit}", m.get("highlight") == {"youtube_id": "dQw4w9WgXcQ", "credit": "bHockey TV/b"})
check("only that game has one", sum(1 for x in det["matches"] if x.get("highlight")) == 1)
c.post(URL, headers=H, json={"match_id": MID, "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa"})
check("saving again replaces the video", next(x for x in c.get(f"/api/tournaments/{TID}").json()["matches"] if x["match_id"] == MID)["highlight"]["youtube_id"] == "aaaaaaaaaaa")
check("export-seed includes highlights", len(c.get("/api/admin/tournaments/export-seed", headers=H).json()["highlights"]) == 1)
check("nightly backup includes highlights", len(backup.build_backup()["highlights"]) == 1)
check("delete needs admin", c.delete(f"/api/admin/tournaments/highlights/{MID}").status_code == 401)
check("delete ok", c.delete(f"/api/admin/tournaments/highlights/{MID}", headers=H).status_code == 200)
check("gone from public detail", not any(x.get("highlight") for x in c.get(f"/api/tournaments/{TID}").json()["matches"]))
# restore: good row restored, hostile row refused
r = c.post("/api/admin/restore", headers=H, content=json.dumps({"highlights": [
    {"match_id": MID, "tournament_id": TID, "youtube_id": "https://youtu.be/bbbbbbbbbbb", "credit": "ok"},
    {"match_id": MID, "tournament_id": TID, "youtube_id": "javascript:alert(1)"}]}))
rj = r.json()
check("restore keeps valid highlight, refuses the bad one", r.status_code == 200 and rj["restored"]["highlights"] == 1 and any(x.startswith("highlights") for x in rj["skipped"]))
check("restored id is the clean id", next(x for x in c.get(f"/api/tournaments/{TID}").json()["matches"] if x["match_id"] == MID)["highlight"]["youtube_id"] == "bbbbbbbbbbb")
# deleting a game removes its highlight too
c.post(URL, headers=H, json={"match_id": MID, "url": "https://youtu.be/ccccccccccc"})
db.delete_tournament_match(MID)
check("deleting the game deletes its highlight", not any(h["match_id"] == MID for h in db.load_highlights()))
print("\nRESULT:", "all checks passed" if not fails else f"{len(fails)} FAILURE(S): {fails}")
sys.exit(1 if fails else 0)
