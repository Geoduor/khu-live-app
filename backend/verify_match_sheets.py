"""Goals and cards from KHU's match sheets, and the Stats page: both forms of KHU's sheet are read right, the sheets in
the repository fit the results, scorers entered by hand win, pages are read again at sensible times, old games open,
and the figures of a season add up."""
import json, os, sys, tempfile, logging
from datetime import datetime, timedelta
logging.getLogger("apscheduler").setLevel(logging.ERROR)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import match_sheets as ms
import past_data as pd
import player_lists as pl
import season_stats as ss
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if why != "" and not ok else ""))
    if not ok: fails.append(label)

db.init_db()
K = "https://www.kenyahockeyunion.org"
url = lambda page: f"{K}/joomsport_match/{page}/"
who = lambda page, name: f'<div class="js_div_particName"><a href="{K}/joomsport_player/{page}/?sid=3622">{name}</a></div>'
icon = lambda t: f'<img class="img-responsive" src="x.png" width="24" title="{t}" alt="{t}" />' if t else ""

print("1. KHU's page")
def line(home, away, minute):
    side = lambda x, kind: (f'<td class="{kind}{"" if x else " jsHidden"}">', "</td>")
    cell = lambda x, kind, inner: side(x, kind)[0] + (inner if x else "") + "</td>"
    h, a = home or ("", "", ""), away or ("", "", "")
    return ("<tr>" + cell(home, "jsMatchPlayer", who(h[1], h[2])) + cell(home, "jsMatchEvent", icon(h[0])) + f'<td class="jstimeevent">{minute}</td>'
            + cell(away, "jsMatchEvent", icon(a[0])) + cell(away, "jsMatchPlayer", who(a[1], a[2])) + "</tr>")
def sheet(*lines, head='<div class="jsMatchHeader table-responsive"></div>'):
    table = f'<table class="jsTblVerticalTimeLine table table-striped"><tbody>{"".join(lines)}</tbody></table>' if lines else ""
    return BeautifulSoup(f"<html><body>{head}{table}<table><tr><td>Festus Onyango</td></tr></table></body></html>", "lxml")
got = ms.parse(sheet(line(("Goal", "festus-onyango-2", "Festus  Onyango"), None, "13'"), line(None, ("Goal", "dennis-awendo", "Dennis Awendo"), "15:00'"),
                     line(("Green Card", "edson-ndombi", "Edson Ndombi"), None, ""), line(None, ("Yellow card", "x-y", "X Y"), "200'"),
                     line(("Red Card", "x-z", "X Z"), None, "60'"), line(("Assist", "x-z", "X Z"), None, "60'")))
check("player, side, kind and minute of each event", got == [["home", "goal", 13, "Festus Onyango", "festus-onyango-2"], ["away", "goal", 15, "Dennis Awendo", "dennis-awendo"],
      ["home", "green", None, "Edson Ndombi", "edson-ndombi"], ["away", "yellow", None, "X Y", "x-y"], ["home", "red", 60, "X Z", "x-z"]], got)
def team(first, *rows):
    cells = lambda n, k, p, name: [f'<td class="evPlayerName">{who(p, name)}</td>', f"<td> {n} </td>", f"<td>{icon(k)}</td>"]
    order = (lambda c: c) if first else (lambda c: c[::-1])
    return f'<table class="jsTblMatchTab{" firstTeam" if first else ""}"><thead><tr><th></th><th>Quantity</th><th>Event</th></tr></thead><tbody>' + "".join(
        '<tr class="jsMatchTRevents">' + "".join(order(cells(*r))) + "</tr>" for r in rows) + "</tbody></table>"
two = BeautifulSoup(team(True, (2, "Goal", "a", "Ann A"), (1, "Green Card", "a", "Ann A")) + team(False, (1, "Goal", "b", "Ben B")), "lxml")
check("the older form, a table for each team with how many", ms.parse(two) == [["home", "goal", None, "Ann A", "a"]] * 2 + [["home", "green", None, "Ann A", "a"], ["away", "goal", None, "Ben B", "b"]], ms.parse(two))
check("a page with no sheet gives nothing", ms.parse(sheet()) == [])

print("2. The sheets in the repository")
with open(ms.FILE, encoding="utf-8") as f:
    FILE = json.load(f)
