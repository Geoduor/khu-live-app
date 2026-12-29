import React, { useState, useContext, useEffect } from "react";
import { friendlyDate, kickoff } from "../utils/khuDate";
import { ordinal } from "../utils/ordinal";
import { clubPhotoUrl, getTeamProfile, peekTeamProfile, pictureAgain } from "../api";
import { useCrests } from "../hooks/useCrests";
import { teamKey } from "../hooks/useFavorites";
import { myClubs } from "../utils/clubDesk";
import { OpenPageContext } from "../utils/navContext";
import ClubInfo from "./ClubInfo";
import { pillLabel } from "./LeaguePills";
import MatchRows from "./MatchRows";
import FollowStar from "./FollowStar";
import ReviewLink, { ElevenLink } from "./ReviewLink";
import TeamHistory from "./TeamHistory";
import LoadingState from "./LoadingState";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import TeamLogo from "./TeamLogo";
import TeamPlayers from "./TeamPlayers";

// "2026-11-28 16:00" -> { day: "2026-11-28", time: "16:00" }. Anything that
// doesn't look like that is shown untouched (day only).
/** "Sun 20 Dec" and "13:00" from KHU's "20-12-2026 13:00". */
function splitDateTime(s) {
  return { day: friendlyDate(s).split(" · ")[0], time: kickoff(s) };
}

/** For whoever runs the club: the way to their own page (ClubDesk.jsx), or how to ask for it. */
function ClubKeeper({ name, url, taken }) {
  const openPage = useContext(OpenPageContext), mine = myClubs().find((c) => (url && c.url === url) || c.name === name);
  if (mine) return openPage ? <button type="button" className="btn-quiet tp-edit" onClick={() => openPage({ type: "club", token: mine.key })}>Edit your club&apos;s page</button> : null;
  if (taken) return null;
  const mail = `mailto:geofryoduor108@gmail.com?subject=${encodeURIComponent(`The page of ${name} on KHU Live`)}&body=${encodeURIComponent(`Hello,\n\nI would like to keep the page of ${name} up to date.\n\nMy name:\nWhat I do in the club:\nMy WhatsApp number:\n`)}`;
  return <p className="tp-note">Do you run {name}? <a href={mail}>Ask for the key to this page</a> and add a photo, training days, contacts, shirt numbers and positions yourself.</p>;
}

