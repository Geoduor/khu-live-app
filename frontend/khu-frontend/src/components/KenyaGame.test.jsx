import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

const api = vi.hoisted(() => ({ game: null, cup: null }));
vi.mock("../api", async (orig) => ({ ...(await orig()), getKenyaGame: (n) => api.game(n), peekKenyaGame: () => null, getTournamentMatch: (...a) => api.cup(...a) }));
import KenyaGame from "./KenyaGame";
import { Lineups } from "./GameDetail";

const P = (no, name, x = {}) => ({ no, name, ...x });
const SHEET = {
  events: [{ kind: "green", team: "home", player: "Ahmed Fouda", bib: 22, time: "20'" }, { kind: "goal", team: "away", player: "Charles Ashihundu", id: "p25", bib: 25, time: "45'", how: "penalty stroke" },
    { kind: "goal", team: "home", player: "", bib: null, time: "50'", how: "own goal" }, { kind: "yellow", team: "away", player: "Paul Odero", bib: 20, time: "60+'" }],
  kicks: [{ team: "home", player: "Said Kamal", scored: true }, { team: "away", player: "Charles Ashihundu", id: "p25", scored: true }, { team: "home", player: "Mohab Hegab", scored: false }, { team: "away", player: "Kit Garner", scored: true }],
  lineups: {
    home: { players: [P(1, "Mohamed Geneidy", { gk: true }), P(22, "Ahmed Fouda", { start: true })], coach: "Ahmed Zakaria" },
    away: { players: [P(20, "Paul Odero", { on: "17" }), P(2, "Hillary Kwalimwa", { on: "8" }), P(25, "Charles Ashihundu", { start: true, player: "p25" }), P(41, "Josephat Otieno", { start: true, gk: true }), P(42, "Mathias Gularire", { start: true, captain: true }), P(84, "Arnold Nyakango", { gk: true })], coach: "Richard Wandera" },
  },
  officials: [{ role: "Umpire", name: "Bryn Lowe", country: "Zimbabwe" }, { role: "Umpire", name: "Peter Caulder", country: "South Africa" }, { role: "Video Umpire", name: "Peter Kabaso", country: "Kenya" }, { role: "Reserve Umpire", name: "Siyabonga Martins", country: "Namibia" }, { role: "Technical Officer", name: "New Somebody" }],
};
const game = (x = {}) => ({ number: 20999, team: "men-u21", name: "Kenya under-21 men", event: { id: 1772, name: "Junior Africa Cup 2024", place: "Windhoek, Namibia" }, home: "Egypt", away: "Kenya", date: "2025-04-25", stage: "3rd place", venue: "",
  score: [1, 1], so: [1, 2], live: null, ranking: { points: -50.82, before: 50, after: 64 }, sheet: SHEET, source: "https://tms.fih.ch/matches/20999", ...x });
let go;
const show = () => render(<KenyaGame number="20999" onBack={go.back} onOpenPlayer={go.player} />);
beforeEach(() => { go = { back: vi.fn(), player: vi.fn() }; api.game = () => Promise.resolve(game()); });
const items = (name) => within(screen.getByRole("region", { name })).getAllByRole("listitem").map((x) => x.textContent);

