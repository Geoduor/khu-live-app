"""
africa_clubs.py: Kenyan clubs at Africa's club cup, the Africa Cup for Club Champions: every medal, and the other places that are known.

All of it is in past_data/africa_clubs.json, put together on 28 December 2026 from the African Hockey Federation, FIH, the Nation, the
Standard and Wikipedia (`sources` there). Nobody publishes these results in a form a program can read, so a new edition is added to
that file by hand: `when` is the month it was played, `club` the name the club has now, `as` the name it had then.

Pure functions, apart from reading that file.
"""
import functools
import json
import os

FILE = os.path.join(os.path.dirname(__file__), "past_data", "africa_clubs.json")
SIDES = ("women", "men")
MEDALS = ("gold", "silver", "bronze")


@functools.lru_cache(maxsize=1)
def _file() -> dict:
    with open(FILE, encoding="utf-8") as f:
        return json.load(f)


def table(side: str) -> list:
    """The clubs with a medal, the best first: [{club, gold, silver, bronze, titles: when, before: names it had}]."""
    out = {}
    for r in _file()[side]:
        if r["pos"] <= 3:
            c = out.setdefault(r["club"], {"club": r["club"], "gold": 0, "silver": 0, "bronze": 0, "titles": [], "before": []})
            c[MEDALS[r["pos"] - 1]] += 1
            if r["pos"] == 1:
                c["titles"].append(r["when"])
            if r.get("as") and r["as"] not in c["before"]:
                c["before"].append(r["as"])
    return sorted(out.values(), key=lambda c: (-c["gold"], -c["silver"], -c["bronze"], c["club"]))


def editions(side: str) -> list:
    """[{when, place, clubs: [{pos, club, as?, note?}]}], newest first."""
    out = []
    for r in _file()[side]:
        if not out or (out[-1]["when"], out[-1]["place"]) != (r["when"], r["place"]):
            out.append({"when": r["when"], "place": r["place"], "clubs": []})
        out[-1]["clubs"].append({k: r[k] for k in ("pos", "club", "as", "note") if r.get(k)})
    return out


def of_club(is_club) -> dict:
    """What a club's own page says: {titles: [when], as: the names it won them under, second: [when], third: [when]}; {} without a medal.
    is_club(name, "men" or "women") -> is it this one?"""
    mine = [r for side in SIDES for r in _file()[side] if r["pos"] <= 3 and is_club(r["club"], side)]
    if not mine:
        return {}
    at = lambda pos: [r["when"] for r in mine if r["pos"] == pos]
    return {"cup": _file()["name"], "titles": at(1), "as": list(dict.fromkeys(r["as"] for r in mine if r["pos"] == 1 and r.get("as"))), "second": at(2), "third": at(3)}


def page(today: str, link=lambda club, side: {}) -> dict:
    """The whole of it, for the page. link(club, side) -> {url, badge} of a club that has a page here."""
    d = _file()
    dress = lambda rows, side: [{**r, **link(r["club"], side)} for r in rows]
    return {"name": d["name"], "sides": {s: {"medals": dress(table(s), s), "editions": [{**e, "clubs": dress(e["clubs"], s)} for e in editions(s)]} for s in SIDES},
            "next": d["next"]["text"] if today <= d["next"]["until"] else "", "unknown": d["unknown"], "sources": [{"name": n, "url": u} for n, u in d["sources"]]}
