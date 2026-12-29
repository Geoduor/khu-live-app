import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

vi.mock("../api", () => ({ teamLogoUrl: (u) => u }));
import LeagueTable from "./LeagueTable";
import { cardLabel, pillLabel } from "./LeaguePills";

const rows = [
  { position: "1", team: "Western Jaguars", team_url: "https://k/t/wj", played: "18", won: "12", drawn: "2", lost: "4", goal_diff: "24", points: "38", form: ["W", "W", "D", "L", "W"] },
  { position: "2", team: "Butali Warriors", team_url: "https://k/t/bw", played: "18", won: "12", drawn: "1", lost: "5", goal_diff: "18", points: "37", form: ["W", "L", "W", "W", "D"] },
  { position: "3", team: "Greensharks", team_url: "https://k/t/gs", played: "18", won: "2", drawn: "2", lost: "14", goal_diff: "-30", points: "8", form: [] },
  { position: "4", team: "New Club", played: "0", won: "0", drawn: "0", lost: "0", goal_diff: "0", points: "0", is_placeholder: true },
];
const heads = () => screen.getAllByRole("columnheader").map((h) => h.textContent);

describe("LeagueTable", () => {
  it("short view: P, GD and points", () => {
    render(<LeagueTable data={rows} />);
    expect(heads()).toEqual(["#Position", "Team", "P", "GD", "Pts"]);
    expect(screen.getByText("+24")).toBeTruthy();
    expect(screen.getByText("-30").className).toBe("lt-gd"); // one colour for all: colour is for the places that lead somewhere
  });
  it("full view adds W, D, L; form view shows the last five", () => {
    const { rerender } = render(<LeagueTable data={rows} view="full" />);
    expect(heads()).toEqual(["#Position", "Team", "P", "W", "D", "L", "GD", "Pts"]);
    rerender(<LeagueTable data={rows} view="form" />);
    expect(heads()).toEqual(["#Position", "Team", "Last 5", "Pts"]);
    expect(screen.getByLabelText("Last results: W W D L W")).toBeTruthy();
  });
  it("marks the leader, followed teams and teams yet to play", () => {
    const { container } = render(<LeagueTable data={rows} isFavorite={(u) => u === "https://k/t/bw"} />);
    const trs = container.querySelectorAll("tbody tr");
    expect(trs[0].className).toMatch(/lt-lead/);
    expect(trs[1].className).toMatch(/lt-followed/);
    expect(trs[3].className).toMatch(/lt-placeholder/);
    expect(screen.getByText("Yet to play")).toBeTruthy();
  });
  it("tapping a team opens its page with the league code", () => {
    const open = vi.fn();
    render(<LeagueTable data={rows} leagueShort="PLM" onOpenTeam={open} />);
    fireEvent.click(screen.getByRole("button", { name: /Butali Warriors/ }));
    expect(open).toHaveBeenCalledWith("https://k/t/bw", "Butali Warriors", "PLM");
  });
  it("names leagues for the picker", () => {
    expect(pillLabel("Premier League Men", "PLM")).toBe("Premier Men");
    expect(pillLabel("Super League Women", "SLW")).toBe("Super Women");
    expect(pillLabel("National League Men — Central Zone", "NLM-CZ")).toBe("National · Central");
    expect(pillLabel("National League Men — Pool A", "NLM-A")).toBe("National · Pool A");
    expect(pillLabel("National League Men — Playoffs", "NLM-PO")).toBe("National · Playoffs");
    expect(["PLM", "SLW", "NLM-WZ"].map((code) => pillLabel("", code))).toEqual(["Premier Men", "Super Women", "National · Western"]); // no name came along
    expect(pillLabel("Some Cup", "")).toBe("Some Cup");
    expect(cardLabel("National League Men — Eastern Zone", "NLM-EZ")).toBe("Eastern Zone");
    expect(cardLabel("Premier League Women", "PLW")).toBe("Premier Women");
    expect(pillLabel("National League Women", "NLW")).toBe("National Women");
    expect(pillLabel("Some Cup", "SC")).toBe("SC");
  });
});
