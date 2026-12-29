import { ordinal } from "./ordinal";

/**
 * Stage codes from FIH schedules ("SF", "9/12", "3/4") in words; other names as entered. In a file of its own because the
 * score box, which every visitor loads, needs it: out of TournamentsView it would bring that whole page along.
 */
export function stageLabel(name) {
  const s = (name || "").trim();
  if (/^sf$/i.test(s)) return "Semi-finals";
  if (/^qf$/i.test(s)) return "Quarter-finals";
  const m = s.match(/^(\d+)\s*\/\s*(\d+)$/);
  if (m) {
    const a = Number(m[1]), b = Number(m[2]);
    return b === a + 1 ? `${ordinal(a)} place` : `${ordinal(a)}–${ordinal(b)} place`;
  }
  return s;
}
