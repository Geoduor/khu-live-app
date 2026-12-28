"""tms_feed.py against a stand-in for FIH's match system: finding the competition, fixtures, live, results, scorers, squads, places,
manual entries that must win, broken pages, and the alerts and pages that come out of it."""
import logging, os, sys, tempfile, time
from datetime import datetime
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import fih_feed, kenya, main, matchday_push, push
import tms_feed as tf
import tms_games
import tms_pages as tp
push.DB_PATH = db.DB_PATH
fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

db.init_db(); db.init_tournament_tables(); push.init_push_table()
JAC = "junior-africa-cup-2027"
T = {"id": JAC, "name": "Junior Africa Cup 2027", "start_date": "2027-01-22", "end_date": "2027-01-30", "venue": "Dashmesh Hockey Stadium, Sikh Union Club, Nairobi", "status": "upcoming"}
db.save_tournament(T)
db.save_tournament({"id": "gesoko", "name": "Gesoko Memorial Hockey Tournament", "start_date": "2027-01-22", "end_date": "2027-01-24", "venue": "Kisumu Simba"})
db.save_tournament({"id": "clubs", "name": "Africa Cup for Club Champions 2027", "start_date": "2027-01-10", "end_date": "2027-01-31", "venue": "Harare, Zimbabwe"})

# ── the stand-in: the parts of FIH's pages that are read, in the order and with the headings they really have ──
HELP = "<table><tr><td>What is a Competition?</td></tr><tr><td>Help Centre</td></tr></table>"
def head(name, days): return f"<h1>{name}</h1><h3>Nairobi, Kenya</h3><h4> {days} </h4>"
def row(n, mid, when, teams, score, status, venue="Pitch 1"):
    return (f'<tr><td class="text-center">{n}</td><td><span>{when}</span></td><td><a href="https://tms.fih.ch/matches/{mid}">{teams}</a></td><td>{score}</td>'
            f"<td><b>{status}</b></td><td>{venue}</td><td></td><td><a href='https://tms.fih.ch/matches/{mid}/lineups/1'>Lineup</a></td></tr>")
def matches(name, days, rows):
    return HELP + head(name, days) + ("<table class='table table-condensed table-hover'><thead><tr><th>Match #</th><th>Date/Time</th><th>Details</th><th>Scoreline</th><th>Status</th>"
            "<th>Venue</th><th>Reports</th><th>Actions</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")
def goals_page(goals, cards=()):
    g = "".join(f"<tr><td>{t}</td><td>{m}</td><td>{s}</td><td>{p}</td><td>{a}</td><td>{sc}</td></tr>" for t, m, s, p, a, sc in goals)
    c = "".join(f"<tr><td>{t} <span>{t}</span></td><td>{m}</td><td>{s}</td><td>{p}</td><td>{k}</td><td>X</td></tr>" for t, m, s, p, k in cards) or "<tr><td colspan=6>No cards issued</td></tr>"
    return (HELP + f"<div id='goals'><table><tr><th>Team</th><th>Minute</th><th>Shirt #</th><th>Player</th><th>Action</th><th>Score</th></tr>{g}</table></div>"
            f"<div id='cards'><table><tr><th>Team</th><th>Minute</th><th>Shirt #</th><th>Person</th><th>Type</th><th>Umpire</th></tr>{c}</table></div>")
SQUAD = HELP + ("<table><tr><th>Shirt #</th><th>Player</th><th>Goals</th><th>Games Played</th><th>Current Caps</th></tr>"
    "<tr><td>1</td><td>OTIENO Josephat (GK)</td><td>0</td><td>2</td><td>8</td></tr><tr><td>7</td><td>WESONGA Vincent (C)</td><td>2</td><td>2</td><td>8</td></tr>"
    "<tr><td>9</td><td>OMWAKA Mathias</td><td>1</td><td>2</td><td>12</td></tr><tr><td></td><td></td><td>3</td><td></td></tr></table>"
    "<table><tr><th>Name</th><th>Role</th></tr><tr><td>NDITI Julius</td><td>Team Manager</td></tr><tr><td>LUGALIA Kevin</td><td>Head Coach</td></tr></table>")
