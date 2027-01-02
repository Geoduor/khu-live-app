/**
 * api.js — Connects React frontend to the KHU FastAPI backend
 *
 * Locally: falls back to http://localhost:8000 automatically.
 * In production (Vercel): set REACT_APP_API_URL to your deployed
 * Render backend URL, e.g. https://khu-backend.onrender.com
 */
import axios from "axios";
import { inPhoneTime } from "./utils/clock";

// public/edge-config.js can point the app at the Cloudflare Worker without rebuilding (see docs/EDGE_SETUP.md).
const EDGE = (typeof window !== "undefined" && window.KHU_EDGE) || {};
export const API_BASE = EDGE.apiBase || process.env.REACT_APP_API_URL || "http://localhost:8000";
// The Worker's own address is slow to reach from Kenya: its answers come from Europe, over a connection that first has to
// be made. This website is near and connected already, and its /api/ leads to the same Worker (vercel.json). So pictures
// come that way (picture), and whatever is public when it is first asked for (read). docs/EDGE_SETUP.md
const VIA_SITE = Boolean(EDGE.siteReads || process.env.REACT_APP_SITE_READS);
const picture = (path) => (VIA_SITE ? path : API_BASE + path);

/**
 * teamLogoUrl — routes a KHU-hosted team logo through our own backend's
 * /api/logo proxy instead of loading it directly from
 * kenyahockeyunion.org in the browser. Their server has been serving
 * broken images to us directly (likely referrer/hotlink protection —
 * our backend's own scrape requests succeed with browser-style headers,
 * but the browser's direct <img> load to their domain doesn't), so this
 * sidesteps that entirely: our backend fetches it server-side and
 * streams it back under our own domain.
 *
 * Pass-through for anything that isn't a kenyahockeyunion.org URL
 * (there shouldn't be any today, but this keeps it safe if that ever
 * changes) and for empty/missing URLs (TeamLogo's fallback handles those).
 */
export function teamLogoUrl(rawUrl) {
  if (!rawUrl) return rawUrl;
  if (!rawUrl.includes("kenyahockeyunion.org")) return rawUrl;
  return picture(`/api/logo?url=${encodeURIComponent(rawUrl)}`);
}

/** The crest as it was uploaded to KHU's site, for a picture to share: larger, and not cut to a square. */
export const fullLogoUrl = (rawUrl) => teamLogoUrl(String(rawUrl || "").replace(/-\d+x\d+(?=\.\w+$)/, ""));

/** A picture of this website at the Worker's own address, for when it does not come; "" for any other picture. */
export const pictureElsewhere = (src) => (VIA_SITE && String(src).startsWith("/api/") ? API_BASE + src : "");
/** For <img onError>: tries that other address, once. False when there is nothing left to try. */
export function pictureAgain(img) {
  const other = pictureElsewhere(img.getAttribute("src"));
  if (other) img.src = other;
  return Boolean(other);
}

const api = axios.create({
  baseURL: API_BASE,
  timeout: 60000, // generous, for slow mobile connections
});

// ── Asking for what is public ──
const SITE_TIMEOUT_MS = 20000;
const SHARE_MS = 5000;       // on a weak connection an answer may never come: whoever looks later asks again
const asked = new Set();     // what has come through the website since the app was opened
const onTheWay = new Map();  // two parts of the app that want the same thing at once share one answer

// The first time through the website, because somebody is waiting for it. After that straight from the Worker: the lists
// are looked at again every 45 seconds without anybody waiting, and Vercel's plan has a limit on requests. Also when the
// website's way fails or answers with a page instead of data.
async function ask(key, path, params) {
  const config = params ? { params } : undefined;
  if (VIA_SITE && !asked.has(key)) {
    asked.add(key);
    try {
      const { data } = await api.get(path, { ...config, baseURL: "", timeout: SITE_TIMEOUT_MS });
      if (data && typeof data === "object") return data;
    } catch { /* the Worker's own address then */ }
  }
  return (await api.get(path, config)).data;
}

function read(path, params) {
  const key = lastKey(path, params), same = onTheWay.get(key);
  if (same && Date.now() - same.at < SHARE_MS) return same.answer;
  const mine = { at: Date.now() };
  onTheWay.set(key, mine);
  mine.answer = ask(key, path, params).finally(() => { if (onTheWay.get(key) === mine) onTheWay.delete(key); });
  return mine.answer;
}

