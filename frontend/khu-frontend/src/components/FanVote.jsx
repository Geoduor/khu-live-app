import { useEffect, useState } from "react";
import { sendVote } from "../api";

const MINE = "khu_votes"; // {game: answer}: what this phone said, the newest last
const VOTER = "khu_voter"; // the random number by which this phone counts once; it says nothing about whose phone it is
const KEEP = 60;

const read = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const write = (key, value) => { try { localStorage.setItem(key, value); } catch { /* storage blocked: known for this visit only */ } };
const answers = () => { try { const v = JSON.parse(read(MINE)); return v && typeof v === "object" ? v : {}; } catch { return {}; } };
const remember = (game, answer) => {
  const { [game]: _, ...others } = answers();
  write(MINE, JSON.stringify(Object.fromEntries([...Object.entries(others).slice(1 - KEEP), [game, answer]])));
};
let voter = "";
function voterNumber() {
  voter = read(VOTER) || voter;
  if (!/^[0-9a-f]{32}$/.test(voter)) voter = [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
  write(VOTER, voter);
  return voter;
}

const total = (v) => v.home + v.draw + v.away;

/**
 * "Who will win?" for a game to come: a tap votes, another tap changes it. The shares show once this phone has voted, so
 * that nobody is led by them, and for everybody when the game has started. votes: {game, open, home, draw, away,
 * knockout?} from the game's page. won: "home", "draw" or "away" when the game is over.
 */
export default function FanVote({ votes, home, away, won = "" }) {
  const { game } = votes;
  const [now, setNow] = useState(votes);
  const [mine, setMine] = useState(() => answers()[game] || "");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  // The page may hold a copy from before this phone's vote: the fuller count is the newer one.
  useEffect(() => { setNow((old) => (old.game === votes.game && votes.open && total(old) > total(votes) ? old : votes)); }, [votes]);
  useEffect(() => { setMine(answers()[game] || ""); setProblem(""); }, [game]);

  const say = async (answer) => {
    if (busy || answer === mine) return;
    setBusy(true);
    setProblem("");
    try {
      setNow(await sendVote(game, answer, voterNumber()));
      setMine(answer);
      remember(game, answer);
    } catch (e) {
      const closed = e?.response?.status === 409;
      if (closed) setNow((v) => ({ ...v, open: false }));
      setProblem(closed ? "The game has started, so voting is closed." : e?.response?.status === 429 ? "Too many votes came from this connection. Try again later." : "Your vote did not get through. Check your internet connection and try again.");
    }
    setBusy(false);
  };

  const n = total(now), shown = !now.open || Boolean(mine);
  if (!now.open && !n && !problem) return null;
  const share = (k) => Math.round((100 * now[k]) / Math.max(n, 1));
  const options = [["home", home], ...(now.knockout ? [] : [["draw", "Draw"]]), ["away", away]];
  const count = n === 1 ? "1 vote" : `${n} votes`;
  const foot = !now.open ? (won && n > 0 ? `${now[won]} of ${count} ${now[won] === 1 ? "was" : "were"} right.` : `${count} before the game.`)
    : mine ? `${count} so far. Tap another answer to change yours.` : n ? `${count} so far. You see them after yours.` : "Be the first to vote.";
  return (
    <section className="fv" aria-label="Who will win?">
      <div className="h2h-title">{now.open ? "Who will win?" : "What the fans said"}<span className="h2h-sub">{now.open ? "Fans' vote, until the game starts" : "Votes from before the game"}</span></div>
      <div className="fv-list" role="group" aria-label="Answers">
        {options.map(([k, label]) => {
          const inner = (
            <>
              {shown && <i className="fv-bar" style={{ width: `${share(k)}%` }} aria-hidden="true" />}
              <span className="fv-name">{label}{mine === k && <small>your vote</small>}{won === k && <small className="fv-won">{k === "draw" ? "it was" : "won"}</small>}</span>
              {shown && <b>{share(k)}%</b>}
            </>
          );
          const cls = `fv-row${mine === k ? " on" : ""}`;
          return now.open ? <button key={k} type="button" className={cls} aria-pressed={mine === k} disabled={busy} onClick={() => say(k)}>{inner}</button> : <div key={k} className={cls}>{inner}</div>;
        })}
      </div>
      <p className="fv-foot" role="status">{problem || foot}</p>
    </section>
  );
}
