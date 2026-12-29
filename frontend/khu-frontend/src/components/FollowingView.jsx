import { useContext, useEffect, useMemo, useState } from "react";
import { getAllStandings, peekAllStandings } from "../api";
import { isIOSDevice, isStandaloneAlready } from "../hooks/useInstallPrompt";
import { friendlyDate } from "../utils/khuDate";
import { KENYA } from "../utils/kenya";
import { FollowContext } from "../utils/navContext";
import Flag from "./Flag";
import FollowStar from "./FollowStar";
import { pillLabel } from "./LeaguePills";
import { PlayerAvatar } from "./PlayerProfile";
import TeamLogo from "./TeamLogo";
import TopicSwitch, { KINDS, KindSwitch, TOPICS } from "./TopicSwitch";

/** Why this phone cannot get alerts, and what to do about it. "" when it can. */
function obstacle({ supported, permission }) {
  if (!supported) {
    return isIOSDevice() && !isStandaloneAlready()
      ? "On an iPhone, alerts work once KHU Live is on your Home Screen: tap Share, then Add to Home Screen, and open the app from there."
      : "This browser cannot show alerts. Open khulive.co.ke in Chrome.";
  }
  return permission === "denied" ? "Alerts are blocked for this app. Allow notifications for khulive.co.ke in your browser's site settings, then come back here." : "";
}

function Alerts({ follow, nothing }) {
  const { alerts, off, only } = follow, silent = KINDS.every(([kind]) => off[kind] || kind === "scorer");
  const [failed, setFailed] = useState("");
  const problem = obstacle(alerts);
  const flip = async () => {
    setFailed("");
    if (alerts.on) await alerts.turnOff();
    else if (!(await alerts.turnOn())) setFailed("Alerts could not be turned on. Check your internet connection and try again.");
  };
  return (
    <section className="mr-lg fo-alerts" aria-label="Alerts">
      <div className="fo-top">
        <div><b>Alerts</b><p>{alerts.on ? "On: they come even when the app is closed." : "Off"}</p></div>
        <button type="button" role="switch" className="fo-switch" aria-checked={alerts.on} aria-label="Alerts" disabled={alerts.busy || Boolean(problem && !alerts.on)} onClick={flip}><i /></button>
      </div>
      {!alerts.on && problem && <p className="fo-note">{problem}</p>}
      {!alerts.on && failed && !problem && <p className="fo-note" role="alert">{failed}</p>}
      {!alerts.on && <ul>
        <li><b>Your clubs and matches, and Kenya:</b> 30 minutes before, the start, every goal and full time.</li>
        <li><b>Your players:</b> their goals, when KHU names the scorers of the game.</li>
      </ul>}
      {alerts.on && !nothing && silent && <p className="fo-note">Everything about your clubs and matches is switched off below, so you hear nothing about them.</p>}
      {alerts.on && nothing && (only || off.live
        ? <p className="fo-note">You follow nothing now, so no alerts about games come. <button type="button" className="link-btn" onClick={follow.hearAll}>Tell me when any match goes live</button></p>
        : <p className="fo-note">You follow nothing yet, so you hear when any match goes live. Follow a club to hear about that one only.</p>)}
    </section>
  );
}

function Kinds() {
  return (
    <section className="mr-lg st-card" aria-label="Game alerts">
      <div className="mr-lgh st-head"><b>Game alerts</b><small>Of your clubs, matches and Kenya</small></div>
      {KINDS.map(([kind, title, sub]) => <KindSwitch key={kind} kind={kind} title={title} sub={sub} />)}
    </section>
  );
}

function News() {
  return (
    <section className="mr-lg st-card" aria-label="News alerts">
      <div className="mr-lgh st-head"><b>News alerts</b><small>A few a week, never at night</small></div>
      {TOPICS.map(([topic, title, sub]) => <TopicSwitch key={topic} topic={topic} title={title} sub={sub} />)}
    </section>
  );
}

