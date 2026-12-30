import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

const day = vi.hoisted(() => ({ now: null }));
vi.mock("../api", () => ({
  peekAllStandings: () => null,
  getAllStandings: () => Promise.resolve({ standings: { premier_league_men: { standings: [{ team: "Western Jaguars", points: "38", team_logo_url: "" }] } } }),
  getLatestRoundup: () => Promise.resolve({ title: "Kenya hockey round-up, Sat 12 – Sun 13 Dec 2026: TUK Men 1–6 Ulinzi Patriots", url: "/news/kenya-hockey-round-up-2026-12-13" }),
  getSponsors: () => Promise.resolve({ sponsors: [] }),
  getHighlights: () => Promise.resolve({ videos: [] }),
  getKhuNews: () => Promise.resolve({ items: [] }),
  peekKhuNews: () => null,
  getOnThisDay: () => Promise.resolve(day.now),
  peekOnThisDay: () => null,
  getKenya: () => Promise.resolve({ teams: [] }),
  peekKenya: () => null,
  peekLeaders: () => ({}),
  leadersOf: (d) => Object.fromEntries(Object.entries(d?.standings || {}).map(([k, v]) => [k, v.standings[0]])),
  peekLatestRoundup: () => null,
  peekHighlights: () => null,
  ytThumbUrl: (id) => `/thumb/${id}.jpg`,
  sponsorLogoUrl: (id) => id,
  teamLogoUrl: (u) => u,
}));
vi.mock("../utils/track", () => ({ trackSponsor: () => {} }));

import HomeView, { parseKhuDate, spanLabel, dayLabel } from "./HomeView";
import { shortHeadline } from "./RoundupLink";
import { OpenPageContext, OpenVersusContext } from "../utils/navContext";

const leagues = [
  { key: "premier_league_men", name: "Premier League Men", short: "PLM" },
  { key: "national_league_men_ez", name: "National League Men — Eastern Zone", short: "NLM-EZ" },
];
const m = (date, h, hs, a, as_, short, extra = {}) => ({ date, home_team: h, away_team: a, home_score: hs, away_score: as_, league_short: short,
  league: short === "PLM" ? "Premier League Men" : "National League Men — Eastern Zone", match_url: `https://www.kenyahockeyunion.org/joomsport_match/${h}-${a}/`, ...extra });
const results = { results: [ // league by league, as the server sends them
  m("29-11-2026 15:00", "Older", 1, "Game", 0, "PLM"),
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

const at = (y, mo, d) => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(y, mo, d, 9, 0)); };

