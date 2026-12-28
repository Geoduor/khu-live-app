import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const cup = (o) => ({ id: "x", name: "Cup", start_date: "2026-10-23", end_date: "2026-10-25", venue: "Sikh Union, Nairobi", status: "completed", matches_total: 94, matches_played: 94, winners: "", ...o });
const list = vi.hoisted(() => ({ now: [] }));
vi.mock("../api", () => ({ peekTournaments: () => null, getTournaments: () => Promise.resolve({ tournaments: list.now }), getTournament: () => new Promise(() => {}) }));
import TournamentsView from "./TournamentsView";

beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(2026, 11, 29, 9, 0)); });
afterEach(() => vi.useRealTimers());

describe("The list of cups", () => {
  it("a finished cup says so quietly and names its winners, without a count of games", async () => {
    list.now = [cup({ name: "Nyota Hockey Fest 2026", winners: "Meximed (men) and Strathmore A (ladies)" }), cup({ id: "y", name: "Old Cup" })];
    const open = vi.fn();
    render(<TournamentsView onSelect={open} selectedId={null} />);
    const card = (await screen.findByText("Nyota Hockey Fest 2026")).closest("button");
    expect(card).toHaveTextContent("Finished, 23 – 25 Oct 2026");
    expect(card).toHaveTextContent("Meximed (men) and Strathmore A (ladies)");
    expect(card.querySelector(".cx-pill")).toBeNull();
    expect(card.textContent).not.toMatch(/94/);
    expect(screen.getByText("Old Cup").closest("button")).toHaveTextContent("Sikh Union, Nairobi"); // no winner known: where it was
    fireEvent.click(card);
    expect(open).toHaveBeenCalledWith("x");
  });
  it("a cup that is on shows how far it is, in words; one to come when it starts", async () => {
    list.now = [cup({ name: "Now Cup", start_date: "2026-12-28", end_date: "2026-12-30", status: "ongoing", matches_total: 36, matches_played: 12 }),
      cup({ id: "z", name: "Next Cup", start_date: "2027-01-22", end_date: "2027-01-30", status: "upcoming", matches_total: 0, matches_played: 0 })];
    render(<TournamentsView onSelect={() => {}} selectedId={null} />);
    const now = (await screen.findByText("Now Cup")).closest("button");
    expect(now).toHaveTextContent("On now");
    expect(now).toHaveTextContent("12 of 36 games played");
    const next = screen.getByText("Next Cup").closest("button");
    expect(next).toHaveTextContent("Starts in 24 days");
    expect(next.textContent).not.toMatch(/games played/);
  });
});
