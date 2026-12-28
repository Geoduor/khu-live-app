import { useState } from "react";
import { KENYA } from "../utils/kenya";
import Flag from "./Flag";

// One game of countries in detail, from its page at FIH (backend: tms_pages.match): the page of a game of Kenya's (KenyaGame.jsx),
// and a tournament's game sheet.

const EVENT = { goal: "Goal", green: "Green card", yellow: "Yellow card", red: "Red card", miss: "Missed" };
const lower = (s) => s.charAt(0) + s.slice(1).toLowerCase();

const Mark = ({ kind }) => <i className={`gd-mark gd-${kind}`} aria-hidden="true" />;

/** A name, which opens the player's page if there is one. */
function Name({ id, onOpenPlayer, children }) {
  return id && onOpenPlayer ? <button type="button" className="md-ev-name" onClick={() => onOpenPlayer(id)}>{children}</button> : children;
}

/** Things that happened, one under the other, each on its team's side. rows: [{team, kind, name, sub, id, mid}] */
function Timeline({ title, rows, onOpenPlayer }) {
  return (
    <section className="mr-lg st-card" aria-label={title}>
      <div className="mr-lgh st-head"><b>{title}</b></div>
      <ol className="gd-lines">
        {rows.map((r, i) => (
          <li key={i} className={`gd-line gd-of-${r.team}`}>
            <span className="gd-mid">{r.mid}</span>
            <span className="gd-who"><Mark kind={r.kind} /><span className="gd-name"><span className="sr-only">{EVENT[r.kind]}: </span><Name id={r.id} onOpenPlayer={onOpenPlayer}>{r.name}</Name>{r.sub && <small>{r.sub}</small>}</span></span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Goals and cards, with the score after each goal. */
export function GameEvents({ events, onOpenPlayer }) {
  if (!events?.length) return null;
  const score = { home: 0, away: 0 };
  const rows = events.map((e) => {
    const goal = e.kind === "goal";
    if (goal) score[e.team] += 1;
    return {
      ...e, id: e.id, name: e.player || (e.how === "own goal" ? "Own goal" : "Not named"), sub: e.how === "own goal" && !e.player ? "" : e.how,
      mid: <>{goal && <b>{score.home}–{score.away}</b>}<small>{e.time}</small></>,
    };
  });
  return <Timeline title="Goals and cards" rows={rows} onOpenPlayer={onOpenPlayer} />;
}

export function Shootout({ kicks, onOpenPlayer }) {
  if (!kicks?.length) return null;
  const score = { home: 0, away: 0 };
  const rows = kicks.map((k) => {
    if (k.scored) score[k.team] += 1;
    return { ...k, kind: k.scored ? "goal" : "miss", name: k.player || "Not named", mid: <b>{score.home}–{score.away}</b> };
  });
  return <Timeline title="Shoot-out" rows={rows} onOpenPlayer={onOpenPlayer} />;
}

/** Who played, one team at a time, Kenya first. */
export function Lineups({ lineups, home, away, events = [], over = true, onOpenPlayer }) {
  const [picked, pick] = useState(away === KENYA ? "away" : "home");
  const sides = [["home", home], ["away", away]].filter(([k]) => lineups?.[k]);
  if (!sides.length) return null;
  const side = lineups[picked] ? picked : sides[0][0], { players, coach } = lineups[side];
  const on = players.filter((p) => p.on).sort((a, b) => parseInt(a.on, 10) - parseInt(b.on, 10)), rest = players.filter((p) => !p.start && !p.on);
  const groups = [["Started", players.filter((p) => p.start)], ["Came on", on], [on.length && over ? "Did not play" : "Substitutes", rest]].filter(([, rows]) => rows.length);
  const did = (p) => events.filter((e) => e.team === side && (e.bib != null ? e.bib === p.no : e.player === p.name));
  return (
    <section className="mr-lg st-card" aria-label="Line-ups">
      <div className="mr-lgh st-head"><b>Line-ups</b></div>
      <div className="st-kinds" role="group" aria-label="Team">
        {sides.map(([k, name]) => <button key={k} type="button" className={side === k ? "on" : ""} aria-pressed={side === k} onClick={() => pick(k)}>{name}</button>)}
      </div>
      {groups.map(([title, rows]) => (
        <div key={title}>
          <h4 className="gd-group">{title}</h4>
          <ul className="gd-players">
            {rows.map((p) => {
              const about = [p.gk && "goalkeeper", p.captain && "captain"].filter(Boolean).join(", ");
              return (
                <li key={`${p.no}|${p.name}`}>
                  <span className="st-rank">{p.no}</span>
                  <span className="gd-pname"><Name id={p.player} onOpenPlayer={onOpenPlayer}>{p.name}</Name>{about && <small>{about}</small>}</span>
                  <span className="gd-did">{did(p).map((e, i) => <span key={i}><Mark kind={e.kind} /><span className="sr-only">{EVENT[e.kind]} </span></span>)}</span>
                  {p.on && <span className="gd-on">{p.on}&apos;</span>}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      {coach && <p className="ke-note">Coach: {coach}</p>}
    </section>
  );
}

/** The umpires, and in small print the other officials. One from Kenya opens their own page. */
export function Officials({ rows, onOpenUmpire }) {
  if (!rows?.length) return null;
  const page = (o) => (o.country === KENYA && o.id && onOpenUmpire ? () => onOpenUmpire(o.id) : null);
  const main = rows.filter((o) => /umpire/i.test(o.role) && !/reserve/i.test(o.role)), rest = rows.filter((o) => !main.includes(o));
  return (
    <section className="mr-lg st-card" aria-label="Umpires">
      <div className="mr-lgh st-head"><b>Umpires</b></div>
      <ul className="st-list">
        {main.map((o) => {
          const inner = <><Flag name={o.country} /><span className="st-who"><b>{o.name}</b><small>{[o.country, /video/i.test(o.role) && "video umpire"].filter(Boolean).join(", ")}</small></span></>;
          return <li key={o.name}>{page(o) ? <button type="button" className="st-row" onClick={page(o)}>{inner}</button> : <div className="st-row">{inner}</div>}</li>;
        })}
      </ul>
      {rest.length > 0 && <p className="ke-note">{rest.map((o, i) => <span key={i}>{i > 0 && " "}{lower(o.role)}: {page(o) ? <button type="button" className="gd-link" onClick={page(o)}>{o.name}</button> : o.name}{o.country && ` (${o.country})`}.</span>)}</p>}
    </section>
  );
}
