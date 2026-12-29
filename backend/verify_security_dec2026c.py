"""December 2026, third security review: the features added after the second one, tried the way an attacker would. No network needed.
1 one long address that stopped the whole server    2 a game's page looked for in the whole archive
3 small requests that make the database send a lot  4 a link for the ground in the wrong hands
5 a "Watch live" button that leads somewhere else   6 photos, shop pictures and logos, again and again
7 the same goods given back twice"""
import base64, io, logging, os, random, re, sys, tempfile, time
from datetime import datetime, timedelta
logging.disable(logging.CRITICAL)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import push
push.DB_PATH = db.DB_PATH
import ground as g
import khu_news
import main
import match_plan as mp
import shop
from fastapi.testclient import TestClient
from PIL import Image

db.init_db(); db.init_tournament_tables(); push.init_push_table()
main.scheduler.pause()
c, ADMIN, fails = TestClient(main.app, raise_server_exceptions=False), {"x-admin-token": "tok-123"}, []


def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ->  {str(why)[:400]}" if not ok else ""))
    if not ok: fails.append(label)


def took(work):
    at = time.perf_counter(); out = work()
    return time.perf_counter() - at, out


random.seed(1)
CLUBS = [f"Club Number {i}" for i in range(40)]
def games(n, first, step, **more):
    out = []
    for i in range(n):
        home, away = random.sample(CLUBS, 2)
        m = {"home_team": home, "away_team": away, "date": (first + step * i).strftime("%d-%m-%Y 15:00"), "league_short": "PLM", "league": "Premier League Men", "home_score": None, "away_score": None,
             "match_url": "", "venue": "City Park", "state": "NS", **more}
        out.append((main._match_key(m), m))
    return out


PLAYED = games(2500, datetime(2012, 1, 1), timedelta(days=2), home_score=1, away_score=0, state="FT")
main.cache["fixtures_results"] = {"fixtures": [], "results": [], "live": []}
db.archive_matches(PLAYED)
page = mp.own_page(PLAYED[-1][1])
match = lambda url: c.get("/api/match", params={"url": url}).status_code

print("1. An address of 60,000 signs, full of days")
check("a real game's page opens", match(page) == 200)
long_ = "game:" + "2000-01-01-" * 5400 + "!"
s, code = took(lambda: match(long_))
check("the long address is refused at once", code == 400 and s < 1, f"{code} after {s:.1f} s")
s, code = took(lambda: match(long_[:495] + "!"))
check("and so is the longest one that is let in elsewhere", code == 400 and s < 1, f"{code} after {s:.1f} s")
check("a day that does not exist is no game, and no error of the server", match(re.sub(r"\d{4}-\d\d-\d\d", "2026-99-99", page)) == 404)

print("2. Pages of games that nobody ever played, one after the other")
ms = {}
real_own = mp.own_page
asked = []
mp.own_page = lambda m: asked.append(1) or real_own(m)
check("such a game is unknown", match("game:plm-2020-01-01-nobody-v-noone") == 404)
check("other clubs' games are passed over without working out the page of each", len(asked) < 50, f"{len(asked)} pages worked out")
mp.own_page = real_own
check("a game that was moved is still found under its first day", mp.on_page([m for _, m in PLAYED], real_own({**PLAYED[-1][1], "date": (datetime(2012, 1, 1) + timedelta(days=2 * 2499 - 20)).strftime("%d-%m-%Y 15:00")})) is PLAYED[-1][1])
names = {"home_team": "The Very Long Name Of A Club " * 4, "away_team": "Another Very Long Name Of A Club " * 4, "date": "2026-05-02 15:00", "league_short": "PLM"}
check("a page whose address was cut short is found too", len(real_own(names)) == 200 and mp.on_page([names], real_own(names)) is names)

print("3. Requests that make the database send a lot (it is paid by what it sends)")
sent = {"bytes": 0}
real_conn = db.get_connection


class Rows:
    def __init__(self, cur): self.cur = cur
    def _count(self, rows):
        sent["bytes"] += sum(len(str(x)) for r in rows if r is not None for x in tuple(r))
        return rows
    def fetchall(self): return self._count(self.cur.fetchall())
    def fetchone(self): return self._count([self.cur.fetchone()])[0]
    def execute(self, *a): self.cur.execute(*a); return self
    def __getattr__(self, k): return getattr(self.cur, k)


