import { useCallback, useEffect, useRef, useState } from "react";
import { clubPhotoUrl, getClubDesk, sendClub, waitingClubPhoto } from "../api";
import { asForm, asPhoto, DAYS, forget, keep, kept, myClubs, NETS } from "../utils/clubDesk";
import { friendlyDate } from "../utils/khuDate";
import { shareText, shareWords } from "../utils/shareCard";
import { buildHash } from "../utils/tabHash";
import EmptyState from "./EmptyState";
import LoadingState from "./LoadingState";
import { PlayerAvatar } from "./PlayerProfile";
import TeamLogo from "./TeamLogo";

const ROLES = ["Coach", "Assistant coach", "Team manager", "Captain", "Chairperson", "Secretary", "Patron"];
const POSITIONS = [["", "–"], ["Goalkeeper", "GK"], ["Defender", "DEF"], ["Midfielder", "MID"], ["Forward", "FWD"]];
const HINT = { website: "www.yourclub.co.ke", instagram: "@yourclub", facebook: "facebook.com/yourclub", tiktok: "@yourclub", x: "@yourclub", youtube: "@yourclub" };
const ABOUT = 600, JOIN = 200;

const problem = (e) => (typeof e.response?.data?.detail === "string" ? e.response.data.detail : e.response ? "Please check what you entered." : "No connection. Nothing was lost: try again when you are online.");

/** A switch with its words. */
const Tick = ({ on, onChange, children }) => <label className="cd-tick"><input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked)} /><span>{children}</span></label>;

/** The photo that is there, and a new one: choose it, look at it, say that everybody agrees, send. part: "photo", or "photo:<player>". */
function Photo({ token, part, now, waits, label, most, busy, said, onSend, onOff }) {
  const [chosen, setChosen] = useState(""), [agreed, setAgreed] = useState(false), [wrong, setWrong] = useState(""), [mine, setMine] = useState("");
  const file = useRef(null);
  useEffect(() => { // what was sent and waits: only this phone and the admin can see it
    if (!waits) { setMine(""); return undefined; }
    let url = "", alive = true;
    waitingClubPhoto(token, part).then((u) => { if (alive) { url = u; setMine(u); } else URL.revokeObjectURL(u); }).catch(() => {});
    return () => { alive = false; if (url) URL.revokeObjectURL(url); };
  }, [token, part, waits]);
  const pick = async (e) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    setWrong(""); setAgreed(false);
    try { setChosen(await asPhoto(f, most)); } catch { setWrong("That file is not a photo. Choose another one."); }
  };
  const send = async () => { if (await onSend(chosen)) { setChosen(""); setAgreed(false); } };
  const shown = chosen || mine || now;
  return (
    <div className="cd-photo">
      {shown ? <img src={shown} alt={label} className={part === "photo" ? "cd-wide" : "cd-round"} /> : <div className="cd-none">No photo yet</div>}
      {!chosen && waits && <p className="cd-waits">Waiting for KHU Live to look at it</p>}
      <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={pick} aria-label={`Choose: ${label}`} />
      {chosen ? (
        <>
          <Tick on={agreed} onChange={setAgreed}>Everybody in this photo agrees to it. For players under 18, a parent agrees too.</Tick>
          <button type="button" className="btn-main" disabled={!agreed || busy} onClick={send}>{busy ? "Sending..." : "Send this photo"}</button>
          <button type="button" className="btn-quiet" onClick={() => setChosen("")}>Not this one</button>
        </>
      ) : (
        <div className="cd-two">
          <button type="button" className="btn-quiet" onClick={() => file.current.click()}>{shown ? "Another photo" : "Choose a photo"}</button>
          {shown && <button type="button" className="btn-quiet" disabled={busy} onClick={onOff}>Take it off</button>}
        </div>
      )}
      {(wrong || said) && <p className="cd-said" role="status">{wrong || said}</p>}
    </div>
  );
}

