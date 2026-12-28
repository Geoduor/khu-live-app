import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({ getKenya: () => api.front(), peekKenya: () => null, getKenyaTeam: (t) => api.team(t), peekKenyaTeam: () => null, getKenyaGame: (n) => api.game(n), peekKenyaGame: () => null, apiLink: (p) => p }));
import { FollowContext } from "../utils/navContext";
import { soon, together, whenIs } from "../utils/kenya";
import HomeKenya from "./HomeKenya";
import KenyaView from "./KenyaView";

const CUP = { id: "jac.men", team: "men-u21", name: "Junior Africa Cup 2027", place: "Nairobi", venue: "Dashmesh Hockey Stadium, Nairobi", start: "2027-01-22", end: "2027-01-30", tid: "jac",
  ground: { place: "x", sure: true, url: "https://www.google.com/maps/dir/x" }, out: false, game: null };
const GAME = { date: "2027-01-22", time: "14:00", stage: "Pool A", opp: "Egypt", id: "tms-1" };
const AFCON = { id: 1815, team: "men", name: "Africa Cup of Nations 2025", place: "Ismailia, Egypt", start: "2025-10-11", end: "2025-10-18", pos: 4, of: 6, coach: "Michael Malungu",
  played: 2, won: 1, drawn: 1, lost: 0, for: 4, against: 3,
  games: [{ date: "2025-10-11", stage: "Pool", opp: "Egypt", for: 2, against: 2, away: true, so: [1, 3], fih: 21780 }, { date: "2025-10-12", stage: "Pool", opp: "Zambia", for: 5, against: 0, forfeit: true }, { date: "2025-10-18", stage: "3rd place", opp: "Nigeria", for: 2, against: 1 }],
  squad: [{ no: 1, name: "Joshua Omondi", games: 3, goals: 0, caps: 12, gk: true, player: "p1" }, { no: 3, name: "Kennedy Munialo", games: 6, goals: 2, captain: true }] };
const page = (team, o = {}) => ({ team, name: `Kenya ${team}`, short: team, next: null, events: [AFCON], finishes: [{ name: "Africa Cup of Nations", places: [[1996, 2], [1983, 2]], best: 2, years: [1983, 1996] }],
  kinds: [{ five: false, record: { played: 113, won: 34, drawn: 12, lost: 67 }, since: "1956", opponents: [{ opp: "Ghana", played: 11, won: 3, drawn: 1, lost: 7, for: 20, against: 27 }],
    records: { win: { opp: "Afghanistan", for: 9, against: 0, date: "1956-12-04", event: { id: 8, name: "Olympic Games 1956" } }, defeat: null, goals: { name: "Constant Wakhura", goals: 4, games: 3, event: { id: 594, name: "World League Round 1, 2016" } } },
    scorers: [{ name: "Constant Wakhura", goals: 16, games: 39, player: "p9" }, { name: "Festus Onyango", goals: 9, games: 26 }, { name: "Willis Okeyo", goals: 9, games: 30 }] },
  { five: true, record: { played: 6, won: 3, drawn: 0, lost: 3 }, since: "2022", opponents: [], scorers: [] }], ...o });
const RANKING = [{ five: false, updated: "2026-12-28", of: 104, rank: 48, points: 1445.77, place: 5, africa: [{ rank: 14, name: "South Africa", points: 2531.46 }, { rank: 48, name: "Kenya", points: 1445.77 }],
  games: [{ date: "2025-10-18", opp: "Nigeria", for: 1, against: 3, points: -50.82, before: 50, after: 64, fih: 21793, event: { id: 1815, name: "Africa Cup of Nations 2025" } }, { date: "2025-10-17", opp: "Zambia", for: 2, against: 2, so: [3, 2], points: 48.92, before: 64, after: 50 },
    { date: "2025-10-12", opp: "South Africa", for: 1, against: 3, points: 0, before: 71, after: 71 }] },
{ five: true, updated: "2026-12-28", of: 46, rank: 7, points: 1200, place: 2, africa: [{ rank: 5, name: "Egypt", points: 1350 }, { rank: 7, name: "Kenya", points: 1200 }] }];
const ROAD = { title: "Road to Los Angeles 2028", goal: "Olympic Games", source: "https://www.fih.hockey/news/x", reached: false, steps: [
  { name: "African Games 2027", place: "Cairo, Egypt", start: "2027-08-22", end: "2027-09-03", state: "open", text: "The champions go." },
  { name: "Olympic Qualifiers 2027", place: "hosts not named yet", start: "2027-12-10", end: "2027-12-20", state: "open", text: "The last chance." },
  { name: "Olympic Games 2028", place: "Los Angeles", when: "Later", goal: true, state: "open", text: "Seven times." }] };
