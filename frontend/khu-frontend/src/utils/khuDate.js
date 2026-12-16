/** KHU's date text -> Date (or null). Live pages say "13-12-2026 15:00", PDFs and our archive "2026-12-13". */
export function parseKhuDate(text) {
  const t = String(text || "").trim();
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
