"""Pages the clubs keep themselves: a key for one club, nothing shown before the admin has looked, words that are only words, photos that are only photos."""
import base64, io, json, logging, os, sys, tempfile
from datetime import datetime, timedelta
logging.disable(logging.CRITICAL)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import push
push.DB_PATH = db.DB_PATH
import main
import club_pages as cp
import playerprofiles as pp
from PIL import Image
from fastapi.testclient import TestClient

db.init_db(); push.init_push_table()
main.scheduler.pause()
limit, main._rate_limit = main._rate_limit, lambda *a, **k: None
c, fails = TestClient(main.app), []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ->  {str(why)[:500]}" if why and not ok else ""))
    if not ok: fails.append(label)

NOW = datetime(2027, 1, 24, 13, 0)  # Kenya's time, a Sunday with a game at 15:00
main._kenya_time = lambda: NOW
main._ground.clock = lambda: NOW.replace(tzinfo=main._ground.EAT)
row = lambda i, t: {"position": str(i), "team": t, "team_url": f"https://www.kenyahockeyunion.org/joomsport_team/{t.lower().replace(' ', '-')}/", "team_logo_url": "", **{k: "3" for k in ("played", "won", "drawn", "lost", "goals_for", "goals_against", "goal_diff", "points")}}
main.cache["standings"].clear()
main.cache["standings"]["premier_league_women"] = {"league": "Premier League Women", "short": "PLW", "season": "2026", "gender": "women", "standings": [row(1, "Riverside Ladies"), row(2, "Lakers Hockey Club")]}
main.cache["standings"]["national_league_men_ez"] = {"league": "National League Men - Eastern Zone", "short": "NLM-EZ", "season": "2026", "gender": "men", "standings": [row(1, "Gorillas"), row(2, "Black Tigers")]}
game = {"home_team": "Gorillas", "away_team": "Black Tigers", "date": "2027-01-24 15:00", "venue": "Utalii Sports Club", "league": "National League Men - Eastern Zone", "league_short": "NLM-EZ", "home_score": None, "away_score": None, "match_url": ""}
main.cache["fixtures_results"] = {"live": [], "results": [], "fixtures": [game, {**game, "home_team": "Black Tigers", "away_team": "Gorillas", "date": "2027-01-31 15:00"}]}
for n, (name, jersey) in enumerate([("Akinyi Odhiambo", 7), ("Beatrice Wanjiru", 9), ("Cherono Diana", None)]):
    pp.add_from_source("PLW", "Riverside Ladies", name, jersey)
ADMIN = {"x-admin-token": "tok-123"}
def clubs(): return c.get("/api/admin/clubs", headers=ADMIN).json()
S = next(x for x in clubs()["clubs"] if x["name"].startswith("Riverside"))["id"]
G = next(x for x in clubs()["clubs"] if x["name"] == "Gorillas")["id"]
key = c.post("/api/admin/clubs/link", json={"club": S}, headers=ADMIN).json()["token"]
K = {"x-club-key": key}
desk = lambda h=None: c.get("/api/club", headers=h or K).json()
team = lambda: c.get("/api/team", params={"name": "Riverside Ladies", "league": "PLW"}).json()
send = lambda what, body, h=None: c.post(f"/api/club/{what}", json=body, headers=h or K)
answer = lambda part, ok=True, why="", club=S: c.post("/api/admin/clubs/answer", json={"club": club, "part": part, "ok": ok, "why": why}, headers=ADMIN)

