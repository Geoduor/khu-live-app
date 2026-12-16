import { useEffect, useMemo, useState } from "react";
import TeamLogo from "./TeamLogo";
import RoundupLink from "./RoundupLink";
import SponsorSlot from "./SponsorSlot";
import LoadingState from "./LoadingState";
import { getAllStandings } from "../api";

/*
 * Home screen.
 *
 * Built on the rules the best score apps share (FotMob, Sofascore, Flashscore):
 *   - one featured match at the top, shown large (live first);
 *   - then the matches, one line each, grouped under league headers, with every
 *     score in the same centre column so results scan like a table;
 *   - "when" before "which league": a Results / Fixtures switch (plus Live when
 *     there is live hockey) picks the matchday, leagues are the group headers;
 *   - the user's own teams with something useful (next or last match);
 *   - league tables as a short list with each leader, not a wall of tiles.
 * Sharing, favourite stars and full match details stay one tap away in the
 * match page and the Results / Fixtures tabs.
 */

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAY_MS = 86400000;
const MAX_ROWS = 14;

/** KHU dates ("13-12-2026 11:00", "2026-12-13", …) as a Date, or null. */
export function parseKhuDate(text) {
  const t = String(text || "").trim();
  let m = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?:[ T,]+(\d{1,2}):(\d{2}))?/.exec(t);
  if (m) return new Date(+m[3], +m[2] - 1, +m[1], +(m[4] || 0), +(m[5] || 0));
  m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?/.exec(t);
  if (m) return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0));
  const d = new Date(t);
  return Number.isNaN(d.getTime()) ? null : d;
}

const hasTime = (d) => d && (d.getHours() || d.getMinutes());
const hhmm = (d) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
/** "Sat 13 Dec" */
export const dayLabel = (d) => (d ? `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}` : "");
const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());

/** "Sat 12 – Sun 13 Dec" for the days a set of matches covers. */
export function spanLabel(dates) {
  const ds = dates.filter(Boolean).map(startOfDay).sort((a, b) => a - b);
  if (!ds.length) return "";
  const a = ds[0];
  const b = ds[ds.length - 1];
  if (a.getTime() === b.getTime()) return dayLabel(a);
  if (a.getMonth() === b.getMonth()) return `${DAYS[a.getDay()]} ${a.getDate()} – ${dayLabel(b)}`;
  return `${dayLabel(a)} – ${dayLabel(b)}`;
}

const looseName = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
const cleanUrl = (u) => String(u || "").split("?")[0].replace(/\/+$/, "");
const keyOf = (m) => `${m.league_short}|${m.home_team}|${m.away_team}|${m.date}`;

function involves(m, fav) {
  const u = cleanUrl(fav.team_url);
  if (u && (cleanUrl(m.home_team_url) === u || cleanUrl(m.away_team_url) === u)) return true;
  const n = looseName(fav.team_name);
  return Boolean(n) && (looseName(m.home_team) === n || looseName(m.away_team) === n);
}

/** One matchday: every match within 3 days of the anchor (the latest result or the next fixture). */
function matchday(list, newestFirst) {
  const dated = list.map((m) => ({ m, d: parseKhuDate(m.date) })).filter((x) => x.d);
  if (!dated.length) return [];
  const anchor = dated.reduce((acc, x) => (newestFirst ? (x.d > acc ? x.d : acc) : (x.d < acc ? x.d : acc)), dated[0].d);
  const a = startOfDay(anchor).getTime();
  return dated.filter((x) => {
    const t = startOfDay(x.d).getTime();
    return newestFirst ? t > a - 3 * DAY_MS && t <= a : t >= a && t < a + 3 * DAY_MS;
  });
}

function ScoreOrTime({ m, d, mode }) {
  const info = m.status_info;
  if (info && info.status === "postponed") return <span className="hm-sc hm-sc-note">P–P</span>;
  if (info && info.status !== "awarded") return <span className="hm-sc hm-sc-note">{info.status.slice(0, 4).toUpperCase()}</span>;
  if (mode !== "fixtures" && m.home_score != null && m.away_score != null) {
    return (
      <span className={`hm-sc ${mode === "live" ? "hm-sc-live" : ""}`}>
        {m.home_score}<i>–</i>{m.away_score}
      </span>
    );
  }
  return <span className="hm-sc hm-sc-time">{d && hasTime(d) ? hhmm(d) : "vs"}</span>;
}

