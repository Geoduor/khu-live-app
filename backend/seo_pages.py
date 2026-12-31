"""
seo_pages.py: plain, fast HTML pages that search engines can read.

The app itself is a single page that draws everything with JavaScript and
keeps its place in the "#" part of the address, which search engines ignore.
So Google sees one page. These pages give every league, team and past season
its own real address with the facts written into the HTML:

    https://khulive.co.ke/leagues/                  the top of every league table
    https://khulive.co.ke/leagues/premier-league-men
    https://khulive.co.ke/teams/                    all teams
    https://khulive.co.ke/teams/butali-warriors
    https://khulive.co.ke/seasons/                  past seasons
    https://khulive.co.ke/seasons/2023
    https://khulive.co.ke/news/                     weekly round-ups (roundups.py)
    https://khulive.co.ke/tournaments/              tournaments (seo_tournaments.py)
    https://khulive.co.ke/tournaments/gesoko-memorial-hockey-tournament-4th-edition
    https://khulive.co.ke/results/                  latest scores from every league (seo_tournaments.py)
    https://khulive.co.ke/fixtures/                 upcoming league games by day and ground (seo_tournaments.py)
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
# Who writes these pages, for the byline and for search and AI tools (schema.org author/publisher).
ORG = {"@type": "Organization", "name": "KHU Live", "url": SITE + "/about.html", "logo": SITE + "/icon-512.png"}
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
    """A start or an end for schema.org. A day without a time stays a day: midnight would be a time nobody gave."""
    if not dt or dt == datetime.min:
        return ""
    if not (dt.hour or dt.minute):
        return dt.date().isoformat()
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
:root{--ink:#17110f;--muted:#6f645e;--line:#ece4df;--bg:#f7f2ef;--card:#fff;--soft:#f3ece8;--red:#c0161f;--red-d:#8e0f15;--green:#0f7a3d;--gold:#e0a526}
@media (prefers-color-scheme:dark){:root{--ink:#f4efec;--muted:#a69b95;--line:#2d2522;--bg:#0f0b0a;--card:#181211;--soft:#211917}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
a{color:inherit;text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:880px;margin:0 auto;padding:0 16px}
.bar{position:sticky;top:0;z-index:5;background:rgba(16,11,10,.92);backdrop-filter:blur(8px);color:#fff}
.bar-in{display:flex;align-items:center;justify-content:space-between;gap:12px;height:56px}
.brand{display:flex;align-items:center;gap:10px;font-weight:900;font-size:18px;letter-spacing:.01em}
.brand img{width:32px;height:32px}.brand small{display:block;font-size:10px;font-weight:700;letter-spacing:.08em;opacity:.65;text-transform:uppercase}
.bar-cta{background:var(--red);color:#fff;font-weight:800;font-size:13px;padding:8px 14px;border-radius:999px}
.stripe{height:4px;background:linear-gradient(90deg,#111 0 25%,var(--red) 25% 50%,#fff 50% 75%,var(--green) 75%)}
.hero{background:#2E0F13;color:#fff;padding:22px 0 26px}
.crumbs{font-size:12.5px;opacity:.7;margin-bottom:10px}.crumbs a{text-decoration:underline;text-underline-offset:2px}
.kicker{display:inline-block;font-size:11.5px;font-weight:900;letter-spacing:.12em;text-transform:uppercase;color:var(--gold);
  background:rgba(224,165,38,.12);border:1px solid rgba(224,165,38,.35);padding:4px 10px;border-radius:999px;margin:0 0 10px}
h1{font-size:clamp(26px,6.4vw,40px);line-height:1.08;letter-spacing:-.02em;font-weight:900;margin:0 0 12px}
.hero .lead{color:rgba(255,255,255,.78);font-size:16.5px;margin:0;max-width:62ch}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.chip{display:inline-flex;align-items:baseline;gap:6px;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.14);
  border-radius:12px;padding:8px 12px;font-size:12px;color:rgba(255,255,255,.75);text-transform:uppercase;letter-spacing:.06em;font-weight:700}
.chip b{font-size:20px;color:#fff;letter-spacing:0}
main{padding:8px 0 10px}
h2{font-size:22px;letter-spacing:-.01em;font-weight:900;margin:34px 0 12px}h3{font-size:13px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:22px 0 10px;font-weight:800}
p{margin:0 0 12px}.lead{color:var(--muted)}
.hero .updated{color:rgba(255,255,255,.6);font-size:13px;margin:10px 0 0}.hero .updated a{color:inherit}
.answer{margin:-4px 0 14px;font-size:16px}
.faq{margin:0 0 18px}.faq dt{font-weight:700;margin-top:10px}.faq dd{margin:2px 0 0;color:var(--muted)}
.spot{margin:-14px 0 8px;background:var(--card);border:1px solid var(--line);border-radius:20px;padding:18px 16px 16px;box-shadow:0 10px 30px rgba(0,0,0,.08);position:relative;z-index:1}
.spot-k{font-size:11px;font-weight:900;letter-spacing:.12em;text-transform:uppercase;color:var(--red);margin-bottom:10px}
.spot-board{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:10px;text-align:center}
.spot-team{display:flex;flex-direction:column;align-items:center;gap:8px;font-weight:800;font-size:14px;line-height:1.2}
.spot-team img,.spot-team .ini{width:52px;height:52px}
.spot-score{font-size:40px;font-weight:900;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.spot p{margin:12px 0 0;text-align:center;color:var(--muted);font-size:14.5px}
.lg{margin-top:30px}
.lg-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;border-bottom:3px solid var(--ink);padding-bottom:6px;margin-bottom:14px}
.lg-head h2{margin:0;font-size:21px}.lg-head a{font-size:13px;font-weight:800;color:var(--red);white-space:nowrap}
.story{font-size:16.5px;line-height:1.65}
.mg{list-style:none;padding:0;margin:0 0 6px;display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}
.mc{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px 12px}
.mc-when{font-size:11.5px;color:var(--muted);font-weight:700;letter-spacing:.02em;margin-bottom:6px;text-transform:uppercase}.mc-when b{color:var(--ink)}
.mc-row{display:grid;grid-template-columns:22px 1fr auto;align-items:center;gap:9px;padding:3px 0;font-size:14.5px;color:var(--muted)}
.mc-row.win{color:var(--ink);font-weight:800}.mc-row.draw{color:var(--ink);font-weight:600}
.mc-row .sc{font-weight:900;font-size:17px;font-variant-numeric:tabular-nums;min-width:18px;text-align:right}
.mc-row.fix{color:var(--ink);font-weight:700}
img.lg-logo,.ini{width:22px;height:22px;border-radius:6px;object-fit:contain;background:#fff}
.ini{display:inline-flex;align-items:center;justify-content:center;font-size:10px;font-weight:900;color:#fff;background:#5a4a44;border-radius:6px}
.spot .ini{font-size:18px;border-radius:12px}
.callout{display:flex;gap:10px;align-items:flex-start;background:var(--soft);border-radius:12px;padding:11px 14px;margin:14px 0 10px;font-weight:600;font-size:14.5px}
.callout:before{content:"";flex:0 0 4px;align-self:stretch;border-radius:4px;background:var(--red)}
table{width:100%;border-collapse:separate;border-spacing:0;background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden;font-size:14px}
th,td{padding:9px 6px;text-align:center;border-bottom:1px solid var(--line)}th{font-size:11px;color:var(--muted);font-weight:800;text-transform:uppercase;letter-spacing:.06em;background:var(--soft)}
tr:last-child td{border-bottom:0}td.t,th.t{text-align:left}td.t a{font-weight:700}.tn{display:flex;align-items:center;gap:9px}.tn img,.tn .ini{flex:0 0 22px}
td.pts{font-weight:900}tr.lead1 td{background:rgba(224,165,38,.12)}tr.lead1 td:first-child{box-shadow:inset 3px 0 0 var(--gold)}
.pos{display:inline-block;min-width:22px;font-weight:800;color:var(--muted)}tr.lead1 .pos{color:var(--ink)}
.rl{list-style:none;padding:0;margin:0;display:grid;gap:10px}
.rl a{display:block;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 14px;font-weight:800;line-height:1.3}
.rl a span{display:block;font-size:11.5px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--red);margin-bottom:3px}
.rl a small{display:block;margin-top:3px;font-size:14px;font-weight:600;color:var(--muted)}
.jump{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 -10px}
.jump a{display:flex;align-items:center;min-height:44px;padding:0 18px;border:1px solid var(--line);border-radius:999px;background:var(--card);font-size:14.5px;font-weight:800}
h2[id]{scroll-margin-top:72px}
.tops{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:18px 20px;align-items:start}
.tops h3{margin:0 0 8px;font-size:16.5px;letter-spacing:0;text-transform:none;color:var(--ink)}.tops h3 a{text-decoration:none}.tops .x{display:none}
.tops .all{display:inline-flex;align-items:center;min-height:44px;font-size:14px;font-weight:700;text-decoration:underline;text-underline-offset:3px}
.gl{list-style:none;margin:10px 0 0;padding:0;background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden}
.gl li{display:grid;grid-template-columns:62px 1fr auto 1fr;gap:2px 8px;align-items:baseline;padding:9px 12px;border-bottom:1px solid var(--line);font-size:14px;line-height:1.3}
.gl.k li{grid-template-columns:78px 1fr auto 1fr}.gl li:last-child{border-bottom:0}.nb{white-space:nowrap}
.gl small{font-size:12px;color:var(--muted)}.gl .h{text-align:right}.gl b{font-weight:900;font-variant-numeric:tabular-nums;white-space:nowrap}
.gl .w{font-weight:800}.gl em{grid-column:2/-1;text-align:center;font-style:normal;font-size:12.5px;color:var(--muted)}
h3 a{text-decoration:underline;text-underline-offset:2px}
ul.links{columns:2;padding-left:18px}ul.links li{margin:4px 0}ul.links a{text-decoration:underline;text-underline-offset:2px}
.cta{display:inline-block;background:var(--red);color:#fff;font-weight:800;padding:12px 18px;border-radius:999px;margin:26px 0 6px;text-decoration:none!important}
.more{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13.5px;font-weight:700;margin-top:28px;padding-top:16px;border-top:1px solid var(--line)}
footer{color:var(--muted);font-size:12.5px;margin:10px 0 30px}footer a{text-decoration:underline}
@media (max-width:520px){ul.links{columns:1}th.x,td.x{display:none}.spot-score{font-size:34px}}
"""


