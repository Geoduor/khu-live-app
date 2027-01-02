import { useEffect, useState } from "react";
import { getFantasyPlayer } from "../api";
import { money, signed, whyText } from "../utils/fantasy";
import { dayText } from "../utils/days";
import { pointsText } from "../utils/predict";
import LoadingState from "./LoadingState";
import Sheet from "./Sheet";

/** Where the points of a player in the fantasy game come from: his club's games of this season, the newest first. */
export default function PlayerPoints({ player, league, club, onOpenPlayer, onClose }) {
  const [games, setGames] = useState(null), [off, setOff] = useState(false);
  useEffect(() => {
    let alive = true;
    getFantasyPlayer(player.n, league).then((d) => { if (alive) setGames(d.games); }).catch(() => { if (alive) setOff(true); });
    return () => { alive = false; };
  }, [player.n, league]);
  return (
    <Sheet title={player.name} onClose={onClose}>
      <p className="ch-lead">{club}, {money(player.price)}. {pointsText(player.points)} this season.</p>
      <div className="el-list">
        {off ? <p className="rv-note">His games did not load. Check your internet connection.</p> : !games ? <LoadingState message="Loading his games..." /> : games.length === 0 ? <p className="rv-note">No game of this season is over yet.</p> : (
          <ul className="st-list">
            {games.map((g) => (
              <li key={`${g.date}|${g.opponent}`} className="st-row">
                <span className="st-who"><b>{g.score[0]}–{g.score[1]} {g.home ? "v" : "at"} {g.opponent}</b>
                  <small>{[dayText(g.date), g.score[0] < g.score[1] && "Loss 0", ...g.why.map((w) => `${whyText(w)} ${signed(w[2])}`)].filter(Boolean).join(", ")}</small></span>
                <span className="st-value"><b>{signed(g.why.reduce((sum, w) => sum + w[2], 0))}</b></span>
              </li>
            ))}
          </ul>
        )}
        {onOpenPlayer && <button type="button" className="btn-quiet el-typed" onClick={() => onOpenPlayer(player.id)}>Open his page</button>}
      </div>
    </Sheet>
  );
}
