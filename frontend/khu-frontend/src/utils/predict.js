import { parseKhuDate } from "./khuDate";

// Score predictions on this phone (backend: predictions.py): its number, which is the key to them, and what was said, also
// while there is no connection.
const NUMBER = "khu_player", SAID = "khu_said", NICK = "khu_nick";
const MOST_GOALS = 30;

const memory = {}; // for a phone that stores nothing: known for this visit
const read = (key) => { try { return localStorage.getItem(key) ?? memory[key] ?? ""; } catch { return memory[key] ?? ""; } };
const write = (key, value) => { try { localStorage.setItem(key, value); delete memory[key]; } catch { memory[key] = value; } };

/** This phone's number, "" when it has none yet. make: give it one. */
export function playerNumber(make = false) {
  const now = read(NUMBER);
  if (/^[0-9a-f]{32}$/.test(now)) return now;
  if (!make) return "";
  write(NUMBER, [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join(""));
  return read(NUMBER);
}

/** Go on as the player of a personal link; "": as nobody, after everything was deleted. */
export function becomePlayer(number) { write(NUMBER, number); keep({}); }

/** The name somebody gave himself in a group, to fill in the next form. */
export const nick = () => read(NICK);
export const keepNick = (name) => write(NICK, name);

/** {game: {said: [home, away], wait: the server does not have it yet}} */
export function kept() {
  try { const all = JSON.parse(read(SAID)); return all && typeof all === "object" && !Array.isArray(all) ? all : {}; } catch { return {}; }
}
export const keep = (all) => write(SAID, JSON.stringify(all));

/** What is said after a tap on + or −. The first tap says 1–0 or 0–1, or 0–0 on −. */
export function tap(said, side, step) {
  if (!said) return [0, 1].map((i) => (i === side && step > 0 ? 1 : 0));
  return said.map((n, i) => (i === side ? Math.min(MOST_GOALS, Math.max(0, n + step)) : n));
}

const OPEN_DAYS = 35; // as on the server
/** Is there a game among these fixtures whose score can be predicted now? (A play-off game between places has no page yet.) */
export function canPredict(fixtures, now = Date.now()) {
  return (fixtures || []).some((m) => {
    const start = m.match_url && (!m.status_info || m.status_info.status === "rescheduled") ? parseKhuDate(m.date) : null;
    return start && start > now && start - now < OPEN_DAYS * 86400000;
  });
}

export const pointsText = (n) => `${n} ${n === 1 ? "point" : "points"}`;
