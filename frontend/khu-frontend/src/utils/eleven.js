/** A team somebody picks: the shapes, where the players stand, and what this phone keeps. The page is Eleven.jsx. */

/** Defenders, midfielders, forwards. */
export const SHAPES = ["4-3-3", "3-4-3", "4-4-2", "3-5-2", "5-3-2"];
export const SUBS = 7; // a match squad has 18 players
const ROLES = [["Goalkeeper", "GK"], ["Defender", "DEF"], ["Midfielder", "MID"], ["Forward", "FWD"]];
const ACROSS = { 1: [0.5], 2: [0.33, 0.67], 3: [0.2, 0.5, 0.8], 4: [0.13, 0.375, 0.625, 0.87], 5: [0.1, 0.3, 0.5, 0.7, 0.9] };
const DOWN = [0.875, 0.64, 0.385, 0.125];

/** Where the eleven stand: the goalkeeper, then each line from the left. x and y are shares of the pitch, y from the top, where they attack. */
export function spots(shape) {
  return [1, ...shape.split("-").map(Number)].flatMap((n, line) => ACROSS[n].map((x) => {
    const out = Math.abs(x - 0.5); // the wide players stand further up; in attack the middle one does
    return { x, y: DOWN[line] + (line === 0 ? 0 : line === 3 ? out * 0.1 : -out * 0.1), role: ROLES[line][0], code: ROLES[line][1] };
  }));
}

/** "Calvins Kanu Omondi" -> ["Calvins", "Omondi"], for the two lines there is room for. */
export function twoLines(name) {
  const words = String(name || "").trim().split(/\s+/);
  return words.length > 1 ? [words[0], words[words.length - 1]] : ["", words[0]];
}

export const empty = () => ({ shape: SHAPES[0], places: Array(11).fill(null), bench: [], captain: "" });
/** One player: the page's address at KHU when there is one, or the name alone. */
export const idOf = (p) => (p ? p.id || p.name.toLowerCase() : "");

/** Put a player (null: nobody) on a place, 0–10, or on the bench ("bench"). Somebody who is in the team already changes places with whoever was there. */
export function put(team, at, player) {
  const places = [...team.places], id = idOf(player);
  let bench = [...team.bench];
  if (at === "bench") {
    const was = places.findIndex((p) => idOf(p) === id);
    if (was >= 0) places[was] = null;
    bench = [...bench.filter((p) => idOf(p) !== id), player].slice(0, SUBS);
  } else {
    const had = places[at], was = player ? places.findIndex((p) => idOf(p) === id) : -1, sat = player ? bench.findIndex((p) => idOf(p) === id) : -1;
    places[at] = player;
    if (was >= 0 && was !== at) places[was] = had;
    else if (sat >= 0) { if (had) bench[sat] = had; else bench.splice(sat, 1); }
  }
  const next = { ...team, places, bench };
  return { ...next, captain: places.some((p) => idOf(p) === team.captain) ? team.captain : "" };
}

export const missing = (team) => team.places.filter((p) => !p).length;

// ── What this phone keeps: the last teams picked, by club or national team. Nothing of it is sent anywhere. ──
const KEY = "khu_elevens", KEPT = 12;
const read = () => { try { const v = JSON.parse(localStorage.getItem(KEY)); return v && typeof v === "object" ? v : {}; } catch { return {}; } };
const player = (p) => (p && typeof p.name === "string" && p.name ? p : null);

export function saved(key) {
  const t = read()[key];
  if (!t || !SHAPES.includes(t.shape) || !Array.isArray(t.places) || t.places.length !== 11) return empty();
  return { shape: t.shape, places: t.places.map(player), bench: (Array.isArray(t.bench) ? t.bench : []).map(player).filter(Boolean).slice(0, SUBS), captain: String(t.captain || "") };
}

export function save(key, team) {
  try {
    const others = Object.entries(read()).filter(([k]) => k !== key).slice(1 - KEPT);
    localStorage.setItem(KEY, JSON.stringify(Object.fromEntries([...others, [key, team]])));
  } catch { /* storage blocked */ }
}
