/**
 * Christmas season: 1 December to 6 January (the phone's own date).
 * Snow can be switched off per device; it is also off for people who ask
 * their phone for reduced motion.
 */
const KEY = "khu_snow";

export function isFestive(now = new Date()) {
  const m = now.getMonth();
  const d = now.getDate();
  return m === 11 || (m === 0 && d <= 6);
}

export function snowWanted() {
  try {
    return localStorage.getItem(KEY) !== "off";
  } catch {
    return true;
  }
}

export function setSnowWanted(on) {
  try {
    localStorage.setItem(KEY, on ? "on" : "off");
  } catch {
    /* private mode: the choice lasts for this visit only */
  }
}
