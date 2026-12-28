import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({ teamLogoUrl: (u) => u, peekStats: () => null, getStats: (...a) => api.getStats(...a) }));
vi.mock("../utils/shareCard", () => ({ renderScorersCard: vi.fn(() => Promise.resolve("canvas")), shareCanvas: vi.fn(() => Promise.resolve("shared")), slug: (s) => s, shareText: (s) => s }));
import StatsView from "./StatsView";
import { renderScorersCard } from "../utils/shareCard";

const who = (n, goals, o = {}) => ({ player_id: `p${n}`, player_name: `Player ${n}`, team_name: "Butali Warriors", team_logo_url: "", goals, green_cards: 0, yellow_cards: 0, red_cards: 0, ...o });
const club = (team, value, o = {}) => ({ team, value, games: 18, team_logo_url: "", team_url: `https://k/${team}`, ...o });
const game = (h, hs, as, a, o = {}) => ({ date: "2026-06-05", home_team: h, away_team: a, home_score: hs, away_score: as, match_url: "https://k/m/1", home_logo_url: "", away_logo_url: "", ...o });
const DATA = {
  season: "2026", league_short: "PLM", named: { games: 33, goals: 102 },
  games: { games: 90, goals: 304, draws: 14, home_wins: 40, away_wins: 36, biggest_wins: [game("Butali Warriors", 10, 0, "Parkroad Badgers")], most_goals: [game("Sailors", 6, 5, "Wazalendo", { match_url: "" })] },
  scorers: [who(1, 9), who(2, 7), who(3, 7), who(4, 5), who(5, 4), who(6, 4), who(7, 1)],
  cards: [who(8, 0, { green_cards: 2, yellow_cards: 1 }), who(9, 0, { red_cards: 1 })],
  teams: { complete: true, attack: [club("Butali Warriors", 57), club("Western Jaguars", 45)], defence: [club("Kenya Police", 9)], clean_sheets: [club("Kenya Police", 8)],
    unbeaten: [club("Western Jaguars", 12, { on: true, first: "2026-05-01", last: "2026-12-13" }), club("Kenya Police", 7, { on: false })],
    home: [club("Sikh Union Nairobi", 22, { won: 7, drawn: 1, lost: 1 })], away: [] },
};
const show = (props = {}) => render(<StatsView leagueShort="PLM" leagueName="Premier League Men" onOpenTeam={() => {}} onOpenPlayer={() => {}} onOpenMatch={() => {}} {...props} />);
const card = (name) => screen.findByRole("region", { name });

describe("Stats", () => {
  beforeEach(() => { api.getStats = vi.fn(() => Promise.resolve(DATA)); });

  it("starts with the season in numbers and the top scorers, level players sharing a place", async () => {
    const open = vi.fn();
    show({ onOpenPlayer: open });
    const top = await card("Top scorers");
    expect(api.getStats).toHaveBeenCalledWith("PLM", "");
    expect([...document.querySelectorAll(".st-sums > div")].map((d) => `${d.querySelector("dt").textContent} ${d.querySelector("dd").textContent}`)).toEqual(["Games 90", "Goals 304", "A game 3.4", "Draws 14"]);
    expect([...top.querySelectorAll(".st-rank")].map((x) => x.textContent)).toEqual(["1", "2", "2", "4", "5"]);
    fireEvent.click(within(top).getByRole("button", { name: "Show all 7" }));
    expect([...top.querySelectorAll(".st-rank")].map((x) => x.textContent)).toEqual(["1", "2", "2", "4", "5", "5", "7"]);
    expect(within(top).queryByRole("button", { name: /Show all/ })).toBeNull();
    fireEvent.click(within(top).getByText("Player 3"));
    expect(open).toHaveBeenCalledWith("p3");
    expect(screen.getByText("KHU's match sheets name the scorers of 102 of the 304 goals so far, so a player may have more.")).toBeInTheDocument();
  });

  it("counts cards by colour, in words for screen readers too", async () => {
    show();
    const cards = await card("Cards");
    expect([...cards.querySelectorAll(".st-cards")].map((x) => x.textContent)).toEqual(["2 green1 yellow", "1 red"]);
    expect(cards.querySelectorAll(".md-cardmark-green, .md-cardmark-yellow, .md-cardmark-red").length).toBe(3);
  });

  it("switches between the clubs' lists and opens a club", async () => {
    const open = vi.fn();
    show({ onOpenTeam: open });
    const clubs = await card("Clubs");
    expect(within(clubs).getByText("Butali Warriors").closest(".st-row")).toHaveTextContent("573.2 a game");
    expect(within(clubs).queryByRole("button", { name: "Away" })).toBeNull(); // nothing to show there
    fireEvent.click(within(clubs).getByRole("button", { name: "Home" }));
    expect(within(clubs).getByRole("listitem")).toHaveTextContent("Sikh Union Nairobi7 won, 1 drawn, 1 lost22points");
    fireEvent.click(within(clubs).getByRole("button", { name: "Unbeaten" }));
    const list = screen.getByRole("region", { name: "Clubs" });
    expect(within(list).getAllByRole("listitem").map((l) => l.textContent)).toEqual([expect.stringContaining("Western Jaguars12still going"), expect.stringContaining("Kenya Police7in a row")]);
    fireEvent.click(within(list).getByText("Kenya Police"));
    expect(open).toHaveBeenCalledWith("https://k/Kenya Police", "Kenya Police", "PLM");
  });

  it("opens a game that has a page", async () => {
    const open = vi.fn();
    show({ onOpenMatch: open });
    fireEvent.click(within(await card("Biggest wins")).getByRole("button"));
    expect(open).toHaveBeenCalledWith("https://k/m/1");
    expect(within(await card("Most goals in a game")).queryByRole("button")).toBeNull();
    expect(screen.getByRole("region", { name: "Most goals in a game" })).toHaveTextContent("Sailors 6–5 Wazalendo5 Jun 2026");
  });

  it("an old season with few games: says what is missing, and nothing is still going", async () => {
    api.getStats = vi.fn(() => Promise.resolve({ ...DATA, season: "2019", scorers: [], cards: [], named: { games: 0, goals: 0 }, games: { ...DATA.games, games: 27 },
      teams: { ...DATA.teams, complete: false, clean_sheets: [], unbeaten: [] } }));
    show({ season: "2019" });
    expect(await screen.findByText("KHU's match sheets name no scorers for this league.")).toBeInTheDocument();
    expect(api.getStats).toHaveBeenCalledWith("PLM", "2019");
    expect(screen.getByText("Goals of the clubs are from the league table: we hold 27 games of this season.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Cards" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Unbeaten" })).toBeNull();
    expect(screen.queryByText(/may have more/)).toBeNull();
  });

  it("shares the list of scorers", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: /Share/ }));
    expect(renderScorersCard).toHaveBeenCalledWith(expect.objectContaining({ title: "Premier League Men top scorers", rows: DATA.scorers }), "Goals named on KHU's match sheets");
  });

  it("a league with nothing yet, and no connection", async () => {
    api.getStats = vi.fn(() => Promise.reject(Object.assign(new Error("x"), { response: { status: 404 } })));
    const { unmount } = show();
    expect(await screen.findByText("No stats yet")).toBeInTheDocument();
    unmount();
    api.getStats = vi.fn(() => Promise.reject(new Error("offline")));
    show();
    expect(await screen.findByText("Could not load the stats")).toBeInTheDocument();
  });
});