SEARCH = HELP + "".join(f'<a href="https://tms.fih.ch/competitions/{i}">{n}</a>' for i, n in (
    (1962, "Junior Africa Cup [JAC] 2026 (M)"), (1963, "Junior Africa Cup [JAC] 2026 (W)"), (1772, "Junior Africa Cup [JAC] 2024 (M)"), (1771, "Junior Africa Cup [JAC] 2024 (W)"),
    (1664, "Indoor Africa Cup [IAC] 2024 (Men)")))
M, W = "Junior Africa Cup [JAC] 2026 (M)", "Junior Africa Cup [JAC] 2026 (W)"
DAYS = "22 - 30 Jan 2027"
site, asked = {}, []
def get(path):
    asked.append(path)
    if path not in site: raise ValueError("404 " + path)
    return BeautifulSoup(site[path], "html.parser")

print("── reading pages ──")
soup = lambda html: BeautifulSoup(html, "html.parser")
check("days of a competition, also over two months or years", [tp.dates(soup(head("x", d))) for d in (DAYS, "29 Oct - 5 Nov 2023", "28 Dec 2026 - 3 Jan 2027", "soon")] == [
    ("2027-01-22", "2027-01-30"), ("2023-10-29", "2023-11-05"), ("2026-12-28", "2027-01-03"), ("", "")])
check("men's or women's from the name", [tp.side_of(n) for n in (M, W, "2016 Junior African Cup: Men", "13th African Games 2023 (W) - Accra , Ghana", "Trial")] == ["men", "women", "men", "women", ""])
real = {"Pool A": "Pool A", "A": "Pool A", "Group B": "Pool B", "RR": "Round robin", "One Pool": "Round robin", "1": "Round robin", "": "Round robin", "QF1": "Quarter-final", "Quarter Final": "Quarter-final",
        "SF2": "Semi-final", "Semi-final": "Semi-final", "Final": "Final", "Gold Medal": "Final", "1st/2nd Place": "Final", "Bronze Medal": "3/4", "3rd - 4th place": "3/4", "3/4": "3/4", "5//8": "5/8", "9th - 10th place": "9/10"}
check("every way FIH has written a round", {k: tp.stage(k) for k in real} == real)
g = tp.games(soup(matches(M, DAYS, [
    row(1, 101, "22 Jan 2027 10:00", "KEN v UGA (Pool A)", "-", "Upcoming"), row(2, 102, "22 Jan 2027 12:00", "RSA v EGY (Pool B)", "3 - 1", "Official", "Dashmesh Stadium"),
    row(3, 103, "23 Jan 2027 14:00", "KEN v GHA (Pool A)", "1 - 1", "3rd Quarter"), row(4, 104, "24 Jan 2027 00:00", "NAM v ZIM (Pool B)", "-", "Upcoming", ""),
    row(5, 105, "29 Jan 2027 16:00", "KEN v RSA (SF1)", "2 - 2 (4 - 3 SO)", "Official"), row(6, 106, "30 Jan 2027 15:00", "Winner SF1 v Winner SF2 (Final)", "-", "Upcoming"),
    row(7, 107, "23 Jan 2027 09:00", "TOG v KEN (Pool A)", "0 - 5", "Official Forfeit"), row(8, 108, "23 Jan 2027 09:00", "ZAM v XYZ (Pool B)", "-", "Cancelled"),
    "<tr><td>9</td><td>later</td><td>no link</td><td></td><td></td></tr>", row(10, 110, "24 Jan 2027 10:00", "KEN v &lt;script&gt; (Pool A)", "100 - 0", "Official")])))
