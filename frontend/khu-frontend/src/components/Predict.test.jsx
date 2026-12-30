import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  ...Object.fromEntries(["getPredictGames", "myPredictions", "sendPrediction", "makeGroup", "getGroup", "joinGroup", "leaveGroup", "removeFromGroup", "forgetPredictions"].map((k) => [k, (...a) => api[k](...a)])),
  peekPredictGames: () => null, teamLogoUrl: (u) => u, API_BASE: "",
}));
import Predict from "./Predict";
import { canPredict, kept, playerNumber, tap } from "../utils/predict";

const DAY = 86400000, ME = "0123456789abcdef0123456789abcdef";
const iso = (ms) => { const d = new Date(ms); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")} 15:00`; };
const game = (home, away, days = 3, more = {}) => ({ game: `${home} v ${away}`, home, away, date: iso(Date.now() + days * DAY), closes: Math.floor((Date.now() + days * DAY) / 1000), venue: "City Park", league: "Premier League Men", league_short: "PLM", page: `game:${home}`, ...more });
const sum = (points, exact, games, place = 1, of = 4) => ({ points, exact, games, place, of });
const person = (n, nick, points, more = {}) => ({ n, nick, ...sum(points, 0, points ? 2 : 0, n, 3), ...more });
const fail = (status, detail) => Object.assign(new Error("x"), status ? { response: { status, data: { detail } } } : {});
let games, mine, group, sent;
const show = (props = {}) => {
  const go = vi.fn(), page = (p) => <Predict onShow={go} onOpenMatch={() => {}} onOpenCup={() => {}} onBack={() => {}} {...props} {...p} />, r = render(page({}));
  return { go, again: (p) => r.rerender(page(p)), ...r };
};
const press = async (name, where = screen) => { const b = await where.findByRole("button", { name }); await act(async () => { fireEvent.click(b); }); };
const goals = (name) => screen.getByLabelText(`Goals of ${name}`).textContent;

beforeEach(() => {
  localStorage.clear();
  games = [game("Butali", "Police"), game("Strathmore", "Greensharks", 4)]; sent = [];
  mine = { said: {}, played: [], month: sum(0, 0, 0, 0, 0), year: sum(0, 0, 0, 0, 0), groups: [] };
  group = { code: "K7M2QX", name: "Office", people: 3, inside: true, owner: true, month: [person(1, "Geof", 4, { me: true }), person(2, "Mary", 1), person(3, "Otieno", 0)], year: [person(2, "Mary", 9), person(1, "Geof", 5, { me: true })],
    games: [{ ...games[0], date: "2026-12-05 15:00", score: [2, 1], said: [{ nick: "Geof", me: true, said: [2, 1], points: 3 }, { nick: "Mary", said: [1, 1], points: 0 }] }, { ...games[1], date: "2026-12-05 17:00", score: null, said: [{ nick: "Mary", said: [0, 2], points: null }] }] };
  Object.assign(api, {
    getPredictGames: vi.fn(async () => ({ games, next: null })), myPredictions: vi.fn(async () => mine),
    sendPrediction: vi.fn(async (who, g, said) => { sent.push([who, g, ...said]); mine = { ...mine, said: { ...mine.said, [g]: said } }; return { said }; }),
    makeGroup: vi.fn(async () => group), getGroup: vi.fn(async () => group), joinGroup: vi.fn(async () => group), leaveGroup: vi.fn(async () => ({})),
    removeFromGroup: vi.fn(async (_, __, n) => ({ ...group, month: group.month.filter((p) => p.n !== n) })), forgetPredictions: vi.fn(async () => ({})),
  });
});
afterEach(() => { vi.useRealTimers(); delete navigator.share; });

describe("predicting a score", () => {
  it("the first tap says 1–0, 0–1 or 0–0; after that one goal more or less, never under 0", () => {
    expect([tap(null, 0, 1), tap(null, 1, 1), tap(null, 1, -1), tap([2, 1], 0, -1), tap([0, 1], 0, -1), tap([30, 0], 0, 1)]).toEqual([[1, 0], [0, 1], [0, 0], [1, 1], [0, 1], [30, 0]]);
  });

  it("saves by itself after the last tap, under a number this phone makes up then", async () => {
    show();
    expect(await screen.findByText("3 points for the exact score, 1 for the right result.")).toBeInTheDocument();
    expect(api.myPredictions).not.toHaveBeenCalled(); // nobody yet
    expect(goals("Butali")).toBe("–");
    await press("Butali: one goal more"); await press("Butali: one goal more"); await press("Police: one goal more");
    expect([goals("Butali"), goals("Police")]).toEqual(["2", "1"]);
    expect(screen.getByText("Saving...")).toBeInTheDocument();
    expect(await screen.findByText("Saved. You can change it until the game starts.")).toBeInTheDocument();
    expect(sent).toEqual([[playerNumber(), "Butali v Police", 2, 1]]);
    expect(playerNumber()).toMatch(/^[0-9a-f]{32}$/);
    expect(kept()).toEqual({ "Butali v Police": { said: [2, 1] } });
    expect(await screen.findByRole("button", { name: "Play against your friends" })).toBeInTheDocument();
  });

  it("without a connection it is kept, said so, and sent later", async () => {
    const real = api.sendPrediction;
    api.sendPrediction = vi.fn().mockRejectedValueOnce(fail(0)).mockImplementation(real);
    show();
    await press("Police: one goal more");
    expect(await screen.findByText("Not saved yet: no connection. It goes out by itself.")).toBeInTheDocument();
    expect(kept()["Butali v Police"]).toMatchObject({ said: [0, 1], wait: true });
    await act(async () => { window.dispatchEvent(new Event("online")); });
    await waitFor(() => expect(sent).toEqual([[playerNumber(), "Butali v Police", 0, 1]]));
    expect(await screen.findByText(/^Saved\./)).toBeInTheDocument();
  });

  it("what waits goes out when the page is left, and what the server has comes back on the next visit", async () => {
    localStorage.setItem("khu_player", ME);
    mine.said = { "Strathmore v Greensharks": [3, 3] };
    const page = show();
    await waitFor(() => expect(goals("Strathmore")).toBe("3"));
    await press("Butali: one goal more");
    expect(sent).toEqual([]);
    page.unmount();
    await waitFor(() => expect(sent).toEqual([[ME, "Butali v Police", 1, 0]]));
  });

  it("an answer from before a prediction was saved does not take it away again", async () => {
    localStorage.setItem("khu_player", ME);
    let answer; api.myPredictions = () => new Promise((r) => { answer = r; });
    show();
    await press("Butali: one goal more");
    expect(await screen.findByText(/^Saved\./)).toBeInTheDocument();
    await act(async () => { answer({ ...mine, said: { "Strathmore v Greensharks": [2, 2] } }); });
    expect([goals("Butali"), goals("Strathmore")]).toEqual(["1", "2"]);
  });

  it("a game that has started cannot be changed, and says so when it began on the way", async () => {
    games[1].closes = Math.floor(Date.now() / 1000) - 5;
    api.sendPrediction = vi.fn(async () => { throw fail(409, "started"); });
    show();
    expect(await screen.findByRole("button", { name: "Strathmore: one goal more" })).toBeDisabled();
    await press("Butali: one goal more");
    await waitFor(() => expect(screen.getAllByText("The game has started.")).toHaveLength(2));
    expect(screen.getByRole("button", { name: "Butali: one goal more" })).toBeDisabled();
  });

  it("shows three days first, and the game one came from at once", async () => {
    games = [1, 2, 3, 4, 5].map((d) => game(`Home ${d}`, `Away ${d}`, d));
    const seen = vi.fn(); Element.prototype.scrollIntoView = seen;
    const page = show();
    expect(await screen.findByRole("group", { name: "Home 3 v Away 3" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Home 4 v Away 4" })).toBeNull();
    await press("Show all 5 games");
    expect(screen.getByRole("group", { name: "Home 5 v Away 5" })).toBeInTheDocument();
    page.unmount();
    show({ at: "game:Home 5" });
    expect((await screen.findByRole("group", { name: "Home 5 v Away 5" })).className).toContain("pd-asked");
    expect(seen).toHaveBeenCalled();
  });

  it("a knockout game: the shoot-out does not count. Without games it says when the next one opens", async () => {
    games = [game("Kenya", "Ghana", 3, { knockout: true, page: undefined, cup: { id: "cup", match: "c2" }, league: "Junior Africa Cup" })];
    const cup = vi.fn(), page = show({ onOpenCup: cup });
    expect(await screen.findByText("The score after four quarters counts, not the shoot-out.")).toBeInTheDocument();
    await press("Preview: Kenya v Ghana");
    expect(cup).toHaveBeenCalledWith("cup");
    page.unmount();
    api.getPredictGames = async () => ({ games: [], next: { home: "Sailors", away: "KCA", date: "2030-11-20 15:00", opens: "2030-10-16" } });
    show();
    expect(await screen.findByText("The next one is Sailors v KCA, Wed 20 Nov 2030 · 15:00. It opens on Wed 16 Oct 2030.")).toBeInTheDocument();
  });

  it("the way in shows only while there is a game to predict", () => {
    const now = Date.now(), m = (days, more = {}) => ({ match_url: "game:x", date: iso(now + days * DAY), ...more });
    expect([canPredict([m(3)]), canPredict([m(-2), m(50), m(3, { match_url: "" }), m(3, { status_info: { status: "postponed" } })]), canPredict([m(3, { status_info: { status: "rescheduled" } })]), canPredict(undefined)]).toEqual([true, false, true, false]);
  });
});

describe("groups of friends", () => {
  it("makes a group and opens it", async () => {
    const { go } = show({ view: "groups" });
    await press("Make a group");
    fireEvent.change(screen.getByLabelText("Name of the group"), { target: { value: "Office" } });
    fireEvent.change(screen.getByLabelText("Your name in it"), { target: { value: "Geof" } });
    await press("Make the group");
    expect(api.makeGroup).toHaveBeenCalledWith(playerNumber(), "Office", "Geof");
    expect(go).toHaveBeenCalledWith({ code: "K7M2QX" });
  });

  it("says what is wrong with a code or a name, in the server's words", async () => {
    api.getGroup = vi.fn(async () => { throw fail(404, "There is no group with this code. Check it, or ask for the link again."); });
    show({ view: "groups" });
    await press("I have a code");
    fireEvent.change(screen.getByLabelText("The group's code"), { target: { value: "k7m2qa" } });
    expect(screen.getByLabelText("The group's code")).toHaveValue("K7M2QA");
    await press("Find the group");
    expect(await screen.findByRole("alert")).toHaveTextContent("There is no group with this code.");
  });

  it("a friend with the link sees the name of the group and joins with a name", async () => {
    const outside = { code: "K7M2QX", name: "Office", people: 3, inside: false };
    api.getGroup = vi.fn(async () => outside);
    show({ code: "K7M2QX" });
    expect(await screen.findByRole("heading", { name: "Office" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Your name in the group"), { target: { value: "Geof" } });
    await press("Join");
    expect(api.joinGroup).toHaveBeenCalledWith(playerNumber(), "K7M2QX", "Geof");
    expect(await screen.findByText("Geof (you)")).toBeInTheDocument();
    expect(localStorage.getItem("khu_nick")).toBe("Geof");
  });

  it("the table of the month and of the year, and what everybody said about a game", async () => {
    localStorage.setItem("khu_player", ME);
    show({ code: "K7M2QX" });
    await screen.findByText("Geof (you)");
    const names = () => [...document.querySelectorAll(".st-list .st-who b")].map((b) => b.textContent);
    expect(names()).toEqual(["Geof (you)", "Mary", "Otieno"]);
    await press(String(new Date().getFullYear()));
    expect(names()).toEqual(["Mary", "Geof (you)"]);
    const [over, on] = document.querySelectorAll(".pd-said");
    expect(over.querySelector("summary span").textContent).toBe("Butali 2–1 Police");
    expect([...over.querySelectorAll("li")].map((li) => li.textContent)).toEqual(["Geof2–13 points", "Mary1–10 points"]);
    expect(on.textContent).toContain("Waiting for the result");
  });

  it("invites with a link and the code, takes somebody out, and asks before leaving", async () => {
    localStorage.setItem("khu_player", ME);
    navigator.share = vi.fn(async () => {});
    const { go } = show({ code: "K7M2QX" });
    await press("Invite friends");
    expect(navigator.share.mock.calls[0][0].text).toBe('Predict the hockey scores with us in "Office"\nJoin here: https://khulive.co.ke/#/?o=predict&g=K7M2QX\nCode of the group: K7M2QX');
    await press("Take somebody out");
    const rows = screen.getAllByRole("button", { name: "Take out" });
    expect(rows).toHaveLength(2); // not oneself
    await act(async () => { fireEvent.click(rows[0]); });
    expect(api.removeFromGroup).toHaveBeenCalledWith(ME, "K7M2QX", 2);
    await press("Leave the group");
    expect(api.leaveGroup).not.toHaveBeenCalled();
    await press("Yes, leave");
    expect(go).toHaveBeenCalledWith({ view: "groups" });
  });

  it("a group that is gone says so", async () => {
    api.getGroup = async () => { throw fail(404); };
    show({ code: "AAAAAA" });
    expect(await screen.findByText("No group with this code")).toBeInTheDocument();
  });
});

describe("my points", () => {
  beforeEach(() => {
    localStorage.setItem("khu_player", ME);
    Object.assign(mine, { month: sum(4, 1, 3, 2, 57), year: sum(1, 0, 1, 12, 80), played: [{ ...games[0], date: "2026-12-05 15:00", score: [2, 1], said: [1, 0], points: 1 }, { ...games[1], date: "2026-12-04 15:00", score: null, said: [2, 0], points: null, note: "awarded" }] });
  });

  it("shows this month and year, the place, and every game with what was said", async () => {
    show({ view: "points" });
    expect(await screen.findByText("2nd of 57 fans")).toBeInTheDocument();
    expect([...document.querySelectorAll(".pd-sum b")].map((b) => b.textContent)).toEqual(["4", "1"]);
    const rows = [...document.querySelectorAll(".st-list .st-row")].map((r) => r.textContent);
    expect(rows[0]).toMatch(/^Butali 2–1 PoliceSat 5 Dec(?: 2026)?\. You said 1–01point$/);
    expect(rows[1]).toContain("You said 2–0. Awarded by the organisers, so no points");
  });

  it("a personal link takes the player along; a phone that has a player already is asked first", async () => {
    navigator.share = vi.fn(async () => {});
    const { go, again, unmount } = show({ view: "points" });
    await press("Send me my link");
    expect(navigator.share.mock.calls[0][0].text).toContain(`https://khulive.co.ke/#/?o=predict&me=${ME}`);
    unmount();
    localStorage.clear();
    const other = show({ me: ME });
    await waitFor(() => expect(other.go).toHaveBeenCalledWith({ view: "points" }));
    expect(playerNumber()).toBe(ME);
    other.unmount();
    // Nothing saved on this phone, but its number is the only key to its points and groups: a stranger's link must not take it.
    localStorage.removeItem("khu_said");
    const third = show({ me: "f".repeat(32) });
    expect(screen.getByText("Play on with the points from this link?")).toBeInTheDocument();
    await press("Keep mine");
    expect(playerNumber()).toBe(ME);
    third.unmount();
    show({ me: "f".repeat(32) });
    await press("Use the ones from the link");
    expect([playerNumber(), kept()]).toEqual(["f".repeat(32), {}]);
    expect(go).not.toHaveBeenCalled(); expect(again).toBeTruthy();
  });

  it("deletes everything after a second question", async () => {
    show({ view: "points" });
    await press("Delete my predictions and team");
    expect(api.forgetPredictions).not.toHaveBeenCalled();
    await press("Yes, delete");
    expect(api.forgetPredictions).toHaveBeenCalledWith(ME);
    expect(await screen.findByText("No points yet")).toBeInTheDocument();
    expect(playerNumber()).toBe("");
  });
});
