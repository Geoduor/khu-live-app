import { useState } from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({ getKenya: () => Promise.resolve({ next: null, teams: [] }), peekKenya: () => null, getKenyaTeam: () => api.team(), peekKenyaTeam: () => null, getKenyaGame: () => api.game(), peekKenyaGame: () => null,
  getKenyaUmpires: () => api.umpires(), peekKenyaUmpires: () => null, getKenyaClubs: () => api.clubs(), peekKenyaClubs: () => null, apiLink: (p) => p, teamLogoUrl: (u) => u }));
import KenyaView from "./KenyaView";

const at = (name, place, start, did) => ({ name, place, start, end: start, did });
const UMPIRES = { panel: "2026-12-24", source: "https://tms.fih.ch/countries/104", people: [
  { id: 11400, name: "Peter Kabaso", panel: "Centre Panel", umpire: true, caps: 40, video: 10, umpired: 66, judge: 0, officer: 0, since: "2015", last: "2026-10-31",
    events: [at("Nations Cup 2026", "Cape Town, South Africa", "2026-06-15", "Umpire of 4 games and video umpire of 2"), at("Commonwealth Games 2022", "Birmingham, England", "2022-07-29", "Umpire of 5 games")] },
  { id: 2, name: "Evason Liyayi", panel: "International Panel", umpire: true, caps: 0, video: 0, umpired: 4, judge: 0, officer: 0, since: "2025", last: "2025-04-25", events: [at("Junior Africa Cup 2024", "Windhoek, Namibia", "2025-04-18", "Umpire of 4 games")] },
  { id: 3, name: "Caren Ouma", umpire: true, caps: 23, video: 0, umpired: 23, judge: 0, officer: 0, since: "2013", last: "2016-02-20", events: [at("Olympic Qualifier 2016", "Delhi, India", "2016-02-20", "Umpire of 3 games")] },
  { id: 4, name: "Ester Adolwa", umpire: false, caps: 0, video: 0, umpired: 0, judge: 50, officer: 12, since: "2013", last: "2026-06-15", events: [at("Nations Cup 2026", "Cape Town, South Africa", "2026-06-15", "Judge at 8 games")] }] };
const club = (name, gold, silver, bronze, x = {}) => ({ club: name, gold, silver, bronze, titles: [], before: [], ...x });
const CLUBS = { name: "Africa Cup for Club Champions", next: "The next one is in January 2027.", unknown: "", sources: [{ name: "FIH", url: "https://www.fih.hockey/x" }], sides: {
  women: { medals: [club("Blazers Hockey Club", 10, 4, 1, { before: ["Telkom", "Post & Telecomm"], url: "https://k/blazers", league: "PLW" }), club("Lakers Hockey Club", 1, 0, 0)],
    editions: [{ when: "January 2026", place: "Harare, Zimbabwe", clubs: [{ pos: 1, club: "Lakers Hockey Club", note: "2–0 on a shoot-out" }] }, { when: "January 2018", place: "Accra, Ghana", clubs: [{ pos: 2, club: "Blazers Hockey Club", as: "Telkom", url: "https://k/blazers", league: "PLW" }] }] },
  men: { medals: [club("Kenya Armed Forces", 1, 0, 3)], editions: [{ when: "2011", place: "", clubs: [{ pos: 4, club: "Kenya Police" }] }] } } };
const TEAM = { team: "men", name: "Kenya men", short: "Men", next: null, events: [], finishes: [], kinds: [] };
const GAME = { number: 20999, team: "men", name: "Kenya men", event: { id: 1772, name: "Junior Africa Cup 2024", place: "Windhoek" }, home: "Egypt", away: "Kenya", date: "2025-04-25", stage: "Final", venue: "", score: [1, 1], so: null, live: null, ranking: null,
  sheet: { events: [], kicks: [], lineups: null, officials: [{ role: "Umpire", name: "Bryn Lowe", country: "Zimbabwe", id: 7 }, { role: "Video Umpire", name: "Peter Kabaso", country: "Kenya", id: 11400 }, { role: "Judge", name: "Ester Adolwa", country: "Kenya", id: 4 }] } };

let place;
const openTeam = vi.fn();
/** The page inside something that keeps the place, as App does. */
function Kept({ start }) {
  const [at, setAt] = useState(start);
  place = at;
  return <KenyaView place={at} onPlace={setAt} onOpenTeam={openTeam} onOpenPlayer={() => {}} onOpenTournament={() => {}} />;
}
const show = (start) => render(<Kept start={start} />);
const tap = (name) => fireEvent.click(screen.getByRole("button", { name }));
const items = (name) => within(screen.getByRole("region", { name })).getAllByRole("listitem").map((x) => x.textContent);
beforeEach(() => { openTeam.mockClear(); window.scrollTo = () => {}; api.umpires = () => Promise.resolve(UMPIRES); api.clubs = () => Promise.resolve(CLUBS); api.team = () => Promise.resolve(TEAM); api.game = () => Promise.resolve(GAME); });

