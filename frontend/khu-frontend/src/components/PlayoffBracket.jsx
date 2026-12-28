import { useState, useEffect } from "react";
import { getPlayoffBracket, peekPlayoffBracket } from "../api";
import { friendlyDate, parseKhuDate } from "../utils/khuDate";
import LoadingState from "./LoadingState";
import ErrorState from "./ErrorState";
import TeamLogo from "./TeamLogo";

/**
 * The National League play-offs: the first two of each zone, Eastern against Central and Western against Southern,
 * then semi-finals and final. Who plays, when and where is KHU's season calendar; the clubs are those that are first
 * and second in their zones now. KHU publishes no scores of these games, so none are shown and the page says so.
 */
function Game({ game, onOpenTeam }) {
  const [day, time] = friendlyDate(game.date).split(" · ");
  return (
    <div className="bracket-match">
      <div className="bracket-match-meta"><span>{game.venue}</span><span>{[day, time].filter(Boolean).join(", ")}</span></div>
      {[game.home, game.away].map((team) => {
        const club = team.seed_label && team.name !== "To be decided"; // the others are places still open: "Winner of semi-final 1"
        const inner = (
          <>
            {club && <TeamLogo src={team.logo_url} name={team.name} className="team-logo-sm" />}
            <span className="bracket-team-name">{team.name}</span>
            {team.seed_label && <span className="bracket-seed-label">{team.seed_label}</span>}
          </>
        );
        return team.team_url
          ? <button key={team.name} type="button" className="bracket-team bracket-team-open" onClick={() => onOpenTeam(team.team_url, team.name)}>{inner}</button>
          : <div key={team.name + team.seed_label} className={`bracket-team ${club ? "" : "bracket-team-tbd"}`}>{inner}</div>;
      })}
    </div>
  );
}

export default function PlayoffBracket({ onBack, onOpenTeam }) {
  const [data, setData] = useState(() => peekPlayoffBracket());
  const [loading, setLoading] = useState(() => !peekPlayoffBracket());

  useEffect(() => {
    getPlayoffBracket()
      .then(setData)
      .catch(() => setData((prev) => (prev && !prev.error ? prev : { error: "Could not load the play-offs" })))
      .finally(() => setLoading(false));
  }, []);

  const last = parseKhuDate(data?.final?.date), now = new Date();
  const passed = last && last < new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>

      <div className="sec-head">
        <span className="sec-title">National League play-offs</span>
      </div>

      {loading ? (
        <LoadingState message="Loading the play-offs..." />
      ) : data?.error ? (
        <ErrorState title="Could not load the play-offs" message={data.error} />
      ) : (
        <>
          <p className="bracket-note">
            {passed && "These dates have passed, but KHU's website shows no results or new dates yet. "}
            The clubs shown are first and second in their zones now.
          </p>
          {[["Quarter-finals", data.quarter_finals], ["Semi-finals", data.semi_finals], ["Third place", [data.third_place]], ["Final", [data.final]]].map(([name, games]) => (
            <section key={name} className="bracket-round" aria-label={name}>
              <h3 className="bracket-round-label">{name}</h3>
              <div className="bracket-round-matches">{games.map((g) => <Game key={g.id} game={g} onOpenTeam={onOpenTeam} />)}</div>
            </section>
          ))}
        </>
      )}
    </div>
  );
}
