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
    expect(screen.getByText("The dates are yet to be set.")).toBeInTheDocument();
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
  it("says which clubs can still change", () => {
    data = bracket({ qf: "2027-01-29 15:00", f: "2027-01-31 11:00" });
    data.quarter_finals[0].away = { ...seed("Chuka University", "2nd, Central Zone"), sure: false };
    data.quarter_finals[0].home.sure = true;
    render(<PlayoffBracket onBack={() => {}} onOpenTeam={() => {}} />);
    expect(screen.getByText("Clubs with “now” can still change.")).toBeInTheDocument();
    expect(screen.getByText("2nd, Central Zone, now")).toBeInTheDocument();
    expect(screen.getByText("1st, Eastern Zone")).toBeInTheDocument();
  });
  it("shows scores, the shoot-out and who won, and opens a game that has a page", () => {
    data = bracket({ qf: "2027-01-29 15:00", f: "2027-01-31 11:00" }, "Impala Club");
    data.season = "2026"; data.now = Math.floor(Date.now() / 1000);
    data.quarter_finals = [{ id: "QF2", venue: "UoN Grounds", date: "2027-01-29 15:00", status: "FT", home: seed("Black Tigers", "2nd, Eastern Zone"), away: seed("Pirates", "1st, Central Zone"), home_score: 1, away_score: 1, home_so: 2, away_so: 3, winner: "away", match_url: "game:qf2" }];
    data.semi_finals = [{ id: "SF1", venue: "Impala Club", date: "2027-01-30 13:00", status: "LIVE", clock: { phase: "HT", since: data.now }, home: seed("Ulinzi Patriots", "Winner QF1"), away: seed("Pirates", "Winner QF2"), home_score: 0, away_score: 2, winner: "", match_url: "game:sf1" }];
    data.final = { ...data.final, status: "FT", home: seed("Kitale", "Winner SF1"), away: seed("Bay Club", "Winner SF2"), home_score: 2, away_score: 0, winner: "home", match_url: "game:final" };
    const open = vi.fn(), { container } = render(<PlayoffBracket onBack={() => {}} onOpenTeam={() => {}} onOpenMatch={open} />);
    const level = screen.getByRole("button", { name: /Black Tigers/ });
    expect(level.textContent.replace(/\s+/g, " ")).toMatch(/QF2UoN GroundsFT, Fri 29 Jan(?: 2027)?.*Black Tigers\(2\)1.*Pirates\(3\)1$/);
    expect([...level.querySelectorAll(".bracket-lost")].map((x) => x.querySelector(".bracket-team-name").textContent)).toEqual(["Black Tigers"]);
    expect(container.querySelector(".bracket-live").textContent).toBe("HT");
    expect(screen.getByText(/^Kitale won the National League play-offs of 2026\./)).toBeInTheDocument();
    fireEvent.click(level);
    expect(open).toHaveBeenCalledWith("game:qf2");
  });
});
