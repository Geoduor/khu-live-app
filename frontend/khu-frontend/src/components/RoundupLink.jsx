import { useEffect, useState } from "react";
import { getLatestRoundup } from "../api";

/** The headline without "Kenya hockey round-up, <dates>: ", which the kicker already says. */
export function shortHeadline(title) {
  const t = String(title || "");
  return /^Kenya hockey round-up\b/i.test(t) && t.includes(": ") ? t.slice(t.indexOf(": ") + 2) : t;
}

/** "Weekend round-up" link on the home screen: the newest published article at /news/…. */
export default function RoundupLink() {
  const [item, setItem] = useState(null);
  useEffect(() => {
    let alive = true;
    getLatestRoundup()
      .then((d) => { if (alive && d && /^\/news\/[a-z0-9-]{1,90}$/.test(d.url || "")) setItem(d); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);
  if (!item) return null;
  return (
    <a className="roundup-link" href={item.url}>
      <span className="roundup-kicker">Weekend round-up{item.days ? ` · ${item.days.replace(/\s\d{4}$/, "")}` : ""}</span>
      <span className="roundup-title">{shortHeadline(item.title)}</span>
      <span className="roundup-go" aria-hidden="true">Read ›</span>
    </a>
  );
}
