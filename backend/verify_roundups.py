"""Weekly round-up: written only from real results, drafts keep the admin's words,
publishing (by hand or on its own), frozen once published, safe article pages."""
import os, sys, re, json, tempfile, logging
from datetime import datetime, timedelta
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import roundups as rup
from fastapi.testclient import TestClient

fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

db.init_db()
pdate = main._parse_match_date
# a fixed week: Mon 30 Nov – Sun 6 Dec 2026
WS = datetime(2026, 11, 30)
row = lambda p, t, pts: {"position": p, "team": t, "played": 10, "won": 5, "drawn": 1, "lost": 4, "goal_diff": 3, "points": pts}
PLM = [row(1, "Butali Warriors", 25), row(2, "Kenya Police", 22), row(3, "Wazalendo", 18), row(6, "Sailors", 9), row(8, "Greensharks", 5)]
PLW = [row(1, "Blazers", 28), row(2, "Sliders", 28)]
results = [
    {"date": "05-12-2026 15:00", "home_team": "Butali Warriors", "away_team": "Kenya Police", "home_score": 3, "away_score": 1, "league_short": "PLM", "venue": "City Park"},
    {"date": "06-12-2026 11:00", "home_team": "Butali Warriors", "away_team": "Sailors", "home_score": 6, "away_score": 0, "league_short": "PLM"},
    {"date": "06-12-2026 13:00", "home_team": "Wazalendo", "away_team": "Greensharks", "home_score": 1, "away_score": 2, "league_short": "PLM"},
    {"date": "06-12-2026 15:00", "home_team": "Blazers", "away_team": "Sliders", "home_score": 2, "away_score": 2, "league_short": "PLW"},
    {"date": "28-11-2026 15:00", "home_team": "Old", "away_team": "Week", "home_score": 9, "away_score": 9, "league_short": "PLM"},
    {"date": "05-12-2026 09:00", "home_team": "No", "away_team": "Score", "home_score": None, "away_score": None, "league_short": "PLM"},
]
fixtures = [{"date": "12-12-2026 15:00", "home_team": "Kenya Police", "away_team": "Wazalendo", "league_short": "PLM", "venue": "City Park"},
            {"date": "12-12-2026 17:00", "home_team": "Sailors", "away_team": "Parkroad", "league_short": "PLM", "venue": "City Park", "status_info": {"status": "postponed"}},
            {"date": "30-12-2026 15:00", "home_team": "Far", "away_team": "Away", "league_short": "PLM"}]
leagues = [("PLM", "Premier League Men", PLM), ("PLW", "Premier League Women", PLW)]

d = rup.build(WS, results, fixtures, leagues, pdate)
plm = d["sections"][0]
check("only that week's finished results are used", d["matches"] == 4 and d["goals"] == 17)
check("address and dates", d["slug"] == "kenya-hockey-round-up-2026-12-06" and d["days"] == "Sat 5 – Sun 6 Dec 2026")
check("headline is the biggest story (a surprise result)", "Wazalendo 1–2 Greensharks" in d["title"])
check("surprise result written as one", any("surprise" in s and "Greensharks, 8th in the table, beat 3rd-placed Wazalendo 2–1 away from home" in s for s in plm["sentences"]))
check("big win written as one", any("6–0" in s and "Sailors" in s for s in plm["sentences"]))
check("table sentence with the gap", plm["table_sentence"] == "Butali Warriors lead the table on 25 points, 3 points clear of Kenya Police.")
check("level at the top", d["sections"][1]["table_sentence"].startswith("Blazers and Sliders are level at the top on 28 points"))
check("a draw is a draw", any("2–2" in s and "Blazers" in s for s in d["sections"][1]["sentences"]))
check("coming up: only next week's fixtures, without the postponed one", [m["home_team"] for m in plm["next"]] == ["Kenya Police"])
check("every number in the text comes from the results", all(re.findall(r"\d+–\d+", s)[0] in {"3–1", "6–0", "2–1", "2–2", "1–2"}
      for sec in d["sections"] for s in sec["sentences"] if re.findall(r"\d+–\d+", s)))
check("same input, same words (rebuilds read the same)", rup.build(WS, results, fixtures, leagues, pdate) == d)
check("a week without results gets no article", rup.build(datetime(2026, 7, 6), results, fixtures, leagues, pdate) == {})
check("last full week runs Monday to Sunday", rup.last_full_week(datetime(2026, 12, 7, 9, 0)) == (WS, WS + timedelta(days=7)))

