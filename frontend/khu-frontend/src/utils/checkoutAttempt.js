// One name per checkout. If the answer to "place order" is lost on a bad connection and Pay is tapped again,
// the same name goes with it, so the server hands back the order it already made instead of charging twice.
export function newAttemptId() {
  try { if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID(); } catch (e) { /* older phones */ }
  const a = new Uint8Array(16);
  try { window.crypto.getRandomValues(a); } catch (e) { for (let i = 0; i < 16; i += 1) a[i] = Math.floor(Math.random() * 256); }
  return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
}
