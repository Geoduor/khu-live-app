import { useEffect, useState } from "react";
import { getStats, peekStats } from "../api";
import { shortDate } from "../utils/khuDate";
import { wdl } from "../utils/record";
import { renderScorersCard, shareCanvas, slug, shareText } from "../utils/shareCard";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LoadingState from "./LoadingState";
import ReviewLink from "./ReviewLink";
import ShareButton from "./ShareButton";
import { FULL_SINCE } from "./TeamHistory";
import TeamLogo from "./TeamLogo";

const FIRST = 5; // rows of a list before "Show all"
const COLOURS = ["green", "yellow", "red"];
const games = (n) => `${n} ${n === 1 ? "game" : "games"}`;

/** One line of a list, a button when it opens something. */
function Row({ rank, logo, name, sub, value, note, onOpen }) {
  const inner = (
    <>
      {rank && <span className="st-rank">{rank}</span>}
      {logo !== undefined && <TeamLogo src={logo} name={sub || name} className="st-logo" />}
      <span className="st-who"><b>{name}</b>{sub && <small>{sub}</small>}</span>
      {value != null && <span className="st-value"><b>{value}</b>{note && <small>{note}</small>}</span>}
    </>
  );
  return <li>{onOpen ? <button type="button" className="st-row" onClick={onOpen}>{inner}</button> : <div className="st-row">{inner}</div>}</li>;
}

/** The first rows of a list, and the others behind "Show all". Rows with one `value` share a place. */
function Rows({ rows }) {
  const [all, setAll] = useState(false);
  const placed = rows.map((r) => rows.findIndex((x) => x.value === r.value) + 1);
  return (
    <>
      <ol className="st-list">{(all ? rows : rows.slice(0, FIRST)).map((r, i) => <Row key={r.key} rank={r.ranked && placed[i]} {...r.show} />)}</ol>
      {rows.length > FIRST && !all && <button type="button" className="st-all" onClick={() => setAll(true)}>Show all {rows.length}</button>}
    </>
  );
}

/** A titled list. list: which one, where the card can show several. */
function Card({ title, rows, list = "", children, action, empty }) {
  return (
    <section className="mr-lg st-card" aria-label={title}>
      <div className="mr-lgh st-head"><b>{title}</b>{rows.length > 0 && action}</div>
      {children}
      {rows.length ? <Rows key={list} rows={rows} /> : <p className="st-empty">{empty}</p>}
    </section>
  );
}

/** How many cards of each colour, the way the match page draws them. */
function CardCount({ player }) {
  const held = COLOURS.filter((c) => player[`${c}_cards`]);
  return (
    <span className="st-cards">
      {held.map((c) => <span key={c}><i className={`md-cardmark md-cardmark-${c}`} aria-hidden="true" />{player[`${c}_cards`]}<span className="sr-only"> {c}</span></span>)}
    </span>
  );
}

// [name on the button, words under the value, words under the club]
const CLUBS = {
  attack: ["Goals for", (r) => `${(r.value / r.games).toFixed(1)} a game`],
  defence: ["Goals against", (r) => `${(r.value / r.games).toFixed(1)} a game`],
  clean_sheets: ["Clean sheets", (r) => `in ${games(r.games)}`],
  unbeaten: ["Unbeaten", (r, now) => (r.on && now ? "still going" : "in a row")],
  home: ["Home", () => "points", wdl],
  away: ["Away", () => "points", wdl],
};

function Clubs({ teams, now, leagueShort, onOpenTeam }) {
  const kinds = Object.keys(CLUBS).filter((k) => teams[k]?.length);
  const [wanted, setWanted] = useState("attack");
  const kind = kinds.includes(wanted) ? wanted : kinds[0];
  if (!kind) return null;
  const rows = teams[kind].map((r) => ({
    key: r.team, value: r.value, ranked: true,
    show: { logo: r.team_logo_url, name: r.team, sub: CLUBS[kind][2]?.(r) || "", value: r.value, note: CLUBS[kind][1](r, now), onOpen: () => onOpenTeam(r.team_url, r.team, leagueShort) },
  }));
  return (
    <Card title="Clubs" rows={rows} list={kind}>
      <div className="st-kinds">
        {kinds.map((k) => <button key={k} type="button" className={k === kind ? "on" : ""} aria-pressed={k === kind} onClick={() => setWanted(k)}>{CLUBS[k][0]}</button>)}
      </div>
    </Card>
  );
}

