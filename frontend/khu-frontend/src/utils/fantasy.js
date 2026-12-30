import { SHAPES, spots } from "./eleven";

/**
 * Fantasy hockey on this phone: the team on the pitch, what it costs and what it still needs. A team is {shape, places,
 * captain}: the numbers of eleven players, line by line, with 0 for nobody. The rules come with the game (backend:
 * fantasy.py), where every team is checked again. `by`: {number: player}, as the game lists them.
 */
export const WORDS = { GK: "goalkeeper", DEF: "defender", MID: "midfielder", FWD: "forward" };
export const money = (price) => (price ? `${(price / 10).toFixed(1).replace(".0", "")}M` : "0");
export const signed = (n) => (n < 0 ? `−${-n}` : String(n));
export const many = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

export const nobody = () => ({ shape: SHAPES[0], places: Array(11).fill(0), captain: 0 });
export const idsOf = (team) => team.places.filter(Boolean);
export const costOf = (ns, by) => ns.reduce((sum, n) => sum + (by[n]?.price || 0), 0);
const lineAt = (shape) => spots(shape).map((s) => s.code);

/** The players in the lines of a shape; `out`: those for whom there is no room. */
function arrange(ns, shape, by) {
  const lines = lineAt(shape), places = lines.map(() => 0), out = [];
  ns.forEach((n) => { const i = lines.findIndex((pos, k) => !places[k] && pos === by[n]?.pos); if (i < 0) out.push(n); else places[i] = n; });
  return { places, out };
}

/** The team as the server keeps it ({players, captain}) on the pitch. */
export function teamOf(saved, by) {
  const [best] = SHAPES.map((shape) => ({ shape, ...arrange(saved.players, shape, by) })).sort((a, b) => a.out.length - b.out.length);
  return { shape: best.shape, places: best.places, captain: best.places.includes(saved.captain) ? saved.captain : 0 };
}

/** A team that played, to look at: also who plays elsewhere by now has a place. */
export function played(saved, by) {
  const team = teamOf(saved, by), left = saved.players.filter((n) => !team.places.includes(n));
  return { ...team, places: team.places.map((n) => n || left.shift() || 0), captain: saved.captain };
}

/** The same players in another formation. Where a line gets shorter the cheapest go: `out`. */
export function reshape(team, shape, by) {
  const all = idsOf(team), { out } = arrange([...all].sort((a, b) => by[b].price - by[a].price), shape, by);
  return { team: { shape, places: arrange(all.filter((n) => !out.includes(n)), shape, by).places, captain: out.includes(team.captain) ? 0 : team.captain }, out };
}

/** Somebody (0: nobody) on a place. A full team without a captain gets its dearest player. */
export function put(team, at, n, by) {
  const places = team.places.map((x, i) => (i === at ? n : x));
  return withCaptain({ ...team, places, captain: places.includes(team.captain) ? team.captain : 0 }, by);
}
export function withCaptain(team, by) {
  if (team.captain || team.places.includes(0)) return team;
  return { ...team, captain: team.places.reduce((a, b) => ((by[b]?.price || 0) > (by[a]?.price || 0) ? b : a)) };
}

export const same = (team, saved) => Boolean(saved) && team.captain === saved.captain && saved.players.length === idsOf(team).length && saved.players.every((n) => team.places.includes(n));

/** Why a player cannot take a place now: "club" (as many of his club as are allowed), "dear", or "". most: what a team may cost. */
export function hindrance(p, team, at, by, rules, most) {
  const others = team.places.filter((n, i) => n && i !== at);
  if (others.filter((n) => by[n]?.club === p.club).length >= rules.club) return "club";
  return costOf(others, by) + p.price > most ? "dear" : "";
}

/** The players who are not in `base`, the team that plays now, and how many there can be: some more for those who went out of the game. */
export const fresh = (team, base) => idsOf(team).filter((n) => !base.includes(n)).length;
export const freeChanges = (base, by, rules) => rules.changes + base.filter((n) => !by[n] || by[n].out).length;

/** What keeps the team from being saved, in words; "" when nothing does. base: see fresh(), null before the first week. */
export function needs(team, by, rules, base, most) {
  const ns = idsOf(team), gone = ns.find((n) => !by[n] || by[n].out);
  if (gone) return `${by[gone]?.name || "A player"} is not in the game any more. Choose somebody else.`;
  if (ns.length < 11) return `${many(11 - ns.length, "more player")} to choose.`;
  if (costOf(ns, by) > most) return `This team costs ${money(costOf(ns, by) - most)} too much.`;
  const extra = base ? fresh(team, base) - freeChanges(base, by, rules) : 0;
  return extra > 0 ? `${many(extra, "new player")} too many this week.` : "";
}

const TRIES = 30, CLOSE = 6;
/** The empty places filled at random, with players of about the money there is for each; null when it cannot be done. */
export function fill(team, players, by, rules, most, random = Math.random) {
  const lines = lineAt(team.shape), empty = team.places.flatMap((n, i) => (n ? [] : [i])), can = players.filter((p) => !p.out);
  const cheapest = Object.fromEntries(Object.keys(WORDS).map((pos) => [pos, Math.min(...can.filter((p) => p.pos === pos).map((p) => p.price))]));
  let best = null, spent = -1;
  for (let t = 0; t < TRIES; t += 1) {
    const order = empty.map((i) => [random(), i]).sort((a, b) => a[0] - b[0]).map(([, i]) => i);
    let next = team;
    for (let k = 0; k < order.length && next; k += 1) {
      const at = order[k], left = most - costOf(idsOf(next), by), rest = order.slice(k + 1).reduce((sum, i) => sum + cheapest[lines[i]], 0), share = left / (order.length - k);
      const now = next, fits = can.filter((p) => p.pos === lines[at] && !now.places.includes(p.n) && p.price <= left - rest && !hindrance(p, now, at, by, rules, most))
        .sort((a, b) => Math.abs(a.price - share) - Math.abs(b.price - share)).slice(0, CLOSE);
      next = fits.length ? put(now, at, fits[Math.floor(random() * fits.length)].n, by) : null;
    }
    const cost = next ? costOf(idsOf(next), by) : -1;
    if (cost > spent) { best = next; spent = cost; }
  }
  return best;
}

/** What a line of a player's points says: ["goal", 2, 8] -> "2 goals". */
const WHY = { win: "Win", draw: "Draw", clean: "Clean sheet" };
export const whyText = ([what, n]) => WHY[what] || (what === "goal" ? many(n, "goal") : many(n, `${what} card`));

// ── What this phone keeps: a team that is not saved yet, of one season ──
const KEY = "khu_fantasy";
export function draft(season) {
  try {
    const d = JSON.parse(localStorage.getItem(KEY));
    return d?.season === season && SHAPES.includes(d.team?.shape) && d.team.places?.length === 11 && d.team.places.every(Number.isInteger) ? d.team : null;
  } catch { return null; }
}
export function keepDraft(season, team) {
  try { if (team) localStorage.setItem(KEY, JSON.stringify({ season, team })); else localStorage.removeItem(KEY); } catch { /* storage blocked */ }
}
