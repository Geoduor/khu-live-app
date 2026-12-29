import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const PROFILE = {
  team_name: "Butali Warriors", league_short: "PLM", logo_url: "", squad: [], form: ["W"],
  upcoming_fixtures: [{ date: "10-01-2027 13:00", opponent: "Kenya Police", venue: "City Park" }],
  recent_results: [{ date: "13-12-2026 15:00", opponent: "Wazalendo", result: "3 - 1", outcome: "W", venue: "City Park" }],
};
const answer = vi.hoisted(() => ({ now: null }));
vi.mock("../api", () => ({
  teamLogoUrl: (u) => u, playerPhotoUrl: (id) => `/photo/${id}`, clubPhotoUrl: (p) => p, pictureAgain: () => false,
  peekTeamProfile: () => null, getTeamProfile: () => Promise.resolve(answer.now || PROFILE),
  peekTeamHistory: () => null, getTeamHistory: () => Promise.resolve({ seasons: [] }),
  peekAllStandings: () => ({ standings: { plm: { short: "PLM", standings: [{ team: "Wazalendo", team_logo_url: "https://k/waza.png" }] } } }),
}));
import { keep } from "../utils/clubDesk";
import { OpenPageContext } from "../utils/navContext";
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
  it("shows the place, W D L GF GA, H or A, and the crest of the other club", async () => {
    answer.now = { ...PROFILE, position: 2, league: "Premier League Men", season_summary: { won: 10, drawn: 7, lost: 1, goals_for: 42, goals_against: 20 },
      recent_results: [{ date: "13-12-2026 15:00", opponent: "Wazalendo", result: "3 - 1", outcome: "W", venue: "A" }] };
    const { container } = render(<TeamProfile teamUrl="/t/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} />);
    expect(await screen.findByText("2nd, Premier League Men")).toBeTruthy();
    expect([...container.querySelectorAll(".tp-stats dt")].map((x) => x.textContent)).toEqual(["W", "D", "L", "GF", "GA"]);
    const row = screen.getByText("Wazalendo").closest(".tp-match");
    expect(row).toHaveTextContent(/WazalendoSun 13 Dec(?: 2026)? · A3–1/);
    expect(row.querySelector("img")).toHaveAttribute("src", "https://k/waza.png");
    answer.now = null;
  });
  it("leaves the rows as plain text when there is nowhere to open", async () => {
    render(<TeamProfile teamUrl="/t/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} />);
    expect(await screen.findByText("Wazalendo")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Open head-to-head/ })).toBeNull();
  });
});

describe("What a club adds to its page", () => {
  const open = async (more) => { answer.now = { ...PROFILE, ...more }; const go = vi.fn(); render(<OpenPageContext.Provider value={go}><TeamProfile teamUrl="https://k/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} /></OpenPageContext.Provider>); await screen.findByRole("heading", { name: "Butali Warriors" }); return go; };
  it("asks whoever runs the club to keep the page, as long as nobody does", async () => {
    await open({ club: {}, club_has_key: false });
    expect(screen.getByText(/Do you run Butali Warriors\?/)).toBeInTheDocument();
    expect(decodeURIComponent(screen.getByRole("link", { name: "Ask for the key to this page" }).getAttribute("href"))).toMatch(/^mailto:.*The page of Butali Warriors on KHU Live/);
    expect(screen.queryByText("About the club")).toBeNull();
  });
  it("shows the club's photo and words; nobody else is asked any more", async () => {
    await open({ club: { photo: "/api/clubs/0a1b2c3d4e5f/photo?v=1", about: "We play in Kakamega." }, club_has_key: true });
    expect(screen.getByRole("img", { name: "Butali Warriors, team photo" })).toHaveAttribute("src", "/api/clubs/0a1b2c3d4e5f/photo?v=1");
    expect(screen.getByText("We play in Kakamega.")).toBeInTheDocument();
    expect(screen.queryByText(/Do you run/)).toBeNull();
  });
  it("the phone with the key gets the way to the club's own page", async () => {
    keep("the-key-of-butali-01", { name: "Butali Warriors", url: "https://k/butali" });
    const go = await open({ club: {}, club_has_key: true });
    fireEvent.click(screen.getByRole("button", { name: "Edit your club's page" }));
    expect(go).toHaveBeenCalledWith({ type: "club", token: "the-key-of-butali-01" });
    localStorage.clear();
  });
});
