"""Search-engine pages for tournaments, latest results and fixtures: who won (never guessed), how Kenya did, pool tables,
shoot-outs, upcoming and live events, escaping, schema.org data, sitemap and safe 404s."""
import os, sys, json, re, tempfile, logging
from datetime import date, datetime, timedelta
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import seo_tournaments as st
import tournaments as tn
from fastapi.testclient import TestClient

fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

db.init_db(); db.init_tournament_tables()
c = TestClient(main.app)
text = lambda h: re.sub(r"\s+", " ", main._seo.html.unescape(re.sub(r"<[^>]+>", " ", h)))
def ld_of(t):
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)
    return json.loads(m.group(1))["@graph"] if m else []
_n = 0
def game(tid, stage, h, a, hs=None, as_=None, when="2026-10-24 10:00", so=(None, None), by="Results sheet"):
    global _n
    _n += 1
    div, _, name = stage.partition(" – ")
    return dict(match_id=f"{tid}-{_n}", tournament_id=tid, stage=stage, group_name=f"{div} {name}" if "Pool" in name else "", home_team=h, away_team=a,
                home_score=hs, away_score=as_, home_so=so[0], away_so=so[1], date=when, venue="", entered_by=by)

# --- a finished club tournament: one final on a shoot-out, one level semi-final with no shoot-out recorded
CUP = {"id": "lake-cup", "name": "Lake Cup <b>4th</b> Edition", "start_date": "2026-10-23", "end_date": "2026-10-26", "venue": "Kisumu Simba",
       "status": "upcoming", "description": "Played by the lake & open to all.\nTeams — Men Pool A: Otters, Kites"}
cup = [game("lake-cup", "Men – Pool A", "Otters", "Kites", 2, 0, "2026-10-24 09:00"), game("lake-cup", "Men – Pool A", "Herons", "Kites", 1, 1, "2026-10-24 09:30"),
       game("lake-cup", "Men – Pool A", "Otters", "Herons", 0, 1, "2026-10-24 10:00"),
       game("lake-cup", "Men – Semi-final", "Otters", "Kites", 0, 0, "2026-10-25 09:00"), game("lake-cup", "Men – Semi-final", "Herons", "Swifts", 3, 1, "2026-10-25 09:30"),
       game("lake-cup", "Men – 3rd/4th Place", "Kites", "Swifts", 1, 0, "2026-10-25 11:00"),
       game("lake-cup", "Men – Final", "Otters", "Herons", 1, 1, "2026-10-25 12:00", so=(3, 2)),
       game("lake-cup", "Women – Final", "Lilies", "Reeds", 0, 2, "2026-10-25 13:00"),
       game("lake-cup", "Exhibition – Kids", "Ducklings", "Tadpoles", when="2026-10-25 08:00")]
db.save_tournament(CUP)
for m in cup: db.save_tournament_match(m)
r = c.get("/api/seo/tournaments/lake-cup"); t = r.text; p = text(t)
check("finished: 200 HTML with its own canonical address", r.status_code == 200 and '<link rel="canonical" href="https://khulive.co.ke/tournaments/lake-cup">' in t)
check("finished: title says results and carries the year", "<title>Lake Cup &lt;b&gt;4th&lt;/b&gt; Edition 2026: results, tables &amp; winners | KHU Live</title>" in t)
check("finished: names both winners, the men's on a shoot-out",
      "Otters won the men's title, beating Herons 3–2 on a shoot-out after a 1–1 draw in the final. Reeds won the women's title, beating Lilies 2–0 in the final." in p)
