/**
 * The line under the header, shown only when the scores may be old: {tone, text} in plain words, or null when all is
 * well. Kept short enough for one line on a small phone. health: /api/health (or {status: "unreachable"}); staleTable: the table on screen is an old copy.
 */
export function statusText(health, staleTable) {
  const status = health?.status;
  if (status === "unreachable") return { tone: "error", text: "Can't reach KHU Live. Check your internet." };
  if (health?.circuit_breaker?.state === "OPEN" || status === "error") return { tone: "error", text: "KHU's site isn't answering. Showing the last scores." };
  if (status === "partial") return { tone: "loading", text: "Some leagues are behind. Checking for new scores." };
  if (status === "cached" || staleTable) return { tone: "loading", text: "Showing the last scores. Checking for new ones." };
  return null;
}
