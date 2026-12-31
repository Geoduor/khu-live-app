/**
 * Faster scorer entry for the league result form, shared by admin.html and agent.html.
 *
 *  1. "Pick a recent match": fills league, teams, date, time and score from a result of the last 7 days
 *     (or a match that kicked off today). Choosing a result KHU already published and adding scorers keeps
 *     the entry, because it carries scorers (see API.md, kept_for_scorers).
 *  2. Squad buttons: each team's squad as tap-to-add buttons, one tap per goal, using the exact squad
 *     spelling so a player's goals never split across two spellings. Typed names get squad suggestions.
 *  3. A goal count per team ("2 of 3 goals named"); more scorers than goals asks before saving.
 *
 *  4. "How it ended": a walkover is always 5–0, so the score is filled in and locked. Scorers and cards of a game
 *     that began can go along.
 *
 * It only fills the page's own form fields and rows (through the page's addScorerRow), so drafts,
 * submitting and clearing work exactly as before. Text from the API is only ever set as textContent.
 *
 * Use: khuScorerEntry.init({ apiBase, addScorerRow, addCardRow, populateTeamDropdowns, updateTeamLabels, onChange })
 *      and call khuScorerEntry.confirmBeforeSubmit() at the start of submitResult (false = stop).
 */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const RECENT_DAYS = 7;
  let cfg = null;
  const squadCache = new Map();
  let squads = { home: [], away: [] };
  let recent = [];

  function el(tag, props, ...kids) {
    const n = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => {
      if (k === "class") n.className = v;
      else if (k === "onclick") n.addEventListener("click", v);
      else if (k === "onchange") n.addEventListener("change", v);
      else if (v !== undefined && v !== null) n.setAttribute(k, v);
    });
    kids.flat().forEach((c) => { if (c !== null && c !== undefined && c !== false) n.append(c); });
    return n;
  }

  // "13-06-2026 15:00" (KHU) or "2026-06-13 15:00" (manual) -> { date: "2026-06-13", time: "15:00", ts }
  function parseDate(s) {
    const str = String(s || "").trim();
    let m = str.match(/^(\d{2})-(\d{2})-(\d{4})(?:\s+(\d{1,2}):(\d{2}))?/);
    let y, mo, d, hh, mm;
    if (m) { [, d, mo, y, hh, mm] = m; } else {
      m = str.match(/^(\d{4})-(\d{2})-(\d{2})(?:\s+(\d{1,2}):(\d{2}))?/);
      if (!m) return null;
      [, y, mo, d, hh, mm] = m;
    }
    const time = hh ? `${String(hh).padStart(2, "0")}:${mm}` : "";
    // Kenya time is UTC+3 all year; build the instant from that so "today" is Kenya's today on any device.
    const ts = Date.UTC(+y, +mo - 1, +d, hh ? +hh : 0, mm ? +mm : 0) - 3 * 3600 * 1000;
    return { date: `${y}-${mo}-${d}`, time, ts };
  }
  const kenyaToday = () => new Date(Date.now() + 3 * 3600 * 1000).toISOString().slice(0, 10);

  async function getJSON(path) {
    const res = await fetch(cfg.apiBase() + path);
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  }

  // ── 1. Recent matches ──────────────────────────────────────────────────
  async function loadRecent() {
    const sel = $("seRecent");
    if (!sel) return;
    sel.replaceChildren(el("option", { value: "" }, "Loading matches..."));
    let results = [], fixtures = [];
    try { results = (await getJSON("/api/results")).results || []; } catch (e) { /* keep empty */ }
    try { fixtures = (await getJSON("/api/fixtures")).fixtures || []; } catch (e) { /* keep empty */ }
    const now = Date.now(), since = now - RECENT_DAYS * 86400000, today = kenyaToday();
    const pick = (m, kind) => {
      const p = parseDate(m.date);
      if (!p || !m.home_team || !m.away_team || !m.league_short) return null;
      if (kind === "result" && p.ts < since) return null;
      if (kind === "fixture" && !(p.date === today && p.time && p.ts <= now)) return null; // kicked off today
      return { kind, m, p };
    };
    recent = [...results.map((m) => pick(m, "result")), ...fixtures.map((m) => pick(m, "fixture"))]
      .filter(Boolean).sort((a, b) => b.p.ts - a.p.ts).slice(0, 60);
    const fmt = (x) => {
      const d = new Date(x.p.ts + 3 * 3600 * 1000);
      const day = d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
      const score = x.kind === "result" && Number.isInteger(x.m.home_score) ? ` ${x.m.home_score}–${x.m.away_score} ` : " v ";
      const note = x.kind === "fixture" ? " (score not in yet)" : ((x.m.scorers || []).length ? " (has scorers)" : "");
      return `${day} · ${x.m.league_short} · ${x.m.home_team}${score}${x.m.away_team}${note}`;
    };
    sel.replaceChildren(
      el("option", { value: "" }, recent.length ? `Pick a recent match (${recent.length})...` : "No matches in the last 7 days"),
      ...recent.map((x, i) => el("option", { value: String(i) }, fmt(x))),
    );
  }

  function selectTeam(selectId, name, url) {
    const s = $(selectId);
    const opts = Array.from(s.options);
    const n = String(name || "").trim().toLowerCase();
    const hit = opts.find((o) => o.value && o.value.toLowerCase() === n) || (url && opts.find((o) => o.dataset.url && o.dataset.url === url));
    s.value = hit ? hit.value : "";
    return !!hit;
  }

  let filled = false; // the rows of scorers and cards came with a game picked from the list
  function fillRow(list, values) {
    const row = $(list).lastElementChild;
    Object.entries(values).forEach(([name, v]) => { row.querySelector("." + name).value = v == null ? "" : String(v); });
  }

  async function applyRecent() {
    const x = recent[+$("seRecent").value];
    if (!x) return;
    const { m, p } = x;
    const league = $("league");
    if (Array.from(league.options).some((o) => o.value === m.league_short)) league.value = m.league_short;
    await cfg.populateTeamDropdowns();
    const okH = selectTeam("homeTeam", m.home_team, m.home_team_url);
    const okA = selectTeam("awayTeam", m.away_team, m.away_team_url);
    setWalkover("");
    $("homeScore").value = x.kind === "result" && Number.isInteger(m.home_score) ? String(m.home_score) : "";
    $("awayScore").value = x.kind === "result" && Number.isInteger(m.away_score) ? String(m.away_score) : "";
    const info = m.status_info || {};
    setWalkover(m.walkover || (info.status === "awarded" && info.reason === "Walkover" ? (m.home_score > m.away_score ? "home" : "away") : ""));
    $("matchDate").value = p.date;
    $("matchTime").value = p.time === "00:00" ? "" : p.time; // midnight: nobody knew the time
    // Names entered by hand for this game come along: saved without them, the result would lose them.
    const named = m.source === "manual" ? [m.scorers || [], m.cards || []] : [[], []];
    if (filled || named.flat().length) {
      $("scorersList").replaceChildren(); $("cardsList").replaceChildren();
      named[0].forEach((s) => { cfg.addScorerRow(); fillRow("scorersList", { "team-side-select": s.team, "scorer-name": s.player_name, "scorer-minute": s.minute }); });
      named[1].forEach((c) => { cfg.addCardRow(); fillRow("cardsList", { "team-side-select": c.team, "card-name": c.player_name, "card-type-select": c.card_type, "card-minute": c.minute }); });
      filled = named.flat().length > 0;
    }
    if (m.source === "manual" && $("venue")) $("venue").value = m.venue || "";
    cfg.updateTeamLabels();
    setNote(okH && okA ? "" : "One team name did not match this league's team list. Pick it by hand.");
    await refreshSquads();
    changed();
  }

  // ── 2. Squad buttons ───────────────────────────────────────────────────
  async function squadFor(name) {
    const league = $("league").value;
    if (!name) return [];
    const key = `${league}|${name}`;
    if (!squadCache.has(key)) {
      squadCache.set(key, getJSON(`/api/team?name=${encodeURIComponent(name)}&league=${encodeURIComponent(league)}`)
        .then((d) => (Array.isArray(d.squad) ? d.squad : []).filter((p) => p && typeof p.player_name === "string"))
        .catch(() => { squadCache.delete(key); return []; }));
    }
    return squadCache.get(key);
  }

  async function refreshSquads() {
    const home = $("homeTeam").value, away = $("awayTeam").value;
    const [h, a] = await Promise.all([squadFor(home), squadFor(away)]);
    if ($("homeTeam").value !== home || $("awayTeam").value !== away) return; // changed meanwhile
    squads = { home: h, away: a };
    renderChips();
    renderSuggestions();
    renderTally();
  }

  function addGoal(side, name) {
    cfg.addScorerRow();
    const row = $("scorersList").lastElementChild;
    row.querySelector(".team-side-select").value = side;
    row.querySelector(".scorer-name").value = name;
    changed();
  }

  function countFor(side, name) {
    return rows().filter((r) => r.side === side && r.name.toLowerCase() === name.toLowerCase()).length;
  }

  function renderChips() {
    const box = $("seChips");
    if (!box) return;
    box.replaceChildren();
    ["home", "away"].forEach((side) => {
      const team = $(side === "home" ? "homeTeam" : "awayTeam").value;
      if (!team) return;
      const list = squads[side];
      const group = el("div", { class: "se-group" }, el("div", { class: "se-team" }, `${team}: tap a player for each goal`));
      if (!list.length) {
        group.append(el("div", { class: "se-none" }, "No squad on file for this team. Type the names below."));
      } else {
        const wrap = el("div", { class: "se-chips" });
        list.slice(0, 40).forEach((p) => {
          const n = countFor(side, p.player_name);
          wrap.append(el("button", { type: "button", class: "se-chip" + (n ? " on" : ""), onclick: () => addGoal(side, p.player_name) },
            Number.isInteger(p.jersey) ? `#${p.jersey} ` : "", p.player_name, n ? el("b", null, ` ×${n}`) : null));
        });
        group.append(wrap);
      }
      box.append(group);
    });
  }

  function renderSuggestions() {
    const dl = $("seNames");
    if (!dl) return;
    const seen = new Set();
    dl.replaceChildren(...["home", "away"].flatMap((side) => squads[side])
      .filter((p) => !seen.has(p.player_name) && seen.add(p.player_name))
      .map((p) => el("option", { value: p.player_name })));
    document.querySelectorAll("#scorersList .scorer-name, #cardsList .card-name").forEach((i) => i.setAttribute("list", "seNames"));
  }

  // ── 3. Goal count ──────────────────────────────────────────────────────
  function rows() {
    return Array.from($("scorersList").querySelectorAll(".dyn-row")).map((r) => ({
      side: (r.querySelector(".team-side-select") || {}).value,
      name: ((r.querySelector(".scorer-name") || {}).value || "").trim(),
    })).filter((r) => r.name);
  }

  function tally() {
    const named = { home: 0, away: 0 };
    rows().forEach((r) => { if (r.side in named) named[r.side] += 1; });
    const goals = { home: parseInt($("homeScore").value, 10), away: parseInt($("awayScore").value, 10) };
    return { named, goals };
  }

  function renderTally() {
    const box = $("seTally");
    if (!box) return;
    const { named, goals } = tally();
    const parts = [], over = [];
    ["home", "away"].forEach((side) => {
      const team = $(side === "home" ? "homeTeam" : "awayTeam").value || (side === "home" ? "Home" : "Away");
      if (!Number.isInteger(goals[side])) return;
      parts.push(`${team}: ${named[side]} of ${goals[side]} goal${goals[side] === 1 ? "" : "s"} named`);
      if (named[side] > goals[side]) over.push(team);
    });
    box.textContent = parts.join(" · ") + (over.length ? ` · More scorers than goals for ${over.join(" and ")}` : "");
    box.className = "se-tally" + (over.length ? " warn" : "");
  }

  function setNote(text) { const n = $("seNote"); if (n) { n.textContent = text; n.style.display = text ? "block" : "none"; } }

  function changed() {
    renderChips();
    renderTally();
    renderSuggestions();
    if (cfg.onChange) cfg.onChange();
  }

  function confirmBeforeSubmit() {
    if (!cfg) return true;
    const { named, goals } = tally();
    const over = ["home", "away"].filter((s) => Number.isInteger(goals[s]) && named[s] > goals[s]);
    if (!over.length) return true;
    return window.confirm("More scorers are listed than goals for " +
      over.map((s) => $(s === "home" ? "homeTeam" : "awayTeam").value || s).join(" and ") + ". Save anyway?");
  }

  // ── 4. Walkover ────────────────────────────────────────────────────────
  /** side: who gets the 5–0, "home" or "away"; "" when the game was played. */
  function setWalkover(side) {
    const sel = $("walkover");
    if (!sel) return;
    const was = $("homeScore").readOnly;
    sel.value = side === "home" || side === "away" ? side : "";
    const score = { home: ["5", "0"], away: ["0", "5"] }[sel.value];
    ["homeScore", "awayScore"].forEach((id, i) => {
      $(id).readOnly = Boolean(score);
      if (score) $(id).value = score[i]; else if (was) $(id).value = "";
    });
    nameSides();
    renderTally();
  }
  function nameSides() {
    ["home", "away"].forEach((side) => {
      const o = $("walkover") && $("walkover").querySelector(`[value="${side}"]`);
      if (o) o.textContent = `Walkover, ${$(`${side}Team`).value || `${side} team`} wins 5–0`;
    });
  }

  // ── Setup ──────────────────────────────────────────────────────────────
  function injectStyles() {
    if ($("seStyles")) return;
    const st = el("style", { id: "seStyles" });
    st.textContent = `
      .se-pick{margin:0 0 14px}
      .se-note{display:none;color:var(--amber,#F0A500);font-size:13px;margin:6px 0 0}
      .se-group{margin:8px 0 10px}
      .se-team{font-size:13px;color:var(--muted,#9A8E90);margin:0 0 6px}
      .se-chips{display:flex;flex-wrap:wrap;gap:6px}
      .se-chip{width:auto;margin:0;padding:8px 10px;min-height:40px;border-radius:10px;border:1px solid var(--border,rgba(255,255,255,.12));
        background:transparent;color:var(--text,#F5F0F0);font-size:14px;font-weight:600;cursor:pointer}
      .se-chip:active{transform:scale(.97)}
      .se-chip.on{border-color:var(--amber,#F0A500)}
      .se-chip b{color:var(--amber,#F0A500)}
      .se-none{font-size:13px;color:var(--muted,#9A8E90)}
      .se-tally{font-size:13px;color:var(--muted,#9A8E90);margin:8px 0 4px}
      .se-tally.warn{color:var(--amber,#F0A500);font-weight:700}`;
    document.head.append(st);
  }

  function init(options) {
    cfg = options;
    const scorers = $("scorersList"), league = $("league");
    if (!scorers || !league) return;
    injectStyles();
    // Quick start, above the League field.
    const pick = el("div", { class: "se-pick" },
      el("label", { for: "seRecent" }, "Quick start (optional)"),
      el("select", { id: "seRecent", onchange: applyRecent }, el("option", { value: "" }, "Pick a recent match...")),
      el("div", { id: "seNote", class: "se-note" }));
    const leagueLabel = document.querySelector('label[for="league"]') || league.previousElementSibling;
    (leagueLabel && leagueLabel.parentElement === league.parentElement ? leagueLabel : league).before(pick);
    // Squad buttons above the scorer rows, the count below them, suggestions for typed names.
    scorers.before(el("div", { id: "seChips" }));
    scorers.after(el("div", { id: "seTally", class: "se-tally" }));
    document.body.append(el("datalist", { id: "seNames" }));
    ["homeTeam", "awayTeam", "league"].forEach((id) => $(id).addEventListener("change", () => setTimeout(() => { nameSides(); refreshSquads(); }, 0)));
    if ($("walkover")) $("walkover").addEventListener("change", () => setWalkover($("walkover").value));
    ["homeScore", "awayScore"].forEach((id) => $(id).addEventListener("input", renderTally));
    scorers.addEventListener("input", () => { renderChips(); renderTally(); });
    scorers.addEventListener("change", () => { renderChips(); renderTally(); });
    // Rows added or removed by the page's own buttons (or a restored draft).
    new MutationObserver(() => { renderChips(); renderTally(); renderSuggestions(); }).observe(scorers, { childList: true });
    new MutationObserver(renderSuggestions).observe($("cardsList"), { childList: true });
    loadRecent();
    refreshSquads();
  }

  window.khuScorerEntry = { init, confirmBeforeSubmit, reloadRecent: loadRecent, refreshSquads, setWalkover, _parseDate: parseDate };
})();
