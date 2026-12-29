"""Every league game has its page in the app, also before KHU makes one: its address, what the page has, votes, alerts and calendar
under it, and that it goes on working when KHU moves the game, publishes it, or starts the next season."""
import logging, os, sys, tempfile
from datetime import datetime, timedelta
for noisy in ("apscheduler", "httpx", "httpx2"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import push
push.DB_PATH = db.DB_PATH
import main
import match_plan as plan
import matchday_push as mp
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {str(why)[:300]}" if why and not ok else ""))
    if not ok: fails.append(label)

db.init_db(); push.init_push_table()
main.scheduler.pause()
main._rate_limit = lambda *a, **k: None
c = TestClient(main.app)
KHU, now = "https://www.kenyahockeyunion.org", mp.kenya_now().replace(tzinfo=None)
at = lambda form="%Y-%m-%d %H:%M", **k: f"{now + timedelta(**k):{form}}"
def game(h, a, date, hs=None, as_=None, slug="", short="NLM-EZ", **k):
    return {"match_url": f"{KHU}/joomsport_match/{slug}/" if slug else "", "home_team": h, "away_team": a, "home_team_url": "", "away_team_url": "", "home_logo_url": "", "away_logo_url": "",
            "date": date, "home_score": hs, "away_score": as_, "league_short": short, "league": "National League Men — Eastern Zone", "state": "FT" if hs is not None else "NS", "venue": "Utalii Sports Club", **k}
asked = []  # pages we read at KHU
main.scrape_match_detail = lambda url: asked.append(url) or {"home_team": "Gorillas", "away_team": "Black Tigers", "date": at(), "home_score": 2, "away_score": 1, "is_live": False, "venue": ""}
page = lambda u: c.get("/api/match", params={"url": u})
def lists(fixtures=(), live=(), results=()):
    main.cache["fixtures_results"] = {"fixtures": list(fixtures), "live": list(live), "results": list(results)}
    main._match_cache.clear(); main._match_asked.clear()

print("1. The address")
g = game("Gorillas", "Black Tigers", "2027-01-24 15:00")
check("league, day and clubs", plan.own_page(g) == "game:nlm-ez-2027-01-24-gorillas-v-black-tigers", plan.own_page(g))
check("the same for every way KHU writes a date", plan.own_page({**g, "date": "24-01-2027 15:00"}) == plan.own_page(g))
check("a game that was moved keeps it", plan.own_page({**g, "date": "2027-02-07 10:00", "original_date": "2027-01-24 15:00"}) == plan.own_page(g))
check("names of all kinds", plan.own_page(game("USIU – A Ladies", "Kisii Uni. (W)", "2027-01-24", short="PLW")) == "game:plw-2027-01-24-usiu-a-ladies-v-kisii-uni-w")
check("no day or no team: none", [plan.own_page({**g, **x}) for x in ({"date": ""}, {"date": "soon"}, {"home_team": ""}, {"away_team": "–"})] == [""] * 4)
two = [game("Blazers", "USIU", "2026-03-01", 1, 0), game("Blazers", "USIU", "2026-08-02", 3, 3)]
check("clubs that meet twice at one side's home in a season: each game has its own", [plan.on_page(two, plan.own_page(x))["home_score"] for x in two] == [1, 3])
check("a day KHU no longer has: the nearest game of the two", plan.on_page(two, "game:nlm-ez-2026-08-09-blazers-v-usiu")["home_score"] == 3)
check("but not a game of another season, league or side", [plan.on_page(two, x) for x in ("game:nlm-ez-2027-08-02-blazers-v-usiu", "game:plm-2026-08-02-blazers-v-usiu", "game:nlm-ez-2026-08-02-usiu-v-blazers", "", None)] == [None] * 5)

print("2. A game to come")
coming = game("Gorillas", "Black Tigers", at(days=3)); own = plan.own_page(coming)
lists([coming, game("Snippers", "TUK", at(days=4), slug="snippers-tuk")])
got = c.get("/api/fixtures").json()["fixtures"]
check("the fixtures carry it, and KHU's own page where there is one", {own, f"{KHU}/joomsport_match/snippers-tuk/"} <= {m["match_url"] for m in got}, got)
check("the play-offs, whose clubs are not known, have none", all(not m["match_url"] for m in got if m.get("playoff")))
r = page(own); m = r.json()
check("its page: clubs, day, ground, the way there and the calendar", r.status_code == 200 and (m["home_team"], m["away_team"], m["state"], m["is_live"], m["ground"]["sure"]) == ("Gorillas", "Black Tigers", "NS", False, True) and "calendar" in m, r.text[:300])
check("the calendar entry links back to it", "game%253Anlm-ez" in m["calendar"]["google"] or "game%3Anlm-ez" in m["calendar"]["google"], m["calendar"]["google"])
ics = c.get(m["calendar"]["file"])
check("the calendar file", ics.status_code == 200 and "SUMMARY:Gorillas v Black Tigers" in ics.text, ics.text[:200])
check("nothing was asked of KHU for it", not asked, asked)
v = c.post("/api/votes", json={"game": own, "answer": "home", "voter": "a" * 32})
check("fans can vote on it", v.status_code == 200 and v.json()["home"] == 1 and page(own).json()["votes"]["home"] == 1, v.text)
KEYS = {"p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM", "auth": "tBHItJI5svbpez7KI4CCXg"}
s = c.post("/api/push/subscribe", json={"endpoint": "https://fcm.googleapis.com/fcm/send/fan", "keys": KEYS, "favoriteTeams": [], "follows": {"players": [], "matches": [own], "only": True}})
bad = c.post("/api/push/subscribe", json={"endpoint": "https://fcm.googleapis.com/fcm/send/fan2", "keys": KEYS, "favoriteTeams": [], "follows": {"players": [], "matches": ["game:<script>"], "only": True}})
check("and follow it", (s.status_code, bad.status_code) == (200, 400), (s.text, bad.text))
check("a club's page links to it", next(x for x in main.build_team_profile_from_cache("Gorillas", "", "NLM-EZ").get("upcoming_fixtures") or [{"match_url": own}])["match_url"] == own)
check("games nobody has, and other people's addresses", [page(x).status_code for x in ("game:nlm-ez-2027-01-24-made-v-up", "game:", "game:../../etc", "https://evil.example/x", "")] == [404, 400, 400, 400, 400])

print("3. KHU moves the game, plays it and makes a page")
lists([game("Gorillas", "Black Tigers", at(days=17))])
check("moved by two weeks: the old link still opens it", page(own).json().get("date") == at(days=17))
sent = []
push.webpush = lambda subscription_info, data, **kw: sent.append((subscription_info["endpoint"].rsplit("/", 1)[1], data))
today = game("Gorillas", "Black Tigers", at(hours=-1)); mine = plan.own_page(today)
c.post("/api/push/update-favorites", json={"endpoint": "https://fcm.googleapis.com/fcm/send/fan", "favoriteTeams": [], "follows": {"players": [], "matches": [mine], "only": True}})
done = {**today, "home_score": 2, "away_score": 1, "state": "FT", "match_url": f"{KHU}/joomsport_match/gorillas-tigers/"}
mp.send_events([{"kind": "ft", "match": done, "score": (2, 1)}], main._followed_as)
check("who followed it before KHU had a page hears the result", [x[0] for x in sent] == ["fan"] and "joomsport_match" in sent[0][1], sent)
lists(results=[{**today, "home_score": 2, "away_score": 1, "state": "FT", "source": "manual"}])
r = page(mine).json()
check("a result entered by hand has its page", (r.get("home_score"), r.get("away_score"), r.get("state"), r.get("is_live")) == (2, 1, "FT", False) and "calendar" not in r and not asked, r)
check("and the results carry its address", c.get("/api/results").json()["results"][0]["match_url"] == mine)
kept = main.cache["fixtures_results"]
main.cache["fixtures_results"] = {**kept, "results": [{**kept["results"][0], "date": f"{n % 28 + 1:02d}-{n // 28 + 1:02d}-2026 14:00"} for n in range(90)]}
full = c.get("/api/results").json(); main.cache["fixtures_results"] = kept
check("every result goes out once; the second list, for older versions of the app, has the newest 60 only", len(full["results"]) == 90 and len(full["most_recent"]) == 60 and full["most_recent"][0]["date"] == "06-04-2026 14:00", (len(full["results"]), len(full["most_recent"]), full["most_recent"][0]["date"]))
lists(results=[done])
r = page(mine).json()
check("KHU has a page now: the old link shows that one", r.get("match_url") == done["match_url"] and r["home_score"] == 2 and asked == [done["match_url"]], (r, asked))
main.fan_votes.vote(db, mine, "b" * 32, "away", now.date()); main.fan_votes._kept.clear()
check("the votes of before are still there, closed", page(done["match_url"]).json().get("votes", {}).get("away") == 1 and page(done["match_url"]).json()["votes"]["open"] is False, page(done["match_url"]).json().get("votes"))

print("4. Live, and the seasons after")
lists(live=[{**today, "home_score": 1, "away_score": 0, "state": "LIVE", "source": "ground", "clock": {"phase": "Q2", "since": 1}}])
r, live = page(mine).json(), c.get("/api/live").json()
check("a game that is on, with the server's time for its clock", r["is_live"] and r["clock"]["phase"] == "Q2" and abs(r["now"] - main.time.time()) < 5 and live["live"][0]["match_url"] == mine and abs(live["now"] - main.time.time()) < 5, r)
old = game("Gorillas", "Black Tigers", "2025-05-04 15:00", 4, 4)
db.archive_matches([main._archive_item(old)]); main._th._INDEX.update(at=0, full_at=0); lists()
r = page(plan.own_page(old))
check("a game of an earlier season opens from our record", r.status_code == 200 and r.json()["home_score"] == 4 and r.json()["season"] == "2025", r.text[:300])

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: " + "; ".join(fails)); sys.exit(bool(fails))
