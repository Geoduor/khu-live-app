"""
seo_pages.py: plain, fast HTML pages that search engines can read.

The app itself is a single page that draws everything with JavaScript and
keeps its place in the "#" part of the address, which search engines ignore.
So Google sees one page. These pages give every league, team and past season
its own real address with the facts written into the HTML:

    https://khulive.co.ke/leagues/                  all leagues
    https://khulive.co.ke/leagues/premier-league-men
    https://khulive.co.ke/teams/                    all teams
    https://khulive.co.ke/teams/butali-warriors
    https://khulive.co.ke/seasons/                  past seasons
    https://khulive.co.ke/seasons/2023
    https://khulive.co.ke/news/                     weekly round-ups (roundups.py)
    https://khulive.co.ke/sitemap.xml               every address above

Vercel forwards those addresses to /api/seo/... through the edge Worker,
which keeps each page for a few minutes. Every page links into the live app,
carries schema.org data (breadcrumbs, teams, upcoming matches) and the
"unofficial" notice. Nothing here writes anything; every value is escaped.
"""
import html
import json
import re
from datetime import datetime, timedelta, timezone

SITE = "https://khulive.co.ke"
EAT = timezone(timedelta(hours=3))

_slug_re = re.compile(r"[^a-z0-9]+")


def slug(text: str) -> str:
    return _slug_re.sub("-", (text or "").lower()).strip("-")[:80]


def league_slug(key: str) -> str:
    return key.replace("_", "-")


def e(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def current_year(leagues: dict) -> str:
    for lg in leagues.values():
        m = re.search(r"(20\d\d)", lg.get("url", ""))
        if m:
            return m.group(1)
    return str(datetime.now(EAT).year)


def _iso(dt) -> str:
    if not dt or dt == datetime.min:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=EAT)
    return dt.isoformat()


def _nice_date(dt) -> str:
    if not dt or dt == datetime.min:
        return ""
    s = dt.strftime("%a %d %b %Y")
    if dt.hour or dt.minute:
        s += dt.strftime(", %H:%M")
    return s


def ordinal(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


# ── page shell ───────────────────────────────────────────────────────────────
CSS = """
:root{--ink:#191512;--muted:#6f6660;--line:#e8e2de;--bg:#fbf8f7;--card:#fff;--red:#b3141b;--green:#0f6b37}
@media (prefers-color-scheme:dark){:root{--ink:#f3efec;--muted:#a59c96;--line:#2c2724;--bg:#110e0d;--card:#1a1615}}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);background:var(--bg)}
a{color:var(--red)}header{border-top:4px solid;border-image:linear-gradient(90deg,#111 25%,#b3141b 25% 50%,#fff 50% 75%,#0f6b37 75%) 1;
background:var(--card);border-bottom:1px solid var(--line)}
.wrap{max-width:860px;margin:0 auto;padding:0 16px}
.top{display:flex;align-items:center;gap:10px;padding:10px 0}.top img{width:40px;height:40px}
.brand{font-weight:800;font-size:20px;color:var(--ink);text-decoration:none}.brand small{display:block;font-size:11px;font-weight:600;color:var(--muted);letter-spacing:.04em}
nav.crumbs{font-size:13px;color:var(--muted);margin:16px 0 4px}nav.crumbs a{color:var(--muted)}
h1{font-size:28px;line-height:1.2;margin:4px 0 8px}h2{font-size:19px;margin:28px 0 8px}
.lead{color:var(--muted);margin:0 0 14px}
.cta{display:inline-block;background:var(--red);color:#fff;text-decoration:none;font-weight:700;padding:10px 16px;border-radius:999px;margin:6px 0 4px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;font-size:14px}
th,td{padding:8px 6px;text-align:center;border-bottom:1px solid var(--line)}th{font-size:12px;color:var(--muted);font-weight:700}
td.t,th.t{text-align:left}td.t a{color:var(--ink);text-decoration:none;font-weight:600}td.t img{width:20px;height:20px;vertical-align:-5px;margin-right:6px;object-fit:contain}
tr:last-child td{border-bottom:0}
ul.m{list-style:none;padding:0;margin:0;background:var(--card);border:1px solid var(--line);border-radius:12px}
ul.m li{display:grid;grid-template-columns:1fr auto 1fr;gap:8px;padding:9px 12px;border-bottom:1px solid var(--line);font-size:14px}
ul.m li:last-child{border-bottom:0}.h{text-align:right;font-weight:600}.a{font-weight:600}.s{font-weight:800;min-width:46px;text-align:center}
ul.m .d{grid-column:1/-1;color:var(--muted);font-size:12px;text-align:center;margin-top:-4px}
ul.links{columns:2;padding-left:18px}ul.links li{margin:3px 0}
h3{font-size:16px;margin:18px 0 6px}
footer{margin:36px 0 28px;padding-top:14px;border-top:1px solid var(--line);color:var(--muted);font-size:13px}
@media (max-width:520px){h1{font-size:23px}ul.links{columns:1}th.x,td.x{display:none}}
"""


def page(*, path: str, title: str, description: str, h1: str, crumbs: list, body: str,
         jsonld: list = None, app_link: str = "/", noindex: bool = False) -> str:
    url = SITE + path
    crumb_ld = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": SITE + href}
        for i, (name, href) in enumerate(crumbs)]}
    graph = [crumb_ld] + (jsonld or [])
    crumb_html = " › ".join(
        (f'<a href="{e(href)}">{e(name)}</a>' if i < len(crumbs) - 1 else e(name))
        for i, (name, href) in enumerate(crumbs))
    ld = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    return f"""<!doctype html>
<html lang="en-KE"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<meta name="robots" content="{'noindex, follow' if noindex else 'index, follow, max-image-preview:large'}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="KHU Live">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(description)}">
<meta property="og:url" content="{e(url)}"><meta property="og:image" content="{SITE}/og-logo.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#FBF8F7"><link rel="icon" href="/favicon.ico"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<style>{CSS}</style>
<script type="application/ld+json">{ld}</script>
</head><body>
<header><div class="wrap top"><img src="/khu-crest.png" alt="" width="40" height="40">
<a class="brand" href="/">KHU Live<small>UNOFFICIAL KENYA HOCKEY FAN APP</small></a></div></header>
<main class="wrap">
<nav class="crumbs" aria-label="Breadcrumb">{crumb_html}</nav>
<h1>{e(h1)}</h1>
{body}
<p><a class="cta" href="{e(app_link)}">Open live in the KHU Live app</a></p>
<footer>
<p><a href="/leagues/">League tables</a> · <a href="/news/">Weekly round-ups</a> · <a href="/teams/">Teams</a> · <a href="/seasons/">Past seasons</a> · <a href="/about.html">About</a> · <a href="/privacy.html">Privacy</a></p>
<p>KHU Live is an unofficial fan app. It is not affiliated with or endorsed by the Kenya Hockey Union. Data comes from the public
<a href="https://www.kenyahockeyunion.org/" rel="nofollow noopener">kenyahockeyunion.org</a> website.</p>
</footer></main></body></html>"""


