/** Where a game that is on stands, from what is entered at the ground ({phase, since: seconds}): ["Q3", "38'"], ["HT"], ["End", "Q1"], ["SO"]; [] when nobody says. */
export function clockParts(clock, now = Date.now()) {
  const minute = clock ? minuteOf(clock, now) : null;
  return minute ? [clock.phase, `${minute}'`] : { E1: ["End", "Q1"], HT: ["HT"], E3: ["End", "Q3"], SO: ["SO"] }[clock?.phase] || [];
}
export const clockText = (clock, now) => clockParts(clock, now).join(" ");

/** A game as the server sends it, with its clock in this phone's time when that is wrong by more than a minute and a half. serverNow: seconds. */
export function inPhoneTime(m, serverNow, now = Date.now()) {
  const ahead = serverNow - now / 1000;
  return m.clock && Math.abs(ahead) > 90 ? { ...m, clock: { ...m.clock, since: m.clock.since - ahead } } : m;
}

/** The minute, 1 to 60. A quarter that runs over stays on its last one. null between the quarters. */
export function minuteOf({ phase, since }, now = Date.now()) {
  const quarter = /^Q([1-4])$/.exec(phase);
  return quarter ? (quarter[1] - 1) * 15 + Math.min(Math.max(Math.floor((now / 1000 - since) / 60), 0), 14) + 1 : null;
}
