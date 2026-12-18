"""Past seasons from KHU's site: season-number checks, team-page crawling, tables,
match archive merging, never touching current or hand-saved data, admin-only endpoints."""
import os, sys, glob, tempfile, logging, time
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import scraper as sc
import past_seasons as ps
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

B = sc.BASE_URL

# ── a small fake KHU site ────────────────────────────────────────────────────
def season_page(sid, slug, name, teams=None, cols=("#", "Team", "Pl", "W", "D", "L", "Diff", "GD", "Pts")):
    rows = ""
    for i, (t, url, pl, w, d, l, gf, ga, pts) in enumerate(teams or [], start=1):
        cells = {"#": i, "Team": f'<a href="{url}?sid={sid}"><img src="{B}/wp-content/uploads/{t.lower()}.png"></a><a href="{url}?sid={sid}">{t}</a>',
                 "Pl": pl, "W": w, "D": d, "L": l, "Diff": f"{gf} - {ga}", "GD": gf - ga, "Pts": pts,
                 "P": pl, "F": gf, "A": ga, "Points": pts}
        rows += "<tr>" + "".join(f"<td>{cells[c]}</td>" for c in cols) + "</tr>"
    table = ("<table class='table table-striped cansorttbl'><thead><tr>" + "".join(f"<th>{c}</th>" for c in cols)
             + f"</tr></thead><tbody>{rows}</tbody></table>") if teams else "<div>No table</div>"
    return (f"<html><head><link rel='canonical' href='{B}/joomsport_season/{slug}/'></head>"
            f"<body class='single single-joomsport_season postid-{sid}'><h1 class='entry-title'>{name}</h1>{table}</body></html>")

def team_page(selected, options, matches):
    # No backslash inside the f-string's braces: that only parses on Python 3.12+, and Render runs 3.11.
    sel = ' selected="true"'
    opts = "".join(f"<option value='{v}'{sel if str(v) == str(selected) else ''}>{n}</option>" for v, n in options)
    rows = ""
    for date, h, hs, a, as_, murl, venue in matches:
        score = f"{hs} - {as_}" if hs is not None else "-"
        rows += (f"<div class='jstable-row'><div class='jstable-cell jsMatchDivTime'><div class='jsDivLineEmbl'>{date}</div></div>"
                 f"<div class='jstable-cell jsMatchDivHome'><div class='jsDivLineEmbl'><div class='js_div_particName'>"
                 f"<a href='{B}/joomsport_team/{h}/?sid={selected}'>{h.replace('-', ' ').title()}</a></div></div></div>"
                 f"<div class='jstable-cell jsMatchDivScore'><div class='jsScoreDiv'><a href='{B}/joomsport_match/{murl}/'>{score}</a></div></div>"
                 f"<div class='jstable-cell jsMatchDivAway'><div class='jsDivLineEmbl'><div class='js_div_particName'>"
                 f"<a href='{B}/joomsport_team/{a}/?sid={selected}'>{a.replace('-', ' ').title()}</a></div></div></div>"
                 f"<div class='jstable-cell jsMatchDivVenue'>{venue}</div></div>")
    return (f"<html><body class='single single-joomsport_team'><form><select name='sid'><option value='0'>Select</option>{opts}</select></form>"
            f"<div class='jstable jsMatchDivMain'>{rows}</div></body></html>")

def match_page(venue, matchday):
    return (f"<html><body><div class='jsMatchHeader'><div class='matchdtime'>12-03-2022 15:00</div>"
            f"<div class='jsmatchday'>{matchday}</div><div class='matchvenue'>{venue}</div></div></body></html>")