by = {x["id"]: x for x in g}
check("ten rows, the one without a link or date skipped", len(g) == 9)
check("teams by name, day and time", (by["101"]["home"], by["101"]["away"], by["101"]["date"], by["101"]["state"]) == ("Kenya", "Uganda", "2027-01-22 10:00", "upcoming"))
check("final, live, called off", [by[i]["state"] for i in ("102", "103", "105", "107", "108")] == ["final", "live", "final", "final", "off"])
check("a shoot-out is read, a level score kept", (by["105"]["hs"], by["105"]["as_"], by["105"]["so"]) == (2, 2, (4, 3)))
check("midnight means the time is not known", by["104"]["date"] == "2027-01-24")
check("a pitch number is no venue, a ground is", (by["101"]["venue"], by["102"]["venue"]) == ("", "Dashmesh Stadium"))
check("an unknown team keeps FIH's letters", by["108"]["away"] == "XYZ")
check("markup is taken out and an impossible score is no score", "<" not in by["110"]["away"] and by["110"]["hs"] is None and by["110"]["state"] == "upcoming")
ev = tp.events(soup(goals_page([("Uganda", 40, 5, "OKELLO James", "Penalty Corner", "1 - 1"), ("Kenya", 3, 7, "WESONGA Vincent (C)", "Field Goal", "1 - 0"), ("Kenya", 55, 9, "OMWAKA Mathias", "Penalty Stroke", "2 - 1"), ("Ghana", 1, 1, "X Y", "Field Goal", "")],
                               [("Kenya", 20, 9, "OMWAKA Mathias", " G "), ("Uganda", 33, 0, "COACH Bob", "Y (5')"), ("Kenya", 60, 9, "OMWAKA Mathias", "R")])), "Kenya", "Uganda")
check("goals and cards in order, by team, with how", [(e["kind"], e["team"], e["player"], e["time"], e.get("how", "")) for e in ev] == [
    ("goal", "home", "Vincent Wesonga", "3'", ""), ("green", "home", "Mathias Omwaka", "20'", ""), ("yellow", "away", "Bob Coach", "33'", ""), ("goal", "away", "James Okello", "40'", "penalty corner"), ("goal", "home", "Mathias Omwaka", "55'", "penalty stroke"), ("red", "home", "Mathias Omwaka", "60'", "")])
check("names as FIH writes them", [tp.person(x) for x in ("ONYANGO Kelvine (C)", "OKORE QUINTER (GK)", "PANESAR Manjeet Singh", "OTIENO Natasha (C,GK)", "VAN DER MERWE Jan-Piet", "")] == [
    "Kelvine Onyango", "Quinter Okore", "Manjeet Singh Panesar", "Natasha Otieno", "Jan-Piet Van Der Merwe", ""])
sq = tp.squad(soup(SQUAD))
check("a squad, its captain, keeper and coach; the line of totals is no player", len(sq["squad"]) == 3 and sq["squad"][1]["captain"] and sq["squad"][0]["gk"] and sq["coach"] == "Kevin Lugalia")
check("the time at the ground becomes Kenya's", [tf.in_kenya("2027-07-10 14:00", p) for p in ("Nairobi", "Ismailia, Egypt", "Windhoek, Namibia", "Accra", "Muscat, Oman")] == [
    "2027-07-10 14:00", "2027-07-10 14:00", "2027-07-10 15:00", "2027-07-10 17:00", "2027-07-10"] and tf.in_kenya("2027-01-10 14:00", "Cairo") == "2027-01-10 15:00")

print("── finding the competition ──")
now = datetime(2026, 12, 28, 12, 0)
site["/search?q=Junior+Africa+Cup"] = HELP + "".join(f'<a href="/competitions/{i}">{n}</a>' for i, n in ((1772, "Junior Africa Cup [JAC] 2024 (M)"), (1771, "Junior Africa Cup [JAC] 2024 (W)")))
site["/competitions/1772"], site["/competitions/1771"] = head("x", "18 - 25 Apr 2025"), head("x", "18 - 25 Apr 2025")
tf.run_once(db, now=now, get=get)
check("before FIH has it: only an earlier edition, so nothing is linked", tf.STATUS["tournaments"][JAC]["links"] == {} and not tf.STATUS["last_error"] and not db.load_tournament_matches(JAC))
check("tournaments of clubs are never looked for", set(tf.STATUS["tournaments"]) == {JAC})
n = len(asked); tf.run_once(db, now=now, get=get)
check("not asked again a minute later", len(asked) == n)
tf.run_once(db, force=True, now=now, get=get)
check("an earlier edition is opened once only", asked[n:] == ["/search?q=Junior+Africa+Cup"])
site["/search?q=Junior+Africa+Cup"] = SEARCH
site["/competitions/1962"], site["/competitions/1963"] = head(M, DAYS), head(W, DAYS)
men = [row(1, 101, "22 Jan 2027 10:00", "KEN v UGA (Pool A)", "-", "Upcoming"), row(2, 102, "22 Jan 2027 12:00", "RSA v EGY (Pool B)", "-", "Upcoming"),
       row(3, 103, "24 Jan 2027 14:00", "GHA v KEN (Pool A)", "-", "Upcoming"), row(4, 104, "30 Jan 2027 15:00", "Winner SF1 v Winner SF2 (Final)", "-", "Upcoming"), row(5, 105, "30 Jan 2027 13:00", "TBC v TBC (3/4)", "-", "Upcoming")]
