"""Automatic results for a tournament from the organisers' own Google Sheet.

Set SHEET_FEEDS on the server to one or more lines like

    gesoko-memorial-hockey-tournament-4th-edition=https://docs.google.com/spreadsheets/d/<id>/edit#gid=0

(separate several with a new line, a comma or a semicolon). The sheet must be shared as
"Anyone with the link can view". It is read as CSV every minute while the tournament is on.

What the sheet needs: a header row with the game number ("No."), "Team A" and "Team B", and the
score in either two columns ("Score A" / "Score B", "Goals A" / "Goals B") or one column
("Score" / "Result" / "FT") written like 2-1. A shoot-out can be added as "2-2 (4-3)", or in two
columns whose header says SO / shoot-out / pens.

Rules (the same spirit as the FIH feed and the paste box):
  * A row only ever fills a game that ALREADY exists. Games are found by their number
    (match_id ending in -m<No.>) and the two teams must agree, so a renumbered sheet can't put a
    score on the wrong game. Without a number, the pair of teams must point to exactly one game.
  * A score typed by a person always wins: the sheet fills a game with no score, and only
    corrects a score that the sheet itself wrote earlier.
  * Knockout slots ("Winner QF1", "1st Pool A") take the real team names once the sheet shows them,
    but only names of teams already in that competition.
  * Nothing is ever deleted, no game or team is created, dates and pitches are left alone.
  * Everything in the sheet is untrusted text: scores must be 0-99, sizes are capped, and a failed
    or odd fetch changes nothing.
"""
import csv, io, os, re, difflib, logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, parse_qs
import requests

log = logging.getLogger("sheet_feed")
EAT = timezone(timedelta(hours=3))
MAX_BYTES = 2_000_000
MAX_ROWS = 1000
SOURCE = "sheet-feed"
STATUS = {}   # tournament_id -> {last_run, last_ok, last_error, saved, teams_filled, seen, problems}

_SLOT = re.compile(r"^(winner|loser|runner[- ]?up)\b|^\d+(st|nd|rd|th)\b|^(tbc|tbd|bye)$", re.I)
_SCORE = re.compile(r"^\s*(\d{1,2})\s*[-–—:x]\s*(\d{1,2})"
                    r"(?:\s*\(?\s*(?:so|p|ps|pens?|shoot-?out)?\s*(\d{1,2})\s*[-–—:x]\s*(\d{1,2})\s*(?:so|p|ps|pens?)?\s*\)?)?\s*$", re.I)
_SHEET_ID = re.compile(r"^/spreadsheets/d/([A-Za-z0-9_-]{20,100})(?:/|$)")
_PUB_ID = re.compile(r"^/spreadsheets/d/e/([A-Za-z0-9_-]{20,200})(?:/|$)")


def is_slot(name: str) -> bool:
    """'Winner QF1', '1st Pool A', 'TBC' — knockout slots, not teams."""
    return bool(_SLOT.search((name or "").strip()))


# ---------------------------------------------------------------- config

def csv_url(sheet_url: str):
    """A Google Sheets link (edit, view or 'publish to web') -> its CSV export address, or None."""
    try:
        u = urlparse((sheet_url or "").strip())
    except ValueError:
        return None
    if u.scheme != "https" or u.hostname != "docs.google.com":
        return None
    q = parse_qs(u.query)
    frag = parse_qs(u.fragment)
    gid = (q.get("gid") or frag.get("gid") or [""])[0]
    gid = gid if re.fullmatch(r"\d{1,12}", gid or "") else ""
    m = _PUB_ID.match(u.path)
    if m:
        return f"https://docs.google.com/spreadsheets/d/e/{m.group(1)}/pub?output=csv" + (f"&gid={gid}" if gid else "")
    m = _SHEET_ID.match(u.path)
    if m:
        return f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv" + (f"&gid={gid}" if gid else "")
    return None


def feeds(env=None) -> dict:
    """SHEET_FEEDS -> {tournament_id: csv_url}. Bad entries are ignored."""
    raw = (env if env is not None else os.environ.get("SHEET_FEEDS", "")) or ""
    out = {}
    for part in re.split(r"[\n,;]+", raw):
        if "=" not in part:
            continue
        tid, url = part.split("=", 1)
        tid = tid.strip()
        c = csv_url(url.strip())
        if re.fullmatch(r"[a-z0-9][a-z0-9-]{1,100}", tid) and c:
            out[tid] = c
    return out


# ---------------------------------------------------------------- parsing

