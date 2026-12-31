import React, { useContext, useState, useEffect } from "react";
import { getMatchDetail, peekMatchDetail } from "../api";
import FanVote from "./FanVote";
import HeadToHead from "./HeadToHead";
import { VideoModal } from "./HighlightsCarousel";
import MatchActions from "./MatchActions";
import MatchPreview from "./MatchPreview";
import MatchWeather from "./MatchWeather";
import { PredictLink } from "./ReviewLink";
import { isWalkover, roundOf, shootout, statusLine, winnerOf } from "./MatchRows";
import { clockText } from "../utils/clock";
import { daysBetween, inDays, todayKey } from "../utils/days";
import { isoDay, friendlyDate, kickoff, parseKhuDate } from "../utils/khuDate";
import { OpenPageContext } from "../utils/navContext";
import { canPredict } from "../utils/predict";
import LoadingState from "./LoadingState";
import ErrorState from "./ErrorState";
import TeamLogo from "./TeamLogo";
import ShareButton from "./ShareButton";
import { teamLogoUrl } from "../api";
import { renderMatchCard, shareCanvas, slug, shareText } from "../utils/shareCard";

const NOTICE = { postponed: "Postponed", suspended: "Stopped", abandoned: "Abandoned", cancelled: "Called off" };

/** What the corner of the score card says. */
function stateOf(m, now = new Date()) {
  const notice = NOTICE[m.status_info?.status];
  if (notice) return notice;
  if (isWalkover(m.status_info)) return "Walkover";
  if (m.home_score != null) return "Full time";
  const day = parseKhuDate(m.date);
  return day && day < new Date(now.getFullYear(), now.getMonth(), now.getDate()) ? "No score yet" : "Upcoming";
}

/** The same for the reader: a game in the next two months says when, "In 18 days", "Tomorrow", "Saturday". */
function stateWords(m) {
  const state = stateOf(m), day = isoDay(m.date);
  if (state !== "Upcoming" || !day || daysBetween(todayKey(), day) > 60) return state;
  const when = inDays(day);
  return when[0].toUpperCase() + when.slice(1);
}

/** From ten minutes before the start until three hours after it: the time in which a score can come at any moment. */
function about(m) {
  const start = m?.home_score == null && kickoff(m?.date) ? parseKhuDate(m.date) : null, gone = start ? (Date.now() - start) / 60000 : -99;
  return gone > -10 && gone < 180;
}

/** Which answer to "Who will win?" was right: "home", "draw" or "away"; "" before full time. */
const winner = (h, a) => (h == null || a == null ? "" : h > a ? "home" : h < a ? "away" : "draw");

const CARD_NAME = { green: "Green card", yellow: "Yellow card", red: "Red card" };

const CalIcon = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <rect x="3" y="5" width="18" height="16" rx="3" /><path d="M3 10h18M8 3v4M16 3v4" />
  </svg>
);
const PinIcon = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <path d="M12 21s7-6.2 7-11.5A7 7 0 0 0 5 9.5C5 14.8 12 21 12 21z" /><circle cx="12" cy="9.5" r="2.5" />
  </svg>
);

/** There is a stream, and the game is on or about to start: then that is what the page is for. */
const watchNow = (m) => Boolean(m.video && (m.is_live || about(m)));

