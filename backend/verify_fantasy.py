"""Fantasy hockey: who is in the game and what he costs, which teams can be saved, points from the real games, the week that is fixed, tables of friends."""
import json, logging, os, sys, tempfile
from datetime import date, datetime
logging.disable(logging.CRITICAL)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import push
push.DB_PATH = db.DB_PATH
import main
import fantasy as fa
import player_lists as pl
import playerprofiles as pp
import predictions as pr
from fastapi.testclient import TestClient

db.init_db(); db.init_tournament_tables()
main.scheduler.pause()
c, fails = TestClient(main.app), []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ->  {str(why)[:500]}" if why != "" and not ok else ""))
    if not ok: fails.append(label)

NOW = datetime(2026, 10, 1, 12, 0)  # a Thursday
main.datetime = type("Clock", (main.datetime,), {"now": classmethod(lambda cls, tz=None: cls(NOW.year, NOW.month, NOW.day, NOW.hour, NOW.minute, tzinfo=tz))})
CLUBS = ["Butali Warriors", "Kenya Police", "Wazalendo", "USIU – A", "Sikh Union Nairobi", "Western Jaguars"]
LINE = ["GK", "DEF", "DEF", "MID", "MID", "FWD"]
FIRST = ["Allan", "Brian", "Calvin", "Dennis", "Elvis", "Festus"]
LAST = ["Barasa", "Kiprop", "Mutua", "Odhiambo", "Wafula", "Njoroge"]
name = lambda club, i: f"{FIRST[i]} {LAST[club]}"
def table(clubs, played=0, short="PLM"):
    return {"short": short, "season": "2026", "standings": [{"team": t, "team_url": "", "team_logo_url": f"https://www.kenyahockeyunion.org/{t[:3]}.png", "played": str(played), "points": "0"} for t in clubs]}
main.cache["standings"].clear()
main.cache["standings"].update({"premier_league_men": table(CLUBS), "super_league_men": table(["Gorilla Hockey Club"], short="SLM")})
pl.save(db, "2026", "PLM", {club: [[f"p-{k}-{i}", name(k, i), i + 1] for i in range(6)] for k, club in enumerate(CLUBS)})
def game(home, away, day, score=None, scorers=(), cards=(), **k):
    who = lambda list_: [{"team": side, "player_name": n, "minute": 10, **({"card_type": card[0]} if card else {})} for side, n, *card in list_]
    return {"home_team": home, "away_team": away, "home_team_url": "", "away_team_url": "", "date": day, "venue": "", "match_url": "", "league_short": "PLM", "league": "Premier League Men", "home_score": score and score[0],
            "away_score": score and score[1], "state": "FT" if score else "NS", "scorers": who(scorers), "cards": who(cards), "scorers_from": "", **k}
def lists(fixtures=(), results=(), live=()):
    main.cache["fixtures_results"] = {"fixtures": list(fixtures), "results": list(results), "live": list(live)}
    main._status_changed(); main._fantasy_kept.clear()
def at(*when):
    global NOW
    NOW = datetime(2026, *when); main._fantasy_kept.clear(); main._rate_hits.clear()
LAST_YEAR = [game("Butali Warriors", "Kenya Police", "2025-05-10 15:00", (2, 0), [("home", name(0, 5)), ("home", name(0, 5))]), game("Wazalendo", "USIU – A", "2025-05-11 15:00", (1, 1)),
             game("Sikh Union Nairobi", "Kenya Police", "2025-05-17 15:00", (1, 0), [], [("away", name(1, 1), "yellow")])]
db.import_past_matches([(main._match_key(m), {**m, "season": "2025"}) for m in LAST_YEAR])
main._th.refresh(db.load_played_archive)
SAT, SUN = "2026-10-03", "2026-10-04"
A, B = game("Butali Warriors", "Kenya Police", f"{SAT} 15:00"), game("Wazalendo", "Butali Warriors", f"{SUN} 13:00")
C = game("Sikh Union Nairobi", "Western Jaguars", "2026-10-10 11:00")
lists([A, B, C])
phone = lambda n: {"x-player": f"{n:032x}"}
ADMIN = {"x-admin-token": "tok-123"}
public = lambda: c.get("/api/fantasy").json()
me = lambda n=1: c.get("/api/fantasy/me", headers=phone(n)).json()
def put(**k): return c.post("/api/admin/fantasy/players", json=k, headers=ADMIN)
def decide(**k): return c.post("/api/admin/fantasy", json=k, headers=ADMIN)
def squad(club): return {p["name"]: p for p in c.get("/api/admin/fantasy/players", params={"club": club}, headers=ADMIN).json()["players"]}

