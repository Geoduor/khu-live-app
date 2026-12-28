import { useEffect, useState } from "react";
import { getKenya, getKenyaTeam, peekKenya, peekKenyaTeam } from "../api";
import { dayText, todayKey, weekdayRange } from "../utils/days";
import { KENYA, liveScore, whenIs } from "../utils/kenya";
import { ordinal } from "../utils/ordinal";
import ErrorState from "./ErrorState";
import FanVote from "./FanVote";
import Flag from "./Flag";
import { PinIcon, TrophyIcon } from "./Icons";
import LoadingState from "./LoadingState";
import { AlertButton, GroundLink } from "./MatchActions";

const SIDES = [["men", "Men"], ["women", "Women"]];
const AGES = [["", "Senior"], ["-u21", "Under 21"], ["-u18", "Under 18"]];
const FIRST = 6; // rows of a list before "Show all"

const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
const wdl = (r) => `${r.won} won, ${r.drawn} drawn, ${r.lost} lost`;
const andList = (list) => (list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}` : String(list[0]));
const played = (g) => g.for != null;
const dates = (e) => weekdayRange({ start_date: e.start, end_date: e.end });
/** "Champions, 4 teams", "8th of 12 teams", or "" for test matches and while a tournament is on. */
const finished = (e) => (e.pos ? `${e.pos === 1 ? "Champions," : `${ordinal(e.pos)} of`} ${e.of} teams` : "");

/** Kenya and the other team, with the score while the game is on, or its time and day. */
function NextGame({ g }) {
  const side = (name) => <span className="ke-side"><Flag name={name} size="lg" /><b>{name}</b></span>;
  return (
    <div className="ke-board">
      {side(g.away ? g.opp : KENYA)}
      <span className="ke-mid"><b>{g.live ? liveScore(g) : g.time || "v"}</b><small>{g.live ? g.live.status : dayText(g.date, { weekday: "short", day: "numeric", month: "short" })}</small></span>
      {side(g.away ? KENYA : g.opp)}
    </div>
  );
}

function ShowAll({ all, count, onAll }) {
  return !all && count > FIRST ? <button type="button" className="st-all" onClick={onAll}>Show all {count}</button> : null;
}

/** A list on a card. rows: [{key, icon, title, sub, value, note, onOpen}]; onOpen makes the row a button. */
function Card({ title, rows }) {
  const [all, setAll] = useState(false);
  if (!rows.length) return null;
  return (
    <section className="mr-lg st-card" aria-label={title}>
      <div className="mr-lgh st-head"><b>{title}</b></div>
      <ul className="st-list">
        {(all ? rows : rows.slice(0, FIRST)).map((r) => {
          const inner = <>{r.icon}<span className="st-who"><b>{r.title}</b>{r.sub && <small>{r.sub}</small>}</span><span className="st-value"><b>{r.value}</b>{r.note && <small>{r.note}</small>}</span></>;
          return <li key={r.key}>{r.onOpen ? <button type="button" className="st-row" onClick={r.onOpen}>{inner}</button> : <div className="st-row">{inner}</div>}</li>;
        })}
      </ul>
      <ShowAll all={all} count={rows.length} onAll={() => setAll(true)} />
    </section>
  );
}

/** What comes next, or how the last tournament ended when nothing is planned. */
function Top({ data, last, onOpenTournament, onEvent }) {
  const n = data.next, g = n?.game;
  return (
    <>
      <header className="tn-hero ke-hero">
        <h2 className="tn-name ke-name"><Flag name={KENYA} />{data.name}</h2>
        {n ? (
          <>
            <div className={`tn-status tn-status-${g?.live ? "ongoing" : "upcoming"}`}>{g?.live && <i className="tn-dot" aria-hidden="true" />}{whenIs(n)}</div>
            {g && <NextGame g={g} />}
            <div className="ke-event">{n.name}{g?.stage ? `, ${g.stage}` : ""}</div>
            <div className="tn-when">{dates(n)}</div>
            <div className="tn-where"><PinIcon size={14} /><span>{g?.venue || n.venue}</span></div>
            {!g && <p className="ke-wait">{n.out ? "Kenya have no more games to come here." : "The fixtures are not out yet. They show here by themselves as soon as they are."}</p>}
          </>
        ) : last && (
          <button type="button" className="ke-last" onClick={() => onEvent(last.id)}>
            <small>Last tournament</small><b>{last.name}</b><span>{finished(last) || wdl(last)}</span>
          </button>
        )}
      </header>
      <div className="ma ke-ma">
        <AlertButton kind="nations" id={KENYA} info={KENYA} />
        {n?.tid && <button type="button" onClick={() => onOpenTournament(n.tid, data.team.split("-")[0])}><TrophyIcon size={20} />Tournament</button>}
        <GroundLink ground={n?.ground} />
      </div>
      {g?.votes && <div className="ke-vote"><FanVote votes={g.votes} home={g.away ? g.opp : KENYA} away={g.away ? KENYA : g.opp} /></div>}
    </>
  );
}

function Opponents({ kind }) {
  const [all, setAll] = useState(false);
  const rows = kind.opponents;
  return (
    <section className="mr-lg st-card ke-against" aria-label="Against other countries">
      <div className="mr-lgh st-head"><b>Against other countries</b></div>
      <table className="cx-table">
        <thead><tr><th className="cx-tl">Country</th><th><abbr title="Played">P</abbr></th><th><abbr title="Won">W</abbr></th><th><abbr title="Drawn">D</abbr></th><th><abbr title="Lost">L</abbr></th><th>Goals</th></tr></thead>
        <tbody>
          {(all ? rows : rows.slice(0, FIRST)).map((r) => (
            <tr key={r.opp}>
              <td className="cx-tl"><span className="cx-tcell"><Flag name={r.opp} size="sm" /><span className="cx-tn">{r.opp}</span></span></td>
              <td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td><td className="ke-goals">{r.for}–{r.against}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <ShowAll all={all} count={rows.length} onAll={() => setAll(true)} />
      <p className="ke-note">{plural(kind.record.played, kind.five ? "Hockey5s game" : "game")} on record since {kind.since}: {wdl(kind.record)}. Walkovers are not counted.</p>
    </section>
  );
}

function GameRow({ g }) {
  const now = g.live, done = played(g), so = done && g.so;
  const [mine, theirs] = now ? [now.for, now.against] : [g.for, g.against];
  const lead = done ? Math.sign(mine - theirs || (so ? so[0] - so[1] : 0)) : 0;
  const line = (name, score, sign) => <div className={`mr-t${sign > 0 ? " w" : sign < 0 ? " l" : ""}`}><Flag name={name} size="sm" /><span className="mr-n">{name}</span>{score != null && <b className="mr-s">{score}</b>}</div>;
  const kenya = line(KENYA, mine, lead), other = line(g.opp, theirs, -lead);
  const kind = now ? "live" : done ? "ft" : "time";
  const note = g.forfeit ? "Walkover: this game was not played" : so ? `${lead > 0 ? KENYA : g.opp} won ${Math.max(...so)}–${Math.min(...so)} on a shoot-out` : g.aet ? "After extra time" : "";
  return (
    <div className={`mr-row mr-${kind}`}>
      <div className={`mr-st mr-st-${kind} ke-day`}>{now ? <><span className="mr-dot" aria-hidden="true" />LIVE</> : <>{dayText(g.date)}{!done && g.time && <small>{g.time}</small>}</>}</div>
      <div className="mr-teams">
        {g.away ? <>{other}{kenya}</> : <>{kenya}{other}</>}
        {note && <span className="tn-so">{note}</span>}
        <span className="tn-ground"><span className="tn-pool">{g.stage}</span></span>
      </div>
    </div>
  );
}

/** One tournament of one team: how it ended, every game, and the squad. */
function EventPage({ e, team, onBack, onOpenPlayer, onOpenTournament }) {
  const facts = [["Games", e.played], ["Won", e.won], ["Drawn", e.drawn], ["Lost", e.lost], ["Goals", `${e.for}–${e.against}`]];
  const status = finished(e) || (e.end >= todayKey() ? "On now" : "");
  return (
    <>
      <button className="back-btn" onClick={onBack}>← Back</button>
      <header className="tn-hero">
        {status && <div className={`tn-status tn-status-${e.pos ? "completed" : "ongoing"}`}>{status}</div>}
        <h2 className="tn-name">{e.name}</h2>
        <div className="tn-when">{team.name}{e.five ? ", Hockey5s" : ""}</div>
        <div className="tn-when">{dates(e)}</div>
        <div className="tn-where"><PinIcon size={14} /><span>{e.place}</span></div>
        {e.played > 0 && <dl className="tn-facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
      </header>
      {e.tid && <button type="button" className="ke-link" onClick={() => onOpenTournament(e.tid, team.team.split("-")[0])}>All teams and games of this tournament</button>}
      <h3 className="sec-title ke-h">Games</h3>
      <div className="mr-lg">{e.games.map((g, i) => <GameRow key={g.id || i} g={g} />)}</div>
      {e.squad?.length > 0 && (
        <>
          <h3 className="sec-title ke-h">Squad</h3>
          <section className="mr-lg st-card" aria-label="Squad">
            <ul className="st-list">
              {e.squad.map((p) => {
                const about = [p.captain && "captain", p.gk && "goalkeeper", plural(p.games, "game"), p.caps && plural(p.caps, "cap")].filter(Boolean).join(", ");
                const inner = (
                  <>
                    <span className="st-rank">{p.no || ""}</span>
                    <span className="st-who"><b>{p.name}</b><small>{about[0].toUpperCase() + about.slice(1)}</small></span>
                    <span className="st-value">{p.goals > 0 && <><b>{p.goals}</b><small>{p.goals === 1 ? "goal" : "goals"}</small></>}</span>
                  </>
                );
                return <li key={`${p.no}|${p.name}`}>{p.player ? <button type="button" className="st-row" onClick={() => onOpenPlayer(p.player)}>{inner}</button> : <div className="st-row">{inner}</div>}</li>;
              })}
            </ul>
            {(e.coach || e.squad.some((p) => p.caps)) && (
              <p className="ke-note">{e.coach && `Head coach: ${e.coach}. `}{e.squad.some((p) => p.caps) && "Caps are all senior eleven-a-side games so far, as FIH counts them."}</p>
            )}
          </section>
        </>
      )}
    </>
  );
}

/**
 * Kenya's national teams: a part of the Cups tab. place: {cat: team, tid: one of its tournaments}, kept in the address;
 * without a team it opens on the one that plays next. From FIH's records and the app's own tournaments (backend: kenya.py).
 */
export default function KenyaView({ place, onPlace, onOpenPlayer, onOpenTournament }) {
  const [front, setFront] = useState(() => peekKenya());
  const team = place.cat || (front && (front.next?.team || "men"));
  const [data, setData] = useState(() => (team ? peekKenyaTeam(team) : null));
  const [failed, setFailed] = useState(false);
  const [five, setFive] = useState(false);
  const shown = data?.team === team ? data : null;
  const live = Boolean(shown?.next?.game?.live);

  useEffect(() => {
    if (place.cat) return undefined;
    let alive = true;
    getKenya().then((d) => alive && setFront(d)).catch(() => alive && setFront((f) => f || {}));
    return () => { alive = false; };
  }, [place.cat]);

  // New scores come in by themselves, as on the tournament's page.
  useEffect(() => {
    if (!team) return undefined;
    let alive = true;
    setFailed(false);
    setData((d) => (d?.team === team ? d : peekKenyaTeam(team)));
    const load = () => getKenyaTeam(team).then((d) => alive && setData(d)).catch(() => alive && setFailed(true));
    load();
    const iv = setInterval(() => { if (document.visibilityState === "visible") load(); }, live ? 20000 : 120000);
    return () => { alive = false; clearInterval(iv); };
  }, [team, live]);

  const go = (next) => { onPlace({ cat: team, tid: null, ...next }); window.scrollTo(0, 0); };
  const event = place.tid && shown?.events.find((e) => String(e.id) === String(place.tid) && e.games.length);
  if (event) {
    return <div className="section"><EventPage e={event} team={shown} onBack={() => go({})} onOpenPlayer={onOpenPlayer} onOpenTournament={onOpenTournament} /></div>;
  }

  const side = team?.split("-")[0], age = (team || "").slice((side || "").length);
  const past = shown?.events.filter((e) => e.games.some(played)) || [];
  const kinds = shown?.kinds || [], kind = kinds.find((k) => k.five === five) || kinds[0];
  return (
    <div className="section">
      <div className="tv-seg ke-sides" role="group" aria-label="Men or women">
        {SIDES.map(([k, label]) => <button key={k} type="button" className={side === k ? "on" : ""} aria-pressed={side === k} onClick={() => go({ cat: k + age })}>{label}</button>)}
      </div>
      <div className="st-kinds ke-kinds" role="group" aria-label="Age group">
        {AGES.map(([k, label]) => <button key={k} type="button" className={team && age === k ? "on" : ""} aria-pressed={age === k} onClick={() => go({ cat: (side || "men") + k })}>{label}</button>)}
      </div>

      {!shown ? (failed
        ? <ErrorState title="Could not load Kenya's teams" message="Check your internet connection and try again." />
        : <LoadingState message="Loading Kenya's teams..." />
      ) : (
        <>
          <Top data={shown} last={past[0]} onOpenTournament={onOpenTournament} onEvent={(id) => go({ tid: String(id) })} />
          <Card key={`${team}|t`} title="Tournaments" rows={past.map((e) => ({
            key: e.id, title: e.name, sub: `${e.place}${e.five && !/5s/.test(e.name) ? ", Hockey5s" : ""}`,
            value: e.pos ? ordinal(e.pos) : "", note: e.pos ? `of ${e.of}` : "", onOpen: () => go({ tid: String(e.id) }),
          }))} />
          <Card key={`${team}|f`} title="Best finishes" rows={shown.finishes.map((f) => ({ key: f.name, title: f.name, sub: andList(f.years), value: ordinal(f.best) }))} />
          {kinds.length > 1 && (
            <div className="st-kinds ke-kinds" role="group" aria-label="Kind of hockey">
              {kinds.map((k) => <button key={String(k.five)} type="button" className={kind === k ? "on" : ""} aria-pressed={kind === k} onClick={() => setFive(k.five)}>{k.five ? "Hockey5s" : "Eleven-a-side"}</button>)}
            </div>
          )}
          {kind && (
            <>
              <Card key={`${team}|s|${kind.five}`} title="Top scorers since 2013" rows={kind.scorers.map((r) => ({
                key: r.name, icon: <span className="st-rank">{kind.scorers.findIndex((x) => x.goals === r.goals) + 1}</span>, title: r.name, sub: plural(r.games, "game"),
                value: r.goals, onOpen: r.player ? () => onOpenPlayer(r.player) : undefined,
              }))} />
              <Opponents key={`${team}|o|${kind.five}`} kind={kind} />
            </>
          )}
          <p className="tn-key ke-source">
            Games, squads and places come from <a href="https://tms.fih.ch" target="_blank" rel="noopener noreferrer">FIH, the world hockey federation</a>. It has the Olympic Games and World
            Cups since 1956 and African tournaments since 2013. Finishes from before that are from the African Hockey Federation and Wikipedia.
          </p>
        </>
      )}
    </div>
  );
}
