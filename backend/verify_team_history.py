"""Team history and head-to-head: all seasons, strict team matching (no Wazalendo Masters in
Wazalendo's record, no men's Lakers in the women's), the right counts, live results included."""
import os, sys, tempfile, logging
os.environ["ADMIN_TOKEN"] = "tok-123"
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import team_history as th
from fastapi.testclient import TestClient

fails = []
def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok: fails.append(label)

db.init_db()
c = TestClient(main.app)
def m(date, h, hs, a, as_, short, season=None, venue=""):
    d = {"date": date, "home_team": h, "away_team": a, "home_score": hs, "away_score": as_, "league_short": short, "venue": venue}
    if season: d["season"] = season
    return d
past = [
    m("12-03-2022 15:00", "Butali Sugar Warriors", 2, "Wazalendo", 2, "PLM", "2022"),
    m("10-04-2023 15:00", "Wazalendo", 1, "Butali Warriors", 3, "PLM", "2023"),
    m("11-05-2023 15:00", "Butali Warriors", 4, "Wazalendo", 0, "PLM", "2023"),
    m("12-05-2024 15:00", "Warriors", 2, "Wazalendo", 1, "PLM", "2024"),               # KHU's short name for Butali
    m("13-05-2024 15:00", "Wazalendo Masters", 5, "Impala", 0, "SLM", "2024"),         # a different team
    m("14-05-2024 15:00", "Lakers Hockey Club", 3, "Blazers Hockey Club", 1, "PLW", "2024"),
    m("15-05-2024 15:00", "Lakers Hockey Club Men", 2, "Kitale Hockey Club", 2, "NLM-WZ", "2024"),
    m("16-05-2024 15:00", "Kisii University Ladies", 1, "Lakers Hockey Club", 0, "SLW", "2024"),
    m("17-05-2025 15:00", "Wazalendo Pearls", 0, "Lakers Hockey Club", 4, "PLW", "2025"),
    m("18-05-2025 15:00", "Blazers Hockey Club", "", "Lakers Hockey Club", "", "PLW", "2025"),  # never played
]
db.import_past_matches([(main._match_key(x), x) for x in past])
current = [
    m("05-12-2026 15:00", "Butali Warriors", 3, "Wazalendo", 1, "PLM", venue="Kakamega"),
    m("06-12-2026 15:00", "Kisii Uni Ladies", 2, "Lakers Hockey Club", 2, "PLW"),
]
main.cache["fixtures_results"] = {"results": current, "fixtures": []}
main.archive_current_matches()
th._INDEX["at"] = 0  # read fresh
# a result scraped after the index was read: shown straight away from the live cache
main.cache["fixtures_results"]["results"].append(m("13-12-2026 15:00", "Wazalendo", 2, "Butali Warriors", 2, "PLM"))

print("Wazalendo, every season")
d = c.get("/api/teams/history", params={"name": "Wazalendo", "league": "PLM"}).json()
seasons = [s["season"] for s in d["seasons"]]
check("seasons newest first, all held seasons", seasons == ["2026", "2024", "2023", "2022"])
allm = [x for s in d["seasons"] for x in s["matches"]]
check("Wazalendo Masters' and Wazalendo Pearls' games are not counted", not any("Impala" == x["opponent"] or x["league_short"] in ("SLM", "PLW") for x in allm))
check("totals across seasons: P6 W0 D2 L4", d["total"] == {"played": 6, "won": 0, "drawn": 2, "lost": 4, "goals_for": 7, "goals_against": 16})
s23 = next(s for s in d["seasons"] if s["season"] == "2023")
check("per-season record (2023: 2 lost, 1–7)", (s23["played"], s23["lost"], s23["goals_for"], s23["goals_against"]) == (2, 2, 1, 7))
x = next(x for x in allm if x["date"] == "2023-04-10")
check("each match: opponent, home/away, score from the team's side, outcome", x["opponent"] == "Butali Warriors" and x["home"] and (x["goals_for"], x["goals_against"], x["outcome"]) == (1, 3, "L"))
check("a result scraped minutes ago is already there", any(x["date"] == "2026-12-13" for x in allm))
check("no match counted twice (archive + live copy)", len({(x["date"], x["opponent"]) for x in allm}) == len(allm))

print("Butali Warriors: short name 'Warriors' counts, a renamed season does not get guessed")
d = c.get("/api/teams/history", params={"name": "Butali Warriors", "league": "PLM"}).json()
allm = [x for s in d["seasons"] for x in s["matches"]]
check("'Warriors' (KHU's short name) is the same team", any(x["date"] == "2024-05-12" and x["outcome"] == "W" for x in allm))
check("'Butali Sugar Warriors' is not merged by guesswork", not any(x["date"] == "2022-03-12" for x in allm))

