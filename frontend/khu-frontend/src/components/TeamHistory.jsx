import { useEffect, useState } from "react";
import { getTeamHistory, peekTeamHistory } from "../api";
import ClubHonours from "./ClubHonours";
import { pillLabel } from "./LeaguePills";
import LoadingState from "./LoadingState";
import TeamLogo from "./TeamLogo";
import { useCrests } from "../hooks/useCrests";
import { shortDate } from "../utils/khuDate";

/** The league a team played a season in: the one of most of its games. */
function leagueOf(matches) {
  const n = {};
  matches.forEach((m) => { const l = pillLabel(m.league, m.league_short); if (l) n[l] = (n[l] || 0) + 1; });
  return Object.keys(n).sort((a, b) => n[b] - n[a])[0] || "";
}

/**
 * Every result of a team in every season we hold (this season plus the imported
 * past seasons), newest season first. Each season shows its record and opens to
 * its games; tapping a game opens every meeting with that opponent.
 */
export default function TeamHistory({ teamName, league, onOpenVersus }) {
  const [data, setData] = useState(() => (teamName ? peekTeamHistory(teamName, league) : null));
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(null); // season shown open; null = the newest
  const crest = useCrests();

  useEffect(() => {
    if (!teamName) return undefined;
    let alive = true;
    setData(peekTeamHistory(teamName, league));
    setFailed(false);
    getTeamHistory(teamName, league)
      .then((d) => { if (alive) setData(d); })
      .catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; };
  }, [teamName, league]);

  if (!data) {
    return failed
      ? <p className="tp-note">Could not load past results right now. Check your connection and try again.</p>
      : <LoadingState message="Loading every season..." />;
  }
  const seasons = data.seasons || [];
  if (!seasons.length) return <p className="tp-note">No results recorded for {teamName} yet.</p>;
  const t = data.total || {};
  const current = open === null ? seasons[0].season : open;
  return (
    <div className="th">
      <div className="th-total">
        <span className="th-total-label">All seasons · {seasons.length === 1 ? seasons[0].season : `${seasons[seasons.length - 1].season}–${seasons[0].season}`}</span>
        <dl className="tp-stats">
          <div><dd>{t.played}</dd><dt>Played</dt></div>
          <div><dd>{t.won}</dd><dt>Won</dt></div>
          <div><dd>{t.drawn}</dd><dt>Drawn</dt></div>
          <div><dd>{t.lost}</dd><dt>Lost</dt></div>
          <div><dd>{t.goals_for}</dd><dt>Scored</dt></div>
          <div><dd>{t.goals_against}</dd><dt>Let in</dt></div>
        </dl>
      </div>
      <ClubHonours teamName={teamName} data={data} league={league} onOpenVersus={onOpenVersus} />
      {seasons.map((s) => {
        const isOpen = current === s.season, main = leagueOf(s.matches);
        const other = (m) => { const l = pillLabel(m.league, m.league_short); return l === main ? "" : l; }; // the play-offs, a cup
        return (
          <section key={s.season} className="th-season">
            <button type="button" className="th-season-h" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? "" : s.season)}>
              <span className="th-year">{s.season}</span>
              <span className="th-rec">{main && <b>{main}</b>}Won {s.won}, drew {s.drawn}, lost {s.lost}</span>
              <span className="th-chev" aria-hidden="true">▾</span>
            </button>
            {isOpen && (
              <div className="tp-list th-list">
                {s.matches.map((m) => (
                  <button
                    type="button"
                    key={`${m.date}|${m.opponent}`}
                    className="tp-match th-row"
                    onClick={() => onOpenVersus && onOpenVersus({ a: teamName, b: m.opponent, league: m.league_short || league })}
                    aria-label={`${m.outcome === "W" ? "Won" : m.outcome === "L" ? "Lost" : "Drew"} ${m.goals_for}–${m.goals_against} ${m.home ? "at home to" : "away to"} ${m.opponent}, ${shortDate(m.date)}. Open every meeting.`}
                  >
                    <span className={`form-dot tp-outcome form-${m.outcome}`}>{m.outcome}</span>
                    <TeamLogo src={crest(m.opponent)} name={m.opponent} className="tp-crest" />
                    <span className="tp-opp">
                      <span className="tp-opp-name">{m.opponent}</span>
                      <span className="tp-opp-sub">{[shortDate(m.date), `${m.home ? "home" : "away"}${m.venue ? ` at ${m.venue}` : ""}`, other(m)].filter(Boolean).join(", ")}</span>
                    </span>
                    <span className="tp-score">{m.goals_for}–{m.goals_against}</span>
                  </button>
                ))}
              </div>
            )}
          </section>
        );
      })}
      <p className="tp-note">From KHU's published results for every season we hold. Tap a game to see every meeting with that team.</p>
    </div>
  );
}
