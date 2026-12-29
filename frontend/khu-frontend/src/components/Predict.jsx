import { useEffect, useMemo, useRef, useState } from "react";
import { forgetPredictions, getGroup, joinGroup, leaveGroup, makeGroup, removeFromGroup } from "../api";
import { usePredictions } from "../hooks/usePredictions";
import { flagFor } from "../utils/flags";
import { dayHeading, friendlyDate, kickoff } from "../utils/khuDate";
import { ordinal } from "../utils/ordinal";
import { becomePlayer, keepNick, nick, playerNumber, pointsText } from "../utils/predict";
import { shareText, shareWords } from "../utils/shareCard";
import { buildHash } from "../utils/tabHash";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import Flag from "./Flag";
import LoadingState from "./LoadingState";
import { groupMatches } from "./MatchRows";
import TeamLogo from "./TeamLogo";
import TopicSwitch from "./TopicSwitch";

/*
 * Score predictions: three pages (the games, the groups of friends, my points), and the page of one group.
 * Only fans who are in a group see each other's names, and what the others said only once a game has started. For fun: nothing
 * here may look like odds or a bet.
 */
const VIEWS = [["games", "Games"], ["groups", "Groups"], ["points", "My points"]];
const DAYS = 3; // of games shown at first
const TICK_MS = 20000, LOOK_MS = 60000;
const NOTE = { awarded: "Awarded by the organisers, so no points", cancelled: "Not played, so no points" };
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const periods = (now = new Date()) => [["month", MONTHS[now.getMonth()]], ["year", String(now.getFullYear())]];
const reason = (e) => (e.response?.status === 400 || e.response?.status === 404 ? e.response.data?.detail : "") || "That did not get through. Check your internet connection and try again.";

const Crest = ({ g, side }) => (flagFor(g[side]) ? <Flag name={g[side]} size="sm" /> : <TeamLogo src={g[`${side}_logo_url`]} name={g[side]} className="mr-logo" />);

/** Buttons of which one is on. */
function Kinds({ list, value, onPick, label }) {
  return (
    <div className="st-kinds nw-kinds" role="group" aria-label={label}>
      {list.map(([k, text]) => <button key={k} type="button" className={k === value ? "on" : ""} aria-pressed={k === value} onClick={() => onPick(k)}>{text}</button>)}
    </div>
  );
}

// ── The games ──
function Game({ g, mine, now, say, onOpen, asked }) {
  const box = useRef(null), closed = mine?.late || g.closes * 1000 <= now;
  useEffect(() => { if (asked) box.current?.scrollIntoView({ block: "center" }); }, [asked]);
  const line = closed ? (mine && !mine.wait && !mine.late ? "Saved. The game has started." : "The game has started.")
    : mine?.off ? "Not saved yet: no connection. It goes out by itself." : mine?.wait ? "Saving..."
      : mine ? "Saved. You can change it until the game starts." : g.knockout ? "The score after four quarters counts, not the shoot-out." : "Not predicted yet.";
  return (
    <div className={`pd-game${asked ? " pd-asked" : ""}`} role="group" aria-label={`${g.home} v ${g.away}`} ref={box}>
      <div className="pd-top">
        <span>{[kickoff(g.date), g.round, g.venue].filter(Boolean).join(" · ") || "Time to be confirmed"}</span>
        {onOpen && <button type="button" onClick={onOpen} aria-label={`Preview: ${g.home} v ${g.away}`}>Preview</button>}
      </div>
      {["home", "away"].map((side, i) => (
        <div key={side} className="pd-side">
          <Crest g={g} side={side} />
          <span className="pd-name">{g[side]}</span>
          <button type="button" aria-label={`${g[side]}: one goal less`} disabled={closed || mine?.said[i] === 0} onClick={() => say(g.game, i, -1)}>−</button>
          <output aria-label={`Goals of ${g[side]}`}>{mine ? mine.said[i] : "–"}</output>
          <button type="button" aria-label={`${g[side]}: one goal more`} disabled={closed} onClick={() => say(g.game, i, 1)}>+</button>
        </div>
      ))}
      <p className="pd-line" role="status">{line}</p>
    </div>
  );
}