function MatchRow({ m, d, mode, mine, onOpenMatch }) {
  const done = mode !== "fixtures" && m.home_score != null && m.away_score != null;
  const hw = done && m.home_score > m.away_score;
  const aw = done && m.away_score > m.home_score;
  const open = () => m.match_url && onOpenMatch && onOpenMatch(m.match_url);
  return (
    <button type="button" className={`hm-row ${mine ? "hm-row-mine" : ""}`} onClick={open} disabled={!m.match_url}
      aria-label={`${m.home_team} ${done ? `${m.home_score} ${m.away_team} ${m.away_score}` : `versus ${m.away_team}`}`}>
      <span className={`hm-team hm-home ${done && !hw && !(m.home_score === m.away_score) ? "hm-lost" : ""} ${hw ? "hm-won" : ""}`}>{m.home_team}</span>
      <TeamLogo src={m.home_logo_url} name={m.home_team} className="hm-crest" />
      <span className="hm-mid">
        <ScoreOrTime m={m} d={d} mode={mode} />
        <span className="hm-day">{mode === "live" ? <b className="hm-live-tag">LIVE</b> : d ? DAYS[d.getDay()] : ""}</span>
      </span>
      <TeamLogo src={m.away_logo_url} name={m.away_team} className="hm-crest" />
      <span className={`hm-team hm-away ${done && !aw && !(m.home_score === m.away_score) ? "hm-lost" : ""} ${aw ? "hm-won" : ""}`}>{m.away_team}</span>
    </button>
  );
}

function Featured({ m, mode, onOpenMatch }) {
  const d = parseKhuDate(m.date);
  const scored = mode !== "fixtures" && m.home_score != null && m.away_score != null;
  const label = mode === "live" ? "Live now" : mode === "results" ? "Result of the weekend" : "Next up";
  const when = mode === "live" ? "" : [dayLabel(d), mode === "fixtures" && d && hasTime(d) ? hhmm(d) : ""].filter(Boolean).join(" · ");
  return (
    <button type="button" className={`hm-hero ${mode === "live" ? "hm-hero-live" : ""}`}
      onClick={() => m.match_url && onOpenMatch && onOpenMatch(m.match_url)} disabled={!m.match_url}>
      <span className="hm-hero-top">
        <span className="hm-hero-k">{mode === "live" && <span className="pulse-dot" />}{label}</span>
        <span className="hm-hero-when">{mode === "results" ? `Full time${when ? ` · ${when}` : ""}` : when}</span>
      </span>
      <span className="hm-hero-board">
        <span className="hm-hero-team">
          <TeamLogo src={m.home_logo_url} name={m.home_team} className="hm-hero-crest" />
          <span>{m.home_team}</span>
        </span>
        <span className="hm-hero-score">
          {scored ? <>{m.home_score}<i>–</i>{m.away_score}</> : <span className="hm-hero-vs">vs</span>}
        </span>
        <span className="hm-hero-team">
          <TeamLogo src={m.away_logo_url} name={m.away_team} className="hm-hero-crest" />
          <span>{m.away_team}</span>
        </span>
      </span>
      <span className="hm-hero-foot">{[m.league, m.venue].filter(Boolean).join(" · ")}</span>
    </button>
  );
}

