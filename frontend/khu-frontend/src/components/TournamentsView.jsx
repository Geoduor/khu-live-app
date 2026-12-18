import React, { useState, useEffect, useCallback, useMemo } from "react";
import { PinIcon, TrophyIcon } from "./Icons";
import { getTournaments, getTournament, getTournamentMatch, peekTournaments } from "../api";
import ShareButton from "./ShareButton";
import Flag from "./Flag";
import { isKenya } from "../utils/flags";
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
 * matches (by day) and computed group tables.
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
            return (
              <button key={t.id} type="button" className={`cx-tcard cx-tcard-${st}`} onClick={() => setSelectedId(t.id)}>
                <span className="cx-tdate" aria-hidden="true"><b>{day}</b><span>{mon}</span></span>
                <span className="cx-tbody">
                  <span className="cx-tline">
                    <span className={`cx-pill cx-pill-${st}`}>{st === "ongoing" && <i className="cx-dot" />}{STATUS_LABEL[st] || t.status}</span>
                    <span className="cx-tdates">{dateRange(t)}</span>
                  </span>
                  <span className="cx-tname">{t.name}</span>
                  {t.venue && <span className="cx-tvenue"><PinIcon size={12} />{t.venue}</span>}
                </span>
                <span className="cx-tprog" aria-label={`${t.matches_played} of ${t.matches_total} matches played`}>
                  <ProgressRing played={t.matches_played} total={t.matches_total} />
                  <span className="cx-tprog-n">{t.matches_played}<small>/{t.matches_total}</small></span>
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

const SEP = " – ";
const catOf = (stage) => (stage.includes(SEP) ? stage.split(SEP)[0] : "");
const stageName = (stage) => (stage.includes(SEP) ? stage.split(SEP).slice(1).join(SEP) : stage);
const hasScore = (m) => m.home_score != null && m.away_score != null;

function parseDate(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}):(\d{2}))?/.exec(s || "");
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0)) : null;
}
const dayKey = (s) => (s || "").slice(0, 10);
const dayLabel = (s, opts = { weekday: "long", day: "numeric", month: "short" }) => {
  const d = parseDate(s);
  return d ? d.toLocaleDateString("en-GB", opts) : "Date to be confirmed";
};
const timeLabel = (s) => ((s || "").length >= 16 ? s.slice(11, 16) : "");

function winnerOf(m) {
  if (!hasScore(m) || m.home_score === m.away_score) return "";
  return m.home_score > m.away_score ? m.home_team : m.away_team;
}

function MatchCard({ m, onWatch, onOpen }) {
  const done = hasScore(m);
  const live = !done && m.live ? m.live : null;
  const w = winnerOf(m);
  const side = (team, score) => (
    <div className={`cx-side ${done && w ? (w === team ? "cx-win" : "cx-lose") : ""}`}>
      <Flag name={team} />
      <span className="cx-team">{team}</span>
      <span className="cx-score">{done || live ? score : ""}</span>
    </div>
  );
  return (
    <article className={`cx-match ${done ? "cx-ft" : live ? "cx-live" : "cx-up"} ${onOpen ? "cx-open" : ""}`}
      {...(onOpen ? { role: "button", tabIndex: 0, onClick: () => onOpen(m),
        onKeyDown: (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); onOpen(m); } } } : {})}
      aria-label={done ? `${m.home_team} ${m.home_score}, ${m.away_team} ${m.away_score}` : live ? `Live: ${m.home_team} ${live.home_score}, ${m.away_team} ${live.away_score}` : `${m.home_team} v ${m.away_team}`}>
      <div className="cx-mhead">
        <span className="cx-stage">{stageName(m.stage) || "Match"}</span>
        {live ? (
          <span className="cx-state cx-state-live"><i className="cx-dot" />LIVE</span>
        ) : (
          <span className={`cx-state ${done ? "cx-state-ft" : ""}`}>{done ? "FT" : timeLabel(m.date) || "TBC"}</span>
        )}
      </div>
      {side(m.home_team, live ? live.home_score : m.home_score)}
      {side(m.away_team, live ? live.away_score : m.away_score)}
      {m.highlight && onWatch && (
        <div className="cx-mfoot">
          <button type="button" className="cx-hl-link" onClick={(e) => { e.stopPropagation(); onWatch(m); }} aria-label={`Watch highlights: ${m.home_team} v ${m.away_team}`}>
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M5 3.5v9l7.5-4.5z" fill="currentColor" /></svg>
            Highlights
          </button>
        </div>
      )}
    </article>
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
            <div className="cx-modal-k">{stageName(m.stage)} · Highlights</div>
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

