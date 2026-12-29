import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { OpenPageContext } from "../utils/navContext";
vi.mock("../api", () => ({ teamLogoUrl: (u) => u }));
import HomeSeason from "./HomeSeason";

const rows = (played, ...names) => names.map((team, i) => ({ position: String(i + 1), team, team_url: `https://k/${team}`, played: String(played), points: "9" }));
const tables = (men, women = 6) => ({ standings: {
  w: { short: "PLW", league: "Premier League Women", season: "2026", standings: rows(women, "Lilies", "Reeds", "Roses", "Daisies") },
  m: { short: "PLM", league: "Premier League Men", season: "2026", standings: rows(men, "Otters", "Herons", "Kites", "Swifts") },
  n: { short: "NLM-SZ", league: "National League Men — Southern Zone", season: "2026", standings: rows(6, "Bay", "Rongo", "Oyugis", "Kisii") },
} });
const home = (t, open = vi.fn(), mine = () => false) => { render(<OpenPageContext.Provider value={open}><HomeSeason tables={t} mine={mine} /></OpenPageContext.Provider>); return open; };

describe("Season in numbers on the home page", () => {
  it("has the Premier Leagues that are over, and their clubs, a followed one first", () => {
    const open = home(tables(6), vi.fn(), (r) => r.team === "Reeds");
    expect(screen.getByRole("heading", { name: /^Season 2026 in numbers/ })).toBeInTheDocument();
    expect(screen.getAllByRole("link").map((a) => a.textContent.replace(/^([A-Z])\1/, "$1"))).toEqual(["Premier Men", "Premier Women", "Reeds", "Otters", "Herons", "Kites", "Swifts", "Lilies", "Roses", "Daisies"]);
    fireEvent.click(screen.getByText("Reeds"));
    expect(open).toHaveBeenCalledWith({ type: "review", club: "Reeds", league: "PLW", season: "" });
  });
  it("a league that still plays is not in it, and with none over there is nothing", () => {
    home(tables(3));
    expect(screen.queryByText("Otters")).toBeNull();
    expect(screen.getByText("Lilies")).toBeInTheDocument();
  });
  it("goes when the next season starts", () => {
    home(tables(0, 1));
    expect(screen.queryByRole("heading")).toBeNull();
  });
});