// ── The last good answer, shown instantly next time ──
// Every page used to open on a spinner and wait for the network, even when the phone had seen the
// same table a minute ago. Now each kept answer is saved on the phone; a page opens with it at once
// (peek…) and swaps in the fresh answer the moment it arrives. Live scores are never kept this way.
const LAST_PREFIX = "khu_last:";
const LAST_INDEX = "khu_last_index";
const LAST_MAX_ENTRIES = 40;        // most-recently used pages; older ones are dropped
const LAST_MAX_CHARS = 1000000;     // one answer bigger than this is not saved on the phone (a season's results: 420,000)
const LAST_BIG_CHARS = 200000;      // one bigger than this is written again only every LAST_BIG_GAP_MS: the lists come
const LAST_BIG_GAP_MS = 5 * 60000;  // every 45 seconds, and writing so much each time makes a slow phone stutter
const written = new Map();          // when each of those was written last
const LAST_MAX_AGE_MS = 14 * 24 * 3600 * 1000;
const lastMemory = new Map();

function lastKey(path, params) {
  const p = params ? Object.keys(params).filter((k) => params[k] !== undefined && params[k] !== null && params[k] !== "").sort()
    .map((k) => `${k}=${params[k]}`).join("&") : "";
  return path + (p ? `?${p}` : "");
}

// ── The scores that came inside the page ──
// The home page is drawn on the server with the latest scores already in it (docs/HOME_PAGE.md) and carries
// the same answers as JSON in <script id="first-data">: {at, data: {"/api/results": …}, leaders: {…}}.
// On a phone with no saved copy (a first visit, or Google reading the page), or an older one, the app opens
// with these, so nobody waits for the network to see the last results. Its lists are short (`partial`), so
// they are only shown until the full answer arrives and are never saved over a full copy.
let pageData; // undefined: not read yet; null: none in this page

/** For the server, which draws the page from the answers it has just fetched. */
export function setPageData(d) { pageData = d || null; lastMemory.clear(); }

function inPage() {
  if (pageData === undefined) {
    pageData = null;
    try {
      const d = JSON.parse(document.getElementById("first-data").textContent);
      if (d && d.at > 0 && d.data) pageData = d;
    } catch { /* not in this page */ }
  }
  return pageData && Date.now() - pageData.at <= LAST_MAX_AGE_MS ? pageData : null;
}

/** {at, data} for an address: this phone's saved copy, or the one in the page if that is newer. Never throws. */
function lastSeen(key) {
  const mem = lastMemory.get(key);
  if (mem) return mem;
  let best = null;
  try {
    const { at, data } = JSON.parse(localStorage.getItem(LAST_PREFIX + key));
    if (at && data && Date.now() - at <= LAST_MAX_AGE_MS) best = { at, data };
  } catch { /* nothing saved, or storage blocked */ }
  const page = inPage();
  if (page?.data[key] && (!best || page.at > best.at)) best = { at: page.at, data: page.data[key] };
  if (best) lastMemory.set(key, best);
  return best;
}

/** What this phone last got for this address (or null). Never throws. */
export const peek = (path, params) => lastSeen(lastKey(path, params))?.data ?? null;

function remember(key, data) {
  if (!data || typeof data !== "object" || data.error) return; // never keep an error as "the last good answer"
  const at = Date.now();
  lastMemory.set(key, { at, data });
  try {
    const raw = JSON.stringify({ at, data });
    if (raw.length > LAST_MAX_CHARS) return;
    if (raw.length > LAST_BIG_CHARS && at - (written.get(key) ?? -Infinity) < LAST_BIG_GAP_MS) return;
    let index = [];
    try { index = JSON.parse(localStorage.getItem(LAST_INDEX) || "[]"); } catch { index = []; }
    if (!Array.isArray(index)) index = [];
    index = index.filter((k) => k !== key);
    index.push(key);
    while (index.length > LAST_MAX_ENTRIES) localStorage.removeItem(LAST_PREFIX + index.shift());
    for (;;) {
      try { localStorage.setItem(LAST_PREFIX + key, raw); break; } catch (e) {
        if (index.length < 2) throw e;
        localStorage.removeItem(LAST_PREFIX + index.shift()); // full: the page looked at longest ago makes room
      }
    }
    localStorage.setItem(LAST_INDEX, JSON.stringify(index));
    if (raw.length > LAST_BIG_CHARS) written.set(key, at);
  } catch { /* storage full or blocked: the in-memory copy still helps for this visit */ }
}

/** GET that also keeps the answer for next time. `keep(data)` can refuse (e.g. a match still being played). */
const kept = (path, params, keep) => read(path, params).then((data) => {
  if (!keep || keep(data)) remember(lastKey(path, params), data);
  return data;
});