/** The game's own video. YouTube plays here, but only after a tap; Facebook opens there. */
function Watch({ m }) {
  const [open, setOpen] = useState(false);
  if (!/^https:\/\//.test(m.video || "")) return null;
  const id = /[?&]v=([\w-]{11})$/.exec(m.video)?.[1], now = watchNow(m);
  const label = now ? "Watch live" : m.home_score != null ? "Watch the game" : "Live stream", look = now ? "btn-main" : "btn-quiet";
  if (!id) return <a className={`${look} md-watch`} href={m.video} target="_blank" rel="noopener noreferrer">{label} on Facebook</a>;
  return (
    <>
      <button type="button" className={`${look} md-watch`} onClick={() => setOpen(true)}>{label}</button>
      {open && <VideoModal video={{ youtube_id: id, title: `${m.home_team} v ${m.away_team}`, what: label === "Watch the game" ? "The game" : "Live stream" }} onClose={() => setOpen(false)} />}
    </>
  );
}

/** One side of the score card: crest on a white tile and the name; a button when the team has a page. */
function HeroTeam({ name, logo, url, onOpen }) {
  const inner = (
    <>
      <span className="mh-crest"><TeamLogo src={logo} name={name} className="mh-logo" /></span>
      <span className="mh-tname">{name || "TBD"}</span>
    </>
  );
  return url && onOpen ? (
    <button type="button" className="mh-team" onClick={onOpen} aria-label={`Open ${name}`}>{inner}</button>
  ) : (
    <span className="mh-team">{inner}</span>
  );
}

/** Goals and cards merged into one list ordered by minute (no-minute last). */
function buildEvents(scorers, cards) {
  const ev = [
    ...(scorers || []).map((s) => ({ kind: "goal", team: s.team, player: s.player_name, id: s.player_id, minute: s.minute, how: s.how })),
    ...(cards || []).map((c) => ({ kind: c.card_type || "yellow", team: c.team, player: c.player_name, id: c.player_id, minute: c.minute })),
  ];
  return ev
    .map((e, i) => ({ ...e, i }))
    .sort((a, b) => (a.minute ?? 999) - (b.minute ?? 999) || a.i - b.i);
}

/** A goal or card on its team's side; the name opens the player's page when there is one. */
function EventRow({ e, onOpenPlayer }) {
  const what = e.kind === "goal" ? "Goal" : CARD_NAME[e.kind] || "Card";
  const label = (
    <span className="md-ev-text">
      <span className="md-ev-icon" aria-hidden="true"><i className={e.kind === "goal" ? "md-ball" : `md-cardmark md-cardmark-${CARD_NAME[e.kind] ? e.kind : "yellow"}`} /></span>
      {e.player ? <span className="sr-only">{what}: </span> : what}
      {e.id && onOpenPlayer ? <button type="button" className="md-ev-name" onClick={() => onOpenPlayer(e.id)}>{e.player}</button> : e.player}
      {(e.minute != null || /^P[CS]$/.test(e.how || "")) && <span className="md-ev-min"> {[e.minute != null && `${e.minute}'`, /^P[CS]$/.test(e.how || "") && `(${e.how})`].filter(Boolean).join(" ")}</span>}
    </span>
  );
  return (
    <div className="md-ev-row">
      <div className="md-ev-side md-ev-home">{e.team === "home" ? label : null}</div>
      <div className="md-ev-side md-ev-away">{e.team === "away" ? label : null}</div>
    </div>
  );
}

export default function MatchDetail({ matchUrl, onBack, onOpenTeam, onOpenPlayer, onOpenVersus }) {
  // A finished match this phone has opened before shows at once (see api.js "last good answer").
  const [data, setData] = useState(() => peekMatchDetail(matchUrl));
  const [loading, setLoading] = useState(() => !peekMatchDetail(matchUrl));

  useEffect(() => {
    const kept = peekMatchDetail(matchUrl);
    setData(kept);
    setLoading(!kept);
    let alive = true;
    getMatchDetail(matchUrl)
      .then((d) => alive && setData(d))
      .catch(() => alive && setData((prev) => (prev && !prev.error ? prev : { error: "Could not load match detail" })))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [matchUrl]);

  // While the game is on, or about to start, the page keeps itself up to date.
  const on = Boolean(data?.is_live), soon = !on && about(data);
  useEffect(() => {
    if (!on && !soon) return undefined;
    let alive = true;
    const look = () => { if (document.visibilityState === "visible") getMatchDetail(matchUrl).then((d) => { if (alive) setData(d); }).catch(() => {}); };
    const iv = setInterval(look, on ? 15000 : 45000);
    document.addEventListener("visibilitychange", look);
    return () => { alive = false; clearInterval(iv); document.removeEventListener("visibilitychange", look); };
  }, [matchUrl, on, soon]);
  const openPage = useContext(OpenPageContext);
  const named = (data?.scorers || []).filter((s) => s.player_name).length;

  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>

      {loading ? (
        <LoadingState message="Loading match detail..." />
      ) : data?.error ? (
        <ErrorState title="Could not load match" message={data.error} />
      ) : (
        <>
          {/* The score card: dark, like the home and Cups cards. */}
          <div className={`mh ${data.is_live ? "mh-is-live" : ""}`}>
            <div className="mh-kicker">
              <span className="mh-league">{data.league || data.league_short || "Match"}</span>
              <span className={`mh-state ${data.is_live ? "mh-state-live" : ""}`}>
                {data.is_live ? <><span className="mh-dot" aria-hidden="true" />{clockText(data.clock) || "Live"}</> : stateWords(data)}
              </span>
            </div>
            {roundOf(data) && <div className="mh-matchday">{roundOf(data)}</div>}
            {shootout(data) && <div className="mh-matchday">{shootout(data)}</div>}
            {data.status_info && <div className="mh-matchday">{[statusLine(data), !isWalkover(data.status_info) && data.status_info.reason, data.status_info.note].filter(Boolean).join(" ")}</div>}
            <div className="mh-board">
              <HeroTeam name={data.home_team} logo={data.home_logo_url} url={data.home_team_url}
                onOpen={() => onOpenTeam(data.home_team_url, data.home_team, data.playoff ? "" : data.league_short)} />
              <div className="mh-score" aria-label={data.home_score != null ? `${data.home_score} to ${data.away_score}` : "Not played yet"}>
                {data.home_score != null ? (
                  <>{data.home_score}<i>–</i>{data.away_score}</>
                ) : (
                  <span className="mh-ko">{kickoff(data.date) || "VS"}<small>{kickoff(data.date) ? "Kick-off" : ""}</small></span>
                )}
              </div>
              <HeroTeam name={data.away_team} logo={data.away_logo_url} url={data.away_team_url}
                onOpen={() => onOpenTeam(data.away_team_url, data.away_team, data.playoff ? "" : data.league_short)} />
            </div>
            {(data.date || data.venue) && (
              <div className="mh-meta">
                {data.date && <span><CalIcon />{data.home_score == null ? friendlyDate(data.date).split(" · ")[0] : friendlyDate(data.date)}</span>}
                {data.venue && <span><PinIcon />{data.venue}</span>}
              </div>
            )}
          </div>

          {data.source === "ground" && <p className="md-ground">Entered live at the ground.{!data.playoff && " Official once KHU publishes it."}</p>}
          <Watch m={data} />
          {(data.is_live || stateOf(data) === "Upcoming") && <MatchActions match={{ ...data, match_url: matchUrl }} main={!watchNow(data)} />}
          <MatchWeather weather={data.weather} date={data.date} />
          {data.home_score == null && canPredict([{ ...data, match_url: matchUrl }]) && <PredictLink at={matchUrl}>Predict the score</PredictLink>}
          {data.votes && <FanVote votes={data.votes} home={data.home_team} away={data.away_team} won={data.is_live ? "" : winnerOf(data) || winner(data.home_score, data.away_score)} />}

          {buildEvents(data.scorers, data.cards).length > 0 && (
            <div className="md-events md-card">
              <div className="md-events-title">Match events</div>
              {buildEvents(data.scorers, data.cards).map((e) => <EventRow key={e.i} e={e} onOpenPlayer={onOpenPlayer} />)}
              {!data.is_live && named < data.home_score + data.away_score && <p className="md-events-note">{named || "None"} of the {data.home_score + data.away_score} goals {named === 1 ? "is" : "are"} named{data.scorers_from === "khu" ? " on KHU's match sheet" : ""}.</p>}
            </div>
          )}

          {data.playoff && openPage && <button type="button" className="btn-quiet md-watch" onClick={() => openPage({ type: "bracket" })}>All play-off games</button>}
          {stateOf(data) === "Upcoming" && !data.is_live && <MatchPreview a={data.home_team} b={data.away_team} league={data.league_short || ""} onOpenPlayer={onOpenPlayer} />}

          {data.home_team && data.away_team && (
            <HeadToHead
              a={data.home_team}
              b={data.away_team}
              league={data.league_short || ""}
              before={isoDay(data.date)}
              aLogo={data.home_logo_url}
              bLogo={data.away_logo_url}
              limit={5}
              onOpenVersus={onOpenVersus}
            />
          )}

          {data.home_score != null && data.away_score != null && (
            <div className="match-share-row mh-share">
              <ShareButton
                label="Share result"
                onShare={async () => {
                  const canvas = await renderMatchCard({
                    ...data,
                    state: data.is_live ? "LIVE" : data.state || "FT",
                    home_logo: teamLogoUrl(data.home_logo_url),
                    away_logo: teamLogoUrl(data.away_logo_url),
                  });
                  return shareCanvas(
                    canvas,
                    `${slug(data.home_team)}-vs-${slug(data.away_team)}.png`,
                    shareText(`${data.home_team} ${data.home_score}-${data.away_score} ${data.away_team}${data.league ? " · " + data.league : ""}`)
                  );
                }}
              />
            </div>
          )}
        </>
      )}
    </div>
  );
}
