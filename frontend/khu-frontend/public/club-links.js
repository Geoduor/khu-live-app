/**
 * "Clubs" on admin.html: what clubs have sent and waits to be looked at, and the link with which a club keeps its own page
 * up to date (backend: main.py, "CLUB PAGES").
 *
 * A link is the key to one club's page. The server tells it once and keeps only its fingerprint, so it shows here until the
 * page is left. Text from the API is only ever set as text; photos come with the login and are shown from this page's memory.
 *
 * Use: khuClubs.show(element, { apiBase, headers, badge })   headers(): the login; badge: where the number that waits goes.
 *      khuClubs.count(config)   only that number
 */
(function () {
  "use strict";
  const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const NETS = { website: "Website", instagram: "Instagram", facebook: "Facebook", tiktok: "TikTok", x: "X", youtube: "YouTube" };
  const FIELDS = [["about", "About"], ["founded", "Founded"], ["training", "Training"], ["join", "Looking for players"], ["people", "People"], ["phone", "Phone"], ["email", "E-mail"], ["links", "Links"]];
  let box = null, cfg = null, data = { clubs: [], waiting: [] }, find = "", note = "";
  const links = {}, said = {}, photos = {}; // by club: the link made here, the last answer; by club and part: a photo's address in memory

  function el(tag, props, ...kids) {
    const n = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => {
      if (k === "class") n.className = v;
      else if (k === "value") n.value = v;
      else if (k === "checked") n.checked = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (v !== undefined && v !== null && v !== false) n.setAttribute(k, v === true ? "" : v);
    });
    n.append(...kids.flat().filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
    return n;
  }
  const when = (s) => { const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d:\d\d)/.exec(s || ""); return m ? `${+m[3]} ${MONTHS[m[2] - 1]}, ${m[4]}` : ""; };
  const linkOf = (token) => `${window.location.origin}/#/?o=club&k=${token}`;

  async function ask(path, body) {
    const res = await fetch(`${cfg.apiBase()}/api/admin/clubs${path}`, { method: body ? "POST" : "GET", headers: { ...cfg.headers(), "Content-Type": "application/json" }, ...(body ? { body: JSON.stringify(body) } : {}) });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof d.detail === "string" ? d.detail : "That did not work. Try again.");
    return d;
  }
  function took(d) {
    if (d.clubs) data = d;
    const n = data.waiting.reduce((sum, w) => sum + w.items.length, 0);
    if (cfg.badge) { cfg.badge.textContent = n || ""; cfg.badge.hidden = !n; }
  }
  /** Do something for a club, then show what the server says. */
  async function act(id, path, body, done) {
    try { const d = await ask(path, { club: id, ...body }); took(d); said[id] = done ? done(d) || "" : ""; } catch (e) { said[id] = e.message; }
    draw();
  }

  // ── What waits ──
  const training = (t) => [t.days.map((d) => DAYS[d]).join(", "), [t.from, t.to].filter(Boolean).join("–"), t.place].filter(Boolean).join(" · ");
  function words(info, key) {
    const v = info[key];
    if (key === "training") return (v || []).map(training).join("\n");
    if (key === "join") return v ? `Yes. ${info.join_text || ""}` : "";
    if (key === "people") return (v || []).map((p) => `${p.role}: ${p.name}`).join("\n");
    if (key === "phone") return v ? `${v}${info.whatsapp ? ", on WhatsApp" : ""}` : "";
    if (key === "links") return Object.entries(v || {}).map(([n, u]) => `${NETS[n]}: ${u}`).join("\n");
    return String(v || "");
  }
  const details = (p) => [p.jersey == null ? "no number" : `No. ${p.jersey}`, p.position || "no position"].join(", ");
  function photo(id, part) {
    const at = `${id}|${part}`, img = el("img", { class: part === "photo" ? "cl-wide" : "cl-round", alt: "The photo that waits" });
    if (photos[at]) img.src = photos[at];
    else fetch(`${cfg.apiBase()}/api/admin/clubs/${id}/waiting?part=${encodeURIComponent(part)}`, { headers: cfg.headers() }).then((r) => (r.ok ? r.blob() : null)).then((b) => { if (b) img.src = photos[at] = URL.createObjectURL(b); });
    return img;
  }
  function item(w, i) {
    const say = (ok) => {
      const why = ok ? "" : window.prompt("Why not? The club reads this. You can leave it empty.", "");
      if (why === null) return;
      delete photos[`${w.club}|${i.part}`];
      act(w.club, "/answer", { part: i.part, ok, why: (why || "").slice(0, 200) }, () => (ok ? `${i.title}: everybody sees it now.` : `${i.title}: not taken.`));
    };
    const rows = i.part === "info" ? FIELDS.map(([k, label]) => [label, words(i.was, k), words(i.now, k)]).filter(([, was, now]) => was !== now).map(([label, was, now]) => el("div", { class: "cl-field" }, el("b", {}, label), el("span", {}, now || "(taken out)"), was && el("small", {}, `Before: ${was}`)))
      : i.part === "numbers" ? [...i.players.map((p) => el("div", { class: "cl-field" }, el("b", {}, p.name), el("span", {}, `${p.was ? "" : "New player. "}${details(p.now)}`), p.was && el("small", {}, `Before: ${details(p.was)}`))), i.captain && el("div", { class: "cl-field" }, el("b", {}, "Captain"), el("span", {}, i.captain))]
        : [photo(w.club, i.part)];
    return el("div", { class: "cl-item", role: "group", "aria-label": `${i.title}, ${w.name}` }, el("div", { class: "cl-top" }, el("b", {}, i.title), el("span", {}, when(i.at))), rows,
      el("div", { class: "cl-do" }, el("button", { type: "button", class: "cl-btn cl-main", onclick: () => say(true) }, "Show it to everybody"), el("button", { type: "button", class: "cl-btn", onclick: () => say(false) }, "Not this one")));
  }

  // ── The clubs ──
  function message(c, link) {
    return [`The page of ${c.name} on KHU Live is yours to keep up to date: team photo, training days, contacts, shirt numbers, positions and photos of the players.`, "",
      "Open this link on your phone:", link, "", "It is the key to your club's page, so give it only to people who may change the page."].join("\n");
  }
  function club(c) {
    const token = links[c.id], tick = (key, label) => el("label", { class: "cl-tick" }, el("input", { type: "checkbox", checked: c[key], onchange: (e) => act(c.id, "/rights", { [key]: e.target.checked }) }), el("span", {}, label));
    return el("div", { class: "cl-club", role: "group", "aria-label": c.name },
      el("div", { class: "cl-top" }, el("b", {}, c.name), el("span", {}, c.league_short)),
      c.link && el("div", { class: "result-meta" }, `Link made ${when(c.given)}. ${c.seen ? `Last opened ${when(c.seen)}.` : "Not opened yet."}`),
      token && el("div", { class: "cl-link" },
        el("div", { class: "result-meta" }, "Send this link to the person who keeps the club's page. It is shown only now."),
        el("div", { class: "cl-do" },
          el("a", { class: "cl-btn cl-main", href: `https://wa.me/?text=${encodeURIComponent(message(c, linkOf(token)))}`, target: "_blank", rel: "noopener noreferrer" }, "Send on WhatsApp"),
          el("button", { type: "button", class: "cl-btn", onclick: async () => { try { await navigator.clipboard.writeText(linkOf(token)); said[c.id] = "Copied."; } catch { said[c.id] = linkOf(token); } draw(); } }, "Copy the link"))),
      c.link && [tick("trusted", "Trusted: what this club sends shows at once"), tick("scores", "May enter the live scores of its own games")],
      el("div", { class: "cl-do" },
        el("button", { type: "button", class: `cl-btn${token || c.link ? "" : " cl-main"}`, onclick: () => { if (!c.link || window.confirm("Make a new link? The one that is out stops working. What the club wrote stays.")) act(c.id, "/link", {}, (d) => { links[c.id] = d.token; }); } }, c.link ? "New link" : "Make a link"),
        c.link && el("button", { type: "button", class: "cl-btn", onclick: () => { if (window.confirm("Take the link back? What the club wrote stays.")) { delete links[c.id]; act(c.id, "/stop", {}, () => "The link does not work any more."); } } }, "Take it back")),
      said[c.id] && !data.waiting.some((w) => w.club === c.id) && el("div", { class: "cl-said", role: "status" }, said[c.id]));
  }

  // ── An alert on this phone when something waits ──
  const KEY = "khu_admin_alerts";
  const alertsOn = () => { try { return localStorage.getItem(KEY) === "1"; } catch { return false; } };
  async function alerts(on) {
    note = "";
    try {
      if (!("serviceWorker" in navigator) || !("PushManager" in window) || typeof Notification === "undefined") throw new Error("This browser cannot get alerts.");
      if (on && (await Notification.requestPermission()) !== "granted") throw new Error("Alerts are blocked. Allow notifications for khulive.co.ke in the browser's settings.");
      await navigator.serviceWorker.register("/service-worker.js");
      const reg = await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (!sub && on) {
        const { publicKey } = await (await fetch(`${cfg.apiBase()}/api/push/vapid-public-key`)).json();
        const raw = atob((publicKey + "=".repeat((4 - (publicKey.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
        sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(raw, (c) => c.charCodeAt(0)) });
        await fetch(`${cfg.apiBase()}/api/push/subscribe`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...sub.toJSON(), favoriteTeams: [], follows: { only: true } }) });
      }
      if (sub) await ask("/alerts", { endpoint: sub.endpoint, on });
      try { localStorage.setItem(KEY, on ? "1" : "0"); } catch { /* shown as off next time */ }
      note = on ? "This phone gets an alert when a club has sent something." : "No more alerts here.";
    } catch (e) { note = e.message; }
    draw();
  }

  function draw() {
    const wanted = find.trim().toLowerCase(), has = data.clubs.filter((c) => c.link || links[c.id]);
    const shown = wanted ? data.clubs.filter((c) => `${c.name} ${c.league} ${c.league_short}`.toLowerCase().includes(wanted)) : has;
    box.querySelector(".cl-waiting").replaceChildren(...(data.waiting.length ? data.waiting.map((w) => el("div", {}, el("h3", { class: "cl-name" }, `${w.name}, ${w.league}`), w.items.map((i) => item(w, i)), said[w.club] && el("div", { class: "cl-said", role: "status" }, said[w.club]))) : [el("div", { class: "empty-note" }, "Nothing waits.")]));
    box.querySelector(".cl-alerts").replaceChildren(el("label", { class: "cl-tick" }, el("input", { type: "checkbox", checked: alertsOn(), onchange: (e) => alerts(e.target.checked) }), el("span", {}, "Alert this phone when a club has sent something")), ...(note ? [el("div", { class: "cl-said", role: "status" }, note)] : []));
    box.querySelector(".cl-list").replaceChildren(...(shown.length ? shown.slice(0, 80).map(club) : [el("div", { class: "empty-note" }, wanted ? "No club of that name this season." : "No club has a link yet. Type a club's name above to make one.")]));
  }

  const STYLE = `.cl-name{margin:16px 0 0;font-size:15px}.cl-item,.cl-club{padding:14px 0;border-bottom:1px solid var(--border)}.cl-top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 12px;font-size:15px}.cl-top span{font-size:13px;color:var(--muted)}
.cl-field{margin-top:8px;font-size:14px;line-height:1.45;white-space:pre-line;overflow-wrap:anywhere}.cl-field b{display:block;font-size:12px;color:var(--muted)}.cl-field span,.cl-field small{display:block}.cl-field small{margin-top:2px;color:var(--muted)}
.cl-wide{display:block;width:100%;max-width:480px;aspect-ratio:16/9;margin-top:10px;border-radius:10px;object-fit:cover;background:var(--border)}.cl-round{display:block;width:160px;height:160px;margin-top:10px;border-radius:50%;object-fit:cover;background:var(--border)}
.cl-do{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}.cl-link{margin-top:10px;padding:12px;border:1px solid var(--amber);border-radius:10px}.cl-box .cl-btn{display:inline-flex;align-items:center;justify-content:center;width:auto;min-width:0;min-height:44px;margin:0;padding:8px 16px;border:1px solid var(--border);border-radius:10px;background:transparent;color:var(--text);font:inherit;font-size:13px;font-weight:700;text-decoration:none;cursor:pointer}
.cl-box .cl-main{background:var(--red);border-color:var(--red);color:#fff}.cl-tick{display:flex;align-items:center;gap:10px;min-height:44px;margin:0;font-size:14px;font-weight:500;color:inherit}.cl-tick input{flex:none;width:20px;height:20px;margin:0}.cl-said{margin-top:8px;font-size:13px;font-weight:600;overflow-wrap:anywhere}`;

  async function load() {
    try { took(await ask("")); draw(); } catch (e) { box.querySelector(".cl-waiting").replaceChildren(el("div", { class: "empty-note" }, e.message)); }
  }
  window.khuClubs = {
    count(config) { cfg = config; return ask("").then(took).catch(() => {}); },
    show(where, config) {
      cfg = config;
      if (box !== where) {
        box = where;
        box.classList.add("cl-box");
        box.replaceChildren(el("style", {}, STYLE), el("div", { class: "section-title" }, "Waiting for you"), el("div", { class: "cl-alerts" }), el("div", { class: "cl-waiting" }, el("div", { class: "empty-note" }, "Loading…")),
          el("div", { class: "section-title", style: "margin-top:28px" }, "Clubs with a link"), el("input", { type: "search", placeholder: "Find a club to give it a link", "aria-label": "Find a club", oninput: (e) => { find = e.target.value; draw(); } }), el("div", { class: "cl-list" }));
      }
      return load();
    },
  };
})();
