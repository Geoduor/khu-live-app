"""
seo_kenya.py: web pages about Kenya's national teams, for search engines and for sharing. kenya.py has the facts.

    https://khulive.co.ke/kenya/           the six teams, what comes next, the best finishes
    https://khulive.co.ke/kenya/<team>     next game, last tournament, finishes, squad, scorers, every game on record
    https://khulive.co.ke/kenya/umpires    Kenya's umpires and officials abroad (officials.py)
    https://khulive.co.ke/kenya/clubs      Kenyan clubs at Africa's club cup (africa_clubs.py)

Under-18 players are named in the app, as on FIH's own pages, but not here: search engines keep a child's name for years.

Pure functions: rows in, HTML out, like seo_tournaments.py.
"""
from datetime import date

import seo_pages as sp
import seo_tournaments as st
from kenya import KENYA, TEAMS, played

e = sp.e
WHO = {"men": "men", "women": "women", "men-u21": "under-21 men", "women-u21": "under-21 women", "men-u18": "under-18 men", "women-u18": "under-18 women"}
TITLE = {"men": "men's hockey team", "women": "women's hockey team", "men-u21": "men's U21 hockey team", "women-u21": "women's U21 hockey team",
         "men-u18": "men's U18 hockey team", "women-u18": "women's U18 hockey team"}
WORLD = {"Olympic Games", "World Cup", "Commonwealth Games", "Hockey5s World Cup", "Junior World Cup", "Youth Olympic Games", "Youth Hockey5s World Cup"}
SOURCES = ("Results, squads and places come from the match system of FIH, the world hockey federation (tms.fih.ch), and the last two results of 1984 from "
           "Olympedia. Places at African tournaments before 2013 come from the African Hockey Federation and Wikipedia. The world ranking and the rules for qualifying are FIH's.")


def _long(day: str, time: str = "") -> str:
    d = date.fromisoformat(day)
    return f"{d:%A} {d.day} {d:%B %Y}" + (f" at {time}" if time else "")


def _days(ev: dict) -> str:
    return st.date_range({"start_date": ev["start"], "end_date": ev["end"]})


def _wdl(r: dict) -> str:
    return f"won {r['won']}, drew {r['drawn']}, lost {r['lost']}"


def _finished(ev: dict) -> str:
    return f"{'champions' if ev['pos'] == 1 else sp.ordinal(ev['pos'])} of {ev['of']} teams" if ev.get("pos") else ""


def games_html(ev: dict) -> str:
    rows = []
    for g in ev["games"]:
        away, done = g.get("away"), g.get("for") is not None
        mine, theirs = g.get("for"), g.get("against")
        so = g.get("so")
        winner = "" if not done or mine == theirs and not so else KENYA if (so[0] > so[1] if mine == theirs else mine > theirs) else g["opp"]
        note = "a walkover: not played" if g.get("forfeit") else f"{winner} won {max(so)}–{min(so)} on a shoot-out" if so else "after extra time" if g.get("aet") else ""
        rows.append({"label": g["stage"], "home": g["opp"] if away else KENYA, "away": KENYA if away else g["opp"], "hs": theirs if away else mine,
                     "as_": mine if away else theirs, "winner": winner, "note": note})
    return st.games_html(rows, wide=True)


def event_html(ev: dict) -> str:
    how = "; ".join(x for x in (_finished(ev), _wdl(ev) if ev["played"] else "") if x)
    name = f'<a href="/tournaments/{e(ev["tid"])}">{e(ev["name"])}</a>' if ev.get("tid") else e(ev["name"])
    return f'<h3>{name}</h3><p>{e(ev["place"])}, {e(_days(ev))}{f": {e(how)}" if how else ""}.</p>{games_html(ev) if ev["games"] else ""}'