pd.apply(db); main._th._INDEX["at"] = 0
events = [(season, short, page, e) for season, ls in FILE.items() for short, games in ls.items() for page, es in games.items() for e in es]
check("193 games of 2022 to 2026 in known leagues", sum(len(g) for ls in FILE.values() for g in ls.values()) == 193 and set(FILE) == {"2022", "2023", "2024", "2025", "2026"}
      and all(short in main._past.league_meta() for ls in FILE.values() for short in ls), sum(len(g) for ls in FILE.values() for g in ls.values()))
check("every event has a side, a kind, a sensible minute, a name and the player's page",
      all(len(e) == 5 and e[0] in ("home", "away") and e[1] in ("goal", "green", "yellow", "red") and (e[2] is None or 0 <= e[2] <= 75) and e[3] and e[4] for *_, e in events))
n = lambda season, short, kinds: sum(1 for s, l, _, e in events if (s, l) == (season, short) and e[1] in kinds)
check("as many as KHU counts per player: 102 goals and 121 cards for the men this season, 27 and 16 for the women",
      (n("2026", "PLM", ("goal",)), n("2026", "PLM", ("green", "yellow", "red")), n("2026", "PLW", ("goal",)), n("2026", "PLW", ("green", "yellow", "red"))) == (102, 121, 27, 16))
known = {page for ls in pl.lists(db).values() for club in ls.values() for page, *_ in club}
check("the players are on KHU's lists, but for three", len({e[4] for *_, e in events} - known) == 3)
held = {ms.page_of(g["match_url"]): g for g in main._th.games(db.load_played_archive)}
both = [(held[page], es) for ls in FILE.values() for games in ls.values() for page, es in games.items() if page in held]
over = [g["match_url"] for g, es in both for side in ("home", "away") if sum(e[0] == side and e[1] == "goal" for e in es) > g[f"{side}_score"]]
check("they fit the results held in the repository (one goal in one game is on the wrong side)", len(both) >= 20 and len(over) == 1, (len(both), over))
g = held[ms.page_of(over[0])]
check("goals that cannot be right are left out, the cards stay", not [e for e in ms.events(db, g) if e[1] == "goal"] and [e for e in ms.events(db, g) if e[1] != "goal"] == [e for e in FILE["2025"]["NLM-EZ"][ms.page_of(over[0])] if e[1] != "goal"])

print("3. When a page is read again")
now = datetime(2026, 12, 27, 20)
game = lambda page, days, h=1, a=0, **o: {"match_url": url(page), "home_score": h, "away_score": a, "played": now - timedelta(days=days), **o}
def seen(page, events, ago): ms.save(db, page, events, now - ago)
H = lambda x: timedelta(hours=x)
goal = lambda name="Ann A", side="home": [side, "goal", 5, name, "ann-a"]
G = [game("never-old", 100), game("never-new", 1), game("fresh", 1), game("fresh-again", 1), game("weeks", 10), game("months", 60), game("ages", 200), game("ages-again", 200), game("full", 200), game("part", 10, 3, 0),
     {**game("x", 1), "match_url": ""}, {**game("no-score", 1), "home_score": None}, {**game("no-date", 1), "played": datetime.min}]
for page, es, ago in (("fresh", [], H(5)), ("fresh-again", [], H(7)), ("weeks", [], H(20)), ("months", [], H(100)), ("ages", [], H(24 * 40)), ("ages-again", [], H(24 * 46)), ("full", [goal()], H(24 * 29)), ("part", [goal()], H(25))):
    seen(page, es, ago)
due = [ms.page_of(u) for u in ms.due(db, G, now)]
check("games never looked at first (newest first), then those whose turn it is", due == ["never-new", "never-old", "no-date", "fresh-again", "part", "ages-again"], due)
in_file = next(iter(FILE["2026"]["PLM"])); whole = next((p, es) for p, es in FILE["2026"]["PLM"].items() if [e[1] for e in es].count("goal") == 1)
check("a game in the file with every goal named is not read again; one with goals missing is",
      ms.due(db, [game(whole[0], 5, 1, 0)], now) == [] and ms.due(db, [game(whole[0], 5, 4, 0)], now) == [url(whole[0])])

