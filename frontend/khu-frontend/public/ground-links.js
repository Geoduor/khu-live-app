/**
 * "Live from the ground" on admin.html and agent.html: the games of the next two weeks, a link for the person who enters a
 * game's score there, and the address of its live video (backend: main.py, "LIVE FROM THE GROUND").
 *
 * The link is the key to that one game. The server tells it once and keeps only its fingerprint, so it shows here until the
 * page is left; after that a new one is made, which ends the old. Text from the API is only ever set as text.
 *
 * Use: khuGroundLinks.show(element, { apiBase, headers })   headers(): the login. Showing it again reads the games again.
 */
(function () {
  "use strict";
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const PART = { Q1: "Q1", E1: "end of Q1", Q2: "Q2", HT: "half time", Q3: "Q3", E3: "end of Q3", Q4: "Q4" };
  const EVERY_MS = 30000, MANY = 8;
  let box = null, cfg = null, games = [], find = "", timer = null;
  const links = {}, typed = {}, said = {}; // by game: the link made here, the video address being typed, the last answer

  function el(tag, props, ...kids) {
    const n = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => {
      if (k === "class") n.className = v;
      else if (k === "value") n.value = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (v !== undefined && v !== null && v !== false) n.setAttribute(k, v);
    });
    n.append(...kids.flat().filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
    return n;
  }

  /** "Sun 24 Jan" and "15:00" out of "2027-01-24 15:00", "24-01-2027 15:00" or "2027-01-25T15:00:00+03:00": Kenya's time as it is written. */
  function when(s) {
    const text = String(s || ""), iso = /^(\d{4})-(\d\d)-(\d\d)/.exec(text), khu = /^(\d\d)-(\d\d)-(\d{4})/.exec(text), time = /[ T](\d{1,2}:\d\d)/.exec(text);
    const [y, m, d] = iso ? [+iso[1], +iso[2], +iso[3]] : khu ? [+khu[3], +khu[2], +khu[1]] : [];
    return { day: y ? `${DAYS[new Date(y, m - 1, d).getDay()]} ${d} ${MONTHS[m - 1]}` : "Day not known", time: time ? time[1] : "" };
  }
  const at = (s) => { const w = when(s); return [w.day, w.time].filter(Boolean).join(", "); };
  const linkOf = (token) => `${window.location.origin}/#/?o=ground&k=${token}`;

  /** What the person at the ground is sent. */
  function message(g, link) {
    return [`Live score of ${g.home_team} v ${g.away_team} for KHU Live`, [at(g.date), g.venue].filter(Boolean).join(", "), "",
      "Open this link on your phone at the ground. Tap Goal and Card when they happen, and start and end each quarter. If the network goes, keep tapping: it is sent when the phone is back online.", "",
      link, "", "The link is only for you. It works until the day after the game."].join("\n");
  }

  async function ask(path, body) {
    const res = await (cfg.call || fetch)(`${cfg.apiBase()}/api/admin/ground${path}`, { method: body ? "POST" : "GET", headers: { ...cfg.headers(), "Content-Type": "application/json" }, ...(body ? { body: JSON.stringify(body) } : {}) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "That did not work. Try again.");
    return data;
  }
  /** Do something for a game, then show what the server says about it. */
  async function act(g, path, body, done) {
    try {
      const d = await ask(path, { key: g.key, ...body });
      games = games.map((x) => (x.key === g.key ? d.game : x));
      said[g.key] = done(d) || "";
    } catch (e) { said[g.key] = e.message; }
    draw();
  }

  function state(g) {
    const score = g.score ? `${g.score[0]}–${g.score[1]}` : "";
    if (g.phase === "FT") return ["Full time", score].join(" ");
    if (g.on) return `On now: ${score}, ${PART[g.phase] || g.phase}`;
    if (g.phase) return `Nothing heard for a while: ${score}, ${PART[g.phase] || g.phase}`;
    return g.link ? "Link given" : "";
  }

  function game(g) {
    const token = links[g.key], now = state(g), name = `${g.home_team} v ${g.away_team}`;
    const make = () => act(g, "/link", {}, (d) => { links[g.key] = d.token; });
    return el("div", { class: "gd-game", role: "group", "aria-label": name },
      el("div", { class: "gd-top" }, el("b", {}, name), now && el("span", { class: g.on ? "gd-on" : "" }, now)),
      el("div", { class: "result-meta" }, [g.league_short, when(g.date).time, g.venue].filter(Boolean).join(" · ")),
      token
        ? el("div", { class: "gd-link" },
          el("div", { class: "result-meta" }, `Send this link to one person at the ground. It works until ${at(g.until)} and is shown only now.`),
          el("div", { class: "gd-do" },
            el("a", { class: "gd-btn gd-main", href: `https://wa.me/?text=${encodeURIComponent(message(g, linkOf(token)))}`, target: "_blank", rel: "noopener noreferrer" }, "Send on WhatsApp"),
            el("button", { type: "button", class: "gd-btn", onclick: async () => { try { await navigator.clipboard.writeText(linkOf(token)); said[g.key] = "Copied."; } catch { said[g.key] = linkOf(token); } draw(); } }, "Copy the link"),
            el("a", { class: "gd-btn", href: linkOf(token), target: "_blank", rel: "noopener" }, "Open it here")))
        : g.link && el("div", { class: "result-meta" }, `A link is out${g.by ? `, made by ${g.by}` : ""}. It works until ${at(g.until)}. A new one ends it.`),
      el("div", { class: "gd-do" },
        el("button", { type: "button", class: `gd-btn${token || g.link ? "" : " gd-main"}`, onclick: () => { if (!g.link || window.confirm("Make a new link? The one that is out stops working. What was entered stays.")) make(); } }, g.link ? "New link" : "Make a link"),
        g.link && el("button", { type: "button", class: "gd-btn", onclick: () => {
          if (window.confirm(g.phase && g.phase !== "FT" ? "Take the link back? The game is not live any more, and the goals entered so far go." : "Take the link back?")) { delete links[g.key]; act(g, "/stop", {}, () => "The link does not work any more."); }
        } }, "Take it back")),
      el("div", { class: "result-meta" }, "Live video"),
      el("form", { class: "gd-video", onsubmit: (e) => { e.preventDefault(); const url = (typed[g.key] ?? g.video).trim(); act(g, "/video", { url }, () => { delete typed[g.key]; return url ? "Saved. Fans see “Watch live”." : "The video is off."; }); } },
        el("input", { type: "url", "aria-label": `Live video of ${name}`, placeholder: "YouTube or Facebook address", value: typed[g.key] ?? g.video, oninput: (e) => { typed[g.key] = e.target.value; } }),
        el("button", { type: "submit", class: "gd-btn" }, "Save")),
      said[g.key] && el("div", { class: "gd-said", role: "status" }, said[g.key]));
  }

  function draw() {
    const wanted = find.trim().toLowerCase(), shown = games.filter((g) => !wanted || `${g.home_team} ${g.away_team} ${g.league} ${g.league_short}`.toLowerCase().includes(wanted));
    const days = [];
    shown.forEach((g) => { const { day } = when(g.date); if (days.at(-1)?.[0] !== day) days.push([day, []]); days.at(-1)[1].push(g); });
    box.querySelector(".gd-list").replaceChildren(...(days.length ? days.flatMap(([day, list]) => [el("h3", { class: "gd-day" }, day), ...list.map(game)]) : [el("div", { class: "empty-note" }, wanted ? "No game of that club or league in the next two weeks." : "No games in the next two weeks. A game that the admin adds shows here too.")]));
    box.querySelector(".gd-find").hidden = games.length <= MANY;
  }

  async function load() {
    try { games = (await ask("")).games || []; draw(); } catch (e) { box.querySelector(".gd-list").replaceChildren(el("div", { class: "empty-note" }, e.message)); }
  }

  const STYLE = `.gd-game{padding:14px 0;border-bottom:1px solid var(--border)}.gd-game:last-child{border-bottom:0}.gd-top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 12px;font-size:15px}
.gd-top span{font-size:13px;font-weight:700;color:var(--muted)}.gd-top .gd-on{color:#ff8a8e}.gd-day{margin:18px 0 0;font-size:13px;color:var(--amber)}.gd-do{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.gd-link{margin-top:10px;padding:12px;border:1px solid var(--amber);border-radius:10px}.gd-game .gd-btn{display:inline-flex;align-items:center;justify-content:center;width:auto;min-width:0;min-height:44px;margin:0;padding:8px 16px;border:1px solid var(--border);border-radius:10px;background:transparent;color:var(--text);font:inherit;font-size:13px;font-weight:700;text-decoration:none;cursor:pointer}
.gd-game .gd-main{background:var(--red);border-color:var(--red);color:#fff}.gd-video{display:flex;gap:8px;margin-top:4px}.gd-video input{flex:1;min-width:0;margin:0}.gd-said{margin-top:8px;font-size:13px;font-weight:600;overflow-wrap:anywhere}.gd-game .result-meta{margin-top:4px;font-size:12px;line-height:1.45}.gd-game .gd-do+.result-meta{margin-top:12px}`;

  window.khuGroundLinks = {
    show(where, config) {
      cfg = config;
      if (box !== where) {
        box = where;
        box.replaceChildren(el("style", {}, STYLE), el("input", { class: "gd-find", type: "search", placeholder: "Find a club or league", "aria-label": "Find a club or league", hidden: "", oninput: (e) => { find = e.target.value; draw(); } }),
          el("div", { class: "gd-list" }, el("div", { class: "empty-note" }, "Loading the games…")));
        clearInterval(timer);
        // The score of a game that is on, as long as somebody looks at it and is not typing in it.
        timer = setInterval(() => { if (box.offsetParent && document.visibilityState === "visible" && games.some((g) => g.on || g.link) && !box.contains(document.activeElement?.closest?.("input"))) load(); }, EVERY_MS);
      }
      return load();
    },
  };
})();
