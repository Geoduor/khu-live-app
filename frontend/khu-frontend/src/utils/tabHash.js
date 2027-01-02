// Remembers WHERE you are in the web address, so a refresh (or a link sent to a
// friend) opens the same screen instead of Home. Examples:
//   #/results                                   a tab
//   #/table/premier_league_men                  the Table tab on a league
//   #/table/2018/PLM                            the Table tab on a past season and league
//   #/table/premier_league_men/stats            ...on its Stats (or moves; or results of a past season)
//   #/tournaments/past                          Cups → Champions
//   #/tournaments/kenya/men-u21/1772            Cups → Kenya, a team, one of its tournaments
//   #/tournaments/kenya/men/1815/21793          ...and one game of that tournament, by its number at FIH
//   #/tournaments/kenya/women/ranking           ...or its world ranking, or one of its tabs
//   #/tournaments/kenya/umpires/11400           Kenya's umpires abroad, and one of them
//   #/tournaments/kenya/clubs/men               Kenyan clubs at Africa's club cup
//   #/tournaments/t/<id>/women/tables           a tournament, Women, Tables
//   #/fixtures?o=team&u=<khu url>&n=<name>&l=<league>   a team page on top of a tab
//   ...?o=match&u=<khu url, or game:<league>-<day>-<clubs>>  ?o=player&id=<id>  ?o=shop  ?o=bracket  ?o=news  ?o=following
//   ...?o=search&q=<what was typed>                the search (this part of an address stays on the phone)
//   ...?o=vs&a=<team>&b=<team>&l=<league code>     two teams' head-to-head
//   ...?o=ground&k=<key>                           enter a game's score at the ground. The key is taken out of the address at once
//   ...?o=predict&v=groups   ...?o=predict&g=<code>   score predictions, the groups, one of them
//   ...?o=predict&me=<number>                      go on with somebody's games on another phone. Taken out of the address at once, too
//   ...?o=fantasy&v=points                         fantasy hockey: the team, the points, the groups; &g= and &me= as in the predictions
//   ...?o=fantasy&l=PLW                            the game of another league (PLW, SLM, SLW); without &l= the men's Premier League
//   ...?o=whatif&l=<league>                        pick the results that are left in a league
//   ...?o=eleven&u=<khu url>&n=<name>&l=<league>   a club's players to pick an eleven from; &k=women: Kenya's
//   ...?o=poster&w=results&l=<league code>         a weekend's results or fixtures as pictures (no league: all)
//   ...?o=review&l=<league code>&n=<club>&s=<year>  a season in numbers (no club: the league's; no year: this season)
// Home with nothing open keeps the clean address. Every part is checked against a
// strict pattern (and team/match links must point at kenyahockeyunion.org, or be our own
// name for a game KHU has no page for), so a hand-edited or hostile address can never do
// anything but open Home.
export const TAB_IDS = ["home", "table", "fixtures", "results", "tournaments"];
const KEY_RE = /^[a-z0-9_-]{1,60}$/;
const TID_RE = /^[A-Za-z0-9_-]{1,80}$/;
const CAT_RE = /^[a-z]{1,20}$/;
const VIEWS = ["matches", "tables", "scorers"];
const TABLE_VIEWS = ["stats", "moves", "results"]; // besides the table itself
export const KENYA_TEAMS = ["men", "women", "men-u21", "women-u21", "men-u18", "women-u18"];
const ELEVENS = KENYA_TEAMS.slice(0, 4); // the under-18s play five-a-side
const KENYA_VIEWS = ["tournaments", "records", "ranking"]; // besides what a team's page opens on
export const KENYA_PAGES = ["umpires", "clubs"]; // pages that belong to no team
const EVENT_RE = /^[A-Za-z0-9_.-]{1,90}$/;
const GAME_RE = /^\d{1,8}$/;
const ID_RE = /^[A-Za-z0-9_-]{1,60}$/;
const SHORT_RE = /^[A-Za-z0-9-]{1,12}$/;
const LEAGUE_RE = /^[A-Za-z0-9_-]{1,60}$/; // a club's league, as its code or as the key of its page
const SEASON_RE = /^\d{4}[A-Za-z0-9_-]{0,16}$/;
const PLAY_VIEWS = { predict: ["games", "groups", "points"], fantasy: ["team", "points", "groups"] }; // the pages of the two games for points; each opens on its first
const CODE_RE = /^[A-Z2-9]{6}$/; // a group's code (backend: predictions.py)
const FANTASY_OTHER = ["PLW", "SLM", "SLW"]; // the leagues whose fantasy game has its own address (backend: fantasy.LEAGUES)
const PLAIN = ["shop", "bracket", "news", "following"]; // pages on top of a tab that need nothing but their name
const HOME = { tab: "home", league: null, past: null, view: "table", cups: { mode: "cups", tid: null, cat: null, view: null }, overlay: null };

