import { useContext } from "react";
import { OpenPageContext, OpenVersusContext } from "../utils/navContext";
import { teamKey } from "../hooks/useFavorites";
import { pillLabel } from "./LeaguePills";
import TeamLogo from "./TeamLogo";
import { clockParts } from "../utils/clock";
import { parseKhuDate, dayHeading, kickoff } from "../utils/khuDate";

/**
 * MatchRows: the Fixtures and Results lists (and the past-matches archive).
 * One compact row per match, grouped by day and then by league, so a phone
 * shows about nine matches at a time instead of three tall cards. Tapping a
 * row opens the match page, or the two teams' head-to-head when KHU has no
 * page for it. Sharing lives on the match page.
 */

/** The mark beside a match that did not go as planned; the line under it says the rest (statusLine). */
const STATUS_SHORT = {
  postponed: "PPD", rescheduled: "MOVED", suspended: "STOP", abandoned: "ABD", cancelled: "OFF", awarded: "AWD",
};
const STATUS_WORD = {
  postponed: "postponed", rescheduled: "moved", suspended: "suspended", abandoned: "abandoned",
  cancelled: "cancelled", awarded: "awarded",
};

/** "Semi-final" out of KHU's own label of a game. Its other labels ("PLM Match Sheets 2023 ssn") say nothing to a fan. */
export const roundOf = (m) => (/^(quarter|semi)?-?final$|^third place$/i.test(m.matchday || "") ? m.matchday : "");

/** 5–0 to one side by decision, whatever happened on the pitch. */
export const isWalkover = (info) => Boolean(info && info.status === "awarded" && info.reason === "Walkover");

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
      if (isWalkover(i)) return `Walkover: ${{ home: match.home_team, away: match.away_team }[winnerOf(match)] || "one side"} were given the win.`;
      return "The result was awarded by the organisers.";
    default:
      return "";
  }
}

