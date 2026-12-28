import { todayKey } from "../utils/days";
import { PinIcon } from "./Icons";
import { dates, finished, GameRow, plural } from "./KenyaParts";

/** One tournament of one of Kenya's teams: how it ended, every game, and the squad. A game with a page at FIH opens in full. */
export default function KenyaEvent({ e, team, onBack, onGame, onOpenPlayer, onOpenTournament }) {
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
      {e.games.some((g) => g.fih && g.for != null) && <p className="ke-hint">Tap a game to see the scorers, line-ups and umpires.</p>}
      <div className="mr-lg">{e.games.map((g, i) => <GameRow key={g.id || i} g={g} onOpen={g.fih ? () => onGame(g.fih) : undefined} />)}</div>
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