const gameRows = (list, onOpenMatch) => list.map((g) => {
  const lost = g.home_score - g.away_score; // the loser is written lighter
  return {
    key: `${g.date}|${g.home_team}|${g.away_team}`,
    show: {
      name: <><span className={lost < 0 ? "st-lost" : ""}>{g.home_team}</span> {g.home_score}–{g.away_score} <span className={lost > 0 ? "st-lost" : ""}>{g.away_team}</span></>,
      sub: shortDate(g.date), onOpen: g.match_url && onOpenMatch ? () => onOpenMatch(g.match_url) : undefined,
    },
  };
});

/** How much of the goals the scorers' list covers. */
function coverage({ named, games: g }, now) {
  if (named.goals >= g.goals) return "";
  return `KHU's match sheets name the scorers of ${named.goals} of the ${g.goals} goals${now ? " so far" : ""}, so a player may have more.`;
}

/**
 * Goals, cards, clubs and games of one league in one season ("" = this one). Goals and cards come from KHU's match
 * sheets (backend: match_sheets.py) and from what admins and agents enter; the rest is counted from the results.
 */
export default function StatsView({ season = "", leagueShort, leagueName, onOpenTeam, onOpenPlayer, onOpenMatch }) {
  const [data, setData] = useState(() => peekStats(leagueShort, season));
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    setData(peekStats(leagueShort, season));
    setFailed(false);
    getStats(leagueShort, season).then((d) => alive && setData(d)).catch((e) => alive && setFailed(e?.response?.status === 404 ? "none" : "net"));
    return () => { alive = false; };
  }, [leagueShort, season]);

  if (!data) {
    if (failed === "none") return <EmptyState title="No stats yet" message={`They appear with the first results of the ${leagueName}.`} />;
    return failed ? <ErrorState title="Could not load the stats" message="Check your internet connection and try again." compact /> : <LoadingState message="Loading stats..." />;
  }
  const { games: g, teams } = data;
  const now = !season;
  const title = `${leagueName}${season ? ` ${season}` : ""} top scorers`;
  const player = (p, show) => ({ key: `${p.player_name}|${p.team_name}`, show: { logo: p.team_logo_url, name: p.player_name, sub: p.team_name, onOpen: p.player_id ? () => onOpenPlayer(p.player_id) : undefined, ...show } });
  const note = coverage(data, now);
  return (
    <>
      {g.games > 0 && (
        <dl className="st-sums">
          {[["Games", g.games], ["Goals", g.goals], ["A game", (g.goals / g.games).toFixed(1)], ["Draws", g.draws]].map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
      )}
      {teams.complete && g.games >= 20 && (now || Number(season) >= FULL_SINCE) && <ReviewLink league={leagueShort} season={season}>{season || "This season"} in numbers</ReviewLink>}
      <Card title="Top scorers" empty={`KHU's match sheets name no scorers for this league${now ? " yet" : ""}.`}
        rows={data.scorers.map((p) => ({ ...player(p, { value: p.goals }), value: p.goals, ranked: true }))}
        action={(
          <ShareButton label="Share" onShare={async () => {
            const canvas = await renderScorersCard({ title, subtitle: now ? new Date().toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "Whole season", rows: data.scorers.slice(0, 20) }, "Goals named on KHU's match sheets");
            return shareCanvas(canvas, `${slug(title)}.png`, shareText(title));
          }} />
        )} />
      {data.scorers.length > 0 && note && <p className="sn-note st-note">{note}</p>}
      {data.cards.length > 0 && <Card title="Cards" rows={data.cards.map((p) => player(p, { value: <CardCount player={p} /> }))} />}
      <Clubs teams={teams} now={now} leagueShort={leagueShort} onOpenTeam={onOpenTeam} />
      {!teams.complete && teams.attack.length > 0 && <p className="sn-note st-note">Goals of the clubs are from the league table: we hold {games(g.games)} of this season.</p>}
      {g.biggest_wins.length > 0 && <Card title="Biggest wins" rows={gameRows(g.biggest_wins, onOpenMatch)} />}
      {g.most_goals.length > 0 && <Card title="Most goals in a game" rows={gameRows(g.most_goals, onOpenMatch)} />}
    </>
  );
}