women = [row(1, 201, "22 Jan 2027 08:00", "KEN v ZIM (RR)", "-", "Upcoming")]
def show(): site["/competitions/1962/matches"], site["/competitions/1963/matches"] = matches(M, DAYS, men), matches(W, DAYS, women)
show()
site["/competitions/1962/teams"] = HELP + '<a href="/teams/9001">South Africa</a><a href="/teams/9002">Kenya</a>'
site["/competitions/1963/teams"] = HELP + '<a href="/teams/9003">Kenya</a>'
site["/teams/9002"], site["/teams/9003"] = SQUAD, HELP
tf.run_once(db, force=True, now=now, get=get)
G = lambda: {m["match_id"]: m for m in db.load_tournament_matches(JAC)}
check("both competitions found by name and dates", tf.STATUS["tournaments"][JAC]["links"] == {"men": 1962, "women": 1963})
a = G()
check("games added, the final too, but not 'TBC v TBC'", sorted(a) == ["tms-101", "tms-102", "tms-103", "tms-104", "tms-201"])
check("stage, pool and time as the app has them", (a["tms-101"]["stage"], a["tms-101"]["group_name"], a["tms-101"]["date"], a["tms-201"]["group_name"], a["tms-104"]["group_name"]) == (
    "Men – Pool A", "Men Pool A", "2027-01-22 10:00", "Women Round robin", ""))
writes = []
keep = db.save_tournament_match
db.save_tournament_match = lambda m: (writes.append(m["match_id"]), keep(m))
tf.run_once(db, force=True, now=now, get=get)
check("nothing new, nothing written", writes == [])
men[0] = row(1, 101, "22 Jan 2027 16:30", "KEN v UGA (Pool A)", "-", "Upcoming"); show()
tf.run_once(db, force=True, now=now, get=get)
check("a moved game moves here", writes == ["tms-101"] and G()["tms-101"]["date"] == "2027-01-22 16:30")

print("── how often ──")
t, mine = db.get_tournament(JAC), db.load_tournament_matches(JAC)
P = lambda *d: tf.pace(t, mine, datetime(2027, 1, *d) if len(d) < 4 else datetime(*d))
check("every minute around a game, five on a match day, three hours otherwise, never long before or after",
      [P(22, 16, 15), P(22, 19, 0), P(22, 13, 0), P(22, 21, 0), P(23, 2, 0), P(10, 12, 0), P(2, 1, 12), P(4, 1, 12), tf.pace(t, mine, datetime(2026, 11, 1)), tf.pace(t, mine, datetime(2027, 2, 2, 12)), tf.pace(t, mine, datetime(2027, 2, 4, 12))]
      == [60, 60, 60, 300, 10800, 10800, 10800, 10800, 0, 10800, 0])

print("── a match day, and the alerts ──")
sent = []
push.send_notification_to_favoriters = lambda **k: sent.append((k["title"], k["body"], k["url"], k["team_urls"], k["include_unscoped"]))
day = datetime(2027, 1, 22, 16, 10)
real_now = matchday_push.kenya_now
tms_games.fill = lambda *a, **k: 0  # the past is not what this is about, and nothing here may ask the real site
main.tms_new.look = lambda *a, **k: False
main.scheduler.remove_all_jobs()
def minute(when):
    """One run of the job, at a given time."""
    matchday_push.kenya_now = lambda: when
    main._seo_today = lambda: when.date()
    tf._next.clear(); tf._read_at.clear()
    run = tf.run_once
    tf.run_once = lambda d: run(d, now=when, get=get)
    try: main._kenya_job()
    finally: tf.run_once = run
