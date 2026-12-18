// Loads public/scorer-entry.js (the shared admin/agent helper) into a fake result form and checks it.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

// Vitest runs from the frontend folder (package.json); import.meta.url is not a file: URL under the vmThreads pool.
const SRC = readFileSync(resolve(process.cwd(), "public/scorer-entry.js"), "utf8");

const tick = () => new Promise((r) => setTimeout(r, 0));
async function settle() { for (let i = 0; i < 6; i++) await tick(); }

function kenyaDate(offsetDays = 0) {
  const d = new Date(Date.now() + 3 * 3600 * 1000 + offsetDays * 86400000);
  return { iso: d.toISOString().slice(0, 10), khu: d.toISOString().slice(0, 10).split("-").reverse().join("-") };
}

function buildForm() {
  document.body.innerHTML = `
    <div class="card">
      <label for="league">League</label>
      <select id="league"><option value="PLM">PLM</option><option value="PLW">PLW</option></select>
      <select id="homeTeam"></select><select id="awayTeam"></select>
      <input id="homeScore"><input id="awayScore"><input id="matchDate"><input id="matchTime">
      <div id="scorersList"></div><div id="cardsList"></div>
    </div>`;
}

// The page's own helpers, as admin.html / agent.html define them.
function pageHelpers() {
  const teams = { PLM: ["Strathmore", "USIU"], PLW: ["Blazers", "Telkom"] };
  return {
    apiBase: () => "https://api.test",
    populateTeamDropdowns: vi.fn(async () => {
      for (const id of ["homeTeam", "awayTeam"]) {
        const s = document.getElementById(id);
        s.replaceChildren(new Option("Select a team...", ""), ...teams[document.getElementById("league").value].map((n) => new Option(n, n)));
      }
    }),
    updateTeamLabels: vi.fn(),
    addScorerRow: vi.fn(() => {
      const row = document.createElement("div");
      row.className = "dyn-row";
      row.innerHTML = '<select class="team-side-select"><option value="home">H</option><option value="away">A</option></select>' +
        '<input class="scorer-name"><input class="scorer-minute">';
      document.getElementById("scorersList").append(row);
    }),
    onChange: vi.fn(),
  };
}

function fakeApi({ results = [], fixtures = [], squads = {} } = {}) {
  return vi.fn(async (url) => {
    const u = new URL(url);
    const json = (body) => ({ ok: true, json: async () => body });
    if (u.pathname === "/api/results") return json({ results });
    if (u.pathname === "/api/fixtures") return json({ fixtures });
    if (u.pathname === "/api/team") return json({ squad: squads[u.searchParams.get("name")] || [] });
    return { ok: false, status: 404, json: async () => ({}) };
  });
}

describe("scorer-entry.js (admin and agent result form)", () => {
  let page;
  beforeEach(async () => {
    buildForm();
    delete window.khuScorerEntry;
    // eslint-disable-next-line no-new-func
    new Function(SRC)();
    page = pageHelpers();
    await page.populateTeamDropdowns();
  });

  it("reads both date formats as Kenya time", () => {
    const a = window.khuScorerEntry._parseDate("13-06-2026 15:00");
    const b = window.khuScorerEntry._parseDate("2026-06-13 15:00");
    expect(a.date).toBe("2026-06-13");
    expect(a.time).toBe("15:00");
    expect(a.ts).toBe(b.ts);
    expect(new Date(a.ts).toISOString()).toBe("2026-06-13T12:00:00.000Z");
    expect(window.khuScorerEntry._parseDate("rubbish")).toBeNull();
  });

  it("lists recent matches and fills the form from one", async () => {
    const d = kenyaDate(-1), old = kenyaDate(-30);
    global.fetch = fakeApi({
      results: [
        { league_short: "PLW", home_team: "Blazers", away_team: "Telkom", home_score: 2, away_score: 1, date: `${d.khu} 14:00` },
        { league_short: "PLM", home_team: "Strathmore", away_team: "USIU", home_score: 1, away_score: 0, date: `${old.khu} 10:00` },
      ],
    });
    window.khuScorerEntry.init(page);
    await settle();
    const sel = document.getElementById("seRecent");
    const labels = Array.from(sel.options).map((o) => o.textContent);
    expect(labels.some((t) => t.includes("Blazers 2–1 Telkom"))).toBe(true);
    expect(labels.some((t) => t.includes("Strathmore"))).toBe(false); // older than 7 days

    sel.value = "0";
    sel.dispatchEvent(new Event("change"));
    await settle();
    const v = (id) => document.getElementById(id).value;
    expect([v("league"), v("homeTeam"), v("awayTeam"), v("homeScore"), v("awayScore"), v("matchDate"), v("matchTime")])
      .toEqual(["PLW", "Blazers", "Telkom", "2", "1", d.iso, "14:00"]);
  });

  it("shows squad buttons; each tap adds a goal with the exact squad spelling", async () => {
    global.fetch = fakeApi({ squads: { Strathmore: [{ player_name: "Jane Wanjiku", jersey: 7 }], USIU: [] } });
    window.khuScorerEntry.init(page);
    for (const [id, val] of [["homeTeam", "Strathmore"], ["awayTeam", "USIU"]]) {
      document.getElementById(id).value = val;
      document.getElementById(id).dispatchEvent(new Event("change"));
    }
    await settle();
    const chip = () => Array.from(document.querySelectorAll(".se-chip")).find((b) => b.textContent.includes("Jane Wanjiku"));
    expect(chip().textContent).toContain("#7");
    expect(document.getElementById("seChips").textContent).toContain("No squad on file");

    chip().click();
    chip().click();
    await settle();
    const rows = Array.from(document.querySelectorAll("#scorersList .dyn-row"));
    expect(rows.map((r) => [r.querySelector(".team-side-select").value, r.querySelector(".scorer-name").value]))
      .toEqual([["home", "Jane Wanjiku"], ["home", "Jane Wanjiku"]]);
    expect(chip().textContent).toContain("×2");
    expect(page.onChange).toHaveBeenCalled();
    expect(document.querySelector("#seNames option").value).toBe("Jane Wanjiku");
  });

  it("counts named goals and asks before saving more scorers than goals", async () => {
    global.fetch = fakeApi({ squads: { Strathmore: [{ player_name: "Jane Wanjiku", jersey: 7 }] } });
    window.khuScorerEntry.init(page);
    document.getElementById("homeTeam").value = "Strathmore";
    document.getElementById("homeTeam").dispatchEvent(new Event("change"));
    document.getElementById("homeScore").value = "1";
    document.getElementById("awayScore").value = "0";
    await settle();
    const chip = () => document.querySelector(".se-chip");
    chip().click();
    await settle();
    expect(document.getElementById("seTally").textContent).toContain("Strathmore: 1 of 1 goal named");
    window.confirm = vi.fn(() => false);
    expect(window.khuScorerEntry.confirmBeforeSubmit()).toBe(true);
    expect(window.confirm).not.toHaveBeenCalled();

    chip().click();
    await settle();
    expect(document.getElementById("seTally").className).toContain("warn");
    expect(window.khuScorerEntry.confirmBeforeSubmit()).toBe(false);
    expect(window.confirm).toHaveBeenCalledTimes(1);
  });
});
