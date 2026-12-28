"""How results are read from KHU: one calendar page per league, the clubs' pages as a second opinion, and the quick look
every two minutes while games are on. KHU's website is played by a small copy with its real markup; no network.
Run: python verify_live_watch.py"""
import logging, os, re, sys, tempfile
from datetime import datetime, timedelta
os.environ["KHU_LIVE_WATCH_MINUTES"], os.environ["ADMIN_TOKEN"] = "2", "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import scraper as sc
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if not ok else ""))
    if not ok: fails.append(label)

db.init_db()
main.push.DB_PATH = db.DB_PATH; main.push.init_push_table()
main.scheduler.pause()
c, ADMIN = TestClient(main.app), {"x-admin-token": "tok-123"}
K, NOW = "https://www.kenyahockeyunion.org", datetime(2026, 11, 14, 14, 30)  # a Saturday afternoon in Nairobi
main.matchday_push.kenya_now = lambda: NOW
slug = lambda name: re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


class Khu:
    """KHU's website: for each league a table page and a calendar page, for each club a page with its games."""
    def __init__(self):
        self.games, self.off_calendar, self.off_clubs, self.down, self.asked = {k: [] for k in sc.LEAGUES}, set(), set(), set(), []

    def add(self, key, date, home, away, score="v", live=False):
        g = {"date": date, "home": home, "away": away, "score": score, "live": live,
             "url": f"{K}/joomsport_match/{sc.LEAGUES[key]['short'].lower()}-{slug(home)}-vs-{slug(away)}/"}
        self.games[key].append(g)
        return g

    def row(self, key, g):  # as on kenyahockeyunion.org on 28 December 2026
        club = lambda n: f'{K}/joomsport_team/{slug(n)}/?sid={sc.LEAGUES[key]["sid"]}'
        name = lambda n: f'<div class="jsDivLineEmbl"><div class="js_div_particName"><a href="{club(n)}">{n}</a></div></div>'
        logo = lambda n: f'<a href="{club(n)}"><img class="img-thumbnail img-responsiveemblInline" src="{K}/wp-content/uploads/{slug(n)}-150x150.jpg" width="50" alt="{n}"></a>'
        live = '<div class="jscalendarLive">Live</div>' if g["live"] else ""
        return f"""<div class="jstable-row">
            <div class="jstable-cell jsMatchDivTime">
              <div class="jsDivLineEmbl">{g['date']}</div></div><div class="jstable-cell jsMatchDivHome">
              {name(g['home'])}</div><div class="jstable-cell jsMatchDivHomeEmbl"><div class="jsDivLineEmbl pull-right">{logo(g['home'])}</div>
            </div>
            <div class="jstable-cell jsMatchDivScore">
              <div class="jsScoreDiv " data-toggle2="tooltip" title=""><a class="" href="{g['url']}">{g['score']}</a>{live}</div>
            </div>
            <div class="jstable-cell jsMatchDivAwayEmbl"><div class="jsDivLineEmbl">{logo(g['away'])}</div></div><div class="jstable-cell jsMatchDivAway">{name(g['away'])}</div><div class="jstable-cell jsMatchDivVenue"></div><div class="jstable-cell jsNoWrap">097</div></div>"""

    def list(self, key, games):
        head = f'<div class="jstable-row js-mdname"><div class="jsrow-matchday-name">{sc.LEAGUES[key]["short"]} Match Sheets 2026 ssn</div></div>'
        return f'<html><body><div class="jstable jsMatchDivMain">{head}{"".join(self.row(key, g) for g in games)}</div></body></html>'

    def table(self, key):
        rows = {n: [0] * 7 for g in self.games[key] for n in (g["home"], g["away"])}  # played won drawn lost for against points
        for g in self.games[key]:
            m = re.match(r"(\d+) - (\d+)", g["score"])
            for n, a, b in [(g["home"], int(m[1]), int(m[2])), (g["away"], int(m[2]), int(m[1]))] if m and not g["live"] else []:
                for i, x in enumerate((1, a > b, a == b, a < b, a, b, 3 if a > b else a == b)):
                    rows[n][i] += int(x)
        tr = "".join(f'<tr><td>{i}</td><td><a href="{K}/joomsport_team/{slug(n)}/?sid={sc.LEAGUES[key]["sid"]}">{n}</a></td>'
                     + "".join(f"<td>{x}</td>" for x in (p, w, d, l, f"{f} - {a}", f - a, pts)) + "</tr>"
                     for i, (n, (p, w, d, l, f, a, pts)) in enumerate(sorted(rows.items(), key=lambda r: (-r[1][6], r[0])), 1))
        return f'<html><body><table class="cansorttbl"><tbody>{tr}</tbody></table></body></html>'

    def fetch(self, url, timeout=20):
        self.asked.append(url)
        if "all" in self.down or any(x in url for x in self.down):
            return None
        for key, lg in sc.LEAGUES.items():
            if url == lg["url"]:
                return BeautifulSoup(self.table(key), "lxml")
            if url == calendar(key):
                return BeautifulSoup(self.list(key, [g for g in self.games[key] if g["url"] not in self.off_calendar]), "lxml")
            if url.startswith(f"{K}/joomsport_team/") and f"sid={lg['sid']}&" in url:
                club = url.split("/joomsport_team/")[1].split("/")[0]
                return BeautifulSoup(self.list(key, [g for g in self.games[key] if club in (slug(g["home"]), slug(g["away"])) and g["url"] not in self.off_clubs]), "lxml")
        raise AssertionError(f"not a page of KHU: {url}")

    def pages(self):
        """What was asked since the last time: (calendar pages, club pages, tables)."""
        cal, clubs = sum("action=calendar" in u for u in self.asked), sum("/joomsport_team/" in u for u in self.asked)
        n, self.asked = (cal, clubs, len(self.asked) - cal - clubs), []
        return n


