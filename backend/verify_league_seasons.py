"""The next season: KHU's list of seasons is read right, a league goes on to its new season only when it is time (and
alone), the old one is saved with its table, games and hand-made entries, and the admin can start one or go back."""
import json, os, sys, tempfile, logging
from datetime import date, datetime, timedelta
logging.getLogger("apscheduler").setLevel(logging.ERROR)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import backup
import league_seasons as ls
import scraper as sc
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if why and not ok else ""))
    if not ok: fails.append(label)

db.init_db()
main.scheduler.pause()
K, ADMIN = "https://www.kenyahockeyunion.org", {"x-admin-token": "tok-123"}
c = TestClient(main.app)

print("1. KHU's list of seasons")
item = lambda title, slug, sid, host=K: (f"<item>\n<title>{title}</title><link>{host}/joomsport_season/{slug}/</link>"
                                         f"<pubDate>Sat, 01 May 2027 08:00:00 +0000</pubDate><guid isPermaLink=\"false\">{K}/?post_type=joomsport_season&#038;p={sid}</guid></item>")
feed = lambda *items: '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>KHU</title><link>x</link>' + "".join(items) + "</channel></rss>"
PLM27 = item("Premier League Men PLM 2027", "premier-league-men-plm-2027", 4001)
got = ls.parse_feed(feed(PLM27, item("<![CDATA[Super League Women &amp; SLW 2027]]>", "slw-2027", 4002), item("TEST LEAGUE TEST 1", "test-league", 4003),
                         item("Master League Men MASTERS M 2027", "masters", 4004), item("National League Men NLM-CZ 2027", "nlm-cz-2027", 4005),
                         item("Premier League Women PLW 2027", "plw-2027", 4006, "https://evil.example"), item("Premier League Women PLW", "plw", 4007)))
check("name, number, address, league and year of each season", got[0] == {"sid": 4001, "name": "Premier League Men PLM 2027", "url": f"{K}/joomsport_season/premier-league-men-plm-2027/", "year": "2027", "short": "PLM"}, got[:1])
check("tests, veterans, other sites and names without a year are left out", [s["short"] for s in got] == ["PLM", "SLW", "NLM-CZ"], got)
check("a page that is not a feed gives nothing", ls.parse_feed("<html>One moment, please</html>") == [] and ls.parse_feed("") == [])
S = lambda sid, year, short="PLM": {"sid": sid, "year": year, "short": short, "url": "u", "name": "n"}
plm = {"short": "PLM", "year": "2026", "sid": "3622"}
check("the next year's season, its newest page", ls.newer([S(9, "2027", "SLM"), S(5000, "2028"), S(4001, "2027"), S(4010, "2027"), S(3622, "2026"), S(3700, "2026")], plm)["sid"] == 4010)
check("an older page, and one the admin went back from, are not new", ls.newer([S(3000, "2027"), S(4001, "2027")], plm, [4001]) is None)

print("2. When a season starts")
G = lambda when, state="NS": {"date": when, "state": state}
d0, d1 = date(2027, 5, 10), date(2027, 5, 17)
L = lambda *games, on=d0: ls.look(S(4001, "2027"), list(games), on)
w = L(G("23-05-2027 10:00"), G("16-05-2027 12:00"), G("TBA"), G("23-05-2027 12:00"))
check("what its page shows: dated games, first day", (w["games"], w["played"], w["first"]) == (3, 0, "2027-05-16"), w)
check("no dates yet, or one test game: it waits", all("hardly any" in ls.waits_for(L(*g), 0, d0) for g in ([], [G("")], [G("10-05-2027 12:00", "FT")])))
check("games left in the season before: it waits", ls.waits_for(w, 3, d0) == "3 games left in the season before" and "1 game left" in ls.waits_for(w, 1, d0))
check("nothing left and the first game is near: it starts", ls.waits_for(w, 0, d0) == "")
check("the first game is months away: it waits", "2027-05-16" in ls.waits_for(w, 0, date(2027, 1, 5)))
three = [G("16-05-2027 12:00", "FT"), G("23-05-2027 10:00"), G("23-05-2027 12:00")]
check("a game played: it starts whatever is left", ls.waits_for(L(*three, on=d1), 3, d1) == "")
check("a score on a day still to come is not a game played", ls.waits_for(L(*three), 3, d0) == "3 games left in the season before")

