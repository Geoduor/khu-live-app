import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  getClubDesk: (...a) => api.getClubDesk(...a), sendClub: (...a) => api.sendClub(...a), waitingClubPhoto: async () => "blob:waiting", clubPhotoUrl: (p) => p, playerPhotoUrl: (id) => `/photo/${id}`, teamLogoUrl: (u) => u, API_BASE: "",
}));
vi.mock("../utils/clubDesk", async (real) => ({ ...(await real()), asPhoto: async (f) => { if (f.name === "bad.txt") throw new Error("x"); return "data:image/jpeg;base64,AAAA"; } }));
import { keep, kept, myClubs } from "../utils/clubDesk";
import ClubDesk from "./ClubDesk";
import ClubInfo from "./ClubInfo";

const KEY = "AbCdEfGhIjKlMnOpQrStUv_-";
const DESK = { club: { name: "Lakers Hockey Club", league: "Premier League Women", league_short: "PLW", logo: "", url: "https://k/lakers" }, trusted: false, scores: true, live: { about: "We play in Kisumu.", phone: "+254712345678", whatsapp: true }, photo: "", wait: {}, said: {},
  players: [{ id: "a".repeat(12), name: "Akinyi Odhiambo", jersey: 7, position: "", captain: false, photo: "", own: false }, { id: "b".repeat(12), name: "Beatrice Wanjiru", jersey: 9, position: "Defender", captain: true, photo: "b".repeat(12), own: true }],
  games: [{ key: "g1", home_team: "Lakers Hockey Club", away_team: "Blazers", date: "2027-01-24 15:00", venue: "City Park", taken: false, can: true }] };
const fail = (status, detail) => Object.assign(new Error("x"), status ? { response: { status, data: { detail } } } : {});
let desk, sent;
const show = async (props = {}) => { const go = { onOpenTeam: vi.fn(), onScore: vi.fn(), onBack: vi.fn() }; await act(async () => { render(<ClubDesk token={KEY} {...go} {...props} />); }); return go; };
const press = (name, where = screen) => act(async () => { fireEvent.click(where.getByRole("button", { name })); });
const write = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

beforeEach(() => {
  localStorage.clear(); desk = structuredClone(DESK); sent = [];
  api.getClubDesk = vi.fn(async () => desk);
  api.sendClub = vi.fn(async (key, what, body) => { sent.push([what, body]); if (what === "score") return { token: "score-token" }; desk = { ...desk, wait: { ...desk.wait, [what]: { at: "", is: what === "photo" ? "abc" : body } } }; return desk; });
});

