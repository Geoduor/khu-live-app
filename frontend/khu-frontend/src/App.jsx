import { useState, useEffect, useCallback, useRef } from "react";
import "./App.css";
import { getLeagues, getStandings, getFixtures, getResults, getLiveMatches, getHealth, teamLogoUrl, getShopStores } from "./api";
import { usePushNotifications } from "./hooks/usePushNotifications";
import { useFavorites, useOnboarding } from "./hooks/useFavorites";
import { useTheme } from "./hooks/useTheme";
import LeagueTable from "./components/LeagueTable";
import MatchCard from "./components/MatchCard";
import LoadingState from "./components/LoadingState";
import ErrorState from "./components/ErrorState";
import TeamProfile from "./components/TeamProfile";
import PastMatches from "./components/PastMatches";
import PlayerProfile from "./components/PlayerProfile";
import SponsorSlot from "./components/SponsorSlot";
import CupsTab from "./components/CupsTab";
import ScoreTicker from "./components/ScoreTicker";
import { trackView } from "./utils/track";
import MatchDetail from "./components/MatchDetail";
import PlayoffBracket from "./components/PlayoffBracket";
import OnboardingPicker from "./components/OnboardingPicker";
import TeamLogo from "./components/TeamLogo";
import InstallBanner from "./components/InstallBanner";
import { useInstallPrompt } from "./hooks/useInstallPrompt";
import ShopView from "./components/ShopView";
import ConsentBanner, { PrivacyLinks } from "./components/ConsentBanner";
import { readInitial, writeHash, parseHash } from "./utils/tabHash";
import TopScorers from "./components/TopScorers";
import ShareButton from "./components/ShareButton";
import { SantaHat, Snowfall, FestiveLights } from "./components/Festive";
import { isFestive, snowWanted, setSnowWanted } from "./utils/festive";
import { renderTableCard, shareCanvas, slug, shareText } from "./utils/shareCard";

const svg = (children) => (
  <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor"
       strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
);
const TABS = [
  { id: "home", label: "Home", icon: svg(<><path d="M3 11l9-7 9 7" /><path d="M5 10v10h14V10" /><path d="M10 20v-6h4v6" /></>) },
  { id: "table", label: "Table", icon: svg(<><path d="M4 20V10" /><path d="M10 20V4" /><path d="M16 20v-8" /><path d="M22 20H2" /></>) },
  { id: "fixtures", label: "Fixtures", icon: svg(<><rect x="3" y="5" width="18" height="16" rx="3" /><path d="M3 10h18" /><path d="M8 3v4M16 3v4" /></>) },
  { id: "results", label: "Results", icon: svg(<><circle cx="12" cy="12" r="9" /><path d="M8 12.5l2.7 2.7L16 9.5" /></>) },
  { id: "tournaments", label: "Cups", icon: svg(<><path d="M8 4h8v5a4 4 0 0 1-8 0V4z" /><path d="M8 6H4v1a4 4 0 0 0 4 4M16 6h4v1a4 4 0 0 1-4 4" /><path d="M12 13v4M8 20h8M10 17h4" /></>) },
];

const POLL_INTERVAL_MS = 45000; // 45s — matches FotMob/SofaScore live polling cadence

