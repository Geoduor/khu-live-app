"""
seo_tournaments.py: search-engine pages for tournaments, and for the latest results.

In the app, tournaments sit behind the "#" in the address, where search engines
can't go. Someone searching "Gesoko tournament results" or "Kenya Hockey5s World
Cup results" could never land on KHU Live. These pages give each one a real
address with the facts written into the HTML:

    https://khulive.co.ke/tournaments/        every tournament, newest first
    https://khulive.co.ke/tournaments/<id>    who won, knockouts, pool tables, every score
    https://khulive.co.ke/results/            latest scores from every league

Pure functions: rows in, text and HTML out. No database, no network, nothing
guessed: a winner is only named from a score or a recorded shoot-out. The page
shell, styles and escaping come from seo_pages.py.
"""
import re
from datetime import date, timedelta

import seo_pages as sp
from tournaments import is_placeholder_team, parse_date

SEP = " – "  # "Men – Pool A"
_EXHIBITION = re.compile(r"exhibition|friendl", re.I)
_PAIR = re.compile(r"^(\d+)(?:st|nd|rd|th)?\s*/\s*(\d+)(?:st|nd|rd|th)?(?:\s+place)?$", re.I)  # "3/4", "3rd/4th Place", "9/12"
_DIV_ORDER = {"men": 0, "women": 1, "ladies": 1, "boys": 2, "girls": 3}
_WHOSE = {"men": "men's", "women": "women's", "ladies": "ladies'", "boys": "boys'", "girls": "girls'"}
_NEXT_ROUND = {"Quarter-final": "Semi-final", "Semi-final": "Final"}
_TEAM_LINE = re.compile(r"^\s*Teams\s*[—–-]\s*(.+?):\s*(.+)$")
# Who runs a tournament, as its description says it: "Hosted by Twinkle Hockey Club." or "Africa's championship, run by the African
# Hockey Federation, ...". Google repeats the name, so only a clear one counts: said of this tournament, not of an earlier one or of
# the ground, and a name that says what it is (a club, a union, a school), not a town, a country or a person.
_SENTENCE = re.compile(r"\n|(?<=[.!?])(?<!\b(?:St|Dr|Mt|Fr)\.)\s+")
_EARLIER = re.compile(r"\b(?:last|previous|earlier|former)\b", re.I)
_EVENT = r"\b(?i:tournament|festival|fest|championships?|competition|event|edition|cup|games|it)(?:\W+20\d\d)?\W+(?:(?:is|will be) )?"
_DAY = "(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|January|February|March|April|May|June|July|August|September|October|November|December"
_WORD = rf"(?!(?:{_DAY})\b)(?:(?:St|Dr|Mt|Fr)\.|[A-Z][\w'’&-]*)"
_RUN_BY = re.compile(rf"(?:^\W*|{_EVENT})(?i:run|hosted|organi[sz]ed) by (?i:the )?({_WORD}(?: (?:of |and |for |the |& )?{_WORD})*)(?!\.?\w)")
_BODY = re.compile(r"\b(?:Club|Union|Federation|Association|Foundation|Academy|School|College|University|Institute|County|Committee|Council|"
                   r"Ministry|Trust|Society|Hockey|Sports|Police|Army|HC|SC)\b")
_SHORT = {"KHU": "Kenya Hockey Union", "FIH": "International Hockey Federation (FIH)"}
_SITES = {"International Hockey Federation (FIH)": "https://www.fih.hockey/", "African Hockey Federation": "https://africahockey.org/",
          "Kenya Hockey Union": "https://www.kenyahockeyunion.org/"}
e = sp.e


# ── reading a game ───────────────────────────────────────────────────────────
def split_stage(m: dict) -> tuple:
    """'Men – Pool A' -> ('Men', 'Pool A'); a stage with no division -> ('', stage)."""
    st = (m.get("stage") or m.get("group_name") or "").strip()
    a, sep, b = st.partition(SEP)
    return (a.strip(), b.strip()) if sep else ("", st)


def is_exhibition(m: dict) -> bool:
    return bool(_EXHIBITION.search(m.get("stage") or ""))


def is_pool(m: dict) -> bool:
    return bool((m.get("group_name") or "").strip())


def stage_label(name: str) -> str:
    """Stage names as people say them: 'SF' -> 'Semi-final', '9/12' -> '9th–12th place'."""
    s = (name or "").strip()
    low = re.sub(r"[\s-]+", "", s.lower())
    if low in ("sf", "semifinal", "semifinals"):
        return "Semi-final"
    if low in ("qf", "quarterfinal", "quarterfinals"):
        return "Quarter-final"
    if low in ("final", "finals"):
        return "Final"
    p = _PAIR.match(s)
    if p:
        a, b = int(p[1]), int(p[2])
        return f"{sp.ordinal(a)} place" if b == a + 1 else f"{sp.ordinal(a)}–{sp.ordinal(b)} place"
    return s


def scored(m: dict) -> bool:
    return m.get("home_score") is not None and m.get("away_score") is not None


