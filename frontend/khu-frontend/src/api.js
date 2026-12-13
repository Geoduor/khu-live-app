/**
 * api.js — Connects React frontend to the KHU FastAPI backend
 *
 * Locally: falls back to http://localhost:8000 automatically.
 * In production (Vercel): set REACT_APP_API_URL to your deployed
 * Render backend URL, e.g. https://khu-backend.onrender.com
 */
import axios from "axios";

// public/edge-config.js can point the app at the Cloudflare Worker without rebuilding (see docs/EDGE_SETUP.md).
const EDGE = (typeof window !== "undefined" && window.KHU_EDGE) || {};
const API_BASE = EDGE.apiBase || process.env.REACT_APP_API_URL || "http://localhost:8000";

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
  return `${API_BASE}/api/logo?url=${encodeURIComponent(rawUrl)}`;
}

const api = axios.create({
  baseURL: API_BASE,
  timeout: 60000, // Render's free tier can take ~30-60s to wake from sleep
});

// ── Leagues ──
export const getLeagues = () => api.get("/api/leagues").then(r => r.data);

// ── Standings ──
export const getStandings = (leagueKey) =>
  api.get(`/api/standings/${leagueKey}`).then(r => r.data);

export const getAllStandings = () =>
  api.get("/api/standings/all").then(r => r.data);

// ── Fixtures & Results ──
export const getFixtures = () => api.get("/api/fixtures").then(r => r.data);
export const getResults = () => api.get("/api/results").then(r => r.data);
export const getLiveMatches = () => api.get("/api/live").then(r => r.data);
export const getPlayoffBracket = () => api.get("/api/playoffs/nlm").then(r => r.data);
export const getTeamProfile = (url, name = "", league = "") => api.get("/api/team", { params: { url, name, league } }).then(r => r.data);
export const getMatchDetail = (url) => api.get("/api/match", { params: { url } }).then(r => r.data);
export const getAllTeamsFlat = () => api.get("/api/teams/all").then(r => r.data);
export const updatePushFavorites = (endpoint, favoriteTeams) =>
  api.post("/api/push/update-favorites", { endpoint, favoriteTeams }).then(r => r.data);

export const getTopScorers = (leagueShort = "") =>
  api.get("/api/players/top-scorers", { params: leagueShort ? { league_short: leagueShort } : {} }).then(r => r.data);

// ── Tournaments (separate from league data) ──
export const getTournaments = () => api.get("/api/tournaments").then(r => r.data);
export const getTournament = (id) => api.get(`/api/tournaments/${encodeURIComponent(id)}`).then(r => r.data);
export const getTournamentMatch = (id, matchId) => api.get(`/api/tournaments/${encodeURIComponent(id)}/match/${encodeURIComponent(matchId)}`).then(r => r.data);

// ── Past matches archive + status notices ──
export const getMatchHistory = (params = {}) => api.get("/api/matches/history", { params }).then(r => r.data);
export const getMatchNotices = () => api.get("/api/match-notices").then(r => r.data);

// ── Sponsor slot + season history ──
export const getSponsors = () => api.get("/api/sponsors/active").then(r => r.data);
export const sponsorLogoUrl = (id) => `${API_BASE}/api/sponsors/${encodeURIComponent(id)}/logo`;
export const getSeasons = () => api.get("/api/seasons").then(r => r.data);
export const getSeason = (label) => api.get(`/api/seasons/${encodeURIComponent(label)}`).then(r => r.data);
export const getHonours = () => api.get("/api/history/honours").then(r => r.data);
export const getLatestRoundup = () => api.get("/api/roundups/latest").then(r => r.data);

// ── Players ──
export const getPlayer = (id) => api.get(`/api/players/${encodeURIComponent(id)}`).then(r => r.data);
export const playerPhotoUrl = (id, version = "") => `${API_BASE}/api/players/${encodeURIComponent(id)}/photo${version ? `?v=${encodeURIComponent(version)}` : ""}`;

// ── Health check ──
// ── Shop ──
export const getShopStores = () => api.get("/api/shop/stores").then(r => r.data);
export const getShopStore = (id) => api.get(`/api/shop/stores/${encodeURIComponent(id)}`).then(r => r.data);
export const shopImageUrl = (id) => `${API_BASE}/api/shop/images/${encodeURIComponent(id)}`;
export const shopLogoUrl = (id) => `${API_BASE}/api/shop/stores/${encodeURIComponent(id)}/logo`;
export const createShopOrder = (payload, humanToken = "") =>
  api.post("/api/shop/orders", payload, humanToken ? { headers: { "x-turnstile-token": humanToken } } : undefined).then(r => r.data);
export const getShopOrder = (id, phone) => api.get(`/api/shop/orders/${encodeURIComponent(id)}`, { params: { phone } }).then(r => r.data);

export const getHealth = () => api.get("/api/health").then(r => r.data);

// ── Manual refresh trigger ──
export const refreshData = () => api.post("/api/refresh").then(r => r.data);

export default api;
