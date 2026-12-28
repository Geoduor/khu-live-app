import { useEffect, useState } from "react";
import { getTeamHistory, peekTeamHistory } from "../api";
import ClubHonours from "./ClubHonours";
import LoadingState from "./LoadingState";
import { shortDate } from "../utils/khuDate";

/**
 * Every result of a team in every season we hold (this season plus the imported
 * past seasons), newest season first. Each season shows its record and opens to
 * its games; tapping a game opens every meeting with that opponent.
 */
export default function TeamHistory({ teamName, league, onOpenVersus }) {
  const [data, setData] = useState(() => (teamName ? peekTeamHistory(teamName, league) : null));
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(null); // season shown open; null = the newest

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
          <div><dd>{t.played}</dd><dt>P</dt></div>
          <div><dd>{t.won}</dd><dt>W</dt></div>
          <div><dd>{t.drawn}</dd><dt>D</dt></div>
          <div><dd>{t.lost}</dd><dt>L</dt></div>
          <div><dd>{t.goals_for}</dd><dt>GF</dt></div>
          <div><dd>{t.goals_against}</dd><dt>GA</dt></div>
        </dl>
      </div>
      <ClubHonours teamName={teamName} data={data} league={league} onOpenVersus={onOpenVersus} />
      {seasons.map((s) => {
        const isOpen = current === s.season;
        return (
          <section key={s.season} className="th-season">
            <button type="button" className="th-season-h" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? "" : s.season)}>
              <span className="th-year">{s.season}</span>
              <span className="th-rec">P{s.played} · W{s.won} D{s.drawn} L{s.lost}</span>
              <span className="th-goals">{s.goals_for}–{s.goals_against}</span>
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
                    <span className="tp-opp">
                      <span className="tp-opp-name">{m.home ? "vs" : "at"} {m.opponent}</span>
                      <span className="tp-opp-sub">{[shortDate(m.date), m.league_short, m.venue].filter(Boolean).join(" · ")}</span>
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