describe("Kenyan umpires abroad", () => {
  it("FIH's list with internationals, the other umpires, and the judges", async () => {
    show({ view: "umpires" });
    await screen.findByRole("heading", { name: /Umpires abroad/ });
    expect(items("On FIH's list of umpires")).toEqual(["Peter KabasoCentre Panel, since 201540internationals", "Evason LiyayiInternational Panel, since 20254games, juniors or 5s"]);
    expect(items("Other umpires")).toEqual(["Caren OumaLast at the Olympic Qualifier 201623internationals"]);
    expect(items("Judges, managers and other officials")).toEqual(["Ester AdolwaLast at the Nations Cup 20261tournament"]);
    expect(screen.getByText(/list of active umpires of 24 December 2026/)).toBeInTheDocument();
  });
  it("a name opens what they did, and Back returns to the list", async () => {
    show({ view: "umpires" });
    await screen.findByText("Peter Kabaso");
    tap(/Peter Kabaso/);
    expect(place).toEqual({ cat: null, tid: "11400", view: "umpires" });
    expect(screen.getByText("Umpire on FIH's Centre Panel")).toBeInTheDocument();
    expect([...document.querySelectorAll(".tn-facts > div")].map((x) => x.textContent)).toEqual(["Internationals40", "Other games26", "Tournaments2"]);
    expect(screen.getByText(/Also the video umpire of 10 games\.$/)).toBeInTheDocument();
    expect(items("Tournaments")).toEqual(["Nations Cup 2026Cape Town, South Africa, June 2026Umpire of 4 games and video umpire of 2", "Commonwealth Games 2022Birmingham, England, July 2022Umpire of 5 games"]);
    tap("← Back");
    expect(place).toEqual({ cat: null, tid: null, view: "umpires" });
    tap("← Back");
    expect(place).toEqual({ cat: null, tid: null, view: null });
  });
  it("somebody who is not on it, and no connection", async () => {
    const { unmount } = show({ view: "umpires", tid: "999" });
    expect(await screen.findByRole("heading", { name: /Umpires abroad/ })).toBeInTheDocument();
    unmount();
    api.umpires = () => Promise.reject(new Error("offline"));
    show({ view: "umpires" });
    expect(await screen.findByText("Could not load the umpires")).toBeInTheDocument();
  });
  it("on a game, the Kenyans among the officials open their own page; Back returns to the game", async () => {
    show({ cat: "men", tid: "1772", game: "20999" });
    await screen.findByText("Bryn Lowe");
    expect(screen.queryByRole("button", { name: /Bryn Lowe/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Ester Adolwa" })).toBeInTheDocument();
    tap(/Peter Kabaso/);
    expect(place).toEqual({ cat: null, tid: "11400", view: "umpires" });
    await screen.findByText("Commonwealth Games 2022");
    tap("← Back");
    expect(place).toEqual({ cat: "men", tid: "1772", game: "20999", view: null });
  });
});

describe("Kenyan clubs in Africa", () => {
  it("medals by club and every edition, women and men; a club opens its page", async () => {
    show({ cat: "women", view: "clubs" });
    await screen.findByRole("heading", { name: "Kenyan clubs in Africa" });
    expect([...document.querySelectorAll(".tn-facts > div")].map((x) => x.textContent)).toEqual(["Gold12", "Silver4", "Bronze4"]);
    expect(items("Medals")).toEqual([expect.stringMatching(/Blazers Hockey ClubBefore as Post & Telecomm and Telkomgold 10silver 4bronze 1$/), expect.stringMatching(/Lakers Hockey Clubgold 1silver 0bronze 0$/)]);
    expect(items("Year by year")).toEqual([expect.stringMatching(/Lakers Hockey ClubJanuary 2026, Harare, Zimbabwe2–0 on a shoot-out1st$/), expect.stringMatching(/Telkom, now Blazers Hockey ClubJanuary 2018, Accra, Ghana2nd$/)]);
    expect(screen.getByRole("link", { name: "FIH" })).toHaveAttribute("href", "https://www.fih.hockey/x");
    fireEvent.click(within(screen.getByRole("region", { name: "Medals" })).getByRole("button"));
    expect(openTeam).toHaveBeenCalledWith("https://k/blazers", "Blazers Hockey Club", "PLW");
    tap("Men");
    expect(place).toEqual({ cat: "men", tid: null, view: "clubs" });
    expect(items("Year by year")).toEqual([expect.stringMatching(/Kenya Police20114th$/)]);
  });
  it("opens from a team's page on the same side, and Back returns there", async () => {
    show({ cat: "men", view: null, tid: null });
    await screen.findByText("More from Kenyan hockey");
    tap(/Kenyan clubs in Africa/);
    expect(place).toEqual({ cat: "men", tid: null, view: "clubs" });
    await screen.findByText("Kenya Armed Forces");
    tap("← Back");
    expect(place).toEqual({ cat: "men", tid: null, view: null });
  });
  it("says so when it cannot be loaded", async () => {
    api.clubs = () => Promise.reject(new Error("offline"));
    show({ view: "clubs" });
    expect(await screen.findByText("Could not load the clubs")).toBeInTheDocument();
  });
});