calendar = lambda key: sc.LEAGUES[key]["url"].rstrip("/") + "/?action=calendar&jslimit=0"
khu = Khu()
sc.fetch_page, sc.try_alt_urls = khu.fetch, lambda league: (khu.fetch(league["url"]), league["url"])
main.polite_delay = sc.polite_delay = lambda: None
saves, sent = [], []
_save = db.save_fixtures_results
db.save_fixtures_results = lambda *a, **k: (saves.append(1), _save(*a, **k))
main.matchday_push.send_events = lambda events, *a, **k: sent.extend((e["kind"], e["match"]["home_team"], e["score"]) for e in events)
said = []
class Listen(logging.Handler):
    def emit(self, r): said.append(r.getMessage())
main.logger.addHandler(Listen())

PLM, SLM, SZ, PLW = "premier_league_men", "super_league_men", "national_league_men_sz", "premier_league_women"
clubs = {k: [f"{lg['short']} {x}" for x in ("Lions", "Eagles", "Rhinos", "Sharks")] for k, lg in sc.LEAGUES.items()}
def full(): return main.refresh_all_data(force=True)
def shown(bucket, key): return {(m["home_team"], m["away_team"]): (m["home_score"], m["away_score"]) for m in main.cache["fixtures_results"][bucket] if m["league_short"] == sc.LEAGUES[key]["short"]}
def points(key): return {r["team"].split()[-1]: (int(r["played"]), int(r["points"])) for r in main.cache["standings"][key]["standings"]}

print("1. The calendar page and the clubs' pages give the same games")
a, b, x, y = clubs[PLM]
khu.add(PLM, "07-11-2026 14:00", a, b, "2 - 1"); khu.add(PLM, "14-11-2026 13:00", x, y, "1 - 0", live=True); khu.add(PLM, "15-11-2026", b, x)
khu.add(PLM, "21-11-2026 09:00", "Kisumu Youngsters", a); khu.add("super_league_women", "14-11-2026 10:00", "Kenyatta University Ladies", "Lakers", "0 - 3")
cal = sc.scrape_league_calendar(PLM)
g = cal["matches"][0]
check("date, clubs, addresses, badges and score", g == {"matchday": "", "date": "07-11-2026 14:00", "home_team": a, "home_team_url": f"{K}/joomsport_team/plm-lions/?sid=3622",
      "home_logo_url": f"{K}/wp-content/uploads/plm-lions-150x150.jpg", "away_team": b, "away_team_url": f"{K}/joomsport_team/plm-eagles/?sid=3622",
      "away_logo_url": f"{K}/wp-content/uploads/plm-eagles-150x150.jpg", "home_score": 2, "away_score": 1, "state": "FT", "match_url": f"{K}/joomsport_match/plm-plm-lions-vs-plm-eagles/",
      "league": "Premier League Men", "league_short": "PLM", "venue": ""}, g)
