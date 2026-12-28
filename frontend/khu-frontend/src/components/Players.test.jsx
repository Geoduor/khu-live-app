import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  teamLogoUrl: (u) => u, playerPhotoUrl: (id) => `/photo/${id}`, peekMoves: () => null, peekTeamProfile: () => null, peekTeamHistory: () => null,
  getMoves: (...a) => api.getMoves(...a), getPlayer: (...a) => api.getPlayer(...a), getTeamProfile: (...a) => api.getTeamProfile(...a), getTeamHistory: () => Promise.resolve({ seasons: [] }),
  peekAllStandings: () => ({ standings: {} }),
}));
import Transfers from "./Transfers";
import TeamProfile from "./TeamProfile";
import PlayerProfile from "./PlayerProfile";

const move = (o) => ({ player_id: "p1", player_name: "JohnMark Odera", league_short: "PLM", season: "2026", from: "Strathmore University", from_season: "2025", from_badge: "", to: "Butali Warriors", to_badge: "", ...o });
const player = (o) => ({ player_id: "a1", player_name: "Festus Onyango", jersey: 1, position: "Goalkeeper", captain: true, has_photo: false, goals: 0, season: "2026", ...o });

describe("Transfers", () => {
  beforeEach(() => {
    api.getMoves = vi.fn(() => Promise.resolve({ season: "2026", moves: [move({}), move({ player_id: "p2", player_name: "Bonny Ndombi", from: "Wazalendo", from_season: "2022", to: "Daikyo Heroes" }),
      move({ player_id: "p3", player_name: "Elsie Jemutai", league_short: "PLW", to: "Amira Sailors Hockey Club" })] }));
  });
  it("lists who joined each club of the league, and when they were last seen elsewhere", async () => {
    const open = vi.fn();
    render(<Transfers leagueShort="PLM" leagueName="Premier League Men" onOpenPlayer={open} />);
    const butali = await screen.findByRole("region", { name: "Butali Warriors" });
    expect(within(butali).getByText("1 new")).toBeInTheDocument();
    expect(within(butali).getByText("from Strathmore University")).toBeInTheDocument(); // last season: no year needed
    expect(screen.getByText("from Wazalendo, last listed in 2022")).toBeInTheDocument();
    expect(screen.queryByText("Elsie Jemutai")).toBeNull(); // another league
    expect(screen.getByText(/not an official transfer list/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("JohnMark Odera"));
    expect(open).toHaveBeenCalledWith("p1");
  });
  it("says so when nobody moved, and asks for the season it is shown for", async () => {
    render(<Transfers season="2025" leagueShort="SLW" leagueName="Super League Women" onOpenPlayer={() => {}} />);
    expect(await screen.findByText("KHU's player lists show nobody new from another club in the Super League Women in 2025.")).toBeInTheDocument();
    expect(api.getMoves).toHaveBeenCalledWith("2025");
  });
});

describe("A club's players", () => {
  const open = async (data) => {
    api.getTeamProfile = () => Promise.resolve({ team_name: "Butali Warriors", league_short: "PLM", form: [], recent_results: [{ opponent: "Kenya Police", result: "2-1", outcome: "W", date: "06-12-2026" }], upcoming_fixtures: [], ...data });
    render(<TeamProfile teamUrl="u" teamName="Butali Warriors" league="PLM" onBack={() => {}} onOpenPlayer={openPlayer} />);
    fireEvent.click(await screen.findByRole("tab", { name: /^Players/ }));
  };
  const openPlayer = vi.fn();
  it("shows this season's players first, with who is new, then those of earlier seasons", async () => {
    await open({ squad: [player({}), player({ player_id: "a2", player_name: "JohnMark Odera", jersey: null, position: "", captain: false, from: "Strathmore University" })],
      squad_before: [player({ player_id: "a3", player_name: "Zack Aura", season: "2025" }), player({ player_id: "a4", player_name: "Griffins Okombe", season: "2024", now_at: "Kenya Police" }), player({ player_id: "a5", player_name: "Old Name", season: "" })] });
    expect(screen.getByRole("tab", { name: "Players (2)" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("#1 · Goalkeeper")).toBeInTheDocument();
    expect(screen.getByText("New, from Strathmore University")).toBeInTheDocument();
    const before = screen.getByText("Players of earlier seasons (3)").closest("details");
    expect(before.open).toBe(false);
    expect(within(before).getByText("Last listed in 2024 · now at Kenya Police")).toBeInTheDocument();
    expect(within(before).getByText("Earlier season")).toBeInTheDocument();
    expect(before.textContent).not.toMatch(/left/i); // KHU's lists are not complete: nobody is said to have left
    fireEvent.click(within(before).getByText("Zack Aura"));
    expect(openPlayer).toHaveBeenCalledWith("a3");
  });
  it("works with a saved copy from before the change, and with no players at all", async () => {
    await open({ squad: [player({})] });
    expect(screen.queryByText(/earlier seasons/)).toBeNull();
  });
  it("says what to expect when KHU has no list", async () => {
    await open({ squad: [] });
    expect(screen.getByText("No players listed yet")).toBeInTheDocument();
  });
});

describe("A player's page", () => {
  const rec = { ...player({}), league: "Premier League Men", league_short: "PLM", team_name: "Butali Warriors", team_url: "u", team_logo_url: "", bio: "", nationality: "", has_stat_line: false, goals_log: [] };
  it("lists the clubs, and leaves out boxes with nothing in them", async () => {
    api.getPlayer = () => Promise.resolve({ ...rec, clubs: [{ season: "2026", team: "Butali Warriors", team_logo_url: "" }, { season: "2025", team: "Strathmore University", team_logo_url: "" }] });
    render(<PlayerProfile playerId="a1" onBack={() => {}} />);
    const clubs = await screen.findByRole("list");
    expect(within(clubs).getAllByRole("listitem").map((l) => l.querySelector("b").textContent + " " + l.lastChild.textContent)).toEqual(["2026 Butali Warriors", "2025 Strathmore University"]);
    expect(screen.queryByText("This season")).toBeNull();
    expect(screen.queryByText(/Goals this season/)).toBeNull();
    expect(screen.queryByText("Awards")).toBeNull();
    expect(screen.queryByText("Played for Kenya")).toBeNull();
  });
  it("lists the tournaments with Kenya's teams, five at first, and opens one", async () => {
    const open = vi.fn();
    const at = (i, o = {}) => ({ id: 1800 + i, team: "men", short: "Men", event: `Cup ${i}`, start: "2025-10-11", games: 1, goals: 0, ...o });
    api.getPlayer = () => Promise.resolve({ ...rec, clubs: [], kenya: { caps: 24, events: [at(15, { games: 6, goals: 2, captain: true }), at(1, { team: "men-u21", short: "U21 men" }), at(2), at(3), at(4), at(5)] } });
    render(<PlayerProfile playerId="a1" onBack={() => {}} onOpenKenya={open} />);
    const first = await screen.findByRole("button", { name: /Cup 15/ });
    expect(first).toHaveTextContent("Cup 15Men, 6 games, 2 goals, captain");
    fireEvent.click(first);
    expect(open).toHaveBeenCalledWith("men", "1815");
    expect(screen.getByText("U21 men, 1 game")).toBeInTheDocument();
    expect(screen.getByText(/^24 caps/)).toBeInTheDocument();
    expect(screen.queryByText("Cup 5")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show all 6" }));
    expect(screen.getByText("Cup 5")).toBeInTheDocument();
  });
  it("shows goals and cards on record, this season and before, and opens the game", async () => {
    const open = vi.fn();
    const none = { goals: 0, green_cards: 0, yellow_cards: 0, red_cards: 0 };
    api.getPlayer = () => Promise.resolve({ ...rec, ...none, goals: 1, green_cards: 2, goals_log: [{ date: "2026-12-06 15:00", opponent: "Kenya Police", minute: 12, match_url: "https://k/m" }],
      clubs: [{ season: "2026", team: "Butali Warriors" }, { season: "2025", team: "Strathmore University" }, { season: "2025", team: "Sailors" }, { season: "2024", team: "Sailors" }],
      seasons: [{ season: "2026", ...none, goals: 1, green_cards: 2 }, { season: "2025", ...none, goals: 6, yellow_cards: 1 }],
      awards: [{ season: "2025", award: "Top scorer", league: "Premier League Men" }] });
    render(<PlayerProfile playerId="a1" onBack={() => {}} onOpenMatch={open} />);
    fireEvent.click(await screen.findByRole("button", { name: /Kenya Police/ }));
    expect(open).toHaveBeenCalledWith("https://k/m");
    expect(screen.getByText("6 Dec 2026")).toBeInTheDocument();
    expect([...document.querySelectorAll(".pl-stats > div")].map((d) => d.textContent)).toEqual(["1Goal", "2Green cards"]); // no box for a colour never shown
    expect(screen.getByText("Top scorer, Premier League Men")).toBeInTheDocument();
    const clubs = screen.getByText("Clubs").parentElement.querySelectorAll("li");
    expect([...clubs].map((l) => l.textContent)).toEqual([expect.stringMatching(/Warriors1 goal, 2 green cards$/), expect.stringMatching(/University6 goals, 1 yellow card$/), expect.stringMatching(/Sailors$/), expect.stringMatching(/Sailors$/)]);
  });
});