def _h(s) -> str:
    return re.sub(r"[^a-z0-9#]+", " ", str(s or "").lower()).strip()


def _find_columns(header: list):
    """Header cells -> column numbers, or None if this isn't the header row."""
    cols = {"no": None, "a": None, "b": None, "cat": None, "score": [], "so": [], "scorers": []}
    for i, cell in enumerate(header):
        h = _h(cell)
        if not h:
            continue
        if cols["no"] is None and re.fullmatch(r"(no|#|s no|match|match no|game|game no|number)", h):
            cols["no"] = i
        elif cols["a"] is None and re.fullmatch(r"(team a|team 1|home|home team|team one)", h):
            cols["a"] = i
        elif cols["b"] is None and re.fullmatch(r"(team b|team 2|away|away team|team two)", h):
            cols["b"] = i
        elif cols["cat"] is None and re.fullmatch(r"(category|division|competition|pool|group)", h):
            cols["cat"] = i
        elif re.fullmatch(r"(home|away|team a|team b|team 1|team 2|a|b)? ?(goal ?)?scorers?", h):
            cols["scorers"].append(i)
        elif re.search(r"\b(so|shoot ?out|shootout|pens?|penalt(y|ies)|strokes?)\b", h):
            cols["so"].append(i)
        elif re.search(r"\b(score|goals?|result|res|ft|full time)\b", h):
            cols["score"].append(i)
    if cols["a"] is None or cols["b"] is None:
        return None
    return cols


def _side(cells, idxs):
    """Two columns -> (a_idx, b_idx): by 'A'/'B'/'home'/'away'/'1'/'2' in the header, else left to right."""
    a = b = None
    for i in idxs:
        h = _h(cells[i]) if i < len(cells) else ""
        if re.search(r"\b(a|home|1)\b", h) and a is None:
            a = i
        elif re.search(r"\b(b|away|2)\b", h) and b is None:
            b = i
    if a is not None and b is not None:
        return a, b
    return (idxs[0], idxs[1]) if len(idxs) == 2 else (None, None)


def _int(v):
    v = str(v if v is not None else "").strip()
    if re.fullmatch(r"\d{1,2}(\.0)?", v):
        return int(float(v))
    return None


# "W.O", "WO", "W/O", "walkover": a walkover's goals, not a player.
WALKOVER = re.compile(r"(w\s*[./]?\s*o\.?|walk[\s-]?over)", re.I)


def is_walkover(name) -> bool:
    return bool(WALKOVER.fullmatch(str(name or "").strip()))


def _names(cell) -> list:
    """'Mary W, Mary W, Jane K' -> one name per goal. Untrusted text: plain names only, capped.
    Walkover marks (W.O) are not players, so they are left out."""
    out = []
    for n in str(cell or "")[:600].split(","):
        n = re.sub(r"[\x00-\x1f<>]", "", n).strip()[:40]
        if n and not is_walkover(n):
            out.append(n.title() if n.isupper() and len(n) > 3 else n)
    return out[:20]