def page(*, path: str, title: str, description: str, h1: str, crumbs: list, body: str,
         jsonld: list = None, app_link: str = "/", noindex: bool = False,
         kicker: str = "", lead: str = "", chips: list = None, updated=None, faq: list = None, source: str = "") -> str:
    """The shell every search-engine page shares: top bar, dark hero (crumbs,
    kicker, H1, lead, stat chips), the body, links and the unofficial notice."""
    url = SITE + path
    crumb_ld = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": SITE + href}
        for i, (name, href) in enumerate(crumbs)]}
    graph = [crumb_ld] + [x for x in jsonld or [] if x]
    # AI answer tools quote pages that say plainly who wrote them, when their facts were true, and answer questions directly.
    upd = _as_eat(updated)
    if not noindex:
        web = {"@type": "WebPage", "url": url, "name": title, "description": description, "inLanguage": "en-KE",
               "isPartOf": {"@type": "WebSite", "name": "KHU Live", "url": SITE + "/"}, "author": ORG, "publisher": ORG}
        if upd:
            web["dateModified"] = upd.isoformat(timespec="minutes")
        graph.append(web)
    if faq:
        graph.append(faq_ld(faq))
        body = body + faq_html(faq)
    stamp = (f' · Updated <time datetime="{upd.isoformat(timespec="minutes")}">{e(_nice_when(upd))}</time> (Kenya time)' if upd else "")
    upd_html = "" if noindex else f'<p class="updated">By <a href="/about.html">KHU Live</a>{stamp}</p>'
    crumb_html = " › ".join(
        (f'<a href="{e(href)}">{e(name)}</a>' if i < len(crumbs) - 1 else e(name))
        for i, (name, href) in enumerate(crumbs))
    ld = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    from_html = e(source) if source else ('Data comes from the public\n<a href="https://www.kenyahockeyunion.org/" rel="nofollow noopener">'
                                          'kenyahockeyunion.org</a> website.')
    chip_html = ('<div class="chips">' + "".join(f"<span class=\"chip\"><b>{e(v)}</b>{e(k)}</span>" for v, k in chips) + "</div>") if chips else ""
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
<meta name="theme-color" content="#120b0a"><link rel="icon" href="/favicon.ico"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<style>{CSS}</style>
<script type="application/ld+json">{ld}</script>
</head><body>
<header class="bar"><div class="wrap bar-in">
<a class="brand" href="/"><img src="/khu-crest-small.png" alt="" width="32" height="32"><span>KHU Live<small>Unofficial fan app</small></span></a>
<a class="bar-cta" href="{e(app_link)}">Open app</a></div></header>
<div class="stripe"></div>
<section class="hero"><div class="wrap">
<nav class="crumbs" aria-label="Breadcrumb">{crumb_html}</nav>
{f'<p class="kicker">{e(kicker)}</p>' if kicker else ''}
<h1>{e(h1)}</h1>
{f'<p class="lead">{e(lead)}</p>' if lead else ''}
{chip_html}
{upd_html}
</div></section>
<main class="wrap">
{body}
<a class="cta" href="{e(app_link)}">Open live in the KHU Live app</a>
<nav class="more" aria-label="More"><a href="/news/">Weekly round-ups</a><a href="/leagues/">League tables</a><a href="/fixtures/">Fixtures</a><a href="/results/">Results</a><a href="/tournaments/">Tournaments</a><a href="/kenya/">Kenya teams</a><a href="/teams/">Teams</a><a href="/seasons/">Past seasons</a><a href="/about.html">About</a><a href="/privacy.html">Privacy</a></nav>
<footer>
<p>KHU Live is an unofficial fan app. It is not affiliated with or endorsed by the Kenya Hockey Union. {from_html}</p>
</footer></main></body></html>"""



def _as_eat(dt):
    """A datetime (or ISO text) as Kenya time, or None. Naive values are already Kenya time."""
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except ValueError:
            return None
    if not isinstance(dt, datetime) or dt.year < 2000:
        return None
    return dt.replace(tzinfo=EAT) if dt.tzinfo is None else dt.astimezone(EAT)


def _nice_when(dt) -> str:
    h = dt.hour % 12 or 12
    return f"{dt.day} {dt.strftime('%b %Y')}, {h}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def qa(question: str, answer: str, inner: str = "") -> str:
    """A section that opens with the question people ask (and type into AI tools), answered in one sentence, then the detail."""
    return f'<h2>{e(question)}</h2><p class="answer">{e(answer)}</p>{inner}'


def faq_html(qas: list) -> str:
    """Short question-and-answer block: each answer is one plain sentence an answer engine can quote whole."""
    items = "".join(f"<dt>{e(q)}</dt><dd>{e(a)}</dd>" for q, a in qas)
    return f'<h2>Quick answers</h2><dl class="faq">{items}</dl>'


def faq_ld(qas: list) -> dict:
    return {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qas]}

# ── pieces ───────────────────────────────────────────────────────────────────
def logo_img(raw: str, name: str = "", size: int = 22) -> str:
    """The team's crest, or its initials when there is none. It comes from the website the page is on, through the logo
    proxy (/api/ in vercel.json): that is near and connected already, unlike the address of the edge Worker."""
    if raw and "kenyahockeyunion.org" in raw:
        from urllib.parse import quote
        raw = f"/api/logo?url={quote(raw, safe='')}"
    if raw and raw.startswith(("https://", "/api/logo?")):
        return f'<img class="lg-logo" src="{e(raw)}" alt="" loading="lazy" width="{size}" height="{size}">'
    initials = "".join(w[0] for w in re.findall(r"[A-Za-z0-9]+", name or "")[:2]).upper() or "?"
    return f'<span class="ini" aria-hidden="true">{e(initials)}</span>'


def table_html(rows: list, team_slugs: dict, label: str = "") -> str:
    named = f' aria-label="{e(label)}"' if label else ""
    out = [f'<table{named}><thead><tr><th>#</th><th class="t">Team</th><th>P</th><th>W</th><th>D</th><th>L</th>'
           '<th class="x">GD</th><th>Pts</th></tr></thead><tbody>']
    for i, r in enumerate(rows):
        name = r.get("team", "")
        s = team_slugs.get(name)
        link = f'<a href="/teams/{e(s)}">{e(name)}</a>' if s else e(name)
        pos = r.get("position") or i + 1
        lead = ' class="lead1"' if str(pos) == "1" else ""
        out.append(f'<tr{lead}><td><span class="pos">{e(pos)}</span></td><td class="t"><span class="tn">{logo_img(r.get("team_logo_url", ""), name)}<span>{link}</span></span></td>'
                   f'<td>{e(r.get("played"))}</td><td>{e(r.get("won"))}</td><td>{e(r.get("drawn"))}</td><td>{e(r.get("lost"))}</td>'
                   f'<td class="x">{e(r.get("goal_diff"))}</td><td class="pts">{e(r.get("points"))}</td></tr>')
    out.append("</tbody></table>")
    return "".join(out)


TOP_ROWS = 5  # how much of each table the Leagues page shows


def _leaders(group: list) -> str:
    """Who is top of each table in one sentence: "Western Jaguars lead the men's table with 38 points and
    Blazers Hockey Club the women's with 47." Tables with no points yet are left out."""
    mixed = len({lg.get("gender") for lg in group}) > 1
    said = []
    for lg in group:
        top = lg["rows"][0]
        if not top.get("team") or str(top.get("points") or "0") == "0":
            continue
        whose = {"men": "men's", "women": "women's"}.get(lg.get("gender"), "")
        if lg.get("zone"):
            what = f"the {whose + ' ' if mixed and whose else ''}{lg['name'].split('—')[-1].strip()}"
        else:
            what = f"the {whose}{'' if said else ' table'}" if whose else f"the {lg['name']}"
        pts = f"{top['points']}" + ("" if said else " point" if str(top["points"]) == "1" else " points")
        said.append(f"{top['team']} {'' if said else 'lead '}{what} with {pts}")
    if not said:
        return ""
    return (", ".join(said[:-1]) + " and " + said[-1] if len(said) > 1 else said[0]) + "."


