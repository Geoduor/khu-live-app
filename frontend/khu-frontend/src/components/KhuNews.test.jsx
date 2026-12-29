import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const K = "https://www.kenyahockeyunion.org";
const P = (id, kind, title, extra = {}) => ({ id, kind, title, date: "2026-12-21", issue: 0, url: `${K}/${id}/`, pdf: "", text: "", image: `${K}/i${id}.jpg`, cover: `${K}/c${id}.jpg`, bytes: 0, ...extra });
const ITEMS = [
  P(1, "magazine", "Eighth in the World", { issue: 15, pdf: `${K}/15.pdf`, bytes: 11300000 }),
  P(2, "news", "Kenyan Clubs Set for Glory", { text: "Kenya's hockey fraternity is rallying support…" }),
  P(3, "magazine", "Hockey Jamii, September 2025", { pdf: `${K}/9.pdf`, bytes: 900000 }),
  P(4, "news", "Masters Delight", { image: "", cover: "" }),
];
const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  getKhuNews: (...a) => api.getKhuNews(...a), peekKhuNews: () => api.kept, teamLogoUrl: (u) => u && `/logo?${u}`, newsPictureUrl: (pic, size) => `/pic/${pic}-${size}`,
  pictureAgain: (img) => api.again.push(img.getAttribute("src")) && false,
}));
import NewsView, { HomeNews } from "./KhuNews";

beforeEach(() => { api.kept = null; api.again = []; api.getKhuNews = vi.fn(() => Promise.resolve({ items: ITEMS })); });
const links = () => screen.getAllByRole("link");

describe("the news page", () => {
  it("opens each post on KHU's website, in a new tab: the PDF if there is one", async () => {
    render(<NewsView onBack={() => {}} />);
    await screen.findByText("Eighth in the World");
    expect(links().map((a) => a.getAttribute("href"))).toEqual([`${K}/15.pdf`, `${K}/2/`, `${K}/9.pdf`, `${K}/4/`]);
    for (const a of links()) expect([a.target, a.rel]).toEqual(["_blank", "noopener noreferrer"]);
  });
  it("says what it is, when it came out and how big the file is", async () => {
    render(<NewsView onBack={() => {}} />);
    expect((await screen.findByText("Eighth in the World")).closest("a").textContent).toBe("Magazine, issue 15Eighth in the World21 Dec 2026 · PDF, 11 MB");
    expect(screen.getByText("Hockey Jamii, September 2025").closest("a").textContent).toBe("MagazineHockey Jamii, September 202521 Dec 2026 · PDF, 0.9 MB");
    expect(screen.getByText("Kenyan Clubs Set for Glory").closest("a").textContent).toBe("NewsKenyan Clubs Set for GloryKenya's hockey fraternity is rallying support…21 Dec 2026");
  });
  it("shows the first picture large, and an icon where there is none or it does not load", async () => {
    const { container } = render(<NewsView onBack={() => {}} />);
    await screen.findByText("Eighth in the World");
    const pics = () => [...container.querySelectorAll(".nw-pic")].map((p) => p.querySelector("img")?.getAttribute("src") || "icon");
    expect(pics()).toEqual([`/logo?${K}/c1.jpg`, `/logo?${K}/i2.jpg`, `/logo?${K}/i3.jpg`, "icon"]);
    fireEvent.error(container.querySelectorAll("img")[1]);
    expect(pics()[1]).toBe("icon");
  });
  it("shows our own small copy of a picture where there is one, and KHU's when that does not load", async () => {
    api.getKhuNews = () => Promise.resolve({ items: ITEMS.map((x) => (x.id < 3 ? { ...x, pic: `${x.id}-0a1b2c3d` } : x)) });
    const { container } = render(<NewsView onBack={() => {}} />);
    await screen.findByText("Eighth in the World");
    const pics = () => [...container.querySelectorAll(".nw-pic")].map((p) => p.querySelector("img")?.getAttribute("src") || "icon");
    expect(pics()).toEqual(["/pic/1-0a1b2c3d-cover", "/pic/2-0a1b2c3d-small", `/logo?${K}/i3.jpg`, "icon"]);
    fireEvent.error(container.querySelectorAll("img")[0]);
    expect(pics()[0]).toBe(`/logo?${K}/c1.jpg`);
    fireEvent.error(container.querySelectorAll("img")[0]);
    expect(pics()[0]).toBe("icon");
    expect(api.again).toEqual(["/pic/1-0a1b2c3d-cover", `/logo?${K}/c1.jpg`]); // each first at the Worker's address
  });
  it("can show only the magazine or only the news", async () => {
    render(<NewsView onBack={() => {}} />);
    await screen.findByText("Eighth in the World");
    fireEvent.click(screen.getByRole("button", { name: "News" }));
    expect(links()).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Magazine" }));
    expect(links().map((a) => a.querySelector("b").textContent)).toEqual(["Eighth in the World", "Hockey Jamii, September 2025"]);
  });
  it("opens with this phone's last copy, also without internet; without one it says so", async () => {
    api.getKhuNews = () => Promise.reject(new Error("offline"));
    const { unmount } = render(<NewsView onBack={() => {}} />);
    await screen.findByText("Could not load the news");
    unmount();
    api.kept = { items: ITEMS };
    render(<NewsView onBack={() => {}} />);
    expect(links()).toHaveLength(4);
  });
});

describe("the home page", () => {
  it("has the two newest posts and opens the rest", async () => {
    const open = vi.fn();
    render(<HomeNews onOpenNews={open} />);
    await screen.findByText("Eighth in the World");
    expect(links()).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "All news" }));
    expect(open).toHaveBeenCalled();
  });
  it("shows nothing while there is no news", async () => {
    api.getKhuNews = vi.fn(() => Promise.resolve({ items: [] }));
    const { container } = render(<HomeNews onOpenNews={() => {}} />);
    await Promise.resolve();
    expect(container.innerHTML).toBe("");
  });
});
