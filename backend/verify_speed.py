"""Speed: finished match pages kept for hours, newest pages fetched ahead (gently, skipping kept and
live ones), and the match page carries its league code for head-to-head."""
import os, sys, tempfile, logging, time
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
from fastapi.testclient import TestClient

fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

db.init_db()
c = TestClient(main.app)
K = "https://www.kenyahockeyunion.org/joomsport_match/"
res = [{"date": f"{d:02d}-12-2026 15:00", "home_team": f"H{d}", "away_team": f"A{d}", "home_score": 1, "away_score": 0,
        "league_short": "PLM", "league": "Premier League Men", "match_url": f"{K}r{d}/"} for d in range(1, 21)]
fix = [{"date": f"{d:02d}-01-2027 15:00", "home_team": f"F{d}", "away_team": f"G{d}", "league_short": "PLW", "match_url": f"{K}f{d}/"} for d in range(1, 12)]
main.cache["fixtures_results"] = {"results": res, "fixtures": fix, "live": []}
calls = []
def fake(url):
    calls.append(url)
    if url.endswith("r20/"): return {"home_team": "H20", "away_team": "A20", "home_score": 1, "away_score": 0, "is_live": True}
    played = "/r" in url
    return {"home_team": "x", "away_team": "y", "home_score": 1 if played else None, "away_score": 0 if played else None}
main.scrape_match_detail = fake
main.MATCH_WARM_GAP_S = 0
main._match_cache.clear()
n = main._warm_match_pages()
check("newest 16 results and next 8 fixtures fetched ahead", len(calls) == 24 and f"{K}r20/" in calls and f"{K}r4/" not in calls and f"{K}f8/" in calls and f"{K}f9/" not in calls)
check("a live game is not kept", f"{K}r20/" not in main._match_cache and n == 23)
calls.clear(); main._warm_match_pages()
check("second run: only the live one is fetched again (the rest are kept)", calls == [f"{K}r20/"])
calls.clear()
r = c.get("/api/match", params={"url": f"{K}r10/"})
check("opening a warmed match does not wait on KHU", r.status_code == 200 and calls == [])
check("match page carries the league code (for head-to-head)", r.json().get("league_short") == "PLM")
check("finished matches are kept 6 hours, upcoming ones 10 minutes",
      main._match_cache_ttl({"home_score": 1, "away_score": 0}) == 21600 and main._match_cache_ttl({"home_score": None}) == 600
      and main._match_cache_ttl({"home_score": 1, "away_score": 1, "is_live": True}) == 600)
d, t = main._match_cache[f"{K}r10/"]
main._match_cache[f"{K}r10/"] = (d, time.time() - 3 * 3600)
calls.clear(); c.get("/api/match", params={"url": f"{K}r10/"})
check("a finished match 3 hours old is still served from memory", calls == [])
def boom(url): raise RuntimeError("KHU down")
main.scrape_match_detail = boom; main._match_cache.clear()
check("KHU down: warm-up gives up quietly", main._warm_match_pages() == 0)

print()
print("RESULT:", "all checks passed" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
