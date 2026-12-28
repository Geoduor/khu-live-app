import TeamLogo from "./TeamLogo";
import { TrophyIcon } from "./Icons";

/** Who won a league: {club, points, badge}. A zone of the National League has a winner, the others a champion. */
export default function ChampionStrip({ won, leagueName, year = "" }) {
  return (
    <div className="sn-champ">
      <TrophyIcon size={20} className="sn-cup" />
      <TeamLogo src={won.badge} name={won.club} className="sn-badge" />
      <div className="sn-who"><span>{/Zone|Pool/.test(leagueName) ? "Winners" : "Champions"}{year && ` ${year}`}</span><b>{won.club}</b></div>
      {won.points !== "" && <span className="sn-pts"><b>{won.points}</b> points</span>}
    </div>
  );
}
