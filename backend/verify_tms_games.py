"""One of Kenya's games in full: the page at FIH (tms_pages.match), what is kept of it (tms_games.py), and what the app gets (kenya.game_page)."""
import json, logging, os, sys, tempfile
os.environ["ADMIN_TOKEN"] = "tok-123"
for name in ("apscheduler", "tms_games", "httpx", "httpx2"): logging.getLogger(name).setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
from datetime import date
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import kenya as k, main, rankings, tms_feed, tms_games as tg, tms_pages as tp
fails = []
def check(label, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{f' ({detail})' if detail and not ok else ''}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()
main.scheduler.remove_all_jobs()

# ── a stand-in for a game's page: the parts that are read, marked up as FIH does ──
def rows(cells, tag="td"): return "<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in cells) + "</tr>"
def team(name, players, coach="", more=""):
    body = "".join(f"<tr><td class='text-right'>{n}</td><td><a href='https://tms.fih.ch/players/9'>{p} </a></td><td class='text-center'>{m}</td><td></td><td><span class='badge type_G popovers'>29 </span></td></tr>" for n, p, m in players)
    staff = (f"<tr><td> COACH </td><td><a href='https://tms.fih.ch/teamstaff/1'>{coach}</a></td></tr>" if coach else "") + "<tr><td> MANAGER </td><td>NAMASAKE Glennis</td></tr>"
    return (f"<div class='col-md-6'><div class='portlet box blue'><div class='portlet-title'><div class='caption'>{name}</div></div><div class='portlet-body'><table><tbody>"
            f"<tr><th>#</th><th>Name</th><th>Min</th><th> 1st </th><th> 2nd </th></tr>{body}{staff}</tbody></table></div></div></div>")
def page(home, away, score, status, lineups="", goals=(), cards=(), kicks=(), officials=(), venue="Pitch 1"):
    goal = "".join(rows(g) for g in goals) or "<tr><td>No goals scored</td></tr>"
    kick = f"<table><tbody>{rows(('Team', 'Attacker', 'Defender', 'Result', 'Score'), 'th')}</tbody><tbody>{''.join(rows((t, a, 'X Y', r, '1 - 0')) for t, a, r in kicks)}</tbody></table>" if kicks else ""
    card = "".join(f"<tr><td>{t} <i></i>{t}</td><td>{m}</td><td>{s}</td><td><a href='#'>{p}</a></td><td class='cardG'> {c} </td><td><a></a></td></tr>" for t, m, s, p, c in cards) or "<tr><td colspan=6>No cards issued</td></tr>"
    who = "".join(f"<tr><td>{r} </td><td><a href='https://tms.fih.ch/{u}'>{n}</a></td></tr>" for r, n, u in officials)
    return (f"<table><tr><td>What are the statistics terms' definitions?</td></tr></table><div id='match_id_1' class='match'><div class='match_header'><h2 class='text-center'>2022 Africa Cup of Nations (W)</h2>"
            f"<h3>3rd - 4th place</h3><div class='row'><div class='col-md-4'><h2> {home}</h2></div><div class='col-md-4'><h3 class='match_scoreline'>{score}</h3><h4><span class='match_status'>{status}</span><span class='match_minute'></span></h4></div>"
            f"<div class='col-md-4'><h2>{away} </h2></div></div></div></div><div class='tab-content'><div id='lineups3' class='tab-pane'><div class='row'>{lineups}</div></div>"
            f"<div id='goals'><table>{rows(('Team', 'Minute', 'Shirt #', 'Player', 'Action', 'Score'), 'th')}{goal}</table>{kick}</div>"
            f"<div id='cards'><table><caption>G - Green, Y - Yellow, R - Red</caption>{rows(('Team', 'Minute', 'Shirt #', 'Person', 'Type', 'Umpire'), 'th')}{card}</table></div>"
            f"<div id='officials'><table>{rows(('Role', 'Official'), 'th')}{who}</table></div>"
            f"<div id='details'><table><tr><th>Match #</th><td>32</td></tr><tr><th>Date/Time</th><td>2022-01-23 12:00</td></tr><tr><th>Venue</th><td>{venue}</td></tr></table></div></div>")
soup = lambda html: BeautifulSoup(html, "html.parser")
KEN = [(1, "MAKENA Fiona (GK)", ""), (4, "MAKOKHA Grace", "X"), (5, "ONYANGO Vivian", "X"), (6, "KIPSANG Lynne", "X"), (7, "OWITI Mourine", "17"), (10, "KEMUNTO Naom", "24+"), (14, "ADHIAMBO Milicent (GK)", "X"), (15, "KUIRA Rhoda (C)", "X"), (19, "OKUMU Maureen", "DNP"), (21, "CHEBET Eleanor", "S")]
ZIM = [(1, "CLIPSTONE Jordyn (GK)", "X"), (2, "MATHIESON Jenna (GK)", "16"), (4, "LEVEY Amy-Lee", "X")]
KICKS = [("Kenya", "KIPSANG Lynne", "Goal"), ("Zimbabwe", "WILLIAMS Michelle", "No Goal"), ("Kenya", "MAKOKHA Grace", "No Goal"), ("Zimbabwe", "LEVEY Amy-Lee", "Not Taken"), ("Kenya", "CHEBET Eleanor", "Goal"), ("Zimbabwe", "ELIJAH Tinodiwanashe", "Goal"), ("Kenya", "KUIRA Rhoda", "Goal")]
OFF = [("Umpire", "CLEMENT Cynthia (GHA)", "competitions/1385/matchofficial/6885"), ("Umpire", "KABASO Peter (KEN)", "competitions/1385/matchofficial/11400"), ("Reserve Umpire", "du PLESSIS Liana (NAM)", "competitions/1385/matchofficial/20943"), ("Technical Officer", "SOMEBODY New", "x"), ("<b>Tournament Director</b>", "ADOLWA Ester (KEN)", "officials/17226")]
THIRD = page("Kenya", "Zimbabwe", "0 - 0 (3 - 1 SO)", "Official", team("Kenya", KEN, "JOW Jacqueline") + team("Zimbabwe", ZIM), cards=[("Kenya", 29, 5, "ONYANGO Vivian", "G"), ("Zimbabwe", 48, 17, "NENGARE Farirai", "Y (5')"), ("Kenya", "60+", 6, "KIPSANG Lynne", "R")], kicks=KICKS, officials=OFF)

print("── reading a page ──")
m = tp.match(soup(THIRD))
check("teams, score, shoot-out; a pitch number is no ground", (m["home"], m["away"], m["score"], m["so"], m["state"], m["venue"]) == ("Kenya", "Zimbabwe", [0, 0], [3, 1], "Official", ""), m)
P = {p["name"]: p for p in m["lineups"]["home"]["players"]}
check("who started, who came on and when, who stayed on the bench", (P["Grace Makokha"].get("start"), P["Mourine Owiti"].get("on"), P["Naom Kemunto"].get("on"), [n for n, p in P.items() if not p.get("start") and not p.get("on")]) == (True, "17", "24+", ["Fiona Makena", "Maureen Okumu", "Eleanor Chebet"]))
check("the keepers, the captain, the coach; the manager is left out", (P["Milicent Adhiambo"].get("gk"), P["Rhoda Kuira"].get("captain"), m["lineups"]["home"].get("coach"), m["lineups"]["away"].get("coach"), len(P)) == (True, True, "Jacqueline Jow", None, 10))
check("the shoot-out one by one, without those that were not taken", [(x["team"], x["player"], x["scored"]) for x in m["kicks"]] == [("home", "Lynne Kipsang", True), ("away", "Michelle Williams", False), ("home", "Grace Makokha", False), ("home", "Eleanor Chebet", True), ("away", "Tinodiwanashe Elijah", True), ("home", "Rhoda Kuira", True)])
check("cards with one letter, also after the time was up", [(e["kind"], e["team"], e["player"], e["time"]) for e in m["events"]] == [("green", "home", "Vivian Onyango", "29'"), ("yellow", "away", "Farirai Nengare", "48'"), ("red", "home", "Lynne Kipsang", "60+'")])
check("umpires and officials, with their country and number", [(o["role"], o["name"], o.get("country"), o.get("id")) for o in m["officials"]] == [
    ("Umpire", "Cynthia Clement", "Ghana", 6885), ("Umpire", "Peter Kabaso", "Kenya", 11400), ("Reserve Umpire", "Liana du Plessis", "Namibia", 20943), ("Technical Officer", "New Somebody", None, None), ("Tournament Director", "Ester Adolwa", "Kenya", None)])
kinds = tp.match(soup(page("Korea", "Trinidad &amp; Tobago", "5 - 2 AET", "Official", team("Korea", ZIM), goals=[("Korea", 13, "", "", "Own Goal", ""), ("Trinidad &amp; Tobago", 12, 3, "DE FREITAS Bob", "Penalty Corner", ""), ("Korea", "30+", 4, "KIM Jin", "Penalty Stroke", ""), ("Korea", 31, 4, "KIM Jin", "C", ""), ("Korea", 32, 4, "KIM Jin", "Challenge Goal", ""), ("Korea", 33, 4, "KIM Jin", "Field Goal", "")], venue="Sikh Union Club - Pitch 1")))
check("every kind of goal, an own goal without a name", [(e["team"], e["player"], e["time"], e.get("how")) for e in kinds["events"]] == [("away", "Bob De Freitas", "12'", "penalty corner"), ("home", "", "13'", "own goal"), ("home", "Jin Kim", "30+'", "penalty stroke"), ("home", "Jin Kim", "31'", "challenge goal"), ("home", "Jin Kim", "32'", "challenge goal"), ("home", "Jin Kim", "33'", None)], kinds["events"])
check("the app's names for the countries, a real ground", (kinds["home"], kinds["away"], kinds["score"], kinds["venue"]) == ("South Korea", "Trinidad and Tobago", [5, 2], "Sikh Union Club"))
t = tp.turned(m)
check("turned round: everything changes side, twice is back", (t["home"], t["so"], t["events"][0]["team"], t["kicks"][0]["team"], t["lineups"]["away"]["coach"]) == ("Zimbabwe", [1, 3], "away", "away", "Jacqueline Jow") and tp.turned(t) == m)
check("other pages give nothing", [tp.match(soup(h)) for h in ("", "<h1>Maintenance</h1>", page("Kenya", "Kenya", "1 - 0", "Official"), page("", "Ghana", "1 - 0", "Official"))] == [{}, {}, {}, {}])
bad = tp.match(soup(page("Kenya", "&lt;script&gt;x&lt;/script&gt;" + "y" * 90, "100 - 0", "Official", team("Kenya", [(4, "&lt;img src=x&gt; Bob" + "z" * 200, "X")] * 80))))
check("markup is taken out, long things are cut, an impossible score is none", "<" not in json.dumps(bad) and len(bad["away"]) <= 40 and bad["score"] is None and len(bad["lineups"]["home"]["players"]) == 30 and all(len(p["name"]) <= 60 for p in bad["lineups"]["home"]["players"]))

print("── the past, page by page ──")
E = k.events([], "2026-12-28"); past = k.past_games()
check("185 games have a page", len(past) == 185 and k.find_game(E, 16219)[1]["opp"] == "Zimbabwe" and k.find_game(E, 1) is None)
site, asked, now = {}, [], [1000.0]
def get(path):
    asked.append(path)
    if path not in site: raise ConnectionError("no answer")
    return soup(site[path])
clock = lambda: now[0]
tg._start = 0
def lineup(o): return team("Kenya", KEN) + team(o, ZIM)
top = sorted(past, reverse=True)[:3]
def as_fih(n, **x):
    g = past[n]; home, away, a, b = (g["opp"], "Kenya", g["against"], g["for"]) if g.get("away") else ("Kenya", g["opp"], g["for"], g["against"])
    return page(home, away, x.pop("score", f"{a} - {b}"), x.pop("status", "Official"), lineup(g["opp"]), goals=x.pop("goals", [("Kenya", 3, 5, "ONYANGO Vivian", "Field Goal", "")]), **x)
site[f"/matches/{top[0]}"] = as_fih(top[0])
left = tg.fill(db, past, get, clock)
check("the newest game first, one page at a time", asked == [f"/matches/{top[0]}"] and left == 185 and tg.load(db, top[0])["home"] and tg.STATUS["kept"] == 1)
tg.fill(db, past, get, clock)
check("a page that does not load is skipped for ten minutes", asked[-1] == f"/matches/{top[1]}" and tg.load(db, top[1]) == {} and "no answer" in tg.STATUS["last_error"])
site[f"/matches/{top[2]}"] = as_fih(top[2], score="9 - 9")
tg.fill(db, past, get, clock); now[0] += 700
check("a page with another score is not kept, and not asked for again soon", asked[-1] == f"/matches/{top[2]}" and tg.load(db, top[2]) == {} and tg._later[top[2]] > now[0] + 3600)
site[f"/matches/{top[1]}"] = as_fih(top[1]); tg.fill(db, past, get, clock)
check("the one that failed is tried again", asked[-1] == f"/matches/{top[1]}" and tg.load(db, top[1]) != {})
old = past[940]
check("1984: FIH has the line-ups but not the result", tg.checked(tp.match(soup(as_fih(940, score="0 - 0", status="Complete", goals=()))), old)["score"] is None and tg.checked(tp.match(soup(as_fih(940, score="0 - 0", status="Complete"))), old) == {})
check("another opponent, or no line-ups: not kept", tg.checked(m, past[top[0]]) == {} and tg.checked({**m, "lineups": {}}, past[16219]) == {} and tg.checked({}, past[16219]) == {})
n = len(asked); os.environ["TMS_FEED_ENABLED"] = "0"
check("switched off: nothing is read, what is kept shows", tg.fill(db, past, get, clock) == 183 and tg.sheet(db, 16219, past[16219], get, clock) == {} and tg.sheet(db, top[0], past[top[0]], get, clock) and len(asked) == n)
del os.environ["TMS_FEED_ENABLED"]
site["/matches/16219"] = THIRD
check("a fan opens a game that is not here yet: it is read at once, and only once", tg.sheet(db, 16219, past[16219], get, clock)["so"] == [3, 1] and tg.sheet(db, 16219, past[16219], get, clock) and asked.count("/matches/16219") == 1)
check("a game of the app's own tournaments is left to tms_feed.py", tg.sheet(db, 555, {"id": "tms-555", "opp": "Ghana", "for": 1, "against": 0}, get, clock) == {} and "/matches/555" not in asked)
tg._kept.clear(); tg._known = None
check("it is all there after a restart", tg.load(db, 16219)["kicks"][0]["player"] == "Lynne Kipsang" and tg.fill(db, {16219: past[16219]}, get, clock) == 0)
for i in range(1, tg.IN_MEMORY + 30): tg.keep(db, 10_000_000 + i, m); tg.load(db, 10_000_000 + i)
check("not all of them are held in memory", len(tg._kept) <= tg.IN_MEMORY)

print("── what the app gets ──")
main._seo_today = lambda: date(2026, 12, 28)
main._player_page = lambda khu: {"rhoda-kuira": "a" * 12}.get(khu, "")
tp_get, tp.get = tp.get, lambda path, timeout=15: get(path)
c = TestClient(main.app)
r = c.get("/api/kenya/game/16219").json()
check("the game", (r["team"], r["name"], r["event"]["name"], r["home"], r["away"], r["score"], r["so"], r["date"], r["stage"], r["live"]) == ("women", "Kenya women", "Africa Cup of Nations 2022", "Kenya", "Zimbabwe", [0, 0], [3, 1], "2022-01-23", "3rd place", None), r)
check("players go by the name they have at KHU, in the line-up and in the shoot-out", [p["name"] for p in r["sheet"]["lineups"]["home"]["players"] if p["no"] == 6] == ["Lynne Tamunai"] and r["sheet"]["kicks"][0]["player"] == "Lynne Tamunai" and r["sheet"]["events"][-1]["player"] == "Lynne Tamunai")
check("a link to FIH's page", r["source"] == "https://tms.fih.ch/matches/16219")
moved = c.get("/api/kenya/game/21793").json()
check("what it did to the world ranking", (moved["home"], moved["score"], moved["ranking"]) == ("Kenya", [1, 3], {"points": -50.82, "before": 50, "after": 64}))
check("no page yet: the game shows without it", moved["sheet"] is None and moved["event"]["place"] == "Ismailia, Egypt")
check("Kenya listed second stays second", (lambda x: (x["home"], x["score"]))(c.get(f"/api/kenya/game/20999").json()) == ("Egypt", [2, 2]))
check("only Kenya's games", [c.get(f"/api/kenya/game/{x}").status_code for x in ("12", "0", "-5", "abc", "1/..")] == [404, 404, 404, 422, 404])
squad = {"team": "women", "squad": [{"name": "Rhoda Kuira", "khu": "gone"}]}
gone = k.named(m, squad, lambda khu: None if khu == "gone" else "")
check("a player the admin took off is not named", "Rhoda Kuira" not in json.dumps(gone) and len(gone["lineups"]["home"]["players"]) == 9 and gone["kicks"][-1]["player"] == "")
linked = k.named(m, squad, lambda khu: "b" * 12)
check("a player with a page here is linked to it", next(p for p in linked["lineups"]["home"]["players"] if p["no"] == 15)["player"] == "b" * 12 and linked["kicks"][-1]["id"] == "b" * 12 and "player" not in linked["lineups"]["away"]["players"][0])
w = c.get("/api/kenya/women").json()
check("the lists of games carry the number", all(g.get("fih") for e in w["events"] if e["start"] > "2023" for g in e["games"]) and w["ranking"][0]["games"][0]["fih"] and w["kinds"][0]["records"]["win"]["fih"] == 6247)
check("the admin sees how far it is", c.get("/api/admin/tms-feed/status", headers={"x-admin-token": "tok-123"}).json()["past_games"]["all"] == 185)

print("── a tournament of the app ──")
J = "junior-africa-cup-2027"
db.save_tournament({"id": J, "name": "Junior Africa Cup 2027", "start_date": "2027-01-22", "end_date": "2027-01-30", "venue": "Nairobi", "status": "upcoming"})
db.save_tournament_match({"match_id": "hand-1", "tournament_id": J, "stage": "Men – Pool A", "group_name": "Men Pool A", "home_team": "Zimbabwe", "away_team": "Kenya", "date": "2027-01-23 12:00", "home_score": 0, "away_score": 0, "home_so": 1, "away_so": 3, "entered_by": "Admin"})
db.save_tournament_match({"match_id": "tms-777", "tournament_id": J, "stage": "Men – Pool B", "group_name": "Men Pool B", "home_team": "Ghana", "away_team": "Egypt", "date": "2027-01-23 14:00", "entered_by": "tms-feed"})
tms_feed._load(db, J)["games"]["888"] = "hand-1"
tg.keep(db, 888, m)
r = c.get(f"/api/tournaments/{J}/match/hand-1").json()
check("its game has the line-ups too, in our order of the teams", r["sheet"]["lineups"]["away"]["coach"] == "Jacqueline Jow" and r["sheet"]["officials"][0]["name"] == "Cynthia Clement" and set(r["sheet"]) == {"kicks", "lineups", "officials"})
check("a game without them has none", "sheet" not in c.get(f"/api/tournaments/{J}/match/tms-777").json())
g = c.get("/api/kenya/game/888").json()
check("the same game on Kenya's page", (g["team"], g["event"]["name"], g["home"], g["so"], g["sheet"]["lineups"]["away"]["coach"]) == ("men-u21", "Junior Africa Cup 2027", "Zimbabwe", [1, 3], "Jacqueline Jow"))
tp.get = tp_get
print("FAILS:", fails); sys.exit(1 if fails else 0)
