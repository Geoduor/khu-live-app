"""December 2026, second security review: each hole tried again the way an attacker would. No network needed.
1 addresses that two programs read differently   2 one request that stopped the whole server
3 how much a request may carry, by who sends it  4 crests from made-up addresses
5 match pages while KHU's site is slow           6 agents' names stay with the staff
7 pasted results that never finished             8 KHU's own site in the wrong hands
9 smaller ones: old logins, secrets in the log, counters, calendar files, addresses in our pages"""
import os, re, sys, tempfile, logging, threading, time
from datetime import datetime, timedelta
os.environ["ADMIN_TOKEN"] = "master-token-0123456789abcdef"
os.environ["ADMIN_USERNAME"] = "boss"; os.environ["ADMIN_PASSWORD"] = "correct horse battery"
os.environ["MPESA_CALLBACK_SECRET"] = "cb-secret-xyz"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import requests
from urllib3.util import parse_url
import league_seasons
import main
import match_plan
import scraper as sc
import tournament_ingest as ti
from fastapi.testclient import TestClient

fails = []
def check(label, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not ok: fails.append(label)

db.init_db()
c = TestClient(main.app, raise_server_exceptions=False)
ADMIN = {"x-admin-token": "master-token-0123456789abcdef"}
K = "https://www.kenyahockeyunion.org"
NAME = "Zebedee Quillfeather"  # the agent's real name, which no fan may see
c.post("/api/admin/agents/create", headers=ADMIN, json={"username": "zq", "password": "a-long-password-123", "display_name": NAME})
def agent_login(): return {"x-agent-token": c.post("/api/agent/login", json={"username": "zq", "password": "a-long-password-123"}).json().get("token", "")}
AGENT = agent_login()
TODAY = datetime.now()


class Answer:
    """What a stand-in for KHU's site sends back."""
    is_redirect, status_code = False, 200
    def __init__(self, parts, ctype="image/png"): self.parts, self.headers = parts, {"Content-Type": ctype}
    def raise_for_status(self): pass
    def close(self): pass
    def iter_content(self, n): yield from self.parts


class Site:
    """KHU's site: remembers what it was asked."""
    def __init__(self, answer): self.asked, self.answer = [], answer
    def get(self, url, **kw): self.asked.append(url); return self.answer()


print("1. An address our check reads as KHU's (or Apple's), and the request goes somewhere else")
def goes_to(url):
    """The machine a request to this address really goes to; None when it cannot be asked at all."""
    try: return parse_url(requests.Request("GET", url).prepare().url).host
    except Exception: return None
INSIDE, EVIL = "127.0.0.1:8000", "evil.example"  # another program on our own server; a machine of the attacker's
SESSIONS = {"tables and matches": sc._scraper, "crests and news": main._KHU_SCRAPER}  # what the app really asks KHU with
khu = main._KHU_SCRAPER = Site(lambda: Answer([b"\x89PNG secret"]))
for path in ("/api/logo", "/api/logo-data"):
    r = c.get(path, params={"url": f"http://{INSIDE}\\@www.kenyahockeyunion.org/wp-content/x.png"})
    check(f"{path} refuses the backslash trick and asks nobody", r.status_code == 400 and not khu.asked, str(r.status_code))
def tricks(host, tail):
    return [f"{scheme}://{there}{cut}{host}{tail}" for scheme in ("http", "https", "HTTP") for there in (INSIDE, EVIL) for cut in
            ("\\@", "\\.", "/@", "?@", "#@", "%5c@", "%2f@", ":@", ";@", "\t@", "\n@", " @", "\\\\@", "@@", "/\\", "%00@", "\u2044@", "\uff0f@", "\x7f@")] + [
            f"https://user:pw@{host}{tail}", f"https://{host}@{INSIDE}{tail}", f"https://{host}\\@{INSIDE}{tail}", f"https://{host}.{EVIL}{tail}",
            f"https://{host}:22{tail}", f"https:\\\\{INSIDE}\\{host}{tail}", f"//{host}{tail}", f"file://{host}{tail}", f"https://[{host}]{tail}", ""]
wrong = [u for u in tricks("www.kenyahockeyunion.org", "/wp-content/x.png") if main._is_khu_logo_url(u) and goes_to(u) != "www.kenyahockeyunion.org"]
check("no trick we know gets past the check for KHU's pictures", not wrong, repr(wrong[:2]) if wrong else "")
check("nor another port on KHU's machine", not main._is_khu_logo_url(f"{K}:22/wp-content/x.png"))
wrong = [u for u in tricks("web.push.apple.com", "/abc") + tricks(".push.apple.com", "/abc") if main._valid_push_endpoint(u) and not str(goes_to(u)).endswith(".push.apple.com")]
check("no trick gets an alert sent anywhere but to a push service", not wrong, repr(wrong[:2]) if wrong else "")
check("ordinary addresses still work", main._is_khu_logo_url(f"{K}/wp-content/uploads/2026/01/Club Crest.png") and main._is_khu_logo_url("http://kenyahockeyunion.org/wp-content/a.jpg")
      and main._valid_push_endpoint("https://web.push.apple.com/QGQ-abc_1") and main._valid_push_endpoint("https://fcm.googleapis.com/fcm/send/abc:APA91b"))

print("2. One request of junk")
junk = "[" + "0," * 50_000 + "0]"
JSON = {"Content-Type": "application/json"}
for path in ("/api/push/subscribe", "/api/shop/orders", "/api/votes", "/api/agent/login", "/api/analytics/hit"):
    main._rate_hits.clear(); r = c.post(path, content=junk, headers=JSON)
    check(f"{path}: refused without repeating the junk", r.status_code == 422 and len(r.content) < 2000, f"{r.status_code}, {len(r.content)} bytes")
main._rate_hits.clear(); at = time.time(); r = c.post("/api/admin/results/add", content='{"scorers": [' + "{}," * 300_000 + "{}]}", headers=JSON); took = time.time() - at
check("0.9 MB of empty objects to a staff address no longer holds everybody up", r.status_code == 422 and took < 4, f"{took:.1f} s")
r = c.post("/api/votes", json={"game": "x"}); told = r.json()["detail"]
check("the answer still says what is wrong and where", r.status_code == 422 and {"type", "loc", "msg"} == set(told[0]) and any("answer" in d["loc"] for d in told), str(told)[:120])

print("3. How much a request may carry")
send = lambda path, kb, headers={}: c.post(path, content=b"x" * (kb * 1024), headers={**JSON, **headers}).status_code
check("a stranger: 128 KB", send("/api/push/subscribe", 127) != 413 and send("/api/push/subscribe", 129) == 413)
check("a stranger at a staff address: 1 MB, not 30", send("/api/admin/restore", 1025) == 413 and send("/api/admin/restore", 1025, {"x-admin-token": "guess"}) == 413)
check("an agent: 1 MB, enough for a player's photo", send("/api/admin/players/profile", 600, AGENT) != 413 and send("/api/admin/players/profile", 1025, AGENT) == 413)
session = c.post("/api/admin/login", json={"username": "boss", "password": "correct horse battery"}).json().get("admin_token", "")
check("a signed-in admin: 30 MB, for backups and PDFs", send("/api/admin/restore", 5000, {"x-admin-token": session}) != 413 and send("/api/admin/restore", 31 * 1024, {"x-admin-token": session}) == 413)

print("4. Crests from made-up addresses")
picture = b"\x89PNG" + b"x" * (2 * 1024 * 1024 - 4)
khu = main._KHU_SCRAPER = Site(lambda: Answer([picture]))
ours = f"{K}/wp-content/uploads/butali-150x150.png"
main.cache["standings"]["premier_league_men"] = {"league": "Premier League Men", "short": "PLM", "standings": [{"position": 1, "team": "Butali Sugar Warriors", "team_logo_url": ours, "played": 9, "points": 20}]}
def crest(url): main._rate_hits.clear(); return c.get("/api/logo", params={"url": url})
codes = [crest(f"{K}/wp-content/uploads/big.png?x={i}").status_code for i in range(100)]
kept = sum(len(b) for b, _ in main._LOGO_CACHE.values()) / 1e6
check("one picture under 100 made-up addresses: KHU is asked 30 times a minute at most", len(khu.asked) <= 30 and codes.count(503) == 100 - len(khu.asked), f"{len(khu.asked)} requests")
check("...and what we keep stays small", kept <= 42, f"{kept:.0f} MB")
r = crest(ours)
check("a crest of our own tables is shown all the same", r.status_code == 200 and r.content == picture)
asked = len(khu.asked); crest(ours)
check("...and then comes from memory", len(khu.asked) == asked)
check("...also in full size, for the pictures fans share, but in no other size", crest(f"{K}/wp-content/uploads/butali.png").status_code == 200
      and [crest(f"{K}/wp-content/uploads/butali-{n}x{n}.png").status_code for n in (1, 2)] == [503, 503])
r = crest(f"{K}/wp-content/uploads/other.png")
check("the others are told to come back in a minute", r.status_code == 503 and r.headers.get("retry-after") == "60")

print("5. Match pages while KHU's site is slow")
day = lambda n: (TODAY + timedelta(days=n)).strftime("%d-%m-%Y 15:00")
def game(i, **kw): return {"match_url": f"{K}/joomsport_match/m{i}/", "home_team": f"Home {i}", "away_team": f"Away {i}", "league_short": "PLM", "league": "Premier League Men", "date": day(30), "home_score": None, "away_score": None, **kw}
main.cache["fixtures_results"] = {"results": [], "live": [game(90, home_score=2, away_score=1, state="LIVE", date=day(0))], "fixtures": [game(i) for i in range(60)]}
now, most, asked, lock = 0, 0, [], threading.Lock()
def slow(url):
    global now, most
    with lock: now += 1; most = max(most, now); asked.append(url)
    time.sleep(0.4)
    with lock: now -= 1
    return {"error": "KHU does not answer"}
main.scrape_match_detail, pages = slow, {}
def open_page(url):
    main._rate_hits.clear(); r = c.get("/api/match", params={"url": url}); return r.status_code, r.json()
def visit(i): pages[i] = main._match_page(f"{K}/joomsport_match/m{i}/")
threads = [threading.Thread(target=visit, args=(i,)) for i in range(45)]
[t.start() for t in threads]; [t.join() for t in threads]
check("45 pages at once: at most 6 of the 40 threads that serve everybody wait for KHU", most <= 6, f"{most} at once, {len(asked)} asked")
check("...and every one of them still shows the game", len(pages) == 45 and all(p.get("home_team") == f"Home {i}" for i, p in pages.items()))
n = len(asked); again = [open_page(f"{K}/joomsport_match/{u}/")[0] for u in [asked[0].split("/")[-2]] * 5]
check("a page that just failed is not asked for again and again", len(asked) == n and set(again) == {200})
def strange(url): raise AttributeError("a page nobody expected")
main.scrape_match_detail = strange; code, shown = open_page(f"{K}/joomsport_match/m59/"); main.scrape_match_detail = slow
check("a page we cannot make sense of does not keep the game from opening", code == 200 and shown.get("home_team") == "Home 59", str(code))
code, live = open_page(f"{K}/joomsport_match/m90/")
check("a game that is on shows the score of our own list", code == 200 and (live.get("home_score"), live.get("away_score")) == (2, 1) and live.get("is_live"), str((code, live.get("home_score"), live.get("away_score"))))
score = lambda page: (page.get("home_score"), page.get("away_score"))
live_url = f"{K}/joomsport_match/m90/"; page = {"home_team": "Home 90", "away_team": "Away 90", "home_score": 3, "away_score": 1, "is_live": True}
main._match_cache[live_url], main._match_asked[live_url] = (page, time.time() - 20), time.time()  # another visitor's request is fetching the next one
check("...or that of the page of 20 seconds ago, while a new one is on its way: it does not jump back", score(open_page(live_url)[1]) == (3, 1))
main._match_cache[live_url] = (page, time.time() - 90)
check("...but no page older than a minute", score(open_page(live_url)[1]) == (2, 1))
main._MATCH_TURNS = main._Turns(at_once=6, a_minute=60); main._match_asked.clear()
for _ in range(3): db.record_scrape_result(False)
n = len(asked); code, _ = open_page(f"{K}/joomsport_match/m50/")
check("while KHU blocks us, no visitor makes us ask at all", len(asked) == n and code == 200 and db.get_circuit_state()["state"] == "OPEN")
scraped = []; main.refresh_standings_for, main.cache["standings"] = scraped.append, {}
c.get("/api/standings/premier_league_men"); blocked = len(scraped)
db.record_scrape_result(True); [c.get("/api/standings/premier_league_men") for _ in range(5)]
check("a table we do not have yet: one try for all visitors, none while blocked", (blocked, len(scraped)) == (0, 1), str((blocked, len(scraped))))
check("a page that is not in our lists is never asked for", open_page(f"{K}/joomsport_match/secret/")[0] == 404)

print("6. Agents' names")
main._rate_hits.clear(); past = (TODAY - timedelta(days=2)).strftime("%Y-%m-%d"); main.cache["fixtures_results"] = {"results": [], "fixtures": [], "live": []}
r1 = c.post("/api/admin/results/add", headers=AGENT, json={"league_short": "PLM", "home_team": "Butali Sugar Warriors", "away_team": "Strathmore University", "home_score": 2, "away_score": 1, "date": past + " 15:00"})
main.archive_current_matches()
db.archive_matches([("PLM|old warriors|old university|" + past, {"home_team": "Old Warriors", "away_team": "Old University", "home_score": 3, "away_score": 0, "date": past + " 12:00", "league_short": "PLM", "entered_by": NAME})])
key = next(m["match_key"] for m in c.get("/api/admin/matches/search", headers=AGENT).json()["matches"] if m["home_team"] == "Old Warriors")
r2 = c.post("/api/admin/matches/status", headers=AGENT, json={"match_key": key, "status": "abandoned", "reason": "Rain"})
db.import_tournaments_seed([{"id": "cup", "name": "Cup"}], [{"match_id": "g1", "tournament_id": "cup", "stage": "Men – Pool", "group_name": "Men Pool", "home_team": "Alpha", "away_team": "Beta", "date": past + " 10:00"}])
r3 = c.post("/api/admin/tournaments/cup/matches/save", headers=AGENT, json={"match_id": "g1", "stage": "x", "home_team": "Alpha", "away_team": "Beta", "home_score": 1, "away_score": 0, "date": past + " 10:00"})
check("an agent has entered a result, a notice and a tournament score", (r1.status_code, r2.status_code, r3.status_code) == (200, 200, 200), str((r1.text[:80], r2.text[:80], r3.text[:80])))
paths = [p for p in (getattr(r, "path", "") for r in main.app.routes if "GET" in (getattr(r, "methods", None) or ())) if p.startswith("/api") and "{" not in p and "/admin" not in p]
paths += ["/api/tournaments/cup", "/api/tournaments/cup/match/g1", "/api/seo/tournaments/cup", "/api/matches/history?league=PLM&limit=100", "/api/teams/history?name=Old Warriors&league=PLM",
          "/api/matches/h2h?a=Old Warriors&b=Old University&league=PLM", "/api/team?name=Butali Sugar Warriors&league=PLM", "/api/stats?league=PLM"]
told = {}
for p in paths: main._rate_hits.clear(); told[p] = c.get(p).text
leaks = [p for p, text in told.items() if "Quillfeather" in text]
check("no public address tells who they are", not leaks, ", ".join(leaks) or f"{len(paths)} addresses")
check("...while all of it is on show", "Strathmore University" in told["/api/results"] and "Old Warriors" in told["/api/match-notices"] and "Old Warriors" in told["/api/matches/history?league=PLM&limit=100"] and "Alpha" in told["/api/tournaments/cup"])
by = lambda headers: c.get("/api/tournaments/cup", headers=headers).json()["matches"][0].get("entered_by")
check("the admin and the agents still see it", by(ADMIN) == by(AGENT) == NAME and NAME in c.get("/api/admin/results/list", headers=ADMIN).text)
check("a made-up login does not", by({"x-admin-token": "guess"}) is None and by({"x-agent-token": "guess"}) is None)

print("7. Pasted results that never finished")
slowest = 0
for text in ("a" + " " * 5990 + "b", "Kenya " + "1 " * 2990, "Kenya " + "- " * 2990, "1-1" * 1990, " \t" * 2990 + "x", "Men" + " " * 5990, "a" * 6000, "(" * 6000):
    at = time.time(); ti.parse_pasted(text); slowest = max(slowest, time.time() - at)
check("no line of 6,000 characters takes long", slowest < 1, f"{slowest:.3f} s at most")
rows, problems = ti.parse_pasted("Kenya   3 -  2 \t Egypt (Women)\nPoland 1-1 Chile")
check("ordinary lines are read as before, extra spaces too", not problems and [(r["home"], r["home_score"], r["away_score"], r["away"], r["gender"]) for r in rows]
      == [("Kenya", 3, 2, "Egypt", "Women"), ("Poland", 1, 1, "Chile", None)], str(rows)[:160])

print("8. KHU's own site in the wrong hands")
sent = [0]
def endless():
    while True: sent[0] += 1; yield b"x" * 65536
try: sc.safe_get(Site(lambda: Answer(endless(), "text/html")), f"{K}/a/"); out = "read to the end"
except requests.RequestException as e: out = str(e)
check("one is given up after 10 MB", "too long" in out and sent[0] * 65536 < 11 * 1024 * 1024, f"{sent[0] * 65536 / 1e6:.0f} MB read")
real = requests.Response(); real.status_code, real.headers["Content-Type"], real.encoding = 200, "text/html; charset=utf-8", "utf-8"
real.raw = type("Raw", (), {"stream": lambda self, n, decode_content=True: iter(["Butali é ".encode(), b"warriors"]), "close": lambda self: None})()
check("an ordinary page is read whole", sc.safe_get(Site(lambda: real), f"{K}/a/").text == "Butali é warriors")


class Hijacked(requests.adapters.BaseAdapter):
    """Stands where the network begins, so everything between our code and KHU's site is the real thing."""
    def __init__(self, parts, status=200): super().__init__(); self.parts, self.status, self.asked, self.read = parts, status, [], 0
    def close(self): pass
    def stream(self, n, decode_content=True):
        for part in self.parts: self.read += len(part); yield part
    def send(self, request, **kw):
        self.asked.append(request.url)
        r = requests.Response(); r.status_code, r.url, r.request, r.raw, r.encoding = self.status, request.url, request, self, "utf-8"
        r.headers.update({"Server": "cloudflare", "Content-Type": "text/html"})
        return r
def hijack(session, *parts, status=200): site = Hijacked([p.encode() for p in parts], status); session.mount("https://", site); return site
def seconds(call): at = time.time(); call(); return time.time() - at
def ask(session):
    try: return sc.safe_get(session, f"{K}/a/").status_code
    except Exception as e: return type(e).__name__


# A page that looks like the browser check Cloudflare used to have: it names a wait, and the address for the answer
CHECK = ('<script src="/cdn-cgi/images/trace/jsch/x.js"></script><form id="a" ="challenge-form" action="@127.0.0.1:8000/x?__cf_chl_f_tk=1" method="POST">\n<input type="hidden" name="r" value="1"/>\n</form>'
         '<form id="b" ="challenge-form" action="/x__cf_chl_f_tk=1"></form>\n<script>setTimeout(function(){\n var s, f, abc={"d":+((!+[]+!![]))};\n f = document.getElementById(\'challenge-form\');\n '
         ';abc.d+=+((!+[]+!![]));a.value = (+abc.d).toFixed(10); f.submit();\n}, 3000);</script>')
for name, session in SESSIONS.items():
    site = hijack(session, CHECK, status=503); took = seconds(lambda: ask(session))
    check(f"{name}: a page cannot tell our server to wait, or where to send something", site.asked == [f"{K}/a/"] and took < 1, f"{took:.1f} s, asked {site.asked[1:] or 'nobody else'}")
    site = hijack(session, *["x" * 65536] * 480, status=503); out = ask(session)
    check(f"{name}: an error page without end is given up as well", out == "RequestException" and site.read < 11 * 1024 * 1024, f"{site.read / 1e6:.0f} MB read")
site = hijack(sc._scraper, "<b>" * 110_000); took = seconds(lambda: check("a page of nothing but tags is not taken apart", sc.fetch_page(f"{K}/a/") is None))
hijack(sc._scraper, '<div class="jsMatchScore">' + "1" * 8000 + "</div>"); took = seconds(lambda: sc.scrape_match_detail(f"{K}/a/"))
check("a score of 8,000 digits holds nobody up", took < 1, f"{took:.1f} s")
hijack(sc._scraper, '<div class="jsMatchScore">2 - 1 (4 - 3)</div>'); check("an ordinary score is read as before", score(sc.scrape_match_detail(f"{K}/a/")) == (2, 1))
took = seconds(lambda: league_seasons.parse_feed("<rss>" + "<item>" * 4000 + "a" * 8000)); check("nor does a list of seasons that never closes its items", took < 1, f"{took:.1f} s")
feed = (f'<rss><item><title>Premier League Men (PLM) 2027</title><link>{K}/joomsport_season/premier-league-men-plm-2027/</link><guid isPermaLink="false">{K}/?post_type=joomsport_season&#038;p=9999</guid>'
        '<description><![CDATA[x]]></description></item>\n<item><title>Test</title></item></rss>')
check("an ordinary one is read as before", [(x["sid"], x["short"], x["year"]) for x in league_seasons.parse_feed(feed)] == [(9999, "PLM", "2027")], str(league_seasons.parse_feed(feed))[:120])
took = seconds(lambda: main._normalize_team_name("a" + " " * 16_000 + "b"))
check("nor does a team's name, and an endless one is cut", took < 0.5 and len(sc.correct_team_name("a" * 5000)) <= 120 and sc.correct_team_name(" Butali Sugar Warriors ") == "Butali Sugar Warriors", f"{took:.1f} s")

print("9. Smaller ones")
main._rate_hits.clear(); stolen, enters = agent_login(), lambda login: c.get("/api/admin/results/list", headers=login).status_code == 200
check("an agent who is switched off...", enters(AGENT) and c.post("/api/admin/agents/zq/deactivate", headers=ADMIN).status_code == 200 and not enters(AGENT))
c.post("/api/admin/agents/zq/reactivate", headers=ADMIN)
check("...and on again must sign in anew: a copied login stays dead, also one that kept quiet", not enters(stolen) and enters(agent_login()))
check("a payment address with odd letters is simply not found", c.post("/api/shop/mpesa/callback/s%C3%A9cret", json={}).status_code == 404)
line = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s"', ("1.2.3.4", "GET", "/api/shop/orders/ABC?phone=0712345678&x=1"), None)
line2 = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s"', ("1.2.3.4", "GET", "/api/push/favorites?endpoint=https%3A%2F%2Fweb.push.apple.com%2Fsecret"), None)
[main._HideCallbackSecret().filter(x) for x in (line, line2)]
check("phone numbers and push addresses stay out of the log", "0712345678" not in line.getMessage() and "x=1" in line.getMessage() and "secret" not in line2.getMessage(), line.getMessage())

class From:
    def __init__(self, ip): self.client, self.headers = type("C", (), {"host": ip})(), {}
def allowed(ip, bucket, limit, window):
    try: main._rate_limit(From(ip), bucket, limit, window); return True
    except main.HTTPException: return False
main._rate_hits.clear(); most_keys, main._RATE_MAX_KEYS = main._RATE_MAX_KEYS, 40
[allowed("9.9.9.9", "slow", 3, 900) for _ in range(3)]
for k in list(main._rate_hits): main._rate_hits[k] = [t - 100 for t in main._rate_hits[k]]  # these three were 100 seconds ago
[allowed("5.5.5.5", f"old{i}", 5, 10) for i in range(39)]
for k in list(main._rate_hits): main._rate_hits[k] = [t - 20 if k[0].startswith("old") else t for t in main._rate_hits[k]]
allowed("6.6.6.6", "quick", 5, 10)
check("a flood of other visitors does not wipe a counter that still runs", not allowed("9.9.9.9", "slow", 3, 900))
main._RATE_MAX_KEYS = most_keys; main._rate_hits.clear()
[allowed("9.9.9.9", "login", 3, 900) for _ in range(3)]
for k in list(main._rate_hits): main._rate_hits[k] = [t - 100 for t in main._rate_hits[k]]
allowed("9.9.9.9", "login", 50, 10)
check("a short limit does not reset a long one of the same name", not allowed("9.9.9.9", "login", 3, 900))

check("a line break in a team's name cannot add a line to a calendar file", "\r" not in match_plan._text("a\rATTENDEE:x\r\nb") and "\n" not in match_plan._text("a\rATTENDEE:x\r\nb"))
main.cache["standings"] = {"premier_league_men": {"league": "Premier League Men", "short": "PLM", "standings": [{"position": 1, "team": "Butali Sugar Warriors", "team_url": "", "team_logo_url": "", "played": 1, "points": 3}]}}
r, plain = (c.get("/api/seo/teams/butali-sugar-warriors" + extra) for extra in ("%22%3E%20%F0%9F%92%B0", ""))  # "> and a bag of money
own = lambda page: re.findall(r'rel="canonical" href="([^"]+)"', page.text)
check("a team's page does not repeat what a link added to its address", r.status_code == plain.status_code == 200 and "\U0001f4b0" not in r.text and own(r) == own(plain) != [], str(own(r)))
JUNK_KEY = "BA" + "x" * 85  # 65 bytes that begin like a key and are none
key_ok = lambda p: main._valid_push_keys(type("Keys", (), {"p256dh": p, "auth": "tBHItJI5svbpez7KI4CCXg"})())
check("a push key that no phone can have is refused, a real one is not", not key_ok(JUNK_KEY) and key_ok("BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM"))

print()
print("RESULT:", "all checks passed" if not fails else f"{len(fails)} FAILED: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)  # not sys.exit: a picture thread may still be waiting for its next job