check("a level knockout game with no shoot-out says who went through, not how", "Otters went through" in p and "Kites went through" not in p)
check("finished: knockouts run from the final back", p.index("Men's knockout games") < p.index("Final Otters 1–1 Herons") < p.index("3rd place Kites 1–0 Swifts") < p.index("Semi-final Herons 3–1 Swifts"))
check("finished: pool table with points", re.search(r'<td class="t">Herons</td><td>2</td><td>1</td><td>1</td><td>0</td><td class="x">1</td><td class="pts">4</td>', t) is not None)
check("dates are the days it was played on, not the saved ones", "24–25 Oct 2026 · Kisumu Simba" in p)
check("exhibition games are not counted, tabled or won", "Tadpoles" not in p and "Exhibition" not in p)
check("names and the description are escaped", "<b>4th</b>" not in t and "Played by the lake &amp; open to all." in t)
check("team lines stay out of the about text", "Teams — Men Pool A" not in p)
check("finished: no made-up updated time", "Updated" not in p)
ev = next(g for g in ld_of(t) if g["@type"] == "SportsEvent")
check("schema.org event with dates, place and teams", ev["startDate"] == "2026-10-24" and ev["endDate"] == "2026-10-25" and ev["location"]["name"] == "Kisumu Simba"
      and {"@type": "SportsTeam", "name": "Otters"} in ev["competitor"])
check("...and what Google suggests: description, picture, performers; nobody has said who runs it", ev["performer"] == ev["competitor"] and ev["description"].startswith("Otters")
      and ev["image"] == ["https://khulive.co.ke/og-logo.png"] and "organizer" not in ev and "offers" not in ev)
run_by = lambda text, name="Fest": st.organiser({"name": name, "start_date": "2026-12-05", "description": text}).get("name")
for said, who in (("Every team plays 3 games. Hosted by Twinkle Hockey Club. Fixtures from the poster.", "Twinkle Hockey Club"),
                  ("Africa's championship, run by the African Hockey Federation, with", "African Hockey Federation"),
                  ("Organised by the University of Nairobi in May", "University of Nairobi"), ("Nyota Hockey Fest 2026 is hosted by Twinkle Hockey Club.", "Twinkle Hockey Club"),
                  ("A two-day tournament organised by KHU.", "Kenya Hockey Union"), ("Hosted by St. Mary's School, Yala.", "St. Mary's School"),
                  ("Hosted by Strathmore University Saturday 5 December", "Strathmore University"), ("Hosted by Kenya Police S.C. on Saturday.", "Kenya Police"),
                  ("The 2025 edition was hosted by Egypt. Run by the African Hockey Federation", "African Hockey Federation")):
    check(f"who runs it: {said}", run_by(said) == who)
check("who runs it: FIH, for its own tournaments", run_by("", "FIH Youth World Cup") == "International Hockey Federation (FIH)")
for said in ("Run by volunteers. Played by the lake.", "An independent festival, not organised by the Kenya Hockey Union.", "It is not run by the Kenya Hockey Union.", "Hosted by Kisumu.",
             "Hosted by Kenya in July.", "Run by John Mwangi.", "Hosted by TBC.", "The 2025 edition, hosted by Sikh Union Club, had 12 teams.", "Last year's tournament, hosted by Sikh Union Club, had 12 teams.",
             "Hosted by Sikh Union Club in 2025.", "Played at Dashmesh Stadium, run by the Sikh Union Club.", "Teams come from the leagues run by the Kenya Hockey Union."):
    check(f"nobody is named when it is not clear: {said}", run_by(said) is None)
soon = {"id": "open", "name": "Kisumu Open", "start_date": "2027-05-01", "end_date": "2027-05-02", "venue": "Kisumu",
        "description": "Teams — Men Pool A: Strikers, Bay, TBC, Winner Pool B\nTeams — Women: strikers, To be confirmed"}
kw = st.tournament_page(soon, [], [], [], date(2026, 12, 27))
check("no games yet: Google hears each team once, and no slots", [x["name"] for x in kw["jsonld"][0]["performer"]] == ["Bay", "Strikers"] and kw["chips"] == [(3, "teams")])
check("no event for Google without a day or a place", not st.tournament_page({**soon, "start_date": "", "end_date": ""}, [], [], [], date(2026, 12, 27))["jsonld"]
      and not st.tournament_page({**soon, "venue": ""}, [], [], [], date(2026, 12, 27))["jsonld"])