def outcome(m: dict):
    """(winner, loser, shoot-out as (won, lost) or None), or None when nobody can be named the winner."""
    if not scored(m):
        return None
    h, a, hs, as_ = m["home_team"], m["away_team"], m["home_score"], m["away_score"]
    if hs != as_:
        return (h, a, None) if hs > as_ else (a, h, None)
    hso, aso = m.get("home_so"), m.get("away_so")
    if hso is None or aso is None or hso == aso:
        return None
    return (h, a, (hso, aso)) if hso > aso else (a, h, (aso, hso))


def went_through(m: dict, games: list) -> str:
    """For a level knockout game with no shoot-out recorded: the team that plays in the next round, else ''."""
    div, st = split_stage(m)
    nxt = _NEXT_ROUND.get(stage_label(st))
    if not nxt or not scored(m) or outcome(m):
        return ""
    later = {t for g in games if split_stage(g)[0] == div and stage_label(split_stage(g)[1]) == nxt
             for t in (g["home_team"], g["away_team"])}
    through = [t for t in (m["home_team"], m["away_team"]) if t in later]
    return through[0] if len(through) == 1 else ""


def _join(parts: list) -> str:
    return ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else "".join(parts)


# ── reading a tournament ─────────────────────────────────────────────────────
def _day(text: str):
    d = parse_date(text)
    return d.date() if d else None


def full_name(t: dict) -> str:
    """The name with its year, which people type: 'Gesoko Memorial … 4th Edition 2026'."""
    name = (t.get("name") or "").strip()
    start = _day(t.get("start_date"))
    return name if re.search(r"\b20\d\d\b", name) or not start else f"{name} {start.year}"


def span(t: dict, matches: list = None) -> tuple:
    """(first day, last day). Once games have been played it is the days they were played on: the saved dates
    can include training or arrival days."""
    s, en = _day(t.get("start_date")), _day(t.get("end_date"))
    days = [d for d in (_day(m.get("date")) for m in matches or [] if scored(m)) if d]
    if days and s and s <= min(days) and max(days) <= (en or max(days)) and all(scored(m) or is_exhibition(m) for m in matches):
        return min(days), max(days)
    return s, en


def date_range(t: dict, matches: list = None) -> str:
    s, en = span(t, matches)
    if not s:
        return ""
    if not en or en == s:
        return f"{s.day} {s:%b %Y}"
    if (s.year, s.month) == (en.year, en.month):
        return f"{s.day}–{en.day} {en:%b %Y}"
    return f"{s.day} {s:%b} – {en.day} {en:%b %Y}" if s.year == en.year else f"{s.day} {s:%b %Y} – {en.day} {en:%b %Y}"


def divisions(matches: list) -> list:
    """Men, Women, then any others. Exhibition games are not a division: nobody wins them."""
    names = {split_stage(m)[0] for m in matches if not is_exhibition(m)}
    return sorted(names, key=lambda d: (_DIV_ORDER.get(d.lower(), 9), d.lower()))


def finals(matches: list) -> list:
    """[(division, final)] for every division whose final has been entered."""
    out = []
    for d in divisions(matches):
        f = next((m for m in matches if not is_exhibition(m) and not is_pool(m) and split_stage(m)[0] == d
                  and stage_label(split_stage(m)[1]) == "Final"), None)
        if f:
            out.append((d, f))
    return out


def phase(t: dict, matches: list, today: date) -> str:
    """'upcoming', 'ongoing' or 'completed', from the dates (the saved status is not kept up to date)."""
    s = _day(t.get("start_date"))
    en = _day(t.get("end_date")) or s
    if not s:
        return t.get("status") if t.get("status") in ("upcoming", "ongoing", "completed") else "upcoming"
    if today < s:
        return "upcoming"
    fs = finals(matches)
    if today > en or (today == en and fs and all(outcome(f) for _, f in fs)):
        return "completed"
    return "ongoing"


def real_teams(names) -> list:
    """Each team once, A to Z. "Winner QF1" and "TBC" are not teams."""
    out = {}
    for n in names:
        if n.strip() and not is_placeholder_team(n):
            out.setdefault(n.strip().lower(), n.strip())
    return sorted(out.values(), key=str.lower)


def teams_in(matches: list, div: str) -> list:
    """Real team names in a division (pool games when there are any), A to Z."""
    mine = [m for m in matches if not is_exhibition(m) and split_stage(m)[0] == div]
    return real_teams(n for m in [m for m in mine if is_pool(m)] or mine for n in (m["home_team"], m["away_team"]))


def _whose(div: str) -> str:
    return _WHOSE.get(div.lower(), div)


def _heading(div: str, what: str) -> str:
    text = f"{_whose(div)} {what}" if div else what
    return text[0].upper() + text[1:]


