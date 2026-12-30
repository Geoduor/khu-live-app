// Runs the REAL agent.html page (its markup and inline script) with a fake API, and checks the
// Tournament tab's "Paste several results" box.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const PUB = (f) => readFileSync(resolve(process.cwd(), "public", f), "utf8");
const HTML = PUB("agent.html");
const tick = () => new Promise((r) => setTimeout(r, 0));
async function settle() { for (let i = 0; i < 8; i++) await tick(); }

const TID = "cup-1";
let calls;

function fakeApi() {
  return vi.fn(async (url, opts = {}) => {
    const u = new URL(url);
    const ok = (body, status = 200) => ({ ok: status < 400, status, json: async () => body });
    if (u.pathname === "/api/tournaments") return ok({ tournaments: [{ id: TID, name: "Test Cup", status: "live", matches_total: 1 }] });
    if (u.pathname === `/api/tournaments/${TID}`) return ok({ stages: ["Women – Pool A"], rosters: {}, matches: [] });
    if (u.pathname === `/api/admin/tournaments/${TID}/paste-results`) {
      const body = JSON.parse(opts.body);
      calls.push({ body, headers: opts.headers });
      if (opts.headers["x-agent-token"] !== "agent-tok") return ok({ detail: "no" }, 401);
      return ok({
        applied: body.apply, saved: body.apply ? 1 : 0, would_save: 1,
        report: [{ line: "Kenya 3-1 Poland", status: "apply", why: "Women – Pool A" },
                 { line: "rubbish", status: "unreadable", why: "Use the form  Kenya 3-1 Poland" }],
      });
    }
    return ok({}, 404);
  });
}

function loadPage() {
  const doc = new DOMParser().parseFromString(HTML, "text/html");
  document.head.innerHTML = doc.head.innerHTML;
  document.body.innerHTML = doc.body.innerHTML;
  // The page's helper scripts: turnstile is stubbed (no Cloudflare here); scorer-entry is the real one.
  window.khuTurnstile = () => ({ on: false, token: () => "", reset() {} });
  window.KHU_EDGE = { apiBase: "https://api.test" };
  // eslint-disable-next-line no-new-func
  new Function(PUB("scorer-entry.js"))();
  const inline = Array.from(doc.querySelectorAll("script:not([src])")).map((s) => s.textContent).join("\n;\n");
  // Run with the page's function names on window, as a browser does for a classic <script>.
  const names = [...inline.matchAll(/^\s{2}(?:async\s+)?function\s+([A-Za-z0-9_]+)/gm)].map((m) => m[1]);
  // eslint-disable-next-line no-new-func
  new Function(inline + "\n;" + names.map((n) => `window.${n} = ${n};`).join(""))();
}

describe("agent portal: paste several tournament results", () => {
  beforeEach(async () => {
    calls = [];
    sessionStorage.clear();
    sessionStorage.setItem("khu_agent_token", "agent-tok");
    sessionStorage.setItem("khu_agent_display_name", "Jo");
    sessionStorage.setItem("khu_agent_tab", "tour"); // the tournaments are read when their section is opened
    global.fetch = fakeApi();
    window.scrollTo = () => {};
    window.confirm = () => true;
    loadPage();
    await settle();
  });

  it("is on the Tournament tab, and Save starts switched off", () => {
    const box = document.getElementById("pasteBox");
    expect(box.closest("#panel-tour")).not.toBeNull();
    expect(document.getElementById("pasteSaveBtn").disabled).toBe(true);
  });

  it("Check first previews with the agent login and turns Save on", async () => {
    document.getElementById("pasteText").value = "Women\nKenya 3-1 Poland\nrubbish";
    window.pasteResults(false);
    await settle();
    expect(calls).toHaveLength(1);
    expect(calls[0].body).toEqual({ text: "Women\nKenya 3-1 Poland\nrubbish", apply: false });
    expect(calls[0].headers["x-agent-token"]).toBe("agent-tok");
    const lines = Array.from(document.querySelectorAll(".paste-line")).map((l) => l.textContent);
    expect(lines[0]).toContain("Will save");
    expect(lines[1]).toContain("Not saved");
    expect(document.getElementById("pasteMsg").textContent).toContain("1 result ready");
    expect(document.getElementById("pasteSaveBtn").disabled).toBe(false);
  });

  it("editing the text after checking switches Save off again", async () => {
    const t = document.getElementById("pasteText");
    t.value = "Kenya 3-1 Poland (Women)";
    window.pasteResults(false);
    await settle();
    t.value = "Kenya 9-1 Poland (Women)";
    t.dispatchEvent(new Event("input"));
    expect(document.getElementById("pasteSaveBtn").disabled).toBe(true);
    window.pasteResults(true); // even if called directly, it refuses
    await settle();
    expect(calls.filter((c) => c.body.apply)).toHaveLength(0);
    expect(document.getElementById("pasteMsg").textContent).toContain("Check first");
  });

  it("Save sends apply, clears the box and reloads the games", async () => {
    const t = document.getElementById("pasteText");
    t.value = "Kenya 3-1 Poland (Women)";
    window.pasteResults(false);
    await settle();
    const before = global.fetch.mock.calls.filter(([u]) => String(u).endsWith(`/api/tournaments/${TID}`)).length;
    window.pasteResults(true);
    await settle();
    expect(calls.at(-1).body).toEqual({ text: "Kenya 3-1 Poland (Women)", apply: true });
    expect(document.getElementById("pasteMsg").textContent).toBe("Saved 1 result.");
    expect(t.value).toBe("");
    expect(document.getElementById("pasteSaveBtn").disabled).toBe(true);
    const after = global.fetch.mock.calls.filter(([u]) => String(u).endsWith(`/api/tournaments/${TID}`)).length;
    expect(after).toBeGreaterThan(before);
  });
});
