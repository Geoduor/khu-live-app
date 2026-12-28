import { useContext, useState } from "react";
import { apiLink } from "../api";
import { isIOSDevice } from "../hooks/useInstallPrompt";
import { FollowContext } from "../utils/navContext";
import { BellIcon, CalendarIcon, RouteIcon } from "./HeaderIcons";

/**
 * For a match that is still to come or on now: alerts about it, the match in the phone's calendar, and the way to the
 * ground. iPhones and Macs take a calendar file, everybody else Google Calendar (both from /api/match).
 */
export default function MatchActions({ match }) {
  const follow = useContext(FollowContext);
  const [busy, setBusy] = useState(false);
  const { match_url: url, calendar, ground } = match;
  const on = Boolean(url && follow?.matches[url]);
  const alertMe = async () => {
    follow.toggle("matches", url, { home: match.home_team, away: match.away_team, date: match.date, league: match.league_short || "" });
    if (on || follow.alerts.on) return;
    setBusy(true); // the phone asks for permission now
    const ok = await follow.alerts.turnOn();
    setBusy(false);
    if (!ok) follow.open(); // blocked, or not possible here: that page says what to do
  };
  const canFollow = Boolean(follow && url);
  if (!canFollow && !calendar && !ground) return null;
  return (
    <div className="ma">
      {canFollow && <button type="button" className={on ? "on" : ""} aria-pressed={on} disabled={busy} onClick={alertMe}><BellIcon />{on ? "Following" : "Alert me"}</button>}
      {calendar && <a href={isIOSDevice() ? apiLink(calendar.file) : calendar.google} target="_blank" rel="noopener noreferrer"><CalendarIcon />Calendar</a>}
      {ground && <a href={ground.url} target="_blank" rel="noopener noreferrer"><RouteIcon />{ground.sure ? "Directions" : "Find on map"}</a>}
    </div>
  );
}