// ── Leagues ──
export const getLeagues = () => kept("/api/leagues");
export const peekLeagues = () => peek("/api/leagues");

// ── Standings ──
export const getStandings = (leagueKey) => kept(`/api/standings/${leagueKey}`);

export const getAllStandings = () => kept("/api/standings/all");
export const peekAllStandings = () => peek("/api/standings/all");

/** {leagueKey: top row} for the home screen, from full tables. */
export function leadersOf(d) {
  const out = {};
  Object.entries(d?.standings || {}).forEach(([k, v]) => {
    const top = (v?.standings || [])[0];
    if (top && String(top.points) !== "0") out[k] = top; // nobody leads a new season's table of zeros
  });
  return out;
}
/** The same from what this phone has: its saved tables, or the leaders in the page if those are newer. */
export function peekLeaders() {
  const saved = lastSeen(lastKey("/api/standings/all"));
  const page = inPage();
  return page?.leaders && (!saved || page.at > saved.at) ? page.leaders : leadersOf(saved?.data);
}

/** A league's table with the games that are left in it, for What if? (utils/whatif.js). */
export const getWhatIf = (leagueKey) => kept(`/api/whatif/${leagueKey}`);
export const peekWhatIf = (leagueKey) => peek(`/api/whatif/${leagueKey}`);

// ── Fixtures & Results ──
export const getFixtures = () => kept("/api/fixtures");
export const peekFixtures = () => peek("/api/fixtures");
export const getResults = () => kept("/api/results");
export const peekResults = () => peek("/api/results");
export const getLiveMatches = () => read("/api/live").then((data) => ({ ...data, live: (data.live || []).map((m) => inPhoneTime(m, data.now)) }));
export const getPlayoffBracket = () => kept("/api/playoffs/nlm", undefined, (d) => !JSON.stringify(d).includes('"LIVE"'));
export const peekPlayoffBracket = () => peek("/api/playoffs/nlm");
export const getTeamProfile = (url, name = "", league = "") => kept("/api/team", { url, name, league }, (d) => !d.live?.length);
export const peekTeamProfile = (url, name = "", league = "") => peek("/api/team", { url, name, league });
// A finished match never changes, so it is kept; one still being played is not.
export const getMatchDetail = (url) => kept("/api/match", { url }, (d) => !d.is_live).then((d) => inPhoneTime(d, d.now));
export const peekMatchDetail = (url) => peek("/api/match", { url });
export const getAllTeamsFlat = () => kept("/api/teams/all");
export const peekAllTeamsFlat = () => peek("/api/teams/all");
/** Every club, player and tournament there is (backend: search_list.py). The phone keeps it and searches it itself. */
export const getSearchIndex = () => kept("/api/search/index");
export const peekSearchIndex = () => peek("/api/search/index");
/** An address of our API as a link, e.g. a match's calendar file. */
export const apiLink = (path) => `${API_BASE}${path}`;

/** Scorers, cards, clubs and standout games of a league, for a season ("" = this one). */
export const getStats = (league, season = "") => kept("/api/stats", { league, season });
export const peekStats = (league, season = "") => peek("/api/stats", { league, season });

// ── Tournaments (separate from league data) ──
export const getTournaments = () => kept("/api/tournaments");
export const peekTournaments = () => peek("/api/tournaments");
export const getTournament = (id) => read(`/api/tournaments/${encodeURIComponent(id)}`);
export const getTournamentMatch = (id, matchId) => read(`/api/tournaments/${encodeURIComponent(id)}/match/${encodeURIComponent(matchId)}`);

// ── Kenya's national teams (backend: kenya.py) ──
/** The six teams and what each plays next. Not kept while a game is on: a score is never shown from yesterday. */
export const getKenya = () => kept("/api/kenya", undefined, (d) => !d.teams?.some((t) => t.next?.game?.live));
export const peekKenya = () => peek("/api/kenya");
/** One team: next game, tournaments with games and squads, finishes, opponents, scorers. team: "men", "women-u21", … */
export const getKenyaTeam = (team) => kept(`/api/kenya/${team}`, undefined, (d) => !d.next?.game?.live);
export const peekKenyaTeam = (team) => peek(`/api/kenya/${team}`);
// One game in full, by its number at FIH. Kept on the phone once it is over and everything about it is there.
export const getKenyaGame = (number) => kept(`/api/kenya/game/${number}`, undefined, (d) => Boolean(d.score && d.sheet));
export const peekKenyaGame = (number) => peek(`/api/kenya/game/${number}`);
export const getKenyaUmpires = () => kept("/api/kenya/umpires");
export const peekKenyaUmpires = () => peek("/api/kenya/umpires");
export const getKenyaClubs = () => kept("/api/kenya/clubs");
export const peekKenyaClubs = () => peek("/api/kenya/clubs");