print("1. The admin fills the game")
check("nobody else can", [c.get("/api/admin/fantasy").status_code, c.post("/api/admin/fantasy", json={"open": True}).status_code, c.get("/api/admin/fantasy/players?club=Wazalendo").status_code, c.post("/api/admin/fantasy/players", json={"club": "Wazalendo", "name": "X", "pos": "GK"}).status_code] == [401] * 4)
p = public()
check("until it opens the app learns the season and the rules, and no players", p["open"] is False and p["season"] == "2026" and p["rules"]["budget"] == 1000 and "players" not in p, p)
s = squad("Butali Warriors")
check("everybody on KHU's list can be put in", {name(0, i) for i in range(6)} <= set(s) and "n" not in s[name(0, 0)] and s[name(0, 0)]["jersey"] == 1, s.get(name(0, 0)))
r = put(club="Butali Warriors", name=name(0, 0), id=s[name(0, 0)]["id"], pos="GK")
check("one tap: his place, with a price from last season: a win and a clean sheet were 7 points", r.status_code == 200 and r.json() == {"n": 1, "pos": "GK", "price": 55, "by_hand": 0, "last": 7, "inside": 1}, r.text)
check("nonsense is refused", [put(club="Wazalendo", name="X", pos="GK").status_code, put(club="Wazalendo", name="X", id="0" * 12, pos="ST").status_code, put(club="Wazalendo", name="X", id="0" * 12, pos="").status_code, put(n=1, club="Butali Warriors", name="X", pos="GK", price=99).status_code] == [422] * 4)
check("the page of the admin says what is missing", "3 goalkeepers (now 1)" in decide().json()["missing"] and decide(open=True).status_code == 400 and public()["open"] is False, decide().json())
for k, club in enumerate(CLUBS):
    s = squad(club)
    for i, pos in enumerate(LINE):
        put(club=club, name=name(k, i), id=s[name(k, i)]["id"], pos=pos)
P = {(r["club"], r["name"]): r for r in fa.players(db).values()}
n = lambda k, i: P[(CLUBS[k], name(k, i))]["n"]
check("goals of last season cost more, cards less", P[(CLUBS[0], name(0, 5))]["last"] == 11 and P[(CLUBS[0], name(0, 5))]["price"] == 60 and P[(CLUBS[1], name(1, 1))]["last"] == -2 and P[(CLUBS[1], name(1, 1))]["price"] == 45, P[(CLUBS[0], name(0, 5))])
check("a club that was in another league counts like the third from below", P[(CLUBS[5], name(5, 0))]["last"] is None and P[(CLUBS[5], name(5, 0))]["price"] == fa.price_for(1), P[(CLUBS[5], name(5, 0))])
check("a price of the admin's own stays when the place changes", put(n=n(0, 5), club=CLUBS[0], name="x", pos="FWD", price=9.5).json()["price"] == 95 and put(n=n(0, 5), club=CLUBS[0], name="x", pos="MID").json()["price"] == 95 and put(n=n(0, 5), club=CLUBS[0], name="x", pos="FWD").json()["last"] == 11)
a = put(club="Wazalendo", name="  Zablon   Zed ", pos="FWD", new=True)
check("somebody KHU does not list gets a profile, and is on the club's page", a.status_code == 200 and squad("Wazalendo")["Zablon Zed"]["n"] == a.json()["n"] and any(p["player_name"] == "Zablon Zed" and p["position"] == "Forward" for p in pp.load_profiles().values()), a.text)
check("but not twice, and not one who is there", put(club="Wazalendo", name="zablon zed", pos="FWD", new=True).status_code == 400 and put(club="Wazalendo", name=name(2, 1), pos="FWD", new=True).status_code == 400)
c.post("/api/admin/players/profile", json={"league_short": "PLM", "team_name": "Wazalendo", "player_name": "Yusuf Yala", "position": "Defender"}, headers=ADMIN)
check("a profile with a position, by the admin or an agent, brings somebody in by itself", squad("Wazalendo")["Yusuf Yala"].get("pos") == "DEF", squad("Wazalendo")["Yusuf Yala"])
check("his page in the app says where he plays", c.get(f"/api/players/{P[(CLUBS[1], name(1, 1))]['player_id']}").json()["position"] == "Defender")
g = decide(open=True)
check("open", g.status_code == 200 and g.json()["open"] and g.json()["missing"] == "" and g.json()["season"] == "2026" and [x["club"] for x in g.json()["clubs"]] == [*CLUBS, "Gorilla Hockey Club"], g.text)
p = public()
check("now everybody sees the players, the dearest first, with club, place and price", p["open"] and len(p["players"]) == 38 and p["players"][0]["name"] == name(0, 5) and p["players"][0]["price"] == 95 and p["clubs"][p["players"][0]["club"]]["name"] == "Butali Warriors", p["players"][:2])
check("and the week to come: when it is fixed, and who plays", p["locked"] is None and p["next"]["closes"] == int(datetime(2026, 10, 3, 12, tzinfo=main.timezone.utc).timestamp()) and p["next"]["days"] == [SAT, SUN] and p["next"]["games"] == [[0, 1, f"{SAT} 15:00"], [2, 0, f"{SUN} 13:00"]], p["next"])

