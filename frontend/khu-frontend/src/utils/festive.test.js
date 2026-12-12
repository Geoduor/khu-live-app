import { describe, it, expect } from "vitest";
import { isFestive } from "./festive";

describe("isFestive", () => {
  it("is on from 1 December to 6 January", () => {
    expect(isFestive(new Date(2026, 11, 1))).toBe(true);
    expect(isFestive(new Date(2026, 11, 25))).toBe(true);
    expect(isFestive(new Date(2027, 0, 6))).toBe(true);
  });
  it("is off the rest of the year", () => {
    expect(isFestive(new Date(2026, 10, 30))).toBe(false);
    expect(isFestive(new Date(2027, 0, 7))).toBe(false);
    expect(isFestive(new Date(2026, 6, 15))).toBe(false);
  });
});
