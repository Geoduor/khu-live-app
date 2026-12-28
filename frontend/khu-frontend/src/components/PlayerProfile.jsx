import React, { useContext, useEffect, useState } from "react";
import { getPlayer, playerPhotoUrl } from "../api";
import LoadingState from "./LoadingState";
import ErrorState from "./ErrorState";
import FollowStar from "./FollowStar";
import TeamLogo from "./TeamLogo";
import { TrophyIcon } from "./Icons";
import { shortDate } from "../utils/khuDate";
import { FollowContext } from "../utils/navContext";

function initials(name) {
  return (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
}

/** Round photo, or the player's initials when no photo has been added. */
export function PlayerAvatar({ id, name, hasPhoto, size = 44, version }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => { setFailed(false); }, [id, version]);
  const style = { width: size, height: size, fontSize: Math.round(size * 0.38) };
  if (hasPhoto && !failed) {
    return <img className="pl-avatar" style={style} src={playerPhotoUrl(id, version)} alt={name || "Player"} loading="lazy" onError={() => setFailed(true)} />;
  }
  return <div className="pl-avatar pl-avatar-fallback" style={style} aria-hidden="true">{initials(name)}</div>;
}

/** "6 goals, 1 yellow" of one season, or "" when KHU's sheets name the player for nothing. */
function record(s) {
  const parts = [s?.goals && `${s.goals} ${s.goals === 1 ? "goal" : "goals"}`, ...["green", "yellow", "red"].map((c) => s?.[`${c}_cards`] && `${s[`${c}_cards`]} ${c}`)];
  return parts.filter(Boolean).join(", ");
}

/** One player: photo, details, clubs, awards, and the goals and cards on record. */
export default function PlayerProfile({ playerId, onBack, onOpenTeam, onOpenMatch }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const follow = useContext(FollowContext);
  // A player has an address for every club they were at. Followed under any of them is followed.
  const followed = data && follow ? [data.player_id, ...(data.ids || [])].find((id) => follow.players[id]) : "";

  useEffect(() => {
    let alive = true;
    setData(null);
    setError(false);
    getPlayer(playerId)
      .then((d) => alive && setData(d))
      .catch(() => alive && setError(true));
    return () => { alive = false; };
  }, [playerId]);

  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      {error ? (
        <ErrorState title="Could not load this player" message="They may not be on record yet. Please try again." />
      ) : !data ? (
        <LoadingState message="Loading player..." />
      ) : (
        <>
          <div className="pl-hero">
            <PlayerAvatar id={data.player_id} name={data.player_name} hasPhoto={data.has_photo} size={96} />
            <div className="pl-hero-text">
              <div className="pl-name">
                {data.player_name}
                {data.captain && <span className="pl-captain" title="Captain">C</span>}
              </div>
              <div className="pl-sub">
                {[data.position, data.jersey != null ? `#${data.jersey}` : "", data.nationality].filter(Boolean).join(" · ") || "Player"}
              </div>
              <button
                className="pl-team"
                onClick={() => onOpenTeam && onOpenTeam(data.team_url, data.team_name, data.league_short)}
                disabled={!onOpenTeam}
              >
                <TeamLogo src={data.team_logo_url} name={data.team_name} className="team-logo-sm" />
                <span>{data.team_name}</span>
              </button>
              <div className="pl-league">{data.league}</div>
            </div>
            {follow && <FollowStar on={Boolean(followed)} name={data.player_name}
              onToggle={() => follow.toggle("players", followed || data.player_id, { name: data.player_name, team: data.team_name, photo: data.has_photo })} />}
          </div>

          {data.bio && <div className="profile-block"><div className="pl-bio">{data.bio}</div></div>}

          {data.awards?.length > 0 && (
            <div className="profile-block">
              <div className="profile-block-title">Awards</div>
              <ul className="pl-clubs">
                {data.awards.map((a) => <li key={`${a.season}|${a.award}`}><b>{a.season}</b><TrophyIcon size={18} className="sn-cup" /><span>{a.award}, {a.league}</span></li>)}
              </ul>
            </div>
          )}

          {(data.goals > 0 || data.green_cards > 0 || data.yellow_cards > 0 || data.red_cards > 0 || data.has_stat_line) && (
            <div className="profile-block">
              <div className="profile-block-title">This season</div>
              <div className="pl-stats">
                <div><b>{data.goals}</b><span>Goals</span></div>
                {data.has_stat_line && <div><b>{data.appearances}</b><span>Apps</span></div>}
                {["green", "yellow", "red"].map((c) => (data.has_stat_line || data[`${c}_cards`] > 0) && <div key={c}><b>{data[`${c}_cards`]}</b><span>{c}</span></div>)}
              </div>
              <div className="ts-note">KHU&apos;s match sheets name players for some games only, so there may be more.</div>
            </div>
          )}

          {data.goals_log.length > 0 && (
            <div className="profile-block">
              <div className="profile-block-title">Goals this season</div>
              <div className="mr-lg">
                <ul className="st-list">
                  {data.goals_log.map((g, i) => {
                    const inner = <><span className="st-who"><b>{g.opponent}</b><small>{shortDate(g.date)}</small></span><span className="st-value"><b>{g.minute != null ? `${g.minute}'` : ""}</b></span></>;
                    return <li key={i}>{g.match_url && onOpenMatch ? <button type="button" className="st-row" onClick={() => onOpenMatch(g.match_url)}>{inner}</button> : <div className="st-row">{inner}</div>}</li>;
                  })}
                </ul>
              </div>
            </div>
          )}

          {data.clubs?.length > 0 && (
            <div className="profile-block">
              <div className="profile-block-title">Clubs</div>
              <ul className="pl-clubs">
                {data.clubs.map((c, i) => {
                  const did = data.clubs.findIndex((x) => x.season === c.season) === i && record(data.seasons?.find((s) => s.season === c.season));
                  return <li key={`${c.season}|${c.team}`}><b>{c.season}</b><TeamLogo src={c.team_logo_url} name={c.team} className="mr-logo" /><span>{c.team}{did && <small>{did}</small>}</span></li>;
                })}
              </ul>
              <div className="ts-note">Seasons in which KHU&apos;s website listed this player. Some may be missing.</div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