print("3. A league goes on by itself")
def table(*rows):
    head = "<tr>" + "".join(f"<th>{h}</th>" for h in ("#", "Teams", "Pl", "W", "D", "L", "Diff", "GD", "Pts")) + "</tr>"
    return BeautifulSoup('<html><body><table class="jsStandings" id="jstable_1"><thead>' + head + "</thead><tbody>" + "".join(
        f'<tr><td>{i}</td><td><a href="{K}/joomsport_team/{t.lower().replace(" ", "-")}/?sid=1">{t}</a></td>' + "".join(f"<td>{x}</td>" for x in r) + "</tr>"
        for i, (t, *r) in enumerate(rows, 1)) + "</tbody></table></body></html>", "lxml")
def calendar(*games):
    return BeautifulSoup('<html><body><div class="jstable jsMatchDivMain">' + "".join(
        f'<div class="jstable-row"><div class="jstable-cell jsMatchDivTime"><div class="jsDivLineEmbl">{when}</div></div><div class="jstable-cell jsMatchDivHome"><div class="jsDivLineEmbl">{h}</div></div>'
        f'<div class="jstable-cell jsMatchDivScore"><a href="{K}/joomsport_match/x{i}/">{score}</a></div><div class="jstable-cell jsMatchDivAway"><div class="jsDivLineEmbl">{a}</div></div></div>'
        for i, (when, h, score, a) in enumerate(games)) + "</div></body></html>", "lxml")
NEW = [("Kisumu Youngstars", 0, 0, 0, 0, "0 - 0", 0, 0), ("Butali Warriors", 0, 0, 0, 0, "0 - 0", 0, 0), ("Strathmore Gladiators", 0, 0, 0, 0, "0 - 0", 0, 0)]
OLD = [("Butali Warriors", 18, 14, 2, 2, "50 - 12", 38, 44), ("Strathmore Gladiators", 18, 10, 2, 6, "30 - 22", 8, 32)]
pages, asked = {}, []
def fake_page(url, timeout=20):
    asked.append(url)
    return next((p for k, p in pages.items() if url == k), None)
sc.fetch_page = fake_page
main.polite_delay = sc.polite_delay = lambda: None
class R:
    status_code = 200
    def __init__(self, text): self.text = text
feeds = {"": feed(PLM27, item("Super League Men SLM 2027", "slm-2027", 4020)), "&paged=2": feed(item("Premier League Men PLM 2026", "plm-2026", 3622))}
sc.safe_get = lambda session, url, **k: R(feeds["&paged=2" if "paged=2" in url else ""])

now = datetime.now(main._seo.EAT)
day = lambda n, h="10:00": f"{now + timedelta(days=n):%d-%m-%Y} {h}"
iso = lambda n: f"{now + timedelta(days=n):%Y-%m-%d}"
PLM_OLD, PLM_NEW, SLM_NEW = main.LEAGUES["premier_league_men"]["url"], f"{K}/joomsport_season/premier-league-men-plm-2027/", f"{K}/joomsport_season/slm-2027/"
pages.update({PLM_NEW: table(*NEW), f"{PLM_NEW.rstrip('/')}/?action=calendar&jslimit=0": calendar((day(20), "Kisumu Youngstars", "vs", "Butali Warriors"), (day(27), "Strathmore Gladiators", "vs", "Kisumu Youngstars"), (day(34), "Butali Warriors", "vs", "Strathmore Gladiators")),
              SLM_NEW: table(("Impala", 0, 0, 0, 0, "0 - 0", 0, 0)), f"{SLM_NEW.rstrip('/')}/?action=calendar&jslimit=0": calendar(*[(day(n), "Impala", "vs", "Sailors") for n in (20, 21, 22)]),
              PLM_OLD: table(*OLD)})
def game(short, h, a, when, hs=None, as_=None, **more):
    return {"league_short": short, "league": short, "home_team": h, "away_team": a, "date": when, "home_score": hs, "away_score": as_, "state": "FT" if hs is not None else "NS",
            "home_team_url": "", "away_team_url": "", "venue": "", "match_url": f"{K}/joomsport_match/{h}-{a}-{when[:5]}/".replace(" ", "-"), **more}