function Games({ all, at, onOpenMatch, onOpenCup, onShow }) {
  const { list, failed, said, say, me } = all;
  const asked = at && list?.games.find((g) => g.page === at || g.cup?.match === at)?.game;
  const [now, setNow] = useState(() => Date.now()), [every, setEvery] = useState(false);
  useEffect(() => { const iv = setInterval(() => setNow(Date.now()), TICK_MS); return () => clearInterval(iv); }, []);
  const days = useMemo(() => groupMatches(list?.games || []), [list]);
  if (!list) return failed ? <ErrorState title="Could not load the games" message="Check your internet connection and try again." /> : <LoadingState message="Loading the games..." />;
  if (!days.length) {
    const { next } = list;
    return <EmptyState title="No games to predict now" message={next ? `The next one is ${next.home} v ${next.away}, ${friendlyDate(next.date)}. It opens on ${friendlyDate(next.opens)}.` : "They open here as soon as the Kenya Hockey Union publishes its fixtures."} />;
  }
  const shown = every || (asked && !days.slice(0, DAYS).some((d) => d.leagues.some((l) => l.matches.some((g) => g.game === asked)))) ? days : days.slice(0, DAYS);
  const some = Object.keys(said).length > 0;
  return (
    <>
      <p className="ch-lead">3 points for the exact score, 1 for the right result.</p>
      {shown.map((day) => (
        <section key={day.key} aria-label={dayHeading(day.date)}>
          <div className="mr-day"><h3>{dayHeading(day.date)}</h3></div>
          {day.leagues.map((lg) => (
            <div key={`${lg.code}|${lg.name}`} className="mr-lg">
              <div className="mr-lgh"><span className="mr-lname">{lg.name}</span></div>
              {lg.matches.map((g) => <Game key={g.game} g={g} mine={said[g.game]} now={now} say={say} asked={g.game === asked} onOpen={g.page ? () => onOpenMatch(g.page) : g.cup ? () => onOpenCup(g.cup.id) : null} />)}
            </div>
          ))}
        </section>
      ))}
      {shown.length < days.length && <button type="button" className="btn-quiet pd-wide" onClick={() => setEvery(true)}>Show all {list.games.length} games</button>}
      {some && me && !me.groups.length && <button type="button" className="btn-main pd-wide" onClick={() => onShow({ view: "groups" })}>Play against your friends</button>}
      <TopicSwitch topic="predict" title="Remind me" sub="The evening before a weekend with games" alone />
      <p className="pd-note">For fun only, never for money. Nobody sees what you predict before a game starts.</p>
    </>
  );
}

// ── Groups ──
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

function Groups({ all, onShow }) {
  const { me } = all;
  const [form, setForm] = useState(""), [name, setName] = useState(""), [who, setWho] = useState(nick), [code, setCode] = useState("");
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
                  <span className="st-who"><b>{g.name}</b><small>{placeText(g.month, g.month.of)}</small></span>
                  <span className="st-value"><b>{g.month.points}</b><small>{periods()[0][1]}</small></span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : !me.off && <EmptyState title="Play against your friends" message="Everybody in a group predicts the same games. The table shows who knows hockey best." />}
      <button type="button" className="btn-main pd-wide" onClick={() => setForm("new")}>Make a group</button>
      <button type="button" className="btn-quiet pd-wide" onClick={() => setForm("code")}>I have a code</button>
    </>
  );
}

const Score = ({ s }) => `${s[0]}–${s[1]}`;
const got = (p) => (p == null ? "–" : pointsText(p));

