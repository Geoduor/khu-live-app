"""Home screen videos: the three sources in the right order, hidden ones left out,
only hockey from the channel, thumbnails through our server, admin routes locked."""
import os, sys, tempfile, logging
from datetime import datetime, timedelta, timezone
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import home_videos as hv
import yt_highlights as yth
from fastapi.testclient import TestClient

fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

db.init_db()
c = TestClient(main.app)
A = {"X-Admin-Token": "tok-123"}

print("Links")
check("youtu.be link", hv.youtube_id_from("https://youtu.be/dQw4w9WgXcQ?t=3") == "dQw4w9WgXcQ")
check("watch link with extra", hv.youtube_id_from("https://www.youtube.com/watch?feature=x&v=dQw4w9WgXcQ") == "dQw4w9WgXcQ")
check("shorts link", hv.youtube_id_from("https://youtube.com/shorts/abcdefghijk") == "abcdefghijk")
check("bare id", hv.youtube_id_from("abcdefghijk") == "abcdefghijk")
check("not YouTube", hv.youtube_id_from("https://evil.example/watch?v=abcdefghijk") == "")

print("Channel feed: only Kenyan games")
now = datetime.now(timezone.utc)
iso = lambda d: (now - timedelta(days=d)).isoformat().replace("+00:00", "Z")
feed = [
    {"video_id": "chanHOCKEY1", "title": "Hockey5s World Cup: Kenya v Egypt", "published": iso(2), "author": "FIH"},
    {"video_id": "chanTEAM001", "title": "Butali Warriors training day", "published": iso(3), "author": "FIH"},
    {"video_id": "chanFOOTBAL", "title": "Football weekly", "published": iso(1), "author": "FIH"},
    {"video_id": "chanOLDHOCK", "title": "Kenya v Chile classic", "published": iso(400), "author": "FIH"},
    {"video_id": "chanARGESP1", "title": "Hockey5s World Cup: Argentina v Spain", "published": iso(1), "author": "FIH"},
    {"video_id": "chanKENCODE", "title": "KEN v EGY | Women's Pool A", "published": iso(4), "author": "FIH"},
    {"video_id": "chanKENNAME", "title": "Interview with coach Ken Otieno", "published": iso(4), "author": "FIH"},
]
orig_fetch, orig_parse, orig_ch = yth.fetch, yth.parse_feed, yth.channels
yth.channels = lambda: {"x": ["UC1"]}
yth.fetch = lambda ch: "xml"
yth.parse_feed = lambda xml: feed
hv.refresh_channels(["Butali Warriors", "Kenya Police"], db)
ids = [v["youtube_id"] for v in hv.CHANNEL["videos"]]
check("a Kenya game kept", "chanHOCKEY1" in ids)
check("title naming a Kenyan club kept", "chanTEAM001" in ids)
check("FIH code KEN counts as Kenya", "chanKENCODE" in ids)
check("another country's game is left out", "chanARGESP1" not in ids)
check("'Ken' the name does not count", "chanKENNAME" not in ids)
check("non-hockey dropped", "chanFOOTBAL" not in ids)
check("older than a year dropped", "chanOLDHOCK" not in ids)
check("Kenyan videos found are saved, to outlive the 15-video feed", {v["youtube_id"] for v in db.list_channel_videos()} == {"chanHOCKEY1", "chanTEAM001", "chanKENCODE"})
def boom(ch): raise RuntimeError("down")
yth.fetch = boom
hv.refresh_channels(["Butali Warriors"], db)
check("a failed fetch keeps the last good list", len(hv.CHANNEL["videos"]) == 3 and hv.CHANNEL["error"])
yth.fetch, yth.parse_feed, yth.channels = orig_fetch, orig_parse, orig_ch

print("Order and hiding")
try:
    db.save_tournament({"id": "cup1", "name": "Gesoko Cup", "short_name": "Gesoko", "status": "live", "start_date": "2026-12-01", "end_date": "2026-12-20"})
except Exception as e:
    print("   (tournament save:", type(e).__name__, e, ")")