print("4. Reading them")
asked, waits = [], []
seen("kept", [goal()], H(24 * 60))
full = lambda: sheet(line(("Goal", "festus-onyango-2", "FESTUS ONYANGO"), None, "13'"))
def fetch(u):
    asked.append(ms.page_of(u)); a = answers.get(ms.page_of(u))
    if isinstance(a, Exception): raise a
    return a
answers = {"a": full(), "b": RuntimeError("timeout"), "c": BeautifulSoup("<html><body>Just a moment...</body></html>", "lxml"), "d": sheet(), "kept": sheet()}
games = [game(p, i + 1) for i, p in enumerate("abcd")] + [game("kept", 30, 3, 0)]
done = ms.refresh(db, games, fetch, lambda: waits.append(1))
rows = {r["page"]: json.loads(r["data_json"]) for r in ms.saved(db)}
check("one page at a time with a pause; a broken page or one that is no match page is tried again later", asked == ["a", "b", "c", "d", "kept"] and len(waits) == 5 and done == {"read": 3, "new": 1, "failed": 2} and "b" not in rows and "c" not in rows, (asked, done))
check("a page that has lost its sheet never empties the one we have", rows["kept"] == [goal()] and rows["d"] == [] and rows["a"] == [["home", "goal", 13, "FESTUS ONYANGO", "festus-onyango-2"]])
asked.clear(); answers = {}
done = ms.refresh(db, [game(f"down{i}", 1) for i in range(40)], fetch, lambda: None)
check("when KHU's site is down it stops after five", len(asked) == 5 and done["failed"] == 5)
asked.clear(); answers = {f"many{i}": sheet() for i in range(50)}
ms.refresh(db, [game(f"many{i}", 1) for i in range(50)], fetch, lambda: None)
check("at most 30 pages a time", len(asked) == 30)

print("5. In the app")
def res(page, date, h, hs, as_, a, short="PLM", **o):
    return {"match_url": url(page) if page else "", "date": date, "home_team": h, "away_team": a, "home_score": hs, "away_score": as_, "league_short": short,
            "league": {"PLM": "Premier League Men", "PLW": "Premier League Women"}[short], "state": "FT", "venue": "", **o}
W = "premier-league-men-plm-2026-western-jaguars-vs-kisumu-youngsters"
R = [res(W, "23-05-2026 13:00", "Western Jaguars", 2, 1, "Kisumu Youngstars"), res("a", "30-05-2026 15:00", "Butali Warriors", 1, 0, "Kenya Police"),
     res("part", "06-06-2026 15:00", "Butali Warriors", 0, 0, "Wazalendo"), res("none", "07-06-2026 15:00", "Wazalendo", 2, 2, "Western Jaguars")]
db.save_manual_result({**res("", "2026-06-07", "Wazalendo", 2, 2, "Western Jaguars"), "scorers": [{"team": "home", "player_name": "Hand Entered", "minute": 9}], "cards": []})
data = {"results": [dict(r) for r in R], "fixtures": [], "live": []}
main.add_match_sheets(data)
at = {ms.page_of(r["match_url"]): r for r in data["results"]}
check("a result gets KHU's scorers and cards", [(s["team"], s["player_name"], s["minute"]) for s in at[W]["scorers"]] == [("away", "Ketane Okoth", 10), ("home", "Ivan Ludiali", 21), ("home", "Godfrey Fedha", 55)]
      and len(at[W]["cards"]) == 6 and at[W]["scorers_from"] == "khu", at[W]["scorers"])
check("a player has the same name everywhere, however the sheet writes it", at["a"]["scorers"][0]["player_name"] == "Festus Onyango", at["a"]["scorers"])
check("more goals named than scored: not shown", ms.load(db)["part"] == [goal()] and at["part"]["scorers"] == [])
check("scorers entered by hand show on KHU's copy of the game", at["none"]["scorers"][0]["player_name"] == "Hand Entered" and at["none"]["scorers_from"] == "")
again = {"results": [{**r} for r in data["results"]]}; ms.save(db, "a", [["home", "goal", 13, "x", "festus-onyango-2"], ["away", "red", 20, "Some One", "some-one"]])
main.add_match_sheets(again)
check("a changed sheet replaces what an earlier refresh put there", [c["player_name"] for c in next(r for r in again["results"] if r["match_url"] == url("a"))["cards"]] == ["Some One"])
ann = next(p for p in pl.people(db) if "ketane-okoth" in {x for r in p["rows"] for x in r["pages"]})
pl.set_hidden(db, sorted(ann["ids"])[0], True); main.add_match_sheets(again)
check("a player the admin removed is not named", [s["player_name"] for s in next(r for r in again["results"] if W in r["match_url"])["scorers"]] == ["Ivan Ludiali", "Godfrey Fedha"])
pl.set_hidden(db, sorted(ann["ids"])[0], False); main.add_match_sheets(again)

