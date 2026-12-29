import { isoDay } from "./khuDate";

/**
 * What a league season comes to in numbers: for one club, or for the league as a whole. Everything is counted from the
 * games. (Checked on 29 December 2026: the tables counted this way are KHU's own in all eight leagues.)
 */

const byDay = (a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0);
/** The Monday of a day's week: a weekend's games, and a midweek one before them, count as one round. */
const weekOf = (day) => {
  const d = new Date(`${day}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
};

/** The played games with a readable date, oldest first. */
function played(games) {
  return (games || []).filter((g) => g.home_score != null && g.away_score != null && isoDay(g.date))
    .map((g) => ({ ...g, day: isoDay(g.date), home_score: Number(g.home_score), away_score: Number(g.away_score) })).sort(byDay);
}

function add(rows, g) {
  [[g.home_team, g.home_score, g.away_score], [g.away_team, g.away_score, g.home_score]].forEach(([team, gf, ga]) => {
    const r = rows.get(team) || { team, p: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0, gd: 0, pts: 0 };
    r.p += 1; r.gf += gf; r.ga += ga; r.gd += gf - ga;
    r[gf > ga ? "w" : gf < ga ? "l" : "d"] += 1;
    r.pts += gf > ga ? 3 : gf === ga ? 1 : 0;
    rows.set(team, r);
  });
}
const ranked = (rows) => [...rows.values()].sort((a, b) => b.pts - a.pts || b.gd - a.gd || b.gf - a.gf || a.team.localeCompare(b.team));

/** {rounds: [last day of each], paths: Map club -> [{day, place}] after each round since its first game, table}. clubs:
 *  those in KHU's table; a club that dropped out is not ranked, but its games count for the others, as at KHU. */
function rounds(list, clubs) {
  const rows = new Map(), days = [], paths = new Map(), order = () => ranked(rows).filter((r) => !clubs || clubs.has(r.team));
  list.forEach((g, i) => {
    add(rows, g);
    if (i + 1 < list.length && weekOf(list[i + 1].day) === weekOf(g.day)) return;
    days.push(g.day);
    order().forEach((r, at) => paths.set(r.team, [...(paths.get(r.team) || []), { day: g.day, place: at + 1 }]));
  });
  return { rounds: days, paths, table: order() };
}

/** One club's games as it saw them: [{day, opponent, home, gf, ga, game}]. */
const sideOf = (list, club) => list.filter((g) => g.home_team === club || g.away_team === club).map((g) => {
  const home = g.home_team === club;
  return { day: g.day, opponent: home ? g.away_team : g.home_team, home, gf: home ? g.home_score : g.away_score, ga: home ? g.away_score : g.home_score, game: g };
});

/** The longest run of games that keep to something: {n, from, to} or null. */
function run(games, keeps) {
  let best = null, start = 0;
  games.forEach((g, i) => {
    if (!keeps(g)) start = i + 1;
    else if (!best || i - start + 1 > best.n) best = { n: i - start + 1, from: games[start].day, to: g.day };
  });
  return best;
}
const top = (list, key) => list.reduce((best, x) => (best && key(best) >= key(x) ? best : x), null);
const place = (table, r, key, up = true) => 1 + table.filter((x) => (up ? x[key] > r[key] : x[key] < r[key])).length;

/** Goals by player, of one club or of all: [{name, team, goals}], most first. */
function scorersOf(list, club) {
  const by = new Map();
  list.forEach((g) => (g.scorers || []).forEach((s) => {
    const team = s.team === "home" ? g.home_team : g.away_team, name = (s.player_name || "").trim();
    if (!name || (club && team !== club)) return;
    const k = `${team}|${name.toLowerCase()}`;
    by.set(k, { name, team, goals: (by.get(k)?.goals || 0) + 1 });
  }));
  return [...by.values()].sort((a, b) => b.goals - a.goals || a.name.localeCompare(b.name));
}

/** What both kinds have. table: KHU's, for who is in it. over: all but a game or two are played (everybody plays everybody twice). */
function base(list, table) {
  const r = rounds(list, table?.length ? new Set(table.map((x) => x.team)) : null), n = r.table.length;
  return { ...r, clubs: n, over: list.length >= 0.95 * n * (n - 1), games: list.length, goals: list.reduce((s, g) => s + g.home_score + g.away_score, 0) };
}
const ENOUGH = 5; // games; fewer say little

/** past: the season is over, and only counts when it comes out as in KHU's table: of some old ones we lack games. */
export function clubReview(games, club, table, past = false) {
  const list = played(games), all = base(list, table), row = all.table.find((r) => r.team === club);
  if (!row || row.p < ENOUGH) return null;
  const khu = table?.find((r) => r.team === club), at = all.table.indexOf(row) + 1;
  const same = !khu || (Number(khu.position) === at && Number(khu.points) === row.pts);
  if (past && !same) return null;
  const mine = sideOf(list, club);
  const part = (home) => mine.filter((g) => g.home === home).reduce((s, g) => { s[g.gf > g.ga ? "w" : g.gf < g.ga ? "l" : "d"] += 1; return s; }, { w: 0, d: 0, l: 0 });
  const wins = mine.filter((g) => g.gf > g.ga), scorers = scorersOf(list, club);
  return {
    ...row, club, clubs: all.clubs, over: past || all.over,
    ...(same ? { place: at, path: all.paths.get(club) } : { place: Number(khu.position), pts: Number(khu.points), path: [] }), // points taken off by KHU: its word counts
    attack: place(all.table, row, "gf"), defence: place(all.table, row, "ga", false),
    leagueRate: all.goals / all.games / 2,
    cleanSheets: mine.filter((g) => g.ga === 0).length,
    bestWin: top(wins, (g) => (g.gf - g.ga) * 100 + g.gf), bestDraw: wins.length ? null : top(mine.filter((g) => g.gf === g.ga), (g) => g.gf),
    unbeaten: run(mine, (g) => g.gf >= g.ga), winning: run(mine, (g) => g.gf > g.ga), home: part(true), away: part(false),
    scorers, named: scorers.reduce((s, x) => s + x.goals, 0),
  };
}

export function leagueReview(games, table, past = false) {
  const list = played(games), all = base(list, table);
  if (list.length < ENOUGH * 4 || (table?.length && table[0].team !== all.table[0]?.team)) return null;
  const clubs = all.table.map((r) => ({ team: r.team, mine: sideOf(list, r.team) }));
  const scorers = scorersOf(list), of = (test) => list.filter(test).length;
  const longest = (keeps) => top(clubs.map((c) => ({ team: c.team, ...(run(c.mine, keeps) || { n: 0 }) })), (r) => r.n);
  const most = Math.max(...all.table.map((r) => r.gf)), least = Math.min(...all.table.map((r) => r.ga)), having = (key, n) => all.table.filter((r) => r[key] === n).map((r) => r.team).join(", ");
  const margin = (g) => Math.abs(g.home_score - g.away_score), total = (g) => g.home_score + g.away_score;
  return {
    clubs: all.clubs, over: past || all.over, games: all.games, goals: all.goals, table: all.table, rounds: all.rounds,
    paths: all.table.map((r) => ({ team: r.team, path: all.paths.get(r.team) })),
    homeWins: of((g) => g.home_score > g.away_score), draws: of((g) => g.home_score === g.away_score), awayWins: of((g) => g.home_score < g.away_score),
    biggestWin: top(list, (g) => margin(g) * 100 + total(g)), mostGoals: top(list, total),
    unbeaten: longest((g) => g.gf >= g.ga), winning: longest((g) => g.gf > g.ga),
    attack: { n: most, teams: having("gf", most) }, defence: { n: least, teams: having("ga", least) },
    cleanSheets: top(clubs.map((c) => ({ team: c.team, n: c.mine.filter((g) => g.ga === 0).length })), (r) => r.n),
    scorers, named: scorers.reduce((s, x) => s + x.goals, 0),
  };
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
export const monthOf = (day) => MONTHS[Number(day.slice(5, 7)) - 1] || "";

/** One line about a club's way through the table, the best there is to say. ord: 2 -> "2nd". */
export function pathLine({ path, place: now, clubs }, ord) {
  const first = path.filter((x) => x.place === 1).length, low = Math.max(...path.map((x) => x.place));
  if (first === path.length) return "Top of the table from start to finish";
  if (first > 2 || (first && now === 1)) return `Top of the table after ${first} of ${path.length} weekends`;
  if (low - now >= 3) return `From ${ord(low)} up to ${ord(now)}`;
  if (low <= Math.ceil(clubs / 2)) return `Never below ${ord(low)}`;
  const best = path.reduce((a, b) => (b.place <= a.place ? b : a));
  if (best.place < now) return `As high as ${ord(best.place)}, in ${monthOf(best.day)}`;
  return low === now ? `${ord(now)} from start to finish` : `Up to ${ord(now)} by ${monthOf(path[path.length - 1].day)}`;
}
