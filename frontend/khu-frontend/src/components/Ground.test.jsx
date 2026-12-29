import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const server = vi.hoisted(() => ({ get: null, send: null }));
vi.mock("../api", () => ({ getGround: (k) => server.get(k), sendGround: (k, s) => server.send(k, s), teamLogoUrl: (u) => u, API_BASE: "" }));
import Ground from "./Ground";
import { kept, scoreOf, apply } from "../utils/ground";

const KEY = "abcdefghijklmnopqrstuvwx";
let game, sent, down;
const answer = () => ({ game: { league: "National League Men — Eastern Zone", league_short: "NLM-EZ", home_team: "Gorillas", away_team: "Black Tigers", date: "2027-01-24 15:00", venue: "Utalii" },
  ...game, now: Math.floor(Date.now() / 1000), until: "2099-01-01T00:00:00+03:00", video: "", khu: null, admin: null });
const error = (status) => Object.assign(new Error("x"), status ? { response: { status } } : {});

beforeEach(() => {
  localStorage.clear();
  game = { phase: "", since: 0, starts: {}, events: [] }; sent = []; down = 0;
  server.get = vi.fn(async () => { if (down) throw error(down === 1 ? 0 : down); return { ...answer(), players: { home: [["Allan Kiprono", 9], ["Cyrus Warui", null]], away: [] } }; });
  server.send = vi.fn(async (_, steps) => { if (down) throw error(down === 1 ? 0 : down); sent.push(...steps); steps.forEach((s) => { game = apply(game, { ...s, at: Date.now() - s.ago * 1000 }); }); return answer(); });
});
afterEach(() => vi.useRealTimers());
const tap = async (name, within_ = screen) => { const button = await within_.findByRole("button", { name }); await act(async () => { fireEvent.click(button); }); };

