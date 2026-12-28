import React, { useState, useEffect } from "react";
import TournamentsView from "./TournamentsView";
import Champions from "./Champions";
import KenyaView from "./KenyaView";
import { trackView } from "../utils/track";

const MODES = [["cups", "Tournaments"], ["kenya", "Kenya"], ["seasons", "Champions"]];
const CLOSED = { tid: null, cat: null, view: null };

/** The Cups tab: tournaments, Kenya's national teams, and the league champions of every season. */
export default function CupsTab({ place, onPlace, onOpenSeason, onOpenPlayer, onOpenTeam }) {
  // Where we are is owned by App (so it can be kept in the address); fall back to local state if used alone.
  const [own, setOwn] = useState({ mode: "cups", ...CLOSED });
  const cur = place || own;
  const set = onPlace || setOwn;
  const mode = MODES.some(([m]) => m === cur.mode) ? cur.mode : "cups";
  useEffect(() => { trackView(mode); }, [mode]);
  const openTournament = (tid, cat) => { set({ mode: "cups", tid, cat: cat || null, view: null }); window.scrollTo(0, 0); };
  return (
    <div>
      <div className="seg" role="group" aria-label="Cups" style={{ paddingTop: 4 }}>
        {MODES.map(([m, label]) => <button key={m} className={mode === m ? "active" : ""} aria-pressed={mode === m} onClick={() => set({ mode: m, ...CLOSED })}>{label}</button>)}
      </div>
      {mode === "kenya" ? (
        <KenyaView place={cur} onPlace={(p) => set({ ...CLOSED, mode: "kenya", ...p })} onOpenPlayer={onOpenPlayer} onOpenTeam={onOpenTeam} onOpenTournament={openTournament} />
      ) : mode === "cups" ? (
        <TournamentsView
          selectedId={cur.tid}
          onSelect={(tid) => set({ ...CLOSED, mode: "cups", tid })}
          detailPlace={{ cat: cur.cat, view: cur.view }}
          onDetailPlace={(p) => set({ ...cur, mode: "cups", ...p })}
          onOpenKenya={(cat, tid) => { set({ mode: "kenya", cat, tid, view: null }); window.scrollTo(0, 0); }}
        />
      ) : <div className="section"><div className="sec-head"><span className="sec-title">League champions</span></div><Champions onOpenSeason={onOpenSeason} /></div>}
    </div>
  );
}
