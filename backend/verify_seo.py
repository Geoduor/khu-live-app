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
check("league page: logos come from this website, through the logo proxy", 'src="/api/logo?url=https%3A%2F%2Fwww.kenyahockeyunion.org' in t)
ld = ld_of(t)
types = [g["@type"] for g in ld["@graph"]]
check("league page: breadcrumbs, organisation and upcoming match as schema.org", types[:2] == ["BreadcrumbList", "SportsOrganization"] and "SportsEvent" in types)
ev = next(g for g in ld["@graph"] if g["@type"] == "SportsEvent")
check("schema.org match has teams, start time (Kenya time) and place", ev["homeTeam"]["name"] == "Kenya Police"
      and ev["startDate"].startswith("2099-12-20T14:00:00+03:00") and ev["location"]["name"] == "City Park")
check("...and what Google suggests besides: description, picture, end, organiser, performers; no price, which nobody told us",
      ev["description"].startswith(f"Kenya Police against {ev['awayTeam']['name']} in the Premier League Men: Sun 20 Dec 2099, 14:00, City Park. ") and ev["image"] == ["https://khulive.co.ke/og-logo.png"]
      and ev["endDate"].startswith("2099-12-20T15:30:00+03:00") and ev["organizer"]["name"] == "Kenya Hockey Union" and ev["performer"] == [ev["homeTeam"], ev["awayTeam"]]
      and "offers" not in ev and "superEvent" not in ev)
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
check("seasons index lists the champion", '<a href="/seasons/2023">2023</a></td><td class="t">Butali Warriors</td>' in c.get("/api/seo/seasons").text)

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
check("league page: each section opens with the question and a one-sentence answer",
      '<h2>Who is top of the Premier League Men table?</h2><p class="answer">Butali Warriors top the Premier League Men table with 22 points' in t
      and '<h2>What are the latest Premier League Men results?</h2><p class="answer">The latest was Butali Warriors 3–1 Kenya Police' in t
      and '<h2>When is the next Premier League Men match?</h2><p class="answer">Next up: Kenya Police v Butali Warriors' in t)
check("league page: quick answers in the page and as FAQPage, asking other things", '<h2>Quick answers</h2>' in t and faq is not None
      and faq["mainEntity"][0]["name"] == "How many teams are in the Premier League Men?"
      and faq["mainEntity"][0]["acceptedAnswer"]["text"].startswith("3 teams this season: Butali Warriors, Kenya Police")
      and "every 15 minutes, and every 2 minutes while games are on; this page was last updated" in faq["mainEntity"][1]["acceptedAnswer"]["text"]
      and faq["mainEntity"][2]["acceptedAnswer"]["text"].startswith("No. KHU Live is an unofficial fan app"))
check("league page: latest result and next match answered in one sentence",
      "Butali Warriors 3–1 Kenya Police on Sun 06 Dec 2026, 15:00 at City Park." in t
      and "Kenya Police v Butali Warriors on Sun 20 Dec 2099, 14:00 at City Park." in t)
# The scrape stamp is server-local time (UTC on Render); the page must show it as Kenya time.
from datetime import datetime as _dt, timezone as _tz, timedelta as _td
read_at = _dt.fromisoformat("2026-12-13T10:00:00").astimezone(_tz(_td(hours=3)))
nice = f"{read_at.day} {read_at.strftime('%b %Y')}, {read_at.hour % 12 or 12}:{read_at.minute:02d} {'AM' if read_at.hour < 12 else 'PM'}"
check("league page: says who wrote it and when the facts were read, in Kenya time",
      f'class="updated">By <a href="/about.html">KHU Live</a> · Updated <time datetime="{read_at.isoformat(timespec="minutes")}">{nice}</time>' in t
      and any(g["@type"] == "WebPage" and g.get("dateModified") == read_at.isoformat(timespec="minutes")
              and g["author"]["name"] == "KHU Live" and g["publisher"]["url"] == "https://khulive.co.ke/about.html" for g in ld["@graph"]))
