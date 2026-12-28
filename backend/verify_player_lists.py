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
P = lambda name, *rows: {"name": name, "rows": [{"season": s, "short": l, "club": c, "name": name, "names": {name}, "jersey": None} for s, l, c in rows]}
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
check("one name written two ways is one name", all(pl.alike(a, b) for a, b in (("Eugine Sifuna", "Sifuna Eugine Nyaranga"), ("Dismas Kimutai", "Dismus Kimutai"), ("Owiti Alice", "Alice Owiti")))
      and not any(pl.alike(a, b) for a, b in (("John Odera", "JohnMark Odera"), ("Faith Atieno", "Faith Osio"), ("Singh", "Kabir Singh"), ("Erick Otieno", "Erick Ochieng"))))
b = pl._build({("2025", "PLM"): {"X": [["g", "Erick Otieno", 29], ["h", "Lewis Omondi"]]},
               ("2026", "PLM"): {"X": [["a", "Faith Atieno", 19], ["b", "Faith Osio", 19], ["c", "Stephany Achieng", 25], ["d", "Stephey Achieng", 24], ["e", "James Mwangi", 8], ["f", "Kabir Bhamra", 8],
                                       ["i", "Erick Ochieng", 29], ["j", "Levis Omondi", 23]]}})
check("at one club, two spellings or one shirt in one season are one player; two shirts, or names with nothing in common, are two",
      sorted(p["name"] for p in b) == ["Erick Ochieng", "Erick Otieno", "Faith Atieno", "James Mwangi", "Kabir Bhamra", "Levis Omondi", "Stephany Achieng", "Stephey Achieng"], sorted(p["name"] for p in b))