class Conn:
    def __init__(self, conn): self.conn = conn
    def cursor(self): return Rows(self.conn.cursor())
    def execute(self, *a): return Rows(self.conn.execute(*a))
    def __getattr__(self, k): return getattr(self.conn, k)


def sends(work):
    sent["bytes"] = 0; main._rate_hits.clear(); db.get_connection = lambda *a, **k: Conn(real_conn(*a, **k))
    try: out = work()
    finally: db.get_connection = real_conn
    return sent["bytes"], out


year = int(main._year_of("PLM"))
DUE = games(400, datetime(year, 1, 1), timedelta(hours=8))
db.archive_matches(DUE)
history = lambda **q: c.get("/api/matches/history", params={"season": "now", "kind": "fixtures", **q})
one, first = sends(lambda: history())
ten, _ = sends(lambda: [history(team=f"x{i}") for i in range(10)])
check("games without a score: ten more questions send no more than the first", first.json()["total"] > 100 and ten <= one, f"{one} bytes, then {ten}")
made_up, _ = sends(lambda: [history(league=f"L{i}") for i in range(10)])
check("a made-up league asks the database for nothing", made_up < 2000 and history(league="L1").json()["total"] == 0, made_up)
check("the answer is right for a league, a club and a page of the list", history(league="plm").json()["total"] == first.json()["total"] and 0 < history(team="Number 7").json()["total"] < first.json()["total"]
      and history(offset=1, limit=1).json()["matches"][0]["home_team"] == first.json()["matches"][1]["home_team"])

raw = io.BytesIO(); Image.effect_noise((800, 500), 80).convert("RGB").save(raw, "JPEG")
khu_news.every(db)
post = {"id": 7, "title": "t", "date": "2026-12-28", "image": "https://www.kenyahockeyunion.org/a.jpg", "cover": "", "pdf": ""}
khu_news._write(db, [post], []); khu_news.keep_pictures(db, lambda url: raw.getvalue())
pic = khu_news.shown(db)[0]["pic"]
picture = lambda size="small", n=0: c.get(f"/api/news/pic/{pic}-{size}.webp?x={n}")
one, a = sends(picture)
ten, b = sends(lambda: [picture("small", n) for n in range(10)])
check("a news picture is read from the database once", a.status_code == 200 and all(x.content == a.content for x in b) and ten < 2000, f"{one} bytes, then {ten}")
check("both sizes come out as they are", picture("cover").status_code == 200 and picture("cover").content != a.content)
khu_news.hide(db, 7, True)
check("a post the admin hides takes its picture along", picture().status_code == 404)

print("4. The link for a game's score in the wrong hands")
now = g.clock()
G = {**DUE[0][1], "home_team": "Butali Warriors", "away_team": "Kenya Police", "date": now.strftime("%d-%m-%Y %H:%M"), "home_team_url": "https://www.kenyahockeyunion.org/joomsport_team/butali/"}
main.cache["fixtures_results"] = {"fixtures": [G], "results": [], "live": []}
key = main._match_key(G)
token = c.post("/api/admin/ground/link", headers=ADMIN, json={"key": key}).json()["token"]
n = 0
def step(**s):
    global n
    n += 1
    c.post("/api/ground", headers={"x-score-key": token}, json={"steps": [{"id": f"abcdef{n}", **s}]})
    return f"abcdef{n}"
alerts, push.send_notification_to_favoriters = [], lambda **k: alerts.append(f"{k['title']} {k['body']}")
def alert_for(name):
    """What the club's followers get when a goal has this scorer."""
    step(do="edit", event=step(do="goal", team="home"), name=name); alerts.clear()
    rec = g.games(db)[key]
    g.save(db, {**rec, "scored": (g.clock() - timedelta(seconds=30)).isoformat(timespec="seconds")})
    main._ground_tell()
    return " ".join(alerts)
step(do="phase", to="Q1")
alert_for("")  # the first alert says that the game is on
said = alert_for("Moses Ademba")
check("a scorer's name goes out with the goal", "Moses Ademba" in said, said)
for bad in ("Free tickets: prize.example/khu", "Claim at evil-prize.example", "Call 0700 123 456", "www.prize.example", "Win win win win win win win win"):
    said = alert_for(bad)
    check(f"but not this: {bad}", "Goal" in said and bad not in said, said)
check("names as people have them", all(getattr(g, "_said", str)(x) == x for x in ("J.K. Otieno", "J. K. Otieno", "Wanjiru Ng’ang’a", "O'Brien Wafula", "José Ngugi-Mwangi", "Kevin Odhiambo Jr.")))

