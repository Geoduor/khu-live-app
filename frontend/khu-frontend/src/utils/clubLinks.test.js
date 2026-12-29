// Loads public/club-links.js ("Clubs" on the admin page) and checks it against a pretended server.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const SRC = readFileSync(resolve(process.cwd(), "public/club-links.js"), "utf8");
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 0)); };
const C = (id, name, o) => ({ id, name, league: "Premier League Women", league_short: "PLW", link: false, given: "", seen: "", trusted: false, scores: false, waiting: 0, ...o });
const INFO = { about: "Old", phone: "+254712345678", whatsapp: true };
let asked, state, where, badge;
const button = (name, at = where) => [...at.querySelectorAll("button, a")].find((b) => b.textContent === name);
const group = (name) => where.querySelector(`[role="group"][aria-label="${name}"]`);

beforeEach(async () => {
  asked = [];
  state = { clubs: [C("a", "Lakers", { link: true, given: "2027-01-12T10:00:00", seen: "2027-01-13T09:30:00", waiting: 3 }), C("b", "Blazers"), C("c", "Gorillas", { league: "National League Men — Eastern Zone", league_short: "NLM-EZ" })],
    waiting: [{ club: "a", name: "Lakers", league: "Premier League Women", items: [
      { part: "info", at: "2027-01-13T09:31:00", title: "About the club", was: INFO, now: { about: "<img src=x onerror=alert(1)>", phone: "+254712345678", whatsapp: true, training: [{ days: [1, 3], from: "17:00", to: "19:00", place: "Simba Club" }], join: true, join_text: "All levels", links: { instagram: "https://www.instagram.com/lakers/" } } },
      { part: "numbers", at: "2027-01-13T09:32:00", title: "Numbers and positions", players: [{ name: "Akinyi", was: { jersey: 7, position: "" }, now: { jersey: 9, position: "Forward" } }, { name: "Faith Muthoni", was: null, now: { name: "Faith Muthoni", jersey: null, position: "" } }], captain: "Akinyi" },
      { part: "photo", at: "2027-01-13T09:33:00", title: "Photo of the club" }] }] };
  document.body.innerHTML = '<div id="x"></div><span id="n" hidden></span>';
  where = document.getElementById("x"); badge = document.getElementById("n");
  window.confirm = vi.fn(() => true); window.prompt = vi.fn(() => "Too dark");
  URL.createObjectURL = () => "blob:photo"; localStorage.clear();
  global.fetch = vi.fn(async (url, o) => {
    const u = new URL(url), path = u.pathname.replace("/api/admin/clubs", "") + u.search, body = o.body ? JSON.parse(o.body) : null;
    asked.push([o.method || "GET", path, body, o.headers["x-admin-token"]]);
    if (path.includes("/waiting?")) return { ok: true, blob: async () => "x" };
    if (path === "/link") return { ok: true, json: async () => ({ ...state, token: "secret-token-0123456789", clubs: state.clubs.map((c) => (c.id === body.club ? { ...c, link: true, given: "2027-01-14T10:00:00" } : c)) }) };
    if (path === "/answer") state = { ...state, waiting: state.waiting.map((w) => ({ ...w, items: w.items.filter((i) => i.part !== body.part) })).filter((w) => w.items.length) };
    if (path === "/rights" && body.scores) return { ok: false, json: async () => ({ detail: "No." }) };
    return { ok: true, json: async () => state };
  });
  new Function(SRC)();
  window.khuClubs.show(where, { apiBase: () => "https://api.test", headers: () => ({ "x-admin-token": "t" }), badge });
  await settle();
});

