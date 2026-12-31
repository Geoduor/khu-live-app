// The REAL agent.html and admin.html with a fake server: what happens when somebody else has been at work meanwhile.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const PUB = (f) => readFileSync(resolve(process.cwd(), "public", f), "utf8");
const settle = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 0)); };
const $ = (id) => document.getElementById(id);
const game = { match_id: "c-m1", tournament_id: "c", stage: "Men – Pool A", home_team: "Kenya", away_team: "Uganda", home_score: null, away_score: null, state: "NS", date: "2026-12-30 10:00" };
let sent, answer;

async function open(page, tab) {
  sessionStorage.clear();
  const who = page === "agent" ? "agent" : "admin";
  sessionStorage.setItem(`khu_${who}_token`, "tok"); sessionStorage.setItem(`khu_${who}_tab`, tab);
  const doc = new DOMParser().parseFromString(PUB(`${page}.html`), "text/html");
  document.body.innerHTML = doc.body.innerHTML;
  const inline = [...doc.querySelectorAll("script:not([src])")].map((s) => s.textContent).join("\n;\n");
  const names = [...inline.matchAll(/^\s{2}(?:async\s+)?function\s+([A-Za-z0-9_]+)/gm)].map((m) => m[1]);
  // eslint-disable-next-line no-new-func
  new Function(inline + "\n;" + names.map((n) => `window.${n} = ${n};`).join(""))();
  await settle();
}
beforeEach(() => {
  sent = []; answer = {};
  window.scrollTo = () => {};
  window.KHU_EDGE = { apiBase: "https://api.test" };
  window.khuTurnstile = () => ({ on: false, token: () => "", reset() {} });
  window.khuGroundLinks = { show: vi.fn() }; window.khuPlayoffs = { show: vi.fn() };
  window.confirm = vi.fn(() => true);
  // eslint-disable-next-line no-new-func
  new Function(PUB("scorer-entry.js"))();
  global.fetch = vi.fn(async (url, opts = {}) => {
    const path = new URL(url).pathname, reply = (status, body) => ({ ok: status < 400, status, json: async () => body });
    if (opts.method && opts.method !== "GET") sent.push([path, opts.body ? JSON.parse(opts.body) : null]);
    const own = answer[path] && answer[path](opts);
    if (own) return reply(...own);
    if (path === "/api/teams/all") return reply(200, { teams: ["Butali Warriors", "Sailors"].map((name) => ({ name, league_short: "PLM" })) });
    if (path === "/api/tournaments") return reply(200, { tournaments: [{ id: "c", name: "Cup", status: "ongoing", matches_total: 1 }] });
    if (path === "/api/tournaments/c") return reply(200, { tournament: { id: "c", name: "Cup" }, stages: ["Men – Pool A"], rosters: { Men: ["Kenya", "Uganda"] }, matches: [game, { ...game, match_id: "c-m2" }] });
    if (path === "/api/admin/matches/search") return reply(200, { matches: [{ match_key: "k1", home_team: "First Hockey Club", away_team: "B", league_short: "PLM", date: "2026-12-31" }] });
    return reply(200, { results: [], fixtures: [], players: [], agents: [], message: "Saved." });
  });
});
const fill = async () => {
  await settle();
  Object.entries({ homeTeam: "Butali Warriors", awayTeam: "Sailors", homeScore: "2", awayScore: "1", matchDate: "2026-12-20" }).forEach(([id, v]) => { $(id).value = v; });
};

