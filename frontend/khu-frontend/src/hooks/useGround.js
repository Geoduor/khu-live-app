import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getGround, sendGround } from "../api";
import { apply, forget, keep, kept, newStep } from "../utils/ground";

const LOOK_MS = 20000; // another phone at the same game, or KHU's own result
const AGAIN_MS = 4000; // after a failed try

/**
 * A game whose score is entered on this phone: {game: as it stands with every tap, about: the server's last answer, also after
 * a new start without a connection, left: taps it does not have yet, state: "loading", "ok", "offline" or "ended", add(step)}.
 */
export function useGround(token) {
  const [about, setAbout] = useState(() => kept(token).last || null);
  const [queue, setQueue] = useState(() => kept(token).queue);
  const [state, setState] = useState("loading");
  const [skew, setSkew] = useState(() => kept(token).skew || 0);
  const now = useRef({ queue, busy: false, alive: true }).current;

  const put = useCallback((next) => { now.queue = next; setQueue(next); keep(token, { queue: next }); }, [now, token]);
  const took = useCallback((d) => {
    const last = { ...kept(token).last, ...d }, ahead = d.now - Date.now() / 1000; // the players come with the first answer only
    setSkew(ahead);
    setAbout(last);
    keep(token, { title: `${d.game.home_team} v ${d.game.away_team}`, until: d.until, over: d.phase === "FT", last, skew: ahead });
    setState("ok");
  }, [token]);

  /** Send what waits, oldest first; with nothing waiting, ask how the game stands. */
  const sync = useCallback(async () => {
    if (now.busy) return;
    now.busy = true;
    const sending = now.queue.slice(0, 40);
    try {
      const d = sending.length ? await sendGround(token, sending.map(({ at, ...s }) => ({ ...s, ago: Math.max(0, Math.round((Date.now() - at) / 1000)) }))) : await getGround(token);
      if (!now.alive) return;
      const ids = new Set(sending.map((s) => s.id));
      if (ids.size) put(now.queue.filter((s) => !ids.has(s.id)));
      took(d);
    } catch (e) {
      if (!now.alive) return;
      if (e.response?.status === 401) { setState("ended"); forget(token); }
      else if (e.response?.status === 422 && sending.length) put(now.queue.slice(sending.length)); // never understood: do not send it for ever
      else setState("offline");
    } finally { now.busy = false; }
  }, [now, put, token, took]);

  useEffect(() => {
    now.alive = true;
    getGround(token).then((d) => { if (now.alive) { took(d); if (now.queue.length) sync(); } })
      .catch((e) => { if (!now.alive) return; if (e.response?.status === 401) { setState("ended"); forget(token); } else setState("offline"); });
    let last = Date.now();
    const iv = setInterval(() => { if (now.queue.length || Date.now() - last > LOOK_MS) { last = Date.now(); sync(); } }, AGAIN_MS);
    window.addEventListener("online", sync);
    return () => { now.alive = false; clearInterval(iv); window.removeEventListener("online", sync); };
  }, [now, sync, token, took]);

  const add = useCallback((what) => { const s = newStep(what); put([...now.queue, s]); sync(); return s; }, [now, put, sync]);
  const game = useMemo(() => about && queue.reduce((g, s) => apply(g, s, skew), about), [about, queue, skew]);
  return { game, about, left: queue.length, state, skew, add };
}