/** The club in its own words. What is typed stays on the phone until it is sent. */
function Words({ token, desk, busy, said, onSend }) {
  const now = asForm(desk.wait.info?.is || desk.live), as = JSON.stringify(now);
  const [form, setForm] = useState(() => kept(token).draft || now);
  const first = useRef(true);
  useEffect(() => { if (first.current) first.current = false; else setForm(JSON.parse(as)); }, [as]); // sent: the fields as the server put them in order
  const changed = JSON.stringify(form) !== as;
  const set = (more) => { const next = { ...form, ...more }; setForm(next); keep(token, { draft: next }); };
  const rowOf = (list, i, more) => ({ [list]: form[list].map((r, n) => (n === i ? { ...r, ...more } : r)) }), without = (list, i) => ({ [list]: form[list].filter((_, n) => n !== i) });
  const send = async (e) => { e.preventDefault(); if (await onSend(form)) keep(token, { draft: undefined }); };
  const field = (name, label, more = {}) => <label className="pd-field">{label}<input value={form[name]} onChange={(e) => set({ [name]: e.target.value })} {...more} /></label>;
  return (
    <form className="cd-words" onSubmit={send}>
      <label className="pd-field">About the club
        <textarea rows="4" maxLength={ABOUT} value={form.about} onChange={(e) => set({ about: e.target.value })} placeholder="Who you are, where you play, what you have won" />
        <small>{ABOUT - form.about.length} letters left</small>
      </label>
      {field("founded", "Founded in", { inputMode: "numeric", maxLength: 4, placeholder: "1995" })}

      <h3>Training</h3>
      {form.training.map((t, i) => (
        <fieldset key={i}>
          <legend className="sr-only">Training {i + 1}</legend>
          <div className="cd-days">{DAYS.map((d, n) => { const on = t.days.includes(n); return <button key={d} type="button" className={on ? "on" : ""} aria-pressed={on} aria-label={d} onClick={() => set(rowOf("training", i, { days: on ? t.days.filter((x) => x !== n) : [...t.days, n].sort() }))}>{d.slice(0, 2)}</button>; })}</div>
          <div className="cd-two">
            <label className="pd-field">From<input type="time" value={t.from} onChange={(e) => set(rowOf("training", i, { from: e.target.value }))} /></label>
            <label className="pd-field">To<input type="time" value={t.to} onChange={(e) => set(rowOf("training", i, { to: e.target.value }))} /></label>
          </div>
          <label className="pd-field">Ground<input maxLength="60" value={t.place} onChange={(e) => set(rowOf("training", i, { place: e.target.value }))} placeholder="City Park" /></label>
          <button type="button" className="pd-out" onClick={() => set(without("training", i))}>Take this training out</button>
        </fieldset>
      ))}
      {form.training.length < 5 && <button type="button" className="btn-quiet" onClick={() => set({ training: [...form.training, { days: [], from: "", to: "", place: "" }] })}>Add training days</button>}

      <h3>New players</h3>
      <Tick on={form.join} onChange={(join) => set({ join })}>We are looking for players. Your page gets a button “Join the club”.</Tick>
      {form.join && field("join_text", "Who are you looking for?", { maxLength: JOIN, placeholder: "Women of all levels, sticks for beginners" })}

      <h3>People</h3>
      {form.people.map((p, i) => (
        <div key={i} className="cd-person">
          <select aria-label={`Role ${i + 1}`} value={p.role} onChange={(e) => set(rowOf("people", i, { role: e.target.value }))}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
          <input aria-label={`Name ${i + 1}`} maxLength="50" value={p.name} onChange={(e) => set(rowOf("people", i, { name: e.target.value }))} placeholder="Name" />
          <button type="button" aria-label={`Take out ${p.name || `person ${i + 1}`}`} onClick={() => set(without("people", i))}>×</button>
        </div>
      ))}
      {form.people.length < 8 && <button type="button" className="btn-quiet" onClick={() => set({ people: [...form.people, { role: ROLES.find((r) => !form.people.some((p) => p.role === r)) || ROLES[0], name: "" }] })}>Add somebody</button>}

      <h3>How people reach you</h3>
      {field("phone", "Phone number", { type: "tel", maxLength: 20, placeholder: "0712 345 678", autoComplete: "off" })}
      {form.phone && <Tick on={form.whatsapp} onChange={(whatsapp) => set({ whatsapp })}>This number is on WhatsApp</Tick>}
      {field("email", "E-mail", { type: "email", maxLength: 100, autoComplete: "off" })}
      {NETS.map(([n, label]) => <label key={n} className="pd-field">{label}<input value={form.links[n] || ""} maxLength="200" autoCapitalize="none" autoComplete="off" placeholder={HINT[n]} onChange={(e) => set({ links: { ...form.links, [n]: e.target.value } })} /></label>)}
      <p className="cd-open">Everybody can see what you write on this page. Give only numbers and names of people who agree.</p>
      {said && <p className="cd-said" role="status">{said}</p>}
      <button type="submit" className="btn-main" disabled={!changed || busy}>{busy ? "Sending..." : "Send"}</button>
    </form>
  );
}