// ── "Who will win?" (backend: fan_votes.py; the votes so far come with the game's page) ──
/** answer: "home", "draw" or "away". voter: this phone's random number. Returns the votes with this one in them. */
export const sendVote = (game, answer, voter) => api.post("/api/votes", { game, answer, voter }).then((r) => r.data);

// ── Past matches archive + status notices ──
export const getMatchHistory = (params = {}) => kept("/api/matches/history", params);
export const peekMatchHistory = (params = {}) => peek("/api/matches/history", params);
export const getMatchNotices = () => read("/api/match-notices");

// ── A team's results in every season we hold, and two teams' past meetings ──
export const getTeamHistory = (name, league = "") => kept("/api/teams/history", { name, league });
export const peekTeamHistory = (name, league = "") => peek("/api/teams/history", { name, league });
/** before (YYYY-MM-DD): only meetings before that day, e.g. before the match being looked at. */
export const getHeadToHead = (a, b, league = "", before = "") => kept("/api/matches/h2h", { a, b, league, before });
export const peekHeadToHead = (a, b, league = "", before = "") => peek("/api/matches/h2h", { a, b, league, before });

// ── Sponsor slot + season history ──
export const getSponsors = () => kept("/api/sponsors/active");
export const peekSponsors = () => peek("/api/sponsors/active");
export const sponsorLogoUrl = (id) => `${API_BASE}/api/sponsors/${encodeURIComponent(id)}/logo`;
export const getSeasons = () => kept("/api/seasons");
export const peekSeasons = () => peek("/api/seasons");
export const getSeason = (label) => kept(`/api/seasons/${encodeURIComponent(label)}`);
export const peekSeason = (label) => peek(`/api/seasons/${encodeURIComponent(label)}`);
export const getLatestRoundup = () => kept("/api/roundups/latest");
export const peekLatestRoundup = () => peek("/api/roundups/latest");
export const getKhuNews = () => kept("/api/news");
export const peekKhuNews = () => peek("/api/news");
/** A post's picture as our server keeps it (`pic` in the list): "small", or "cover" for the first of the page. */
export const newsPictureUrl = (pic, size) => picture(`/api/news/pic/${pic}-${size}.webp`);
export const getOnThisDay = () => kept("/api/on-this-day");
export const peekOnThisDay = () => peek("/api/on-this-day");
export const getHighlights = () => kept("/api/highlights/latest");
export const peekHighlights = () => peek("/api/highlights/latest");
/** A video thumbnail served by our backend (".../api/yt-thumb/<id>.jpg"), so YouTube is only contacted on play. */
export const ytThumbUrl = (id) => picture(`/api/yt-thumb/${encodeURIComponent(id)}.jpg`);

// ── Players ──
/** Players at a new club, for a season ("" = this one). */
export const getMoves = (season = "") => kept("/api/players/moves", { season });
export const peekMoves = (season = "") => peek("/api/players/moves", { season });
export const getPlayer = (id) => kept(`/api/players/${encodeURIComponent(id)}`);
export const peekPlayer = (id) => peek(`/api/players/${encodeURIComponent(id)}`);
export const playerPhotoUrl = (id, version = "") => `${API_BASE}/api/players/${encodeURIComponent(id)}/photo${version ? `?v=${encodeURIComponent(version)}` : ""}`;

// ── A game whose score is entered at the ground (backend: ground.py). The key of the link goes in a header, never in an address. ──
export const getGround = (key) => api.get("/api/ground", { headers: { "x-score-key": key }, timeout: 20000 }).then((r) => r.data);
export const sendGround = (key, steps) => api.post("/api/ground", { steps }, { headers: { "x-score-key": key }, timeout: 20000 }).then((r) => r.data);

