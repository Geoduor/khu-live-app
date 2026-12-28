"""Kenya's national teams (kenya.py): the file of past games, what is counted and what not, and the app's own tournaments."""
import json, logging, os, re, sys, tempfile
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
from datetime import date
from fastapi.testclient import TestClient
import kenya as k, main, player_lists
fails = []
def check(label, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{f' ({detail})' if detail and not ok else ''}")
    if not ok: fails.append(label)
db.init_db(); db.init_tournament_tables()

print("── the file ──")
F = json.load(open(k.FILE, encoding="utf-8"))
E = F["events"]
check("53 tournaments and 263 games, each tournament once", (len(E), sum(len(e["games"]) for e in E), len({e["id"] for e in E})) == (53, 263, 53))
check("every team is one of the six", {e["team"] for e in E} == set(k.TEAMS))
check("newest first; every game inside its tournament's days, in order", [e["start"] for e in E] == sorted((e["start"] for e in E), reverse=True)
      and all(e["start"] <= g["date"] <= e["end"] for e in E for g in e["games"]) and all([g["date"] for g in e["games"]] == sorted(g["date"] for g in e["games"]) for e in E))
check("scores are whole numbers; a shoot-out has a winner and a level score", all(0 <= g["for"] <= 30 and 0 <= g["against"] <= 30 for e in E for g in e["games"])
      and all(g["for"] == g["against"] and g["so"][0] != g["so"][1] for e in E for g in e["games"] if g.get("so")))
check("places are within the number of teams", all(1 <= e["pos"] <= e["of"] for e in E if e.get("pos")))
# The goals of a squad against the goals Kenya scored: how the reading of FIH's pages was proved. The two gaps are known:
# one goal of 2013 has no scorer at FIH, and FIH has no page of the last two games of 1984.
gaps = {e["id"]: sum(g["for"] for g in k.played(e["games"])) - sum(p["goals"] for p in e["squad"]) for e in E if e.get("squad")}
check("goals of the squads add up to the scores", len(gaps) == 43 and {i: n for i, n in gaps.items() if n} == {1056: 1, 35: 2}, {i: n for i, n in gaps.items() if n})
check("nobody played more games than there were", all(p["games"] <= len(k.played(e["games"])) for e in E for p in e.get("squad") or []))
check("no name twice in a squad, none left in capitals", all(len({p["name"] for p in e["squad"]}) == len(e["squad"]) for e in E if e.get("squad"))
      and not [p["name"] for e in E for p in e.get("squad") or [] if re.search(r"\b[A-Z]{2,}\b", p["name"].replace("P.J", ""))])
flags = open(os.path.join(HERE, "../frontend/khu-frontend/src/utils/flags.js"), encoding="utf-8").read().lower()
no_flag = sorted({g["opp"] for e in E for g in e["games"] if not re.search(rf'(\b{re.escape(g["opp"].lower())}|"{re.escape(g["opp"].lower())}")\s*:', flags)})
check("the app has a flag for every opponent", not no_flag, no_flag)
known = {p[0] for clubs in (c for s in json.load(open(player_lists.FILE, encoding="utf-8")).values() if isinstance(s, dict) for c in s.values()) for ps in clubs.values() for p in ps}
check("every link to a player is a page on KHU's lists", all(p["khu"] in known for e in E for p in e.get("squad") or [] if p.get("khu")))
one = {}
for e in E:
    for p in e.get("squad") or []:
        if p.get("khu"): one.setdefault(p["khu"], set()).add((e["team"].split("-")[0], p["name"]))
check("a KHU page belongs to one name in the squads", all(len(v) == 1 for v in one.values()), {a: b for a, b in one.items() if len(b) > 1})

print("── history that is known from elsewhere ──")
by = {e["id"]: e for e in E}
check("Tokyo 1964: sixth, 4 won, 1 drawn, 3 lost", by[10]["pos"] == 6 and [k.record(by[10]["games"])[x] for x in ("won", "drawn", "lost")] == [4, 1, 3])
check("World Cup 1971: fourth, third place lost 1-2 to India", by[13]["pos"] == 4 and (by[13]["games"][-1]["opp"], by[13]["games"][-1]["for"], by[13]["games"][-1]["against"]) == ("India", 1, 2))
check("Los Angeles 1984: 3 won, 1 drawn, 3 lost, 7-15 as at Olympedia (there a shoot-out won is a win)", (lambda r: (r["for"], r["against"], r["won"] + r["drawn"], r["lost"]))(k.record(by[35]["games"])) == (7, 15, 3, 4))
P = lambda team, evs=E: {f["name"]: f for f in k.finishes(team, evs)}
check("the men's finishes", (P("men")["African Games"]["best"], P("men")["African Games"]["years"], P("men")["Olympic Games"]["best"], len(P("men")["Olympic Games"]["places"]), P("men")["Africa Cup of Nations"]["years"]) == (1, [1987], 6, 7, [1974, 1983, 1989, 1996]))
check("the junior cup: men 1982, women 1993", [P(t)["Junior Africa Cup"]["years"] for t in ("men-u21", "women-u21") if P(t)["Junior Africa Cup"]["best"] == 1] == [[1982], [1993]])
check("a place on both lists would be the same", all(e["pos"] == dict(map(tuple, F["older"].get(e["team"], {}).get(e["name"][:-5], []))).get(int(e["name"][-4:]), e["pos"]) for e in E if e.get("pos") and e["name"][-4:].isdigit()))

print("── counting ──")
r = k.record([{"for": 2, "against": 1}, {"for": 0, "against": 5, "forfeit": True}, {"for": 1, "against": 1, "so": [4, 3]}, {"opp": "x"}, {"for": 0, "against": 3}])
check("a walkover counts nowhere, a shoot-out is a draw, a game to come is nothing", r == {"played": 3, "won": 1, "drawn": 1, "lost": 1, "for": 3, "against": 5})
men = k.team_page("men", E, "2026-12-28")
check("Hockey5s apart from the eleven", [x["five"] for x in men["kinds"]] == [False, True] and men["kinds"][0]["record"]["played"] == 113 and men["kinds"][1]["record"]["played"] == 12)
check("the under-18s play Hockey5s only", [x["five"] for x in k.team_page("men-u18", E, "2026-12-28")["kinds"]] == [True])
check("opponents: most played first, and they add up", men["kinds"][0]["opponents"][0]["opp"] == "Ghana" and sum(o["played"] for o in men["kinds"][0]["opponents"]) == 113)
top = men["kinds"][0]["scorers"]
check("scorers since 2013, two goals or more", top[0]["name"] == "Constant Wakhura" and top[0]["goals"] == 16 and all(x["goals"] > 1 for x in top) and not {"Inderjit Matharu", "Lucas Alubaha"} & {x["name"] for x in top})
sq = next(e for e in men["events"] if e["id"] == 1815)["squad"]
check("caps in the senior eleven, not in Hockey5s", next(p for p in sq if p["name"] == "Moses Muigai")["caps"] == 15 and all("caps" not in p for e in men["events"] if e.get("five") for p in e.get("squad", [])))

R = men["kinds"][0]["records"]
check("the biggest win and defeat, the most goals at one tournament", ((R["win"]["for"], R["win"]["against"], R["win"]["opp"], R["win"]["event"]["name"]), (R["defeat"]["for"], R["defeat"]["against"], R["defeat"]["event"]["name"]), (R["goals"]["name"], R["goals"]["goals"]))
      == ((9, 0, "Afghanistan", "Olympic Games 1956"), (0, 8, "Olympic Games 1988"), ("Constant Wakhura", 4)), R)
W = k.team_page("women", E, "2026-12-28")
check("a walkover is no record, and Hockey5s has its own", W["kinds"][0]["records"]["win"]["for"] == 22 and W["kinds"][1]["records"]["defeat"]["against"] == 2, W["kinds"][1]["records"])
check("records of nothing", k.records([]) == {"win": None, "defeat": None, "goals": None} and k.records([{"id": 1, "name": "x", "start": "2020-01-01", "games": [{"date": "2020-01-01", "opp": "y", "for": 1, "against": 1}]}])["win"] is None)
check("most caps, the seniors only", [(c["name"], c["caps"]) for c in W["caps"][:2]] == [("Teresa Nekesa Juma", 87), ("Caroline Guchu", 66)] and len(men["caps"]) == 10 and k.team_page("men-u21", E, "2026-12-28")["caps"] == [])
check("caps grow with a new tournament", k.most_caps("men", [{"id": "n", "squad": [{"name": "Constant Wakhura", "caps": 46, "khu": "constant"}, {"name": "New Boy", "caps": 1}]}])[0] == {"name": "Constant Wakhura", "caps": 46, "khu": "constant"}
      and k.most_caps("men", [{"id": "n", "five": True, "squad": [{"name": "Constant Wakhura", "caps": 99}]}])[0]["caps"] == 40)
check("the player of long ago is named beside the list, not in it", men["legend"]["games"] == 167 and "Avtar Singh Sohal" not in [c["name"] for c in men["caps"]] and W["legend"] is None and k.team_page("men-u21", E, "2026-12-28")["legend"] is None)
check("prizes: everyone who won one is in that squad", all(p["name"] in {q["name"] for q in e["squad"]} for e in E for p in e.get("prizes", [])) and [(p["name"], p["what"], p["event"]["name"]) for p in men["prizes"]]
      == [("Samuel Silong", ["Goalkeeper of the tournament"], "Africa Cup of Nations 2025"), ("Constant Wakhura", ["Top scorer"], "World League Round 1, 2016")])
check("two prizes of one player at one tournament are one row", [p["what"] for p in k.team_page("men-u18", E, "2026-12-28")["prizes"]] == [["Player of the tournament", "Top scorer"]] and all("prizes" not in e for e in men["events"]))
check("a page at FIH belongs to one game, and no walkover has one", (lambda n: len(n) == len(set(n)) == 185)([g["fih"] for e in E for g in e["games"] if g.get("fih")]) and not [g for e in E for g in e["games"] if g.get("fih") and g.get("forfeit")])

print("── the app's tournaments ──")
jac = {"id": "junior-africa-cup-2027", "name": "Junior Africa Cup 2027", "start_date": "2027-01-22", "end_date": "2027-01-30", "venue": "Dashmesh Hockey Stadium, Sikh Union Club, Nairobi"}
g = lambda i, stage, h, a, d, hs=None, as_=None, **x: {"match_id": i, "tournament_id": jac["id"], "stage": stage, "group_name": x.pop("group", ""), "home_team": h, "away_team": a, "date": d, "venue": "", "home_score": hs, "away_score": as_, "home_so": None, "away_so": None, **x}
ev = k.of_tournament(jac, [], "2026-12-28")
check("before the fixtures: one for the men, one for the women", [(e["team"], e["name"], e["place"], e["games"]) for e in ev] == [("men-u21", "Junior Africa Cup 2027", "Nairobi", []), ("women-u21", "Junior Africa Cup 2027", "Nairobi", [])])
n = k.coming(ev[:1], "2026-12-28")
check("coming: the fixtures are not out", n["out"] is False and n["game"] is None and n["start"] == "2027-01-22")
gs = [g("a", "Men – Pool A", "Kenya", "Uganda", "2027-01-22 14:00", 3, 1, group="Men Pool A"), g("b", "Men – Pool A", "Ghana", "Kenya", "2027-01-24 16:00", group="Men Pool A"),
      g("c", "Men – Pool A", "Ghana", "Uganda", "2027-01-23 16:00", group="Men Pool A"), g("d", "Women – Pool A", "Ghana", "Namibia", "2027-01-22 09:00")]
ev = k.of_tournament(jac, gs, "2027-01-23")
check("with fixtures: only the side Kenya plays in", [e["team"] for e in ev] == ["men-u21"] and len(ev[0]["games"]) == 2)
n = k.coming(ev, "2027-01-23")["game"]
check("the next game, from Kenya's side", (n["opp"], n["away"], n["date"], n["time"], "for" in n) == ("Ghana", True, "2027-01-24", "16:00", False))
check("a name keeps its own year, one without gets the year it starts in", [k.of_tournament({**jac, "name": n, "start_date": "2028-03-18", "end_date": "2028-03-22"}, [], "2027-01-01")[0]["name"] for n in ("African Games 2027", "Africa Cup of Nations")] == ["African Games 2027", "Africa Cup of Nations 2028"])
check("tournaments of clubs, and one that ended without Kenya, are left out", not k.of_tournament({**jac, "name": "Africa Cup for Club Champions 2027"}, [], "2026-12-28")
      and not k.of_tournament({**jac, "name": "Gesoko Memorial"}, [], "2026-12-28") and not k.of_tournament(jac, [], "2027-02-02"))
check("which team a tournament is for", [(k.age(n), k.is_five(n)) for n in ("Junior Africa Cup 2027", "FIH Youth Hockey5s World Cup 2026", "Africa Cup of Nations 2027", "Hockey5s World Cup 2028", "African Youth Games 2027")]
      == [("-u21", False), ("-u18", True), ("", False), ("", True), ("-u18", True)])
fin = [*gs[:1], g("e", "Men – 3/4", "Kenya", "Egypt", "2027-01-30 12:00", 2, 2, home_so=5, away_so=4)]
check("a place from the last game when FIH has none yet", k.of_tournament(jac, fin, "2027-01-31")[0]["pos"] == 3)
al = k.alert_data(k.events([(jac, gs)], "2027-01-23", live_of=lambda i: {"home_score": 0, "away_score": 1, "status": "Q2"} if i == "b" else None))
check("alerts: home and away as they are played", [(x["home_team"], x["home_score"], x["away_score"], x["away_team"]) for x in al["live"]] == [("Ghana", 0, 1, "Kenya")] and len(al["results"]) == 1 and al["fixtures"] == [])
check("games of the past are never in the alerts", all(x["app_link"] == "/#/tournaments/t/junior-africa-cup-2027/men/matches" for v in al.values() for x in v))
check("the World Cup that is in the file is not counted twice", len([e for e in k.events([({"id": "fih-youth-hockey5s-world-cup-2026-cairo", "name": "FIH Youth Hockey5s World Cup 2026", "start_date": "2026-12-05", "end_date": "2026-12-12"},
      [g("x", "Men – Pool C", "Kenya", "Iran", "2026-12-10 20:10", 6, 2)])], "2026-12-28") if "Youth Hockey5s" in e["name"]]) == 2)
new = k.dress([{"no": 9, "name": "Mathias Omwaka", "fih": "OMWAKA Mathias", "goals": 1, "games": 2, "caps": 3}, {"no": 4, "name": "New Boy", "fih": "BOY New", "goals": 0, "games": 1, "caps": 1}], "men", True, lambda name, side: "new-boy" if name == "New Boy" else "")
check("a new squad: KHU's name and page, caps that never go down", [(p["name"], p["khu"], p["caps"]) for p in new] == [("Mathias Gularire", "mathias-gularire", 17), ("New Boy", "new-boy", 1)], new)

print("── on the server ──")
seed = json.load(open(os.path.join(HERE, "tournaments_seed.json")))
db.import_tournaments_seed(seed["tournaments"], seed["matches"], seed.get("retired_tournament_ids"))
main._seo_today = lambda: date(2026, 12, 28)
c = TestClient(main.app)
f = c.get("/api/kenya").json()
check("the front: six teams, and January's tournament next", [t["key"] for t in f["teams"]] == list(k.TEAMS) and f["next"]["name"] == "Junior Africa Cup 2027" and f["teams"][0]["next"] is None)
check("an unknown team is a 404", [c.get(f"/api/kenya/{t}").status_code for t in ("boys", "men-u99", "..%2f")] == [404, 404, 404])
w = c.get("/api/kenya/women").json()
gu = next(p for p in next(e for e in w["events"] if e["id"] == 1814)["squad"] if p["name"] == "Caroline Guchu")
check("a squad leads to the player's page here, not to KHU's", re.fullmatch(r"[0-9a-f]{12}", gu["player"]) and "khu" not in gu and gu["caps"] == 66)
pl = c.get(f"/api/players/{gu['player']}").json()
check("and the player's page knows Kenya", pl["player_name"] == "Carol Guchu" and pl["kenya"]["caps"] == 66 and pl["kenya"]["events"][0]["event"] == "Africa Cup of Nations 2025" and len(pl["kenya"]["events"]) == 13, (pl.get("player_name"), len(pl.get("kenya", {}).get("events", []))))
other = next(p for p in main._plists.people(db) if p["name"] == "Mathias Gularire")
check("nobody else gets a Kenya list", c.get(f"/api/players/{sorted(next(p for p in main._plists.people(db) if p['name'] == 'Eric Wesonga')['ids'])[0]}").json()["kenya"] == {})
player_lists.set_hidden(db, gu["player"], True)
w = c.get("/api/kenya/women").json()
check("a player the admin took off the app is in no squad and no list of scorers", "Caroline Guchu" not in json.dumps(w) and len(next(e for e in w["events"] if e["id"] == 1814)["squad"]) == 17)
player_lists.set_hidden(db, gu["player"], False)
check("a new name is found on KHU's lists only when it is one person's", [main._khu_page_of(n, s) for n, s in (("Sutcliffe Usagi", "men"), ("Sutcliffe Usagi", "women"), ("Eric", "men"), ("Nobody Here", "men"))] == ["sutcliffe-usagi", "", "", ""])
print("── pages for search engines ──")
import html
def text(path):
    r = c.get(path)
    return r.status_code, html.unescape(r.text)
code, home = text("/api/seo/kenya")
check("the front page: what comes next, and a link to every team", code == 200 and "The Junior Africa Cup 2027 is on" in home and all(f'href="/kenya/{t}"' in home for t in k.TEAMS) and 'canonical" href="https://khulive.co.ke/kenya/"' in home)
pages = {t: text(f"/api/seo/kenya/{t}") for t in k.TEAMS}
check("a page for every team, each with its own title", all(p[0] == 200 for p in pages.values()) and len({re.search("<title>(.*?)</title>", p[1])[1] for p in pages.values()}) == 6)
check("titles and descriptions fit a search result", all(len(re.search("<title>(.*?)</title>", p[1])[1]) <= 72 and len(re.search('name="description" content="(.*?)"', p[1])[1]) <= 175 for p in [*pages.values(), (200, home)]))
m = pages["men"][1]
check("the men: fourth in 1971, the shoot-out of 2014, a walkover said as such", all(x in m for x in ("4th</b> in 1971", "Kenya won 4–2 on a shoot-out", "World Cup 1971", "Best: 4th at the World Cup in 1971")) and "a walkover: not played" in m)
check("records, caps and prizes", all(x in m for x in ("Biggest win:</b>", "against Afghanistan, Olympic Games 1956", "Most caps", "Avtar Singh Sohal played 167 games for Kenya from 1957 to 1972", "<b>Samuel Silong:</b> Goalkeeper of the tournament")) and "Teresa Nekesa Juma" in pages["women"][1])
check("squads and scorers of the seniors", all(x in m for x in ("Kennedy Munialo (captain)", "Samuel Silong (goalkeeper)", "Constant Wakhura")) and "Flavia Mutiva" in pages["women"][1])
kids = {p["name"] for e in E if e["team"].endswith("u18") for p in e.get("squad") or []}
check("no under-18 player is named in the page of the under-18s", not [n for n in kids for t in ("men-u18", "women-u18") if n in pages[t][1]] and not [n for n in kids if n in home])
check("sources are named", all("Olympedia" in p[1] and "tms.fih.ch" in p[1] for p in pages.values()))
check("an unknown team is a 404", c.get("/api/seo/kenya/boys").status_code == 404)
urls = [u[0] for u in main._seo_sitemap_urls()]
check("in the sitemap, with the day each last played", "/kenya/" in urls and dict((u[0], u[3]) for u in main._seo_sitemap_urls() if u[0].startswith("/kenya/"))["/kenya/women"] == "2025-10-18")
check("in the summary for AI answer tools", "https://khulive.co.ke/kenya/" in c.get("/api/seo/llms.txt").text and "Next: The Junior Africa Cup 2027" in c.get("/api/seo/llms.txt").text)
rules = json.load(open(os.path.join(HERE, "../frontend/khu-frontend/vercel.json")))["rewrites"]
check("the site's addresses lead there", [r["source"] for r in rules if "kenya" in r["source"]] == ["/kenya", "/kenya/", "/kenya/:slug"])
print("FAILS:", fails); sys.exit(1 if fails else 0)
