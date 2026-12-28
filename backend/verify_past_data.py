"""Older seasons kept in backend/past_data/: the files make sense (real clubs, dates and scores, nothing twice,
tables that add up), they reach the database once without touching what is there, and the app and the search
pages show them correctly."""
import collections, datetime, json, os, re, sys, tempfile, logging
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import past_data as pd
import past_seasons as ps
import team_history as th
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if why and not ok else ""))
    if not ok: fails.append(label)


print("1. The files")
docs = [json.load(open(os.path.join(pd.FOLDER, f), encoding="utf-8")) for f in sorted(os.listdir(pd.FOLDER)) if f[0] == "2"]
meta, clubs = ps.league_meta(), pd.clubs()
check("seasons 2009, 2016 to 2019 and 2023 to 2025", [d["season"] for d in docs] == ["2009", "2016", "2017", "2018", "2019", "2023", "2024", "2025"])
bad, seen, undated = [], set(), 0
for d in docs:
    year = int(d["season"])
    for r in d["matches"]:
        lg, when, home, hs, as_, away = r[:6]
        rest = r[6:] + [""] * (4 - len(r[6:]))
        if lg not in meta: bad.append(("league", r))
        if home == away or home not in clubs or away not in clubs: bad.append(("club", r))
        if not all(isinstance(x, int) and 0 <= x <= 40 for x in (hs, as_)): bad.append(("score", r))
        if len(r) > 10 or (r[6:] and not str(r[-1])): bad.append(("shape", r))
        if rest[3] and not re.fullmatch(r"[a-z0-9_-]{5,200}", rest[3]): bad.append(("page", r))
        if when == d["season"]:
            undated += 1
            key = (lg, home, away, when)
        else:
            try:
                day = datetime.datetime.strptime(when, "%Y-%m-%d %H:%M" if " " in when else "%Y-%m-%d")
            except ValueError:
                bad.append(("date", r)); continue
            # a season starts in its own year and can run into the next one, but never into the future
            if day.year not in (year, year + 1) or day > datetime.datetime(2026, 12, 27): bad.append(("year", r))
            key = (lg, home, away, when[:10])
        if key in seen: bad.append(("twice", r))
        seen.add(key)
check("every match: known league, two known clubs, a score, a date in its season, listed once", not bad, bad[:5])
check("1,294 results in all; only the 27 of 2019 have no date", len(seen) == 1294 and undated == 27, (len(seen), undated))
check("no club twice under two spellings", len({re.sub(r"[^a-z]", "", c.lower()) for c in clubs}) == len(clubs))
check("badges and pages of clubs are plain names, never whole addresses",
      all(re.fullmatch(r"[a-z0-9-]*", c.get("page", "")) and re.fullmatch(r"(20\d\d/\d\d/[\w.\-]+)?", c.get("badge", "")) for c in clubs.values()))


def table_from(matches, short):
    t = collections.defaultdict(lambda: [0] * 7)
    for r in matches:
        if r[0] != short: continue
        for club, f, a in ((r[2], r[3], r[4]), (r[5], r[4], r[3])):
            x = t[club]
            x[0] += 1; x[1 if f > a else 2 if f == a else 3] += 1; x[4] += f; x[5] += a; x[6] += 3 if f > a else 1 if f == a else 0
    return t


sums, order, rebuilt, links = [], [], [], []
for d in docs:
    for lg in d["leagues"]:
        rows, name = lg.get("table") or [], (d["season"], lg["short"])
        if (lg["table_from"] == "none") == bool(rows): sums.append((name, "table_from"))
        for club, pl, w, dr, lo, gf, ga, pts, *gd in rows:
            if club not in clubs: sums.append((name, club))
            # KHU counted three games of the 2017 pools as played without ever giving their result
            if pts != 3 * w + dr or pl - (w + dr + lo) not in ((0, 1) if lg["table_from"] == "khu" else (0,)): sums.append((name, club))
        if any(a[7] < b[7] for a, b in zip(rows, rows[1:])): order.append(name)
        if lg["table_from"] == "results":
            mine = table_from(d["matches"], lg["short"])
            got = {r[0]: r[1:8] for r in rows if r[5] is not None}
            if set(got) - set(mine) or any(mine[c] != v for c, v in got.items()): rebuilt.append(name)
            if lg["final"] and lg.get("champion") != rows[0][0]: order.append(name)
            if not sum(1 for r in d["matches"] if r[0] == lg["short"]) <= lg["games"]: rebuilt.append((name, "games"))
        if lg.get("url") and not (lg["url"].startswith("https://") and lg.get("by")): links.append(name)
        if lg.get("champion") and lg["table_from"] == "none" and d["season"] < "2020" and not lg.get("url"): links.append(name)
