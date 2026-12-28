"""
tms_pages.py: reads the public pages of FIH's match system, https://tms.fih.ch.

A page goes in, plain values come out. Used by tms_feed.py (Kenya's tournaments while they are played), tms_games.py (one game in
full) and tms_new.py (tournaments the app does not have yet). How the pages really look is in verify_tms_games.py and
verify_tms_feed.py, copied from real ones; all 185 pages of Kenya's games were looked through on 28 December 2026.

Everything on a page is treated as untrusted: only text is taken, without markup and cut short, and a score is a whole number up to
99. A page that is not what is expected gives nothing.
"""
import re

import requests
from bs4 import BeautifulSoup

import tournament_ingest as ti

BASE = "https://tms.fih.ch"
MAX_BYTES = 3_000_000
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_RANGE = re.compile(r"\b(?:(\d{1,2})(?: ([A-Z][a-z]{2}))?(?: (\d{4}))? - )?(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})\b")
_WAITING = re.compile(r"upcoming|schedul|line.?up|pending|not started|^$", re.I)
_OFF = re.compile(r"cancel|postpon|abandon|suspend", re.I)
_OVER = re.compile(r"official|complete|final|full.?time", re.I)
_SCORE = re.compile(r"(\d{1,2}) - (\d{1,2})(?!\d)(?:.*?\((\d{1,2}) - (\d{1,2}) SO\))?")
_MINUTE = re.compile(r"\d{1,3}\+?")  # "30+": after the time was up, from a penalty corner that was still to be played
# FIH's letters for the countries tournament_ingest.py does not know (it has those that come to Africa's tournaments), and its names
# for a few that the app calls something else.
COUNTRIES = {
    "ARG": "Argentina", "ARM": "Armenia", "AUS": "Australia", "AZE": "Azerbaijan", "BAR": "Barbados", "BEL": "Belgium", "BLR": "Belarus", "BUL": "Bulgaria", "CAN": "Canada",
    "CRO": "Croatia", "CZE": "Czech Republic", "DEN": "Denmark", "DOM": "Dominican Republic", "ENG": "England", "ESP": "Spain", "FIJ": "Fiji", "FIN": "Finland", "FRA": "France",
    "FRG": "West Germany", "GBR": "Great Britain", "GEO": "Georgia", "GER": "Germany", "GIB": "Gibraltar", "GRE": "Greece", "GUA": "Guatemala", "GUY": "Guyana", "HKG": "Hong Kong",
    "HUN": "Hungary", "INA": "Indonesia", "IRL": "Ireland", "ISR": "Israel", "ITA": "Italy", "JAM": "Jamaica", "JPN": "Japan", "KOR": "South Korea", "LTU": "Lithuania", "LUX": "Luxembourg",
    "MAS": "Malaysia", "MEX": "Mexico", "MLT": "Malta", "NED": "Netherlands", "NOR": "Norway", "NZL": "New Zealand", "OMA": "Oman", "PAK": "Pakistan", "PAN": "Panama", "PAR": "Paraguay",
    "PER": "Peru", "PNG": "Papua New Guinea", "POR": "Portugal", "PUR": "Puerto Rico", "QAT": "Qatar", "RUS": "Russia", "SAM": "Samoa", "SCO": "Scotland", "SGP": "Singapore", "SIN": "Singapore",
    "SLO": "Slovenia", "SRB": "Serbia", "SRI": "Sri Lanka", "SVK": "Slovakia", "SWE": "Sweden", "THA": "Thailand", "TPE": "Chinese Taipei", "TTO": "Trinidad and Tobago", "TUR": "Turkey",
    "USA": "United States", "UZB": "Uzbekistan", "VAN": "Vanuatu", "VEN": "Venezuela", "WAL": "Wales",
    "Korea": "South Korea", "Trinidad & Tobago": "Trinidad and Tobago", "Hong Kong China": "Hong Kong", "Türkiye": "Turkey", "Czechia": "Czech Republic",
}


def get(path: str, timeout: int = 15):
    r = requests.get(BASE + path, timeout=timeout, stream=True, headers={"User-Agent": "KHU-Live/1.0 (+https://khulive.co.ke/about.html)", "Accept": "text/html"})
    r.raise_for_status()
    body = r.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(body) > MAX_BYTES:
        raise ValueError("page too large")
    return BeautifulSoup(body, "html.parser")


