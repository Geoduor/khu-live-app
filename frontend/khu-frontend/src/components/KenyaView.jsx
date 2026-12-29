import { useEffect, useRef, useState } from "react";
import { getKenya, getKenyaTeam, peekKenya, peekKenyaTeam } from "../api";
import { dayText } from "../utils/days";
import { KENYA, liveScore, whenIs } from "../utils/kenya";
import { ordinal } from "../utils/ordinal";
import ErrorState from "./ErrorState";
import FanVote from "./FanVote";
import Flag from "./Flag";
import { PinIcon, TrophyIcon } from "./Icons";
import KenyaClubs from "./KenyaClubs";
import KenyaEvent from "./KenyaEvent";
import KenyaGame from "./KenyaGame";
import { Card, dates, finished, played, plural, useFirst } from "./KenyaParts";
import { wdl } from "../utils/record";
import KenyaRanking, { RankingCard } from "./KenyaRanking";
import KenyaRoad from "./KenyaRoad";
import KenyaUmpires from "./KenyaUmpires";
import { ElevenLink } from "./ReviewLink";
import LoadingState from "./LoadingState";
import { AlertButton, GroundLink } from "./MatchActions";

const SIDES = [["men", "Men"], ["women", "Women"]];
const MORE = [["umpires", "Kenyan umpires abroad", "Who they are, their games and their tournaments"], ["clubs", "Kenyan clubs in Africa", "Their medals at Africa's club cup since 1990"]];
const AGES = [["", "Senior"], ["-u21", "Under 21"], ["-u18", "Under 18"]];

