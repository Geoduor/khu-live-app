"""Search-engine pages: real addresses for leagues, teams and seasons, escaped text,
schema.org data, sitemap, and safe 404s."""
import os, sys, json, re, tempfile, logging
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
K = "https://www.kenyahockeyunion.org"
row = lambda p, t, pts, **kw: {"position": p, "team": t, "played": 10, "won": 7, "drawn": 1, "lost": 2, "goal_diff": 12,
                              "points": pts, "team_url": f"{K}/joomsport_team/{t.lower().replace(' ', '-')}/",
                              "team_logo_url": f"{K}/wp-content/uploads/{t[:3]}.png", **kw}
main.cache["standings"] = {
    "premier_league_men": {"league": "Premier League Men", "short": "PLM", "gender": "men",
                           "standings": [row(1, "Butali Warriors", 22), row(2, "Kenya Police", 20), row(3, "Sailors <b>XI</b>", 9)]},
    "premier_league_women": {"league": "Premier League Women", "short": "PLW", "gender": "women",
                             "standings": [row(1, "Blazers", 25)]},
}
main.cache["fixtures_results"] = {
    "results": [{"date": "06-12-2026 15:00", "home_team": "Butali Warriors", "away_team": "Kenya Police", "home_score": 3,
                 "away_score": 1, "league_short": "PLM", "venue": "City Park"}],
    "fixtures": [{"date": "20-12-2099 14:00", "home_team": "Kenya Police", "away_team": "Butali Warriors",
                  "league_short": "PLM", "venue": "City Park"}],
    "_cache_scraped_at": "2026-12-13T10:00:00",
}
main._filter_future_fixtures = lambda ms: ms  # the test fixture is in the future anyway
db.save_season_snapshot("2023", "2023 season", {"leagues": [{"league": "Premier League Men", "short": "PLM",
    "standings": [{"position": 1, "team": "Butali Warriors", "played": 18, "won": 13, "drawn": 4, "lost": 1, "goal_diff": 30, "points": 43}]}],
    "results": []}, "test")

c = TestClient(main.app)

def ld_of(text):
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)
    return json.loads(m.group(1)) if m else None

r = c.get("/api/seo/leagues/premier-league-men")
t = r.text
check("league page: 200 HTML", r.status_code == 200 and r.headers["content-type"].startswith("text/html"))
check("league page: title, canonical and H1", "<title>Premier League Men table, results &amp; fixtures 2026" in t
      and '<link rel="canonical" href="https://khulive.co.ke/leagues/premier-league-men">' in t and "<h1>Premier League Men 2026" in t)
check("league page: lead sentence with the leader", "Butali Warriors top the Premier League Men table with 22 points" in t)
check("league page: table, result and fixture in the HTML", "Kenya Police" in t and '<span class="sc">3</span>' in t
      and '<div class="mc-row win">' in t and '<div class="mc-row fix">' in t)
check("league page: hero with kicker and stat chips", '<p class="kicker">PLM · 2026 season</p>' in t and 'class="chip"' in t)
check("league page: team names escaped", "Sailors &lt;b&gt;XI&lt;/b&gt;" in t and "<b>XI</b>" not in t)
check("league page: team links and app link", 'href="/teams/butali-warriors"' in t and 'href="/#/table/premier_league_men"' in t)
check("league page: logos go through the logo proxy", "/api/logo?url=https%3A%2F%2Fwww.kenyahockeyunion.org" in t)
ld = ld_of(t)
types = [g["@type"] for g in ld["@graph"]]
check("league page: breadcrumbs, organisation and upcoming match as schema.org", types[:2] == ["BreadcrumbList", "SportsOrganization"] and "SportsEvent" in types)
ev = next(g for g in ld["@graph"] if g["@type"] == "SportsEvent")
check("schema.org match has teams, start time (Kenya time) and place", ev["homeTeam"]["name"] == "Kenya Police"
      and ev["startDate"].startswith("2099-12-20T14:00:00+03:00") and ev["location"]["name"] == "City Park")
check("league page: links to the other leagues", 'href="/leagues/premier-league-women"' in t)
check("league page: unofficial notice", "not affiliated with or endorsed by the Kenya Hockey Union" in t)
check("league page: cache header for the edge", "max-age=300" in r.headers.get("cache-control", ""))
check("league page: no scripts besides schema.org data", len(re.findall(r"<script", t)) == 1)

r = c.get("/api/seo/teams/butali-warriors")
t = r.text
check("team page: lead with position, points and next match", r.status_code == 200
      and "Butali Warriors are 1st in the Premier League Men with 22 points from 10 games" in t and "Next match: against Kenya Police" in t)
check("team page: SportsTeam schema", any(g["@type"] == "SportsTeam" and g["name"] == "Butali Warriors" for g in ld_of(t)["@graph"]))
check("team page: opens the team in the app", "o=team&amp;n=Butali%20Warriors&amp;l=premier_league_men" in t)
check("team page: tricky name gets a clean address", c.get("/api/seo/teams/sailors-b-xi-b").status_code == 200)

for path in ("/api/seo/leagues", "/api/seo/teams", "/api/seo/seasons", "/api/seo/seasons/2023"):
    r = c.get(path)
    check(f"{path}: 200 with canonical", r.status_code == 200 and 'rel="canonical"' in r.text)
