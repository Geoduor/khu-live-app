/**
 * "Play-offs" on admin.html: the eight games of the National League play-offs. The app finds the clubs itself, in the zones'
 * tables and in the results; here the admin can put in another club, day or ground, and the score (backend: playoffs.py).
 * Text from the API is only ever set as text.
 *
 * Use: khuPlayoffs.show(element, { apiBase, headers })   headers(): the login. Showing it again reads the games again.
 */
(function () {
  "use strict";
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], SIDES = ["home", "away"];
  let box = null, cfg = null, data = null, open = "";
  const said = {}; // by game: the last answer

  function el(tag, props, ...kids) {
    const n = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => {
      if (k === "class") n.className = v;
      else if (k === "value") n.value = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (v !== undefined && v !== null && v !== false) n.setAttribute(k, v === true ? "" : v);
    });
    n.append(...kids.flat().filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
    return n;
  }
  const when = (s) => { const m = /^(\d{4})-(\d\d)-(\d\d)(?:[ T](\d\d:\d\d))?/.exec(s || ""); return m ? `${+m[3]} ${MONTHS[m[2] - 1]}${m[4] ? `, ${m[4]}` : ""}` : ""; };
  const nameOf = (side) => side.name || side.label;

  async function ask(body) {
    const res = await (cfg.call || fetch)(`${cfg.apiBase()}/api/admin/playoffs`, { method: body ? "POST" : "GET", headers: { ...cfg.headers(), "Content-Type": "application/json" }, ...(body ? { body: JSON.stringify(body) } : {}) });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Please check what you entered.");
    return d;
  }

  function game(g) {
    const r = g.result, score = r ? `${r.home_score}–${r.away_score}${r.home_so != null ? ` (${r.home_so}–${r.away_so} on shoot-outs)` : ""}` : "";
    const field = {}, num = (name, side) => (field[name] = el("input", { type: "number", min: "0", max: "99", inputmode: "numeric", "aria-label": `${name.endsWith("so") ? "Shoot-out goals" : "Goals"}, ${nameOf(g[side])}`, value: r && r[name] != null ? r[name] : "", oninput: level }));
    const so = el("div", { class: "row" });
    function level() { const [h, a] = [field.home_score.value, field.away_score.value]; so.hidden = !(h !== "" && h === a); }
    const club = (side) => {
      const own = g.change[side] || "", first = own ? `As the tables and results have it (${g[side].label})` : g[side].name ? `${g[side].name} (${g[side].label}${g[side].sure ? "" : ", can still change"})` : g[side].label;
      field[side] = el("select", { "aria-label": side === "home" ? "Home club" : "Away club" }, el("option", { value: "" }, first), data.clubs.map((c) => el("option", { value: c, selected: c === own }, c)));
      return field[side];
    };
    const [day, time] = [g.date.slice(0, 10), g.date.slice(11, 16)];
    const save = async (e) => {
      e.preventDefault();
      const n = (name) => (field[name].value === "" ? null : Number(field[name].value)), withSo = !so.hidden;
      try {
        data = await ask({ game: g.id, home: field.home.value, away: field.away.value, date: `${field.day.value}${field.time.value ? ` ${field.time.value}` : ""}`.trim(), venue: field.venue.value.trim(),
          home_score: n("home_score"), away_score: n("away_score"), home_so: withSo ? n("home_so") : null, away_so: withSo ? n("away_so") : null });
        said[g.id] = "Saved.";
      } catch (err) { said[g.id] = err.message; const m = box.querySelector(`[data-game="${g.id}"] .po-said`); m.textContent = err.message; return; }
      draw();
    };
    const form = g.live ? el("div", { class: "result-meta" }, "This game is being scored at the ground.") : el("form", { onsubmit: save },
      el("label", {}, "Home club"), club("home"), el("label", {}, "Away club"), club("away"),
      el("div", { class: "row" }, el("div", {}, el("label", {}, "Day"), field.day = el("input", { type: "date", "aria-label": "Day", value: day })), el("div", {}, el("label", {}, "Time"), field.time = el("input", { type: "time", "aria-label": "Time", value: time }))),
      el("label", {}, "Ground"), field.venue = el("input", { type: "text", maxlength: "120", "aria-label": "Ground", value: g.venue }),
      el("label", {}, "Score (leave empty while it has not been played)"), el("div", { class: "row" }, el("div", {}, num("home_score", "home")), el("div", {}, num("away_score", "away"))), so,
      el("button", { type: "submit" }, "Save"));
    if (!g.live) { so.append(el("div", {}, el("label", {}, "Shoot-out"), num("home_so", "home")), el("div", {}, el("label", {}, "\u00a0"), num("away_so", "away"))); level(); }
    return el("details", { class: "po-game", "data-game": g.id, open: open === g.id, ontoggle: (e) => { if (e.currentTarget.open) open = g.id; else if (open === g.id) open = ""; } },
      el("summary", {}, el("b", {}, `${g.id === "3RD" || g.id === "FINAL" ? g.round : g.id}: ${SIDES.map((s) => nameOf(g[s])).join(" v ")}`), el("span", { class: "result-meta" }, [g.live ? "On now" : score || when(g.date), g.venue].filter(Boolean).join(" · "))),
      form, el("div", { class: "po-said", role: "status" }, said[g.id] || ""));
  }

  function draw() {
    box.replaceChildren(el("style", {}, STYLE), ...(data.games.length ? data.games.map(game) : [el("div", { class: "empty-note" }, "There are no play-offs now.")]));
  }

  const STYLE = `.po-game{padding:12px 0;border-bottom:1px solid var(--border)}.po-game:last-child{border-bottom:0}.po-game summary{cursor:pointer;font-size:14px;line-height:1.45}.po-game summary span{display:block;font-size:12px}
.po-game form{padding:4px 0 8px}.po-said{margin-top:8px;font-size:13px;font-weight:600}.po-said:empty{display:none}`;

  window.khuPlayoffs = {
    async show(where, config) {
      box = where; cfg = config;
      if (!data) box.replaceChildren(el("div", { class: "empty-note" }, "Loading the play-offs…"));
      try { data = await ask(); draw(); } catch (e) { box.replaceChildren(el("div", { class: "empty-note" }, e.message)); }
    },
  };
})();
