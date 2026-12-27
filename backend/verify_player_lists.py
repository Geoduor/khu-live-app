"""Player lists and changes of club: KHU's page is read right, the lists in the repository make sense, only certain
moves are shown, a page that fails to load never empties a list, and team and player pages use them."""
import collections, json, os, sys, tempfile, logging
logging.getLogger("apscheduler").setLevel(logging.ERROR)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import past_data as pd
import past_seasons as ps
import player_lists as pl
import playerprofiles as pp
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if why and not ok else ""))
    if not ok: fails.append(label)

db.init_db()
K = "https://www.kenyahockeyunion.org"

print("1. KHU's page")
def row(page, name, club_page, club, *cells):
    p = f"{K}/joomsport_player/{page}/?sid=3622"
    return (f'<tr><td><div class="jsDivLineEmbl"><a href="{p}"><img src="player_st.png" alt="{name}"></a><div class="js_div_particName"><a href="{p}">{name}</a></div></div></td>'
            f'<td><a href="{K}/joomsport_team/{club_page}/?sid=3622">{club}</a></td>' + "".join(f'<td class="jsTextAlignCenter"> {c} </td>' for c in cells) + "</tr>")
HEAD = '<tr><th><a href="?sortf=post_title"><span>Name</span><i class="fa"></i></a></th><th><span>Team</span></th><th><a href="?x"><img src="goal.png"></a></th><th>Shirt Number</th></tr>'
def page(*rows):
    box = '<table id="jstable_1"><tr><th>#</th><th>Teams</th><th>Pl</th><th>Pts</th></tr><tr><td>1</td><td>Butali</td><td>18</td><td>0</td></tr></table>'
    return BeautifulSoup(f'<html><body><form><table class="table table-striped cansorttbl"><thead>{HEAD}</thead><tbody>{"".join(rows)}</tbody></table></form>{box}</body></html>', "lxml")
got = pl.parse(page(row("edson-ndombi", "Edson  Ndombi", "butali-warriors", "Butali Warriors", 4, 19),
                    row("job-wandera", "Job Wandera", "wazalendo", "Wazalendo", 4, ""),
                    row("bravel-lumiti", "Bravel Lumiti", "kisumu-youngsters", "Kisumu Youngsters", 0, "05"),
                    row("new-one", "New One", "brand-new-club", "Brand New Club", 0, 7),
                    row("edson-ndombi", "Edson Ndombi", "butali-warriors", "Butali Warriors", 4, 19)))
check("name, club and shirt number of each player, once", got == {"Butali Warriors": [["edson-ndombi", "Edson Ndombi", 19]], "Wazalendo": [["job-wandera", "Job Wandera"]],
      "Kisumu Youngstars": [["bravel-lumiti", "Bravel Lumiti", 5]], "Brand New Club": [["new-one", "New One", 7]]}, got)
check("a page without the list gives nothing", pl.parse(BeautifulSoup("<html><body><table><tr><th>#</th><th>Teams</th></tr></table></body></html>", "lxml")) == {})

print("2. The lists in the repository")
every = pl.lists(db)
meta, clubs = ps.league_meta(), pd.clubs()
rows = [(season, short, club, p) for (season, short), cs in every.items() for club, players in cs.items() for p in players]
check("seasons 2022 to 2026 in known leagues", {s for s, _ in every} == {"2022", "2023", "2024", "2025", "2026"} and all(short in meta for _, short in every))
check("every player has a page, a name and at most one shirt number", all(2 <= len(p) <= 3 and p[0] and p[1] == " ".join(p[1].split()) and (len(p) == 2 or 0 <= p[2] <= 99) for *_, p in rows))
check("nobody twice in one club's list", not [k for k, n in collections.Counter((s, l, c, p[0]) for s, l, c, p in rows).items() if n > 1])
check("over 600 players this season", sum(1 for s, *_ in rows if s == "2026") == 632)