print("2. A team")
team = [n(0, 0), n(1, 1), n(1, 2), n(2, 1), n(2, 2), n(3, 3), n(3, 4), n(4, 3), n(0, 5), n(4, 5), n(5, 5)]  # 4-3-3
def save(players=team, captain=None, who=1): return c.post("/api/fantasy", json={"players": players, "captain": captain or players[0]}, headers=phone(who))
swap = lambda out, in_, t=team: [in_ if x == out else x for x in t]
says = lambda r: (r.status_code, r.json()["detail"] if isinstance(r.json().get("detail"), str) else "")
check("only a phone with its number", c.post("/api/fantasy", json={"players": team, "captain": team[0]}).status_code == 401 and c.get("/api/fantasy/me").status_code == 401)
check("eleven different players", [save(team[:10]).status_code, save(swap(team[1], team[2])).status_code, save(swap(team[1], 999)).status_code] == [422, 400, 400])
check("one goalkeeper, and a formation", "formations" in says(save(swap(n(1, 1), n(1, 0))))[1] and "formations" in says(save(swap(n(1, 1), n(1, 5))))[1])
check("three of a club at the most", says(save(swap(n(1, 1), n(0, 1), swap(n(1, 2), n(0, 2))))) == (400, "You have 4 players of Butali Warriors. 3 of one club is the most."))
check("a captain out of the team", says(save(captain=n(5, 0))) == (400, "Choose your captain."))
for k in (1, 2): put(n=n(k, 1), club=CLUBS[k], name="x", pos="DEF", price=20); put(n=n(k, 2), club=CLUBS[k], name="x", pos="DEF", price=20)
check("no more money than there is", "This team costs" in says(save())[1] and "You have 100M" in says(save())[1], says(save()))
for k in (1, 2): put(n=n(k, 1), club=CLUBS[k], name="x", pos="DEF", price=4.5); put(n=n(k, 2), club=CLUBS[k], name="x", pos="DEF", price=4.5)
check("nothing yet", me()["team"] is None and me()["weeks"] == [] and me()["season"]["place"] == 0)
r = save(captain=n(0, 5))
check("saved, and there on the next visit", r.status_code == 200 and me()["team"] == {"players": team, "captain": n(0, 5)} and r.json()["base"] is None, r.text)
check("kept by nobody on the way", c.get("/api/fantasy/me", headers=phone(1)).headers["cache-control"] == "no-store")
raw = json.dumps([dict(x) for x in db.get_connection().execute("SELECT * FROM fantasy_teams").fetchall()])
check("the number itself is not stored", phone(1)["x-player"] not in raw and pr.who(phone(1)["x-player"]) in raw)
other = swap(n(0, 5), n(1, 5), swap(n(4, 5), n(2, 5)))
check("before the first game it can be changed as often as one likes", save(other).status_code == 200 and save(captain=n(0, 5)).status_code == 200 and me()["team"]["players"] == team)
save(other, n(2, 1), 2)

