import { useState } from "react";
import { dayText, weekdayRange } from "../utils/days";
import { KENYA } from "../utils/kenya";
import { ordinal } from "../utils/ordinal";
import Flag from "./Flag";

// What the pages about Kenya's national teams have in common (KenyaView, KenyaEvent, KenyaRanking).

const FIRST = 6; // rows of a list before "Show all"

export const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
export const wdl = (r) => `${r.won} won, ${r.drawn} drawn, ${r.lost} lost`;
export const played = (g) => g.for != null;
export const dates = (e) => weekdayRange({ start_date: e.start, end_date: e.end });
/** "Champions, 4 teams", "8th of 12 teams", or "" for test matches and while a tournament is on. */
export const finished = (e) => (e.pos ? `${e.pos === 1 ? "Champions," : `${ordinal(e.pos)} of`} ${e.of} teams` : "");

export function ShowAll({ all, count, onAll }) {
  return !all && count > FIRST ? <button type="button" className="st-all" onClick={onAll}>Show all {count}</button> : null;
}

/** The rows of a list that show, and the button for the rest: [shown rows, <ShowAll>]. */
export function useFirst(rows) {
  const [all, setAll] = useState(false);
  return [all ? rows : rows.slice(0, FIRST), <ShowAll key="all" all={all} count={rows.length} onAll={() => setAll(true)} />];
}

/** A list on a card. rows: [{key, icon, title, sub, value, note, onOpen}]; onOpen makes the row a button. note: small print below. */
export function Card({ title, rows, note }) {
  const [shown, more] = useFirst(rows);
  if (!rows.length) return null;
  return (
    <section className="mr-lg st-card" aria-label={title}>
      <div className="mr-lgh st-head"><b>{title}</b></div>
      <ul className="st-list">
        {shown.map((r) => {
          const inner = <>{r.icon}<span className="st-who"><b>{r.title}</b>{r.sub && <small>{r.sub}</small>}</span><span className="st-value"><b>{r.value}</b>{r.note && <small>{r.note}</small>}</span></>;
          return <li key={r.key}>{r.onOpen ? <button type="button" className="st-row" onClick={r.onOpen}>{inner}</button> : <div className="st-row">{inner}</div>}</li>;
        })}
      </ul>
      {more}
      {note && <p className="ke-note">{note}</p>}
    </section>
  );
}

/** One game with Kenya in it, the first team on top. onOpen: opens everything known about it. */
export function GameRow({ g, onOpen }) {
  const now = g.live, done = played(g), so = done && g.so;
  const [mine, theirs] = now ? [now.for, now.against] : [g.for, g.against];
  const lead = done ? Math.sign(mine - theirs || (so ? so[0] - so[1] : 0)) : 0;
  const line = (name, score, sign) => <div className={`mr-t${sign > 0 ? " w" : sign < 0 ? " l" : ""}`}><Flag name={name} size="sm" /><span className="mr-n">{name}</span>{score != null && <b className="mr-s">{score}</b>}</div>;
  const kenya = line(KENYA, mine, lead), other = line(g.opp, theirs, -lead);
  const kind = now ? "live" : done ? "ft" : "time";
  const note = g.forfeit ? "Walkover: this game was not played" : so ? `${lead > 0 ? KENYA : g.opp} won ${Math.max(...so)}–${Math.min(...so)} on a shoot-out` : g.aet ? "After extra time" : "";
  const spoken = `${KENYA}${mine != null ? ` ${mine}, ${g.opp} ${theirs}` : ` against ${g.opp}`}${now ? ", live now" : ""}${note ? `, ${note}` : ""}, ${dayText(g.date)}. Open game`;
  const tap = onOpen && {
    role: "button", tabIndex: 0, "aria-label": spoken, onClick: onOpen,
    onKeyDown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(); } },
  };
  return (
    <div className={`mr-row mr-${kind}${tap ? " mr-tap" : ""}`} {...tap}>
      <div className={`mr-st mr-st-${kind} ke-day`}>{now ? <><span className="mr-dot" aria-hidden="true" />LIVE</> : <>{dayText(g.date)}{!done && g.time && <small>{g.time}</small>}</>}</div>
      <div className="mr-teams">
        {g.away ? <>{other}{kenya}</> : <>{kenya}{other}</>}
        {note && <span className="tn-so">{note}</span>}
        <span className="tn-ground"><span className="tn-pool">{g.stage}</span></span>
      </div>
    </div>
  );
}
