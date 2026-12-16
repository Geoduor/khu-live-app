import React, { useEffect, useState } from "react";
import { TrophyIcon } from "./Icons";
import { getHonours, getSeason, getMatchHistory, peekHonours } from "../api";
import LoadingState from "./LoadingState";
import ErrorState from "./ErrorState";
import TeamLogo from "./TeamLogo";

/** Past seasons: roll of honour, then the final tables of a chosen season. */
export default function SeasonsView() {
  const [honours, setHonours] = useState(() => peekHonours()?.seasons || null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState("");
  const [detail, setDetail] = useState(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  useEffect(() => {
    let alive = true;
    getHonours()
      .then((d) => alive && setHonours(d.seasons || []))
      .catch(() => alive && !peekHonours() && setError("Could not load past seasons. Please try again."));
    return () => { alive = false; };
  }, []);

  const openSeason = (label) => {
    if (open === label) { setOpen(""); setDetail(null); return; }
    setOpen(label);
    setDetail(null);
    setLoadingDetail(true);
    getSeason(label)
      .then((d) => setDetail(d))
      .catch(() => setDetail({ error: true }))
      .finally(() => setLoadingDetail(false));
  };

  if (error) return <ErrorState title="Something went wrong" message={error} compact />;
  if (!honours) return <LoadingState message="Loading past seasons..." />;
  if (!honours.length) {
    return (
      <ErrorState
        title="No past seasons yet"
        message="Finished seasons are saved here as permanent records: final tables and champions. Check back after the season ends."
        compact
      />
    );
  }

  return (
    <div className="seasons">
      {honours.map((s) => (
        <div key={s.label} className="season-card">
          <button className="season-head" onClick={() => openSeason(s.label)} aria-expanded={open === s.label}>
            <span className="season-title">{s.title || s.label}</span>
            <span className="season-chev">{open === s.label ? "▲" : "▼"}</span>
          </button>
          {s.champions.length > 0 && (
            <ul className="champ-list">
              {s.champions.map((c) => (
                <li key={c.short + c.league}>
                  <span className="champ-league">{c.league}</span>
                  <span className="champ-team"><TrophyIcon size={14} className="champ-ic" />{c.champion}</span>
                </li>
              ))}
            </ul>
          )}
          {open === s.label && (
            loadingDetail ? <LoadingState message="Loading season..." /> :
            detail?.error ? <ErrorState title="Could not load this season" message="Please try again." compact /> :
            detail && (
              <div className="season-tables">
                {(detail.data?.leagues || []).map((lg) => (
                  <div key={lg.short + lg.league + (lg.sid || "")}>
                    <div className="season-league">{lg.league}</div>
                    {lg.table_from === "results" && <div className="season-note">Table worked out from the results.</div>}
                    {lg.groups?.length
                      ? lg.groups.map((g) => (
                          <div key={g.name}>
                            <div className="season-group">{g.name}</div>
                            <SeasonTable rows={g.standings} />
                          </div>
                        ))
                      : (lg.standings || []).length > 0 && <SeasonTable rows={lg.standings} />}
                    {/^\d{4}$/.test(s.label) && lg.short && (lg.imported || lg.results > 0) && (
                      <LeagueResults season={s.label} short={lg.short} sid={lg.sid} />
                    )}
                  </div>
                ))}
                {!(detail.data?.leagues || []).length && (
                  <div className="archive-count">This season has no saved tables.</div>
                )}
              </div>
            )
          )}
        </div>
      ))}
    </div>
  );
}

function SeasonTable({ rows }) {
  return (
    <table className="season-table">
      <thead><tr><th>#</th><th>Team</th><th>P</th><th>W</th><th>D</th><th>L</th><th>GD</th><th>Pts</th></tr></thead>
      <tbody>
        {(rows || []).map((r, i) => (
          <tr key={i}>
            <td>{r.position ?? i + 1}</td>
            <td className="st-team"><span className="st-team-in"><TeamLogo src={r.team_logo_url} name={r.team} className="team-logo-sm" />{r.team}</span></td>
            <td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td>
            <td>{r.goal_diff}</td><td><strong>{r.points}</strong></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
/** "12-03-2022 15:00" (KHU) or "2022-03-12" -> "Sat 12 Mar". */
export function shortDate(text) {
  const t = String(text || "").trim();
  let m = t.match(/^(\d{1,2})-(\d{1,2})-(\d{4})/);
  let d = m ? new Date(+m[3], +m[2] - 1, +m[1]) : null;
  if (!d && (m = t.match(/^(\d{4})-(\d{2})-(\d{2})/))) d = new Date(+m[1], +m[2] - 1, +m[3]);
  if (!d || isNaN(d)) return t.slice(0, 10);
  return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

const PAGE = 100;

/** Every result of one league in one past season, newest first, from the match archive. */
function LeagueResults({ season, short, sid }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState(null);
  const [total, setTotal] = useState(0);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = (offset) => {
    setBusy(true);
    setFailed(false);
    getMatchHistory({ season, league: short, kind: "results", limit: PAGE, offset })
      .then((d) => {
        const mine = (d.matches || []).filter((m) => !sid || !m.khu_sid || m.khu_sid === sid);
        setRows((prev) => (offset ? [...(prev || []), ...mine] : mine));
        setTotal(d.total || 0);
      })
      .catch(() => setFailed(true))
      .finally(() => setBusy(false));
  };
  const toggle = () => {
    if (!open && rows === null) load(0);
    setOpen(!open);
  };
  const shown = rows || [];

  return (
    <div className="season-results">
      <button className="season-results-btn" onClick={toggle} aria-expanded={open}>
        {open ? "Hide results" : "Show results"}
      </button>
      {open && (failed ? <div className="season-note">Could not load the results. Please try again.</div>
        : rows === null ? <div className="season-note">Loading results...</div>
        : !rows.length ? <div className="season-note">No results saved for this league.</div>
        : (
          <>
            <ul className="sr-list">
              {shown.map((m) => (
                <li key={m.match_key} className="sr-row">
                  <span className="sr-date">{shortDate(m.date)}</span>
                  <span className="sr-home">{m.home_team}<TeamLogo src={m.home_logo_url} name={m.home_team} className="team-logo-sm" /></span>
                  <span className="sr-score">{m.home_score}–{m.away_score}</span>
                  <span className="sr-away"><TeamLogo src={m.away_logo_url} name={m.away_team} className="team-logo-sm" />{m.away_team}</span>
                  {(m.venue || m.matchday || m.score_note) && (
                    <span className="sr-meta">{[m.matchday, m.venue, m.score_note].filter(Boolean).join(" · ")}</span>
                  )}
                </li>
              ))}
            </ul>
            {rows.length < total && (
              <button className="season-results-btn" disabled={busy} onClick={() => load(rows.length)}>
                {busy ? "Loading..." : "Show more"}
              </button>
            )}
          </>
        ))}
    </div>
  );
}
