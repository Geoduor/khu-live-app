import { describe, it, expect, vi, beforeEach } from "vitest";
import { useState } from "react";
import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  teamLogoUrl: (u) => u, getStats: (...a) => api.getStats(...a), peekStats: () => null,
  peekSeasons: () => null, peekSeason: () => null, peekMatchHistory: () => null, peekMoves: () => null,
  getMoves: (season) => Promise.resolve({ season: season || "2026", moves: [{ player_id: "p", player_name: "Moses Muigai", league_short: "PLM", from: "Strathmore University", from_season: "2017", to: "Western Jaguars" }] }),
  getSeasons: (...a) => api.getSeasons(...a), getSeason: (...a) => api.getSeason(...a), getMatchHistory: (...a) => api.getMatchHistory(...a),
}));
import TableView from "./TableView";
import Champions from "./Champions";
import { PastResults, UnplayedGames } from "./PastMatches";

const lg = (short, name, gender, tier, o = {}) => ({ short, name, gender, tier, table: true, results: 0, moves: 0, won: null, ...o });
const won = (club, points = "", o = {}) => ({ club, points, badge: "", by: "", url: "", ...o });
const SEASONS = { current: "2026", seasons: [
  { label: "2021", title: "2021 season", note: "Not played (Covid-19)", leagues: [] },
  { label: "2018", title: "2018 season", note: "", leagues: [
    lg("PLM", "Premier League Men", "men", 1, { results: 122, moves: 1, won: won("Butali Warriors", 60, { by: "Nation", url: "https://nation.africa/x" }) }),
    lg("PLW", "Premier League Women", "women", 1, { results: 40, won: won("Telkom Orange", 36) }),
    lg("NLM-PO", "National League Men — Playoffs", "men", 3, { table: false, results: 4, won: won("Wazalendo Masters") })] },
  { label: "2013", title: "2013 season", note: "", leagues: [
    lg("PLM", "Premier League Men", "men", 1, { table: false, won: won("Kenya Police") }),
    lg("NLW", "National League Women", "women", 1, { table: false, won: won("Telkom Orange", "", { by: "Nation", url: "https://nation.africa/y" }) })] },
] };
const row = (position, team, points) => ({ position, team, points, played: 22, won: 1, drawn: 1, lost: 1, goal_diff: 3, team_url: `https://k/${team}` });
const LEAGUES = [{ key: "premier_league_men", name: "Premier League Men", short: "PLM" }, { key: "premier_league_women", name: "Premier League Women", short: "PLW" }, { key: "nlm_cz", name: "National League Men — Central Zone", short: "NLM-CZ" }];
const NOW = { league: "Premier League Men", season: "2026", total_teams: 1, standings: [row(1, "Western Jaguars", 38)] };
const game = (o) => ({ home_team: "Kenya Police", away_team: "Butali Warriors", home_score: 1, away_score: 2, state: "FT", date: "09-12-2018 16:00", league: "Premier League Men", league_short: "PLM", ...o });

function Page({ start = null, league = "premier_league_men", ...props }) {
  const [past, setPast] = useState(start);
  const [selected, setSelected] = useState(league);
  const [view, setView] = useState("table");
  return (
    <>
      <output>{past ? `${past.season}/${past.short}` : selected}</output>
      <TableView leagues={LEAGUES} selectedLeague={selected} setSelectedLeague={setSelected} past={past} setPast={setPast} view={view} setView={setView} standings={NOW} loading={false}
        isFavorite={() => false} {...props} />
    </>
  );
}
const place = () => document.querySelector("output").textContent;

describe("Places of the table", () => {
  it("marks the places that lead somewhere, says where, and names the champion once the title is won", () => {
    const table = { ...NOW, standings: [1, 2, 3, 4].map((n) => row(n, `Club ${n}`, 9 - n)), champion: won("Club 1", "8"),
      zones: [{ from: 1, to: 2, kind: "up", label: "Africa club cup" }, { from: 4, to: 4, kind: "down", label: "Relegation" }] };
    const { container } = render(<Page standings={table} />);
    expect([...container.querySelectorAll("tbody tr")].map((r) => (/lt-z-\w+/.exec(r.className) || [""])[0])).toEqual(["lt-z-up", "lt-z-up", "", "lt-z-down"]);
    expect([...container.querySelectorAll(".lt-key li")].map((x) => x.textContent)).toEqual(["1–2 Africa club cup", "4 Relegation"]);
    expect(screen.getByRole("region", { name: "Champions" })).toHaveTextContent("Champions 2026Club 18 points");
  });
});
const pick = async (year) => {
  await screen.findByRole("option", { name: year });
  fireEvent.change(screen.getByLabelText("Season"), { target: { value: year.slice(0, 4) } });
};