describe("the page a club keeps itself", () => {
  it("opens with the key, remembers the club, and says that somebody looks first", async () => {
    await show();
    expect(api.getClubDesk).toHaveBeenCalledWith(KEY);
    expect(screen.getByRole("heading", { name: "Lakers Hockey Club" })).toBeInTheDocument();
    expect(screen.getByText(/KHU Live looks at what you send/)).toBeInTheDocument();
    expect(myClubs()).toEqual([{ key: KEY, name: "Lakers Hockey Club", url: "https://k/lakers" }]);
    expect(screen.getByLabelText(/^About the club/)).toHaveValue("We play in Kisumu.");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled(); // nothing is new yet
  });

  it("sends the words, and keeps on the phone what is not sent yet", async () => {
    await show();
    write(/^About the club/, "We play in Kisumu and train all year.");
    expect(kept(KEY).draft.about).toBe("We play in Kisumu and train all year.");
    await press("Add training days"); await press("Tuesday"); await press("Sunday"); await press("Monday"); await press("Sunday");
    write("From", "17:00"); write("Ground", "Simba Club");
    fireEvent.click(screen.getByRole("checkbox", { name: /looking for players/ })); write("Who are you looking for?", "Women of all levels");
    await press("Add somebody"); write("Name 1", "Coach Anne"); write("Instagram", "@lakers");
    await press("Send");
    expect(sent[0][0]).toBe("info");
    expect(sent[0][1]).toMatchObject({ about: "We play in Kisumu and train all year.", training: [{ days: [0, 1], from: "17:00", to: "", place: "Simba Club" }], join: true, join_text: "Women of all levels", people: [{ role: "Coach", name: "Coach Anne" }], links: { instagram: "@lakers" }, phone: "+254712345678" });
    expect(screen.getByRole("status")).toHaveTextContent("Sent. It shows on your page once KHU Live has looked at it.");
    expect(screen.getByText("Waiting:").parentElement).toHaveTextContent("Waiting: About the club");
    expect(kept(KEY).draft).toBeUndefined();
  });

  it("says what is wrong, and loses nothing", async () => {
    await show(); write("Phone number", "12"); api.sendClub = vi.fn(async () => { throw fail(422, "That phone number does not look right. Write it like 0712 345 678."); });
    await press("Send");
    expect(screen.getByRole("status")).toHaveTextContent("That phone number does not look right.");
    expect(screen.getByLabelText("Phone number")).toHaveValue("12");
    api.sendClub = vi.fn(async () => { throw fail(); }); await press("Send");
    expect(screen.getByRole("status")).toHaveTextContent("No connection. Nothing was lost");
  });

  it("a photo goes only when everybody in it agrees", async () => {
    const { container } = render(<ClubDesk token={KEY} onOpenTeam={() => {}} onScore={() => {}} onBack={() => {}} />);
    await screen.findByText("No photo yet");
    const file = container.querySelector("input[type=file]");
    await act(async () => { fireEvent.change(file, { target: { files: [new File(["x"], "bad.txt")] } }); });
    expect(screen.getByRole("status")).toHaveTextContent("not a photo");
    await act(async () => { fireEvent.change(file, { target: { files: [new File(["x"], "team.jpg")] } }); });
    expect(screen.getByRole("button", { name: "Send this photo" })).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /a parent agrees too/ })); await press("Send this photo");
    expect(sent).toEqual([["photo", { photo: "data:image/jpeg;base64,AAAA", agreed: true }]]);
    expect(await screen.findByText("Waiting for KHU Live to look at it")).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: "Lakers Hockey Club, team photo" })).toHaveAttribute("src", "blob:waiting");
  });

  it("numbers, positions, the captain and a player KHU does not list go together", async () => {
    await show(); fireEvent.click(screen.getByRole("tab", { name: "Players (2)" }));
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    write("Number of Akinyi Odhiambo", "11"); write("Position of Akinyi Odhiambo", "Forward"); write("Captain", "a".repeat(12));
    await press("Add a player"); write("New player 1", "Faith Muthoni"); write("Number of Faith Muthoni", "21");
    await press("Send");
    expect(sent[0]).toEqual(["numbers", { players: { ["a".repeat(12)]: { jersey: 11, position: "Forward" }, ["b".repeat(12)]: { jersey: 9, position: "Defender" } }, captain: "a".repeat(12), add: [{ name: "Faith Muthoni", jersey: 21, position: "" }] }]);
  });

  it("a player's photo, and taking out a player the club added itself", async () => {
    window.confirm = () => true;
    await show(); fireEvent.click(screen.getByRole("tab", { name: "Players (2)" }));
    await press("Photo of Akinyi Odhiambo"); expect(within(screen.getByRole("dialog")).queryByRole("button", { name: "Not in our club any more" })).toBeNull(); await press("Close");
    await press("Photo of Beatrice Wanjiru"); await press("Take it off"); expect(sent[0]).toEqual(["photo", { player: "b".repeat(12) }]);
    await press("Not in our club any more"); expect(sent[1]).toEqual(["remove", { player: "b".repeat(12) }]);
  });

  it("opens the page for the live score on the day of the game", async () => {
    const go = await show(); fireEvent.click(screen.getByRole("tab", { name: "Games" })); await press("Enter the score live");
    expect(sent[0]).toEqual(["score", { key: "g1" }]); expect(go.onScore).toHaveBeenCalledWith("score-token");
  });

  it("says why something was not taken", async () => {
    desk.said = { photo: "Too dark to see anybody.", info: "" }; await show();
    expect(screen.getByText("Not taken: Photo of the club.").parentElement).toHaveTextContent("Too dark to see anybody.");
    expect(screen.getByText("Not taken: About the club.").parentElement).toHaveTextContent("Please send something else.");
  });

  it("a link that was taken back is forgotten; without a connection it can try again", async () => {
    api.getClubDesk = vi.fn(async () => { throw fail(); }); await show();
    expect(screen.getByText("No connection")).toBeInTheDocument();
    api.getClubDesk = vi.fn(async () => { throw fail(401, "x"); }); keep(KEY, { name: "Lakers" }); await press("Try again");
    await waitFor(() => expect(screen.getByText("This link has ended")).toBeInTheDocument()); expect(myClubs()).toEqual([]);
  });

  it("without a key it opens the only club of this phone, or asks which", async () => {
    keep("k1", { name: "Lakers" }); await show({ token: "" }); expect(api.getClubDesk).toHaveBeenCalledWith("k1");
    document.body.innerHTML = ""; localStorage.clear(); keep("k1", { name: "Lakers" }); keep("k2", { name: "Gorillas" });
    await show({ token: "" }); await press("Gorillas"); expect(api.getClubDesk).toHaveBeenLastCalledWith("k2");
    document.body.innerHTML = ""; localStorage.clear(); await show({ token: "" }); expect(screen.getByText("Open the link you were sent")).toBeInTheDocument();
  });
});

