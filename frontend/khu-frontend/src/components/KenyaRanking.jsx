import { useState } from "react";
import { dayText } from "../utils/days";
import { KENYA } from "../utils/kenya";
import { ordinal } from "../utils/ordinal";
import Flag from "./Flag";
import { useFirst } from "./KenyaParts";

const DATE = { day: "numeric", month: "short", year: "numeric" };
const round = (n) => Math.round(n).toLocaleString("en-GB");
/** "+50", "−51", "0" */
const change = (n) => (Math.round(n) > 0 ? `+${Math.round(n)}` : Math.round(n) < 0 ? `−${Math.abs(Math.round(n))}` : "0");
const moved = ({ before, after }) => (after < before ? `up to ${ordinal(after)}` : after > before ? `down to ${ordinal(after)}` : `still ${ordinal(after)}`);

/** Kenya's places at a glance. The whole card opens the ranking. */
export function RankingCard({ ranking, onOpen }) {
  if (!ranking?.length) return null;
  const [first, five] = ranking;
  const tiles = [[ordinal(first.rank), `in the world, of ${first.of}`], [ordinal(first.place), "in Africa"], ...(five ? [[ordinal(five.rank), "in Hockey5s"]] : [])];
  return (
    <section className="mr-lg st-card" aria-label="World ranking">
      <button type="button" className="kr-open" onClick={onOpen}>
        <span className="mr-lgh st-head"><b>World ranking</b></span>
        <span className="kr-tiles">{tiles.map(([n, label]) => <span key={label}><b>{n}</b><small>{label}</small></span>)}</span>
        <span className="st-all">See the ranking</span>
      </button>
    </section>
  );
}

function Africa({ r }) {
  return (
    <section className="mr-lg st-card" aria-label="Africa">
      <div className="mr-lgh st-head"><b>Africa</b></div>
      <table className="cx-table kr-table">
        <thead><tr><th className="cx-tl">Country</th><th>World</th><th>Points</th></tr></thead>
        <tbody>
          {r.africa.map((a, i) => (
            <tr key={a.name} className={a.name === KENYA ? "cx-row-ke" : ""}>
              <td className="cx-tl"><span className="cx-tcell"><span className="cx-pos">{i + 1}</span><Flag name={a.name} size="sm" /><span className="cx-tn">{a.name}</span></span></td>
              <td>{ordinal(a.rank)}</td><td className="cx-pts">{round(a.points)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** What each game did to Kenya's points and place. */
function Games({ games, onEvent }) {
  const [shown, more] = useFirst(games);
  return (
    <section className="mr-lg st-card" aria-label="What each game did">
      <div className="mr-lgh st-head"><b>What each game did</b></div>
      <ul className="st-list">
        {shown.map((g) => {
          const inner = (
            <>
              <Flag name={g.opp} />
              <span className="st-who"><b>{g.opp} {g.for}–{g.against}{g.so ? ` (${g.so[0]}–${g.so[1]} on a shoot-out)` : ""}</b><small>{[dayText(g.date, DATE), g.event?.name].filter(Boolean).join(", ")}</small></span>
              <span className="st-value"><b className={g.points < 0 ? "st-lost" : ""}>{change(g.points)}</b><small>{moved(g)}</small></span>
            </>
          );
          return <li key={`${g.date}|${g.opp}`}>{g.event ? <button type="button" className="st-row" onClick={() => onEvent(g.event.id)}>{inner}</button> : <div className="st-row">{inner}</div>}</li>;
        })}
      </ul>
      {more}
      <p className="ke-note">Scores from Kenya&apos;s side. Two teams exchange points in every official game: what one wins, the other loses. Beating a team that is ranked higher brings more, and so does a big tournament. Kenya can move without playing, when other countries play.</p>
    </section>
  );
}

/** FIH's world ranking of one of Kenya's teams (backend: rankings.py). */
export default function KenyaRanking({ team, onBack, onEvent }) {
  const [five, setFive] = useState(false);
  const list = team.ranking || [], r = list.find((x) => x.five === five) || list[0];
  return (
    <>
      <button className="back-btn" onClick={onBack}>← Back</button>
      {!r ? <p className="st-empty">FIH has no world ranking for this team.</p> : (
        <>
          <header className="tn-hero">
            <div className="tn-status tn-status-completed">World ranking{r.five ? ", Hockey5s" : ""}</div>
            <h2 className="tn-name ke-name"><Flag name={KENYA} />{team.name}</h2>
            <dl className="tn-facts">
              <div><dt>World, of {r.of}</dt><dd>{ordinal(r.rank)}</dd></div>
              <div><dt>Africa, of {r.africa.length}</dt><dd>{ordinal(r.place)}</dd></div>
              <div><dt>Points</dt><dd>{round(r.points)}</dd></div>
            </dl>
          </header>
          {list.length > 1 && (
            <div className="st-kinds ke-kinds" role="group" aria-label="Kind of hockey">
              {list.map((x) => <button key={String(x.five)} type="button" className={r === x ? "on" : ""} aria-pressed={r === x} onClick={() => setFive(x.five)}>{x.five ? "Hockey5s" : "Eleven-a-side"}</button>)}
            </div>
          )}
          <div className="kr-gap" />
          <Africa r={r} />
          {r.games?.length > 0 && <Games key={String(r.five)} games={r.games} onEvent={onEvent} />}
          <p className="tn-key ke-source">From <a href="https://www.fih.hockey/outdoor-hockey-rankings" target="_blank" rel="noopener noreferrer">FIH, the world hockey federation</a>, on {dayText(r.updated, { day: "numeric", month: "long", year: "numeric" })}.</p>
        </>
      )}
    </>
  );
}
