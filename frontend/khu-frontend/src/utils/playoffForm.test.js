// Loads public/playoff-form.js (the admin's page for the play-offs) and checks it against a pretended server.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const SRC = readFileSync(resolve(process.cwd(), "public/playoff-form.js"), "utf8");
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 0)); };
const side = (name, label, sure = true) => ({ name, label, sure, team_url: "", logo_url: "" });
const G = (o) => ({ id: "QF1", round: "Quarter-final", date: "2027-01-29 15:00", venue: "Impala Club", home: side("Ulinzi Patriots", "1st, Eastern Zone"), away: side("Chuka University", "2nd, Central Zone", false), change: {}, result: null, live: false, ...o });
let sent, answer, where;
const field = (label, game = "QF1") => where.querySelector(`[data-game="${game}"] [aria-label="${label}"]`);
const save = async (game = "QF1") => { where.querySelector(`[data-game="${game}"] form`).dispatchEvent(new Event("submit", { cancelable: true })); await settle(); };
const show = async (...games) => { answer = { season: "2026", clubs: ["Chuka University", "JKUAT", "Ulinzi Patriots"], games }; window.khuPlayoffs.show(where, { apiBase: () => "https://api.test", headers: () => ({ "x-admin-token": "t" }) }); await settle(); };

beforeEach(() => {
  sent = [];
  document.body.innerHTML = '<div id="x"></div>';
  where = document.getElementById("x");
  global.fetch = vi.fn(async (url, o) => {
    if (o.method === "POST") { const b = JSON.parse(o.body); sent.push(b); if (b.home === "JKUAT") return { ok: false, json: async () => ({ detail: "Choose two different clubs of the National League." }) }; }
    return { ok: true, json: async () => answer };
  });
  new Function(SRC)();
});

describe("playoff-form.js (admin)", () => {
  it("says who stands there and why, and what can still change", async () => {
    await show(G(), G({ id: "SF1", home: side("", "Winner QF1", false), away: side("", "Winner QF2", false) }));
    expect([...where.querySelectorAll("summary b")].map((b) => b.textContent)).toEqual(["QF1: Ulinzi Patriots v Chuka University", "SF1: Winner QF1 v Winner QF2"]);
    expect(where.querySelector("summary span").textContent).toBe("29 Jan, 15:00 · Impala Club");
    expect(field("Home club").options[0].textContent).toBe("Ulinzi Patriots (1st, Eastern Zone)");
    expect(field("Away club").options[0].textContent).toBe("Chuka University (2nd, Central Zone, can still change)");
  });

  it("asks for the shoot-out only when the score is level, and sends what stands there", async () => {
    await show(G());
    const set = (label, v) => { const i = field(label); i.value = v; i.dispatchEvent(new Event("input")); }, row = () => field("Shoot-out goals, Ulinzi Patriots").closest(".row");
    expect(row().hidden).toBe(true);
    set("Goals, Ulinzi Patriots", "1"); set("Goals, Chuka University", "1");
    expect(row().hidden).toBe(false);
    set("Shoot-out goals, Ulinzi Patriots", "3"); set("Shoot-out goals, Chuka University", "2");
    await save();
    expect(sent.at(-1)).toEqual({ game: "QF1", home: "", away: "", date: "2027-01-29 15:00", venue: "Impala Club", home_score: 1, away_score: 1, home_so: 3, away_so: 2 });
    set("Goals, Ulinzi Patriots", "1"); set("Goals, Chuka University", "0"); // drawn again from the server's answer
    await save();
    expect(sent.at(-1)).toMatchObject({ home_score: 1, away_score: 0, home_so: null, away_so: null });
    expect(where.querySelector(".po-said").textContent).toBe("Saved.");
  });

  it("an answer that says no leaves everything as it was typed", async () => {
    await show(G());
    field("Home club").value = "JKUAT"; field("Ground").value = "City Park";
    await save();
    expect(where.querySelector(".po-said").textContent).toBe("Choose two different clubs of the National League.");
    expect([field("Home club").value, field("Ground").value]).toEqual(["JKUAT", "City Park"]);
  });

  it("shows the score of a game that is over, and no form for one that is on", async () => {
    await show(G({ result: { home_score: 1, away_score: 1, home_so: 3, away_so: 2 }, change: { home: "Ulinzi Patriots" } }), G({ id: "QF2", live: true, result: { home_score: 0, away_score: 1 } }), G({ id: "FINAL", round: "Final" }));
    const lines = [...where.querySelectorAll("summary span")].map((x) => x.textContent);
    expect(lines[0]).toBe("1–1 (3–2 on shoot-outs) · Impala Club");
    expect(lines[1]).toBe("On now · Impala Club");
    expect(field("Home club").value).toBe("Ulinzi Patriots");
    expect(where.querySelector('[data-game="QF2"] form')).toBeNull();
    expect(where.querySelector('[data-game="FINAL"] b').textContent).toBe("Final: Ulinzi Patriots v Chuka University");
  });

  it("a club's name that is code stays text; without play-offs it says so", async () => {
    await show(G({ home: side("<img src=x onerror=alert(1)>", "1st, Eastern Zone") }));
    expect(where.querySelector("img")).toBeNull();
    await show();
    expect(where.textContent).toContain("There are no play-offs now.");
  });
});
