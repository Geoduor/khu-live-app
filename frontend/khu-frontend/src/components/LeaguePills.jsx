import { useEffect, useRef } from "react";

/** League name on a button: "Premier Men", "Super Women", "National · Central", "National · Pool A" (or the code). */
export function pillLabel(name, short) {
  const n = String(name || "");
  const part = /—\s*(.+?)(?:\s+Zone)?$/i.exec(n);
  if (part) return `${n.split(/\s+/)[0]} · ${part[1]}`;
  const m = /^([A-Za-z]+)\s+League\s+(Men|Women)\b/i.exec(n);
  if (m) return `${m[1]} ${m[2]}`;
  return short || n;
}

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