check("links back into the app's tournament", 'href="/#/tournaments/t/lake-cup"' in t)
check("one script only: the schema.org data", len(re.findall(r"<script", t)) == 1)

# --- nothing is guessed
level = [game("x", "Men – Final", "A", "B", 1, 1)]
check("a level final with no shoot-out has no winner", st.finals(level) and st.title_sentence("Men", level[0]) == "" and st.winners_short(level) == "")
check("two teams still in it after a level quarter-final: nobody 'went through'",
      st.went_through(game("x", "Men – QF", "A", "B", 0, 0), [game("x", "Men – SF", "A", "B")]) == "")
check("stage codes read as words", [st.stage_label(s) for s in ("SF", "Quarter-finals", "9/12", "3/4", "3rd/4th Place", "Pool A")]
      == ["Semi-final", "Quarter-final", "9th–12th place", "3rd place", "3rd place", "Pool A"])

# --- Kenya at an international event
INT = {"id": "u18-cup", "name": "Youth Hockey5s Cup 2026", "start_date": "2026-12-05", "end_date": "2026-12-12", "venue": "Cairo", "status": "upcoming", "description": ""}
intl = [game("u18-cup", "Men – Pool C", "Kenya", "Austria", 3, 4, "2026-12-09 10:00", by="fih-feed"), game("u18-cup", "Men – Pool C", "Egypt", "Kenya", 5, 7, "2026-12-10 10:00", by="fih-feed"),
        game("u18-cup", "Men – 7/8", "Kenya", "Nigeria", 3, 4, "2026-12-12 10:00", by="fih-feed"),
        game("u18-cup", "Women – 7/8", "Kenya", "Nigeria", 1, 2, "2026-12-12 09:00", by="fih-feed"),
        game("u18-cup", "Men – Final", "India", "Spain", 8, 5, "2026-12-12 18:00", by="fih-feed"), game("u18-cup", "Women – Final", "India", "Ukraine", 3, 2, "2026-12-12 17:00", by="fih-feed")]
db.save_tournament(INT)
for m in intl: db.save_tournament_match(m)
p = text(c.get("/api/seo/tournaments/u18-cup").text)
check("Kenya's result comes first, from the scores", "How did Kenya do at the Youth Hockey5s Cup 2026?" in p and "Kenya's men finished 8th (won 1, drew 0, lost 2) and Kenya's women finished 8th (won 0, drew 0, lost 1)." in p
      and p.index("How did Kenya do") < p.index("Who won the"))
check("same winner twice is said once", "Kenya's men and women both finished 8th. Won by India (men and women)." in p)
check("a club tournament has no Kenya section", "How did Kenya do" not in text(t))
check("FIH scores are credited to FIH", "FIH, the International Hockey Federation: its official match data." in p)

# --- before and during an event
today = date(2027, 1, 23)
JAC = {"id": "jac", "name": "Junior Africa Cup 2027", "start_date": "2027-01-22", "end_date": "2027-01-30", "venue": "Sikh Union, Nairobi", "status": "upcoming",
       "description": "Teams — Men Pool A: Kenya, Egypt\nTeams — Exhibition: Schools Select"}
kw = st.tournament_page(JAC, [], [], [], date(2026, 12, 23)); b = text(kw["body"])
check("upcoming: opens with when and where, and lists the confirmed teams", "The Junior Africa Cup 2027 is on 22–30 Jan 2027 at Sikh Union, Nairobi." in b and "Men Pool A Kenya, Egypt" in b
      and "dates, teams & fixtures" in kw["title"] and not any(q.startswith("When and where") for q, _ in kw["faq"]))