function Group({ code, onBack }) {
  const [g, setG] = useState(null), [problem, setProblem] = useState(""), [who, setWho] = useState(nick);
  const [period, setPeriod] = useState("month"), [act, setAct] = useState(""), [told, setTold] = useState("");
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
  const people = `${g.people} ${g.people === 1 ? "person" : "people"}`;
  if (!g.inside) {
    return (
      <div className="section">
        {back}
        <div className="sec-head"><h2 className="sec-title">{g.name}</h2></div>
        <p className="ch-lead">{people} in this group {g.people === 1 ? "predicts" : "predict"} hockey scores: 3 points for the exact score, 1 for the right result.</p>
        <Form title="Join the group" action="Join" busyText="Joining..." save={async () => { setG(await joinGroup(playerNumber(true), g.code, who)); keepNick(who.trim()); }}>
          <Field label="Your name in the group" value={who} onChange={setWho} max={20} required />
        </Form>
        <p className="pd-note">Only this group sees the name, your points and, once a game has started, what you predicted for it.</p>
      </div>
    );
  }
  const invite = async () => {
    const how = await shareWords(`${shareText(`Predict the hockey scores with us in "${g.name}"`, ["Join here", buildHash({ overlay: { type: "predict", code: g.code } })])}\nCode of the group: ${g.code}`).catch(() => "failed");
    setTold(how === "copied" ? "The invitation is copied. Paste it in WhatsApp." : how === "failed" ? `Send your friends this code: ${g.code}` : "");
  };
  const rows = g[period], started = rows.some((r) => r.games);
  return (
    <div className="section">
      {back}
      <div className="sec-head"><h2 className="sec-title">{g.name}</h2></div>
      <p className="ch-lead">{people} · Code {g.code}</p>
      <button type="button" className={g.people === 1 ? "btn-main pd-wide" : "btn-quiet pd-wide"} onClick={invite}>Invite friends</button>
      {told && <p className="pd-note" role="status">{told}</p>}
      <Kinds list={periods()} value={period} onPick={setPeriod} label="Points of" />
      <div className="mr-lg">
        <ol className="st-list">
          {rows.map((r) => (
            <li key={r.n}>
              <div className={`st-row${r.me ? " pd-me" : ""}`}>
                <span className="st-rank">{started ? r.place : "–"}</span>
                <span className="st-who"><b>{r.nick}{r.me && " (you)"}</b><small>{r.games ? `${r.exact} exact, ${r.games} ${r.games === 1 ? "game" : "games"}` : "No game with a result yet"}</small></span>
                {act === "take" && !r.me ? <button type="button" className="pd-out" onClick={() => removeFromGroup(playerNumber(), g.code, r.n).then(setG).catch((e) => setTold(reason(e)))}>Take out</button>
                  : <span className="st-value"><b>{r.points}</b><small>{r.points === 1 ? "point" : "points"}</small></span>}
              </div>
            </li>
          ))}
        </ol>
      </div>
      {g.games.length > 0 && <h3 className="rv-more">What everybody said</h3>}
      {g.games.map((x, i) => (
        <details key={x.game} className="mr-lg pd-said" open={i === 0}>
          <summary><span>{x.home} {x.score ? <b><Score s={x.score} /></b> : "v"} {x.away}</span><small>{friendlyDate(x.date).split(" · ")[0]}{x.note ? `. ${NOTE[x.note]}` : x.score ? "" : ". Waiting for the result"}</small></summary>
          <ul>{x.said.map((s) => <li key={s.nick} className={s.me ? "pd-me" : ""}><span>{s.nick}</span><b><Score s={s.said} /></b><small>{got(s.points)}</small></li>)}</ul>
        </details>
      ))}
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

// ── My points ──
function Points({ all, onForgotten }) {
  const { me } = all;
  const [ask, setAsk] = useState(false), [told, setTold] = useState("");
  if (!playerNumber()) return <EmptyState title="No points yet" message="Predict a score, and your points show here when the game is over." />;
  if (me?.off) return <ErrorState title="Could not load your points" message="Check your internet connection and try again." />;
  if (!me?.month) return <LoadingState message="Adding up your points..." />;
  const link = async () => {
    const how = await shareWords(`${shareText("My predictions in KHU Live, to go on with them on another phone. Whoever has this link can predict as me.", ["Open it there", `#/?o=predict&me=${playerNumber()}`])}`).catch(() => "failed");
    setTold(how === "copied" ? "Your link is copied." : how === "failed" ? "Your phone cannot share or copy a link." : "");
  };
  return (
    <>
      <div className="mh pd-sum">
        {periods().map(([k, label]) => (
          <div key={k}>
            <small>{label}</small>
            <b>{me[k].points}</b>
            <span>{me[k].points === 1 ? "point" : "points"}</span>
            <span>{me[k].games ? `${me[k].exact} exact, ${me[k].games} ${me[k].games === 1 ? "game" : "games"}` : "No game yet"}</span>
            {me[k].games > 0 && me[k].of > 1 && <span>{ordinal(me[k].place)} of {me[k].of} fans</span>}
          </div>
        ))}
      </div>
      {me.played.length > 0 ? (
        <>
          <h3 className="rv-more">Your games</h3>
          <div className="mr-lg">
            <ul className="st-list">
              {me.played.map((g) => (
                <li key={g.game}>
                  <div className="st-row">
                    <span className="st-who"><b>{g.home} {g.score ? <Score s={g.score} /> : "v"} {g.away}</b>
                      <small>{friendlyDate(g.date).split(" · ")[0]}. You said <Score s={g.said} />{g.note ? `. ${NOTE[g.note]}` : ""}</small></span>
                    <span className="st-value"><b>{g.points ?? "–"}</b><small>{g.points == null ? (g.note ? "" : "waiting") : g.points === 1 ? "point" : "points"}</small></span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </>
      ) : <p className="pd-note">Your games show here when they have started.</p>}
      <h3 className="rv-more">Another phone</h3>
      <p className="ch-lead">Your points belong to this phone. Open your own link on another phone, or in the installed app, to go on there. Whoever has it can predict as you.</p>
      <button type="button" className="btn-quiet pd-wide" onClick={link}>Send me my link</button>
      {told && <p className="pd-note" role="status">{told}</p>}
      {ask ? (
        <div className="mr-lg pd-form">
          <h3>Delete everything?</h3>
          <p>Your predictions, your points and your name in groups go for good.</p>
          <button type="button" className="btn-main" onClick={() => forgetPredictions(playerNumber()).then(onForgotten).catch((e) => setTold(reason(e)))}>Yes, delete</button>
          <button type="button" className="btn-quiet" onClick={() => setAsk(false)}>Keep them</button>
        </div>
      ) : <button type="button" className="btn-quiet pd-wide" onClick={() => setAsk(true)}>Delete my predictions</button>}
    </>
  );
}

/** Somebody opened a personal link: this phone goes on as that player. A phone that is a player already is asked first, also
 *  when nothing of it is saved here: its number is the only key to its points and groups, and anybody can send such a link. */
function Moved({ number, onDone }) {
  const own = playerNumber(), same = own === number, asks = own && !same;
  useEffect(() => { if (!asks) { if (!same) becomePlayer(number); onDone(); } }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return asks ? (
    <div className="mr-lg pd-form">
      <h3>Use the predictions from this link?</h3>
      <p>This phone has predictions, points or groups of its own. They will not show here any more.</p>
      <button type="button" className="btn-main" onClick={() => { becomePlayer(number); onDone(); }}>Use the ones from the link</button>
      <button type="button" className="btn-quiet" onClick={onDone}>Keep mine</button>
    </div>
  ) : null;
}

function Pages({ view, at, onShow, onOpenMatch, onOpenCup, onForgotten }) {
  const all = usePredictions();
  return (
    <>
      <div className="seg pd-seg" role="group" aria-label="Predictions">
        {VIEWS.map(([k, label]) => <button key={k} type="button" className={view === k ? "active" : ""} aria-pressed={view === k} onClick={() => { if (k !== "games") all.load(); onShow({ view: k }); }}>{label}</button>)}
      </div>
      {view === "groups" ? <Groups all={all} onShow={onShow} /> : view === "points" ? <Points all={all} onForgotten={onForgotten} /> : <Games all={all} at={at} onShow={onShow} onOpenMatch={onOpenMatch} onOpenCup={onOpenCup} />}
    </>
  );
}

/** view: "games", "groups" or "points"; code: a group's page instead; at: the game to show first (its page, or its id in a
 *  tournament); me: the number out of a personal link; onShow({view} or {code}): another of these pages. */
export default function Predict({ view = "games", code = "", at = "", me = "", onShow, onOpenMatch, onOpenCup, onBack }) {
  const [round, setRound] = useState(0); // another player: everything is read again
  if (code) return <Group key={code} code={code} onBack={() => onShow({ view: "groups" })} />;
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h2 className="sec-title">Predictions</h2></div>
      {me ? <Moved number={me} onDone={() => { setRound((n) => n + 1); onShow({ view: "points" }); }} />
        : <Pages key={round} view={view} at={at} onShow={onShow} onOpenMatch={onOpenMatch} onOpenCup={onOpenCup} onForgotten={() => { becomePlayer(""); setRound((n) => n + 1); }} />}
    </div>
  );
}
