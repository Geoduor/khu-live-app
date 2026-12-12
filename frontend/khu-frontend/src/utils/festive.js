/**
 * Christmas season: 1 December to 6 January (the phone's own date).
 * Snow is off for people who ask their phone for reduced motion.
 */

export function isFestive(now = new Date()) {
  const m = now.getMonth();
  const d = now.getDate();
  return m === 11 || (m === 0 && d <= 6);
}