def finishes_html(rows: list) -> str:
    body = "".join(f'<tr><td class="t">{e(f["name"])}</td><td>{len(f["places"])}</td><td class="t"><b>{e("Champions" if f["best"] == 1 else sp.ordinal(f["best"]))}</b> '
                   f'in {e(st._join([str(y) for y in f["years"]]))}</td></tr>' for f in rows)
    return f'<table><thead><tr><th class="t">Competition</th><th>Times</th><th class="t">Best finish</th></tr></thead><tbody>{body}</tbody></table>'


def squad_html(ev: dict) -> str:
    caps = any(p.get("caps") for p in ev["squad"])
    body = "".join(f'<tr><td><span class="pos">{e(p["no"] or "")}</span></td><td class="t">{e(p["name"])}{" (captain)" if p.get("captain") else ""}{" (goalkeeper)" if p.get("gk") else ""}</td>'
                   f'<td>{p["games"]}</td><td class="pts">{p["goals"]}</td>' + (f'<td>{p.get("caps") or ""}</td>' if caps else "") + "</tr>" for p in ev["squad"])
    return ('<table><thead><tr><th>No.</th><th class="t">Player</th><th>Games</th><th>Goals</th>' + ("<th>Caps</th>" if caps else "")
            + f"</tr></thead><tbody>{body}</tbody></table>")


def scorers_html(rows: list) -> str:
    body = "".join(f'<tr><td class="t">{e(r["name"])}</td><td>{r["games"]}</td><td class="pts">{r["goals"]}</td></tr>' for r in rows)
    return f'<table><thead><tr><th class="t">Player</th><th>Games</th><th>Goals</th></tr></thead><tbody>{body}</tbody></table>'


def opponents_html(rows: list) -> str:
    body = "".join(f'<tr><td class="t">{e(r["opp"])}</td><td>{r["played"]}</td><td>{r["won"]}</td><td>{r["drawn"]}</td><td>{r["lost"]}</td><td class="x">{r["for"]}–{r["against"]}</td></tr>' for r in rows)
    return ('<table><thead><tr><th class="t">Country</th><th>P</th><th>W</th><th>D</th><th>L</th><th class="x">Goals</th></tr></thead>' + f"<tbody>{body}</tbody></table>")


def next_answer(n: dict, who: str) -> str:
    """When Kenya plays next, in one or two sentences."""
    if not n:
        return f"No tournament of Kenya's {who} is on the calendar here at the moment."
    g = n["game"]
    at = f"at the {n['name']} in {n['place']}"
    if g and g.get("live"):
        return f"Now: {KENYA} {g['live']['for']}–{g['live']['against']} {g['opp']}, {at}."
    if g:
        return f"{KENYA} v {g['opp']} on {_long(g['date'], g.get('time', ''))}{' Kenya time' if g.get('time') else ''}, {at}."
    days = st.date_range({"start_date": n["start"], "end_date": n["end"]})
    return f"The {n['name']} is on {days} at {n['venue']}. " + ("Kenya's games there have been played." if n["out"] else "The fixtures have not been published yet.")


def ranking_answer(p: dict) -> str:
    """"Kenya's men are 48th of 104 countries on FIH's world ranking and 5th in Africa (28 December 2026)." """
    first, *more = p["ranking"]
    day = date.fromisoformat(first["updated"])
    five = f" In Hockey5s they are {sp.ordinal(more[0]['rank'])} of {more[0]['of']}." if more else ""
    return (f"Kenya's {WHO[p['team']]} are {sp.ordinal(first['rank'])} of {first['of']} countries on FIH's world ranking and {sp.ordinal(first['place'])} in Africa, "
            f"with {round(first['points']):,} points ({day.day} {day:%B %Y}).{five}")