print("1. The key")
d = desk()
check("opens the page of its club, with this season's players", d["club"]["name"] == "Riverside Ladies" and sorted((p["name"], p["jersey"]) for p in d["players"]) == [("Akinyi Odhiambo", 7), ("Beatrice Wanjiru", 9), ("Cherono Diana", None)], d)
stored = json.dumps([dict(r) for r in db.get_connection().execute("SELECT * FROM club_pages").fetchall()])
check("the server keeps its fingerprint only, and tells it to nobody again", key not in stored and key not in json.dumps(clubs()) and key not in json.dumps(d) and "link" not in d)
check("without it, with a wrong one, or in the address: nothing", [c.get("/api/club", headers=h).status_code for h in ({}, {"x-club-key": "x" * 24}, {"x-club-key": "'; --"})] == [401] * 3 and c.get(f"/api/club?x-club-key={key}").status_code == 401)
check("answers with a key are not kept anywhere", c.get("/api/club", headers=K).headers["cache-control"] == "no-store")
new = c.post("/api/admin/clubs/link", json={"club": S}, headers=ADMIN).json()["token"]
check("a new key ends the old one", c.get("/api/club", headers=K).status_code == 401 and c.get("/api/club", headers={"x-club-key": new}).status_code == 200)
K = {"x-club-key": new}
check("only the admin gives, takes back and decides", [c.get("/api/admin/clubs", headers=K).status_code] + [c.post(f"/api/admin/clubs/{p}", json={"club": S, "part": "info", "ok": True}, headers=K).status_code for p in ("link", "stop", "rights", "answer")] == [401] * 5)
check("a club that is in no table gets no key", c.post("/api/admin/clubs/link", json={"club": "0" * 12}, headers=ADMIN).status_code == 404)

print("2. The words")
INFO = {"about": "Strathmore ladies play in the Premier League.\n\nWe train all year.", "founded": "1993", "training": [{"days": [3, 1], "from": "17:00", "to": "19:00", "place": "Strathmore Sports Complex"}, {"days": [], "from": "", "to": "", "place": ""}],
        "join": True, "join_text": "Women of all levels", "people": [{"role": "Coach", "name": "Meshack Senge"}, {"role": "King", "name": "Somebody"}, {"role": "Captain", "name": " "}], "phone": "0712 345 678", "whatsapp": True, "email": "ladies@example.org",
        "links": {"instagram": "@strathmorehockey", "facebook": "https://m.facebook.com/strathmorehockey?ref=share&x=1", "tiktok": "strathmore.hockey", "x": "https://twitter.com/SUhockey", "youtube": "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv", "website": "strathmore.edu/hockey", "myspace": "x"}}
r = send("info", INFO)
check("taken, and waiting", r.status_code == 200 and "info" in r.json()["wait"] and r.json()["live"] == {}, r.text)
check("nobody sees it before the admin has looked at it", team()["club"] == {} and team()["club_has_key"] is True, team()["club"])
w = clubs()["waiting"]
check("the admin sees what is new", len(w) == 1 and w[0]["items"][0]["title"] == "About the club" and w[0]["items"][0]["was"] == {} and w[0]["items"][0]["now"]["founded"] == 1993, w)
answer("info"); t = team()["club"]
check("taken: on the club's page, put in order", t["about"] == "Strathmore ladies play in the Premier League.\nWe train all year." and t["phone"] == "+254712345678" and t["whatsapp"] is True and t["people"] == [{"role": "Coach", "name": "Meshack Senge"}, {"role": "Coach", "name": "Somebody"}], t)
check("links lead to the network they are for, without what a shared address adds", t["links"] == {"instagram": "https://www.instagram.com/strathmorehockey/", "facebook": "https://m.facebook.com/strathmorehockey", "tiktok": "https://www.tiktok.com/@strathmore.hockey", "x": "https://twitter.com/SUhockey", "youtube": "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv", "website": "https://strathmore.edu/hockey"}, t["links"])
check("training with the way there, when we know the ground", t["training"][0]["days"] == [1, 3] and "maps" in t["training"][0]["ground"]["url"] and len(t["training"]) == 1, t["training"])
bad = [("about", "x" * 601), ("about", "See https://spam.example"), ("about", "win at bets.com now"), ("founded", "1700"), ("founded", "2028"), ("founded", "abc"), ("phone", "12345"), ("phone", "call me"), ("email", "no@at@x.y"), ("email", "a b@c.de"),
       ("training", [{"days": [], "from": "17:00"}]), ("training", [{"days": [1], "from": "5pm"}]), ("training", [{"days": [1], "from": "", "to": "19:00"}]),
       ("links", {"instagram": "https://evil.example/instagram.com"}), ("links", {"facebook": "https://facebook.com.evil.example/x"}), ("links", {"website": "javascript:alert(1)"}), ("links", {"website": "http://user:pass@x.co.ke"}), ("links", {"website": "http://127.0.0.1/"}),
       ("links", {"website": "http://localhost:8000"}), ("links", {"tiktok": 'x"onclick="a'}), ("links", {"youtube": "https://youtu.be"})]