describe("HomeView", () => {
  it("has the two games for points side by side, also while there is nothing to predict", () => {
    const openPage = vi.fn();
    render(<OpenPageContext.Provider value={openPage}><HomeView {...base} fixtures={{ fixtures: [] }} /></OpenPageContext.Provider>);
    const games = screen.getByRole("region", { name: "All fun and games" }), [fantasy, predict] = within(games).getAllByRole("link");
    expect([fantasy.getAttribute("href"), predict.getAttribute("href")]).toEqual(["#/?o=fantasy", "#/?o=predict"]); // works before the app has loaded
    expect([fantasy.querySelector("b").textContent, predict.querySelector("b").textContent]).toEqual(["Fantasy hockey", "Predictions"]);
    fireEvent.click(fantasy); fireEvent.click(predict);
    expect(openPage.mock.calls).toEqual([[{ type: "fantasy", view: "team" }], [{ type: "predict", view: "games" }]]);
  });
  it("features the top-flight match of the last matchday", () => {
    at(2026, 11, 14);
    render(<HomeView {...base} />);
    vi.useRealTimers();
    const hero = screen.getByText("Result of the weekend").closest("a");
    expect(within(hero).getByText("Butali Warriors")).toBeInTheDocument();
  });
  it("sums up the last and next matchdays in tiles", () => {
    at(2026, 11, 14);
    render(<HomeView {...base} />);
    vi.useRealTimers();
    const last = screen.getByText("Last matchday").closest("a");
    expect(within(last).getByText("3")).toBeInTheDocument();
    expect(within(last).getByText("matches · 13 goals")).toBeInTheDocument();
    fireEvent.click(last);
    expect(base.onGoToResults).toHaveBeenCalled();
    const next = screen.getByText("Next matchday").closest("a");
    expect(within(next).getByText("Sat 19")).toBeInTheDocument();
    expect(within(next).getByText("2 matches · first 13:00")).toBeInTheDocument();
  });
  it("shows results and fixtures as side-scrolling cards, this matchday only", () => {
    at(2026, 11, 14);
    render(<HomeView {...base} />);
    vi.useRealTimers();
    expect(screen.getByText("Sat 12 – Sun 13 Dec")).toBeInTheDocument();
    expect(screen.getByText("Ulinzi Patriots")).toBeInTheDocument();
    expect(screen.queryByText("Old")).toBeNull();
    expect(screen.getByText("Sat 19 – Sun 20 Dec")).toBeInTheDocument();
    const card = (team) => screen.getByText(team).closest(".hm-mini").textContent;
    expect(card("Ulinzi Patriots")).toMatch(/^Eastern ZoneSun/); // the league by name, never by KHU's code
    expect(card("Sikh Union")).toMatch(/^Premier Men.*Sat 19 Dec, 13:00$/); // a game to come says when, in full
  });
  it("features the next fixture when it is nearer than the last results", () => {
    at(2026, 11, 18);
    render(<HomeView {...base} />);
    vi.useRealTimers();
    expect(screen.getByText("Next up")).toBeInTheDocument();
  });
  it("shows live hockey first", () => {
    render(<HomeView {...base} live={{ live: [m("16-12-2026 15:00", "Blazers", 1, "Lakers", 0, "PLM"), m("16-12-2026 15:00", "Sliders", 0, "Swans", 0, "PLM")] }} />);
    expect(screen.getByText("Live now", { selector: ".hm-hero-k" })).toBeInTheDocument();
    expect(screen.getByText("Sliders")).toBeInTheDocument();
  });
  it("a game scored at the ground has its clock, and is your team's while it is on", () => {
    const on = { ...m("16-12-2026 15:00", "Kenya Police", 1, "Blazers", 0, "PLM"), clock: { phase: "HT", since: 1 }, video: "https://www.youtube.com/watch?v=abcdefghijk" };
    render(<HomeView {...base} live={{ live: [on] }} favoriteList={[{ team_url: "u", team_name: "Kenya Police" }]} />);
    expect(screen.getByText("Live, HT", { selector: ".hm-hero-k" })).toBeInTheDocument();
    expect(document.querySelector(".hm-hero-foot").textContent).toMatch(/Live stream$/);
    expect(screen.getByText((_, el) => el?.classList?.contains("hm-sub") && el.textContent === "Live now · 1–0v Blazers")).toBeInTheDocument();
  });
  it("whoever has a link to enter a score finds the way back to it here, until the game is over", () => {
    const openPage = vi.fn(), show = () => render(<OpenPageContext.Provider value={openPage}><HomeView {...base} /></OpenPageContext.Provider>);
    localStorage.setItem("khu_ground", JSON.stringify({ k: { title: "Gorillas v Black Tigers", until: "2099-01-01T00:00:00+03:00", over: false } }));
    const { unmount } = show();
    fireEvent.click(screen.getByRole("button", { name: "Enter the score: Gorillas v Black Tigers" }));
    expect(openPage).toHaveBeenCalledWith({ type: "ground" });
    unmount();
    localStorage.setItem("khu_ground", JSON.stringify({ k: { title: "Gorillas v Black Tigers", until: "2099-01-01T00:00:00+03:00", over: true } }));
    show();
    expect(screen.queryByRole("button", { name: /Enter the score/ })).toBeNull();
    localStorage.removeItem("khu_ground");
  });
  it("gives your team its next match, or offers to follow one", () => {
    const { unmount } = render(<HomeView {...base} favoriteList={[{ team_url: "u", team_name: "Kenya Police" }]} />);
    expect(screen.getByText((_, el) => el?.classList?.contains("hm-sub") && el.textContent === "Next · Sat 19 Decv Sikh Union")).toBeInTheDocument();
    unmount();
    render(<HomeView {...base} onFollowTeams={vi.fn()} />);
    expect(screen.getByText("Follow your club to see its next match here")).toBeInTheDocument();
  });
  it("links the latest round-up with its short headline", async () => {
    render(<HomeView {...base} />);
    const link = await screen.findByText("TUK Men 1–6 Ulinzi Patriots");
    expect(link.closest("a")).toHaveAttribute("href", "/news/kenya-hockey-round-up-2026-12-13");
  });
  it("is made of real links, so it works before the app has loaded and for search engines", () => {
    render(<HomeView {...base} onFollowTeams={vi.fn()} />);
    const goesTo = (text, selector) => screen.getByText(text, selector ? { selector } : undefined).closest("a").getAttribute("href");
    expect(goesTo("Last matchday")).toBe("/results/");
    expect(goesTo("Next matchday")).toBe("/fixtures/");
    expect(goesTo("All results")).toBe("/results/");
    expect(goesTo("All fixtures")).toBe("/fixtures/");
    expect(goesTo("Follow your club to see its next match here")).toBe("/teams/");
    expect(goesTo("Premier League Men", ".hm-league-name")).toBe("/leagues/premier-league-men");
    expect(goesTo("National League · Eastern", ".hm-league-name")).toBe("/leagues/national-league-men-ez");
    expect(goesTo("Black Tigers")).toMatch(/^#\/\?o=match&u=https/);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });
  it("opens a match inside the app", () => {
    render(<HomeView {...base} />);
    fireEvent.click(screen.getByText("Black Tigers"));
    expect(base.onOpenMatch).toHaveBeenCalledWith("https://www.kenyahockeyunion.org/joomsport_match/Black Tigers-Mombasa SC/");
  });
  it("shows a game without a match page as plain text", () => {
    render(<HomeView {...base} results={{ results: [m("13-12-2026 09:00", "Black Tigers", 2, "Mombasa SC", 0, "NLM-EZ", { match_url: "" })] }} fixtures={{ fixtures: [] }} />);
    expect(screen.getAllByText("Black Tigers")[0].closest("a")).toBeNull();
  });
  it("says Loading, not \"no results\", while the first answer is on its way", () => {
    const { rerender } = render(<HomeView {...base} results={null} fixtures={null} loadingResults loadingFixtures />);
    expect(screen.getAllByText("Loading…")).toHaveLength(2);
    rerender(<HomeView {...base} results={{ results: [] }} fixtures={{ fixtures: [] }} />);
    expect(screen.getByText("No results yet")).toBeInTheDocument();
    expect(screen.getByText("Fixtures not out yet")).toBeInTheDocument();
  });
  it("on this day: games of earlier years, on their own day only", async () => {
    const now = new Date(), key = `${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const old = { league_short: "PLM", date: `2018-${key}`, home_team: "Sailors", away_team: "Mvita XI", home_score: 3, away_score: 1, match_url: "" };
    const versus = vi.fn();
    const page = <OpenVersusContext.Provider value={versus}><HomeView {...base} /></OpenVersusContext.Provider>;
    day.now = { day: key, games: [old] };
    const { unmount } = render(page);
    expect(await screen.findByText("On this day")).toBeInTheDocument();
    expect(screen.getByText("Sailors").closest(".hm-mini")).toHaveTextContent(/Premier Men2018.*Sailors3.*Mvita XI1/);
    fireEvent.click(screen.getByText("Sailors")); // an old game without a page of its own opens every meeting of the two
    expect(versus).toHaveBeenCalledWith(expect.objectContaining({ a: "Sailors", b: "Mvita XI", league: "PLM" }));
    unmount();
    day.now = { day: "02-30", games: [old] }; // yesterday's copy
    render(page);
    await Promise.resolve();
    expect(screen.queryByText("On this day")).toBeNull();
  });
  it("lists the top of the tables with the leader, all leagues a tap away", async () => {
    render(<HomeView {...base} />);
    expect(await screen.findByText("Western Jaguars", { selector: ".hm-leader-name" })).toBeInTheDocument();
    fireEvent.click(screen.getByText("Premier League Men", { selector: ".hm-league-name" }));
    expect(base.onSelectLeague).toHaveBeenCalledWith("premier_league_men");
  });
});