print("3. Only certain moves")
P = lambda name, *rows: {"name": name, "rows": [{"season": s, "short": l, "club": c, "name": name, "jersey": None} for s, l, c in rows]}
build = lambda every: {p["name"]: p for p in pl._build(every)}
mv = lambda p: [(c["from"], c["from_season"], c["to"], c["season"]) for c in pl.changes(p)]
check("one club, then another: a move", mv(P("A", ("2025", "PLM", "X"), ("2026", "PLM", "Y"))) == [("X", "2025", "Y", "2026")])
check("with seasons missing in between it still says when they were last listed", mv(P("A", ("2022", "PLM", "X"), ("2026", "PLM", "Y"))) == [("X", "2022", "Y", "2026")])
check("two clubs in one season: nothing is said", mv(P("A", ("2025", "PLM", "X"), ("2026", "PLM", "Y"), ("2026", "SLM", "X"))) == [] and mv(P("A", ("2025", "PLM", "X"), ("2025", "PLM", "Z"), ("2026", "PLM", "Y"))) == [])
b = build({("2025", "PLM"): {"X": [["ann", "Ann"]]}, ("2026", "PLM"): {"X": [["ann-2", "Ann", 4]]}})
check("a second page for the same name at the same club is one person", len(b) == 1 and len(b["Ann"]["rows"]) == 2 and pl.changes(b["Ann"]) == [])
b = pl._build({("2025", "PLM"): {"X": [["ann", "Ann"]]}, ("2026", "PLM"): {"Y": [["ann-2", "Ann"]]}})
check("the same name on two pages at two clubs may be two people: no move", len(b) == 2 and not any(pl.changes(p) for p in b))
b = build({("2025", "PLM"): {"USIU – A": [["lynn", "Lynn"]]}, ("2025", "PLW"): {"USIU – A Ladies": [["lynn", "Lynn"]]}, ("2026", "PLW"): {"USIU – A Ladies": [["lynn", "Lynn"]]}})
check("a woman filed once under the men's club: ignored", [r["club"] for r in b["Lynn"]["rows"]] == ["USIU – A Ladies"] * 2 and pl.changes(b["Lynn"]) == [])
real = pl.moves(db, "2026")
check("this season's real moves", len(real) == 24 and any(m["name"] == "JohnMark Odera" and m["from"] == "Strathmore University" and m["to"] == "Butali Warriors" for m in real)
      and not any(m["name"] in ("Lynn Mwangi", "Valentine Akinyi") for m in real), len(real))
check("nobody 'moves' between a men's and a women's side", all(meta[m["short"]]["gender"] == meta[m["from_short"]]["gender"] for m in pl.moves(db)))

check("names in capitals or small letters are written as names", [pp.tidy_name(x) for x in ("NIRMAN SINGH MUDHER", "simon Odhiambo", "JohnMark Odera", "JB", "K.O", "Justine Ng’etich")]
      == ["Nirman Singh Mudher", "Simon Odhiambo", "JohnMark Odera", "JB", "K.O", "Justine Ng’etich"])

print("4. Read again every day")
asked = []
def fetcher(answers):
    def fetch(url):
        asked.append(url)
        a = answers.get(url.split("/joomsport_season/")[1].split("/")[0])
        if isinstance(a, Exception): raise a
        return a
    return fetch
L = [{"short": "PLM", "url": f"{K}/joomsport_season/plm-2026/"}, {"short": "PLW", "url": f"{K}/joomsport_season/plw-2026/"},
     {"short": "SLM", "url": f"{K}/joomsport_season/slm-2026/"}, {"short": "NLM-EZ", "url": f"{K}/joomsport_season/ez-2026/"}]
many = page(*[row(f"p{i}", f"Player {i}", "butali-warriors", "Butali Warriors", 0, i) for i in range(90)],
            row("griffins-okombe", "Griffins Okombe", "kenya-police", "Kenya Police", 0, 8))
