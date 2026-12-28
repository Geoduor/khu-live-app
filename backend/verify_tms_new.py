"""tms_new.py: Kenya's new tournaments and test matches from FIH's list of competitions, against a stand-in for its pages; and the prizes at the end."""
import logging, os, sys, tempfile
from datetime import datetime
os.environ["ADMIN_TOKEN"] = "tok-123"
for name in ("apscheduler", "tms_new", "tms_feed", "httpx", "httpx2"): logging.getLogger(name).setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import kenya, main, tms_feed as tf, tms_new as tn, tms_pages as tp
fails = []
def check(label, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{f' ({detail})' if detail and not ok else ''}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()
main.scheduler.remove_all_jobs()
JAC = "junior-africa-cup-2027"
db.save_tournament({"id": JAC, "name": "Junior Africa Cup 2027", "start_date": "2027-01-22", "end_date": "2027-01-30", "venue": "Sikh Union Club, Nairobi", "status": "upcoming"})
db.save_tournament({"id": "gesoko", "name": "Gesoko Memorial Hockey Tournament", "start_date": "2027-08-20", "end_date": "2027-08-22", "venue": "Kisumu"})

# ── a stand-in for FIH's lists, marked up as they are ──
HELP = "<table><tbody><tr><td><i></i><a href='#'>What is a Competition? </a></td></tr></tbody></table>"
def row(n, name, days, place, kind): return f"<tr><td><a href='https://tms.fih.ch/competitions/{n}'>{name}</a></td><td> {days} </td><td>{place}</td><td> {kind} </td><td> 24 </td></tr>"
def listing(*rows): return (HELP + "<div id='admin_list_of_competitions'><ul class='nav nav-pills'><li><a href='https://tms.fih.ch/competitions?view=all'> All </a></li></ul><table><thead class='flip-content'><tr><th>Competition</th><th>Dates</th>"
                            f"<th>Location</th><th>Type</th><th>Matches</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div><ul class='pagination'><li><a href='https://tms.fih.ch/competitions?view=all&page=2'>2</a></li></ul>")
def teams(*names): return HELP + "<table><thead><tr><th> Team </th><th>Code </th><th>Final Standing</th></tr></thead><tbody>" + "".join(f"<tr><td><a href='https://tms.fih.ch/teams/{i}'> {n}</a></td><td>X</td><td></td></tr>" for i, n in enumerate(names, 9000)) + "</tbody></table>"
SENIOR, U21 = "Senior {} Outdoor", "Under 21 {} Outdoor"
ALL = [row(1970, "African Games 2027 (M)", "22 Aug - 3 Sep 2027", "Cairo", SENIOR.format("Mens")), row(1971, "African Games 2027 (W)", "22 Aug - 3 Sep 2027", "Cairo", SENIOR.format("Womens")),
       row(1972, "2027 Test matches KEN v UGA (M)", "3 - 5 Apr 2027", "Nairobi (KEN)", SENIOR.format("Mens")), row(1973, "Africa Cup for Club Champions 2027 (M)", "24 - 31 Jan 2027", "Harare", SENIOR.format("Mens")),
       row(1974, "Indoor Africa Cup 2027 (M)", "1 - 4 May 2027", "Swakopmund", "Senior Mens Indoor"), row(1962, "Junior Africa Cup [JAC] 2026 (M)", "22 - 30 Jan 2027", "Nairobi", U21.format("Mens")),
       row(1953, "2026-27 FIH Hockey Pro League (M)", "<b>8 Dec - 27 Jun 2027</b>", "Various", SENIOR.format("Mens")), row(1942, "Hero Asian Champions Trophy Punjab 2026", "27 Oct - 5 Nov 2026", "Jalandhar", SENIOR.format("Mens")),
       "<tr><td>no link</td><td></td><td></td><td></td><td></td></tr>"]
site = {"/competitions?view=upcoming": HELP, "/competitions": listing(ALL[6]), "/competitions?view=all": listing(*ALL),
        "/competitions/1970/teams": teams("Egypt", "Kenya", "Ghana"), "/competitions/1971/teams": teams("South Africa", "Kenya"), "/competitions/1972/teams": teams("Kenya", "Uganda"), "/competitions/1962/teams": teams("Kenya", "Namibia"),
        "/competitions/1953/teams": teams("Netherlands", "Kenya B")}
asked, now = [], [5000.0]
def get(path):
    asked.append(path)
    if path not in site: raise ConnectionError("no answer")
    return BeautifulSoup(site[path], "html.parser")
def one_look(today="2026-12-28"):
    asked.clear(); tn.look_now()
    while tn.look(db, get, lambda: now[0], today) and tn._queue is not None: pass
    return list(asked)

print("── the list ──")
L = tp.listed(BeautifulSoup(listing(*ALL), "html.parser"))
check("number, name, days, place and kind of every row with a link", len(L) == 8 and L[2] == {"number": 1972, "name": "2027 Test matches KEN v UGA (M)", "start": "2027-04-03", "end": "2027-04-05", "place": "Nairobi (KEN)", "type": "Senior Mens Outdoor"}, L[2])
check("a competition that goes over New Year", (L[6]["start"], L[6]["end"]) == ("2026-12-08", "2027-06-27"))
check("the teams, not the help", tp.teams(BeautifulSoup(site["/competitions/1970/teams"], "html.parser")) == ["Egypt", "Kenya", "Ghana"] and tp.teams(BeautifulSoup(HELP, "html.parser")) == [])
k = lambda a="", f=False: {"side": "men", "age": a, "five": f}
names = {("Africa Cup of Nations (M) - 2027", ""): "Africa Cup of Nations 2027", ("2028 Africa Cup of Nations (W)", ""): "Africa Cup of Nations 2028", ("14th African Games 2027 (W) - Cairo , Egypt", ""): "African Games 2027", ("4th Youth Olympic Games (M)", "-u18"): "Youth Olympic Games 2027",
         ("FIH Hockey Men's Nations Cup 2 Oman 2027-28", ""): "FIH Hockey Nations Cup 2 Oman 2027-28", ("FIH Odisha Hockey Men's Junior World Cup Bhubaneswar 2027", "-u21"): "Junior World Cup 2027", ("Africa World Cup Qualifier 2027 Men", ""): "Africa World Cup Qualifier 2027",
         ("Sultan Of Johor Cup 2027", "-u21"): "Sultan Of Johor Cup U21 2027", ("Test Match KEN v ZIM", ""): "Kenya v Zimbabwe Test Matches 2027"}
check("plain names, the same for men and women", {q: tn.title(q[0], "2027-03-01", k(q[1])) for q in names} == names, {q: tn.title(q[0], "2027-03-01", k(q[1])) for q in names})
check("Hockey5s is in the name when it is Hockey5s", tn.title("East Africa Cup 2027 (M)", "2027-02-02", k("-u18", True)) == "East Africa Cup U18 Hockey5s 2027" and kenya.is_five("East Africa Cup U18 Hockey5s 2027") and kenya.age("East Africa Cup U18 Hockey5s 2027") == "-u18")
check("what the app has no place for", [tn.kind(x) for x in ("Senior Mens Indoor", "Masters O40 Mens Outdoor", "Under 25 Mens Outdoor", "")] == [{}] * 4 and tn.kind("Under 22 Womens Outdoor") == {"side": "women", "age": "-u21", "five": False})

print("── one look ──")
tn._next = now[0] + 100
check("not before its time", not tn.look(db, get, lambda: now[0], "2026-12-28") and asked == [])
seen = one_look()
check("the lists, then the teams of what could be Kenya's: no clubs, no indoor, nothing that is over, and each once", seen == ["/competitions?view=upcoming", "/competitions", "/competitions?view=all", *[f"/competitions/{n}/teams" for n in (1953, 1970, 1971, 1972, 1962)]], seen)
T = {t["id"]: t for t in db.load_tournaments()}
check("two new tournaments, and no second Junior Africa Cup", sorted(T) == ["african-games-2027", "gesoko", JAC, "kenya-v-uganda-test-matches-2027"], sorted(T))
g = T["african-games-2027"]
check("the days, the place, the teams of both", (g["name"], g["start_date"], g["end_date"], g["venue"]) == ("African Games 2027", "2027-08-22", "2027-09-03", "Cairo") and "Teams — Men: Egypt, Ghana, Kenya\nTeams — Women: Kenya, South Africa" in g["description"], g)
check("each knows its competitions at FIH, the one that was here too", (tf.links(db, "african-games-2027"), tf.links(db, "kenya-v-uganda-test-matches-2027"), tf.links(db, JAC)) == ({"men": 1970, "women": 1971}, {"men": 1972}, {"men": 1962}))
check("the test match is in Nairobi, Kenya", T["kenya-v-uganda-test-matches-2027"]["venue"] == "Nairobi, Kenya")
check("Kenya B is not Kenya, and it may still join: looked at again tomorrow", 1953 not in tn.decided(db))
check("the admin can see it", [x["name"] for x in tn.STATUS["added"]] == ["African Games 2027", "Kenya v Uganda Test Matches 2027"] and tn.STATUS["last_look"] and tn.STATUS["looked_at"] == 5)
check("once a day", not tn.look(db, get, lambda: now[0] + 3600, "2026-12-28") and tn._next == now[0] + tn.DAY)

print("── afterwards ──")
check("what is known is not opened again", one_look()[3:] == ["/competitions/1953/teams"])
db.delete_tournament("african-games-2027"); one_look(); tn._decided = None; one_look()
check("a tournament an admin deleted does not come back, not after a restart either", db.get_tournament("african-games-2027") is None)
site["/competitions?view=all"] = listing(row(1980, "African Games 2027 (M)", "1 - 9 Jun 2027", "Accra", SENIOR.format("Mens")), row(1981, "Kenya v Uganda Test matches 2027 (M)", "4 - 6 Apr 2027", "Kampala", SENIOR.format("Mens")))
site["/competitions/1980/teams"], site["/competitions/1981/teams"] = teams("Kenya"), teams("Kenya", "Uganda")
one_look()
check("another competition close by gets a page of its own", db.get_tournament("kenya-v-uganda-test-matches-2027-1981") and tf.links(db, "kenya-v-uganda-test-matches-2027") == {"men": 1972})
check("one with the name of a deleted tournament starts afresh", tf.links(db, "african-games-2027") == {"men": 1980} and db.get_tournament("african-games-2027")["venue"] == "Accra")
del site["/competitions?view=all"]
check("a page that does not load: the rest goes on, and the reason is kept", len(one_look()) == 4 and "no answer" in tn.STATUS["last_error"])
os.environ["TMS_FEED_ENABLED"] = "0"
check("it can be switched off", one_look() == []); del os.environ["TMS_FEED_ENABLED"]

print("── from then on ──")
def match(n, when, who, score, status): return f"<tr><td>1</td><td><span>{when}</span></td><td><a href='https://tms.fih.ch/matches/{n}'>{who}</a></td><td>{score}</td><td><b>{status}</b></td><td>Pitch 1</td></tr>"
def games(*rows): return HELP + "<table><thead><tr><th>Match #</th><th>Date/Time</th><th>Details</th><th>Scoreline</th><th>Status</th><th>Venue</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
site.update({"/competitions/1972/matches": games(match(501, "3 Apr 2027 16:00", "KEN v UGA", "-", "Upcoming")), "/search?q=Kenya+v+Uganda+Test+Matches": HELP})
TEST = "kenya-v-uganda-test-matches-2027"
tf.run_once(db, now=datetime(2027, 3, 20, 12, 0), get=get)
m = db.load_tournament_matches(TEST)
check("the feed follows it, whatever its name, and brings the games", [(x["home_team"], x["away_team"], x["date"], x["stage"]) for x in m] == [("Kenya", "Uganda", "2027-04-03 16:00", "Men – Round robin")], m)
n = asked.count("/search?q=Kenya+v+Uganda+Test+Matches"); tf._next.clear(); tf.run_once(db, now=datetime(2027, 3, 20, 12, 1), get=get)
check("the women's half is not looked for every minute", asked.count("/search?q=Kenya+v+Uganda+Test+Matches") == n)
main._seo_today = lambda: datetime(2027, 3, 20).date()
c = TestClient(main.app)
e = c.get("/api/kenya/men").json()["next"]
check("it is on Kenya's page", (e["name"], e["game"]["opp"], e["game"]["fih"]) == ("Kenya v Uganda Test Matches 2027", "Uganda", 501))
site["/competitions/1972/matches"] = games(match(501, "3 Apr 2027 16:00", "KEN v UGA", "2 - 0", "Official"))
site["/competitions/1972"] = ("<h1>x</h1><div id='competitions_standings'><table><tr><th>Team</th><th>Standing</th></tr><tr><td>Kenya</td><td>1</td></tr><tr><td>Uganda</td><td>2</td></tr></table></div><table><thead><tr><th> Award </th><th>Player </th><th>Team </th></tr></thead><tbody>"
    + "".join(f"<tr><td>{a}</td><td><a href='#'>{p}</a></td><td><a href='#'> {t}</a></td></tr>" for a, p, t in [("Player of the Tournament", "INDIMULI Brian (C)", "Kenya"), ("Leading Goalscorer", "OKELLO James", "Uganda"), *[("Fair Play", f"MAN{i} A", "Kenya") for i in "ABCD"]]) + "</tbody></table>")
tf._next.clear(); tf._read_at.clear(); tf.run_once(db, now=datetime(2027, 4, 4, 12, 0), get=get)
check("at the end: the place and the prizes, one shared by many left out", (tf.extra(db, TEST)["men"]["pos"], tf.extra(db, TEST)["men"]["prizes"]) == (1, [{"what": "Player of the tournament", "name": "Brian Indimuli"}]), tf.extra(db, TEST))
p = c.get("/api/kenya/men").json()["prizes"][0]
check("the prize is on Kenya's page, under the name he goes by at KHU", (p["name"], p["what"], p["event"]["name"]) == ("Brian Azeze", ["Player of the tournament"], "Kenya v Uganda Test Matches 2027"))
H = {"x-admin-token": "tok-123"}
check("the admin's page has it all", set(c.get("/api/admin/tms-feed/status", headers=H).json()) >= {"tournaments", "past_games", "new"})
print("FAILS:", fails); sys.exit(1 if fails else 0)