function khuUrl(u) {
  if (typeof u !== "string" || u.length > 400) return null;
  try {
    const x = new URL(u);
    return (x.protocol === "https:" || x.protocol === "http:") && /^(www\.)?kenyahockeyunion\.org$/i.test(x.hostname) ? u : null;
  } catch (e) { return null; }
}
const OWN_GAME = /^game:[a-z0-9-]{12,195}$/; // backend: match_plan.own_page
const gamePage = (u) => (OWN_GAME.test(u || "") ? u : khuUrl(u));
const clean = (s, n) => (typeof s === "string" ? s.replace(/[\u0000-\u001f<>]/g, "").slice(0, n) : "");

function parseOverlay(q) {
  if (!q) return null;
  let p;
  try { p = new URLSearchParams(q); } catch (e) { return null; }
  const o = p.get("o");
  if (PLAIN.includes(o)) return { type: o };
  if (o === "ground") return { type: "ground", token: /^[A-Za-z0-9_-]{16,64}$/.test(p.get("k") || "") ? p.get("k") : "" };
  if (Object.keys(PLAY_VIEWS).includes(o)) {
    const code = (p.get("g") || "").toUpperCase(), v = p.get("v"), views = PLAY_VIEWS[o];
    const league = o === "fantasy" && FANTASY_OTHER.includes((p.get("l") || "").toUpperCase()) ? { league: p.get("l").toUpperCase() } : {};
    return { type: o, view: views.includes(v) ? v : views[0], ...league, ...(CODE_RE.test(code) ? { code } : {}), ...(/^[0-9a-f]{32}$/.test(p.get("me") || "") ? { me: p.get("me") } : {}) };
  }
  if (o === "whatif") return KEY_RE.test(p.get("l") || "") ? { type: "whatif", league: p.get("l") } : null;
  if (o === "search") return { type: "search", q: clean(p.get("q"), 60) };
  if (o === "player") { const id = p.get("id"); return id && ID_RE.test(id) ? { type: "player", id } : null; }
  if (o === "match") { const u = gamePage(p.get("u")); return u ? { type: "match", url: u } : null; }
  if (o === "vs") {
    const a = clean(p.get("a"), 80).trim(), b = clean(p.get("b"), 80).trim();
    const l = p.get("l") && SHORT_RE.test(p.get("l")) ? p.get("l") : "";
    return a.length >= 2 && b.length >= 2 ? { type: "versus", a, b, league: l } : null;
  }
  if (o === "review") {
    const l = p.get("l"), s = p.get("s") || "";
    return l && SHORT_RE.test(l) && (!s || /^\d{4}$/.test(s)) ? { type: "review", club: clean(p.get("n"), 80).trim(), league: l, season: s } : null;
  }
  if (o === "poster") {
    const l = p.get("l") || "", w = p.get("w");
    return ["results", "fixtures"].includes(w) && (!l || SHORT_RE.test(l)) ? { type: "poster", what: w, league: l } : null;
  }
  if (o === "eleven" && p.get("k")) return ELEVENS.includes(p.get("k")) ? { type: "eleven", side: p.get("k") } : null;
  if (o === "team" || o === "eleven") {
    const u = p.get("u") ? khuUrl(p.get("u")) : "";
    const name = clean(p.get("n"), 80), league = p.get("l") && LEAGUE_RE.test(p.get("l")) ? p.get("l") : "";
    if (u === null || (!u && !name)) return null;
    return { type: o, url: u, name, league };
  }
  return null;
}

