import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

// The Gesoko Memorial tournament as entered on the admin page: pools in the description, fixtures to come.
const GESOKO = {
  id: "gesoko", name: "Gesoko Memorial Hockey Tournament 4th Edition", start_date: "2026-12-19", end_date: "2026-12-20",
  venue: "Kisumu Simba", status: "upcoming", ground: { place: "Simba Club, Ogada Street, Kisumu, Kenya", sure: true, url: "https://www.google.com/maps/dir/?api=1&destination=Simba+Club" },
  description: [
    "Teams — Men Pool A: UOE, BMF, Wangdu, Basongo, Veterans Academy",
    "Teams — Men Pool B: Yudhe, Strikers, Eldoret Select, Machindye HC, Kisumu Veterans",
    "Teams — Men Pool C: AU, HEHA, Fishers, The Boys, Siaya Wazee, Ndume za Nyani",
    "Teams — Men Pool D: K-KAS, Chai-Na, Maseno, MMUST, Gorilla, Challenge Masters",
    "Teams — Women Pool A: Legends, Sheywe, Tunza USA, Golden Sticks, Kisumu Queens",
    "Teams — Women Pool B: Ng'iya, MMUST, Gorilla, Meximed, Tunza KE",
    "Teams — Exhibition: Mutumbu Development Girls & Boys, Fearless Flyers Development, Jenga Sports Club",
  ].join("\n"),
};
const game = (id, date, div, pool, h, a, hs = null, as = null, live = null) => ({
  match_id: id, date, stage: `${div} – ${pool}`, group_name: `${div} ${pool}`, home_team: h, away_team: a, home_score: hs, away_score: as,
  ...(live ? { live: { home_score: live[0], away_score: live[1] } } : {}),
});
const row = (team, position, p = 0, w = 0, d = 0, l = 0, gf = 0, ga = 0) => ({
  team, position, played: p, won: w, drawn: d, lost: l, goals_for: gf, goals_against: ga, goal_diff: gf - ga, points: w * 3 + d,
});
const SATURDAY = {
  tournament: GESOKO, live_count: 1, totals: { matches: 4, played: 2 },
  matches: [
    game("g1", "2026-12-19 08:00", "Men", "Pool A", "UOE", "BMF", 3, 1),
    game("g2", "2026-12-19 09:00", "Men", "Pool A", "Wangdu", "Basongo", 0, 0),
    game("g3", "2026-12-19 12:30", "Men", "Pool A", "BMF", "Wangdu", null, null, [1, 0]),
    game("w1", "2026-12-19 14:00", "Women", "Pool A", "Legends", "Sheywe"),
  ],
  group_tables: [
    { group: "Men Pool A", rows: [row("UOE", 1, 1, 1, 0, 0, 3, 1), row("Basongo", 2, 1, 0, 1, 0), row("Wangdu", 3, 1, 0, 1, 0), row("BMF", 4, 1, 0, 0, 1, 1, 3)] },
    { group: "Women Pool A", rows: [row("Legends", 1), row("Sheywe", 2)] },
  ],
};
let sheetDetails = null, lineupSheet = null;
let detail = { tournament: GESOKO, matches: [], group_tables: [], totals: { matches: 0, played: 0 }, live_count: 0 };
vi.mock("../api", () => ({
  getTournaments: () => Promise.resolve({ tournaments: [{ ...GESOKO, matches_total: 0, matches_played: 0 }] }),
  peekTournaments: () => null,
  getTournament: () => Promise.resolve(detail),
  getTournamentMatch: () => Promise.resolve({ details: sheetDetails, ...(lineupSheet ? { sheet: lineupSheet } : {}) }),
}));
import TournamentsView, { shootout, stageLabel, orderDivisions, buildPools, teamDivisions, confirmedTeams } from "./TournamentsView";
import { daysBetween, startsLabel, weekdayRange } from "../utils/days";

