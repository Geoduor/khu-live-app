import { useCallback, useEffect, useRef, useState } from "react";
import { getPredictGames, myPredictions, peekPredictGames, sendPrediction } from "../api";
import { keep, kept, playerNumber, tap } from "../utils/predict";

const SETTLED_MS = 700;   // after the last tap on a game its score goes out
const AGAIN_MS = 15000;   // after a failed try
const NOBODY = { said: {}, played: [], month: null, year: null, groups: [] };

/**
 * The games to predict and what this phone says about them: {list: the server's games (null while loading), failed, me: the
 * player's points, games and groups (null while loading), said: {game: {said, wait, off, late}}, say(game, side, step), load}.
 * wait: not with the server yet; off: a try failed, it is sent again by itself; late: the game had started.
 */
export function usePredictions() {
  const [list, setList] = useState(() => peekPredictGames());
  const [failed, setFailed] = useState(false);
  const [me, setMe] = useState(() => (playerNumber() ? null : NOBODY));
  const [said, setSaid] = useState(() => Object.fromEntries(Object.entries(kept()).filter(([, x]) => !x.late))); // a game that was moved can be open again
  const now = useRef({ said, timers: {}, busy: new Set(), alive: true, clock: 0, touched: {} }).current; // touched: the last tap on a game, or its saving, as a number of the clock

  const put = useCallback((all) => { now.said = all; keep(all); if (now.alive) setSaid(all); }, [now]);

  const load = useCallback(async () => {
    const number = playerNumber(), asked = ++now.clock;
    if (!number) { setMe(NOBODY); return; }
    try {
      const d = await myPredictions(number);
      if (!now.alive || playerNumber() !== number) return;
      const newer = Object.entries(now.said).filter(([game, x]) => x.wait || x.late || now.touched[game] > asked); // than this answer
      put(Object.fromEntries([...Object.entries(d.said).map(([game, s]) => [game, { said: s }]), ...newer]));
      setMe(d);
    } catch { if (now.alive) setMe((old) => old || { ...NOBODY, off: true }); }
  }, [now, put]);

  const send = useCallback(async (game) => {
    clearTimeout(now.timers[game]);
    const mine = now.said[game];
    if (!mine?.wait || mine.late || now.busy.has(game)) return;
    now.busy.add(game);
    const first = !playerNumber();
    let next;
    try {
      await sendPrediction(playerNumber(true), game, mine.said);
      next = { said: mine.said };
    } catch (e) {
      const status = e.response?.status;
      next = status === 409 || status === 422 ? { said: mine.said, late: true } : { said: mine.said, wait: true, off: true };
    }
    now.busy.delete(game);
    now.touched[game] = ++now.clock;
    const changed = now.said[game] && now.said[game].said !== mine.said; // tapped again on the way
    if (!changed) put({ ...now.said, [game]: next });
    else if (now.alive) send(game);
    if (first && !next.wait) load();
  }, [now, put, load]);

  const say = useCallback((game, side, step) => {
    now.touched[game] = ++now.clock;
    put({ ...now.said, [game]: { said: tap(now.said[game]?.said, side, step), wait: true } });
    clearTimeout(now.timers[game]);
    now.timers[game] = setTimeout(() => send(game), SETTLED_MS);
  }, [now, put, send]);

  useEffect(() => {
    now.alive = true;
    const all = () => Object.keys(now.said).forEach((game) => send(game));
    const away = () => { if (document.visibilityState === "hidden") all(); };
    getPredictGames().then((d) => { if (now.alive) { setList(d); setFailed(false); } }).catch(() => { if (now.alive) setFailed(true); });
    load().then(all);
    const iv = setInterval(() => Object.entries(now.said).forEach(([game, x]) => { if (x.off) send(game); }), AGAIN_MS);
    window.addEventListener("online", all);
    document.addEventListener("visibilitychange", away);
    return () => { all(); now.alive = false; clearInterval(iv); window.removeEventListener("online", all); document.removeEventListener("visibilitychange", away); };
  }, [now, send, load]);

  return { list, failed, me, said, say, load };
}