pauses = []
done = pl.refresh(db, L, "2026", fetcher({"plm-2026": many, "plw-2026": page(row("x", "X", "y", "Y", 0, 1)), "slm-2026": RuntimeError("timeout"), "ez-2026": page()}), lambda: pauses.append(1))
check("asks KHU for the whole list, one league at a time, with a pause", asked[0] == f"{K}/joomsport_season/plm-2026/?action=playerlist&jslimit=0" and len(pauses) == 4)
check("a new list is saved; a page that is empty, broken or far too short changes nothing", done == {"PLM": "91 players", "PLW": "kept the last one", "SLM": "kept the last one", "NLM-EZ": "none published"}, done)
now = pl.lists(db)
check("the database wins over the file, other lists stay", len(now[("2026", "PLM")]["Butali Warriors"]) == 90 and now[("2026", "PLW")] == every[("2026", "PLW")] and now[("2025", "PLM")] == every[("2025", "PLM")])
check("a move shows as soon as KHU lists it", any(m["name"] == "Griffins Okombe" and m["from"] == "Wazalendo" and m["to"] == "Kenya Police" for m in pl.moves(db, "2026")))
check("the same list again: unchanged", pl.refresh(db, L[:1], "2026", fetcher({"plm-2026": many}), lambda: None) == {"PLM": "unchanged"})
check("lists are in the backup and can be restored", any(r["league_short"] == "PLM" for r in __import__("backup").build_backup()["player_lists"])
      and pl.restore(db, [{"season": "2027", "league_short": "PLM", "data_json": '{"X": [["a", "A"]]}'}, {"season": "2026", "league_short": "PLM", "data_json": "{}"}]) == 1
      and len(pl.lists(db)[("2026", "PLM")]) == 2)
conn = db.get_connection(); conn.execute("DELETE FROM player_lists"); conn.commit(); conn.close(); pl._people = None

print("5. Team pages")
main._seo.current_year = lambda leagues: "2026"
c = TestClient(main.app)
png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
pp.add_from_source("PLM", "Butali Warriors", "Festus Onyango", 1)
pp.add_from_source("PLM", "Butali Warriors", "Barnabas Odhiambo", 19)       # wore 19 in 2023; Edson Ndombi does now
pp.add_from_source("SLM", "Parkroad Badgers", "Evanson Alulu", 23)          # KHU's 2026 list says "Evason Alulu"
pp.add_from_source("SLM", "Parkroad Badgers", "Juma Emmanuel", 18)          # read off KHU's team page, on no list
pp.save_profile("PLM", "Butali Warriors", "Typed In", 77, "Forward", "", True, "", png, by="Admin")
team = lambda name, lg: c.get("/api/team", params={"name": name, "league": lg}).json()
t = team("Butali Warriors", "PLM")
sq, was = {p["player_name"]: p for p in t["squad"]}, {p["player_name"]: p for p in t["squad_before"]}
check("this season's players: KHU's list and anyone added by hand", len(sq) == 11 and sq["Typed In"]["has_photo"] and sq["Edson Ndombi"]["season"] == "2026" and "Barnabas Odhiambo" not in sq, sorted(sq))
check("sorted by shirt number, those without one last", [p["jersey"] for p in t["squad"]][:3] == [1, 2, 6] and t["squad"][-1]["jersey"] is None)
check("a new player says where they came from", sq["JohnMark Odera"]["from"] == "Strathmore University" and "from" not in sq["Festus Onyango"])
check("earlier players say when KHU last listed them, newest first", was["Barnabas Odhiambo"]["season"] == "2023" and was["Eugine Sifuna"]["season"] == "2025"
      and [p["season"] for p in t["squad_before"]] == sorted((p["season"] for p in t["squad_before"]), reverse=True))