row = lambda club, pl_, gf, ga, pts, i: {"position": i, "team": club, "team_url": f"{K}/joomsport_team/x{i}/", "team_logo_url": "", "played": pl_, "won": 0, "drawn": 0, "lost": 0, "goals_for": gf, "goals_against": ga, "goal_diff": gf - ga, "points": pts}
main.cache["standings"] = {"premier_league_men": {"league": "Premier League Men", "short": "PLM", "gender": "men", "standings": [row("Western Jaguars", 2, 4, 3, 4, 1), row("Wazalendo", 2, 2, 2, 2, 2), row("Butali Warriors", 2, 1, 0, 4, 3), row("Kenya Police", 1, 0, 1, 0, 4), row("Kisumu Youngstars", 1, 1, 2, 0, 5)]}}
main.cache["fixtures_results"] = again
c = TestClient(main.app)
s = c.get("/api/stats", params={"league": "plm"}).json()
check("this season's stats: named scorers of the goals there were", s["season"] == "2026" and s["named"] == {"games": 3, "goals": 5} and s["games"]["goals"] == 8 and s["games"]["draws"] == 2, (s["named"], s["games"]["goals"]))
check("scorers with their club, badge and page", {(p["player_name"], p["team_name"], p["goals"]) for p in s["scorers"]} == {("Ketane Okoth", "Kisumu Youngstars", 1), ("Ivan Ludiali", "Western Jaguars", 1), ("Godfrey Fedha", "Western Jaguars", 1), ("Festus Onyango", "Butali Warriors", 1), ("Hand Entered", "Wazalendo", 1)}
      and all(len(p["player_id"]) == 12 for p in s["scorers"]))
check("each opens the player's own page", all(c.get(f"/api/players/{p['player_id']}").json().get("player_name") == p["player_name"] for p in s["scorers"] if p["player_name"] != "Hand Entered"))
check("a name on no list of KHU's has no page", ms.of(db, {"match_url": url("x1"), "home_score": 1, "away_score": 0}, {}) is None and (ms.save(db, "x1", [["home", "goal", 3, "NEW  FACE", "new-face"]]) or
      ms.of(db, {"match_url": url("x1"), "home_score": "1", "away_score": "0"}, pl.by_page(db))) == {"scorers": [{"team": "home", "player_name": "New Face", "minute": 3}], "cards": []})
check("cards, the worst first", s["cards"][0]["player_name"] == "Some One" and s["cards"][0]["red_cards"] == 1 and s["cards"][-1]["yellow_cards"] == 0)
check("the clubs' goals are the table's", [(r["team"], r["value"]) for r in s["teams"]["attack"]][:2] == [("Western Jaguars", 4), ("Wazalendo", 2)] and s["teams"]["defence"][0]["team"] == "Butali Warriors" and s["teams"]["complete"])
check("the old address still answers", c.get("/api/players/top-scorers", params={"league_short": "PLM"}).json()["count"] == 5)
db.save_player_stats("PLM", "Butali Warriors", "Onyango Festus", {"goals": 7, "appearances": 3, "yellow_cards": 0, "green_cards": 0, "red_cards": 0})
ids = {p["player_name"]: p for p in c.get("/api/stats", params={"league": "PLM"}).json()["scorers"]}
check("a season line entered by hand stands beside others", ids["Onyango Festus"]["goals"] == 7)
db.save_player_stats("PLM", "Butali Warriors", "Festus Onyango", {"goals": 9, "appearances": 3, "yellow_cards": 0, "green_cards": 0, "red_cards": 0})
ids = [p["goals"] for p in c.get("/api/stats", params={"league": "PLM"}).json()["scorers"] if p["player_name"] == "Festus Onyango"]
check("and replaces what we count for that player", ids == [9], ids)
for x in db.load_player_stats(): db.delete_player_stats(x["stat_key"])

