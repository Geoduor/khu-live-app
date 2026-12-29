import React, { useEffect, useMemo, useState, useCallback } from "react";
import { getTournaments, getTournament } from "../api";
import Flag from "./Flag";
import { roundOf } from "./MatchRows";
import { clockText } from "../utils/clock";
import { flagFor } from "../utils/flags";
import { friendlyDate, isoDay, kickoff, parseKhuDate } from "../utils/khuDate";
import { stageLabel } from "../utils/stages";

/**
 * ScoreTicker — a small floating card (like fih.hockey's) that rotates through games,
 * with a Live / Results / Next toggle. Covers the leagues AND any tournament that is on
 * now (e.g. the Hockey5s World Cup). Tap a game to open it; tap the side tab to tuck it away.
 * The tab is red only while a game is live. onlyLive: on Fixtures and Results the page itself has the rest, so
 * there it shows for a live game alone.
 */
const MODES = [
  { id: "live", label: "Live" },
  { id: "results", label: "Results" },
  { id: "next", label: "Next" },
];
const ROTATE_MS = 5000;
const SEP = " – ";
const todayKey = () => {
  const n = new Date();
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`;
};
/** "Sun 6 Dec", "Today"; with the time for a game to come. KHU writes its dates another way than the tournaments do. */
function whenLabel(s, withTime) {
  const day = isoDay(s) === todayKey() ? "Today" : friendlyDate(s).split(" · ")[0];
  return [day, withTime && kickoff(s)].filter(Boolean).join(", ");
}
function tournamentStatus(t) {
  const today = todayKey();
  const end = t.end_date || t.start_date;
  if (end && end < today) return "completed";
  if (t.start_date && t.start_date > today) return "upcoming";
  return "ongoing";
}

function readCollapsed() {
  try {
    const v = localStorage.getItem("khu_ticker");
    if (v === "open") return false;
    if (v === "closed") return true;
  } catch (e) { /* storage off */ }
  return typeof window !== "undefined" && window.matchMedia ? !window.matchMedia("(min-width: 900px)").matches : true;
}

export default function ScoreTicker({ live, results, fixtures, onOpenMatch, onOpenTournament, hidden, onlyLive = false }) {
  const [tours, setTours] = useState([]); // [{t, matches}]
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [mode, setMode] = useState(null);
  const [idx, setIdx] = useState(0);
  const [paused, setPaused] = useState(false);

  // Tournaments that are on now — refreshed every 20 s while the page is visible.
  const loadTours = useCallback(() => {
    getTournaments()
      .then((d) => {
        const on = (d.tournaments || []).filter((t) => tournamentStatus(t) === "ongoing").slice(0, 2);
        return Promise.all(on.map((t) => getTournament(t.id).then((x) => ({ t, matches: x.matches || [] })).catch(() => null)));
      })
      .then((arr) => setTours((arr || []).filter(Boolean)))
      .catch(() => {});
  }, []);
  const anyLive = tours.some(({ matches }) => matches.some((m) => m.live));
  useEffect(() => {
    loadTours();
    const tick = () => { if (document.visibilityState === "visible") loadTours(); };
    const iv = setInterval(tick, anyLive ? 10000 : 20000);   // faster while a game is live
    document.addEventListener("visibilitychange", tick);      // and at once when the app is reopened
    return () => { clearInterval(iv); document.removeEventListener("visibilitychange", tick); };
  }, [loadTours, anyLive]);

  const items = useMemo(() => {
    const out = { live: [], results: [], next: [] };
    // tournaments
    tours.forEach(({ t, matches }) => {
      matches.forEach((m) => {
        const cat = m.stage.includes(SEP) ? m.stage.split(SEP)[0] : "";
        const stage = m.stage.includes(SEP) ? m.stage.split(SEP).slice(1).join(SEP) : m.stage;
        const base = { key: `t:${m.match_id}`, comp: `${t.name.replace(/^FIH\s+/i, "").replace(/\s+20\d\d$/, "")}${cat ? ` · ${cat}` : ""}`, sub: stageLabel(stage),
          home: m.home_team, away: m.away_team, date: m.date, open: () => onOpenTournament(t.id, cat.toLowerCase() || null) };
        if (m.home_score != null && m.away_score != null) out.results.push({ ...base, hs: m.home_score, as: m.away_score });
        else if (m.live) out.live.push({ ...base, hs: m.live.home_score, as: m.live.away_score });
        else out.next.push(base);
      });
    });
    // leagues
    const L = (m) => ({ key: `l:${m.match_url || `${m.home_team}-${m.away_team}-${m.date}`}`, comp: m.league || m.league_short || "League",
      sub: roundOf(m), home: m.home_team, away: m.away_team, date: m.date, open: m.match_url ? () => onOpenMatch(m.match_url) : null });
    ((live && live.live) || []).forEach((m) => { if (!m.status_info) out.live.push({ ...L(m), hs: m.home_score, as: m.away_score, clock: clockText(m.clock) }); });
    ((results && results.results) || []).forEach((m) => { if (m.home_score != null && !m.status_info) out.results.push({ ...L(m), hs: m.home_score, as: m.away_score }); });
    ((fixtures && fixtures.fixtures) || []).forEach((m) => { if (!m.status_info) out.next.push(L(m)); });
    // newest results first, soonest fixtures first; keep it short
    const t = (x) => (parseKhuDate(x.date) || new Date(0)).getTime();
    out.results.sort((a, b) => t(b) - t(a));
    const now = Date.now() - 3 * 3600 * 1000;
    out.next = out.next.filter((x) => !parseKhuDate(x.date) || t(x) >= now).sort((a, b) => (t(a) || 9e15) - (t(b) || 9e15));
    return { live: out.live.slice(0, 12), results: out.results.slice(0, 12), next: out.next.slice(0, 12) };
  }, [tours, live, results, fixtures, onOpenMatch, onOpenTournament]);

  const auto = items.live.length ? "live" : items.results.length ? "results" : "next";
  const cur = mode && items[mode].length ? mode : auto;
  const list = items[cur];
  const total = items.live.length + items.results.length + items.next.length;
  const i = list.length ? idx % list.length : 0;
  const it = list[i];

  useEffect(() => { setIdx(0); }, [cur]);
  useEffect(() => {
    const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (collapsed || paused || reduce || list.length < 2) return undefined;
    const iv = setInterval(() => setIdx((x) => x + 1), ROTATE_MS);
    return () => clearInterval(iv);
  }, [collapsed, paused, list.length]);

  const toggle = () => {
    setCollapsed((c) => {
      try { localStorage.setItem("khu_ticker", c ? "open" : "closed"); } catch (e) { /* ignore */ }
      return !c;
    });
  };

  const liveOn = items.live.length > 0;
  if (hidden || total === 0 || (onlyLive && !liveOn)) return null;

  return (
    <aside className={`tk ${collapsed ? "tk-closed" : ""} ${liveOn ? "tk-on" : ""}`} aria-label="Scores ticker"
      onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)} onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
      <button type="button" className="tk-tab" onClick={toggle} aria-expanded={!collapsed} aria-label={collapsed ? "Show scores" : "Hide scores"}>
        {liveOn && <i className="tk-dot" aria-hidden="true" />}
        <span>{collapsed ? (liveOn ? "LIVE" : "SCORES") : "HIDE"}</span>
        <b aria-hidden="true">{collapsed ? "‹" : "›"}</b>
      </button>
      {!collapsed && (
        <div className="tk-card">
          <div className="tk-modes" role="tablist" aria-label="Show">
            {MODES.map((md) => (
              <button key={md.id} type="button" role="tab" aria-selected={cur === md.id} disabled={!items[md.id].length}
                className={`${cur === md.id ? "on" : ""} ${md.id === "live" && liveOn ? "tk-m-live" : ""}`} onClick={() => setMode(md.id)}>
                {md.id === "live" && liveOn && <i className="tk-dot" aria-hidden="true" />}{md.label}
              </button>
            ))}
          </div>
          {it && (
            <button type="button" className={`tk-game ${it.open ? "" : "tk-noopen"}`} onClick={() => it.open && it.open()} aria-label={`${it.home} ${it.hs ?? ""} ${it.away} ${it.as ?? ""} — ${it.comp}`} key={it.key}>
              <span className="tk-comp">{it.comp}</span>
              {/* One line for each team, so that a long name can be read. */}
              {[[it.home, it.hs], [it.away, it.as]].map(([name, goals], n) => (
                <span key={n} className="tk-line">
                  {flagFor(name) && <Flag name={name} size="xs" />}
                  <span className="tk-name">{name}</span>
                  {goals != null && <b className={cur === "live" ? "on" : ""}>{goals}</b>}
                </span>
              ))}
              <span className="tk-foot">
                <span>{cur === "live" ? ["LIVE", it.clock].filter(Boolean).join(" ") : whenLabel(it.date, cur === "next") || "Time not known yet"}</span>
                {it.sub && <span className="tk-sub">{it.sub}</span>}
              </span>
            </button>
          )}
          {list.length > 1 && (
            <div className="tk-nav">
              <button type="button" onClick={() => setIdx((x) => (x - 1 + list.length) % list.length)} aria-label="Previous game">‹</button>
              <span>{i + 1} / {list.length}</span>
              <button type="button" onClick={() => setIdx((x) => x + 1)} aria-label="Next game">›</button>
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