check("upcoming: claims no games, goals or winners", kw["chips"] == [(2, "teams")] and "won" not in b.lower())
live = [game("jac", "Men – Pool A", "Kenya", "Egypt", 2, 2, "2027-01-22 14:00"), game("jac", "Men – Pool A", "Kenya", "Ghana", None, None, "2027-01-24 14:00")]
kw = st.tournament_page(JAC, live, tn.compute_group_tables(live), [], today); b = text(kw["body"])
check("live: latest score and games still to come", "Kenya 2–2 Egypt (Men, Pool A). 1 of 2 games have been played." in b and "Kenya v Ghana" in b and "live scores" in kw["title"])
check("live: Kenya so far, no final position", "How are Kenya doing" in b and "Kenya's men have played 1 (won 0, drew 1, lost 0)." in b)
check("last day: over only when every final has a winner", st.phase(JAC, [game("jac", "Men – Final", "A", "B", 1, 0)], date(2027, 1, 30)) == "completed"
      and st.phase(JAC, [game("jac", "Men – Final", "A", "B")], date(2027, 1, 30)) == "ongoing" and st.phase(JAC, [], date(2027, 1, 31)) == "completed")
sc = [{"player": "Ann <i>O</i>", "team": "Reeds", "division": "Women", "goals": 3}, {"player": "Bea", "team": "Reeds", "division": "Women", "goals": 1}]
b = st.tournament_page(CUP, cup, tn.compute_group_tables(cup), sc, date(2026, 12, 1))["body"]
check("top scorers: two goals or more, escaped", "Ann &lt;i&gt;O&lt;/i&gt;" in b and "Bea" not in b)

# --- the list of tournaments
cups = {x["id"]: x["winners"] for x in c.get("/api/tournaments").json()["tournaments"]}
check("the app's list names the winners of finished cups", cups == {"u18-cup": "India (men and women)", "lake-cup": "Otters (men) and Reeds (women)"})
t = c.get("/api/seo/tournaments").text; p = text(t)
check("list: newest first, with winners", p.index("Youth Hockey5s Cup 2026 Won by India (men and women)") < p.index("Edition 2026 Won by Otters (men) and Reeds (women)")
      and 'href="/tournaments/lake-cup"' in t)

# --- latest results across the leagues
K = "https://www.kenyahockeyunion.org"
main._po.GAMES = {}  # they are fixtures too (verify_calendar.py); here only the games below are
main.cache["standings"] = {"premier_league_men": {"league": "Premier League Men", "short": "PLM", "standings": [
    {"position": 1, "team": "Butali Warriors", "played": 1, "won": 1, "drawn": 0, "lost": 0, "goal_diff": 2, "points": 3, "team_url": f"{K}/joomsport_team/butali-warriors/", "team_logo_url": ""}]}}
yday, old = datetime.now(main._seo.EAT) - timedelta(days=1), datetime.now(main._seo.EAT) - timedelta(days=9)
row = lambda d, sh, h, a, hs, as_: {"date": d.strftime("%d-%m-%Y 15:00"), "home_team": h, "away_team": a, "home_score": hs, "away_score": as_, "league_short": sh, "venue": ""}
main.cache["fixtures_results"] = {"results": [row(yday, "NLM-EZ", "Gorillas", "TUK Men", 5, 0), row(yday, "PLM", "Butali Warriors", "Kenya Police", 3, 1),
                                              row(old, "PLM", "Butali Warriors", "Sikh Union", 1, 1)], "fixtures": [], "_cache_scraped_at": datetime.now().isoformat()}
t = c.get("/api/seo/results").text; p = text(t); day = f"{yday:%A} {yday.day} {yday:%B %Y}"
check("results: latest day in one sentence, led by the top league", f"The latest 2 games were played on {day}, including Butali Warriors 3–1 Kenya Police (Premier League Men)." in p)
check("results: newest day first, whole days, linked leagues and teams", p.index(day) < p.index("Butali Warriors 1–1 Sikh Union") and 'href="/leagues/premier-league-men"' in t and 'href="/teams/butali-warriors"' in t)
check("results: says plainly when nothing is scheduled", "No league games are scheduled right now." in p)
main._filter_future_fixtures = lambda ms: ms
main.cache["fixtures_results"]["fixtures"] = [{"date": "20-12-2099 14:00", "home_team": "Kenya Police", "away_team": "Butali Warriors", "league_short": "PLM", "venue": "City Park"}]
check("results: next fixture when there is one", "Kenya Police v Butali Warriors (Premier League Men) on Sun 20 Dec 2099, 14:00." in text(c.get("/api/seo/results").text))