const andList = (list) => (list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}` : String(list[0]));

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
        <AlertButton kind="nations" id={KENYA} info={KENYA} main={Boolean(n)} />
        {(n?.tid || n?.ground) && (
          <div className="ma-more">
            {n.tid && <button type="button" onClick={() => onOpenTournament(n.tid, data.team.split("-")[0])}><TrophyIcon size={20} />Tournament</button>}
            <GroundLink ground={n.ground} />
          </div>
        )}
      </div>
      {g?.votes && <div className="ke-vote"><FanVote votes={g.votes} home={g.away ? g.opp : KENYA} away={g.away ? KENYA : g.opp} /></div>}
    </>
  );
}

function Opponents({ kind }) {
  const [rows, more] = useFirst(kind.opponents);
  return (
    <section className="mr-lg st-card ke-against" aria-label="Against other countries">
      <div className="mr-lgh st-head"><b>Against other countries</b></div>
      <table className="cx-table">
        <thead><tr><th className="cx-tl">Country</th><th><abbr title="Played">P</abbr></th><th><abbr title="Won">W</abbr></th><th><abbr title="Drawn">D</abbr></th><th><abbr title="Lost">L</abbr></th><th>Goals</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.opp}>
              <td className="cx-tl"><span className="cx-tcell"><Flag name={r.opp} size="sm" /><span className="cx-tn">{r.opp}</span></span></td>
              <td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td><td className="ke-goals">{r.for}–{r.against}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {more}
      <p className="ke-note">{plural(kind.record.played, kind.five ? "Hockey5s game" : "game")} on record since {kind.since}: {wdl(kind.record)}. Walkovers are not counted.</p>
    </section>
  );
}

/** Every tournament, and the best finish at each of the big ones. */
function Tournaments({ data, past, onEvent }) {
  return (
    <>
      <Card title="Tournaments" rows={past.map((e) => ({
        key: e.id, title: e.name, sub: `${e.place}${e.five && !/5s/.test(e.name) ? ", Hockey5s" : ""}`,
        value: e.pos ? ordinal(e.pos) : "", note: e.pos ? `of ${e.of}` : "", onOpen: () => onEvent(e.id),
      }))} />
      <Card title="Best finishes" rows={data.finishes.map((f) => ({ key: f.name, title: f.name, sub: andList(f.years), value: ordinal(f.best) }))} />
    </>
  );
}

/** Scorers, caps, prizes, the biggest wins and defeats, and the record against every country. */
function Records({ data, onOpenPlayer, onEvent, onGame }) {
  const [five, setFive] = useState(false);
  const kinds = data.kinds, kind = kinds.find((k) => k.five === five) || kinds[0];
  const open = (r) => (r.player ? () => onOpenPlayer(r.player) : undefined);
  const { win, defeat, goals } = kind?.records || {};
  const game = (label, g) => g && { key: label, icon: <Flag name={g.opp} />, title: label, sub: `${g.opp}, ${g.event.name}`, value: `${g.for}–${g.against}`, onOpen: () => onGame(g) };
  const facts = [game("Biggest win", win), game("Biggest defeat", defeat),
    goals && { key: "goals", icon: <Flag name={KENYA} />, title: "Most goals at one tournament", sub: `${goals.name}, ${goals.event.name}`, value: goals.goals, onOpen: () => onEvent(goals.event.id) }].filter(Boolean);
  const rank = (rows, key, r) => <span className="st-rank">{rows.findIndex((x) => x[key] === r[key]) + 1}</span>;
  return (
    <>
      {kinds.length > 1 && (
        <div className="st-kinds ke-kinds ke-kinds-top" role="group" aria-label="Kind of hockey">
          {kinds.map((k) => <button key={String(k.five)} type="button" className={kind === k ? "on" : ""} aria-pressed={kind === k} onClick={() => setFive(k.five)}>{k.five ? "Hockey5s" : "Eleven-a-side"}</button>)}
        </div>
      )}
      {kind && (
        <>
          <Card key={`s|${kind.five}`} title="Top scorers since 2013" rows={kind.scorers.map((r) => ({
            key: r.name, icon: rank(kind.scorers, "goals", r), title: r.name, sub: plural(r.games, "game"), value: r.goals, onOpen: open(r),
          }))} />
          {!kind.five && data.caps?.length > 0 && <Card title="Most caps" rows={data.caps.map((r) => ({ key: r.name, icon: rank(data.caps, "caps", r), title: r.name, value: r.caps, onOpen: open(r) }))}
            note={<>Games for the senior eleven-a-side team, as FIH counts them. Its count has few players from before 2013.
              {data.legend && <> {data.legend.name} played {data.legend.games} games for Kenya from {data.legend.from} to {data.legend.to}: <a href={data.legend.source} target="_blank" rel="noopener noreferrer">his story at FIH</a>.</>}</>} />}
          <Card key={`r|${kind.five}`} title="Records" rows={facts} />
          <Opponents key={`o|${kind.five}`} kind={kind} />
        </>
      )}
      <Card title="Prizes won by Kenyans" rows={(data.prizes || []).map((p) => ({
        key: `${p.name}|${p.event.id}`, icon: <TrophyIcon size={20} className="sn-cup" />, title: p.name, sub: `${andList(p.what.map((w, i) => (i ? w.toLowerCase() : w)))}, ${p.event.name}`, onOpen: open(p) || (() => onEvent(p.event.id)),
      }))} />
    </>
  );
}

/**
 * Kenya in the Cups tab: the six national teams, the umpires abroad (view "umpires", tid: one of them) and the clubs at
 * Africa's club cup (view "clubs", cat: women or men). All of it is kept in the address.
 */
export default function KenyaView(props) {
  const { place, onPlace, onOpenTeam } = props;
  const from = useRef(null); // where a game was opened from, for its Back button
  const back = useRef(null); // the same for the umpires and the clubs
  const open = (next) => { onPlace({ cat: null, tid: null, view: null, ...next }); window.scrollTo(0, 0); };
  const home = () => { open(back.current || {}); back.current = null; };
  if (place.view === "umpires") {
    const list = () => open({ view: "umpires" });
    return <div className="section"><KenyaUmpires id={place.tid} onPerson={(id) => open({ view: "umpires", tid: id })} onBack={place.tid && !back.current?.game ? list : home} /></div>;
  }
  if (place.view === "clubs") {
    return <div className="section"><KenyaClubs side={place.cat || "women"} onSide={(cat) => onPlace({ cat, tid: null, view: "clubs" })} onBack={home} onOpenTeam={onOpenTeam} /></div>;
  }
  return <Teams {...props} from={from} onMore={(next, here) => { back.current = here; open(next); }} />;
}

/**
 * The national teams. place: {cat: team, tid: one of its tournaments, game: one of its games, view: a tab or "ranking"}; without a
 * team it opens on the one that plays next. From FIH's records and the app's own tournaments (backend: kenya.py).
 */
function Teams({ place, from, onPlace, onOpenPlayer, onOpenTournament, onMore }) {
  const [front, setFront] = useState(() => peekKenya());
  const team = place.cat || (front && (front.next?.team || "men"));
  const [data, setData] = useState(() => (team ? peekKenyaTeam(team) : null));
  const [failed, setFailed] = useState(false);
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

  const go = (next) => { onPlace({ cat: team, tid: null, view: null, ...next }); window.scrollTo(0, 0); };
  const openEvent = (id) => go({ tid: String(id) });
  /** g: a game with its event. One without a page at FIH opens the tournament. */
  const openGame = (g) => { from.current = place.view ? { view: place.view } : null; go({ tid: String(g.event.id), ...(g.fih ? { game: String(g.fih) } : {}) }); };
  if (place.tid && place.game) {
    return <div className="section"><KenyaGame key={place.game} number={place.game} onBack={() => { go(from.current || { tid: place.tid }); from.current = null; }} onOpenPlayer={onOpenPlayer}
      onOpenUmpire={(id) => onMore({ view: "umpires", tid: String(id) }, { cat: team, tid: place.tid, game: place.game })} /></div>;
  }
  const event = place.tid && shown?.events.find((e) => String(e.id) === String(place.tid) && e.games.length);
  if (event) {
    return <div className="section"><KenyaEvent e={event} team={shown} onBack={() => go({ view: "tournaments" })} onGame={(number) => { from.current = null; go({ tid: place.tid, game: String(number) }); }} onOpenPlayer={onOpenPlayer} onOpenTournament={onOpenTournament} /></div>;
  }
  if (place.view === "ranking" && shown?.ranking?.length) {
    return <div className="section"><KenyaRanking key={team} team={shown} onBack={() => go({})} onGame={openGame} /></div>;
  }

  const side = team?.split("-")[0], age = (team || "").slice((side || "").length);
  const past = shown?.events.filter((e) => e.games.some(played)) || [];
  const about = shown && (shown.ranking?.length > 0 || shown.road?.steps?.length > 0);
  const tabs = [...(about ? [["overview", "Overview"]] : []), ["tournaments", "Tournaments"], ["records", "Records"]];
  const tab = tabs.some(([k]) => k === place.view) ? place.view : tabs[0][0];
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
          <Top data={shown} last={past[0]} onOpenTournament={onOpenTournament} onEvent={openEvent} />
          {age !== "-u18" && <ElevenLink side={team}>{`Pick your ${shown.name} eleven`}</ElevenLink>}
          <div className="tv-tabs" role="tablist" aria-label={shown.name}>
            {tabs.map(([k, label]) => <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => onPlace({ cat: team, tid: null, view: k === tabs[0][0] ? null : k })}>{label}</button>)}
          </div>
          <div key={`${team}|${tab}`}>
            {tab === "overview" && (
              <>
                <RankingCard ranking={shown.ranking} onOpen={() => go({ view: "ranking" })} />
                <KenyaRoad road={shown.road} />
              </>
            )}
            {tab === "tournaments" && <Tournaments data={shown} past={past} onEvent={openEvent} />}
            {tab === "records" && <Records data={shown} onOpenPlayer={onOpenPlayer} onEvent={openEvent} onGame={openGame} />}
          </div>
          <section className="mr-lg st-card" aria-label="More from Kenyan hockey">
            <div className="mr-lgh st-head"><b>More from Kenyan hockey</b></div>
            <ul className="st-list">
              {MORE.map(([view, title, sub]) => <li key={view}><button type="button" className="st-row ke-more" onClick={() => onMore({ view, cat: view === "clubs" ? side : null }, { cat: place.cat, view: place.view })}><span className="st-who"><b>{title}</b><small>{sub}</small></span></button></li>)}
            </ul>
          </section>
          <p className="tn-key ke-source">
            Games, squads and places come from <a href="https://tms.fih.ch" target="_blank" rel="noopener noreferrer">FIH, the world hockey federation</a>. It has the Olympic Games and World
            Cups since 1956 and African tournaments since 2013. Finishes from before that are from the African Hockey Federation and Wikipedia.
          </p>
        </>
      )}
    </div>
  );
}