check("a game that is on, one to come, KHU's round heading left out", [(m["state"], m["home_score"]) for m in cal["matches"]] == [("FT", 2), ("LIVE", 1), ("NS", None), ("NS", None)] and cal["total"] == 4, cal["matches"])
check("names are corrected, a club KHU lists in the wrong league is left out", cal["matches"][3]["home_team"] == "Kisumu Youngstars" and sc.scrape_league_calendar("super_league_women")["matches"] == [])
via = sc.scrape_league_results_via_teams(PLM, sc.scrape_standings(PLM)["standings"])
by = lambda ms: sorted(ms, key=lambda m: m["match_url"])
check("the clubs' pages: the same games, each once, no field different", by(via["matches"]) == by(cal["matches"]) and via["teams_fetched"] == 5 and not via["incomplete"], via)
khu.down.add(calendar(PLM)); check("a page that does not answer is an error, not an empty league", "error" in sc.scrape_league_calendar(PLM)); khu.down.clear()
khu.games = {k: [] for k in sc.LEAGUES}

print("2. A full refresh")
for k, (a, b, x, y) in clubs.items():
    khu.add(k, "07-11-2026 14:00", a, b, "2 - 1"); khu.add(k, "08-11-2026 14:00", x, y, "0 - 0")
    khu.add(k, "14-11-2026 13:00", a, x); khu.add(k, "14-11-2026 16:00", b, y); khu.add(k, "21-11-2026 14:00", a, y)
khu.pages(); full()
check("two pages per league: the table and the calendar", khu.pages() == (8, 0, 8))
check("every game of every league is there", all(len(shown("results", k)) == 2 and len(shown("fixtures", k)) == 3 for k in clubs) and main.cache["status"] == "live")
check("nothing is told to anybody the first time", sent == [], sent)

print("3. The calendar page is not taken at its word")
gone = khu.games[PLM][0]["url"]
khu.off_calendar.add(gone); said.clear(); full()
check("a game we have is missing there: that league's clubs are asked, and it stays", khu.pages() == (8, 4, 8) and len(shown("results", PLM)) == 2 and any("1 of the 5 games we have are not on it" in s for s in said), said)
khu.off_clubs.add(gone); khu.down = {"/plm-sharks/"}; full()
check("one of the clubs' pages fails: nobody can say the game has gone, it stays", khu.pages() == (8, 4, 8) and len(shown("results", PLM)) == 2 and PLM in main.cache["fixtures_results"]["stale_leagues"])
khu.down.clear(); full()
check("no page has it any more: it goes", khu.pages()[1] == 4 and len(shown("results", PLM)) == 1)
full(); check("and after that the calendar page is enough again", khu.pages() == (8, 0, 8))
khu.off_calendar.clear(); khu.off_clubs.clear(); full(); check("back on KHU's site, back in the app", len(shown("results", PLM)) == 2 and khu.pages()[1] == 0)
khu.down = {calendar(SLM)}; khu.games[SLM][3]["score"] = "4 - 4"; full()
check("a calendar page that fails: the clubs' pages have the new result", khu.pages() == (8, 4, 8) and shown("results", SLM)[(clubs[SLM][1], clubs[SLM][3])] == (4, 4) and main.cache["status"] == "live")
khu.off_calendar = {g["url"] for g in khu.games[SLM]}; khu.off_clubs = set(khu.off_calendar); khu.down.clear(); full()
check("pages that suddenly list nothing do not empty the league", len(shown("results", SLM)) == 3 and SLM in main.cache["fixtures_results"]["stale_leagues"] and main.cache["status"] == "live")
khu.off_calendar.clear(); khu.off_clubs.clear(); full()
before = main.cache["fixtures_results"]; khu.pages(); khu.down = {"all"}
ok = main.refresh_fixtures_results(); n = khu.pages()
check("KHU's site is down: everything stays, and after two leagues the clubs are not asked", ok is False and all(main.cache["fixtures_results"][q] == before[q] for q in ("results", "fixtures", "live")) and n == (8, 4, 0), (ok, n))
khu.down.clear(); full(); khu.pages()

print("4. When a quick look is worth it")
def on(*games, now=NOW):
    held, main.cache["fixtures_results"] = main.cache["fixtures_results"], {b: [{"league_short": s, "date": d, "state": st} for b2, s, d, st in games if b2 == b] for b in ("live", "fixtures", "results")}
    out = [sc.LEAGUES[k]["short"] for k in main._leagues_on(now)]
    main.cache["fixtures_results"] = held
    return out
check("a game has started and has no result: yes; it starts later, or was yesterday: no",
      on(("fixtures", "PLM", "14-11-2026 13:00", "NS"), ("fixtures", "SLM", "14-11-2026 16:00", "NS"), ("fixtures", "PLW", "13-11-2026 13:00", "NS")) == ["PLM"])
check("the final is in: for three hours after the start, KHU may still correct it",
      on(("results", "PLM", "14-11-2026 11:45", "FT"), ("results", "SLM", "14-11-2026 11:15", "FT")) == ["PLM"])