def title_sentence(div: str, final: dict) -> str:
    """"Strikers won the men's title, beating AU 3–2 on a shoot-out after a 0–0 draw in the final." or ''."""
    o = outcome(final)
    if not o:
        return ""
    w, l, so = o
    what = f"the {_whose(div)} title" if div else "the title"
    hi, lo = max(final["home_score"], final["away_score"]), min(final["home_score"], final["away_score"])
    how = f"{so[0]}–{so[1]} on a shoot-out after a {hi}–{lo} draw in the final" if so else f"{hi}–{lo} in the final"
    return f"{w} won {what}, beating {l} {how}."


def winners_short(matches: list) -> str:
    """'Strikers (men) and Meximed (women)', 'India (men and women)', or '' when no final has a winner yet."""
    won = {}
    for d, f in finals(matches):
        if outcome(f):
            won.setdefault(outcome(f)[0], []).append(d.lower())
    return _join([f"{w} ({_join(ds)})" if any(ds) else w for w, ds in won.items()])


def placing(team: str, games: list):
    """Final position from the final or a place game ('7/8' -> 7 or 8), else None."""
    for m in games:
        o = outcome(m)
        if is_pool(m) or not o or team not in o[:2]:
            continue
        st = split_stage(m)[1]
        if stage_label(st) == "Final":
            return 1 if o[0] == team else 2
        p = _PAIR.match(st)
        if p and int(p[2]) == int(p[1]) + 1:
            return int(p[1]) if o[0] == team else int(p[2])
    return None


def record(team: str, games: list) -> tuple:
    """(won, drawn, lost) over regulation time."""
    w = d = l = 0
    for m in games:
        if not scored(m) or team not in (m["home_team"], m["away_team"]):
            continue
        mine, theirs = (m["home_score"], m["away_score"]) if m["home_team"] == team else (m["away_score"], m["home_score"])
        w, d, l = w + (mine > theirs), d + (mine == theirs), l + (mine < theirs)
    return w, d, l


def kenya_sentence(matches: list) -> str:
    """How the Kenyan sides did, when Kenya plays as a country; '' at a club tournament."""
    said = []
    for div in divisions(matches):
        games = [m for m in matches if split_stage(m)[0] == div and "Kenya" in (m["home_team"], m["away_team"])]
        if not games or not any(scored(m) for m in games):
            continue
        w, d, l = record("Kenya", games)
        pos = placing("Kenya", games)
        who = f"Kenya's {div.lower()}" if div else "Kenya"
        said.append(f"{who} {f'finished {sp.ordinal(pos)}' if pos else 'have played ' + str(w + d + l)} (won {w}, drew {d}, lost {l})")
    return (" and ".join(said) + ".") if said else ""


def kenya_short(matches: list) -> str:
    """'Kenya's men and women both finished 8th.' once every Kenyan side has a final position, else ''."""
    got = []
    for div in divisions(matches):
        games = [m for m in matches if split_stage(m)[0] == div and "Kenya" in (m["home_team"], m["away_team"])]
        if games:
            got.append((div.lower(), placing("Kenya", games)))
    if not got or not all(pos for _, pos in got):
        return ""
    if len(got) > 1 and all(d for d, _ in got) and len({pos for _, pos in got}) == 1:
        return f"Kenya's {_join([d for d, _ in got])} {'both' if len(got) == 2 else 'all'} finished {sp.ordinal(got[0][1])}."
    return _join([f"Kenya's {d} finished {sp.ordinal(pos)}" if d else f"Kenya finished {sp.ordinal(pos)}" for d, pos in got]) + "."


def confirmed_pools(description: str) -> list:
    """[(name, [teams])] from the 'Teams — Men Pool A: UOE, BMF' lines the admin writes before fixtures exist."""
    out = []
    for line in (description or "").splitlines():
        hit = _TEAM_LINE.match(line)
        if hit:
            teams = [x.strip() for x in hit[2].split(",") if x.strip()]
            if teams:
                out.append((hit[1].strip(), teams))
    return out


def about(description: str) -> list:
    """The description's own paragraphs, without the team lines."""
    return [p.strip() for p in (description or "").splitlines() if p.strip() and not _TEAM_LINE.match(p)]


def last_scored_day(matches: list, today: date):
    """The newest day with a score, for the sitemap (never a date in the future)."""
    days = [d for d in (_day(m.get("date")) for m in matches if scored(m)) if d and d <= today]
    return max(days).isoformat() if days else None


def _qa(question: str, answer: str, inner: str = "") -> str:
    """seo_pages.qa, with every score kept on one line."""
    head, body = sp.qa(question, answer).split('<p class="answer">', 1)
    return head + '<p class="answer">' + re.sub(r"(\d+–\d+)", r'<span class="nb">\1</span>', body) + inner