describe("tournament helpers", () => {
  it("says when a tournament starts, in words", () => {
    const t = { start_date: "2026-12-19" };
    expect(startsLabel(t, "2026-12-19")).toBe("Starts today");
    expect(startsLabel(t, "2026-12-18")).toBe("Starts tomorrow");
    expect(startsLabel(t, "2026-12-15")).toBe("Starts Saturday");
    expect(startsLabel(t, "2026-12-01")).toBe("Starts in 18 days");
    expect(startsLabel({ start_date: "" })).toBe("Dates to be confirmed");
  });
  it("writes the dates with weekdays", () => {
    expect(weekdayRange(GESOKO)).toBe("Sat 19 – Sun 20 Dec 2026");
    expect(weekdayRange({ start_date: "2026-12-30", end_date: "2027-01-02" })).toBe("Wed 30 Dec – Sat 2 Jan 2027");
    expect(weekdayRange({ start_date: "2026-12-19", end_date: "2026-12-19" })).toBe("Sat 19 Dec 2026");
    expect(daysBetween("2026-12-19", "2026-12-20")).toBe(1);
  });
  it("spells out FIH stage codes and leaves other stage names alone", () => {
    expect(stageLabel("SF")).toBe("Semi-finals");
    expect(stageLabel("3/4")).toBe("3rd place");
    expect(stageLabel("11/12")).toBe("11th place");
    expect(stageLabel("9/12")).toBe("9th–12th place");
    expect(stageLabel("5/8")).toBe("5th–8th place");
    expect(stageLabel("Pool A")).toBe("Pool A");
    expect(stageLabel("3rd/4th Place")).toBe("3rd/4th Place");
    expect(stageLabel("Final")).toBe("Final");
  });
  it("reads a shoot-out only for a level game with a clear shoot-out winner", () => {
    const g = { home_team: "China", away_team: "India", home_score: 4, away_score: 4, home_so: 1, away_so: 3 };
    expect(shootout(g)).toEqual({ team: "India", won: 3, lost: 1 });
    expect(shootout({ ...g, home_so: 4 })).toEqual({ team: "China", won: 4, lost: 3 });
    expect(shootout({ ...g, away_so: 1 })).toBeNull();
    expect(shootout({ ...g, home_score: 5 })).toBeNull();
    expect(shootout({ ...g, home_so: null })).toBeNull();
    expect(shootout({ ...g, home_so: "1" })).toBeNull();
  });
  it("orders divisions Men, Women, others, exhibition last", () => {
    expect(orderDivisions(["Exhibition", "Women", "Veterans", "Men", "", "Men"])).toEqual(["Men", "Women", "Veterans", "Exhibition"]);
  });
  it("gives every confirmed pool a table at zero before any game", () => {
    const men = teamDivisions(confirmedTeams(GESOKO.description).groups).find((d) => d.name === "Men");
    const pools = buildPools("Men", men, [], []);
    expect(pools.map((p) => p.name)).toEqual(["Pool A", "Pool B", "Pool C", "Pool D"]);
    expect(pools[2].rows).toHaveLength(6);
    expect(pools[0].rows[4]).toMatchObject({ team: "Veterans Academy", position: 5, played: 0, points: 0 });
    expect(pools[0].group).toBe("Men Pool A");
  });
  it("uses the computed table once games exist, and keeps confirmed teams without a game yet", () => {
    const men = teamDivisions(confirmedTeams(GESOKO.description).groups).find((d) => d.name === "Men");
    const divGames = SATURDAY.matches.filter((m) => m.stage.startsWith("Men"));
    const pools = buildPools("Men", men, SATURDAY.group_tables, divGames);
    const a = pools[0];
    expect(a.played).toBe(2);
    expect(a.rows.map((r) => r.team)).toEqual(["UOE", "Basongo", "Wangdu", "BMF", "Veterans Academy"]);
    expect(a.rows[4]).toMatchObject({ position: 5, played: 0 });
    expect(pools[1].played).toBe(0);
  });
  it("matches pools whose group names leave out the division", () => {
    const women = { name: "Women", pools: [{ name: "Pool A", teams: ["Legends", "Sheywe"] }], total: 2 };
    const games = [{ ...game("w", "2026-12-19 10:00", "Women", "Pool A", "Legends", "Sheywe", 1, 0), group_name: "Pool A" }];
    const pools = buildPools("Women", women, [{ group: "Pool A", rows: [row("Legends", 1, 1, 1, 0, 0, 1, 0), row("Sheywe", 2, 1, 0, 0, 1, 0, 1)] }], games);
    expect(pools).toHaveLength(1);
    expect(pools[0]).toMatchObject({ name: "Pool A", played: 1 });
    expect(pools[0].rows[0]).toMatchObject({ team: "Legends", points: 3 });
  });
});