main.refresh_standings_for("premier_league_men")
db.save_standings("super_league_men", {"league": "Super League Men", "short": "SLM", "standings": [{"position": "1", "team": "Impala", "played": "9", "points": "20"}]})
main.cache["standings"]["super_league_men"] = db.load_all_standings()["super_league_men"]
last, before = game("PLM", "Butali Warriors", "Strathmore Gladiators", day(-3), 3, 1), game("SLM", "Impala", "Sailors", day(-2), 2, 2)
to_come = game("SLM", "Sailors", "Impala", day(400))
main.cache["fixtures_results"] = {"fixtures": [to_come], "results": [last, before], "live": [], "scraped_at": "x"}
db.record_scrape_result(True)
c.post("/api/admin/results/add", headers=ADMIN, json={"league_short": "PLM", "home_team": "Strathmore Gladiators", "away_team": "Butali Warriors", "date": f"{iso(-9)} 15:00", "home_score": 0, "away_score": 2, "scorers": [], "cards": []})
db.save_team_stats("PLM", "Butali Warriors", {"points": 45}); db.save_team_stats("SLM", "Impala", {"points": 21}); db.save_player_stats("PLM", "Butali Warriors", "Zack Aura", {"goals": 9})
main.recompute_league_standings("premier_league_men")
check("before: this season's table with the admin's figures", (main.cache["standings"]["premier_league_men"]["season"], [str(r["points"]) for r in c.get("/api/standings/premier_league_men").json()["standings"] if r["team"] == "Butali Warriors"]) == ("2026", ["45"]), main.cache["standings"]["premier_league_men"]["standings"][:1])

said = []
class Listen(logging.Handler):
    def emit(self, r): said.append(r.getMessage())
main.logger.addHandler(Listen())
keep = pages.pop(PLM_NEW); main._season_job(); main._season_job()
check("KHU's page has no table: nothing changes, and it says so", main.LEAGUES["premier_league_men"]["year"] == "2026" and "no table" in ls.load(db)["premier_league_men"]["found"]["waits"]
      and len(main.cache["fixtures_results"]["results"]) == 3 and len(db.load_manual_results()) == 1, ls.load(db)["premier_league_men"])
pages[PLM_NEW] = keep; main._season_job()
lg, short = main.LEAGUES["premier_league_men"], main.LEAGUES_BY_SHORT["PLM"]
check("the league shows KHU's new season", (lg["year"], lg["sid"], lg["url"], lg["since"], lg["before"]) == ("2027", "4001", PLM_NEW, iso(20), "2026") and short["sid"] == "4001" and short["key"] == "premier_league_men", lg)
check("the Super League still has games: it stays, and the admin sees why", main.LEAGUES["super_league_men"]["year"] == "2026" and ls.load(db)["super_league_men"]["found"]["waits"] == "1 game left in the season before", ls.load(db)["super_league_men"])
s = c.get("/api/standings/premier_league_men").json()
check("the table is the new one, clean", s["season"] == "2027" and [(r["team"], r["points"]) for r in s["standings"]] == [("Kisumu Youngstars", "0"), ("Butali Warriors", "0"), ("Strathmore Gladiators", "0")], s["standings"])
res = c.get("/api/results").json()["results"]
check("its old games leave Results, the others stay", [m["league_short"] for m in res] == ["SLM"], res)
seasons = {x["label"]: x for x in c.get("/api/seasons").json()["seasons"]}
won = next((x for x in seasons.get("2026", {}).get("leagues", []) if x["short"] == "PLM"), {}).get("won") or {}
check("2026 is a past season with its champion, for this league only", [x["short"] for x in seasons["2026"]["leagues"]] == ["PLM"] and (won.get("club"), str(won.get("points"))) == ("Butali Warriors", "45"), seasons.get("2026"))
old = c.get("/api/seasons/2026").json()["data"]["leagues"]
check("its final table is kept as the app last showed it", len(old) == 1 and old[0]["final"] is True and [(r["team"], str(r["points"])) for r in old[0]["standings"]] == [("Butali Warriors", "45"), ("Strathmore Gladiators", "32")], old)
h = c.get("/api/matches/history?league=PLM&season=2026&kind=results").json()["matches"]
check("its games are in the past results, the one entered by hand too", len(h) == 2 and {m["home_score"] for m in h} == {3, 0}, h)
check("what was entered by hand stays with 2026", not db.load_manual_results() and [r["season_over"] for r in db.load_manual_results(over=True)] == ["2026"] and not db.load_player_stats()
      and [r["league_short"] for r in db.load_team_stats()] == ["SLM"], db.load_team_stats(over=True))