# ── pieces of HTML ───────────────────────────────────────────────────────────
def games_html(rows: list, wide: bool = False) -> str:
    """One line a game: small label, home, score (or "v"), away, with the winner in bold and any note underneath.
    rows: {label, home, away, hs, as_, note, winner, home_href, away_href}."""
    out = [f'<ul class="gl{" k" if wide else ""}">']
    for r in rows:
        def side(which):
            name, href = r[which], r.get(f"{which}_href")
            text = f'<a href="{e(href)}">{e(name)}</a>' if href else e(name)
            return f'<span class="{which[0]}{" w" if r.get("winner") == name else ""}">{text}</span>'
        score = f'{e(r["hs"])}–{e(r["as_"])}' if r.get("hs") is not None and r.get("as_") is not None else "v"
        note = f' <em>{e(r["note"])}</em>' if r.get("note") else ""
        out.append(f'<li><small>{e(r.get("label"))}</small> {side("home")} <b>{score}</b> {side("away")}{note}</li>')
    return "".join(out) + "</ul>"


def _game(m: dict, label: str, games: list = None) -> dict:
    o = outcome(m)
    note = ""
    if o and o[2]:
        note = f"{o[0]} won {o[2][0]}–{o[2][1]} on a shoot-out"
    elif games is not None:
        thr = went_through(m, games)
        note = f"{thr} went through" if thr else ""
    return {"label": label, "home": m["home_team"], "away": m["away_team"], "hs": m.get("home_score"),
            "as_": m.get("away_score"), "note": note, "winner": o[0] if o else ""}


def _when(m: dict) -> str:
    d = parse_date(m.get("date"))
    if not d:
        return ""
    return f"{d:%a} {d.hour}:{d.minute:02d}" if d.hour or d.minute else f"{d:%a} {d.day} {d:%b}"


def pool_table(rows: list) -> str:
    body = "".join(
        f'<tr{" class=" + chr(34) + "lead1" + chr(34) if str(r.get("position")) == "1" and r.get("played") else ""}>'
        f'<td><span class="pos">{e(r.get("position"))}</span></td><td class="t">{e(r.get("team"))}</td><td>{e(r.get("played"))}</td>'
        f'<td>{e(r.get("won"))}</td><td>{e(r.get("drawn"))}</td><td>{e(r.get("lost"))}</td>'
        f'<td class="x">{e(r.get("goal_diff"))}</td><td class="pts">{e(r.get("points"))}</td></tr>' for r in rows)
    return ('<table><thead><tr><th>#</th><th class="t">Team</th><th>P</th><th>W</th><th>D</th><th>L</th><th class="x">GD</th><th>Pts</th></tr></thead>'
            f"<tbody>{body}</tbody></table>")


def _stamp(m: dict) -> str:
    return m.get("date") or "9999"


def knockouts_html(matches: list, div: str) -> str:
    """Final first, then back through the rounds."""
    games = [m for m in matches if not is_pool(m) and not is_exhibition(m) and split_stage(m)[0] == div]
    first = {}
    for m in games:
        st = split_stage(m)[1]
        first[st] = min(first.get(st, "9999"), _stamp(m))
    games.sort(key=_stamp)
    games.sort(key=lambda m: first[split_stage(m)[1]], reverse=True)
    return games_html([_game(m, stage_label(split_stage(m)[1]), matches) for m in games], wide=True) if games else ""


def pools_html(matches: list, tables: list, div: str) -> str:
    out = []
    for tb in tables:
        games = sorted((m for m in matches if (m.get("group_name") or "").strip() == tb["group"]), key=_stamp)
        if not games or split_stage(games[0])[0] != div:
            continue
        out.append(f'<h3>{e(tb["group"])}</h3>{pool_table(tb["rows"])}{games_html([_game(m, _when(m)) for m in games])}')
    return "".join(out)


def scorers_html(scorers: list, div: str, limit: int = 10) -> str:
    """Players with two goals or more; a list of one-goal names helps nobody."""
    rows = [r for r in scorers if (r.get("division") or "") == div and (r.get("goals") or 0) >= 2][:limit]
    if not rows:
        return ""
    body = "".join(f'<tr><td class="t">{e(r["player"])}</td><td class="t">{e(r["team"])}</td><td class="pts">{e(r["goals"])}</td></tr>' for r in rows)
    head = f"<h3>{e(div)}</h3>" if div else ""
    return f'{head}<table><thead><tr><th class="t">Player</th><th class="t">Team</th><th>Goals</th></tr></thead><tbody>{body}</tbody></table>'


# ── one tournament ───────────────────────────────────────────────────────────
def organiser(t: dict) -> dict:
    """schema.org's organizer of a tournament, or {} when nobody has clearly said who runs it."""
    name, year = "FIH" if re.match(r"FIH\b", t.get("name") or "") else "", (t.get("start_date") or "")[:4]
    for s in [] if name else _SENTENCE.split(t.get("description") or ""):
        m = _RUN_BY.search(s)
        if m and (m[1] in _SHORT or _BODY.search(m[1])) and not _EARLIER.search(s) and set(re.findall(r"\b(?:19|20)\d\d\b", s)) <= {year}:
            name = m[1]
            break
    name = _SHORT.get(name, name)
    return {"@type": "SportsOrganization", "name": name, **({"url": _SITES[name]} if name in _SITES else {})} if name else {}