def ranking_html(r: dict) -> str:
    """The African countries on a ranking and, where FIH tells, what Kenya's last games did."""
    rows = "".join(f'<tr><td><span class="pos">{i}</span></td><td class="t">{"<b>" + e(a["name"]) + "</b>" if a["name"] == KENYA else e(a["name"])}</td><td>{sp.ordinal(a["rank"])}</td><td class="pts">{round(a["points"]):,}</td></tr>'
                   for i, a in enumerate(r["africa"], 1))
    out = f'<table><thead><tr><th>Africa</th><th class="t">Country</th><th>World</th><th>Points</th></tr></thead><tbody>{rows}</tbody></table>'
    if r.get("games"):
        body = "".join(f'<tr><td class="t">{e(g["opp"])} {g["for"]}–{g["against"]}, {e(_short(g["date"]))}</td><td>{_points(g["points"])}</td><td>{sp.ordinal(g["after"])}</td></tr>' for g in r["games"][:6])
        out += f'<h3>What the last games did</h3><table><thead><tr><th class="t">Game</th><th>Points</th><th>Place after</th></tr></thead><tbody>{body}</tbody></table>'
    return out


def _points(n: float) -> str:
    """"+50", "−51", "0"."""
    return f"{round(n):+d}".replace("-", "−") if round(n) else "0"


def _short(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} {d:%b %Y}"


def road_answer(p: dict) -> str:
    """How Kenya can reach the next Olympic Games or Junior World Cup, or how it went, in a few sentences."""
    r = p["road"]
    out = []
    for s in r["steps"]:
        if s.get("goal"):
            if r["reached"]:
                out.append(f"Kenya will be at the {s['name']}.")
            continue
        when = f" ({st.date_range({'start_date': s['start'], 'end_date': s['end']})}, {s['place']})"
        out.append(f"{s['name']}{when}: {s['text']}" if s["state"] == "open" else
                   f"{s['name']}{when}: Kenya finished {sp.ordinal(s['pos'])}" + {"through": " and qualified.", "next": " and went on to the next step.", "out": " and did not qualify."}[s["state"]] if s.get("pos") else "")
    return " ".join(x for x in out if x)


def records_html(p: dict) -> str:
    """The biggest wins and defeats and, for the seniors, who has the most caps."""
    out = []
    for k in p["kinds"]:
        line = lambda label, g: f'<li><b>{label}:</b> <span class="nb">{g["for"]}–{g["against"]}</span> against {e(g["opp"])}, {e(g["event"]["name"])}</li>' if g else ""
        items = line("Biggest win", k["records"]["win"]) + line("Biggest defeat", k["records"]["defeat"])
        if items:
            out.append(f'<h2>Records{": " + ("Hockey5s" if k["five"] else "eleven-a-side") if len(p["kinds"]) > 1 else ""}</h2><ul>{items}</ul>')
    if p["caps"]:
        body = "".join(f'<tr><td class="t">{e(c["name"])}</td><td class="pts">{c["caps"]}</td></tr>' for c in p["caps"])
        old = p.get("legend")
        legend = (f' {e(old["name"])} played {old["games"]} games for Kenya from {old["from"]} to {old["to"]}: <a href="{e(old["source"])}" rel="noopener">his story at FIH</a>.' if old else "")
        out.append(f"<h2>Most caps</h2><p>Games for the senior eleven-a-side team, as FIH counts them. Its count has few players from before 2013.{legend}</p>"
                   f'<table><thead><tr><th class="t">Player</th><th>Caps</th></tr></thead><tbody>{body}</tbody></table>')
    if p["prizes"] and not p["team"].endswith("u18"):
        out.append("<h2>Prizes won by Kenyans</h2><ul>" + "".join(f'<li><b>{e(x["name"])}:</b> {e(st._join([w.lower() if i else w for i, w in enumerate(x["what"])]))}, {e(x["event"]["name"])}</li>' for x in p["prizes"]) + "</ul>")
    return "".join(out)


def _team_ld(team: str) -> dict:
    return {"@type": "SportsTeam", "name": f"Kenya {TITLE[team]}", "sport": "Field hockey", "url": f"{sp.SITE}/kenya/{team}",
            "memberOf": {"@type": "SportsOrganization", "name": "Kenya Hockey Union"}}


