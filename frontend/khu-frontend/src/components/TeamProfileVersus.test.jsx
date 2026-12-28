import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const PROFILE = {
  team_name: "Butali Warriors", league_short: "PLM", logo_url: "", squad: [], form: ["W"],
  upcoming_fixtures: [{ date: "10-01-2027 13:00", opponent: "Kenya Police", venue: "City Park" }],
  recent_results: [{ date: "13-12-2026 15:00", opponent: "Wazalendo", result: "3 - 1", outcome: "W", venue: "City Park" }],
};
const answer = vi.hoisted(() => ({ now: null }));
vi.mock("../api", () => ({
  teamLogoUrl: (u) => u, playerPhotoUrl: (id) => `/photo/${id}`,
  peekTeamProfile: () => null, getTeamProfile: () => Promise.resolve(answer.now || PROFILE),
  peekTeamHistory: () => null, getTeamHistory: () => Promise.resolve({ seasons: [] }),
  peekAllStandings: () => ({ standings: { plm: { short: "PLM", standings: [{ team: "Wazalendo", team_logo_url: "https://k/waza.png" }] } } }),
}));
import TeamProfile from "./TeamProfile";

describe("Head-to-head from a team's page", () => {
  it("opens every meeting with the opponent when a result is tapped", async () => {
    const open = vi.fn();
    render(<TeamProfile teamUrl="/t/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} onOpenVersus={open} />);
    fireEvent.click(await screen.findByRole("button", { name: /Butali Warriors v Wazalendo.*Open head-to-head/ }));
    expect(open).toHaveBeenCalledWith({ a: "Butali Warriors", b: "Wazalendo", league: "PLM" });
  });
  it("does the same for an upcoming fixture", async () => {
    const open = vi.fn();
    render(<TeamProfile teamUrl="/t/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} onOpenVersus={open} />);
    fireEvent.click(await screen.findByRole("button", { name: /Butali Warriors v Kenya Police.*Open head-to-head/ }));
    expect(open).toHaveBeenCalledWith({ a: "Butali Warriors", b: "Kenya Police", league: "PLM" });
  });
  it("a game to come opens its own page when it has one", async () => {
    const page = "https://www.kenyahockeyunion.org/joomsport_match/x/", open = vi.fn(), versus = vi.fn();
    answer.now = { ...PROFILE, upcoming_fixtures: [{ ...PROFILE.upcoming_fixtures[0], match_url: page }] };
    render(<TeamProfile teamUrl="/t/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} onOpenMatch={open} onOpenVersus={versus} />);
    fireEvent.click(await screen.findByRole("button", { name: /Butali Warriors v Kenya Police.*Open the match/ }));
    expect([open.mock.calls, versus.mock.calls]).toEqual([[[page]], []]);
    answer.now = null;
  });
  it("a club without a page of its own is followed by its name", async () => {
    answer.now = { ...PROFILE, team_name: "Kisumu Queens" };
    const toggle = vi.fn();
    render(<TeamProfile teamUrl="" teamName="Kisumu Queens" league="PLW" onBack={() => {}} isFavorite={(k) => k === ""} toggleFavorite={toggle} />);
    fireEvent.click(await screen.findByRole("button", { name: "Follow Kisumu Queens" }));
    expect(toggle).toHaveBeenCalledWith("Kisumu Queens", "Kisumu Queens");
    answer.now = null;
  });
  it("a club of earlier seasons opens on its history, without a star", async () => {
    answer.now = { team_name: "Vikings Hockey Club", league_short: "PLW", form: [], recent_results: [], upcoming_fixtures: [], squad: [], last_season: "2024", season_summary: { won: 0 } };
    render(<TeamProfile teamUrl="" teamName="Vikings Hockey Club" league="PLW" onBack={() => {}} isFavorite={() => false} toggleFavorite={() => {}} />);
    expect(await screen.findByText("Last season on record: 2024")).toBeTruthy();
    expect(screen.getAllByRole("tab").map((t) => [t.textContent, t.getAttribute("aria-selected")])).toEqual([["All seasons", "true"], ["Players", "false"]]);
    expect(screen.queryByRole("button", { name: /Follow/ })).toBeNull();
    answer.now = null;
  });
  it("says it in plain words: the place, home or away, and the crest of the other club", async () => {
    answer.now = { ...PROFILE, position: 2, league: "Premier League Men", season_summary: { won: 10, drawn: 7, lost: 1, goals_for: 42, goals_against: 20 },
      recent_results: [{ date: "13-12-2026 15:00", opponent: "Wazalendo", result: "3 - 1", outcome: "W", venue: "A" }] };
    const { container } = render(<TeamProfile teamUrl="/t/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} />);
    expect(await screen.findByText("2nd, Premier League Men")).toBeTruthy();
    expect([...container.querySelectorAll(".tp-stats dt")].map((x) => x.textContent)).toEqual(["Won", "Drawn", "Lost", "Scored", "Let in"]);
    const row = screen.getByText("Wazalendo").closest(".tp-match");
    expect(row).toHaveTextContent(/WazalendoSun 13 Dec(?: 2026)?, away3–1/);
    expect(row.querySelector("img")).toHaveAttribute("src", "https://k/waza.png");
    answer.now = null;
  });
  it("leaves the rows as plain text when there is nowhere to open", async () => {
    render(<TeamProfile teamUrl="/t/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} />);
    expect(await screen.findByText("Wazalendo")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Open head-to-head/ })).toBeNull();
  });
});