s = {p["player_name"]: p for p in team("Strathmore University", "SLM")["squad_before"]}
check("somebody listed elsewhere now says so; the app never says 'left'", s["JohnMark Odera"]["now_at"] == "Butali Warriors")
b = team("Parkroad Badgers", "SLM")
check("two spellings of one player (same number) are one player", [p["player_name"] for p in b["squad"] if p["jersey"] == 23] == ["Evanson Alulu"] and not [p for p in b["squad_before"] if p["jersey"] == 23])
check("a profile on no list is not called a current player", "Juma Emmanuel" in {p["player_name"] for p in b["squad_before"]})
w = team("Wazalendo", "PLM")
check("Wazalendo's players do not include Wazalendo Masters'", "James Baraka" not in {p["player_name"] for p in w["squad"] + w["squad_before"]})
check("women's and men's sides stay apart", not {p["player_name"] for p in team("USIU – A", "PLM")["squad"]} & {p["player_name"] for p in team("USIU – A Ladies", "PLW")["squad"]})
pp.add_from_source("NLM-EZ", "Black Tigers", "Zone Player", 4)
check("a club without a list of its own keeps the players it had", [p["player_name"] for p in team("Black Tigers", "NLM-EZ")["squad"]] == ["Zone Player"])

print("6. Players and moves")
r = c.get("/api/players/moves").json()
m = next(x for x in r["moves"] if x["player_name"] == "JohnMark Odera")
check("moves of this season, with both clubs' badges", r["season"] == "2026" and len(r["moves"]) == 24 and m["from_badge"].startswith(K) and m["to_badge"].startswith(K) and m["from_season"] == "2025")
check("moves of an earlier season", {x["to"] for x in c.get("/api/players/moves", params={"season": "2023"}).json()["moves"]} == {"Sikh Union Nairobi"})
check("odd seasons refused", c.get("/api/players/moves", params={"season": "20x6"}).status_code == 422)
p = c.get(f"/api/players/{m['player_id']}").json()
check("a player's page lists the clubs, newest first", [(x["season"], x["team"]) for x in p["clubs"]] == [("2026", "Butali Warriors"), ("2025", "Strathmore University"), ("2022", "Sailors")], p)
check("every player on a team page has a page of their own", all(c.get(f"/api/players/{x['player_id']}").status_code == 200 for x in t["squad"] + t["squad_before"][:5]))
check("the page of a spelling on KHU's list opens the profile", c.get(f"/api/players/{pp.player_id('SLM', 'Parkroad Badgers', 'Evason Alulu')}").json()["player_name"] == "Evanson Alulu")
check("unknown players: 404", c.get("/api/players/0123456789ab").status_code == 404)
main._season_index["at"] = 0
s = {x["label"]: {lg["short"]: lg for lg in x["leagues"]} for x in c.get("/api/seasons").json()["seasons"]}
main._pdata.apply(db); main._season_index["at"] = 0
s = {x["label"]: {lg["short"]: lg for lg in x["leagues"]} for x in c.get("/api/seasons").json()["seasons"]}
check("the season list says where there are moves to show", s["2025"]["SLM"]["moves"] == sum(x["short"] == "SLM" for x in pl.moves(db, "2025")) > 0 and s["2018"]["PLM"]["moves"] == 0)

print("7. The admin can complete or remove anybody on the lists")
A = {"X-Admin-Token": "tok-123"}
known = {p["player_name"]: p for p in c.get("/api/admin/players/list", params={"league": "PLM", "team": "Butali Warriors"}, headers=A).json()["players"]}
check("the form offers this season's players and those of earlier seasons, marked", known["JohnMark Odera"]["last_listed"] == "" and known["Eugine Sifuna"]["last_listed"] == "2025" and "last_listed" not in known["Typed In"])
check("a listed player with a profile is offered once", sum(n in ("Festus Onyango",) for n in known) == 1 and len(known) == len(c.get("/api/admin/players/list", params={"league": "PLM", "team": "Butali Warriors"}, headers=A).json()["players"]))
odera = known["JohnMark Odera"]["player_id"]
body = {"league_short": "PLM", "team_name": "Butali Warriors", "player_name": "JohnMark Odera", "position": "Forward", "existing_id": odera}
check("details added to a listed player land on that player", c.post("/api/admin/players/profile", json=body, headers=A).json()["player_id"] == odera
      and [p["position"] for p in team("Butali Warriors", "PLM")["squad"] if p["player_name"] == "JohnMark Odera"] == ["Forward"])