def team_page(p: dict, others: list) -> dict:
    """Keyword arguments for seo_pages.page(). p: kenya.team_page(); others: [(key, title)] of the other teams."""
    team, who, child = p["team"], WHO[p["team"]], p["team"].endswith("u18")
    done = [ev for ev in p["events"] if played(ev["games"])]
    kind = p["kinds"][0]
    r = kind["record"]
    body, faq = [st._qa(f"When do Kenya's {who} play next?", next_answer(p["next"], who))], []
    if done:
        last = done[0]
        did = "won it" if last.get("pos") == 1 else f"finished {_finished(last)}" if last.get("pos") else f"played {last['played']} games"
        how = f"Kenya's {who} {did}: {_wdl(last)}."
        body.append(st._qa(f"How did Kenya do at the {last['name']}?", how, games_html(last)))
    if p["ranking"]:
        body.append(st._qa(f"What is the world ranking of Kenya's {who}?", ranking_answer(p), ranking_html(p["ranking"][0])))
    if p["road"] and (road := road_answer(p)):
        body.append(st._qa(f"How can Kenya's {who} reach the {p['road']['goal']}{' in Los Angeles' if p['road']['goal'] == 'Olympic Games' else ''}?", road))
    if p["finishes"]:
        body.append(f"<h2>Finishes</h2>{finishes_html(p['finishes'])}")
        for f in p["finishes"][:3]:
            best = "They won it" if f["best"] == 1 else f"{sp.ordinal(f['best'])[0].upper()}{sp.ordinal(f['best'])[1:]} place"
            faq.append((f"What is the best finish of Kenya's {who} at the {f['name']}?", f"{best}, in {st._join([str(y) for y in f['years']])}."))
    squad = next((ev for ev in done if ev.get("squad")), None)
    if squad and not child:
        coach = f" Head coach: {squad['coach']}." if squad.get("coach") else ""
        body.append(f"<h2>Latest squad</h2><p>{e(squad['name'])}, {e(_days(squad))}.{e(coach)}</p>{squad_html(squad)}")
    for k in p["kinds"]:
        label = "Hockey5s" if k["five"] else "Eleven-a-side"
        if k["scorers"] and not child:
            body.append(f"<h2>Top scorers since 2013{': Hockey5s' if k['five'] and len(p['kinds']) > 1 else ''}</h2>{scorers_html(k['scorers'])}")
        body.append(f"<h2>Against other countries{f': {label}' if len(p['kinds']) > 1 else ''}</h2><p>{k['record']['played']} games on record since {k['since']}: "
                    f"{_wdl(k['record'])}, goals {k['record']['for']}–{k['record']['against']}. Walkovers are not counted.</p>{opponents_html(k['opponents'])}")
    body.append(records_html(p))
    body.append("<h2>Every tournament</h2>" + "".join(event_html(ev) for ev in p["events"]))
    body.append('<h2>Kenya\'s other teams</h2><ul class="links">' + "".join(f'<li><a href="/kenya/{k}">Kenya {e(t)}</a></li>' for k, t in others) + "</ul>")
    # A place at a world event says more than the same one in Africa: fourth in the world goes before second in Africa.
    best = min(p["finishes"], key=lambda f: f["best"] + (0 if f["name"] in WORLD else 3), default=None)
    proud = f" Best: {'champions' if best['best'] == 1 else sp.ordinal(best['best'])} at the {best['name']} in {best['years'][-1]}." if best else ""
    return dict(path=f"/kenya/{team}", title=f"Kenya {TITLE[team]}: results, {'finishes' if child else 'squad'} & history | KHU Live",
                description=f"Kenya {TITLE[team]}: next games, every result FIH has since {kind['since']}, {'' if child else 'the squad, top scorers, '}and all finishes.{proud}",
                h1=f"Kenya {TITLE[team]}", crumbs=[("KHU Live", "/"), ("Kenya teams", "/kenya/"), (TEAMS[team][1], f"/kenya/{team}")], body="".join(body), jsonld=[_team_ld(team)],
                app_link=f"/#/tournaments/kenya/{team}", kicker="National team", faq=faq, source=SOURCES,
                lead=f"Every game on FIH's record since {kind['since']}: {r['played']} played, {_wdl(r)}.",
                chips=[(len(done), "tournaments"), (r["played"], "games"), (r["won"], "won")])


