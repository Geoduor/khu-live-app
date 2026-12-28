import { useEffect, useState } from "react";
import { getKenyaClubs, peekKenyaClubs } from "../api";
import { ordinal } from "../utils/ordinal";
import ErrorState from "./ErrorState";
import { useFirst } from "./KenyaParts";
import LoadingState from "./LoadingState";
import TeamLogo from "./TeamLogo";

const SIDES = [["women", "Women"], ["men", "Men"]];
const MEDALS = ["gold", "silver", "bronze"];
const andList = (list) => (list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`);

/** A club in a list; it opens the club's page if it has one here. */
function Club({ c, title, sub, children, onOpenTeam }) {
  const inner = <><TeamLogo src={c.badge} name={c.club} className="st-logo" /><span className="st-who"><b>{title || c.club}</b>{sub && <small>{sub}</small>}</span><span className="st-value">{children}</span></>;
  return c.url && onOpenTeam ? <button type="button" className="st-row" onClick={() => onOpenTeam(c.url, c.club, c.league)}>{inner}</button> : <div className="st-row">{inner}</div>;
}

function Editions({ rows, onOpenTeam }) {
  const [shown, more] = useFirst(rows);
  return (
    <section className="mr-lg st-card" aria-label="Year by year">
      <div className="mr-lgh st-head"><b>Year by year</b></div>
      <ul className="st-list">
        {shown.map((c) => (
          <li key={`${c.when}|${c.place}|${c.pos}`}>
            <Club c={c} onOpenTeam={onOpenTeam} title={c.as ? `${c.as}, now ${c.club}` : c.club} sub={<>{[c.when, c.place].filter(Boolean).join(", ")}{c.note && <><br />{c.note}</>}</>}>
              {c.pos <= 3 ? <i className={`kc-medal kc-${MEDALS[c.pos - 1]}`} aria-hidden="true" /> : null}<b>{ordinal(c.pos)}</b>
            </Club>
          </li>
        ))}
      </ul>
      {more}
    </section>
  );
}

/** Kenyan clubs at Africa's club cup: the medals of each, and every edition (backend: africa_clubs.py). side: women or men. */
export default function KenyaClubs({ side, onSide, onBack, onOpenTeam }) {
  const [data, setData] = useState(() => peekKenyaClubs());
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    getKenyaClubs().then((d) => alive && setData(d)).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, []);
  const s = data?.sides?.[side];
  return (
    <>
      <button className="back-btn" onClick={onBack}>← Back</button>
      {!s ? (failed ? <ErrorState title="Could not load the clubs" message="Check your internet connection and try again." /> : <LoadingState message="Loading the clubs..." />) : (
        <>
          <header className="tn-hero">
            <div className="tn-status tn-status-completed">{data.name}</div>
            <h2 className="tn-name">Kenyan clubs in Africa</h2>
            <dl className="tn-facts">{MEDALS.map((m) => <div key={m}><dt>{m[0].toUpperCase() + m.slice(1)}</dt><dd>{SIDES.reduce((n, [k]) => n + data.sides[k].medals.reduce((a, c) => a + c[m], 0), 0)}</dd></div>)}</dl>
          </header>
          <div className="tv-seg kc-sides" role="group" aria-label="Women or men">
            {SIDES.map(([k, label]) => <button key={k} type="button" className={side === k ? "on" : ""} aria-pressed={side === k} onClick={() => onSide(k)}>{label}</button>)}
          </div>
          <section className="mr-lg st-card" aria-label="Medals">
            <div className="mr-lgh st-head"><b>Medals</b></div>
            <ul className="st-list">
              {s.medals.map((c) => (
                <li key={c.club}>
                  <Club c={c} onOpenTeam={onOpenTeam} sub={c.before.length > 0 && `Before as ${andList([...c.before].reverse())}`}>
                    <span className="kc-count">{MEDALS.map((m) => <span key={m} className={c[m] ? "" : "kc-none"}><i className={`kc-medal kc-${m}`} aria-hidden="true" /><span className="sr-only">{m} </span>{c[m]}</span>)}</span>
                  </Club>
                </li>
              ))}
            </ul>
          </section>
          <Editions key={side} rows={s.editions.flatMap((e) => e.clubs.map((c) => ({ ...c, when: e.when, place: e.place })))} onOpenTeam={onOpenTeam} />
          <p className="tn-key">{[data.next, data.unknown].filter(Boolean).join(" ")}</p>
          <details className="tp-before">
            <summary>Where this comes from</summary>
            <ul className="kc-from">{data.sources.map((x) => <li key={x.url}><a href={x.url} target="_blank" rel="noopener noreferrer">{x.name}</a></li>)}</ul>
          </details>
        </>
      )}
    </>
  );
}
