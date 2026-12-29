import { useEffect, useState } from "react";
import { teamLogoUrl } from "../api";
import { useGround } from "../hooks/useGround";
import { clockText } from "../utils/clock";
import { before, keep, myGames, next, scoreOf } from "../utils/ground";
import { friendlyDate } from "../utils/khuDate";
import { renderMatchCard, shareCanvas, shareText, slug } from "../utils/shareCard";
import EmptyState from "./EmptyState";
import LoadingState from "./LoadingState";
import PlayerSheet from "./PlayerSheet";
import ShareButton from "./ShareButton";
import TeamLogo from "./TeamLogo";

const CARDS = [["green", "Green"], ["yellow", "Yellow"], ["red", "Red"]];
const KINDS = [["FG", "Field goal"], ["PC", "Penalty corner"], ["PS", "Penalty stroke"]];
const SIDES = ["home", "away"];
const what = (e) => (e.what === "goal" ? "Goal" : e.what === "so" ? "Shoot-out goal" : `${CARDS.find(([k]) => k === e.what)[1]} card`);

/** The screen stays on while the game is on. */
function useAwake(on) {
  useEffect(() => {
    if (!on || !navigator.wakeLock) return undefined;
    let lock, gone = false;
    const hold = () => { if (document.visibilityState === "visible") navigator.wakeLock.request("screen").then((l) => { if (gone) l.release(); else lock = l; }).catch(() => {}); };
    hold();
    document.addEventListener("visibilitychange", hold);
    return () => { gone = true; document.removeEventListener("visibilitychange", hold); lock?.release().catch(() => {}); };
  }, [on]);
}

/** Who scored or got the card, how, and when. What is chosen counts at once. */
function Details({ e, team, players, add, onClose }) {
  const edit = (more) => add({ do: "edit", event: e.id, ...more });
  const [minute, setMinute] = useState(e.minute ?? "");
  return (
    <PlayerSheet title={`${what(e)}, ${team}`} groups={players.length ? [["Players", players]] : []} none="KHU has no list of this club's players. Type the name."
      onPick={(p) => { edit({ name: p.name }); onClose(); }} onClose={onClose}>
      {e.what === "goal" && (
        <div className="st-kinds gr-kinds" role="group" aria-label="How">
          {KINDS.map(([k, label]) => <button key={k} type="button" className={e.how === k ? "on" : ""} aria-pressed={e.how === k} onClick={() => edit({ how: e.how === k ? "" : k })}>{label}</button>)}
        </div>
      )}
      <div className="gr-when">
        {e.what !== "so" && <label>Minute <input type="number" inputMode="numeric" min="1" max="60" value={minute} onChange={(ev) => setMinute(ev.target.value)} onBlur={() => { const m = Number(minute); if ((e.minute ?? "") !== minute) edit({ minute: m >= 1 && m <= 60 ? Math.round(m) : null }); }} /></label>}
        <button type="button" onClick={() => { add({ do: "remove", event: e.id }); onClose(); }}>{e.what === "goal" || e.what === "so" ? "Not a goal" : "No card"}</button>
      </div>
      {e.name && <p className="gr-name">{e.name} <button type="button" onClick={() => edit({ name: "" })}>Take the name out</button></p>}
    </PlayerSheet>
  );
}

function CardChoice({ team, onPick, onClose }) {
  return (
    <div className="el-over" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="el-sheet gr-small" role="dialog" aria-modal="true" aria-label={`Card, ${team}`}>
        <div className="el-head"><h3>Card, {team}</h3><button type="button" className="el-close" onClick={onClose}>Close</button></div>
        <div className="gr-pick">{CARDS.map(([k, label]) => <button key={k} type="button" className={`gr-${k}`} onClick={() => onPick(k)}>{label}</button>)}</div>
      </div>
    </div>
  );
}