const front = (next, women = null) => ({ next, teams: [{ key: "men", short: "Men", next: null }, { key: "men-u21", short: "U21 men", next }, { key: "women-u21", short: "U21 women", next: women }] });
const at = (iso) => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(`${iso}T09:00:00`)); };
const go = { onPlace: vi.fn(), onOpenPlayer: vi.fn(), onOpenTournament: vi.fn() };
const show = (place = {}) => render(<KenyaView place={place} {...go} />);

beforeEach(() => { at("2026-12-28"); Object.values(go).forEach((f) => f.mockClear()); api.front = () => Promise.resolve(front(CUP)); api.team = (t) => Promise.resolve(page(t, t === "men-u21" ? { next: CUP } : {})); window.scrollTo = () => {}; });
afterEach(() => vi.useRealTimers());

describe("Kenya's teams", () => {
  it("opens on the team that plays next: when, where, and what is not out yet", async () => {
    const toggle = vi.fn();
    render(<FollowContext.Provider value={{ nations: {}, toggle, alerts: { on: true } }}><KenyaView place={{}} {...go} /></FollowContext.Provider>);
    expect(await screen.findByRole("heading", { name: "Kenya men-u21" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Under 21" })).toHaveAttribute("aria-pressed", "true");
    for (const text of ["Starts in 25 days", "Junior Africa Cup 2027", "Fri 22 – Sat 30 Jan 2027", "Dashmesh Hockey Stadium, Nairobi"]) expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.getByText(/fixtures are not out yet/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Directions" })).toHaveAttribute("href", CUP.ground.url);
    fireEvent.click(screen.getByRole("button", { name: "Tournament" }));
    expect(go.onOpenTournament).toHaveBeenCalledWith("jac", "men");
    fireEvent.click(screen.getByRole("button", { name: "Alert me" }));
    expect(toggle).toHaveBeenCalledWith("nations", "Kenya", "Kenya");
  });
  it("the other teams are one tap away, and keep the age", async () => {
    show({ cat: "men-u21" });
    await screen.findByText("Junior Africa Cup 2027");
    fireEvent.click(screen.getByRole("button", { name: "Women" }));
    fireEvent.click(screen.getByRole("button", { name: "Senior" }));
    expect(go.onPlace.mock.calls).toEqual([[{ cat: "women-u21", tid: null, view: null }], [{ cat: "men", tid: null, view: null }]]);
  });
  it("a game to come, and one that is on with Kenya as the second team", async () => {
    api.team = (t) => Promise.resolve(page(t, { next: { ...CUP, out: true, game: GAME } }));
    const { unmount } = show({ cat: "men-u21" });
    expect(await screen.findByText("14:00")).toBeInTheDocument();
    expect(screen.getByText("In 25 days")).toBeInTheDocument();
    unmount();
    api.team = (t) => Promise.resolve(page(t, { next: { ...CUP, out: true, game: { ...GAME, away: true, live: { for: 2, against: 1, status: "Q3" } } } }));
    show({ cat: "men-u21" });
    expect(await screen.findByText("1 – 2")).toBeInTheDocument();
    expect(screen.getByText("Live now")).toBeInTheDocument();
  });
  it("without a tournament ahead it says how the last one ended", async () => {
    show({ cat: "men" });
    const last = await screen.findByRole("button", { name: /Last tournament/ });
    expect(last).toHaveTextContent("Africa Cup of Nations 20254th of 6 teams");
    fireEvent.click(last);
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: "1815", view: null });
  });
  it("a team without a ranking or a road has two tabs, and opens on its tournaments", async () => {
    show({ cat: "men" });
    await screen.findByRole("region", { name: "Tournaments" });
    expect(screen.getAllByRole("tab").map((x) => [x.textContent, x.getAttribute("aria-selected")])).toEqual([["Tournaments", "true"], ["Records", "false"]]);
    expect(screen.getByRole("region", { name: "Best finishes" })).toHaveTextContent("Africa Cup of Nations1983 and 19962nd");
    fireEvent.click(screen.getByRole("tab", { name: "Records" }));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: null, view: "records" });
    fireEvent.click(screen.getByRole("tab", { name: "Tournaments" }));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: null, view: null }); // the tab it opens on needs no address of its own
  });
  it("records: scorers, caps, the biggest win, countries and prizes, each leading somewhere", async () => {
    api.team = (t) => Promise.resolve(page(t, { legend: { name: "Avtar Singh Sohal", games: 167, from: 1957, to: 1972, source: "https://www.fih.hockey/legend" }, caps: [{ name: "Constant Wakhura", caps: 40, player: "p9" }, { name: "Allan Iningu", caps: 35 }, { name: "Zakaria Msumba", caps: 35 }],
      prizes: [{ name: "Kelvine Onyango", what: ["Player of the tournament", "Top scorer"], event: { id: 1936, name: "Youth Africa Cup 2026" } }] }));
    show({ cat: "men", view: "records" });
    const rows = (name) => within(screen.getByRole("region", { name })).getAllByRole("listitem").map((x) => x.textContent);
    await screen.findByRole("region", { name: "Top scorers since 2013" });
    expect(rows("Top scorers since 2013")).toEqual(["1Constant Wakhura39 games16", "2Festus Onyango26 games9", "2Willis Okeyo30 games9"]);
    expect(rows("Most caps")).toEqual(["1Constant Wakhura40", "2Allan Iningu35", "2Zakaria Msumba35"]);
    expect(screen.getByRole("region", { name: "Most caps" })).toHaveTextContent("Avtar Singh Sohal played 167 games for Kenya from 1957 to 1972: his story at FIH.");
    expect(screen.getByRole("link", { name: "his story at FIH" })).toHaveAttribute("href", "https://www.fih.hockey/legend");
    expect(rows("Records")).toEqual(["Biggest winAfghanistan, Olympic Games 19569–0", "Most goals at one tournamentConstant Wakhura, World League Round 1, 20164"]);
    fireEvent.click(screen.getByRole("button", { name: /Biggest win/ }));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: "8", view: null });
    fireEvent.click(within(screen.getByRole("region", { name: "Most caps" })).getByText("Constant Wakhura"));
    expect(go.onOpenPlayer).toHaveBeenCalledWith("p9");
    expect(rows("Prizes won by Kenyans")).toEqual(["Kelvine OnyangoPlayer of the tournament and top scorer, Youth Africa Cup 2026"]);
    fireEvent.click(screen.getByRole("button", { name: /Kelvine Onyango/ })); // no page of his own: the tournament
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: "1936", view: null });
    expect(screen.getByRole("region", { name: "Against other countries" })).toHaveTextContent("Ghana1131720–27");
    fireEvent.click(screen.getByRole("button", { name: "Hockey5s" }));
    expect(screen.getByText(/6 Hockey5s games on record since 2022: 3 won, 0 drawn, 3 lost/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Most caps" })).toBeNull(); // caps are of the eleven
  });
  it("the overview: places on the world ranking and the road to the next big tournament", async () => {
    api.team = (t) => Promise.resolve(page(t, { ranking: RANKING, road: ROAD }));
    show({ cat: "men" });
    const card = await screen.findByRole("region", { name: "World ranking" });
    expect(card).toHaveTextContent("48thin the world, of 1045thin Africa7thin Hockey5s");
    fireEvent.click(within(card).getByRole("button"));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: null, view: "ranking" });
    const steps = within(screen.getByRole("region", { name: ROAD.title })).getAllByRole("listitem").map((x) => x.textContent.replace("Sept ", "Sep "));
    expect(steps).toEqual(["African Games 2027Sun 22 Aug – Fri 3 Sep 2027, Cairo, EgyptIn 237 daysThe champions go.", "Olympic Qualifiers 2027Fri 10 – Mon 20 Dec 2027, hosts not named yetThe last chance.", "Olympic Games 2028Later, Los AngelesSeven times."]);
    expect(screen.getByRole("link", { name: "Read them at FIH" })).toHaveAttribute("href", ROAD.source);
    expect(screen.getAllByRole("tab").map((x) => x.textContent)).toEqual(["Overview", "Tournaments", "Records"]);
  });
  it("the road says how each step went", async () => {
    const went = (state, pos) => ({ ...ROAD, reached: state === "through", steps: [{ ...ROAD.steps[0], state, pos }, { ...ROAD.steps[1], state: "off" }, { ...ROAD.steps[2], state: state === "through" ? "through" : "off" }] });
    api.team = (t) => Promise.resolve(page(t, { road: went("through", 1) }));
    const { unmount } = show({ cat: "men" });
    expect(await screen.findByText("Qualified: Kenya finished 1st")).toBeInTheDocument();
    expect(screen.getByText("Kenya will be there")).toBeInTheDocument();
    unmount();
    api.team = (t) => Promise.resolve(page(t, { road: went("out", 4) }));
    show({ cat: "men" });
    expect(await screen.findByText("Not reached: Kenya finished 4th")).toBeInTheDocument();
    expect(screen.queryByText("Kenya will be there")).toBeNull();
  });
  it("the ranking: Africa, what each game did, and Hockey5s on its own", async () => {
    api.team = (t) => Promise.resolve(page(t, { ranking: RANKING }));
    show({ cat: "men", view: "ranking" });
    expect(await screen.findByRole("region", { name: "Africa" })).toHaveTextContent("1South Africa14th2,531" + "2Kenya48th1,446");
    const games = within(screen.getByRole("region", { name: "What each game did" })).getAllByRole("listitem").map((x) => x.textContent);
    expect(games).toEqual(["Nigeria 1–318 Oct 2025, Africa Cup of Nations 2025−51down to 64th", "Zambia 2–2 (3–2 on a shoot-out)17 Oct 2025+49up to 50th", "South Africa 1–312 Oct 20250still 71st"]);
    fireEvent.click(screen.getByRole("button", { name: /Nigeria/ }));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: "1815", game: "21793", view: null });
    fireEvent.click(screen.getByRole("button", { name: "Hockey5s" }));
    expect(screen.getByRole("region", { name: "Africa" })).toHaveTextContent("1Egypt5th1,350" + "2Kenya7th1,200");
    expect(screen.queryByRole("region", { name: "What each game did" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: null, view: null });
  });
  it("one tournament: every game with its shoot-out or walkover, and the squad", async () => {
    show({ cat: "men", tid: "1815" });
    expect(await screen.findByRole("heading", { name: "Africa Cup of Nations 2025" })).toBeInTheDocument();
    for (const text of ["4th of 6 teams", "Egypt won 3–1 on a shoot-out", "Walkover: this game was not played", "Goalkeeper, 3 games, 12 caps", "Captain, 6 games", "4–3"]) expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.getByText(/Head coach: Michael Malungu/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Joshua Omondi/ }));
    expect(go.onOpenPlayer).toHaveBeenCalledWith("p1");
    expect(screen.queryByRole("button", { name: /Kennedy Munialo/ })).toBeNull(); // KHU has no page of his
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    expect(go.onPlace).toHaveBeenCalledWith({ cat: "men", tid: null, view: "tournaments" });
  });
  it("a game with a page at FIH opens in full; Back leads to where it was opened", async () => {
    api.team = (t) => Promise.resolve(page(t, { ranking: RANKING }));
    api.game = () => Promise.resolve({ number: 21780, name: "Kenya men", event: { id: 1815, name: "Africa Cup of Nations 2025" }, home: "Egypt", away: "Kenya", date: "2025-10-11", score: [2, 2], so: [3, 1], sheet: null, source: "https://tms.fih.ch/matches/21780" });
    const view = render(<KenyaView place={{ cat: "men", tid: "1815" }} {...go} />);
    fireEvent.click(await screen.findByRole("button", { name: "Kenya 2, Egypt 2, Egypt won 3–1 on a shoot-out, 11 Oct. Open game" }));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: "1815", game: "21780", view: null });
    expect(screen.queryByRole("button", { name: /Zambia.*Open game/ })).toBeNull(); // a walkover has no page
    const at = (place) => view.rerender(<KenyaView place={place} {...go} />);
    at({ cat: "men", tid: "1815", game: "21780" });
    expect(await screen.findByLabelText("2 to 2")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: "1815", view: null });
    at({ cat: "men", view: "ranking" });
    fireEvent.click(await screen.findByRole("button", { name: /Nigeria/ }));
    at({ cat: "men", tid: "1815", game: "21793" });
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    expect(go.onPlace).toHaveBeenLastCalledWith({ cat: "men", tid: null, view: "ranking" });
  });
  it("says so when it cannot be loaded", async () => {
    api.front = api.team = () => Promise.reject(new Error("offline"));
    show();
    expect(await screen.findByText("Could not load Kenya's teams")).toBeInTheDocument();
  });
});

