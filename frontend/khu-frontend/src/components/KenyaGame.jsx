import { useEffect, useState } from "react";
import { getKenyaGame, peekKenyaGame } from "../api";
import { dayText } from "../utils/days";
import { ordinal } from "../utils/ordinal";
import ErrorState from "./ErrorState";
import Flag from "./Flag";
import { GameEvents, Lineups, Officials, Shootout } from "./GameDetail";
import { CalendarIcon, PinIcon } from "./Icons";
import LoadingState from "./LoadingState";

const DATE = { weekday: "short", day: "numeric", month: "short", year: "numeric" };

const Team = ({ name }) => <span className="mh-team"><Flag name={name} size="xl" /><span className="mh-tname">{name}</span></span>;

/** "+49 points, up from 64th to 50th" */
function Moved({ points, before, after }) {
  const n = Math.round(points), place = after === before ? `still ${ordinal(after)}` : `${after < before ? "up" : "down"} from ${ordinal(before)} to ${ordinal(after)}`;
  return <p className="kg-moved">World ranking: <b>{n > 0 ? `+${n}` : n < 0 ? `−${-n}` : "0"} {Math.abs(n) === 1 ? "point" : "points"}</b>, {place}</p>;
}

/** One game of Kenya's national teams in full (backend: kenya.game_page): the score, goals and cards, the shoot-out, who played, the umpires. */
export default function KenyaGame({ number, onBack, onOpenPlayer, onOpenUmpire }) {
  const [g, setG] = useState(() => peekKenyaGame(number));
  const [failed, setFailed] = useState(false);
  const over = Boolean(g?.score), live = Boolean(g?.live);

  useEffect(() => {
    let alive = true;
    const load = () => getKenyaGame(number).then((d) => { if (alive) { if (d?.event) setG(d); setFailed(!d?.event); } }).catch(() => alive && setFailed(true));
    load();
    if (over && g?.sheet) return () => { alive = false; };
    const iv = setInterval(() => { if (document.visibilityState === "visible") load(); }, live ? 20000 : 60000);
    return () => { alive = false; clearInterval(iv); };
  }, [number, over, live, Boolean(g?.sheet)]); // eslint-disable-line react-hooks/exhaustive-deps

  const s = g?.sheet, shown = live ? g.live.score : g?.score;
  return (
    <>
      <button className="back-btn" onClick={onBack}>← Back</button>
      {!g ? (failed ? <ErrorState title="Could not load the game" message="Check your internet connection and try again." /> : <LoadingState message="Loading the game..." />) : (
        <>
          <div className={`mh ${live ? "mh-is-live" : ""}`}>
            <div className="mh-kicker">
              <span className="mh-league">{g.event.name}</span>
              <span className={`mh-state ${live ? "mh-state-live" : ""}`}>{live ? <><span className="mh-dot" aria-hidden="true" />Live</> : over ? "Full time" : "Upcoming"}</span>
            </div>
            <div className="mh-matchday">{[g.name, g.event.five && "Hockey5s", g.stage].filter(Boolean).join(", ")}</div>
            <div className="mh-board">
              <Team name={g.home} />
              <div className="mh-score" aria-label={shown ? `${shown[0]} to ${shown[1]}` : "Not played yet"}>
                {shown ? <>{shown[0]}<i>–</i>{shown[1]}</> : <span className="mh-ko">{g.time || "VS"}<small>{g.time ? "Kick-off" : ""}</small></span>}
              </div>
              <Team name={g.away} />
            </div>
            {(g.so || g.aet) && <p className="kg-so">{g.so ? `${g.so[0] > g.so[1] ? g.home : g.away} won ${Math.max(...g.so)}–${Math.min(...g.so)} on a shoot-out` : "After extra time"}</p>}
            <div className="mh-meta">
              <span><CalendarIcon size={15} />{dayText(g.date, DATE)}</span>
              {(g.venue || g.event.place) && <span><PinIcon size={15} />{g.venue || g.event.place}</span>}
            </div>
          </div>
          {g.ranking && <Moved {...g.ranking} />}
          {!s ? <p className="kg-none">{over ? "The scorers and line-ups could not be read from FIH just now. Try again in a few minutes." : live ? "Goals, cards and line-ups show here in a moment." : "The line-ups show here shortly before the start."}</p> : (
            <>
              <GameEvents events={s.events} onOpenPlayer={onOpenPlayer} />
              <Shootout kicks={s.kicks} onOpenPlayer={onOpenPlayer} />
              <Lineups key={number} lineups={s.lineups} home={g.home} away={g.away} events={s.events} over={over} onOpenPlayer={onOpenPlayer} />
              <Officials rows={s.officials} onOpenUmpire={onOpenUmpire} />
            </>
          )}
          <p className="tn-key ke-source">From <a href={g.source} target="_blank" rel="noopener noreferrer">the page of this game at FIH</a>, the world hockey federation.</p>
        </>
      )}
    </>
  );
}