def top_tables_html(leagues: list, team_slugs: dict) -> str:
    """The Leagues page: the top of every table, Premier then Super then National League (its zones together),
    each with a link to the full one. leagues: [{slug, name, tier, gender, zone, rows}] in the app's order."""
    tiers = {}
    for lg in leagues:
        if lg.get("rows"):
            tiers.setdefault(lg.get("tier") or 99, []).append(lg)
    if not tiers:
        return '<h2>All leagues</h2><p class="lead">Tables are loading, check back in a minute.</p>'
    groups = [(re.split(r" (?:Men|Women)\b", g[0]["name"])[0], g) for _, g in sorted(tiers.items())]
    out = ['<nav class="jump" aria-label="Jump to a league">'
           + "".join(f'<a href="#{slug(name)}">{e(name.replace(" League", ""))}</a>' for name, _ in groups) + "</nav>"]
    for name, group in groups:
        said = _leaders(group)
        out.append(f'<h2 id="{slug(name)}">{e(name)} tables</h2>' + (f'<p class="answer">{e(said)}</p>' if said else "") + '<div class="tops">')
        for lg in group:
            rows, href = lg["rows"], f"/leagues/{e(lg['slug'])}"
            whole = len(rows) <= TOP_ROWS + 1      # never hide a single team
            more = "Results and fixtures" if whole else f"All {len(rows)} teams, results and fixtures"
            out.append(f'<section><h3><a href="{href}">{e(lg["name"])}</a></h3>'
                       + table_html(rows if whole else rows[:TOP_ROWS], team_slugs, f'{lg["name"]} table')
                       + f'<a class="all" href="{href}">{more}</a></section>')
        out.append("</div>")
    return "".join(out)


