"""Match-day push alerts (kick-off soon, live, goal, full time). Offline: no network, no real pushes.
Run:  python verify_matchday_push.py"""
import os, sys, json, tempfile, logging
from datetime import datetime, timedelta, timezone
logging.getLogger("apscheduler").setLevel(logging.ERROR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("KHU_LIVE_WATCH_MINUTES", "2")
os.environ["VAPID_PRIVATE_KEY_RAW_B64URL"] = os.environ.get("VAPID_PRIVATE_KEY_RAW_B64URL") or "x"
os.environ["VAPID_PUBLIC_KEY_B64URL"] = os.environ.get("VAPID_PUBLIC_KEY_B64URL") or "y"

_TMP = tempfile.mkdtemp()
import database as db
db.DB_PATH = os.path.join(_TMP, "t.db")
db.init_db()
import push
push.DB_PATH = db.DB_PATH
import matchday_push as mp

fails = 0
def check(name, ok, detail=""):
    global fails
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    fails += (not ok)

NOW = datetime(2026, 6, 13, 15, 10)  # Kenya time
TODAY = NOW.strftime("%d-%m-%Y")
KHU = "https://kenyahockeyunion.org/joomsport_match/"
def M(h, a, st, hs=None, as_=None, d=f"{TODAY} 15:00", url=True, team_urls=True):
    return {"home_team": h, "away_team": a, "state": st, "home_score": hs, "away_score": as_, "date": d,
            "league_short": "PLM", "league": "Premier League Men",
            "match_url": f"{KHU}{h.lower()}-v-{a.lower()}/" if url else "",
            "home_team_url": f"https://kenyahockeyunion.org/joomsport_team/{h.lower()}/" if team_urls else "",
            "away_team_url": f"https://kenyahockeyunion.org/joomsport_team/{a.lower()}/" if team_urls else ""}
def snap(fixtures=(), live=(), results=()):
    return {"fixtures": list(fixtures), "live": list(live), "results": list(results)}
kinds = lambda evs: sorted(e["kind"] for e in evs)

print("1. Score events (live / goal / full time)")
check("no baseline -> nothing (cannot tell what is new)", mp.detect_score_events({}, snap(live=[M("A", "B", "LIVE", 0, 0)]), NOW) == [])
check("first time live -> live",
      kinds(mp.detect_score_events(snap(fixtures=[M("A", "B", "NS")]), snap(live=[M("A", "B", "LIVE", 0, 0)]), NOW)) == ["live"])
check("finished match flickering back to live -> nothing",
      mp.detect_score_events(snap(results=[M("A", "B", "FT", 2, 1)]), snap(live=[M("A", "B", "LIVE", 2, 1)]), NOW) == [])
ev = mp.detect_score_events(snap(live=[M("A", "B", "LIVE", 1, 0)]), snap(live=[M("A", "B", "LIVE", 2, 0)]), NOW)
check("score goes up -> goal with the new score", kinds(ev) == ["goal"] and ev[0]["score"] == (2, 0))
check("two goals between checks -> one alert with the latest score",
      [e["score"] for e in mp.detect_score_events(snap(live=[M("A", "B", "LIVE", 1, 0)]), snap(live=[M("A", "B", "LIVE", 2, 1)]), NOW)] == [(2, 1)])
check("score goes down (correction) -> nothing",
      mp.detect_score_events(snap(live=[M("A", "B", "LIVE", 2, 0)]), snap(live=[M("A", "B", "LIVE", 1, 0)]), NOW) == [])
check("score moves sideways (1-0 -> 0-1) -> nothing",
      mp.detect_score_events(snap(live=[M("A", "B", "LIVE", 1, 0)]), snap(live=[M("A", "B", "LIVE", 0, 1)]), NOW) == [])
check("same score -> nothing",
      mp.detect_score_events(snap(live=[M("A", "B", "LIVE", 1, 0)]), snap(live=[M("A", "B", "LIVE", 1, 0)]), NOW) == [])
check("live -> result today -> full time",
      kinds(mp.detect_score_events(snap(live=[M("A", "B", "LIVE", 1, 0)]), snap(results=[M("A", "B", "FT", 2, 0)]), NOW)) == ["ft"])
check("never seen live, result today -> full time",
      kinds(mp.detect_score_events(snap(fixtures=[M("A", "B", "NS")]), snap(results=[M("A", "B", "FT", 3, 3)]), NOW)) == ["ft"])
check("old result arriving late (backfill/PDF/manual) -> nothing",
      mp.detect_score_events(snap(), snap(results=[M("A", "B", "FT", 1, 0, d="01-05-2026 15:00")]), NOW) == [])
check("result already known -> nothing",
      mp.detect_score_events(snap(results=[M("A", "B", "FT", 1, 0)]), snap(results=[M("A", "B", "FT", 1, 0)]), NOW) == [])
check("result without a score -> nothing",
      mp.detect_score_events(snap(), snap(results=[M("A", "B", "FT")]), NOW) == [])
check("same match matched across sources without a match page",
      mp.detect_score_events(snap(live=[M("A", "B", "LIVE", 1, 0, url=False)]), snap(live=[M("A", "B", "LIVE", 1, 0, url=False)]), NOW) == [])

print("2. Kick-off soon")
fx = [M("A", "B", "NS", d=f"{TODAY} 15:30"), M("C", "D", "NS", d=f"{TODAY} 16:00"),
      M("E", "F", "NS", d=f"{TODAY} 15:05"), M("G", "H", "NS", d=TODAY)]
ko = mp.detect_kickoff_events(snap(fixtures=fx), NOW, lead_minutes=30)
check("only the fixture within 30 minutes", [e["match"]["home_team"] for e in ko] == ["A"],
      str([e["match"]["home_team"] for e in ko]))
check("date-only fixture never alerts (start time unknown)",
      mp.detect_kickoff_events(snap(fixtures=[M("G", "H", "NS", d=TODAY)]), NOW.replace(hour=0, minute=1)) == [])

print("3. Wording and links")
r = mp.render({"kind": "goal", "match": M("Strathmore", "USIU", "LIVE", 2, 1), "score": (2, 1)})
check("goal title has teams and score", r["title"] == "Goal: Strathmore 2–1 USIU", r["title"])
check("link opens the match page", r["url"].startswith("/#/results?o=match&u=https%3A%2F%2Fkenyahockeyunion.org"), r["url"])
check("no KHU match page -> our own page of the match", mp.match_link({**M("Gorillas", "Black Tigers", "NS", d="2027-01-24 15:00", url=False), "league_short": "NLM-EZ"}) == "/#/results?o=match&u=game%3Anlm-ez-2027-01-24-gorillas-v-black-tigers")
check("non-KHU match url is never linked", mp.match_link({"match_url": "https://evil.example/x"}) == "/#/results")
r2 = mp.render({"kind": "ft", "match": M("Strathmore", "USIU", "FT", 3, 1), "score": (3, 1)})
check("same match -> same tag (later alert replaces earlier one)", r["tag"] == r2["tag"] and r["tag"].startswith("match-"))
k = mp.render({"kind": "kickoff", "match": M("A", "B", "NS", d=f"{TODAY} 15:30"), "score": None})
check("kick-off wording", k["title"] == "Starting soon: A v B" and "15:30" in k["body"], f"{k['title']} / {k['body']}")
check("no emoji in titles", all(ord(c) < 0x2600 for c in r["title"] + r2["title"] + k["title"]))

print("4. Sending: once only, right audience, safety limits")
push.init_push_table()
FOLLOWER = {"endpoint": "https://fcm.googleapis.com/fcm/send/follower", "keys": {"p256dh": "k", "auth": "a"}}
OTHER = {"endpoint": "https://fcm.googleapis.com/fcm/send/other", "keys": {"p256dh": "k", "auth": "a"}}
NOFAV = {"endpoint": "https://fcm.googleapis.com/fcm/send/nofav", "keys": {"p256dh": "k", "auth": "a"}}
push.save_subscription(FOLLOWER, ["https://kenyahockeyunion.org/joomsport_team/strathmore/"])
push.save_subscription(OTHER, ["https://kenyahockeyunion.org/joomsport_team/somebody-else/"])
push.save_subscription(NOFAV, [])
sent = []
push.webpush = lambda subscription_info, data, **kw: sent.append((subscription_info["endpoint"].rsplit("/", 1)[1], json.loads(data)))
def who(): return sorted(s[0] for s in sent)

goal = {"kind": "goal", "match": M("Strathmore", "USIU", "LIVE", 1, 0), "score": (1, 0)}
out = mp.send_events([goal])
check("goal goes to followers only (not to no-favourites devices)", who() == ["follower"], str(who()))
check("payload carries title, link and tag", sent and sent[0][1]["title"] == "Goal: Strathmore 1–0 USIU" and sent[0][1]["tag"].startswith("match-"))
sent.clear(); mp.send_events([goal])
check("same alert twice -> sent once", sent == [])
sent.clear(); mp.send_events([{**goal, "score": (2, 0), "match": M("Strathmore", "USIU", "LIVE", 2, 0)}])
check("next goal (new score) -> sent", who() == ["follower"])
by_hand = {"kind": "ft", "match": M("Strathmore", "USIU", "FT", 2, 0, url=False), "score": (2, 0)}  # before KHU has a page for it, and after
sent.clear(); mp.send_events([by_hand]); mp.send_events([{**by_hand, "match": M("Strathmore", "USIU", "FT", 2, 0)}])
check("full time once, though KHU makes the match's page only later", who() == ["follower"], str(who()))
known = {**M("Strathmore", "Vikings", "FT", 1, 0, url=False), "league_short": "PLM"}
sent.clear(); mp.send_events([{"kind": "ft", "match": {**known, "match_url": mp.match_ids(known)[0]}, "score": (1, 0)}])
check("a match that comes with our own page is sent as well", who() == ["follower"], str(who()))
sent.clear(); mp.send_events([{"kind": "live", "match": M("Strathmore", "KU", "LIVE", 0, 0), "score": (0, 0)}])
check("live alert also reaches devices that follow nobody", who() == ["follower", "nofav"], str(who()))
sent.clear(); out = mp.send_events([{"kind": "ft", "match": M("X", "Y", "FT", 1, 0, team_urls=False), "score": (1, 0)}])
check("match without team pages is skipped (cannot target fans)", sent == [] and out["skipped_no_team"] == 1)
sent.clear()
burst = [{"kind": "ft", "match": M(f"T{i}", f"U{i}", "FT", 1, 0), "score": (1, 0)} for i in range(mp.MAX_EVENTS_PER_RUN + 1)]
out = mp.send_events(burst)
check("burst over the limit -> nothing sent", sent == [] and out.get("held_back") == len(burst))
check("held-back alerts are not recorded (nothing marked as sent)", push.claim_event(mp.event_key(burst[0])) is True)
os.environ["MATCHDAY_PUSH_ENABLED"] = "0"
sent.clear(); mp.send_events([{"kind": "ft", "match": M("Strathmore", "Z", "FT", 1, 0), "score": (1, 0)}])
check("MATCHDAY_PUSH_ENABLED=0 switches it off", sent == [])
os.environ.pop("MATCHDAY_PUSH_ENABLED")

print("5. Wired into the live-watch refresh")
import main
main.push.DB_PATH = push.DB_PATH
today_real = (datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=3)).strftime("%d-%m-%Y")
def MS(hs, as_, st="LIVE"):
    return M("Strathmore", "Kenyatta", st, hs, as_, d=f"{today_real} 15:00")
