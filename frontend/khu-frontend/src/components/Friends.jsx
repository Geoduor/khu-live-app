import { Fragment, useEffect, useState } from "react";
import { forgetPredictions, getGroup, joinGroup, leaveGroup, makeGroup, removeFromGroup } from "../api";
import { friendlyDate } from "../utils/khuDate";
import { ordinal } from "../utils/ordinal";
import { becomePlayer, keepNick, nick, playerNumber, pointsText } from "../utils/predict";
import { shareText, shareWords } from "../utils/shareCard";
import { buildHash } from "../utils/tabHash";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import FriendTeam from "./FriendTeam";
import LoadingState from "./LoadingState";

/*
 * What the two games, the score predictions (Predict.jsx) and fantasy hockey (Fantasy.jsx), have in common: the groups of
 * friends, which are the same in both, and the player behind this phone. Only fans who are in a group see each other's names,
 * and what the others predicted or whom they picked only once a game, or the week, has started.
 */
const LOOK_MS = 60000;
export const NOTE = { awarded: "Awarded by the organisers, so no points", cancelled: "Not played, so no points" };
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
export const periods = (now = new Date()) => [["month", MONTHS[now.getMonth()]], ["year", String(now.getFullYear())]];
export const reason = (e) => (e.response?.status === 400 || e.response?.status === 404 ? e.response.data?.detail : "") || "That did not get through. Check your internet connection and try again.";
const GAMES = {
  predict: {
    name: "Predictions", table: "month", empty: "Everybody in a group predicts the same games. The table shows who knows hockey best.",
    about: (people, one) => `${people} in this group ${one ? "predicts" : "predict"} hockey scores: 3 points for the exact score, 1 for the right result.`,
    seen: "once a game has started, what you predicted for it", invite: "Predict the hockey scores with us",
  },
  fantasy: {
    name: "Fantasy", table: "season", empty: "Everybody in a group picks a team of eleven. The table shows whose players do best.",
    about: (people, one) => `${people} in this group ${one ? "plays" : "play"} fantasy hockey: pick eleven players of a league, and they score points for you in the real games.`,
    seen: "once a week has started, your team", invite: "Play fantasy hockey with us",
  },
};

/** Buttons of which one is on. */
export function Kinds({ list, value, onPick, label }) {
  return (
    <div className="st-kinds nw-kinds" role="group" aria-label={label}>
      {list.map(([k, text]) => <button key={k} type="button" className={k === value ? "on" : ""} aria-pressed={k === value} onClick={() => onPick(k)}>{text}</button>)}
    </div>
  );
}

/** The pages of a game, or its two tables: [[key, name]]. */
export function Pages({ list, value, onPick, label }) {
  return (
    <div className="seg pd-seg" role="group" aria-label={label}>
      {list.map(([k, text]) => <button key={k} type="button" className={k === value ? "active" : ""} aria-pressed={k === value} onClick={() => onPick(k)}>{text}</button>)}
    </div>
  );
}

function Field({ label, value, onChange, max, ...more }) {
  return <label className="pd-field">{label}<input type="text" value={value} maxLength={max} autoComplete="off" onChange={(e) => onChange(e.target.value)} {...more} /></label>;
}

/** What is typed goes out with `save`; it says what went wrong, or goes on by itself. */
function Form({ title, action, busyText, save, onCancel, children }) {
  const [busy, setBusy] = useState(false), [problem, setProblem] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setProblem("");
    try { await save(); } catch (err) { setProblem(reason(err)); setBusy(false); }
  };
  return (
    <form className="mr-lg pd-form" onSubmit={submit} aria-label={title}>
      <h3>{title}</h3>
      {children}
      {problem && <p className="pd-problem" role="alert">{problem}</p>}
      <button type="submit" className="btn-main" disabled={busy}>{busy ? busyText : action}</button>
      {onCancel && <button type="button" className="btn-quiet" onClick={onCancel}>Cancel</button>}
    </form>
  );
}

const placeText = (s, of) => (s?.games || s?.points ? `${ordinal(s.place)} of ${of}` : `${of} ${of === 1 ? "person" : "people"}`);