got = [(k, str(v)[:40], send("info", {**INFO, k: v}).status_code) for k, v in bad]
check("what does not look right is said to the club, and nothing of it is kept", all(x[2] == 422 for x in got) and "info" not in desk()["wait"], [x for x in got if x[2] != 422])
check("looking for players needs a way to reach the club", "reach" in send("info", {"join": True}).json()["detail"])
send("info", {**INFO, "about": "<script>alert(1)</script> <b>Bold</b>\x00"}); answer("info")
check("no markup goes on", "<" not in json.dumps(team()["club"]["about"]) and "script" in team()["club"]["about"], team()["club"]["about"])
check("numbers of other countries only with their +", cp._phone("+256 772 123456") == "+256772123456" and cp._phone("+254 1 12345678") == "+254112345678" and cp._phone("254712345678") == "+254712345678")
send("info", {"about": "Only this."}); answer("info", False, "Say a little more, please."); d = desk()
check("not taken: the club reads why, and what everybody sees stays", d["said"] == {"info": "Say a little more, please."} and d["wait"] == {} and team()["club"]["founded"] == 1993, d["said"])
send("info", {"about": "Only this. Now more."}); check("until it sends something new", desk()["said"] == {}); answer("info")
check("a field left empty is gone", set(team()["club"]) == {"about"}, team()["club"])
check("days in words", [cp.days_of(x) for x in ([1, 3], [0, 1, 2, 3, 4], [5], [0, 2, 4])] == ["Tuesday and Thursday", "Monday to Friday", "Saturday", "Monday, Wednesday and Friday"] and cp.training_in_words({"days": [5], "from": "09:00", "to": "", "place": ""}) == "Saturday, 09:00")

print("3. The players")
P = {p["name"].split()[0]: p["id"] for p in desk()["players"]}
r = send("numbers", {"players": {P["Akinyi"]: {"jersey": 9, "position": "Forward"}, P["Beatrice"]: {"jersey": 7, "position": ""}, P["Cherono"]: {"jersey": None, "position": ""}, "f" * 12: {"jersey": 1}}, "captain": P["Akinyi"]})
check("only what is new waits", r.json()["wait"]["numbers"]["is"] == {"players": {P["Akinyi"]: {"jersey": 9, "position": "Forward"}, P["Beatrice"]: {"jersey": 7, "position": ""}}, "captain": P["Akinyi"]}, r.text)
i = clubs()["waiting"][0]["items"][0]
check("the admin sees it by name", i["players"][0] == {"name": "Akinyi Odhiambo", "was": {"jersey": 7, "position": ""}, "now": {"jersey": 9, "position": "Forward"}} and i["captain"] == "Akinyi Odhiambo", i)
r = answer("numbers"); sq = {p["player_name"]: p for p in team()["squad"]}
check("two players can swap their numbers", r.status_code == 200 and (sq["Akinyi Odhiambo"]["jersey"], sq["Beatrice Wanjiru"]["jersey"], sq["Akinyi Odhiambo"]["position"], sq["Akinyi Odhiambo"]["captain"]) == (9, 7, "Forward", True), sq)
check("a number twice, one over 99, or a position nobody plays is refused", [send("numbers", {"players": {P["Cherono"]: x}}).status_code for x in ({"jersey": 9}, {"jersey": 100}, {"jersey": True}, {"jersey": "7"}, {"jersey": 5, "position": "Striker"})] == [422] * 5)
check("and nothing new is said so", send("numbers", {"players": {P["Akinyi"]: {"jersey": 9, "position": "Forward"}}}).json()["detail"] == "Nothing was changed.")
send("numbers", {"players": {P["Cherono"]: {"jersey": 4, "position": "Defender"}}}); pp.save_profile("PLW", "Riverside Ladies", "Newcomer Name", 4, "", "", False, "")
check("a number that somebody else got in the meantime is not given twice", answer("numbers").status_code == 409 and "Newcomer" in answer("numbers").json()["detail"]); answer("numbers", False)
pp.save_profile("PLW", "Riverside Ladies", "Gone Lastyear", 11, "", "", False, ""); here, main._squads_with_records = main._squads_with_records, lambda *a: tuple([x for x in part if x[0]["player_name"] != "Gone Lastyear"] for part in here(*a))
send("numbers", {"players": {P["Cherono"]: {"jersey": 11, "position": ""}}})
check("the number of a player who has left is free", answer("numbers").status_code == 200 and {p["player_name"]: p["jersey"] for p in team()["squad"]}["Cherono Diana"] == 11 and pp.load_profiles()[pp.player_id("PLW", "Riverside Ladies", "Gone Lastyear")]["jersey"] is None)
main._squads_with_records = here
pp.add_from_source("PLW", "Riverside Ladies", "Akinyi Odhiambo", 7)
check("KHU's own list does not overrule the club", {p["player_name"]: p["jersey"] for p in team()["squad"]}["Akinyi Odhiambo"] == 9)
rows = {r["player_name"]: r["updated_by"] for r in pp.export_all()}
check("who gave what is on record: a player the admin added stays the admin's", rows["Akinyi Odhiambo"] == "club" and rows["Newcomer Name"] == "" and P["Akinyi"] in pp.completed_by_club(), rows)