check("no result six hours after the start: still yes, until midnight", on(("fixtures", "PLM", "14-11-2026 08:30", "NS")) == ["PLM"] and on(("fixtures", "PLM", "14-11-2026 08:30", "NS"), now=NOW + timedelta(days=1)) == [])
check("a game shown as live: yes, whatever its date says", on(("live", "PLW", "01-11-2026 13:00", "LIVE")) == ["PLW"])
check("only a day is given: from the morning on", on(("fixtures", "NLM-WZ", "14-11-2026", "NS")) == ["NLM-WZ"])
check("dates in the PDF's form count too; no date does not", on(("fixtures", "PLM", "2026-11-14 13:00", "NS"), ("fixtures", "SLM", "", "NS")) == ["PLM"])

print("5. The quick look on a big match day")
saves.clear(); sent.clear()
check("32 clubs, a game on in all eight leagues: eight pages", main.refresh_live_watch() is True and khu.pages() == (8, 0, 0))
check("nothing new: nothing is written, nobody is told", not saves and not sent, (saves, sent))
khu.games[PLM][2].update(score="1 - 0", live=True); main.refresh_live_watch()
check("a game goes live", shown("live", PLM) == {(clubs[PLM][0], clubs[PLM][2]): (1, 0)} and sent == [("live", clubs[PLM][0], (1, 0))] and len(saves) == 1 and khu.pages() == (8, 0, 0), sent)
khu.games[PLM][2]["score"] = "2 - 0"; sent.clear(); main.refresh_live_watch(); main.refresh_live_watch()
check("a goal: told once", sent == [("goal", clubs[PLM][0], (2, 0))], sent)
khu.off_calendar.add(khu.games[PLM][0]["url"]); khu.games[PLM][2]["score"] = "2 - 1"; khu.pages(); main.refresh_live_watch()
check("a game missing from the calendar page stays, without asking the clubs, and what is new still shows", len(shown("results", PLM)) == 2 and khu.pages() == (8, 0, 0)
      and shown("live", PLM) == {(clubs[PLM][0], clubs[PLM][2]): (2, 1)}, shown("live", PLM)); khu.off_calendar.clear()
khu.games[PLM][2].update(live=False); khu.games[PLW][2]["score"] = "0 - 3"; sent.clear(); khu.pages()
old = points(PLM); main.refresh_live_watch()
check("two finals: both are in the results, and told", shown("results", PLM)[(clubs[PLM][0], clubs[PLM][2])] == (2, 1) and shown("results", PLW)[(clubs[PLW][0], clubs[PLW][2])] == (0, 3)
      and not shown("live", PLM) and sorted(k for k, *_ in sent) == ["ft", "ft"], sent)
check("their two tables are read again, and only those", khu.pages() == (8, 0, 2) and old["Lions"] == (1, 3) and points(PLM)["Lions"] == (2, 6) and points(PLW)["Rhinos"] == (2, 4), points(PLM))
sent.clear(); full(); check("the full refresh after it tells nobody again", sent == [], sent); khu.pages()
khu.games[PLM][4]["date"] = "14-11-2026 13:30"; main.refresh_live_watch()
check("a game KHU moves to today is there once", sum(m["match_url"] == khu.games[PLM][4]["url"] for q in ("fixtures", "results", "live") for m in main.cache["fixtures_results"][q]) == 1)

print("6. Leagues without a game on stay exactly as they are")
sz = clubs[SZ]
main.matchday_push.kenya_now = lambda: datetime(2026, 11, 14, 12, 0)
for k in clubs:
    if k != PLM: khu.games[k][2]["date"] = "14-11-2026 13:00"
