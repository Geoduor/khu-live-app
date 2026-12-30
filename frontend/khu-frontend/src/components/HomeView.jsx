import { useContext, useEffect, useMemo, useState } from "react";
import { TrophyIcon } from "./Icons";
import TeamLogo from "./TeamLogo";
import SponsorSlot from "./SponsorSlot";
import { shortHeadline } from "./RoundupLink";
import { HomeNews } from "./KhuNews";
import HomeKenya from "./HomeKenya";
import HomeSeason from "./HomeSeason";
import { PredictLink } from "./ReviewLink";
import HighlightsCarousel from "./HighlightsCarousel";
import AppLink from "./AppLink";
import { cardLabel } from "./LeaguePills";
import { placesOnly, winnerOf } from "./MatchRows";
import { clockText } from "../utils/clock";
import { myGames } from "../utils/ground";
import { parseKhuDate } from "../utils/khuDate";
import { canPredict } from "../utils/predict";
import { OpenPageContext, FollowContext, OpenVersusContext } from "../utils/navContext";
import { buildHash } from "../utils/tabHash";
import { getAllStandings, peekAllStandings, getLatestRoundup, getHighlights, getOnThisDay, peekLeaders, leadersOf, peekLatestRoundup, peekHighlights, peekOnThisDay } from "../api";

/*
 * Home screen: calm, few words, nothing in long lists.
 *
 *   1. Highlight videos that move on by themselves (tap to play), with a live
 *      match as the first card; without videos, one featured match instead.
 *   2. Four tiles: last matchday, next matchday, the weekend round-up and your
 *      team. Each opens the full page for it.
 *      Under them the way to the score predictions, while there is a game to predict.
 *   3. Kenya's national teams, from a month before a tournament until it is over (HomeKenya.jsx).
 *   4. Between two seasons, each club's season in numbers (HomeSeason.jsx).
 *   5. Results and fixtures as small side-scrolling cards, so a busy weekend
 *      never makes the page longer.
 *   6. The top of the main tables, with all eight a tap away.
 *   7. Games of earlier seasons played on this day, and the two newest posts of KHU's own website (KhuNews.jsx).
 * Everything that opens a page is a real link (AppLink): this screen is also drawn on the server, so it can be
 * read and used before the app has loaded (docs/HOME_PAGE.md).
 * Sharing, favourite stars and full match details stay on the match page and
 * in the Results / Fixtures tabs.
 */

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAY_MS = 86400000;

/** KHU dates ("13-12-2026 11:00", "2026-12-13", …) as a Date, or null. */
export { parseKhuDate };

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

