// Runs the REAL admin.html page with a fake API: its sections, and that every save goes to the right thing and says how it went.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const PUB = (f) => readFileSync(resolve(process.cwd(), "public", f), "utf8");
const HTML = PUB("admin.html");
const settle = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 0)); };
const $ = (id) => document.getElementById(id);
const set = (values) => Object.entries(values).forEach(([id, v]) => { $(id).value = v; });
let sent, answers;

async function open(tab, login = "tok") {
  sessionStorage.clear();
  if (login) sessionStorage.setItem("khu_admin_token", login);
  if (tab) sessionStorage.setItem("khu_admin_tab", tab);
  const doc = new DOMParser().parseFromString(HTML, "text/html");
  document.body.innerHTML = doc.body.innerHTML;
  const inline = [...doc.querySelectorAll("script:not([src])")].map((s) => s.textContent).join("\n;\n");
  const names = [...inline.matchAll(/^\s{2}(?:async\s+)?function\s+([A-Za-z0-9_]+)/gm)].map((m) => m[1]);
  // eslint-disable-next-line no-new-func
  new Function(inline + "\n;" + names.map((n) => `window.${n} = ${n};`).join(""))();
  await settle();
}
const asked = (path, method = "GET") => sent.filter((r) => r.path === path && r.method === method);
const press = (label) => [...document.querySelectorAll(".admin-panel.active .page.on button")].find((b) => (b.getAttribute("aria-label") || b.textContent) === label).click();
const PLAYERS = [{ player_id: "p1", player_name: "Festus Onyango", jersey: 9 }];
const GAME_OF_FANS = { open: false, season: "2027", new_season: "", leaving: ["Sailors"], missing: "To open, the game needs at least 3 goalkeepers (now 0).", fans: 0, players: { GK: 0, DEF: 0, MID: 1, FWD: 0 },
  clubs: [{ club: "Butali Warriors", league: "PLM", inside: true, players: 1 }, { club: "Sailors", league: "PLM", inside: true, players: 0 }, { club: "Gorillas", league: "SLM", inside: false, players: 0 }] };
const GAME = { match_id: "m1", stage: "Pool A", group_name: "Pool A", home_team: "Kenya", away_team: "Egypt", home_score: 2, away_score: 2, home_so: 4, away_so: 3, state: "FT", date: "2026-10-10 14:30", venue: "City Park" };

