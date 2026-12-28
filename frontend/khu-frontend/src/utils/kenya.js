// What the home screen, Kenya's own pages and the search share about the national teams (backend: kenya.py).
import { daysBetween, inDays, todayKey } from "./days";

export const KENYA = "Kenya"; // also what a phone follows to get alerts about their games
/** The teams for the search: key, name, other words people may type for them. */
export const TEAMS = [
  ["men", "Kenya men", "national team senior"], ["women", "Kenya women", "national team ladies senior"],
  ["men-u21", "Kenya under-21 men", "national team u21 junior boys"], ["women-u21", "Kenya under-21 women", "national team u21 junior ladies girls"],
  ["men-u18", "Kenya under-18 men", "national team u18 youth boys"], ["women-u18", "Kenya under-18 women", "national team u18 youth ladies girls"],
];
const SOON = 30; // days before a tournament that the home screen starts to show it

const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/** When the next game or tournament is: "Live now", "Today", "In 12 days", "Starts in 25 days", "On now". */
export function whenIs(next, today = todayKey()) {
  if (next.game?.live) return "Live now";
  if (next.game) return capital(inDays(next.game.date, today));
  return next.start > today ? `Starts ${inDays(next.start, today)}` : "On now";
}

/** The score of a game that is on, in the order of the teams: "2 – 1". */
export const liveScore = (g) => (g.away ? [g.live.against, g.live.for] : [g.live.for, g.live.against]).join(" – ");

/** The teams that play soon, or are playing: [{key, short, next}] of /api/kenya. */
export const soon = (front, today = todayKey()) => (front?.teams || []).filter(({ next }) => next && next.end >= today && daysBetween(today, next.start) <= SOON);

/** ["U21 men", "U21 women"] -> "U21 men and women" */
export function together(shorts) {
  const [first, second] = shorts;
  const age = /^U\d+ /.exec(first || "")?.[0] || "";
  return shorts.length === 2 ? `${first} and ${(second.startsWith(age) ? second.slice(age.length) : second).replace(/^W/, "w")}` : shorts.join(", ");
}
