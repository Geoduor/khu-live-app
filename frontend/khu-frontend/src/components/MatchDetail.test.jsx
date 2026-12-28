import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const DATA = {
  ft: { home_team: "Butali Warriors", away_team: "Western Jaguars", home_score: 2, away_score: 2, date: "06-12-2026 15:00", venue: "City Park",
        league: "Premier League Men", league_short: "PLM", home_team_url: "https://k/t/bw", away_team_url: "https://k/t/wj" },
  ns: { home_team: "Kenya Police", away_team: "Sikh Union Nairobi", home_score: null, away_score: null, date: "19-12-2099 13:00", league: "Premier League Men", league_short: "PLM" },
  old: { home_team: "Wazalendo", away_team: "USIU – A", home_score: null, away_score: null, date: "05-12-2025 13:00", league: "Premier League Men", league_short: "PLM", ground: { place: "x", sure: true, url: "https://g/" } },
  moved: { home_team: "Wazalendo", away_team: "Kenya Police", home_score: null, away_score: null, date: "10-01-2099 13:00", original_date: "20-12-2098 13:00", status_info: { status: "rescheduled", new_date: "10-01-2099 13:00", reason: "Rain." }, league_short: "PLM", ground: { place: "x", sure: true, url: "https://g/" } },
  off: { home_team: "Wazalendo", away_team: "Kenya Police", home_score: null, away_score: null, date: "10-01-2099 13:00", status_info: { status: "postponed" }, league_short: "PLM", ground: { place: "x", sure: true, url: "https://g/" } },
  sheet: { home_team: "Western Jaguars", away_team: "Kisumu Youngstars", home_score: 2, away_score: 1, date: "2025-05-24 13:00", league: "Premier League Men", league_short: "PLM", scorers_from: "khu", score_note: "Awarded",
    scorers: [{ team: "home", player_name: "Godfrey Fedha", minute: 55, player_id: "f1" }, { team: "away", player_name: "Ketane Okoth", minute: 10 }], cards: [{ team: "away", player_name: "Asher Ochieng", card_type: "yellow", minute: 40 }] },
  live: { home_team: "Kabras", away_team: "Sailors", home_score: 1, away_score: 0, is_live: true, date: "16-12-2026 15:00", league: "Super League Men", league_short: "SLM" },
};
vi.mock("../api", () => ({
  getMatchDetail: (url) => Promise.resolve(DATA[url]),
  peekMatchDetail: () => null,
  teamLogoUrl: (u) => u,
  getHeadToHead: () => Promise.resolve({ played: 0, matches: [] }),
  peekHeadToHead: () => null,
  peekAllStandings: () => null,
  getAllStandings: () => Promise.resolve({ standings: { plm: { short: "PLM", standings: ["Kenya Police", "Sikh Union Nairobi", "Butali Warriors", "Western Jaguars"].map((team, i) => ({ position: i + 1, team, points: "9", played: "5", goals_for: "10", goals_against: "5" })) } } }),
  peekStats: () => null,
  getStats: () => Promise.resolve({ scorers: [] }),
}));
vi.mock("../utils/shareCard", () => ({ renderMatchCard: vi.fn(), shareCanvas: vi.fn(), slug: (s) => s, shareText: (s) => s }));
import MatchDetail from "./MatchDetail";

describe("MatchDetail score card", () => {
  it("no comparison once the game has been played", async () => {
    render(<MatchDetail matchUrl="ft" onBack={() => {}} onOpenTeam={() => {}} />);
    await screen.findByText("Full time");
    expect(screen.queryByText("Goals a game")).toBeNull();
  });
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
    expect(await screen.findByText("Goals a game")).toBeTruthy(); // the two clubs side by side, only before the game
  });
  it("a match that is near says when it is, and its time stands there once", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2099, 11, 1, 9, 0));
    const { container } = render(<MatchDetail matchUrl="ns" onBack={() => {}} onOpenTeam={() => {}} />);
    expect(await screen.findByText("In 18 days")).toBeTruthy();
    expect(container.querySelector(".mh").textContent.match(/13:00/g)).toHaveLength(1);
    vi.useRealTimers();
  });
  it("a game whose day has passed without a score is not upcoming", async () => {
    render(<MatchDetail matchUrl="old" onBack={() => {}} onOpenTeam={() => {}} />);
    expect(await screen.findByText("No score yet")).toBeTruthy();
    expect(screen.queryByText("Directions")).toBeNull();
    expect(screen.queryByText("Goals a game")).toBeNull();
  });
  it("a game that was moved or postponed says so; only one that will be played shows the way", async () => {
    const { unmount } = render(<MatchDetail matchUrl="moved" onBack={() => {}} onOpenTeam={() => {}} />);
    expect(await screen.findByText(/^Moved from 20-12-2098 13:00 to 10-01-2099 13:00\. Rain\.$/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Directions" })).toHaveAttribute("href", "https://g/");
    unmount();
    render(<MatchDetail matchUrl="off" onBack={() => {}} onOpenTeam={() => {}} />);
    expect(await screen.findByText("Postponed")).toBeTruthy();
    expect(screen.queryByText("Directions")).toBeNull();
  });
  it("a live match says Live", async () => {
    render(<MatchDetail matchUrl="live" onBack={() => {}} onOpenTeam={() => {}} />);
    expect(await screen.findByText("Live")).toBeTruthy();
  });
  it("goals and cards by minute, and how many goals have no name", async () => {
    const open = vi.fn();
    render(<MatchDetail matchUrl="sheet" onBack={() => {}} onOpenTeam={() => {}} onOpenPlayer={open} />);
    await screen.findByText("Goals and cards");
    expect([...document.querySelectorAll(".md-ev-row")].map((r) => r.textContent)).toEqual(["Goal: Ketane Okoth 10'", "Yellow card: Asher Ochieng 40'", "Goal: Godfrey Fedha 55'"]);
    expect(screen.getByText("2 of the 3 goals are named on KHU's match sheet.")).toBeInTheDocument();
    expect(screen.getByText("Sat 24 May 2025 · 13:00")).toBeInTheDocument(); // an old game, from our own record
    expect(screen.getByText("Awarded")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Godfrey Fedha" }));
    expect(open).toHaveBeenCalledWith("f1");
    expect(screen.queryByRole("button", { name: "Ketane Okoth" })).toBeNull(); // on no list of KHU's: no page to open
  });
  it("tapping a team opens its page with the league code", async () => {
    const open = vi.fn();
    render(<MatchDetail matchUrl="ft" onBack={() => {}} onOpenTeam={open} />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Western Jaguars" }));
    expect(open).toHaveBeenCalledWith("https://k/t/wj", "Western Jaguars", "PLM");
  });
});
