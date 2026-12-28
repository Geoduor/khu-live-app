// Fetches what the home screen shows and shortens it to what the first screen needs (docs/HOME_PAGE.md).
import { parseKhuDate } from "../src/utils/khuDate";
import { soon } from "../src/utils/kenya";
import { API_BASE, leadersOf } from "../src/api";

const DAY_MS = 86400000;
const HOUR_MS = 3600000;
const TIMEOUT_MS = 9000; // nobody waits for this: the page people see is the last good one

async function ask(path) {
  const r = await fetch(API_BASE + path, { signal: AbortSignal.timeout(TIMEOUT_MS), headers: { accept: "application/json" } });
  if (!r.ok) throw new Error(`${path} answered ${r.status}`);
  return r.json();
}
// A part the page can do without: one more try, then left out.
const askNicely = (path) => ask(path).catch(() => ask(path)).catch((e) => { console.warn("home page, left out:", e.message); return null; });

/** The nearest matchday (as the home screen counts it, three days) and at least a dozen games for the score ticker. */
export function nearest(list, newestFirst) {
  const games = (list || [])
    .filter((m) => m && m.home_team && m.away_team)
    .map((m) => ({ m, t: parseKhuDate(m.date)?.getTime() }))
    .filter((x) => x.t)
    .sort((a, b) => (newestFirst ? b.t - a.t : a.t - b.t));
  return games.filter((x, i) => i < 12 || Math.abs(x.t - games[0].t) < 3 * DAY_MS).slice(0, 60).map((x) => x.m);
}

/**
 * {at, data, leaders}, the shape src/api.js opens with. Throws when a part the page needs is missing, so the last
 * good page stays up. `at` is rounded down to the hour: the page then only changes when the scores do.
 */
export async function gather(now = Date.now()) {
  const [leagues, results, tables, fixtures, roundup, highlights, kenya] = await Promise.all([
    ask("/api/leagues"), ask("/api/results"), ask("/api/standings/all"),
    askNicely("/api/fixtures"), askNicely("/api/roundups/latest"), askNicely("/api/highlights/latest"),
    askNicely("/api/kenya"),
  ]);
  if (!leagues.leagues?.length) throw new Error("no leagues in the answer");

  const leaders = {};
  for (const [key, r] of Object.entries(leadersOf(tables))) leaders[key] = { team: r.team, points: r.points, team_logo_url: r.team_logo_url };

  const data = {
    "/api/leagues": { leagues: leagues.leagues },
    "/api/results": { results: nearest(results.results, true), partial: true },
  };
  if (fixtures) data["/api/fixtures"] = { fixtures: nearest(fixtures.fixtures, false), partial: true };
  if (roundup?.url) data["/api/roundups/latest"] = { slug: roundup.slug, title: roundup.title, days: roundup.days, url: roundup.url };
  if (highlights?.videos?.length) {
    data["/api/highlights/latest"] = { videos: highlights.videos.map((v) => ({ youtube_id: v.youtube_id, title: v.title, subtitle: v.subtitle, credit: v.credit })) };
  }
  // Without the score of a game that is on: this page can be ten minutes old, and the app asks for the score itself.
  const early = (n) => (n?.game?.live ? { ...n, game: { ...n.game, live: undefined } } : n);
  if (soon(kenya).length) data["/api/kenya"] = { next: { team: kenya.next?.team }, teams: kenya.teams.map((t) => ({ ...t, next: early(t.next) })) };
  return { at: Math.floor(now / HOUR_MS) * HOUR_MS, data, leaders };
}
