"""December 2026 security review: each fix proven.
1 agent sessions short (3 days)          2 emergency admin sign-in beats the lockout
3 thumbnails only for videos we show     5 push alerts only to the real push services
6 a visitor can't force scrapes while KHU blocks us   7 restored sponsor logos get the upload check"""
import os, sys, tempfile, logging, base64
from datetime import datetime, timedelta
os.environ["ADMIN_TOKEN"] = "master-token-0123456789abcdef"
os.environ["ADMIN_USERNAME"] = "boss"; os.environ["ADMIN_PASSWORD"] = "correct horse battery"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import home_videos as hv
import insights
from fastapi.testclient import TestClient

fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

db.init_db()
c = TestClient(main.app)

print("1. Agent sessions")
db.create_agent("vol1", "a-long-password-1", "Volunteer One")
tok = db.create_agent_session("vol1")
conn = db.get_connection(); row = conn.execute("SELECT expires_at FROM agent_sessions").fetchone(); conn.close()
left = datetime.fromisoformat(row["expires_at"]) - datetime.now()
check("a new agent session lasts 3 days, not 30", timedelta(days=2, hours=23) < left <= timedelta(days=3))
agent_html = open(os.path.join(os.path.dirname(__file__), "..", "frontend", "khu-frontend", "public", "agent.html")).read()
check("the agent page keeps the login in the tab (sessionStorage), never permanent storage",
      "sessionStorage.setItem(k, v)" in agent_html and "localStorage.setItem('khu_agent_token'" not in agent_html)
check("...and wipes a login saved the old way", "localStorage.removeItem('khu_agent_token')" in agent_html)

print("2. Admin lockout")
for i in range(35):
    c.post("/api/admin/login", json={"username": "boss", "password": f"wrong{i}"}, headers={"x-forwarded-for": f"10.0.{i}.1"})
r = c.post("/api/admin/login", json={"username": "boss", "password": "correct horse battery"}, headers={"x-forwarded-for": "10.9.9.9"})
check("after 30+ wrong passwords from many addresses, the password login is locked for everyone", r.status_code == 429)
r = c.post("/api/admin/session", headers={"x-admin-token": "master-token-0123456789abcdef", "x-forwarded-for": "10.9.9.9"})
check("...but the master token still gets the admin in", r.status_code == 200 and main._is_admin(r.json()["admin_token"]))
check("the session handed out is not the master token", r.json()["admin_token"] != "master-token-0123456789abcdef")
check("a wrong token is refused", c.post("/api/admin/session", headers={"x-admin-token": "guess", "x-forwarded-for": "10.8.8.8"}).status_code == 401)
check("a session can't be swapped for another session (master token only)",
      c.post("/api/admin/session", headers={"x-admin-token": r.json()["admin_token"], "x-forwarded-for": "10.8.8.8"}).status_code == 401)
codes = [c.post("/api/admin/session", headers={"x-admin-token": "guess", "x-forwarded-for": "10.7.7.7"}).status_code for _ in range(12)]
check("guessing the token is limited per address", 429 in codes)

print("3. Thumbnails")
calls = []
class FakeRaw:
    def read(self, n, decode_content=True): return b"\xff\xd8JPEG"
class FakeResp:
    status_code = 200; headers = {"Content-Type": "image/jpeg"}; raw = FakeRaw()
    def close(self): pass
def fake_get(url, **kw):
    calls.append((url, kw.get("allow_redirects"))); return FakeResp()
orig = hv.requests.get; hv.requests.get = fake_get
db.save_home_video("ourVIDEO001", "Kenya v Egypt")
hv._KNOWN["at"] = 0
check("a video on the home screen gets its thumbnail", c.get("/api/yt-thumb/ourVIDEO001.jpg").status_code == 200)
check("...fetched without following redirects", calls and calls[-1][1] is False)
n = len(calls)
check("any other YouTube video is refused", c.get("/api/yt-thumb/dQw4w9WgXcQ.jpg").status_code == 404)
check("...without our server fetching anything", len(calls) == n)
hv.requests.get = orig

print("5. Push alert addresses")
ok = lambda e: main._valid_push_endpoint(e)
check("Chrome (FCM) accepted", ok("https://fcm.googleapis.com/fcm/send/abc"))
check("Firefox accepted", ok("https://updates.push.services.mozilla.com/wpush/v2/abc"))
check("Edge (Windows) accepted", ok("https://wns2-by3p.notify.windows.com/w/?token=abc"))
check("Safari accepted", ok("https://web.push.apple.com/abc"))
check("a Google Cloud Storage upload link is refused", not ok("https://storage.googleapis.com/attacker-bucket/x"))
check("other googleapis hosts refused", not ok("https://evil.googleapis.com/x"))
check("a login part or odd port refused", not ok("https://u:p@fcm.googleapis.com/x") and not ok("https://fcm.googleapis.com:8443/x"))
check("plain http refused", not ok("http://fcm.googleapis.com/x"))

print("6. Refresh while KHU is blocking us")
started = []
main.refresh_all_data = lambda **kw: started.append(kw)
for _ in range(3):
    db.record_scrape_result(False)
check("circuit breaker open", db.get_circuit_state()["state"] == "OPEN")
r = c.post("/api/refresh")
check("a visitor cannot force a scrape while it is open", r.status_code == 503 and not started)
r = c.post("/api/refresh", headers={"x-admin-token": "master-token-0123456789abcdef"})
check("the admin still can", r.status_code == 200)

print("7. Restored sponsor logos")
png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 40).decode()
html = base64.b64encode(b"<html><script>alert(1)</script></html>").decode()
insights.import_all({"sponsors": [
    {"id": "goodlogo", "name": "Good", "link_url": "https://example.com", "logo_mime": "image/png", "logo_b64": png, "active": 1},
    {"id": "badlogo", "name": "Bad", "link_url": "https://example.com", "logo_mime": "text/html", "logo_b64": html, "active": 1}]})
g, b = insights.get_logo("goodlogo"), insights.get_logo("badlogo")
check("a real PNG logo is restored", g and g[0] == "image/png")
check("a logo that is really a web page is dropped, never served as text/html", not b or b[0].startswith("image/"))

print()
print("RESULT:", "all checks passed" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