b = pl._build({("2024", "PLM"): {"W": [["s", "Sutcliffe Usagi"]]}, ("2025", "PLM"): {"S": [["t", "Sutlife Usagi"]]}, ("2026", "PLM"): {"S": [["s", "Sutcliffe Usagi"]]}})
check("a move is dated by the first season at the new club, whatever the spelling", [mv(p) for p in b] == [[("W", "2024", "S", "2025")]], [mv(p) for p in b])
real = pl.moves(db, "2026")
check("this season's real moves", len(real) == 23 and any(m["name"] == "JohnMark Odera" and m["from"] == "Strathmore University" and m["to"] == "Butali Warriors" for m in real)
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
L = [{"short": short, "year": "2026", "url": f"{K}/joomsport_season/{page}-2026/"} for short, page in (("PLM", "plm"), ("PLW", "plw"), ("SLM", "slm"), ("NLM-EZ", "ez"))]
many = page(*[row(f"p{i}", f"Player {i}", "butali-warriors", "Butali Warriors", 0, i) for i in range(90)],
            row("griffins-okombe", "Griffins Okombe", "kenya-police", "Kenya Police", 0, 8))
pauses = []
done = pl.refresh(db, L, fetcher({"plm-2026": many, "plw-2026": page(row("x", "X", "y", "Y", 0, 1)), "slm-2026": RuntimeError("timeout"), "ez-2026": page()}), lambda: pauses.append(1))
check("asks KHU for the whole list, one league at a time, with a pause", asked[0] == f"{K}/joomsport_season/plm-2026/?action=playerlist&jslimit=0" and len(pauses) == 4)
check("a new list is saved; a page that is empty, broken or far too short changes nothing", done == {"PLM": "91 players", "PLW": "kept the last one", "SLM": "kept the last one", "NLM-EZ": "none published"}, done)
now = pl.lists(db)
check("the database wins over the file, other lists stay", len(now[("2026", "PLM")]["Butali Warriors"]) == 90 and now[("2026", "PLW")] == every[("2026", "PLW")] and now[("2025", "PLM")] == every[("2025", "PLM")])
check("a move shows as soon as KHU lists it", any(m["name"] == "Griffins Okombe" and m["from"] == "Wazalendo" and m["to"] == "Kenya Police" for m in pl.moves(db, "2026")))
check("the same list again: unchanged", pl.refresh(db, L[:1], fetcher({"plm-2026": many}), lambda: None) == {"PLM": "unchanged"})
check("lists are in the backup and can be restored", any(r["league_short"] == "PLM" for r in __import__("backup").build_backup()["player_lists"])
      and pl.restore(db, [{"season": "2027", "league_short": "PLM", "data_json": '{"X": [["a", "A"]]}'}, {"season": "2026", "league_short": "PLM", "data_json": "{}"}]) == 1
      and len(pl.lists(db)[("2026", "PLM")]) == 2)
conn = db.get_connection(); conn.execute("DELETE FROM player_lists"); conn.commit(); conn.close(); pl._people = None

print("5. Team pages")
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
on = lambda name, lg: [p["player_name"] for k in ("squad", "squad_before") for p in team(name, lg)[k]]
check("nobody is on a club's page twice", all(len(set(x)) == len(x) for x in (on("Impala", "SLM"), on("Daystar University Ladies", "SLW"), on("Sliders Hockey Club", "PLW")))
      and "Dismas Kimutai" in on("Impala", "SLM") and "Dismus Kimutai" not in on("Impala", "SLM") and "Maureen Kipchirchir" not in on("Daystar University Ladies", "SLW"))

print("5b. Names loaded from a file")
loaded = [{"league_short": "PLM", "team_name": "Butali Warriors", "player_name": n, "jersey": j} for n, j in (("Eugine Sifuna", 33), ("Kennedy Munialo", 32), ("Arif Shah", 20))]
pp.import_all(loaded + [{"league_short": "PLM", "team_name": "Butali Warriors", "player_name": "Hand Made", "position": "Defender"},
                        {"league_short": "PLM", "team_name": "Butali Warriors", "player_name": "By Agent", "updated_by": "Agent One"}])
t2 = team("Butali Warriors", "PLM"); now2, was2 = ({p["player_name"]: p for p in t2[k]} for k in ("squad", "squad_before"))
check("KHU's list of 2023 loaded from a file does not make them this season's players", set(now2) == set(sq) | {"Hand Made", "By Agent"} and was2["Eugine Sifuna"]["season"] == "2025" and was2["Eugine Sifuna"]["jersey"] == 33, sorted(set(now2) ^ set(sq)))
check("two spellings of one earlier player are one line", sum("Shah" in n for n in was2) == 1 and not any("Nyaranga" in n for n in was2), [n for n in was2 if "Shah" in n or "Nyaranga" in n])
saved = [p for p in pp.export_all() if p["player_name"] in ("By Agent", "Typed In", "Festus Onyango")]
hand = pp.added_by_hand()
for p in saved: pp.delete_profile(p["player_id"])
pp.import_all(saved)
check("a restored backup remembers who added each player", pp.added_by_hand() == hand and len(hand) >= 3)
pp.save_profile("SLM", "Strathmore University", "JohnMark Odera", 9, "Forward", "", False, "", png, by="Agent Two")
b2 = team("Strathmore University", "SLM")
check("somebody KHU lists elsewhere now is not this season's player of the old club, even with a profile there",
      "JohnMark Odera" not in {p["player_name"] for p in b2["squad"]} and next(p for p in b2["squad_before"] if p["player_name"] == "JohnMark Odera")["now_at"] == "Butali Warriors")
o1, o2 = pp.player_id("SLM", "Strathmore University", "JohnMark Odera"), pp.player_id("PLM", "Butali Warriors", "JohnMark Odera")
pages = [c.get(f"/api/players/{i}").json() for i in (o1, o2)]
check("the address at the old club opens the same page, at the new club, with the photo they had", all(q["team_name"] == "Butali Warriors" and q["has_photo"] and q["player_id"] == o1 for q in pages)
      and next(p for p in team("Butali Warriors", "PLM")["squad"] if p["player_name"] == "JohnMark Odera")["player_id"] == o1 and c.get(f"/api/players/{o1}/photo").status_code == 200)
pp.delete_profile(o1)
d1, d2 = (pp.player_id("SLM", "Impala", n) for n in ("Dismas Kimutai", "Dismus Kimutai"))
check("either spelling opens the same page", d1 != d2 and c.get(f"/api/players/{d1}").json()["player_name"] == c.get(f"/api/players/{d2}").json()["player_name"] == "Dismas Kimutai")
pl.set_hidden(db, d2, True)
check("and removing one removes the player", c.get(f"/api/players/{d1}").status_code == 404 and not any("Kimutai" in p["player_name"] for p in team("Impala", "SLM")["squad"] if p["jersey"] == 21))
pl.set_hidden(db, d2, False)
for n in [x["player_name"] for x in loaded] + ["Hand Made", "By Agent"]: pp.delete_profile(pp.player_id("PLM", "Butali Warriors", n))

pp.add_from_source("NLM-EZ", "Black Tigers", "Zone Player", 4)
check("a club without a list of its own keeps the players it had", [p["player_name"] for p in team("Black Tigers", "NLM-EZ")["squad"]] == ["Zone Player"])

print("6. Players and moves")
r = c.get("/api/players/moves").json()
m = next(x for x in r["moves"] if x["player_name"] == "JohnMark Odera")
check("moves of this season, with both clubs' badges", r["season"] == "2026" and len(r["moves"]) == 23 and m["from_badge"].startswith(K) and m["to_badge"].startswith(K) and m["from_season"] == "2025")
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

print("9. Photos KHU adds")
import scraper
UP = f"{K}/wp-content/uploads"
JPG = b"\xff\xd8\xff" + b"0" * 400
with_photo = lambda url, *r: row(*r).replace("player_st.png", url)
lineup = [with_photo(f"{UP}/2027/01/Ann-150x150.jpeg", "ann-new", "Ann New", "butali-warriors", "Butali Warriors", 0, 41),
          with_photo(f"{UP}/2027/01/Big-150x150.jpg", "ben-big", "Ben Big", "butali-warriors", "Butali Warriors", 0, 42),
          with_photo(f"{UP}/2027/01/Typed-150x150.jpg", "typed-in", "Typed In", "butali-warriors", "Butali Warriors", 0, 78),
          with_photo(f"{UP}/2027/01/Gone-150x150.jpg", "gone-guy", "Gone Guy", "butali-warriors", "Butali Warriors", 0, 43),
          row("no-photo", "No Photo", "butali-warriors", "Butali Warriors", 0, 44),
          *[row(f"q{i}", f"Reserve {i}", "butali-warriors", "Butali Warriors", 0) for i in range(80)]]
pictures = {}
pl.parse(page(*lineup), pictures)
check("the address of every real photo, none for the grey stand-in", sorted(pictures) == ["ann-new", "ben-big", "gone-guy", "typed-in"] and pictures["ann-new"].endswith("Ann-150x150.jpeg"), pictures)
files, wanted = {f"{UP}/2027/01/Ann.jpeg": JPG, f"{UP}/2027/01/Big-150x150.jpg": JPG, f"{UP}/2027/01/Typed.jpg": JPG, f"{UP}/2027/01/Gone.jpg": JPG}, []
def photo_file(url):
    wanted.append(url.rsplit("/", 1)[1])
    got = files.get(url)
    if isinstance(got, Exception): raise got
    return got
scraper.fetch_page = lambda url, timeout=20: page(*lineup) if "premier-league-men" in url else None
main._fetch_khu_photo, main.polite_delay = photo_file, lambda: None
pp.save_profile("PLM", "Butali Warriors", "Typed In", 78, "Forward", "", True, "", photo_data_url="data:image/png;base64," + __import__("base64").b64encode(b"\x89PNG\r\n\x1a\n" + b"1" * 90).decode(), by="Admin")
main._player_lists_job()
has = lambda name: next((p["has_photo"] for p in team("Butali Warriors", "PLM")["squad"] if p["player_name"] == name), None)
pid = lambda name: pp.player_id("PLM", "Butali Warriors", name)
check("a player without a photo gets KHU's, the whole picture", has("Ann New") and pp.get_photo(pid("Ann New")) == ("image/jpeg", JPG) and "Ann-150x150.jpeg" not in wanted, wanted)
check("too big: the small copy of the list", has("Ben Big") and wanted[1:3] == ["Big.jpg", "Big-150x150.jpg"], wanted)
check("a photo that is here already stays, and KHU's is not even read", pp.get_photo(pid("Typed In"))[0] == "image/png" and "Typed.jpg" not in wanted)
check("nobody else has one", not has("No Photo"))
c.delete(f"/api/admin/players/profile/{pid('Gone Guy')}", headers={"x-admin-token": "tok-123"})
pp.save_profile("PLM", "Butali Warriors", "Ann New", 41, "", "", False, "", remove_photo=True, by="Admin")
wanted.clear(); main._player_lists_job()
check("a photo the admin took off does not come back, nor does a removed player", not has("Ann New") and has("Gone Guy") is None and wanted == [], wanted)
lineup[0] = lineup[0].replace("Ann-150x150", "Ann-2-150x150"); files[f"{UP}/2027/01/Ann-2.jpeg"] = ConnectionError("no answer")
main._player_lists_job(); first = has("Ann New")
files[f"{UP}/2027/01/Ann-2.jpeg"] = JPG; main._player_lists_job()
check("a new photo on KHU's site does come, also when the first try failed", not first and has("Ann New"))

print("\n" + ("ALL PLAYER LIST CHECKS PASSED" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
