import { useEffect, useMemo, useRef, useState } from "react";
import { getKenyaTeam, getSearchIndex, getTeamProfile, peekKenyaTeam, peekSearchIndex, peekTeamProfile, playerPhotoUrl, fullLogoUrl, teamLogoUrl } from "../api";
import { SHAPES, SUBS, empty, idOf, missing, put, save, saved, spots, twoLines } from "../utils/eleven";
import { elevenCard } from "../utils/elevenCard";
import { flagFor } from "../utils/flags";
import { KENYA } from "../utils/kenya";
import { friendlyDate } from "../utils/khuDate";
import { fits, fold } from "../utils/search";
import { slug } from "../utils/shareCard";
import { buildHash } from "../utils/tabHash";
import ErrorState from "./ErrorState";
import LoadingState from "./LoadingState";
import PictureSet from "./PictureSet";
import { PlayerAvatar } from "./PlayerProfile";

const MINE = "My eleven", START = "Starting eleven", SEASON = "Team of the season";
const women = (league) => /^[A-Z]{2}W|women/.test(league || ""); // its code or its key

/** Who can be chosen: [[title, players]] for the list, and everybody else for when a name is typed. */
function pool({ side, data, index, league }) {
  const seen = new Set();
  const once = (list) => list.filter((p) => { const id = idOf(p); if (seen.has(id)) return false; seen.add(id); return true; });
  const ofClub = Object.fromEntries((index?.clubs || []).map((c) => [`${c.name}|${women(c.league)}`, c.logo])), mine = side ? side.startsWith("women") : women(league);
  const plays = (club) => `${club}|${mine}` in ofClub || !(`${club}|${!mine}` in ofClub); // of the same half of hockey, as far as we know
  const clubOf = Object.fromEntries((index?.players || []).map(([id, , club]) => [id, { club, crest: ofClub[`${club}|${mine}`] || "" }]));
  const groups = side
    ? [["Kenya's squads", once((data?.events || []).filter((e) => e.squad && !e.five).flatMap((e) => e.squad.map((p) => ({ id: p.player || "", name: p.name, gk: p.gk, ...clubOf[p.player], sub: clubOf[p.player]?.club || e.name }))))]]
    : [["This season", once((data?.squad || []).map((p) => ({ id: p.player_id, name: p.player_name, no: p.jersey, photo: p.has_photo, sub: p.jersey != null ? `Number ${p.jersey}` : "" })))],
      ["Earlier seasons", once((data?.squad_before || []).map((p) => ({ id: p.player_id, name: p.player_name, photo: p.has_photo, sub: p.season ? `Last listed in ${p.season}` : "" })))]];
  const others = once((index?.players || []).filter(([, , club]) => plays(club)).map(([id, name, club, season, photo]) => ({ id, name, photo: Boolean(photo), club, crest: ofClub[`${club}|${mine}`] || "", sub: [club, season !== index.players[0][3] && season].filter(Boolean).join(", ") })));
  return { groups: groups.filter(([, list]) => list.length), others };
}