# ── words ────────────────────────────────────────────────────────────────────
def text(el, n: int = 120) -> str:
    return re.sub(r"[\x00-\x1f<>]", "", " ".join(el.get_text(" ", strip=True).split()))[:n] if el is not None else ""


def country(s: str) -> str:
    """"RSA", "South Africa", "Korea" -> what the app calls it. A country nobody here knows keeps FIH's word."""
    s = s.strip()
    return ti.normalize_team(s) or COUNTRIES.get(s) or s[:40]


def _capital(w: str) -> str:
    if w.islower():
        return w  # "du", "van"
    if w.startswith("Mc") and len(w) > 3:
        return "Mc" + w[2:].capitalize()
    w = "-".join(p.capitalize() for p in w.split("-"))
    return w[:2] + w[2:].capitalize() if re.match(r"[OD]'\w", w) else w


def person(raw: str) -> str:
    """"ONYANGO Kelvine (C)" -> "Kelvine Onyango", "du PLESSIS Liana (NAM)" -> "Liana du Plessis"."""
    words = re.sub(r"\([A-Z, ]*\)|\bInactive\b", "", raw).split()
    n = 0
    while n < len(words) and (words[n].islower() or re.search(r"[^\W\d_a-z]{2}|^[^\W\d_a-z]['’]", words[n]) and not re.search(r"[a-z]{2}", words[n])):
        n += 1  # the family name comes first, in capitals
    last, first = words[:n], words[n:]
    if not first:
        last, first = words[:1], words[1:]
    return " ".join(_capital(w) for w in first + last)[:60]


def _table(soup, *heads) -> tuple:
    """(rows, {heading: column}) of the first table with these headings."""
    for table in soup.find_all("table") if soup is not None else []:
        first = table.find("tr")
        names = [text(c).lower() for c in first.find_all(["th", "td"])] if first else []
        if all(h in names for h in heads):
            return [tr for tr in table.find_all("tr")[1:] if tr.find("td")], {n: i for i, n in enumerate(names)}
    return [], {}


def _cells(rows, col, n: int = 80):
    """The text of each row that has all its cells."""
    for tr in rows:
        c = [text(x, n) for x in tr.find_all("td")]
        if len(c) >= len(col):
            yield c


# ── competitions ─────────────────────────────────────────────────────────────
def days(s: str) -> tuple:
    """"22 - 30 Jan 2027", "28 Dec 2026 - 3 Jan 2027", "8 Dec - 27 Jun 2027", "5 Dec 2026" -> ("2027-01-22", "2027-01-30"); or ("", "")."""
    m = _RANGE.search(s)
    if not m or m[5] not in MONTHS or (m[2] or m[5]) not in MONTHS:
        return "", ""
    first, last = (MONTHS[m[2] or m[5]], int(m[1] or m[4])), (MONTHS[m[5]], int(m[4]))
    year = int(m[3] or m[6]) - (not m[3] and first > last)  # it goes over New Year
    return f"{year}-{first[0]:02d}-{first[1]:02d}", f"{m[6]}-{last[0]:02d}-{last[1]:02d}"


def dates(soup) -> tuple:
    """The days of a competition from the heading of its page, as days()."""
    return next((d for h in soup.find_all(re.compile("^h[1-6]$")) if (d := days(text(h)))[0]), ("", ""))


def competitions(soup) -> list:
    """[(number, name)] of every competition linked on a page."""
    out = {}
    for a in soup.find_all("a", href=True):
        m = re.search(r"/competitions/(\d{1,6})(?:[?#].*)?$", a["href"])
        if m and text(a):
            out.setdefault(int(m[1]), text(a))
    return sorted(out.items(), reverse=True)


def listed(soup) -> list:
    """A list of competitions: [{number, name, start, end, place, type}]. type: "Under 21 Mens Outdoor"."""
    rows, col = _table(soup, "competition", "dates", "location", "type")
    out = []
    for tr in rows:
        found, c = competitions(tr), [text(x) for x in tr.find_all("td")]
        if found and len(c) >= len(col):
            start, end = days(c[col["dates"]])
            out.append({"number": found[0][0], "name": found[0][1], "start": start, "end": end, "place": c[col["location"]][:80], "type": c[col["type"]][:40]})
    return out


def teams(soup) -> list:
    """The countries on a competition's page of teams."""
    rows, col = _table(soup, "team", "code")
    return [country(c[col["team"]]) for c in _cells(rows, col)]


