import { describe, it, expect } from "vitest";
import { dayHeading, kickoff, friendlyDate, parseKhuDate } from "./khuDate";

const now = new Date(2026, 11, 16, 9, 0); // Wed 16 Dec 2026

describe("khuDate", () => {
  it("names nearby days", () => {
    expect(dayHeading(new Date(2026, 11, 16), now)).toBe("Today");
    expect(dayHeading(new Date(2026, 11, 17), now)).toBe("Tomorrow");
    expect(dayHeading(new Date(2026, 11, 15), now)).toBe("Yesterday");
    expect(dayHeading(new Date(2026, 11, 19), now)).toBe("Saturday 19 Dec");
    expect(dayHeading(new Date(2025, 2, 9), now)).toBe("Sunday 9 Mar 2025");
    expect(dayHeading(null, now)).toBe("Date to be confirmed");
  });
  it("reads the kick-off time from either KHU format", () => {
    expect(kickoff("19-12-2026 13:00")).toBe("13:00");
    expect(kickoff("2026-12-19 9:30")).toBe("09:30");
    expect(kickoff("19-12-2026")).toBe("");
  });
  it("writes friendly dates", () => {
    expect(friendlyDate("20-12-2026 13:00", now)).toBe("Sun 20 Dec · 13:00");
    expect(friendlyDate("2025-05-11", now)).toBe("Sun 11 May 2025");
    expect(friendlyDate("soon", now)).toBe("soon");
    expect(parseKhuDate("2026-12-19 13:00").getHours()).toBe(13);
  });
});
