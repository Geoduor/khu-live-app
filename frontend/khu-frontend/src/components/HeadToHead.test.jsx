import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const H2H = { a: "Butali Warriors", b: "Wazalendo", played: 6, a_wins: 4, draws: 1, b_wins: 1, a_goals: 14, b_goals: 7,
  matches: [
    { date: "2026-12-05", season: "2026", league_short: "PLM", home_team: "Butali Warriors", away_team: "Wazalendo", home_score: 3, away_score: 1 },
    { date: "2024-05-12", season: "2024", league_short: "PLM", home_team: "Wazalendo", away_team: "Butali Warriors", home_score: 1, away_score: 2 },
    { date: "2023-05-11", season: "2023", league_short: "PLM", home_team: "Butali Warriors", away_team: "Wazalendo", home_score: 4, away_score: 0 },
  ] };
const HIST = { team: "Wazalendo", total: { played: 3, won: 1, drawn: 1, lost: 1, goals_for: 4, goals_against: 5 },
  seasons: [
    { season: "2026", played: 2, won: 1, drawn: 1, lost: 0, goals_for: 3, goals_against: 2, matches: [
      { date: "2026-12-13", opponent: "Butali Warriors", home: true, goals_for: 2, goals_against: 2, outcome: "D", league_short: "PLM" },
      { date: "2026-12-06", opponent: "Sailors", home: false, goals_for: 1, goals_against: 0, outcome: "W", league_short: "PLM" }] },
    { season: "2023", played: 1, won: 0, drawn: 0, lost: 1, goals_for: 1, goals_against: 3, matches: [
      { date: "2023-04-10", opponent: "Kenya Police", home: true, goals_for: 1, goals_against: 3, outcome: "L", league_short: "PLM" }] },
  ] };
const calls = [];
vi.mock("../api", () => ({
  getHeadToHead: (...a) => { calls.push(a); return Promise.resolve(a[1] === "Nobody" ? { played: 0, matches: [] } : H2H); },
  peekHeadToHead: () => null,
  getTeamHistory: () => Promise.resolve(HIST),
  peekTeamHistory: () => null,
  peekAllStandings: () => null,
  getAllStandings: () => Promise.resolve({ standings: {} }),
  teamLogoUrl: (u) => u,
}));
import HeadToHead from "./HeadToHead";
import TeamHistory from "./TeamHistory";

describe("HeadToHead", () => {
  it("sums up wins, draws and goals, and lists the meetings", async () => {
    render(<HeadToHead a="Butali Warriors" b="Wazalendo" league="PLM" before="2026-12-13" />);
    expect(await screen.findByText("Goals", { exact: false })).toBeTruthy();
    expect(screen.getByText("4")).toBeTruthy();
    expect(screen.getByText("Draw")).toBeTruthy();
    expect(screen.getByText(/Before this match · 6 meetings/)).toBeTruthy();
    expect(screen.getByText("5 Dec 2026, Premier Men")).toBeTruthy();
    expect(calls.at(-1)).toEqual(["Butali Warriors", "Wazalendo", "PLM", "2026-12-13"]);
  });
  it("shows a few with a button for the rest", async () => {
    const open = vi.fn();
    render(<HeadToHead a="Butali Warriors" b="Wazalendo" league="PLM" limit={2} onOpenVersus={open} />);
    fireEvent.click(await screen.findByText("See all 6 meetings"));
    expect(open).toHaveBeenCalledWith({ a: "Butali Warriors", b: "Wazalendo", league: "PLM" });
    expect(screen.queryByText(/11 May 2023/)).toBeNull();
  });
  it("says so when the teams never met", async () => {
    render(<HeadToHead a="Butali Warriors" b="Nobody" />);
    expect(await screen.findByText(/No earlier meetings/)).toBeTruthy();
  });
});

describe("TeamHistory", () => {
  it("shows the record over all seasons, the newest season open", async () => {
    render(<TeamHistory teamName="Wazalendo" league="PLM" />);
    expect(await screen.findByText(/All seasons · 2023–2026/)).toBeTruthy();
    expect(screen.getByText("Sailors").closest("button")).toHaveTextContent(/6 Dec 2026, away/);
    expect(screen.getByText("Butali Warriors").closest("button")).toHaveTextContent(/13 Dec 2026, home/);
    expect(screen.getByText("2026").closest("button")).toHaveTextContent("2026Premier MenWon 1, drew 1, lost 0"); // the league once, not on every game
    expect(screen.queryByText("Kenya Police")).toBeNull();
  });
  it("opens an older season, and a game opens every meeting with that team", async () => {
    const open = vi.fn();
    render(<TeamHistory teamName="Wazalendo" league="PLM" onOpenVersus={open} />);
    fireEvent.click(await screen.findByText("2023"));
    expect(screen.getByText("Kenya Police")).toBeTruthy();
    expect(screen.queryByText("Sailors")).toBeNull();
    fireEvent.click(screen.getByText("Kenya Police"));
    expect(open).toHaveBeenCalledWith({ a: "Wazalendo", b: "Kenya Police", league: "PLM" });
  });
});
