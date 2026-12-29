"""News alerts: only to who asked for the topic, each thing once, nothing old, nothing at night."""
import logging, os, sys, tempfile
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
import news_push as np
from fastapi.testclient import TestClient

db.init_db(); push.init_push_table()
main.scheduler.pause()
main._rate_limit = lambda *a, **k: None
c, fails = TestClient(main.app), []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ->  {str(why)[:400]}" if why and not ok else ""))
    if not ok: fails.append(label)

out = []
push._send_to_subscription_list = lambda subs, title, body, url, tag=None, keep=0, urgent=False: out.append((sorted(s["endpoint"][-1] for s in subs), title, body, url, tag, keep, urgent)) or {}
phone = lambda n: {"endpoint": f"https://fcm.googleapis.com/fcm/send/{n}", "keys": {"p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM", "auth": "tBHItJI5svbpez7KI4CCXg"}}
def ask(n, news, clubs=(), **more): return c.post("/api/push/subscribe", json={**phone(n), "favoriteTeams": list(clubs), "follows": {"players": [], "matches": [], "news": news, "only": bool(clubs), **more}})
NOW = datetime(2027, 1, 12, 10, 0)
sent = lambda: [out.pop(0) for _ in range(len(out))]

print("1. Who gets what")
check("a phone asks for topics; one that does not exist is left out", [ask(1, ["roundup", "khu", "weather"]).status_code, ask(2, ["videos", "predict", "moves"]).status_code, ask(3, [], ["https://www.kenyahockeyunion.org/joomsport_team/a/"]).status_code] == [200] * 3)
f = [push._follows(r) for r in push.get_connection().execute("SELECT follows_json FROM push_subscriptions ORDER BY endpoint").fetchall()]
check("kept with what else it follows", [x["news"] for x in f] == [["roundup", "khu"], ["videos", "moves", "predict"], []], f)
np.roundup({"slug": "r1", "title": "Kenya hockey round-up, Sat 9 – Sun 10 Jan 2027: TUK Men 1–6 Ulinzi Patriots", "published_at": "2027-01-11T12:00:00"}, NOW)
s = sent()
check("the round-up, with its headline, to the one phone that asked", s == [(["1"], "Weekend round-up", "TUK Men 1–6 Ulinzi Patriots", "/news/r1", "news-roundup", 86400, False)], s)
push.send_notification_to_favoriters(["x"], "Live now", "", "/", include_unscoped=True); s = sent()
check("asking for news does not end the alerts about every game that goes live", s[0][0] == ["1", "2"], s)
check("a phone can take it back", c.post("/api/push/update-favorites", json={"endpoint": phone(1)["endpoint"], "favoriteTeams": [], "follows": {"news": ["khu"]}}).status_code == 200)

print("2. Each thing once, and only while it is news")
post = lambda i, day, title="Post": {"id": i, "title": f"{title} {i}", "date": day}
np.khu([post(3, "2027-01-12"), post(2, "2027-01-10"), post(1, "2027-01-02")], NOW); np.khu([post(3, "2027-01-12"), post(2, "2027-01-10")], NOW); s = sent()
check("new posts of KHU in one alert; nothing about the old one, nothing twice", [x[:4] for x in s] == [(["1"], "News from KHU", "Post 3, and 1 more", "/#/?o=news")], s)
np.khu([post(4, "2027-01-20")], NOW); np.khu([{"id": 5, "title": "x", "date": ""}], NOW); np.roundup(None, NOW); np.roundup({"slug": "r2", "title": "Old", "published_at": "2027-01-01T00:00:00"}, NOW)
check("nothing about a day that is still to come, no day or an old round-up", sent() == [])
vid = lambda i, day: {"youtube_id": i, "title": f"Kenya 3–1 Nigeria {i}", "published": day}
np.videos([vid("a", "2027-01-12T09:00:00+03:00"), vid("b", "2027-01-11"), vid("c", "2026-12-01")], NOW); s = sent()
check("new highlights", s and s[0][:4] == (["2"], "New highlights", "Kenya 3–1 Nigeria a, and 1 more", "/"), s)
move = lambda n, to: {"name": n, "season": "2027", "short": "PLM", "to": to}
np.moves([move("A Old", "Butali")]); first = sent()
np.moves([move("A Old", "Butali"), move("B New", "Sikh Union"), move("C New", "Wazalendo"), move("D New", "Police"), move("E New", "Police")]); s = sent()
check("changes of club: the first time they are all old, then the new ones", first == [] and s and s[0][1:4] == ("Players at new clubs", "B New to Sikh Union, C New to Wazalendo, and 2 more", "/#/table/premier_league_men/moves"), (first, s))

print("3. The reminder to predict")
g = lambda day, hour, h="Butali", a="Police": (datetime(2027, 1, day, hour), h, a)
weekend = [g(16, 13, "Jaguars", "Sailors"), g(16, 11), g(17, 15), g(24, 15)]
at = lambda day: datetime(2027, 1, day, 18, 10)
np.predict(weekend, at(14)); quiet = sent()
np.predict(weekend, at(15)); s = sent()
check("the evening before: how many games, and the first", quiet == [] and s and s[0][:4] == (["2"], "Predict the scores", "3 games from tomorrow. The first: Butali v Police at 11:00", "/#/?o=predict"), (quiet, s))
np.predict(weekend, at(15)); np.predict(weekend, at(16))
check("not again that evening, nor for the Sunday", sent() == [])
np.predict(weekend, at(23)); s = sent()
check("one game: its name; the next weekend is new", s and s[0][2] == "Butali v Police tomorrow at 15:00", s)
np.predict([(datetime(2027, 2, 3), "A", "B")], datetime(2027, 2, 2, 18, 10)); s = sent()
check("a game without a time says none", s and s[0][2] == "A v B tomorrow", s)

print("4. The jobs")
main._kenya_time = lambda: datetime(2027, 1, 12, 3, 0)
main.db.list_roundups = lambda **k: [{"data": {"slug": "r3", "title": "Round-up: Night", "intro": ""}, "edit": {"title": "Kenya hockey: By hand"}, "status": "published", "published_at": "2027-01-12T00:00:00"}]
main._knews.shown = lambda d: [post(9, "2027-01-12", "Night")]
main._news_alerts_job(); night = sent()
main._kenya_time = lambda: datetime(2027, 1, 12, 8, 5)
ask(4, ["roundup"]); main._news_alerts_job(); s = sent()
check("nothing at night; in the morning, with the admin's title", night == [] and [(x[0], x[2]) for x in s] == [(["4"], "By hand"), (["1"], "Night 9")], (night, s))
os.environ["MATCHDAY_PUSH_ENABLED"] = "0"; np.khu([post(11, "2027-01-12")], NOW); off = sent(); del os.environ["MATCHDAY_PUSH_ENABLED"]
check("the switch for all alerts switches these off too", off == [])
main._hv.latest = lambda d: 1 / 0
main._to_predict = lambda now: {"x": {"date": "2027-01-13 15:00", "home_team": "Kitale", "away_team": "Falcons"}}
main._evening_alerts_job(); s = sent()
check("one topic that fails does not stop the others", s and s[0][2] == "Kitale v Falcons tomorrow at 15:00", s)

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: " + "; ".join(fails)); sys.exit(bool(fails))