function List({ title, rows, empty, action }) {
  return (
    <section className="mr-lg st-card" aria-label={title}>
      <div className="mr-lgh st-head"><b>{title}</b>{action}</div>
      {rows.length ? (
        <ul className="st-list">
          {rows.map((r) => (
            <li key={r.key} className="fo-row">
              <button type="button" className="st-row" onClick={r.onOpen}>{r.icon}<span className="st-who"><b>{r.name}</b>{r.sub && <small>{r.sub}</small>}</span></button>
              <FollowStar on={r.on} name={r.name} onToggle={r.onToggle} />
            </li>
          ))}
        </ul>
      ) : <p className="st-empty">{empty}</p>}
    </section>
  );
}

/**
 * Everything this phone follows, and its alerts: the page behind the bell. What was on the list when the page opened
 * stays on it with an empty star after one tap, so a slip of the finger is put right with another.
 */
export default function FollowingView({ teams, onAddTeams, onSearch, onOpenTeam, onOpenPlayer, onOpenMatch, onOpenKenya, onBack }) {
  const follow = useContext(FollowContext);
  const [before] = useState(() => ({ teams: Object.fromEntries(teams.map((t) => [t.team_url, t.team_name])), players: follow.players, matches: follow.matches }));
  const now = { teams: Object.fromEntries(teams.map((t) => [t.team_url, t.team_name])), players: follow.players, matches: follow.matches };
  const rows = (kind, show) => Object.entries({ ...before[kind], ...now[kind] }).map(([key, info]) => ({ key, on: key in now[kind], onToggle: () => follow.toggle(kind, key, info), ...show(key, info) }));
  const [tables, setTables] = useState(() => peekAllStandings()); // for the badges and leagues of the clubs
  useEffect(() => {
    let alive = true;
    if (teams.length) getAllStandings().then((d) => alive && setTables(d)).catch(() => {});
    return () => { alive = false; };
  }, [teams.length]);
  const club = useMemo(() => {
    const all = Object.values(tables?.standings || {}).flatMap((b) => (b.standings || []).map((r) => ({ ...r, short: b.short, league: b.league })));
    return (key, name) => all.find((r) => (r.team_url || r.team) === key) || all.find((r) => r.team === name) || {};
  }, [tables]);
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h1 className="sec-title">Following</h1></div>
      <Alerts follow={follow} nothing={!teams.length && ![follow.players, follow.matches, follow.nations].some((x) => Object.keys(x).length)} />
      {follow.alerts.on && <Kinds />}
      <News />
      <List title="Clubs" empty="Follow a club to see its games first."
        action={<button type="button" className="find-clear" onClick={onAddTeams}>Add clubs</button>}
        rows={rows("teams", (key, name) => {
          const c = club(key, name);
          return { name, sub: c.league || "", icon: <TeamLogo src={c.team_logo_url} name={name} className="st-logo" />, onOpen: () => onOpenTeam(key, name, c.short || "") };
        })} />
      <List title="National teams" rows={[{
        key: KENYA, name: KENYA, sub: "Men and women, senior, under 21 and under 18", icon: <Flag name={KENYA} />, onOpen: onOpenKenya,
        on: KENYA in follow.nations, onToggle: () => follow.toggle("nations", KENYA, KENYA),
      }]} />
      <List title="Players" empty="Open a player and tap the star."
        action={<button type="button" className="find-clear" onClick={onSearch}>Find a player</button>}
        rows={rows("players", (id, p) => ({ name: p.name, sub: p.team, icon: <PlayerAvatar id={id} name={p.name} hasPhoto={p.photo} size={28} />, onOpen: () => onOpenPlayer(id) }))} />
      <List title="Matches" empty="Open a match that is still to come and tap Alert me."
        rows={rows("matches", (url, m) => ({ name: `${m.home} v ${m.away}`, sub: [friendlyDate(m.date).replace(" · ", ", "), pillLabel("", m.league)].filter(Boolean).join(", "), onOpen: () => onOpenMatch(url) }))} />
    </div>
  );
}