# ── pieces ───────────────────────────────────────────────────────────────────
def logo_img(raw: str, api_base: str) -> str:
    if not raw:
        return ""
    if "kenyahockeyunion.org" in raw:
        from urllib.parse import quote
        raw = f"{api_base}/api/logo?url={quote(raw, safe='')}"
    elif not raw.startswith("https://"):
        return ""
    return f'<img src="{e(raw)}" alt="" loading="lazy" width="20" height="20">'


def table_html(rows: list, team_slugs: dict, api_base: str) -> str:
    out = ['<table><thead><tr><th>#</th><th class="t">Team</th><th>P</th><th>W</th><th>D</th><th>L</th>'
           '<th class="x">GD</th><th>Pts</th></tr></thead><tbody>']
    for i, r in enumerate(rows):
        name = r.get("team", "")
        s = team_slugs.get(name)
        link = f'<a href="/teams/{e(s)}">{e(name)}</a>' if s else e(name)
        out.append(f'<tr><td>{e(r.get("position") or i + 1)}</td><td class="t">{logo_img(r.get("team_logo_url", ""), api_base)}{link}</td>'
                   f'<td>{e(r.get("played"))}</td><td>{e(r.get("won"))}</td><td>{e(r.get("drawn"))}</td><td>{e(r.get("lost"))}</td>'
                   f'<td class="x">{e(r.get("goal_diff"))}</td><td><strong>{e(r.get("points"))}</strong></td></tr>')
    out.append("</tbody></table>")
    return "".join(out)


def matches_html(matches: list, parse_date, team_slugs: dict, results: bool) -> str:
    if not matches:
        return '<p class="lead">None right now.</p>'
    out = ['<ul class="m">']
    for m in matches:
        dt = parse_date(m.get("date", ""))
        hs, as_ = m.get("home_score"), m.get("away_score")
        mid = f"{e(hs)}–{e(as_)}" if results and hs is not None and as_ is not None else "vs"

        def team(n):
            s = team_slugs.get(n)
            return f'<a href="/teams/{e(s)}">{e(n)}</a>' if s else e(n)
        extra = " · ".join(x for x in (_nice_date(dt) or m.get("date", ""), m.get("venue", ""), m.get("league_short", "")) if x)
        out.append(f'<li><span class="h">{team(m.get("home_team", ""))}</span><span class="s">{mid}</span>'
                   f'<span class="a">{team(m.get("away_team", ""))}</span><span class="d">{e(extra)}</span></li>')
    out.append("</ul>")
    return "".join(out)


def event_ld(m: dict, parse_date, league_name: str) -> dict:
    dt = parse_date(m.get("date", ""))
    ev = {"@type": "SportsEvent", "name": f'{m.get("home_team", "")} vs {m.get("away_team", "")}',
          "sport": "Field hockey", "startDate": _iso(dt),
          "eventStatus": "https://schema.org/EventScheduled",
          "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
          "homeTeam": {"@type": "SportsTeam", "name": m.get("home_team", "")},
          "awayTeam": {"@type": "SportsTeam", "name": m.get("away_team", "")},
          "competitor": [{"@type": "SportsTeam", "name": m.get("home_team", "")},
                         {"@type": "SportsTeam", "name": m.get("away_team", "")}],
          "superEvent": {"@type": "SportsEvent", "name": league_name},
          "location": {"@type": "Place", "name": m.get("venue") or "Kenya",
                       "address": {"@type": "PostalAddress", "addressCountry": "KE"}},
          "organizer": {"@type": "SportsOrganization", "name": "Kenya Hockey Union", "url": "https://www.kenyahockeyunion.org/"}}
    if not ev["startDate"]:
        ev.pop("startDate")
    return ev


def sitemap(urls: list) -> str:
    today = datetime.now(EAT).date().isoformat()
    items = "".join(f"<url><loc>{e(SITE + u)}</loc><lastmod>{today}</lastmod><changefreq>{f}</changefreq>"
                    f"<priority>{p}</priority></url>" for u, f, p in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>\n'