def _short_when(dt, raw: str) -> str:
    if not dt or dt == datetime.min:
        return raw or ""
    s = dt.strftime("%a %d %b")
    if dt.hour or dt.minute:
        s += dt.strftime(" · %H:%M")
    return s


def off(m: dict) -> str:
    """What stopped a game from being played on its day: "postponed", "cancelled", "abandoned" or "suspended". Else ""."""
    status = (m.get("status_info") or {}).get("status")
    return status if status in ("postponed", "cancelled", "abandoned", "suspended") else ""


WALKOVER = "Walkover"  # the reason a notice "awarded" has for a walkover


def walkover(m: dict) -> bool:
    """5-0 to one side by decision, whatever happened on the pitch."""
    info = m.get("status_info") or {}
    return bool(m.get("walkover")) or (info.get("status") == "awarded" and info.get("reason") == WALKOVER)


def matches_html(matches: list, parse_date, team_slugs: dict, results: bool,
                 logos: dict = None) -> str:
    """Results or fixtures as small score cards (winner in bold, crest beside each team)."""
    if not matches:
        return '<p class="lead">None right now.</p>'
    logos = logos or {}
    out = ['<ul class="mg">']
    for m in matches:
        dt = parse_date(m.get("date", ""))
        hs, as_ = m.get("home_score"), m.get("away_score")
        scored = results and hs is not None and as_ is not None
        when = e(" · ".join(x for x in (_short_when(dt, m.get("date", "")), m.get("venue", "")) if x))
        if off(m) and not results:  # a game played later may still carry the notice of its first day
            when = f"<b>{off(m).capitalize()}</b> · {when}"
        elif results and walkover(m):
            when = f"<b>{WALKOVER}</b> · {when}"

        def team(n):
            s = team_slugs.get(n)
            return f'<a href="/teams/{e(s)}">{e(n)}</a>' if s else e(n)

        def row(n, mine, theirs):
            if not scored:
                cls, sc = "fix", ""
            else:
                cls = "win" if mine > theirs else ("draw" if mine == theirs else "")
                sc = e(mine)
            logo = logo_img(m.get(f"{'home' if n == m.get('home_team') else 'away'}_logo_url") or logos.get(n, ""), n)
            return f'<div class="mc-row {cls}">{logo}<span>{team(n)}</span><span class="sc">{sc}</span></div>'
        out.append(f'<li class="mc"><div class="mc-when">{when}</div>'
                   f'{row(m.get("home_team", ""), hs, as_)}{row(m.get("away_team", ""), as_, hs)}</li>')
    out.append("</ul>")
    return "".join(out)