print("6. Past seasons")
p25 = c.get("/api/stats", params={"league": "SLM", "season": "2025"}).json()
check("an old season: goals named in its games", p25["season"] == "2025" and p25["games"]["games"] == 110 and p25["named"]["goals"] == sum(p["goals"] for p in p25["scorers"]) == 23 and p25["teams"]["complete"], (p25["games"]["games"], p25["named"]))
p19 = c.get("/api/stats", params={"league": "PLM", "season": "2019"}).json()
check("27 of 90 games: only the table's figures", p19["teams"]["complete"] is False and p19["teams"]["attack"] and not p19["teams"]["clean_sheets"] and not p19["teams"]["unbeaten"])
check("nothing on record: 404; an odd season: 422", c.get("/api/stats", params={"league": "XXX"}).status_code == 404 and c.get("/api/stats", params={"league": "PLM", "season": "1999"}).status_code == 404 and c.get("/api/stats", params={"league": "PLM", "season": "20x5"}).status_code == 422)
old = next(iter(FILE["2025"]["SLM"]))
real_scrape, main.scrape_match_detail = main.scrape_match_detail, lambda u: (_ for _ in ()).throw(AssertionError("KHU asked"))
m = c.get("/api/match", params={"url": url(old)}).json()
check("a game of an old season opens, from our own record", m["season"] == "2025" and m["home_score"] is not None and m["league"] == "Super League Men" and m["state"] == "FT" and m["scorers"] and m["home_team_url"].startswith(K) and len(m["date"]) >= 10, m)
check("an address that is no match we know: 404, and KHU is not asked", c.get("/api/match", params={"url": url("made-up")}).status_code == 404)
main.archive_current_matches(); main._th._INDEX["at"] = 0
main.scrape_match_detail = lambda u: {"error": "Could not reach"}
m = c.get("/api/match", params={"url": url(W)}).json()
check("this season's game opens from our record when KHU's site does not answer", m.get("home_score") == 2 and len(m["scorers"]) == 3, m)
main.scrape_match_detail = real_scrape
h = c.get("/api/matches/history", params={"season": "2025", "league": "SLM", "kind": "results", "limit": 100}).json()["matches"] + c.get("/api/matches/history", params={"season": "2025", "league": "SLM", "kind": "results", "limit": 100, "offset": 100}).json()["matches"]
check("the lists of old results name the scorers", sum(len(x.get("scorers") or []) for x in h) == 23)

print("7. Player pages and awards")
who_ = {p["player_name"]: p["player_id"] for p in c.get("/api/stats", params={"league": "PLM"}).json()["scorers"]}
f = c.get(f"/api/players/{who_['Festus Onyango']}").json()
check("this season's goals with the game", f["goals"] == 1 and [(g["opponent"], g["minute"], g["match_url"]) for g in f["goals_log"]] == [("Kenya Police", 13, url("a"))], f["goals_log"])
y = c.get(f"/api/players/{who_['Godfrey Fedha']}").json()
check("and the record of each season", y["seasons"][0] == {"season": "2026", "goals": 1, "green_cards": 0, "yellow_cards": 0, "red_cards": 0}, y["seasons"])
main._season_index["at"] = 0
snap = db.get_season_snapshot("2025")
leagues = {lg["short"]: lg for lg in next(x for x in c.get("/api/seasons").json()["seasons"] if x["label"] == "2025")["leagues"]}
a = leagues["SLW"]["awards"]
check("a season's awards, with the winner's page and the club KHU listed them for", [(x["award"], x["player"], x["club"], bool(x["player_id"])) for x in a] == [("MVP", "Diana Cherono", "Mwiki Hockey Club", True), ("Top scorer", "Clementine Sims", "", True)], a)
check("the National League's are for all its zones", [(x["player"], x["short"], bool(x["player_id"])) for x in leagues["NLM-EZ"]["awards"]] == [("Alfred Sang", "NLM", False), ("Leon Chege", "NLM", True)], leagues["NLM-EZ"]["awards"])
d = c.get(f"/api/players/{a[0]['player_id']}").json()
check("a player's page shows the award", d["player_name"] == "Diana Cherono" and d["awards"] == [{"season": "2025", "award": "MVP", "league": "Super League Women"}], d["awards"])
check("every award names a player on KHU's lists or has no page", all(not x["page"] or x["page"] in known for x in pd.awards()))

