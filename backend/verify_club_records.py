"""Zones, champions, titles and records: nobody is champion while another can still catch them, runs are only counted
through seasons we hold in full, home and away tables add up to the league table, and old games come on their own day."""
import json, os, sys, tempfile, logging
logging.getLogger("apscheduler").setLevel(logging.ERROR)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import club_records as cr
import season_stats as ss
from datetime import datetime
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if why and not ok else ""))
    if not ok: fails.append(label)

db.init_db()
main.scheduler.pause()
main.add_past_data()
c = TestClient(main.app)

print("1. Places that lead somewhere")
z = cr.zones("PLM", 10)
check("Premier League: three to Africa's club cup, two down", [(x["from"], x["to"], x["kind"]) for x in z] == [(1, 3, "up"), (9, 10, "down")], z)
check("the last places follow the number of teams", cr.zones("SLM", 12)[1]["from"] == 11 and cr.zones("PLW", 8)[1] == {"from": 7, "to": 8, "kind": "down", "label": "Relegation"})
check("women's Super League: nobody goes down; zones of the National League: play-offs", [x["kind"] for x in cr.zones("SLW", 10)] == ["up"] and cr.zones("NLM-EZ", 10)[0]["label"] == "Play-offs")
check("an unknown league or a tiny table has none", cr.zones("XYZ", 10) == [] and cr.zones("PLM", 4) == [])

print("2. Who has won the league")
T = lambda *rows: [{"team": t, "played": str(p), "points": str(n)} for t, p, n in rows]
check("everybody has played: the first of the table, also level on points", cr.champion(T(("A", 6, 12), ("B", 6, 12), ("C", 6, 5), ("D", 6, 1)))["team"] == "A")
check("one game left that cannot change it", cr.champion(T(("A", 6, 13), ("B", 6, 12), ("C", 5, 9), ("D", 6, 1)))["team"] == "A")
check("one game left that can: nobody yet", cr.champion(T(("A", 6, 13), ("B", 5, 10), ("C", 6, 9), ("D", 6, 1))) is None)
check("clear with games to spare", cr.champion(T(("A", 4, 12), ("B", 4, 5), ("C", 4, 3), ("D", 4, 1)))["team"] == "A")
check("a club that has played nothing could still win everything", cr.champion(T(("A", 6, 18), ("B", 6, 9), ("C", 6, 5), ("D", 0, 0))) is None)
check("KHU lists more games than twice against each: it waits for them", cr.champion(T(("A", 6, 13), ("B", 6, 12), ("C", 6, 5), ("D", 6, 1)), listed=9) is None)
check("a new season, or a table that is too small", cr.champion(T(("A", 0, 0), ("B", 0, 0), ("C", 0, 0), ("D", 0, 0))) is None and cr.champion(T(("A", 2, 6), ("B", 2, 0))) is None and cr.champion([]) is None)

print("3. A club's records")
def g(season, date, gf, ga, opp="X"): return {"season": season, "date": date, "time": "", "goals_for": gf, "goals_against": ga, "opponent": opp}
games = [g("2024", "2024-05-01", 1, 0), g("2024", "2024-06-01", 2, 2), g("2024", "2024-07-01", 5, 0, "Big"), g("2025", "2025-05-01", 1, 0), g("2025", "2025-06-01", 3, 0), g("2025", "2025-07-01", 0, 4, "Bad"),
         g("2022", "2022-05-01", 9, 8, "Goals"), g("2019", "2019", 1, 0)]
r = cr.records(games, {"2024", "2025"})
check("biggest win, biggest defeat, most goals", (r["biggest_win"]["opponent"], r["biggest_defeat"]["opponent"], r["most_goals"]["opponent"]) == ("Big", "Bad", "Goals"))
check("a run goes on from one season to the next", r["unbeaten"] == {"value": 5, "first": "2024-05-01", "last": "2025-06-01", "on": False} and r["winning"]["value"] == 3, r["unbeaten"])
check("but not over a season with gaps", cr.records(games, {"2025"})["unbeaten"] is None and cr.records([*games, *(g("2026", f"2026-0{m}-01", 1, 0) for m in (5, 6, 7))], {"2024", "2026"})["unbeaten"]["value"] == 3)
three = [*games, g("2026", "2026-05-01", 1, 0), g("2026", "2026-06-01", 1, 0), g("2026", "2026-07-01", 1, 0)]
check("still going: only up to the club's last game", cr.records(three, {"2026"}, {"2026"})["winning"] == {"value": 3, "first": "2026-05-01", "last": "2026-07-01", "on": True}
      and cr.records([*three, g("2027", "2027-01-01", 0, 1)], {"2026"}, {"2026", "2027"})["winning"]["on"] is False)