def index_page(pages: list, today: date) -> dict:
    """pages: kenya.team_page() of every team."""
    ahead = sorted((p["next"] for p in pages if p["next"]), key=lambda n: (n["game"] or {}).get("date") or n["start"])
    body = [st._qa("When does Kenya play next?", next_answer(ahead[0], WHO[ahead[0]["team"]]) if ahead else "No tournament of Kenya is on the calendar here at the moment.")]
    cards = []
    for p in pages:
        last = next((ev for ev in p["events"] if played(ev["games"])), None)
        small = "; ".join(x for x in (f"{sp.ordinal(p['ranking'][0]['rank'])} in the world" if p["ranking"] else "", f"{last['name']}: {_finished(last) or _wdl(last)}" if last else "") if x)
        cards.append(f'<li><a href="/kenya/{p["team"]}"><span>{e(p["short"])}</span>Kenya {e(TITLE[p["team"]])}<small>{e(small)}</small></a></li>')
    body.append(f'<h2>The teams</h2><ul class="rl">{"".join(cards)}</ul>')
    body.append('<h2>More from Kenyan hockey</h2><ul class="links"><li><a href="/kenya/umpires">Kenyan umpires abroad</a></li><li><a href="/kenya/clubs">Kenyan clubs in Africa</a></li></ul>')
    for p in pages:
        if p["finishes"]:
            body.append(f'<h2>{e(p["short"])}: finishes</h2>{finishes_html(p["finishes"])}')
    total = sum(k["record"]["played"] for p in pages for k in p["kinds"])
    ranked = [p for p in pages if p["ranking"] and p["team"] in ("men", "women")]
    faq = [*([("What is Kenya's world ranking in hockey?", " ".join(ranking_answer(p) for p in ranked))] if ranked else []),
           ("What is the best finish of Kenya's hockey team at the World Cup?", "Fourth place, at the first World Cup, in Barcelona in 1971."),
           ("How many times has Kenya played hockey at the Olympic Games?", "Seven times, all by the men: 1956, 1960, 1964, 1968, 1972, 1984 and 1988. The best finish was sixth, in Tokyo in 1964.")]
    return dict(path="/kenya/", title="Kenya national hockey teams: results, squads & history | KHU Live",
                description=f"Kenya's national field hockey teams, men, women, under-21 and under-18: next games, {total} results since the 1956 Olympics, squads and all finishes.",
                h1="Kenya national hockey teams", crumbs=[("KHU Live", "/"), ("Kenya teams", "/kenya/")], body="".join(body), jsonld=[_team_ld("men"), _team_ld("women")],
                app_link="/#/tournaments/kenya", kicker="National teams", faq=faq, source=SOURCES,
                lead="Men, women, under-21 and under-18: what comes next, and every game on record since Melbourne 1956.",
                chips=[(total, "games on record"), (sum(len([ev for ev in p["events"] if played(ev["games"])]) for p in pages), "tournaments")])