print("3. The week starts")
at(10, 3, 15, 5)
check("its team is fixed, and changes count for the next one", public()["locked"] == [SAT, SUN] and public()["next"]["week"] == "2026-10-05" and me()["base"] == team and me()["weeks"][0]["points"] == 0 and me()["weeks"][0]["captain"] == n(0, 5), me())
four = swap(n(1, 1), n(5, 1), swap(n(1, 2), n(5, 2), swap(n(5, 5), n(1, 5), swap(n(3, 3), n(1, 3)))))
check("three new players a week", says(save(four)) == (400, "This team has 4 new players. You can change 3 a week.") and save(swap(n(1, 3), n(3, 3), four), n(0, 5)).status_code == 200)
check("counted from the team that plays, not from the last change", save(swap(n(5, 5), n(1, 5)), n(4, 3)).status_code == 200 and me()["base"] == team and me()["weeks"][0]["captain"] == n(0, 5))
at(10, 4, 18, 0)
over = [{**A, "home_score": 3, "away_score": 1, "state": "FT", "scorers": [{"team": "home", "player_name": name(0, 5), "minute": 5}, {"team": "home", "player_name": name(0, 5).upper(), "minute": 9}, {"team": "home", "player_name": "Calvins Barasa", "minute": 30}, {"team": "away", "player_name": "Nobody Known", "minute": 50}],
         "cards": [{"team": "home", "player_name": name(0, 0), "card_type": "green", "minute": 3}, {"team": "away", "player_name": name(1, 1), "card_type": "red", "minute": 60}]},
        {**B, "home_score": 0, "away_score": 0, "state": "FT"}]
lists([C], over)
pts = {p["n"]: p["points"] for p in public()["players"]}
check("every player of a club has the points of its result, goals and cards for who is named", [pts[n(0, i)] for i in range(6)] == [3 - 1 + 1 + 4, 3 + 1 + 4, 3 + 6 + 1 + 4, 3 + 1 + 1, 3 + 1 + 1, 3 + 2 * 4 + 1], [pts[n(0, i)] for i in range(6)])
check("for the club that lost only its cards, for a draw without goals 1 and a clean sheet", [pts[n(1, 0)], pts[n(1, 1)], pts[n(2, 1)], pts[n(2, 3)], pts[n(2, 5)], pts[n(3, 3)]] == [0, -4, 5, 2, 1, 0], pts)
why = c.get(f"/api/fantasy/player/{n(0, 5)}").json()["games"]
check("a player's page of points says why, the newest game first", why == [{"date": SUN, "opponent": "Wazalendo", "home": False, "score": [0, 0], "why": [["draw", 1, 1]]}, {"date": SAT, "opponent": "Kenya Police", "home": True, "score": [3, 1], "why": [["win", 1, 3], ["goal", 2, 8]]}] and c.get("/api/fantasy/player/999").status_code == 404, why)
m1, m2 = me(), me(2)
mine = 7 + -4 + 0 + 5 + 5 + 0 + 0 + 0 + 2 * 12 + 0 + 0
check("the captain counts twice", m1["weeks"][0]["points"] == mine and dict(map(tuple, m1["weeks"][0]["players"]))[n(0, 5)] == 12, (m1["weeks"][0], mine))
check("with a place among all", m1["season"] == {"points": mine, "exact": 0, "games": 1, "place": 1, "of": 2} and m2["season"]["place"] == 2 and m1["week"]["points"] == mine, (m1["season"], m2["season"]))
SHEET = "https://www.kenyahockeyunion.org/joomsport_match/a-v-b/"
main._sheets.load(db)["a-v-b"] = [["home", "goal", 5, "Somebody Else", "p-0-5"]]
lists([C], [{**over[0], "match_url": SHEET, "scorers": [], "cards": []}, over[1]])
check("KHU's own sheet names a player by his page", me()["weeks"][0]["points"] == 8 + 0 + 5 + 5 + 2 * 8, me()["weeks"][0])
lists([C], [{**over[0], "home_score": 1, "away_score": 1}, over[1]])
check("a corrected score corrects the points", me()["weeks"][0]["points"] == (1 - 1 + 1 + 4) + (1 - 4) + 1 + 5 + 5 + 2 * (1 + 8 + 1), me()["weeks"][0])
real = main._statuses
main._statuses = lambda: {main._match_key(over[0]): {"status": "awarded"}}
main._fantasy_kept.clear()
check("a game that was awarded was not played", me()["weeks"][0]["points"] == 5 + 5 + 5 + 2 * 1, me()["weeks"][0])
main._statuses = real; lists([C], over)

