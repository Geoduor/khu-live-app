// Loads public/ground-links.js ("Live from the ground" on the two staff pages) and checks it against a pretended server.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const SRC = readFileSync(resolve(process.cwd(), "public/ground-links.js"), "utf8");
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 0)); };
const G = (o) => ({ key: "NLM-EZ|gorillas|black tigers|2027-01-24", home_team: "Gorillas", away_team: "Black Tigers", league: "National League Men — Eastern Zone", league_short: "NLM-EZ", date: "2027-01-24 15:00", venue: "Utalii",
  video: "", link: false, until: "", by: "", phase: "", score: null, on: false, changed: "", ...o });
let asked, games, where;
const button = (name) => [...where.querySelectorAll("button, a")].find((b) => b.textContent === name);

beforeEach(async () => {
  asked = []; games = [G()];
  document.body.innerHTML = '<div id="x"></div>';
  where = document.getElementById("x");
  window.confirm = vi.fn(() => true);
  global.fetch = vi.fn(async (url, o) => {
    const path = new URL(url).pathname.replace("/api/admin/ground", ""), body = o.body ? JSON.parse(o.body) : null;
    asked.push([o.method, path, body, o.headers["x-admin-token"]]);
    const ok = (d) => ({ ok: true, json: async () => d });
    if (!path) return ok({ games });
    if (path === "/link") { games = [G({ link: true, by: "Admin", until: "2027-01-25T15:00:00+03:00" })]; return ok({ token: "secret-token-0123456789", game: games[0] }); }
    if (path === "/stop") { games = [G()]; return ok({ game: games[0] }); }
    if (/evil/.test(body.url)) return { ok: false, json: async () => ({ detail: "Paste the address of the video on YouTube or Facebook." }) };
    games = [{ ...games[0], video: body.url }]; return ok({ game: games[0] });
  });
  new Function(SRC)();
  window.khuGroundLinks.show(where, { apiBase: () => "https://api.test", headers: () => ({ "x-admin-token": "t" }) });
  await settle();
});

describe("ground-links.js (staff pages)", () => {
  it("lists the games by day with what they need", () => {
    expect(where.querySelector(".gd-day").textContent).toBe("Sun 24 Jan");
    expect(where.querySelector(".gd-game").textContent).toContain("Gorillas v Black Tigers");
    expect(where.querySelector(".gd-game").textContent).toContain("NLM-EZ · 15:00 · Utalii");
    expect(asked).toEqual([["GET", "", null, "t"]]);
    expect(button("Take it back")).toBeUndefined();
  });

  it("makes a link and has the message for WhatsApp ready", async () => {
    button("Make a link").click(); await settle();
    expect(asked.at(-1)).toEqual(["POST", "/link", { key: G().key }, "t"]);
    const text = decodeURIComponent(button("Send on WhatsApp").href.split("text=")[1]);
    expect(button("Send on WhatsApp").href).toMatch(/^https:\/\/wa\.me\/\?text=/);
    expect(text).toContain("Live score of Gorillas v Black Tigers for KHU Live\nSun 24 Jan, 15:00, Utalii");
    expect(text).toContain(`${window.location.origin}/#/?o=ground&k=secret-token-0123456789`);
    expect(where.textContent).toContain("It works until Mon 25 Jan, 15:00");
    expect(where.textContent).not.toContain("secret-token"); // on a screen others can see, only behind the buttons
  });

  it("a second link asks first, and one can be taken back", async () => {
    button("Make a link").click(); await settle();
    window.confirm.mockReturnValueOnce(false);
    button("New link").click(); await settle();
    expect(asked).toHaveLength(2);
    button("Take it back").click(); await settle();
    expect(asked.at(-1)[1]).toBe("/stop");
    expect(where.textContent).toContain("The link does not work any more.");
    expect(button("Send on WhatsApp")).toBeUndefined();
  });

  it("saves the live video, and says what is wrong with an address", async () => {
    const save = async (url) => { const i = where.querySelector(".gd-video input"); i.value = url; i.dispatchEvent(new Event("input")); where.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true })); await settle(); };
    await save("https://evil.example/x");
    expect(where.querySelector(".gd-said").textContent).toBe("Paste the address of the video on YouTube or Facebook.");
    expect(where.querySelector(".gd-video input").value).toBe("https://evil.example/x"); // still there to put right
    await save(" https://youtu.be/abcdefghijk ");
    expect(asked.at(-1)).toEqual(["POST", "/video", { key: G().key, url: "https://youtu.be/abcdefghijk" }, "t"]);
    expect(where.querySelector(".gd-said").textContent).toContain("Saved.");
  });

  it("a name that is code stays text", async () => {
    games = [G({ home_team: "<img src=x onerror=alert(1)>" })];
    window.khuGroundLinks.show(where, { apiBase: () => "https://api.test", headers: () => ({}) }); await settle();
    expect(where.querySelector("img")).toBeNull();
    expect(where.textContent).toContain("<img src=x");
  });

  it("says how a game stands", async () => {
    const show = async (g) => { games = [g]; window.khuGroundLinks.show(where, { apiBase: () => "https://api.test", headers: () => ({}) }); await settle(); return where.querySelector(".gd-top span")?.textContent; };
    expect(await show(G({ on: true, link: true, phase: "Q3", score: [2, 1] }))).toBe("On now: 2–1, Q3");
    expect(await show(G({ phase: "FT", score: [2, 1] }))).toBe("Full time 2–1");
    expect(await show(G({ phase: "HT", score: [0, 0] }))).toBe("Nothing heard for a while: 0–0, half time");
    expect(await show(G())).toBeUndefined();
  });
});
