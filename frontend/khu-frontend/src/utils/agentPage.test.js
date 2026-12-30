// Runs the REAL agent.html page with a fake API: its sections, and what a player is saved as.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const PUB = (f) => readFileSync(resolve(process.cwd(), "public", f), "utf8");
const HTML = PUB("agent.html");
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setTimeout(r, 0)); };
const $ = (id) => document.getElementById(id);
let saved;

async function open(tab) {
  sessionStorage.clear();
  sessionStorage.setItem("khu_agent_token", "tok"); sessionStorage.setItem("khu_agent_display_name", "Jo");
  if (tab) sessionStorage.setItem("khu_agent_tab", tab);
  const doc = new DOMParser().parseFromString(HTML, "text/html");
  document.body.innerHTML = doc.body.innerHTML;
  const inline = [...doc.querySelectorAll("script:not([src])")].map((s) => s.textContent).join("\n;\n");
  const names = [...inline.matchAll(/^\s{2}(?:async\s+)?function\s+([A-Za-z0-9_]+)/gm)].map((m) => m[1]);
  // eslint-disable-next-line no-new-func
  new Function(inline + "\n;" + names.map((n) => `window.${n} = ${n};`).join(""))();
  await settle();
}
const shown = () => [...document.querySelectorAll(".panel.on")].map((p) => p.id);
const marked = () => [...document.querySelectorAll("[aria-current]")].map((b) => b.textContent.trim());

beforeEach(() => {
  saved = [];
  window.scrollTo = () => {};
  window.KHU_EDGE = { apiBase: "https://api.test" };
  window.khuTurnstile = () => ({ on: false, token: () => "", reset() {} });
  window.khuGroundLinks = { show: vi.fn() };
  // eslint-disable-next-line no-new-func
  new Function(PUB("scorer-entry.js"))();
  global.fetch = vi.fn(async (url, opts = {}) => {
    const path = new URL(url).pathname, ok = (body) => ({ ok: true, status: 200, json: async () => body });
    if (path === "/api/teams/all") return ok({ teams: [{ name: "Butali Warriors", league_short: "PLM" }, { name: "Sailors", league_short: "PLM" }] });
    if (path === "/api/admin/players/list") return ok({ players: url.includes("Butali") ? [{ player_id: "p1", player_name: "Festus Onyango", jersey: 9 }] : [] });
    if (path === "/api/admin/players/profile") { saved.push(JSON.parse(opts.body)); return ok({ message: "Saved.", player_id: "p1" }); }
    if (path === "/api/admin/results/list") return ok({ results: [{ match_key: "k", home_team: "A", away_team: "B", home_score: 2, away_score: 1, league_short: "PLM", date: "2026-12-12" }] });
    return ok({});
  });
});

describe("agent portal: its sections", () => {
  it("opens on the league form, with what was entered before under it", async () => {
    await open();
    expect([shown(), marked()]).toEqual([["panel-league"], ["Results", "League"]]);
    expect($("panel-league").contains($("resultsList"))).toBe(true);
    expect($("resultsList").querySelector("button").getAttribute("aria-label")).toBe("Delete A v B");
    expect($("whoName").textContent).toBe("Jo");
  });
  it("Results leads back to the page looked at last", async () => {
    await open("tour");
    expect(marked()).toEqual(["Results", "Tournament"]);
    window.showTab("ground");
    expect([shown(), marked(), $("kinds").classList.contains("on")]).toEqual([["panel-ground"], ["Live"], false]);
    expect(window.khuGroundLinks.show).toHaveBeenCalled();
  });
  it("a section remembered from the earlier layout does not leave an empty page", async () => {
    await open("mine");
    expect(shown()).toEqual(["panel-league"]);
  });
  it("every league is in the three lists, and every field has a name", async () => {
    await open();
    expect([$("league").options.length, $("ppLeague").options.length, $("msLeague").options.length]).toEqual([8, 8, 9]);
    window.addScorerRow(); window.addCardRow();
    const bare = [...document.querySelectorAll("input, select, textarea")].filter((f) => !f.labels?.length && !f.getAttribute("aria-label")).map((f) => f.id || f.className);
    expect(bare).toEqual([]);
  });
  it("logging in asks the server once, and logging out leads back to the form", async () => {
    await open();
    window.logout();
    expect([$("mainScreen").style.display, $("tabs").style.display, $("loginScreen").style.display]).toEqual(["none", "none", "block"]);
    const api = global.fetch;
    global.fetch = vi.fn((url, o) => (url.endsWith("/api/agent/login") ? Promise.resolve({ ok: true, status: 200, json: async () => ({ token: "new", display_name: "Jo" }) }) : api(url, o)));
    $("username").value = "jo"; $("password").value = "not-a-real-one";
    window.login(); await settle();
    expect(global.fetch.mock.calls.filter(([u]) => u.endsWith("/api/agent/login"))).toHaveLength(1);
    expect([sessionStorage.getItem("khu_agent_token"), $("mainScreen").style.display]).toEqual(["new", "block"]);
    expect($("loginBtn").closest("form").getAttribute("onsubmit")).toBe("login(); return false;");
    expect(HTML).not.toContain("$('password').addEventListener"); // Enter sends the form: a second listener would log in twice
  });
  it("has icons and no emoji", () => {
    expect(HTML).not.toMatch(/[\u2600-\u27BF\u2B00-\u2BFF]|[\u{1F000}-\u{1FFFF}]/u);
    const drawn = [...HTML.matchAll(/id="i-(\w+)"/g)].map((m) => m[1]);
    [...HTML.matchAll(/href="#i-(\w+)"|icon\('(\w+)'\)/g)].forEach((m) => expect(drawn).toContain(m[1] || m[2]));
  });
});

describe("agent portal: players", () => {
  const team = async (name) => { $("ppTeam").value = name; window.ppLoadPlayers(); await settle(); };
  it("the list says who is edited, and New player starts empty, so nobody is renamed by mistake", async () => {
    await open("players");
    await team("Butali Warriors");
    $("ppExisting").value = "0"; window.ppPick();
    expect($("ppName").value).toBe("Festus Onyango");
    window.ppSave(); await settle();
    expect([saved[0].existing_id, $("ppExisting").value]).toEqual(["p1", "0"]);
    $("ppExisting").value = ""; window.ppPick();
    expect([$("ppName").value, $("ppJersey").value]).toEqual(["", ""]);
    $("ppName").value = "Edson Ndombi"; window.ppSave(); await settle();
    expect(saved[1].existing_id).toBe("");
  });
  it("another team: the player chosen before is let go", async () => {
    await open("players");
    await team("Butali Warriors");
    $("ppExisting").value = "0"; window.ppPick();
    await team("Sailors");
    $("ppName").value = "Someone Else"; window.ppSave(); await settle();
    expect(saved[0].existing_id).toBe("");
  });
});