def parse_csv(text: str) -> tuple:
    """CSV text -> (rows, problems). A row: {no, a, b, cat, home_score, away_score, home_so, away_so}."""
    reader = list(csv.reader(io.StringIO(text)))[:MAX_ROWS]
    cols, header = None, None
    for r in reader[:15]:
        cols = _find_columns(r)
        if cols:
            header = r
            break
    if not cols:
        return [], ["No header row with 'Team A' and 'Team B' found."]
    two = _side(header, cols["score"]) if len(cols["score"]) == 2 else (None, None)
    one = cols["score"][0] if len(cols["score"]) == 1 else None
    so2 = _side(header, cols["so"]) if len(cols["so"]) == 2 else (None, None)
    so1 = cols["so"][0] if len(cols["so"]) == 1 else None
    sc2 = _side(header, cols["scorers"]) if len(cols["scorers"]) == 2 else (None, None)
    rows, problems = [], []
    if not cols["score"]:
        problems.append("No score column yet (add 'Score A' and 'Score B', or one 'Score' column like 2-1).")
    start = reader.index(header) + 1
    for r in reader[start:]:
        get = lambda i: (r[i].strip()[:60] if i is not None and i < len(r) else "")
        a, b = get(cols["a"]), get(cols["b"])
        if not a or not b:
            continue
        no = _int(get(cols["no"])) if cols["no"] is not None else None
        noval = get(cols["no"])
        if no is None and re.fullmatch(r"\d{1,3}(\.0)?", noval or ""):
            no = int(float(noval))
        hs = as_ = hso = aso = None
        if two[0] is not None:
            hs, as_ = _int(get(two[0])), _int(get(two[1]))
            if (get(two[0]) or get(two[1])) and (hs is None or as_ is None):
                problems.append(f"Game {no or '?'}: score '{get(two[0])}' / '{get(two[1])}' isn't two whole numbers.")
                hs = as_ = None
        elif one is not None and get(one):
            m = _SCORE.match(get(one))
            if m:
                hs, as_ = int(m.group(1)), int(m.group(2))
                if m.group(3) is not None:
                    hso, aso = int(m.group(3)), int(m.group(4))
            else:
                problems.append(f"Game {no or '?'}: score '{get(one)}' isn't like 2-1.")
        if so2[0] is not None:
            hso, aso = _int(get(so2[0])), _int(get(so2[1]))
        elif so1 is not None and get(so1):
            m = re.fullmatch(r"\s*(\d{1,2})\s*[-–—:x]\s*(\d{1,2})\s*", get(so1))
            if m:
                hso, aso = int(m.group(1)), int(m.group(2))
        rows.append({"no": no, "a": a, "b": b, "cat": get(cols["cat"]), "home_score": hs, "away_score": as_,
                     "home_so": hso, "away_so": aso,
                     "home_scorers": _names(r[sc2[0]] if sc2[0] is not None and sc2[0] < len(r) else ""),
                     "away_scorers": _names(r[sc2[1]] if sc2[1] is not None and sc2[1] < len(r) else "")})
    return rows, problems[:20]


# ---------------------------------------------------------------- team names

_EXPAND = {"dev": "development", "devt": "development", "vets": "veterans", "vet": "veterans", "utd": "united",
           "uni": "university", "univ": "university", "acad": "academy"}
_DROP = {"hc", "fc", "hockey", "club", "sc", "the", "ladies", "women", "men"}


def _norm(name: str) -> str:
    words = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).split()
    words = [_EXPAND.get(w, w) for w in words]
    kept = [w for w in words if w not in _DROP]
    return "".join(kept or words)


def resolve(name: str, teams: list):
    """Sheet spelling -> one of `teams`, or None. Exact after tidying ('Heha', 'BMF HC', 'Chai_Na',
    'Kisumu Vets'), then a close spelling ('Bosongo' -> 'Basongo') only when it clearly beats the rest."""
    if not name or is_slot(name):
        return None
    n = _norm(name)
    if not n:
        return None
    exact = [t for t in teams if _norm(t) == n]
    if len(exact) == 1:
        return exact[0]
    if exact:
        return None
    scored = sorted(((difflib.SequenceMatcher(None, n, _norm(t)).ratio(), t) for t in teams), reverse=True)
    if scored and scored[0][0] >= 0.84 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.08):
        return scored[0][1]
    return None


def _division(stage: str) -> str:
    st = (stage or "").strip()
    return st.split(" – ")[0].strip() if " – " in st else ""


_POOL_SLOT = re.compile(r"^\d+(?:st|nd|rd|th)\s+(?:(?:ladies|women|men)\s+)?(?:pool|group)\s+([a-z])$", re.I)
_WIN_SLOT = re.compile(r"^(?:winner|loser|runner[- ]?up)\s+[a-z]*?(qf|sf)\s*(\d+)$", re.I)


def _no(m) -> int:
    k = re.search(r"-m0*(\d{1,3})$", m.get("match_id") or "")
    return int(k.group(1)) if k else 10**6


def slot_fits(slot: str, team: str, game: dict, matches: list) -> bool:
    """Can `team` really take knockout slot `slot` of `game`? '1st Pool A' takes a team from that
    division's Pool A; 'Winner QF1' takes a team that played that division's first quarter-final.
    A sheet whose rows shift for a moment can't put two pool games' teams into a knockout game."""
    div = _division(game.get("stage"))
    same_div = [m for m in matches if _division(m.get("stage")) == div]
    p = _POOL_SLOT.match((slot or "").strip())
    if p:
        letter = p.group(1).lower()
        pool = [m for m in same_div if re.search(rf"\bpool\s+{letter}$", (m.get("group_name") or m.get("stage") or "").strip(), re.I)]
        return any(team in (m["home_team"], m["away_team"]) for m in pool)
    w = _WIN_SLOT.match((slot or "").strip())
    if w:
        kind = "quarter" if w.group(1).lower() == "qf" else "semi"
        stage_games = sorted((m for m in same_div if kind in (m.get("stage") or "").lower()), key=_no)
        n = int(w.group(2))
        return 1 <= n <= len(stage_games) and team in (stage_games[n - 1]["home_team"], stage_games[n - 1]["away_team"])
    return True   # another kind of slot ('TBC'): the division check is all we have


