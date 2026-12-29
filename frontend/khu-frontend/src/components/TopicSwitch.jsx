import { useContext, useState } from "react";
import { FollowContext } from "../utils/navContext";

/** The news a phone can ask for (backend: news_push.py). */
export const TOPICS = [
  ["roundup", "Weekend round-up", "When it is out"],
  ["khu", "News from KHU", "New posts on KHU's website"],
  ["videos", "New highlights", "In the evening, when there are new videos"],
  ["moves", "Players at new clubs", "On Wednesdays, when KHU has listed some"],
  ["predict", "Games to predict", "The evening before a weekend with games"],
];

/** The alerts about games, each of which a phone can switch off (backend: matchday_push.py). */
export const KINDS = [
  ["kickoff", "Starting soon", "30 minutes before"],
  ["live", "Live now", "When a game starts"],
  ["goal", "Goals", "Every new score"],
  ["ft", "Full time", "The final score"],
  ["scorer", "Your players' goals", "When KHU names the scorers of the game"],
];

/** A row for one of them. It is there while the phone's alerts are on. */
export function KindSwitch({ kind, title, sub }) {
  const { alerts, off, tellKind } = useContext(FollowContext);
  return (
    <div className="fo-topic">
      <div><b>{title}</b><small>{sub}</small></div>
      <button type="button" role="switch" className="fo-switch" aria-checked={!off[kind]} aria-label={title} disabled={alerts.busy} onClick={() => tellKind(kind, Boolean(off[kind]))}><i /></button>
    </div>
  );
}

/**
 * A row that turns the alerts about one topic on and off, and the phone's alerts with them when they are still off.
 * alone: the only one on its page, so it is not there at all on a phone that cannot get alerts.
 */
export default function TopicSwitch({ topic, title, sub, alone = false }) {
  const follow = useContext(FollowContext), [failed, setFailed] = useState(false);
  if (!follow?.tellNews) return null;
  const { alerts, news, tellNews } = follow, blocked = !alerts.supported || alerts.permission === "denied", on = Boolean(news[topic] && alerts.on);
  if (alone && blocked) return null;
  const flip = async () => {
    setFailed(false);
    tellNews(topic, !on, !alerts.on);
    if (!on && !alerts.on && !(await alerts.turnOn())) { tellNews(topic, false); setFailed(true); }
  };
  return (
    <div className={`fo-topic${alone ? " mr-lg" : ""}`}>
      <div><b>{title}</b><small>{failed ? "Alerts could not be turned on. Check your internet connection and try again." : sub}</small></div>
      <button type="button" role="switch" className="fo-switch" aria-checked={on} aria-label={title} disabled={alerts.busy || (blocked && !on)} onClick={flip}><i /></button>
    </div>
  );
}
