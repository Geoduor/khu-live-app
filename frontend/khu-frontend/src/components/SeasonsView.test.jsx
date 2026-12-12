import { describe, it, expect } from "vitest";
import { shortDate } from "./SeasonsView";

describe("shortDate", () => {
  it("reads KHU dates and ISO dates", () => {
    expect(shortDate("12-03-2022 15:00")).toBe("Sat 12 Mar");
    expect(shortDate("2024-11-10")).toBe("Sun 10 Nov");
  });
  it("leaves unknown text short instead of failing", () => {
    expect(shortDate("TBC")).toBe("TBC");
    expect(shortDate("")).toBe("");
  });
});