check("the admin list still has it, and it is in the backup", c.get("/api/admin/results/list", headers=ADMIN).json()["results"][0]["season_over"] == "2026" and len(backup.build_backup()["results"]) == 1 and len(backup.build_backup()["stats"]) == 2)
check("stats: 2026 is over, 2027 has no games yet", c.get("/api/stats?league=PLM&season=2026").json()["games"]["games"] == 2 and c.get("/api/stats?league=PLM").status_code == 404, c.get("/api/stats?league=PLM&season=2026").json().get("games"))

page = c.get("/api/seo/leagues/premier-league-men").text
team = c.get("/api/seo/teams/kisumu-youngstars").text
check("nobody 'leads' a season that has not started", "The Premier League Men 2027 season has not started yet; 3 teams play in it." in page and " top the " not in page and "Kisumu Youngstars play in the Premier League Men. The 2027 season has not started yet." in team
      and "1st" not in team and "2nd" not in team and "lead with 0" not in c.get("/api/seo/llms.txt").text)

print("4. Games go to the right season")
year = lambda short, when: main._season_of({"league_short": short, "date": when})
check("a game of a season that runs into the next year", year("SLM", "14-02-2027 10:00") == "2026" and year("SLM", "2026-08-01") == "2026")
check("a league that went on: from its first day it is the new season", year("PLM", day(20)) == min("2027", iso(20)[:4]) and year("PLM", day(-3)) == min("2026", iso(-3)[:4]) and year("PLM", "2025-06-01") == "2025")
feb = game("SLM", "Sailors", "Butali Warriors", "14-02-2027 10:00", 1, 0)
main.cache["fixtures_results"]["results"].append(feb); main.archive_current_matches()
row = db.query_match_archive(league="SLM", team="Butali")["matches"][0]
check("the archive files it under its league's season", db.query_match_archive(league="SLM", season="2026", team="Butali")["total"] == 1 and row["season"] == "2026", row)
check("season=now: each league's own", {m["league_short"] for m in c.get("/api/matches/history?season=now").json()["matches"]} == {"SLM"} and c.get("/api/matches/history?season=soon").status_code == 422)
r = c.post("/api/admin/results/add", headers=ADMIN, json={"league_short": "PLM", "home_team": "Butali Warriors", "away_team": "Kenya Police", "date": f"{iso(-20)} 15:00", "home_score": 4, "away_score": 4, "scorers": [], "cards": []}).json()
check("a late result of the old season goes with its games, not into the new table", "2026" in r["message"] and not r["table_updated"] and c.get("/api/matches/history?league=PLM&season=2026&kind=results").json()["total"] == 3
      and c.get("/api/standings/premier_league_men").json()["standings"][1]["points"] == "0" and all(m["league_short"] == "SLM" for m in c.get("/api/results").json()["results"]), r)
c.delete(f"/api/admin/results/{r['match_key']}", headers=ADMIN)
check("and can be deleted again", c.get("/api/matches/history?league=PLM&season=2026&kind=results").json()["total"] == 2)

print("5. A restart, a later refresh, and the admin")
again = dict(lg); ls.show("premier_league_men", ls.BASE["premier_league_men"], short); main.cache["standings"].clear()
main.load_from_cache_on_boot()
check("after a restart the league still shows 2027", all(main.LEAGUES["premier_league_men"][k] == again[k] for k in ls.KEYS) and short["year"] == "2027" and main.cache["standings"]["premier_league_men"]["season"] == "2027")
db.save_team_stats("PLM", "Butali Warriors", {"points": 3})
check("a new entry does not replace the old season's", len([r for r in db.load_team_stats(over=True) if r["league_short"] == "PLM"]) == 2 and [r["points"] for r in db.load_team_stats() if r["league_short"] == "PLM"] == [3])
check("only the admin can look or change", c.get("/api/admin/league-seasons").status_code == 401 and c.post("/api/admin/league-seasons/premier_league_men/back").status_code == 401)
rows = {x["short"]: x for x in c.get("/api/admin/league-seasons", headers=ADMIN).json()["leagues"]}
check("the admin sees every league", len(rows) == 8 and (rows["PLM"]["year"], rows["PLM"]["back_to"], rows["PLM"]["found"]) == ("2027", "2026", None) and rows["SLM"]["found"]["year"] == "2027" and rows["PLW"]["found"] is None)
post = lambda key, action: c.post(f"/api/admin/league-seasons/{key}/{action}", headers=ADMIN)
check("nothing to start, nothing to go back to, unknown league or action", (post("premier_league_women", "start").status_code, post("premier_league_women", "back").status_code, post("x", "start").status_code, post("premier_league_men", "stop").status_code) == (409, 409, 404, 404))
keep = pages.pop(PLM_OLD); r = post("premier_league_men", "back")
check("going back needs KHU's old page", r.status_code == 409 and main.LEAGUES["premier_league_men"]["year"] == "2027", r.json())
pages[PLM_OLD] = keep; r = post("premier_league_men", "back")
s = c.get("/api/standings/premier_league_men").json()
check("back to 2026, with the entries of that season", r.status_code == 200 and lg["year"] == short["year"] == "2026" and lg["sid"] == "3622" and s["season"] == "2026" and len(db.load_manual_results()) == 1
      and [r["points"] for r in db.load_team_stats() if r["league_short"] == "PLM"] == [45] and str(s["standings"][0]["points"]) == "45", s["standings"][:1])