r = send("numbers", {"players": {}, "add": [{"name": "Faith Muthoni", "jersey": 21, "position": "Goalkeeper"}, {"name": "", "jersey": 3}, {"name": "Grace O'Neil-Otieno", "jersey": None, "position": ""}]})
check("a club adds players whom KHU does not list", [p["name"] for p in r.json()["wait"]["numbers"]["is"]["add"]] == ["Faith Muthoni", "Grace O'Neil-Otieno"] and clubs()["waiting"][0]["items"][0]["players"][0] == {"name": "Faith Muthoni", "was": None, "now": {"name": "Faith Muthoni", "jersey": 21, "position": "Goalkeeper"}}, r.text)
check("not before the admin has looked", "Faith Muthoni" not in [p["player_name"] for p in team()["squad"]]); answer("numbers")
F = next((p for p in desk()["players"] if p["name"] == "Faith Muthoni"), {})
check("then they are on the list, for this club to take out again", (F.get("jersey"), F.get("position"), F.get("own")) == (21, "Goalkeeper", True) and not next(p for p in desk()["players"] if p["id"] == P["Akinyi"])["own"], F)
check("no single name, no number or sign for a name, nobody twice, no number twice", [send("numbers", {"add": x}).status_code for x in ([{"name": "Faith"}], [{"name": "Player 1"}], [{"name": "<b> x"}], [{"name": "faith muthoni"}], [{"name": "New One"}, {"name": "New One"}], [{"name": "New One", "jersey": 21}], [{"name": f"Some Body{'abcdefghij'[n % 10]}{'abcdefghij'[n // 10]}"} for n in range(41)])] == [422] * 7)
send("numbers", {"players": {F["id"]: {"jersey": 22, "position": "Goalkeeper"}}, "captain": F["id"]}); a, b = send("remove", {"player": P["Akinyi"]}).status_code, send("remove", {"player": F["id"]})
check("KHU's own names stay; one the club added goes at once, with what waited about her", a == 409 and b.status_code == 200 and "Faith Muthoni" not in [p["player_name"] for p in team()["squad"]] and desk()["wait"] == {}, b.text)

print("4. The photos")
def photo(w=1600, h=900, fmt="JPEG", color=(180, 20, 20), exif=False):
    im, f = Image.new("RGB", (w, h), color), io.BytesIO(); extra = {}
    if exif:
        e = Image.Exif(); e[0x010F] = "Secret phone"; e[0x8825] = {1: "S", 2: (1.0, 17.0, 0.0)}; extra = {"exif": e}
    im.save(f, fmt, **extra); return f"data:image/{fmt.lower()};base64," + base64.b64encode(f.getvalue()).decode()
check("only with everybody's yes", "agrees" in send("photo", {"photo": photo()}).json()["detail"])
r = send("photo", {"photo": photo(exif=True), "agreed": True})
check("waits; the club sees it, nobody else does", r.status_code == 200 and "photo" in r.json()["wait"] and "photo" not in team()["club"] and c.get(f"/api/clubs/{S}/photo").status_code == 404 and c.get("/api/club/waiting", params={"part": "photo"}, headers=K).status_code == 200
      and c.get("/api/club/waiting", params={"part": "photo"}).status_code == 401 and c.get(f"/api/admin/clubs/{S}/waiting", params={"part": "photo"}).status_code == 401 and c.get(f"/api/admin/clubs/{S}/waiting", params={"part": "photo"}, headers=ADMIN).status_code == 200, r.text[:200])
