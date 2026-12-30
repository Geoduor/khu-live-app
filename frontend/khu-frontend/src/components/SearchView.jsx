import { useEffect, useMemo, useRef, useState } from "react";
import { getSearchIndex, peekSearchIndex } from "../api";
import { useSeasons } from "../hooks/useSeasons";
import { TEAMS as NATIONAL } from "../utils/kenya";
import { search } from "../utils/search";
import Flag from "./Flag";
import { SearchIcon } from "./HeaderIcons";
import { PlayerAvatar } from "./PlayerProfile";
import TeamLogo from "./TeamLogo";

const FIRST = 5; // rows of a group before "Show all"
const RECENT_KEY = "khu_searched"; // what was opened from here last, on this phone only
const RECENT_MAX = 6;
const TITLES = { clubs: "Clubs", nations: "National teams", players: "Players", leagues: "Leagues", cups: "Tournaments", seasons: "Past seasons", pages: "In the app" };

// Screens people look for by name, with the words they may type for them.
const PAGES = [
  ["fixtures", "Fixtures", "fixtures coming games matches schedule"],
  ["results", "Results", "results scores full time"],
  ["stats", "Top scorers and stats", "top scorers stats goals cards clean sheets"],
  ["review", "Season in numbers", "season in numbers review year wrapped statistics share pictures"],
  ["fantasy", "Fantasy hockey", "fantasy hockey fpl fantasy league team budget captain points friends group game fun"],
  ["predict", "Score predictions", "predict predictions guess the scores points friends group table game"],
  ["whatif", "What if? The table with your results", "what if table calculator predictor results left to play promotion relegation"],
  ["eleven", "Pick your eleven", "pick your eleven team line-up lineup formation starting"],
  ["moves", "Transfers", "transfers moves new players"],
  ["champions", "League champions", "champions winners titles history"],
  ["umpires", "Kenyan umpires abroad", "umpires referees officials judges fih kabaso mulwa majimbo barasa"],
  ["africa", "Kenyan clubs in Africa", "africa cup for club champions medals continental lakers blazers telkom"],
  ["news", "News and magazine from KHU", "news magazine hockey jamii khu"],
  ["following", "Following and alerts", "following alerts notifications favourites"],
  ["bracket", "National League play-offs", "national league play offs playoffs bracket"],
  ["shop", "Shop", "shop sticks gear jersey"],
].map(([id, title, words]) => ({ kind: "page", id, title, say: [title, words] }));

const recents = () => { try { const v = JSON.parse(localStorage.getItem(RECENT_KEY)); return Array.isArray(v) ? v.filter((x) => x && x.kind && x.title) : []; } catch { return []; } };
const keep = (list) => { try { localStorage.setItem(RECENT_KEY, JSON.stringify(list)); } catch { /* storage blocked */ } };
const idOf = (x) => `${x.kind}|${x.id || x.title}|${x.league || ""}`;

/** Everything there is to find, grouped as shown. */
function lists(index, leagues, seasons, shop) {
  const league = Object.fromEntries(leagues.map((l) => [l.short, l.name]));
  return {
    clubs: (index?.clubs || []).map((c) => ({
      kind: "club", id: c.url, title: c.name, league: c.league, logo: c.logo, say: [c.name, ...(c.was || [])],
      sub: c.until ? `Last season on record: ${c.until}` : `${league[c.league] || c.league}${c.was ? `, once ${c.was.join(", ")}` : ""}`,
    })),
    nations: NATIONAL.map(([id, title, words]) => ({ kind: "nation", id, title, say: [title, words], sub: "Games, squads and records" })),
    players: (index?.players || []).map(([id, name, club, season, photo]) => ({ kind: "player", id, title: name, photo: Boolean(photo), say: name, sub: `${club}${season && season !== index.players[0][3] ? `, ${season}` : ""}` })),
    leagues: leagues.map((l) => ({ kind: "league", id: l.key, title: l.name, say: [l.name, l.short], sub: "Table, stats and transfers" })),
    cups: (index?.cups || []).map((t) => ({ kind: "cup", id: t.id, title: t.name, say: `${t.name} ${t.date.slice(0, 4)}`, sub: t.date.slice(0, 4) })),
    seasons: (seasons || []).map((s) => ({ kind: "season", id: s.label, title: s.title, say: s.title, sub: s.note || "Tables, champions and results" })),
    pages: PAGES.filter((p) => shop || p.id !== "shop"),
  };
}

