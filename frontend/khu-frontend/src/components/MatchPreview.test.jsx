import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

const row = (position, team, points, gf, ga, o = {}) => ({ position: String(position), team, points: String(points), played: "10", goals_for: String(gf), goals_against: String(ga), form: ["W", "D", "L"], ...o });
const TABLES = { standings: {
  national: { short: "NLM-EZ", standings: [row(1, "Butali Warriors", 30, 40, 2), row(2, "Kenya Police", 9, 5, 20)] },
  premier_league_men: { short: "PLM", standings: [row(2, "Butali Warriors", 25, 24, 9), row(4, "Kenya Police", 18, 19, 7), row(9, "New Club", 0, 0, 0, { played: "0" })] },
} };
const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({ peekAllStandings: () => null, peekStats: () => null, getAllStandings: () => api.tables(), getStats: (...a) => api.getStats(...a) }));
import MatchPreview from "./MatchPreview";
import { ordinal } from "../utils/ordinal";

beforeEach(() => {
  api.tables = () => Promise.resolve(TABLES);
  api.getStats = vi.fn(() => Promise.resolve({ scorers: [{ player_id: "p1", player_name: "Festus Onyango", team_name: "Butali Warriors", goals: 9 }, { player_name: "Other", team_name: "Butali Warriors", goals: 2 }] }));
});
const cells = (label) => [...screen.getByText(label).closest("tr").children].map((c) => c.textContent);
const best = (label) => [...screen.getByText(label).closest("tr").children].findIndex((c) => c.className === "mp-best");

describe("two clubs before their game", () => {
  it("puts them side by side from the league asked for, the better figure marked", async () => {
    render(<MatchPreview a="Butali Warriors" b="KENYA POLICE" league="PLM" />);
    await screen.findByText("Place");
    expect([cells("Place"), cells("Points"), cells("Goals a game"), cells("Let in a game")]).toEqual([["2nd", "Place", "4th"], ["25", "Points", "18"], ["2.4", "Goals a game", "1.9"], ["0.9", "Let in a game", "0.7"]]);
    expect([best("Place"), best("Points"), best("Goals a game"), best("Let in a game")]).toEqual([0, 0, 0, 2]);
    expect(screen.getAllByLabelText("Last results: W D L")).toHaveLength(2);
    await waitFor(() => expect(api.getStats).toHaveBeenCalledWith("PLM"));
  });
  it("names each club's top scorer, who opens their page", async () => {
    const open = vi.fn();
    render(<MatchPreview a="Butali Warriors" b="Kenya Police" league="PLM" onOpenPlayer={open} />);
    fireEvent.click(await screen.findByRole("button", { name: "Festus Onyango 9" }));
    expect(open).toHaveBeenCalledWith("p1");
    expect(cells("Top scorer")[2]).toBe("–"); // nobody of Kenya Police is named on a sheet
  });
  it("is not there before a club's first game, for clubs of two leagues, or when nothing loads", async () => {
    const { container, rerender } = render(<MatchPreview a="Butali Warriors" b="New Club" league="PLM" />);
    await waitFor(() => expect(api.getStats).toHaveBeenCalled());
    expect(container.innerHTML).toBe("");
    rerender(<MatchPreview a="Butali Warriors" b="Blazers" league="PLM" />);
    expect(container.innerHTML).toBe("");
  });
  it("ordinals", () => expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 103].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "103rd"]));
});