function App() {
  const [initialPlace] = useState(() => readInitial()); // tab (and league) remembered in the address
  const [tab, setTab] = useState(initialPlace.tab);
  const [leagues, setLeagues] = useState([]);
  const [selectedLeague, setSelectedLeague] = useState(initialPlace.league || "premier_league_men");
  const [standings, setStandings] = useState(null);
  const [fixtures, setFixtures] = useState(null);
  const [results, setResults] = useState(null);
  const [live, setLive] = useState(null);
  const [health, setHealth] = useState(null);

  const [loadingLeagues, setLoadingLeagues] = useState(true);
  const [loadingStandings, setLoadingStandings] = useState(true);
  const [loadingFixtures, setLoadingFixtures] = useState(true);
  const [loadingResults, setLoadingResults] = useState(true);
  const [isTabVisible, setIsTabVisible] = useState(!document.hidden);

  const [backendError, setBackendError] = useState(null);
  const [wakeAttempt, setWakeAttempt] = useState(0); // >0 while the server is waking up

  // ── Navigation overlay: team profile / match detail ──
  // Kept as a simple stack so "Back" always returns to exactly where you were,
  // same pattern FotMob uses for drill-down navigation without full page reloads.
  const [overlay, setOverlay] = useState(initialPlace.overlay); // { type: 'team'|'match'|..., url } | null — restored from the address after a refresh
  const [cups, setCups] = useState(initialPlace.cups); // Cups tab: past seasons / open tournament / Men-Women / Matches-Tables
  const openTeam = (url, name = "", league = "") => setOverlay({ type: "team", url, name, league });
  const openMatch = (url) => setOverlay({ type: "match", url });
  const openBracket = () => setOverlay({ type: "bracket" });
  // "Back" from a player returns to the screen they were opened from (e.g. the team page).
  const openPlayer = (id) => setOverlay((prev) => ({ type: "player", id, from: prev && prev.type !== "player" ? prev : null }));
  const closeOverlay = () => setOverlay(null);
  // Score ticker taps: open a league match, or jump to a tournament's page (Men/Women kept).
  const tickerOpenMatch = useCallback((url) => setOverlay({ type: "match", url }), []);
  const tickerOpenTournament = useCallback((tid, cat) => {
    setOverlay(null); setTab("tournaments"); setCups({ mode: "cups", tid, cat: cat || null, view: "matches" });
    window.scrollTo(0, 0);
  }, []);
  // The Shop button only appears once at least one store has been set up.
  const [shopOpen, setShopOpen] = useState(false);
  useEffect(() => {
    if (typeof getShopStores !== "function") return;
    getShopStores()
      .then((d) => setShopOpen(((d && d.stores) || []).length > 0))
      .catch(() => {});
  }, []);

  // Keep the address bar in step with the open tab so a refresh stays put, and follow manual address changes.
  useEffect(() => { writeHash({ tab, league: selectedLeague, cups, overlay }); }, [tab, selectedLeague, cups, overlay]);
  useEffect(() => {
    const onHash = () => { const p = parseHash(window.location.hash); setTab(p.tab); if (p.league) setSelectedLeague(p.league); setCups(p.cups); setOverlay(p.overlay); };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  // A league in the address that doesn't exist falls back to the default instead of showing an empty table.
  useEffect(() => {
    if (leagues.length && !leagues.some((l) => l.key === selectedLeague)) setSelectedLeague(leagues.some((l) => l.key === "premier_league_men") ? "premier_league_men" : leagues[0].key);
  }, [leagues, selectedLeague]);

  // Count which screen is open (see utils/track.js — no cookies, no ids).
  // The Cups tab counts itself, since it has two screens inside.
  useEffect(() => {
    if (overlay) { const v = { team: "team", match: "match", bracket: "playoffs" }[overlay.type]; if (v) trackView(v); }
    else if (tab !== "tournaments") trackView(tab);
  }, [tab, overlay]);

  const { favorites, favoriteList, isFavorite, toggleFavorite } = useFavorites();
  const { supported: pushSupported, isSubscribed, loading: pushLoading, subscribe, unsubscribe } = usePushNotifications(Object.keys(favorites));
  const { toggleTheme, isDark } = useTheme();
  const festive = isFestive();
  const [snowOn, setSnowOn] = useState(() => snowWanted());
  const toggleSnow = () => { setSnowWanted(!snowOn); setSnowOn(!snowOn); };
  const installState = useInstallPrompt();
  const { hasSeenOnboarding, markOnboardingSeen } = useOnboarding();

  const handleBellClick = async () => {
    if (isSubscribed) {
      await unsubscribe();
    } else {
      const result = await subscribe(Object.keys(favorites));
      if (!result.success) {
        alert(result.reason || "Could not enable notifications");
      }
    }
  };

  // ── First-run onboarding: "which teams do you follow?" ──
  // Only shown once ever per device (tracked via localStorage), and only
  // once leagues have actually loaded so the picker has real teams to show.
  const showOnboarding = !hasSeenOnboarding && !loadingLeagues && leagues.length > 0;

  const handleOnboardingComplete = (chosenTeams) => {
    // chosenTeams is [{team_url, team_name}, ...] from OnboardingPicker,
    // or [] if the user tapped "Skip for now".
    chosenTeams.forEach(({ team_url, team_name }) => toggleFavorite(team_url, team_name));
    markOnboardingSeen();
  };

  // ── Track browser tab visibility — pause polling when tab is hidden ──
  // (Same technique ESPN/FotMob use to avoid wasting battery/data in background tabs)
  useEffect(() => {
    const handleVisibilityChange = () => setIsTabVisible(!document.hidden);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => document.removeEventListener("visibilitychange", handleVisibilityChange);
  }, []);

  // ── Load leagues list on mount ──
  // The backend runs on a free tier that sleeps when idle, so the first
  // visit of the day can take up to a minute. Retry quietly with a
  // friendly "waking up" screen instead of failing straight away.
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
  }, []);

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
        setFixtures({ error: "Could not load fixtures", fixtures: [] });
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
        setResults({ error: "Could not load results", results: [] });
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

  // ── If backend is completely unreachable, show a clear error screen ──
  if (wakeAttempt > 0) {
    return (
      <div className="App">
        <div className="flag-stripe">
          <div className="s1" /><div className="s2" /><div className="s3" /><div className="s4" />
        </div>
        <div className="loading-wrap" style={{ padding: "64px 24px", textAlign: "center" }}>
          <div className="spinner" />
          <div style={{ fontSize: 16, fontWeight: 800, marginTop: 6 }}>Getting the latest scores…</div>
          <div style={{ fontSize: 13, color: "var(--muted)", maxWidth: 300, lineHeight: 1.5 }}>
            KHU Live is waking up. The first visit can take up to a minute — it will load by itself.
          </div>
        </div>
      </div>
    );
  }

  if (backendError) {
    return (
      <div className="App">
        <div className="flag-stripe">
          <div className="s1" /><div className="s2" /><div className="s3" /><div className="s4" />
        </div>
        <ErrorState title="Can't connect right now" message={backendError} />
      </div>
    );
  }

  return (
    <div className="App">
      {showOnboarding && <OnboardingPicker onComplete={handleOnboardingComplete} />}

      {festive && snowOn && <Snowfall />}
      {/* Header */}
      <div className={`header ${festive ? "header-festive" : ""}`}>
        <div className="flag-stripe">
          <div className="s1" /><div className="s2" /><div className="s3" /><div className="s4" />
        </div>
        {festive && <FestiveLights />}
        <div className="header-inner">
          <div className="logo">
            <span className="logo-crest-wrap">
              <img src="/khu-crest.png" alt="KHU Logo" className="logo-shield-img" />
              {festive && <SantaHat />}
            </span>
            <div className="logo-text">
              <div className="logo-khu">KHU</div>
              <div className="logo-full">Kenya Hockey Union</div>
              <div className="logo-disclaimer">Unofficial Fan App</div>
            </div>
          </div>
          <div className="header-right">
            {shopOpen && (
              <button className="theme-toggle-btn get-app-btn" onClick={() => setOverlay({ type: "shop" })} title="Shop hockey gear">
                <span aria-hidden="true">🛍</span> Shop
              </button>
            )}
            {!installState.alreadyInstalled && (
              <a className="theme-toggle-btn get-app-btn" href="/install.html" title="Install the app on your phone">
                <span aria-hidden="true">📲</span> Get app
              </a>
            )}
            {festive && (
              <button
                className={`theme-toggle-btn snow-btn ${snowOn ? "" : "snow-off"}`}
                onClick={toggleSnow}
                title={snowOn ? "Stop the snow" : "Let it snow"}
                aria-label={snowOn ? "Stop the snow" : "Let it snow"}
                aria-pressed={snowOn}
              >
                <span aria-hidden="true">❄️</span>
              </button>
            )}
            <button
              className="theme-toggle-btn"
              onClick={toggleTheme}
              title={isDark ? "Switch to light mode" : "Switch to dark mode"}
              aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
            >
              {isDark ? "☀️" : "🌙"}
            </button>
            {pushSupported && (
              <button
                className={`bell-btn ${isSubscribed ? "bell-active" : ""}`}
                onClick={handleBellClick}
                disabled={pushLoading}
                title={isSubscribed ? "Live match alerts ON" : "Get notified when matches go live"}
                aria-label={isSubscribed ? "Live match alerts are on" : "Turn on live match alerts"}
              >
                {isSubscribed ? "🔔" : "🔕"}
              </button>
            )}
          </div>
        </div>
        <div className="status-bar">
          <div className={`status-dot ${
            health?.circuit_breaker?.state === "OPEN" ? "error" :
            health?.status === "live" ? "live" :
            health?.status === "partial" ? "loading" :
            health?.status === "cached" ? "loading" :
            health?.status === "error" || health?.status === "unreachable" ? "error" :
            "loading"
          }`} />
          <span style={{ color: "var(--muted)" }}>
            {health?.circuit_breaker?.state === "OPEN"
              ? "KHU site unreachable — showing cached data (auto-retry paused)"
              : health?.status === "live"
              ? `Connected to KHU live feed · ${health.leagues_cached || 0} leagues loaded`
              : health?.status === "partial"
              ? "Some leagues live, others showing last cached data"
              : health?.status === "cached"
              ? "Showing cached data from last successful sync"
              : health?.status === "error"
              ? "KHU site unreachable — showing last known data"
              : health?.status === "unreachable"
              ? "Backend server unreachable"
              : "Connecting to backend..."}
          </span>
          {standings?._is_stale && (
            <span style={{
              marginLeft: "auto", fontSize: 10, fontWeight: 700, color: "var(--amber)",
              background: "rgba(240,165,0,0.12)", padding: "2px 8px", borderRadius: 10,
            }}>
              ⏱ STALE DATA
            </span>
          )}
        </div>
      </div>

      {/* Content */}
      <div className="main">
        {/* Inside .main (not above it): the header is position:fixed, so a banner placed before
            .main sat BEHIND the header and was invisible and untappable. */}
        {!overlay && <InstallBanner />}
        {overlay?.type === "team" && (
          <TeamProfile teamUrl={overlay.url} teamName={overlay.name} league={overlay.league} onBack={closeOverlay} onOpenTeam={openTeam} onOpenPlayer={openPlayer} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />
        )}
        {overlay?.type === "player" && (
          <PlayerProfile playerId={overlay.id} onBack={() => setOverlay(overlay.from || null)} onOpenTeam={openTeam} />
        )}
        {overlay?.type === "match" && (
          <MatchDetail matchUrl={overlay.url} onBack={closeOverlay} onOpenTeam={openTeam} />
        )}
        {overlay?.type === "shop" && <ShopView onBack={closeOverlay} />}
        {overlay?.type === "bracket" && (
          <PlayoffBracket onBack={closeOverlay} onOpenTeam={openTeam} />
        )}

        {!overlay && tab === "home" && (
          <HomeView
            leagues={leagues}
            loadingLeagues={loadingLeagues}
            onSelectLeague={(key) => { setSelectedLeague(key); setTab("table"); }}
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
            onGoToResults={() => setTab("results")}
          />
        )}

        {!overlay && tab === "table" && (
          <TableView
            leagues={leagues}
            selectedLeague={selectedLeague}
            setSelectedLeague={setSelectedLeague}
            standings={standings}
            loading={loadingStandings}
            onOpenTeam={openTeam}
            onOpenPlayer={openPlayer}
            isFavorite={isFavorite}
            toggleFavorite={toggleFavorite}
          />
        )}

        {!overlay && tab === "fixtures" && (
          <FixturesView fixtures={fixtures} leagues={leagues} loading={loadingFixtures} onOpenMatch={openMatch} onOpenTeam={openTeam} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />
        )}

        {!overlay && tab === "tournaments" && <CupsTab place={cups} onPlace={setCups} />}

        {!overlay && tab === "results" && (
          <ResultsView results={results} leagues={leagues} loading={loadingResults} onOpenMatch={openMatch} onOpenTeam={openTeam} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />
        )}
        <PrivacyLinks />
      </div>
      <ConsentBanner />

      {/* Bottom Nav */}
      <ScoreTicker live={live} results={results} fixtures={fixtures}
        onOpenMatch={tickerOpenMatch} onOpenTournament={tickerOpenTournament}
        hidden={Boolean(overlay) || (tab === "tournaments" && Boolean(cups.tid))} />
      <div className="bnav">
        {TABS.map(t => (
          <button key={t.id} className={`bnav-btn ${tab === t.id && !overlay ? "active" : ""}`} onClick={() => { setTab(t.id); closeOverlay(); }}>
            <span className="bnav-icon-wrap"><span className="bnav-icon">{t.icon}</span></span>
            {t.label}
          </button>
        ))}
      </div>
    </div>
  );
}

