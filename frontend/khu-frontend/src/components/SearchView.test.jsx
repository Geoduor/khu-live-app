import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within, act } from "@testing-library/react";

const INDEX = {
  clubs: [{ name: "Blazers Hockey Club", url: "https://k/blazers", league: "PLW", logo: "", was: ["Telkom Orange"] }, { name: "Kisumu Queens", url: "", league: "PLW", logo: "" },
    { name: "Vikings Hockey Club", url: "https://k/vikings", league: "SLW", logo: "", until: "2024" }],
  players: [["a1", "Festus Onyango", "Butali Warriors", "2026", 0], ...["Ann", "Ben", "Cate", "Dan", "Eve"].map((n, i) => [`b${i}`, `${n} Onyango`, "Impala", "2025", 0])],
  cups: [{ id: "gesoko-2026", name: "Gesoko Cup", date: "2026-12-12" }],
};
const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({ getSearchIndex: () => api.index(), peekSearchIndex: () => api.saved, getSeasons: () => Promise.resolve({ seasons: [{ label: "2018", title: "2018 season", leagues: [] }] }), peekSeasons: () => null, playerPhotoUrl: (id) => id, teamLogoUrl: (u) => u }));
import SearchView from "./SearchView";

const LEAGUES = [{ key: "premier_league_women", short: "PLW", name: "Premier League Women" }, { key: "super_league_women", short: "SLW", name: "Super League Women" }];
const open = vi.fn(), onText = vi.fn();
const show = (props) => render(<SearchView leagues={LEAGUES} onOpen={open} onText={onText} onBack={() => {}} {...props} />);
const type = (text) => fireEvent.change(screen.getByRole("textbox"), { target: { value: text } });
const group = (name) => within(screen.getByRole("region", { name })).getAllByRole("listitem").map((x) => x.textContent);

beforeEach(() => { localStorage.clear(); open.mockClear(); onText.mockClear(); api.saved = INDEX; api.index = () => Promise.resolve(INDEX); });

describe("SearchView", () => {
  it("finds clubs (old names and old clubs too), players, leagues, cups, seasons and screens", async () => {
    show();
    await screen.findByText(/Type the first letters/);
    type("telkom");
    expect(group("Clubs")[0]).toContain("Blazers Hockey ClubPremier League Women, once Telkom Orange");
    type("vikings");
    expect(group("Clubs")[0]).toContain("Last season on record: 2024");
    type("women");
    expect(group("Leagues")).toHaveLength(2);
    type("gesoko");
    expect(group("Tournaments")).toEqual(["Gesoko Cup2026"]);
    type("2018");
    expect(group("Past seasons")).toEqual(["2018 seasonTables, champions and results"]);
    type("under 21");
    expect(group("National teams")).toEqual(["Kenya under-21 menGames, squads and records", "Kenya under-21 womenGames, squads and records"]);
    type("top scorers");
    expect(group("In the app")).toEqual(["Top scorers and stats"]);
    type("umpires");
    expect(group("In the app")).toEqual(["Kenyan umpires abroad"]);
    type("shop");
    expect(screen.getByText(/Nothing found for “shop”/)).toBeInTheDocument(); // no store is open
  });
  it("shows five of a long list, the season of players who are not on this season's, and opens one", async () => {
    show();
    type("onyango");
    expect(group("Players")).toHaveLength(5);
    expect(group("Players").slice(0, 2)).toEqual([expect.stringContaining("Festus OnyangoButali Warriors"), expect.stringContaining("Ann OnyangoImpala, 2025")]);
    fireEvent.click(screen.getByRole("button", { name: "Show all 6" }));
    expect(group("Players")).toHaveLength(6);
    expect(screen.getByRole("status")).toHaveTextContent("6 found");
    fireEvent.click(screen.getByText("Festus Onyango"));
    expect(open).toHaveBeenCalledWith(expect.objectContaining({ kind: "player", id: "a1" }), "onyango");
  });
  it("remembers on this phone what was opened, until it is cleared", async () => {
    const { unmount } = show();
    type("kisumu");
    fireEvent.click(screen.getByText("Kisumu Queens"));
    unmount();
    show();
    expect(group("Opened before")).toEqual([expect.stringContaining("Kisumu Queens")]);
    fireEvent.click(screen.getByText("Kisumu Queens"));
    expect(open).toHaveBeenLastCalledWith(expect.objectContaining({ kind: "club", id: "", title: "Kisumu Queens", league: "PLW" }), "");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.queryByText("Kisumu Queens")).toBeNull();
    expect(localStorage.getItem("khu_searched")).toBe("[]");
  });
  it("tells the address what was typed after a pause, not with every letter", () => {
    vi.useFakeTimers();
    show();
    type("bl"); type("bla");
    act(() => vi.advanceTimersByTime(299));
    expect(onText).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(1));
    expect(onText.mock.calls).toEqual([["bla"]]);
    vi.useRealTimers();
  });
  it("without internet and without a saved list it says so, and still finds the leagues", async () => {
    api.saved = null; api.index = () => Promise.reject(new Error("offline"));
    show();
    expect(await screen.findByText(/could not be loaded/)).toBeInTheDocument();
    type("super");
    expect(group("Leagues")).toEqual(["Super League WomenTable, stats and transfers"]);
  });
});
