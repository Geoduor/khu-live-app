import { useContext, useState } from "react";
import { apiLink } from "../api";
import { isIOSDevice } from "../hooks/useInstallPrompt";
import { FollowContext } from "../utils/navContext";
import { BellIcon, CalendarIcon, RouteIcon } from "./HeaderIcons";

/**
 * Follows a match (kind "matches") or a country (kind "nations"), and turns this phone's alerts on when they are off.
 * The one main button of its page until it has been tapped, or while there is nothing to be told about (main={false}).
 */
export function AlertButton({ kind, id, info, main = true }) {
  const follow = useContext(FollowContext);
  const [busy, setBusy] = useState(false);
  if (!follow || !id) return null;
  const on = Boolean(follow[kind][id]);
  const alertMe = async () => {
    follow.toggle(kind, id, info);
    if (on || follow.alerts.on) return;
    setBusy(true); // the phone asks for permission now
    const ok = await follow.alerts.turnOn();
    setBusy(false);
    if (!ok) follow.open(); // blocked, or not possible here: that page says what to do
  };
  return <button type="button" className={`ma-main ${on ? "on" : main ? "" : "ma-later"}`} aria-pressed={on} disabled={busy} onClick={alertMe}><BellIcon />{on ? "Following" : "Alert me"}</button>;
}

/** The way to a ground on the map (match_plan.ground on the server). */
export function GroundLink({ ground }) {
  return ground ? <a href={ground.url} target="_blank" rel="noopener noreferrer"><RouteIcon />{ground.sure ? "Directions" : "Find on map"}</a> : null;
}

/**
 * For a match that is still to come or on now: alerts about it, the match in the phone's calendar, and the way to the
 * ground. iPhones and Macs take a calendar file, everybody else Google Calendar (both from /api/match).
 */
export default function MatchActions({ match, main = true }) {
  const follow = useContext(FollowContext);
  const { match_url: url, calendar, ground } = match;
  if (!(follow && url) && !calendar && !ground) return null;
  return (
    <div className="ma">
      <AlertButton kind="matches" id={url} info={{ home: match.home_team, away: match.away_team, date: match.date, league: match.league_short || "" }} main={main} />
      {(calendar || ground) && (
        <div className="ma-more">
          {calendar && <a href={isIOSDevice() ? apiLink(calendar.file) : calendar.google} target="_blank" rel="noopener noreferrer"><CalendarIcon />Calendar</a>}
          <GroundLink ground={ground} />
        </div>
      )}
    </div>
  );
}
