import { useState, useEffect, useCallback, useContext, useMemo, useRef, Suspense } from "react";
import "./App.css";
import { getLeagues, getStandings, getFixtures, getResults, getLiveMatches, getHealth, getShopStores,
  peekLeagues, peekFixtures, peekResults, peekAllStandings, fetchAhead } from "./api";
import { usePushNotifications } from "./hooks/usePushNotifications";
import { useFavorites } from "./hooks/useFavorites";
import { useTheme } from "./hooks/useTheme";
import TableView, { PastSeason } from "./components/TableView";
import LeaguePills from "./components/LeaguePills";
import MatchRows from "./components/MatchRows";
import LoadingState from "./components/LoadingState";
import EmptyState from "./components/EmptyState";
import ErrorState from "./components/ErrorState";
import WaitScreen from "./components/WaitScreen";
import AppLink from "./components/AppLink";
import TeamProfile from "./components/TeamProfile";
import { PastResults, UnplayedGames } from "./components/PastMatches";
import PlayerProfile from "./components/PlayerProfile";
import SponsorSlot from "./components/SponsorSlot";
import ScoreTicker from "./components/ScoreTicker";
import { trackView } from "./utils/track";
import MatchDetail from "./components/MatchDetail";
import PlayoffBracket from "./components/PlayoffBracket";
import OnboardingPicker from "./components/OnboardingPicker";
import TeamLogo from "./components/TeamLogo";
import InstallBanner from "./components/InstallBanner";
import { useInstallPrompt } from "./hooks/useInstallPrompt";
import ConsentBanner, { PrivacyLinks } from "./components/ConsentBanner";
import { readInitial, writeHash, parseHash } from "./utils/tabHash";
import { FollowContext, OpenPageContext, OpenVersusContext } from "./utils/navContext";
import { canPredict } from "./utils/predict";
import { PredictLink } from "./components/ReviewLink";
import { lazyPage, preloadWhenIdle } from "./utils/lazyPage";

// Pages that are not needed at the start load on their own, fetched quietly once the app is open.
const CupsTab = lazyPage(() => import("./components/CupsTab"));
const ShopView = lazyPage(() => import("./components/ShopView"));
const SearchView = lazyPage(() => import("./components/SearchView"));
const FollowingView = lazyPage(() => import("./components/FollowingView"));
const SeasonReview = lazyPage(() => import("./components/SeasonReview"));
const Eleven = lazyPage(() => import("./components/Eleven"));
const Ground = lazyPage(() => import("./components/Ground"));
const Predict = lazyPage(() => import("./components/Predict"));
const Fantasy = lazyPage(() => import("./components/Fantasy"));
const WhatIf = lazyPage(() => import("./components/WhatIf"));
const WeekendPoster = lazyPage(() => import("./components/WeekendPoster"));
import NewsView from "./components/KhuNews";
import { VersusView } from "./components/HeadToHead";
import HomeView from "./components/HomeView";
import { BagIcon, InstallIcon, MoonIcon, SunIcon, BellIcon, SearchIcon } from "./components/HeaderIcons";
import { SantaHat, Snowfall, FestiveLights } from "./components/Festive";
import { isFestive } from "./utils/festive";
import { statusText } from "./utils/statusText";

const svg = (children) => (
  <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor"
       strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
);
// `href` is the web page with the same content, for a tap before the app has loaded (see AppLink).
const TABS = [
  { id: "home", label: "Home", href: "/", icon: svg(<><path d="M3 11l9-7 9 7" /><path d="M5 10v10h14V10" /><path d="M10 20v-6h4v6" /></>) },
  { id: "table", label: "Table", href: "/leagues/", icon: svg(<><path d="M4 20V10" /><path d="M10 20V4" /><path d="M16 20v-8" /><path d="M22 20H2" /></>) },
  { id: "fixtures", label: "Fixtures", href: "/fixtures/", icon: svg(<><rect x="3" y="5" width="18" height="16" rx="3" /><path d="M3 10h18" /><path d="M8 3v4M16 3v4" /></>) },
  { id: "results", label: "Results", href: "/results/", icon: svg(<><circle cx="12" cy="12" r="9" /><path d="M8 12.5l2.7 2.7L16 9.5" /></>) },
  { id: "tournaments", label: "Cups", href: "/tournaments/", icon: svg(<><path d="M8 4h8v5a4 4 0 0 1-8 0V4z" /><path d="M8 6H4v1a4 4 0 0 0 4 4M16 6h4v1a4 4 0 0 1-4 4" /><path d="M12 13v4M8 20h8M10 17h4" /></>) },
];

const POLL_INTERVAL_MS = 45000; // 45s — matches FotMob/SofaScore live polling cadence
const LIVE_POLL_MS = 15000;
const ON_SERVER = typeof window === "undefined"; // the home page is also drawn on the server (entry-server.jsx)