// Everything below renders API text as React text nodes only (never HTML).
export default function TeamProfile({ teamUrl, teamName, league, onBack, onOpenPlayer, onOpenMatch, onOpenVersus, isFavorite, toggleFavorite }) {
  // Opens with this phone's last copy of the page (if any), then refreshes.
  const [data, setData] = useState(() => peekTeamProfile(teamUrl, teamName, league));
  const [loading, setLoading] = useState(() => !peekTeamProfile(teamUrl, teamName, league));
  const [tab, setTab] = useState("matches");
  const crest = useCrests();

  useEffect(() => {
    const kept = peekTeamProfile(teamUrl, teamName, league);
    setData(kept);
    setLoading(!kept);
    setTab("matches");
    let alive = true;
    getTeamProfile(teamUrl, teamName, league)
      .then((d) => alive && setData(d))
      .catch(() => alive && setData((prev) => (prev && !prev.error ? prev : { error: "Could not load team profile" })))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [teamUrl, teamName, league]);

  const squad = data?.squad || [];
  const upcoming = data?.upcoming_fixtures || [];
  const results = data?.recent_results || [];
  const form = data?.form || [];
  const summary = data?.season_summary;
  const hasMatches = upcoming.length > 0 || results.length > 0;
  const old = data?.last_season; // a club of earlier seasons, in no league now: it has its history only
  // A team with a squad but no matches yet opens straight on the squad.
  const activeTab = old && tab === "matches" ? "history" : tab === "matches" && !hasMatches && squad.length > 0 ? "squad" : tab;
  // Tapping a game under Results opens every meeting with that opponent (the same page the All seasons tab
  // opens), so the head-to-head is one tap away. A game to come opens its own page, which has them too.
  const me = data?.team_name || teamName || "";
  const meLeague = data?.league_short || league || "";
  const canVersus = (opp) => Boolean(onOpenVersus && me && String(opp || "").trim().length >= 2);
  const openVersus = (opp) => onOpenVersus({ a: me, b: String(opp).trim(), league: meLeague });
  const key = teamKey(teamUrl, data?.team_name || teamName);

  return (
    <div className="section tp">
      <button className="back-btn" onClick={onBack}>← Back</button>

      {loading ? (
        <LoadingState message="Loading the team..." />
      ) : data?.error ? (
        <ErrorState title="Could not load team" message={data.error} />
      ) : (
        <>
          <header className="tp-hero">
            {data.club?.photo && <img className="tp-cover" src={clubPhotoUrl(data.club.photo)} alt={`${data.team_name}, team photo`} width="1200" height="675" onError={(e) => { if (!pictureAgain(e.target)) e.target.hidden = true; }} />}
            <div className="tp-hero-top">
              <TeamLogo src={data.logo_url} name={data.team_name} className="team-profile-badge-img tp-badge" />
              <div className="tp-hero-text">
                <h2 className="tp-name">{data.team_name || "Unknown Team"}</h2>
                {data.position && <span className="tp-pos">{[ordinal(data.position), (data.league || pillLabel("", data.league_short)).replace(" — ", ", ")].filter(Boolean).join(", ")}</span>}
                {old && <span className="tp-pos">Last season on record: {old}</span>}
              </div>
              {toggleFavorite && !old && <FollowStar on={Boolean(isFavorite?.(key))} name={data.team_name} onToggle={() => toggleFavorite(key, data.team_name)} />}
            </div>

            {!old && (summary || form.length > 0) && (
              <div className="tp-hero-stats">
                {summary && (
                  <dl className="tp-stats">
                    <div><dd>{summary.won}</dd><dt>W</dt></div>
                    <div><dd>{summary.drawn}</dd><dt>D</dt></div>
                    <div><dd>{summary.lost}</dd><dt>L</dt></div>
                    <div><dd>{summary.goals_for}</dd><dt>GF</dt></div>
                    <div><dd>{summary.goals_against}</dd><dt>GA</dt></div>
                  </dl>
                )}
                {form.length > 0 && (
                  <div className="tp-form">
                    <span className="tp-form-label">Form</span>
                    <div className="form-dots">
                      {form.map((f, i) => (
                        <div key={i} className={`form-dot tp-form-dot form-${f === "?" ? "unknown" : f}`}>{f}</div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </header>

          {data.live?.length > 0 && <MatchRows matches={data.live} onOpenMatch={onOpenMatch} />}

          {!old && summary?.matches_listed >= 5 && <ReviewLink club={data.team_name} league={meLeague}>This season in numbers</ReviewLink>}
          {data.club && <ClubInfo club={data.club} name={data.team_name} />}

          <div className="tp-tabs" role="tablist">
            {!old && (
              <button
                role="tab"
                aria-selected={activeTab === "matches"}
                className={activeTab === "matches" ? "active" : ""}
                onClick={() => setTab("matches")}
              >
                This season
              </button>
            )}
            <button
              role="tab"
              aria-selected={activeTab === "history"}
              className={activeTab === "history" ? "active" : ""}
              onClick={() => setTab("history")}
            >
              All seasons
            </button>
            <button
              role="tab"
              aria-selected={activeTab === "squad"}
              className={activeTab === "squad" ? "active" : ""}
              onClick={() => setTab("squad")}
            >
              Players{squad.length > 0 ? ` (${squad.length})` : ""}
            </button>
          </div>

          {activeTab === "matches" && (
            <div className="tp-panel">
              {!hasMatches && (
                <EmptyState title="No games yet this season" message="Fixtures and results appear here once KHU publishes them. Earlier years are under All seasons." />
              )}

              {upcoming.length > 0 && (
                <section className="tp-group">
                  <h3 className="tp-group-title">Upcoming</h3>
                  <div className="tp-list">
                    {upcoming.map((f, i) => {
                      const { day, time } = splitDateTime(f.date);
                      const inner = (
                        <>
                          <span className="tp-when">
                            <b>{day}</b>
                            {time && <span>{time}</span>}
                          </span>
                          <TeamLogo src={crest(f.opponent)} name={f.opponent} className="tp-crest" />
                          <span className="tp-opp">
                            <span className="tp-opp-name">{f.opponent}</span>
                            {(f.round || f.venue) && <span className="tp-opp-sub">{[f.round, f.venue].filter(Boolean).join(" · ")}</span>}
                          </span>
                        </>
                      );
                      const page = Boolean(f.match_url && onOpenMatch);
                      return page || canVersus(f.opponent) ? (
                        <button
                          type="button"
                          key={i}
                          className="tp-match th-row"
                          onClick={() => (page ? onOpenMatch(f.match_url) : openVersus(f.opponent))}
                          aria-label={`${me} v ${f.opponent}, ${day}${time ? ` ${time}` : ""}. Open ${page ? "the match" : "head-to-head"}.`}
                        >
                          {inner}
                        </button>
                      ) : (
                        <div key={i} className="tp-match">{inner}</div>
                      );
                    })}
                  </div>
                </section>
              )}

              {results.length > 0 ? (
                <section className="tp-group">
                  <h3 className="tp-group-title">Results ({results.length})</h3>
                  <div className="tp-list">
                    {results.map((r, i) => {
                      const inner = (
                        <>
                          {r.outcome ? (
                            <span className={`form-dot tp-outcome form-${r.outcome}`}>{r.outcome}</span>
                          ) : (
                            <span className="tp-outcome tp-outcome-none" />
                          )}
                          <TeamLogo src={crest(r.opponent)} name={r.opponent} className="tp-crest" />
                          <span className="tp-opp">
                            <span className="tp-opp-name">{r.opponent}</span>
                            <span className="tp-opp-sub">{[splitDateTime(r.date).day, r.venue].filter(Boolean).join(" · ")}</span>
                            {r.round && <span className="tp-opp-sub">{r.round}</span>}
                          </span>
                          <span className="tp-score">{String(r.result || "").replace(/\s*-\s*/, "–")}</span>
                        </>
                      );
                      return canVersus(r.opponent) ? (
                        <button
                          type="button"
                          key={i}
                          className="tp-match th-row"
                          onClick={() => openVersus(r.opponent)}
                          aria-label={`${me} v ${r.opponent}${r.result ? ` ${r.result}` : ""}, ${splitDateTime(r.date).day}. Open head-to-head.`}
                        >
                          {inner}
                        </button>
                      ) : (
                        <div key={i} className="tp-match">{inner}</div>
                      );
                    })}
                  </div>
                  {summary && summary.played_per_table > summary.matches_listed && (
                    <p className="tp-note">
                      The league table shows {summary.played_per_table} games played; {summary.matches_listed} match
                      {summary.matches_listed === 1 ? "" : "es"} listed so far. The rest appear once published.
                    </p>
                  )}
                </section>
              ) : (
                hasMatches && (
                  <section className="tp-group">
                    <h3 className="tp-group-title">Results</h3>
                    <p className="tp-note">No completed matches recorded for {data.team_name || "this team"} yet this season.</p>
                  </section>
                )
              )}
            </div>
          )}

          {activeTab === "history" && (
            <div className="tp-panel">
              <TeamHistory teamName={data.team_name || teamName} league={data.league_short || league} onOpenVersus={onOpenVersus} />
            </div>
          )}

          {activeTab === "squad" && (
            <div className="tp-panel">
              {!old && <ElevenLink url={teamUrl} name={data.team_name || teamName} league={league || meLeague}>Pick your eleven</ElevenLink>}
              <TeamPlayers now={squad} before={data.squad_before} onOpenPlayer={onOpenPlayer} />
            </div>
          )}
          {!old && data.team_name && <ClubKeeper name={data.team_name} url={teamUrl} taken={data.club_has_key} />}
        </>
      )}
    </div>
  );
}