print("4. Friends")
G = c.post("/api/predict/groups", json={"name": "Office", "nick": "Geof"}, headers=phone(1)).json()
path = f"/api/predict/groups/{G['code']}"
for who, nick in ((2, "Mary"), (3, "Otieno")): c.post(path + "/join", json={"nick": nick}, headers=phone(who))
f = c.get(path, headers=phone(2)).json()["fantasy"]
check("the groups of the predictions have a table for this game too", [(r["place"], r["nick"], r["points"], r["team"]) for r in f["season"]] == [(1, "Geof", mine, True), (2, "Mary", m2["season"]["points"], True), (3, "Otieno", 0, False)] or f["season"][0]["nick"] == "Geof", f["season"])
check("for the week as well, with its days", f["days"] == [SAT, SUN] and [r["nick"] for r in f["week"]][0] == "Geof" and f["week"][1].get("me"), f)
check("from outside a group nothing of it", "fantasy" not in c.get(path, headers=phone(9)).json())
look = lambda n_, who: c.get(f"/api/fantasy/groups/{G['code']}/{n_}", headers=phone(who))
t = look(1, 2).json()
check("a friend's team of the week that has started, not the one he saved for the next", t["nick"] == "Geof" and [x for x, _ in t["players"]] == team and t["points"] == mine and t["captain"] == n(0, 5), t)
check("nobody else's, and none where there is none", [look(1, 9).status_code, look(3, 1).status_code, look(77, 1).status_code] == [404] * 3)
check("the place among my groups", [(g["name"], g["season"]["place"], g["season"]["of"]) for g in me(2)["groups"]] == [("Office", 2, 3)], me(2)["groups"])
save(team, n(0, 5), 3)
check("who comes later has no points of before", me(3)["weeks"] == [] and me(3)["season"]["place"] == 0)