/** "James Otieno 12', 45' · Mary Achieng 30'" (a brace shows once, with both minutes). */
export function formatScorers(scorers) {
  if (!scorers || scorers.length === 0) return "";
  const byPlayer = new Map();
  scorers.filter((s) => s.player_name).forEach((s) => { // at the ground a goal can come before the name
    const key = `${s.team}|${s.player_name}`;
    if (!byPlayer.has(key)) byPlayer.set(key, { name: s.player_name, minutes: [] });
    if (s.minute != null) byPlayer.get(key).minutes.push(s.minute);
  });
  return Array.from(byPlayer.values())
    .map((p) => (p.minutes.length ? `${p.name} ${p.minutes.sort((a, b) => a - b).map((m) => `${m}'`).join(", ")}` : p.name))
    .join(" · ");
}

/** NS / LIVE / FT, the way the old cards worked it out: a notice (other than "awarded") means no live state or score. */
function stateOf(m) {
  const info = m.status_info;
  if (info && info.status !== "awarded") return "NS";
  return m.state || (m.home_score != null ? "FT" : "NS");
}

/** The score to show, if any: [home, away] or null. */
function scoreOf(m, state) {
  const info = m.status_info;
  if (info && (info.status === "suspended" || info.status === "abandoned") && info.home_score != null && info.away_score != null) {
    return [info.home_score, info.away_score];
  }
  if ((state === "FT" || state === "LIVE") && m.home_score != null && m.away_score != null) return [m.home_score, m.away_score];
  return null;
}

/** "home" or "away", by goals or by the shoot-out; "" for a draw and for a game without a score. */
export function winnerOf(m) {
  for (const [h, a] of [[m.home_score, m.away_score], [m.home_so, m.away_so]]) {
    if (h == null || a == null) return "";
    if (h !== a) return h > a ? "home" : "away";
  }
  return "";
}

/** "Pirates won 3-2 on shoot-outs"; while one is on, "Shoot-out 2–1". */
export const shootout = (m) => m.score_note || (m.home_so != null && m.away_so != null ? `Shoot-out ${m.home_so}–${m.away_so}` : "");

/** A play-off game between places ("2nd, Eastern Zone"): it has no page of its own yet, so the play-offs open. */
export const placesOnly = (m) => Boolean(m.playoff && !m.match_url);

function sortMatches(matches, newestFirst) {
  return [...matches].sort((a, b) => {
    const da = parseKhuDate(a.date);
    const db = parseKhuDate(b.date);
    if (!da && !db) return 0;
    if (!da) return 1; // undated last
    if (!db) return -1;
    if (da - db !== 0) return newestFirst ? db - da : da - db;
    return String(a.league || "").localeCompare(String(b.league || "")); // same time: keep a league together
  });
}

/** [{ day, date, leagues: [{ code, name, matches }] }] in list order. */
export function groupMatches(matches, newestFirst = false) {
  const days = [];
  for (const m of sortMatches(matches, newestFirst)) {
    const d = parseKhuDate(m.date);
    const key = d ? `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}` : "tbc";
    let day = days[days.length - 1];
    if (!day || day.key !== key) {
      day = { key, date: d, leagues: [] };
      days.push(day);
    }
    const code = m.league_short || "";
    let lg = day.leagues.find((l) => l.code === code && l.name === (m.league || ""));
    if (!lg) {
      lg = { code, name: m.league || "", matches: [] };
      day.leagues.push(lg);
    }
    lg.matches.push(m);
  }
  return days;
}

function MatchRow({ m, onOpenMatch, openVersus, openPage, isFavorite }) {
  const info = m.status_info || null;
  const state = stateOf(m);
  const score = scoreOf(m, state);
  const off = info && info.status !== "awarded";
  const finished = state === "FT" && score && !off;
  const hw = finished && winnerOf(m) === "home";
  const aw = finished && winnerOf(m) === "away";

  const canMatch = Boolean(m.match_url && onOpenMatch);
  const canVersus = !canMatch && !m.playoff && Boolean(openVersus && m.home_team && m.away_team);
  const canBracket = Boolean(placesOnly(m) && openPage);
  const clickable = canMatch || canVersus || canBracket;
  const open = () => {
    if (canBracket) openPage({ type: "bracket" });
    else if (canMatch) onOpenMatch(m.match_url);
    else if (canVersus) openVersus({ a: m.home_team, b: m.away_team, league: m.league_short || "" });
  };

  let label;
  let kind;
  const [part, minute] = state === "LIVE" ? clockParts(m.clock) : [];
  if (off) { label = STATUS_SHORT[info.status] || info.status.toUpperCase().slice(0, 5); kind = "off"; }
  else if (state === "LIVE") { label = <><span className="mr-part"><span className="mr-dot" aria-hidden="true" />{part || "LIVE"}</span>{minute}</>; kind = "live"; }
  else if (state === "FT") { label = isWalkover(info) ? "W/O" : info && info.status === "awarded" ? "AWD" : "FT"; kind = "ft"; }
  else { label = kickoff(m.date) || "TBC"; kind = "time"; }

  const spoken = [
    score ? `${m.home_team} ${score[0]}, ${m.away_team} ${score[1]}` : `${m.home_team || "TBD"} against ${m.away_team || "TBD"}`,
    off ? STATUS_WORD[info.status] || info.status : state === "LIVE" ? ["live now", part, minute].filter(Boolean).join(" ") : isWalkover(info) ? "walkover" : state === "FT" ? "full time" : kickoff(m.date) || "time to be confirmed",
  ].join(", ");
  const goals = (side) => { const names = formatScorers((m.scorers || []).filter((s) => s.team === side)); return names && <div className="mr-goals">{names}</div>; };
  const round = [roundOf(m), shootout(m)].filter(Boolean).join(" · "); // "Semi-final · Multimedia University won 3-2 on shoot-outs"
  const fav = (side) => Boolean(isFavorite && isFavorite(teamKey(m[`${side}_team_url`], m[`${side}_team`])));

  return (
    <div
      className={`mr-row mr-${kind}${clickable ? " mr-tap" : ""}`}
      onClick={clickable ? open : undefined}
      {...(clickable ? {
        role: "button",
        tabIndex: 0,
        "aria-label": `${spoken}. ${canBracket ? "Open the play-offs" : canMatch ? "Open match details" : "Open head-to-head"}`,
        onKeyDown: (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); open(); } },
      } : {})}
    >
      <div className={`mr-st mr-st-${kind}`}>{label}</div>
      <div className="mr-teams">
        <div className={`mr-t${hw ? " w" : ""}${aw ? " l" : ""}`}>
          <TeamLogo src={m.home_logo_url} name={m.home_team} className="mr-logo" />
          <span className="mr-n">{m.home_team || "TBD"}</span>
          {fav("home") && <span className="mr-fav" title="You follow this team" aria-hidden="true">★</span>}
          {score && <b className="mr-s">{score[0]}</b>}
        </div>
        {goals("home")}
        <div className={`mr-t${aw ? " w" : ""}${hw ? " l" : ""}`}>
          <TeamLogo src={m.away_logo_url} name={m.away_team} className="mr-logo" />
          <span className="mr-n">{m.away_team || "TBD"}</span>
          {fav("away") && <span className="mr-fav" title="You follow this team" aria-hidden="true">★</span>}
          {score && <b className="mr-s">{score[1]}</b>}
        </div>
        {goals("away")}
        {info && (
          <div className={`mr-note mr-note-${info.status}`}>
            {statusLine(m)}{info.reason && !isWalkover(info) ? ` Reason: ${info.reason}` : ""}{info.note ? ` ${info.note}` : ""}
          </div>
        )}
        {state !== "FT" && !off && (m.venue || m.video) && <div className="mr-sub">{[state === "NS" && m.venue, m.video && "Live stream"].filter(Boolean).join(" · ")}</div>}
        {round && <div className="mr-sub">{round}</div>}
      </div>
    </div>
  );
}

