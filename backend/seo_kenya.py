"""
seo_kenya.py: web pages about Kenya's national teams, for search engines and for sharing. kenya.py has the facts.

    https://khulive.co.ke/kenya/           the six teams, what comes next, the best finishes
    https://khulive.co.ke/kenya/<team>     next game, last tournament, finishes, squad, scorers, every game on record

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
           "Olympedia. Places at African tournaments before 2013 come from the African Hockey Federation and Wikipedia.")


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
        small = f"{last['name']}: {_finished(last) or _wdl(last)}" if last else ""
        cards.append(f'<li><a href="/kenya/{p["team"]}"><span>{e(p["short"])}</span>Kenya {e(TITLE[p["team"]])}<small>{e(small)}</small></a></li>')
    body.append(f'<h2>The teams</h2><ul class="rl">{"".join(cards)}</ul>')
    for p in pages:
        if p["finishes"]:
            body.append(f'<h2>{e(p["short"])}: finishes</h2>{finishes_html(p["finishes"])}')
    total = sum(k["record"]["played"] for p in pages for k in p["kinds"])
    faq = [("What is the best finish of Kenya's hockey team at the World Cup?", "Fourth place, at the first World Cup, in Barcelona in 1971."),
           ("How many times has Kenya played hockey at the Olympic Games?", "Seven times, all by the men: 1956, 1960, 1964, 1968, 1972, 1984 and 1988. The best finish was sixth, in Tokyo in 1964.")]
    return dict(path="/kenya/", title="Kenya national hockey teams: results, squads & history | KHU Live",
                description=f"Kenya's national field hockey teams, men, women, under-21 and under-18: next games, {total} results since the 1956 Olympics, squads and all finishes.",
                h1="Kenya national hockey teams", crumbs=[("KHU Live", "/"), ("Kenya teams", "/kenya/")], body="".join(body), jsonld=[_team_ld("men"), _team_ld("women")],
                app_link="/#/tournaments/kenya", kicker="National teams", faq=faq, source=SOURCES,
                lead="Men, women, under-21 and under-18: what comes next, and every game on record since Melbourne 1956.",
                chips=[(total, "games on record"), (sum(len([ev for ev in p["events"] if played(ev["games"])]) for p in pages), "tournaments")])