# ── umpires and clubs ────────────────────────────────────────────────────────
def _table(heads: list, rows: list) -> str:
    """rows: lists of cells, already escaped; the first column is text, the others are numbers or short words."""
    return ("<table><thead><tr>" + "".join(f'<th{" class=t" if i == 0 else ""}>{e(h)}</th>' for i, h in enumerate(heads)) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f'<td{" class=t" if i == 0 else ""}>{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows) + "</tbody></table>")


def umpires_page(p: dict) -> dict:
    """p: officials.page()."""
    people = p["people"]
    listed, others, officials = [x for x in people if x.get("panel")], [x for x in people if x["umpire"] and not x.get("panel")], [x for x in people if not x["umpire"]]
    times = lambda n: f"{n} international{'' if n == 1 else 's'}"
    on = _day(p["panel"])
    names = st._join([f"{x['name']} ({times(x['caps']) if x['caps'] else 'no senior international yet'})" for x in listed])
    number = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"]
    answer = f"{number[len(listed)] if len(listed) < 11 else len(listed)} Kenyan{' is' if len(listed) == 1 else 's are'} on FIH's list of active umpires of {on}: {names}."
    body = [st._qa("Who are Kenya's international hockey umpires?", answer, _table(["Umpire", "Panel", "Internationals", "Since"], [[e(x["name"]), e(x["panel"]), x["caps"], x["since"]] for x in listed]))]
    for x in listed:
        jobs = "".join(f"<li><b>{e(ev['name'])}</b>, {e(ev['place'])}: {e(_small(ev['did']))}</li>" for ev in x["events"])
        body.append(f"<h2>{e(x['name'])}</h2><p>{e(_umpire_line(x))}</p><ul>{jobs}</ul>")
    if others:
        body.append("<h2>Other Kenyan umpires</h2>" + _table(["Umpire", "Internationals", "Games in all", "Last"], [[e(x["name"]), x["caps"], x["umpired"], x["last"][:4]] for x in others]))
    if officials:
        many = lambda n: "One tournament, the" if n == 1 else f"{n} tournaments, last the"
        rows = "".join(f"<li><b>{e(x['name'])}</b>: {many(len(x['events']))} {e(x['events'][0]['name'])} ({e(_small(x['events'][0]['did']))})</li>" for x in officials)
        body.append(f"<h2>Judges, technical officers and umpires managers</h2><ul>{rows}</ul>")
    body.append('<p>An international is a game between two senior eleven-a-side teams, as FIH counts them.</p><ul class="links"><li><a href="/kenya/">Kenya\'s national teams</a></li></ul>')
    top = listed[0] if listed else people[0]
    faq = [(f"How many international hockey matches has {top['name']} umpired?", _umpire_line(top))]
    return dict(path="/kenya/umpires", title="Kenya's international hockey umpires & officials | KHU Live",
                description=f"Kenya's hockey umpires abroad: {', '.join(x['name'] for x in listed[:3])} and others, with their internationals and every tournament they worked at.",
                h1="Kenyan hockey umpires abroad", crumbs=[("KHU Live", "/"), ("Kenya teams", "/kenya/"), ("Umpires", "/kenya/umpires")], body="".join(body), jsonld=[],
                app_link="/#/tournaments/kenya/umpires", kicker="Umpires and officials", faq=faq, source="From the match system of FIH, the world hockey federation (tms.fih.ch).",
                lead="Who umpires for Kenya at international tournaments, and where they have been.",
                chips=[(len(listed), "on FIH's list"), (len(people), "umpires and officials"), (len({ev["name"] for x in people for ev in x["events"]}), "tournaments")])


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def _small(s: str) -> str:
    return s[:1].lower() + s[1:]


def _umpire_line(x: dict) -> str:
    """"40 games between senior teams, 10 as the video umpire and 26 of younger teams or in Hockey5s, since 2015."""
    younger = x["umpired"] - x["caps"]
    parts = [(x["caps"], "between senior teams"), (x["video"], "as the video umpire"), (younger, "of younger teams or in Hockey5s")]
    told = [f"{n} {w}" for n, w in parts if n]
    if not told:
        return f"At {len(x['events'])} tournament{'' if len(x['events']) == 1 else 's'} since {x['since']}."
    first, _, rest = told[0].partition(" ")
    return f"{st._join([f'{first} game' + ('' if first == '1' else 's') + f' {rest}', *told[1:]])}, since {x['since']}."


def clubs_page(p: dict, slugs: dict) -> dict:
    """p: africa_clubs.page(). slugs: {club: the address of its page here}."""
    name = lambda club: f'<a href="/teams/{slugs[club]}">{e(club)}</a>' if club in slugs else e(club)
    sides, count = p["sides"], {2: "twice", 10: "ten times"}
    often = lambda n: count.get(n, f"{n} times")

    def won(c: dict) -> str:
        before = f", as {st._join(c['before'][::-1])}," if c["before"] else ""
        return f"{c['club']}{before} " + (often(c["gold"]) if c["gold"] > 1 else f"in {c['titles'][0]}")

    def line(c: dict) -> str:
        then = f" (then {e(c['as'])})" if c.get("as") else ""
        note = f", {e(_small(c['note']))}" if c.get("note") else ""
        return f"{name(c['club'])}{then} {'champions' if c['pos'] == 1 else sp.ordinal(c['pos'])}{note}"

    champions = {s: [c for c in sides[s]["medals"] if c["gold"]] for s in ("women", "men")}
    answer = " ".join(f"{s.capitalize()}: {st._join([won(c) for c in champions[s]])}." for s in ("women", "men") if champions[s])
    body = [st._qa(f"Which Kenyan hockey clubs have won the {p['name']}?", answer)]
    for s in ("women", "men"):
        body.append(f"<h2>{s.capitalize()}: medals</h2>" + _table(["Club", "Gold", "Silver", "Bronze"], [[name(c["club"]), c["gold"], c["silver"], c["bronze"]] for c in sides[s]["medals"]]))
        rows = "".join(f"<li><b>{e(ed['when'])}</b>{', ' + e(ed['place']) if ed['place'] else ''}: {'; '.join(line(c) for c in ed['clubs'])}</li>" for ed in sides[s]["editions"])
        body.append(f"<h3>{s.capitalize()}: every edition with a Kenyan club among the first</h3><ul>{rows}</ul>")
    body.append(f"<p>{e(' '.join(x for x in (p['next'], p['unknown']) if x))}</p><h2>Sources</h2><ul class=\"links\">" + "".join(f'<li><a href="{e(x["url"])}" rel="nofollow noopener">{e(x["name"])}</a></li>' for x in p["sources"]) + "</ul>")
    best = sides["women"]["medals"][0]
    faq = [(f"How many times has Telkom won the {p['name']}?", f"{often(best['gold']).capitalize()}: {st._join(best['titles'][::-1])}. The club is called {best['club']} now.")]
    if champions["men"]:
        faq.append(("Has a Kenyan men's hockey club ever been champion of Africa?", f"Yes: {st._join([won(c) for c in champions['men']])}. {p['unknown']}".strip()))
    total = lambda k: sum(c[k] for s in ("women", "men") for c in sides[s]["medals"])
    return dict(path="/kenya/clubs", title="Kenyan clubs at Africa's hockey club cup: medals and results | KHU Live",
                description="Kenyan clubs' medals at the Africa Cup for Club Champions since 1990: Telkom's ten titles, Lakers' win of 2026, Sliders, Kenya Armed Forces and more.",
                h1="Kenyan hockey clubs in Africa", crumbs=[("KHU Live", "/"), ("Kenya teams", "/kenya/"), ("Clubs in Africa", "/kenya/clubs")], body="".join(body), jsonld=[],
                app_link="/#/tournaments/kenya/clubs", kicker=p["name"], faq=faq, source="From the African Hockey Federation, FIH and Kenyan newspapers. The sources are listed above.",
                lead="The medals Kenyan clubs have won at Africa's club cup since 1990, women and men.",
                chips=[(total("gold"), "gold"), (total("silver"), "silver"), (total("bronze"), "bronze")])
