"""Kenya's umpires and officials (officials.py) and Kenyan clubs in Africa (africa_clubs.py): the files add up, a person's page at FIH is read right
and kept up to date, and what the app and the search engines get."""
import json, logging, os, re, sys, tempfile
os.environ["ADMIN_TOKEN"] = "tok-123"
for name in ("apscheduler", "officials", "httpx", "httpx2"): logging.getLogger(name).setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
from bs4 import BeautifulSoup
from datetime import date
from fastapi.testclient import TestClient
import africa_clubs as ac, kenya, main, officials as of, past_data as pd, tms_games, tms_pages as tp
fails = []
def check(label, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{f' ({detail})' if detail and not ok else ''}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()
main.scheduler.remove_all_jobs()
main._seo_today = lambda: date(2026, 12, 28)

print("── umpires: the file ──")
F = json.load(open(of.FILE, encoding="utf-8"))
check("31 people, each with a number, a name and a job at a tournament that is described", len(F["people"]) == 31 == len({p["id"] for p in F["people"]}) and all(p["jobs"] and all(str(j[0]) in F["competitions"] for j in p["jobs"]) for p in F["people"]))
check("no tournament that nobody worked at, and every one with its days and place", {str(j[0]) for p in F["people"] for j in p["jobs"]} == set(F["competitions"]) and all(c["name"] and c["place"] and c["start"] <= c["end"] for c in F["competitions"].values()))
ours = {str(e["id"]): e for e in kenya._past()["events"]}
check("tournaments Kenya played at have the same name and place as on Kenya's pages", all((c["name"], c["place"]) == (ours[n]["name"], ours[n]["place"]) for n, c in F["competitions"].items() if n in ours))
def totals(p): return sum(t[4] for t in p["totals"] if t[3] == "Umpire")
check("games by tournament never add up to more than FIH's total", all(sum(j[2] for j in p["jobs"]) <= totals(p) for p in F["people"] if totals(p)), [p["name"] for p in F["people"] if totals(p) and sum(j[2] for j in p["jobs"]) > totals(p)])
P = of.page(db); by = {p["name"]: p for p in P["people"]}
check("FIH's list first, by internationals", [(p["name"], p["caps"]) for p in P["people"][:5]] == [("Peter Kabaso", 40), ("Titus Mulwa", 15), ("Charity Majimbo", 10), ("Linah Barasa", 3), ("Evason Liyayi", 0)] and P["panel"] == "2026-12-24")
K = by["Peter Kabaso"]
check("men's and women's of one tournament are one line, newest first", len(K["events"]) == 15 and [e["did"] for e in K["events"] if e["name"] in ("Asian Champions Trophy 2026", "AfHF President's Cup 2017")] == ["Umpire of 5 games and video umpire of 3", "Umpire of 4 games"] and [e["start"] for e in K["events"]] == sorted((e["start"] for e in K["events"]), reverse=True))
check("then the other umpires, then the officials", [p["name"] for p in P["people"][5:8]] == ["Caren Ouma", "Tony Fernandes", "Deborah Agunda"] and not any(p["umpire"] for p in P["people"][15:]) and P["people"][15]["name"] == "Ester Adolwa")
check("what an official did, in words", [e["did"] for e in by["Ester Adolwa"]["events"][:6]] == ["Judge at 8 games and technical officer at 5", "Judge at 9 games and technical officer at 4", "Judge at 25 games and technical officer at 12", "Judge at 11 games and technical officer at 4", "Judge at 18 games and technical officer at 8", "Tournament director"] and by["Shiraz Yakub"]["events"][0]["did"] == "Umpires manager")
check("players who umpired a test match count the games, not as internationals", (by["Rhoda Kuira"]["caps"], by["Rhoda Kuira"]["umpired"], by["Constant Wakhura"]["umpired"]) == (0, 1, 2))
check("every number of games reads well", not [e["did"] for p in P["people"] for e in p["events"] if re.search(r"\b1 games|\b0 |  |and$|^and", e["did"])])

print("── a person's page at FIH ──")
def job(n, name, days, place, kind, role, *games): return f"<tr><td><a href='https://tms.fih.ch/competitions/{n}'>{name}</a><br></td><td> {days} </td><td>{place}</td><td> {kind} </td><td><a href='https://tms.fih.ch/officials/{n}9'>{role}</a><br></td>" + "".join(f"<td class='text-center'> {g} </td>" for g in games) + "<td class='text-center'> 23 </td></tr>"
def person(name, jobs, totals): return (f"<ul class='breadcrumb'><li><a href='/'>Home</a></li></ul><h1>{name}</h1><table><thead><tr><th>Competition</th><th>Dates</th><th>Location</th><th>Type</th><th>Role</th><th>UMP</th><th>VU</th><th>JU</th><th>TO</th><th>Matches</th></tr></thead><tbody>{''.join(jobs)}</tbody></table>"
    "<table><tr><th>Age</th><th>Discipline</th><th>Gender</th><th>Role</th><th>Competitions</th><th>Matches</th><th>First Match</th><th>Last Match</th></tr>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in t) + "</tr>" for t in totals) + "</table>")
soup = lambda h: BeautifulSoup(h, "html.parser")
M = "Senior Mens Outdoor"
LIY = [job(1771, "Junior Africa Cup [JAC] 2024 (W)", "18 - 25 Apr 2025", "Windhoek", "Under 22 Womens Outdoor", "National Umpire", 0, 0, 0, 0), job(1772, "Junior Africa Cup [JAC] 2024 (M)", "18 - 25 Apr 2025", "Windhoek", "Under 22 Mens Outdoor", "National Umpire", 4, 0, 0, 0)]
page = person("LIYAYI Evason", [*LIY, *LIY, job(1990, "FIH Hockey Men's Nations Cup 3 Lagos 2027", "4 - 9 May 2027", "Lagos (NGR)", M, "Neutral Umpire", 5, 1, 0, 0)], [("Under 22", "Outdoor", "Men's", "Umpire", 1, 4, "2025-04-19", "2025-04-24"), ("Senior", "Outdoor", "Men's", "Umpire", 1, 5, "2027-05-04", "2027-05-09"), ("Senior", "Outdoor", "Men's", "Video Umpire", 1, 1, "2027-05-05", "2027-05-05")])
o = tp.official(soup(page))
check("the name, each job once, the totals", (o["name"], [(j["number"], j["role"], j["games"]) for j in o["jobs"]], o["totals"][1]) == ("Evason Liyayi", [(1771, "National Umpire", [0, 0, 0, 0]), (1772, "National Umpire", [4, 0, 0, 0]), (1990, "Neutral Umpire", [5, 1, 0, 0])], ["Senior", "Outdoor", "men", "Umpire", 5, "2027-05-04", "2027-05-09"]), o)
check("another page gives nothing", tp.official(soup("<h1>Not Found</h1>")) == {} and tp.official(soup(person("", LIY, []))) == {})
site, asked, now = {"/people/31977": page}, [], [10_000.0]
def get(path):
    asked.append(path)
    if path not in site: raise ConnectionError("no answer")
    return soup(site[path])
def look(new=()):
    now[0] += of.EVERY + 1
    return of.look(db, new, get, lambda: now[0])
of._next = 0
of._read_at.update({n: "2026-12-28" for n in of._now}); of._read_at[31977] = "2026-12-01"
check("the page that was read longest ago is read", look() and asked == ["/people/31977"])
L = next(p for p in of.page(db)["people"] if p["name"] == "Evason Liyayi")
check("a new tournament shows, under a plain name and with its country", (L["caps"], L["video"], [(e["name"], e["place"], e["did"]) for e in L["events"]]) == (5, 1, [("FIH Hockey Nations Cup 3 Lagos 2027", "Lagos, Nigeria", "Umpire of 5 games and video umpire of 1"), ("Junior Africa Cup 2024", "Windhoek, Namibia", "Umpire of 4 games")]), L)
check("every three hours, not before", not of.look(db, (), get, lambda: now[0] + 60) and len(asked) == 1)
of._read_at[31977] = "2026-12-01"; site["/people/31977"] = person("LIYAYI Evason", LIY[:1], [])
look(); check("a page that came with less than we know changes nothing", len(next(p for p in of.page(db)["people"] if p["name"] == "Evason Liyayi")["events"]) == 2 and "not what it was" in of.STATUS["last_error"])
n = len(asked); look(); check("a page that does not load: the next one is another person's", asked[-1] != "/people/31977" and "no answer" in of.STATUS["last_error"] and len(asked) == n + 1)
site["/people/50001"] = person("WANJIRU Amina", [job(1995, "Junior Africa Cup [JAC] 2026 (W)", "22 - 30 Jan 2027", "Nairobi", "Under 21 Womens Outdoor", "National Umpire", 2, 0, 0, 0)], [])
tms_games.keep(db, 9_000_001, {"home": "Kenya", "away": "Ghana", "score": [1, 0], "so": None, "events": [], "kicks": [], "lineups": {"home": {}}, "officials": [{"role": "Umpire", "name": "Amina Wanjiru", "country": "Kenya", "id": 50001}, {"role": "Umpire", "name": "X Y", "country": "Ghana", "id": 6}]})
check("a new Kenyan among the officials of a game is read next", tms_games.KENYANS == {50001} and look({*tms_games.KENYANS, *F["not_kenyan"]}) and asked[-1] == "/people/50001" and any(p["name"] == "Amina Wanjiru" and p["umpired"] == 2 for p in of.page(db)["people"]))
of._now.clear(); of._read_at.clear()
check("all of it is there after a restart", len(of.page(db)["people"]) == 32 and next(p for p in of.page(db)["people"] if p["name"] == "Evason Liyayi")["caps"] == 5)
os.environ["TMS_FEED_ENABLED"] = "0"; n = len(asked); look(); del os.environ["TMS_FEED_ENABLED"]
check("it can be switched off", len(asked) == n)

print("── clubs in Africa ──")
A = json.load(open(ac.FILE, encoding="utf-8"))
T = {s: {c["club"]: c for c in ac.table(s)} for s in ac.SIDES}
check("ten titles for Telkom, now Blazers, and one each for Sliders, Lakers and the Armed Forces", [(c, x["gold"]) for s in ac.SIDES for c, x in T[s].items() if x["gold"]] == [("Blazers Hockey Club", 10), ("Lakers Hockey Club", 1), ("Sliders Hockey Club", 1), ("Kenya Armed Forces", 1)] or [(c, x["gold"]) for s in ac.SIDES for c, x in T[s].items() if x["gold"]] == [("Blazers Hockey Club", 10), ("Sliders Hockey Club", 1), ("Lakers Hockey Club", 1), ("Kenya Armed Forces", 1)])
check("one club at one place in one edition, one gold in each", all(len({(r["when"], r["place"], r["pos"]) for r in A[s]}) == len(A[s]) for s in ac.SIDES))
order = lambda w: (int(w[-4:]), ["", *"January February March April May June July August September October November December".split()].index(w[:-5]) if len(w) > 4 else 0)
check("newest first", all([order(r["when"])[0] for r in A[s]] == sorted((order(r["when"])[0] for r in A[s]), reverse=True) for s in ac.SIDES))
check("every club but two of long ago has a page here", {r["club"] for s in ac.SIDES for r in A[s] if not pd.page(r["club"])} == {"Kenya Armed Forces", "Simba Union Club"})
check("a source for it all", len(A["sources"]) >= 8 and all(u.startswith("http") for _, u in A["sources"]))
c = TestClient(main.app)
r = c.get("/api/kenya/clubs").json()
top = r["sides"]["women"]["medals"][0]
check("the page: medals, a link to the club, the next one", (top["club"], top["gold"], top["silver"], top["bronze"], top["before"], top["league"], top["url"].endswith("/blazers-hockey-club/")) == ("Blazers Hockey Club", 10, 4, 1, ["Telkom", "Post & Telecomm"], "PLW", True) and "January 2027" in r["next"] and ac.page("2027-02-01")["next"] == "")
check("an edition with two Kenyan clubs is one", [x["club"] for x in next(e for e in r["sides"]["women"]["editions"] if e["when"] == "December 2009")["clubs"]] == ["Blazers Hockey Club", "Sliders Hockey Club"])
H = lambda name, lg: c.get("/api/teams/history", params={"name": name, "league": lg}).json()["africa"]
b = H("Blazers Hockey Club", "PLW")
check("on the club's own page", (len(b["titles"]), b["titles"][0], b["as"], b["second"], b["third"]) == (10, "December 2018", ["Telkom", "Post & Telecomm"], ["November 2023", "January 2018", "2008", "2007"], ["1997"]))
check("the men of a club are not its women, and a club without a medal has nothing", H("Strathmore University", "PLM") == {} and H("Strathmore University Ladies", "PLW")["second"] == ["January 2014"] and H("Greensharks", "PLM") == {} and H("Butali Warriors", "PLM")["third"] == ["February 2023", "January 2017", "December 2009"])
u = c.get("/api/kenya/umpires").json()
check("the umpires, for the app", len(u["people"]) == 32 and u["people"][0]["panel"] == "Centre Panel" and c.get("/api/kenya/men").json()["team"] == "men")

print("── for search engines ──")
for path, words in (("umpires", ("Peter Kabaso", "40 internationals", "Commonwealth Games 2022", "Who are Kenya&#x27;s international hockey umpires?")), ("clubs", ("Lakers Hockey Club", "ten times", "Telkom", "Africa Cup for Club Champions", "Kenya Armed Forces"))):
    x = c.get(f"/api/seo/kenya/{path}")
    check(f"/kenya/{path}", x.status_code == 200 and all(w in x.text for w in words) and f'<link rel="canonical" href="https://khulive.co.ke/kenya/{path}"' in x.text, [w for w in words if w not in x.text])
check("both in the sitemap, and linked from Kenya's front page", all(f"/kenya/{p}</loc>" in c.get("/api/seo/sitemap.xml").text and f'href="/kenya/{p}"' in c.get("/api/seo/kenya").text for p in ("umpires", "clubs")))
print("FAILS:", fails); sys.exit(1 if fails else 0)
