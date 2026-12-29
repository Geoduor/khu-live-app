import { useState, useEffect } from "react";
import { getPlayoffBracket, peekPlayoffBracket } from "../api";
import { clockText, inPhoneTime } from "../utils/clock";
import { friendlyDate } from "../utils/khuDate";
import LoadingState from "./LoadingState";
import ErrorState from "./ErrorState";
import TeamLogo from "./TeamLogo";

const LOOK_MS = 30000; // while a game is on

/**
 * One game: its clubs or the places they come from ("Winner QF1"), its day and ground, and its score once there is one.
 * A game whose clubs are both sure opens its own page; in the others a club that is named opens its page.
 */
function Game({ game, now, onOpenTeam, onOpenMatch }) {
  const [day, time] = friendlyDate(game.date).split(" · "), live = game.status === "LIVE", scored = game.home_score != null;
  const page = Boolean(game.match_url && onOpenMatch), Row = page ? "span" : "div";
  const when = live ? <span className="bracket-live"><span className="mr-dot" aria-hidden="true" />{clockText(inPhoneTime(game, now).clock) || "Live"}</span> : <span>{[game.status === "FT" && "FT", day, !scored && time].filter(Boolean).join(", ")}</span>;
  const inner = (
    <>
      {(game.venue || day) && <Row className="bracket-match-meta"><span>{/^[QS]F\d/.test(game.id) && <b>{game.id}</b>}{game.venue}</span>{when}</Row>}
      {["home", "away"].map((side) => {
        const team = game[side], club = Boolean(team.seed_label) && team.name !== "To be decided", won = game.winner === side; // the others are places still open
        const row = (
          <>
            {club && <TeamLogo src={team.logo_url} name={team.name} className="team-logo-sm" />}
            <span className="bracket-team-name">{team.name}</span>
            {scored ? <span className="bracket-score">{game[`${side}_so`] != null && <small>({game[`${side}_so`]})</small>}{game[`${side}_score`]}</span>
              : team.seed_label && <span className="bracket-seed-label">{team.seed_label}{club && team.sure === false && ", now"}</span>}
          </>
        );
        const look = `bracket-team${club ? "" : " bracket-team-tbd"}${game.winner && !won ? " bracket-lost" : ""}`;
        return !page && team.team_url
          ? <button key={side} type="button" className={`${look} bracket-team-open`} onClick={() => onOpenTeam(team.team_url, team.name)}>{row}</button>
          : <Row key={side} className={look}>{row}</Row>;
      })}
    </>
  );
  return page ? <button type="button" className="bracket-match bracket-open" onClick={() => onOpenMatch(game.match_url)}>{inner}</button> : <div className="bracket-match">{inner}</div>;
}

/** The National League play-offs: the first two of each zone, Eastern against Central and Western against Southern, then semi-finals and final. */
export default function PlayoffBracket({ onBack, onOpenTeam, onOpenMatch }) {
  const [data, setData] = useState(() => peekPlayoffBracket());
  const [loading, setLoading] = useState(() => !peekPlayoffBracket());

  useEffect(() => {
    getPlayoffBracket()
      .then(setData)
      .catch(() => setData((prev) => (prev && !prev.error ? prev : { error: "Could not load the play-offs" })))
      .finally(() => setLoading(false));
  }, []);

  const rounds = !data || data.error ? [] : [["Quarter-finals", data.quarter_finals], ["Semi-finals", data.semi_finals], ["Third place", [data.third_place]], ["Final", [data.final]]];
  const all = rounds.flatMap(([, games]) => games), anyLive = all.some((g) => g.status === "LIVE");
  useEffect(() => {
    if (!anyLive) return undefined;
    const iv = setInterval(() => { if (document.visibilityState === "visible") getPlayoffBracket().then(setData).catch(() => {}); }, LOOK_MS);
    return () => clearInterval(iv);
  }, [anyLive]);
  const open = all.some((g) => [g.home, g.away].some((t) => t.seed_label && t.sure === false)), champion = data?.final?.winner && data.final[data.final.winner].name;
  const note = [champion && `${champion} won the National League play-offs of ${data.season}.`, all.length > 0 && !data.final.date && "The dates are yet to be set.", open && "Clubs with “now” can still change."].filter(Boolean).join(" ");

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
          {note && <p className="bracket-note">{note}</p>}
          {rounds.map(([name, games]) => (
            <section key={name} className="bracket-round" aria-label={name}>
              <h3 className="bracket-round-label">{name}</h3>
              <div className="bracket-round-matches">{games.map((g) => <Game key={g.id} game={g} now={data.now} onOpenTeam={onOpenTeam} onOpenMatch={onOpenMatch} />)}</div>
            </section>
          ))}
        </>
      )}
    </div>
  );
}
