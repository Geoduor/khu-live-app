import React, { useState, useEffect, useCallback, useMemo } from "react";
import { PinIcon, TrophyIcon } from "./Icons";
import { getTournaments, getTournament, getTournamentMatch, peekTournaments } from "../api";
import ShareButton from "./ShareButton";
import Flag from "./Flag";
import { isKenya, flagFor } from "../utils/flags";
import LoadingState from "./LoadingState";
import ErrorState from "./ErrorState";
import { renderTableCard, shareCanvas, slug, shareText } from "../utils/shareCard";

const STATUS_LABEL = { upcoming: "Upcoming", ongoing: "Live now", completed: "Completed" };

function fmt(s, withYear) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || "");
  if (!m) return s || "";
  return new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(withYear ? { year: "numeric" } : {}) });
}
function dateRange(t) {
  if (t.start_date && t.end_date && t.start_date !== t.end_date) {
    const a = new Date(t.start_date), b = new Date(t.end_date);
    const sameMonth = a.getMonth() === b.getMonth() && a.getFullYear() === b.getFullYear();
    return sameMonth ? `${a.getDate()} – ${fmt(t.end_date, true)}` : `${fmt(t.start_date)} – ${fmt(t.end_date, true)}`;
  }
  return fmt(t.start_date || t.end_date, true);
}
const todayKey = () => {
  const n = new Date();
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`;
};
// The stored status is set by hand, so work it out from the dates first
// (a tournament whose last day has passed is over, whatever its scores say),
// then from the scores.
function liveStatus(t, played, total) {
  const today = todayKey();
  const end = t.end_date || t.start_date;
  if (end && end < today) return "completed";
  if (t.start_date && t.start_date > today) return "upcoming";
  if (total > 0 && played >= total) return "completed";
  if (played > 0 || (t.start_date && t.start_date <= today)) return "ongoing";
  return t.status;
}

function parseDate(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}):(\d{2}))?/.exec(s || "");
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0)) : null;
}
/** Whole days from date a to date b ("YYYY-MM-DD"), or null. */
export function daysBetween(a, b) {
  const pa = parseDate(a), pb = parseDate(b);
  if (!pa || !pb) return null;
  return Math.round((Date.UTC(pb.getFullYear(), pb.getMonth(), pb.getDate()) - Date.UTC(pa.getFullYear(), pa.getMonth(), pa.getDate())) / 86400000);
}
/** "Starts tomorrow", "Starts Saturday", "Starts in 12 days" — for a tournament that has not begun. */
export function startsLabel(t, today = todayKey()) {
  if (!t.start_date) return "Dates to be confirmed";
  const n = daysBetween(today, t.start_date);
  if (n == null) return "Upcoming";
  if (n <= 0) return "Starts today";
  if (n === 1) return "Starts tomorrow";
  if (n < 7) return `Starts ${parseDate(t.start_date).toLocaleDateString("en-GB", { weekday: "long" })}`;
  return `Starts in ${n} days`;
}
/** "Sat 19 – Sun 20 Dec 2026" */
export function weekdayRange(t) {
  const a = parseDate(t.start_date), b = parseDate(t.end_date || t.start_date);
  if (!a) return "Dates to be confirmed";
  const wd = (d) => d.toLocaleDateString("en-GB", { weekday: "short" });
  const mon = (d) => d.toLocaleDateString("en-GB", { month: "short" });
  if (!b || a.getTime() === b.getTime()) return `${wd(a)} ${a.getDate()} ${mon(a)} ${a.getFullYear()}`;
  const sameMonth = a.getMonth() === b.getMonth() && a.getFullYear() === b.getFullYear();
  return `${wd(a)} ${a.getDate()}${sameMonth ? "" : ` ${mon(a)}`} – ${wd(b)} ${b.getDate()} ${mon(b)} ${b.getFullYear()}`;
}
const mapsUrl = (venue) => `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${venue}, Kenya`)}`;

/**
 * Confirmed teams written into a tournament's description, one line per group:
 *   Teams — Men: Strikers, Bay, Bosongo
 *   Teams — Women: Lakers, Legends
 * Returns { groups: [{name, teams}], text: description without those lines }.
 */
export function confirmedTeams(description) {
  const groups = [];
  const rest = [];
  for (const line of String(description || "").split(/\r?\n/)) {
    const m = /^\s*Teams\s*[—–-]\s*([^:]{1,40}):\s*(.+)$/.exec(line);
    if (m) {
      const teams = m[2].split(",").map((x) => x.trim()).filter(Boolean).slice(0, 60);
      if (teams.length) { groups.push({ name: m[1].trim(), teams }); continue; }
    }
    rest.push(line);
  }
  return { groups, text: rest.join("\n").trim() };
}

/**
 * Sorts confirmed-team groups into divisions for display:
 *   "Men Pool A", "Men Pool B" -> division "Men" with pools "Pool A", "Pool B"
 *   "Women"                    -> division "Women" with one unnamed list
 * Order follows the description.
 */
export function teamDivisions(groups) {
  const divisions = [];
  const byName = new Map();
  for (const g of groups || []) {
    const m = /^(.*?)\s*\b((?:Pool|Group)\s+\S+)$/i.exec(g.name);
    const division = (m && m[1].trim()) || (m ? "Teams" : g.name);
    const pool = m ? m[2] : "";
    let d = byName.get(division);
    if (!d) { d = { name: division, pools: [], total: 0 }; byName.set(division, d); divisions.push(d); }
    d.pools.push({ name: pool, teams: g.teams });
    d.total += g.teams.length;
  }
  return divisions;
}

const isExhibition = (name) => /exhibition|friendl/i.test(name || "");
const divRank = (n) => (/^men$/i.test(n) ? 0 : /^women$/i.test(n) ? 1 : isExhibition(n) ? 3 : 2);
/** Men, Women, any others A–Z, exhibition games last. */
export function orderDivisions(names) {
  return [...new Set(names.filter(Boolean))].sort((a, b) => divRank(a) - divRank(b) || a.localeCompare(b));
}

const SEP = " – ";
const catOf = (stage) => (stage.includes(SEP) ? stage.split(SEP)[0] : "");
const stageName = (stage) => (stage.includes(SEP) ? stage.split(SEP).slice(1).join(SEP) : stage);
const ordinal = (n) => { const v = n % 100; return n + (["th", "st", "nd", "rd"][(v - 20) % 10] || ["th", "st", "nd", "rd"][v] || "th"); };
// Stage codes from FIH schedules ("SF", "9/12", "3/4") in words; other names as entered.
export function stageLabel(name) {
  const s = (name || "").trim();
  if (/^sf$/i.test(s)) return "Semi-finals";
  if (/^qf$/i.test(s)) return "Quarter-finals";
  const m = s.match(/^(\d+)\s*\/\s*(\d+)$/);
  if (m) {
    const a = Number(m[1]), b = Number(m[2]);
    return b === a + 1 ? `${ordinal(a)} place` : `${ordinal(a)}–${ordinal(b)} place`;
  }
  return s;
}
const hasScore = (m) => m.home_score != null && m.away_score != null;
const dayKey = (s) => (s || "").slice(0, 10);
const dayLabel = (s, opts = { weekday: "long", day: "numeric", month: "short" }) => {
  const d = parseDate(s);
  return d ? d.toLocaleDateString("en-GB", opts) : "Date to be confirmed";
};
const timeLabel = (s) => ((s || "").length >= 16 ? s.slice(11, 16) : "");
const poolLetter = (name) => (/(?:Pool|Group)\s+(\S{1,2})$/i.exec(name || "") || [])[1] || "";

const zeroRow = (team, position) => ({ team, position, played: 0, won: 0, drawn: 0, lost: 0, goals_for: 0, goals_against: 0, goal_diff: 0, points: 0 });

/**
 * One division's pools, each with a standings table: the group tables computed from games, joined with the
 * organisers' confirmed lists. Before a pool has games, its confirmed teams are listed at zero, so the
 * table is there from the start; a confirmed team without a game yet is added at the foot.
 */
export function buildPools(active, confDiv, groupTables, divGames) {
  const lower = (s) => (s || "").toLowerCase();
  const strip = (g) => (active && lower(g).startsWith(lower(active)) ? g.slice(active.length).trim() : g.trim());
  const inDiv = new Set(divGames.map((m) => (m.group_name || "").trim()).filter(Boolean));
  const tables = (groupTables || []).filter((g) => (inDiv.size ? inDiv.has(g.group) : !active || lower(g.group).startsWith(lower(active))));
  const pools = [];
  const byKey = new Map();
  (confDiv?.pools || []).forEach((p) => {
    const e = { name: p.name || "", group: [active, p.name].filter(Boolean).join(" "), teams: p.teams, rows: p.teams.map((tm, i) => zeroRow(tm, i + 1)), played: 0 };
    pools.push(e);
    byKey.set(lower(e.name), e);
  });
  tables.forEach((g) => {
    const name = strip(g.group) || g.group;
    let e = byKey.get(lower(name)) || (pools.length === 1 && !pools[0].name ? pools[0] : null);
    if (!e) { e = { name, group: g.group, teams: [], rows: [], played: 0 }; pools.push(e); byKey.set(lower(name), e); }
    const seen = new Set(g.rows.map((r) => lower(r.team)));
    const missing = e.teams.filter((tm) => !seen.has(lower(tm)));
    e.rows = [...g.rows, ...missing.map((tm, i) => zeroRow(tm, g.rows.length + i + 1))];
    e.group = g.group;
    e.played = divGames.filter((m) => (m.group_name || "").trim() === g.group && hasScore(m)).length;
  });
  return pools;
}

const FlagIf = ({ name, size }) => (flagFor(name) ? <Flag name={name} size={size} /> : null);

function ProgressRing({ played, total }) {
  const pct = total ? Math.min(1, played / total) : 0;
  const r = 15, c = 2 * Math.PI * r;
  return (
    <svg className="cx-ring" viewBox="0 0 36 36" aria-hidden="true">
      <circle cx="18" cy="18" r={r} className="cx-ring-bg" />
      <circle cx="18" cy="18" r={r} className="cx-ring-fg" strokeDasharray={`${c * pct} ${c}`} transform="rotate(-90 18 18)" />
    </svg>
  );
}

/**
 * TournamentsView — hosted tournaments, kept completely separate from
 * the league tables/fixtures/results. List → tap a tournament → its
 * matches (by day) and pools.
 */
export default function TournamentsView({ selectedId: selectedProp, onSelect, detailPlace, onDetailPlace } = {}) {
  const [list, setList] = useState(() => peekTournaments()?.tournaments || null);
  const [error, setError] = useState("");
  const [ownId, setOwnId] = useState(null);
  const selectedId = onSelect ? selectedProp : ownId;
  const setSelectedId = onSelect || setOwnId;

  const load = useCallback(() => {
    setError("");
    getTournaments()
      .then((d) => setList(d.tournaments || []))
      .catch(() => { if (!peekTournaments()) setError("Could not load tournaments. Check your connection and try again."); });
  }, []);

  useEffect(() => { load(); }, [load]);

  if (selectedId) {
    return <TournamentDetail id={selectedId} onBack={() => setSelectedId(null)} place={detailPlace} onPlace={onDetailPlace} />;
  }

  const order = { ongoing: 0, upcoming: 1, completed: 2 };
  const sorted = (list || []).map((t) => ({ t, st: liveStatus(t, t.matches_played, t.matches_total) }))
    .sort((a, b) => (order[a.st] ?? 3) - (order[b.st] ?? 3)
      || (a.st === "completed" ? (b.t.start_date || "").localeCompare(a.t.start_date || "") : (a.t.start_date || "").localeCompare(b.t.start_date || "")));

  return (
    <div className="section">
      <div className="sec-head">
        <span className="sec-title">Tournaments</span>
      </div>
      <div className="tour-note">Hosted tournaments and festivals — separate from league standings.</div>
      {error ? (
        <ErrorState title="Could not load tournaments" message={error} />
      ) : list === null ? (
        <LoadingState message="Loading tournaments..." />
      ) : list.length === 0 ? (
        <ErrorState title="No tournaments yet" message="When a tournament is added, its fixtures, results and group tables will show up here." compact />
      ) : (
        <div className="cx-list">
          {sorted.map(({ t, st }) => {
            const d = /^(\d{4})-(\d{2})-(\d{2})/.exec(t.start_date || "");
            const day = d ? +d[3] : "";
            const mon = d ? new Date(+d[1], +d[2] - 1, 1).toLocaleDateString("en-GB", { month: "short" }).toUpperCase() : "TBC";
            const games = t.matches_total > 0;
            return (
              <button key={t.id} type="button" className={`cx-tcard cx-tcard-${st}`} onClick={() => setSelectedId(t.id)}>
                <span className="cx-tdate" aria-hidden="true"><b>{day}</b><span>{mon}</span></span>
                <span className="cx-tbody">
                  <span className="cx-tline">
                    <span className={`cx-pill cx-pill-${st}`}>{st === "ongoing" && <i className="cx-dot" />}{st === "upcoming" ? startsLabel(t) : STATUS_LABEL[st] || t.status}</span>
                    <span className="cx-tdates">{dateRange(t)}</span>
                  </span>
                  <span className="cx-tname">{t.name}</span>
                  {t.venue && <span className="cx-tvenue"><PinIcon size={12} />{t.venue}</span>}
                </span>
                {games && (
                  <span className="cx-tprog" aria-label={`${t.matches_played} of ${t.matches_total} matches played`}>
                    <ProgressRing played={t.matches_played} total={t.matches_total} />
                    <span className="cx-tprog-n">{t.matches_played}<small>/{t.matches_total}</small></span>
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

const soNum = (v) => (Number.isInteger(v) && v >= 0 && v <= 99 ? v : null);
/** Shoot-out of a level game, oriented to the winner: { team, won, lost } — or null. */
export function shootout(m) {
  if (!hasScore(m) || m.home_score !== m.away_score) return null;
  const h = soNum(m.home_so), a = soNum(m.away_so);
  if (h == null || a == null || h === a) return null;
  return h > a ? { team: m.home_team, won: h, lost: a } : { team: m.away_team, won: a, lost: h };
}
const soText = (so) => `${so.team} win ${so.won}–${so.lost} on shoot-out`;

function winnerOf(m) {
  if (!hasScore(m)) return "";
  if (m.home_score === m.away_score) return shootout(m)?.team || "";
  return m.home_score > m.away_score ? m.home_team : m.away_team;
}

/** One game, in the same row style as Fixtures and Results. */
function TourRow({ m, onOpen, onWatch }) {
  const done = hasScore(m);
  const live = !done && m.live ? m.live : null;
  const hs = done ? m.home_score : live ? live.home_score : null;
  const as = done ? m.away_score : live ? live.away_score : null;
  const w = winnerOf(m);
  const so = shootout(m);
  const kind = live ? "live" : done ? "ft" : "time";
  const label = live ? <><span className="mr-dot" aria-hidden="true" />LIVE</> : done ? "FT" : timeLabel(m.date) || "TBC";
  const pool = stageLabel(stageName(m.stage)) || "";
  const spoken = hs != null ? `${m.home_team} ${hs}, ${m.away_team} ${as}${live ? ", live now" : ", full time"}${so ? `, ${soText(so)}` : ""}` : `${m.home_team} against ${m.away_team}, ${timeLabel(m.date) || "time to be confirmed"}`;
  const side = (team, score) => (
    <div className={`mr-t${done && w ? (w === team ? " w" : " l") : ""}`}>
      <FlagIf name={team} size="sm" />
      <span className="mr-n">{team}</span>
      {score != null && <b className="mr-s">{score}</b>}
    </div>
  );
  return (
    <div className={`mr-row mr-${kind} mr-tap`} role="button" tabIndex={0} aria-label={`${pool ? `${pool}: ` : ""}${spoken}${m.venue ? `, at ${m.venue}` : ""}. Open game`}
      onClick={() => onOpen(m)}
      onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); onOpen(m); } }}>
      <div className={`mr-st mr-st-${kind}`}>{label}</div>
      <div className="mr-teams">
        {side(m.home_team, hs)}
        {side(m.away_team, as)}
        {so && <span className="tn-so">{soText(so)}</span>}
        {(pool || m.venue) && (
          <span className="tn-ground" aria-hidden="true">
            {pool && <span className="tn-pool">{pool}</span>}
            {m.venue && <><PinIcon size={11} />{m.venue}</>}
          </span>
        )}
        {m.highlight && onWatch && (
          <button type="button" className="tn-hl" onClick={(e) => { e.stopPropagation(); onWatch(m); }} aria-label={`Watch highlights: ${m.home_team} v ${m.away_team}`}>
            <svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M5 3.5v9l7.5-4.5z" fill="currentColor" /></svg>
            Highlights
          </button>
        )}
      </div>
    </div>
  );
}

/** Games by day, in time order (games at the same time keep their game number order); each row names its pool or round. */
function TourRows({ games, onOpen, onWatch }) {
  const num = (m) => { const n = /-m(\d+)$/.exec(m.match_id || ""); return n ? +n[1] : 1e9; };
  const days = [];
  games.slice().sort((a, b) => (a.date || "9999").localeCompare(b.date || "9999") || num(a) - num(b)).forEach((m) => {
    const k = dayKey(m.date);
    let d = days.find((x) => x.k === k);
    if (!d) { d = { k, date: m.date, games: [] }; days.push(d); }
    d.games.push(m);
  });
  return (
    <div className="mr">
      {days.map((d) => (
        <section key={d.k || "tbc"} className="mr-dayblock" aria-label={dayLabel(d.date)}>
          <div className="mr-day">
            <h3>{d.k === todayKey() ? `Today, ${dayLabel(d.date, { day: "numeric", month: "short" })}` : dayLabel(d.date)}</h3>
            <small>{d.games.filter(hasScore).length} of {d.games.length} played</small>
          </div>
          <div className="mr-lg">
            {d.games.map((m) => <TourRow key={m.match_id} m={m} onOpen={onOpen} onWatch={onWatch} />)}
          </div>
        </section>
      ))}
    </div>
  );
}

// Highlights player. The YouTube player (privacy-enhanced youtube-nocookie.com) only loads when a
// fan taps "Watch highlights" — nothing from YouTube is fetched before that.
function HighlightModal({ m, onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = prev; };
  }, [onClose]);
  const id = m.highlight.youtube_id;
  if (!/^[A-Za-z0-9_-]{11}$/.test(id || "")) return null;
  const score = hasScore(m) ? ` ${m.home_score}–${m.away_score} ` : " v ";
  return (
    <div className="cx-modal" role="dialog" aria-modal="true" aria-label={`Highlights: ${m.home_team} v ${m.away_team}`} onClick={onClose}>
      <div className="cx-modal-box" onClick={(e) => e.stopPropagation()}>
        <div className="cx-modal-h">
          <div>
            <div className="cx-modal-k">{stageLabel(stageName(m.stage))} · Highlights</div>
            <div className="cx-modal-t">{m.home_team}{score}{m.away_team}</div>
          </div>
          <button type="button" className="cx-modal-x" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="cx-video">
          <iframe
            src={`https://www.youtube-nocookie.com/embed/${id}?rel=0&modestbranding=1&playsinline=1&autoplay=1`}
            title={`Highlights: ${m.home_team} v ${m.away_team}`}
            allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
            allowFullScreen
            referrerPolicy="strict-origin-when-cross-origin"
          />
        </div>
        <div className="cx-modal-f">
          <span>{m.highlight.credit ? `Video: ${m.highlight.credit} · used with permission` : "Used with permission"}</span>
          <a href={`https://www.youtube.com/watch?v=${id}`} target="_blank" rel="noopener noreferrer">Open on YouTube ↗</a>
        </div>
      </div>
    </div>
  );
}

const EV_LABEL = { goal: "Goal", green: "Green card", yellow: "Yellow card", red: "Red card", stroke_scored: "Penalty stroke scored", stroke_missed: "Penalty stroke missed" };
function EvIcon({ kind }) {
  if (kind === "goal" || kind === "stroke_scored") return <span className="ms-ic ms-ball" aria-hidden="true" />;
  if (kind === "stroke_missed") return <span className="ms-ic ms-miss" aria-hidden="true">✕</span>;
  return <span className={`ms-ic ms-card ms-${kind}`} aria-hidden="true" />;
}

// Match centre sheet: score by half, goal scorers with the minute, cards — where the game is linked to FIH's match centre.
function MatchSheet({ tid, m, onClose, onWatch }) {
  const [det, setDet] = useState(undefined);
  useEffect(() => {
    let alive = true;
    const load = () => getTournamentMatch(tid, m.match_id).then((r) => alive && setDet(r.details || null)).catch(() => alive && setDet((d) => (d === undefined ? null : d)));
    load();
    const iv = setInterval(() => { if (document.visibilityState === "visible") load(); }, 20000);
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { alive = false; clearInterval(iv); document.removeEventListener("keydown", onKey); document.body.style.overflow = prev; };
  }, [tid, m.match_id, onClose]);
  const done = hasScore(m);
  const live = !done && m.live ? m.live : null;
  const hs = done ? m.home_score : live ? live.home_score : null;
  const as = done ? m.away_score : live ? live.away_score : null;
  const so = shootout(m);
  const events = det?.events || [];
  return (
    <div className="cx-modal" role="dialog" aria-modal="true" aria-label={`Game: ${m.home_team} v ${m.away_team}`} onClick={onClose}>
      <div className="ms" onClick={(e) => e.stopPropagation()}>
        <div className="ms-top">
          <span className="ms-stage">{stageLabel(stageName(m.stage))}{m.date ? ` · ${dayLabel(m.date, { weekday: "short", day: "numeric", month: "short" })} ${timeLabel(m.date)}` : ""}{m.venue ? ` · ${m.venue}` : ""}</span>
          <button type="button" className="cx-modal-x ms-x" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="ms-score">
          <div className="ms-team"><FlagIf name={m.home_team} /><span>{m.home_team}</span></div>
          <div className={`ms-num ${live ? "ms-live" : ""}`}>
            {hs != null && as != null ? <b>{hs} – {as}</b> : <b className="ms-vs">vs</b>}
            <small>{live ? "LIVE" : done ? "Full time" : timeLabel(m.date) || "Upcoming"}</small>
          </div>
          <div className="ms-team ms-away"><FlagIf name={m.away_team} /><span>{m.away_team}</span></div>
        </div>
        {so && <p className="ms-so">{soText(so)}</p>}
        {det?.periods?.length > 0 && (
          <div className="ms-periods" aria-label="Score by half">
            {det.periods.map((p) => (
              <div key={p.label}><span>{p.label}</span><b>{p.home ?? "–"} – {p.away ?? "–"}</b></div>
            ))}
          </div>
        )}
        {det !== null && (
          <div className="ms-body">
            {det === undefined ? <div className="ms-note">Loading game details…</div>
              : events.length === 0 ? <div className="ms-note">{done || live ? "Goal scorers will appear here shortly." : "Goal scorers and cards will appear here once the game starts."}</div>
              : (
                <ol className="ms-events">
                  {events.map((e, i) => (
                    <li key={i} className={`ms-ev ms-${e.team}`}>
                      <span className="ms-t">{e.time || ""}</span>
                      <span className="ms-who"><EvIcon kind={e.kind} /><span>{e.player}{e.kind !== "goal" ? <em>{EV_LABEL[e.kind]}</em> : null}</span></span>
                    </li>
                  ))}
                </ol>
              )}
          </div>
        )}
        <div className="ms-foot">
          <span>{det?.source === "sheet" ? "Goal scorers: organisers' sheet" : det ? "Match data: FIH match centre" : "Score entered by KHU Live"}</span>
          {m.highlight && <button type="button" className="cx-hl-link" onClick={() => onWatch(m)}><svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M5 3.5v9l7.5-4.5z" fill="currentColor" /></svg>Highlights</button>}
        </div>
      </div>
    </div>
  );
}

/** Top scorers from the organisers' sheet: rank, player, team, goals (players level on goals share a rank). */
function ScorersTable({ rows, pick }) {
  let rank = 0, last = null;
  const ranked = rows.map((r, i) => { if (r.goals !== last) { rank = i + 1; last = r.goals; } return { ...r, rank }; });
  const goals = rows.reduce((n, r) => n + r.goals, 0);
  return (
    <div className="tn-pools">
      <section className="cx-pool tn-table tn-scorers" aria-label="Top scorers">
        <div className="cx-pool-h tn-table-h">
          <h3>Top scorers</h3>
          <span className="tn-count">{goals} {goals === 1 ? "goal" : "goals"} with a scorer named</span>
        </div>
        <table className="cx-table">
          <thead><tr><th className="cx-tl">Player</th><th className="cx-tl">Team</th><th className="cx-pts">Goals</th></tr></thead>
          <tbody>
            {ranked.map((r) => (
              <tr key={`${r.player}|${r.team}`} className={pick && r.team === pick ? "cx-row-ke" : ""}>
                <td className="cx-tl"><span className="cx-tcell"><span className="cx-pos">{r.rank}</span><span className="cx-tn">{r.player}</span></span></td>
                <td className="cx-tl"><span className="cx-tcell"><FlagIf name={r.team} size="sm" /><span className="cx-tn">{r.team}</span></span></td>
                <td className="cx-pts">{r.goals}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <p className="tn-key">From the scorers the organisers write in their results sheet. A goal with no scorer named isn't counted.</p>
    </div>
  );
}

function FormDots({ form }) {
  return (
    <span className="cx-form" aria-label={`Form: ${form.join(" ") || "no games"}`}>
      {form.map((r, i) => <i key={i} className={`cx-f-${r}`}>{r}</i>)}
    </span>
  );
}

/** The opening card: what, when and where, and where things stand. */
function Hero({ t, st, facts, live, champions }) {
  const status = st === "upcoming" ? startsLabel(t) : st === "ongoing" ? (live > 0 ? `${live} ${live === 1 ? "game" : "games"} live` : "On now") : "Completed";
  return (
    <header className={`tn-hero tn-hero-${st}`}>
      <div className={`tn-status tn-status-${st}`}>{st === "ongoing" && live > 0 && <i className="tn-dot" aria-hidden="true" />}{status}</div>
      <h2 className="tn-name">{t.name}</h2>
      <div className="tn-when">{weekdayRange(t)}</div>
      {t.venue && (
        <div className="tn-where">
          <PinIcon size={14} /><span>{t.venue}</span>
          <a className="tn-dir" href={mapsUrl(t.venue)} target="_blank" rel="noopener noreferrer">Directions</a>
        </div>
      )}
      {champions.length > 0 ? (
        <div className="tn-champs">
          {champions.map((c) => (
            <div key={c.cat} className="tn-champ">
              <TrophyIcon size={20} />
              <span className="tn-champ-k">{c.cat ? `${c.cat} champions` : "Champions"}</span>
              <span className="tn-champ-n">{c.team}</span>
            </div>
          ))}
        </div>
      ) : facts.length > 0 && (
        <dl className="tn-facts">
          {facts.map((f) => <div key={f.label}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}
        </dl>
      )}
    </header>
  );
}

/** One pool's standings. Rows without a game yet are dimmed; Form appears once the pool has results. */
function PoolTable({ pool, formOf, pick, onShare }) {
  const letter = poolLetter(pool.name);
  const hasForm = pool.played > 0;
  return (
    <section className="cx-pool tn-table" aria-label={pool.name || "Table"}>
      <div className="cx-pool-h tn-table-h">
        {letter && <span className="tn-letter" aria-hidden="true">{letter}</span>}
        <h3>{pool.name || "Table"}</h3>
        <span className="tn-count">{pool.played ? `${pool.played} ${pool.played === 1 ? "game" : "games"} played` : `${pool.rows.length} teams`}</span>
        {pool.played > 0 && onShare && <ShareButton label="Share" onShare={onShare} />}
      </div>
      <table className="cx-table">
        <thead>
          <tr>
            <th className="cx-tl">Team</th><th><abbr title="Played">P</abbr></th><th><abbr title="Won">W</abbr></th><th><abbr title="Drawn">D</abbr></th>
            <th><abbr title="Lost">L</abbr></th><th><abbr title="Goal difference">GD</abbr></th><th className="cx-pts"><abbr title="Points">Pts</abbr></th>
            {hasForm && <th className="cx-hide-xs">Form</th>}
          </tr>
        </thead>
        <tbody>
          {pool.rows.map((r) => (
            <tr key={r.team} className={`${(pick ? r.team === pick : isKenya(r.team)) ? "cx-row-ke" : ""}${r.played ? "" : " tn-zero"}`}>
              <td className="cx-tl"><span className="cx-tcell"><span className="cx-pos">{r.position}</span><FlagIf name={r.team} size="sm" /><span className="cx-tn">{r.team}</span></span></td>
              <td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td>
              <td className={r.goal_diff > 0 ? "cx-gd-p" : r.goal_diff < 0 ? "cx-gd-n" : ""}>{r.goal_diff > 0 ? `+${r.goal_diff}` : r.goal_diff}</td>
              <td className="cx-pts">{r.points}</td>
              {hasForm && <td className="cx-hide-xs"><FormDots form={formOf(pool.group, r.team)} /></td>}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function TournamentDetail({ id, onBack, place, onPlace }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [tab, setTabState] = useState(["tables", "matches", "scorers"].includes(place?.view) ? place.view : "");
  const [catSlug, setCatSlug] = useState(place?.cat || ""); // "men" / "women" — kept in the address
  const setTab = (v) => { setTabState(v); onPlace && onPlace({ cat: catSlug || null, view: v }); };
  const setCat = (c) => { const sl = (c || "").toLowerCase(); setCatSlug(sl); onPlace && onPlace({ cat: sl || null, view: tab || null }); };
  const [day, setDay] = useState(null); // null = pick automatically
  const [team, setTeam] = useState(""); // "" = all teams
  const [showDesc, setShowDesc] = useState(false);
  const [watching, setWatching] = useState(null);
  const [sheet, setSheet] = useState(null);
  const closeSheet = useCallback(() => setSheet(null), []);

  useEffect(() => {
    setData(null); setError("");
    let alive = true;
    getTournament(id)
      .then((d) => alive && setData(d))
      .catch(() => alive && setError("Could not load this tournament."));
    return () => { alive = false; };
  }, [id]);

  // While a tournament is on, refresh quietly (every 10 s while a game is live, else 20 s; only when visible)
  // so live scores and new results appear without pulling down.
  const ongoing = data?.tournament && liveStatus(data.tournament, data?.totals?.played ?? 0, data?.totals?.matches ?? 0) === "ongoing";
  const liveOn = (data?.live_count || 0) > 0;
  useEffect(() => {
    if (!ongoing) return undefined;
    let alive = true;
    const tick = () => {
      if (document.visibilityState !== "visible") return;
      getTournament(id).then((d) => alive && d && d.tournament && setData(d)).catch(() => {});
    };
    const iv = setInterval(tick, liveOn ? 10000 : 20000);
    document.addEventListener("visibilitychange", tick);
    return () => { alive = false; clearInterval(iv); document.removeEventListener("visibilitychange", tick); };
  }, [id, ongoing, liveOn]);

  const t = data?.tournament;
  const matches = useMemo(() => data?.matches || [], [data]);
  const confirmed = useMemo(() => confirmedTeams(t?.description), [t?.description]);
  const confDivs = useMemo(() => teamDivisions(confirmed.groups), [confirmed]);
  const cats = useMemo(() => orderDivisions(matches.map((m) => catOf(m.stage))), [matches]);
  const divisions = useMemo(() => orderDivisions([...cats, ...confDivs.map((d) => d.name)]), [cats, confDivs]);
  const active = divisions.find((c) => c.toLowerCase() === catSlug) || divisions[0] || "";
  const exhibition = isExhibition(active);

  // Games carry their division in the stage ("Men – Pool A"); if none do, the tournament is one competition.
  const mine = useMemo(() => matches.filter((m) => !cats.length || catOf(m.stage) === active), [matches, cats, active]);
  // Teams in this competition, for the "Team" picker (Kenya first, then A–Z).
  const teamList = useMemo(() => {
    const set = new Set();
    // Knockout slots ("Winner QF1", "1st Pool A") aren't teams, so they stay out of the picker.
    const slot = /^(winner|loser|runner[- ]?up)\b|^\d+(st|nd|rd|th)\b|^(tbc|tbd|bye)$/i;
    mine.forEach((m) => [m.home_team, m.away_team].forEach((t) => { if (t && !slot.test(t.trim())) set.add(t); }));
    return [...set].sort((a, b) => (isKenya(a) ? -1 : isKenya(b) ? 1 : a.localeCompare(b)));
  }, [mine]);
  const pick = teamList.includes(team) ? team : "";
  const shown = useMemo(
    () => (pick ? mine.filter((m) => m.home_team === pick || m.away_team === pick) : mine)
      .slice().sort((a, b) => (a.date || "9999").localeCompare(b.date || "9999")),
    [mine, pick]
  );

  // Days that have games ("" = date to be confirmed, listed last).
  const days = useMemo(() => {
    const keys = [];
    shown.forEach((m) => { const k = dayKey(m.date); if (!keys.includes(k)) keys.push(k); });
    return keys.sort((a, b) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b)));
  }, [shown]);
  // Default: today if it has games, else the next day with unplayed games, else the last day played.
  const autoDay = useMemo(() => {
    const today = todayKey();
    if (days.includes(today)) return today;
    const next = days.find((k) => k && k > today && shown.some((m) => dayKey(m.date) === k && !hasScore(m)));
    if (next) return next;
    const past = days.filter((k) => k && k <= today);
    return past.length ? past[past.length - 1] : days[0] ?? "all";
  }, [days, shown]);
  const curDay = day === "all" || days.includes(day) ? day : autoDay;
  const dayGames = curDay === "all" ? shown : shown.filter((m) => dayKey(m.date) === curDay);

  const champions = useMemo(() => {
    const out = [];
    (cats.length ? cats : [""]).forEach((c) => {
      const f = matches.find((m) => (!c || catOf(m.stage) === c) && /^final$/i.test(stageName(m.stage)) && hasScore(m));
      const w = f && winnerOf(f);
      if (w) out.push({ cat: c, team: w });
    });
    return out;
  }, [matches, cats]);

  // Form (last 3, oldest → newest) per group + team, from this competition's games.
  const formOf = useMemo(() => {
    const map = {};
    mine.filter(hasScore).slice().sort((a, b) => (a.date || "").localeCompare(b.date || "")).forEach((m) => {
      const g = (m.group_name || "").toLowerCase();
      const res = (me, them) => (me > them ? "W" : me < them ? "L" : "D");
      [[m.home_team, m.home_score, m.away_score], [m.away_team, m.away_score, m.home_score]].forEach(([tm, a, b]) => {
        const key = `${g}|${tm.toLowerCase()}`;
        (map[key] = map[key] || []).push(res(a, b));
      });
    });
    return (g, tm) => (map[`${(g || "").toLowerCase()}|${(tm || "").toLowerCase()}`] || []).slice(-3);
  }, [mine]);

  const confDiv = confDivs.find((d) => d.name === active);
  const pools = useMemo(() => (exhibition ? [] : buildPools(active, confDiv, data?.group_tables, mine)), [exhibition, active, confDiv, data, mine]);
  const poolWord = pools.some((p) => /^group/i.test(p.name)) ? "Groups" : pools.some((p) => p.name) ? "Pools" : "Teams";
  // Without games yet, open on the pools; the address can still ask for either.
  // Goal scorers named in the organisers' sheet, for this division.
  const scorers = useMemo(() => (data?.top_scorers || []).filter((r) => !cats.length || r.division === active), [data, cats, active]);
  const shownTab = tab === "scorers" && scorers.length ? "scorers"
    : !pools.length ? "matches" : tab === "scorers" ? "matches" : tab || (mine.length ? "matches" : "tables");

  const played = data?.totals?.played ?? matches.filter(hasScore).length;
  const total = data?.totals?.matches ?? matches.length;
  const st = t ? liveStatus(t, played, total) : "";

  // Facts for the opening card: what a fan wants to know at this point of the tournament.
  const facts = useMemo(() => {
    if (!t) return [];
    const compDivs = confDivs.filter((d) => !isExhibition(d.name));
    const teamsN = compDivs.reduce((n, d) => n + d.total, 0) || new Set(matches.filter((m) => !isExhibition(catOf(m.stage))).flatMap((m) => [m.home_team, m.away_team])).size;
    const poolsN = compDivs.reduce((n, d) => n + d.pools.filter((p) => p.name).length, 0) || (data?.group_tables || []).length;
    const span = daysBetween(t.start_date, t.end_date || t.start_date);
    const daysN = span == null ? 0 : span + 1;
    if (st === "ongoing") {
      const dayNo = (daysBetween(t.start_date, todayKey()) ?? 0) + 1;
      return [
        daysN > 1 && { label: "Day", value: `${Math.min(dayNo, daysN)} of ${daysN}` },
        total > 0 && { label: "Played", value: `${played} of ${total}` },
        teamsN > 0 && { label: "Teams", value: teamsN },
      ].filter(Boolean);
    }
    if (st === "completed") {
      return [
        total > 0 && { label: "Games", value: played },
        played > 0 && { label: "Goals", value: matches.filter(hasScore).reduce((s, m) => s + m.home_score + m.away_score, 0) },
        teamsN > 0 && { label: "Teams", value: teamsN },
      ].filter(Boolean);
    }
    return [
      teamsN > 0 && { label: "Teams", value: teamsN },
      poolsN > 0 && { label: "Pools", value: poolsN },
      daysN > 0 && { label: daysN === 1 ? "Day" : "Days", value: daysN },
    ].filter(Boolean);
  }, [t, st, confDivs, matches, data, played, total]);

  const shareGroup = async (g) => {
    const canvas = await renderTableCard({
      title: `${t.name} — ${g.group}`,
      subtitle: "Group table",
      rows: g.rows.map((r) => ({ ...r, logo: "" })),
    }, "Results entered by KHU Live");
    return shareCanvas(canvas, `${slug(t.name)}-${slug(g.group)}.png`, shareText(`${t.name} — ${g.group}`));
  };

  const dayChip = (k) => {
    if (k === "all") return "All days";
    if (!k) return "TBC";
    return k === todayKey() ? "Today" : dayLabel(k, { weekday: "short", day: "numeric" });
  };
  const exhibitionTeams = exhibition ? (confDiv?.pools || []).flatMap((p) => p.teams) : [];

  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      {error ? (
        <ErrorState title="Something went wrong" message={error} />
      ) : !data ? (
        <LoadingState message="Loading tournament..." />
      ) : (
        <>
          <Hero t={t} st={st} facts={facts} live={data.live_count || 0} champions={champions} />
          {confirmed.text && (
            <button type="button" className={`tn-about ${showDesc ? "open" : ""}`} onClick={() => setShowDesc((v) => !v)} aria-expanded={showDesc}>
              {confirmed.text}
            </button>
          )}

          {divisions.length > 1 && (
            <div className="tv-seg tn-seg" role="tablist" aria-label="Competition">
              {divisions.map((c) => (
                <button key={c} role="tab" aria-selected={active === c} className={active === c ? "on" : ""} onClick={() => { setCat(c); setDay(null); setTeam(""); }}>{c}</button>
              ))}
            </div>
          )}

          {exhibition ? (
            <section className="tn-exh" aria-label="Exhibition games">
              <h3 className="tn-exh-h">Exhibition games</h3>
              <p className="tn-exh-p">Development sides playing exhibition games. These games don't count towards the pools.</p>
              {exhibitionTeams.length > 0 && (
                <ul className="tn-exh-teams">{exhibitionTeams.map((tm) => <li key={tm}>{tm}</li>)}</ul>
              )}
              {mine.length > 0 && <TourRows games={shown} onOpen={setSheet} onWatch={setWatching} />}
            </section>
          ) : (
            <>
              {(pools.length > 0 || scorers.length > 0) && (
                <div className="tv-tabs" role="tablist">
                  <button role="tab" aria-selected={shownTab === "matches"} className={shownTab === "matches" ? "on" : ""} onClick={() => setTab("matches")}>Games</button>
                  {pools.length > 0 && <button role="tab" aria-selected={shownTab === "tables"} className={shownTab === "tables" ? "on" : ""} onClick={() => setTab("tables")}>{poolWord}</button>}
                  {scorers.length > 0 && <button role="tab" aria-selected={shownTab === "scorers"} className={shownTab === "scorers" ? "on" : ""} onClick={() => setTab("scorers")}>Scorers</button>}
                </div>
              )}

              {shownTab === "scorers" && <ScorersTable rows={scorers} pick={pick} />}

              {shownTab === "matches" && (
                mine.length === 0 ? (
                  <div className="tn-empty">
                    <p>{st === "upcoming" ? "The fixture list isn't out yet. Games show here as soon as they're added." : "No games have been added yet."}</p>
                    {pools.length > 0 && <button type="button" className="tn-empty-btn" onClick={() => setTab("tables")}>See the {poolWord.toLowerCase()}</button>}
                  </div>
                ) : (
                  <>
                    <div className="cx-chips" role="group" aria-label="Choose a day">
                      {teamList.length > 2 && (
                        <label className={`cx-team-pick ${pick ? "on" : ""}`}>
                          {pick && <FlagIf name={pick} size="xs" />}
                          <select value={pick} onChange={(e) => { setTeam(e.target.value); setDay("all"); }} aria-label="Show games for one team">
                            <option value="">All teams</option>
                            {teamList.map((tm) => <option key={tm} value={tm}>{tm}</option>)}
                          </select>
                          <svg viewBox="0 0 12 12" width="10" height="10" aria-hidden="true"><path d="M2 4.5l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
                        </label>
                      )}
                      {days.length > 1 && ["all", ...days].map((k) => (
                        <button key={k || "tbc"} type="button" className={`cx-chip ${curDay === k ? "on" : ""}`} aria-pressed={curDay === k} onClick={() => setDay(k)}>{dayChip(k)}</button>
                      ))}
                    </div>
                    {dayGames.length === 0 ? <ErrorState title="No games" message="No games on this day." compact /> : <TourRows games={dayGames} onOpen={setSheet} onWatch={setWatching} />}
                  </>
                )
              )}

              {shownTab === "tables" && (
                <div className="tn-pools">
                  {pools.map((p) => (
                    <PoolTable key={p.group || p.name} pool={p} formOf={formOf} pick={pick}
                      onShare={p.played > 0 ? () => shareGroup({ group: p.group, rows: p.rows }) : null} />
                  ))}
                  <p className="tn-key">Win 3 points, draw 1. Teams level on points are split by goal difference, then goals scored.</p>
                </div>
              )}
            </>
          )}
          {sheet && !watching && <MatchSheet tid={id} m={matches.find((x) => x.match_id === sheet.match_id) || sheet} onClose={closeSheet} onWatch={(m) => setWatching(m)} />}
          {watching && watching.highlight && <HighlightModal m={watching} onClose={() => setWatching(null)} />}
        </>
      )}
    </div>
  );
}