def tournament_page(t: dict, matches: list, tables: list, scorers: list, today: date, others: list = None) -> dict:
    """Keyword arguments for seo_pages.page(). others: [(id, tournament)] to link at the bottom."""
    path, full, when, venue = f"/tournaments/{t['id']}", full_name(t), date_range(t, matches), (t.get("venue") or "").strip()
    st = phase(t, matches, today)
    divs = divisions(matches)
    played = [m for m in matches if scored(m)]
    pools = confirmed_pools(t.get("description"))
    place = f"{when} at {venue}" if when and venue else when or venue
    kenya = kenya_sentence(matches)
    champs = " ".join(s for s in (title_sentence(d, f) for d, f in finals(matches)) if s)
    body, faq = [], []

    if kenya:
        rows = []
        for d in divs:
            mine = sorted((m for m in matches if split_stage(m)[0] == d and "Kenya" in (m["home_team"], m["away_team"])), key=_stamp)
            if mine:
                rows.append((f"<h3>{e(d)}</h3>" if d else "") + games_html([_game(m, stage_label(split_stage(m)[1]), matches) for m in mine], wide=True))
        body.append(_qa(f"How did Kenya do at the {full}?" if st == "completed" else f"How are Kenya doing at the {full}?", kenya, "".join(rows)))
    if champs:
        body.append(_qa(f"Who won the {full}?", champs))
    elif st == "upcoming":
        body.append(_qa(f"When and where is the {full}?", f"The {full} is on {place}." if place else "The dates have not been announced yet."))
    elif played:
        last = max(played, key=_stamp)
        body.append(_qa(f"What is the latest score at the {full}?",
                          f"{last['home_team']} {last['home_score']}–{last['away_score']} {last['away_team']} ({', '.join(x for x in (split_stage(last)[0], stage_label(split_stage(last)[1])) if x)}). "
                          f"{len(played)} of {len([m for m in matches if not is_exhibition(m)])} games have been played."))
    for d in divs:
        ko = knockouts_html(matches, d)
        if ko:
            body.append(f"<h2>{e(_heading(d, 'knockout games'))}</h2>{ko}")
    for d in divs:
        ph = pools_html(matches, tables, d)
        if ph:
            body.append(f"<h2>{e(_heading(d, 'pool tables and scores'))}</h2>{ph}")
    if not matches and pools:
        body.append("<h2>Teams and pools</h2>" + "".join(f"<h3>{e(n)}</h3><p>{e(', '.join(ts))}</p>" for n, ts in pools))
    sc = "".join(scorers_html(scorers or [], d) for d in divs)
    if sc:
        body.append(f"<h2>Top scorers</h2>{sc}")
    paras = about(t.get("description"))
    if paras:
        body.append("<h2>About the tournament</h2>" + "".join(f"<p>{e(p)}</p>" for p in paras))
    if others:
        body.append('<h2>More tournaments</h2><ul class="links">' + "".join(
            f'<li><a href="/tournaments/{e(o["id"])}">{e(full_name(o))}</a></li>' for o in others) + "</ul>")

    counts = [(len(teams_in(matches, d)), d) for d in divs]
    counts = [(n, d) for n, d in counts if n]
    total = sum(n for n, _ in counts) or sum(len(real_teams(ts)) for n, ts in pools if not _EXHIBITION.search(n))
    if place and st != "upcoming":  # an upcoming event's page opens with this very question
        faq.append((f"When and where {'was' if st == 'completed' else 'is'} the {full}?",
                    f"The {full} {'was played' if st == 'completed' else 'is'} on {place}."))
    if total:
        split = f": {_join([f'{n} {_whose(d)}' for n, d in counts])}" if len(counts) > 1 else ""
        faq.append((f"How many teams {'played' if st == 'completed' else 'are playing'} in the {full}?", f"{total} teams{split}."))
    if st != "completed":
        faq.append((f"How can I follow the {full} live?",
                    "KHU Live shows the scores, pool tables and knockout games as they come in, free on any phone at khulive.co.ke."))
    by = " ".join({(m.get("entered_by") or "").lower() for m in played})
    if played:
        faq.append(("Where do these scores come from?",
                    "FIH, the International Hockey Federation: its official match data." if "fih" in by
                    else "The tournament's own results sheet, and KHU Live's scorers." if "sheet" in by
                    else "KHU Live's scorers, who enter them game by game."))

    short = winners_short(matches)
    if st == "completed":
        lead = " ".join(x for x in (kenya_short(matches), f"Won by {short}." if short else "", "Every score, the pool tables and the knockout games.") if x)
    elif st == "ongoing":
        lead = "Live scores, pool tables and knockout games, updated as they come in."
    else:
        lead = ("Dates, teams, pools and fixtures. Live scores show here once the first game starts." if matches or pools
                else "Dates and venue. Teams, fixtures and live scores show here as soon as they are out.")
    n_games = len(played)
    if st == "completed" and short:
        desc = f"{short} won the {full}. {'How Kenya did, plus all' if kenya else 'All'} {n_games} results and the pool tables. {place}."
    elif st == "upcoming":
        desc = f"{full}: {place or 'dates to be confirmed'}. Teams, pools, fixtures and live scores."
    else:
        desc = f"Scores, pool tables and knockout games from the {full}. {place}."
    ending = {"completed": "results, tables & winners", "ongoing": "live scores & tables", "upcoming": "dates, teams & fixtures"}[st]
    s, en = span(t, matches)
    ev = {"@type": "SportsEvent", "name": full, "description": desc.strip(), "image": [sp.PICTURE], "sport": "Field hockey", "url": sp.SITE + path,
          "eventStatus": "https://schema.org/EventScheduled", "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode"}
    if s:
        ev.update(startDate=s.isoformat(), endDate=(en or s).isoformat())
    if venue:
        ev["location"] = {"@type": "Place", "name": venue, "address": venue}
    names = real_teams([n for d in divs for n in teams_in(matches, d)] or [n for p, ts in pools if not _EXHIBITION.search(p) for n in ts])
    teams = [{"@type": "SportsTeam", "name": n} for n in names[:60]]
    if teams:
        ev.update(competitor=teams, performer=teams)
    if organiser(t):
        ev["organizer"] = organiser(t)
    chips = [(total, "teams")] if total else []
    if n_games:
        chips.append((n_games, "games played" if st != "completed" else "games"))
        chips.append((sum(m["home_score"] + m["away_score"] for m in played), "goals"))
    title = f"{full}: {ending}"
    if len(title) <= 62:
        title += " | KHU Live"
    return dict(path=path, title=title, description=desc.strip(), h1=f"{full}: {ending.replace('&', 'and')}",
                crumbs=[("KHU Live", "/"), ("Tournaments", "/tournaments/"), (t.get("name") or full, path)], body="".join(body),
                jsonld=[ev] if s and venue else [],  # Google takes no event without a day and a place
                app_link=f"/#/tournaments/t/{t['id']}", kicker=" · ".join(x for x in (when, venue) if x), lead=lead,
                chips=chips or None, faq=faq or None, source="Scores come from the tournament's organisers, FIH and KHU Live's scorers.")


