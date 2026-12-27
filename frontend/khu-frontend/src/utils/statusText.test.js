import { describe, it, expect } from "vitest";
import { statusText } from "./statusText";

describe("statusText", () => {
  it("says nothing when all is well, or before the first check", () => {
    expect(statusText({ status: "live", circuit_breaker: { state: "CLOSED" } }, false)).toBeNull();
    expect(statusText(null, false)).toBeNull();
  });
  it("tells fans what is wrong in plain words that fit one line of a small phone", () => {
    const cases = [
      [{ status: "unreachable" }, false, "error"], [{ status: "live", circuit_breaker: { state: "OPEN" } }, false, "error"], [{ status: "error" }, false, "error"],
      [{ status: "partial" }, false, "loading"], [{ status: "cached" }, false, "loading"], [{ status: "live" }, true, "loading"],
    ];
    for (const [health, stale, tone] of cases) {
      const s = statusText(health, stale);
      expect(s.tone).toBe(tone);
      expect(s.text.length).toBeLessThanOrEqual(52);
      expect(s.text).not.toMatch(/backend|server|cache|sync|feed/i);
    }
  });
});