beforeEach(() => {
  api.getSeasons = vi.fn(() => Promise.resolve(SEASONS));
  api.getStats = vi.fn(() => new Promise(() => {}));
  api.getSeason = vi.fn((label) => Promise.resolve({ label, data: { leagues: [
    { short: "PLM", standings: [row(1, "Butali Warriors", 60), row(2, "Kenya Police", 60)], groups: [], about: "Worked out from the 122 of 132 results we could find.", final: true },
    { short: "PLW", standings: [row(1, "Telkom Orange", 36)], groups: [], about: "", final: true }] } }));
  api.getMatchHistory = vi.fn(() => Promise.resolve({ total: 122, matches: [game()] }));
});

describe("Table page", () => {
  it("opens on this season and lists every other season once", async () => {
    render(<Page />);
    expect(screen.getByText("Western Jaguars")).toBeInTheDocument();
    expect(screen.getByText("2026 season · 1 teams")).toBeInTheDocument(); // leagues go on to the next season one by one
    expect(screen.queryByText("Champions 2026")).toBeNull();
    await screen.findByRole("option", { name: "2018" });
    expect(within(screen.getByLabelText("Season")).getAllByRole("option").map((o) => o.textContent)).toEqual(["This season", "2021 (no season)", "2018", "2013"]);
  });

  it("a past season shows who won, the table and where it comes from", async () => {
    render(<Page />);
    await pick("2018");
    expect(place()).toBe("2018/PLM");
    expect(await screen.findByText("Worked out from the 122 of 132 results we could find.")).toBeInTheDocument();
    expect(screen.getByText("Champions").parentElement).toHaveTextContent("Butali Warriors");
    expect(screen.getByText("points", { exact: false }).textContent).toBe("60 points");
    expect(document.querySelectorAll(".lt tbody tr").length).toBe(2);
    expect(document.querySelector(".lt-move, .lt-gain")).toBeNull(); // no arrows left over from this season's table
    const source = screen.getByRole("link", { name: "Nation" });
    expect(source).toHaveAttribute("href", "https://nation.africa/x");
    expect(source).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("shows the season's results of that league, with a page at a time", async () => {
    render(<Page start={{ season: "2018", short: "PLM" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Results" }));
    expect(await screen.findByText("Sunday 9 Dec 2018")).toBeInTheDocument();
    expect(api.getMatchHistory).toHaveBeenCalledWith(expect.objectContaining({ season: "2018", league: "PLM", kind: "results", offset: 0 }));
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    await waitFor(() => expect(api.getMatchHistory).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 1 })));
  });

  it("keeps the league when the season changes, there and back", async () => {
    render(<Page league="premier_league_women" />);
    await pick("2018");
    expect(place()).toBe("2018/PLW");
    await pick("2013"); // the women's top league was called the National League
    expect(place()).toBe("2013/NLW");
    expect(screen.getByText("KHU's website kept no table or results for this league.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Season"), { target: { value: "" } });
    expect(place()).toBe("premier_league_women");
  });

  it("a play-off has results and a champion but no table to switch to", async () => {
    render(<Page start={{ season: "2018", short: "NLM-PO" }} />);
    expect(await screen.findByText("Sunday 9 Dec 2018")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Table" })).toBeNull();
    expect(screen.getByText("Wazalendo Masters")).toBeInTheDocument();
  });

  it("a season that was not played says why", async () => {
    render(<Page />);
    await pick("2021 (no season)");
    expect(screen.getByText("No 2021 season")).toBeInTheDocument();
    expect(screen.getByText("Not played (Covid-19).")).toBeInTheDocument();
  });

  it("a year we don't have, or no connection, falls back to this season", async () => {
    const { unmount } = render(<Page start={{ season: "1999", short: "PLM" }} />);
    await waitFor(() => expect(place()).toBe("premier_league_men"));
    unmount();
    api.getSeasons = () => Promise.reject(new Error("offline"));
    render(<Page start={{ season: "2018", short: "PLM" }} />);
    await waitFor(() => expect(place()).toBe("premier_league_men"));
    expect(screen.getByText("Western Jaguars")).toBeInTheDocument();
  });

  it("offers transfers only for seasons that have some, and always for this one", async () => {
    render(<Page start={{ season: "2018", short: "PLM" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Transfers" }));
    expect(await screen.findByText("Moses Muigai")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Premier Women" }));
    expect(screen.queryByRole("button", { name: "Transfers" })).toBeNull(); // back to the table, not an empty page
    expect(document.querySelector(".lt")).not.toBeNull();
    fireEvent.change(screen.getByLabelText("Season"), { target: { value: "" } });
    expect(screen.getByRole("button", { name: "Transfers" })).toBeInTheDocument();
  });

  it("leaves this season's results to the Results page; an old season keeps its own", async () => {
    render(<Page />);
    expect([...document.querySelectorAll(".sn-tabs button")].map((b) => b.textContent)).toEqual(["Table", "Stats", "Transfers"]);
    fireEvent.change(await screen.findByLabelText("Season"), { target: { value: "2018" } });
    expect(await screen.findByRole("button", { name: "Results" })).toBeInTheDocument();
  });

  it("stays on Stats when the season or the league changes, and asks for the right one", async () => {
    render(<Page />);
    fireEvent.click(screen.getByRole("button", { name: "Stats" }));
    expect(api.getStats).toHaveBeenLastCalledWith("PLM", "");
    await pick("2018");
    expect(await screen.findByRole("button", { name: "Stats" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(api.getStats).toHaveBeenLastCalledWith("PLM", "2018"));
    fireEvent.click(screen.getByRole("tab", { name: "Premier Women" }));
    await waitFor(() => expect(api.getStats).toHaveBeenLastCalledWith("PLW", "2018"));
    fireEvent.click(screen.getByRole("button", { name: /^Results/ }));
    fireEvent.change(screen.getByLabelText("Season"), { target: { value: "" } });
    expect(screen.getByRole("button", { name: "Table" })).toHaveAttribute("aria-pressed", "true"); // this season has no Results here
  });

  it("names the players honoured at the end of a season", async () => {
    const open = vi.fn();
    const from = { by: "Hockey Jamii 7", url: "https://k/jamii-7.pdf", season: "2018", short: "PLM" };
    const honoured = [{ ...from, award: "MVP", player: "Griffins Okombe", club: "Wazalendo", player_id: "g1" }, { ...from, award: "Top scorer", player: "Denzel Rono", club: "", player_id: "" }];
    api.getSeasons = () => Promise.resolve({ current: "2026", seasons: [{ label: "2018", title: "2018 season", note: "", leagues: [lg("PLM", "Premier League Men", "men", 1, { results: 122, awards: honoured }),
      lg("NLM-EZ", "National League Men — Eastern Zone", "men", 3, { results: 9, awards: honoured.map((a) => ({ ...a, short: "NLM" })) })] }] });
    render(<Page start={{ season: "2018", short: "PLM" }} onOpenPlayer={open} />);
    const list = await screen.findByRole("region", { name: "Honours" });
    expect(within(list).getAllByRole("listitem").map((l) => l.textContent)).toEqual(["MVPGriffins OkombeWazalendo", "Top scorerDenzel Rono"]);
    expect(within(list).getAllByRole("button")).toHaveLength(1); // a name on no list of KHU's has no page
    fireEvent.click(within(list).getByText("Griffins Okombe"));
    expect(open).toHaveBeenCalledWith("g1");
    expect(screen.getByRole("link", { name: "Hockey Jamii 7" })).toHaveAttribute("href", "https://k/jamii-7.pdf");
    fireEvent.click(screen.getByRole("tab", { name: "National · Eastern" }));
    expect(screen.getByText("MVP, all zones")).toBeInTheDocument();
  });
});

describe("Champions list", () => {
  it("names the winners year by year and opens a season", async () => {
    const open = vi.fn();
    render(<Champions onOpenSeason={open} />);
    const r = (await screen.findByRole("button", { name: "2013 season: tables and results" })).closest("tr");
    expect(r).toHaveTextContent("Kenya Police");
    expect(r).toHaveTextContent("Telkom Orange"); // the National League was the women's top league
    fireEvent.click(r);
    expect(open).toHaveBeenCalledWith("2013");
    expect(screen.getByText("Not played (Covid-19)")).toBeInTheDocument();
  });
  it("has the titles of this season as soon as they are won; that year opens this season's table", async () => {
    api.getSeasons = () => Promise.resolve({ ...SEASONS, decided: [{ label: "2026", title: "2026 season", note: "", leagues: [lg("PLM", "Premier League Men", "men", 1, { won: won("Western Jaguars", "38") }), lg("NLM-SZ", "National League Men — Southern Zone", "men", 3, { won: won("Bay Club") })] }] });
    const open = vi.fn();
    render(<Champions onOpenSeason={open} />);
    const r = (await screen.findByRole("button", { name: "2026 season: tables and results" })).closest("tr");
    expect(r).toHaveTextContent("Western JaguarsNot known");
    fireEvent.click(r);
    expect(open).toHaveBeenCalledWith("");
  });
  it("club by club: how many titles, those under an earlier name too", async () => {
    const both = { ...SEASONS.seasons[1], label: "2019", leagues: [lg("PLW", "Premier League Women", "women", 1, { won: won("Blazers") })] };
    const renamed = SEASONS.seasons.map((s) => ({ ...s, leagues: s.leagues.map((l) => (l.won?.club === "Telkom Orange" ? { ...l, won: { ...l.won, now: "Blazers" } } : l)) }));
    api.getSeasons = () => Promise.resolve({ seasons: [both, ...renamed] });
    render(<Champions onOpenSeason={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "By club" }));
    expect(within(screen.getByRole("region", { name: "Women" })).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["Blazers2019, 2018, 20132 of them as Telkom Orange3titles"].map((t) => expect.stringContaining(t.replace("Blazers", ""))));
    expect(within(screen.getByRole("region", { name: "Men" })).getAllByRole("listitem")).toHaveLength(2);
  });
});

describe("Old games", () => {
  it("past seasons open on the last one played, with its own leagues to choose from", async () => {
    render(<PastResults />);
    await waitFor(() => expect(api.getMatchHistory).toHaveBeenCalledWith(expect.objectContaining({ season: "2018", league: "", team: "" })));
    expect(within(screen.getByLabelText("League")).getAllByRole("option").map((o) => o.textContent)).toEqual(["All leagues", "Premier League Men", "Premier League Women", "National League Men — Playoffs"]);
    fireEvent.change(screen.getByLabelText("Season"), { target: { value: "" } });
    await waitFor(() => expect(api.getMatchHistory).toHaveBeenLastCalledWith(expect.objectContaining({ season: "" })));
  });
  it("waits for the typing to stop before it searches for a team", async () => {
    render(<PastResults />);
    await screen.findByText("122 results");
    for (const t of ["St", "Strath"]) fireEvent.change(screen.getByLabelText("Team"), { target: { value: t } });
    await waitFor(() => expect(api.getMatchHistory).toHaveBeenLastCalledWith(expect.objectContaining({ team: "Strath" })));
    expect(api.getMatchHistory).not.toHaveBeenCalledWith(expect.objectContaining({ team: "St" }));
  });
  it("games with no score yet are those of the season each league shows", async () => {
    render(<UnplayedGames leagues={LEAGUES} />);
    await waitFor(() => expect(api.getMatchHistory).toHaveBeenCalledWith(expect.objectContaining({ kind: "fixtures", season: "now" })));
  });
  it("offers another try when the list cannot be loaded", async () => {
    api.getMatchHistory = vi.fn(() => Promise.reject(new Error("offline")));
    render(<PastResults />);
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(api.getMatchHistory).toHaveBeenCalledTimes(2));
  });
});
