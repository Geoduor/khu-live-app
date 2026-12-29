import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";

const clubs = ["Otters", "Herons", "Kites", "Swifts"];
// everybody twice: a club higher on the list always wins 2–0 at home and 2–1 away
const games = (short) => clubs.flatMap((home, i) => clubs.map((away, j) => (i === j ? null : {
  league_short: short, date: `${String(2 + 7 * ((i * 4 + j) % 4)).padStart(2, "0")}-0${5 + (i % 2)}-2026 10:00`, home_team: home, away_team: away, home_score: i < j ? 2 : 1, away_score: i < j ? 0 : 2, scorers: [],
}))).filter(Boolean);
const table = clubs.map((team, i) => ({ position: String(i + 1), team, points: String((3 - i) * 6), played: "6", team_logo_url: `https://www.kenyahockeyunion.org/${team}-150x150.jpg` }));
const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  teamLogoUrl: (u) => `small:${u}`, fullLogoUrl: (u) => `full:${u}`,
  peekAllStandings: () => null, getAllStandings: () => Promise.resolve({ standings: { premier_league_men: { short: "PLM", league: "Premier League Men", season: "2026", standings: api.table, champion: { club: "Otters" } } } }),
  peekResults: () => ({ partial: true, results: [] }), getResults: () => Promise.resolve({ results: [...games("PLM"), ...games("PLW")] }),
  getMatchHistory: (...a) => api.history(...a), getSeason: () => Promise.resolve({ data: { leagues: [{ short: "PLM", league: "Premier League Men", standings: api.old }] } }),
}));
const drawn = vi.hoisted(() => ({ calls: [], shared: vi.fn(() => Promise.resolve("shared")) }));
vi.mock("../utils/poster", async (real) => ({ ...(await real()), poster: (o) => { drawn.calls.push(o); return Promise.resolve(new Blob([String(drawn.calls.length)], { type: "image/png" })); } }));
vi.mock("../utils/shareCard", async (real) => ({ ...(await real()), sharePictures: drawn.shared }));
import SeasonReview from "./SeasonReview";

beforeEach(() => {
  drawn.calls.length = 0; drawn.shared.mockClear(); api.table = table; api.old = table;
  api.history = vi.fn(() => Promise.resolve({ total: 12, matches: games("PLM") }));
  let n = 0; URL.createObjectURL = () => `blob:${(n += 1)}`; URL.revokeObjectURL = () => {};
});
const page = (o = {}) => render(<SeasonReview club="Otters" league="PLM" onBack={() => {}} onOpen={() => {}} {...o} />);

describe("a season in numbers", () => {
  it("draws a club's pictures, each with its numbers in words, and shares them all or one", async () => {
    page();
    const all = await screen.findByRole("button", { name: "Share all 4 pictures" }); // no scorers' picture: KHU names none here
    expect(screen.getByRole("heading", { name: "Season 2026 in numbers" })).toBeInTheDocument();
    expect(screen.getByAltText("Otters: champions of the Premier League Men 2026, 18 points, P6 W6 D0 L0, goals 12–3.")).toHaveAttribute("src", "blob:1");
    expect(drawn.calls.map((c) => [c.at, c.of])).toEqual([[0, 4], [1, 4], [2, 4], [3, 4]]);
    expect(drawn.calls[0].logos.Otters).toEqual(["full:https://www.kenyahockeyunion.org/Otters-150x150.jpg", "small:https://www.kenyahockeyunion.org/Otters-150x150.jpg"]);
    fireEvent.click(all);
    await waitFor(() => expect(drawn.shared).toHaveBeenCalled());
    expect(drawn.shared.mock.calls[0][0].map((x) => x.name)).toEqual(["otters-2026-1.png", "otters-2026-2.png", "otters-2026-3.png", "otters-2026-4.png"]);
    expect(drawn.shared.mock.calls[0][1]).toMatch(/^Otters: season 2026 in numbers\n/);
    fireEvent.click(screen.getByRole("button", { name: "Share this one" }));
    await waitFor(() => expect(drawn.shared).toHaveBeenCalledTimes(2));
    expect(drawn.shared.mock.calls[1][0]).toHaveLength(1);
    expect(api.history).not.toHaveBeenCalled(); // this season's results are on the phone already
  });
  it("goes on to another club of the league, and to the league itself", async () => {
    const open = vi.fn();
    page({ onOpen: open });
    fireEvent.click(await screen.findByRole("button", { name: /Herons/ }));
    expect(open).toHaveBeenCalledWith({ club: "Herons", league: "PLM", season: "" });
    fireEvent.click(screen.getByRole("button", { name: "The league" }));
    expect(open).toHaveBeenLastCalledWith({ club: "", league: "PLM", season: "" });
  });
  it("says where the pictures went when the phone cannot share them", async () => {
    drawn.shared.mockResolvedValueOnce("downloaded");
    page();
    fireEvent.click(await screen.findByRole("button", { name: /^Share all/ }));
    expect(await screen.findByText("The pictures are in your downloads.")).toBeInTheDocument();
  });
  it("reads an old season from the archive, all of it", async () => {
    const all = [...games("PLM"), ...Array.from({ length: 100 }, () => ({ ...games("PLM")[0], home_score: null }))];
    api.history = vi.fn(({ offset }) => Promise.resolve({ total: 112, matches: all.slice(offset, offset + 100) }));
    page({ season: "2025" });
    await screen.findByRole("button", { name: /^Share all/ });
    expect(api.history.mock.calls.map(([q]) => [q.season, q.league, q.offset])).toEqual([["2025", "PLM", 0], ["2025", "PLM", 100]]);
    expect(screen.getByAltText(/^Otters: champions of the Premier League Men 2025,/)).toBeInTheDocument();
  });
  it("an old season with games missing says so instead of showing wrong numbers", async () => {
    api.old = [{ ...table[0], points: "21" }, ...table.slice(1)];
    page({ season: "2019" });
    expect(await screen.findByText("Not enough games")).toBeInTheDocument();
    expect(drawn.calls).toHaveLength(0);
  });
});
