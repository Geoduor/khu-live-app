/** KHU's date text -> Date (or null). Live pages say "13-12-2026 15:00", PDFs and our archive "2026-12-13". */
export function parseKhuDate(text) {
  const t = String(text || "").trim();
  if (/^\d{4}$/.test(t)) return null; // an old game of which only the season is known
  let m = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?:[ T,]+(\d{1,2}):(\d{2}))?/.exec(t);
  if (m) return new Date(+m[3], +m[2] - 1, +m[1], +(m[4] || 0), +(m[5] || 0));
  m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?/.exec(t);
  if (m) return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0));
  const d = new Date(t);
  return Number.isNaN(d.getTime()) ? null : d;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-12-13" (or any KHU date) -> "13 Dec 2026"; unreadable text is returned as it was. */
export function shortDate(text) {
  const d = parseKhuDate(text);
  return d ? `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}` : String(text || "");
}

/** Any KHU date -> "YYYY-MM-DD" (or "" when unreadable). */
export function isoDay(text) {
  const d = parseKhuDate(text);
  if (!d) return "";
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

function sameDay(a, b) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

/** A day heading: "Today", "Tomorrow", "Yesterday", else "Saturday 19 Dec" (with the year if it isn't this year, or always). */
export function dayHeading(date, now = new Date(), withYear = false) {
  if (!date) return "Date to be confirmed";
  const one = 24 * 3600 * 1000;
  if (sameDay(date, now)) return "Today";
  if (sameDay(date, new Date(now.getTime() + one))) return "Tomorrow";
  if (sameDay(date, new Date(now.getTime() - one))) return "Yesterday";
  const base = `${WEEKDAYS[date.getDay()]} ${date.getDate()} ${MONTHS[date.getMonth()]}`;
  return !withYear && date.getFullYear() === now.getFullYear() ? base : `${base} ${date.getFullYear()}`;
}

/** The kick-off time written in KHU's date text ("13:00"), or "" when none is given. */
export function kickoff(text) {
  const m = /(\d{1,2}):(\d{2})/.exec(String(text || ""));
  return m ? `${m[1].padStart(2, "0")}:${m[2]}` : "";
}

/** "Sun 20 Dec · 13:00" (year added when it isn't this year); unreadable text is returned as it was. */
export function friendlyDate(text, now = new Date()) {
  const d = parseKhuDate(text);
  if (!d) return String(text || "");
  const day = `${WEEKDAYS[d.getDay()].slice(0, 3)} ${d.getDate()} ${MONTHS[d.getMonth()]}${d.getFullYear() === now.getFullYear() ? "" : ` ${d.getFullYear()}`}`;
  const t = kickoff(text);
  return t ? `${day} · ${t}` : day;
}
