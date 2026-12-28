import { useEffect, useState } from "react";
import { getHeadToHead, peekHeadToHead, peekAllStandings, getAllStandings } from "../api";
import MatchPreview from "./MatchPreview";
import TeamLogo from "./TeamLogo";
import { shortDate } from "../utils/khuDate";

/**
 * Past meetings of two teams: who won how often, the goals, and the games
 * themselves (newest first). `before` (YYYY-MM-DD) leaves out the match being
 * looked at and anything after it. With `limit`, only that many games show and
 * a button opens the full page (onOpenVersus). Text is rendered as React text only.
 */
export default function HeadToHead({ a, b, league = "", before = "", limit = 0, aLogo = "", bLogo = "", onOpenVersus }) {
  const [data, setData] = useState(() => (a && b ? peekHeadToHead(a, b, league, before) : null));
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!a || !b) return undefined;
    let alive = true;
    setData(peekHeadToHead(a, b, league, before));
    setFailed(false);
    getHeadToHead(a, b, league, before)
      .then((d) => { if (alive) setData(d); })
      .catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; };
  }, [a, b, league, before]);

  if (!a || !b) return null;
  if (!data) {
    return (
      <section className="h2h" aria-label="Head-to-head">
        <div className="h2h-title">Head-to-head</div>
        <p className="tp-note">{failed ? "Could not load past meetings right now." : "Looking up past meetings…"}</p>
      </section>
    );
  }
  const n = data.played || 0;
  const shown = limit ? (data.matches || []).slice(0, limit) : data.matches || [];
  const pct = (x) => (n ? `${(x / n) * 100}%` : "0%");
  return (
    <section className="h2h" aria-label={`Head-to-head: ${a} and ${b}`}>
      <div className="h2h-title">
        Head-to-head
        {n > 0 && <span className="h2h-sub">{before ? "Before this match · " : ""}{n} meeting{n === 1 ? "" : "s"}</span>}
      </div>
      {n === 0 ? (
        <p className="tp-note">No earlier meetings in the results we hold.</p>
      ) : (
        <>
          <div className="h2h-sum">
            <div className="h2h-side">
              <TeamLogo src={aLogo} name={a} className="h2h-logo" />
              <span className="h2h-n">{data.a_wins}</span>
              <span className="h2h-l">{a}</span>
            </div>
            <div className="h2h-side h2h-mid">
              <span className="h2h-n">{data.draws}</span>
              <span className="h2h-l">Draw{data.draws === 1 ? "" : "s"}</span>
            </div>
            <div className="h2h-side">
              <TeamLogo src={bLogo} name={b} className="h2h-logo" />
              <span className="h2h-n">{data.b_wins}</span>
              <span className="h2h-l">{b}</span>
            </div>
          </div>
          <div className="h2h-bar" aria-hidden="true">
            <span className="h2h-bar-a" style={{ width: pct(data.a_wins) }} />
            <span className="h2h-bar-d" style={{ width: pct(data.draws) }} />
            <span className="h2h-bar-b" style={{ width: pct(data.b_wins) }} />
          </div>
          <div className="h2h-goals">Goals <b>{data.a_goals}</b> – <b>{data.b_goals}</b></div>
          <ol className="h2h-list">
            {shown.map((m) => {
              const hw = m.home_score > m.away_score, aw = m.away_score > m.home_score;
              return (
                <li key={`${m.date}|${m.home_team}`} className="h2h-row">
                  <span className="h2h-when">{shortDate(m.date)}<small>{m.league_short || m.season}</small></span>
                  <span className={`h2h-team h2h-home${hw ? " won" : ""}`}>{m.home_team}</span>
                  <span className="h2h-score">{m.home_score}–{m.away_score}</span>
                  <span className={`h2h-team h2h-away${aw ? " won" : ""}`}>{m.away_team}</span>
                </li>
              );
            })}
          </ol>
          {limit > 0 && n > shown.length && onOpenVersus && (
            <button type="button" className="h2h-more" onClick={() => onOpenVersus({ a, b, league })}>
              See all {n} meetings
            </button>
          )}
        </>
      )}
    </section>
  );
}

/** A team's crest from the league tables this phone already has ("" if not found). */
function crestFor(name, tables) {
  const want = String(name || "").trim().toLowerCase();
  const all = tables?.standings || {};
  for (const blk of Object.values(all)) {
    const row = (blk?.standings || []).find((r) => String(r.team || "").trim().toLowerCase() === want);
    if (row?.team_logo_url) return row.team_logo_url;
  }
  return "";
}

/** Full page: every meeting of two teams (opened from a fixture with no KHU page, or a past result). */
export function VersusView({ a, b, league, onBack }) {
  // Crests come from the league tables: the phone's saved copy, or fetched once if opened from a link.
  const [tables, setTables] = useState(() => peekAllStandings());
  useEffect(() => {
    if (tables) return undefined;
    let alive = true;
    getAllStandings().then((d) => { if (alive) setTables(d); }).catch(() => {});
    return () => { alive = false; };
  }, [tables]);
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <h2 className="vs-head">{a} <span>v</span> {b}</h2>
      <MatchPreview a={a} b={b} league={league} />
      <HeadToHead a={a} b={b} league={league} aLogo={crestFor(a, tables)} bLogo={crestFor(b, tables)} />
    </div>
  );
}
