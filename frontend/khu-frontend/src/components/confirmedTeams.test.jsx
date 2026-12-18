import { describe, it, expect } from "vitest";
import { confirmedTeams, teamDivisions } from "./TournamentsView";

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

describe("teamDivisions", () => {
  it("puts pools under their division and keeps plain lists whole", () => {
    const { groups } = confirmedTeams("Teams — Men Pool A: UOE, BMF\nTeams — Men Pool B: Yudhe\nTeams — Women: Legends, Gorilla");
    expect(teamDivisions(groups)).toEqual([
      { name: "Men", total: 3, pools: [{ name: "Pool A", teams: ["UOE", "BMF"] }, { name: "Pool B", teams: ["Yudhe"] }] },
      { name: "Women", total: 2, pools: [{ name: "", teams: ["Legends", "Gorilla"] }] },
    ]);
  });
  it("handles a bare pool name with no division", () => {
    expect(teamDivisions([{ name: "Group 1", teams: ["A"] }])).toEqual([{ name: "Teams", total: 1, pools: [{ name: "Group 1", teams: ["A"] }] }]);
  });
});
