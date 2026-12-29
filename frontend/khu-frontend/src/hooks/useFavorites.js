import { useState, useEffect, useCallback, useMemo, useRef } from "react";
import api from "../api";
import { parseKhuDate } from "../utils/khuDate";

const TEAMS_KEY = "khu_favorite_teams"; // {team: name}
const MORE_KEY = "khu_follows"; // {players: {id: {name, team}}, matches: {address: {home, away, date, league}}, nations: {Kenya: "Kenya"}, news: {topic: true}, off: {kind: true}, only}

/** What a followed club is kept under: its KHU page, or its name (KHU gives about 20 clubs no page). */
export const teamKey = (url, name) => url || name || "";

const read = (key) => {
  try {
    const v = JSON.parse(localStorage.getItem(key) || "{}");
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  } catch { return {}; }
};
const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private browsing: kept for this visit only */ } };

/** What this phone follows, without the matches that are over. */
export function readFollows(now = new Date()) {
  const teams = read(TEAMS_KEY), more = read(MORE_KEY);
  if ("" in teams) { // the star of a club without a page used to be kept under nothing, for all such clubs at once
    const name = teams[""];
    delete teams[""];
    if (name) teams[name] = name;
  }
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  const matches = Object.fromEntries(Object.entries(more.matches || {}).filter(([, m]) => { const d = parseKhuDate(m?.date); return !d || d >= yesterday; }));
  const players = more.players || {}, nations = more.nations || {};
  return { teams, players, matches, nations, news: more.news || {}, off: more.off || {}, only: Boolean(more.only || [teams, players, matches, nations].some((x) => Object.keys(x).length)) };
}

/** The same as the server wants it, with a phone's alert address. only: no alerts about games of nobody that is followed. */
export const followPayload = (f) => ({
  favoriteTeams: [...Object.keys(f.teams), ...Object.keys(f.nations)], // for the server a country is one more team
  follows: { players: Object.keys(f.players), matches: Object.keys(f.matches), news: Object.keys(f.news), without: Object.keys(f.off), only: f.only },
});

/**
 * useFavorites — the clubs, players, matches and national teams this device follows.
 *
 * Deliberately NOT account-based: KHU's audience is casual fans checking
 * scores, not power users needing cross-device sync. Zero-friction
 * localStorage matches how regional sports apps (as opposed to global
 * giants like ESPN, who need accounts for other business reasons) ship this.
 */
export function useFavorites() {
  const [state, setState] = useState(() => readFollows());
  const now = useRef(state); // up to date within one tap, before React draws again

  useEffect(() => {
    write(TEAMS_KEY, state.teams);
    write(MORE_KEY, { players: state.players, matches: state.matches, nations: state.nations, news: state.news, off: state.off, only: state.only });
  }, [state]);

  // ── Tell this device's alert subscription what it follows now ──
  // (nothing to do while alerts are off: following also works without them)
  const sync = useCallback(async () => {
    if (!("serviceWorker" in navigator)) return;
    try {
      const reg = await navigator.serviceWorker.ready;
      const subscription = await reg.pushManager.getSubscription();
      if (subscription) await api.post("/api/push/update-favorites", { endpoint: subscription.endpoint, ...followPayload(now.current) });
    } catch (e) {
      console.warn("Could not sync what you follow to your alerts:", e);
    }
  }, []);

  const change = useCallback((next) => { now.current = next; setState(next); sync(); }, [sync]);

  /** kind: "teams", "players", "matches" or "nations". info: what to show for it later ({name, …}; a team's name). */
  const toggle = useCallback((kind, key, info) => {
    if (!key) return;
    const list = { ...now.current[kind] };
    if (key in list) delete list[key]; else list[key] = info;
    change({ ...now.current, [kind]: list, only: true });
  }, [change]);

  const isFavorite = useCallback((team) => Boolean(team && state.teams[team]), [state.teams]);
  const toggleFavorite = useCallback((team, name) => toggle("teams", team, name || team), [toggle]);
  const favoriteList = useMemo(() => Object.entries(state.teams).map(([team_url, team_name]) => ({ team_url, team_name })), [state.teams]);
  return {
    favoriteList, isFavorite, toggleFavorite,
    players: state.players, matches: state.matches, nations: state.nations, news: state.news, off: state.off, only: state.only, toggle,
    /** Alerts about a topic of news. just: the phone had no alerts and turns them on for this, so none about any match that goes live. */
    tellNews: useCallback((topic, on, just = false) => {
      const { [topic]: _, ...others } = now.current.news;
      change({ ...now.current, news: on ? { ...others, [topic]: true } : others, only: now.current.only || just });
    }, [change]),
    /** One kind of alert about games ("goal"), on or off. */
    tellKind: useCallback((kind, on) => {
      const { [kind]: _, ...others } = now.current.off;
      change({ ...now.current, off: on ? others : { ...others, [kind]: true } });
    }, [change]),
    /** Alerts about every match that goes live, for a phone that follows nothing. */
    hearAll: useCallback(() => {
      const { live: _, ...off } = now.current.off;
      change({ ...now.current, off, only: false });
    }, [change]),
    payload: useCallback(() => followPayload(now.current), []),
  };
}