/** The list to choose somebody from, over the page. at: the place, 0–10 or "bench". */
function Choose({ role, now, captain, groups, others, taken, onPick, onCaptain, onClose }) {
  const [text, setText] = useState("");
  const box = useRef(null);
  useEffect(() => {
    const before = document.activeElement, onKey = (e) => { if (e.key === "Escape") onClose(); };
    box.current?.focus();
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); before?.focus?.(); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps -- once, when it opens
  const typed = fold(text).split(" ").filter(Boolean), wanted = text.trim().replace(/\s+/g, " ");
  const looking = typed.join("").length > 1;
  const found = (list) => list.map((p) => [fits(typed, p.name), p]).filter(([n]) => n).sort((a, b) => b[0] - a[0]).map(([, p]) => p).slice(0, 20);
  const keepersFirst = (list) => (role === "Goalkeeper" ? [...list].sort((a, b) => Boolean(b.gk) - Boolean(a.gk)) : list);
  const shown = looking ? [...groups, ["Other players", others]].map(([title, list]) => [title, found(list)]).filter(([, list]) => list.length) : groups.map(([title, list]) => [title, keepersFirst(list)]);
  const known = shown.some(([, list]) => list.some((p) => fold(p.name) === fold(wanted)));
  return (
    <div className="el-over" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="el-sheet" role="dialog" aria-modal="true" aria-label={`Choose: ${role}`} tabIndex={-1} ref={box}>
        <div className="el-head"><h3>{role}</h3><button type="button" className="el-close" onClick={onClose}>Close</button></div>
        {now && (
          <div className="el-now">
            <PlayerAvatar id={now.id} name={now.name} hasPhoto={now.photo} size={40} />
            <b>{now.name}</b>
            <button type="button" className={captain ? "on" : ""} aria-pressed={captain} onClick={onCaptain}>Captain</button>
            <button type="button" onClick={() => onPick(null)}>Take out</button>
          </div>
        )}
        <input className="onboarding-search" type="search" enterKeyHint="done" maxLength={40} placeholder="Find a player, or type a name" aria-label="Find a player, or type a name" value={text} onChange={(e) => setText(e.target.value)} />
        <div className="el-list">
          {shown.map(([title, list]) => (
            <section key={title} aria-label={title}>
              <h4>{title}</h4>
              <ul className="st-list">
                {list.map((p) => (
                  <li key={idOf(p)}>
                    <button type="button" className="st-row" onClick={() => onPick(p)}>
                      <PlayerAvatar id={p.id} name={p.name} hasPhoto={p.photo} size={32} />
                      <span className="st-who"><b>{p.name}</b><small>{taken.has(idOf(p)) ? "In your team" : p.sub}</small></span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {looking && !known && wanted.length > 1 && <button type="button" className="btn-quiet el-typed" onClick={() => onPick({ id: "", name: wanted })}>Use &ldquo;{wanted}&rdquo;</button>}
          {!looking && !shown.length && <p className="rv-note">KHU has no list of this club&apos;s players. Type the names.</p>}
        </div>
      </div>
    </div>
  );
}

const LINES = ( // our half of a pitch and a little more, in metres, our goal at the bottom
  <svg viewBox="0 0 55 68.75" preserveAspectRatio="xMidYMax meet" aria-hidden="true">
    <path d="M.5-40V66H54.5V-40M.5 43.1H54.5M.5 20.3H54.5M11.04 66A14.63 14.63 0 0 1 25.67 51.37H29.33A14.63 14.63 0 0 1 43.96 66M25.67 66V67.2H29.33V66" />
    <path d="M6.04 66A19.63 19.63 0 0 1 25.67 46.37H29.33A19.63 19.63 0 0 1 48.96 66" strokeDasharray="1.4 1.9" />
  </svg>
);

/** Pick an eleven and share it as a picture: a club's (url, name and league as on its page) or Kenya's (side: "women", "men-u21"). It stays on this phone. */
export default function Eleven({ url = "", name: given = "", league = "", side = "", onBack }) {
  const [data, setData] = useState(() => (side ? peekKenyaTeam(side) : peekTeamProfile(url, given, league)));
  const [index, setIndex] = useState(() => peekSearchIndex());
  const [failed, setFailed] = useState(false);
  const key = side ? `kenya:${side}` : `${given}|${women(league) ? "women" : "men"}`;
  const [team, setTeam] = useState(() => saved(key));
  const [at, setAt] = useState(null); // the place being filled
  const [undo, setUndo] = useState(null);
  const [step, setStep] = useState("team"); // then "picture"
  const [title, setTitle] = useState(MINE);

  useEffect(() => {
    let alive = true;
    (side ? getKenyaTeam(side) : getTeamProfile(url, given, league)).then((d) => { if (alive) setData(d); }).catch(() => { if (alive) setFailed(true); });
    getSearchIndex().then((d) => { if (alive) setIndex(d); }).catch(() => {});
    return () => { alive = false; };
  }, [side, url, given, league]);

  const change = (next) => { setTeam(next); save(key, next); setUndo(null); };
  const from = useMemo(() => pool({ side, data, index, league: data?.league_short || league }), [side, data, index, league]);
  const name = side ? data?.name || KENYA : data?.team_name || given;
  const taken = new Set([...team.places, ...team.bench].filter(Boolean).map(idOf));
  const where = spots(team.shape), left = missing(team);
  const games = (data?.upcoming_fixtures || []).slice(0, 3).map((f) => `${START} v ${f.opponent}, ${friendlyDate(f.date).split(" · ")[0]}`);
  const cards = useMemo(() => {
    if (step !== "picture") return [];
    const clubs = new Set(team.places.map((p) => p?.club || ""));
    const [head, game] = title.startsWith(`${START} v `) ? [START, title.slice(START.length + 1)] : [title, ""];
    const crest = side ? flagFor(KENYA) : [fullLogoUrl(data?.logo_url), teamLogoUrl(data?.logo_url)];
    return [elevenCard({ team, title: head, name, about: [game, team.shape].filter(Boolean).join(", "), crest,
      picture: (p) => (p.photo && p.id ? playerPhotoUrl(p.id) : clubs.size > 1 && p.crest ? teamLogoUrl(p.crest) : "") })];
  }, [step, team, title, name, side, data]);

  if (step === "picture") {
    return (
      <div className="section">
        <button className="back-btn" onClick={() => setStep("team")}>← Change the team</button>
        <div className="sec-head"><h2 className="sec-title">{name}</h2></div>
        <label className="el-title">Title
          <select className="league-filter-select" value={title} onChange={(e) => setTitle(e.target.value)}>
            {[MINE, START, ...games, SEASON].map((t) => <option key={t}>{t}</option>)}
          </select>
        </label>
        <PictureSet cards={cards} file={slug(`${title} ${name}`)} text={`${title}: ${name}`} link={["Pick yours", buildHash({ overlay: { type: "eleven", ...(side ? { side } : { name, league }) } })]} />
      </div>
    );
  }
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h2 className="sec-title">Pick your eleven</h2></div>
      <p className="rv-who">{name}</p>
      {!data && !failed ? <LoadingState message="Loading the players..." /> : !data ? <ErrorState title="Could not load the players" message="Check your internet connection and try again." /> : (
        <>
          <div className="st-kinds el-shapes" role="group" aria-label="Formation">
            {SHAPES.map((s) => <button key={s} type="button" className={team.shape === s ? "on" : ""} aria-pressed={team.shape === s} onClick={() => change({ ...team, shape: s })}>{s}</button>)}
          </div>
          <div className="el-pitch">
            {LINES}
            {where.map((w, i) => {
              const p = team.places[i], [first, last] = twoLines(p?.name);
              return (
                <button key={i} type="button" className={`el-spot${p ? "" : " el-empty"}${i ? "" : " el-keeper"}`} style={{ left: `${w.x * 100}%`, top: `${w.y * 100}%` }} aria-label={p ? `${w.role}: ${p.name}. Change` : `${w.role}. Choose a player`} onClick={() => setAt(i)}>
                  <span className="el-shirt">
                    {p?.photo ? <PlayerAvatar id={p.id} name={p.name} hasPhoto size={44} /> : p ? p.no ?? twoLines(p.name).map((n) => n[0]).join("").toUpperCase() : "+"}
                    {p && idOf(p) === team.captain && <i className="el-c">C</i>}
                  </span>
                  {p ? <><small>{first}</small><b>{last}</b></> : <small>{w.code}</small>}
                </button>
              );
            })}
          </div>
          <section className="el-bench" aria-label="Substitutes">
            <h3>Substitutes</h3>
            <ul>
              {team.bench.map((p) => <li key={idOf(p)}><button type="button" aria-label={`Take out ${p.name}`} onClick={() => change({ ...team, bench: team.bench.filter((x) => x !== p) })}>{p.name}<span aria-hidden="true">×</span></button></li>)}
              {team.bench.length < SUBS && <li><button type="button" className="el-add" onClick={() => setAt("bench")}>Add</button></li>}
            </ul>
          </section>
          <button type="button" className="btn-main" disabled={left > 0} onClick={() => { setStep("picture"); window.scrollTo(0, 0); }}>
            {left > 0 ? `${left} more ${left === 1 ? "player" : "players"} to choose` : "Make the picture"}
          </button>
          {taken.size > 0 && <button type="button" className="btn-quiet rv-one" onClick={() => { const was = team; change({ ...empty(), shape: team.shape }); setUndo(was); }}>Start again</button>}
          {undo && <button type="button" className="btn-quiet rv-one" onClick={() => change(undo)}>Bring my team back</button>}
          <p className="tp-note">Your team stays on this phone.</p>
        </>
      )}
      {at !== null && (
        <Choose role={at === "bench" ? "Substitute" : where[at].role} now={at === "bench" ? null : team.places[at]} captain={at !== "bench" && team.places[at] && idOf(team.places[at]) === team.captain}
          groups={from.groups} others={from.others} taken={taken} onClose={() => setAt(null)}
          onCaptain={() => change({ ...team, captain: idOf(team.places[at]) === team.captain ? "" : idOf(team.places[at]) })}
          onPick={(p) => { change(put(team, at, p && { id: p.id, name: p.name, ...(p.no != null ? { no: p.no } : {}), ...(p.photo ? { photo: true } : {}), ...(p.club ? { club: p.club, crest: p.crest } : {}) })); setAt(null); }} />
      )}
    </div>
  );
}
