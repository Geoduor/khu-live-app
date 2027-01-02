import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FANTASY_LEAGUE, getFantasy, myFantasy, peekFantasy, saveFantasy } from "../api";
import { todayKey } from "../utils/days";
import { costOf, draft, idsOf, keepDraft, needs, nobody, same, teamOf, withCaptain } from "../utils/fantasy";
import { playerNumber } from "../utils/predict";

const SETTLED_MS = 900;   // after the last change a team that is complete goes out
const AGAIN_MS = 15000;   // after a failed try
const LOOK_MS = 60000;    // on a day with games
const NOBODY = { team: null, base: null, weeks: [], season: null, week: null, groups: [] };

/**
 * Fantasy hockey on this phone: {game: as the server has it for everybody (null while loading), failed, me: this player's
 * saved team, points and groups (null while loading), team: what stands on the pitch, by: {number: player}, most: what a
 * team may cost, problem: why the team cannot be saved, state: "" as saved, "wait": on its way, "off": no connection, or
 * the server's reason against it; change(team), load}. A team that is complete is saved by itself; until then, and
 * without a connection, it stays on this phone. league: whose game (PLM, PLW, SLM or SLW); each has its own team.
 */
export function useFantasy(league = FANTASY_LEAGUE) {
  const [game, setGame] = useState(() => peekFantasy(league));
  const [failed, setFailed] = useState(false);
  const [me, setMe] = useState(() => (playerNumber() ? null : NOBODY));
  const [team, setTeam] = useState(null);
  const [state, setState] = useState("");
  const now = useRef({ alive: true, timer: 0, busy: false }).current; // timer: a team is about to go out

  const by = useMemo(() => Object.fromEntries((game?.players || []).map((p) => [p.n, p])), [game]);
  const most = Math.max(game?.rules.budget || 0, me?.team ? costOf(me.team.players, by) : 0); // a team whose players became dearer can stay
  const wrong = (t) => needs(t, by, game.rules, me?.base, most);
  const problem = team && game?.open ? wrong(team) : "";
  const season = game && (league === FANTASY_LEAGUE ? game.season : `${league} ${game.season}`); // whose team a draft on this phone is
  Object.assign(now, { game, me, team, by, wrong, state, season });

  const load = useCallback(async () => {
    const number = playerNumber();
    if (!number) setMe(NOBODY);
    await Promise.all([
      getFantasy(league).then((d) => { if (now.alive) { setGame(d); setFailed(false); } }).catch(() => { if (now.alive) setFailed(true); }),
      number && myFantasy(number, league).then((d) => {
        if (!now.alive || now.busy || playerNumber() !== number) return;
        if (now.team && same(now.team, now.me?.team) && !same(now.team, d.team)) setTeam(null); // changed on another phone
        setMe(d);
      }).catch(() => { if (now.alive) setMe((old) => old || { ...NOBODY, off: true }); }),
    ]);
  }, [now, league]);

  const send = useCallback(async () => {
    clearTimeout(now.timer); now.timer = 0;
    const t = now.team;
    if (!t || same(t, now.me?.team) || now.wrong(t)) return;
    if (now.busy) { now.timer = setTimeout(send, SETTLED_MS); return; }
    now.busy = true;
    let said = "", answer = null;
    try { answer = await saveFantasy(playerNumber(true), idsOf(t), t.captain, league); } catch (e) { said = [400, 409].includes(e.response?.status) ? e.response.data?.detail || "off" : "off"; }
    now.busy = false;
    if (answer) { now.me = answer; if (now.alive) setMe(answer); }
    if (now.team !== t) return; // changed on the way: that one goes out by itself
    if (answer) keepDraft(now.season, null);
    if (now.alive) { setState(said); if (said && said !== "off") load(); } // a week has started, or a price has changed, since the page was opened
  }, [now, load, league]);

  const change = useCallback((next) => {
    const t = withCaptain(next, now.by), saved = same(t, now.me?.team), ready = !saved && !now.wrong(t);
    now.team = t; setTeam(t);
    clearTimeout(now.timer); now.timer = ready ? setTimeout(send, SETTLED_MS) : 0;
    keepDraft(now.season, saved ? null : t);
    setState(ready ? "wait" : "");
  }, [now, send]);

  useEffect(() => { // the team left unfinished here, or the one the server has
    if (team || !game?.open || !me) return;
    const left = draft(season);
    if (left) change(left);
    else if (!me.off) setTeam(me.team ? teamOf(me.team, by) : nobody());
  }, [team, game, me, by, change, season]);

  useEffect(() => {
    now.alive = true;
    load();
    const go = () => { if (now.timer || now.state === "off") send(); };
    const away = () => { if (document.visibilityState === "hidden" && now.timer) send(); };
    const again = setInterval(go, AGAIN_MS);
    const look = setInterval(() => { if (document.visibilityState !== "hidden" && now.game?.locked?.[1] >= todayKey() && !now.timer) load(); }, LOOK_MS);
    window.addEventListener("online", go);
    document.addEventListener("visibilitychange", away);
    return () => { if (now.timer) send(); now.alive = false; clearInterval(again); clearInterval(look); window.removeEventListener("online", go); document.removeEventListener("visibilitychange", away); };
  }, [now, load, send]);

  return { game, failed, me, team, by, most, problem, state, change, load };
}