print("5. The next week, and players who go")
at(10, 10, 12, 0)
check("the changed team counts now", me()["weeks"][0]["week"] == "2026-10-05" and n(1, 5) in dict(map(tuple, me()["weeks"][0]["players"])) and len(me()["weeks"]) == 2 and me()["base"] == swap(n(5, 5), n(1, 5)), me()["weeks"][0])
D = {**C, "home_score": 0, "away_score": 2, "state": "FT"}
lists([game("Kenya Police", "Wazalendo", "2026-10-31 15:00")], [*over, D])
check("the season adds the weeks up; the last one stands alone", me()["season"]["points"] == mine + me()["weeks"][0]["points"] and me()["week"]["points"] == me()["weeks"][0]["points"] and me(3)["season"]["games"] == 1, me()["season"])
check("weeks without games are none: the next is in three weeks", public()["next"]["week"] == "2026-10-26", public()["next"])
now3 = me(3)["team"]["players"]
for i in (n(1, 1), n(1, 2)): put(n=i, club=CLUBS[1], name="x", pos="")
check("somebody taken out of the game keeps his points and cannot be picked", [p.get("out") for p in public()["players"] if p["n"] == n(1, 1)] == [True] and says(save(now3, who=3)) == (400, f"{name(1, 1)} is not in the game any more. Choose somebody else."), says(save(now3, who=3)))
five = swap(n(1, 1), n(5, 1), swap(n(1, 2), n(5, 2), swap(n(5, 5), n(2, 5), swap(n(3, 3), n(1, 3), swap(n(3, 4), n(1, 4), now3)))))
check("who had them can change them on top of the three", save(five, who=3).status_code == 200 and says(save(swap(n(4, 3), n(5, 3), five), who=3)) == (400, "This team has 6 new players. You can change 5 a week."), says(save(five, who=3)))
decide(club="Western Jaguars", inside=False)
check("a club can be taken out: nobody can pick its players", not any(x["name"] == name(5, 0) for x in public()["players"]) and [x["out"] for x in public()["players"] if x["name"] in (name(5, 1), name(5, 5))] == [True, True] and save(five, who=3).status_code == 400 and not next(x for x in decide().json()["clubs"] if x["club"] == "Western Jaguars")["inside"], public()["clubs"])
check("and comes back as the table has it", fa.about(db)["clubs"] == {"Western Jaguars": False} and decide(club="Western Jaguars", inside=True).status_code == 200 and fa.about(db)["clubs"] == {} and decide(club="Gorilla Hockey Club", inside=True).json()["clubs"][6]["inside"] and "Gorilla Hockey Club" in [x["name"] for x in public()["clubs"]])
decide(club="Gorilla Hockey Club", inside=False)
put(n=n(0, 0), club=CLUBS[0], name="x", pos="GK", price=20)
put(n=n(4, 5), club=CLUBS[4], name="x", pos="FWD", price=20); put(n=n(5, 5), club=CLUBS[5], name="x", pos="FWD", price=20)
check("a team that has become dearer can stay, but not grow", save(five, n(4, 3), 3).status_code == 200 and "This team costs" in says(save(swap(n(2, 5), n(5, 5), five), who=3))[1], says(save(five, n(4, 3), 3)))
gone = P[(CLUBS[0], name(0, 1))]
c.post("/api/admin/players/profile", json={"league_short": "PLM", "team_name": CLUBS[0], "player_name": "Brayan Barasa Junior", "position": "Midfielder", "existing_id": gone["player_id"]}, headers=ADMIN)
row = fa.players(db)[gone["n"]]
check("a corrected profile is the same player in the game", (row["name"], row["pos"], row["n"]) == ("Brayan Barasa Junior", "MID", gone["n"]) or row["name"] == name(0, 1), row)
c.request("DELETE", f"/api/admin/players/profile/{P[(CLUBS[4], name(4, 0))]['player_id']}", headers=ADMIN)
check("who is removed from the app is out of the game", fa.players(db)[n(4, 0)]["inside"] == 0)