beforeEach(() => {
  sent = []; answers = {};
  window.scrollTo = () => {};
  window.confirm = () => true;
  Element.prototype.scrollIntoView = () => {};
  window.KHU_EDGE = { apiBase: "https://api.test" };
  window.khuTurnstile = () => ({ on: false, token: () => "", reset() {} });
  window.khuGroundLinks = { show: vi.fn() }; window.khuPlayoffs = { show: vi.fn() };
  // eslint-disable-next-line no-new-func
  new Function(PUB("scorer-entry.js"))();
  const fixed = {
    "/api/teams/all": { teams: [{ name: "Butali Warriors", league_short: "PLM" }, { name: "Sailors", league_short: "PLM" }] },
    "/api/admin/results/list": { results: [{ match_key: "k/1", home_team: "A", away_team: "B", home_score: 2, away_score: 1, league_short: "PLM", date: "2026-12-12", khu_conflict: { khu_score: "3-1" } }] },
    "/api/admin/fixtures/list": { fixtures: [] },
    "/api/admin/players/list": { players: PLAYERS }, "/api/admin/players/profile": { message: "Saved.", player_id: "p1" },
    "/api/admin/player-stats/list": { players: [{ stat_key: "s", player_name: "Jo", team_name: "Sailors", league_short: "PLM", goals: 7, appearances: 5 }] },
    "/api/tournaments": { tournaments: [{ id: "t", name: "Cup", status: "ongoing", start_date: "2026-10-10", matches_total: 1 }] },
    "/api/tournaments/t": { tournament: { name: "Cup" }, matches: [GAME], rosters: {} },
    "/api/admin/tms-feed/status": { tournaments: { t: { name: "Cup", links: { men: 1958, women: 2001 }, games: 1, at: "2026-12-30T07:00" } } },
    "/api/admin/matches/search": { matches: [{ match_key: "g1", home_team: "A", away_team: "B", league_short: "PLM", date: "2026-12-29" }, { match_key: "g2", home_team: "C", away_team: "D", league_short: "PLM", date: "2026-12-30" }] },
    "/api/admin/matches/status": { message: "Marked." },
    "/api/admin/shop/overview": { stores: [{ store_id: "s1", name: "One" }, { store_id: "s2", name: "Two" }], settlement: [] },
    "/api/admin/shop/stores/s1/products": { products: [{ product_id: "x1", name: "Stick", price: 10, stock: 1, active: true, images: ["i1"] }] },
    "/api/admin/shop/stores/s2/products": { products: [] }, "/api/admin/shop/products": { message: "Saved First aid kit.", product_id: "x1" }, "/api/admin/shop/orders": { orders: [] },
    "/api/admin/agents/list": { agents: [] }, "/api/admin/home-videos": { showing: [], saved: [] }, "/api/admin/news": { items: [] }, "/api/admin/roundups": { roundups: [], auto_publish_hours: 0 },
    "/api/admin/league-seasons": { leagues: [] }, "/api/admin/past-seasons": { known: [], leagues: [], job: {} }, "/api/admin/weather": { on: false, terms: "https://x.test", places: [] }, "/api/admin/analytics/summary": { views_by_page: {}, series: [] },
    "/api/admin/fantasy": GAME_OF_FANS, "/api/admin/fantasy/players": { players: [{ id: "a1", name: "Allan Iningu", jersey: 31, goals: 0, listed: "", now_at: "", n: 4, pos: "MID", price: 100, last: 41, inside: 1 }, { id: "b2", name: "Festus Onyango", jersey: 1, goals: 2, listed: "", now_at: "" }, { id: "c3", name: "Old Hand", jersey: null, goals: 0, listed: "2024", now_at: "Sailors" }] },
    "/api/admin/team-stats/list": { stats: [] }, "/api/admin/match-corrections/list": { corrections: [] }, "/api/admin/table-mode/list": { leagues: [{ league_short: "PLM" }] }, "/api/admin/backup/status": { configured: false }, "/api/admin/sponsors": { sponsors: [] },
  };
  global.fetch = vi.fn(async (url, o = {}) => {
    const path = decodeURIComponent(new URL(url).pathname), method = o.method || "GET";
    sent.push({ path, method, body: o.body && JSON.parse(o.body), query: new URL(url).search });
    const [status, body] = answers[`${method} ${path}`] || [200, fixed[path] || {}];
    return { ok: status < 400, status, json: async () => { if (body === "html") throw new SyntaxError("Unexpected token <"); return body; } };
  });
});