function Row({ x, onOpen }) {
  return (
    <li>
      <button type="button" className="st-row" onClick={() => onOpen(x)}>
        {x.kind === "club" && <TeamLogo src={x.logo} name={x.title} className="st-logo" />}
        {x.kind === "nation" && <Flag name="Kenya" />}
        {x.kind === "player" && <PlayerAvatar id={x.id} name={x.title} hasPhoto={x.photo} size={28} />}
        <span className="st-who"><b>{x.title}</b>{x.sub && <small>{x.sub}</small>}</span>
      </button>
    </li>
  );
}

function Group({ title, items, onOpen, action }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  return (
    <section className="mr-lg st-card" aria-label={title}>
      <div className="mr-lgh st-head"><b>{title}</b>{action}</div>
      <ul className="st-list">{(all ? items : items.slice(0, FIRST)).map((x) => <Row key={idOf(x)} x={x} onOpen={onOpen} />)}</ul>
      {items.length > FIRST && !all && <button type="button" className="st-all" onClick={() => setAll(true)}>Show all {items.length}</button>}
    </section>
  );
}

/** Find a club, player, league, tournament, season or screen. text: what was typed, kept so that Back brings it back. */
export default function SearchView({ text = "", onText, leagues, shop, onOpen, onBack }) {
  const { seasons } = useSeasons();
  const [typed, setTyped] = useState(text);
  const [index, setIndex] = useState(() => peekSearchIndex());
  const [failed, setFailed] = useState(false);
  const [recent, setRecent] = useState(recents);
  const field = useRef(null);
  useEffect(() => {
    let alive = true;
    getSearchIndex().then((d) => alive && setIndex(d)).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, []);
  // The address follows a moment later, not with every letter.
  useEffect(() => {
    if (typed === text) return undefined;
    const t = setTimeout(() => onText(typed), 300);
    return () => clearTimeout(t);
  }, [typed, text, onText]);

  const groups = useMemo(() => lists(index, leagues, seasons, shop), [index, leagues, seasons, shop]);
  const found = useMemo(() => search(groups, typed), [groups, typed]);
  const count = found ? Object.values(found).reduce((n, x) => n + x.length, 0) : 0;
  const open = (x) => {
    const { say, ...shown } = x;
    keep([shown, ...recents().filter((r) => idOf(r) !== idOf(x))].slice(0, RECENT_MAX));
    onOpen(x, typed);
  };
  const clear = () => { setTyped(""); field.current?.focus(); };

  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <h1 className="sr-only">Search</h1>
      <form role="search" className="find" onSubmit={(e) => { e.preventDefault(); field.current?.blur(); }}>
        <SearchIcon />
        <input ref={field} type="text" inputMode="search" enterKeyHint="search" autoComplete="off" autoCorrect="off" spellCheck="false" maxLength={60}
          aria-label="Search clubs, players, leagues and seasons" placeholder="Club, player, league or year"
          autoFocus={!text} value={typed} onChange={(e) => setTyped(e.target.value)} />
        {typed && <button type="button" className="find-x" onClick={clear} aria-label="Clear">×</button>}
      </form>
      <p className="sr-only" role="status">{found ? `${count} found` : ""}</p>

      {found && Object.entries(found).map(([k, items]) => <Group key={`${k}|${typed}`} title={TITLES[k]} items={items} onOpen={open} />)}
      {found && !count && <p className="find-none">Nothing found for “{typed.trim()}”. Try another spelling, or only the first letters.</p>}
      {!index && failed && <p className="find-none">The list of clubs and players could not be loaded. Check your internet connection and open the search again.</p>}
      {!found && recent.length > 0 && (
        <Group title="Opened before" items={recent} onOpen={open}
          action={<button type="button" className="find-clear" onClick={() => { keep([]); setRecent([]); }}>Clear</button>} />
      )}
      {!found && !recent.length && <p className="find-none">Type the first letters of a club, a player or a league. A year, like 2018, opens that season.</p>}
    </div>
  );
}
