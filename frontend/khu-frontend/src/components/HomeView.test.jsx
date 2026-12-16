import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

vi.mock("../api", () => ({
  getAllStandings: () => Promise.resolve({ standings: { premier_league_men: { standings: [{ team: "Western Jaguars", points: "38", team_logo_url: "" }] } } }),
  getLatestRoundup: () => Promise.resolve({}),
  getSponsors: () => Promise.resolve({ sponsors: [] }),
  sponsorLogoUrl: (id) => id,
  teamLogoUrl: (u) => u,
}));
vi.mock("../utils/track", () => ({ trackSponsor: () => {} }));

import HomeView, { parseKhuDate, spanLabel, dayLabel } from "./HomeView";
import { shortHeadline } from "./RoundupLink";

const leagues = [
  { key: "premier_league_men", name: "Premier League Men", short: "PLM" },
  { key: "national_league_men_ez", name: "National League Men — Eastern Zone", short: "NLM-EZ" },
];
const m = (date, h, hs, a, as_, short, extra = {}) => ({ date, home_team: h, away_team: a, home_score: hs, away_score: as_, league_short: short,
  league: short === "PLM" ? "Premier League Men" : "National League Men — Eastern Zone", match_url: `https://x/${h}-${a}`, ...extra });
const results = { most_recent: [
  m("13-12-2026 11:00", "TUK Men", 1, "Ulinzi Patriots", 6, "NLM-EZ"),
  m("13-12-2026 09:00", "Black Tigers", 2, "Mombasa SC", 0, "NLM-EZ"),
  m("12-12-2026 15:00", "Butali Warriors", 2, "Western Jaguars", 2, "PLM"),
  m("29-11-2026 15:00", "Old", 1, "Match", 0, "PLM"),
] };
const fixtures = { fixtures: [m("19-12-2026 13:00", "Kenya Police", null, "Sikh Union", null, "PLM"), m("20-12-2026 11:00", "Gorillas", null, "TUK Men", null, "NLM-EZ")] };
const base = { leagues, loadingLeagues: false, onSelectLeague: vi.fn(), fixtures, results, live: { live: [] }, loadingFixtures: false,
  loadingResults: false, onOpenMatch: vi.fn(), onOpenTeam: vi.fn(), favoriteList: [], onOpenBracket: vi.fn(), onGoToResults: vi.fn(), onGoToFixtures: vi.fn() };

describe("dates", () => {
  it("reads KHU dates", () => {
    expect(parseKhuDate("13-12-2026 11:00").getHours()).toBe(11);
    expect(dayLabel(parseKhuDate("2026-12-13"))).toBe("Sun 13 Dec");
    expect(parseKhuDate("TBC")).toBe(null);
  });
  it("labels a weekend", () => {
    expect(spanLabel([parseKhuDate("12-12-2026"), parseKhuDate("13-12-2026 11:00")])).toBe("Sat 12 – Sun 13 Dec");
  });
  it("drops the repeated part of a round-up title", () => {
    expect(shortHeadline("Kenya hockey round-up, Sat 12 – Sun 13 Dec 2026: TUK Men 0–5 Parklands")).toBe("TUK Men 0–5 Parklands");
    expect(shortHeadline("Butali stay top")).toBe("Butali stay top");
  });
});

describe("HomeView", () => {
  it("features the top-flight match of the last matchday and groups the rest by league", () => {
    vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(2026, 11, 14, 9, 0));
    render(<HomeView {...base} />);
    vi.useRealTimers();
    expect(screen.getByText("Result of the weekend")).toBeInTheDocument();
    const hero = screen.getByText("Result of the weekend").closest("button");
    expect(within(hero).getByText("Butali Warriors")).toBeInTheDocument();
    expect(screen.getByText(/Last matchday · Sat 12 – Sun 13 Dec/)).toBeInTheDocument();
    expect(screen.getByText("Ulinzi Patriots")).toBeInTheDocument();
    expect(screen.queryByText("Old")).toBeNull(); // an earlier weekend is not this matchday
  });
  it("switches to the next fixtures", () => {
    vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(2026, 11, 14, 9, 0));
    render(<HomeView {...base} />);
    vi.useRealTimers();
    fireEvent.click(screen.getByRole("tab", { name: "Fixtures" }));
    expect(screen.getByText("Next up")).toBeInTheDocument();
    expect(screen.getByText(/Next matchday · Sat 19 – Sun 20 Dec/)).toBeInTheDocument();
    expect(screen.getByText("Gorillas")).toBeInTheDocument();
  });
  it("opens on fixtures when they are nearer than the last results", () => {
    vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(2026, 11, 18, 9, 0));
    render(<HomeView {...base} />);
    vi.useRealTimers();
    expect(screen.getByRole("tab", { name: "Fixtures" })).toHaveAttribute("aria-selected", "true");
  });
  it("shows live hockey first", () => {
    render(<HomeView {...base} live={{ live: [m("16-12-2026 15:00", "Blazers", 1, "Lakers", 0, "PLM")] }} />);
    expect(screen.getByText("Live now")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Live/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("No other matches are live right now.")).toBeInTheDocument();
  });
  it("gives your teams their next match", () => {
    render(<HomeView {...base} favoriteList={[{ team_url: "u", team_name: "Kenya Police" }]} />);
    expect(screen.getByText(/Next · Sat 19 Dec v Sikh Union/)).toBeInTheDocument();
  });
  it("lists league tables with the leader", async () => {
    render(<HomeView {...base} />);
    expect(await screen.findByText("Western Jaguars")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Premier League Men", { selector: ".hm-league-name" }));
    expect(base.onSelectLeague).toHaveBeenCalledWith("premier_league_men");
  });
});
