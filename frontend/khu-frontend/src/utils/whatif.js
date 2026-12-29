// What if? A league's table with results a fan picks for the games that are left (backend: /api/whatif).
const STORE = "khu_whatif"; // {"PLM 2027": {"Home club|Away club": "h" | "d" | "a"}}: what was picked on this phone
const FIGURES = ["position", "played", "won", "drawn", "lost", "goals_for", "goals_against", "goal_diff", "points"];
const SCORE = { h: [1, 0], d: [0, 0], a: [0, 1] };

/** A game's name among the picks: they are kept under the clubs, whose places in the table change. */
export const gameKey = (rows, g) => `${rows[g.home].team}|${rows[g.away].team}`;

/**
 * The table with the picked results in it: a win counts as 1–0 and a draw as 0–0. Level on points, the goal difference
 * decides, then the goals. `was`: the place a club has now. Without a pick it is KHU's own order.
 */
export function tableWith(rows, left, picks) {
  const out = rows.map((r, i) => ({ ...r, was: i + 1, ...Object.fromEntries(FIGURES.map((k) => [k, Number(r[k]) || 0])) }));
  const add = (r, mine, theirs) => {
    r.played += 1; r.goals_for += mine; r.goals_against += theirs; r.goal_diff += mine - theirs;
    if (mine > theirs) { r.won += 1; r.points += 3; } else if (mine === theirs) { r.drawn += 1; r.points += 1; } else r.lost += 1;
  };
  let n = 0;
  for (const g of left) {
    const s = SCORE[picks[gameKey(rows, g)]];
    if (s) { n += 1; add(out[g.home], s[0], s[1]); add(out[g.away], s[1], s[0]); }
  }
  if (n) out.sort((a, b) => b.points - a.points || b.goal_diff - a.goal_diff || b.goals_for - a.goals_for || a.was - b.was);
  return out.map((r, i) => ({ ...r, position: i + 1 }));
}

/** The picks with every other game won by the club that is higher now. */
export const fillRest = (rows, left, picks) => ({ ...Object.fromEntries(left.map((g) => [gameKey(rows, g), g.home < g.away ? "h" : "a"])), ...picks });

const all = () => { try { const v = JSON.parse(localStorage.getItem(STORE)); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch { return {}; } };
export const keptPicks = (name) => all()[name] || {};
export function keepPicks(name, picks) {
  const { [name]: _, ...others } = all();
  try { localStorage.setItem(STORE, JSON.stringify(Object.keys(picks).length ? { ...others, [name]: picks } : others)); } catch { /* storage blocked: known for this visit */ }
}
