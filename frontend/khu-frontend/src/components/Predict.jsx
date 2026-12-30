import { useEffect, useMemo, useRef, useState } from "react";
import { usePredictions } from "../hooks/usePredictions";
import { flagFor } from "../utils/flags";
import { dayHeading, friendlyDate, kickoff } from "../utils/khuDate";
import { ordinal } from "../utils/ordinal";
import { becomePlayer, playerNumber } from "../utils/predict";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import Flag from "./Flag";
import { Group, Groups, Moved, MyPhone, NOTE, Pages, Score, periods } from "./Friends";
import LoadingState from "./LoadingState";
import { groupMatches } from "./MatchRows";
import TeamLogo from "./TeamLogo";
import TopicSwitch from "./TopicSwitch";

/*
 * Score predictions: three pages (the games, the groups of friends, my points), and the page of one group (Friends.jsx). For
 * fun: nothing here may look like odds or a bet.
 */
const VIEWS = [["games", "Games"], ["groups", "Groups"], ["points", "My points"]];
const DAYS = 3; // of games shown at first
const TICK_MS = 20000;

const Crest = ({ g, side }) => (flagFor(g[side]) ? <Flag name={g[side]} size="sm" /> : <TeamLogo src={g[`${side}_logo_url`]} name={g[side]} className="mr-logo" />);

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

// ── My points ──
function Points({ all, onForgotten }) {
  const { me } = all;
  if (!playerNumber()) return <EmptyState title="No points yet" message="Predict a score, and your points show here when the game is over." />;
  if (me?.off) return <ErrorState title="Could not load your points" message="Check your internet connection and try again." />;
  if (!me?.month) return <LoadingState message="Adding up your points..." />;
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
      <MyPhone game="predict" onForgotten={onForgotten} />
    </>
  );
}

function Views({ view, at, onShow, onOpenMatch, onOpenCup, onForgotten }) {
  const all = usePredictions();
  return (
    <>
      <Pages list={VIEWS} value={view} onPick={(k) => { if (k !== "games") all.load(); onShow({ view: k }); }} label="Predictions" />
      {view === "groups" ? <Groups me={all.me} game="predict" onShow={onShow} /> : view === "points" ? <Points all={all} onForgotten={onForgotten} /> : <Games all={all} at={at} onShow={onShow} onOpenMatch={onOpenMatch} onOpenCup={onOpenCup} />}
    </>
  );
}

/** view: "games", "groups" or "points"; code: a group's page instead; at: the game to show first (its page, or its id in a
 *  tournament); me: the number out of a personal link; onShow({view} or {code}): another of these pages. */
export default function Predict({ view = "games", code = "", at = "", me = "", onShow, onOpenMatch, onOpenCup, onBack }) {
  const [round, setRound] = useState(0); // another player: everything is read again
  if (code) return <Group key={code} code={code} game="predict" onBack={() => onShow({ view: "groups" })} />;
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h2 className="sec-title">Predictions</h2></div>
      {me ? <Moved number={me} onDone={() => { setRound((n) => n + 1); onShow({ view: "points" }); }} />
        : <Views key={round} view={view} at={at} onShow={onShow} onOpenMatch={onOpenMatch} onOpenCup={onOpenCup} onForgotten={() => { becomePlayer(""); setRound((n) => n + 1); }} />}
    </div>
  );
}
