import React, { useState, useEffect } from "react";
import TournamentsView from "./TournamentsView";
import Champions from "./Champions";
import { trackView } from "../utils/track";

/** The Cups tab: tournaments, plus the league champions of every season. */
export default function CupsTab({ place, onPlace, onOpenSeason }) {
  // Where we are is owned by App (so it can be kept in the address); fall back to local state if used alone.
  const [own, setOwn] = useState({ mode: "cups", tid: null, cat: null, view: null });
  const cur = place || own;
  const set = onPlace || setOwn;
  const mode = cur.mode === "seasons" ? "seasons" : "cups";
  const setMode = (m) => set({ ...cur, mode: m });
  useEffect(() => { trackView(mode === "seasons" ? "seasons" : "cups"); }, [mode]);
  return (
    <div>
      <div className="seg" role="tablist" style={{ paddingTop: 4 }}>
        <button className={mode === "cups" ? "active" : ""} onClick={() => setMode("cups")}>Tournaments</button>
        <button className={mode === "seasons" ? "active" : ""} onClick={() => setMode("seasons")}>Champions</button>
      </div>
      {mode === "cups" ? (
        <TournamentsView
          selectedId={cur.tid}
          onSelect={(tid) => set({ mode: "cups", tid, cat: null, view: null })}
          detailPlace={{ cat: cur.cat, view: cur.view }}
          onDetailPlace={(p) => set({ ...cur, mode: "cups", ...p })}
        />
      ) : <div className="section"><div className="sec-head"><span className="sec-title">League champions</span></div><Champions onOpenSeason={onOpenSeason} /></div>}
    </div>
  );
}
