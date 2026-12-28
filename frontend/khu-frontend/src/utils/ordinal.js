/** 1 -> "1st", 12 -> "12th", 22 -> "22nd". */
export function ordinal(n) {
  const v = Number(n);
  if (!Number.isInteger(v) || v < 1) return String(n ?? "");
  const tail = v % 100 > 10 && v % 100 < 14 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[v % 10] || "th";
  return `${v}${tail}`;
}