# ── every tournament ─────────────────────────────────────────────────────────
def index_page(items: list, today: date) -> dict:
    """items: [(tournament, matches)], newest first."""
    cards = []
    for t, ms in items:
        short = winners_short(ms)
        line = f"Won by {short}" if short else {"upcoming": "Coming up", "ongoing": "On now", "completed": "Finished"}[phase(t, ms, today)]
        cards.append(f'<li><a href="/tournaments/{e(t["id"])}"><span>{e(" · ".join(x for x in (date_range(t, ms), (t.get("venue") or "").strip()) if x))}</span>'
                     f"{e(full_name(t))}<small>{e(line)}</small></a></li>")
    years = sorted({_day(t.get("start_date")).year for t, _ in items if _day(t.get("start_date"))}, reverse=True)
    year = f" {years[0]}" if years else ""
    return dict(path="/tournaments/", title=f"Kenya hockey tournaments{year}: results & winners | KHU Live",
                description="Results, pool tables and winners from Kenya hockey tournaments: "
                            + (_join([full_name(t) for t, _ in items[:3]]) if items else "club, school and national team events") + ".",
                h1=f"Kenya hockey tournaments{year}", crumbs=[("KHU Live", "/"), ("Tournaments", "/tournaments/")],
                body=f'<h2>All tournaments</h2><ul class="rl">{"".join(cards)}</ul>' if cards else '<p class="lead">No tournaments have been added yet.</p>',
                app_link="/#/tournaments", kicker="Cups and festivals",
                lead="Who won, every score and the pool tables from tournaments in Kenya, and from Kenya's national teams abroad.",
                chips=[(len(items), "tournaments")] if items else None,
                source="Scores come from the tournaments' organisers, FIH and KHU Live's scorers.")