const Number_ = ({ of, value, onChange }) => <input type="number" inputMode="numeric" min="0" max="99" aria-label={`Number of ${of}`} placeholder="No." value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Math.min(99, Math.max(0, Math.round(Number(e.target.value)))))} />;
const Position = ({ of, value, onChange }) => <select aria-label={`Position of ${of}`} value={value || ""} onChange={(e) => onChange(e.target.value)}>{POSITIONS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}</select>;

/** Shirt numbers, positions, the captain, a photo for each player, and players whom KHU does not list. */
function Players({ token, desk, busy, said, saidPhoto, onSend, onPhoto, onPhotoOff, onRemove }) {
  const wait = desk.wait.numbers?.is || {}, base = Object.fromEntries(desk.players.map((p) => [p.id, { jersey: p.jersey, position: p.position, ...wait.players?.[p.id] }]));
  const captain = wait.captain || desk.players.find((p) => p.captain)?.id || "", as = JSON.stringify([base, captain, wait.add || []]);
  const [rows, setRows] = useState(base), [leader, setLeader] = useState(captain), [add, setAdd] = useState(wait.add || []), [face, setFace] = useState("");
  useEffect(() => { const [b, l, a] = JSON.parse(as); setRows(b); setLeader(l); setAdd(a); }, [as]);
  const set = (id, more) => setRows({ ...rows, [id]: { ...rows[id], ...more } }), setNew = (i, more) => setAdd(add.map((p, n) => (n === i ? { ...p, ...more } : p)));
  const player = desk.players.find((p) => p.id === face), part = `photo:${face}`;
  return (
    <>
      {desk.players.length > 0 ? (
        <>
          <label className="el-title">Captain
            <select className="league-filter-select" value={leader} onChange={(e) => setLeader(e.target.value)}><option value="">–</option>{desk.players.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
          </label>
          <ul className="mr-lg cd-players">
            {desk.players.map((p) => (
              <li key={p.id}>
                <button type="button" className="cd-face" aria-label={`Photo of ${p.name}`} onClick={() => setFace(p.id)}><PlayerAvatar id={p.photo || p.id} name={p.name} hasPhoto={Boolean(p.photo)} size={40} /></button>
                <span>{p.name}{desk.wait[`photo:${p.id}`] && <small>Photo waiting</small>}</span>
                <Number_ of={p.name} value={rows[p.id]?.jersey} onChange={(jersey) => set(p.id, { jersey })} />
                <Position of={p.name} value={rows[p.id]?.position} onChange={(position) => set(p.id, { position })} />
              </li>
            ))}
          </ul>
          <p className="tp-note">These names are on KHU&apos;s list. Tap a picture to send a photo of the player.</p>
        </>
      ) : <p className="ch-lead">KHU lists no players of your club. Add them here.</p>}

      {add.map((p, i) => (
        <div key={i} className="cd-new">
          <input aria-label={`New player ${i + 1}`} maxLength="50" autoComplete="off" value={p.name} onChange={(e) => setNew(i, { name: e.target.value })} placeholder="First and last name" />
          <Number_ of={p.name || `new player ${i + 1}`} value={p.jersey} onChange={(jersey) => setNew(i, { jersey })} />
          <Position of={p.name || `new player ${i + 1}`} value={p.position} onChange={(position) => setNew(i, { position })} />
          <button type="button" aria-label={`Take out ${p.name || `new player ${i + 1}`}`} onClick={() => setAdd(add.filter((_, n) => n !== i))}>×</button>
        </div>
      ))}
      {add.length < 40 && <button type="button" className="btn-quiet cd-add" onClick={() => setAdd([...add, { name: "", jersey: null, position: "" }])}>Add a player</button>}
      {said && <p className="cd-said" role="status">{said}</p>}
      <button type="button" className="btn-main" disabled={busy || JSON.stringify([rows, leader, add.filter((p) => p.name.trim())]) === as} onClick={() => onSend({ players: rows, captain: leader, add })}>{busy ? "Sending..." : "Send"}</button>
      {player && (
        <div className="el-over" onClick={(e) => { if (e.target === e.currentTarget) setFace(""); }}>
          <div className="el-sheet cd-sheet" role="dialog" aria-modal="true" aria-label={`Photo of ${player.name}`}>
            <div className="el-head"><h3>{player.name}</h3><button type="button" className="el-close" onClick={() => setFace("")}>Close</button></div>
            <Photo token={token} part={part} now={player.photo ? clubPhotoUrl(`/api/players/${player.photo}/photo`) : ""} waits={desk.wait[part]?.is} label={`Photo of ${player.name}`} most={900} busy={busy} said={saidPhoto(part)}
              onSend={(photo) => onPhoto(photo, player.id)} onOff={() => onPhotoOff(player.id)} />
            {player.own && <button type="button" className="btn-quiet cd-add" disabled={busy} onClick={async () => { if (window.confirm(`Take ${player.name} off your list?`) && await onRemove(player.id)) setFace(""); }}>Not in our club any more</button>}
          </div>
        </div>
      )}
    </>
  );
}

function Games({ desk, busy, said, onScore }) {
  return (
    <>
      <ul className="mr-lg cd-games">
        {desk.games.map((g) => (
          <li key={g.key}>
            <b>{g.home_team} v {g.away_team}</b>
            <small>{[friendlyDate(g.date), g.venue].filter(Boolean).join(" · ")}</small>
            {g.can ? <button type="button" className="btn-main" disabled={busy} onClick={() => onScore(g.key)}>Enter the score live</button> : g.taken && <small>Somebody has the link to enter the score of this game.</small>}
          </li>
        ))}
      </ul>
      {said && <p className="cd-said" role="status">{said}</p>}
      <p className="tp-note">{desk.scores ? "On the day of a game, one person at the ground can enter goals and cards here. Fans see them at once." : "Would you like to enter the live score of your games yourself? Ask KHU Live to switch it on for your club."}</p>
    </>
  );
}

const TITLES = { info: "About the club", numbers: "Numbers and positions", photo: "Photo of the club" };

function Desk({ token, onOpenTeam, onScore }) {
  const [desk, setDesk] = useState(null), [state, setState] = useState("loading"), [tab, setTab] = useState("club"), [busy, setBusy] = useState(false), [said, setSaid] = useState({}); // {part: the last answer about it}
  const took = useCallback((d) => { setDesk(d); setState("ok"); keep(token, { name: d.club.name, url: d.club.url }); }, [token]);
  const load = useCallback(() => { setState("loading"); getClubDesk(token).then(took).catch((e) => { if (e.response?.status === 401) { forget(token); setState("ended"); } else setState("offline"); }); }, [token, took]);
  useEffect(load, [load]);

  if (state === "ended") return <EmptyState title="This link has ended" message="A new link was made, or it was taken back. Ask KHU Live for the new one." />;
  if (!desk) return state === "offline" ? <><EmptyState title="No connection" message="The page opens as soon as the phone is online." /><button type="button" className="btn-main" onClick={load}>Try again</button></> : <LoadingState message="Opening your club's page..." />;

  const send = async (what, body, part = what, done = "") => {
    setBusy(true); setSaid({});
    try {
      const d = await sendClub(token, what, body);
      took(d);
      setSaid({ [part]: done || (d.trusted ? "Done. Everybody can see it now." : "Sent. It shows on your page once KHU Live has looked at it.") });
      return true;
    } catch (e) {
      if (e.response?.status === 401) { forget(token); setState("ended"); } else setSaid({ [part]: problem(e) });
      return false;
    } finally { setBusy(false); }
  };
  const score = async (key) => {
    setBusy(true); setSaid({});
    try { const { token: link } = await sendClub(token, "score", { key }); onScore(link); } catch (e) { setSaid({ score: problem(e) }); } finally { setBusy(false); }
  };
  const { club } = desk, nameOf = (part) => TITLES[part] || `Photo of ${desk.players.find((p) => part.endsWith(p.id))?.name || "a player"}`;
  const waits = Object.keys(desk.wait), refused = Object.entries(desk.said);
  const share = () => shareWords(shareText(`${club.name} on KHU Live: results, table, players and training days`, ["Our page", buildHash({ overlay: { type: "team", url: club.url, name: club.name, league: club.league_short } })])).catch(() => {});
  return (
    <>
      <header className="cd-top">
        <TeamLogo src={club.logo} name={club.name} className="cd-logo" />
        <div><h2 className="sec-title">{club.name}</h2><p>{club.league}</p></div>
      </header>
      <p className="ch-lead">{desk.trusted ? "This is your club's page to keep up to date. What you send shows at once." : "This is your club's page to keep up to date. KHU Live looks at what you send, then everybody sees it."}</p>
      <div className="cd-two">
        <button type="button" className="btn-quiet" onClick={() => onOpenTeam(club.url, club.name, club.league_short)}>See your page</button>
        <button type="button" className="btn-quiet" onClick={share}>Share your page</button>
      </div>
      {waits.length > 0 && <p className="cd-note"><b>Waiting:</b> {waits.map(nameOf).join(", ")}</p>}
      {refused.map(([part, why]) => <p key={part} className="cd-note"><b>Not taken: {nameOf(part)}.</b> {why || "Please send something else."}</p>)}

      <div className="tp-tabs" role="tablist" aria-label="Parts of your page">
        {[["club", "The club"], ["players", desk.players.length ? `Players (${desk.players.length})` : "Players"], ...(desk.games.length ? [["games", "Games"]] : [])].map(([k, label]) => <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => { setTab(k); setSaid({}); }}>{label}</button>)}
      </div>
      {tab === "club" && (
        <>
          <h3 className="cd-h">Photo of the club</h3>
          <Photo token={token} part="photo" now={desk.photo && clubPhotoUrl(desk.photo)} waits={desk.wait.photo?.is} label={`${club.name}, team photo`} most={1600} busy={busy} said={said.photo}
            onSend={(photo) => send("photo", { photo, agreed: true })} onOff={() => send("photo", {}, "photo", "The photo is off.")} />
          <Words key={token} token={token} desk={desk} busy={busy} said={said.info} onSend={(form) => send("info", form)} />
        </>
      )}
      {tab === "players" && <Players token={token} desk={desk} busy={busy} said={said.numbers} saidPhoto={(part) => said[part]} onSend={(body) => send("numbers", body)}
        onPhoto={(photo, player) => send("photo", { photo, player, agreed: true }, `photo:${player}`)} onPhotoOff={(player) => send("photo", { player }, `photo:${player}`, "The photo is off.")}
        onRemove={(player) => send("remove", { player }, "numbers", "Taken off your list.")} />}
      {tab === "games" && <Games desk={desk} busy={busy} said={said.score} onScore={score} />}
    </>
  );
}

/** The page a club keeps up to date itself. token: the key from the link, which the address loses at once and the phone keeps. */
export default function ClubDesk({ token, onOpenTeam, onScore, onBack }) {
  const mine = myClubs(), [key, setKey] = useState(token || (mine.length === 1 ? mine[0].key : ""));
  useEffect(() => { if (token) setKey(token); }, [token]);
  return (
    <div className="section cd">
      <button className="back-btn" onClick={onBack}>← Back</button>
      {key ? <Desk key={key} token={key} onOpenTeam={onOpenTeam} onScore={onScore} /> : mine.length ? (
        <>
          <div className="sec-head"><h2 className="sec-title">Your clubs</h2></div>
          <div className="cd-list">{mine.map((c) => <button key={c.key} type="button" className="btn-quiet" onClick={() => setKey(c.key)}>{c.name}</button>)}</div>
        </>
      ) : <EmptyState title="Open the link you were sent" message="Each club has a link of its own. If you run a club, ask for yours at the bottom of its page in the app." />}
    </div>
  );
}