describe("Live from the ground", () => {
  it("starts the game, counts a goal at once and asks who scored and how", async () => {
    render(<Ground token={KEY} onBack={() => {}} />);
    await tap("Start Q1");
    await tap("Goal for Gorillas");
    expect(screen.getByLabelText("1 to 0")).toBeInTheDocument();
    const sheet = within(screen.getByRole("dialog", { name: "Goal, Gorillas" }));
    await tap("Penalty corner", sheet);
    await tap(/Allan Kiprono/, sheet);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText("Goal, PC, Gorillas")).toBeInTheDocument();
    await waitFor(() => expect(sent.map((s) => s.do)).toEqual(["phase", "goal", "edit", "edit"]));
    expect(sent[1]).toMatchObject({ team: "home", ago: expect.any(Number) });
    expect(sent[1].at).toBeUndefined();
    expect(game.events[0]).toMatchObject({ name: "Allan Kiprono", how: "PC", team: "home" });
  });

  it("a name no list has can be typed, a slip can be taken out", async () => {
    render(<Ground token={KEY} onBack={() => {}} />);
    await tap("Start Q1");
    await tap("Goal for Black Tigers");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "New Player" } });
    await tap(/Use .New Player./);
    expect(screen.getByText("New Player")).toBeInTheDocument();
    await tap(/New Player/);
    await tap("Not a goal");
    expect(screen.getByLabelText("0 to 0")).toBeInTheDocument();
  });

  it("cards: the colour first, then the player", async () => {
    render(<Ground token={KEY} onBack={() => {}} />);
    await tap("Start Q1");
    await tap("Card for Gorillas");
    await tap("Green");
    expect(screen.getByRole("dialog", { name: "Green card, Gorillas" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Field goal" })).toBeNull();
  });

  it("without a connection everything counts on the phone, survives a reload and is sent later, in order and once", async () => {
    const { unmount } = render(<Ground token={KEY} onBack={() => {}} />);
    await tap("Start Q1");
    await waitFor(() => expect(sent).toHaveLength(1));
    down = 1;
    await tap("Goal for Gorillas");
    fireEvent.keyDown(document, { key: "Escape" });
    await tap("Goal for Gorillas");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.getByLabelText("2 to 0")).toBeInTheDocument();
    expect(await screen.findByText(/2 entries to send\. They go out as soon as there is a connection\./)).toBeInTheDocument();
    expect(sent).toHaveLength(1);
    unmount();
    render(<Ground onBack={() => {}} />); // opened again, still without a connection
    expect(await screen.findByLabelText("2 to 0")).toBeInTheDocument();
    down = 0;
    await act(async () => { window.dispatchEvent(new Event("online")); });
    await waitFor(() => expect(screen.getByText("Everything is in the app.")).toBeInTheDocument());
    expect(sent.map((s) => s.do)).toEqual(["phase", "goal", "goal"]);
    expect(scoreOf(game)).toEqual([2, 0]);
    expect(kept(KEY).queue).toEqual([]);
  });

  it("full time is asked for twice, and can be taken back", async () => {
    game = { ...game, phase: "Q4", since: Date.now() / 1000 - 600, starts: { Q4: Date.now() / 1000 - 600 } };
    render(<Ground token={KEY} onBack={() => {}} />);
    await tap("Full time");
    expect(screen.getByText("Full time: Gorillas 0–0 Black Tigers?")).toBeInTheDocument();
    expect(sent).toEqual([]);
    await tap("Yes, full time");
    expect(await screen.findByText(/The result is in the app and in the table/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Goal for Gorillas" })).toBeNull();
    await tap("Not over yet");
    expect(await screen.findByRole("button", { name: "Goal for Gorillas" })).toBeInTheDocument();
    await waitFor(() => expect(sent.at(-1)).toMatchObject({ do: "phase", to: "Q4", back: true }));
  });

  it("a play-off game that is level ends in a shoot-out, which somebody has to win", async () => {
    game = { ...game, playoff: "SF1", phase: "Q4", since: Date.now() / 1000 - 600, starts: { Q4: Date.now() / 1000 - 600 } };
    const own = server.send, info = { playoff: "SF1", matchday: "Semi-final" };
    const more = (d) => ({ ...d, game: { ...d.game, ...info } });
    const get = server.get; server.get = vi.fn(async (k) => more(await get(k))); server.send = vi.fn(async (k, s) => more(await own(k, s)));
    render(<Ground token={KEY} onBack={() => {}} />);
    expect(await screen.findByText("Semi-final")).toBeInTheDocument();
    await tap("Start the shoot-out");
    expect(screen.getByText("Shoot-out 0–0")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Card/ })).toBeNull();
    await tap("Goal for Gorillas");
    await tap("Goal for Black Tigers");
    expect(screen.queryByRole("dialog")).toBeNull(); // no questions in between
    expect(screen.queryByRole("button", { name: "Full time" })).toBeNull();
    await tap("Goal for Black Tigers");
    expect(screen.getByText("Shoot-out 1–2")).toBeInTheDocument();
    expect(screen.getByLabelText("0 to 0")).toBeInTheDocument();
    await tap("Full time");
    expect(screen.getByText("Full time: Gorillas 0–0 Black Tigers, 1–2 on shoot-outs?")).toBeInTheDocument();
    await tap("Yes, full time");
    await tap("Not over yet");
    expect(await screen.findByText("Shoot-out 1–2")).toBeInTheDocument();
    await waitFor(() => expect(sent.at(-1)).toMatchObject({ do: "phase", to: "SO", back: true }));
  });

  it("says so when the link has ended, and forgets it", async () => {
    down = 401;
    render(<Ground token={KEY} onBack={() => {}} />);
    expect(await screen.findByText("This link has ended")).toBeInTheDocument();
    expect(localStorage.getItem("khu_ground")).toBe("{}");
  });

  it("a step the server will never take does not block the others", async () => {
    render(<Ground token={KEY} onBack={() => {}} />);
    await screen.findByText(/Tap Start Q1/);
    down = 422;
    await tap("Start Q1");
    await waitFor(() => expect(kept(KEY).queue).toEqual([]));
  });

  it("without a link it says where to get one", () => {
    render(<Ground onBack={() => {}} />);
    expect(screen.getByText("You need a link")).toBeInTheDocument();
  });
});