# KHU's real data: positions and points as text, scores sometimes text too
PLMs = [{**r, "position": str(r["position"]), "points": str(r["points"])} for r in PLM]
res_s = [{**m, "home_score": (str(m["home_score"]) if m["home_score"] is not None else None)} for m in results]
ds = rup.build(WS, res_s, fixtures, [("PLM", "Premier League Men", PLMs)], pdate)
check("works with KHU's text positions, points and scores", ds["matches"] == 4
      and any("8th in the table" in x for x in ds["sections"][0]["sentences"])
      and ds["sections"][0]["table_sentence"].endswith("3 points clear of Kenya Police."))
check("junk scores are skipped, not crashed on", rup.build(WS, [{**results[0], "home_score": "W/O"}], [], leagues, pdate) == {})

# wording never repeats inside one league (two upsets, two 5-0 wins)
rep = [{"date": "05-12-2026 15:00", "home_team": "Thika Rovers", "away_team": "Maasai Mara", "home_score": 5, "away_score": 0, "league_short": "PLM"},
       {"date": "06-12-2026 15:00", "home_team": "Chuka University", "away_team": "Maasai Mara", "home_score": 5, "away_score": 0, "league_short": "PLM"},
       {"date": "05-12-2026 13:00", "home_team": "KCA", "away_team": "Tigers", "home_score": 0, "away_score": 1, "league_short": "PLM"},
       {"date": "06-12-2026 13:00", "home_team": "Mvita", "away_team": "UON", "home_score": 1, "away_score": 2, "league_short": "PLM"}]
ptab = [row(1, "KCA", 22), row(4, "Mvita", 15), row(7, "Tigers", 9), row(8, "UON", 8)]
sr = rup.build(WS, rep, [], [("PLM", "Premier League Men", ptab)], pdate)["sections"][0]["sentences"]
stems = [re.sub(r"[A-Z][\w ]*?(?= |,|$)", "", x)[:18] for x in sr]
check("no two sentences in a league start the same way", len(sr) == 4 and len({x.split(",")[0].split(" ")[0] + x[-12:] for x in sr}) == 4
      and sum(x.startswith("The surprise of the week") for x in sr) == 1)

# ── storage, editing, publishing ────────────────────────────────────────────
check("new week becomes a draft", db.save_roundup_draft(d) == "created")
db.update_roundup(d["slug"], edit={"note": "Great weekend at City Park."})
d2 = dict(d, intro="Rewritten intro")
check("rewriting a draft keeps the admin's words", db.save_roundup_draft(d2) == "updated"
      and db.get_roundup(d["slug"])["edit"]["note"] == "Great weekend at City Park."
      and db.get_roundup(d["slug"])["data"]["intro"] == "Rewritten intro")
check("drafts are not public", db.list_roundups(published_only=True) == [])

c = TestClient(main.app)
H = {"x-admin-token": "tok-123"}
check("admin endpoints need the token", c.get("/api/admin/roundups").status_code == 401
      and c.put(f"/api/admin/roundups/{d['slug']}", json={"note": "x"}).status_code == 401
      and c.post(f"/api/admin/roundups/{d['slug']}/publish").status_code == 401
      and c.post("/api/admin/roundups/build", json={}).status_code == 401)
check("draft page is not public", c.get(f"/api/seo/news/{d['slug']}").status_code == 404)
lst = c.get("/api/admin/roundups", headers=H).json()
check("admin list shows the draft, its text and auto-publish hours", lst["roundups"][0]["status"] == "draft"
      and "Butali Warriors" in lst["roundups"][0]["sections"][0]["text"] and lst["auto_publish_hours"] == 8)

r = c.put(f"/api/admin/roundups/{d['slug']}", headers=H, json={"title": "Butali stay top <script>alert(1)</script>",
          "note": "Great weekend at City Park.\n\nSee you next week & bring friends <b>!</b>"})
check("admin can change title and note", r.status_code == 200)
check("the admin page's POST edit works the same way", c.post(f"/api/admin/roundups/{d['slug']}/edit", headers=H,
      json={"title": "Butali stay top <script>alert(1)</script>", "note": "Great weekend at City Park.\n\nSee you next week & bring friends <b>!</b>"}).status_code == 200
      and c.post(f"/api/admin/roundups/{d['slug']}/edit", json={"note": "x"}).status_code == 401)