describe("one game of Kenya's", () => {
  it("score, shoot-out, day, ground, and what it did to the world ranking", async () => {
    show();
    expect(await screen.findByLabelText("1 to 1")).toBeInTheDocument();
    expect(screen.getByText("Junior Africa Cup 2024")).toBeInTheDocument();
    expect(screen.getByText("Kenya under-21 men, 3rd place")).toBeInTheDocument();
    expect(screen.getByText("Kenya won 2–1 on a shoot-out")).toBeInTheDocument();
    expect(screen.getByText(/25 Apr 2025/)).toBeInTheDocument();
    expect(screen.getByText("Windhoek, Namibia")).toBeInTheDocument();
    expect(screen.getByText(/World ranking:/)).toHaveTextContent("World ranking: −51 points, down from 50th to 64th");
    expect(screen.getByRole("link", { name: "the page of this game at FIH" })).toHaveAttribute("href", "https://tms.fih.ch/matches/20999");
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    expect(go.back).toHaveBeenCalled();
  });
  it("goals and cards in order, with the score after each goal; a name opens the player", async () => {
    show();
    await screen.findByRole("region", { name: "Goals and cards" });
    expect(items("Goals and cards")).toEqual(["20'Green card: Ahmed Fouda", "0–145'Goal: Charles Ashihundupenalty stroke", "1–150'Goal: Own goal", "60+'Yellow card: Paul Odero"]);
    expect(items("Shoot-out")).toEqual(["1–0Goal: Said Kamal", "1–1Goal: Charles Ashihundu", "1–1Missed: Mohab Hegab", "1–2Goal: Kit Garner"]);
    fireEvent.click(within(screen.getByRole("region", { name: "Goals and cards" })).getByRole("button", { name: "Charles Ashihundu" }));
    expect(go.player).toHaveBeenCalledWith("p25");
  });
  it("Kenya's line-up first, then the other team's", async () => {
    show();
    const card = await screen.findByRole("region", { name: "Line-ups" });
    expect(within(card).getByRole("button", { name: "Kenya" })).toHaveAttribute("aria-pressed", "true");
    expect(within(card).getAllByRole("heading").map((x) => x.textContent)).toEqual(["Started", "Came on", "Did not play"]);
    expect(items("Line-ups")).toEqual(["25Charles AshihunduGoal ", "41Josephat Otienogoalkeeper", "42Mathias Gularirecaptain", "2Hillary Kwalimwa8'", "20Paul OderoYellow card 17'", "84Arnold Nyakangogoalkeeper"]);
    expect(card).toHaveTextContent("Coach: Richard Wandera");
    fireEvent.click(within(card).getByRole("button", { name: "Egypt" }));
    expect(items("Line-ups")).toEqual(["22Ahmed FoudaGreen card ", "1Mohamed Geneidygoalkeeper"]);
    expect(within(card).getAllByRole("heading").map((x) => x.textContent)).toEqual(["Started", "Substitutes"]); // nobody is known to have come on
  });
  it("the umpires, the others in small print", async () => {
    show();
    await screen.findByRole("region", { name: "Umpires" });
    expect(items("Umpires")).toEqual(["Bryn LoweZimbabwe", "Peter CaulderSouth Africa", "Peter KabasoKenya, video umpire"]);
    expect(screen.getByRole("region", { name: "Umpires" })).toHaveTextContent("Reserve umpire: Siyabonga Martins (Namibia). Technical officer: New Somebody.");
  });
  it("without FIH's page it says so, and so does a game to come", async () => {
    api.game = () => Promise.resolve(game({ sheet: null, so: null, ranking: null, aet: true }));
    const { unmount } = show();
    expect(await screen.findByText(/could not be read from FIH just now/)).toBeInTheDocument();
    expect(screen.getByText("After extra time")).toBeInTheDocument();
    unmount();
    api.game = () => Promise.resolve(game({ sheet: null, so: null, ranking: null, score: null, time: "16:00", date: "2027-01-22", venue: "City Park" }));
    show();
    expect(await screen.findByText("The line-ups show here shortly before the start.")).toBeInTheDocument();
    expect(screen.getByText("16:00")).toBeInTheDocument();
    expect(screen.getByText("City Park")).toBeInTheDocument();
  });
  it("live: the score of the moment", async () => {
    api.game = () => Promise.resolve(game({ score: null, so: null, ranking: null, live: { score: [0, 2], status: "3rd Quarter" } }));
    show();
    expect(await screen.findByLabelText("0 to 2")).toBeInTheDocument();
    expect(screen.getByText("Live")).toBeInTheDocument();
  });
  it("no answer, and an answer that is no game", async () => {
    for (const answer of [() => Promise.reject(new Error("x")), () => Promise.resolve({})]) {
      api.game = answer;
      const { unmount } = show();
      expect(await screen.findByText("Could not load the game")).toBeInTheDocument();
      unmount();
    }
  });
  it("one line-up is enough, and none shows nothing", () => {
    const { container, rerender } = render(<Lineups lineups={{ home: SHEET.lineups.home }} home="Egypt" away="Kenya" />);
    expect(screen.getByText("Ahmed Fouda")).toBeInTheDocument();
    rerender(<Lineups lineups={{}} home="Egypt" away="Kenya" />);
    expect(container).toBeEmptyDOMElement();
  });
});