db.save_tournament_match({"match_id": "m1", "tournament_id": "cup1", "home_team": "Kenya", "away_team": "Egypt", "home_score": 3, "away_score": 1,
                          "date": (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")})
db.save_highlight({"match_id": "m1", "tournament_id": "cup1", "youtube_id": "tournHIGH01", "credit": "KHU Media"})
# an international cup: only Kenya's games; a Kenyan cup: every game
db.save_tournament_match({"match_id": "m2", "tournament_id": "cup1", "home_team": "Egypt", "away_team": "Austria", "home_score": 2, "away_score": 2,
                          "date": (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")})
db.save_highlight({"match_id": "m2", "tournament_id": "cup1", "youtube_id": "tournEGYAUT", "credit": "FIH"})
db.save_tournament({"id": "nyota", "name": "Nyota Hockey Fest"})
db.save_tournament_match({"match_id": "n1", "tournament_id": "nyota", "home_team": "Strathmore A", "away_team": "Parklands", "home_score": 1, "away_score": 0,
                          "date": (datetime.now() - timedelta(days=2)).isoformat(timespec="seconds")})
db.save_highlight({"match_id": "n1", "tournament_id": "nyota", "youtube_id": "tournNYOTA1", "credit": "KHU Media"})
r = c.post("/api/admin/home-videos", json={"url": "https://youtu.be/adminPICK01", "title": "All the goals", "subtitle": "PLM"}, headers=A)
check("admin can add by link", r.status_code == 200 and r.json()["youtube_id"] == "adminPICK01")
check("bad link refused", c.post("/api/admin/home-videos", json={"url": "https://example.com/abcdefghijk", "title": "x"}, headers=A).status_code == 400)
check("add needs the admin token", c.post("/api/admin/home-videos", json={"url": "https://youtu.be/adminPICK02", "title": "x"}).status_code == 401)
check("admin list needs the token", c.get("/api/admin/home-videos").status_code == 401)
v = c.get("/api/highlights/latest").json()["videos"]
ids = [x["youtube_id"] for x in v]
check("admin pick first", ids[:1] == ["adminPICK01"])
check("cup highlight included, titled with the score", any(x["youtube_id"] == "tournHIGH01" and x["title"] == "Kenya 3–1 Egypt" for x in v))
check("channel videos included", "chanHOCKEY1" in ids)
check("international cup: another country's game left out", "tournEGYAUT" not in ids)
check("Kenyan cup: every game in (no country plays)", "tournNYOTA1" in ids)
check("every video has our own thumbnail address", all(x["thumb"] == f"/api/yt-thumb/{x['youtube_id']}.jpg" for x in v))
check("no YouTube image host in the list", "ytimg" not in str(v))
c.post("/api/admin/home-videos/hide", json={"youtube_id": "chanHOCKEY1"}, headers=A)
ids = [x["youtube_id"] for x in c.get("/api/highlights/latest").json()["videos"]]
check("hidden channel video gone", "chanHOCKEY1" not in ids)
c.post("/api/admin/home-videos/hide", json={"youtube_id": "adminPICK01"}, headers=A)
ids = [x["youtube_id"] for x in c.get("/api/highlights/latest").json()["videos"]]
check("hidden admin pick gone", "adminPICK01" not in ids)
r = c.post("/api/admin/home-videos/remove", json={"youtube_id": "chanHOCKEY1"}, headers=A)
ids = [x["youtube_id"] for x in c.get("/api/highlights/latest").json()["videos"]]
check("'show again' brings it back", r.status_code == 200 and "chanHOCKEY1" in ids)
c.post("/api/admin/home-videos", json={"url": "adminPICK01", "title": "All the goals again"}, headers=A)
ids = [x["youtube_id"] for x in c.get("/api/highlights/latest").json()["videos"]]
check("re-adding a hidden pick shows it again", ids[:1] == ["adminPICK01"])
for i in range(25):
    db.save_home_video(f"bulkVIDEO{i:02d}", f"Video {i}")
_n = len(c.get("/api/highlights/latest").json()["videos"]); print("   shown:", _n)
check("all of them show, not just 8", _n == 25 + 6)
hv.CHANNEL["videos"] = []
ids = [x["youtube_id"] for x in c.get("/api/highlights/latest").json()["videos"]]
check("a saved Kenyan channel video still shows after it drops off the feed", "chanKENCODE" in ids)
for i in range(60):
    db.save_home_video(f"moreVIDEO{i:02d}", f"Video {i}")
check("a safety cap still applies (60)", len(c.get("/api/highlights/latest").json()["videos"]) == 60)

print("Thumbnails through our server")
# The rule "only videos on the home screen get a thumbnail" is proven in verify_security_dec2026.py;
# here these test ids count as shown, so the fetching itself can be checked.
import time as _t
hv._KNOWN.update(at=_t.time() + 3600, ids={"chanHOCKEY1", "onlyMQ00001", "badTYPE0001", "hugeIMAGE01"})
class FakeRaw:
    def __init__(s, b): s.b = b
    def read(s, n, decode_content=True): return s.b[:n]
class FakeResp:
    def __init__(s, status, ctype, body): s.status_code, s.headers, s.raw = status, {"Content-Type": ctype}, FakeRaw(body)
    def close(s): pass
calls = []
def fake_get(url, **kw):
    calls.append(url)
    if "badTYPE0001" in url: return FakeResp(200, "text/html", b"<html>")
    if "hugeIMAGE01" in url: return FakeResp(200, "image/jpeg", b"x" * (hv.THUMB_MAX_BYTES + 10))
    if "hqdefault" in url and "onlyMQ00001" in url: return FakeResp(404, "text/plain", b"")
    return FakeResp(200, "image/jpeg", b"\xff\xd8JPEGDATA")
orig_get = hv.requests.get
hv.requests.get = fake_get
r = c.get("/api/yt-thumb/chanHOCKEY1.jpg")
check("thumbnail served as an image", r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content.startswith(b"\xff\xd8"))
check("thumbnail cached a day by browsers", "max-age=86400" in r.headers.get("cache-control", ""))
check("thumbnail can't run as a page", "sandbox" in r.headers.get("content-security-policy", "") and r.headers.get("x-content-type-options") == "nosniff")
n = len(calls); c.get("/api/yt-thumb/chanHOCKEY1.jpg")
check("second request comes from our cache", len(calls) == n)
check("falls back to the smaller picture", c.get("/api/yt-thumb/onlyMQ00001.jpg").status_code == 200 and "mqdefault" in calls[-1])
check("a non-image answer is refused", c.get("/api/yt-thumb/badTYPE0001.jpg").status_code == 404)
check("an oversized picture is refused", c.get("/api/yt-thumb/hugeIMAGE01.jpg").status_code == 404)
check("a bad id is refused without fetching", (lambda n0: c.get("/api/yt-thumb/..%2Fetc%2Fpasswd.jpg").status_code == 404 and len(calls) == n0)(len(calls)))
check("ids are checked: too short", c.get("/api/yt-thumb/abc.jpg").status_code == 404)
hv.requests.get = orig_get

print()
print("RESULT:", "all checks passed" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