def _cat_division(cat: str) -> str:
    w = (cat or "").strip().split(" ")[0].lower()
    if w in ("men", "man", "boys", "m"):
        return "Men"
    if w in ("women", "woman", "ladies", "lady", "girls", "w", "l"):
        return "Women"
    if w in ("kids", "exhibition", "u12", "u14"):
        return "Exhibition"
    return ""


# ---------------------------------------------------------------- applying

def sync(rows: list, matches: list, save, save_scorers=None, scorers_now=None) -> dict:
    """Apply parsed sheet rows to one tournament's games. Returns counts and problems.
    save_scorers(match_id, events) stores the goal scorers the sheet names; scorers_now is
    {match_id: events} already stored, so unchanged games aren't written again."""
    by_no = {}
    for m in matches:
        k = re.search(r"-m0*(\d{1,3})$", m["match_id"])
        if k:
            by_no.setdefault(int(k.group(1)), []).append(m)
    teams_by_div = {}
    for m in matches:
        d = _division(m.get("stage"))
        for t in (m["home_team"], m["away_team"]):
            if t and not is_slot(t):
                teams_by_div.setdefault(d, set()).add(t)
    saved = filled = scorers = 0
    problems = []
    done = set()
    for r in rows:
        game = None
        if r["no"] is not None and len(by_no.get(r["no"], [])) == 1:
            game = by_no[r["no"]][0]
        div = _division(game.get("stage")) if game else _cat_division(r["cat"])
        pool_teams = sorted(teams_by_div.get(div, set())) if div else sorted(set().union(*teams_by_div.values()) if teams_by_div else set())
        ra, rb = resolve(r["a"], pool_teams), resolve(r["b"], pool_teams)
        if game is None:
            if r["home_score"] is None or not ra or not rb or ra == rb:
                continue
            cands = [m for m in matches if {m["home_team"], m["away_team"]} == {ra, rb}
                     and (not div or _division(m.get("stage")) == div)]
            if len(cands) != 1:
                problems.append(f"{r['a']} v {r['b']}: " + ("no such game." if not cands else "played more than once; add the game number."))
                continue
            game = cands[0]
        if game["match_id"] in done:
            continue
        done.add(game["match_id"])
        upd = dict(game)
        gh, ga = game["home_team"], game["away_team"]
        # Knockout slots take real names once the sheet shows them.
        if is_slot(gh) or is_slot(ga):
            if game.get("home_score") is None or (game.get("entered_by") or "") == SOURCE:
                if is_slot(gh) and ra and not slot_fits(gh, ra, game, matches):
                    problems.append(f"Game {r['no']}: {r['a']} can't be '{gh}'; slot kept.")
                    ra = None
                if is_slot(ga) and rb and not slot_fits(ga, rb, game, matches):
                    problems.append(f"Game {r['no']}: {r['b']} can't be '{ga}'; slot kept.")
                    rb = None
                nh = ra if (is_slot(gh) and ra) else gh
                na = rb if (is_slot(ga) and rb) else ga
                if (not is_slot(gh) and ra and ra != gh) or (not is_slot(ga) and rb and rb != ga) or nh == na:
                    problems.append(f"Game {r['no']}: sheet has {r['a']} v {r['b']}, KHU Live has {gh} v {ga}.")
                    continue
                if (nh, na) != (gh, ga):
                    upd["home_team"], upd["away_team"] = nh, na
                    filled += 1
            sheet_order = True
            if is_slot(upd["home_team"]) or is_slot(upd["away_team"]):
                if upd != game:
                    save(upd); game.update(upd)
                continue   # no score on a game whose teams aren't known yet
        else:
            if {ra, rb} != {gh, ga}:
                if ra or rb or r["home_score"] is not None:
                    problems.append(f"Game {r['no']}: sheet has {r['a']} v {r['b']}, KHU Live has {gh} v {ga}; left alone.")
                continue
            sheet_order = (ra == gh)
        hs, as_ = r["home_score"], r["away_score"]
        if hs is not None and as_ is not None:
            if not sheet_order:
                hs, as_ = as_, hs
            hso, aso = (r["home_so"], r["away_so"]) if sheet_order else (r["away_so"], r["home_so"])
            cur = (game.get("home_score"), game.get("away_score"))
            mine = (game.get("entered_by") or "") == SOURCE
            so_ok = hs == as_ and hso is not None and aso is not None and hso != aso and 0 <= hso <= 99 and 0 <= aso <= 99
            if cur[0] is None or (mine and cur != (hs, as_)):
                upd.update(home_score=hs, away_score=as_, entered_by=SOURCE)
                if so_ok:
                    upd.update(home_so=hso, away_so=aso)
            elif cur == (hs, as_):
                if so_ok and game.get("home_so") is None:
                    upd.update(home_so=hso, away_so=aso)
            else:
                problems.append(f"Game {r['no'] or ''} {gh} v {ga}: sheet says {hs}-{as_}, KHU Live has "
                                f"{cur[0]}-{cur[1]} from {game.get('entered_by') or 'a person'}; kept KHU Live's.")
        if upd != game:
            if (upd.get("home_score"), upd.get("away_score")) != (game.get("home_score"), game.get("away_score")):
                saved += 1
            save(upd)
            game.update(upd)
        # Goal scorers, one name per goal, only while they fit the score KHU Live shows.
        if save_scorers and game.get("home_score") is not None:
            hn, an = (r.get("home_scorers") or []), (r.get("away_scorers") or [])
            if not sheet_order:
                hn, an = an, hn
            if len(hn) <= game["home_score"] and len(an) <= game["away_score"]:
                events = [{"team": "home", "kind": "goal", "player": n, "time": ""} for n in hn] + \
                         [{"team": "away", "kind": "goal", "player": n, "time": ""} for n in an]
                if events != (scorers_now or {}).get(game["match_id"], []):
                    save_scorers(game["match_id"], events)
                    scorers += 1
            elif hn or an:
                problems.append(f"Game {r['no'] or ''} {game['home_team']} v {game['away_team']}: more scorers named than goals; scorers left out.")
    return {"saved": saved, "teams_filled": filled, "seen": len(rows), "scorers": scorers, "problems": problems[:20]}