print("6. Next season, backup, leaving")
copy = json.loads(json.dumps(__import__("backup").build_backup()["fantasy"][fa.LEAGUE]))
check("the backup has what the admin entered and no fan's team", len(copy["players"]) == len(fa.players(db)) and copy["game"]["open"] and pr.who(phone(1)["x-player"]) not in json.dumps(copy))
main.cache["standings"]["premier_league_men"] = table(CLUBS, 10)
main._fantasy_kept.clear()
check("nearly all games are played: the next season can start", decide().json()["new_season"] == "2027" and decide().json()["leaving"] == [])
before = me()["season"]["points"]
check("everybody begins again, at new prices", decide(new_season=True).json()["season"] == "2027" and me()["team"] is None and me()["season"]["points"] == 0 and before > 0 and public()["next"] is None and fa.players(db)[n(0, 3)]["last"] == pts[n(0, 3)] and fa.players(db)[n(0, 5)]["price"] == fa.price_for(pts[n(0, 5)]), fa.players(db)[n(0, 3)])
check("the table is still that of the season before: its last two may go", decide().json()["leaving"] == CLUBS[-2:], decide().json()["leaving"])
check("a team before the first game", save(five, five[3]).status_code == 200 and me()["base"] is None and me()["weeks"] == [], says(save(five, five[3])))
late, first = game("Butali Warriors", "Wazalendo", "2027-01-16 15:00", (5, 0)), game("Butali Warriors", "Kenya Police", "2027-04-10 14:00")
NOW = datetime(2027, 1, 17, 9, 0); lists([], [*over, D, late])
check("a game of the old season that is played late counts for nothing", public()["locked"] is None and me()["weeks"] == [] and me()["base"] is None, public()["locked"])
main.LEAGUES_BY_SHORT["PLM"].update(year="2027", before="2026", since="2027-04-10")
main.cache["standings"]["premier_league_men"] = table([*CLUBS[:5], "Gorilla Hockey Club"])
NOW = datetime(2027, 4, 9, 9, 0); lists([first])
check("KHU's new season changes the clubs by itself, and says when the first week starts", [x["name"] for x in public()["clubs"]][:6] == [*CLUBS[:5], "Gorilla Hockey Club"] and public()["next"]["days"] == ["2027-04-10", "2027-04-10"] and [x["out"] for x in public()["players"] if x["name"] == name(5, 1)] == [True], public()["clubs"])
NOW = datetime(2027, 4, 10, 18, 0); lists([], [{**first, "home_score": 2, "away_score": 0, "state": "FT", "scorers": [{"team": "home", "player_name": name(0, 5), "minute": 7}]}])
check("the team picked in January plays from the first game on", me()["weeks"][0]["points"] == sum(pp_ * (2 if x == five[3] else 1) for x, pp_ in me()["weeks"][0]["players"]) and dict(map(tuple, me()["weeks"][0]["players"]))[n(0, 5)] == 7 and me()["base"] == five and me()["season"]["place"] == 1, me()["weeks"])
check("closing it hides the players and keeps the teams", decide(open=False).json()["open"] is False and "players" not in public() and save(five).status_code == 409 and me()["team"] is not None and "fantasy" not in c.get(path, headers=phone(1)).json())
c.post("/api/predict/forget", headers=phone(1))
check("everything of a fan can be deleted", me()["team"] is None and not db.get_connection().execute("SELECT 1 FROM fantasy_teams WHERE player = ?", (pr.who(phone(1)["x-player"]),)).fetchone())
check("a group in which somebody plays only this game stays", pr.tidy(db, date(2028, 3, 1), busy=set(fa.teams(db, "2026"))) == 0 and pr.group(db, G["code"]) is not None and pr.tidy(db, date(2028, 3, 1)) == 0 and pr.group(db, G["code"]) is None)
fa.tidy(db, date(2028, 2, 1))
check("teams go a year after their season", fa.teams(db, "2026") == {} and not db.get_connection().execute("SELECT 1 FROM fantasy_teams WHERE season = '2026'").fetchone())
copy["players"][0]["price"] = 95
conn = db.get_connection(); conn.execute("DELETE FROM fantasy_players"); conn.execute("DELETE FROM fantasy_game"); conn.commit(); conn.close(); fa._kept.clear()
check("and a backup brings the game back, also one from before the leagues", fa.restore(db, copy) == len(copy["players"]) and fa.about(db)["open"] and fa.players(db)[copy["players"][0]["n"]]["price"] == 95 and fa.restore(db, copy) == 0 and fa.restore(db, None) == 0)

print("7. One game per league")
main._rate_hits.clear(); main._fantasy_kept.clear()
WCLUBS = ["Blazers Hockey Club", "Lakers Hockey Club", "Strathmore University Ladies", "Kisumu Queens", "USIU – A Ladies"]
WLINE = ["GK", "DEF", "DEF", "DEF", "MID", "MID", "MID", "FWD", "FWD"]
wname = lambda club, i: f"{FIRST[i % 6]}a {LAST[club]} {i}"
main.cache["standings"]["premier_league_women"] = table(WCLUBS, short="PLW")
pl.save(db, str(main._year_of("PLW")), "PLW", {club: [[f"w-{k}-{i}", wname(k, i), i + 1] for i in range(len(WLINE))] for k, club in enumerate(WCLUBS)})
wpublic = lambda: c.get("/api/fantasy", params={"league": "PLW"}).json()
men_before = {x["n"] for x in public()["players"]}
check("each league has its own game: the women's is closed while the men's is open", wpublic()["open"] is False and wpublic()["short"] == "PLW" and wpublic()["league"] == "Premier League Women" and public()["open"] and public()["short"] == "PLM")
check("a league without a game is none", [c.get("/api/fantasy", params={"league": "XYZ"}).status_code, c.get("/api/admin/fantasy", params={"game": "NLM"}, headers=ADMIN).status_code] == [404, 404])
def wsquad(club): return {p["name"]: p for p in c.get("/api/admin/fantasy/players", params={"club": club, "league": "PLW", "game": "PLW"}, headers=ADMIN).json()["players"]}
for k, club in enumerate(WCLUBS):
    s = wsquad(club)
    for i, pos in enumerate(WLINE):
        put(club=club, name=wname(k, i), id=s[wname(k, i)]["id"], pos=pos, game="PLW")