print("8. Backup, and games KHU moves to another day")
b = __import__("backup").build_backup()
check("sheets are in the backup and come back, never over newer ones", {r["page"] for r in b["match_sheets"]} >= {"a", "part"} and ms.restore(db, [{"page": "zz", "data_json": json.dumps([goal(), "junk", ["home", "blue", 1, "X", "x"], ["up", "goal", 1, "X", "x"]]), "checked_at": now.isoformat()}, {"page": "a", "data_json": "[]", "checked_at": now.isoformat()}]) == 1
      and ms.load(db)["zz"] == [goal()] and ms.load(db)["a"])
main._th.refresh(db.load_played_archive); before = db.count_played_archive()
main.cache["fixtures_results"]["results"] = [{**r, "date": "31-05-2026 15:00"} if r["match_url"] == url("a") else r for r in again["results"]]
main.archive_current_matches()
check("the copy on the old day is forgotten at once", main._th.moved_copies([(main._match_key(r), r) for r in main.cache["fixtures_results"]["results"]]) == [])
main._th.refresh(db.load_played_archive)
days = [g["date"] for g in main._th.games(db.load_played_archive) if g["match_url"] == url("a")]
check("a game moved to another day is kept once, on the new day", days == ["2026-05-31"] and db.count_played_archive() == before, (days, before, db.count_played_archive()))
check("games without a page (entered by hand, old papers) are left alone", main._th.moved_copies([("k", {"match_url": ""})]) == [])
flipped = res("", "31-05-2026 15:00", "Kenya Police", 0, 1, "Butali Warriors")
db.archive_matches([(main._match_key(flipped), flipped)]); main._th.refresh(db.load_played_archive)
ghost = main._match_key(flipped)
check("a hand copy with home and away swapped stays while KHU has no copy with a page", main._th.moved_copies([(k, {**m, "match_url": ""}) for k, m in [(main._match_key(r), r) for r in main.cache["fixtures_results"]["results"]]]) == [])
main.archive_current_matches(); main._th.refresh(db.load_played_archive)
kept = [(g["home_team"], g["away_team"]) for g in main._th.games(db.load_played_archive) if g["date"] == "2026-05-31"]
check("a copy of a game that KHU shows with home and away swapped is forgotten, so it counts once", ghost not in main._th._INDEX["rows"] and kept == [("Butali Warriors", "Kenya Police")] and db.count_played_archive() == before, (kept, before, db.count_played_archive()))

print("9. The figures")
P = lambda day, h, hs, as_, a: {"date": f"2026-05-{day:02d}", "home_team": h, "away_team": a, "home_score": hs, "away_score": as_}
gs = [P(1, "A", 2, 0, "B"), P(3, "B", 1, 1, "A"), P(5, "A", 0, 1, "C"), P(7, "C", 0, 0, "A"), P(9, "A", 5, 4, "B")]
t = ss.team_figures(gs, [{"team": "A", "played": 5}, {"team": "B", "played": 3}, {"team": "C", "played": 2}])
check("goals from the games when the table has none", [(r["team"], r["value"], r["games"]) for r in t["attack"]] == [("A", 8, 5), ("B", 5, 3), ("C", 1, 2)] and [(r["team"], r["value"]) for r in t["defence"]] == [("C", 0), ("A", 6), ("B", 8)], t["attack"])
check("clean sheets and the longest unbeaten run, the latest of equal ones", [(r["team"], r["value"]) for r in t["clean_sheets"]] == [("A", 2), ("C", 2)] and [(r["team"], r["value"], r["first"], r["on"]) for r in t["unbeaten"]] == [("A", 2, "2026-05-07", True), ("C", 2, "2026-05-05", True)], t["unbeaten"])
f = ss.game_figures(gs)
check("games that stand out", (f["games"], f["goals"], f["home_wins"], f["draws"], f["away_wins"]) == (5, 14, 2, 2, 1) and f["biggest_wins"] == [] and [g["home_score"] for g in f["most_goals"]] == [5])
check("without a table or a known number of games nothing is called complete", ss.team_figures(gs, [])["complete"] is False and ss.team_figures(gs, [], 5)["complete"] is True and ss.team_figures([], [], 5)["complete"] is False)

print("\n" + ("ALL MATCH SHEET CHECKS PASSED" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