def side_of(name: str) -> str:
    m = re.search(r"\((M|W|Men|Women)\)|\b(Men|Women)\b", name)
    word = (m[1] or m[2]) if m else ""
    return "men" if word.startswith("M") else "women" if word else ""


def place(soup, team: str) -> tuple:
    """A team's place in the final standing: (place, number of teams), or None while there is none."""
    rows, col = _table(soup.find(id="competitions_standings"), "team", "standing")
    table = [(country(text(tr.find_all("td")[col["team"]])), text(tr.find_all("td")[col["standing"]])) for tr in rows]
    mine = next((p for name, p in table if name == team and p.isdigit()), None)
    return (int(mine), len(table)) if mine else None


def prizes(soup, team: str) -> list:
    """The prizes of a tournament that players of this team won: [{what, name}]. One that is shared by many is no prize."""
    rows, col = _table(soup, "award", "player", "team")
    won = [(c[col["award"]], c[col["player"]], country(c[col["team"]])) for c in _cells(rows, col)]
    word = lambda s: "Top scorer" if re.search(r"goal ?scorer|top scorer", s, re.I) else s[:1].upper() + s[1:].lower()
    return [{"what": word(what)[:60], "name": person(name)} for what, name, of in won if what and name and of == team and sum(w == what for w, _, _ in won) <= 3]


def squad(soup) -> dict:
    """A team's page -> {"squad": [{no, name, fih, goals, games, caps, gk?, captain?}], "coach"}."""
    rows, col = _table(soup, "shirt #", "player", "goals", "games played")
    out = {"squad": []}
    for c in _cells(rows, col, 60):
        raw = c[col["player"]]
        if raw:
            number = lambda name: int(c[col[name]]) if name in col and c[col[name]].isdigit() else 0
            out["squad"].append({"no": number("shirt #"), "name": person(raw), "fih": re.sub(r"\s*\([A-Z, ]*\)|\s*\bInactive\b", "", raw).strip(),
                                 "goals": number("goals"), "games": number("games played"), "caps": number("current caps"), **_marks(raw)})
    staff, col = _table(soup, "name", "role")
    coach = next((c[col["name"]] for c in _cells(staff, col, 60) if c[col["role"]].lower() == "head coach"), "")
    if coach:
        out["coach"] = person(coach)
    return out if out["squad"] else {}


def _marks(raw: str) -> dict:
    """"OTIENO Natasha (C,GK)" -> {"gk": True, "captain": True}."""
    flags = {f.strip() for m in re.findall(r"\(([A-Z, ]+)\)", raw) for f in m.split(",")}
    return {**({"gk": True} if "GK" in flags else {}), **({"captain": True} if "C" in flags else {})}


# ── games ────────────────────────────────────────────────────────────────────
def stage(raw: str) -> str:
    """FIH's word for a round -> the app's: "Pool A", "Round robin", "Quarter-final", "Semi-final", "3/4", "Final", "5/8"."""
    s = " ".join(raw.split())
    pool = re.fullmatch(r"(?:Pool |Group )?([A-H])", s, re.I)
    if pool:
        return f"Pool {pool[1].upper()}"
    if not s or re.fullmatch(r"RR|round robin|one pool|pool|\d", s, re.I):
        return "Round robin"
    if re.match(r"QF|quarter", s, re.I):
        return "Quarter-final"
    if re.match(r"SF|semi", s, re.I):
        return "Semi-final"
    if re.match(r"bronze", s, re.I):
        return "3/4"
    if re.match(r"gold|final$", s, re.I):
        return "Final"
    pair = re.search(r"(\d+)\D+(\d+)", s)
    if pair:
        return "Final" if (pair[1], pair[2]) == ("1", "2") else f"{pair[1]}/{pair[2]}"
    return s[:40]


def games(soup) -> list:
    """Every game on a competition's page of matches: [{id, date, home, away, stage, state, hs, as_, so, status, venue}]."""
    rows, col = _table(soup, "date/time", "details", "scoreline", "status")
    out = []
    for tr in rows:
        cells = tr.find_all("td")
        cell = lambda name: cells[col[name]] if name in col and col[name] < len(cells) else None
        link = cell("details").find("a", href=True) if cell("details") else None
        number = re.search(r"/matches/(\d{1,8})", link["href"]) if link else None
        who = re.match(r"(.+?) v (.+?)(?: \(([^()]*)\))?$", text(cell("details")))
        when = re.match(r"(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})(?: (\d\d:\d\d))?", text(cell("date/time")))
        if not number or not who or not when or when[2] not in MONTHS:
            continue
        score = _SCORE.match(text(cell("scoreline")))
        status, venue = text(cell("status"), 40), text(cell("venue"), 80)
        state = ("off" if _OFF.search(status) else "final" if score and _OVER.search(status) else
                 "live" if score and not _WAITING.search(status) else "upcoming")
        out.append({"id": number[1], "home": country(who[1]), "away": country(who[2]), "stage": stage(who[3] or ""),
                    "date": f"{when[3]}-{MONTHS[when[2]]:02d}-{int(when[1]):02d}" + (f" {when[4]}" if when[4] and when[4] != "00:00" else ""),
                    "hs": int(score[1]) if score else None, "as_": int(score[2]) if score else None, "so": _so(score),
                    "state": state, "status": status, "venue": ground(venue)})
    return out


