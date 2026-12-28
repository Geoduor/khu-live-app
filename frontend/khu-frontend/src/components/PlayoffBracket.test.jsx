import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const seed = (name, place, url = `https://k/t/${name}`) => ({ name, team_url: url, logo_url: "", seed_label: place });
const after = (name) => ({ name, team_url: "", logo_url: "", seed_label: "" });
const DATA = {
  quarter_finals: [{ id: "QF1", venue: "Impala Club", date: "2026-11-27 15:00", home: seed("Ulinzi Patriots", "1st, Eastern Zone"), away: seed("To be decided", "2nd, Central Zone", "") }],
  semi_finals: [{ id: "SF1", venue: "Impala Club", date: "2026-11-28 13:00", home: after("Winner of quarter-final 1"), away: after("Winner of quarter-final 2") }],
  third_place: { id: "3RD", venue: "Impala Club", date: "2026-11-29 09:00", home: after("Loser of semi-final 1"), away: after("Loser of semi-final 2") },
  final: { id: "FINAL", venue: "Impala Club", date: "2026-11-29 11:00", home: after("Winner of semi-final 1"), away: after("Winner of semi-final 2") },
};
vi.mock("../api", () => ({ teamLogoUrl: (u) => u, peekPlayoffBracket: () => DATA, getPlayoffBracket: () => Promise.resolve(DATA) }));
import PlayoffBracket from "./PlayoffBracket";

const on = (y, m, d) => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(y, m, d, 9, 0)); };
afterEach(() => vi.useRealTimers());

describe("The National League play-offs", () => {
  it("names every place in words, and opens a club", () => {
    on(2026, 10, 1);
    const open = vi.fn();
    render(<PlayoffBracket onBack={() => {}} onOpenTeam={open} />);
    expect(screen.getAllByRole("heading").map((h) => h.textContent)).toEqual(["Quarter-finals", "Semi-finals", "Third place", "Final"]);
    expect(screen.getByText("1st, Eastern Zone")).toBeInTheDocument();
    expect(screen.getByText("Fri 27 Nov, 15:00")).toBeInTheDocument();
    expect(screen.queryByText(/have passed/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Ulinzi Patriots/ }));
    expect(open).toHaveBeenCalledWith("https://k/t/Ulinzi Patriots", "Ulinzi Patriots");
    expect(screen.getAllByRole("button")).toHaveLength(2); // Back, and the one club that is known
  });
  it("says so when the dates have passed and there is still no result", () => {
    on(2026, 11, 29);
    render(<PlayoffBracket onBack={() => {}} onOpenTeam={() => {}} />);
    expect(screen.getByText(/These dates have passed, but KHU's website shows no results or new dates yet/)).toBeInTheDocument();
  });
  it("still on the day of the final it says nothing of the kind", () => {
    on(2026, 10, 29);
    render(<PlayoffBracket onBack={() => {}} onOpenTeam={() => {}} />);
    expect(screen.queryByText(/have passed/)).toBeNull();
  });
});