check("tables add up: three points for a win, one for a draw, and no more results than games", not sums, sums[:6])
check("tables in order of points, champion on top", not order, order)
check("tables worked out from the results still match the results", not rebuilt, rebuilt)
check("a champion named by a newspaper links to its report", not links, links)
d17 = next(d for d in docs if d["season"] == "2017")
same = off = 0
for lg in d17["leagues"]:
    mine = table_from(d17["matches"], lg["short"])
    for r in lg.get("table") or []:
        got = mine[r[0]]
        if got[0] == r[1]:  # all of the club's games are here (KHU's goals are off by up to four for three clubs)
            ok = got[:4] == r[1:5] and got[6] == r[7] and abs(got[4] - r[5]) + abs(got[5] - r[6]) <= 4
            same, off = same + ok, off + (not ok)
check("2017: for clubs with every game here, the games give KHU's own final row", same == 21 and off == 0, (same, off))

print("2. Into the database, once")
db.init_db()
K = "https://www.kenyahockeyunion.org"
row = lambda p, t, pl, pts: {"position": p, "team": t, "played": pl, "won": 0, "drawn": 0, "lost": 0, "goal_diff": 0, "points": pts,
                             "team_logo_url": f"{K}/x/{p}.png"}
# what the live database already holds: 2023 without its men's Super League, and two leagues of 2022 that KHU left empty
box = [{"name": "Group 1", "standings": [row(1, "Western Jaguars", 18, 0), row(2, "Butali Warriors", 18, 0)]}]
db.save_season_snapshot("2022", "2022 season", {"leagues": [
    {"league": "Premier League Men", "short": "PLM", "gender": "men", "tier": 1, "sid": 37, "results": 90, "standings": [row(1, "Butali Warriors", 18, 43)]},
    {"league": "Super League Men", "short": "SLM", "gender": "men", "tier": 2, "sid": 39, "results": 0, "standings": [], "groups": box}]}, "test")
db.save_season_snapshot("2023", "2023 season", {"leagues": [
    {"league": "Premier League Men", "short": "PLM", "gender": "men", "tier": 1, "sid": 476, "results": 88, "standings": [row(1, "Butali Warriors", 18, 43)]}]}, "test")
first18 = next(s for s in pd.load() if s["label"] == "2018")["matches"][0]
edited = {**first18, "home_score": 9, "away_score": 9, "edited": True, "source": "manual"}
db.import_past_matches([(ps.match_key(first18), edited)])
# KHU lists this game of 2024 under its 2023 season as well, and that is where the importer filed it
twice24 = next(m for s in pd.load() if s["label"] == "2024" for m in s["matches"] if m["league_short"] == "SLW")
db.import_past_matches([(ps.match_key(twice24), {**twice24, "season": "2023", "source": "khu", "venue": "City Park"})])
done = pd.apply(db)
check("adds every table and result that is missing", done == {"tables": 21, "matches": 1293}, done)
reads = []
quiet = db.sync_past_matches
db.sync_past_matches = lambda *a: reads.append(a) or quiet(*a)
check("a second start changes nothing, and does not even look at the results", pd.apply(db) == {"tables": 0, "matches": 0} and not reads)
db.sync_past_matches = quiet
saved = lambda key: next((m for m in db.query_match_archive(season="2018", limit=500)["matches"] if m["match_key"] == key), None)
kept = saved(ps.match_key(first18))
check("a result that was already there is never changed", kept.get("edited") and kept["home_score"] == 9)

# A file is corrected: one score, one date, and one game taken out. The app follows; other rows stay as they are.
files, load = pd.load(), pd.load
f18 = next(s for s in files if s["label"] == "2018")
score, moved, out = f18["matches"][5], f18["matches"][6], f18["matches"][7]
old_key = ps.match_key(moved)
f18["matches"] = [{**score, "home_score": 7}, {**moved, "date": "31-12-2018 15:00"}] + [m for m in f18["matches"] if m not in (score, moved, out)]
for lg in f18["leagues"]: lg["version"] = "corrected"
pd.load = lambda: files
again = pd.apply(db)
check("a corrected file corrects the app: score, date, and a game taken out", again["matches"] == 4 and saved(ps.match_key(score))["home_score"] == 7
      and saved(old_key) is None and saved(ps.match_key({**moved, "date": "31-12-2018 15:00"})) and saved(ps.match_key(out)) is None, again)