export default function HomeView({ leagues, loadingLeagues, onSelectLeague, fixtures, results, live, loadingFixtures, loadingResults,
  onOpenMatch, onOpenTeam, favoriteList, onOpenBracket, onGoToResults, onGoToFixtures }) {
  const liveList = useMemo(() => (live?.live || []).filter((m) => m.home_team), [live]);
  const resultList = useMemo(() => results?.most_recent || results?.results || [], [results]);
  const fixtureList = useMemo(() => (fixtures?.fixtures || []).filter((m) => m && m.home_team), [fixtures]);

  const lastDay = useMemo(() => matchday(resultList, true), [resultList]);
  const nextDay = useMemo(() => matchday(fixtureList, false), [fixtureList]);

  // Which matchday to open on: live hockey first; otherwise whichever of the last
  // results and the next fixtures is nearer to today.
  const defaultMode = useMemo(() => {
    if (liveList.length) return "live";
    if (!nextDay.length) return "results";
    if (!lastDay.length) return "fixtures";
    const now = Date.now();
    const since = now - Math.max(...lastDay.map((x) => x.d.getTime()));
    const until = Math.min(...nextDay.map((x) => x.d.getTime())) - now;
    return until < since ? "fixtures" : "results";
  }, [liveList, lastDay, nextDay]);
  const [picked, setPicked] = useState(null);
  const mode = picked && (picked !== "live" || liveList.length) ? picked : defaultMode;

  const order = useMemo(() => {
    const o = {};
    leagues.forEach((l, i) => { o[l.short] = i; });
    return o;
  }, [leagues]);
  const rank = (m) => (m.league_short in order ? order[m.league_short] : 99);

  const rows = useMemo(() => {
    if (mode === "live") return liveList.map((m) => ({ m, d: parseKhuDate(m.date) }));
    return mode === "results" ? lastDay : nextDay;
  }, [mode, liveList, lastDay, nextDay]);

  // Featured match: the first live match; otherwise the top-flight match of the matchday
  // (biggest win for results, the first kick-off for fixtures).
  const featured = useMemo(() => {
    if (!rows.length) return null;
    const scored = (x) => (x.m.home_score != null && x.m.away_score != null ? Math.abs(x.m.home_score - x.m.away_score) : 0);
    return [...rows].sort((a, b) => rank(a.m) - rank(b.m)
      || (mode === "results" ? scored(b) - scored(a) : a.d - b.d))[0];
  }, [rows, mode, order]); // eslint-disable-line react-hooks/exhaustive-deps

  const groups = useMemo(() => {
    const rest = rows.filter((x) => !featured || keyOf(x.m) !== keyOf(featured.m))
      .sort((a, b) => rank(a.m) - rank(b.m) || a.d - b.d)
      .slice(0, MAX_ROWS);
    const out = [];
    rest.forEach((x) => {
      const g = out.find((y) => y.short === x.m.league_short);
      if (g) g.items.push(x);
      else out.push({ short: x.m.league_short, name: x.m.league || x.m.league_short, items: [x] });
    });
    return out;
  }, [rows, featured, order]); // eslint-disable-line react-hooks/exhaustive-deps

  const totalRows = rows.length;
  const span = spanLabel(rows.map((x) => x.d));
  const loading = mode === "results" ? loadingResults : mode === "fixtures" ? loadingFixtures : false;

  // League leaders for the tables list (one cached request; the list still works without it).
  const [leaders, setLeaders] = useState({});
  useEffect(() => {
    let alive = true;
    getAllStandings()
      .then((d) => {
        if (!alive) return;
        const out = {};
        Object.entries(d?.standings || {}).forEach(([k, v]) => {
          const top = (v?.standings || [])[0];
          if (top) out[k] = top;
        });
        setLeaders(out);
      })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  // Your teams: the next match if there is one, otherwise the last result.
  const yourTeams = useMemo(() => (favoriteList || []).map((f) => {
    const next = fixtureList.find((m) => involves(m, f));
    const last = next ? null : resultList.find((m) => involves(m, f));
    const m = next || last;
    let logo = "";
    let line = "No matches listed yet";
    if (m) {
      const home = involves({ ...m, away_team_url: "", away_team: "" }, f);
      const opp = home ? m.away_team : m.home_team;
      logo = home ? m.home_logo_url : m.away_logo_url;
      const d = parseKhuDate(m.date);
      if (next) line = `Next · ${dayLabel(d)} v ${opp}`;
      else {
        const mine = home ? m.home_score : m.away_score;
        const theirs = home ? m.away_score : m.home_score;
        const res = mine > theirs ? "W" : mine < theirs ? "L" : "D";
        line = `${res} ${mine}–${theirs} v ${opp}`;
      }
    }
    return { ...f, logo, line };
  }), [favoriteList, fixtureList, resultList]);

  const favSet = favoriteList || [];
  const isMine = (m) => favSet.some((f) => involves(m, f));

  const nationals = leagues.filter((l) => l.short.startsWith("NLM"));

  return (
    <div className="hm">
      {featured && <Featured m={featured.m} mode={mode} onOpenMatch={onOpenMatch} />}

      <section className="hm-block" aria-label="Matches">
        <div className="hm-seg" role="tablist" aria-label="Matches to show">
          {liveList.length > 0 && (
            <button role="tab" aria-selected={mode === "live"} className={mode === "live" ? "on" : ""} onClick={() => setPicked("live")}>
              <span className="pulse-dot" /> Live <b>{liveList.length}</b>
            </button>
          )}
          <button role="tab" aria-selected={mode === "results"} className={mode === "results" ? "on" : ""} onClick={() => setPicked("results")}>Results</button>
          <button role="tab" aria-selected={mode === "fixtures"} className={mode === "fixtures" ? "on" : ""} onClick={() => setPicked("fixtures")}>Fixtures</button>
        </div>
        {span && mode !== "live" && <div className="hm-span">{mode === "results" ? "Last matchday" : "Next matchday"} · {span}</div>}

        {loading ? (
          <LoadingState message={mode === "results" ? "Loading results..." : "Loading fixtures..."} />
        ) : !rows.length ? (
          <div className="hm-empty">
            {mode === "fixtures" ? "No upcoming fixtures have been published yet." : "No results yet."}
          </div>
        ) : !groups.length ? (
          <div className="hm-empty hm-empty-sm">
            {mode === "live" ? "No other matches are live right now." : mode === "results"
              ? "That was the only match on the last matchday." : "That is the only match on the next matchday so far."}
          </div>
        ) : (
          <div className="hm-groups">
            {groups.map((g) => {
              const lg = leagues.find((l) => l.short === g.short);
              return (
                <div key={g.short} className="hm-group">
                  <div className="hm-ghead">
                    <span className="hm-badge">{g.short}</span>
                    <span className="hm-gname">{lg?.name || g.name}</span>
                    {lg && <button className="hm-glink" onClick={() => onSelectLeague(lg.key)}>Table</button>}
                  </div>
                  {g.items.map((x) => (
                    <MatchRow key={keyOf(x.m)} m={x.m} d={x.d} mode={mode} mine={isMine(x.m)} onOpenMatch={onOpenMatch} />
                  ))}
                </div>
              );
            })}
          </div>
        )}
        {mode !== "live" && rows.length > 0 && (
          <button className="hm-more" onClick={mode === "results" ? onGoToResults : onGoToFixtures}>
            {mode === "results" ? "All results" : "All fixtures"}
            {totalRows > MAX_ROWS + 1 ? ` · ${totalRows - MAX_ROWS - 1} more this matchday` : ""}
          </button>
        )}
      </section>

      <RoundupLink />

      {yourTeams.length > 0 && (
        <section className="hm-block" aria-label="Your teams">
          <h2 className="hm-h">Your teams</h2>
          <div className="hm-teams">
            {yourTeams.map((t) => (
              <button key={t.team_url} className="hm-teamcard" onClick={() => onOpenTeam(t.team_url, t.team_name)}>
                <TeamLogo src={t.logo} name={t.team_name} className="hm-crest" />
                <span className="hm-teamcard-txt">
                  <b>{t.team_name}</b>
                  <span>{t.line}</span>
                </span>
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="hm-block" aria-label="League tables">
        <h2 className="hm-h">League tables</h2>
        {loadingLeagues ? (
          <LoadingState message="Loading leagues..." />
        ) : (
          <div className="hm-leagues">
            {leagues.map((l) => {
              const top = leaders[l.key];
              return (
                <button key={l.key} className="hm-league" onClick={() => onSelectLeague(l.key)}>
                  <span className="hm-badge">{l.short}</span>
                  <span className="hm-league-txt">
                    <span className="hm-league-name">{l.name.replace("National League Men — ", "National League · ").replace(/ Zone$/, "")}</span>
                    {top && (
                      <span className="hm-leader">
                        <TeamLogo src={top.team_logo_url} name={top.team} className="hm-crest-xs" />
                        <span className="hm-leader-name">{top.team}</span>
                      </span>
                    )}
                  </span>
                  {top && <span className="hm-pts">{top.points}<small>pts</small></span>}
                  <span className="hm-chev" aria-hidden="true">›</span>
                </button>
              );
            })}
            {nationals.length > 0 && (
              <button className="hm-league hm-league-extra" onClick={onOpenBracket}>
                <span className="hm-badge hm-badge-gold">🏆</span>
                <span className="hm-league-txt"><span className="hm-league-name">National League playoff bracket</span></span>
                <span className="hm-chev" aria-hidden="true">›</span>
              </button>
            )}
          </div>
        )}
      </section>

      <div className="hm-block"><SponsorSlot /></div>
    </div>
  );
}