check("a club that no longer plays has no run going on", cr.records(three, {"2026"}, set())["winning"]["on"] is False)
check("a club without a game", cr.records([], set()) == {"biggest_win": None, "biggest_defeat": None, "most_goals": None, "unbeaten": None, "winning": None})
check("the best finish: the highest league first", cr.best_finish([("2023", "Super", 2, 1), ("2024", "Premier", 1, 7), ("2025", "Premier", 1, 7), ("2022", "Premier", 1, 9)]) == {"position": 7, "league": "Premier", "tier": 1, "years": ["2025", "2024"]} and cr.best_finish([]) is None)

print("4. Home and away")
G = lambda h, hs, as_, a: {"home_team": h, "away_team": a, "home_score": hs, "away_score": as_, "date": "2026-05-01"}
f = ss.team_figures([G("A", 3, 1, "B"), G("B", 2, 2, "A"), G("A", 0, 1, "C"), G("C", 2, 0, "A")], T(("A", 4, 4), ("B", 2, 1), ("C", 2, 6)))
check("points, record and goal difference at home", f["home"][:2] == [{"team": "A", "value": 3, "games": 2, "won": 1, "drawn": 0, "lost": 1, "goal_diff": 1}, {"team": "C", "value": 3, "games": 1, "won": 1, "drawn": 0, "lost": 0, "goal_diff": 2}][::-1], f["home"])
def stats(season, short): return c.get("/api/stats", params={"league": short, "season": season}).json()["teams"]
off, shown = [], []
for s in c.get("/api/seasons").json()["seasons"]:
    for lg in s["leagues"]:
        st = stats(s["label"], lg["short"]) if lg["results"] and lg["table"] else {}
        if not st.get("home"): continue
        shown.append((s["label"], lg["short"]))
        sums = {}
        for x in st["home"] + st["away"]: sums[x["team"]] = sums.get(x["team"], 0) + x["value"]
        rows = next(x["standings"] for x in db.get_season_snapshot(s["label"])["data"]["leagues"] if x["short"] == lg["short"])
        off += [(s["label"], lg["short"], r["team"], r["points"], sums.get(r["team"], 0)) for r in rows if int(r["points"]) != sums.get(r["team"], 0)]
check("wherever they are shown, home and away add up to the league's own table", len(shown) >= 5 and not off, (shown, off))
old = stats("2018", "PLM")
check("a season short of a few scores has no home or away table", ("2018", "PLM") not in shown and old["complete"] and old["clean_sheets"])
check("nor an unbeaten run for a club that lacks a game", old["unbeaten"] and not {"Butali Warriors", "Strathmore University"} & {x["team"] for x in old["unbeaten"]}, [x["team"] for x in old["unbeaten"]])
check("a result entered before KHU's table has it takes nothing away", ss.team_figures([G("A", 3, 1, "B"), G("B", 2, 2, "A")], T(("A", 1, 3), ("B", 1, 0)))["home"] != [])