main._kenya_before.clear()
minute(day)
def full(html, score, status, start=("WESONGA Vincent (C)",)):
    """The same page with its heading, line-ups and umpires, as a game's page has them."""
    side = lambda team, names: f"<div class='portlet'><div class='caption'>{team}</div><table><tr><th>#</th><th>Name</th><th>Min</th></tr>{''.join(f'<tr><td>{i}</td><td>{n}</td><td>X</td></tr>' for i, n in enumerate(names, 7))}</table></div>"
    return (f"<div class='match_header'><div class='row'><h2>Kenya</h2><h3 class='match_scoreline'>{score}</h3><span class='match_status'>{status}</span><h2>Uganda</h2></div></div><div id='lineups3'>{side('Kenya', start)}{side('Uganda', ['OKELLO James'])}</div>"
            f"<div id='officials'><table><tr><th>Role</th><th>Official</th></tr><tr><td>Umpire</td><td>KABASO Peter (KEN)</td></tr></table></div>" + html)
check("within the hour before Kenya's game its page is read; without line-ups nothing is kept", "/matches/101" in asked and "/matches/102" not in asked and tms_games.load(db, 101) == {})
site["/matches/101"] = full(goals_page([]), "-", "Lineups Pending"); minute(datetime(2027, 1, 22, 16, 25))
check("the line-ups are there before the start", [p["name"] for p in tms_games.load(db, 101)["lineups"]["home"]["players"]] == ["Vincent Wesonga"] and tms_games.load(db, 101)["score"] is None)
del site["/matches/101"]; sent[:] = sent[:1]
check("starting soon", sent == [("Starting soon: Kenya v Uganda", "Junior Africa Cup 2027, U21 men · 16:30 kick-off", f"/#/tournaments/t/{JAC}/men/matches", ["Kenya"], False)])
men[0] = row(1, 101, "22 Jan 2027 16:30", "KEN v UGA (Pool A)", "0 - 0", "1st Quarter"); show(); sent.clear()
minute(datetime(2027, 1, 22, 16, 32))
check("the page of the game is not there yet: that stops nothing else", "404 /matches/101" in tf.STATUS["last_error"])
check("live: a score in memory, nothing saved as a result", fih_feed.live_for("tms-101") == {"home_score": 0, "away_score": 0, "status": "1st Quarter"} and G()["tms-101"]["home_score"] is None)
check("one alert that it started, also for those who follow nothing", [s[0] for s in sent] == ["Live now: Kenya v Uganda"] and sent[0][4] is True)
men[0] = row(1, 101, "22 Jan 2027 16:30", "KEN v UGA (Pool A)", "1 - 0", "1st Quarter"); show(); sent.clear()
site["/matches/101"] = goals_page([("Kenya", 3, 7, "WESONGA Vincent (C)", "Field Goal", "1 - 0")])
minute(datetime(2027, 1, 22, 16, 36))
c = TestClient(main.app)
check("goal", [s[0] for s in sent] == ["Goal: Kenya 1–0 Uganda"])
check("a page without line-ups leaves those that are known", tms_games.load(db, 101)["lineups"] != {})
check("its scorer shows while the game is on", [e["player"] for e in db.load_match_detail("tms-101")["events"]] == ["Vincent Wesonga"])
page = c.get("/api/kenya/men-u21").json()
check("Kenya's page: the live game", page["next"]["game"]["live"] == {"for": 1, "against": 0, "status": "1st Quarter"} and page["next"]["name"] == "Junior Africa Cup 2027")
site["/matches/101"] = full(goals_page([("Kenya", 3, 7, "WESONGA Vincent (C)", "Field Goal", "1 - 0"), ("Uganda", 40, 5, "OKELLO James", "Penalty Corner", "1 - 1"), ("Kenya", 55, 9, "OMWAKA Mathias", "Penalty Stroke", "2 - 1")],
                                 [("Uganda", 20, 7, "OKELLO James", "Y (5')")]), "2 - 1", "Official")