def _so(score) -> tuple:
    return (int(score[3]), int(score[4])) if score and score[3] and score[3] != score[4] else None


def ground(venue: str) -> str:
    """"Sikh Union Club - Pitch 1" -> "Sikh Union Club"; "Pitch 1" -> ""."""
    return re.sub(r"(?:^|\s*-\s*|\s+)(?:pitch|field)?\W*\w?$|\s*\([A-Z]{3}\)", "", venue, flags=re.I).strip() if venue else ""


def events(soup, home: str, away: str) -> list:
    """Goals and cards of one game, in order: [{kind, team, player, bib, time, how?}]. An own goal counts for the team it is written
    under, and names nobody."""
    out = []
    for where, headings in (("goals", ("team", "minute", "player")), ("cards", ("team", "minute", "person", "type"))):
        rows, col = _table(soup.find(id=where), *headings)
        for c in _cells(rows, col, 60):
            half = len(c[col["team"]]) // 2  # with a card the team stands twice: "Kenya Kenya"
            raw = c[col["team"]]
            team = country(raw[:half] if raw[:half] == raw[half + 1:] else raw)
            minute = c[col["minute"]] if _MINUTE.fullmatch(c[col["minute"]]) else ""
            what = c[col["action" if where == "goals" else "type"]].lower() if where == "cards" or "action" in col else ""
            kind = "goal" if where == "goals" else next((k for k in ("green", "yellow", "red") if k in what or re.match(rf"{k[0]}\b", what)), "")
            if team not in (home, away) or not kind:
                continue
            bib = c[col["shirt #"]] if "shirt #" in col else ""
            how = next((k for k in ("penalty corner", "penalty stroke", "own goal", "challenge goal") if k in what), "challenge goal" if what == "c" else "") if kind == "goal" else ""
            out.append({"kind": kind, "team": "home" if team == home else "away", "player": person(c[col["player" if where == "goals" else "person"]]),
                        "bib": int(bib) if bib.isdigit() else None, "time": f"{minute}'" if minute else None, **({"how": how} if how else {}),
                        "_t": int(minute.rstrip("+")) + 0.5 * minute.endswith("+") if minute else 999})
    out.sort(key=lambda x: x["_t"])
    return [{k: v for k, v in x.items() if k != "_t"} for x in out[:80]]


def _kicks(soup, home: str, away: str) -> list:
    """A shoot-out, one by one: [{team, player, scored}]."""
    rows, col = _table(soup.find(id="goals"), "team", "attacker", "result")
    out = []
    for c in _cells(rows, col, 60):
        team, result = country(c[col["team"]]), c[col["result"]].lower()
        if team in (home, away) and result in ("goal", "no goal"):  # the rest was "not taken"
            out.append({"team": "home" if team == home else "away", "player": person(c[col["attacker"]]), "scored": result == "goal"})
    return out[:40]


def _lineup(table) -> dict:
    """One team on the day: {"players": [{no, name, gk?, captain?, start? or on?}], "coach"?}. start: played from the start. on: the
    minute a substitute came on. Neither: did not play."""
    rows, col = _table(table, "#", "name", "min")
    out = {"players": []}
    for tr in rows:
        c = [text(x, 60) for x in tr.find_all("td")]
        if len(c) < 2 or not c[1]:
            continue
        if c[0].isdigit():
            came = c[col["min"]].upper() if col["min"] < len(c) else ""
            out["players"].append({"no": int(c[0]), "name": person(c[1]), **_marks(c[1]), **({"start": True} if came == "X" else {"on": came} if _MINUTE.fullmatch(came) else {})})
        elif c[0].lower() == "coach":
            out["coach"] = person(c[1])
    return {**out, "players": out["players"][:30]} if out["players"] else {}


