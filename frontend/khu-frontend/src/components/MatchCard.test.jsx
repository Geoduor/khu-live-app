import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

vi.mock("../api", () => ({ teamLogoUrl: (u) => u }));
vi.mock("../utils/shareCard", () => ({ renderMatchCard: vi.fn(), shareCanvas: vi.fn(), slug: (s) => s, shareText: (s) => s }));
import MatchCard from "./MatchCard";
import { OpenVersusContext } from "../utils/navContext";

const fixture = { home_team: "Butali Warriors", away_team: "Parklands Sports Club", league_short: "PLM", date: "20-12-2026 13:00" };

describe("MatchCard", () => {
  it("opens the KHU match page when there is one", () => {
    const openMatch = vi.fn(), openVersus = vi.fn();
    render(<OpenVersusContext.Provider value={openVersus}><MatchCard match={{ ...fixture, match_url: "https://k/m1" }} onOpenMatch={openMatch} /></OpenVersusContext.Provider>);
    fireEvent.click(screen.getByRole("button", { name: /open match details/ }));
    expect(openMatch).toHaveBeenCalledWith("https://k/m1");
    expect(openVersus).not.toHaveBeenCalled();
  });
  it("without a KHU page (PDF calendar fixtures), opens the head-to-head instead", () => {
    const openVersus = vi.fn();
    render(<OpenVersusContext.Provider value={openVersus}><MatchCard match={fixture} onOpenMatch={vi.fn()} /></OpenVersusContext.Provider>);
    fireEvent.click(screen.getByRole("button", { name: /open head-to-head/ }));
    expect(openVersus).toHaveBeenCalledWith({ a: "Butali Warriors", b: "Parklands Sports Club", league: "PLM" });
  });
  it("is not tappable where head-to-head isn't offered and there is no page", () => {
    render(<MatchCard match={fixture} onOpenMatch={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /open/ })).toBeNull();
  });
});
