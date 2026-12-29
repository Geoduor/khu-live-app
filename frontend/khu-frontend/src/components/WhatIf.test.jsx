import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({ getWhatIf: (...a) => api.getWhatIf(...a), peekWhatIf: () => null, teamLogoUrl: (u) => u, API_BASE: "" }));
import { OpenPageContext } from "../utils/navContext";
import { fillRest, gameKey, keepPicks, keptPicks, tableWith } from "../utils/whatif";
import WhatIf from "./WhatIf";
import WhatIfLink from "./WhatIfLink";

// KHU's figures come as text
const row = (position, team, points, goal_diff, played = 4, more = {}) => ({ position: String(position), team, team_url: `https://k/${team}`, team_logo_url: "", played: String(played), won: "1", drawn: "1", lost: "1", goals_for: "5", goals_against: "5", goal_diff: String(goal_diff), points: String(points), ...more });
const ROWS = [row(1, "Butali", 9, 6), row(2, "Police", 8, 3), row(3, "Wazalendo", 8, 1), row(4, "Sikh Union", 2, -10)];
const LEFT = [{ home: 0, away: 1, date: "2027-01-24 15:00", venue: "City Park" }, { home: 2, away: 3 }, { home: 3, away: 1 }];
const ZONES = [{ from: 1, to: 2, kind: "up", label: "Play-offs" }];
const DATA = { league: "National League Men — Eastern Zone", short: "NLM-EZ", season: "2026", zones: ZONES, standings: ROWS, left: LEFT };
const names = (rows) => rows.map((r) => `${r.position} ${r.team} ${r.played} ${r.goal_diff} ${r.points}`);
const LEAGUES = [{ key: "nlm_ez", name: "National League Men — Eastern Zone" }, { key: "slm", name: "Super League Men" }];

describe("the table with a fan's results in it", () => {
  it("counts a win as 1–0 and a draw as 0–0, for both clubs, on KHU's own figures", () => {
    expect(names(tableWith(ROWS, LEFT, {}))).toEqual(["1 Butali 4 6 9", "2 Police 4 3 8", "3 Wazalendo 4 1 8", "4 Sikh Union 4 -10 2"]);
    const now = tableWith(ROWS, LEFT, { "Butali|Police": "a", "Wazalendo|Sikh Union": "d" });
    expect(names(now)).toEqual(["1 Police 5 4 11", "2 Butali 5 5 9", "3 Wazalendo 5 1 9", "4 Sikh Union 5 -10 3"]); // level on points: the goal difference
    expect([now[0].won, now[1].lost, now[2].drawn, now[0].goals_for, now[1].goals_against, now[0].was]).toEqual([2, 2, 2, 6, 6, 2]);
    expect(ROWS[0].played).toBe("4"); // KHU's own are left alone
  });

  it("leaves KHU's order alone until a result is picked, also where it is not by the goals", () => {
    const rows = [row(1, "B", 5, 0), row(2, "A", 5, 3)];
    expect(names(tableWith(rows, [{ home: 0, away: 1 }], {}))).toEqual(["1 B 4 0 5", "2 A 4 3 5"]);
    expect(names(tableWith(rows, [{ home: 0, away: 1 }], { "B|A": "d" }))).toEqual(["1 A 5 3 6", "2 B 5 0 6"]);
  });

  it("level on points and goal difference: more goals first, then the place now", () => {
    const rows = [row(1, "A", 5, 0), row(2, "B", 5, 0, 4, { goals_for: "9", goals_against: "9" }), row(3, "C", 5, 0), row(4, "D", 0, 0), row(5, "E", 0, 0)];
    expect(tableWith(rows, [{ home: 3, away: 4 }], { "D|E": "d" }).map((r) => r.team).join("")).toBe("BACDE");
  });

  it("fills in the rest with the club that is higher now, and keeps what was picked", () => {
    expect(fillRest(ROWS, LEFT, { "Butali|Police": "d" })).toEqual({ "Butali|Police": "d", "Wazalendo|Sikh Union": "h", "Sikh Union|Police": "a" });
    expect(gameKey(ROWS, LEFT[2])).toBe("Sikh Union|Police");
  });

  it("keeps the picks of each league and season on the phone, and nothing once they are gone", () => {
    localStorage.clear();
    keepPicks("PLM 2027", { "A|B": "h" }); keepPicks("SLM 2026", { "C|D": "d" });
    expect([keptPicks("PLM 2027"), keptPicks("SLM 2026"), keptPicks("PLM 2026")]).toEqual([{ "A|B": "h" }, { "C|D": "d" }, {}]);
    keepPicks("PLM 2027", {});
    expect(JSON.parse(localStorage.getItem("khu_whatif"))).toEqual({ "SLM 2026": { "C|D": "d" } });
    localStorage.setItem("khu_whatif", "[1"); expect(keptPicks("SLM 2026")).toEqual({});
  });
});

