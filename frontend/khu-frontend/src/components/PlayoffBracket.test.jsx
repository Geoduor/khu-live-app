import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const seed = (name, place, url = `https://k/t/${name}`) => ({ name, team_url: url, logo_url: "", seed_label: place });
const after = (name) => ({ name, team_url: "", logo_url: "", seed_label: "" });
const bracket = (when = {}, venue = "") => ({
  quarter_finals: [{ id: "QF1", venue, date: when.qf || "", home: seed("Ulinzi Patriots", "1st, Eastern Zone"), away: seed("To be decided", "2nd, Central Zone", "") }],
  semi_finals: [{ id: "SF1", venue, date: when.sf || "", home: after("Winner QF1"), away: after("Winner QF2") }],
  third_place: { id: "3RD", venue, date: when.f || "", home: after("Loser SF1"), away: after("Loser SF2") },
  final: { id: "FINAL", venue, date: when.f || "", home: after("Winner SF1"), away: after("Winner SF2") },
});
let data;
vi.mock("../api", () => ({ teamLogoUrl: (u) => u, peekPlayoffBracket: () => data, getPlayoffBracket: () => Promise.resolve(data) }));
import PlayoffBracket from "./PlayoffBracket";

describe("The National League play-offs", () => {
  it("names every place, opens a club, and says that the dates are yet to be set", () => {
    data = bracket();
    const open = vi.fn();
    const { container } = render(<PlayoffBracket onBack={() => {}} onOpenTeam={open} />);
    expect(screen.getAllByRole("heading").map((h) => h.textContent)).toEqual(["Quarter-finals", "Semi-finals", "Third place", "Final"]);
    expect(screen.getByText("1st, Eastern Zone")).toBeInTheDocument();
    expect(screen.getByText(/^The dates are yet to be set\. The clubs shown are first and second/)).toBeInTheDocument();
    expect(container.querySelector(".bracket-match-meta")).toBeNull(); // no empty line on every game
    fireEvent.click(screen.getByRole("button", { name: /Ulinzi Patriots/ }));
    expect(open).toHaveBeenCalledWith("https://k/t/Ulinzi Patriots", "Ulinzi Patriots");
    expect(screen.getAllByRole("button")).toHaveLength(2); // Back, and the one club that is known
  });
  it("shows the day and the ground once they are set", () => {
    data = bracket({ qf: "2027-02-05 15:00", sf: "2027-02-06 13:00", f: "2027-02-07 11:00" }, "Impala Club");
    render(<PlayoffBracket onBack={() => {}} onOpenTeam={() => {}} />);
    expect(screen.getByText(/^Fri 5 Feb(?: 2027)?, 15:00$/)).toBeInTheDocument();
    expect(screen.getAllByText(/Impala Club/).map((x) => x.textContent)).toEqual(["QF1Impala Club", "SF1Impala Club", "Impala Club", "Impala Club"]);
    expect(screen.queryByText(/yet to be set/)).toBeNull();
  });
});