print("5. In the app")
hist = lambda name, league="": c.get("/api/teams/history", params={"name": name, "league": league}).json()
b = hist("Blazers Hockey Club", "PLW")
check("Blazers have the titles of Telkom Orange too, each under its name", [(t["short"], t["club"], len(t["years"])) for t in b["titles"]] == [("PLW", "Blazers Hockey Club", 1), ("PLW", "Telkom Orange", 3), ("NLW", "Telkom Orange", 7)], b["titles"])
check("their run of 32 wins through 2017 and 2018", b["records"]["winning"]["value"] == 32 and b["records"]["winning"]["on"] is False, b["records"]["winning"])
check("a men's club never has a women's title", all(t["short"] in ("PLM", "SLM") for t in hist("Strathmore University", "PLM")["titles"]))
w = hist("Wazalendo", "PLM")
check("records are games we hold, with the opponent's badge", w["records"]["biggest_defeat"]["opponent"] == "Kenya Police" and w["records"]["biggest_defeat"]["goals_against"] == 16 and w["records"]["biggest_defeat"]["opponent_logo_url"].startswith("https://"))
row = lambda i, t, p, pts: {"position": str(i), "team": t, "team_url": "", "team_logo_url": "", "played": str(p), "won": "0", "drawn": "0", "lost": "0", "goals_for": "1", "goals_against": "0", "goal_diff": "1", "points": str(pts)}
table = [row(1, "Western Jaguars", 18, 38), row(2, "Butali Warriors", 18, 37), *[row(i, t, 17, 40 - 3 * i) for i, t in enumerate(("Sikh Union Nairobi", "Wazalendo", "Parklands Sports Club", "Daikyo Heroes", "USIU – A", "Kenya Police", "Kisumu Youngstars", "Greensharks"), 3)]]
main.cache["standings"]["premier_league_men"] = {"league": "Premier League Men", "short": "PLM", "season": "2026", "standings": table}
main.cache["standings"]["super_league_men"] = {"league": "Super League Men", "short": "SLM", "season": "2026", "standings": [row(i, f"Club {i}", 5, 20 - i) for i in range(1, 13)]}
s = c.get("/api/standings/premier_league_men").json()
check("the table comes with its zones and, once decided, the champion", s["champion"] == {"club": "Western Jaguars", "points": "38", "badge": main._pdata.badge("Western Jaguars")} and s["zones"][1]["from"] == 9, s["champion"])
every = c.get("/api/standings/all").json()["standings"]
check("also in the list of all tables; an open league has none", every["premier_league_men"]["champion"]["club"] == "Western Jaguars" and every["super_league_men"]["champion"] is None and "champion" not in main.cache["standings"]["premier_league_men"])
main.cache["standings"]["premier_league_women"] = {"league": "Premier League Women", "short": "PLW", "season": "2026", "standings": [row(i, f"Club {i}", 0, 0) for i in range(1, 11)]}
check("no places are marked before the first game", c.get("/api/standings/premier_league_women").json()["zones"] == [] and len(every["super_league_men"]["zones"]) == 2)
d = c.get("/api/seasons").json()
check("this season's title counts at once, and 2026 is not a past season for that", [(x["label"], [lg["short"] for lg in x["leagues"]]) for x in d["decided"]] == [("2026", ["PLM"])] and "2026" not in [x["label"] for x in d["seasons"]])
check("so does the club's page", hist("Western Jaguars", "PLM")["titles"][0]["years"][0] == "2026")
check("a champion of old says what the club is called now", next(lg["won"]["now"] for x in d["seasons"] if x["label"] == "2017" for lg in x["leagues"] if lg["short"] == "PLW") == "Blazers Hockey Club")
x = c.get("/api/seo/seasons").text
check("search page of the champions: this season without a link to a season page", '<tr><td class="t">2026</td><td class="t">Western Jaguars</td>' in x and "to 2026" in x, x[x.find("<tbody>"):][:200])
o = c.get("/api/on-this-day", params={"day": "05-23"}).json()
check("on this day: games of earlier years, the top leagues first", o["day"] == "05-23" and o["total"] >= 3 and all(g["date"][5:] == "05-23" and g["date"] < str(datetime.now().year) for g in o["games"]) and o["games"][0]["league_short"] in ("PLM", "NLW", "PLW"), o["games"][:1])
check("today without a day; a wrong day is refused", c.get("/api/on-this-day").json()["day"] == datetime.now(main._seo.EAT).strftime("%m-%d") and [c.get("/api/on-this-day", params={"day": v}).status_code for v in ("13-01", "5-23", "x")] == [422] * 3)

