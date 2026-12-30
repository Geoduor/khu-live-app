import { useState } from "react";
import { fits, fold } from "../utils/search";
import { PlayerAvatar } from "./PlayerProfile";
import Sheet from "./Sheet";
import TeamLogo from "./TeamLogo";

const keyOf = (p) => p.id || p.name.toLowerCase();

/**
 * A sheet over the page to choose a player from, by a tap or by typing; a name that no list has can be used as typed,
 * unless `listed`. groups: [[title, players]], others: found by typing only; a player: {id, name, sub, photo}, and where a
 * game asks for it {crest, words: what he is found by, value: at the end of the line, off: he cannot be chosen}. label(p): what stands under
 * the name instead of `sub`. children: what stands above the search.
 */
export default function PlayerSheet({ title, label, groups, others = [], none, onPick, onClose, listed = false, children }) {
  const [text, setText] = useState("");
  const typed = fold(text).split(" ").filter(Boolean), wanted = text.trim().replace(/\s+/g, " ");
  const looking = typed.join("").length > 1, ask = listed ? "Find a player" : "Find a player, or type a name";
  const found = (list) => list.map((p) => [fits(typed, p.words || p.name), p]).filter(([n]) => n).sort((a, b) => b[0] - a[0]).map(([, p]) => p).slice(0, 20);
  const shown = looking ? [...groups, ["Other players", others]].map(([name, list]) => [name, found(list)]).filter(([, list]) => list.length) : groups;
  const known = shown.some(([, list]) => list.some((p) => fold(p.name) === fold(wanted)));
  return (
    <Sheet title={title} onClose={onClose}>
      {children}
      <input className="onboarding-search" type="search" enterKeyHint="done" maxLength={40} placeholder={ask} aria-label={ask} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="el-list">
        {shown.map(([name, list]) => (
          <section key={name} aria-label={name}>
            <h4>{name}</h4>
            <ul className="st-list">
              {list.map((p) => (
                <li key={keyOf(p)}>
                  <button type="button" className="st-row" disabled={p.off} onClick={() => onPick(p)}>
                    {p.crest !== undefined && !p.photo ? <TeamLogo src={p.crest} name={p.sub} className="fa-crest" /> : <PlayerAvatar id={p.id} name={p.name} hasPhoto={p.photo} size={32} />}
                    <span className="st-who"><b>{p.name}</b><small>{label?.(p) || p.sub}</small></span>
                    {p.value && <span className="st-value"><b>{p.value}</b>{p.more && <small>{p.more}</small>}</span>}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
        {looking && !known && !listed && wanted.length > 1 && <button type="button" className="btn-quiet el-typed" onClick={() => onPick({ id: "", name: wanted })}>Use &ldquo;{wanted}&rdquo;</button>}
        {!shown.length && (!looking || listed) && <p className="rv-note">{looking ? "No player with this name here." : none}</p>}
      </div>
    </Sheet>
  );
}