function App() {
  const [initialPlace] = useState(() => readInitial()); // tab (and league) remembered in the address
  const [tab, setTab] = useState(initialPlace.tab);
  // Each list opens with what this phone saw last (see api.js "last good answer"), then refreshes.
  const [firstLook] = useState(() => ({ leagues: peekLeagues(), fixtures: peekFixtures(), results: peekResults() }));
  const [leagues, setLeagues] = useState(() => firstLook.leagues?.leagues || []);
  const [selectedLeague, setSelectedLeague] = useState(initialPlace.league || "premier_league_men");
  const [past, setPast] = useState(initialPlace.past); // Table tab on an old season: {season, short}; null = this season
  const [tableView, setTableView] = useState(initialPlace.view); // Table tab: "table" | "stats" | "moves" | "results" (of an old season)
  const [standings, setStandings] = useState(null);
  const [fixtures, setFixtures] = useState(() => firstLook.fixtures);
  const [results, setResults] = useState(() => firstLook.results);
  const [live, setLive] = useState(null);
  const [health, setHealth] = useState(null);

  const [loadingLeagues, setLoadingLeagues] = useState(() => !(firstLook.leagues?.leagues || []).length);
  const [loadingStandings, setLoadingStandings] = useState(true);
  const [loadingFixtures, setLoadingFixtures] = useState(() => !firstLook.fixtures);
  const [loadingResults, setLoadingResults] = useState(() => !firstLook.results);
  const [isTabVisible, setIsTabVisible] = useState(() => ON_SERVER || !document.hidden);

  const [backendError, setBackendError] = useState(null);
  const [wakeAttempt, setWakeAttempt] = useState(0); // >0 while the first load is being retried

  // ── Navigation overlay: team profile / match detail ──
  // Kept as a simple stack so "Back" always returns to exactly where you were,
  // same pattern FotMob uses for drill-down navigation without full page reloads.
  const [overlay, setOverlay] = useState(initialPlace.overlay); // { type: 'team'|'match'|..., url } | null — restored from the address after a refresh
  const [cups, setCups] = useState(initialPlace.cups); // Cups tab: champions / open tournament / Men-Women / Matches-Tables
  // Back from a team returns to the list it was opened from; anywhere else it closes, as before. A followed club without
  // a KHU page is known by its name only (teamKey), which is no address.
  const openTeam = (url, name = "", league = "") => setOverlay((prev) => ({ type: "team", url: /^https?:/.test(url || "") ? url : "", name, league, from: prev?.type === "following" ? prev : null }));
  const openMatch = (url) => setOverlay((prev) => ({ type: "match", url, from: prev && prev.type !== "match" ? prev : null }));
  const openBracket = () => setOverlay({ type: "bracket" });
  // "Back" from a player returns to the screen they were opened from (e.g. the team page).
  const openPlayer = (id) => setOverlay((prev) => ({ type: "player", id, from: prev && prev.type !== "player" ? prev : null }));
  const closeOverlay = () => setOverlay(null);
  useEffect(() => preloadWhenIdle([PastSeason, CupsTab, SearchView, FollowingView, ShopView, SeasonReview, WeekendPoster, Eleven, Predict, Fantasy, WhatIf]), []);
  useEffect(() => preloadWhenIdle([{ preload: fetchAhead }], 6000), []);
  // Head-to-head page for two teams; Back returns to whatever was open before it.
  const openVersus = useCallback(({ a, b, league = "" }) => {
    if (!a || !b) return;
    setOverlay((prev) => ({ type: "versus", a, b, league, from: prev && prev.type !== "versus" ? prev : null }));
    window.scrollTo(0, 0);
  }, []);
  // Any other page on top; Back returns to what was open before it. A page of the same kind takes its place.
  const openPage = useCallback((page) => { setOverlay((prev) => ({ ...page, from: prev?.type === page.type ? prev.from : prev })); window.scrollTo(0, 0); }, []);
  // Score ticker taps: open a league match, or jump to a tournament's page (Men/Women kept).
  const tickerOpenMatch = useCallback((url) => setOverlay({ type: "match", url }), []);
  const tickerOpenTournament = useCallback((tid, cat) => {
    setOverlay(null); setTab("tournaments"); setCups({ mode: "cups", tid, cat: cat || null, view: "matches" });
    window.scrollTo(0, 0);
  }, []);
  // Kenya's national teams, a part of the Cups tab; without a team the one that plays next.
  const openKenya = useCallback((team, event) => {
    setOverlay(null); setTab("tournaments"); setCups({ mode: "kenya", tid: event || null, cat: team || null, view: null });
    window.scrollTo(0, 0);
  }, []);
  // A year on the champions list opens that season on the Table page.
  const openSeason = useCallback((season) => { setPast(season ? { season, short: "" } : null); setTableView("table"); setTab("table"); window.scrollTo(0, 0); }, []);
  // The Shop button only appears once at least one store has been set up.
  const [shopOpen, setShopOpen] = useState(false);
  useEffect(() => {
    if (typeof getShopStores !== "function") return;
    getShopStores()
      .then((d) => setShopOpen(((d && d.stores) || []).length > 0))
      .catch(() => {});
  }, []);

  // Keep the address bar in step with the open tab so a refresh stays put, and follow manual address changes.
  useEffect(() => { writeHash({ tab, league: selectedLeague, past, view: tableView, cups, overlay }); }, [tab, selectedLeague, past, tableView, cups, overlay]);
  useEffect(() => {
    const onHash = () => { const p = parseHash(window.location.hash); setTab(p.tab); if (p.league) setSelectedLeague(p.league); setPast(p.past); setTableView(p.view); setCups(p.cups); setOverlay(p.overlay); };
    // Back and Forward between screens: some browsers report these as popstate only.
    window.addEventListener("hashchange", onHash);
    window.addEventListener("popstate", onHash);
    return () => { window.removeEventListener("hashchange", onHash); window.removeEventListener("popstate", onHash); };
  }, []);
  // A league in the address that doesn't exist falls back to the default instead of showing an empty table.
  useEffect(() => {
    if (leagues.length && !leagues.some((l) => l.key === selectedLeague)) setSelectedLeague(leagues.some((l) => l.key === "premier_league_men") ? "premier_league_men" : leagues[0].key);
  }, [leagues, selectedLeague]);

  // Count which screen is open (see utils/track.js — no cookies, no ids).
  // The Cups tab counts itself, since it has two screens inside.
  useEffect(() => {
    if (overlay) { const v = { team: "team", player: "player", match: "match", bracket: "playoffs", news: "news", search: "search", following: "following", review: "review", poster: "poster", eleven: "eleven", ground: "ground", predict: "predict", fantasy: "fantasy", whatif: "whatif" }[overlay.type]; if (v) trackView(v); }
    else if (tab !== "tournaments") trackView(tab === "table" && past ? "seasons" : tab);
  }, [tab, overlay, past]);

  const { favoriteList, isFavorite, toggleFavorite, players, matches, nations, news, off, only, toggle, tellNews, tellKind, hearAll, payload } = useFavorites();
  const { supported, permission, isSubscribed, loading: pushLoading, subscribe, unsubscribe } = usePushNotifications(payload);
  // What the pages need to follow a match or a player, and to turn the alerts on.
  const follow = useMemo(() => ({
    players, matches, nations, news, off, only, toggle, tellNews, tellKind, hearAll,
    open: () => { setOverlay((prev) => ({ type: "following", from: prev && prev.type !== "following" ? prev : null })); window.scrollTo(0, 0); },
    alerts: { supported, permission, on: isSubscribed, busy: pushLoading, turnOn: async () => (await subscribe())?.success === true, turnOff: unsubscribe },
  }), [players, matches, nations, news, off, only, toggle, tellNews, tellKind, hearAll, supported, permission, isSubscribed, pushLoading, subscribe, unsubscribe]);
  const { toggleTheme, isDark } = useTheme();
  const festive = isFestive();
  const installState = useInstallPrompt();

  // ── Search ──
  const openSearch = useCallback(() => { setOverlay((prev) => (prev?.type === "search" ? prev : { type: "search", q: "", from: prev })); window.scrollTo(0, 0); }, []);
  const searchText = useCallback((q) => setOverlay((prev) => (prev?.type === "search" ? { ...prev, q } : prev)), []);
  /** Open what was found. Back returns to the search, with what was typed; a tab closes it. */
  const openFound = (x, q) => {
    const from = { ...overlay, q };
    const goTab = (open) => { setOverlay(null); open(); window.scrollTo(0, 0); };
    const table = (view) => goTab(() => { setPast(null); setTableView(view); setTab("table"); });
    if (x.kind === "club") setOverlay({ type: "team", url: x.id, name: x.title, league: x.league, from });
    else if (x.kind === "player") setOverlay({ type: "player", id: x.id, from });
    else if (x.kind === "league") { setSelectedLeague(x.id); table("table"); }
    else if (x.kind === "cup") goTab(() => tickerOpenTournament(x.id));
    else if (x.kind === "nation") goTab(() => openKenya(x.id));
    else if (x.kind === "season") goTab(() => openSeason(x.id));
    else if (x.id === "stats" || x.id === "moves") table(x.id);
    else if (x.id === "champions") goTab(() => { setTab("tournaments"); setCups({ mode: "seasons", tid: null, cat: null, view: null }); });
    else if (x.id === "umpires" || x.id === "africa") goTab(() => { setTab("tournaments"); setCups({ mode: "kenya", tid: null, cat: null, view: x.id === "africa" ? "clubs" : x.id }); });
    else if (["news", "following", "bracket", "shop"].includes(x.id)) setOverlay({ type: x.id, from });
    else if (x.id === "review") setOverlay({ type: "review", club: "", league: "PLM", season: "", from });
    else if (x.id === "eleven") setOverlay({ type: "eleven", side: "men", from });
    else if (x.id === "predict") setOverlay({ type: "predict", view: "games", from });
    else if (x.id === "fantasy") setOverlay({ type: "fantasy", view: "team", from });
    else if (x.id === "whatif") setOverlay({ type: "whatif", league: selectedLeague, from });
    else goTab(() => setTab(x.id));
    window.scrollTo(0, 0);
  };

  // ── "Which teams do you follow?" ──
  // Opens only from the home screen's "Follow your club" tile, never by itself: a visitor should see
  // the scores first, and Google marks pages down when something covers them on arrival.
  const [pickingTeams, setPickingTeams] = useState(false);
  const handleTeamsPicked = (chosenTeams) => {
    // chosenTeams is [{team_url, team_name}, ...], or [] if the user tapped "Not now". Teams already followed stay followed.
    chosenTeams.forEach(({ team_url, team_name }) => { if (!isFavorite(team_url)) toggleFavorite(team_url, team_name); });
    setPickingTeams(false);
  };

  // ── Track browser tab visibility — pause polling when tab is hidden ──
  // (Same technique ESPN/FotMob use to avoid wasting battery/data in background tabs)
  useEffect(() => {
    const handleVisibilityChange = () => setIsTabVisible(!document.hidden);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => document.removeEventListener("visibilitychange", handleVisibilityChange);
  }, []);

  // ── Load leagues list on mount ──
  // The first request can fail on a weak connection, or for a moment while a new
  // version goes live. Retry quietly with a friendly screen instead of failing.
  useEffect(() => {
    let cancelled = false;
    const MAX_ATTEMPTS = 6;
    const attempt = (n) => {
      getLeagues()
        .then(data => {
          if (cancelled) return;
          setLeagues(data.leagues || []);
          setLoadingLeagues(false);
          setBackendError(null);
          setWakeAttempt(0);
        })
        .catch(err => {
          if (cancelled) return;
          console.error("Failed to load leagues:", err);
          // With a saved copy on screen, never cover it with the full-screen wait: retry quietly.
          const haveCopy = (firstLook.leagues?.leagues || []).length > 0;
          if (haveCopy) {
            if (n < MAX_ATTEMPTS) setTimeout(() => attempt(n + 1), Math.min(4000 * n, 12000));
            return;
          }
          if (n < MAX_ATTEMPTS) {
            setWakeAttempt(n);
            setTimeout(() => attempt(n + 1), Math.min(4000 * n, 12000));
          } else {
            setWakeAttempt(0);
            setBackendError("KHU Live can't reach its server right now. Check your internet connection and try again in a moment.");
            setLoadingLeagues(false);
          }
        });
    };
    attempt(1);
    return () => { cancelled = true; };
  }, [firstLook]);

  // ── Load health status ──
  const checkHealth = useCallback(() => {
    getHealth()
      .then(setHealth)
      .catch(() => setHealth({ status: "unreachable" }));
  }, []);

  useEffect(() => {
    checkHealth();
    const interval = setInterval(checkHealth, 60000); // check every 60s
    return () => clearInterval(interval);
  }, [checkHealth]);

  // ── Load standings when league selection changes ──
  // Every request gets a ticket; only the newest one may update the screen,
  // so a slow reply for the league you just left can't overwrite the one
  // you're looking at (also covers the 45s poll answering after a switch).
  const standingsTicket = useRef(0);
  const fetchStandings = useCallback((leagueKey) => {
    const ticket = ++standingsTicket.current;
    return getStandings(leagueKey).then((data) => {
      if (ticket !== standingsTicket.current) return false;
      setStandings(data);
      setLoadingStandings(false);
      try { localStorage.setItem(`khu_standings_${leagueKey}`, JSON.stringify(data)); } catch { /* storage unavailable */ }
      return true;
    });
  }, []);

  useEffect(() => {
    // Stale-while-revalidate: show the last table we saw for this league
    // instantly, then replace it as soon as the fresh one arrives.
    let cached = null;
    try { cached = JSON.parse(localStorage.getItem(`khu_standings_${selectedLeague}`) || "null"); } catch { /* ignore */ }
    if (!cached?.standings?.length) cached = peekAllStandings()?.standings?.[selectedLeague]; // it came with all the tables
    if (cached && Array.isArray(cached.standings) && cached.standings.length) {
      setStandings(cached);
      setLoadingStandings(false);
    } else {
      setLoadingStandings(true);
    }
    const myTicket = standingsTicket.current + 1; // the ticket fetchStandings is about to take
    fetchStandings(selectedLeague).catch(err => {
      if (myTicket !== standingsTicket.current) return; // a newer request owns the screen now
      console.error("Failed to load standings:", err);
      if (cached && cached.standings && cached.standings.length) return; // keep showing the cached table
      setStandings({ error: "Could not load standings", standings: [] });
      setLoadingStandings(false);
    });
  }, [selectedLeague, fetchStandings]);

  // ── Load fixtures ──
  useEffect(() => {
    getFixtures()
      .then(data => {
        setFixtures(data);
        setLoadingFixtures(false);
      })
      .catch(err => {
        console.error("Failed to load fixtures:", err);
        setFixtures((prev) => (prev && !prev.error ? { ...prev, partial: false } : { error: "Could not load fixtures", fixtures: [] })); // keep the last copy if we have one
        setLoadingFixtures(false);
      });
  }, []);

  // ── Load results ──
  useEffect(() => {
    getResults()
      .then(data => {
        setResults(data);
        setLoadingResults(false);
      })
      .catch(err => {
        console.error("Failed to load results:", err);
        setResults((prev) => (prev && !prev.error ? { ...prev, partial: false } : { error: "Could not load results", results: [] }));
        setLoadingResults(false);
      });
  }, []);

  // ── Load live matches ──
  useEffect(() => {
    getLiveMatches().then(setLive).catch(() => setLive({ live: [] }));
  }, []);

  // ── Smart auto-polling ──
  // Refreshes standings/fixtures/results every 45s, but only while the tab is visible.
  // This mirrors how professional live-score apps (FotMob, SofaScore) behave —
  // no point burning bandwidth/battery updating a screen nobody is looking at.
  //
  // IMPORTANT: this interval must NOT reset every time selectedLeague changes,
  // otherwise switching leagues repeatedly restarts the 45s clock and causes
  // bursts of requests that look like much faster polling than intended.
  // We read the current league via a ref instead of a dependency, so the
  // interval itself is created exactly once and keeps its own steady cadence.
  const selectedLeagueRef = useRef(selectedLeague);
  useEffect(() => { selectedLeagueRef.current = selectedLeague; }, [selectedLeague]);

  useEffect(() => {
    if (!isTabVisible) return; // don't poll while tab is hidden

    const interval = setInterval(() => {
      fetchStandings(selectedLeagueRef.current).catch(() => {});
      getFixtures().then(setFixtures).catch(() => {});
      getResults().then(setResults).catch(() => {});
      getLiveMatches().then(setLive).catch(() => {});
      checkHealth();
    }, POLL_INTERVAL_MS);

    return () => clearInterval(interval);
  }, [isTabVisible, checkHealth, fetchStandings]);

  // While a game is on, its score is looked at more often: it is one small answer.
  const anyLive = Boolean(live?.live?.length);
  useEffect(() => {
    if (!isTabVisible || !anyLive) return undefined;
    const iv = setInterval(() => { getLiveMatches().then(setLive).catch(() => {}); }, LIVE_POLL_MS);
    return () => clearInterval(iv);
  }, [isTabVisible, anyLive]);

  const firstVisibilityRun = useRef(true);
  // ── Immediately refresh the moment the tab becomes visible again ──
  // (e.g. user was on another app/tab and comes back — don't make them wait 45s)
  useEffect(() => {
    if (isTabVisible) {
      // On first mount the league effect already fetched standings.
      if (!firstVisibilityRun.current) fetchStandings(selectedLeague).catch(() => {});
      firstVisibilityRun.current = false;
      getFixtures().then(setFixtures).catch(() => {});
      getResults().then(setResults).catch(() => {});
      getLiveMatches().then(setLive).catch(() => {});
      checkHealth();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isTabVisible]);

  // ── Nothing to show yet and the server isn't answering: say so, with the pages that still work ──
  if (wakeAttempt > 0) return <WaitScreen />;
  if (backendError) return <WaitScreen error={backendError} />;

  // The connection line under the header is only shown when something is wrong
  // (stale, cached or unreachable data); a healthy live feed needs no banner.
  const problem = statusText(health, tab === "table" && !past && Boolean(standings?._is_stale));

  return (
    <FollowContext.Provider value={follow}>
    <OpenVersusContext.Provider value={openVersus}>
    <OpenPageContext.Provider value={openPage}>
    <div className="App">
      {pickingTeams && <OnboardingPicker onComplete={handleTeamsPicked} />}

      {festive && !ON_SERVER && <Snowfall />}
      {/* Header */}
      <div className={`header ${festive ? "header-festive" : ""}`}>
        <div className="flag-stripe">
          <div className="s1" /><div className="s2" /><div className="s3" /><div className="s4" />
        </div>
        {festive && !ON_SERVER && <FestiveLights />}
        <div className="header-inner">
          <div className="logo">
            <span className="logo-crest-wrap">
              <img src="/khu-crest-small.png" alt="KHU Logo" className="logo-shield-img" width="38" height="38" />
              {festive && <SantaHat />}
            </span>
            <div className="logo-text">
              <div className="logo-khu">KHU <span className="logo-live">Live</span></div>
              <div className="logo-disclaimer">Unofficial fan app</div>
            </div>
          </div>
          <div className="header-right">
            {/* Icon buttons, so the bar always fits on one line (with words it overflowed and covered the page). */}
            <button className="theme-toggle-btn hdr-icon" onClick={openSearch} title="Search" aria-label="Search">
              <SearchIcon />
            </button>
            {shopOpen && (
              <button className="theme-toggle-btn hdr-icon" onClick={() => setOverlay({ type: "shop" })} title="Shop hockey gear" aria-label="Shop hockey gear">
                <BagIcon />
              </button>
            )}
            {!installState.alreadyInstalled && (
              <a className="theme-toggle-btn hdr-icon hdr-install" href="/install.html" title="Get the app on your phone" aria-label="Get the app on your phone">
                <InstallIcon />
              </a>
            )}
            <button
              className="theme-toggle-btn hdr-icon"
              onClick={toggleTheme}
              title={isDark ? "Switch to light mode" : "Switch to dark mode"}
              aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
            >
              {isDark ? <SunIcon /> : <MoonIcon />}
            </button>
            <button
              className={`bell-btn hdr-icon ${isSubscribed ? "bell-active" : ""}`}
              onClick={follow.open}
              title="Following and alerts"
              aria-label={`Following and alerts (${isSubscribed ? "on" : "off"})`}
            >
              <BellIcon off={!isSubscribed} />
            </button>
          </div>
        </div>
        {problem && <div className="status-bar">
          <div className={`status-dot ${problem.tone}`} />
          <span className="status-words">{problem.text}</span>
        </div>}
      </div>

      {/* Content */}
      <div className={`main ${problem ? "" : "main-no-status"}`}>
        {/* Inside .main (not above it): the header is position:fixed, so a banner placed before
            .main sat BEHIND the header and was invisible and untappable. */}
        {!overlay && <InstallBanner />}
        {overlay?.type === "team" && (
          <TeamProfile teamUrl={overlay.url} teamName={overlay.name} league={overlay.league} onBack={() => setOverlay(overlay.from || null)} onOpenTeam={openTeam} onOpenPlayer={openPlayer} onOpenMatch={openMatch} onOpenVersus={openVersus} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />
        )}
        {overlay?.type === "player" && (
          <PlayerProfile playerId={overlay.id} onBack={() => setOverlay(overlay.from || null)} onOpenTeam={openTeam} onOpenMatch={openMatch} onOpenKenya={openKenya} />
        )}
        {overlay?.type === "match" && (
          <MatchDetail matchUrl={overlay.url} onBack={() => setOverlay(overlay.from || null)} onOpenTeam={openTeam} onOpenPlayer={openPlayer} onOpenVersus={openVersus} />
        )}
        {overlay?.type === "versus" && (
          <VersusView a={overlay.a} b={overlay.b} league={overlay.league} onBack={() => setOverlay(overlay.from || null)} />
        )}
        {overlay?.type === "shop" && <Suspense fallback={<LoadingState message="Opening the shop..." />}><ShopView onBack={() => setOverlay(overlay.from || null)} /></Suspense>}
        {overlay?.type === "news" && <NewsView onBack={() => setOverlay(overlay.from || null)} />}
        {overlay?.type === "bracket" && (
          <PlayoffBracket onBack={() => setOverlay(overlay.from || null)} onOpenTeam={openTeam} onOpenMatch={openMatch} />
        )}
        {overlay?.type === "review" && (
          <Suspense fallback={<LoadingState message="Adding up the season..." />}>
            <SeasonReview club={overlay.club} league={overlay.league} season={overlay.season} onOpen={(r) => openPage({ type: "review", ...r })} onBack={() => setOverlay(overlay.from || null)} />
          </Suspense>
        )}
        {overlay?.type === "eleven" && (
          <Suspense fallback={<LoadingState message="Opening..." />}>
            <Eleven key={overlay.side || overlay.name} url={overlay.url} name={overlay.name} league={overlay.league} side={overlay.side} onBack={() => setOverlay(overlay.from || null)} />
          </Suspense>
        )}
        {overlay?.type === "ground" && (
          <Suspense fallback={<LoadingState message="Opening..." />}><Ground key={overlay.token} token={overlay.token} onBack={() => setOverlay(overlay.from || null)} /></Suspense>
        )}
        {overlay?.type === "predict" && (
          <Suspense fallback={<LoadingState message="Opening..." />}>
            <Predict view={overlay.view} code={overlay.code} at={overlay.at} me={overlay.me} onShow={(p) => openPage({ type: "predict", ...p })} onOpenMatch={openMatch} onOpenCup={tickerOpenTournament} onBack={() => setOverlay(overlay.from || null)} />
          </Suspense>
        )}
        {overlay?.type === "fantasy" && (
          <Suspense fallback={<LoadingState message="Opening..." />}>
            <Fantasy view={overlay.view} league={overlay.league} code={overlay.code} me={overlay.me} onShow={(p) => openPage({ type: "fantasy", ...p })} onOpenPlayer={openPlayer} onBack={() => setOverlay(overlay.from || null)} />
          </Suspense>
        )}
        {overlay?.type === "whatif" && (
          <Suspense fallback={<LoadingState message="Opening..." />}><WhatIf key={overlay.league} league={overlay.league} leagues={leagues} isFavorite={isFavorite} onLeague={(key) => openPage({ type: "whatif", league: key })} onBack={() => setOverlay(overlay.from || null)} /></Suspense>
        )}
        {overlay?.type === "poster" && (
          <Suspense fallback={<LoadingState message="Opening..." />}>
            <WeekendPoster what={overlay.what} league={overlay.league} leagues={leagues} onChange={(p) => openPage({ type: "poster", ...p })} onBack={() => setOverlay(overlay.from || null)} />
          </Suspense>
        )}
        {overlay?.type === "search" && (
          <Suspense fallback={<LoadingState message="Opening the search..." />}>
            <SearchView text={overlay.q || ""} onText={searchText} leagues={leagues} shop={shopOpen} onOpen={openFound} onBack={() => setOverlay(overlay.from || null)} />
          </Suspense>
        )}
        {overlay?.type === "following" && (
          <Suspense fallback={<LoadingState message="Opening..." />}>
            <FollowingView teams={favoriteList} onAddTeams={() => setPickingTeams(true)} onSearch={openSearch} onOpenTeam={openTeam} onOpenPlayer={openPlayer}
              onOpenKenya={() => openKenya(null)} onOpenMatch={openMatch} onBack={() => setOverlay(overlay.from || null)} />
          </Suspense>
        )}

        {!overlay && tab === "home" && (
          <HomeView
            leagues={leagues}
            loadingLeagues={loadingLeagues}
            onSelectLeague={(key) => { setSelectedLeague(key); setPast(null); setTableView("table"); setTab("table"); }}
            fixtures={fixtures}
            results={results}
            live={live}
            loadingFixtures={loadingFixtures}
            loadingResults={loadingResults}
            onOpenMatch={openMatch}
            onOpenTeam={openTeam}
            favoriteList={favoriteList}
            isFavorite={isFavorite}
            toggleFavorite={toggleFavorite}
            onOpenBracket={openBracket}
            onOpenNews={() => { setOverlay({ type: "news" }); window.scrollTo(0, 0); }}
            onGoToResults={() => setTab("results")}
            onGoToFixtures={() => setTab("fixtures")}
            onGoToCups={() => setTab("tournaments")}
            onOpenKenya={openKenya}
            onFollowTeams={() => setPickingTeams(true)}
          />
        )}

        {!overlay && tab === "table" && (
          <TableView
            leagues={leagues}
            selectedLeague={selectedLeague}
            setSelectedLeague={setSelectedLeague}
            past={past}
            setPast={setPast}
            view={tableView}
            setView={setTableView}
            standings={standings}
            loading={loadingStandings}
            onOpenTeam={openTeam}
            onOpenPlayer={openPlayer}
            onOpenMatch={openMatch}
            isFavorite={isFavorite}
          />
        )}

        {!overlay && tab === "fixtures" && (
          <FixturesView fixtures={fixtures} live={live?.live} leagues={leagues} loading={loadingFixtures} onOpenMatch={openMatch} isFavorite={isFavorite} />
        )}

        {!overlay && tab === "tournaments" && <Suspense fallback={<LoadingState message="Loading cups..." />}><CupsTab place={cups} onPlace={setCups} onOpenSeason={openSeason} onOpenPlayer={openPlayer} onOpenTeam={openTeam} /></Suspense>}

        {!overlay && tab === "results" && (
          <ResultsView results={results} leagues={leagues} loading={loadingResults} onOpenMatch={openMatch} isFavorite={isFavorite} />
        )}
        <PrivacyLinks />
      </div>
      <ConsentBanner />

      {/* Bottom Nav */}
      <ScoreTicker live={live} results={results} fixtures={fixtures}
        onOpenMatch={tickerOpenMatch} onOpenTournament={tickerOpenTournament}
        hidden={Boolean(overlay) || (tab === "tournaments" && Boolean(cups.tid))} onlyLive={tab === "fixtures" || tab === "results"} />
      <nav className="bnav" aria-label="Main">
        {TABS.map(t => {
          const active = tab === t.id && !overlay;
          return (
            <AppLink key={t.id} className={`bnav-btn ${active ? "active" : ""}`} href={t.href} aria-current={active ? "page" : undefined}
              onOpen={() => { if (t.id === "table") setTableView("table"); setTab(t.id); closeOverlay(); }}>
              <span className="bnav-icon-wrap"><span className="bnav-icon">{t.icon}</span></span>
              {t.label}
            </AppLink>
          );
        })}
      </nav>
    </div>
    </OpenPageContext.Provider>
    </OpenVersusContext.Provider>
    </FollowContext.Provider>
  );
}

const leagueButtons = (leagues) => leagues.map((l) => ({ id: l.short, name: l.name, short: l.short }));

/** Beside the title: the weekend's games or results as pictures to share. */
function PosterButton({ what, league }) {
  const openPage = useContext(OpenPageContext);
  return <button type="button" className="share-btn" onClick={() => openPage({ type: "poster", what, league })}>↗ Share the weekend</button>;
}

/** Games to come, one league or all of them (by day, then by league). */
function FixturesView({ fixtures, live, leagues, loading, onOpenMatch, isFavorite }) {
  const [league, setLeague] = useState("");
  const [mode, setMode] = useState("upcoming"); // "upcoming" | "unplayed"
  const all = [...(live || []), ...(fixtures?.fixtures || [])]; // a game that is on stands above the others of its day
  const shown = league ? all.filter((m) => m.league_short === league || (m.playoff && league.startsWith("NLM"))) : all; // the play-offs belong to all four zones
  const name = league && leagues.find((l) => l.short === league)?.name;

  return (
    <div className="section">
      <div className="sec-head"><span className="sec-title">Fixtures</span>{fixtures?.fixtures?.length > 0 && <PosterButton what="fixtures" league={league} />}</div>
      <div className="seg" role="tablist">
        <button className={mode === "upcoming" ? "active" : ""} onClick={() => setMode("upcoming")}>Upcoming</button>
        <button className={mode === "unplayed" ? "active" : ""} onClick={() => setMode("unplayed")}>No score yet</button>
      </div>
      {mode === "unplayed" ? (
        <UnplayedGames leagues={leagues} onOpenMatch={onOpenMatch} isFavorite={isFavorite} />
      ) : (
        <>
          <LeaguePills all leagues={leagueButtons(leagues)} value={league} onChange={setLeague} />
          {!league && canPredict(fixtures?.fixtures) && <PredictLink />}
          {loading ? (
            <LoadingState message="Loading fixtures..." />
          ) : fixtures?.error ? (
            <ErrorState title="Could not load the fixtures" message="Check your internet connection and try again." />
          ) : shown.length > 0 ? (
            <MatchRows matches={shown} onOpenMatch={onOpenMatch} isFavorite={isFavorite} unit="matches" oneLeague={Boolean(league)} />
          ) : fixtures?.partial ? (
            <LoadingState message="Loading fixtures..." />
          ) : (
            <EmptyState title="No upcoming games" message={`KHU has not published the next games${name ? ` of the ${name}` : ""} yet.`} />
          )}
          <SponsorSlot />
        </>
      )}
    </div>
  );
}

/** This season's results, one league or all of them, and the results of past seasons. */
function ResultsView({ results, leagues, loading, onOpenMatch, isFavorite }) {
  const [league, setLeague] = useState("");
  const [mode, setMode] = useState("now"); // "now" | "past"
  const all = results?.results || [];
  const shown = league ? all.filter((m) => m.league_short === league) : all;
  const name = league && leagues.find((l) => l.short === league)?.name;

  return (
    <div className="section">
      <div className="sec-head"><span className="sec-title">Results</span>{all.length > 0 && <PosterButton what="results" league={league} />}</div>
      <div className="seg" role="tablist">
        <button className={mode === "now" ? "active" : ""} onClick={() => setMode("now")}>This season</button>
        <button className={mode === "past" ? "active" : ""} onClick={() => setMode("past")}>Past seasons</button>
      </div>
      {mode === "past" ? (
        <PastResults onOpenMatch={onOpenMatch} isFavorite={isFavorite} />
      ) : (
        <>
          <LeaguePills all leagues={leagueButtons(leagues)} value={league} onChange={setLeague} />
          {loading ? (
            <LoadingState message="Loading results..." />
          ) : results?.error ? (
            <ErrorState title="Could not load the results" message="Check your internet connection and try again." />
          ) : shown.length > 0 ? (
            <MatchRows newestFirst matches={shown} onOpenMatch={onOpenMatch} isFavorite={isFavorite} unit="results" oneLeague={Boolean(league)} />
          ) : results?.partial ? (
            <LoadingState message="Loading results..." />
          ) : (
            <EmptyState title="No results yet" message={`No finished games${name ? ` in the ${name}` : ""} yet this season.`} />
          )}
          <SponsorSlot />
        </>
      )}
    </div>
  );
}

export default App;
