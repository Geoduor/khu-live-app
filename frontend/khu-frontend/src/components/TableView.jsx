import { Suspense, useEffect, useState } from "react";
import { teamLogoUrl } from "../api";
import { sameLeague, useSeasons } from "../hooks/useSeasons";
import { lazyPage } from "../utils/lazyPage";
import { renderTableCard, shareCanvas, slug, shareText } from "../utils/shareCard";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LeaguePills from "./LeaguePills";
import ChampionStrip from "./ChampionStrip";
import LeagueTable, { ColumnPicker, ZoneKey } from "./LeagueTable";
import LoadingState from "./LoadingState";
import ShareButton from "./ShareButton";
import StatsView from "./StatsView";
import Transfers from "./Transfers";
import WhatIfLink from "./WhatIfLink";

export const PastSeason = lazyPage(() => import("./PastSeason"));

/** Gender and level of one of this season's leagues, from its code: PLW -> women, 1. */
const withLevel = (l) => ({ ...l, gender: /^..W/.test(l.short || "") ? "women" : "men", tier: { P: 1, S: 2 }[(l.short || "")[0]] || 3 });

const VIEWS = [["table", "Table"], ["stats", "Stats"], ["moves", "Transfers"]]; // this season's results have their own page

/**
 * The Table page. The season picker beside the title goes from this season back to the first one we know; the league
 * and the view stay the same when the season changes. past: {season, short} of an old season, or null for this season.
 */
export default function TableView({ leagues, selectedLeague, setSelectedLeague, past, setPast, view, setView, standings, loading, onOpenTeam, onOpenPlayer, onOpenMatch, isFavorite }) {
  const { seasons, failed } = useSeasons();
  const [cols, setCols] = useState("short"); // "short" | "full" | "form"
  const current = leagues.find((l) => l.key === selectedLeague);
  const shown = VIEWS.some(([k]) => k === view) ? view : "table";
  const season = past ? (seasons || []).find((s) => s.label === past.season) : null;
  const league = season ? season.leagues.find((l) => l.short === past.short) || season.leagues[0] : null;

  // An address with a year we don't have (or no connection to find out) falls back to this season.
  useEffect(() => { if (past && !season && (seasons || failed)) setPast(null); }, [past, season, seasons, failed, setPast]);

  const pickSeason = (label) => {
    if (label) {
      const next = seasons.find((s) => s.label === label);
      setPast({ season: label, short: sameLeague(next.leagues, league || (current && withLevel(current)))?.short || "" });
      return;
    }
    const same = league && sameLeague(leagues.map(withLevel), league);
    if (same) setSelectedLeague(same.key);
    setPast(null);
  };

  return (
    <div className="section">
      <div className="sec-head lt-head">
        <span className="sec-title">League table</span>
        <select className="league-filter-select lt-season" aria-label="Season" value={past?.season || ""} onChange={(e) => pickSeason(e.target.value)}>
          <option value="">This season</option>
          {past && !season && <option value={past.season}>{past.season}</option>}
          {(seasons || []).map((s) => <option key={s.label} value={s.label}>{s.label}{s.leagues.length ? "" : " (no season)"}</option>)}
        </select>
      </div>

      {past ? (
        season ? (
          <Suspense fallback={<LoadingState message={`Loading ${season.title}...`} />}>
            <PastSeason season={season} league={league} onLeague={(short) => setPast({ season: season.label, short })} view={view} setView={setView}
              onOpenTeam={onOpenTeam} onOpenPlayer={onOpenPlayer} onOpenMatch={onOpenMatch} isFavorite={isFavorite} />
          </Suspense>
        ) : <LoadingState message={`Loading the ${past.season} season...`} />
      ) : (
        <>
          <LeaguePills leagues={leagues.map((l) => ({ id: l.key, name: l.name, short: l.short }))} value={selectedLeague} onChange={setSelectedLeague} />
          <div className="tour-tabs sn-tabs">
            {VIEWS.map(([k, label]) => (
              <button key={k} type="button" className={shown === k ? "on" : ""} aria-pressed={shown === k} onClick={() => setView(k)}>{label}</button>
            ))}
          </div>
          {shown === "stats" ? (
            <StatsView leagueShort={current?.short || ""} leagueName={current?.name || "league"} onOpenTeam={onOpenTeam} onOpenPlayer={onOpenPlayer} onOpenMatch={onOpenMatch} />
          ) : shown === "moves" ? (
            <Transfers leagueShort={current?.short || ""} leagueName={current?.name || "league"} onOpenPlayer={onOpenPlayer} />
          ) : loading ? (
            <LoadingState message="Loading the table..." />
          ) : standings?.error ? (
            <ErrorState title="Could not load the table" message="Check your internet connection and try again." />
          ) : standings?.standings?.length > 0 ? (
            <>
              {standings.champion && <section className="sn-honours" aria-label="Champions"><ChampionStrip won={standings.champion} leagueName={standings.league} year={standings.season} /></section>}
              <div className="lt-bar">
                <span className="lt-sub">{standings.season ? `${standings.season} season` : standings.league} · {standings.total_teams} teams</span>
                <ColumnPicker value={cols} onChange={setCols} options={["short", "full", "form"]} />
              </div>
              <div className="lt-card">
                <LeagueTable data={standings.standings} view={cols} leagueShort={current?.short || ""} onOpenTeam={onOpenTeam} isFavorite={isFavorite} zones={standings.zones} />
              </div>
              <ZoneKey zones={standings.zones} />
              <WhatIfLink league={selectedLeague} rows={standings.standings} />
              <p className="sn-note">Tap a team for its players, results and past seasons.</p>
              <div className="lt-foot">
                <span>Source: kenyahockeyunion.org · Updated {standings.scraped_at ? new Date(standings.scraped_at).toLocaleString("en-KE", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "recently"}</span>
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
            </>
          ) : (
            <EmptyState title="No table yet" message="This league has no teams on KHU's website yet." />
          )}
        </>
      )}
    </div>
  );
}