// ── Score predictions (backend: predictions.py). The player's number is a key, so it goes in a header, never in an address. ──
/** The games whose score can be predicted now, the same for everybody. */
export const getPredictGames = () => kept("/api/predict/games");
export const peekPredictGames = () => peek("/api/predict/games");
const asPlayer = (number) => ({ headers: number ? { "x-player": number } : {}, timeout: 20000 });
/** What this player said, the points, the played games and the groups. */
export const myPredictions = (number) => api.get("/api/predict", asPlayer(number)).then((r) => r.data);
/** said: [home, away]. */
export const sendPrediction = (number, game, [home, away]) => api.post("/api/predict", { game, home, away }, asPlayer(number)).then((r) => r.data);
export const forgetPredictions = (number) => api.post("/api/predict/forget", {}, asPlayer(number)).then((r) => r.data);
const groupPath = (code, act = "") => `/api/predict/groups/${encodeURIComponent(code)}${act && `/${act}`}`;
export const makeGroup = (number, name, nick) => api.post("/api/predict/groups", { name, nick }, asPlayer(number)).then((r) => r.data);
export const getGroup = (number, code) => api.get(groupPath(code), asPlayer(number)).then((r) => r.data);
export const joinGroup = (number, code, nick) => api.post(groupPath(code, "join"), { nick }, asPlayer(number)).then((r) => r.data);
export const leaveGroup = (number, code) => api.post(groupPath(code, "leave"), {}, asPlayer(number)).then((r) => r.data);
export const removeFromGroup = (number, code, n) => api.post(groupPath(code, "remove"), { n }, asPlayer(number)).then((r) => r.data);

// ── Fantasy hockey (backend: fantasy.py). The groups of friends are those of the predictions. ──
// One game per league (PLM, PLW, SLM, SLW). The men's Premier League goes without ?league=, as before the leagues.
export const FANTASY_LEAGUE = "PLM";
const inLeague = (path, league) => (league && league !== FANTASY_LEAGUE ? `${path}${path.includes("?") ? "&" : "?"}league=${encodeURIComponent(league)}` : path);
/** The leagues that have a game, and which of them are open: {leagues: [{short, name, open}]}. */
export const getFantasyLeagues = () => kept("/api/fantasy/leagues");
/** A league's game, the same for everybody: rules, clubs, players with prices and points, and the week to come. */
export const getFantasy = (league) => kept(inLeague("/api/fantasy", league));
export const peekFantasy = (league) => peek(inLeague("/api/fantasy", league));
/** This player's team, points and places in a league's game. */
export const myFantasy = (number, league) => api.get(inLeague("/api/fantasy/me", league), asPlayer(number)).then((r) => r.data);
export const saveFantasy = (number, players, captain, league) => api.post(inLeague("/api/fantasy", league), { players, captain }, asPlayer(number)).then((r) => r.data);
/** Where a player's points come from, game by game. */
export const getFantasyPlayer = (n, league) => read(inLeague(`/api/fantasy/player/${n}`, league));
/** The team of somebody in a group, in the week that started last. */
export const getFriendTeam = (number, code, n, league) => api.get(inLeague(`/api/fantasy/groups/${encodeURIComponent(code)}/${n}`, league), asPlayer(number)).then((r) => r.data);

// ── Shop ──
export const getShopStores = () => api.get("/api/shop/stores").then(r => r.data);
export const getShopStore = (id) => api.get(`/api/shop/stores/${encodeURIComponent(id)}`).then(r => r.data);
export const shopImageUrl = (id) => `${API_BASE}/api/shop/images/${encodeURIComponent(id)}`;
export const shopLogoUrl = (id) => `${API_BASE}/api/shop/stores/${encodeURIComponent(id)}/logo`;
export const createShopOrder = (payload, humanToken = "") =>
  api.post("/api/shop/orders", payload, humanToken ? { headers: { "x-turnstile-token": humanToken } } : undefined).then(r => r.data);
export const getShopOrder = (id, phone) => api.get(`/api/shop/orders/${encodeURIComponent(id)}`, { params: { phone } }).then(r => r.data);

export const getHealth = () => api.get("/api/health").then(r => r.data);

// ── Ahead of time ──
/**
 * Fetches, one after the other, what pages that are often opened need, so that they open with it the first time too.
 * Only what this phone has no copy of from the last day, and nothing on a very slow connection or one that saves data.
 */
const AHEAD = [["/api/news", getKhuNews], ["/api/tournaments", getTournaments], ["/api/predict/games", getPredictGames], ["/api/seasons", getSeasons], ["/api/search/index", getSearchIndex]];
export async function fetchAhead() {
  const line = (typeof navigator !== "undefined" && navigator.connection) || {};
  if (line.saveData || /2g/.test(line.effectiveType || "")) return;
  for (const [key, get] of AHEAD) {
    if (Date.now() - (lastSeen(key)?.at || 0) < 24 * 3600 * 1000) continue;
    try { await get(); } catch { return; } // no connection: the pages ask for themselves
  }
}

// ── Manual refresh trigger ──
export const refreshData = () => api.post("/api/refresh").then(r => r.data);

export default api;
