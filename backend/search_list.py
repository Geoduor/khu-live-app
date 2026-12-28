"""
search_list.py: what the app's search can find, as one small list (about 25 KB on the way to the phone).

The phone keeps the list and searches it itself. So results come while somebody is still typing, a weak connection does
not matter, and nobody's search words are sent anywhere.
"""


def clubs(tables: list, games: list, renamed: dict, page, badge, gender_of) -> list:
    """This season's clubs, then those of earlier seasons that are in no league now.
    tables: this season's, as in /api/standings/all. games: every played one (team_history.games). renamed: {the name a
    club had: its name now}. -> [{name, url, league (code), logo, was: earlier names, until: its last season with us}]"""
    out, known = [], set()
    for block in tables:
        short = block.get("short") or ""
        for r in block.get("standings") or []:
            name = r.get("team") or ""
            if name and (name.lower(), gender_of(short)) not in known:
                known.add((name.lower(), gender_of(short)))
                was = sorted(old for old, now in renamed.items() if now == name)
                out.append({"name": name, "url": r.get("team_url") or "", "league": short, "logo": r.get("team_logo_url") or "", **({"was": was} if was else {})})
    until = {}
    for g in games:
        for side in ("home", "away"):
            name = g[f"{side}_team"]
            key = (name.lower(), gender_of(g["league_short"]))
            if key not in known and name not in renamed and g["season"] >= until.get(key, {"until": ""})["until"]:
                until[key] = {"name": name, "url": page(name), "league": g["league_short"], "logo": badge(name), "until": g["season"]}
    return sorted(out, key=lambda c: c["name"].lower()) + sorted(until.values(), key=lambda c: c["name"].lower())


def players(people: list, records: dict, by_hand, hidden: set, player_id, year_of) -> list:
    """[[id, name, club, season, 1 with a photo]], this season's first. people: player_lists.people. records: everyone we
    hold something about; those KHU's lists do not have are in it when added by hand or named as a scorer."""
    out, listed = [], set()
    for p in people:
        last = p["rows"][-1]
        listed |= p["ids"]
        photo = next((i for i in sorted(p["ids"]) if (records.get(i) or {}).get("has_photo")), "")
        out.append([photo or player_id(last["short"], last["club"], p["name"]), p["name"], last["club"], last["season"], 1 if photo else 0])
    for pid, r in records.items():
        if pid not in listed and pid not in hidden and r["player_name"] and (pid in by_hand or r["goals"]):
            out.append([pid, r["player_name"], r["team_name"], year_of(r["league_short"]), 1 if r["has_photo"] else 0])
    return sorted(out, key=lambda x: (-int(x[3] or 0), x[1].lower()))