describe("admin page: its sections", () => {
  it("every section opens, shows one page of it, and marks where you are", async () => {
    await open();
    const tabs = [...document.querySelectorAll(".admin-tab")];
    expect(tabs).toHaveLength(14);
    for (const t of tabs) {
      t.click();
      await settle();
      expect(document.querySelectorAll(".admin-panel.active .page.on")).toHaveLength(1);
      expect($("pageHeading").textContent).toBe(t.textContent);
      expect(document.querySelector(".admin-tab[aria-current]") === t).toBe(true);
    }
    expect([...document.querySelectorAll(".admin-panel")].map((p) => p.id.slice(7)).sort()).toEqual(tabs.map((t) => t.dataset.tab).sort());
    expect(document.querySelectorAll(".page")).toHaveLength(30);
  }, 20000);
  it("a section remembered from the earlier layout does not leave an empty page", async () => {
    await open("stats");
    expect($("pageHeading").textContent).toBe("Results");
  });
  it("nothing is asked before the login, and the section is read after it", async () => {
    await open("shop", "");
    expect(sent.filter((r) => r.path.startsWith("/api/admin"))).toEqual([]);
    answers["POST /api/admin/login"] = [200, { admin_token: "new" }];
    set({ adminUsername: "jo", adminPassword: "not-a-real-one" });
    window.login(); await settle();
    expect([$("mainScreen").style.display, asked("/api/admin/shop/overview").length]).toEqual(["block", 1]);
    expect($("loginBtn").closest("form").getAttribute("onsubmit")).toBe("login(); return false;");
  });
  it("every field has a name and every handler exists", async () => {
    await open();
    window.addScorerRow(); window.addCardRow();
    const bare = [...document.querySelectorAll("input:not([type=hidden]), select, textarea")].filter((f) => !f.labels?.length && !f.getAttribute("aria-label")).map((f) => f.id || f.className);
    expect(bare).toEqual([]);
    const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
    expect(ids.filter((id, i) => ids.indexOf(id) !== i)).toEqual([]);
    const called = [...HTML.matchAll(/ on(?:click|change|input|submit)="([^"]+)"/g)].flatMap((m) => [...m[1].matchAll(/([a-zA-Z]+)\(/g)].map((c) => c[1]));
    expect(called.filter((n) => typeof window[n] !== "function")).toEqual([]);
    const script = HTML.slice(HTML.lastIndexOf("<script>"));
    expect([...script.matchAll(/\$\('([A-Za-z]+)'\)/g)].map((m) => m[1]).filter((id) => !$(id) && id !== "wxTerms")).toEqual([]);
  });
  it("has icons and no emoji", () => {
    expect(HTML).not.toMatch(/[\u2600-\u27BF\u2B00-\u2BFF]|[\u{1F000}-\u{1FFFF}]/u);
    const drawn = [...HTML.matchAll(/id="i-(\w+)"/g)].map((m) => m[1]);
    [...HTML.matchAll(/href="#i-(\w+)"|icon\('(\w+)'\)|\['[^']+', '(\w+)', \(\)/g)].forEach((m) => expect(drawn).toContain(m[1] || m[2] || m[3]));
  });
});

describe("admin page: what the server says", () => {
  it("a refusal is never shown as a success, whatever its words", async () => {
    await open("matches");
    set({ msPick: "0" }); window.msPickChange();
    answers["POST /api/admin/matches/status"] = [422, { detail: "Status must be one of: postponed." }];
    window.msSave(); await settle();
    expect([$("msMsg").className, $("msMsg").textContent]).toEqual(["msg error", "Status must be one of: postponed."]);
  });
  it("a success is never shown as a failure, and lists of wrong fields are readable", async () => {
    await open("shop");
    set({ shPrStore: "s1", shPrName: "First aid kit", shPrPrice: "5" });
    window.shSaveProduct(); await settle();
    expect($("shPrMsg").className).toBe("msg success");
    answers["POST /api/admin/shop/products"] = [422, { detail: [{ loc: ["body", "price"], msg: "must be 1 or more" }] }];
    window.shSaveProduct(); await settle();
    expect([$("shPrMsg").className, $("shPrMsg").textContent]).toEqual(["msg error", "Check this: price (must be 1 or more)"]);
  });
  it("an ended login leads to the login form and says so; a page of the host is not shown as an answer", async () => {
    await open("people");
    answers["GET /api/admin/agents/list"] = [502, "html"];
    window.loadAgents(); await settle();
    expect($("agentsList").textContent).toContain("error 502");
    answers["GET /api/admin/agents/list"] = [401, { detail: "Missing or invalid admin token." }];
    window.loadAgents(); await settle();
    expect([$("loginScreen").style.display, $("mainScreen").style.display, $("loginMsg").textContent, sessionStorage.getItem("khu_admin_token")])
      .toEqual(["block", "none", "Your login has ended. Log in again to go on.", null]);
  });
  it("a delete that fails is told, and keys with a slash arrive whole", async () => {
    await open();
    expect($("resultsList").textContent).toContain("KHU has 3-1");
    answers["DELETE /api/admin/results/k/1"] = [404, { detail: "Not there." }];
    press("Delete A v B"); await settle();
    expect(asked("/api/admin/results/k/1", "DELETE")).toHaveLength(1);
    expect([$("toast").className, $("toast").textContent]).toEqual(["show err", "Not there."]);
  });
  it("an agent needs the ten characters the server asks for", async () => {
    await open("people");
    set({ agentUsername: "jo", agentDisplayName: "Jo", agentPassword: "ninechars" });
    window.createAgent(); await settle();
    expect(asked("/api/admin/agents/create", "POST")).toHaveLength(0);
    expect($("agentMsg").textContent).toContain("10 characters");
  });
});

describe("admin page: fantasy hockey", () => {
  const rows = () => [...document.querySelectorAll("#faList .fa-row")];
  const club = async (name) => { set({ faClub: name }); window.faPlayers(); await settle(); };

  it("one tap puts a player in the game at the price the server gives, another takes him out", async () => {
    await open("fantasy"); await club("Butali Warriors");
    expect([...$("faClub").querySelectorAll("optgroup")].map((g) => [...g.children].map((o) => o.textContent))).toEqual([["Butali Warriors: 1 in the game", "Sailors: 0 in the game"], ["Gorillas: 0 in the game"]]);
    expect(rows().map((r) => r.querySelector("b").textContent)).toEqual(["Allan Iningu", "Festus Onyango", "Old Hand"]);
    expect(rows()[0].querySelector(".result-meta").textContent).toBe("number 31, 41 points in 2026");
    expect(rows()[2].closest("details").textContent).toContain("last listed 2024, now at Sailors");
    answers["POST /api/admin/fantasy/players"] = [200, { n: 9, pos: "GK", price: 135, by_hand: 0, last: 69, inside: 1 }];
    press("Festus Onyango: Goalkeeper"); await settle();
    expect(asked("/api/admin/fantasy/players", "POST")[0].body).toEqual({ club: "Butali Warriors", name: "Festus Onyango", id: "b2", n: 0, game: "PLM", pos: "GK" });
    expect([rows()[1].querySelector("[aria-pressed=true]").textContent, rows()[1].querySelector("input").value, $("faClub").selectedOptions[0].textContent]).toEqual(["GK", "13.5", "Butali Warriors: 2 in the game"]);
    answers["POST /api/admin/fantasy/players"] = [200, { n: 9, pos: "GK", price: 135, by_hand: 0, last: 69, inside: 0 }];
    press("Festus Onyango: Goalkeeper"); await settle();
    expect(asked("/api/admin/fantasy/players", "POST")[1].body).toMatchObject({ n: 9, pos: "" });
    expect([rows()[1].querySelector("[aria-pressed=true]"), rows()[1].querySelector("input").disabled]).toEqual([null, true]);
  });

  it("a price of one's own is sent with the place; a refusal leaves the line as it was", async () => {
    await open("fantasy"); await club("Butali Warriors");
    const price = () => rows()[0].querySelector("input");
    answers["POST /api/admin/fantasy/players"] = [422, { detail: "Too dear." }];
    price().value = "25"; price().dispatchEvent(new Event("change")); await settle();
    expect(asked("/api/admin/fantasy/players", "POST")[0].body).toMatchObject({ n: 4, pos: "MID", price: 25 });
    expect([price().value, $("toast").textContent]).toEqual(["10", "Too dear."]);
  });

  it("somebody new needs a name and a place, and comes into the club that is open", async () => {
    await open("fantasy"); await club("Gorillas");
    window.faAdd(); await settle();
    expect([$("faMsg").textContent, asked("/api/admin/fantasy/players", "POST")]).toEqual(["Type the name and choose where he plays.", []]);
    answers["POST /api/admin/fantasy/players"] = [200, { n: 10, pos: "DEF", price: 65, by_hand: 0, last: null, inside: 1 }];
    set({ faName: " Zablon Zed ", faPos: "DEF" }); window.faAdd(); await settle();
    expect(asked("/api/admin/fantasy/players", "POST")[0].body).toEqual({ club: "Gorillas", league: "SLM", game: "PLM", name: "Zablon Zed", pos: "DEF", new: true, price: null });
    expect([$("faMsg").textContent, $("faName").value]).toEqual(["Zablon Zed is in the game at 6.5M.", ""]);
  });

  it("each league's game on its own: the women's game has its own clubs, players and opening", async () => {
    await open("fantasy");
    expect(asked("/api/admin/fantasy").at(-1).query).toBe("?game=PLM");
    answers["GET /api/admin/fantasy"] = [200, { ...GAME_OF_FANS, game: "PLW", league: "Premier League Women",
      clubs: [{ club: "Strathmore Scorpions", league: "PLW", inside: true, players: 4 }, { club: "Amazons", league: "SLW", inside: false, players: 0 }] }];
    set({ faGameOf: "PLW" }); window.faGameChanged(); await settle();
    expect(asked("/api/admin/fantasy").at(-1).query).toBe("?game=PLW");
    expect([...$("faClub").querySelectorAll("optgroup")].map((g) => g.label)).toEqual(["Premier League Women", "Super League Women, for the two that come up"]);
    expect([$("faGame").textContent.includes("Premier League Women, season 2027"), sessionStorage.getItem("khu_admin_fantasy")]).toEqual([true, "PLW"]);
    await club("Strathmore Scorpions");
    expect(asked("/api/admin/fantasy/players").at(-1).query).toBe("?club=Strathmore+Scorpions&league=PLW&game=PLW");
    press("Allan Iningu: Defender"); await settle();
    expect(asked("/api/admin/fantasy/players", "POST")[0].body).toMatchObject({ club: "Strathmore Scorpions", game: "PLW", pos: "DEF" });
    sessionStorage.removeItem("khu_admin_fantasy");
  });

  it("the game opens when nothing is missing, after a question, and says who may have to go", async () => {
    await open("fantasy"); window.showPage("fantasy", 1); await settle();
    const button = () => $("faGame").querySelector("button");
    expect([button().disabled, $("faGame").textContent.includes("3 goalkeepers"), $("faClubs").textContent.includes("Sailors were last in 2026")]).toEqual([true, true, true]);
    answers["POST /api/admin/fantasy"] = [200, { ...GAME_OF_FANS, missing: "", leaving: [], clubs: GAME_OF_FANS.clubs.map((c) => ({ ...c, inside: c.club === "Butali Warriors" })) }];
    $("faClubs").querySelectorAll("input")[1].click(); await settle();
    expect(asked("/api/admin/fantasy", "POST")[0].body).toEqual({ game: "PLM", club: "Sailors", inside: false });
    expect(button().disabled).toBe(false);
    answers["POST /api/admin/fantasy"] = [200, { ...GAME_OF_FANS, open: true, missing: "", fans: 1, new_season: "2028" }];
    window.confirm = vi.fn(() => false); button().click(); await settle();
    expect(asked("/api/admin/fantasy", "POST")).toHaveLength(1);
    window.confirm = vi.fn(() => true); button().click(); await settle();
    expect(asked("/api/admin/fantasy", "POST")[1].body).toEqual({ game: "PLM", open: true });
    expect($("faGame").textContent).toContain("Open. 1 fan has a team.");
    press("Start season 2028"); await settle();
    expect(asked("/api/admin/fantasy", "POST")[2].body).toEqual({ game: "PLM", new_season: true });
  });
});

describe("admin page: the right thing is changed", () => {
  const post = (path) => asked(path, "POST").at(-1).body;
  it("players: New player starts empty, and another team lets the player go", async () => {
    await open("players");
    set({ ppTeam: "Butali Warriors" }); window.ppLoadPlayers(); await settle();
    set({ ppExisting: "0" }); window.ppPick();
    window.ppSave(); await settle();
    expect([post("/api/admin/players/profile").existing_id, $("ppExisting").value]).toEqual(["p1", "0"]);
    set({ ppExisting: "" }); window.ppPick();
    expect($("ppName").value).toBe("");
    set({ ppName: "Edson Ndombi" }); window.ppSave(); await settle();
    expect(post("/api/admin/players/profile").existing_id).toBe("");
  });
  it("shop: a product being edited is let go with its store, and a new one is not saved over it", async () => {
    await open("shop");
    set({ shPrStore: "s1" }); await window.shLoadProducts();
    document.querySelector('[aria-label="Edit Stick"]').click();
    expect([$("shPrHead").textContent, $("shPrImgs").querySelector("img").getAttribute("src")]).toEqual(["Edit Stick", "/api/shop/images/i1"]);
    set({ shPrStore: "s2" }); $("shPrStore").getAttribute("onchange").split(";").forEach((c) => window[c.trim().slice(0, -2)]());
    set({ shPrName: "Ball", shPrPrice: "5" }); window.shSaveProduct(); await settle();
    expect(post("/api/admin/shop/products")).toMatchObject({ product_id: "", store_id: "s2", name: "Ball" });
  });
  it("notices: a new search lets the game chosen before go, and a saved notice is known at once", async () => {
    await open("matches");
    set({ msPick: "1" }); window.msPickChange();
    set({ msStatus: "postponed", msMinute: "30", msReason: "Rain" }); window.msSave(); await settle();
    expect(post("/api/admin/matches/status")).toMatchObject({ match_key: "g2", minute: null, reason: "Rain" });
    expect([$("msPick").options[2].textContent.endsWith("(postponed)"), $("msClearBtn").hidden]).toEqual([true, false]);
    window.msSearch(); await settle();
    window.msSave(); await settle();
    expect([$("msForm").style.display, asked("/api/admin/matches/status", "POST").length]).toEqual(["none", 1]);
  });
  it("tournaments: a game is put right in place, and Stop editing leads back to a new one", async () => {
    await open("cups");
    await window.selectTournament("t");
    press("Edit Kenya v Egypt");
    set({ tmHomeScore: "3" }); $("tmHomeSo").value = $("tmAwaySo").value = "";
    window.addTournamentMatch(); await settle();
    expect(post("/api/admin/tournaments/t/matches/save")).toEqual({ seen: [2, 2, 4, 3], match_id: "m1", stage: "Pool A", group_name: "Pool A", home_team: "Kenya", away_team: "Egypt", home_score: 3, away_score: 2, home_so: null, away_so: null, date: "2026-10-10 14:30", venue: "City Park" });
    press("Edit Cup"); window.tnClear();
    set({ tnName: "Another" }); window.saveTournament(); await settle();
    expect(post("/api/admin/tournaments/save").id).toBeUndefined();
  });
  it("FIH numbers: those there are stand in the boxes, so that one can be changed without losing the other", async () => {
    await open("cups");
    expect([$("tfMen").value, $("tfWomen").value]).toEqual(["1958", "2001"]);
  });
  it("a player's totals are edited from what they are", async () => {
    await open("players");
    document.querySelector('[aria-label="Edit Jo"]').click(); await settle();
    expect([$("psTeamName").value, $("psPlayerName").value, $("psGoals").value]).toEqual(["Sailors", "Jo", "7"]);
  });
  it("teams are asked for again when the first try failed", async () => {
    answers["GET /api/teams/all"] = [502, "html"];
    await open();
    delete answers["GET /api/teams/all"];
    await window.populateTeamDropdowns();
    expect($("homeTeam").options).toHaveLength(3);
  });
  it("the backup is the server's own, whole", async () => {
    await open("data");
    URL.createObjectURL = vi.fn(() => "blob:x"); HTMLAnchorElement.prototype.click = vi.fn();
    answers["GET /api/admin/backup/download"] = [200, { agents: [], results: [], tournaments: [], matches: [], shop: { orders: [1, 2] } }];
    window.downloadBackup(); await settle();
    expect($("backupMsg").textContent).toContain("2 shop orders");
  });
});