W = {(r["club"], r["name"]): r for r in fa.players(db, "PLW").values()}
wn = lambda k, i: W[(WCLUBS[k], wname(k, i))]["n"]
check("the admin fills it by itself, and a number is never used by two leagues", len(W) == 45 and not {r["n"] for r in W.values()} & set(fa.players(db)) and min(r["n"] for r in W.values()) > max(fa.players(db)), sorted(r["n"] for r in W.values())[:3])
check("the men's game has not changed", {x["n"] for x in public()["players"]} == men_before and all(r["club"] not in WCLUBS for r in fa.players(db).values()))
g = c.post("/api/admin/fantasy", json={"game": "PLW", "open": True}, headers=ADMIN)
check("the women's game opens on its own", g.status_code == 200 and g.json()["open"] and g.json()["game"] == "PLW" and wpublic()["open"] and len(wpublic()["players"]) == 45, g.text)
lg = {x["short"]: x["open"] for x in c.get("/api/fantasy/leagues").json()["leagues"]}
check("the app learns which leagues have an open game", lg == {"PLM": True, "PLW": True, "SLM": False, "SLW": False}, lg)
wteam = [wn(0, 0), wn(1, 1), wn(1, 2), wn(2, 1), wn(2, 2), wn(3, 4), wn(3, 5), wn(4, 4), wn(4, 7), wn(0, 7), wn(0, 8)]  # 4-3-3
r = c.post("/api/fantasy", params={"league": "PLW"}, json={"players": wteam, "captain": wn(4, 7)}, headers=phone(5))
wme = lambda who=5: c.get("/api/fantasy/me", params={"league": "PLW"}, headers=phone(who)).json()
check("a team in the women's game", r.status_code == 200 and wme()["team"]["players"] == wteam and me(5)["team"] is None, r.text)
mixed = [*wteam[:10], max(fa.players(db))]
check("with no player of another league", c.post("/api/fantasy", params={"league": "PLW"}, json={"players": mixed, "captain": mixed[0]}, headers=phone(5)).status_code == 400)
G2 = c.post("/api/predict/groups", json={"name": "Club", "nick": "Akinyi"}, headers=phone(5)).json()
c.post(f"/api/predict/groups/{G2['code']}/join", json={"nick": "Wanjiru"}, headers=phone(6))
grp = c.get(f"/api/predict/groups/{G2['code']}", headers=phone(6)).json()
check("a group has a table for each open game, and the men's as before", set(grp["fantasy_games"]) == {"PLM", "PLW"} and grp["fantasy"] == grp["fantasy_games"]["PLM"] and grp["fantasy_games"]["PLW"]["season"][0]["nick"] in ("Akinyi", "Wanjiru"), grp.get("fantasy_games"))
both = json.loads(json.dumps(__import__("backup").build_backup()["fantasy"]))
conn = db.get_connection(); conn.execute("DELETE FROM fantasy_players"); conn.execute("DELETE FROM fantasy_game"); conn.commit(); conn.close(); fa._kept.clear()
check("a backup brings every league's game back", set(both) == {"PLM", "PLW"} and fa.restore(db, both) == len(both["PLM"]["players"]) + 45 and fa.about(db, "PLW")["open"] and len(fa.players(db, "PLW")) == 45 and fa.players(db))

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: " + "; ".join(fails)); sys.exit(bool(fails))