# ── latest results ───────────────────────────────────────────────────────────
def results_page(results: list, fixtures: list, parse, leagues: dict, team_slugs: dict, tournaments: list, today: date,
                 enough: int = 40) -> dict:
    """results newest first, fixtures soonest first. leagues: SHORT -> (order, name, slug). Whole match days are
    shown until there are `enough` games, so a day is never cut in half."""
    days = {}
    for m in results:
        d = parse(m.get("date", ""))
        if d.year < 2000 or d.date() > today or not scored(m):
            continue
        days.setdefault(d.date(), []).append((d, m))

    def info(m):
        short = (m.get("league_short") or "").upper()
        return leagues.get(short, (99, m.get("league") or short or "Other games", ""))

    def row(d, m):
        o = outcome(m)
        return {"label": f"{d.hour}:{d.minute:02d}" if d.hour or d.minute else "", "home": m["home_team"], "away": m["away_team"],
                "hs": m.get("home_score"), "as_": m.get("away_score"), "winner": o[0] if o else "", "note": m.get("playoff") and m.get("score_note") or "",
                "home_href": f"/teams/{team_slugs[m['home_team']]}" if m["home_team"] in team_slugs else "",
                "away_href": f"/teams/{team_slugs[m['away_team']]}" if m["away_team"] in team_slugs else ""}

    def by_league(items):
        groups = {}
        for d, m in items:
            groups.setdefault(info(m), []).append((d, m))
        out = []
        for (_, name, slug), ms in sorted(groups.items()):
            head = f'<a href="/leagues/{e(slug)}">{e(name)}</a>' if slug else e(name)
            out.append(f"<h3>{head}</h3>{games_html([row(d, m) for d, m in sorted(ms, key=lambda x: x[0])])}")
        return "".join(out)

    body, shown, latest = [], 0, ""
    for day in sorted(days, reverse=True):
        if shown >= enough:
            break
        items = days[day]
        nice = f"{day:%A} {day.day} {day:%B %Y}"
        if not shown:
            best = min(items, key=lambda x: (info(x[1])[0], -abs(x[1]["home_score"] - x[1]["away_score"])))[1]
            n = len(items)
            latest = (f"The latest {'game was' if n == 1 else f'{n} games were'} played on {nice}"
                      f"{', including' if n > 1 else ':'} {best['home_team']} {best['home_score']}–{best['away_score']} {best['away_team']} "
                      f"({info(best)[1]}).")
            body.append(_qa("What are the latest Kenya hockey results?", latest))
        body.append(f"<h2>{e(nice)}</h2>{by_league(items)}")
        shown += len(items)
    if not shown:
        body.append(_qa("What are the latest Kenya hockey results?", "No results have been recorded yet this season."))
    nxt = [(parse(m.get("date", "")), m) for m in fixtures]
    nxt = [(d, m) for d, m in nxt if d.year >= 2000 and d.date() >= today and not sp.off(m)]
    if nxt:
        d, m = nxt[0]
        rows = [{**row(x, g), "label": f"{x:%a} {x.day} {x:%b}"} for x, g in nxt[:5]]
        body.append(_qa("When is the next Kenya hockey match?",
                          f"{m['home_team']} v {m['away_team']} ({info(m)[1]}) on {sp._nice_date(d)}.", games_html(rows, wide=True))
                    + '<ul class="links"><li><a href="/fixtures/">All fixtures by day and ground</a></li></ul>')
    else:
        body.append(_qa("When is the next Kenya hockey match?", "No league games are scheduled right now. New fixtures show here as soon as the Kenya Hockey Union publishes them."))
    if tournaments:
        body.append('<h2>Tournament results</h2><ul class="links">' + "".join(
            f'<li><a href="/tournaments/{e(t["id"])}">{e(full_name(t))}</a></li>' for t in tournaments[:5]) + "</ul>")
    return dict(path="/results/", title="Kenya hockey results: latest KHU league scores | KHU Live",
                description=f"{latest} Scores from every Kenya Hockey Union league, newest first, and the next fixtures.".strip(),
                h1="Kenya hockey results", crumbs=[("KHU Live", "/"), ("Results", "/results/")], body="".join(body), app_link="/#/results",
                kicker="Every league", lead="The latest scores from every Kenya Hockey Union league, newest first, and the next fixtures.",
                chips=[(shown, "latest results")] if shown else None)


# ── /fixtures/ ───────────────────────────────────────────────────────────────

_GROUNDS = {"dashmesh": "Dashmesh Stadium"}  # the season calendar writes this one two ways
FIXTURES_ABOUT = " Upcoming Kenya Hockey Union games by day and ground."


def _ground(m: dict) -> str:
    v = re.sub(r"\s+", " ", str(m.get("venue") or "")).strip()
    return _GROUNDS.get(v.lower(), v)


def _clock(d) -> str:
    return f"{d.hour}:{d.minute:02d}" if d.hour or d.minute else ""


def _full_day(d) -> str:
    return f"{d:%A} {d.day} {d:%B %Y}"