# schema.org events, for Google's event results. Google asks for a name, a start and a place, and suggests the rest:
# description, picture, organiser, performers and `offers`. The last is the price at the gate, which nobody has told us.
PICTURE = SITE + "/og-logo.png"
SLOT = timedelta(minutes=90)  # KHU's fixture lists put a game on a ground every hour and a half
# A notice on a game, in schema.org's words. The game keeps its day, as Google asks: that is how Google knows which one it was.
_NOTICE = {"postponed": "EventPostponed", "suspended": "EventPostponed", "cancelled": "EventCancelled", "abandoned": "EventCancelled",
           "rescheduled": "EventRescheduled"}


def event_ld(m: dict, parse_date, league_name: str) -> dict:
    """One game to come, or {} while its day is not known: Google takes no event without one."""
    dt, venue = parse_date(m.get("date", "")), m.get("venue") or ""
    if not _iso(dt):
        return {}
    teams = [{"@type": "SportsTeam", "name": m.get(k, "")} for k in ("home_team", "away_team")]
    home, away = (x["name"] for x in teams)
    about = ", ".join(x for x in (_nice_date(dt), venue, off(m)) if x)
    ev = {"@type": "SportsEvent", "name": f"{home} vs {away}",
          "description": f"{home} against {away} in the {league_name}: {about}. Live score, table and past meetings on KHU Live.",
          "image": [PICTURE], "sport": "Field hockey", "startDate": _iso(dt), "endDate": _iso(dt + SLOT) if dt.hour or dt.minute else "",
          "previousStartDate": _iso(parse_date(m.get("original_date") or "")),  # only a game with a new day has one
          "eventStatus": "https://schema.org/" + _NOTICE.get((m.get("status_info") or {}).get("status"), "EventScheduled"),
          "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
          "homeTeam": teams[0], "awayTeam": teams[1], "competitor": teams, "performer": teams,
          "location": {"@type": "Place", "name": venue or "Kenya",
                       "address": {"@type": "PostalAddress", "addressCountry": "KE"}},
          "organizer": {"@type": "SportsOrganization", "name": "Kenya Hockey Union", "url": "https://www.kenyahockeyunion.org/"}}
    return {k: v for k, v in ev.items() if v}


def sitemap(urls: list) -> str:
    """urls: (path, changefreq, priority) or (path, changefreq, priority, lastmod). lastmod is the day the
    page's content really last changed (YYYY-MM-DD); with none, the entry has no <lastmod> at all. Never
    stamp today's date on everything: Google stops trusting lastmod on a site that always says "today"."""
    items = ""
    for u, f, p, *rest in urls:
        day = rest[0] if rest else None
        mod = f"<lastmod>{e(day)}</lastmod>" if day and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else ""
        items += f"<url><loc>{e(SITE + u)}</loc>{mod}<changefreq>{f}</changefreq><priority>{p}</priority></url>"
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>\n'