export function parseHash(hash) {
  const raw = String(hash || "");
  const qi = raw.indexOf("?");
  const path = qi >= 0 ? raw.slice(0, qi) : raw;
  const overlay = parseOverlay(qi >= 0 ? raw.slice(qi + 1) : "");
  const parts = /^#\//.test(path) ? path.slice(2).split("/") : [];
  const tab = TAB_IDS.includes(parts[0]) ? parts[0] : "home";
  const out = { ...HOME, cups: { ...HOME.cups }, tab, overlay };
  if (tab === "table" && parts[1]) {
    if (SEASON_RE.test(parts[1])) out.past = { season: parts[1], short: parts[2] && SHORT_RE.test(parts[2]) ? parts[2] : "" };
    else if (KEY_RE.test(parts[1])) out.league = parts[1];
    const view = parts[out.past ? 3 : 2];
    if (TABLE_VIEWS.includes(view)) out.view = view;
  }
  if (tab === "tournaments") {
    if (parts[1] === "past") out.cups.mode = "seasons";
    else if (parts[1] === "kenya") {
      out.cups.mode = "kenya";
      if (KENYA_TEAMS.includes(parts[2])) {
        out.cups.cat = parts[2];
        if (KENYA_VIEWS.includes(parts[3])) out.cups.view = parts[3];
        else if (parts[3] && EVENT_RE.test(parts[3])) {
          out.cups.tid = parts[3];
          if (GAME_RE.test(parts[4] || "")) out.cups.game = parts[4];
        }
      } else if (KENYA_PAGES.includes(parts[2])) {
        out.cups.view = parts[2];
        if (parts[2] === "umpires" && GAME_RE.test(parts[3] || "")) out.cups.tid = parts[3];
        if (parts[2] === "clubs" && KENYA_TEAMS.includes(parts[3])) out.cups.cat = parts[3].split("-")[0];
      }
    }
    else if (parts[1] === "t" && parts[2] && TID_RE.test(parts[2])) {
      out.cups.tid = parts[2];
      if (parts[3] && CAT_RE.test(parts[3])) out.cups.cat = parts[3];
      if (parts[4] && VIEWS.includes(parts[4])) out.cups.view = parts[4];
    }
  }
  return out;
}

export function buildHash(place) {
  const p = place || HOME;
  let path = "";
  if (TAB_IDS.includes(p.tab) && p.tab !== "home") {
    path = `#/${p.tab}`;
    const view = p.tab === "table" && TABLE_VIEWS.includes(p.view) ? `/${p.view}` : "";
    if (p.tab === "table" && p.past && SEASON_RE.test(p.past.season)) {
      path += `/${p.past.season}${SHORT_RE.test(p.past.short || "") ? `/${p.past.short}${view}` : ""}`;
    } else if (p.tab === "table" && p.league && KEY_RE.test(p.league)) path += `/${p.league}${view}`;
    if (p.tab === "tournaments" && p.cups) {
      const c = p.cups;
      if (c.mode === "seasons") path += "/past";
      else if (c.mode === "kenya") {
        const game = GAME_RE.test(c.game || "") ? `/${c.game}` : "";
        const page = c.tid && EVENT_RE.test(c.tid) ? c.tid + game : KENYA_VIEWS.includes(c.view) ? c.view : "";
        const team = KENYA_TEAMS.includes(c.cat);
        if (KENYA_PAGES.includes(c.view)) {
          const part = c.view === "umpires" ? GAME_RE.test(c.tid || "") && c.tid : team && c.cat.split("-")[0];
          path += `/kenya/${c.view}${part ? `/${part}` : ""}`;
        } else path += `/kenya${team ? `/${c.cat}${page && `/${page}`}` : ""}`;
      }
      else if (c.tid && TID_RE.test(c.tid)) {
        path += `/t/${c.tid}`;
        const cat = c.cat && CAT_RE.test(c.cat) ? c.cat : null;
        const view = VIEWS.includes(c.view) ? c.view : null;
        if (cat || view) path += `/${cat || "all"}${view ? `/${view}` : ""}`;
      }
    }
  }
  const o = p.overlay;
  let q = null;
  if (o && (PLAIN.includes(o.type) || o.type === "ground")) q = new URLSearchParams({ o: o.type }); // never the key
  else if (o && PLAY_VIEWS[o.type]) q = new URLSearchParams({ o: o.type, ...(o.type === "fantasy" && FANTASY_OTHER.includes(o.league) ? { l: o.league } : {}), ...(CODE_RE.test(o.code || "") ? { g: o.code } : PLAY_VIEWS[o.type].indexOf(o.view) > 0 ? { v: o.view } : {}) });
  else if (o && o.type === "whatif" && KEY_RE.test(o.league || "")) q = new URLSearchParams({ o: "whatif", l: o.league });
  else if (o && o.type === "search") q = new URLSearchParams({ o: "search", ...(clean(o.q, 60) ? { q: clean(o.q, 60) } : {}) });
  else if (o && o.type === "player" && ID_RE.test(String(o.id || ""))) q = new URLSearchParams({ o: "player", id: String(o.id) });
  else if (o && o.type === "match" && gamePage(o.url)) q = new URLSearchParams({ o: "match", u: o.url });
  else if (o && o.type === "versus" && clean(o.a, 80).trim().length >= 2 && clean(o.b, 80).trim().length >= 2) {
    q = new URLSearchParams({ o: "vs", a: clean(o.a, 80), b: clean(o.b, 80) });
    if (o.league && SHORT_RE.test(o.league)) q.set("l", o.league);
  }
  else if (o && o.type === "review" && SHORT_RE.test(o.league || "")) {
    q = new URLSearchParams({ o: "review", l: o.league });
    if (o.club) q.set("n", clean(o.club, 80));
    if (/^\d{4}$/.test(o.season || "")) q.set("s", o.season);
  }
  else if (o && o.type === "poster" && ["results", "fixtures"].includes(o.what)) {
    q = new URLSearchParams({ o: "poster", w: o.what });
    if (SHORT_RE.test(o.league || "")) q.set("l", o.league);
  }
  else if (o && o.type === "eleven" && ELEVENS.includes(o.side)) q = new URLSearchParams({ o: "eleven", k: o.side });
  else if (o && ["team", "eleven"].includes(o.type) && (khuUrl(o.url) || (!o.url && o.name))) {
    q = new URLSearchParams({ o: o.type });
    if (o.url) q.set("u", o.url);
    if (o.name) q.set("n", clean(o.name, 80));
    if (o.league && LEAGUE_RE.test(o.league)) q.set("l", o.league);
  }
  if (q) return `${path || "#/"}?${q.toString()}`;
  return path;
}