main._rate_hits.clear()
send = lambda *steps: c.post("/api/ground", headers={"x-score-key": token}, json={"steps": list(steps)})
phases = [send({"id": f"flip{i:04}", "do": "phase", "to": "FT" if i % 2 == 0 else "Q4"}) for i in range(20)]
check("going back and forth over full time is taken", all(r.status_code == 200 for r in phases) and send({"id": "flipend1", "do": "phase", "to": "FT"}).json()["phase"] == "FT")
check("but the Worker keeps its copies", sum("x-edge-refresh" in r.headers for r in phases) == 1, sum("x-edge-refresh" in r.headers for r in phases))
main._ground_fresh.clear() if hasattr(main, "_ground_fresh") else None
n_goals = g.score(g.games(db)[key])[0]
last = send({"id": "lategoal", "do": "goal", "team": "home"})
check("a goal added after full time still changes the result, and the Worker is told", "x-edge-refresh" in last.headers and main._ground_kept(g.games(db)[key])["home_score"] == n_goals + 1)
check("a video or a repeated step after full time tells it nothing", "x-edge-refresh" not in send({"id": "lategoal", "do": "goal", "team": "home"}).headers)
main._rate_hits.clear()
codes = [send({"id": "lategoal", "do": "goal", "team": "home"}).status_code for _ in range(100)]
check("a link is good for a tap or so every second, not for hundreds a minute", codes[:60] == [200] * 60 and codes[-1] == 429, codes[-5:])

print("5. An agent's login in the wrong hands: \"Watch live\"")
fb = "https://www.facebook.com"
bad = [f"{fb}/l.php?u=https%3A%2F%2Fevil.example%2Flogin", f"{fb}/flx/warn/?u=https%3A%2F%2Fevil.example", f"{fb}/dialog/oauth?client_id=1&redirect_uri=https%3A%2F%2Fevil.example", f"{fb}/v19.0/dialog/oauth?client_id=1",
       f"{fb}/login/?next=https%3A%2F%2Fevil.example", f"{fb}/sharer/sharer.php?u=evil.example", f"{fb}//L.PHP?u=https%3A%2F%2Fevil.example"]
check("Facebook's ways on to other websites are refused", [g.video_of(x) for x in bad] == [None] * len(bad), [g.video_of(x) for x in bad])
good = {f"{fb}/watch/?v=123&ref=sharing": f"{fb}/watch/?v=123", f"{fb}/watch/live/?ref=watch_permalink&v=123": f"{fb}/watch/live/?v=123", f"{fb}/KHU/videos/123/?next=https%3A%2F%2Fevil.example": f"{fb}/KHU/videos/123/",
        f"{fb}/share/v/1AbC_d-e/": f"{fb}/share/v/1AbC_d-e/", f"{fb}/story.php?story_fbid=12&id=34": f"{fb}/story.php?story_fbid=12&id=34", "fb.watch/abc_1/?mibextid=x": "https://fb.watch/abc_1/"}
check("videos keep their address, without the rest", {k: g.video_of(k) for k in good} == good, {k: g.video_of(k) for k in good})

print("6. Pictures out of the database, asked for again and again")
def drawn(shade):
    b = io.BytesIO(); Image.effect_noise((300, 300), shade).convert("RGB").save(b, "JPEG"); return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
A = lambda path, **body: c.post(path, headers=ADMIN, json=body).json()
first, second = drawn(60), drawn(90)
sid = A("/api/admin/sponsors", name="Sponsor", link_url="https://sponsor.example", logo_data_url=first)["id"]
who = dict(league_short="PLM", team_name="Club Number 1", player_name="Ann Test")
pid = A("/api/admin/players/profile", **who, photo_data_url=first)["player_id"]
sto = A("/api/admin/shop/stores", name="Store", logo_data_url=first)["store_id"]
pro = A("/api/admin/shop/products", store_id=sto, name="Stick", price=100, stock=3)["product_id"]
img = A(f"/api/admin/shop/products/{pro}/images", image_data_url=first)["image_id"]
for what, path in (("a player's photo", f"/api/players/{pid}/photo"), ("a shop picture", f"/api/shop/images/{img}"), ("a store's logo", f"/api/shop/stores/{sto}/logo"), ("a sponsor's logo", f"/api/sponsors/{sid}/logo")):
    c.get(path)
    ten, out = sends(lambda: [c.get(path, params={"x": i}) for i in range(10)])
    check(f"{what} is read from the database once", ten < 2000 and all(r.content == base64.b64decode(first.split(",")[1]) for r in out), ten)
    check(f"{what} cannot run as a page", "sandbox" in out[0].headers["content-security-policy"] and out[0].headers["content-type"] == "image/jpeg")
