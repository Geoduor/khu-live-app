import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import ClubHonours from "./ClubHonours";

const game = (gf, ga, opponent, date, home = true) => ({ goals_for: gf, goals_against: ga, opponent, date, home, league_short: "PLW" });
const NONE = { biggest_win: null, biggest_defeat: null, most_goals: null, unbeaten: null, winning: null };
const show = (data, open) => render(<ClubHonours teamName="Blazers" league="PLW" data={data} onOpenVersus={open} />);
const text = (label) => screen.getByText(label).closest(".cr-row, .cr-title").textContent;

describe("a club's honours and records", () => {
  it("lists its titles, also those under an earlier name", () => {
    show({ titles: [{ league: "Premier League Women", short: "PLW", tier: 1, club: "Blazers", years: ["2026", "2024"] }, { league: "National League Women", short: "NLW", tier: 1, club: "Telkom Orange", years: ["2015"] }],
      best_finish: { position: 1, league: "Premier League Women", tier: 1, years: ["2024"] }, records: NONE });
    expect([text("Premier League Women"), text("National League Women")]).toEqual(["Premier League Women2026, 20242×", "National League Women2015 as Telkom Orange1×"]);
    expect(screen.queryByText("Best finish")).toBeNull(); // the titles say it
  });
  it("starts with what it won in Africa", () => {
    show({ titles: [], best_finish: null, records: NONE, africa: { cup: "Africa Cup for Club Champions", titles: ["December 2018", "1998"], as: ["Telkom", "Post & Telecomm"], second: ["November 2023", "2008"], third: [] } });
    expect(text("Champions of Africa")).toBe("Champions of AfricaAfrica Cup for Club Champions: December 2018, 1998. As Post & Telecomm and Telkom2×");
    expect(text("2nd in Africa")).toBe("2nd in Africa2×November 2023, 2008");
    expect(screen.queryByText("3rd in Africa")).toBeNull();
  });
  it("says how high it finished when its titles are of a lower league", () => {
    show({ titles: [{ league: "Super League Women", short: "SLW", tier: 2, club: "Blazers", years: ["2025"] }], best_finish: { position: 7, league: "Premier League Women", tier: 1, years: ["2023"] }, records: NONE });
    expect(text("Best finish")).toBe("Best finish7thPremier League Women, 2023");
  });
  it("records: a game opens every meeting, a run says how long and when", () => {
    const open = vi.fn();
    show({ titles: [], best_finish: null, records: { biggest_win: game(11, 0, "JKUAT", "2018-09-22", false), biggest_defeat: game(0, 2, "Strathmore", "2022-03-26"), most_goals: game(7, 6, "Lakers", "2024-05-01"),
      unbeaten: { value: 32, first: "2017-03-11", last: "2018-12-09", on: false }, winning: { value: 5, first: "2026-10-01", last: "2026-12-05", on: true } } }, open);
    expect([text("Biggest win"), text("Unbeaten"), text("Wins in a row")]).toEqual(["Biggest win11–0at JKUAT, 22 Sep 2018", "Unbeaten32 gamesMar 2017 to Dec 2018", "Wins in a row5 gamesOct 2026 to now"]);
    expect(text("Most goals")).toContain("7–6");
    fireEvent.click(screen.getByText("Biggest defeat"));
    expect(open).toHaveBeenCalledWith({ a: "Blazers", b: "Strathmore", league: "PLW" });
  });
  it("one game is not listed twice, and there is no empty card", () => {
    const win = game(11, 0, "JKUAT", "2018-09-22");
    const { container, rerender } = show({ titles: [], best_finish: null, records: { ...NONE, biggest_win: win, most_goals: win } });
    expect(screen.queryByText("Most goals")).toBeNull();
    rerender(<ClubHonours teamName="Blazers" data={{ titles: [], best_finish: null, records: NONE }} />);
    expect(container.innerHTML).toBe("");
    rerender(<ClubHonours teamName="Blazers" data={{ seasons: [] }} />); // a copy saved before this was added
    expect(container.innerHTML).toBe("");
  });
});
