"""
kenya_road.py: the road to the next big tournaments: what Kenya must win to be there, step by step.

FIH decides who qualifies. Every rule here is from FIH itself, read on 28 December 2026:
  - Los Angeles 2028: "Road to LA28" (www.fih.hockey, 16 December 2026) names the champions of the African Games among those who
    qualify straight away, gives the days of the Olympic Qualifiers (10-20 December 2027) and the places in them: one for an African men's team,
    none for an African women's team. Who gets that place: the best of the continent's championship that is not there yet (the
    qualification system for LA28, version of 4 June 2026).
  - Junior World Cup 2027: the best three of the Junior Africa Cup ("Qualification Criteria for FIH Hockey Junior World Cup 2027").
  - Days and places of the African tournaments: FIH's calendar for 2027 (21 December 2026).
When FIH changes a rule or a day, change ROADS and nothing else. How a tournament ended comes from the app's own tournaments.

Pure functions: rows in, rows out. No database and no network here.
"""
FIH_LA28 = "https://www.fih.hockey/news/road-to-la28-olympic-hockeys-qualifiers-set-for-december-2027"
FIH_JWC = "https://www.fih.hockey/static-assets/pdf/qualification-system-for-2027-fih-junior-world-cups.pdf"

# Each step: `through`: the places that lead straight to the goal; `next`: the places that lead to the step after it;
# `text`: what is at stake. A step without an `end` has no days yet, and `when` says what is known.
ROADS = [
    {"goal": "Olympic Games", "title": "Road to Los Angeles 2028", "source": FIH_LA28, "teams": {
        "men": [
            {"name": "African Games 2027", "place": "Cairo, Egypt", "start": "2027-08-22", "end": "2027-09-03", "through": 1, "next": 2,
             "text": "The champions go straight to the Olympic Games. The next best team gets a last chance in December."},
            {"name": "Olympic Qualifiers 2027", "place": "hosts not named yet", "start": "2027-12-10", "end": "2027-12-20", "through": 2,
             "text": "The last chance, with one place for Africa. Two tournaments of eight teams: the best two of each go to the Olympic Games."},
            {"name": "Olympic Games 2028", "place": "Los Angeles, United States", "start": "2028-07-12", "end": "2028-07-29", "text": "Kenya's men played there seven times, last in 1988."}],
        "women": [
            {"name": "African Games 2027", "place": "Cairo, Egypt", "start": "2027-08-22", "end": "2027-09-03", "through": 1,
             "text": "The champions go straight to the Olympic Games. It is the only way there: African women have no place in the last qualifiers."},
            {"name": "Olympic Games 2028", "place": "Los Angeles, United States", "start": "2028-07-12", "end": "2028-07-29", "text": "It would be the first time for Kenya's women."}]}},
    {"goal": "Junior World Cup", "title": "Road to the Junior World Cup 2027", "source": FIH_JWC, "teams": {
        "men-u21": [
            {"name": "Junior Africa Cup 2027", "place": "Nairobi", "start": "2027-01-22", "end": "2027-01-30", "through": 3, "text": "The best three teams go to the Junior World Cup."},
            {"name": "Junior World Cup 2027", "place": "host not named yet", "when": "Later in 2027", "text": "24 teams. Kenya's men played there in 1982."}],
        "women-u21": [
            {"name": "Junior Africa Cup 2027", "place": "Nairobi", "start": "2027-01-22", "end": "2027-01-30", "through": 3, "text": "The best three teams go to the Junior World Cup."},
            {"name": "Junior World Cup 2027", "place": "host not named yet", "when": "Later in 2027", "text": "24 teams. Kenya's women played there in 1993."}]}},
]


def _ended(step: dict, evs: list):
    """Kenya's place at this step's tournament, or None while it is not known. evs: the team's events (kenya.py)."""
    return next((e.get("pos") for e in evs if e["name"].lower().removeprefix("fih ") == step["name"].lower() and e.get("pos")), None)


def road(team: str, evs: list, today: str) -> dict:
    """{title, goal, source, reached, steps: [{name, place, start, end, when, text, state, pos}]} for a team, or {}.
    state: "open" (still to come, or on), "through" (Kenya qualified here), "next" (Kenya goes on to the next step), "out" (Kenya
    did not make it), "done" (over, and nothing is known) or "off" (not needed, or out of reach)."""
    found = next((r for r in ROADS if team in r["teams"]), None)
    if not found:
        return {}
    steps, reached, lost = [], False, False
    *before, goal = found["teams"][team]
    if (goal.get("end") or "9999") < today:
        return {}  # over: until the next road is written down there is nothing to show
    for s in before:
        pos = _ended(s, evs)
        state = "off" if reached or lost else "open" if pos is None and s["end"] >= today else "done" if pos is None else \
            "through" if pos <= s["through"] else "next" if pos <= s.get("next", 0) else "out"
        reached, lost = reached or state == "through", lost or state == "out"
        steps.append({**{k: s[k] for k in ("name", "place", "start", "end", "text")}, "state": state, **({"pos": pos} if pos and state != "off" else {})})
    steps.append({**{k: goal[k] for k in ("name", "place", "start", "end", "when", "text") if k in goal}, "goal": True, "state": "off" if lost else "through" if reached else "open"})
    return {"title": found["title"], "goal": found["goal"], "source": found["source"], "reached": reached, "steps": steps}