// Match centre sheet: score by half, goal scorers with the minute, cards — from FIH's match centre.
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
  const events = det?.events || [];
  return (
    <div className="cx-modal" role="dialog" aria-modal="true" aria-label={`Match centre: ${m.home_team} v ${m.away_team}`} onClick={onClose}>
      <div className="ms" onClick={(e) => e.stopPropagation()}>
        <div className="ms-top">
          <span className="ms-stage">{stageName(m.stage)}{m.date ? ` · ${dayLabel(m.date, { weekday: "short", day: "numeric", month: "short" })} ${timeLabel(m.date)}` : ""}</span>
          <button type="button" className="cx-modal-x ms-x" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="ms-score">
          <div className="ms-team"><Flag name={m.home_team} /><span>{m.home_team}</span></div>
          <div className={`ms-num ${live ? "ms-live" : ""}`}>
            {hs != null && as != null ? <b>{hs} – {as}</b> : <b className="ms-vs">vs</b>}
            <small>{live ? "LIVE" : done ? (det?.status || "Full time") : timeLabel(m.date) || "Upcoming"}</small>
          </div>
          <div className="ms-team ms-away"><Flag name={m.away_team} /><span>{m.away_team}</span></div>
        </div>
        {det?.periods?.length > 0 && (
          <div className="ms-periods" aria-label="Score by half">
            {det.periods.map((p) => (
              <div key={p.label}><span>{p.label}</span><b>{p.home ?? "–"} – {p.away ?? "–"}</b></div>
            ))}
          </div>
        )}
        <div className="ms-body">
          {det === undefined ? <div className="ms-note">Loading match details…</div>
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
        <div className="ms-foot">
          <span>Match data: FIH match centre</span>
          {m.highlight && <button type="button" className="cx-hl-link" onClick={() => onWatch(m)}><svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M5 3.5v9l7.5-4.5z" fill="currentColor" /></svg>Highlights</button>}
        </div>
      </div>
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

function TournamentDetail({ id, onBack, place, onPlace }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [tab, setTabState] = useState(place?.view === "tables" ? "tables" : "matches");
  const [catSlug, setCatSlug] = useState(place?.cat || ""); // "men" / "women" — kept in the address
  const setTab = (v) => { setTabState(v); onPlace && onPlace({ cat: catSlug || null, view: v }); };
  const setCat = (c) => { const sl = (c || "").toLowerCase(); setCatSlug(sl); onPlace && onPlace({ cat: sl || null, view: tab }); };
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
  const cats = useMemo(() => {
    const seen = [];
    matches.forEach((m) => { const c = catOf(m.stage); if (c && !seen.includes(c)) seen.push(c); });
    return seen.sort((a, b) => (a === "Men" ? -1 : b === "Men" ? 1 : a.localeCompare(b)));
  }, [matches]);
  const active = cats.find((c) => c.toLowerCase() === catSlug) || cats[0] || "";

  const mine = useMemo(() => matches.filter((m) => !active || catOf(m.stage) === active), [matches, active]);
  // Teams in this competition, for the "Team" picker (Kenya first, then A–Z).
  const teamList = useMemo(() => {
    const set = new Set();
    mine.forEach((m) => { if (m.home_team) set.add(m.home_team); if (m.away_team) set.add(m.away_team); });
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
  const byDay = useMemo(() => {
    const out = [];
    dayGames.forEach((m) => { const k = dayKey(m.date); if (!out.length || out[out.length - 1].k !== k) out.push({ k, d: m.date, games: [] }); out[out.length - 1].games.push(m); });
    return out;
  }, [dayGames]);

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

  const groupsFor = (data?.group_tables || []).filter((g) => !active || g.group.startsWith(active));
  // A remembered "Tables" view on a tournament without groups falls back to Matches.
  const shownTab = tab === "tables" && data && groupsFor.length === 0 ? "matches" : tab;
  const played = data?.totals?.played ?? matches.filter(hasScore).length;
  const total = data?.totals?.matches ?? matches.length;
  const pct = total ? Math.round((played / total) * 100) : 0;
  const goals = matches.filter(hasScore).reduce((s, m) => s + m.home_score + m.away_score, 0);
  const confirmed = confirmedTeams(t?.description);
  const teamsFromGames = new Set(matches.flatMap((m) => [`${catOf(m.stage)}|${m.home_team}`, `${catOf(m.stage)}|${m.away_team}`])).size;
  const teams = teamsFromGames || confirmed.groups.reduce((n, g) => n + g.teams.length, 0);
  const st = t ? liveStatus(t, played, total) : "";

  const shareGroup = async (g) => {
    const canvas = await renderTableCard({
      title: `${t.name} — ${g.group}`,
      subtitle: "Group table",
      rows: g.rows.map((r) => ({ ...r, logo: "" })),
    }, "Results entered by KHU Live");
    return shareCanvas(canvas, `${slug(t.name)}-${slug(g.group)}.png`, shareText(`${t.name} — ${g.group}`));
  };

  const dayChip = (k) => {
    if (k === "all") return "All";
    if (!k) return "TBC";
    return k === todayKey() ? "Today" : dayLabel(k, { weekday: "short", day: "numeric" });
  };

  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      {error ? (
        <ErrorState title="Something went wrong" message={error} />
      ) : !data ? (
        <LoadingState message="Loading tournament..." />
      ) : (
        <>
          <header className={`cx-hero cx-hero-${st}`}>
            <div className="cx-hero-top">
              <span className={`cx-pill cx-pill-${st}`}>{st === "ongoing" && <i className="cx-dot" />}{STATUS_LABEL[st] || t.status}{data.live_count > 0 ? ` · ${data.live_count} ${data.live_count === 1 ? "game" : "games"} on` : ""}</span>
              <span className="cx-hero-dates">{dateRange(t)}</span>
            </div>
            <h2 className="cx-hero-name">{t.name}</h2>
            {t.venue && <div className="cx-hero-venue"><PinIcon size={14} />{t.venue}</div>}
            <div className="cx-stats">
              <div><b>{played}</b><span>Played</span></div>
              <div><b>{Math.max(0, total - played)}</b><span>To play</span></div>
              <div><b>{goals}</b><span>Goals</span></div>
              <div><b>{teams}</b><span>Teams</span></div>
            </div>
            <div className="cx-hero-bar" aria-label={`${pct}% of matches played`}><span style={{ width: `${pct}%` }} /></div>
            {confirmed.text && (
              <button type="button" className={`cx-desc ${showDesc ? "open" : ""}`} onClick={() => setShowDesc((v) => !v)} aria-expanded={showDesc}>
                {confirmed.text}
              </button>
            )}
          </header>

          {champions.length > 0 && (
            <div className="tv-champs">
              {champions.map((c) => (
                <div key={c.cat} className="tv-champ">
                  <div className="tv-trophy"><TrophyIcon size={24} /></div>
                  <div>
                    <div className="tv-champ-k">{c.cat ? `${c.cat} champions` : "Champions"}</div>
                    <div className="tv-champ-n">{c.team}</div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {cats.length > 1 && (
            <div className="tv-seg" role="tablist" aria-label="Competition">
              {cats.map((c) => (
                <button key={c} role="tab" aria-selected={active === c} className={active === c ? "on" : ""} onClick={() => { setCat(c); setDay(null); }}>{c}</button>
              ))}
            </div>
          )}

          <div className="tv-tabs" role="tablist">
            <button role="tab" aria-selected={shownTab === "matches"} className={shownTab === "matches" ? "on" : ""} onClick={() => setTab("matches")}>Matches</button>
            {groupsFor.length > 0 && (
              <button role="tab" aria-selected={shownTab === "tables"} className={shownTab === "tables" ? "on" : ""} onClick={() => setTab("tables")}>Tables</button>
            )}
          </div>

          {shownTab === "matches" && (
            matches.length === 0 ? (
              confirmed.groups.length ? (
                <section className="cx-confirmed" aria-label="Confirmed teams">
                  <p className="cx-confirmed-note">Fixtures will appear here once they are announced. Confirmed so far:</p>
                  {teamDivisions(confirmed.groups).map((d) => (
                    <div key={d.name} className="cx-division">
                      <h3 className="cx-division-title">{d.name} <span>{d.total} teams</span></h3>
                      <div className="cx-tables">
                        {d.pools.map((p) => (
                          <section key={p.name || d.name} className="cx-pool">
                            {p.name && <div className="cx-pool-h"><h3>{p.name}</h3></div>}
                            <table className="cx-table">
                              <thead>
                                <tr><th className="cx-tl">Team</th><th>P</th><th>W</th><th>D</th><th>L</th><th>GD</th><th className="cx-pts">Pts</th></tr>
                              </thead>
                              <tbody>
                                {p.teams.map((tm, i) => (
                                  <tr key={tm}>
                                    <td className="cx-tl"><span className="cx-tcell"><span className="cx-pos">{i + 1}</span><span className="cx-tn">{tm}</span></span></td>
                                    <td>0</td><td>0</td><td>0</td><td>0</td><td>0</td><td className="cx-pts">0</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </section>
                        ))}
                      </div>
                    </div>
                  ))}
                </section>
              ) : (
                <ErrorState title="No matches yet" message="Fixtures and results will appear here once they are added." compact />
              )
            ) : (
              <>
                <div className="cx-chips" role="group" aria-label="Choose a day">
                  {teamList.length > 2 && (
                    <label className={`cx-team-pick ${pick ? "on" : ""}`}>
                      {pick && <Flag name={pick} size="xs" />}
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
                {byDay.length === 0 && <ErrorState title="No games" message="No games on this day." compact />}
                {byDay.map((d) => (
                  <section key={d.k || "tbc"} className="cx-day">
                    <h3 className="cx-day-h">
                      {d.k === todayKey() ? "Today · " : ""}{dayLabel(d.d)}
                      <span>{d.games.filter(hasScore).length}/{d.games.length} played</span>
                    </h3>
                    <div className="cx-grid">
                      {d.games.map((m) => <MatchCard key={m.match_id} m={m} onWatch={setWatching} onOpen={setSheet} />)}
                    </div>
                  </section>
                ))}
              </>
            )
          )}

          {shownTab === "tables" && (
            <div className="cx-tables">
              {groupsFor.map((g) => (
                <section key={g.group} className="cx-pool">
                  <div className="cx-pool-h">
                    <h3>{active && g.group.startsWith(active) ? g.group.slice(active.length).trim() || g.group : g.group}</h3>
                    <ShareButton label="Share" onShare={() => shareGroup(g)} />
                  </div>
                  <table className="cx-table">
                    <thead>
                      <tr><th className="cx-tl">Team</th><th>P</th><th>W</th><th>D</th><th>L</th><th>GD</th><th className="cx-pts">Pts</th><th className="cx-hide-xs">Form</th></tr>
                    </thead>
                    <tbody>
                      {g.rows.map((r) => (
                        <tr key={r.team} className={(pick ? r.team === pick : isKenya(r.team)) ? "cx-row-ke" : ""}>
                          <td className="cx-tl"><span className="cx-tcell"><span className="cx-pos">{r.position}</span><Flag name={r.team} size="sm" /><span className="cx-tn">{r.team}</span></span></td>
                          <td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td>
                          <td className={r.goal_diff > 0 ? "cx-gd-p" : r.goal_diff < 0 ? "cx-gd-n" : ""}>{r.goal_diff > 0 ? `+${r.goal_diff}` : r.goal_diff}</td>
                          <td className="cx-pts">{r.points}</td>
                          <td className="cx-hide-xs"><FormDots form={formOf(g.group, r.team)} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              ))}
            </div>
          )}
          {sheet && !watching && <MatchSheet tid={id} m={matches.find((x) => x.match_id === sheet.match_id) || sheet} onClose={closeSheet} onWatch={(m) => setWatching(m)} />}
          {watching && watching.highlight && <HighlightModal m={watching} onClose={() => setWatching(null)} />}
        </>
      )}
    </div>
  );
}