describe("What if? the page", () => {
  beforeEach(() => { localStorage.clear(); api.getWhatIf = vi.fn(async () => DATA); });
  const show = async (props = {}) => {
    const onLeague = vi.fn();
    await act(async () => { render(<WhatIf league="nlm_ez" leagues={LEAGUES} isFavorite={() => false} onLeague={onLeague} onBack={() => {}} {...props} />); });
    return { onLeague };
  };
  const first = () => within(screen.getByRole("table")).getAllByRole("row")[1].textContent;
  const game = (name) => within(screen.getByRole("group", { name }));
  const tap = (el) => act(async () => { fireEvent.click(el); });

  it("shows the table and the games left, by day, those without a day last", async () => {
    await show();
    expect(screen.getByText("3 games left. Tap who wins, and see the table it makes.")).toBeInTheDocument();
    expect(screen.getAllByRole("region").map((r) => r.getAttribute("aria-label")).at(-1)).toBe("No day yet");
    expect(screen.getByRole("heading", { name: /^Sunday 24 Jan(?: 2027)?$/ })).toBeInTheDocument();
    expect(screen.getByText("15:00 · City Park")).toBeInTheDocument();
    expect(screen.getByText("1–2 Play-offs")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start again" })).toBeNull();
    expect(screen.queryByLabelText("Games of")).toBeNull(); // three games need no filter
    expect(document.body.textContent).not.toMatch(/odds|bet|\b1 ?X ?2\b/i);
  });

  it("a tap picks, another tap on it takes it back, and the picks are there on the next visit", async () => {
    await show();
    await tap(game("Butali v Police").getByRole("button", { name: "Police" }));
    expect(game("Butali v Police").getByRole("button", { name: "Police" })).toHaveAttribute("aria-pressed", "true");
    expect(first()).toMatch(/Police.*11/);
    expect(keptPicks("NLM-EZ 2026")).toEqual({ "Butali|Police": "a" });
    await tap(game("Butali v Police").getByRole("button", { name: "Draw" }));
    expect(game("Butali v Police").getByRole("button", { name: "Police" })).toHaveAttribute("aria-pressed", "false");
    expect(first()).toMatch(/Butali.*10/);
    await tap(game("Butali v Police").getByRole("button", { name: "Draw" }));
    expect(keptPicks("NLM-EZ 2026")).toEqual({});
    await tap(game("Sikh Union v Police").getByRole("button", { name: "Sikh Union" }));
    document.body.innerHTML = ""; await show();
    await waitFor(() => expect(game("Sikh Union v Police").getByRole("button", { name: "Sikh Union" })).toHaveAttribute("aria-pressed", "true"));
  });

  it("fills in the rest at once, and starts again", async () => {
    await show();
    await tap(game("Wazalendo v Sikh Union").getByRole("button", { name: "Draw" }));
    await tap(screen.getByRole("button", { name: /^The higher club wins every game/ }));
    expect(Object.values(keptPicks("NLM-EZ 2026")).sort()).toEqual(["a", "d", "h"]);
    expect(screen.queryByRole("button", { name: /^The higher club wins every game/ })).toBeNull(); // nothing left to fill in
    expect(screen.getByRole("button", { name: /Share this table/ })).toBeInTheDocument();
    await tap(screen.getByRole("button", { name: "Start again" }));
    expect(keptPicks("NLM-EZ 2026")).toEqual({});
    expect(screen.queryByRole("button", { name: /Share this table/ })).toBeNull();
  });

  it("a long list opens on the club one follows, and can show all", async () => {
    const clubs = Array.from({ length: 6 }, (_, i) => row(i + 1, `Club ${i + 1}`, 9 - i, 0)), left = [];
    for (let h = 0; h < 6; h += 1) for (let a = 0; a < 6; a += 1) if (h !== a) left.push({ home: h, away: a });
    api.getWhatIf = vi.fn(async () => ({ ...DATA, standings: clubs, left }));
    await show({ isFavorite: (key) => /Club 3$/.test(key) });
    expect(screen.getByLabelText("Games of")).toHaveValue("Club 3");
    expect(screen.getAllByRole("group")).toHaveLength(10);
    fireEvent.change(screen.getByLabelText("Games of"), { target: { value: "" } });
    expect(screen.getAllByRole("group")).toHaveLength(30);
  });

  it("goes to another league, says when every game has been played, and when it cannot load", async () => {
    api.getWhatIf = vi.fn(async () => ({ ...DATA, left: [] }));
    const { onLeague } = await show();
    expect(screen.getByText("Every game has been played")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("League"), { target: { value: "slm" } });
    expect(onLeague).toHaveBeenCalledWith("slm");
    document.body.innerHTML = ""; api.getWhatIf = vi.fn(async () => { throw new Error("no"); });
    await show();
    expect(screen.getByText("Could not load the table")).toBeInTheDocument();
    expect(screen.getByLabelText("League")).toBeInTheDocument(); // another league may still open
  });
});

describe("the way in from the table", () => {
  const link = (rows) => { const open = vi.fn(); render(<OpenPageContext.Provider value={open}><WhatIfLink league="nlm_ez" rows={rows} /></OpenPageContext.Provider>); return open; };
  it("is there from the first game until nobody has a game left", () => {
    const open = link(ROWS);
    fireEvent.click(screen.getByRole("button", { name: /What if\?/ }));
    expect(open).toHaveBeenCalledWith({ type: "whatif", league: "nlm_ez" });
    document.body.innerHTML = "";
    for (const played of ["6", "0"]) link(ROWS.map((r) => ({ ...r, played })));
    expect(screen.queryByRole("button")).toBeNull();
  });
});
