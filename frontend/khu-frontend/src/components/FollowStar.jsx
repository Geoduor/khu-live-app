/** The round star that follows a club or a player. */
export default function FollowStar({ on, name, onToggle }) {
  const label = on ? `Stop following ${name}` : `Follow ${name}`;
  return <button type="button" className={`tp-fav ${on ? "active" : ""}`} onClick={onToggle} aria-pressed={on} aria-label={label} title={label}>{on ? "★" : "☆"}</button>;
}