khu.games[PLM][2]["date"] = "14-11-2026 11:00"; full(); khu.pages()
r = c.post("/api/admin/match-corrections/set", headers=ADMIN, json={"league_short": "NLM-SZ", "date": "2026-11-07", "home_team": sz[0], "away_team": sz[1], "hide": True})
r2 = c.post("/api/admin/match-corrections/set", headers=ADMIN, json={"league_short": "NLM-SZ", "date": "2026-11-08", "home_team": sz[2], "away_team": sz[3], "new_home_score": 5, "new_away_score": 0})
r3 = c.post("/api/admin/results/add", headers=ADMIN, json={"league_short": "NLM-SZ", "home_team": sz[1], "away_team": sz[3], "date": "2026-11-13 16:00", "home_score": 1, "away_score": 0, "scorers": [], "cards": []})
check("a hidden game, a corrected one and a result entered by hand", (r.status_code, r2.status_code, r3.status_code) == (200, 200, 200), (r.text, r2.text, r3.text))
full(); khu.pages()
games, table = [dict(m) for q in ("results", "fixtures", "live") for m in main.cache["fixtures_results"][q] if m["league_short"] == "NLM-SZ"], points(SZ)
check("(the table counts them)", table == {"Rhinos": (1, 3), "Eagles": (1, 3), "Lions": (0, 0), "Sharks": (2, 0)}, table)
khu.games[PLM][2]["score"] = "3 - 3"; ok = main.refresh_live_watch()
check("a quick look at another league reads one calendar and one table", ok is True and khu.pages() == (1, 0, 1) and shown("results", PLM)[(clubs[PLM][0], clubs[PLM][2])] == (3, 3))
after = [dict(m) for q in ("results", "fixtures", "live") for m in main.cache["fixtures_results"][q] if m["league_short"] == "NLM-SZ"]
check("games and table of the league with the edits are the same as before", after == games and points(SZ) == table, (points(SZ), [m for m in after if m not in games]))
check("the corrections still count as in use", len(main._corrections_applied) == 2, main._corrections_applied)

print("7. When KHU does not answer")
khu.down = {calendar(PLM)}; before = main.cache["fixtures_results"]
check("the look gives nothing: everything stays", main.refresh_live_watch() is False and main.cache["fixtures_results"] is before and khu.pages() == (1, 0, 0))
main.refresh_live_watch(); khu.pages()
check("after two of those it waits for a full refresh that works", main.refresh_live_watch() is False and khu.pages() == (0, 0, 0))
khu.down.clear(); full(); khu.pages()
check("and then looks again", main.refresh_live_watch() is True and khu.pages()[0] == 1)
main.matchday_push.kenya_now = lambda: NOW + timedelta(hours=2)
khu.down = {"all"}; main.refresh_live_watch()
check("with games on in eight leagues it stops after the second page", khu.pages() == (2, 0, 0)); khu.down.clear(); full(); khu.pages()
db.should_attempt_scrape, was = (lambda cooldown_seconds=300: False), db.should_attempt_scrape
check("circuit breaker open: no look", main.refresh_live_watch() is False and khu.pages() == (0, 0, 0)); db.should_attempt_scrape = was
main._refresh_lock.acquire(); check("a full refresh is running: no look", main.refresh_live_watch() is False and khu.pages() == (0, 0, 0)); main._refresh_lock.release()
main.matchday_push.kenya_now = lambda: NOW + timedelta(days=3)
check("no game on: no look", main.refresh_live_watch() is False and khu.pages() == (0, 0, 0))
jobs = {j.id: j for j in main.scheduler.get_jobs()}
look, whole = jobs["live_watch"], next(j for j in jobs.values() if j.func is main.refresh_all_data)
start = lambda j: j.next_run_time.replace(tzinfo=None)
clash = min(abs((start(look) + timedelta(minutes=2 * i) - start(whole) - timedelta(minutes=15 * n)).total_seconds()) for i in range(60) for n in range(8))
check("a look never starts together with a full refresh", clash >= 25, clash)

print("8. The archive holds each game once")
db.save_pdf_fixtures([{"league_short": "PLM", "league": "Premier League Men", "home_team": clubs[PLM][0], "away_team": clubs[PLM][1], "date": "2026-11-07 14:00", "venue": "City Park", "match_no": "12",
                       "home_score": None, "away_score": None, "state": "NS", "match_url": "", "home_team_url": "", "away_team_url": "", "source": "pdf"}], "cal.pdf")
full()
key = "|".join(["PLM", clubs[PLM][0].lower(), clubs[PLM][1].lower(), "2026-11-07"])
row = next(r[4] for r in db.load_played_archive() if r[0] == key)
check("KHU's copy with its page, and the ground from the PDF", (row["home_score"], row["match_url"], row["venue"], row["match_no"], row.get("source")) == (2, khu.games[PLM][0]["url"], "City Park", "12", None), row)
said.clear(); full()
check("the next refresh has nothing to write there", not any("Match archive" in s for s in said), [s for s in said if "archive" in s])
row = next(r[4] for r in db.load_played_archive() if r[0].startswith("NLM-SZ|") and r[0].endswith("2026-11-13"))
check("a result entered by hand is there as ours", row["source"] == "manual" and row["home_score"] == 1, row)

print()
print("ALL CHECKS PASSED" if not fails else f"FAILED: {len(fails)} -> {fails}")
sys.exit(1 if fails else 0)