OPTS = [(37, "2022 PLM"), (476, "PLM 2023"), (3622, "PLM 2026")]
# 2022 PLM: three teams, a full round (3 matches); one played twice and one never played
M37 = {
    "alpha": [("12-03-2022 15:00", "alpha", 3, "bravo", 1, "plm-2022-alpha-vs-bravo", "City Park"),
              ("19-03-2022 15:00", "charlie", 2, "alpha", 2, "plm-2022-charlie-vs-alpha", "")],
    "bravo": [("12-03-2022 15:00", "alpha", 3, "bravo", 1, "plm-2022-alpha-vs-bravo", "City Park"),
              ("26-03-2022 15:00", "bravo", 0, "charlie", 1, "plm-2022-bravo-vs-charlie", "Nakuru"),
              ("02-04-2022", "bravo", None, "alpha", None, "plm-2022-bravo-vs-alpha", "")],
    "charlie": [("19-03-2022 15:00", "charlie", 2, "alpha", 2, "plm-2022-charlie-vs-alpha", ""),
                ("26-03-2022 15:00", "bravo", 0, "charlie", 1, "plm-2022-bravo-vs-charlie", "Nakuru")],
}
# NLM playoffs 2116: no table on the season page; teams found from current teams + opponents
M2116 = {"delta": [("10-11-2024 11:00", "delta", 4, "echo", 0, "nlm-playoffs-delta-vs-echo", "")],
         "echo": [("10-11-2024 11:00", "delta", 4, "echo", 0, "nlm-playoffs-delta-vs-echo", "")]}

PAGES = {
    f"{B}/?post_type=joomsport_season&p=37": season_page(37, "premier-league-men-2022-plm", "Premier League Men 2022 PLM", [
        ("Alpha", f"{B}/joomsport_team/alpha/", 2, 1, 1, 0, 5, 3, 4),
        ("Charlie", f"{B}/joomsport_team/charlie/", 2, 1, 1, 0, 3, 2, 4),
        ("Bravo", f"{B}/joomsport_team/bravo/", 2, 0, 0, 2, 1, 4, 0)]),
    f"{B}/?post_type=joomsport_season&p=476": season_page(476, "premier-league-men-plm-2023", "PLM 2023", [
        ("Alpha", f"{B}/joomsport_team/alpha/", 1, 1, 0, 0, 2, 0, 3)], cols=("#", "Team", "P", "W", "D", "L", "F", "A", "Points")),
    f"{B}/?post_type=joomsport_season&p=2116": season_page(2116, "national-league-men-nlm-playoffs", "NLM Playoffs"),
    f"{B}/?post_type=joomsport_season&p=40": "<html><head><link rel='canonical' href='" + B + "/news/some-story/'></head><body class='single postid-40'><h1>News</h1></body></html>",
}
for t, ms in M37.items():
    PAGES[f"{B}/joomsport_team/{t}/?sid=37&jslimit=100&jscurtab=stab_matches"] = team_page(37, OPTS, ms)
PAGES[f"{B}/joomsport_team/alpha/?sid=476&jslimit=100&jscurtab=stab_matches"] = team_page(476, OPTS, [
    ("04-03-2023 15:00", "alpha", 2, "zulu", 0, "plm-2023-alpha-vs-zulu", "")])
PAGES[f"{B}/joomsport_team/zulu/?sid=476&jslimit=100&jscurtab=stab_matches"] = team_page(476, [(476, "PLM 2023")], [
    ("04-03-2023 15:00", "alpha", 2, "zulu", 0, "plm-2023-alpha-vs-zulu", "")])
for t, ms in M2116.items():
    PAGES[f"{B}/joomsport_team/{t}/?sid=2116&jslimit=100&jscurtab=stab_matches"] = team_page(2116, [(2116, "NLM Playoffs")], ms)
# a current team that did NOT play 2116: its page falls back to its own current season
PAGES[f"{B}/joomsport_team/foxtrot/?sid=2116&jslimit=100&jscurtab=stab_matches"] = team_page(3626, [(3626, "NLM EZ 2026")], [
    ("01-06-2026 10:00", "foxtrot", 9, "golf", 0, "nlm-ez-2026-foxtrot-vs-golf", "")])