check("a UTC server's 10:00 scrape reads as 1:00 PM Kenya time",
      main._seo.page(path="/x", title="t", description="d", h1="h", crumbs=[("a", "/")], body="",
                     updated=_dt(2026, 12, 13, 10, 0, tzinfo=_tz.utc)).count("13 Dec 2026, 1:00 PM") == 1)
t = c.get("/api/seo/teams/butali-warriors").text
check("team page: last result, next match and position as questions with answers",
      '<h2>How did Butali Warriors do in their last match?</h2><p class="answer">Butali Warriors 3–1 Kenya Police on Sun 06 Dec 2026' in t
      and '<h2>When do Butali Warriors play next?</h2><p class="answer">Kenya Police v Butali Warriors' in t
      and '<h2>Where are Butali Warriors in the Premier League Men table?</h2><p class="answer">Butali Warriors are 1st with 22 points' in t)
check("team page: its own quick answers", "Which league do Butali Warriors play in?" in t and "How often are Butali Warriors&#x27;s results updated?" in t)
check("team page: title leads with the position and the year", re.search(r"<title>Butali Warriors: 1st in the Premier League Men 20\d\d, results &amp; fixtures", t) is not None)
check("team page: links to its league and the teams next to it in the table",
      '<a href="/leagues/premier-league-men">Premier League Men table, results and fixtures</a>' in t and '<a href="/teams/kenya-police">Kenya Police (2nd)</a>' in t)
t3 = c.get("/api/seo/teams/sailors-b-xi-b").text
check("a team in the middle links to both neighbours", 'href="/teams/kenya-police"' in t3 and "More from the Premier League Men" in t3)
t4 = c.get("/api/seo/seasons/2023").text
check("season page: who won, answered over the final table", '<h2>Who won the Premier League Men in the 2023 season?</h2><p class="answer">Butali Warriors won the Premier League Men with 43 points.' in t4)
check("quick answers are escaped", "<b>XI</b>" not in t)
r = c.get("/api/seo/llms.txt")
x = r.text
check("llms.txt: plain text summary with leaders and links", r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
      and x.startswith("# KHU Live\n") and "- [Premier League Men](https://khulive.co.ke/leagues/premier-league-men): Butali Warriors lead with 22 points" in x
      and "not affiliated with or endorsed by the Kenya Hockey Union" in x and f"last read on {nice}" in x)
check("404 page has no quick answers, byline or update stamp", "Quick answers" not in c.get("/api/seo/teams/nobody").text
      and 'class="updated"' not in c.get("/api/seo/teams/nobody").text)

# Games that are off or moved, and games without a time or a day: readers and Google hear the same.
fx = lambda away, day: {"date": day, "home_team": "Butali Warriors", "away_team": away, "league_short": "PLM", "venue": "City Park"}
kept, games = main.cache["fixtures_results"]["fixtures"], [fx("Wazalendo", "10-01-2099 14:00"), fx("Strathmore", "11-01-2099 14:00"), fx("Parkroad", "12-01-2099 14:00"),
                                                           fx("Kenya Police", "13-01-2099"), fx("Greensharks", "")]
main.cache["fixtures_results"]["fixtures"] = games
for m, status, new_day in zip(games, ("postponed", "cancelled", "rescheduled"), ("", "", "20-01-2099 16:00")):
    db.set_match_status(main._match_key(m), status, new_date=new_day)
