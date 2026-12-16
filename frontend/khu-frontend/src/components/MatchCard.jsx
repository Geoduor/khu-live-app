import React, { useContext } from "react";
import { OpenVersusContext } from "../utils/navContext";
import TeamLogo from "./TeamLogo";
import ShareButton from "./ShareButton";
import { teamLogoUrl } from "../api";
import { renderMatchCard, shareCanvas, slug, shareText } from "../utils/shareCard";

const CARD_ICON = { green: "🟩", yellow: "🟨", red: "🟥" };

/** Combines repeated entries for the same scorer into one line, e.g.
 * a brace/hat-trick shows as "James Otieno 12', 45'" instead of two
 * separate lines for the same player. */
function formatScorers(scorers) {
  if (!scorers || scorers.length === 0) return null;
  const byPlayer = new Map();
  scorers.forEach((s) => {
    const key = `${s.team}|${s.player_name}`;
    if (!byPlayer.has(key)) byPlayer.set(key, { name: s.player_name, minutes: [] });
    if (s.minute != null) byPlayer.get(key).minutes.push(s.minute);
  });
  return Array.from(byPlayer.values())
    .map((p) => (p.minutes.length ? `${p.name} ${p.minutes.sort((a, b) => a - b).map((m) => `${m}'`).join(", ")}` : p.name))
    .join(" · ");
}

function formatCards(cards) {
  if (!cards || cards.length === 0) return null;
  return cards
    .map((c) => `${CARD_ICON[c.card_type] || "🟨"} ${c.player_name}${c.minute != null ? ` ${c.minute}'` : ""}`)
    .join("  ");
}

const STATUS_LABEL = {
  postponed: "POSTPONED", rescheduled: "RESCHEDULED", suspended: "SUSPENDED",
  abandoned: "ABANDONED", cancelled: "CANCELLED", awarded: "AWARDED",
};

/** One plain-English line telling fans what happened to the match. */
export function statusLine(match) {
  const i = match.status_info;
  if (!i) return "";
  const stop = i.minute != null ? `${i.minute}'` : "";
  const sc = i.home_score != null && i.away_score != null ? `${i.home_score}–${i.away_score}` : "";
  switch (i.status) {
    case "postponed":
      return "Postponed — new date to be announced.";
    case "rescheduled":
      return `Moved${match.original_date ? ` from ${match.original_date}` : ""} to ${i.new_date}.`;
    case "suspended":
      return `Play stopped${stop ? ` at ${stop}` : ""}${sc ? ` with the score ${sc}` : ""}. The match is to be resumed.`;
    case "abandoned":
      return `Stopped${stop ? ` at ${stop}` : " early"}${sc ? ` with the score ${sc}` : ""} and not completed.`;
    case "cancelled":
      return "This match will not be played.";
    case "awarded":
      return "The result was awarded by the organisers.";
    default:
      return "";
  }
}

/**
 * MatchCard — renders a single match using JoomSport's real match state machine:
 *   NS   = not started (upcoming fixture)
 *   LIVE = in progress right now
 *   FT   = finished (final score)
 *
 * Tapping the card opens the match detail page (if a real match_url exists).
 * Tapping a team name opens that team's profile directly.
 * Star icons let users favorite either team directly from the match card.
 */
export default function MatchCard({ match, onOpenMatch, onOpenTeam, isFavorite, toggleFavorite }) {
  const openVersus = useContext(OpenVersusContext);
  const info = match.status_info || null;
  // A match with a status notice is never shown as "live" or with a final score
  // unless it was awarded: the notice explains what really happened.
  const state = info && info.status !== "awarded" ? "NS" : (match.state || (match.home_score != null ? "FT" : "NS"));
  // With a KHU match page: open it (it shows the head-to-head too). Without one (fixtures from KHU's
  // PDF calendar): open the two teams' head-to-head instead.
  const canMatch = Boolean(match.match_url && onOpenMatch);
  const canVersus = !canMatch && Boolean(openVersus && match.home_team && match.away_team);
  const clickable = canMatch || canVersus;
  const open = () => {
    if (canMatch) onOpenMatch(match.match_url);
    else if (canVersus) openVersus({ a: match.home_team, b: match.away_team, league: match.league_short || "" });
  };

  return (
    <div
      className={`match-card ${state === "LIVE" ? "match-card-live" : ""} ${clickable ? "match-card-clickable" : ""}`}
      onClick={() => clickable && open()}
      {...(clickable ? {
        role: "button",
        tabIndex: 0,
        "aria-label": `${match.home_team} versus ${match.away_team} — ${canMatch ? "open match details" : "open head-to-head"}`,
        onKeyDown: (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); open(); } },
      } : {})}
    >
      <div className="match-meta">
        <div>
          {match.league && <div className="match-league">{match.league}</div>}
          {match.matchday && <div className="match-venue">{match.matchday}</div>}
          {match.date && <div className="match-venue">{match.date}</div>}
        </div>

        {info && (
          <div className={`match-status match-status-${info.status}`}>{STATUS_LABEL[info.status] || info.status.toUpperCase()}</div>
        )}
        {!info && state === "LIVE" && (
          <div className="match-state-live">
            <span className="pulse-dot" /> LIVE
          </div>
        )}
        {!info && state === "FT" && <div className="match-state-ft">FULL TIME</div>}
        {!info && state === "NS" && <div className="match-state-ns">UPCOMING</div>}
      </div>

      <div className="match-body">
        <div className="team-col" style={{ textAlign: "right" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "flex-end", gap: 6 }}>
            <div
              className={`team-name ${match.home_team_url ? "team-name-link" : ""}`}
              onClick={(e) => {
                if (match.home_team_url && onOpenTeam) {
                  e.stopPropagation();
                  onOpenTeam(match.home_team_url, match.home_team, match.league_short);
                }
              }}
            >
              {match.home_team || "TBD"}
            </div>
            <TeamLogo src={match.home_logo_url} name={match.home_team} className="team-logo-sm" />
            {toggleFavorite && match.home_team_url && (
              <span
                className={`fav-star ${isFavorite?.(match.home_team_url) ? "active" : ""}`}
                onClick={(e) => { e.stopPropagation(); toggleFavorite(match.home_team_url, match.home_team); }}
              >
                {isFavorite?.(match.home_team_url) ? "★" : "☆"}
              </span>
            )}
          </div>
        </div>
        <div className="score-col">
          {info && info.status === "postponed" ? (
            <div className="score-pp" title="Postponed" aria-label="Postponed">P-P</div>
          ) : info && (info.status === "suspended" || info.status === "abandoned") && info.home_score != null && info.away_score != null ? (
            <div className="score-stopped" aria-label={`Stopped at ${info.home_score} ${info.away_score}`}>
              <div className="score-display">
                {info.home_score} <span style={{ color: "var(--muted)", fontWeight: 400 }}>–</span> {info.away_score}
              </div>
              <div className="score-stopped-flag" title={info.status === "suspended" ? "Play stopped, to be resumed" : "Stopped and not completed"}>
                {info.status === "suspended" ? "⏸" : "⛔"}{info.minute != null ? ` ${info.minute}'` : ""}
              </div>
            </div>
          ) : info && info.status === "cancelled" ? (
            <div className="score-pp" title="Cancelled">C-C</div>
          ) : (state === "FT" || state === "LIVE") && match.home_score != null ? (
            <div className="score-display">
              {match.home_score} <span style={{ color: "var(--muted)", fontWeight: 400 }}>–</span> {match.away_score}
            </div>
          ) : (
            <div className="score-tbd">VS</div>
          )}
        </div>
        <div className="team-col">
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {toggleFavorite && match.away_team_url && (
              <span
                className={`fav-star ${isFavorite?.(match.away_team_url) ? "active" : ""}`}
                onClick={(e) => { e.stopPropagation(); toggleFavorite(match.away_team_url, match.away_team); }}
              >
                {isFavorite?.(match.away_team_url) ? "★" : "☆"}
              </span>
            )}
            <TeamLogo src={match.away_logo_url} name={match.away_team} className="team-logo-sm" />
            <div
              className={`team-name ${match.away_team_url ? "team-name-link" : ""}`}
              onClick={(e) => {
                if (match.away_team_url && onOpenTeam) {
                  e.stopPropagation();
                  onOpenTeam(match.away_team_url, match.away_team, match.league_short);
                }
              }}
            >
              {match.away_team || "TBD"}
            </div>
          </div>
        </div>
      </div>

      {info && (
        <div className={`match-notice match-notice-${info.status}`}>
          <div>{statusLine(match)}</div>
          {info.reason && <div className="match-notice-reason">Reason: {info.reason}</div>}
          {info.note && <div className="match-notice-reason">{info.note}</div>}
        </div>
      )}

      {match.venue && (
        <div className="match-location">📍 {match.venue}</div>
      )}

      {formatScorers(match.scorers) && (
        <div className="match-scorers">⚽ {formatScorers(match.scorers)}</div>
      )}

      {formatCards(match.cards) && (
        <div className="match-cards">{formatCards(match.cards)}</div>
      )}

      {!info && (state === "FT" || state === "LIVE") && match.home_score != null && (
        <div className="match-share-row">
          <ShareButton
            label="Share result"
            onShare={async () => {
              const canvas = await renderMatchCard({
                ...match,
                state,
                home_logo: teamLogoUrl(match.home_logo_url),
                away_logo: teamLogoUrl(match.away_logo_url),
              }, match.share_source || "Data: kenyahockeyunion.org");
              return shareCanvas(
                canvas,
                `${slug(match.home_team)}-vs-${slug(match.away_team)}.png`,
                shareText(`${match.home_team} ${match.home_score}-${match.away_score} ${match.away_team}${match.league ? " · " + match.league : ""}`)
              );
            }}
          />
        </div>
      )}
    </div>
  );
}