describe("what fans see of it", () => {
  const CLUB = { about: "We play in Kisumu.\nAll are welcome.", founded: 1993, training: [{ days: [1, 3], from: "17:00", to: "19:00", place: "Simba Club", ground: { url: "https://maps/x", sure: true } }], join: true, join_text: "Women of all levels", people: [{ role: "Coach", name: "Anne" }], phone: "+254712345678", whatsapp: true, email: "a@b.ke", links: { instagram: "https://www.instagram.com/lakers/" } };
  it("training with directions, who to ask, and a button to join", () => {
    render(<ClubInfo club={CLUB} name="Lakers" />);
    const box = screen.getByText("About the club").closest("details");
    expect(box).toHaveTextContent("Looking for playersWomen of all levels");
    expect(box).toHaveTextContent("Tue and Thu, 17:00–19:00Simba Club"); expect(box).toHaveTextContent("CoachAnne"); expect(box).toHaveTextContent("Founded1993");
    expect(within(box).getByText("Join the club").getAttribute("href")).toMatch(/^https:\/\/wa\.me\/254712345678\?text=/);
    expect([...box.querySelectorAll(".ci-reach a")].map((a) => [a.textContent, a.getAttribute("href")])).toEqual([["WhatsApp", "https://wa.me/254712345678"], ["Call", "tel:+254712345678"], ["E-mail", "mailto:a@b.ke"], ["Instagram", "https://www.instagram.com/lakers/"]]);
    expect(within(box).getByText("Instagram")).toHaveAttribute("rel", "nofollow noopener noreferrer");
  });
  it("nothing when the club has said nothing, and its first words tell what is inside", () => {
    const { container, rerender } = render(<ClubInfo club={{}} name="Lakers" />);
    expect(container).toBeEmptyDOMElement();
    const line = () => container.querySelector("summary small").textContent;
    rerender(<ClubInfo club={{ ...CLUB, join: false }} name="Lakers" />); expect(line()).toBe("Training: Tue and Thu, 17:00–19:00");
    rerender(<ClubInfo club={{ email: "a@b.ke" }} name="Lakers" />); expect(line()).toBe("How to reach it");
    rerender(<ClubInfo club={{ about: "Hello" }} name="Lakers" />); expect(line()).toBe("In its own words");
  });
});
