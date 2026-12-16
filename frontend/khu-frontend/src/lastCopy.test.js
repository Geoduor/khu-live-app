import { describe, it, expect, vi, beforeEach } from "vitest";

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
});