print("6. What if: the games that are left")
G4 = ("Alpha", "Kisii University", "Gamma", "Delta")
main.cache["standings"]["super_league_women"] = {"league": "Super League Women", "short": "SLW", "season": "2026", "standings": [row(i, t, 0, 0) for i, t in enumerate(G4, 1)]}
def m(h, a, day, score=None, **k): return {"home_team": h, "away_team": a, "date": day, "league_short": "SLW", "home_score": score and score[0], "away_score": score and score[1], "venue": "City Park", **k}
before, stat, clock = main.cache.get("fixtures_results"), main._statuses, main._kenya_time
main._kenya_time = lambda: main.datetime(2026, 8, 1)
main.cache["fixtures_results"] = {"live": [], "results": [m("Alpha", "Kisii Uni Ladies", "2026-05-01", (1, 0)), m("Gamma", "Delta", "2026-05-01", (2, 2))],
                                  "fixtures": [m("Delta", "Alpha", "2026-08-09 13:00"), m("Kisii Uni", "Alpha", "2026-08-02 11:00"), m("Gamma", "Alpha", "2026-06-01 11:00"), m("Alpha", "Delta", "2026-08-03 11:00"), m("Alpha", "Gamma", "2026-08-04 11:00")]}
main._statuses = lambda: {main._match_key(x): {"status": s} for x, s in ((m("Alpha", "Delta", "2026-08-03 11:00"), "cancelled"), (m("Alpha", "Gamma", "2026-08-04 11:00"), "postponed"))}
w = c.get("/api/whatif/super_league_women").json()
name = lambda g: (G4[g["home"]], G4[g["away"]])
check("everybody at home to everybody once, without the games played (also under another spelling) and one that was called off", len(w["left"]) == 12 - 2 - 1 and not {("Alpha", "Kisii University"), ("Gamma", "Delta"), ("Alpha", "Delta")} & {name(g) for g in w["left"]}, [name(g) for g in w["left"]])
check("those with a day first; a day that is over or was put off is none", [(name(g), g["date"]) for g in w["left"] if "date" in g] == [(("Kisii University", "Alpha"), "2026-08-02 11:00"), (("Delta", "Alpha"), "2026-08-09 13:00")] and "date" in w["left"][0] and "date" in w["left"][1], w["left"])
check("with the table, and what its places lead to also before the season has begun", [r["team"] for r in w["standings"]] == list(G4) and w["short"] == "SLW" and c.get("/api/whatif/premier_league_men").json()["zones"][0]["to"] == 3 and c.get("/api/whatif/nope").status_code == 404, w["standings"])
main._statuses = lambda: {}
main.cache["fixtures_results"] = {"live": [m("Alpha", "Gamma", "2026-08-01 14:00")],
                                  "results": [m("Alpha", "Kisii Uni Ladies", "2026-05-01", (1, 0)), m("Alpha", "Kisii University", "2026-05-02", (0, 3)), m("Gamma", "Delta", "2026-05-01", (2, 2)), m("Alpha", "Delta", "2025-05-01", (2, 2))],
                                  "fixtures": [m("Gamma", "Delta", "2026-08-09 13:00"), m("Alpha", "Gamma", "2026-08-01 14:00"), m("Kisii University", "Delta", "2026-08-08 11:00"), m("Kisii University", "Delta", "2026-08-16 11:00"), m("Delta", "Beyond", "2026-08-16 11:00")]}
w = c.get("/api/whatif/super_league_women").json()
got = sorted((name(g), g.get("date", "")) for g in w["left"])
check("two games between two clubs are both legs, also when KHU lists them at the same club; last year's do not count", not [g for g, _ in got if set(g) == {"Alpha", "Kisii University"}] and len([g for g, _ in got if set(g) == {"Alpha", "Delta"}]) == 2, got)
check("the leg that is left has its day also when KHU lists it at the same club again, and then as KHU says", [x for x in got if set(x[0]) == {"Gamma", "Delta"}] == [(("Gamma", "Delta"), "2026-08-09 13:00")], got)
check("both legs listed at the same club: one of them the other way round, so that they are two", [x for x in got if set(x[0]) == {"Kisii University", "Delta"}] == [(("Delta", "Kisii University"), "2026-08-16 11:00"), (("Kisii University", "Delta"), "2026-08-08 11:00")], got)
check("a game that is on now is one game, though it is also among those to come", [x for x in got if set(x[0]) == {"Alpha", "Gamma"}] == [(("Alpha", "Gamma"), "2026-08-01 14:00"), (("Gamma", "Alpha"), "")], got)
main.cache["fixtures_results"], main._statuses, main._kenya_time = before, stat, clock

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