answer("photo"); url = team()["club"]["photo"]; r = c.get(url)
im = Image.open(io.BytesIO(r.content))
check("taken: a new picture in the app's shape, without what was hidden in the file", r.headers["content-type"] == "image/webp" and im.size == (1200, 675) and not im.getexif() and b"Secret" not in r.content and "max-age" in r.headers["cache-control"], (im.size, r.headers))
check("the words stay when the photo changes, and the photo when the words do", team()["club"]["about"].startswith("Only") and send("info", {"about": "New words"}) and answer("info") and team()["club"]["photo"] == url)
r = send("photo", {"photo": photo(500, 700, "PNG"), "agreed": True, "player": P["Akinyi"]}); answer(f"photo:{P['Akinyi']}")
a = next(p for p in team()["squad"] if p["player_name"].startswith("Akinyi")); r = c.get(f"/api/players/{a['player_id']}/photo")
check("a player's photo goes on the player's page", a["has_photo"] and Image.open(io.BytesIO(r.content)).size == (400, 400) and a["jersey"] == 9, a)
svg = "data:image/svg+xml;base64," + base64.b64encode(b"<svg onload='x'/>").decode(); html = "data:image/png;base64," + base64.b64encode(b"<html><script>1</script>").decode()
check("no file that only says it is a photo, no other kind, none that is tiny", [send("photo", {"photo": x, "agreed": True}).status_code for x in (svg, html, "https://example.org/x.png", photo(300, 200), photo()[:-200] + "!!")] == [422] * 5)
main_pixels, cp.MAX_PIXELS = cp.MAX_PIXELS, 1000 * 1000
check("none that would fill the memory when it is opened", send("photo", {"photo": photo(1200, 900), "agreed": True}).status_code == 422); cp.MAX_PIXELS = main_pixels
check("nobody can put a photo on a player of another club", send("photo", {"photo": photo(), "agreed": True, "player": "a" * 12}).status_code == 404)
r = send("photo", {"player": P["Akinyi"]}); s2 = send("photo", {})
check("a photo is taken off at once, nobody has to agree", not next(p for p in team()["squad"] if p["player_name"].startswith("Akinyi"))["has_photo"] and "photo" not in team()["club"] and c.get(url).status_code == 404, team()["club"])
big = {"photo": "x" * 600_000, "agreed": True}
check("only somebody with a key may send as much as a photo", [c.post("/api/club/photo", json=big, headers=h).status_code for h in ({}, {"x-club-key": "y" * 24}, K)] == [413, 413, 422])

print("5. A club that is trusted, and live scores")
rights = lambda **k: c.post("/api/admin/clubs/rights", json={"club": S, **k}, headers=ADMIN).json()
rights(trusted=True); r = send("info", {"about": "At once"})
check("what a trusted club sends shows at once", r.json()["wait"] == {} and team()["club"]["about"] == "At once" and r.headers.get("x-edge-refresh") == "1", r.text)
check("a wrong number is refused there too, and does not stay waiting", send("numbers", {"players": {P["Cherono"]: {"jersey": 9}}}).status_code == 422 and desk()["wait"] == {})
gk = {"x-club-key": c.post("/api/admin/clubs/link", json={"club": G}, headers=ADMIN).json()["token"]}
g = desk(gk)["games"]
check("a club sees its games of the next two weeks, and may not enter scores by itself", len(g) == 2 and [x["can"] for x in g] == [False, False] and c.post("/api/club/score", json={"key": g[0]["key"]}, headers=gk).status_code == 409, g)
c.post("/api/admin/clubs/rights", json={"club": G, "scores": True}, headers=ADMIN); g = desk(gk)["games"]
check("when the admin lets it: on the day of the game only", [x["can"] for x in g] == [True, False] and c.post("/api/club/score", json={"key": g[1]["key"]}, headers=gk).status_code == 409, g)
check("not somebody else's game", desk()["games"] == [] and c.post("/api/club/score", json={"key": g[0]["key"]}, headers=K).status_code == 409)
r = c.post("/api/club/score", json={"key": g[0]["key"]}, headers=gk).json(); gg = c.get("/api/ground", headers={"x-score-key": r["token"]})
check("the link opens that game", gg.status_code == 200 and gg.json()["game"]["home_team"] == "Gorillas", r)
r2 = c.post("/api/club/score", json={"key": g[0]["key"]}, headers=gk)
check("one person for one game: a link that is out is not ended by a club", r2.status_code == 409 and "already" in r2.json()["detail"] and c.get("/api/ground", headers={"x-score-key": r["token"]}).status_code == 200, r2.text)
check("the admin sees whose link it is", next(x for x in c.get("/api/admin/ground", headers=ADMIN).json()["games"] if x["key"] == g[0]["key"])["by"] == "Gorillas")

