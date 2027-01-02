import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  ...Object.fromEntries(["getFantasy", "getFantasyLeagues", "myFantasy", "saveFantasy", "getFantasyPlayer", "getFriendTeam", "makeGroup", "getGroup", "joinGroup", "leaveGroup", "removeFromGroup", "forgetPredictions"].map((k) => [k, (...a) => api[k](...a)])),
  FANTASY_LEAGUE: "PLM", peekFantasy: () => null, teamLogoUrl: (u) => u, fullLogoUrl: (u) => u, playerPhotoUrl: (id) => id, pictureElsewhere: () => "", API_BASE: "",
}));
const drawn = vi.hoisted(() => ({ calls: [] }));
vi.mock("../utils/poster", async (real) => ({ ...(await real()), poster: (o) => { drawn.calls.push(o); return Promise.resolve(new Blob(["x"], { type: "image/png" })); } }));
import Fantasy from "./Fantasy";
import { draft } from "../utils/fantasy";
import { playerNumber } from "../utils/predict";

const ME = "0123456789abcdef0123456789abcdef";
const CLUBS = ["Butali Warriors", "Kenya Police", "Wazalendo", "Sikh Union", "Jaguars", "Greensharks"];
const LINE = ["GK", "DEF", "DEF", "DEF", "MID", "MID", "MID", "FWD", "FWD", "FWD"];
// Player 23 is the third (a DEF) of Wazalendo: "Third Wazalendo". The clubs' prices go from 6M to 11M.
const NAMES = ["Keeper", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth"];
const players = CLUBS.flatMap((c, club) => LINE.map((pos, i) => ({ n: club * 10 + i + 1, name: `${NAMES[i]} ${c.split(" ")[0]}`, club, pos, price: 60 + 10 * club, id: `p${club}${i}`, last: 20 + club, points: 5 + club, week: 0, photo: false })));
const TEAM = [1, 2, 3, 13, 23, 15, 26, 35, 19, 28, 38]; // 4-3-3
const sum = (points, place = 1, of = 4, games = points ? 2 : 0) => ({ points, exact: 0, games, place, of });
const fail = (status, detail) => Object.assign(new Error("x"), status ? { response: { status, data: { detail } } } : {});
let game, mine, saved;
const show = (props = {}) => { const go = vi.fn(), page = vi.fn(), r = render(<Fantasy onShow={go} onOpenPlayer={page} onBack={() => {}} {...props} />); return { go, page, ...r }; };
const press = async (name, where = screen) => { const b = await where.findByRole("button", { name }); await act(async () => { fireEvent.click(b); }); };
const spot = (name) => screen.findByRole("button", { name });
const line = () => document.querySelector(".fa-line").textContent;
const figures = () => [...document.querySelectorAll(".fa-bar dd")].map((d) => d.textContent);
const sheet = () => within(screen.getByRole("dialog"));

beforeEach(() => {
  localStorage.clear(); drawn.calls.length = 0; saved = [];
  URL.createObjectURL = () => "blob:1"; URL.revokeObjectURL = () => {}; window.scrollTo = () => {};
  game = { open: true, season: "2027", league: "Premier League Men", clubs: CLUBS.map((name) => ({ name, logo: `${name[0]}.png` })), players, locked: null, next: null,
    rules: { budget: 1000, club: 3, changes: 3, shapes: ["4-3-3"], win: 3, draw: 1, clean: { GK: 4, DEF: 4, MID: 1, FWD: 0 }, goal: { GK: 6, DEF: 6, MID: 5, FWD: 4 }, card: { green: -1, yellow: -2, red: -4 } } };
  mine = { team: null, base: null, weeks: [], season: sum(0, 0, 0), week: sum(0, 0, 0), groups: [] };
  Object.assign(api, {
    getFantasy: vi.fn(async () => game), myFantasy: vi.fn(async () => mine), getFantasyLeagues: vi.fn(async () => ({ leagues: [{ short: "PLM", name: "Premier League Men", open: true }, { short: "PLW", name: "Premier League Women", open: false }] })),
    saveFantasy: vi.fn(async (who, ns, captain) => { saved.push([who, ns, captain]); mine = { ...mine, team: { players: ns, captain } }; return mine; }),
    getFantasyPlayer: vi.fn(async (n) => ({ n, games: [{ date: "2027-05-09", opponent: "Wazalendo", home: true, score: [2, 1], why: [["win", 1, 3], ["goal", 2, 8], ["green", 1, -1]] }, { date: "2027-05-08", opponent: "Jaguars", home: false, score: [0, 1], why: [] }] })),
  });
});
afterEach(() => { delete navigator.share; });

describe("fantasy hockey: the team", () => {
  it("before it opens says so, with the rules, and asks nothing about the player", async () => {
    game = { open: false, season: "2027", league: "Premier League Men", rules: game.rules };
    localStorage.setItem("khu_player", ME);
    show();
    expect(await screen.findByText("Opens soon")).toBeInTheDocument();
    expect(screen.getByText(/Pick eleven players of the Premier League Men for 100M/)).toBeInTheDocument();
    const rows = [...document.querySelectorAll(".fa-rules tbody tr")].map((r) => r.textContent);
    expect(rows).toEqual(["Win3333", "Draw1111", "Clean sheet441–", "Goal6654", "Green card−1−1−1−1", "Yellow card−2−2−2−2", "Red card−4−4−4−4"]);
    expect(screen.queryByRole("button", { name: "Groups" })).toBeNull();
  });

  it("is picked place by place, and the money and the club say who can come", async () => {
    show();
    expect(await screen.findByText(/Pick eleven players of the Premier League Men\./)).toBeInTheDocument();
    expect([figures(), line()]).toEqual([["100M", "0 of 11"], "11 more players to choose."]);
    await press("Choose a goalkeeper");
    expect([...sheet().getAllByRole("button", { name: /M20|M2\d/ })].map((b) => b.querySelector("b").textContent)).toEqual(NAMES.slice(0, 1).flatMap((n) => CLUBS.map((c) => `${n} ${c.split(" ")[0]}`)));
    expect(sheet().getByText("100M for this place")).toBeInTheDocument();
    await press(/^Keeper Butali/, sheet());
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await spot("Goalkeeper: Keeper Butali, Butali Warriors. 6M. Change")).toBeInTheDocument();
    expect(figures()).toEqual(["94M", "1 of 11"]);
    for (const who of [/^Second Butali/, /^Third Butali/]) { await press("Choose a defender"); await press(who, sheet()); }
    await press("Choose a defender");
    const full = sheet().getByRole("region", { name: "3 of the club are in your team" });
    expect(within(full).getAllByRole("button").map((b) => [b.querySelector("b").textContent, b.disabled])).toEqual([["Fourth Butali", true]]);
    await press("Kenya Police", sheet()); // its crest: only this club
    expect(sheet().getAllByRole("listitem")).toHaveLength(3);
    fireEvent.change(sheet().getByRole("searchbox"), { target: { value: "third police" } });
    expect(sheet().getAllByRole("listitem")).toHaveLength(0 + 1);
    fireEvent.change(sheet().getByRole("searchbox"), { target: { value: "nobody" } });
    expect(sheet().getByText("No player with this name here.")).toBeInTheDocument(); // no name of one's own here
    expect(saved).toEqual([]);
    expect(draft("2027").places.filter(Boolean)).toEqual([1, 2, 3]); // kept for the next visit
  });

  it("is saved by itself when it is complete, under a number this phone makes up then", async () => {
    const { go } = show();
    await press("Fill it up for me");
    expect([figures()[1], line()]).toEqual(["11 of 11", "Saving..."]);
    await waitFor(() => expect(saved).toHaveLength(1), { timeout: 3000 });
    expect([saved[0][0], saved[0][1].length, saved[0][1].includes(saved[0][2]), playerNumber()]).toEqual([playerNumber(), 11, true, expect.stringMatching(/^[0-9a-f]{32}$/)]);
    await waitFor(() => expect(line()).toBe("Saved. Points start with the first game of the 2027 league."));
    expect(draft("2027")).toBeNull();
    await press("Play against your friends");
    expect(go).toHaveBeenCalledWith({ view: "groups" });
    await press("Undo");
    expect(figures()[1]).toBe("0 of 11");
    await waitFor(() => expect(line()).toBe("11 more players to choose. Until then the team you saved counts."));
  });

  it("a captain by one tap; another formation sends the cheapest off, and Undo brings him back", async () => {
    localStorage.setItem("khu_player", ME);
    mine.team = { players: TEAM, captain: 1 }; mine.groups = [{ code: "K7M2QX", name: "Office", season: sum(0, 1, 3), week: sum(0) }];
    show();
    await press(/^Forward: Ninth Kenya/);
    await press("Captain", sheet());
    expect(await spot("Forward: Ninth Kenya, Kenya Police, captain. 7M. Change")).toBeInTheDocument();
    await waitFor(() => expect(saved).toEqual([[ME, TEAM, 19]]), { timeout: 3000 });
    expect(screen.queryByRole("button", { name: "Play against your friends" })).toBeNull(); // he does already
    await press("3-4-3");
    expect(line()).toBe("No room in 3-4-3 for Third Butali. 1 more player to choose. Until then the team you saved counts.");
    await press("Undo");
    expect(await spot(/^Defender: Third Butali/)).toBeInTheDocument();
    expect(line()).toContain("Saved.");
    await press("Share my team");
    expect(await screen.findByRole("button", { name: "Share the picture" })).toBeInTheDocument();
    expect(drawn.calls[0].alt).toContain("My fantasy team, Fantasy hockey, 4-3-3: Keeper Butali, Second Butali");
    expect(drawn.calls[0].alt).toContain("Ninth Kenya (captain)");
  });

  it("in the season: three new players a week, counted from the team that plays, and until when", async () => {
    localStorage.setItem("khu_player", ME);
    Object.assign(game, { locked: ["2027-05-08", "2027-05-09"], next: { week: "2027-05-10", days: ["2027-05-15", "2027-05-16"], closes: Date.UTC(2027, 4, 15, 8) / 1000, games: [[0, 1, "2027-05-15 11:00"], [0, 2, "2027-05-16 11:00"], [null, 3, "2027-05-16 13:00"]] } });
    mine.team = { players: TEAM, captain: 1 }; mine.base = TEAM;
    show();
    await waitFor(() => expect(line()).toBe("Saved. You can change it until Sat 15 May, 11:00."));
    expect([figures()[2]]).toEqual(["0 of 3"]);
    await press(/^Defender: Third Butali/);
    expect(document.querySelector(".fa-money").textContent).toBe("25M for this place. Next games: Sat 15 – Sun 16 May");
    expect(sheet().getByRole("button", { name: /^Fourth Butali/ }).textContent).toContain("Butali Warriors, 2 games");
    expect(sheet().getByRole("button", { name: /^Fourth Jaguars/ }).textContent).toContain("Jaguars, no game");
    await press("Close", sheet());
    for (const [from, to] of [[/^Defender: Third Butali/, /^Fourth Jaguars/], [/^Defender: Third Kenya/, /^Second Sikh/], [/^Midfielder: Fifth Kenya/, /^Seventh Kenya/], [/^Midfielder: Sixth Wazalendo/, /^Sixth Jaguars/]]) { await press(from); await press(to, sheet()); }
    expect([figures()[2], line()]).toEqual(["4 of 3", "1 new player too many this week. Until then the team you saved counts."]);
    await press("Back to the team I saved");
    expect([figures()[2], line()]).toEqual(["0 of 3", "Saved. You can change it until Sat 15 May, 11:00."]);
  });

  it("without a connection it is kept and sent later; what the server refuses is said in its words", async () => {
    const real = api.saveFantasy;
    api.saveFantasy = vi.fn().mockRejectedValueOnce(fail(0)).mockRejectedValueOnce(fail(400, "Third Butali is not in the game any more. Choose somebody else.")).mockImplementation(real);
    localStorage.setItem("khu_fantasy", JSON.stringify({ season: "2027", team: { shape: "4-3-3", places: TEAM, captain: 1 } }));
    show();
    await waitFor(() => expect(document.querySelector(".fa-line")?.textContent).toBe("Not saved yet: no connection. It goes out by itself."), { timeout: 3000 });
    await act(async () => { window.dispatchEvent(new Event("online")); });
    await waitFor(() => expect(line()).toBe("Third Butali is not in the game any more. Choose somebody else."));
    expect(saved).toEqual([]);
  });

  it("somebody who is out of the game is shown and has to be changed", async () => {
    localStorage.setItem("khu_player", ME);
    game.players = players.map((p) => (p.n === 3 ? { ...p, out: true } : p));
    mine.team = { players: TEAM, captain: 1 };
    show();
    expect((await spot(/^Defender: Third Butali/)).className).toContain("fa-out");
    expect(line()).toBe("Third Butali is not in the game any more. Choose somebody else.");
    await press(/^Defender: Second Butali/); await press(/^Fourth Sikh/, sheet());
    expect(line()).toBe("Third Butali is not in the game any more. Choose somebody else. Until then the team you saved counts.");
  });

  it("the game or the team that cannot be loaded says so", async () => {
    api.getFantasy = vi.fn(async () => { throw fail(0); });
    const first = show();
    expect(await screen.findByText("Could not load the game")).toBeInTheDocument();
    first.unmount();
    localStorage.setItem("khu_player", ME);
    api.getFantasy = vi.fn(async () => game); api.myFantasy = vi.fn(async () => { throw fail(0); });
    show();
    expect(await screen.findByText("Could not load your team")).toBeInTheDocument();
  });
});