check("and still never touches a result from elsewhere", saved(ps.match_key(first18))["home_score"] == 9)
pd.load = load
back = pd.apply(db)
check("back to the real files", back["matches"] == 4 and saved(ps.match_key(out)) and len(db.query_match_archive(season="2018", limit=500)["matches"]) == 351, back)
filed = [m for m in db.query_match_archive(season="2024", limit=500)["matches"] if m["league_short"] == "SLW"]
check("a game KHU lists under two seasons is moved to the right one, with its details kept", len(filed) == 1 and filed[0]["venue"] == "City Park"
      and not db.query_match_archive(season="2023", league="SLW")["matches"])
s23 = {lg["short"]: lg for lg in db.get_season_snapshot("2023")["data"]["leagues"]}
check("a season already saved keeps its tables and gains the missing one", s23["PLM"]["standings"][0]["points"] == 43 and len(s23["SLM"]["standings"]) == 12)
main._season_index["at"] = 0
th._INDEX["at"] = 0

print("3. What the app gets")
c = TestClient(main.app)
r = c.get("/api/seasons").json()
by = {s["label"]: s for s in r["seasons"]}
lgs = lambda y: {lg["short"]: lg for lg in by[y]["leagues"]}
check("every season from 2009, newest first, and this season's year", list(by) == [str(y) for y in range(2025, 2008, -1)] and re.fullmatch(r"20\d\d", r["current"]))
check("leagues in order, saying what each one has", [(x["short"], x["table"], x["results"]) for x in by["2017"]["leagues"]]
      == [("PLM", True, 203), ("PLW", True, 105), ("NLM-PO", False, 4), ("NLM-A", True, 69), ("NLM-B", True, 66)],
      [(x["short"], x["table"], x["results"]) for x in by["2017"]["leagues"]])
check("champions of tables, with their points", lgs("2017")["PLM"]["won"]["club"] == "Kenya Police" and lgs("2017")["PLW"]["won"]["points"] == 60
      and lgs("2018")["PLM"]["won"]["points"] == 60 and lgs("2022")["PLM"]["won"] == {"club": "Butali Warriors", "points": 43, "badge": f"{K}/x/1.png", "by": "", "url": "", "now": ""})
check("a table with games missing never gives a champion's points", lgs("2018")["SLM"]["won"]["club"] == "Sailors" and lgs("2018")["SLM"]["won"]["points"] == "")
check("a table that stops half way does not crown its leader", lgs("2009")["PLM"]["won"]["club"] == "Strathmore University" and lgs("2009")["NLM"]["won"] is None)
check("seasons with no table: champions from newspapers, with the link", lgs("2013")["PLM"]["won"]["club"] == "Kenya Police"
      and lgs("2013")["PLM"]["won"]["url"].startswith("https://www.standardmedia.co.ke/") and not lgs("2013")["PLM"]["table"])
check("2019 has the women's champion too", lgs("2019")["PLW"]["won"]["club"] == "Blazers Hockey Club" and lgs("2019")["PLW"]["results"] == 0)
check("seasons that were not played say so", by["2020"]["note"] and by["2021"]["note"] and not by["2020"]["leagues"])
check("leagues that KHU left empty are not offered", "SLM" not in lgs("2022"))
s18 = c.get("/api/seasons/2018").json()["data"]["leagues"]
plm = next(x for x in s18 if x["short"] == "PLM")
check("a season: tables with badges, and a line on where the table comes from", len(plm["standings"]) == 12 and plm["standings"][1]["goal_diff"] == 49
      and plm["standings"][0]["team_logo_url"].startswith("https://") and plm["about"] == "Worked out from the 122 of 132 results we could find. The top three rows are the final figures.", plm["about"])