out = []; push.webpush = lambda **k: out.append((k["subscription_info"]["endpoint"][-1], json.loads(k["data"])))
phone = lambda n: {"endpoint": f"https://fcm.googleapis.com/fcm/send/{n}", "keys": {"p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM", "auth": "tBHItJI5svbpez7KI4CCXg"}}
for n in (1, 2): c.post("/api/push/subscribe", json={**phone(n), "favoriteTeams": [], "follows": {"only": True}})
alert = lambda n, on=True, h=ADMIN: c.post("/api/admin/clubs/alerts", json={"endpoint": phone(n)["endpoint"], "on": on}, headers=h).status_code
check("the admin's phone can hear of it; nobody else's, and none that gets no alerts", [alert(1), alert(2, h=K), alert(3)] == [200, 401, 404])
main._club_told.clear(); send("info", {"about": "Gorillas"}, gk); send("info", {"about": "Gorillas of Nairobi"}, gk); send("info", {"about": "Trusted"})
check("one alert when a club that is not trusted sends something, not one for each thing", [(x[0], x[1]["title"], x[1]["url"]) for x in out] == [("1", "Gorillas sent something", "/admin.html")], out)
main._club_told.clear(); alert(1, False); send("info", {"about": "Gorillas again"}, gk); check("and none once it is switched off", len(out) == 1)
send("info", {"about": "At once"})

print("6. Taken back, kept, brought back")
c.post("/api/admin/clubs/stop", json={"club": S}, headers=ADMIN)
check("a key that was taken back opens nothing, and what the club wrote stays", c.get("/api/club", headers=K).status_code == 401 and team()["club"]["about"] == "At once" and team()["club_has_key"] is False)
saved = cp.export_all(db); cp._kept = {}; conn = db.get_connection(); conn.execute("DELETE FROM club_pages"); conn.execute("DELETE FROM club_photos"); conn.commit(); conn.close()
check("a backup brings the pages back", cp.import_all(db, json.loads(json.dumps(saved)), NOW) == 2 and team()["club"]["about"] == "At once" and cp.import_all(db, saved, NOW) == 0)
check("bad data in a backup does no harm", cp.import_all(db, {"clubs": [1, {"id": "../x"}], "photos": 3}, NOW) == 0 and cp.import_all(db, None, NOW) == 0)
cp._kept = None
check("all of it is there after a restart", team()["club"]["about"] == "At once")
def bang(*a): raise RuntimeError("x")
real, cp.clubs = cp.clubs, bang
check("trouble with it keeps no club's page from opening", team()["club"] == {} and team()["team_name"].startswith("Riverside")); cp.clubs = real
cp.save(db, {**cp.clubs(db)[S], "live": cp.clean_info({**INFO, "about": "Known for <b>pressing</b> & passing."}, 2027)}, NOW)
page = c.get("/api/seo/teams/riverside-ladies").text
check("the page for Google says when they train and that they look for players, without the phone number or e-mail", "Tuesday and Thursday, 17:00 to 19:00, at Strathmore Sports Complex." in page and "Women of all levels" in page and "Founded in 1993" in page and "712345678" not in page and "ladies@example" not in page and '"foundingDate": "1993"' in page.replace('":"', '": "') and "<b>pressing" not in page and "Women of all levels. How" in page, page[page.find("foundingDate") - 200:][:500])
main._rate_limit = limit
check("guessing keys is stopped", 429 in [c.get("/api/club", headers={"x-club-key": f"{n:024d}"}).status_code for n in range(25)])

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: " + "; ".join(fails)); sys.exit(bool(fails))