describe("tournament page", () => {
  beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); });
  afterEach(() => { vi.useRealTimers(); });

  it("before the first game: says it starts tomorrow, opens on a table for every pool, shows the exhibition sides as a list", async () => {
    vi.setSystemTime(new Date(2026, 11, 18, 12, 0));
    detail = { tournament: GESOKO, matches: [], group_tables: [], totals: { matches: 0, played: 0 }, live_count: 0 };
    render(<TournamentsView selectedId="gesoko" onSelect={() => {}} />);
    expect(await screen.findByText("Starts tomorrow")).toBeTruthy();
    expect(screen.getByText("Sat 19 – Sun 20 Dec 2026")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Directions" }).getAttribute("href")).toContain("destination=Simba+Club");
    const facts = screen.getAllByText("Pools").find((el) => el.tagName === "DT").closest("dl");
    expect(within(facts).getByText("32")).toBeTruthy();
    expect(within(facts).getByText("6")).toBeTruthy();
    expect(screen.queryByText("Played")).toBeNull();
    expect(screen.getByRole("tab", { name: "Pools" }).getAttribute("aria-selected")).toBe("true");
    const tables = screen.getAllByRole("table");
    expect(tables).toHaveLength(4);
    expect(within(tables[0]).getAllByRole("row")).toHaveLength(6);
    expect(within(tables[0]).getByText("Veterans Academy").closest("tr").className).toContain("tn-zero");
    fireEvent.click(screen.getByRole("tab", { name: "Women" }));
    expect(screen.getAllByRole("table")).toHaveLength(2);
    fireEvent.click(screen.getByRole("tab", { name: "Exhibition" }));
    expect(screen.queryAllByRole("table")).toHaveLength(0);
    expect(screen.getByText("Jenga Sports Club")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Men" }));
    fireEvent.click(screen.getByRole("tab", { name: "Games" }));
    expect(screen.getByText(/fixture list isn't out yet/)).toBeTruthy();
  });

  it("after the event: a semi-final and final won on shoot-out show the winner, and the game sheet says full time", async () => {
    vi.setSystemTime(new Date(2026, 11, 18, 12, 0));
    const FIH = { id: "fih", name: "FIH Youth Hockey5s World Cup 2026", start_date: "2026-12-05", end_date: "2026-12-12", venue: "Cairo", status: "upcoming", description: "" };
    detail = {
      tournament: FIH, live_count: 0, totals: { matches: 2, played: 2 }, group_tables: [],
      matches: [
        { match_id: "sf", date: "2026-12-11 12:50", stage: "Women – SF", group_name: "", home_team: "China", away_team: "India", home_score: 4, away_score: 4, home_so: 1, away_so: 3 },
        { match_id: "f", date: "2026-12-12 17:50", stage: "Women – Final", group_name: "", home_team: "India", away_team: "Ukraine", home_score: 2, away_score: 2, home_so: 2, away_so: 4 },
      ],
    };
    sheetDetails = { status: "Live", periods: [{ label: "SO", home: 1, away: 3 }], events: [] };
    render(<TournamentsView selectedId="fih" onSelect={() => {}} />);
    expect(await screen.findByText("Women champions")).toBeTruthy();
    expect(screen.getByText("Ukraine", { selector: ".tn-champ-n" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "All days" }));
    expect(screen.getByText("India win 3–1 on shoot-out")).toBeTruthy();
    const sf = screen.getByRole("button", { name: /China 4, India 4, full time, India win 3–1 on shoot-out/ });
    expect(within(sf).getByText("India").closest(".mr-t").className).toContain(" w");
    expect(within(sf).getByText("China").closest(".mr-t").className).toContain(" l");
    fireEvent.click(sf);
    const sheet = await screen.findByRole("dialog");
    expect(within(sheet).getByText("Full time")).toBeTruthy();
    expect(within(sheet).queryByText("Live")).toBeNull();
    expect(within(sheet).getByText("India win 3–1 on shoot-out")).toBeTruthy();
    sheetDetails = null;
  });

  it("on the day: opens on the games, marks the live one, and fills the pool table from the results", async () => {
    vi.setSystemTime(new Date(2026, 11, 19, 13, 0));
    detail = SATURDAY;
    render(<TournamentsView selectedId="gesoko" onSelect={() => {}} />);
    expect(await screen.findByText("1 game live")).toBeTruthy();
    expect(screen.getByText("1 of 2")).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Games" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("button", { name: /BMF 1, Wangdu 0, live now/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /UOE 3, BMF 1, full time/ })).toBeTruthy();
    expect(screen.queryByText("Legends")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Pools" }));
    const a = screen.getAllByRole("table")[0];
    const uoe = within(a).getByText("UOE").closest("tr");
    expect(within(uoe).getAllByRole("cell").map((c) => c.textContent).slice(1, 7)).toEqual(["1", "1", "0", "0", "+2", "3"]);
    expect(within(a).getAllByRole("row")).toHaveLength(6);
    expect(screen.getByText("2 games played")).toBeTruthy();
  });

  it("shows each game's ground on its row and in the game sheet", async () => {
    vi.setSystemTime(new Date(2026, 11, 19, 7, 0));
    detail = {
      ...SATURDAY, live_count: 0,
      matches: [
        { ...game("c1", "2026-12-19 09:00", "Men", "Pool C", "HEHA", "Siaya Wazee"), venue: "Kisumu Simba" },
        { ...game("c2", "2026-12-19 09:00", "Men", "Pool C", "AU", "Fishers"), venue: "Kisumu Boys" },
        game("c3", "2026-12-19 10:00", "Men", "Pool C", "The Boys", "Ndume za Nyani"),
      ],
    };
    render(<TournamentsView selectedId="gesoko" onSelect={() => {}} />);
    const simba = await screen.findByRole("button", { name: /HEHA against Siaya Wazee.*, at Kisumu Simba\. Open game/ });
    expect(within(simba).getByText("Kisumu Simba")).toBeTruthy();
    const boys = screen.getByRole("button", { name: /AU against Fishers.*, at Kisumu Boys/ });
    expect(within(boys).getByText("Kisumu Boys")).toBeTruthy();
    const none = screen.getByRole("button", { name: /The Boys against Ndume za Nyani/ });
    expect(within(none).queryByText(/Kisumu/)).toBeNull();
    expect(within(none).getByText("Pool C")).toBeTruthy();
    fireEvent.click(boys);
    expect(await screen.findByText(/· Kisumu Boys$/)).toBeTruthy();
  });

  it("shows a Scorers tab from the organisers' sheet, ranked, for the chosen division only", async () => {
    vi.setSystemTime(new Date(2026, 11, 19, 20, 0));
    detail = {
      ...SATURDAY, live_count: 0,
      top_scorers: [
        { player: "W.O", team: "Fishers", division: "Men", goals: 3 },
        { player: "Patrick", team: "Challenge Masters", division: "Men", goals: 2 },
        { player: "Orlando", team: "AU", division: "Men", goals: 1 },
        { player: "Willis", team: "AU", division: "Men", goals: 1 },
        { player: "Alice", team: "Meximed", division: "Women", goals: 2 },
      ],
    };
    render(<TournamentsView selectedId="gesoko" onSelect={() => {}} />);
    fireEvent.click(await screen.findByRole("tab", { name: "Scorers" }));
    const t = screen.getByRole("table");
    const rows = within(t).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
    expect(rows).toEqual([["1W.O", "Fishers", "3"], ["2Patrick", "Challenge Masters", "2"], ["3Orlando", "AU", "1"], ["3Willis", "AU", "1"]]);
    expect(screen.getByText("7 goals with a scorer named")).toBeTruthy();
    expect(within(t).queryByText("Alice")).toBeNull();
  });

  it("a tournament of the national teams: Kenya's own page is a tap away, scorers and kinds of goals come from FIH", async () => {
    detail = { ...SATURDAY, scorers_from: "fih", top_scorers: [{ player: "Constant Wakhura", team: "UOE", division: "Men", goals: 3 }],
      kenya: [{ team: "men-u21", id: "jac.men", name: "Kenya under-21 men" }, { team: "women-u21", id: 1771, name: "Kenya under-21 women" }] };
    sheetDetails = { source: "tms", periods: [], events: [{ kind: "goal", team: "home", player: "Constant Wakhura", time: "40'", how: "penalty corner" }, { kind: "yellow", team: "away", player: "B Two", time: "50'" }] };
    lineupSheet = { kicks: [], officials: [{ role: "Umpire", name: "Peter Kabaso", country: "Kenya" }],
      lineups: { home: { players: [{ no: 9, name: "Constant Wakhura", start: true }, { no: 12, name: "A Sub", on: "31" }] }, away: { players: [{ no: 3, name: "B Two", start: true }] } } };
    const open = vi.fn();
    render(<TournamentsView selectedId="gesoko" onSelect={() => {}} onOpenKenya={open} />);
    fireEvent.click(await screen.findByRole("button", { name: "Kenya under-21 men: results and squads" }));
    fireEvent.click(screen.getByRole("tab", { name: "Women" }));
    fireEvent.click(screen.getByRole("button", { name: "Kenya under-21 women: results and squads" }));
    expect(open.mock.calls).toEqual([["men-u21", "jac.men"], ["women-u21", "1771"]]);
    fireEvent.click(screen.getByRole("tab", { name: "Men" }));
    fireEvent.click(screen.getByRole("tab", { name: "Scorers" }));
    expect(screen.getByText(/From FIH, the world hockey federation/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Games" }));
    fireEvent.click(screen.getByRole("button", { name: /UOE 3, BMF 1/ }));
    expect(await screen.findByText("penalty corner")).toBeInTheDocument();
    expect(screen.getByText("Yellow card")).toBeInTheDocument();
    expect(screen.getByText("Match data: FIH match centre")).toBeInTheDocument();
    const lineups = screen.getByRole("region", { name: "Line-ups" });
    expect(within(lineups).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["9Constant WakhuraGoal ", "12A Sub31'"]);
    fireEvent.click(within(lineups).getByRole("button", { name: "BMF" }));
    expect(within(lineups).getByText("B Two")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Umpires" })).toHaveTextContent("Peter Kabaso");
    sheetDetails = lineupSheet = null;
  });
  it("has no Scorers tab when the sheet names no scorers", async () => {
    vi.setSystemTime(new Date(2026, 11, 19, 20, 0));
    detail = { ...SATURDAY, live_count: 0, top_scorers: [] };
    render(<TournamentsView selectedId="gesoko" onSelect={() => {}} />);
    await screen.findByRole("tab", { name: "Games" });
    expect(screen.queryByRole("tab", { name: "Scorers" })).toBeNull();
  });

  it("lists a day's games in time order across pools, each row naming its pool", async () => {
    vi.setSystemTime(new Date(2026, 11, 19, 7, 0));
    detail = {
      ...SATURDAY, live_count: 0,
      matches: [
        { ...game("t-m3", "2026-12-19 09:30", "Men", "Pool A", "UOE", "BMF"), match_id: "t-m3" },
        { ...game("t-m2", "2026-12-19 09:00", "Men", "Pool D", "K-KAS", "Gorilla"), match_id: "t-m2" },
        { ...game("t-m1", "2026-12-19 09:00", "Men", "Pool C", "AU", "Siaya Wazee"), match_id: "t-m1" },
        { ...game("t-m4", "2026-12-19 10:00", "Men", "Pool C", "HEHA", "Fishers"), match_id: "t-m4" },
      ],
    };
    render(<TournamentsView selectedId="gesoko" onSelect={() => {}} />);
    await screen.findByRole("button", { name: /AU against Siaya Wazee/ });
    const order = screen.getAllByRole("button", { name: /Open game$/ }).map((b) => b.getAttribute("aria-label").split(":")[0]);
    expect(order).toEqual(["Pool C", "Pool D", "Pool A", "Pool C"]);
    expect(screen.getAllByRole("button", { name: /Open game$/ })[0].getAttribute("aria-label")).toMatch(/AU against Siaya Wazee/);
  });
});