PAGES[f"{B}/joomsport_match/plm-2022-alpha-vs-bravo/"] = match_page("City Park Stadium", "Matchday 1")
PAGES[f"{B}/joomsport_match/plm-2022-charlie-vs-alpha/"] = match_page("Parklands", "Matchday 2")
BLOCKED = set()
FETCHED = []

def fake_fetch(url):
    FETCHED.append(url)
    if url in BLOCKED:
        return "blocked", None
    if url in PAGES:
        return "ok", BeautifulSoup(PAGES[url], "lxml")
    return "missing", None

def fake_fetch_page(url, timeout=20):
    st, soup = fake_fetch(url)
    return soup

ps._fetch = fake_fetch
ps._pause = lambda: None
sc.fetch_page = fake_fetch_page

# ── pure helpers ─────────────────────────────────────────────────────────────
check("number list: commas, spaces and ranges", ps.parse_numbers("36, 40-42 2259") == [36, 40, 41, 42, 2259])
for bad in ("abc", "1-100", "", "5;;x"):
    try:
        ps.parse_numbers(bad); ok = False
    except ValueError:
        ok = True
    check(f"number list refuses {bad!r}", ok)
check("league guesses", [ps.guess_league(x) for x in ("2022 PLM", "PLW 2023", "2020 SLM", "SLW 2023", "NLM_EZ 2023",
      "2020 NLM_WZ", "NLM-CZ 2025", "NLM SZ 2026", "NLM Playoffs", "premier-league-women-2024-2025", "Super League Men 2024-2025",
      "2024-2025")] == ["PLM", "PLW", "SLM", "SLW", "NLM-EZ", "NLM-WZ", "NLM-CZ", "NLM-SZ", "NLM-PO", "PLW", "SLM", ""])
check("women never filed as men ('women' contains 'men')", ps.guess_league("Premier League Women") == "PLW")
check("year guess takes the first year", ps.guess_year("2024-2025") == 2024 and ps.guess_year("NLM Playoffs") is None)
check("team links: KHU team pages only, query dropped", ps.clean_team_url(f"{B}/joomsport_team/alpha/?sid=37") == f"https://www.kenyahockeyunion.org/joomsport_team/alpha/"
      and ps.clean_team_url("https://evil.com/joomsport_team/x/") == "" and ps.clean_team_url(f"{B}/news/x/") == "")
check("current season numbers are known", 3622 in ps.current_sids() and 37 not in ps.current_sids())

saved = glob.glob("/mnt/user-data/attachments/*/4e3a33e3-Butali_Warriors___KENYA_HOCKEY_UNION.html")
if saved:
    real = BeautifulSoup(open(saved[0], encoding="utf-8").read(), "lxml")
    check("real KHU team page: dropdown says which season it shows", ps.selected_season(real) == "3622")
    check("real KHU team page: names of past seasons", ps.season_name_on_team_page(real, 37) == "2022 PLM"
          and ps.season_name_on_team_page(real, 1509) == "2024-2025")
    check("real KHU team page: rows carry a venue field", all("venue" in r for r in sc._parse_match_rows(real)))
else:
    print("  (saved KHU team page not present; real-page checks skipped)")

# ── checking numbers ─────────────────────────────────────────────────────────
r = ps.check_one(37)
check("check: a season page gives name, teams and a guess", r["status"] == "season" and r["teams"] == 3
      and r["guess_short"] == "PLM" and r["guess_year"] == 2022 and r["name"] == "Premier League Men 2022 PLM")
check("check: a news post is not a season", ps.check_one(40)["status"] == "not-season")
check("check: an unused number is missing", ps.check_one(41)["status"] == "missing")
check("check: a current season is refused without fetching", (lambda n: (ps.check_one(3622)["status"] == "current", len(FETCHED) == n))(len(FETCHED)) == (True, True))
BLOCKED.add(f"{B}/?post_type=joomsport_season&p=42")
check("check: bot protection is reported as blocked", ps.check_one(42)["status"] == "blocked")
check("check: a redirect to a different post is not this season", (PAGES.__setitem__(f"{B}/?post_type=joomsport_season&p=43",
      season_page(44, "x-44", "Other")), ps.check_one(43)["status"])[1] == "not-season")