/** The groups somebody is in, and the way into one. me: {groups, off}, null while loading; game: whose table shows, "predict" or "fantasy". */
export function Groups({ me, game, onShow }) {
  const [form, setForm] = useState(""), [name, setName] = useState(""), [who, setWho] = useState(nick), [code, setCode] = useState("");
  const { table, empty } = GAMES[game];
  if (!me) return <LoadingState message="Loading your groups..." />;
  if (form === "new") {
    return (
      <Form title="Make a group" action="Make the group" busyText="Making it..." onCancel={() => setForm("")}
        save={async () => { const g = await makeGroup(playerNumber(true), name, who); keepNick(who.trim()); onShow({ code: g.code }); }}>
        <Field label="Name of the group" value={name} onChange={setName} max={30} required />
        <Field label="Your name in it" value={who} onChange={setWho} max={20} required />
      </Form>
    );
  }
  if (form === "code") {
    return (
      <Form title="Join with a code" action="Find the group" busyText="Looking..." onCancel={() => setForm("")}
        save={async () => { const g = await getGroup(playerNumber(), code.trim()); onShow({ code: g.code }); }}>
        <Field label="The group's code" value={code} onChange={(v) => setCode(v.toUpperCase())} max={6} autoCapitalize="characters" required />
      </Form>
    );
  }
  return (
    <>
      {me.off && <p className="ch-lead" role="status">Your groups did not load. Check your internet connection.</p>}
      {me.groups.length > 0 ? (
        <div className="mr-lg">
          <ul className="st-list">
            {me.groups.map((g) => (
              <li key={g.code}>
                <button type="button" className="st-row" onClick={() => onShow({ code: g.code })}>
                  <span className="st-who"><b>{g.name}</b><small>{placeText(g[table], g[table].of)}</small></span>
                  <span className="st-value"><b>{g[table].points}</b><small>{game === "predict" ? periods()[0][1] : "Season"}</small></span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : !me.off && <EmptyState title="Play against your friends" message={empty} />}
      <button type="button" className="btn-main pd-wide" onClick={() => setForm("new")}>Make a group</button>
      <button type="button" className="btn-quiet pd-wide" onClick={() => setForm("code")}>I have a code</button>
    </>
  );
}

export const Score = ({ s }) => `${s[0]}–${s[1]}`;
const got = (p) => (p == null ? "–" : pointsText(p));

export const LEAGUE_WORDS = { PLM: "Premier Men", PLW: "Premier Women", SLM: "Super Men", SLW: "Super Women" }; // the leagues with a fantasy game (backend: fantasy.LEAGUES)

/** One group, with the table of the game it was opened from; both when fantasy hockey is open. league: the fantasy game it
 * was opened from; each open league's game has its own table. */
export function Group({ code, game, league = "PLM", onBack }) {
  const [g, setG] = useState(null), [problem, setProblem] = useState(""), [who, setWho] = useState(nick);
  const [play, setPlay] = useState(game), [period, setPeriod] = useState(""), [act, setAct] = useState(""), [told, setTold] = useState(""), [friend, setFriend] = useState(null);
  const [lg, setLg] = useState(league);
  useEffect(() => {
    let alive = true;
    const look = () => getGroup(playerNumber(), code).then((d) => { if (alive) { setG(d); setProblem(""); } }).catch((e) => { if (alive) setProblem(e.response?.status === 404 ? "gone" : "off"); });
    look();
    const iv = setInterval(() => { if (document.visibilityState !== "hidden") look(); }, LOOK_MS);
    return () => { alive = false; clearInterval(iv); };
  }, [code]);

  const back = <button className="back-btn" onClick={onBack}>← Groups</button>;
  if (!g) {
    return <div className="section">{back}{problem === "gone" ? <EmptyState title="No group with this code" message="Check the code, or ask for the link again." /> : problem ? <ErrorState title="Could not load the group" message="Check your internet connection and try again." /> : <LoadingState message="Loading the group..." />}</div>;
  }
  const leagues = g.fantasy_games || (g.fantasy ? { PLM: g.fantasy } : {}), shown = leagues[lg] ? lg : Object.keys(leagues)[0], gf = leagues[shown]; // an app's server before the leagues sends only `fantasy`
  const people = `${g.people} ${g.people === 1 ? "person" : "people"}`, now = play === "fantasy" && !gf && g.inside ? "predict" : play, words = GAMES[now];
  if (!g.inside) {
    return (
      <div className="section">
        {back}
        <div className="sec-head"><h2 className="sec-title">{g.name}</h2></div>
        <p className="ch-lead">{words.about(people, g.people === 1)}</p>
        <Form title="Join the group" action="Join" busyText="Joining..." save={async () => { setG(await joinGroup(playerNumber(true), g.code, who)); keepNick(who.trim()); }}>
          <Field label="Your name in the group" value={who} onChange={setWho} max={20} required />
        </Form>
        <p className="pd-note">Only this group sees the name, your points and, {words.seen}.</p>
      </div>
    );
  }
  const invite = async () => {
    const how = await shareWords(`${shareText(`${words.invite} in "${g.name}"`, ["Join here", buildHash({ overlay: { type: now, code: g.code, ...(now === "fantasy" ? { league: shown } : {}) } })])}\nCode of the group: ${g.code}`).catch(() => "failed");
    setTold(how === "copied" ? "The invitation is copied. Paste it in WhatsApp." : how === "failed" ? `Send your friends this code: ${g.code}` : "");
  };
  const fantasy = now === "fantasy", kinds = !fantasy ? periods() : gf.days ? [["season", "Season"], ["week", "This week"]] : [];
  const kind = kinds.some(([k]) => k === period) ? period : words.table;
  const rows = (fantasy ? gf : g)[kind], started = rows.some((r) => r.games);
  const about = (r) => (!r.games ? (fantasy ? (gf.days ? "No team yet" : "") : "No game with a result yet") : !fantasy ? `${r.exact} exact, ${r.games} ${r.games === 1 ? "game" : "games"}` : kind === "season" ? `${r.games} ${r.games === 1 ? "week" : "weeks"}` : "");
  return (
    <div className="section">
      {back}
      <div className="sec-head"><h2 className="sec-title">{g.name}</h2></div>
      <p className="ch-lead">{people} · Code {g.code}</p>
      {gf && <Pages list={["fantasy", "predict"].map((k) => [k, GAMES[k].name])} value={now} onPick={(k) => { setPlay(k); setPeriod(""); }} label="Game" />}
      {fantasy && Object.keys(leagues).length > 1 && <Kinds list={Object.keys(leagues).map((k) => [k, LEAGUE_WORDS[k] || k])} value={shown} onPick={(k) => { setLg(k); setFriend(null); }} label="League" />}
      <button type="button" className={g.people === 1 ? "btn-main pd-wide" : "btn-quiet pd-wide"} onClick={invite}>Invite friends</button>
      {told && <p className="pd-note" role="status">{told}</p>}
      {kinds.length > 0 ? <Kinds list={kinds} value={kind} onPick={setPeriod} label="Points of" /> : <p className="pd-note">Points start with the first game of the league.</p>}
      <div className="mr-lg">
        <ol className="st-list">
          {rows.map((r) => {
            const Row = fantasy && r.team && !act ? "button" : "div";
            return (
              <li key={r.n}>
                <Row className={`st-row${r.me ? " pd-me" : ""}`} {...(Row === "button" ? { type: "button", onClick: () => setFriend(r) } : {})}>
                  <span className="st-rank">{started ? r.place : "–"}</span>
                  <span className="st-who"><b>{r.nick}{r.me && " (you)"}</b>{about(r) && <small>{about(r)}</small>}</span>
                  {act === "take" && !r.me ? <button type="button" className="pd-out" onClick={() => removeFromGroup(playerNumber(), g.code, r.n).then(setG).catch((e) => setTold(reason(e)))}>Take out</button>
                    : <span className="st-value"><b>{r.points}</b><small>{r.points === 1 ? "point" : "points"}</small></span>}
                </Row>
              </li>
            );
          })}
        </ol>
      </div>
      {fantasy && gf.days && <p className="pd-note">Tap a name to see the team of this week.</p>}
      {friend && <FriendTeam code={g.code} n={friend.n} name={friend.nick} league={shown} onClose={() => setFriend(null)} />}
      {!fantasy && (
        <Fragment>
          {g.games.length > 0 && <h3 className="rv-more">What everybody said</h3>}
          {g.games.map((x, i) => (
            <details key={x.game} className="mr-lg pd-said" open={i === 0}>
              <summary><span>{x.home} {x.score ? <b><Score s={x.score} /></b> : "v"} {x.away}</span><small>{friendlyDate(x.date).split(" · ")[0]}{x.note ? `. ${NOTE[x.note]}` : x.score ? "" : ". Waiting for the result"}</small></summary>
              <ul>{x.said.map((s) => <li key={s.nick} className={s.me ? "pd-me" : ""}><span>{s.nick}</span><b><Score s={s.said} /></b><small>{got(s.points)}</small></li>)}</ul>
            </details>
          ))}
        </Fragment>
      )}
      {act === "leave" ? (
        <div className="mr-lg pd-form">
          <h3>Leave {g.name}?</h3>
          <p>Your name goes out of its table. Your points stay yours.</p>
          <button type="button" className="btn-main" onClick={() => leaveGroup(playerNumber(), g.code).then(onBack).catch((e) => setTold(reason(e)))}>Yes, leave</button>
          <button type="button" className="btn-quiet" onClick={() => setAct("")}>Stay</button>
        </div>
      ) : (
        <div className="pd-ends">
          {g.owner && g.people > 1 && <button type="button" className="btn-quiet" onClick={() => setAct(act ? "" : "take")}>{act ? "Done" : "Take somebody out"}</button>}
          <button type="button" className="btn-quiet" onClick={() => setAct("leave")}>Leave the group</button>
        </div>
      )}
    </div>
  );
}

/** The ends of "My points" in both games: going on on another phone, and deleting everything. game: the one the link opens. */
export function MyPhone({ game, onForgotten }) {
  const [ask, setAsk] = useState(false), [told, setTold] = useState("");
  const link = async () => {
    const how = await shareWords(`${shareText("My predictions and my fantasy team in KHU Live, to go on with them on another phone. Whoever has this link can play as me.", ["Open it there", `#/?o=${game}&me=${playerNumber()}`])}`).catch(() => "failed");
    setTold(how === "copied" ? "Your link is copied." : how === "failed" ? "Your phone cannot share or copy a link." : "");
  };
  return (
    <>
      <h3 className="rv-more">Another phone</h3>
      <p className="ch-lead">Your points belong to this phone. Open your own link on another phone, or in the installed app, to go on there. Whoever has it can play as you.</p>
      <button type="button" className="btn-quiet pd-wide" onClick={link}>Send me my link</button>
      {told && <p className="pd-note" role="status">{told}</p>}
      {ask ? (
        <div className="mr-lg pd-form">
          <h3>Delete everything?</h3>
          <p>Your predictions, your fantasy team, your points and your name in groups go for good.</p>
          <button type="button" className="btn-main" onClick={() => forgetPredictions(playerNumber()).then(onForgotten).catch((e) => setTold(reason(e)))}>Yes, delete</button>
          <button type="button" className="btn-quiet" onClick={() => setAsk(false)}>Keep everything</button>
        </div>
      ) : <button type="button" className="btn-quiet pd-wide" onClick={() => setAsk(true)}>Delete my predictions and team</button>}
    </>
  );
}

/** Somebody opened a personal link: this phone goes on as that player. A phone that is a player already is asked first, also
 *  when nothing of it is saved here: its number is the only key to its points and groups, and anybody can send such a link. */
export function Moved({ number, onDone }) {
  const own = playerNumber(), same = own === number, asks = own && !same;
  useEffect(() => { if (!asks) { if (!same) becomePlayer(number); onDone(); } }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return asks ? (
    <div className="mr-lg pd-form">
      <h3>Play on with the points from this link?</h3>
      <p>This phone has predictions, a team, points or groups of its own. They will not show here any more.</p>
      <button type="button" className="btn-main" onClick={() => { becomePlayer(number); onDone(); }}>Use the ones from the link</button>
      <button type="button" className="btn-quiet" onClick={onDone}>Keep mine</button>
    </div>
  ) : null;
}
