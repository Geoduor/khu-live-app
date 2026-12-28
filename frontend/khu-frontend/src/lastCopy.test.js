import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

const answers = {};
vi.mock("axios", () => ({ default: { create: () => ({
  get: (path, cfg) => {
    const key = path + (cfg?.params ? JSON.stringify(cfg.params) : "");
    const a = answers[key] ?? answers[path];
    return a instanceof Error ? Promise.reject(a) : Promise.resolve({ data: a });
  },
  post: () => Promise.resolve({ data: {} }),
}) } }));

describe("last good answer", () => {
  let api;
  beforeEach(async () => {
    localStorage.clear();
    vi.resetModules();
    api = await import("./api");
  });

  it("keeps an answer and shows it next time, even after a reload", async () => {
    answers["/api/fixtures"] = { fixtures: [{ home_team: "A" }] };
    expect(api.peekFixtures()).toBeNull();
    await api.getFixtures();
    vi.resetModules();
    const fresh = await import("./api");
    expect(fresh.peekFixtures()).toEqual({ fixtures: [{ home_team: "A" }] });
  });

  it("never keeps an error as the last good answer", async () => {
    answers["/api/results"] = { error: "KHU is down", results: [] };
    await api.getResults();
    expect(api.peekResults()).toBeNull();
  });

  it("keeps a finished match, never one still being played", async () => {
    answers['/api/match{"url":"u1"}'] = { home_score: 2, away_score: 1, is_live: false };
    answers['/api/match{"url":"u2"}'] = { home_score: 1, away_score: 1, is_live: true };
    await api.getMatchDetail("u1"); await api.getMatchDetail("u2");
    expect(api.peekMatchDetail("u1")).toEqual({ home_score: 2, away_score: 1, is_live: false });
    expect(api.peekMatchDetail("u2")).toBeNull();
  });

  it("a team page is kept per team, whatever order the details come in", async () => {
    answers["/api/team"] = { team_name: "Butali Warriors" };
    await api.getTeamProfile("https://k/t", "Butali Warriors", "");
    expect(api.peekTeamProfile("https://k/t", "Butali Warriors")).toEqual({ team_name: "Butali Warriors" });
    expect(api.peekTeamProfile("https://k/other", "Kabras")).toBeNull();
  });

  it("keeps only the 40 most recent pages on the phone", async () => {
    for (let i = 0; i < 45; i++) { answers[`/api/seasons/s${i}`] = { i }; await api.getSeason(`s${i}`); }
    const kept = Object.keys(localStorage).filter((k) => k.startsWith("khu_last:"));
    expect(kept.length).toBe(40);
    expect(localStorage.getItem("khu_last:/api/seasons/s0")).toBeNull();
    expect(localStorage.getItem("khu_last:/api/seasons/s44")).not.toBeNull();
  });

  it("a phone with storage switched off still works", async () => {
    const set = Storage.prototype.setItem;
    Storage.prototype.setItem = () => { throw new Error("QuotaExceeded"); };
    answers["/api/leagues"] = { leagues: [{ key: "plm" }] };
    await expect(api.getLeagues()).resolves.toEqual({ leagues: [{ key: "plm" }] });
    expect(api.peekLeagues()).toEqual({ leagues: [{ key: "plm" }] }); // still remembered for this visit
    Storage.prototype.setItem = set;
  });

  it("an old copy (over two weeks) is not shown", async () => {
    localStorage.setItem("khu_last:/api/fixtures", JSON.stringify({ at: Date.now() - 15 * 24 * 3600 * 1000, data: { fixtures: [] } }));
    expect(api.peekFixtures()).toBeNull();
  });

  // The page itself can carry the scores (home/page.jsx writes them into <script id="first-data">).
  const inThePage = (at, extra = {}) => {
    document.body.innerHTML = '<script type="application/json" id="first-data"></script>';
    document.getElementById("first-data").textContent = JSON.stringify({ at, data: { "/api/results": { results: [{ home_team: "In the page" }], partial: true } }, leaders: { plm: { team: "Leader" } }, ...extra });
  };
  afterEach(() => { document.body.innerHTML = ""; });

  it("a first visit opens with the scores that came in the page, and does not save the short list", () => {
    inThePage(Date.now());
    expect(api.peekResults().results[0].home_team).toBe("In the page");
    expect(api.peekLeaders()).toEqual({ plm: { team: "Leader" } });
    expect(localStorage.getItem("khu_last:/api/results")).toBeNull();
    expect(api.peekAllStandings()).toBeNull(); // leaders are not full tables
  });

  it("uses whichever is newer, the phone's copy or the page's", async () => {
    const saved = (ago) => localStorage.setItem("khu_last:/api/results", JSON.stringify({ at: Date.now() - ago, data: { results: [{ home_team: "Saved" }] } }));
    inThePage(Date.now() - 3600e3);
    saved(60e3);
    expect(api.peekResults().results[0].home_team).toBe("Saved");
    vi.resetModules();
    saved(5 * 3600e3);
    expect((await import("./api")).peekResults().results[0].home_team).toBe("In the page");
  });

  it("the full answer replaces the short list from the page", async () => {
    inThePage(Date.now());
    api.peekResults();
    answers["/api/results"] = { results: [{ home_team: "Full" }] };
    await api.getResults();
    expect(api.peekResults().results[0].home_team).toBe("Full");
  });

  it("leaders come from saved tables when those are newer", async () => {
    inThePage(Date.now() - 7200e3);
    answers["/api/standings/all"] = { standings: { plm: { standings: [{ team: "New leader" }, { team: "Second" }] }, slm: { standings: [{ team: "First by name", points: "0" }] } } };
    await api.getAllStandings();
    expect(api.peekLeaders()).toEqual({ plm: { team: "New leader" } }); // and nobody leads a season without a game yet
  });

  it("ignores scores in the page that are weeks old, or damaged", async () => {
    inThePage(Date.now() - 15 * 24 * 3600e3);
    expect(api.peekResults()).toBeNull();
    vi.resetModules();
    document.getElementById("first-data").textContent = "{broken";
    expect((await import("./api")).peekResults()).toBeNull();
  });
});