check("only the admin can remove somebody", c.delete(f"/api/admin/players/profile/{odera}").status_code == 401 and c.get(f"/api/players/{odera}").status_code == 200)
check("removed", c.delete(f"/api/admin/players/profile/{odera}", headers=A).status_code == 200)
everywhere = [p["player_name"] for n, l in (("Butali Warriors", "PLM"), ("Strathmore University", "SLM"), ("Sailors", "PLM")) for t in [team(n, l)] for p in t["squad"] + t["squad_before"]]
check("gone from the team, from earlier clubs, from the moves and from their own page, though KHU still lists them", "JohnMark Odera" not in everywhere and "Festus Onyango" in everywhere
      and not any(x["player_name"] == "JohnMark Odera" for x in c.get("/api/players/moves").json()["moves"]) and c.get(f"/api/players/{odera}").status_code == 404)
check("removing somebody who is not there: 404", c.delete(f"/api/admin/players/profile/{odera}", headers=A).status_code == 404)
main._leagues_in_scope = lambda short: [{"short": "PLM", "standings": [{"team": "Butali Warriors", "team_url": f"{K}/joomsport_team/butali-warriors/"}]}]
real_import, main._khusquads.import_team = main._khusquads.import_team, lambda soup, short, name, url, photo, save, tally: [save(short, name, p, None, None) for p in ("JohnMark Odera", "Fresh Face")]
import scraper; scraper.fetch_page, main.polite_delay = (lambda url: "page"), (lambda: None)
main._run_squad_import("PLM"); main._khusquads.import_team = real_import
check("a squad import does not bring them back", "JohnMark Odera" not in {p["player_name"] for p in pp.load_profiles().values()} and "Fresh Face" in {p["player_name"] for p in pp.load_profiles().values()})
copy = __import__("backup").build_backup()["players_removed"]
pl.set_hidden(db, odera, False)
check("back on the lists when shown again", c.get(f"/api/players/{odera}").status_code == 200)
check("a removal is in the backup and comes back with it", copy == [odera] and c.post("/api/admin/restore", json={"players_removed": copy + ["not-an-id"]}, headers=A).status_code == 200 and pl.hidden(db) == {odera})
check("saving the player again shows them", c.post("/api/admin/players/profile", json=body, headers=A).status_code == 200 and not pl.hidden(db) and c.get(f"/api/players/{odera}").json()["clubs"][1]["team"] == "Strathmore University")

print("8. Photos are not read for every page")
seen = []
orig = db.get_connection
class Spy:
    def __init__(self, conn): self.c = conn
    def execute(self, sql, *a): seen.append(sql); return self.c.execute(sql, *a)
    def __getattr__(self, k): return getattr(self.c, k)
db.get_connection = lambda: Spy(orig())
pp._changed(); team("Butali Warriors", "PLM"); team("Kenya Police", "PLM")
db.get_connection = orig
prof = [q for q in seen if "FROM player_profiles" in q]
check("profiles are read once for two pages, without the photos", len(prof) == 1 and "photo_b64," not in prof[0] and "*" not in prof[0], prof)
pp.save_profile("PLM", "Butali Warriors", "Typed In", 78, "Forward", "", True, "", by="Admin")
check("a change shows at once", next(p for p in team("Butali Warriors", "PLM")["squad"] if p["player_name"] == "Typed In")["jersey"] == 78)

print("\n" + ("ALL PLAYER LIST CHECKS PASSED" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