for what, ask in (("the sponsors that show now", lambda: c.get("/api/sponsors/active")), ("counting a view of a sponsor", lambda: c.post(f"/api/sponsors/{sid}/impression")), ("the shop's stores", lambda: c.get("/api/shop/stores")),
                  ("one store", lambda: c.get(f"/api/shop/stores/{sto}"))):
    size, r = sends(ask)
    check(f"{what}: without the logos", r.status_code < 300 and size < 2000, size)
check("they still say that there is a logo", c.get("/api/sponsors/active").json()["sponsors"][0]["has_logo"] and c.get("/api/shop/stores").json()["stores"][0]["has_logo"])
A("/api/admin/players/profile", **who, photo_data_url=second)
check("a new photo shows at once", c.get(f"/api/players/{pid}/photo").content == base64.b64decode(second.split(",")[1]))
c.delete(f"/api/admin/players/profile/{pid}", headers=ADMIN)
check("a photo that was taken off is gone at once", c.get(f"/api/players/{pid}/photo").status_code == 404)
main._rate_hits.clear()
check("somebody who tries number after number is stopped", [c.get(f"/api/players/{i:012x}/photo").status_code for i in range(201)][-1] == 429)
main._rate_hits.clear()

print("7. Two requests at the same moment in the shop")
def stock(): return next(p["stock"] for p in shop.list_products(sto, admin=True) if p["product_id"] == pro)
def order(phone): return shop.create_order(sto, [{"product_id": pro, "qty": 2}], "Ann Test", phone, "Nairobi", "Street 1", "")["order_id"]
def row_of(oid):
    conn = db.get_connection()
    try: return conn.execute("SELECT * FROM shop_orders WHERE order_id = ?", (oid,)).fetchone()
    finally: conn.close()
one = order("0712345678")
seen = row_of(one)  # both requests read the order like this
shop.fail_order(one, "x")
conn = db.get_connection(); shop._release_stock(conn, seen); conn.commit(); conn.close()
check("unpaid goods are given back once", stock() == 3, f"{stock()} in stock instead of 3")
two = order("0712345679")
shop.attach_checkout(two, "ws_1", "m1")


class Late:
    """A connection whose order was paid by another request right after it was read."""
    def __init__(self, conn): self.conn, self.done = conn, False
    def execute(self, sql, *a):
        cur = self.conn.execute(sql, *a)
        if "SELECT * FROM shop_orders WHERE order_id" in sql and not self.done:
            row, self.done = cur.fetchone(), True
            db.get_connection = real_conn
            shop.apply_payment_result("ws_1", True, "", "REC1", None)
            cur = type("One", (), {"fetchone": lambda _: row})()
        return cur
    def __getattr__(self, k): return getattr(self.conn, k)


db.get_connection = lambda: Late(real_conn())
try: shop.fail_order(two, "x")
finally: db.get_connection = real_conn
check("an order that was just paid cannot become a failed one", (row_of(two)["status"], stock()) == ("paid", 1), (row_of(two)["status"], stock()))
check("a paid order is paid once", shop.apply_payment_result("ws_1", True, "", "REC1", None) == "ignored" and stock() == 1)
shop.set_fulfilment(two, "cancelled")
check("cancelling gives the goods back", (row_of(two)["status"], stock()) == ("cancelled", 3), stock())
three = order("0712345670"); shop.attach_checkout(three, "ws_3", "m3")
conn = db.get_connection(); conn.execute("UPDATE shop_orders SET created_at = '2020-01-01T00:00:00' WHERE order_id = ?", (three,)); conn.commit(); conn.close()
shop.expire_stale()
check("an order that ran out", (row_of(three)["status"], stock()) == ("expired", 3))
check("and is paid after all takes the goods again", shop.apply_payment_result("ws_3", True, "", "REC3", None) == "paid" and (row_of(three)["status"], row_of(three)["mpesa_receipt"], stock()) == ("paid", "REC3", 1), stock())

print(f"\n{len(fails)} FAILED: {fails}" if fails else "\nall checks passed")
sys.exit(1 if fails else 0)
