import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const DATA = {
  ft: { home_team: "Butali Warriors", away_team: "Western Jaguars", home_score: 2, away_score: 2, date: "06-12-2026 15:00", venue: "City Park",
        league: "Premier League Men", league_short: "PLM", home_team_url: "https://k/t/bw", away_team_url: "https://k/t/wj" },
  ns: { home_team: "Kenya Police", away_team: "Sikh Union Nairobi", home_score: null, away_score: null, date: "19-12-2026 13:00", league: "Premier League Men", league_short: "PLM" },
  live: { home_team: "Kabras", away_team: "Sailors", home_score: 1, away_score: 0, is_live: true, date: "16-12-2026 15:00", league: "Super League Men", league_short: "SLM" },
};
vi.mock("../api", () => ({
  getMatchDetail: (url) => Promise.resolve(DATA[url]),
  peekMatchDetail: () => null,
  teamLogoUrl: (u) => u,
  getHeadToHead: () => Promise.resolve({ played: 0, matches: [] }),
  peekHeadToHead: () => null,
  peekAllStandings: () => null,
  getAllStandings: () => Promise.resolve({ standings: {} }),
}));
vi.mock("../utils/shareCard", () => ({ renderMatchCard: vi.fn(), shareCanvas: vi.fn(), slug: (s) => s, shareText: (s) => s }));
import MatchDetail from "./MatchDetail";

describe("MatchDetail score card", () => {
  it("a finished match: league, Full time, score, friendly date and venue", async () => {
    render(<MatchDetail matchUrl="ft" onBack={() => {}} onOpenTeam={() => {}} />);
    expect(await screen.findByText("Full time")).toBeTruthy();
    expect(screen.getByText("Premier League Men")).toBeTruthy();
    expect(screen.getByLabelText("2 to 2")).toBeTruthy();
    expect(screen.getByText(/Sun 6 Dec/)).toBeTruthy();
    expect(screen.getByText("City Park")).toBeTruthy();
    expect(screen.queryByText(/📅|📍/)).toBeNull();
  });
  it("an upcoming match shows the kick-off time instead of a score", async () => {
    render(<MatchDetail matchUrl="ns" onBack={() => {}} onOpenTeam={() => {}} />);
    expect(await screen.findByText("Upcoming")).toBeTruthy();
    expect(screen.getByText("13:00")).toBeTruthy();
    expect(screen.getByText("Kick-off")).toBeTruthy();
  });
  it("a live match says Live", async () => {
    render(<MatchDetail matchUrl="live" onBack={() => {}} onOpenTeam={() => {}} />);
    expect(await screen.findByText("Live")).toBeTruthy();
  });
  it("tapping a team opens its page with the league code", async () => {
    const open = vi.fn();
    render(<MatchDetail matchUrl="ft" onBack={() => {}} onOpenTeam={open} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Western Jaguars" }));
    expect(open).toHaveBeenCalledWith("https://k/t/wj", "Western Jaguars", "PLM");
  });
});