check("2026 is not a past season any more", "2026" not in {x["label"] for x in c.get("/api/seasons").json()["seasons"]} and c.get("/api/seasons/2026").json()["data"]["leagues"] == [])
main._season_job()
check("the server does not start it by itself again", lg["year"] == "2026" and ls.load(db)["premier_league_men"]["skip"] == [4001])
r = post("super_league_men", "start")
part = c.get("/api/seasons/2026").json()["data"]["leagues"]
check("the admin can start one that waits; the old table says it is not final", r.status_code == 200 and main.LEAGUES["super_league_men"]["year"] == "2027" and part[0]["short"] == "SLM" and part[0]["final"] is False and "as it stood on" in part[0]["about"], part)

print("6. What belongs to 2026 only")
po = c.get("/api/playoffs/nlm")
qf = po.json()["quarter_finals"]
check("the 2026 play-off bracket is there, with KHU's days and grounds", po.status_code == 200 and qf[0]["home"]["seed_label"] == "1st, Eastern Zone" and (qf[1]["date"], qf[1]["venue"]) == ("2027-01-29 15:00", "UoN Grounds")
      and po.json()["final"]["away"]["name"] == "Winner SF2" and po.json()["final"]["date"] == "2027-01-31 11:00", po.text[:200])
main.cache["fixtures_results"] = {**(main.cache["fixtures_results"] or {}), "fixtures": []}
clock = main.matchday_push.kenya_now
later = lambda day: setattr(main.matchday_push, "kenya_now", lambda: datetime.fromisoformat(day))
rows = main._playoff_fixtures()
check("its games are fixtures too, with places instead of clubs", [(m["matchday"], m["home_team"], m["away_team"]) for m in rows][::4] == [("Quarter-final", "1st, Eastern Zone", "2nd, Central Zone"), ("Semi-final", "Winner QF1", "Winner QF2")]
      and len(rows) == 8 and all(m["playoff"] and m["league_short"] == "NLM-PO" for m in rows), rows[:1])
main.cache["standings"]["national_league_men_ez"] = {"short": "NLM-EZ", "standings": [{"team": "Next year's first", "position": "1"}, {"team": "Another", "position": "2"}]}
db.add_imported_league("2026", "2026 season", {"short": "NLM-EZ", "league": "Eastern Zone", "standings": [{"team": "Ulinzi Patriots"}, {"team": "Black Tigers"}]})
ls.show("national_league_men_ez", {**ls.BASE["national_league_men_ez"], "year": "2027"}, main.LEAGUES_BY_SHORT["NLM-EZ"])
check("a zone that goes on to 2027 keeps its clubs of 2026 in the bracket", c.get("/api/playoffs/nlm").json()["quarter_finals"][0]["home"]["name"] == "Ulinzi Patriots")
for zone in ("CZ", "WZ", "SZ"):
    ls.show(f"national_league_men_{zone.lower()}", {**ls.BASE[f"national_league_men_{zone.lower()}"], "year": "2027"}, main.LEAGUES_BY_SHORT[f"NLM-{zone}"])
later("2027-02-20T12:00:00")
check("it stays for a month after the final", c.get("/api/playoffs/nlm").status_code == 200)
later("2027-03-05T12:00:00")
check("and is gone then", c.get("/api/playoffs/nlm").status_code == 404 and main._playoff_fixtures() == [])
main.matchday_push.kenya_now = clock
check("the team rules checked for 2026 are not used for 2027", sc.is_excluded_from_league("Kenyatta University", "super_league_women") and not sc.is_excluded_from_league("Kenyatta University", "super_league_women", "2027"))

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
