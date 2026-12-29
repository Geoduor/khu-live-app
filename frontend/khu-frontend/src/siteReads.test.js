import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

// What is public comes through this website's own /api/ first, which is near, and from the Worker's address after that.
const net = vi.hoisted(() => ({ asked: [], site: {}, worker: {} }));
vi.mock("axios", () => ({ default: { create: () => ({
  get: (path, cfg = {}) => {
    const via = cfg.baseURL === "" ? "site" : "worker";
    net.asked.push(`${via} ${path}`);
    const a = net[via][path];
    if (a === "silence") return new Promise(() => {});
    return a instanceof Error ? Promise.reject(a) : Promise.resolve({ data: a });
  },
  post: (path) => { net.asked.push(`worker POST ${path}`); return Promise.resolve({ data: {} }); },
}) } }));

const WORKER = "https://edge.test", CREST = "https://www.kenyahockeyunion.org/wp-content/uploads/a.png";
const open = async (edge) => { window.KHU_EDGE = edge; vi.resetModules(); return import("./api"); };
beforeEach(() => { localStorage.clear(); net.asked = []; net.site = {}; net.worker = {}; });
afterEach(() => { delete window.KHU_EDGE; });

describe("public pages through the website", () => {
  let api;
  beforeEach(async () => { api = await open({ apiBase: WORKER, siteReads: true }); });

  it("the first time through the website, the looks after that straight from the Worker", async () => {
    net.site["/api/results"] = { results: ["first"] }; net.worker["/api/results"] = { results: ["later"] };
    expect(await api.getResults()).toEqual({ results: ["first"] });
    expect(await api.getResults()).toEqual({ results: ["later"] });
    expect(net.asked).toEqual(["site /api/results", "worker /api/results"]);
    expect(api.peekResults()).toEqual({ results: ["later"] });
  });
  it("takes the Worker's address when the website's way fails, or answers with a page", async () => {
    net.site["/api/fixtures"] = new Error("404"); net.worker["/api/fixtures"] = { fixtures: [1] };
    expect(await api.getFixtures()).toEqual({ fixtures: [1] });
    net.site["/api/seasons"] = "<!doctype html>"; net.worker["/api/seasons"] = { seasons: [2] };
    expect(await api.getSeasons()).toEqual({ seasons: [2] });
  });
  it("two parts that want the same thing at once share one answer; a failure is asked again", async () => {
    net.site["/api/kenya"] = { teams: [] };
    const [a, b] = await Promise.all([api.getKenya(), api.getKenya()]);
    expect(a).toBe(b);
    expect(net.asked).toEqual(["site /api/kenya"]);
    net.site["/api/news"] = net.worker["/api/news"] = new Error("offline");
    await expect(api.getKhuNews()).rejects.toThrow("offline");
    net.worker["/api/news"] = { items: [] };
    expect(await api.getKhuNews()).toEqual({ items: [] });
  });
  it("does not wait for an answer that never comes: the next look asks again", async () => {
    vi.useFakeTimers();
    try {
      net.site["/api/match"] = "silence"; net.worker["/api/match"] = { home_score: 2 };
      const look = () => api.getMatchDetail("https://www.kenyahockeyunion.org/game/");
      look(); look();
      expect(net.asked).toEqual(["site /api/match"]);
      vi.advanceTimersByTime(15000);
      expect(await look()).toEqual({ home_score: 2 });
      expect(net.asked).toEqual(["site /api/match", "worker /api/match"]);
    } finally { vi.useRealTimers(); }
  });
  it("live scores the same way; the shop, votes, health and scores from the ground never through the website", async () => {
    net.site["/api/live"] = net.worker["/api/live"] = { live: [] };
    await api.getLiveMatches(); await api.getLiveMatches();
    await api.getHealth(); await api.getShopStores(); await api.getGround("k"); await api.sendVote("g", "home", "v"); await api.refreshData();
    expect(net.asked).toEqual(["site /api/live", "worker /api/live", "worker /api/health", "worker /api/shop/stores", "worker /api/ground", "worker POST /api/votes", "worker POST /api/refresh"]);
  });
  it("pictures too, with one more try at the Worker's address", () => {
    const at = `/api/logo?url=${encodeURIComponent(CREST)}`;
    expect([api.teamLogoUrl(CREST), api.ytThumbUrl("abc"), api.newsPictureUrl("7-0a1b2c3d", "small")]).toEqual([at, "/api/yt-thumb/abc.jpg", "/api/news/pic/7-0a1b2c3d-small.webp"]);
    const img = document.createElement("img");
    img.setAttribute("src", at);
    expect([api.pictureAgain(img), img.getAttribute("src"), api.pictureAgain(img), img.getAttribute("src")]).toEqual([true, WORKER + at, false, WORKER + at]);
    expect([api.pictureElsewhere("/khu-crest-small.png"), api.pictureElsewhere("https://other.test/api/logo"), api.pictureElsewhere(undefined)]).toEqual(["", "", ""]);
  });
});

describe("switched off, or on a developer's computer", () => {
  it("everything comes from the one address", async () => {
    const api = await open({ apiBase: WORKER });
    net.worker["/api/results"] = { results: [] };
    await api.getResults();
    expect(net.asked).toEqual(["worker /api/results"]);
    expect(api.teamLogoUrl(CREST)).toBe(`${WORKER}/api/logo?url=${encodeURIComponent(CREST)}`);
    expect(api.pictureElsewhere("/api/logo?url=x")).toBe("");
  });
});