# --- fixtures by day and ground
P = main._parse_match_date
LG = {"PLM": (0, "Premier League Men", "premier-league-men"), "PLW": (1, "Premier League Women", "premier-league-women"), "NLM-EZ": (4, "National League Men", "x")}
fx = lambda when, sh, h, a, v="", **k: {"date": when, "league_short": sh, "home_team": h, "away_team": a, "venue": v, **k}
SET = [fx("2026-11-28 10:00", "NLM-EZ", "Gorillas", "TUK <b>Men</b>"), fx("2026-11-28 11:30", "PLW", "Blazers", "UoN Ladies", "Dashmesh Stadium"),
       fx("2026-11-28 14:30", "PLM", "USIU – A", "Western Jaguars", "Dashmesh"), fx("2026-11-28 13:00", "PLM", "Sikh Union", "Parklands", "Chuka Uni"),
       fx("2026-11-29", "PLM", "Butali Warriors", "Kenya Police", "Dashmesh Stadium"),
       fx("05-12-2026 16:00", "PLM", "Wazalendo", "USIU – A", status_info={"status": "postponed"})]
fp = lambda items, day, cups=(), last=None: st.fixtures_page(items, P, LG, {"Blazers": "blazers"}, list(cups), day, last)
kw = fp(SET, date(2026, 11, 27)); b = text(kw["body"])
check("fixtures: this weekend in two sentences", "Which Kenya hockey games are on this weekend? 5 league games are on this weekend, Saturday 28 and Sunday 29 November 2026. The first is Gorillas v TUK <b>Men</b> at 10:00 on Saturday." in b)
check("fixtures: busiest ground first, one name for one ground, unknown ground last",
      b.index("Dashmesh Stadium 11:30 Blazers v UoN Ladies Premier League Women 14:30 USIU – A v Western Jaguars") < b.index("Chuka Uni 13:00") < b.index("Ground to be confirmed 10:00"))
check("fixtures: a game with no start time says so", "Time TBC Butali Warriors v Kenya Police" in b)
check("fixtures: postponed games are listed apart, never as coming up", "Postponed or called off" in b and "Wazalendo v USIU – A Premier League Men, postponed" in b and kw["chips"] == [(5, "games coming up")])
check("fixtures: start times at a ground are answered", ("What time are the games at Dashmesh Stadium?", "On Saturday 28 November 2026: 11:30 Blazers v UoN Ladies and 14:30 USIU – A v Western Jaguars.") in kw["faq"])
check("fixtures: names are escaped, teams are linked, events are marked up", "<b>Men</b>" not in kw["body"].replace("TUK &lt;b&gt;Men", "") and 'href="/teams/blazers"' in kw["body"]
      and len(kw["jsonld"]) == 5 and kw["jsonld"][2]["location"]["name"] in ("Dashmesh Stadium", "Chuka Uni"))
check("fixtures: on Sunday, only what is left of the weekend", "One league game is on this weekend: Butali Warriors v Kenya Police (Premier League Men) on Sunday 29 November 2026 at Dashmesh Stadium." in text(fp(SET, date(2026, 11, 29))["body"]))
check("fixtures: nothing this weekend gives the next game with its date", "When is the next Kenya hockey match? Gorillas v TUK <b>Men</b> (National League Men) on Saturday 28 November 2026 at 10:00." in text(fp(SET, date(2026, 11, 16))["body"]))
kw = fp([], date(2026, 12, 23), [(JAC, []), (CUP, cup)], date(2026, 12, 13)); b = text(kw["body"])
check("fixtures: a break says so, with the last match day and the next tournament", "No league games are scheduled right now. The last ones were played on Sunday 13 December 2026." in b
      and "Junior Africa Cup 2027 , 22–30 Jan 2027, Sikh Union, Nairobi" in b and "Lake Cup" not in b and kw["chips"] == [] and kw["jsonld"] == [])