def fixtures_page(fixtures: list, parse, leagues: dict, team_slugs: dict, tournaments: list, today: date,
                  last_played: date = None, enough: int = 40) -> dict:
    """Upcoming league games by day, then by ground, with start times. fixtures: soonest first. leagues: SHORT ->
    (order, name, slug). tournaments: [(tournament, matches)]. Whole match days are shown until there are `enough`
    games. A game with no ground says so; nothing is filled in."""
    ahead, off = [], []
    for m in fixtures:
        d = parse(m.get("date", ""))
        if sp.off(m):
            off.append((d, m, sp.off(m)))
        elif d.year >= 2000 and d.date() >= today:
            ahead.append((d, m))
    ahead.sort(key=lambda x: x[0])

    def league(m):
        short = (m.get("league_short") or "").upper()
        return leagues.get(short, (99, m.get("league") or short or "Kenya hockey", ""))

    def row(d, m, note=""):
        side = lambda n: f"/teams/{team_slugs[n]}" if n in team_slugs else ""
        return {"label": _clock(d) or "Time TBC", "home": m["home_team"], "away": m["away_team"], "note": note or league(m)[1],
                "home_href": side(m["home_team"]), "away_href": side(m["away_team"])}

    def said(d, m, day=True):
        clock = f" at {_clock(d)}" if _clock(d) else ""
        at = f" at {_ground(m)}" if _ground(m) else ""
        return f"{m['home_team']} v {m['away_team']}" + (f" ({league(m)[1]}) on {_full_day(d)}" if day else "") + clock + at

    sat = today + timedelta(days=(5 - today.weekday()) % 7) if today.weekday() != 6 else today - timedelta(days=1)
    weekend = [(d, m) for d, m in ahead if sat <= d.date() <= sat + timedelta(days=1)]
    soon = [t for t, ms in tournaments if phase(t, ms, today) in ("upcoming", "ongoing")]
    soon.sort(key=lambda t: t.get("start_date") or "")
    body = []
    if weekend:
        d, m = weekend[0]
        days = sorted({x.date() for x, _ in weekend})
        when = " and ".join(f"{x:%A} {x.day}" + (f" {x:%B}" if x.month != days[-1].month else "") for x in days) + f" {days[-1]:%B %Y}"
        n = len(weekend)
        first = said(d, m, day=False) + (f" on {d:%A}" if len(days) > 1 else "")
        answer = (f"{n} league games are on this weekend, {when}. The first is {first}." if n > 1
                  else f"One league game is on this weekend: {said(d, m)}.")
        body.append(_qa("Which Kenya hockey games are on this weekend?", answer))
    elif ahead:
        answer = f"{said(*ahead[0])}."
        body.append(_qa("When is the next Kenya hockey match?", answer))
    else:
        last = f" The last ones were played on {_full_day(last_played)}." if last_played else ""
        answer = f"No league games are scheduled right now.{last} New fixtures show here as soon as the Kenya Hockey Union publishes them."
        body.append(_qa("When is the next Kenya hockey match?", answer))

    shown, by_day, grounds = 0, {}, {}
    for d, m in ahead:
        by_day.setdefault(d.date(), []).append((d, m))
    listed = []
    for day in sorted(by_day):
        if shown >= enough:
            break
        groups = {}
        for d, m in by_day[day]:
            groups.setdefault(_ground(m).lower(), []).append((d, m))
        body.append(f"<h2>{e(_full_day(day))}</h2>")
        # busiest ground first; games whose ground is not announced go last
        for key, ms in sorted(groups.items(), key=lambda g: (g[0] == "", -len(g[1]), g[0])):
            name = _ground(ms[0][1]) or "Ground to be confirmed"
            ms.sort(key=lambda x: (x[0], league(x[1])[0]))
            body.append(f"<h3>{e(name)}</h3>{games_html([row(d, m) for d, m in ms])}")
            if key:
                grounds.setdefault(name, {}).setdefault(day, ms)
        shown += len(by_day[day])
        listed += by_day[day]
    if off:
        rows = [{**row(d, m, f"{league(m)[1]}, {status}"), "label": f"{d:%a} {d.day} {d:%b}" if d.year >= 2000 else ""} for d, m, status in off]
        body.append(f"<h2>Postponed or called off</h2><p class=\"lead\">These games are not being played on the date shown.</p>{games_html(rows, wide=True)}")
    if soon:
        body.append('<h2>Tournaments coming up</h2><ul class="links">' + "".join(
            f'<li><a href="/tournaments/{e(t["id"])}">{e(full_name(t))}</a>{e("".join(", " + x for x in (date_range(t), t.get("venue") or "") if x))}</li>'
            for t in soon) + "</ul>")

    faq = []
    for name, days in sorted(grounds.items(), key=lambda g: -sum(len(ms) for ms in g[1].values()))[:3]:
        day, ms = next(iter(sorted(days.items())))
        faq.append((f"What time are the games at {name}?", f"On {_full_day(day)}: " + _join(
            [f"{_clock(d) or 'time to be confirmed'} {m['home_team']} v {m['away_team']}" for d, m in ms]) + "."))
    faq.append(("Where do these fixtures come from?", "The Kenya Hockey Union's season calendar and website. Dates and grounds can change, "
                "so check again on match day."))
    return dict(path="/fixtures/", title="Kenya hockey fixtures: KHU dates, times & grounds | KHU Live",
                description=answer + FIXTURES_ABOUT,
                h1="Kenya hockey fixtures", crumbs=[("KHU Live", "/"), ("Fixtures", "/fixtures/")], body="".join(body),
                app_link="/#/fixtures", kicker="Every league",
                lead="Upcoming Kenya Hockey Union league games by day and ground, with start times.",
                chips=[(len(ahead), "games coming up" if len(ahead) != 1 else "game coming up")] if ahead else [],
                jsonld=[sp.event_ld({**m, "venue": _ground(m)}, parse, league(m)[1]) for _, m in listed[:20] if m.get("match_url") or not m.get("playoff")], faq=faq)  # not a play-off game that names places
