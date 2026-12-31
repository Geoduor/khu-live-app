import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

vi.mock("../api", () => ({ teamLogoUrl: (u) => u }));
import MatchRows, { groupMatches } from "./MatchRows";
import { OpenPageContext, OpenVersusContext } from "../utils/navContext";

const fx = (o) => ({ home_team: "Butali Warriors", away_team: "Kenya Police", league_short: "PLM", league: "Premier League Men", date: "19-12-2026 13:00", ...o });
const res = [
  fx({ home_team: "Western Jaguars", away_team: "Wazalendo", home_score: 3, away_score: 1, state: "FT", date: "13-12-2026 11:00", match_url: "https://k/m1" }),
  fx({ home_team: "Blazers Hockey Club", away_team: "Lakers Hockey Club", league_short: "PLW", league: "Premier League Women", home_score: 0, away_score: 0, state: "FT", date: "13-12-2026 13:00", match_url: "https://k/m2" }),
  fx({ home_team: "Sailors", away_team: "Gorillas", home_score: 1, away_score: 2, state: "FT", date: "12-12-2026 15:00", match_url: "https://k/m3" }),
];

describe("MatchRows", () => {
  it("groups by day (newest first for results) and by league within a day", () => {
    const days = groupMatches(res, true);
    expect(days.map((d) => d.date.getDate())).toEqual([13, 12]);
    expect(days[0].leagues.map((l) => l.code)).toEqual(["PLW", "PLM"]);
    render(<MatchRows matches={res} newestFirst unit="results" />);
    expect(screen.getAllByText("2 results").length).toBe(1);
    expect(screen.getByText("1 result")).toBeTruthy();
    expect(screen.getByText("Premier League Women")).toBeTruthy();
  });

  it("shows the score on each team's line, the winner bold and the loser muted", () => {
    const { container } = render(<MatchRows matches={[res[0]]} />);
    const lines = container.querySelectorAll(".mr-t");
    expect(lines[0].className).toMatch(/\bw\b/);
    expect(lines[1].className).toMatch(/\bl\b/);
    expect(within(lines[0]).getByText("3")).toBeTruthy();
    expect(within(lines[1]).getByText("1")).toBeTruthy();
    expect(screen.getByText("FT")).toBeTruthy();
  });

  it("a fixture shows its kick-off time and venue, no score", () => {
    const { container } = render(<MatchRows matches={[fx({ venue: "City Park" })]} />);
    expect(screen.getByText("13:00")).toBeTruthy();
    expect(screen.getByText("City Park")).toBeTruthy();
    expect(container.querySelector(".mr-s")).toBeNull();
  });

  it("a walkover says so, with its score and its winner", () => {
    render(<MatchRows matches={[fx({ state: "FT", home_score: 0, away_score: 5, status_info: { status: "awarded", reason: "Walkover" } })]} />);
    expect(screen.getByText("W/O")).toBeTruthy();
    expect(screen.getByText("Walkover: Kenya Police were given the win.")).toBeTruthy();
  });

  it("a live match says LIVE with its score", () => {
    render(<MatchRows matches={[fx({ state: "LIVE", home_score: 1, away_score: 0, match_url: "https://k/live" })]} onOpenMatch={vi.fn()} />);
    expect(screen.getByText("LIVE")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Butali Warriors 1, Kenya Police 0, live now/ })).toBeTruthy();
  });

  it("a live match with a clock says the quarter and the minute, and names only the scorers it knows", () => {
    const clock = { phase: "Q2", since: Math.floor(Date.now() / 1000) - 60 * 4 };
    const scorers = [{ team: "home", player_name: "", minute: 3 }, { team: "home", player_name: "Allan Kiprono", minute: 18 }];
    const { container, rerender } = render(<MatchRows matches={[fx({ state: "LIVE", home_score: 2, away_score: 0, clock, scorers, venue: "City Park", video: "https://www.youtube.com/watch?v=abcdefghijk" })]} />);
    expect(container.querySelector(".mr-st").textContent).toBe("Q220'");
    expect(container.querySelector(".mr-goals").textContent).toBe("Allan Kiprono 18'");
    expect(container.querySelector(".mr-sub").textContent).toBe("Live stream");
    rerender(<MatchRows matches={[fx({ state: "LIVE", home_score: 2, away_score: 0, clock: { phase: "HT", since: 1 } })]} />);
    expect(container.querySelector(".mr-st").textContent).toBe("HT");
  });

  it("a play-off game: the shoot-out decides who is in bold, and it opens its page once it has one", () => {
    const po = { playoff: "QF2", matchday: "Quarter-final", league_short: "NLM-PO", state: "FT", home_score: 1, away_score: 1, home_so: 2, away_so: 3 };
    const { container, rerender } = render(<MatchRows matches={[fx({ ...po, score_note: "B won 3-2 on shoot-outs" })]} />);
    expect([...container.querySelectorAll(".mr-t")].map((x) => x.className)).toEqual(["mr-t l", "mr-t w"]);
    expect(container.querySelector(".mr-sub").textContent).toBe("Quarter-final · B won 3-2 on shoot-outs");
    rerender(<MatchRows matches={[fx({ ...po, state: "LIVE", clock: { phase: "SO", since: 1 } })]} />);
    expect(container.querySelector(".mr-st").textContent).toBe("SO");
    expect(container.querySelector(".mr-sub").textContent).toBe("Quarter-final · Shoot-out 2–3");
    const openPage = vi.fn(), openMatch = vi.fn();
    const show = (m) => <OpenPageContext.Provider value={openPage}><MatchRows matches={[fx(m)]} onOpenMatch={openMatch} /></OpenPageContext.Provider>;
    rerender(show({ ...po, state: "NS", home_score: null, away_score: null, home_so: undefined, away_so: undefined, home_team: "2nd, Eastern Zone", match_url: "" }));
    fireEvent.click(screen.getByRole("button", { name: /Open the play-offs$/ }));
    expect(openPage).toHaveBeenCalledWith({ type: "bracket" });
    rerender(show({ ...po, match_url: "game:nlm-po-2027-01-29-a-v-b" }));
    fireEvent.click(screen.getByRole("button", { name: /Open match details$/ }));
    expect(openMatch).toHaveBeenCalledWith("game:nlm-po-2027-01-29-a-v-b");
  });

  it("a postponed match says so in plain words, with no score", () => {
    const { container } = render(<MatchRows matches={[fx({ home_score: 2, away_score: 1, status_info: { status: "postponed", reason: "Waterlogged pitch" } })]} />);
    expect(screen.getByText("PPD")).toBeTruthy();
    expect(screen.getByText(/Postponed — new date to be announced\. Reason: Waterlogged pitch/)).toBeTruthy();
    expect(container.querySelector(".mr-s")).toBeNull();
  });

  it("a stopped match shows the score when play stopped", () => {
    render(<MatchRows matches={[fx({ status_info: { status: "suspended", minute: 41, home_score: 1, away_score: 1 } })]} />);
    expect(screen.getByText("STOP")).toBeTruthy();
    expect(screen.getByText(/Play stopped at 41' with the score 1–1/)).toBeTruthy();
  });

  it("names each side's scorers under its own name, once per player", () => {
    const { container } = render(<MatchRows matches={[fx({ state: "FT", home_score: 3, away_score: 1, scorers: [
      { team: "home", player_name: "James Otieno", minute: 45 }, { team: "away", player_name: "Moses Ademba", minute: null },
      { team: "home", player_name: "James Otieno", minute: 12 }, { team: "home", player_name: "Festus Onyango", minute: 30 }] })]} />);
    const names = container.querySelectorAll(".mr-goals");
    expect([...names].map((n) => n.textContent)).toEqual(["James Otieno 12', 45' · Festus Onyango 30'", "Moses Ademba"]);
    expect([...names].map((n) => n.previousSibling.querySelector(".mr-n").textContent)).toEqual(["Butali Warriors", "Kenya Police"]);
  });

  it("names the league over its games and never shows KHU's code, not even when the name is missing", () => {
    const { container } = render(<MatchRows matches={[fx({}), fx({ home_team: "Lakers", league: "", league_short: "SLW" }), fx({ home_team: "Bay Club", league: "", league_short: "NLM-SZ" })]} />);
    expect([...container.querySelectorAll(".mr-lgh")].map((x) => x.textContent).sort()).toEqual(["National · Southern", "Premier League Men", "Super Women"]);
    expect(container.textContent).not.toMatch(/PLM|SLW|NLM/);
  });

  it("marks followed teams", () => {
    const { container } = render(<MatchRows matches={[fx({ home_team_url: "https://k/t/butali" })]} isFavorite={(u) => u === "https://k/t/butali"} />);
    expect(container.querySelectorAll(".mr-fav").length).toBe(1);
  });

  it("opens the KHU match page when there is one", () => {
    const openMatch = vi.fn(), openVersus = vi.fn();
    render(<OpenVersusContext.Provider value={openVersus}><MatchRows matches={[fx({ match_url: "https://k/m9" })]} onOpenMatch={openMatch} /></OpenVersusContext.Provider>);
    fireEvent.click(screen.getByRole("button", { name: /Open match details/ }));
    expect(openMatch).toHaveBeenCalledWith("https://k/m9");
    expect(openVersus).not.toHaveBeenCalled();
  });

  it("without a KHU page (PDF calendar fixtures), opens the head-to-head instead, also by keyboard", () => {
    const openVersus = vi.fn();
    render(<OpenVersusContext.Provider value={openVersus}><MatchRows matches={[fx()]} onOpenMatch={vi.fn()} /></OpenVersusContext.Provider>);
    fireEvent.keyDown(screen.getByRole("button", { name: /Open head-to-head/ }), { key: "Enter" });
    expect(openVersus).toHaveBeenCalledWith({ a: "Butali Warriors", b: "Kenya Police", league: "PLM" });
  });

  it("is not tappable where nothing can open", () => {
    render(<MatchRows matches={[fx()]} onOpenMatch={vi.fn()} />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("undated matches go last under 'Date to be confirmed'", () => {
    render(<MatchRows matches={[fx({ date: "" }), fx({ home_team: "Sailors" })]} />);
    const heads = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(heads[heads.length - 1]).toBe("Date to be confirmed");
  });

  it("names a play-off round and a shoot-out, never KHU's own file labels", () => {
    render(<MatchRows matches={[
      fx({ state: "FT", home_score: 2, away_score: 2, matchday: "Semi-final", score_note: "Butali Warriors won 3-2 on shoot-outs" }),
      fx({ home_team: "Sailors", state: "FT", home_score: 1, away_score: 0, matchday: "PLM Match Sheets 2023 ssn" })]} />);
    expect(screen.getByText("Semi-final · Butali Warriors won 3-2 on shoot-outs")).toBeTruthy();
    expect(screen.queryByText(/Match Sheets/)).toBeNull();
  });

  it("old games of which only the year is known are not given a day", () => {
    render(<MatchRows matches={[fx({ date: "2019", state: "FT", home_score: 2, away_score: 1 })]} unit="results" />);
    expect(screen.getByRole("heading", { name: "Dates not recorded" })).toBeTruthy();
  });

  it("does not repeat the league over every day when the list is of one league", () => {
    const { container } = render(<MatchRows matches={res.slice(0, 1)} oneLeague withYear />);
    expect(container.querySelector(".mr-lgh")).toBeNull();
    expect(screen.getByRole("heading", { name: "Sunday 13 Dec 2026" })).toBeTruthy();
  });

  it("a play-off game names places, not clubs: it opens the play-offs, never a head-to-head", () => {
    const page = vi.fn(), versus = vi.fn();
    render(<OpenPageContext.Provider value={page}><OpenVersusContext.Provider value={versus}>
      <MatchRows matches={[fx({ home_team: "1st, Eastern Zone", away_team: "2nd, Central Zone", league_short: "NLM-PO", league: "National League Men — Play-offs", date: "2027-01-29 15:00", venue: "Impala Club", matchday: "Quarter-final", playoff: "QF1" })]} />
    </OpenVersusContext.Provider></OpenPageContext.Provider>);
    const row = screen.getByRole("button", { name: "1st, Eastern Zone against 2nd, Central Zone, 15:00. Open the play-offs" });
    expect(within(row).getByText("Quarter-final")).toBeInTheDocument();
    fireEvent.click(row);
    expect(page).toHaveBeenCalledWith({ type: "bracket" });
    expect(versus).not.toHaveBeenCalled();
  });
});