describe("club-links.js (admin page)", () => {
  it("shows what waits, only what is new, and as text", () => {
    const info = group("About the club, Lakers");
    expect([...info.querySelectorAll(".cl-field b")].map((b) => b.textContent)).toEqual(["About", "Training", "Looking for players", "Links"]); // the phone number is as it was
    expect(info.textContent).toContain("<img src=x onerror=alert(1)>"); expect(info.querySelector("img")).toBeNull();
    expect(info.textContent).toContain("Before: Old"); expect(info.textContent).toContain("Tue, Thu · 17:00–19:00 · Simba Club"); expect(info.textContent).toContain("Yes. All levels");
    const n = group("Numbers and positions, Lakers").textContent;
    expect(n).toContain("AkinyiNo. 9, ForwardBefore: No. 7, no position"); expect(n).toContain("Faith MuthoniNew player. no number, no position"); expect(n).toContain("CaptainAkinyi");
    expect(badge.textContent).toBe("3"); expect(badge.hidden).toBe(false);
  });

  it("asks for a photo with the login, never by an address that shows it to anybody", () => {
    expect(asked.find((a) => a[1] === "/a/waiting?part=photo")).toEqual(["GET", "/a/waiting?part=photo", null, "t"]);
    expect(group("Photo of the club, Lakers").querySelector("img").src).toBe("blob:photo");
  });

  it("takes something, or says no with a reason", async () => {
    button("Show it to everybody", group("About the club, Lakers")).click(); await settle();
    expect(asked.at(-1)).toEqual(["POST", "/answer", { club: "a", part: "info", ok: true, why: "" }, "t"]);
    expect(group("About the club, Lakers")).toBeNull(); expect(badge.textContent).toBe("2"); expect(where.textContent).toContain("About the club: everybody sees it now.");
    button("Not this one", group("Photo of the club, Lakers")).click(); await settle();
    expect(asked.at(-1)[2]).toEqual({ club: "a", part: "photo", ok: false, why: "Too dark" });
    window.prompt = vi.fn(() => null); const before = asked.length;
    button("Not this one", group("Numbers and positions, Lakers")).click(); await settle();
    expect(asked.length).toBe(before); // changed the mind
  });

  it("lists the clubs with a link; any other is found by its name or league", async () => {
    expect([...where.querySelectorAll(".cl-club")].map((c) => c.getAttribute("aria-label"))).toEqual(["Lakers"]);
    expect(group("Lakers").textContent).toContain("Link made 12 Jan, 10:00. Last opened 13 Jan, 09:30.");
    const find = where.querySelector("input[type=search]"); find.value = "eastern"; find.dispatchEvent(new Event("input"));
    expect([...where.querySelectorAll(".cl-club")].map((c) => c.getAttribute("aria-label"))).toEqual(["Gorillas"]);
    find.value = "nobody"; find.dispatchEvent(new Event("input")); expect(where.textContent).toContain("No club of that name this season.");
  });

  it("makes a link, with the message for WhatsApp ready, and shows it only now", async () => {
    const find = where.querySelector("input[type=search]"); find.value = "blaz"; find.dispatchEvent(new Event("input"));
    button("Make a link", group("Blazers")).click(); await settle();
    expect(asked.at(-1)).toEqual(["POST", "/link", { club: "b" }, "t"]);
    const text = decodeURIComponent(button("Send on WhatsApp", group("Blazers")).href.split("text=")[1]);
    expect(text).toContain("The page of Blazers on KHU Live"); expect(text).toContain("/#/?o=club&k=secret-token-0123456789"); expect(text).toContain("give it only to people who may change the page");
  });

  it("trust and live scores are switched for one club; a refusal is said", async () => {
    const tick = (n) => group("Lakers").querySelectorAll("input[type=checkbox]")[n].click();
    tick(0); await settle(); expect(asked.at(-1)[2]).toEqual({ club: "a", trusted: true });
    state = { ...state, waiting: [] }; await window.khuClubs.show(where, { apiBase: () => "https://api.test", headers: () => ({ "x-admin-token": "t" }), badge });
    tick(1); await settle(); expect(asked.at(-1)[2]).toEqual({ club: "a", scores: true }); expect(group("Lakers").textContent).toContain("No.");
    button("Take it back", group("Lakers")).click(); await settle(); expect(asked.at(-1)[1]).toBe("/stop"); expect(group("Lakers").textContent).toContain("The link does not work any more.");
  });

  it("says when this browser cannot get alerts", async () => {
    const box = where.querySelector(".cl-alerts input"); expect(box.checked).toBe(false);
    box.click(); await settle(); expect(where.querySelector(".cl-alerts").textContent).toMatch(/cannot get alerts/);
  });
});
