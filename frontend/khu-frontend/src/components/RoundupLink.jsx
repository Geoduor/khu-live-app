import { useEffect, useState } from "react";
import { getLatestRoundup } from "../api";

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
    <div className="section" style={{ paddingBottom: 8 }}>
      <a className="roundup-link" href={item.url}>
        <span className="roundup-kicker">Weekend round-up{item.days ? ` · ${item.days}` : ""}</span>
        <span className="roundup-title">{item.title}</span>
        <span className="roundup-go" aria-hidden="true">Read →</span>
      </a>
    </div>
  );
}