describe("Kenya on the home screen", () => {
  const open = vi.fn();
  const rows = () => within(screen.getByRole("region", { name: "Kenya's national teams" })).getAllByRole("link").slice(1).map((x) => x.textContent);
  it("one row for the tournament of both teams until the fixtures are out", async () => {
    api.front = () => Promise.resolve(front(CUP, { ...CUP, id: "jac.women", team: "women-u21" }));
    render(<HomeKenya onOpen={open} />);
    await screen.findByText("Junior Africa Cup 2027");
    expect(rows()).toEqual(["Junior Africa Cup 2027U21 men and women, Nairobi22 Janin 25 days"]);
    fireEvent.click(screen.getByText("Junior Africa Cup 2027"));
    expect(open).toHaveBeenCalledWith("men-u21");
  });
  it("then a row for each team's next game, with the score while it is on", async () => {
    at("2027-01-22");
    api.front = () => Promise.resolve(front({ ...CUP, out: true, game: { ...GAME, live: { for: 2, against: 1, status: "Q3" } } }, { ...CUP, out: true, game: { ...GAME, opp: "Ghana", away: true, date: "2027-01-23", time: "10:00" } }));
    render(<HomeKenya onOpen={open} />);
    await screen.findByText("Kenya v Egypt");
    expect(rows()).toEqual(["Kenya v EgyptU21 men, Pool A2 – 1Live", "Ghana v KenyaU21 women, Pool A10:00tomorrow"]);
  });
  it("nothing earlier than a month before, and nothing once it is over", () => {
    expect([soon(front(CUP), "2026-12-22"), soon(front(CUP), "2026-12-23"), soon(front(CUP), "2027-01-31")].map((x) => x.length)).toEqual([0, 1, 0]);
    expect(soon(null)).toEqual([]);
  });
  it("words for days and teams", () => {
    expect([whenIs(CUP, "2027-01-24"), whenIs({ ...CUP, game: GAME }, "2027-01-21"), whenIs({ ...CUP, game: GAME }, "2027-01-18")]).toEqual(["On now", "Tomorrow", "Friday"]);
    expect([together(["U21 men", "U21 women"]), together(["Men", "Women"]), together(["U18 men"])]).toEqual(["U21 men and women", "Men and women", "U18 men"]);
  });
});