function Game({ token }) {
  const { game: g, about, left, state, skew, add } = useGround(token);
  const [open, setOpen] = useState(null); // the goal or card whose details are asked: its number
  const [card, setCard] = useState(null); // the side that got one
  const [ending, setEnding] = useState(false);
  const [, tick] = useState(0);
  useAwake(Boolean(g && g.phase && g.phase !== "FT"));
  useEffect(() => { const iv = setInterval(() => tick((n) => n + 1), 5000); return () => clearInterval(iv); }, []);

  if (state === "ended") return <EmptyState title="This link has ended" message="It works until the day after the game, or until it is taken back. Ask for a new one." />;
  if (!g) return state === "offline" ? <EmptyState title="No connection" message="The page opens as soon as the phone is online again. After that it also works without a connection." /> : <LoadingState message="Opening the game..." />;

  const m = about.game, name = (side) => m[`${side}_team`], score = scoreOf(g), over = g.phase === "FT", playing = g.phase && !over;
  const cup = Boolean(m.playoff), then = next(g, cup), back = before(g), so = g.starts.SO ? scoreOf(g, "so") : null; // a play-off game always has a winner
  const event = g.events.find((e) => e.id === open), clock = clockText(g, Date.now() + skew * 1000);
  const go = (to, more) => { setEnding(false); add({ do: "phase", to, ...more }); };
  const goal = (team) => { navigator.vibrate?.(30); const s = add({ do: g.phase === "SO" ? "so" : "goal", team }); if (g.phase !== "SO") setOpen(s.id); }; // a shoot-out goes on at once
  const list = [...g.events].reverse();
  return (
    <>
      <div className="mh gr-hero">
        <div className="mh-kicker">
          <span className="mh-league">{m.league}</span>
          <span className="mh-state">{over ? "Full time" : clock ? <>{g.phase.startsWith("Q") && <span className="mh-dot" aria-hidden="true" />}{clock}</> : friendlyDate(m.date).split(" · ")[1] || "To come"}</span>
        </div>
        {cup && <div className="mh-matchday">{m.matchday}</div>}
        {so && <div className="mh-matchday" role="status">Shoot-out {so[0]}–{so[1]}</div>}
        <div className="mh-board">
          {SIDES.map((side, i) => (
            <span key={side} className="mh-team" style={{ gridColumn: i ? 3 : 1, gridRow: 1 }}>
              <span className="mh-crest"><TeamLogo src={m[`${side}_logo_url`]} name={name(side)} className="mh-logo" /></span>
              <span className="mh-tname">{name(side)}</span>
            </span>
          ))}
          <div className="mh-score" style={{ gridColumn: 2, gridRow: 1 }} aria-label={`${score[0]} to ${score[1]}`}>{score[0]}<i>–</i>{score[1]}</div>
        </div>
        {playing && (
          <div className="gr-taps">
            {SIDES.map((side) => <button key={side} type="button" className="gr-goal" aria-label={`Goal for ${name(side)}`} onClick={() => goal(side)}>Goal</button>)}
            {g.phase !== "SO" && SIDES.map((side) => <button key={side} type="button" className="gr-card" aria-label={`Card for ${name(side)}`} onClick={() => setCard(side)}>Card</button>)}
          </div>
        )}
      </div>

      {(!over || left > 0) && <p className={`gr-sent${left ? " gr-wait" : ""}`} role="status">
        {left ? `${left} ${left === 1 ? "entry" : "entries"} to send. ${state === "offline" ? `${left === 1 ? "It goes" : "They go"} out as soon as there is a connection.` : ""}` : state === "offline" ? "No connection. You can go on: everything is kept on this phone." : g.phase ? "Everything is in the app." : "Tap Start Q1 when the game begins. Fans see it live from then on."}
      </p>}

      {ending ? (
        <div className="gr-end">
          <b>Full time: {name("home")} {score[0]}–{score[1]} {name("away")}{so && `, ${so[0]}–${so[1]} on shoot-outs`}?</b>
          <button type="button" className="btn-main" onClick={() => go("FT")}>Yes, full time</button>
          <button type="button" className="btn-quiet" onClick={() => setEnding(false)}>Not yet</button>
        </div>
      ) : then ? <button type="button" className="btn-main" onClick={() => (then[0] === "FT" ? setEnding(true) : go(then[0]))}>{then[1]}</button>
        : g.phase === "SO" && <p className="gr-sent">Tap Goal for every shoot-out goal. Full time comes when one side has won.</p>}

      {!g.phase && (
        <div className="gr-line"><span>Already playing?</span>{["Q2", "Q3", "Q4"].map((q) => <button key={q} type="button" onClick={() => go(q)}>{q}</button>)}</div>
      )}
      {g.phase.startsWith("Q") && !ending && (
        <div className="gr-line"><span>Clock</span><button type="button" onClick={() => add({ do: "clock", by: -1 })}>−1 min</button><button type="button" onClick={() => add({ do: "clock", by: 1 })}>+1 min</button></div>
      )}
      {over && (
        <div className="gr-end">
          <b>{about.khu ? `KHU has the result: ${about.khu.join("–")}. The app shows that one.` : about.admin ? `The app shows ${about.admin.join("–")}, as the admin entered it.` : "Thank you. The result is in the app and in the table."}</b>
          <ShareButton label="Share result" onShare={async () => shareCanvas(await renderMatchCard({ ...m, league: cup ? `${m.league}, ${m.matchday}` : m.league, home_score: score[0], away_score: score[1], state: "FT", scorers: g.events.filter((e) => e.what === "goal" && e.name).map((e) => ({ team: e.team, player_name: e.name, minute: e.minute })), cards: [], home_logo: teamLogoUrl(m.home_logo_url), away_logo: teamLogoUrl(m.away_logo_url) }),
            `${slug(name("home"))}-vs-${slug(name("away"))}.png`, shareText(`${name("home")} ${score[0]}-${score[1]} ${name("away")} · ${m.league}`))} />
        </div>
      )}

      {list.length > 0 && (
        <section className="mr-lg st-card gr-events" aria-label="Match events">
          <div className="mr-lgh st-head"><b>Match events</b></div>
          <ul className="st-list">
            {list.map((e) => (
              <li key={e.id}>
                <button type="button" className="st-row" onClick={() => setOpen(e.id)}>
                  <span className="gr-min">{e.minute ? `${e.minute}'` : "–"}</span>
                  <span className="md-ev-icon" aria-hidden="true"><i className={e.what === "goal" || e.what === "so" ? "md-ball" : `md-cardmark md-cardmark-${e.what}`} /></span>
                  <span className="st-who"><b>{e.name || (e.what === "goal" || e.what === "so" ? "Who scored?" : "Who got it?")}</b><small>{[what(e), e.how, name(e.team)].filter(Boolean).join(", ")}</small></span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {back && !ending && (g.phase !== "Q1" || !g.events.length) && (
        <button type="button" className="btn-quiet rv-one" onClick={() => go(back[0], { back: true })}>{over ? "Not over yet" : `Tapped too early? Back to ${back[1]}`}</button>
      )}
      <p className="gr-sent">Whoever has your link can enter this game, so keep it to yourself. KHU&apos;s own result takes over once it is published.</p>

      {card && <CardChoice team={name(card)} onClose={() => setCard(null)} onPick={(colour) => { setOpen(add({ do: "card", team: card, card: colour }).id); setCard(null); }} />}
      {event && <Details key={event.id} e={event} team={name(event.team)} players={(about.players?.[event.team] || []).map(([n, no]) => ({ name: n, sub: no != null ? `Number ${no}` : "" }))} add={add} onClose={() => setOpen(null)} />}
    </>
  );
}

/** Enter the score of a game at the ground. token: the key in the link; without one, the games this phone has a link for. */
export default function Ground({ token = "", onBack }) {
  const mine = myGames();
  const [chosen, setChosen] = useState(token || (mine.length === 1 ? mine[0].token : ""));
  useEffect(() => { if (token) keep(token, {}); }, [token]); // it leaves the address at once (utils/tabHash.js)
  return (
    <div className="section gr">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h2 className="sec-title">Live from the ground</h2></div>
      {chosen ? <Game key={chosen} token={chosen} /> : mine.length ? (
        <ul className="st-list st-card">{mine.map((g) => <li key={g.token}><button type="button" className="st-row" onClick={() => setChosen(g.token)}><span className="st-who"><b>{g.title || "Your game"}</b></span></button></li>)}</ul>
      ) : <EmptyState title="You need a link" message="Scores from the ground are entered with a link for one game. Ask for it by WhatsApp." />}
    </div>
  );
}