r = c.get("/api/seo/fixtures"); p = text(r.text)
check("fixtures: served with its own address and the app's fixtures link", r.status_code == 200 and '<link rel="canonical" href="https://khulive.co.ke/fixtures/">' in r.text and 'href="/#/fixtures"' in r.text
      and "Kenya Police v Butali Warriors (Premier League Men) on Sunday 20 December 2099 at 14:00 at City Park." in p)

# --- the sitemap, the AI summary and bad addresses
x = c.get("/api/seo/sitemap.xml").text
check("sitemap: tournaments dated by their last score", "<loc>https://khulive.co.ke/tournaments/lake-cup</loc><lastmod>2026-10-25</lastmod>" in x and "<loc>https://khulive.co.ke/results/</loc>" in x
      and "<loc>https://khulive.co.ke/tournaments/</loc><lastmod>2026-12-12</lastmod>" in x)
check("sitemap and llms.txt list the fixtures page", "<loc>https://khulive.co.ke/fixtures/</loc>" in x and "[Fixtures](https://khulive.co.ke/fixtures/): Kenya Police v Butali Warriors" in c.get("/api/seo/llms.txt").text)
check("llms.txt: who won, with the address", "https://khulive.co.ke/tournaments/u18-cup): India won the men's title, beating Spain 8–5 in the final." in c.get("/api/seo/llms.txt").text)
for bad in ("nope", "..%2Fetc", "a" * 100, "%3Cscript%3E"):
    r = c.get(f"/api/seo/tournaments/{bad}")
    check(f"unknown tournament {bad[:12]!r}: 404 that is not indexed", r.status_code == 404 and ("noindex" in r.text or "Not Found" in r.text) and "<script>" not in r.text)
for path in ("/api/seo/leagues/premier-league-men", "/api/seo/teams/butali-warriors"):
    f = c.get(path).text
    check(f"{path}: still says its data comes from kenyahockeyunion.org, and links the new pages", 'kenyahockeyunion.org</a> website.' in f and all(f'href="/{x}/"' in f for x in ("tournaments", "results", "fixtures")))

# --- the real Junior Africa Cup 2027 row in tournaments_seed.json: dates and venue from the AfHF events list, nothing guessed
seed = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tournaments_seed.json")))
real = next((t for t in seed["tournaments"] if t["id"] == "junior-africa-cup-2027"), None)
check("seed: the Junior Africa Cup 2027 is there, with no games yet", real is not None and not any(m["tournament_id"] == "junior-africa-cup-2027" for m in seed["matches"]))
kw = st.tournament_page(real, [], [], [], date(2026, 12, 27)); b = text(kw["body"])
check("seed: Google hears who runs it, and no team before the teams are out", kw["jsonld"][0]["organizer"]["name"] == "African Hockey Federation" and "performer" not in kw["jsonld"][0]
      and "Kenya" not in b)
check("seed: its page opens with the dates and venue, and says teams and fixtures come later",
      "The Junior Africa Cup 2027 is on 22–30 Jan 2027 at Dashmesh Hockey Stadium, Sikh Union Club, Nairobi." in b and kw["title"] == "Junior Africa Cup 2027: dates, teams & fixtures | KHU Live"
      and kw["lead"] == "Dates and venue. Teams, fixtures and live scores show here as soon as they are out." and kw["path"] == "/tournaments/junior-africa-cup-2027")
check("seed: no teams or fixtures are named before they are published", "teams and the fixtures have not been published yet" in b and "Teams and pools" not in b)

print("\nRESULT:", "all checks passed" if not fails else f"{len(fails)} FAILURE(S): {fails}")
sys.exit(1 if fails else 0)