print("Lakers: the women's club and the men's club stay apart")
d = c.get("/api/teams/history", params={"name": "Lakers Hockey Club", "league": "PLW"}).json()
allm = [x for s in d["seasons"] for x in s["matches"]]
check("women's Lakers: their league games", {x["date"] for x in allm} == {"2024-05-14", "2024-05-16", "2025-05-17", "2026-12-06"})
check("men's Lakers' game is not in the women's record", not any(x["opponent"] == "Kitale Hockey Club" for x in allm))
check("a match never played is not a result", not any(x["date"] == "2025-05-18" for x in allm))
d = c.get("/api/teams/history", params={"name": "Lakers Hockey Club Men", "league": "NLM-WZ"}).json()
check("men's Lakers: only their own game", [x["opponent"] for s in d["seasons"] for x in s["matches"]] == ["Kitale Hockey Club"])

print("Head-to-head")
h = c.get("/api/matches/h2h", params={"a": "Butali Warriors", "b": "Wazalendo", "league": "PLM"}).json()
check("all meetings, newest first", [x["date"] for x in h["matches"]] == ["2026-12-13", "2026-12-05", "2024-05-12", "2023-05-11", "2023-04-10"])
check("counted from team a's side: 4 wins, 1 draw, 0 losses, goals 14–5", (h["played"], h["a_wins"], h["draws"], h["b_wins"], h["a_goals"], h["b_goals"]) == (5, 4, 1, 0, 14, 5))
h2 = c.get("/api/matches/h2h", params={"a": "Wazalendo", "b": "Butali Warriors", "league": "PLM"}).json()
check("the other way round mirrors it", (h2["a_wins"], h2["b_wins"], h2["a_goals"], h2["b_goals"]) == (0, 4, 5, 14))
h3 = c.get("/api/matches/h2h", params={"a": "Butali Warriors", "b": "Wazalendo", "league": "PLM", "before": "2026-12-13"}).json()
check("'before' leaves out the match being looked at and later ones", h3["played"] == 4 and h3["matches"][0]["date"] == "2026-12-05")
h4 = c.get("/api/matches/h2h", params={"a": "Kisii University Ladies", "b": "Lakers Hockey Club", "league": "PLW"}).json()
check("spelling differences across seasons (Kisii Uni / University Ladies)", h4["played"] == 2)
h5 = c.get("/api/matches/h2h", params={"a": "Wazalendo Masters", "b": "Butali Warriors", "league": "SLM"}).json()
check("teams that never met: empty, not an error", h5["played"] == 0 and h5["matches"] == [])
check("bad date refused", c.get("/api/matches/h2h", params={"a": "Aa", "b": "Bb", "before": "13-12-2026"}).status_code == 422)
check("missing team refused", c.get("/api/matches/h2h", params={"a": "Aa"}).status_code == 422)
check("missing team name refused", c.get("/api/teams/history").status_code == 422)

print("Index")
calls = []
orig = db.load_played_archive
def counting(since=""):
    calls.append(since); return orig(since)
th._INDEX["at"] = 0
db.load_played_archive = counting
for _ in range(5):
    c.get("/api/teams/history", params={"name": "Wazalendo", "league": "PLM"})
db.load_played_archive = orig
check("the archive is read once, not on every page open", len(calls) == 1)

# The refresh every ten minutes: a count, then only what is new. Old seasons are not read again and again.
calls.clear()
th._INDEX["full_at"] = 0
th.refresh(counting, db.count_played_archive)
check("the first refresh reads everything", calls == [""])
calls.clear()
th.refresh(counting, db.count_played_archive)
check("nothing new: only counted, nothing read", calls == [])
db.archive_matches([(main._match_key(x), x) for x in [m("20-12-2026 15:00", "Wazalendo", 1, "Sikh Union Nairobi", 0, "PLM")]])
th.refresh(counting, db.count_played_archive)
d = c.get("/api/teams/history", params={"name": "Wazalendo", "league": "PLM"}).json()
check("a new result: only the newest rows are read, and it is on the page", len(calls) == 1 and calls[0] != "" and d["total"]["played"] == 7)
calls.clear()
db.delete_archive_matches([main._match_key(m("20-12-2026 15:00", "Wazalendo", 1, "Sikh Union Nairobi", 0, "PLM"))])
th.refresh(counting, db.count_played_archive)
d = c.get("/api/teams/history", params={"name": "Wazalendo", "league": "PLM"}).json()
check("a deleted result: everything is read again and it is gone", calls[-1:] == [""] and d["total"]["played"] == 6)
main.cache["fixtures_results"]["results"][0]["home_score"] = 5  # the score of a game already in the archive is corrected
d = c.get("/api/teams/history", params={"name": "Butali Warriors", "league": "PLM"}).json()
check("a corrected score shows at once, before the archive has it", d["seasons"][0]["goals_for"] == 7)
main.cache["fixtures_results"]["results"][0]["home_score"] = 3
def broken(*a): raise RuntimeError("db down")
th.refresh(broken)
d = c.get("/api/teams/history", params={"name": "Wazalendo", "league": "PLM"}).json()
check("a failed archive read keeps the last index", d["total"]["played"] == 6)
check("gender from the league code", th.league_gender("PLW") == "women" and th.league_gender("NLM-EZ") == "men" and th.league_gender("") == "")

print()
print("RESULT:", "all checks passed" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
