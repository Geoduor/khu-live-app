"""Checks of the season calendar: the seed file, the play-offs' games among the fixtures and the games without a score."""
import json, os, re, sys, tempfile, logging
logging.disable(logging.CRITICAL)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
db.init_db()
import main
import pdf_fixtures as pf
from fastapi.testclient import TestClient

main.scheduler.pause()
c = TestClient(main.app)
fails = []


def check(name, ok, detail=""):
    print(("  [PASS] " if ok else "  [FAIL] ") + name + ("" if ok else f"  ->  {str(detail)[:400]}"))
    if not ok:
        fails.append(name)


print("1. The seed file")
seed = json.load(open("pdf_fixtures_seed.json", encoding="utf-8"))["matches"]
day = lambda m: (m["league_short"], m["home_team"], m["away_team"], m["date"][:10])
odd = [m for m in seed if not (m["league_short"] in main.LEAGUES_BY_SHORT and m["league"] == main.LEAGUES_BY_SHORT[m["league_short"]]["name"]
       and m["home_team"] and m["away_team"] and m["home_team"] != m["away_team"] and re.fullmatch(r"202[67]-\d\d-\d\d \d\d:\d\d", m["date"]))]
check("every game has its league, two clubs and a start", seed and not odd, odd[:2])
check("no game is in it twice", len({day(m) for m in seed}) == len(seed))
check("clubs are written as in KHU's tables", all(pf._correct_pdf_team_name(n, m["league_short"]) == n for m in seed for n in (m["home_team"], m["away_team"])))
jan = [m for m in seed if m["date"] >= "2027"]
check("the Eastern Zone's last game: Gorillas v Black Tigers, 24 January", [(m["home_team"], m["away_team"], m["date"], m["venue"], m["match_no"]) for m in jan]
      == [("Gorillas", "Black Tigers", "2027-01-24 15:00", "Utalii Sports Club", "524")], jan)

print("2. The store follows the file")
one = {**seed[0], "home_team": "Moved Away", "match_no": "1"}
db.save_pdf_fixtures([one], source_file="pdf_fixtures_seed.json")
db.save_pdf_fixtures([{**one, "home_team": "By Hand"}], source_file=db.ADMIN_FIXTURE_SOURCE)
main.seed_pdf_fixtures_from_file()
names = {m["home_team"] for m in db.load_pdf_fixtures()}
check("a game the file no longer has goes; one entered by hand stays", "Moved Away" not in names and "By Hand" in names and len(db.load_pdf_fixtures()) == len(seed) + 1)

print("3. Names")
name = pf._correct_pdf_team_name
check("the same words can be another club in another league", name("MSC Men", "NLM-EZ") == "Mombasa Sports Club" and name("Daystar Uni Men", "NLM-EZ") == "Daystar University Men"
      and name("Parklands Sports Club -  Legacy", "NLM-EZ") == "Parklands Sports Club \u2013 Legacy" and name("Masai Mara", "NLM-CZ") == "Maasai Mara Hockey Team" and name("Dukes", "") == "Dukes")

print("4. Games without a score")
table = lambda short, *clubs: {"short": short, "standings": [{"team": t, "position": str(i + 1)} for i, t in enumerate(clubs)]}
main.cache["standings"] = {"national_league_men_cz": table("NLM-CZ", "JKUAT", "Multimedia University", "Chuka University", "Thika Rovers")}
row = lambda home, away, date, hs=None, as_=None, **more: {"league_short": "NLM-CZ", "league": "Central", "home_team": home, "away_team": away, "date": date, "home_score": hs, "away_score": as_, "state": "NS" if hs is None else "FT", **more}
main.cache["fixtures_results"] = {"fixtures": [], "live": [], "results": [row("JKUAT", "Multimedia University", "14-11-2026 13:00", 1, 0), row("Thika Rovers", "Chuka University", "01-11-2026 10:00", 2, 2),
                                                                         row("Thika Rovers", "Chuka University", "15-11-2026 10:00", 0, 1)]}
db.archive_matches([main._archive_item(m) for m in [
    row("JKUAT Men", "MMU Men", "2026-10-04 10:00"),             # moved to November and played
    row("Chuka Uni", "Thika Rovers", "2026-11-21 13:00"),        # played with the sides changed: two results in all
    row("MMU Men", "JKUAT Men", "2026-10-10 10:00"), row("Multimedia University", "JKUAT", "2026-11-22 10:00", venue="Karen"),  # moved once, still no score
    row("Chuka Uni", "JKUAT Men", "2027-03-01 10:00")]])         # still to come
get = lambda **q: c.get("/api/matches/history", params={"kind": "fixtures", "season": "now", **q}).json()
main.datetime = type("Clock", (main.datetime,), {"now": classmethod(lambda cls, tz=None: cls(2026, 12, 29, 12, tzinfo=tz))})
r = get()
check("only the one that really has none, on its last day, with the clubs' names and its ground", [(m["home_team"], m["away_team"], m["date"], m.get("venue")) for m in r["matches"]]
      == [("Multimedia University", "JKUAT", "2026-11-22 10:00", "Karen")] and r["total"] == 1, r["matches"])
check("found by league and by club", get(league="NLM-CZ")["total"] == get(team="multimedia")["total"] == 1 and get(league="PLM")["total"] == get(team="Thika")["total"] == 0)
check("page after page", get(offset=1)["matches"] == [] and get(offset=1)["total"] == 1)

print("5. The play-offs among the fixtures")
main.cache["fixtures_results"]["fixtures"] = [row("Chuka University", "JKUAT", "2027-01-10 10:00")]
fx = c.get("/api/fixtures").json()["fixtures"]
check("after the league's games, with day, time, ground and round", len(fx) == 9 and [fx[1][k] for k in ("home_team", "away_team", "date", "venue", "matchday", "playoff")]
      == ["1st, Eastern Zone", "2nd, Central Zone", "2027-01-29 15:00", "Impala Club", "Quarter-final", "QF1"], fx[1:2])
check("they are not saved with the league's games", all(not m.get("playoff") for m in main.cache["fixtures_results"]["fixtures"]))
page = c.get("/api/seo/fixtures").text
check("Google's page of the fixtures lists them, without making an event of a place in a table", "1st, Eastern Zone" in page and "National League Men \u2014 Play-offs" in page and '"1st, Eastern Zone' not in page)
page = c.get("/api/seo/leagues/national-league-men-cz").text
check("the zones' pages answer when they are", "When are the National League play-offs?" in page and "The quarter-finals are on Friday 29 January 2027, the semi-finals on Saturday 30 January 2027 and the final on Sunday 31 January 2027 at 11:00 at Impala Club." in page)

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