main._status_changed()
for path in ("leagues/premier-league-men", "teams/butali-warriors"):
    t = c.get(f"/api/seo/{path}").text
    told = {g["awayTeam"]["name"]: g for g in ld_of(t)["@graph"] if g["@type"] == "SportsEvent"}
    check(f"{path}: the next match is one that goes ahead, the soonest", "Butali Warriors v Kenya Police on Tue 13 Jan 2099 at City Park." in t)
    check(f"{path}: a postponed and a cancelled game say so to readers", "<b>Postponed</b> · Sat 10 Jan · 14:00 · City Park" in t and "<b>Cancelled</b> · Sun 11 Jan" in t and t.count('class="mc-when"><b>') == 2)
    check(f"{path}: ...and to Google, on the day they were meant for", [(told[x]["eventStatus"].split("/")[-1], told[x]["startDate"]) for x in ("Wazalendo", "Strathmore")]
          == [("EventPostponed", "2099-01-10T14:00:00+03:00"), ("EventCancelled", "2099-01-11T14:00:00+03:00")] and "City Park, postponed." in told["Wazalendo"]["description"])
    check(f"{path}: a game with a new day tells Google both days", (told["Parkroad"]["eventStatus"].split("/")[-1], told["Parkroad"]["startDate"], told["Parkroad"]["previousStartDate"])
          == ("EventRescheduled", "2099-01-20T16:00:00+03:00", "2099-01-12T14:00:00+03:00") and "previousStartDate" not in told["Wazalendo"])
    check(f"{path}: no made-up midnight for a game without a time, and no event without a day", told["Kenya Police"]["startDate"] == "2099-01-13" and "endDate" not in told["Kenya Police"]
          and told["Kenya Police"]["eventStatus"].endswith("/EventScheduled") and "Greensharks" not in told and "Greensharks" in t)
playoffs, main._po.GAMES = main._po.GAMES, {}  # they are fixtures too, and sooner than these
t = c.get("/api/seo/results").text
main._po.GAMES = playoffs
check("results page: the next match is one that goes ahead too", "Butali Warriors v Kenya Police (Premier League Men) on Tue 13 Jan 2099." in t and "Wazalendo" not in t and "Strathmore" not in t)
for m in games[:3]:
    db.clear_match_status(main._match_key(m), "test")
main._status_changed()
main.cache["fixtures_results"]["fixtures"] = kept

# The Leagues page: the top of every table, the National League's zones together.
t = c.get("/api/seo/leagues").text
check("leagues page: team names are escaped", "Sailors &lt;b&gt;XI&lt;/b&gt;" in t and "Sailors <b>" not in t)
lg = lambda key, n, **kw: {"league": main.LEAGUES[key]["name"], "short": main.LEAGUES[key]["short"],
                           "standings": [row(i, f"{main.LEAGUES[key]['short']} team {i}.", 40 - i, **kw) for i in range(1, n + 1)]}
main.cache["standings"] = {"premier_league_men": lg("premier_league_men", 10), "premier_league_women": lg("premier_league_women", 6),
                           "national_league_men_ez": lg("national_league_men_ez", 7),
                           "national_league_men_cz": {**lg("national_league_men_cz", 7), "standings": [row(1, "Not Started", 0, played=0)]}}
t = c.get("/api/seo/leagues").text
answers = re.findall(r'<p class="answer">(.*?)</p>', t)
check("leagues page: one named table for every league", t.count("<table") == 4 and t.count('aria-label="Premier League Men table"') == 1)
check("leagues page: the top five, with a link to the rest", "PLM team 5." in t and "PLM team 6." not in t
      and '<a class="all" href="/leagues/premier-league-men">All 10 teams, results and fixtures</a>' in t)
check("leagues page: never hides a single team", "PLW team 6." in t
      and '<a class="all" href="/leagues/premier-league-women">Results and fixtures</a>' in t)
check("leagues page: Premier first, then the National League zones under one heading",
      0 < t.index('<h2 id="premier-league">') < t.index('<h2 id="national-league">') < t.index("Eastern Zone</a></h3>") < t.index("Central Zone</a></h3>")
      and t.count("<h2 id=") == 2 and 'href="#national-league">National</a>' in t and "#super-league" not in t)
check("leagues page: says who leads, and names nobody before a game is played",
      answers == ["PLM team 1. lead the men&#x27;s table with 39 points and PLW team 1. the women&#x27;s with 39.",
                  "NLM-EZ team 1. lead the Eastern Zone with 39 points."])

main.cache["standings"] = {}
main.cache["fixtures_results"] = None
check("before the first scrape: llms.txt still answers", c.get("/api/seo/llms.txt").status_code == 200)
check("before the first scrape: league index still answers", "Tables are loading" in c.get("/api/seo/leagues").text
      and c.get("/api/seo/leagues/premier-league-men").status_code == 404)

print("\nFAILED: " + ", ".join(fails) if fails else "\nAll SEO page checks passed.")
sys.exit(1 if fails else 0)
