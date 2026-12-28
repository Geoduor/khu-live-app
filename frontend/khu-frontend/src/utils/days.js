// Days as our own lists write them ("2027-01-22" or "2027-01-22 14:00"), put the way people say them.
// (khuDate.js reads the dates on KHU's pages, which are written the other way round.)

/** "2027-01-22 14:00" -> Date, or null. */
export function parseDate(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}):(\d{2}))?/.exec(s || "");
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0)) : null;
}

/** Today on this phone, "2026-12-28". */
export const todayKey = () => {
  const n = new Date();
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`;
};

/** Whole days from date a to date b ("YYYY-MM-DD"), or null. */
export function daysBetween(a, b) {
  const pa = parseDate(a), pb = parseDate(b);
  if (!pa || !pb) return null;
  return Math.round((Date.UTC(pb.getFullYear(), pb.getMonth(), pb.getDate()) - Date.UTC(pa.getFullYear(), pa.getMonth(), pa.getDate())) / 86400000);
}

/** "22 Jan", or as asked. */
export const dayText = (s, opts = { day: "numeric", month: "short" }) => parseDate(s)?.toLocaleDateString("en-GB", opts) || "";

/** "today", "tomorrow", "Saturday" (within a week) or "in 12 days"; "" for no date. */
export function inDays(date, today = todayKey()) {
  const n = daysBetween(today, date);
  if (n == null) return "";
  return n <= 0 ? "today" : n === 1 ? "tomorrow" : n < 7 ? dayText(date, { weekday: "long" }) : `in ${n} days`;
}

/** "Starts tomorrow", "Starts Saturday", "Starts in 12 days": for a tournament that has not begun. */
export function startsLabel(t, today = todayKey()) {
  if (!t.start_date) return "Dates to be confirmed";
  const when = inDays(t.start_date, today);
  return when ? `Starts ${when}` : "Upcoming";
}

/** "Sat 19 – Sun 20 Dec 2026" */
export function weekdayRange(t) {
  const a = parseDate(t.start_date), b = parseDate(t.end_date || t.start_date);
  if (!a) return "Dates to be confirmed";
  const wd = (d) => d.toLocaleDateString("en-GB", { weekday: "short" });
  const mon = (d) => d.toLocaleDateString("en-GB", { month: "short" });
  if (!b || a.getTime() === b.getTime()) return `${wd(a)} ${a.getDate()} ${mon(a)} ${a.getFullYear()}`;
  const sameMonth = a.getMonth() === b.getMonth() && a.getFullYear() === b.getFullYear();
  return `${wd(a)} ${a.getDate()}${sameMonth ? "" : ` ${mon(a)}`} – ${wd(b)} ${b.getDate()} ${mon(b)} ${b.getFullYear()}`;
}
