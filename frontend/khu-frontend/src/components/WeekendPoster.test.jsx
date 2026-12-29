import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  teamLogoUrl: (u) => u, peekResults: () => ({ partial: true, results: [] }), getResults: () => Promise.resolve({ results: api.results }),
  peekFixtures: () => null, getFixtures: () => Promise.resolve({ fixtures: [] }),
}));
const drawn = vi.hoisted(() => ({ calls: [] }));
vi.mock("../utils/poster", async (real) => ({ ...(await real()), poster: (o) => { drawn.calls.push(o); return Promise.resolve(new Blob(["x"], { type: "image/png" })); } }));
import WeekendPoster from "./WeekendPoster";

const leagues = [{ short: "PLM", name: "Premier League Men" }, { short: "SLW", name: "Super League Women" }];
const g = (date, short, h, a) => ({ date, league_short: short, home_team: h, away_team: a, home_score: 2, away_score: 1, home_logo_url: "", away_logo_url: "" });
beforeEach(() => {
  drawn.calls.length = 0; URL.createObjectURL = () => "blob:1"; URL.revokeObjectURL = () => {};
  api.results = [g("13-12-2026 11:00", "PLM", "Otters", "Kites"), g("12-12-2026 11:00", "SLW", "Swans", "Pearls"), g("28-11-2026 11:00", "PLM", "Herons", "Otters")];
});

describe("a weekend as pictures", () => {
  it("opens on the last weekend, one picture for each league, and goes back to an earlier one", async () => {
    render(<WeekendPoster what="results" leagues={leagues} onChange={() => {}} onBack={() => {}} />);
    expect(await screen.findByRole("button", { name: "Share all 2 pictures" })).toBeEnabled();
    expect(drawn.calls.map((c) => c.alt)).toEqual(["Premier League Men, Sat 12 – Sun 13 Dec 2026: Otters 2–1 Kites.", "Super League Women, Sat 12 – Sun 13 Dec 2026: Swans 2–1 Pearls."]);
    fireEvent.change(screen.getByRole("combobox", { name: "Weekend" }), { target: { value: "2026-11-23" } });
    expect(await screen.findByRole("button", { name: "Share the picture" })).toBeEnabled();
    expect(drawn.calls.at(-1).alt).toBe("Premier League Men, Sat 28 Nov 2026: Herons 2–1 Otters.");
  });
  it("shows one league's weekends only, and passes a tap on another league on", async () => {
    const change = vi.fn();
    render(<WeekendPoster what="results" league="SLW" leagues={leagues} onChange={change} onBack={() => {}} />);
    await screen.findByRole("button", { name: "Share the picture" });
    expect(screen.getAllByRole("option")).toHaveLength(1);
    fireEvent.click(screen.getByText("Premier Men"));
    expect(change).toHaveBeenCalledWith({ what: "results", league: "PLM" });
  });
  it("says so when there are no games to come", async () => {
    render(<WeekendPoster what="fixtures" leagues={leagues} onChange={() => {}} onBack={() => {}} />);
    expect(await screen.findByText("No games to come")).toBeInTheDocument();
  });
});