check("publish", c.post(f"/api/admin/roundups/{d['slug']}/publish", headers=H).status_code == 200)
p = c.get(f"/api/seo/news/{d['slug']}")
t = p.text
check("article is live", p.status_code == 200 and '<link rel="canonical" href="https://khulive.co.ke/news/kenya-hockey-round-up-2026-12-06">' in t)
check("admin's words escaped, never run", "<script>alert(1)</script>" not in t and "&lt;script&gt;" in t and "&lt;b&gt;!&lt;/b&gt;" in t)
check("note split into paragraphs", '<p class="story">Great weekend at City Park.</p><p class="story">See you next week &amp; bring friends' in t)
check("result of the week spotlight", 'Result of the week' in t and 'class="spot-score"' in t)
check("article has the results, table sentence and coming-up list", '<span class="sc">3</span>' in t and "3 points clear of Kenya Police" in t and "Coming up" in t)
ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', t, re.S).group(1))
art = next(g for g in ld["@graph"] if g["@type"] == "NewsArticle")
check("NewsArticle schema with date and publisher", art["datePublished"].endswith("+03:00") and art["publisher"]["name"] == "KHU Live")
check("only the schema script on the page", len(re.findall(r"<script", t)) == 1)
check("news index lists it", d["slug"] in c.get("/api/seo/news").text)
check("home-screen link points at it", c.get("/api/roundups/latest").json()["url"] == f"/news/{d['slug']}")
check("sitemap lists it", f"https://khulive.co.ke/news/{d['slug']}" in c.get("/api/seo/sitemap.xml").text)
check("a published round-up is frozen", db.save_roundup_draft(dict(d, intro="changed")) == "kept"
      and db.get_roundup(d["slug"])["data"]["intro"] == "Rewritten intro")
check("hide takes it down", c.post(f"/api/admin/roundups/{d['slug']}/hide", headers=H).status_code == 200
      and c.get(f"/api/seo/news/{d['slug']}").status_code == 404 and c.get("/api/roundups/latest").json() == {})
check("bad addresses are 404", c.get("/api/seo/news/..%2Fetc").status_code == 404 and c.get("/api/seo/news/NOPE").status_code == 404)
check("the backup needs the admin's login", c.get("/api/admin/backup/download").status_code == 401)
bk = c.get("/api/admin/backup/download", headers=H).json()
check("the backup downloaded from the admin page is the whole one", {"results", "agents", "shop", "added_fixtures", "derived_leagues", "roundups", "matches"} <= set(bk))
before = db.get_roundup(d["slug"])
conn = db.get_connection(); conn.execute("DELETE FROM roundups"); conn.commit(); conn.close()
check("a restore brings the round-up back with its status and the admin's words", c.post("/api/admin/restore", headers=H, json={"roundups": bk["roundups"]}).status_code == 200
      and db.get_roundup(d["slug"]) == before and before["status"] == "hidden")
db.update_roundup(d["slug"], edit={"note": "Newer words"})
c.post("/api/admin/restore", headers=H, json={"roundups": bk["roundups"] + [{"slug": "bad", "week_start": "2026-01-05", "status": "??", "data": {}, "created_at": ""}]})
check("a round-up still here is not overwritten, a damaged one is left out", db.get_roundup(d["slug"])["edit"]["note"] == "Newer words" and not db.get_roundup("bad"))
check("unknown action refused", c.post(f"/api/admin/roundups/{d['slug']}/delete", headers=H).status_code == 404)

# ── auto-publish ────────────────────────────────────────────────────────────
d3 = dict(d, slug="kenya-hockey-round-up-2026-11-29", week_start="2026-11-23")
d4 = dict(d, slug="kenya-hockey-round-up-2026-11-22", week_start="2026-11-16")
db.save_roundup_draft(d3); db.save_roundup_draft(d4)
db.update_roundup(d4["slug"], edit={"hold": True})
check("not yet due: nothing published", db.publish_due_roundups(8) == [])
conn = db.get_connection(); conn.execute("UPDATE roundups SET created_at = ?", ((datetime.now() - timedelta(hours=9)).isoformat(),)); conn.commit(); conn.close()
done = db.publish_due_roundups(8)
check("due drafts publish on their own; held ones wait", done == [d3["slug"]] and db.get_roundup(d4["slug"])["status"] == "draft")
check("0 hours means never on its own", db.publish_due_roundups(0) == [])

# ── building through the endpoint ───────────────────────────────────────────
check("build refuses an unfinished week", c.post("/api/admin/roundups/build", headers=H, json={"week_start": "2099-01-05"}).status_code == 400)
check("build refuses bad dates", c.post("/api/admin/roundups/build", headers=H, json={"week_start": "5/12/2026"}).status_code == 400)
main.cache["standings"] = {"premier_league_men": {"league": "Premier League Men", "short": "PLM", "standings": PLM}}
main.cache["fixtures_results"] = {"results": results, "fixtures": fixtures}
monday = (datetime.now() - timedelta(days=120)).strftime("%Y-%m-%d")
r = c.post("/api/admin/roundups/build", headers=H, json={"week_start": monday}).json()
check("a quiet week says so instead of writing an empty article", r["state"] == "none")

print("\nFAILED: " + ", ".join(fails) if fails else "\nAll round-up checks passed.")
sys.exit(1 if fails else 0)