check("season page: champion in the lead", "Butali Warriors won the Premier League Men" in c.get("/api/seo/seasons/2023").text)
check("seasons index lists the champion", "Premier League Men: Butali Warriors" in c.get("/api/seo/seasons").text)

for path in ("/api/seo/leagues/nope", "/api/seo/teams/nobody", "/api/seo/seasons/1999", "/api/seo/seasons/%3Cscript%3E"):
    r = c.get(path)
    check(f"{path}: 404 that is not indexed", r.status_code == 404 and "noindex" in r.text and "<script>" not in r.text.split("</head>")[1])

r = c.get("/api/seo/sitemap.xml")
x = r.text
check("sitemap: XML with leagues, teams and seasons", r.headers["content-type"].startswith("application/xml")
      and "<loc>https://khulive.co.ke/leagues/premier-league-men</loc>" in x and "<loc>https://khulive.co.ke/teams/kenya-police</loc>" in x
      and "<loc>https://khulive.co.ke/seasons/2023</loc>" in x and "<loc>https://khulive.co.ke/</loc>" in x)
check("sitemap: league and team dated by their newest result, not today",
      "<loc>https://khulive.co.ke/leagues/premier-league-men</loc><lastmod>2026-12-06</lastmod>" in x
      and "<loc>https://khulive.co.ke/teams/kenya-police</loc><lastmod>2026-12-06</lastmod>" in x
      and "<loc>https://khulive.co.ke/leagues/</loc><lastmod>2026-12-06</lastmod>" in x)
check("sitemap: no made-up date where nothing has changed", "<loc>https://khulive.co.ke/teams/blazers</loc><changefreq>" in x
      and "<loc>https://khulive.co.ke/about.html</loc><changefreq>" in x
      and "<loc>https://khulive.co.ke/leagues/premier-league-women</loc><changefreq>" in x)
check("sitemap: escaped and well formed", __import__("xml.dom.minidom").dom.minidom.parseString(x) is not None)

t = c.get("/api/seo/leagues/premier-league-men").text
ld = ld_of(t)
faq = next((g for g in ld["@graph"] if g["@type"] == "FAQPage"), None)
check("league page: quick answers in the page and as FAQPage", '<h2>Quick answers</h2>' in t and faq is not None
      and faq["mainEntity"][0]["name"] == "Who is top of the Premier League Men?"
      and "Butali Warriors top the Premier League Men table with 22 points" in faq["mainEntity"][0]["acceptedAnswer"]["text"])
check("league page: latest result and next match answered in one sentence",
      "Butali Warriors 3–1 Kenya Police on Sun 06 Dec 2026, 15:00 at City Park." in t
      and "Kenya Police v Butali Warriors on Sun 20 Dec 2099, 14:00 at City Park." in t)
# The scrape stamp is server-local time (UTC on Render); the page must show it as Kenya time.
from datetime import datetime as _dt, timezone as _tz, timedelta as _td
read_at = _dt.fromisoformat("2026-12-13T10:00:00").astimezone(_tz(_td(hours=3)))
nice = f"{read_at.day} {read_at.strftime('%b %Y')}, {read_at.hour % 12 or 12}:{read_at.minute:02d} {'AM' if read_at.hour < 12 else 'PM'}"
check("league page: says when the facts were read, in Kenya time", f'class="updated">Updated <time datetime="{read_at.isoformat(timespec="minutes")}">{nice}</time>' in t
      and any(g["@type"] == "WebPage" and g.get("dateModified") == read_at.isoformat(timespec="minutes") for g in ld["@graph"]))
check("a UTC server's 10:00 scrape reads as 1:00 PM Kenya time",
      main._seo.page(path="/x", title="t", description="d", h1="h", crumbs=[("a", "/")], body="",
                     updated=_dt(2026, 12, 13, 10, 0, tzinfo=_tz.utc)).count("13 Dec 2026, 1:00 PM") == 1)
t = c.get("/api/seo/teams/butali-warriors").text
check("team page: position, last result and next match as quick answers",
      "What position are Butali Warriors in the Premier League Men?" in t and "What was Butali Warriors&#x27;s last result?" in t
      and "When do Butali Warriors play next?" in t)
check("quick answers are escaped", "<b>XI</b>" not in t)
r = c.get("/api/seo/llms.txt")
x = r.text
check("llms.txt: plain text summary with leaders and links", r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
      and x.startswith("# KHU Live\n") and "- [Premier League Men](https://khulive.co.ke/leagues/premier-league-men): Butali Warriors lead with 22 points" in x
      and "not affiliated with or endorsed by the Kenya Hockey Union" in x and f"last read on {nice}" in x)
check("404 page has no quick answers or update stamp", "Quick answers" not in c.get("/api/seo/teams/nobody").text)

main.cache["standings"] = {}
main.cache["fixtures_results"] = None
check("before the first scrape: llms.txt still answers", c.get("/api/seo/llms.txt").status_code == 200)
check("before the first scrape: league index still answers", c.get("/api/seo/leagues").status_code == 200
      and c.get("/api/seo/leagues/premier-league-men").status_code == 404)

print("\nFAILED: " + ", ".join(fails) if fails else "\nAll SEO page checks passed.")
sys.exit(1 if fails else 0)