// ══════════════════════════════════════════════════
// HOME VIEW
// ══════════════════════════════════════════════════
function HomeView({ leagues, loadingLeagues, onSelectLeague, fixtures, results, live, loadingFixtures, loadingResults, onOpenMatch, onOpenTeam, favoriteList, isFavorite, toggleFavorite, onOpenBracket, onGoToResults }) {
  const liveMatches = live?.live || [];
  const nextFixture = fixtures?.fixtures?.[0];
  const mostRecentResult = (results?.most_recent || results?.results || [])[0];

  // The scoreboard hero shows, in priority order: a live match right
  // now, otherwise the most recent result, otherwise the soonest
  // upcoming fixture — always something concrete and current, never a
  // generic tagline with nothing real behind it. Results take priority
  // over fixtures here because "what just happened" is what people
  // check the home screen for most — an upcoming fixture that's still
  // days or weeks away isn't nearly as compelling as this weekend's
  // actual score. Results-first only wins when there's actually a
  // meaningful before/after choice; a genuinely live match always
  // still comes first, no matter what.
  const heroMatch = liveMatches[0] || mostRecentResult || nextFixture;
  const heroState = liveMatches[0] ? "LIVE" : mostRecentResult ? "FT" : "NS";

  const allRecentResults = results?.most_recent || results?.results || [];
  // If the hero card up top is already showing the single most recent
  // result, skip it here so it's not duplicated — otherwise (hero is
  // showing a live match or upcoming fixture instead) show it as the
  // first item in this list too.
  const recentResultsList = heroState === "FT" ? allRecentResults.slice(1, 5) : allRecentResults.slice(0, 4);

  // League tiers, visually distinguished by actual importance in
  // Kenyan hockey's real league structure — Premier League is the
  // top flight, Super League the second tier, National League zones
  // are regional/grassroots — rather than one flat identical grid.
  const premierLeagues = leagues.filter(l => l.short.startsWith("PL"));
  const superLeagues = leagues.filter(l => l.short.startsWith("SL"));
  const nationalLeagues = leagues.filter(l => l.short.startsWith("NLM"));

  return (
    <>
      {/* ── SCOREBOARD HERO ── */}
      <div className="section" style={{ paddingBottom: 8 }}>
        <div className="scoreboard-hero">
          <div className="scoreboard-hero-top">
            <span className="scoreboard-hero-brand">KHU LIVE</span>
            {heroState === "LIVE" && (
              <span className="match-state-live"><span className="pulse-dot" /> LIVE</span>
            )}
            {heroState === "NS" && <span className="scoreboard-hero-tag">NEXT UP</span>}
            {heroState === "FT" && <span className="scoreboard-hero-tag">LATEST RESULT</span>}
          </div>

          {heroMatch ? (
            <div className="scoreboard-hero-body" onClick={() => heroMatch.match_url && onOpenMatch(heroMatch.match_url)}>
              <div className="scoreboard-hero-team">
                <TeamLogo src={heroMatch.home_logo_url} name={heroMatch.home_team} className="scoreboard-hero-logo" />
                <span>{heroMatch.home_team}</span>
              </div>
              <div className="scoreboard-hero-center">
                {heroState === "NS" ? (
                  <>
                    <div className="scoreboard-hero-vs">VS</div>
                    <div className="scoreboard-hero-time">{heroMatch.time || heroMatch.date}</div>
                  </>
                ) : (
                  <div className="scoreboard-hero-score">
                    {heroMatch.home_score ?? 0}<span className="scoreboard-hero-dash">–</span>{heroMatch.away_score ?? 0}
                  </div>
                )}
              </div>
              <div className="scoreboard-hero-team">
                <TeamLogo src={heroMatch.away_logo_url} name={heroMatch.away_team} className="scoreboard-hero-logo" />
                <span>{heroMatch.away_team}</span>
              </div>
            </div>
          ) : (
            <div className="scoreboard-hero-empty">Live tables, fixtures &amp; results — direct from kenyahockeyunion.org</div>
          )}

          {heroMatch?.league && <div className="scoreboard-hero-league">{heroMatch.league}</div>}
        </div>
      </div>

      {favoriteList && favoriteList.length > 0 && (
        <div className="section" style={{ paddingBottom: 8 }}>
          <div className="sec-head">
            <span className="sec-title">⭐ Your Teams</span>
          </div>
          <div className="your-teams-strip">
            {favoriteList.map((f) => (
              <button
                key={f.team_url}
                className="your-team-chip"
                onClick={() => onOpenTeam(f.team_url, f.team_name)}
              >
                {f.team_name}
              </button>
            ))}
          </div>
        </div>
      )}

      {liveMatches.length > 1 && (
        <div className="section">
          <div className="sec-head">
            <span className="sec-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className="match-state-live"><span className="pulse-dot" /> LIVE NOW</span>
            </span>
            <span className="sec-badge">{liveMatches.length}</span>
          </div>
          <div className="match-list">
            {liveMatches.slice(1).map((m, i) => <MatchCard key={i} match={m} onOpenMatch={onOpenMatch} onOpenTeam={onOpenTeam} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />)}
          </div>
        </div>
      )}

      {recentResultsList.length > 0 && (
        <div className="section">
          <div className="sec-head">
            <span className="sec-title">Recent Results</span>
            <button className="see-all-link" onClick={onGoToResults}>See all</button>
          </div>
          <div className="match-list">
            {recentResultsList.map((m, i) => <MatchCard key={i} match={m} onOpenMatch={onOpenMatch} onOpenTeam={onOpenTeam} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />)}
          </div>
        </div>
      )}

      {/* ── LEAGUE HIERARCHY — tiered by actual importance ── */}
      <div className="section">
        <div className="sec-head">
          <span className="sec-title">All Leagues</span>
        </div>
        {loadingLeagues ? (
          <LoadingState message="Loading leagues..." />
        ) : leagues.length === 0 ? (
          <ErrorState title="No leagues found" message="Backend returned no leagues." compact />
        ) : (
          <>
            {premierLeagues.length > 0 && (
              <div className="league-tier league-tier-premier">
                <div className="league-tier-label">🏆 Premier League</div>
                <div className="league-grid">
                  {premierLeagues.map(l => (
                    <div key={l.key} className="league-card league-card-premier" onClick={() => onSelectLeague(l.key)}>
                      <div className="league-card-tier">{l.short}</div>
                      <div className="league-card-name">{l.name}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {superLeagues.length > 0 && (
              <div className="league-tier">
                <div className="league-tier-label">Super League</div>
                <div className="league-grid">
                  {superLeagues.map(l => (
                    <div key={l.key} className="league-card" onClick={() => onSelectLeague(l.key)}>
                      <div className="league-card-tier">{l.short}</div>
                      <div className="league-card-name">{l.name}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {nationalLeagues.length > 0 && (
              <div className="league-tier">
                <div className="league-tier-label">National League</div>
                <div className="league-grid league-grid-compact">
                  {nationalLeagues.map(l => (
                    <div key={l.key} className="league-card league-card-compact" onClick={() => onSelectLeague(l.key)}>
                      <div className="league-card-tier">{l.short}</div>
                      <div className="league-card-name">{l.name.replace("National League Men — ", "")}</div>
                    </div>
                  ))}
                </div>
                <button className="bracket-link-btn" onClick={onOpenBracket}>
                  🏆 View National Playoff Bracket →
                </button>
              </div>
            )}
          </>
        )}
      </div>

      <div className="section">
        <div className="sec-head">
          <span className="sec-title">Upcoming Fixtures</span>
        </div>
        {loadingFixtures ? (
          <LoadingState message="Loading fixtures..." />
        ) : fixtures?.error ? (
          <ErrorState title="Could not load fixtures" message={fixtures.error} compact />
        ) : fixtures?.fixtures?.length > 0 ? (
          <div className="match-list">
            {fixtures.fixtures.slice(0, 3).map((m, i) => <MatchCard key={i} match={m} onOpenMatch={onOpenMatch} onOpenTeam={onOpenTeam} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />)}
          </div>
        ) : (
          <ErrorState
            title="No fixtures yet"
            message="No upcoming fixtures are available right now. Pull to refresh, or check back after the next schedule update."
            compact
          />
        )}
        <SponsorSlot />
      </div>
    </>
  );
}

// ══════════════════════════════════════════════════
// TABLE VIEW
// ══════════════════════════════════════════════════
function TableView({ leagues, selectedLeague, setSelectedLeague, standings, loading, onOpenTeam, onOpenPlayer, isFavorite, toggleFavorite }) {
  const [view, setView] = useState("table"); // "table" | "scorers"
  const currentLeague = leagues.find((l) => l.key === selectedLeague);
  return (
    <div className="section">
      <div className="sec-head"><span className="sec-title">{view === "table" ? "League Table" : "Top Scorers"}</span></div>

      <div className="tour-tabs" style={{ marginBottom: 10 }}>
        <button className={view === "table" ? "on" : ""} onClick={() => setView("table")}>Standings</button>
        <button className={view === "scorers" ? "on" : ""} onClick={() => setView("scorers")}>Top scorers</button>
      </div>

      <div className="league-pill-row">
        {leagues.map(l => (
          <button
            key={l.key}
            className={`league-pill ${selectedLeague === l.key ? "active" : ""}`}
            onClick={() => setSelectedLeague(l.key)}
          >
            <span className="league-pill-icon">{l.short.replace("NLM-", "").slice(0, 3)}</span>
            <span className="league-pill-label">{l.short}</span>
          </button>
        ))}
      </div>

      {view === "scorers" ? (
        <TopScorers leagueShort={currentLeague?.short || ""} leagueName={currentLeague?.name || standings?.league || "League"} onOpenTeam={onOpenTeam} onOpenPlayer={onOpenPlayer} />
      ) : loading ? (
        <LoadingState message="Fetching live standings from KHU..." />
      ) : standings?.error ? (
        <ErrorState title="Could not load standings" message={standings.error} />
      ) : standings?.standings?.length > 0 ? (
        <>
          <div style={{ marginBottom: 10, fontSize: 12, color: "var(--muted)", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <span>{standings.league} — {standings.total_teams} teams</span>
            <ShareButton
              label="Share table"
              onShare={async () => {
                const canvas = await renderTableCard({
                  title: standings.league,
                  subtitle: `League table · ${new Date().toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`,
                  rows: standings.standings.map((t) => ({ ...t, logo: teamLogoUrl(t.team_logo_url) })),
                });
                return shareCanvas(canvas, `${slug(standings.league)}-table.png`, shareText(`${standings.league} — league table`));
              }}
            />
          </div>
          <LeagueTable data={standings.standings} onOpenTeam={onOpenTeam} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />
          <div style={{ marginTop: 10, fontSize: 10, color: "var(--muted)" }}>
            Source: kenyahockeyunion.org · Last scraped: {standings.scraped_at ? new Date(standings.scraped_at).toLocaleString() : "unknown"}
          </div>
        </>
      ) : (
        <ErrorState title="No standings data" message="This league returned no teams. Check the backend logs." />
      )}
    </div>
  );
}

// ══════════════════════════════════════════════════
// FIXTURES VIEW
// ══════════════════════════════════════════════════
// ── Date parsing/formatting shared by fixtures & results grouping ──
// match.date arrives in one of two formats depending on where the match
// came from: "DD-MM-YYYY HH:MM" (live JoomSport scrape — see
// scraper._parse_match_date) or "YYYY-MM-DD HH:MM" (PDF-sourced — see
// pdf_fixtures.py). Both are handled here so grouping/sorting works
// correctly regardless of source.
function parseMatchDateJS(dateStr) {
  if (!dateStr) return null;
  const s = dateStr.trim();

  // YYYY-MM-DD HH:MM (PDF-sourced)
  let m = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:\s+(\d{2}):(\d{2}))?$/);
  if (m) {
    const [, y, mo, d, h, mi] = m;
    return new Date(+y, +mo - 1, +d, +(h || 0), +(mi || 0));
  }

  // DD-MM-YYYY HH:MM (live-scraped)
  m = s.match(/^(\d{2})-(\d{2})-(\d{4})(?:\s+(\d{2}):(\d{2}))?$/);
  if (m) {
    const [, d, mo, y, h, mi] = m;
    return new Date(+y, +mo - 1, +d, +(h || 0), +(mi || 0));
  }

  return null;
}

function formatDateHeader(date) {
  if (!date) return "Date TBC";
  return date.toLocaleDateString("en-KE", {
    weekday: "long", day: "numeric", month: "long", year: "numeric",
  });
}

function sameCalendarDay(a, b) {
  if (!a || !b) return false;
  return a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate();
}

/**
 * LeagueFilterSelect — dropdown shown above Fixtures/Results lists.
 * "All Leagues" (value "") shows every league's matches, grouped by
 * date, with each MatchCard's own league tag identifying which league
 * that match belongs to. Selecting a specific league filters the list
 * down to just that league (still grouped by date).
 */
function LeagueFilterSelect({ leagues, value, onChange }) {
  return (
    <select
      className="league-filter-select"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <option value="">All Leagues</option>
      {leagues.map((l) => (
        <option key={l.short || l.key} value={l.short}>{l.name}</option>
      ))}
    </select>
  );
}

/**
 * DateGroupedMatchList — groups matches by calendar date (not league).
 * Matches are re-sorted here because the backend's pre-sort order is
 * league-first. Fixtures use soonest-first; Results pass newestFirst so
 * the latest day is at the top. Every card shows its own league name.
 */
function DateGroupedMatchList({ matches, onOpenMatch, onOpenTeam, isFavorite, toggleFavorite, newestFirst = false }) {
  const sorted = [...matches].sort((a, b) => {
    const da = parseMatchDateJS(a.date);
    const db = parseMatchDateJS(b.date);
    if (!da && !db) return 0;
    if (!da) return 1;   // undated matches sort last
    if (!db) return -1;
    if (da - db !== 0) return newestFirst ? db - da : da - db;
    // Same kick-off time: keep a league's matches together.
    return String(a.league || "").localeCompare(String(b.league || ""));
  });

  let lastDate = null;

  return (
    <div className="match-list">
      {sorted.map((m, i) => {
        const d = parseMatchDateJS(m.date);
        const showHeader = !sameCalendarDay(d, lastDate);
        lastDate = d;
        return (
          <div key={i}>
            {showHeader && (
              <div className="date-group-header">{formatDateHeader(d)}</div>
            )}
            <MatchCard
              match={m}
              onOpenMatch={onOpenMatch}
              onOpenTeam={onOpenTeam}
              isFavorite={isFavorite}
              toggleFavorite={toggleFavorite}
            />
          </div>
        );
      })}
    </div>
  );
}

function FixturesView({ fixtures, leagues, loading, onOpenMatch, onOpenTeam, isFavorite, toggleFavorite }) {
  const [leagueFilter, setLeagueFilter] = useState("");
  const [mode, setMode] = useState("upcoming"); // "upcoming" | "past"

  const allFixtures = fixtures?.fixtures || [];
  const filtered = leagueFilter
    ? allFixtures.filter((m) => m.league_short === leagueFilter)
    : allFixtures;

  const filteredLeagueName = leagueFilter
    ? leagues.find((l) => l.short === leagueFilter)?.name
    : null;

  return (
    <div className="section">
      <div className="sec-head">
        <span className="sec-title">{mode === "past" ? "Past Fixtures" : "Upcoming Fixtures"}</span>
        {mode === "upcoming" && leagues?.length > 0 && (
          <LeagueFilterSelect leagues={leagues} value={leagueFilter} onChange={setLeagueFilter} />
        )}
      </div>
      <div className="seg" role="tablist">
        <button className={mode === "upcoming" ? "active" : ""} onClick={() => setMode("upcoming")}>Upcoming</button>
        <button className={mode === "past" ? "active" : ""} onClick={() => setMode("past")}>Past fixtures</button>
      </div>
      {mode === "past" ? (
        <PastMatches kind="fixtures" leagues={leagues} onOpenMatch={onOpenMatch} onOpenTeam={onOpenTeam} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />
      ) : loading ? (
        <LoadingState message="Loading fixtures..." />
      ) : fixtures?.error ? (
        <ErrorState title="Could not load fixtures" message={fixtures.error} />
      ) : filtered.length > 0 ? (
        <DateGroupedMatchList
          matches={filtered}
          onOpenMatch={onOpenMatch}
          onOpenTeam={onOpenTeam}
          isFavorite={isFavorite}
          toggleFavorite={toggleFavorite}
        />
      ) : allFixtures.length > 0 ? (
        <ErrorState
          title="No upcoming fixtures"
          message={`No scheduled fixtures found for ${filteredLeagueName || "this league"} right now.`}
          compact
        />
      ) : (
        <ErrorState
          title="No fixtures found"
          message="No upcoming fixtures are available right now. Pull to refresh after the next schedule update from KHU."
        />
      )}
      {mode === "upcoming" && <SponsorSlot />}
    </div>
  );
}

// ══════════════════════════════════════════════════
// RESULTS VIEW
// ══════════════════════════════════════════════════
function ResultsView({ results, leagues, loading, onOpenMatch, onOpenTeam, isFavorite, toggleFavorite }) {
  const [leagueFilter, setLeagueFilter] = useState("");
  const [mode, setMode] = useState("recent"); // "recent" | "past"

  const allResults = results?.results || [];
  const filtered = leagueFilter
    ? allResults.filter((m) => m.league_short === leagueFilter)
    : allResults;

  const filteredLeagueName = leagueFilter
    ? leagues.find((l) => l.short === leagueFilter)?.name
    : null;

  return (
    <div className="section">
      <div className="sec-head">
        <span className="sec-title">Results</span>
        {mode === "recent" && leagues?.length > 0 && (
          <LeagueFilterSelect leagues={leagues} value={leagueFilter} onChange={setLeagueFilter} />
        )}
      </div>
      <div className="seg" role="tablist">
        <button className={mode === "recent" ? "active" : ""} onClick={() => setMode("recent")}>Latest</button>
        <button className={mode === "past" ? "active" : ""} onClick={() => setMode("past")}>Past matches</button>
      </div>
      {mode === "past" ? (
        <PastMatches kind="results" leagues={leagues} onOpenMatch={onOpenMatch} onOpenTeam={onOpenTeam} isFavorite={isFavorite} toggleFavorite={toggleFavorite} />
      ) : loading ? (
        <LoadingState message="Loading results..." />
      ) : results?.error ? (
        <ErrorState title="Could not load results" message={results.error} />
      ) : filtered.length > 0 ? (
        <DateGroupedMatchList
          newestFirst
          matches={filtered}
          onOpenMatch={onOpenMatch}
          onOpenTeam={onOpenTeam}
          isFavorite={isFavorite}
          toggleFavorite={toggleFavorite}
        />
      ) : allResults.length > 0 ? (
        <ErrorState
          title="No results yet"
          message={`No completed matches found for ${filteredLeagueName || "this league"} right now.`}
          compact
        />
      ) : (
        <ErrorState
          title="No results found"
          message="No finished matches are available right now. Pull to refresh once results are published."
        />
      )}
      {mode === "recent" && <SponsorSlot />}
    </div>
  );
}

export default App;