a = {x["short"]: x["about"] for x in c.get("/api/seasons/2009").json()["data"]["leagues"]}
check("a table from half way through the season is dated", a["PLM"] == "The table as it stood on 30 August 2009." and a["NLW"].startswith("The table as it stood on 30 August 2009. KHU"), a)
check("KHU's own final tables need no explanation", next(x for x in c.get("/api/seasons/2025").json()["data"]["leagues"] if x["short"] == "SLM")["about"] == "")
check("the empty tables of 2022 are gone from its page", [x["short"] for x in c.get("/api/seasons/2022").json()["data"]["leagues"]] == ["PLM"])
h = c.get("/api/matches/history", params={"season": "2017", "league": "PLM", "kind": "results", "limit": 100}).json()
check("results of an old season by league", h["total"] == 203 and h["matches"][0]["home_logo_url"].startswith("https://"))
so = next(m for m in c.get("/api/matches/history", params={"season": "2017", "league": "NLM-PO"}).json()["matches"] if m["home_score"] == m["away_score"] == 2)
check("a play-off decided on shoot-outs says so", so["score_note"] == "Multimedia University won 3-2 on shoot-outs" and so["matchday"] == "Semi-final")
t = c.get("/api/teams/history", params={"name": "Blazers Hockey Club", "league": "PLW"}).json()
check("Blazers' page includes their years as Telkom Orange", {"2017", "2018"} <= {s["season"] for s in t["seasons"]}
      and next(s for s in t["seasons"] if s["season"] == "2017")["played"] >= 19)
hh = c.get("/api/matches/h2h", params={"a": "Butali Warriors", "b": "Kenya Police", "league": "PLM"}).json()
check("old meetings count in the head-to-head", hh["played"] >= 4 and any(m["season"] == "2017" for m in hh["matches"]))
hon = {s["label"]: s for s in c.get("/api/history/honours").json()["seasons"]}
check("older copies of the app still get their champions", {"short": "PLM", "league": "Premier League Men", "champion": "Kenya Police", "points": 77}
      in hon["2017"]["champions"], hon["2017"]["champions"][:1])

print("4. Search pages")
x = c.get("/api/seo/seasons").text
check("champions year by year with links to the tables", '<a href="/seasons/2017">2017</a>' in x and "Telkom Orange" in x and '<td class="t">2013</td>' in x
      and "Kenya hockey champions from 2009 to 2023" in x)
check("newspapers are credited", 'href="https://nation.africa/kenya/sports/hockey/' in x and 'rel="nofollow noopener"' in x)
x = c.get("/api/seo/seasons/2018").text
check("a season's page: who won, the table, where it comes from", "Butali Warriors won the Premier League Men with 60 points." in x
      and "Worked out from the 122 of 132 results we could find." in x and "Sailors won the Super League Men." in x and 'href="/#/table/2018"' in x)
x = c.get("/api/seo/seasons/2019").text
check("a season with an early table is not called final", "<h1>Kenya hockey 2019 season: league tables</h1>" in x and "Blazers Hockey Club won the Premier League Women." in x)
check("a season with no table is not offered to Google", "noindex" in c.get("/api/seo/seasons/2016").text and "noindex" not in x)
x = c.get("/api/seo/sitemap.xml").text
check("sitemap: seasons with tables only", all(f"/seasons/{y}<" in x for y in ("2009", "2017", "2018", "2019", "2025")) and "/seasons/2016<" not in x)

print("Badges of clubs that leave the leagues")
before, UP = dict(pd.clubs()), f"{K}/wp-content/uploads/"
old_table = lambda *rows: [{"label": "2027", "data": {"leagues": [{"short": "SLM", "standings": [{"team": t, "team_url": u, "team_logo_url": b, "points": 3} for t, u, b in rows]}]}}]
pd.learn(old_table(("Brand New Club", f"{K}/joomsport_team/brand-new-club/?sid=9", UP + "2027/01/new-150x150.png"), ("Dedan Kimathi University", "", UP + "2027/01/dkut.png"),
                   ("KENYA POLICE HC", f"{K}/joomsport_team/{before['Kenya Police']['page']}/", ""), ("Grey Club", "", UP + "teams_st.png"), ("Butali Warriors", "", UP + "2027/01/other.png")))
check("a club the files do not know keeps its page and badge", (pd.page("Brand New Club"), pd.badge("Brand New Club")) == (f"{K}/joomsport_team/brand-new-club/", UP + "2027/01/new-150x150.png"))
check("a known club without a badge gets one, one that has it keeps it", pd.badge("Dedan Kimathi University") == UP + "2027/01/dkut.png" and pd.badge("Butali Warriors") == UP + before["Butali Warriors"]["badge"])
check("an old spelling never takes a club's page, and the grey stand-in is no badge", "page" not in pd.clubs().get("KENYA POLICE HC", {}) and pd.badge("Grey Club") == "")

print("\n" + ("ALL PAST DATA CHECKS PASSED" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
