import { spots, twoLines } from "../utils/eleven";
import PitchLines from "./PitchLines";
import TeamLogo from "./TeamLogo";

const DOWN = { GK: 0.85, DEF: 0.604, MID: 0.358, FWD: 0.112 }; // straight lines: a player takes more room here than on the page to pick an eleven
const WIDE = { 4: 24, 5: 20 }; // how much of the width a player has, by how many stand in his line; 29 in the shorter ones

/**
 * A fantasy team on the pitch, each player with the crest of his club. team: {shape, places, captain} (utils/fantasy.js);
 * under(player): what stands under his name; say(player): the same in words, for a screen reader; onTap(place), or nothing
 * when the team is only to look at.
 */
export default function FantasyPitch({ team, by, clubs, under, say, onTap }) {
  const Spot = onTap ? "button" : "div";
  return (
    <div className="el-pitch fa-pitch">
      <PitchLines />
      {spots(team.shape).map((w, i, all) => {
        const p = by[team.places[i]], [first, last] = twoLines(p?.name), club = p && clubs[p.club], captain = p && p.n === team.captain;
        return (
          <Spot key={i} className={`el-spot${p ? "" : " el-empty"}${p?.out ? " fa-out" : ""}`} style={{ left: `${w.x * 100}%`, top: `${DOWN[w.code] * 100}%`, width: `${WIDE[all.filter((x) => x.code === w.code).length] || 29}%` }}
            aria-label={p ? `${w.role}: ${p.name}, ${club?.name}${captain ? ", captain" : ""}. ${say(p)}` : `${w.role}. Choose a player`} {...(onTap ? { type: "button", onClick: () => onTap(i) } : { role: "img" })}>
            <span className="el-shirt">
              {p ? <TeamLogo src={club?.logo} name={club?.name} className="fa-shirt" /> : "+"}
              {captain && <i className="el-c">C</i>}
            </span>
            {p ? <><small>{first}</small><b>{last}</b><span className="fa-under">{under(p)}</span></> : <small>{w.code}</small>}
          </Spot>
        );
      })}
    </div>
  );
}