# ── importing one season ─────────────────────────────────────────────────────
prog = {}
res = ps.import_one({"sid": 37, "short": "PLM", "year": 2022}, [], True, prog)
ms = sorted(res["matches"], key=lambda m: sc._parse_match_date(m["date"]))
check("import: every match once (shared matches not doubled)", len(ms) == 4)
check("import: scores, teams and the unplayed one", [(m["home_team"], m["home_score"], m["away_score"], m["away_team"]) for m in ms] ==
      [("Alpha", 3, 1, "Bravo"), ("Charlie", 2, 2, "Alpha"), ("Bravo", 0, 1, "Charlie"), ("Bravo", None, None, "Alpha")])
check("import: filed under the league, season and KHU number", all(m["league_short"] == "PLM" and m["season"] == "2022" and m["khu_sid"] == 37 for m in ms))
check("import: venue from the row, then matchday from the match page", ms[0]["venue"] == "City Park" and ms[0]["matchday"] == "Matchday 1"
      and ms[1]["venue"] == "Parklands")
check("import: KHU's own table is kept", res["entry"]["table_from"] == "khu" and [r["team"] for r in res["entry"]["standings"]] == ["Alpha", "Charlie", "Bravo"]
      and res["entry"]["standings"][0]["points"] == 4 and res["entry"]["standings"][0]["goals_for"] == 5)
check("import: KHU's name comes from the team page dropdown", res["name"] == "2022 PLM" and res["entry"]["imported"] is True)
check("import: results-only table agrees", [r["team"] for r in ps.table_from_results(ms)] == ["Alpha", "Charlie", "Bravo"])

# KHU's real season pages also carry sidebar "top 3" tables of OTHER leagues
WIDGET = ("<aside id='secondary' class='widget-area'><section class='widget'><table class='table cansorttbl'><thead><tr><th>#</th><th>Team</th>"
          "<th>Pl</th><th>Pts</th></tr></thead><tbody><tr><td>1</td><td><a href='/joomsport_team/blazers/'>Blazers</a></td><td>18</td><td>47</td></tr>"
          "<tr><td>2</td><td><a href='/joomsport_team/lakers/'>Lakers</a></td><td>18</td><td>31</td></tr></tbody></table></section></aside>")
page_w = PAGES[f"{B}/?post_type=joomsport_season&p=37"].replace("</body>", WIDGET + "</body>")
rw = ps.read_season_page(BeautifulSoup(page_w, "lxml"))
check("sidebar widget tables of other leagues are ignored", len(rw["tables"]) == 1 and len(rw["teams"]) == 3)
PAGES[f"{B}/?post_type=joomsport_season&p=37"] = page_w.replace("<aside id='secondary' class='widget-area'><section class='widget'>", "<div>").replace("</section></aside>", "</div>")
rx = ps.import_one({"sid": 37, "short": "PLM", "year": 2022}, [], False, {})
check("table rows carry each team's logo", all(r["team_logo_url"] for r in rx["entry"]["standings"]))
check("a stray table whose teams never played this season is dropped", rx["entry"]["table_from"] == "khu" and "groups" not in rx["entry"]
      and len(rx["entry"]["standings"]) == 3)
PAGES[f"{B}/?post_type=joomsport_season&p=37"] = page_w

# KHU's real 2022 PLM page shows only Rank | Teams | Played | Won | Lost (seen on the live site)
narrow = BeautifulSoup("<table class='cansorttbl'><thead><tr><th>Rank</th><th>Teams</th><th>Played</th><th>Won</th><th>Lost</th></tr></thead>"
    "<tbody><tr><td>1</td><td><a href='/joomsport_team/butali-warriors/?sid=37'><img src='b.png'></a><a href='/joomsport_team/butali-warriors/?sid=37'>Butali Warriors</a></td><td>18</td><td>13</td><td>1</td></tr>"
    "<tr><td>2</td><td><a href='/joomsport_team/western-jaguars/?sid=37'>Western Jaguars</a></td><td>18</td><td>12</td><td>4</td></tr></tbody></table>", "lxml")
