import { describe, it, expect } from "vitest";
import { confirmedTeams } from "./TournamentsView";

describe("confirmedTeams", () => {
  it("reads team lines and keeps the rest of the description", () => {
    const r = confirmedTeams("Dates to be announced.\nTeams — Men: Strikers, Bay\nTeams - Women: Lakers, Legends, Mmust");
    expect(r.text).toBe("Dates to be announced.");
    expect(r.groups).toEqual([{ name: "Men", teams: ["Strikers", "Bay"] }, { name: "Women", teams: ["Lakers", "Legends", "Mmust"] }]);
  });
  it("leaves plain descriptions alone", () => {
    expect(confirmedTeams("12 teams per gender.")).toEqual({ groups: [], text: "12 teams per gender." });
    expect(confirmedTeams(undefined)).toEqual({ groups: [], text: "" });
  });
});