export function readInitial(win = typeof window !== "undefined" ? window : null) {
  try { return parseHash(win && win.location ? win.location.hash : ""); } catch (e) { return parseHash(""); }
}

// Does going from one address to the next open a new screen the phone's Back button should close?
// Opening a team, match, player, shop, bracket, the news, the search or head-to-head does, and so do opening a past season,
// going deeper into Kenya's pages
// and leaving Home for another tab (so Back from any tab returns Home, like a native app). Moving between
// the other tabs, or changing a league, the past season's year or a Cups view, just updates the address.
const wide = (c) => c.mode === "kenya" && KENYA_PAGES.includes(c.view);
/** 0 one of Kenya's teams, 1 its ranking, the umpires or the clubs, 2 a tournament or one umpire, 3 a game. */
const depth = (c) => (c.mode !== "kenya" ? 0 : c.game ? 3 : c.tid ? 2 : c.view === "ranking" || wide(c) ? 1 : 0);

function opensScreen(from, to) {
  if (to.overlay?.type === "search" && from.overlay?.type === "search") return false; // the same search, a few letters on
  if (to.overlay?.type === "ground" && from.overlay?.type === "ground") return false; // the address with the key goes, also out of the history
  if (PLAY_VIEWS[to.overlay?.type] && from.overlay?.type === to.overlay.type && !(to.overlay.code && !from.overlay.code)) return false; // so does a player's number
  if (to.overlay?.type === "whatif" && from.overlay?.type === "whatif") return false; // another league, as on the Table tab
  if (to.overlay && JSON.stringify(to.overlay) !== JSON.stringify(from.overlay)) return true;
  if (to.past && !from.past && !to.overlay && !from.overlay) return true;
  if (!to.overlay && (depth(to.cups) > depth(from.cups) || (wide(to.cups) && !wide(from.cups)))) return true;
  return from.tab === "home" && !from.overlay && to.tab !== "home" && !to.overlay;
}

/**
 * Update the address bar without reloading. A new screen gets its own history entry, so the
 * phone's Back button closes it instead of leaving the app; closing that screen in the app steps
 * back over the same entry, so Back never reopens what was just closed. Anything else replaces.
 */
export function writeHash(place, win = typeof window !== "undefined" ? window : null) {
  try {
    if (!win || !win.history || !win.location) return;
    const next = buildHash(place);
    const cur = win.location.hash || "";
    if (cur === next) return;
    const st = win.history.state;
    const url = win.location.pathname + win.location.search + next;
    if (st && typeof st.khuFrom === "string" && st.khuFrom === next && typeof win.history.back === "function") {
      win.history.back();
      return;
    }
    if (typeof win.history.pushState === "function" && opensScreen(parseHash(cur), parseHash(next))) {
      win.history.pushState({ khuFrom: cur }, "", url);
    } else {
      win.history.replaceState(st, "", url);
    }
  } catch (e) { /* never let this break the app */ }
}
