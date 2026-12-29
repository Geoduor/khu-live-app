import { minuteOf } from "./clock";

/**
 * What somebody enters at a game (the page is Ground.jsx, the rules are in backend/ground.py). Every tap is a small step with
 * a number of its own. It counts on this phone at once and waits here until the server has it, so the page works without a
 * connection.
 */

const PARTS = [["", "Start Q1", "not started"], ["Q1", "End Q1", "Q1"], ["E1", "Start Q2", "end of Q1"], ["Q2", "Half time", "Q2"], ["HT", "Start Q3", "half time"], ["Q3", "End Q3", "Q3"],
  ["E3", "Start Q4", "end of Q3"], ["Q4", "Full time", "Q4"], ["FT", "", ""]];
/** What comes after this part of the game, and what the button for it says: ["E1", "End Q1"]. Null after full time, and in a
 *  shoot-out that nobody has won yet. A play-off game (cup) that is level goes to the shoot-out. */
export function next(g, cup) {
  const [h, a] = scoreOf(g);
  if (g.phase === "SO") { const [sh, sa] = scoreOf(g, "so"); return sh === sa ? null : ["FT", "Full time"]; }
  if (g.phase === "Q4" && cup && h === a) return ["SO", "Start the shoot-out"];
  const i = PARTS.findIndex(([p]) => p === g.phase);
  return PARTS[i + 1] ? [PARTS[i + 1][0], PARTS[i][1]] : null;
}
/** The part before this one, and what it is called: ["Q1", "Q1"]. Null before the game. */
export function before(g) {
  if (g.phase === "SO") return ["Q4", "Q4"];
  if (g.phase === "FT" && g.starts.SO) return ["SO", "the shoot-out"];
  const p = PARTS[PARTS.findIndex(([x]) => x === g.phase) - 1];
  return p ? [p[0], p[2]] : null;
}

export const newStep = (what, now = Date.now()) => ({ id: now.toString(36) + Math.random().toString(36).slice(2, 10), at: now, ...what });

/** The game after one step, as the server will have it. skew: how many seconds its clock is ahead of the phone's. */
export function apply(g, s, skew = 0) {
  const t = s.at / 1000 + skew, change = (f) => ({ ...g, events: g.events.map((e) => (e.id === s.event ? f(e) : e)) });
  if (s.do === "phase" && !s.to) return g.events.length ? g : { ...g, phase: "", since: 0, starts: {} }; // started by mistake
  if (s.do === "phase") {
    const since = (s.back && g.starts[s.to]) || t;
    return { ...g, phase: s.to, since, starts: { ...g.starts, [s.to]: since } };
  }
  if (s.do === "clock") return g.phase.startsWith("Q") ? { ...g, since: Math.min(g.since - 60 * s.by, t) } : g;
  if (s.do === "goal" || s.do === "card") {
    return g.events.some((e) => e.id === s.id) ? g : { ...g, events: [...g.events, { id: s.id, what: s.card || "goal", team: s.team, name: "", minute: minuteOf(g, t * 1000), how: "", phase: g.phase }] };
  }
  if (s.do === "so") return g.phase !== "SO" || g.events.some((e) => e.id === s.id) ? g : { ...g, events: [...g.events, { id: s.id, what: "so", team: s.team, name: "", minute: null, how: "", phase: "SO" }] };
  if (s.do === "remove") return { ...g, events: g.events.filter((e) => e.id !== s.event) };
  return change((e) => ({ ...e, ...("name" in s ? { name: s.name } : {}), ...("how" in s ? { how: s.how } : {}), ...("minute" in s ? { minute: s.minute } : {}) }));
}

/** [home, away]: the goals, or with "so" those of the shoot-out. */
export const scoreOf = (g, what = "goal") => ["home", "away"].map((side) => g.events.filter((e) => e.what === what && e.team === side).length);

// ── The links this phone was given, and the steps still to be sent ──
const KEY = "khu_ground";
const read = () => { try { const v = JSON.parse(localStorage.getItem(KEY)); return v && typeof v === "object" ? v : {}; } catch { return {}; } };
const write = (all) => { try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { /* storage blocked: it works until the page is closed */ } };

/** The games this phone has a link for that still works: [{token, title, until, over, last}]; last: the server's last answer. */
export const myGames = (now = new Date()) => Object.entries(read()).map(([token, g]) => ({ token, ...g })).filter((g) => !g.until || new Date(g.until) > now);
export const kept = (token) => { const g = read()[token] || {}; return { ...g, queue: Array.isArray(g.queue) ? g.queue : [] }; };
export function keep(token, what) {
  const all = read();
  write({ ...Object.fromEntries(myGames().map(({ token: k }) => [k, all[k]])), [token]: { ...all[token], ...what } });
}
export function forget(token) { const { [token]: _, ...others } = read(); write(others); }