def fetch(url: str) -> str:
    r = requests.get(url, timeout=15, headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)"},
                     stream=True, allow_redirects=True)
    r.raise_for_status()
    host = urlparse(r.url).hostname or ""
    if not (host == "docs.google.com" or host.endswith(".googleusercontent.com")):
        raise ValueError("The sheet link went somewhere other than Google.")
    body = r.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(body) > MAX_BYTES:
        raise ValueError("Sheet too large")
    text = body.decode("utf-8-sig", errors="replace")
    if "text/html" in (r.headers.get("Content-Type") or "") or text.lstrip().lower().startswith("<!doctype html"):
        raise ValueError("Google sent a sign-in page: share the sheet as 'Anyone with the link can view'.")
    return text


def in_window(t: dict, now=None) -> bool:
    """Only poll on the tournament's own days, 07:00-23:59 EAT."""
    now = now or datetime.now(EAT)
    if now.hour < 7 or not t:
        return False
    today = now.strftime("%Y-%m-%d")
    return (t.get("start_date") or "") <= today <= (t.get("end_date") or t.get("start_date") or "")


def run_once(db, force=False, env=None):
    out = {}
    for tid, url in feeds(env).items():
        st = STATUS.setdefault(tid, {"last_run": None, "last_ok": None, "last_error": "", "saved": 0,
                                     "teams_filled": 0, "seen": 0, "problems": []})
        t = db.get_tournament(tid)
        if not t:
            st["last_error"] = "No tournament with this id."
            out[tid] = st
            continue
        if not force and not in_window(t):
            out[tid] = st
            continue
        st["last_run"] = datetime.now(EAT).isoformat(timespec="seconds")
        try:
            text = fetch(url)
        except Exception as e:  # network, HTTP, not shared — keep what we have
            st["last_error"] = f"{type(e).__name__}: {str(e)[:160]}"
            log.warning("Sheet feed %s: %s", tid, st["last_error"])
            out[tid] = st
            continue
        rows, problems = parse_csv(text)
        res = sync(rows, db.load_tournament_matches(tid), db.save_tournament_match,
                   save_scorers=db.save_sheet_scorers, scorers_now=db.load_sheet_scorers(tid))
        st.update(res, problems=(problems + res["problems"])[:20], last_ok=st["last_run"], last_error="")
        if res["saved"] or res["teams_filled"]:
            log.info("Sheet feed %s: saved %s score(s), filled %s knockout game(s)", tid, res["saved"], res["teams_filled"])
        out[tid] = st
    return out