men[0] = row(1, 101, "22 Jan 2027 16:30", "KEN v UGA (Pool A)", "2 - 1", "Official"); show(); sent.clear()
minute(datetime(2027, 1, 22, 18, 0))
check("full time saved, no longer live", (G()["tms-101"]["home_score"], G()["tms-101"]["away_score"], G()["tms-101"]["entered_by"]) == (2, 1, "tms-feed") and fih_feed.live_for("tms-101") is None)
check("full time alert, once", [s[0] for s in sent] == ["Full time: Kenya 2–1 Uganda"])
sent.clear(); minute(datetime(2027, 1, 22, 18, 1)); check("not again a minute later", sent == [])
g = c.get("/api/kenya/game/101").json()
check("the game in full: goals, a card, who played, the umpire", (g["score"], len(g["sheet"]["events"]), [e["kind"] for e in db.load_match_detail("tms-101")["events"]], g["sheet"]["officials"][0]["name"]) == ([2, 1], 4, ["goal", "yellow", "goal", "goal"], "Peter Kabaso"), )
d = c.get(f"/api/tournaments/{JAC}").json()
check("the tournament's page counts the scorers, from FIH", [(r["player"], r["team"], r["goals"]) for r in d["top_scorers"]] == [("James Okello", "Uganda", 1), ("Mathias Gularire", "Kenya", 1), ("Vincent Wesonga", "Kenya", 1)] and d["scorers_from"] == "fih")  # FIH has him as Mathias Omwaka
n = len([p for p in asked if p == "/matches/101"]); minute(datetime(2027, 1, 22, 18, 30))
check("a game whose goals are all known is not opened again", len([p for p in asked if p == "/matches/101"]) == n)

print("── the squad, and Kenya's page ──")
page = c.get("/api/kenya/men-u21").json()
e = page["events"][0]
check("squad with the names the players go by at KHU", [(p["no"], p["name"], p["goals"]) for p in e["squad"]] == [(1, "Josephat Otieno", 0), (7, "Vincent Wesonga", 2), (9, "Mathias Gularire", 1)] and e["coach"] == "Kevin Lugalia")
check("the record of the event", (e["played"], e["won"], e["for"], e["against"]) == (1, 1, 2, 1))
check("next is the game against Ghana", (page["next"]["game"]["opp"], page["next"]["game"]["date"], page["next"]["game"]["time"], page["next"]["game"]["away"]) == ("Ghana", "2027-01-24", "14:00", True))
check("the women: no squad yet, no error", "squad" not in c.get("/api/kenya/women-u21").json()["events"][0])

print("── what people typed wins ──")
db.save_tournament_match({**G()["tms-102"], "home_score": 4, "away_score": 1, "entered_by": "Admin"})
men[1] = row(2, 102, "22 Jan 2027 12:30", "RSA v EGY (Pool B)", "3 - 1", "Official"); show()
tf.run_once(db, force=True, now=day, get=get)
check("a score typed by the admin stays, and so does the time", (G()["tms-102"]["home_score"], G()["tms-102"]["date"], G()["tms-102"]["entered_by"]) == (4, "2027-01-22 12:00", "Admin"))
db.save_tournament_match({"match_id": "hand-1", "tournament_id": JAC, "stage": "Men – Pool A", "group_name": "Men Pool A", "home_team": "Tanzania", "away_team": "Kenya", "date": "2027-01-26 11:00", "venue": "City Park", "entered_by": "Admin"})
men.append(row(6, 106, "26 Jan 2027 12:00", "KEN v TAN (Pool A)", "-", "Upcoming")); show()
tf.run_once(db, force=True, now=day, get=get)
check("a game entered by hand is known as the same one: no double", "tms-106" not in G() and G()["hand-1"]["date"] == "2027-01-26 11:00" and tf._load(db, JAC)["games"] == {"106": "hand-1"})
men[-1] = row(6, 106, "26 Jan 2027 12:00", "KEN v TAN (Pool A)", "6 - 0", "Official"); show()
tf.run_once(db, force=True, now=day, get=get)
h = G()["hand-1"]
check("its score is filled in, turned to our order; day and ground stay", (h["home_score"], h["away_score"], h["date"], h["venue"], h["entered_by"]) == (0, 6, "2027-01-26 11:00", "City Park", "tms-feed (score)"))
men[-1] = row(6, 106, "26 Jan 2027 12:00", "KEN v TAN (Pool A)", "7 - 0", "Official"); show()
tf.run_once(db, force=True, now=day, get=get)
check("FIH corrects its own score", (G()["hand-1"]["home_score"], G()["hand-1"]["away_score"]) == (0, 7))
db.save_tournament_match({"match_id": "poster-1", "tournament_id": JAC, "stage": "Women – Pool A", "group_name": "Women Pool A", "home_team": "Kenya", "away_team": "Namibia", "date": "2027-01-25 09:00", "entered_by": "poster"})
women.append(row(2, 202, "25 Jan 2027 15:00", "NAM v KEN (Pool A)", "-", "Upcoming")); show()
tf.run_once(db, force=True, now=day, get=get)
check("one from a poster follows FIH's day and time", G()["poster-1"]["date"] == "2027-01-25 15:00" and "tms-202" not in G())

