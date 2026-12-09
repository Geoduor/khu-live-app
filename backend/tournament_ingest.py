"""Fill in tournament scores from outside text or a feed — safely.

Two things use this: the admin/agent "Paste results" box, and (later) any
automatic feed adapter. They only have to produce rows like
    {"home": "Kenya", "away": "Poland", "home_score": 3, "away_score": 1, "gender": "Women"}
and call plan_updates() / apply_updates(). The rules live here, in one place:

  * A row only ever fills a game that ALREADY exists in the tournament
    (matched by the two teams, and Men/Women when the pair is in both).
  * It never changes a game that already has a score — manual entries win.
    (A feed may refresh a score that an earlier feed run wrote itself.)
  * Team names are matched through an alias table (codes, long names), never
    created; unknown teams and games are reported, not added.
  * Scores must be whole numbers 0-99.
"""
import re

TEAM_ALIASES = {
    "Austria": ["aut"], "Bangladesh": ["ban", "bgd"], "Brazil": ["bra"], "Chile": ["chi", "chl"],
    "China": ["chn", "prc", "peoples republic of china", "china pr"], "Egypt": ["egy", "arab republic of egypt"],
    "India": ["ind"], "Iran": ["iri", "irn", "ir iran", "islamic republic of iran"], "Kazakhstan": ["kaz"],
    "Kenya": ["ken"], "Nigeria": ["nga", "ngr", "nig"], "Poland": ["pol"], "South Africa": ["rsa", "zaf", "republic of south africa"],
    "Switzerland": ["sui", "che"], "Ukraine": ["ukr"], "Uruguay": ["uru", "ury"],
}
_LOOKUP = {}
for canon, alts in TEAM_ALIASES.items():
    for a in [canon.lower()] + alts:
        _LOOKUP[a] = canon

GENDERS = {"men": "Men", "man": "Men", "male": "Men", "boys": "Men", "m": "Men",
           "women": "Women", "woman": "Women", "female": "Women", "ladies": "Women", "girls": "Women", "w": "Women", "l": "Women"}


def _clean(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower()).strip()


def normalize_team(name: str):
    """'RSA' / 'south africa' / 'IR Iran' -> canonical name, or None if unknown."""
    return _LOOKUP.get(re.sub(r"\s+", " ", _clean(name)))


_SCORE_LINE = re.compile(r"^(?P<h>.+?)\s+(?P<hs>\d{1,2})\s*(?:-|–|—|:|x)\s*(?P<as>\d{1,2})\s+(?P<a>.+?)$", re.I)
_TAG = re.compile(r"[\(\[]\s*([A-Za-z]+)\s*[\)\]]\s*$")
_HEADER = re.compile(r"^\W*(men|women|ladies|boys|girls)\b\W*(?:pool\s*[abc])?\W*$", re.I)


def parse_pasted(text: str, default_gender: str = None):
    """Free text -> (rows, problems). One game per line: 'Kenya 3-1 Poland (Women)'.
    A line that is just 'Men' or 'Women' sets the section for the lines below it."""
    rows, problems = [], []
    section = GENDERS.get((default_gender or "").lower())
    for raw in (text or "").splitlines()[:200]:
        line = raw.strip()
        if not line:
            continue
        hm = _HEADER.match(line)
        if hm:
            section = GENDERS[hm.group(1).lower()]
            continue
        gender = section
        tag = _TAG.search(line)
        if tag and tag.group(1).lower() in GENDERS:
            gender = GENDERS[tag.group(1).lower()]
            line = line[:tag.start()].strip()
        m = _SCORE_LINE.match(line)
        if not m:
            problems.append({"line": raw.strip()[:80], "status": "unreadable", "why": "Use the form  Kenya 3-1 Poland"})
            continue
        rows.append({"home": m.group("h").strip(), "away": m.group("a").strip(), "home_score": int(m.group("hs")),
                     "away_score": int(m.group("as")), "gender": gender, "line": raw.strip()[:80]})
    return rows, problems


def _prefix(m: dict) -> str:
    st = (m.get("stage") or m.get("group_name") or "").strip()
    return st.split(" – ")[0].strip() if " – " in st else ""


def plan_updates(rows: list, matches: list, source: str = "paste"):
    """Decide what each row would do. Returns (report, updates).
    report items: {line, status: apply|same|conflict|unknown_team|no_game|ambiguous|bad_score, why}
    updates: full match dicts ready for db.save_tournament_match (before entered_by is set)."""
    report, updates, seen = [], [], set()
    for r in rows:
        label = r.get("line") or f"{r.get('home')} {r.get('home_score')}-{r.get('away_score')} {r.get('away')}"
        item = {"line": label}
        hs, aws = r.get("home_score"), r.get("away_score")
        if not all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 99 for x in (hs, aws)):
            report.append({**item, "status": "bad_score", "why": "Scores must be whole numbers 0-99."}); continue
        h, a = normalize_team(r.get("home")), normalize_team(r.get("away"))
        if not h or not a or h == a:
            who = str((r.get("home") if not h else r.get("away")) or "")[:40]
            report.append({**item, "status": "unknown_team", "why": f"'{who}' isn't a team in this tournament." if (not h or not a) else "Both teams are the same."}); continue
        cands = [m for m in matches if {m["home_team"], m["away_team"]} == {h, a}]
        if r.get("gender"):
            cands = [m for m in cands if _prefix(m) == r["gender"]]
        if not cands:
            report.append({**item, "status": "no_game", "why": f"No scheduled game {h} v {a}" + (f" ({r['gender']})." if r.get("gender") else ".")}); continue
        if len(cands) > 1:
            report.append({**item, "status": "ambiguous", "why": f"{h} v {a} is in both Men and Women — add (Men) or (Women)."}); continue
        m = cands[0]
        if m["match_id"] in seen:
            report.append({**item, "status": "same", "why": "Listed twice."}); continue
        seen.add(m["match_id"])
        # orient the score to OUR home/away order
        new_h, new_a = (hs, aws) if m["home_team"] == h else (aws, hs)
        cur = (m.get("home_score"), m.get("away_score"))
        if cur[0] is not None:
            if cur == (new_h, new_a):
                report.append({**item, "status": "same", "why": "Already recorded."})
            elif source == "feed" and (m.get("entered_by") or "") == "fih-feed":
                updates.append({**m, "home_score": new_h, "away_score": new_a})
                report.append({**item, "status": "apply", "why": f"{m['stage']} — feed correction"})
            else:
                report.append({**item, "status": "conflict", "why": f"Already {cur[0]}-{cur[1]} ({m.get('entered_by') or 'manual'}). Correct it in the Cups editor."})
            continue
        updates.append({**m, "home_score": new_h, "away_score": new_a})
        report.append({**item, "status": "apply", "why": f"{m['stage']} · {m.get('date') or 'no time'}"})
    return report, updates


def apply_updates(updates: list, entered_by: str, save) -> int:
    for m in updates:
        save({**m, "entered_by": entered_by})
    return len(updates)
