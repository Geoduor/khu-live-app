"""Telling Bing about new and changed pages (IndexNow): the key file matches, only what changed is sent, nothing
counts as sent until it was accepted, and nothing is ever announced from a test or a laptop."""
import os, re, sys, tempfile, logging
logging.getLogger("apscheduler").setLevel(logging.ERROR)
os.environ.pop("RENDER", None)
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import indexnow as ix
from fastapi.testclient import TestClient

fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

db.init_db(); db.init_tournament_tables()
class Http:
    def __init__(self, status): self.status, self.calls = status, []
    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers, timeout)); return type("R", (), {"status_code": self.status})()

pub = os.path.join(here, "..", "frontend", "khu-frontend", "public")
check("the key follows the protocol's rules", re.fullmatch(r"[A-Za-z0-9-]{8,128}", ix.PUBLIC_KEY) is not None)
path = os.path.join(pub, ix.PUBLIC_KEY + ".txt")
check("the key file is served from the site's root and holds only the key", os.path.exists(path) and open(path).read() == ix.PUBLIC_KEY)

urls = [("/", "hourly", "1.0", "2026-12-13"), ("/teams/a", "daily", "0.7", "2026-12-06"), ("/about.html", "yearly", "0.3"), ("/fixtures/", "hourly", "0.9", None)]
check("everything is new the first time", [p for p, _ in ix.changed(urls, {})] == ["/", "/teams/a", "/about.html", "/fixtures/"])
check("only a page whose date moved is sent again", ix.changed(urls, {"/": "2026-12-13", "/teams/a": "2026-11-29", "/about.html": "", "/fixtures/": ""}) == [("/teams/a", "2026-12-06")])

bad = Http(403); r = ix.run_once(urls, db, bad)
check("refused: nothing is marked as sent", r == {"sent": 0, "status": 403} and db.indexnow_sent() == {})
ok = Http(202); r = ix.run_once(urls, db, ok); url, body, headers, timeout = ok.calls[0]
check("accepted: sent in the documented shape, with full addresses and a time limit",
      url == "https://api.indexnow.org/indexnow" and body["host"] == "khulive.co.ke" and body["key"] == ix.PUBLIC_KEY
      and body["keyLocation"] == f"https://khulive.co.ke/{ix.PUBLIC_KEY}.txt" and body["urlList"][1] == "https://khulive.co.ke/teams/a"
      and "charset=utf-8" in headers["Content-Type"] and timeout)
check("accepted: remembered", r["sent"] == 4 and db.indexnow_sent()["/"] == "2026-12-13")
again = Http(200); ix.run_once(urls, db, again)
check("nothing changed: nothing is sent", again.calls == [])
moved = Http(200); ix.run_once([("/", "hourly", "1.0", "2026-12-20")] + urls[1:], db, moved)
check("a new result: only that page is sent", [c[1]["urlList"] for c in moved.calls] == [["https://khulive.co.ke/"]] and db.indexnow_sent()["/"] == "2026-12-20")

live = main._seo_sitemap_urls(); xml = TestClient(main.app).get("/api/seo/sitemap.xml").text
check("what is announced is exactly the public sitemap", len(live) == xml.count("<loc>") and all(f"<loc>https://khulive.co.ke{u[0]}</loc>" in xml for u in live)
      and not any(re.search(r"admin|agent|api", u[0]) for u in live))
check("tests and laptops never announce anything", main.scheduler.get_job("indexnow") is None)

print("\nRESULT:", "all checks passed" if not fails else f"{len(fails)} FAILURE(S): {fails}")
sys.exit(1 if fails else 0)