nr = ps.parse_table(narrow.table)
check("real 2022 layout: draws and points worked out when KHU hides them", [(r["team"], r["played"], r["won"], r["drawn"], r["lost"], r["points"]) for r in nr]
      == [("Butali Warriors", 18, 13, 4, 1, 43), ("Western Jaguars", 18, 12, 2, 4, 38)])
check("real 2022 layout: team links kept", ps.clean_team_url(nr[0]["team_url"]).endswith("/joomsport_team/butali-warriors/"))

res2 = ps.import_one({"sid": 476, "short": "PLM", "year": 2023}, [], False, {})
check("import: old table with different columns (P/F/A/Points)", res2["entry"]["standings"][0]["played"] == 1
      and res2["entry"]["standings"][0]["points"] == 3 and res2["entry"]["standings"][0]["goals_against"] == 0)
check("import: opponents not in the table are still followed", any(m["away_team"] == "Zulu" for m in res2["matches"]))

FETCHED.clear()
seeds = [f"{B}/joomsport_team/foxtrot/?sid=3626", f"{B}/joomsport_team/delta/?sid=3626", f"{B}/joomsport_team/hotel/"]
res3 = ps.import_one({"sid": 2116, "short": "NLM-PO", "year": None}, seeds, False, {})
check("playoffs: a team that did not play that season is ignored", not any("Foxtrot" in (m["home_team"], m["away_team"]) for m in res3["matches"]))
check("playoffs: found from current teams, then opponents", len(res3["matches"]) == 1 and res3["matches"][0]["home_team"] == "Delta")
check("playoffs: once found, remaining seeds are not fetched", not any("hotel" in u for u in FETCHED))
check("playoffs: year from the match dates, no table", res3["year"] == 2024 and res3["entry"]["table_from"] == "none")

# ── saving: archive + seasons, never touching other data ──────────────────────
db.init_db()
pre = ("PLM|alpha|bravo|2022-03-12", {"league_short": "PLM", "home_team": "Alpha", "away_team": "Bravo", "date": "12-03-2022 15:00",
       "home_score": 4, "away_score": 1, "state": "FT", "scorers": [{"team": "home", "player_name": "X"}]})
db.archive_matches([pre])
out = main._past_save(res)
check("save: new matches added, existing one only completed", out["added"] == 3 and out["completed"] == 1 and out["season"] == "added")
got = db.query_match_archive(season="2022", limit=50)
kept = next(m for m in got["matches"] if m["match_key"] == pre[0])
check("save: an archived score is never changed by an import", kept["home_score"] == 4 and kept["scorers"] and kept["venue"] == "City Park")
check("save: matches show up under season 2022", got["total"] == 4)
check("save: 'Past results' season list includes 2022", any(s["season"] == "2022" for s in db.archive_seasons()))
again = main._past_save(res)
check("save: importing again replaces only the imported table and adds no duplicates", again["season"] == "replaced" and again["added"] == 0)

db.save_season_snapshot("2023", "Season 2023", {"leagues": [{"league": "Premier League Men", "short": "PLM", "standings": [{"team": "Hand", "position": 1}]}], "results": []}, "file")
check("save: a table saved by hand is never replaced", main._past_save(res2)["season"] == "kept"
      and db.get_season_snapshot("2023")["data"]["leagues"][0]["standings"][0]["team"] == "Hand")
check("save: playoffs added beside the league tables", main._past_save(res3)["season"] == "added")
res_w = dict(res); res_w["entry"] = {**res["entry"], "league": "Premier League Women", "short": "PLW", "sid": 38}
main._past_save(res_w)
snap = db.get_season_snapshot("2022")["data"]["leagues"]
check("save: leagues kept in display order", [lg["short"] for lg in snap] == ["PLM", "PLW"])