print("── knock-outs, a shoot-out, and the final place ──")
men[3] = row(4, 104, "30 Jan 2027 15:00", "RSA v KEN (Final)", "1 - 1 (3 - 4 SO)", "Official")
men[2] = row(3, 103, "24 Jan 2027 14:00", "GHA v KEN (Pool A)", "0 - 2", "Official")
men[4] = row(5, 105, "30 Jan 2027 13:00", "GHA v EGY (3/4)", "2 - 0", "Official"); show()
site["/competitions/1962"] = head(M, DAYS) + "<div id='competitions_standings'><table><tr><th>Team</th><th>Standing</th></tr><tr><td>Kenya</td><td>1</td></tr><tr><td>South Africa</td><td>2</td></tr><tr><td>Ghana</td><td>3</td></tr></table></div>"
tf._read_at.clear()
tf.run_once(db, force=True, now=datetime(2027, 1, 30, 18, 0), get=get)
f = G()["tms-104"]
check("the final has its teams, score and shoot-out", (f["home_team"], f["away_team"], f["home_score"], f["away_score"], f["home_so"], f["away_so"], f["stage"]) == ("South Africa", "Kenya", 1, 1, 3, 4, "Men – Final"))
main._seo_today = lambda: datetime(2027, 1, 31).date()
page = c.get("/api/kenya/men-u21").json()
check("champions: the place is on Kenya's page", (page["events"][0]["pos"], page["events"][0]["of"], page["events"][0]["games"][-1]["so"]) == (1, 3, [4, 3]) and page["finishes"][1]["name"] == "Junior Africa Cup" and page["finishes"][1]["years"] == [1982, 2027])
check("nothing planned any more", page["next"] is None)

print("── when something is wrong ──")
before = G()
for name, html in (("an empty page", ""), ("a page without the table", HELP + "<h1>Maintenance</h1>"), ("another table", "<table><tr><th>Date/Time</th></tr><tr><td>x</td></tr></table>")):
    site["/competitions/1962/matches"] = html
    tf.run_once(db, force=True, now=day, get=get)
    check(f"{name} changes nothing", G() == before and not tf.STATUS["last_error"])
def down(path): raise TimeoutError("no answer")
tf.run_once(db, force=True, now=day, get=down)
check("FIH down: nothing changes, the reason is kept for the admin", G() == before and "TimeoutError" in tf.STATUS["last_error"])
check("and it is tried again in a few minutes, not every second", tf._next[JAC] - time.time() > 200)
tf._state.clear()
check("what was found survives a restart", tf._load(db, JAC)["links"] == {"men": 1962, "women": 1963} and tf._load(db, JAC)["teams"]["men"]["pos"] == 1)

print("── the admin's buttons ──")
H = {"x-admin-token": "tok-123"}
check("status, run and link are for the admin only", [c.get("/api/admin/tms-feed/status").status_code, c.post("/api/admin/tms-feed/run").status_code, c.post("/api/admin/tms-feed/link", json={"tournament_id": JAC}).status_code] == [401, 401, 401])
r = c.post("/api/admin/tms-feed/link", headers=H, json={"tournament_id": JAC, "men": 1970, "women": 0})
check("a competition can be named by hand", r.status_code == 200 and tf._load(db, JAC)["links"] == {"men": 1970})
check("an unknown tournament is refused", c.post("/api/admin/tms-feed/link", headers=H, json={"tournament_id": "x", "men": 1}).status_code == 404)
check("a wrong number is refused", c.post("/api/admin/tms-feed/link", headers=H, json={"tournament_id": JAC, "men": -4}).status_code == 422)
os.environ["TMS_FEED_ENABLED"] = "0"; n = len(asked)
tf.run_once(db, force=True, get=get)
check("it can be switched off", len(asked) == n)
matchday_push.kenya_now = real_now
print("FAILS:", fails); sys.exit(1 if fails else 0)
