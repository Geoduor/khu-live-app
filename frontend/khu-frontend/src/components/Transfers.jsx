import { useEffect, useState } from "react";
import { getMoves, peekMoves } from "../api";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LoadingState from "./LoadingState";
import TeamLogo from "./TeamLogo";

/** [{club, badge, players}] by new club, in the order they come. */
function byClub(moves) {
  const clubs = new Map();
  for (const m of moves) {
    if (!clubs.has(m.to)) clubs.set(m.to, { club: m.to, badge: m.to_badge, players: [] });
    clubs.get(m.to).players.push(m);
  }
  return [...clubs.values()];
}

/** Who joined which club, in one league and season ("" = this one). Worked out from KHU's player lists (backend: player_lists.py). */
export default function Transfers({ season = "", leagueShort, leagueName, onOpenPlayer }) {
  const [data, setData] = useState(() => peekMoves(season));
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    setData(peekMoves(season));
    setFailed(false);
    getMoves(season).then((d) => alive && setData(d)).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [season]);

  if (!data) {
    return failed ? <ErrorState title="Could not load the transfers" message="Check your internet connection and try again." compact /> : <LoadingState message="Loading transfers..." />;
  }
  const clubs = byClub(data.moves.filter((m) => m.league_short === leagueShort));
  const year = Number(data.season);
  return (
    <>
      {!clubs.length && <EmptyState title="No transfers found" message={`KHU's player lists show nobody new from another club in the ${leagueName} ${season ? `in ${season}` : "this season"}.`} />}
      {clubs.map((c) => (
        <section key={c.club} className="mr-lg" aria-label={c.club}>
          <div className="mr-lgh tr-club"><TeamLogo src={c.badge} name={c.club} className="mr-logo" /><b>{c.club}</b><span>{c.players.length} new</span></div>
          {c.players.map((m) => (
            <button key={m.player_id} type="button" className="tr-move" onClick={() => onOpenPlayer(m.player_id)}>
              <b>{m.player_name}</b>
              <span><TeamLogo src={m.from_badge} name={m.from} className="mr-logo" />from {m.from}{Number(m.from_season) < year - 1 ? `, last listed in ${m.from_season}` : ""}</span>
            </button>
          ))}
        </section>
      ))}
      <p className="sn-note">Worked out by comparing the player lists on KHU&apos;s website from season to season. It is not an official transfer list, and some moves may be missing.</p>
    </>
  );
}