const singular = (word) => (word.endsWith("ches") ? word.slice(0, -2) : word.slice(0, -1));

/** oneLeague: every match is from the league named above the list, so it is not repeated for each day.
 *  withYear: old games, so every day says its year. */
export default function MatchRows({ matches, onOpenMatch, isFavorite, newestFirst = false, unit = "matches", oneLeague = false, withYear = false }) {
  const openVersus = useContext(OpenVersusContext), openPage = useContext(OpenPageContext);
  const days = groupMatches(matches || [], newestFirst);
  return (
    <div className="mr">
      {days.map((day) => {
        const n = day.leagues.reduce((t, l) => t + l.matches.length, 0);
        const played = !day.date && day.leagues.every((l) => l.matches.every((m) => m.home_score != null));
        const heading = played ? "Dates not recorded" : dayHeading(day.date, new Date(), withYear);
        return (
          <section key={day.key} className="mr-dayblock" aria-label={heading}>
            <div className="mr-day">
              <h3>{heading}</h3>
              <small>{n} {n === 1 ? singular(unit) : unit}</small>
            </div>
            {day.leagues.map((lg) => (
              <div key={`${lg.code}|${lg.name}`} className="mr-lg">
                {!oneLeague && (lg.name || lg.code) && <div className="mr-lgh"><span className="mr-lname">{lg.name || pillLabel("", lg.code)}</span></div>}
                {lg.matches.map((m, i) => (
                  <MatchRow key={m.match_key || m.match_url || `${m.home_team}|${m.away_team}|${m.date}|${i}`} m={m}
                    onOpenMatch={onOpenMatch} openVersus={openVersus} openPage={openPage} isFavorite={isFavorite} />
                ))}
              </div>
            ))}
          </section>
        );
      })}
    </div>
  );
}
