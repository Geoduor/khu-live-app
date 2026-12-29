import { useEffect, useRef } from "react";

const TIERS = { P: "Premier", S: "Super", N: "National" }, ZONES = { EZ: "Eastern", CZ: "Central", WZ: "Western", SZ: "Southern" };
/** KHU's code spelled out ("PLM": "Premier Men"), for a saved copy that came without the league's name. */
function spelledOut(code) {
  const m = /^([PSN])L([MW])(?:-(\w+))?$/.exec(code || "");
  return !m ? code : ZONES[m[3]] ? `National · ${ZONES[m[3]]}` : `${TIERS[m[1]]} ${m[2] === "M" ? "Men" : "Women"}`;
}

/** League name on a button: "Premier Men", "Super Women", "National · Central", "National · Pool A". Fans never see the code. */
export function pillLabel(name, short) {
  const n = String(name || "");
  const part = /—\s*(.+?)(?:\s+Zone)?$/i.exec(n);
  if (part) return `${n.split(/\s+/)[0]} · ${part[1]}`;
  const m = /^([A-Za-z]+)\s+League\s+(Men|Women)\b/i.exec(n);
  if (m) return `${m[1]} ${m[2]}`;
  return spelledOut(short) || n;
}

/** The same on a small card, where a zone says enough: "Eastern Zone". */
export const cardLabel = (name, short) => (/—\s*(.+ Zone)$/i.exec(String(name || "")) || [])[1] || pillLabel(name, short);

/**
 * The row of league buttons, the same on every page that lists leagues. leagues: [{id, name, short}]; `all` adds an
 * "All" button (id ""). The chosen one is scrolled into view, so it is never hidden past the edge of a phone.
 */
export default function LeaguePills({ leagues, value, onChange, all = false }) {
  const row = useRef(null);
  useEffect(() => {
    const el = row.current;
    const on = el && el.querySelector(".on");
    if (on) el.scrollLeft = on.offsetLeft - (el.clientWidth - on.offsetWidth) / 2;
  }, [value, leagues.length]);
  const list = all ? [{ id: "", name: "All leagues", short: "All" }, ...leagues] : leagues;
  return (
    <div className="lt-pills" role="tablist" aria-label="League" ref={row}>
      {list.map((l) => (
        <button key={l.id} type="button" role="tab" aria-selected={value === l.id} title={l.name}
          className={`lt-pill ${value === l.id ? "on" : ""}`} onClick={() => onChange(l.id)}>
          {l.id ? pillLabel(l.name, l.short) : "All"}
        </button>
      ))}
    </div>
  );
}
