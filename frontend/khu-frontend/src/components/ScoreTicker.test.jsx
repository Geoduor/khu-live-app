import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";

vi.mock("../api", () => ({ getTournaments: () => Promise.resolve({ tournaments: [] }), getTournament: () => Promise.resolve({ matches: [] }) }));
import ScoreTicker from "./ScoreTicker";

const game = (o) => ({ home_team: "Butali Warriors", away_team: "Kenya Police", league: "Premier League Men", date: "2026-12-06 15:00", match_url: "https://k/m", ...o });
const results = { results: [game({ home_score: 2, away_score: 1 })] };
const live = { live: [game({ home_score: 1, away_score: 0 })] };
const show = (props) => render(<ScoreTicker live={{ live: [] }} results={results} fixtures={{ fixtures: [] }} onOpenMatch={() => {}} onOpenTournament={() => {}} {...props} />).container.firstChild;

beforeEach(() => localStorage.setItem("khu_ticker", "closed"));

describe("The Scores tab at the edge", () => {
  it("is quiet when nothing is on, and red with LIVE while a game is", () => {
    expect(show({}).className).not.toMatch(/tk-on/);
    expect(screen.getByRole("button", { name: "Show scores" })).toHaveTextContent("SCORES");
    const on = show({ live });
    expect(on.className).toMatch(/tk-on/);
    expect(on.querySelector(".tk-tab")).toHaveTextContent("LIVE");
  });
  it("open, it gives the day in words, newest first, and leaves out KHU's own file labels", () => {
    localStorage.setItem("khu_ticker", "open");
    const old = game({ home_team: "Sailors", date: "29-11-2026 15:00", home_score: 1, away_score: 1, match_url: "https://k/old" });
    const el = show({ results: { results: [old, game({ date: "06-12-2026 16:00", matchday: "PLM Match Sheets 2026 ssn", home_score: 2, away_score: 1 })] } });
    expect([...el.querySelectorAll(".tk-line")].map((x) => x.textContent)).toEqual(["Butali Warriors2", "Kenya Police1"]);
    expect(el.querySelector(".tk-foot").textContent).toMatch(/^Sun 6 Dec( 2026)?$/);
  });
  it("a game with a clock says where it stands", () => {
    localStorage.setItem("khu_ticker", "open");
    expect(show({ live: { live: [game({ home_score: 1, away_score: 0, clock: { phase: "E3", since: 1 } })] } }).querySelector(".tk-foot").textContent).toBe("LIVE End Q3");
  });
  it("on Fixtures and Results it shows for a live game alone", () => {
    expect(show({ onlyLive: true })).toBeNull();
    expect(show({ onlyLive: true, live })).not.toBeNull();
  });
});