describe.each([["agent", "league"], ["admin", "results"]])("%s page: a result", (page, tab) => {
  it("a walkover is 5–0 and locked, and keeps the scorers", async () => {
    await open(page, tab); await fill();
    $("homeTeam").dispatchEvent(new Event("change")); await settle();
    window.addScorerRow(); document.querySelector("#scorersList .scorer-name").value = "Somebody";
    const pick = (v) => { $("walkover").value = v; $("walkover").dispatchEvent(new Event("change", { bubbles: true })); };
    pick("away");
    expect([$("homeScore").value, $("awayScore").value, $("homeScore").readOnly]).toEqual(["0", "5", true]);
    expect($("walkover").options[1].textContent).toBe("Walkover, Butali Warriors wins 5–0");
    pick("");
    expect([$("homeScore").value, $("homeScore").readOnly]).toEqual(["", false]);
    pick("home"); await window.submitResult();
    expect(sent.at(-1)[1]).toMatchObject({ home_score: 5, away_score: 0, walkover: "home", scorers: [{ team: "home", player_name: "Somebody" }], cards: [] });
    expect([$("walkover").value, $("homeScore").readOnly, $("homeScore").value]).toEqual(["", false, ""]);
  });
  it("somebody has entered the game already: it asks, and a yes replaces it", async () => {
    let n = 0;
    answer["/api/admin/results/add"] = () => (n++ ? [200, { table_updated: true, table_note: "" }] : [409, { detail: "Jo has entered 3-1 for this game." }]);
    await open(page, tab); await fill();
    window.submitResult(); await settle();
    expect(window.confirm.mock.calls.some(([t]) => t.includes("Jo has entered 3-1"))).toBe(true);
    const bodies = sent.filter(([p]) => p.endsWith("results/add")).map(([, b]) => b);
    expect(bodies.map((b) => b.replace)).toEqual([false, true]);
    expect(bodies[0].date).toBe("2026-12-20"); // no made-up midnight
    expect([$("addMsg").className, $("homeScore").value]).toEqual(["msg success", ""]);
  });
  it("a no leaves everything as it was, also what is typed", async () => {
    answer["/api/admin/results/add"] = () => [409, { detail: "Jo has entered 3-1 for this game." }];
    window.confirm = vi.fn((t) => !t.includes("Jo has"));
    await open(page, tab); await fill();
    window.submitResult(); await settle();
    expect(sent.filter(([p]) => p.endsWith("results/add"))).toHaveLength(1);
    expect([$("addMsg").className, $("homeScore").value, $("submitBtn").disabled]).toEqual(["msg error", "2", false]);
  });
});

describe("agent page", () => {
  it("an ended login leads back to the login form in every section, and says so", async () => {
    await open("agent", "notices");
    answer["/api/admin/players/profile"] = () => [401, { detail: "no" }];
    window.showTab("players");
    $("ppTeam").value = "Sailors"; $("ppName").value = "Someone";
    window.ppSave(); await settle();
    expect([$("loginScreen").style.display, $("mainScreen").style.display]).toEqual(["block", "none"]);
    expect($("loginMsg").textContent).toMatch(/login has ended/);
  });
  it("a list of faults from the server is a sentence", async () => {
    await open("agent", "league"); await fill();
    answer["/api/admin/results/add"] = () => [422, { detail: [{ loc: ["body", "home_score"], msg: "too big" }] }];
    window.submitResult(); await settle();
    expect($("addMsg").textContent).toContain("home score (too big)");
  });
  it("a notice: success stays green for a club called First, and another search lets the game go", async () => {
    await open("agent", "notices");
    $("msPick").value = "0"; window.msPickChange(); window.msSave(); await settle();
    expect($("msMsg").className).toBe("msg success");
    expect($("msPick").options[1].textContent).toContain("(postponed)");
    window.msSearch(); await settle();
    sent = []; window.msSave(); await settle();
    expect([sent, $("msForm").style.display]).toEqual([[], "none"]);
  });
  it("saving one tournament score keeps the others that are typed, and says what the page had seen", async () => {
    await open("agent", "tour");
    const box = (i) => document.querySelectorAll("#trList .game")[i].querySelectorAll("input.score");
    [[0, "2"], [1, "1"]].forEach(([k, v]) => { [0, 1].forEach((g) => { box(g)[k].value = v; box(g)[k].dispatchEvent(new Event("input", { bubbles: true })); }); });
    document.querySelector("#trList .game .save").click(); await settle();
    expect(sent[0][1].seen).toEqual([null, null, null, null]);
    expect([box(1)[0].value, box(1)[1].value]).toEqual(["2", "1"]);
  });
  it("a live link that was just made stays when the scorer comes back from sending it", async () => {
    await open("agent", "ground");
    const n = window.khuGroundLinks.show.mock.calls.length;
    const at = vi.spyOn(Date, "now"), t = Date.now(), look = (s) => { Object.defineProperty(document, "visibilityState", { value: s, configurable: true }); document.dispatchEvent(new Event("visibilitychange")); };
    at.mockReturnValue(t); look("hidden"); at.mockReturnValue(t + 120000); look("visible"); at.mockRestore();
    expect(window.khuGroundLinks.show.mock.calls.length).toBe(n);
  });
});