c = TestClient(main.app)
h = c.get("/api/history/honours").json()["seasons"]
check("honours: imported champions appear", any(s["label"] == "2022" and any(ch["champion"] == "Alpha" for ch in s["champions"]) for s in h))
check("public match history serves the imported season", c.get("/api/matches/history?season=2022&league=PLM&kind=results").json()["total"] == 3)

# ── endpoints ────────────────────────────────────────────────────────────────
H = {"x-admin-token": "tok-123"}
check("admin list needs the token", c.get("/api/admin/past-seasons").status_code == 401
      and c.post("/api/admin/past-seasons/check", json={"numbers": "37"}).status_code == 401
      and c.post("/api/admin/past-seasons/import", json={"seasons": [{"sid": 37, "short": "PLM", "year": 2022}]}).status_code == 401
      and c.post("/api/admin/past-seasons/stop").status_code == 401)
lst = c.get("/api/admin/past-seasons", headers=H).json()
check("admin list: known numbers with imported marks", any(k["sid"] == 37 and k["imported"] and k["imported"]["label"] == "2022" for k in lst["known"])
      and any(k["sid"] == 1599 and not k["imported"] for k in lst["known"]) and any(l["short"] == "NLM-PO" for l in lst["leagues"]))
check("import refuses a current season", c.post("/api/admin/past-seasons/import", headers=H, json={"seasons": [{"sid": 3622, "short": "PLM", "year": 2026}]}).status_code == 400)
check("import refuses an unknown league", c.post("/api/admin/past-seasons/import", headers=H, json={"seasons": [{"sid": 37, "short": "XYZ", "year": 2022}]}).status_code == 400)
check("check refuses junk", c.post("/api/admin/past-seasons/check", headers=H, json={"numbers": "1-500"}).status_code == 400)
r = c.post("/api/admin/past-seasons/check", headers=H, json={"numbers": "37, 40, 41"})
st = c.get("/api/admin/past-seasons/status", headers=H).json()
check("check job runs and reports each number", r.status_code == 200 and not st["running"]
      and [x["status"] for x in st["checked"]] == ["season", "not-season", "missing"])
ps.claim("import")
check("only one job at a time", c.post("/api/admin/past-seasons/check", headers=H, json={"numbers": "37"}).status_code == 409)
ps.JOB["running"] = False
main.cache["standings"]["test_nlm"] = {"gender": "men", "short": "NLM-EZ", "standings": [
    {"team": "Foxtrot", "team_url": f"{B}/joomsport_team/foxtrot/?sid=3626"}, {"team": "Delta", "team_url": f"{B}/joomsport_team/delta/?sid=3626"}]}
main.cache["standings"]["test_plw"] = {"gender": "women", "short": "PLW", "standings": [{"team": "Women XI", "team_url": f"{B}/joomsport_team/women-xi/"}]}
check("seeds: current teams of the same gender only", main._past_seed_urls("men") == [f"{B}/joomsport_team/foxtrot/?sid=3626", f"{B}/joomsport_team/delta/?sid=3626"])
r = c.post("/api/admin/past-seasons/import", headers=H, json={"seasons": [{"sid": 37, "short": "PLM", "year": 2022},
           {"sid": 2116, "short": "nlm-po"}], "details": False})
st = c.get("/api/admin/past-seasons/status", headers=H).json()
check("import job saves each season and reports it", r.status_code == 200 and [s["state"] for s in st["seasons"]] == ["done", "done"]
      and st["seasons"][0]["matches"] == 4 and st["seasons"][1]["year"] == 2024)
check("import job lists names not in this year's leagues", "Alpha" in st["seasons"][0]["new_names"])

print("\nFAILED: " + ", ".join(fails) if fails else "\nAll past-season checks passed.")
sys.exit(1 if fails else 0)
