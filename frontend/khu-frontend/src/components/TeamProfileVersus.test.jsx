import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const PROFILE = {
  team_name: "Butali Warriors", league_short: "PLM", logo_url: "", squad: [], form: ["W"],
  upcoming_fixtures: [{ date: "10-01-2027 13:00", opponent: "Kenya Police", venue: "City Park" }],
  recent_results: [{ date: "13-12-2026 15:00", opponent: "Wazalendo", result: "3 - 1", outcome: "W", venue: "City Park" }],
};
vi.mock("../api", () => ({
  teamLogoUrl: (u) => u, playerPhotoUrl: (id) => `/photo/${id}`,
  peekTeamProfile: () => null, getTeamProfile: () => Promise.resolve(PROFILE),
  peekTeamHistory: () => null, getTeamHistory: () => Promise.resolve({ seasons: [] }),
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
  it("leaves the rows as plain text when there is nowhere to open", async () => {
    render(<TeamProfile teamUrl="/t/butali" teamName="Butali Warriors" league="PLM" onBack={() => {}} />);
    expect(await screen.findByText("vs Wazalendo")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Open head-to-head/ })).toBeNull();
  });
});