/** Today as the server names it: "01-07". Yesterday's saved copy is not shown while the new one is on its way. */
const todayKey = () => { const d = new Date(); return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

const LEAGUE_SHORTLIST = 4;
/** The address that opens a match in the app ("/#/?o=match&…"); nothing for a game without a match page. */
const matchLink = (url) => (url ? buildHash({ tab: "home", overlay: { type: "match", url } }) || "/results/" : undefined);

function Crests({ list }) {
  const seen = new Set();
  const teams = [];
  list.forEach(({ m }) => {
    [[m.home_team, m.home_logo_url], [m.away_team, m.away_logo_url]].forEach(([n, l]) => {
      if (n && !seen.has(n) && teams.length < 4) { seen.add(n); teams.push([n, l]); }
    });
  });
  return (
    <span className="hm-stack" aria-hidden="true">
      {teams.map(([n, l]) => <TeamLogo key={n} src={l} name={n} className="hm-crest" />)}
    </span>
  );
}

/** One game on a small card. mode: "live", "results", "fixtures" or "year" (a game of an earlier season). */
function MiniCard({ m, d, mode, mine, onOpenMatch }) {
  const openVersus = useContext(OpenVersusContext), openPage = useContext(OpenPageContext);
  const versus = openVersus && mode === "year" && !m.match_url && { type: "versus", a: m.home_team, b: m.away_team, league: m.league_short }; // no page of its own: every meeting
  const other = versus || (placesOnly(m) && openPage && { type: "bracket" });
  const info = m.status_info;
  const scored = mode !== "fixtures" && m.home_score != null && m.away_score != null && !(info && info.status !== "awarded");
  const hw = scored && winnerOf(m) === "home";
  const aw = scored && winnerOf(m) === "away";
  const when = mode === "live" ? clockText(m.clock) || "LIVE" : mode === "year" ? String(d?.getFullYear() || "")
    : info && info.status !== "awarded" ? info.status.toUpperCase()
      : mode === "fixtures" ? [dayLabel(d), d && hasTime(d) && hhmm(d)].filter(Boolean).join(", ")
        : `${d ? DAYS[d.getDay()] : ""} · FT`;
  const row = (name, logo, score, won, lost) => (
    <span className={`hm-mrow ${won ? "hm-won" : ""} ${lost ? "hm-lost" : ""}`}>
      <TeamLogo src={logo} name={name} className="hm-crest-sm" />
      <span className="hm-mname">{name}</span>
      {scored && <b>{score}</b>}
    </span>
  );
  return (
    <AppLink className={`hm-mini ${mine ? "hm-mini-mine" : ""} ${mode === "live" ? "hm-mini-live" : ""}`}
      href={other ? buildHash({ tab: "home", overlay: other }) : matchLink(m.match_url)} onOpen={() => (versus ? openVersus(versus) : other ? openPage(other) : onOpenMatch && onOpenMatch(m.match_url))}
      aria-label={m.match_url || other ? `${m.home_team} ${scored ? `${m.home_score}, ${m.away_team} ${m.away_score}` : `versus ${m.away_team}`}` : undefined}>
      <span className="hm-mtop">
        <span className="hm-mleague">{cardLabel(m.league, m.league_short)}</span>
        {mode !== "fixtures" && <span className={`hm-mwhen ${mode === "live" ? "hm-mwhen-live" : ""}`}>{when}</span>}
      </span>
      {row(m.home_team, m.home_logo_url, m.home_score, hw, aw)}
      {row(m.away_team, m.away_logo_url, m.away_score, aw, hw)}
      {mode === "fixtures" && <span className="hm-mwhen hm-mwhen-fix">{when}</span>}
    </AppLink>
  );
}

function Rail({ title, sub, more, moreHref, onMore, items, mode, isMine, onOpenMatch }) {
  if (!items.length) return null;
  return (
    <section className="hm-block" aria-label={title}>
      <div className="hm-shead">
        <h2 className="hm-h">{title}{sub && <small>{sub}</small>}</h2>
        {more && <AppLink className="hm-link" href={moreHref} onOpen={onMore}>{more}</AppLink>}
      </div>
      <div className="hm-rail">
        {items.map((x) => <MiniCard key={keyOf(x.m)} m={x.m} d={x.d} mode={mode} mine={isMine(x.m)} onOpenMatch={onOpenMatch} />)}
      </div>
    </section>
  );
}

function Featured({ m, mode, onOpenMatch }) {
  const openPage = useContext(OpenPageContext), bracket = placesOnly(m) && openPage && { type: "bracket" };
  const d = parseKhuDate(m.date);
  const scored = mode !== "fixtures" && m.home_score != null && m.away_score != null;
  const clock = mode === "live" && clockText(m.clock);
  const label = mode === "live" ? (clock ? `Live, ${clock}` : "Live now") : mode === "results" ? "Result of the weekend" : "Next up";
  const when = mode === "live" ? "" : [dayLabel(d), mode === "fixtures" && d && hasTime(d) ? hhmm(d) : ""].filter(Boolean).join(" · ");
  return (
    <AppLink className={`hm-hero ${mode === "live" ? "hm-hero-live" : ""}`}
      href={bracket ? buildHash({ tab: "home", overlay: bracket }) : matchLink(m.match_url)} onOpen={() => (bracket ? openPage(bracket) : onOpenMatch && onOpenMatch(m.match_url))}>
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
      <span className="hm-hero-foot">{[m.league, m.venue, mode === "live" && m.video && "Live stream"].filter(Boolean).join(" · ")}</span>
    </AppLink>
  );
}

/** The results of all leagues in one list, the newest first (the answer has them league by league). */
function newestFirst(list) {
  return (list || []).map((m) => ({ m, t: parseKhuDate(m.date)?.getTime() || 0 })).sort((a, b) => b.t - a.t).map((x) => x.m);
}

export default function HomeView({ leagues, loadingLeagues, onSelectLeague, fixtures, results, live, loadingFixtures, loadingResults,
  onOpenMatch, onOpenTeam, favoriteList, onOpenBracket, onOpenNews, onGoToResults, onGoToFixtures, onGoToCups, onOpenKenya, onFollowTeams }) {
  const liveList = useMemo(() => (live?.live || []).filter((m) => m.home_team), [live]);
  const resultList = useMemo(() => newestFirst(results?.results), [results]);
  const fixtureList = useMemo(() => (fixtures?.fixtures || []).filter((m) => m && m.home_team), [fixtures]);

  const lastDay = useMemo(() => matchday(resultList, true), [resultList]);
  const nextDay = useMemo(() => matchday(fixtureList, false), [fixtureList]);

  const order = useMemo(() => {
    const o = {};
    leagues.forEach((l, i) => { o[l.short] = i; });
    return o;
  }, [leagues]);
  const rank = (m) => (m.league_short in order ? order[m.league_short] : 99);
  const byLeague = (list) => [...list].sort((a, b) => rank(a.m) - rank(b.m) || a.d - b.d);

  // The featured match: live first; otherwise whichever matchday is nearer to today
  // (the last results early in the week, the next fixtures nearer the weekend),
  // taking the highest league, then the biggest win or the first kick-off.
  const featured = useMemo(() => {
    if (liveList.length) return { m: liveList[0], mode: "live" };
    const now = Date.now();
    const since = lastDay.length ? now - Math.max(...lastDay.map((x) => x.d.getTime())) : Infinity;
    const until = nextDay.length ? Math.min(...nextDay.map((x) => x.d.getTime())) - now : Infinity;
    const mode = until < since ? "fixtures" : "results";
    const pool = mode === "results" ? lastDay : nextDay;
    if (!pool.length) return null;
    const margin = (x) => (x.m.home_score != null && x.m.away_score != null ? Math.abs(x.m.home_score - x.m.away_score) : 0);
    const best = [...pool].sort((a, b) => rank(a.m) - rank(b.m) || (mode === "results" ? margin(b) - margin(a) : a.d - b.d))[0];
    return { m: best.m, mode };
  }, [liveList, lastDay, nextDay, order]); // eslint-disable-line react-hooks/exhaustive-deps

  const lastGoals = lastDay.reduce((n, x) => n + (Number(x.m.home_score) || 0) + (Number(x.m.away_score) || 0), 0);
  const firstNext = nextDay.length ? nextDay.reduce((a, x) => (x.d < a.d ? x : a), nextDay[0]) : null;

  // League leaders, the latest round-up and the videos (one cached request each; the page works
  // without them). Each opens with this phone's last copy, then refreshes.
  const roundupOk = (d) => (d && /^\/news\/[a-z0-9-]{1,90}$/.test(d.url || "") ? d : null);
  const videosOf = (d) => (Array.isArray(d?.videos) ? d.videos : []);
  const [leaders, setLeaders] = useState(() => peekLeaders());
  const [tables, setTables] = useState(() => peekAllStandings());
  const [roundup, setRoundup] = useState(() => roundupOk(peekLatestRoundup()));
  const [videos, setVideos] = useState(() => videosOf(peekHighlights()));
  const [thisDay, setThisDay] = useState(() => peekOnThisDay());
  useEffect(() => {
    let alive = true;
    getAllStandings()
      .then((d) => { if (alive) { setLeaders(leadersOf(d)); setTables(d); } })
      .catch(() => {});
    getLatestRoundup()
      .then((d) => { if (alive && roundupOk(d)) setRoundup(d); })
      .catch(() => {});
    getHighlights()
      .then((d) => { if (alive) setVideos(videosOf(d)); })
      .catch(() => {});
    getOnThisDay()
      .then((d) => { if (alive) setThisDay(d); })
      .catch(() => {});
    return () => { alive = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Your team tile: the first followed team, with its next match (or last result).
  const favs = favoriteList || [];
  const myTeam = useMemo(() => {
    const f = favs[0];
    if (!f) return null;
    const on = liveList.find((m) => involves(m, f));
    const next = on ? null : fixtureList.find((m) => involves(m, f));
    const last = on || next ? null : resultList.find((m) => involves(m, f));
    const m = on || next || last;
    if (!m) return { ...f, logo: "", line1: "No matches listed yet", line2: "" };
    const home = involves({ ...m, away_team_url: "", away_team: "" }, f);
    const opp = home ? m.away_team : m.home_team;
    const d = parseKhuDate(m.date);
    if (next) return { ...f, logo: home ? m.home_logo_url : m.away_logo_url, line1: `Next · ${dayLabel(d)}`, line2: `v ${opp}` };
    const mine = home ? m.home_score : m.away_score;
    const theirs = home ? m.away_score : m.home_score;
    const res = on ? "Live now ·" : mine > theirs ? "Won" : mine < theirs ? "Lost" : "Drew";
    return { ...f, logo: home ? m.home_logo_url : m.away_logo_url, line1: `${res} ${mine}–${theirs}`, line2: `v ${opp}` };
  }, [favs, liveList, fixtureList, resultList]); // eslint-disable-line react-hooks/exhaustive-deps
  const followed = useContext(FollowContext)?.matches || {};
  const isMine = (m) => Boolean(followed[m.match_url]) || favs.some((f) => involves(m, f));

  const [allLeagues, setAllLeagues] = useState(false);
  const shownLeagues = allLeagues ? leagues : leagues.slice(0, LEAGUE_SHORTLIST);
  const nationals = leagues.filter((l) => l.short.startsWith("NLM"));

  const openPage = useContext(OpenPageContext);
  const toScore = myGames().filter((g) => !g.over); // games whose score is entered on this phone
  const liveRest = liveList.slice(1).map((m) => ({ m, d: parseKhuDate(m.date) }));

  return (
    <div className="hm">
      <h1 className="sr-only">Kenya hockey scores, fixtures and league tables</h1>
      {toScore.length > 0 && openPage && (
        <button type="button" className="btn-main hm-score" onClick={() => openPage({ type: "ground" })}>{toScore.length === 1 && toScore[0].title ? `Enter the score: ${toScore[0].title}` : "Enter the scores"}</button>
      )}
      {/* Top of the screen: highlight videos when there are any (a live match leads the
          carousel); otherwise the featured match card as before. */}
      {videos.length > 0 ? (
        <HighlightsCarousel videos={videos}
          lead={featured?.mode === "live" ? <Featured m={featured.m} mode="live" onOpenMatch={onOpenMatch} /> : null} />
      ) : featured && <Featured m={featured.m} mode={featured.mode} onOpenMatch={onOpenMatch} />}
      <Rail title="Also live" items={liveRest} mode="live" isMine={isMine} onOpenMatch={onOpenMatch} />

      <div className="hm-tiles">
        <AppLink className="hm-tile" href="/results/" onOpen={onGoToResults}>
          <span className="hm-tk">Last matchday</span>
          {lastDay.length ? (
            <>
              <span className="hm-big">{lastDay.length}</span>
              <span className="hm-sub">{lastDay.length === 1 ? "match" : "matches"} · {lastGoals} goals</span>
            </>
          ) : <span className="hm-sub hm-sub-top">{loadingResults ? "Loading…" : "No results yet"}</span>}
          <span className="hm-tfoot">{lastDay.length > 0 && <Crests list={lastDay} />}<span className="hm-go">Results</span></span>
        </AppLink>

        <AppLink className="hm-tile" href="/fixtures/" onOpen={onGoToFixtures}>
          <span className="hm-tk">Next matchday</span>
          {firstNext ? (
            <>
              <span className="hm-big">{DAYS[firstNext.d.getDay()]} {firstNext.d.getDate()}</span>
              <span className="hm-sub">{nextDay.length} {nextDay.length === 1 ? "match" : "matches"}{hasTime(firstNext.d) ? ` · first ${hhmm(firstNext.d)}` : ""}</span>
            </>
          ) : <span className="hm-sub hm-sub-top">{loadingFixtures ? "Loading…" : "Fixtures not out yet"}</span>}
          <span className="hm-tfoot">{nextDay.length > 0 && <Crests list={nextDay} />}<span className="hm-go">Fixtures</span></span>
        </AppLink>

        {roundup ? (
          <a className="hm-tile hm-tile-dark" href={roundup.url}>
            <span className="hm-tk">Weekend round-up</span>
            <span className="hm-ttitle">{shortHeadline(roundup.title)}</span>
            <span className="hm-tfoot"><span className="hm-go">Read</span></span>
          </a>
        ) : (
          <AppLink className="hm-tile hm-tile-dark" href="/tournaments/" onOpen={onGoToCups}>
            <span className="hm-tk">Cups &amp; history</span>
            <span className="hm-ttitle">Tournaments and champions</span>
            <span className="hm-tfoot"><span className="hm-go">Open</span></span>
          </AppLink>
        )}

        {myTeam ? (
          <button className="hm-tile" onClick={() => onOpenTeam(myTeam.team_url, myTeam.team_name)}>
            <span className="hm-tk">Your team{favs.length > 1 ? ` · +${favs.length - 1}` : ""}</span>
            <span className="hm-myteam">
              <TeamLogo src={myTeam.logo} name={myTeam.team_name} className="hm-crest-lg" />
              <b>{myTeam.team_name}</b>
            </span>
            <span className="hm-sub">{myTeam.line1}{myTeam.line2 && <><br />{myTeam.line2}</>}</span>
            <span className="hm-tfoot"><span className="hm-go">Team</span></span>
          </button>
        ) : (
          <AppLink className="hm-tile hm-tile-follow" href="/teams/" onOpen={onFollowTeams}>
            <span className="hm-tk">Your team</span>
            <span className="hm-plus" aria-hidden="true">+</span>
            <span className="hm-sub">Follow your club to see its next match here</span>
            <span className="hm-tfoot"><span className="hm-go">Follow</span></span>
          </AppLink>
        )}
      </div>

      {canPredict(fixtureList) && <PredictLink />}
      <HomeKenya onOpen={onOpenKenya} />
      <HomeSeason tables={tables} mine={(r) => favs.some((f) => involves({ home_team: r.team, home_team_url: r.team_url }, f))} />
      <Rail title="Last weekend" sub={spanLabel(lastDay.map((x) => x.d))} more="All results" moreHref="/results/" onMore={onGoToResults}
        items={byLeague(lastDay)} mode="results" isMine={isMine} onOpenMatch={onOpenMatch} />
      <Rail title="Coming up" sub={spanLabel(nextDay.map((x) => x.d))} more="All fixtures" moreHref="/fixtures/" onMore={onGoToFixtures}
        items={byLeague(nextDay)} mode="fixtures" isMine={isMine} onOpenMatch={onOpenMatch} />

      <section className="hm-block" aria-label="Top of the tables">
        <div className="hm-shead">
          <h2 className="hm-h">Top of the tables</h2>
        </div>
        {loadingLeagues ? null : (
          <div className="hm-leagues">
            {shownLeagues.map((l) => {
              const top = leaders[l.key];
              return (
                <AppLink key={l.key} className="hm-league" href={`/leagues/${l.key.replace(/_/g, "-")}`} onOpen={() => onSelectLeague(l.key)}>
                  {top ? <TeamLogo src={top.team_logo_url} name={top.team} className="hm-crest-lg" /> : <span className="hm-crest-lg" />}
                  <span className="hm-league-txt">
                    <span className="hm-league-name">{l.name.replace("National League Men — ", "National League · ").replace(/ Zone$/, "")}</span>
                    {top && <span className="hm-leader-name">{top.team}</span>}
                  </span>
                  {top && <span className="hm-pts">{top.points}<small>pts</small></span>}
                </AppLink>
              );
            })}
            {allLeagues && nationals.length > 0 && (
              <button className="hm-league" onClick={onOpenBracket}>
                <span className="hm-crest-lg hm-cup" aria-hidden="true"><TrophyIcon size={20} /></span>
                <span className="hm-league-txt"><span className="hm-league-name">National League play-offs</span></span>
              </button>
            )}
            {leagues.length > LEAGUE_SHORTLIST && (
              <AppLink className="hm-league hm-league-more" href="/leagues/" role="button" aria-expanded={allLeagues} onOpen={() => setAllLeagues((v) => !v)}>
                {allLeagues ? "Show fewer" : `See all ${leagues.length} leagues`}
              </AppLink>
            )}
          </div>
        )}
      </section>

      {thisDay?.day === todayKey() && (
        <Rail title="On this day" sub={`${Number(thisDay.day.slice(3))} ${MONTHS[Number(thisDay.day.slice(0, 2)) - 1]} in earlier years`} mode="year" isMine={isMine} onOpenMatch={onOpenMatch}
          items={(thisDay.games || []).slice(0, 8).map((m) => ({ m, d: parseKhuDate(m.date) }))} />
      )}

      <HomeNews onOpenNews={onOpenNews} />

      <div className="hm-block"><SponsorSlot /></div>

      <p className="hm-about">
        KHU Live is a free fan app for Kenya hockey: live scores, results, fixtures and tables for the Premier League, Super League
        and National League, men and women. It is unofficial and not run by the Kenya Hockey Union.
      </p>
    </div>
  );
}
