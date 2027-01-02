import { useEffect, useState } from "react";
import { getFantasy, getFriendTeam, peekFantasy } from "../api";
import { weekdayRange } from "../utils/days";
import { played, signed } from "../utils/fantasy";
import { playerNumber, pointsText } from "../utils/predict";
import FantasyPitch from "./FantasyPitch";
import LoadingState from "./LoadingState";
import Sheet from "./Sheet";

/** The fantasy team that somebody in a group has this week, with the points so far. */
export default function FriendTeam({ code, n, name, league, onClose }) {
  const [game, setGame] = useState(() => peekFantasy(league)), [team, setTeam] = useState(null), [off, setOff] = useState(false);
  useEffect(() => {
    let alive = true;
    Promise.all([getFantasy(league), getFriendTeam(playerNumber(), code, n, league)]).then(([g, t]) => { if (alive) { setGame(g); setTeam(t); } }).catch(() => { if (alive) setOff(true); });
    return () => { alive = false; };
  }, [code, n, league]);
  const by = Object.fromEntries((game?.players || []).map((p) => [p.n, p])), points = Object.fromEntries(team?.players || []);
  const worth = (p) => points[p.n] * (p.n === team.captain ? 2 : 1);
  return (
    <Sheet title={name} onClose={onClose}>
      {off ? <p className="rv-note">The team did not load. Check your internet connection.</p> : !team || !game?.players ? <LoadingState message="Loading the team..." /> : (
        <div className="el-list">
          <p className="ch-lead">{weekdayRange({ start_date: team.days[0], end_date: team.days[1] })}. {pointsText(team.points)}.</p>
          <div className="fa-board"><FantasyPitch team={played({ players: team.players.map(([x]) => x), captain: team.captain }, by)} by={by} clubs={game.clubs} under={(p) => signed(worth(p))} say={(p) => pointsText(worth(p))} /></div>
        </div>
      )}
    </Sheet>
  );
}