describe("fantasy hockey: points and friends", () => {
  const week = (days, points, captain = 1) => ({ week: days[0], days, points, captain, players: TEAM.map((n, i) => [n, i === 0 ? 7 : i === 1 ? -1 : 0]) });
  beforeEach(() => {
    localStorage.setItem("khu_player", ME);
    game.locked = ["2027-05-08", "2027-05-09"];
    Object.assign(mine, { team: { players: TEAM, captain: 1 }, base: TEAM, season: sum(40, 2, 57), week: sum(13, 12, 57), weeks: [week(["2027-05-08", "2027-05-09"], 13), week(["2027-05-01", "2027-05-01"], 27, 2)], groups: [{ code: "K7M2QX", name: "Office", season: sum(40, 2, 3), week: sum(13) }] });
  });

  it("the week and the season with the place, and the week before", async () => {
    show({ view: "points" });
    expect(await screen.findByText("2nd of 57 fans")).toBeInTheDocument();
    expect([...document.querySelectorAll(".pd-sum b")].map((b) => b.textContent)).toEqual(["13", "40"]);
    expect(document.querySelector(".fa-week h3").textContent).toBe("Sat 8 – Sun 9 May13 points");
    expect([await spot("Goalkeeper: Keeper Butali, Butali Warriors, captain. 14 points. Why?"), await spot("Defender: Second Butali, Butali Warriors. -1 points. Why?")].map((b) => b.querySelector(".fa-under").textContent)).toEqual(["14", "−1"]);
    expect(screen.getByRole("button", { name: "The week after" })).toBeDisabled();
    await press("The week before");
    expect(document.querySelector(".fa-week h3").textContent).toBe("Sat 1 May27 points");
    expect((await spot(/^Goalkeeper: Keeper Butali/)).querySelector(".fa-under").textContent).toBe("7");
    expect(screen.getByRole("button", { name: "The week before" })).toBeDisabled();
  });

  it("a tap on a player says where the points come from, and leads to his page", async () => {
    const { page } = show({ view: "points" });
    await press(/^Goalkeeper: Keeper Butali/);
    await waitFor(() => expect(sheet().getAllByRole("listitem")).toHaveLength(2));
    expect(sheet().getAllByRole("listitem").map((li) => li.textContent)).toEqual(["2–1 v Wazalendo9 May, Win 3, 2 goals 8, 1 green card −110", "0–1 at Jaguars8 May, Loss 00"]);
    await press("Open his page", sheet());
    expect(page).toHaveBeenCalledWith("p00");
  });

  it("without a team there are no points yet", async () => {
    Object.assign(mine, { team: null, weeks: [] });
    show({ view: "points" });
    expect(await screen.findByText("No points yet")).toBeInTheDocument();
  });

  it("the same groups as the predictions, each game with its table, and a friend's team", async () => {
    const person = (n, nick, points, more = {}) => ({ n, nick, team: true, ...sum(points, n, 3), ...more });
    const group = { code: "K7M2QX", name: "Office", people: 3, inside: true, owner: true, games: [], month: [person(2, "Mary", 5)], year: [person(2, "Mary", 5)],
      fantasy: { days: ["2027-05-08", "2027-05-09"], season: [person(1, "Geof", 40, { me: true }), person(2, "Mary", 38), person(3, "Otieno", 0, { team: false, games: 0 })], week: [person(2, "Mary", 20), person(1, "Geof", 13, { me: true })] } };
    api.getGroup = vi.fn(async () => group);
    api.getFriendTeam = vi.fn(async () => ({ nick: "Mary", ...week(["2027-05-08", "2027-05-09"], 20, 2) }));
    navigator.share = vi.fn(async () => {});
    const list = show({ view: "groups" });
    expect((await screen.findByRole("button", { name: /Office/ })).textContent).toBe("Office2nd of 340Season");
    list.unmount();
    show({ code: "K7M2QX" });
    await screen.findByText("Geof (you)");
    const names = () => [...document.querySelectorAll(".st-list .st-who")].map((b) => b.textContent);
    expect(names()).toEqual(["Geof (you)2 weeks", "Mary2 weeks", "OtienoNo team yet"]);
    await press("This week");
    expect(names()).toEqual(["Mary", "Geof (you)"]);
    await press("Invite friends");
    expect(navigator.share.mock.calls[0][0].text).toBe('Play fantasy hockey with us in "Office"\nJoin here: https://khulive.co.ke/#/?o=fantasy&g=K7M2QX\nCode of the group: K7M2QX');
    await press(/^2?1?Mary/);
    expect(api.getFriendTeam).toHaveBeenCalledWith(ME, "K7M2QX", 2, "PLM");
    expect(await sheet().findByText("Sat 8 – Sun 9 May 2027. 20 points.")).toBeInTheDocument();
    expect(sheet().getByRole("img", { name: "Defender: Second Butali, Butali Warriors, captain. -2 points" })).toBeInTheDocument();
    expect(sheet().getAllByRole("button")).toHaveLength(1); // to look at only: nothing but "Close"
    await press("Close", sheet());
    await press("Predictions");
    expect(names()).toEqual(["Mary0 exact, 2 games"]);
  });

  it("one game per league: the open leagues to switch between, each with its own team, and in a group its own table", async () => {
    api.getFantasyLeagues = vi.fn(async () => ({ leagues: [{ short: "PLM", open: true }, { short: "PLW", open: true }, { short: "SLM", open: false }] }));
    const { go, unmount } = show();
    await press("Premier Women");
    expect(go).toHaveBeenCalledWith({ league: "PLW", view: "team" });
    expect(screen.queryByRole("button", { name: "Super Men" })).toBeNull();
    unmount();
    const women = show({ league: "PLW", view: "points" });
    await screen.findByText("Season 2027");
    expect(api.getFantasy).toHaveBeenLastCalledWith("PLW");
    expect(api.myFantasy.mock.calls.at(-1)[1]).toBe("PLW");
    await press("Groups");
    expect(women.go).toHaveBeenCalledWith({ league: "PLW", view: "groups" });
    women.unmount();
    const person = (n, nick, points, more = {}) => ({ n, nick, team: true, ...sum(points, n, 2), ...more });
    const table = (a, b) => ({ days: ["2027-05-08", "2027-05-09"], season: [person(1, a, 9), person(2, b, 7)], week: [person(1, a, 9), person(2, b, 7)] });
    api.getGroup = vi.fn(async () => ({ code: "K7M2QX", name: "Office", people: 2, inside: true, owner: true, games: [], month: [], year: [], fantasy: table("Men1", "Men2"), fantasy_games: { PLM: table("Men1", "Men2"), PLW: table("Women1", "Women2") } }));
    api.getFriendTeam = vi.fn(async () => ({ nick: "Women2", ...week(["2027-05-08", "2027-05-09"], 7, 2) }));
    show({ code: "K7M2QX", league: "PLW" });
    expect(await screen.findByText("Women1")).toBeInTheDocument();
    await press("Premier Men");
    expect(await screen.findByText("Men1")).toBeInTheDocument();
    await press("Premier Women");
    await press(/Women2/);
    expect(api.getFriendTeam).toHaveBeenCalledWith(ME, "K7M2QX", 2, "PLW");
  });

  it("before the first week a group has names and no table to choose", async () => {
    api.getGroup = vi.fn(async () => ({ code: "K7M2QX", name: "Office", people: 1, inside: true, owner: true, games: [], month: [], year: [], fantasy: { days: null, week: [], season: [{ n: 1, nick: "Geof", me: true, team: false, ...sum(0, 1, 1) }] } }));
    show({ code: "K7M2QX" });
    expect(await screen.findByText("Points start with the first game of the league.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "This week" })).toBeNull();
  });

  it("a personal link takes the team along to another phone", async () => {
    localStorage.clear();
    const { go } = show({ me: ME });
    await waitFor(() => expect(go).toHaveBeenCalledWith({ view: "team" }));
    expect(playerNumber()).toBe(ME);
  });
});