main.cache["fixtures_results"] = {"fixtures": [], "results": [], "live": [MS(0, 0)],
                                  "total_fixtures": 0, "total_results": 0, "total_live": 1}
main.cache["standings"] = {k: {"standings": [{"team": n, "team_url": f"https://kenyahockeyunion.org/joomsport_team/{n.lower()}/"}
                                             for n in ("Strathmore", "Kenyatta")]} for k in list(main.LEAGUES)[:1]}
scraped = {"m": MS(1, 0)}
main.scrape_league_calendar = lambda league_key, season_url="": {"matches": [scraped["m"]]}
main.refresh_standings_for = lambda league_key, data=None: True
main.polite_delay = lambda: None
main.db.save_fixtures_results = lambda *a, **k: None
main.archive_current_matches = lambda: None
main.db.load_pdf_fixtures = lambda: []
main.db.load_manual_results = lambda: []
main.db.load_derived_leagues = lambda: set()
main.db.should_attempt_scrape = lambda cooldown_seconds=300: True
sent.clear()
check("live-watch refresh ran", main.refresh_live_watch() is True)
check("0-0 -> 1-0 sends one goal alert to the follower",
      [(s[0], s[1]["title"]) for s in sent] == [("follower", "Goal: Strathmore 1–0 Kenyatta")], str([(s[0], s[1]["title"]) for s in sent]))
sent.clear(); main.refresh_live_watch()
check("next refresh with the same score sends nothing", sent == [])
scraped["m"] = MS(2, 0, st="FT")
sent.clear(); main.refresh_live_watch()
check("result 2-0 -> full-time alert", [s[1]["title"] for s in sent] == ["Full time: Strathmore 2–0 Kenyatta"], str([s[1]["title"] for s in sent]))

print("6. Kick-off job reads the cache only")
soon = (datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=3) + timedelta(minutes=20)).strftime("%d-%m-%Y %H:%M")
main.cache["fixtures_results"] = {"fixtures": [M("Strathmore", "Daystar", "NS", d=soon)], "live": [], "results": []}
sent.clear(); main._kickoff_alerts_job()
check("starting-soon alert sent to the follower", [s[0] for s in sent] == ["follower"] and sent[0][1]["title"].startswith("Starting soon"))
sent.clear(); main._kickoff_alerts_job()
check("and only once", sent == [])

print("\nRESULT: " + ("all checks passed" if not fails else f"{fails} FAILURE(S)"))
sys.exit(1 if fails else 0)
