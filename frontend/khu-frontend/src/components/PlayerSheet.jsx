import { useEffect, useRef, useState } from "react";
import { fits, fold } from "../utils/search";
import { PlayerAvatar } from "./PlayerProfile";

const keyOf = (p) => p.id || p.name.toLowerCase();

/**
 * A sheet over the page to choose a player from, by a tap or by typing; a name that no list has can be used as typed.
 * groups: [[title, players]], others: found by typing only; a player: {id, name, sub, photo}. label(p): what stands under
 * the name instead of `sub`. children: what stands above the search. Closes with Escape and by a tap beside it.
 */
export default function PlayerSheet({ title, label, groups, others = [], none, onPick, onClose, children }) {
  const [text, setText] = useState("");
  const box = useRef(null), close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement, onKey = (e) => { if (e.key === "Escape") close.current(); };
    box.current?.focus();
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); before?.focus?.(); };
  }, []);
  const typed = fold(text).split(" ").filter(Boolean), wanted = text.trim().replace(/\s+/g, " ");
  const looking = typed.join("").length > 1;
  const found = (list) => list.map((p) => [fits(typed, p.name), p]).filter(([n]) => n).sort((a, b) => b[0] - a[0]).map(([, p]) => p).slice(0, 20);
  const shown = looking ? [...groups, ["Other players", others]].map(([name, list]) => [name, found(list)]).filter(([, list]) => list.length) : groups;
  const known = shown.some(([, list]) => list.some((p) => fold(p.name) === fold(wanted)));
  return (
    <div className="el-over" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="el-sheet" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={box}>
        <div className="el-head"><h3>{title}</h3><button type="button" className="el-close" onClick={onClose}>Close</button></div>
        {children}
        <input className="onboarding-search" type="search" enterKeyHint="done" maxLength={40} placeholder="Find a player, or type a name" aria-label="Find a player, or type a name" value={text} onChange={(e) => setText(e.target.value)} />
        <div className="el-list">
          {shown.map(([name, list]) => (
            <section key={name} aria-label={name}>
              <h4>{name}</h4>
              <ul className="st-list">
                {list.map((p) => (
                  <li key={keyOf(p)}>
                    <button type="button" className="st-row" onClick={() => onPick(p)}>
                      <PlayerAvatar id={p.id} name={p.name} hasPhoto={p.photo} size={32} />
                      <span className="st-who"><b>{p.name}</b><small>{label?.(p) || p.sub}</small></span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {looking && !known && wanted.length > 1 && <button type="button" className="btn-quiet el-typed" onClick={() => onPick({ id: "", name: wanted })}>Use &ldquo;{wanted}&rdquo;</button>}
          {!looking && !shown.length && <p className="rv-note">{none}</p>}
        </div>
      </div>
    </div>
  );
}