def _officials(soup) -> list:
    """[{role, name, country?, id?}], the two umpires first. id: the person's number in FIH's list of officials."""
    rows, col = _table(soup.find(id="officials"), "role", "official")
    out = []
    for tr in rows:
        c = [text(x) for x in tr.find_all("td")]
        if len(c) < 2 or not c[0] or not c[1]:
            continue
        code = re.search(r"\(([A-Z]{3})\)\s*$", c[1])
        number = next((m[1] for a in tr.find_all("a", href=True) if (m := re.search(r"/matchofficial/(\d{1,8})$", a["href"]))), "")
        out.append({"role": c[0][:40], "name": person(c[1]), **({"country": country(code[1])} if code else {}), **({"id": int(number)} if number else {})})
    return out[:15]


def match(soup) -> dict:
    """Everything on the page of one game: {home, away, score, so, state, venue, events, kicks, lineups: {home, away}, officials}; {}
    when it is no such page."""
    head = soup.find(class_="match_header")
    names = [country(text(h)) for h in head.select(".row h2")] if head else []
    if len(names) != 2 or not all(names) or names[0] == names[1]:
        return {}
    score, status = _SCORE.match(text(head.find(class_="match_scoreline"))), text(head.find(class_="match_status"), 40)
    boxes = soup.find(id=re.compile(r"^lineups\d?$"))
    lineups = {}
    for box in boxes.select(".portlet") if boxes else []:
        team = country(text(box.find(class_="caption")))
        if team in names and (found := _lineup(box)):
            lineups["home" if team == names[0] else "away"] = found
    detail = {text(tr.find("th")).lower(): text(tr.find("td"), 80) for tr in (soup.find(id="details") or BeautifulSoup("", "html.parser")).find_all("tr") if tr.find("th") and tr.find("td")}
    return {"home": names[0], "away": names[1], "score": [int(score[1]), int(score[2])] if score else None, "so": list(_so(score) or []) or None,
            "state": status, "venue": ground(detail.get("venue", "")), "events": events(soup, *names), "kicks": _kicks(soup, *names), "lineups": lineups,
            "officials": _officials(soup)}


# ── people ───────────────────────────────────────────────────────────────────
def official(soup) -> dict:
    """The page of an umpire or official: {name, jobs: [{number, name, start, end, place, type, role, games: [umpire, video umpire, judge,
    technical officer]}], totals: [[age, kind of hockey, men or women, role, games, first day, last day]]}; {} when it is no such page.
    A person who works at a tournament twice over, as a national and a neutral umpire, stands there twice."""
    rows, col = _table(soup, "competition", "dates", "role", "ump", "vu", "ju", "to")
    count = lambda s: int(s) if s.isdigit() and len(s) < 5 else 0
    jobs = {}
    for tr in rows:
        found, c = competitions(tr), [text(x) for x in tr.find_all("td")]
        if found and len(c) >= len(col):
            start, end = days(c[col["dates"]])
            jobs[(found[0][0], c[col["role"]])] = {"number": found[0][0], "name": found[0][1], "start": start, "end": end, "place": c[col["location"]][:80], "type": c[col["type"]][:40],
                                                   "role": c[col["role"]][:40], "games": [count(c[col[k]]) for k in ("ump", "vu", "ju", "to")]}
    rows, col = _table(soup, "age", "discipline", "gender", "role", "matches", "first match", "last match")
    totals = [[c[col["age"]][:20], c[col["discipline"]][:20], "women" if c[col["gender"]].lower().startswith("w") else "men", c[col["role"]][:40], count(c[col["matches"]]), c[col["first match"]][:10], c[col["last match"]][:10]]
              for c in _cells(rows, col) if c[col["role"]]]
    name = person(text(soup.find("h1"), 80))
    return {"name": name, "jobs": list(jobs.values()), "totals": totals} if name and jobs else {}


def turned(sheet: dict) -> dict:
    """The same game with the other team named first."""
    other = {"home": "away", "away": "home"}
    swap = lambda rows: [{**r, "team": other[r["team"]]} for r in rows]
    return {**sheet, "home": sheet["away"], "away": sheet["home"], "score": sheet["score"] and sheet["score"][::-1], "so": sheet["so"] and sheet["so"][::-1],
            "events": swap(sheet["events"]), "kicks": swap(sheet["kicks"]), "lineups": {other[k]: v for k, v in sheet["lineups"].items()}}
