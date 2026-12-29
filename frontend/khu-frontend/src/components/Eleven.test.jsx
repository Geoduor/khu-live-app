import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  teamLogoUrl: (u) => u && `small:${u}`, fullLogoUrl: (u) => u && `full:${u}`, playerPhotoUrl: (id) => `photo:${id}`,
  peekTeamProfile: () => null, getTeamProfile: (...a) => api.team(...a), peekKenyaTeam: () => null, getKenyaTeam: (t) => api.kenya(t),
  peekSearchIndex: () => null, getSearchIndex: () => Promise.resolve(api.index),
}));
const drawn = vi.hoisted(() => ({ calls: [], shared: vi.fn(() => Promise.resolve("shared")) }));
vi.mock("../utils/poster", async (real) => ({ ...(await real()), poster: (o) => { drawn.calls.push(o); return Promise.resolve(new Blob(["x"], { type: "image/png" })); } }));
vi.mock("../utils/shareCard", async (real) => ({ ...(await real()), sharePictures: drawn.shared }));
import Eleven from "./Eleven";

const squad = Array.from({ length: 10 }, (_, i) => ({ player_id: `p${i}`, player_name: `Now ${"ABCDEFGHIJ"[i]}`, jersey: i + 1, has_photo: i === 1 }));
beforeEach(() => {
  localStorage.clear(); drawn.calls.length = 0; drawn.shared.mockClear();
  URL.createObjectURL = () => "blob:1"; URL.revokeObjectURL = () => {}; window.scrollTo = () => {};
  api.team = vi.fn(() => Promise.resolve({ team_name: "Otters", league_short: "PLM", logo_url: "otters.png", squad, squad_before: [{ player_id: "old", player_name: "Before Me", season: "2024" }], upcoming_fixtures: [{ opponent: "Herons", date: "16-01-2027 10:00" }] }));
  api.kenya = vi.fn(() => Promise.resolve({ team: "women", name: "Kenya women", events: [{ name: "Africa Cup 2025", squad: [{ no: 5, name: "Field One", player: "f1" }, { no: 1, name: "Keeper One", gk: true }] }, { name: "Older", squad: [{ no: 9, name: "Field One", player: "f1" }] }, { name: "Fives", five: true, squad: [{ name: "Five Only" }] }] }));
  api.index = { clubs: [{ name: "Otters", league: "PLM", logo: "otters.png" }, { name: "Kites", league: "PLM", logo: "kites.png" }, { name: "Swans", league: "PLW", logo: "swans.png" }], players: [["k1", "Kim Kite", "Kites", "2026", 0], ["s1", "Kim Swan", "Swans", "2026", 0], ["f1", "Field One", "Swans", "2026", 0]] };
});
const page = (o = { url: "u", name: "Otters", league: "PLM" }) => render(<Eleven onBack={() => {}} {...o} />);
const places = () => screen.getAllByRole("button", { name: /Choose a player$|Change$/ });
const choose = async (place, name) => { fireEvent.click(places()[place]); fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name })); };
const type = (text) => fireEvent.change(within(screen.getByRole("dialog")).getByRole("searchbox"), { target: { value: text } });

describe("pick your eleven", () => {
  it("offers the club's players, this season's first, and fills the place that was tapped", async () => {
    page();
    fireEvent.click(await screen.findByRole("button", { name: "Goalkeeper. Choose a player" }));
    const sheet = screen.getByRole("dialog", { name: "Goalkeeper" });
    expect(within(sheet).getAllByRole("heading").map((h) => h.textContent)).toEqual(["Goalkeeper", "This season", "Earlier seasons"]);
    fireEvent.click(within(sheet).getByRole("button", { name: /Now C/ }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("button", { name: "Goalkeeper: Now C. Change" })).toHaveTextContent("3");
    expect(screen.getByRole("button", { name: "10 more players to choose" })).toBeDisabled();
  });
  it("finds players of other clubs by name, of the same half of hockey, and takes a name nobody has listed", async () => {
    page();
    await screen.findByRole("button", { name: "Goalkeeper. Choose a player" });
    fireEvent.click(places()[1]);
    type("kim");
    const sheet = screen.getByRole("dialog");
    await within(sheet).findByRole("button", { name: /Kim Kite/ });
    expect(within(sheet).queryByRole("button", { name: /Kim Swan/ })).toBeNull();
    type("  mary   wanjiku ");
    fireEvent.click(within(sheet).getByRole("button", { name: /Use .mary wanjiku./ }));
    expect(screen.getByRole("button", { name: "Defender: mary wanjiku. Change" })).toBeInTheDocument();
  });
  it("makes the picture once eleven are chosen, and shares it with the way to pick another", async () => {
    page();
    await screen.findByRole("button", { name: "Goalkeeper. Choose a player" });
    for (let i = 0; i < 10; i += 1) await choose(i, new RegExp(`Now ${"ABCDEFGHIJ"[i]}`));
    fireEvent.click(places()[10]); type("kim kite"); fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /Kim Kite/ }));
    fireEvent.click(places()[4]); fireEvent.click(screen.getByRole("button", { name: "Captain" })); fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getByRole("button", { name: "Make the picture" }));
    fireEvent.click(await screen.findByRole("button", { name: "Share the picture" }));
    expect(drawn.calls[0].alt).toBe("My eleven, Otters, 4-3-3: Now A, Now B, Now C, Now D, Now E (captain), Now F, Now G, Now H, Now I, Now J, Kim Kite.");
    expect(drawn.calls[0].logos).toEqual({ "": ["full:otters.png", "small:otters.png"], p1: "photo:p1", k1: "small:kites.png" }); // a photo, and the crest of another club
    await waitFor(() => expect(drawn.shared).toHaveBeenCalled());
    expect(drawn.shared.mock.calls[0][1]).toBe("My eleven: Otters\nPick yours: https://khulive.co.ke/#/?o=eleven&n=Otters&l=PLM");
    const title = screen.getByRole("combobox", { name: "Title" });
    fireEvent.change(title, { target: { value: [...title.options].find((o) => /^Starting eleven v Herons, Sat 16 Jan/.test(o.value)).value } }); // with the year only while it is another one
    await waitFor(() => expect(drawn.calls.at(-1).alt).toMatch(/^Starting eleven, Otters/));
  });
  it("comes back with the team this phone kept, and undoes a new start", async () => {
    const first = page();
    await screen.findByRole("button", { name: "Goalkeeper. Choose a player" });
    await choose(0, /Now A/);
    first.unmount(); page();
    expect(await screen.findByRole("button", { name: "Goalkeeper: Now A. Change" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start again" }));
    expect(screen.getByRole("button", { name: "Goalkeeper. Choose a player" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Bring my team back" }));
    expect(screen.getByRole("button", { name: "Goalkeeper: Now A. Change" })).toBeInTheDocument();
  });
  it("picks Kenya's from her squads, each player once with the club, keepers first in goal, without the five-a-side squads", async () => {
    page({ side: "women" });
    fireEvent.click(await screen.findByRole("button", { name: "Goalkeeper. Choose a player" }));
    await within(screen.getByRole("dialog")).findByText("Swans");
    expect(within(screen.getByRole("dialog")).getAllByRole("listitem").map((x) => x.querySelector(".st-who").textContent)).toEqual(["Keeper OneAfrica Cup 2025", "Field OneSwans"]);
  });
  it("closes the list with Escape and by a tap beside it", async () => {
    page();
    fireEvent.click(await screen.findByRole("button", { name: "Goalkeeper. Choose a player" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(places()[2]);
    fireEvent.click(screen.getByRole("dialog").parentElement);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
