import { useEffect, useState } from "react";
import { getSeason, peekSeason, teamLogoUrl } from "../api";
import { renderTableCard, shareCanvas, slug, shareText } from "../utils/shareCard";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import HistoryList from "./HistoryList";
import LeaguePills from "./LeaguePills";
import LeagueTable, { ColumnPicker } from "./LeagueTable";
import LoadingState from "./LoadingState";
import ShareButton from "./ShareButton";
import TeamLogo from "./TeamLogo";
import Transfers from "./Transfers";
import { TrophyIcon } from "./Icons";

/** Who won the league, over its table. */
function Champion({ won, part }) {
  return (
    <div className="sn-champ">
      <TrophyIcon size={20} className="sn-cup" />
      <TeamLogo src={won.badge} name={won.club} className="sn-badge" />
      <div className="sn-who"><span>{part ? "Winners" : "Champions"}</span><b>{won.club}</b></div>
      {won.points !== "" && <span className="sn-pts"><b>{won.points}</b> points</span>}
    </div>
  );
}

/** The tables of one league in one past season, and where they come from. */
function Tables({ season, league, detail, onOpenTeam, isFavorite }) {
  const [cols, setCols] = useState("short");
  if (!detail) return <LoadingState message={`Loading the ${season.label} table...`} />;
  if (detail.error) return <ErrorState title="Could not load the table" message="Check your internet connection and try again." compact />;
  const saved = (detail.data?.leagues || []).find((l) => l.short === league.short) || {};
  const tables = saved.groups?.length ? saved.groups : [{ name: "", standings: saved.standings || [] }];
  const teams = tables.reduce((n, t) => n + t.standings.length, 0);
  return (
    <>
      <div className="lt-bar">
        <span className="lt-sub">{league.name} · {teams} teams</span>
        <ColumnPicker value={cols} onChange={setCols} options={["short", "full"]} />
      </div>
      {saved.final === false && saved.about && <p className="sn-note sn-early">{saved.about}</p>}
      {tables.map((t) => (
        <div key={t.name}>
          {t.name && <div className="sn-group">{t.name}</div>}
          <div className="lt-card">
            <LeagueTable data={t.standings} view={cols} leagueShort={league.short} onOpenTeam={onOpenTeam} isFavorite={isFavorite} />
          </div>
        </div>
      ))}
      {saved.final !== false && saved.about && <p className="sn-note">{saved.about}</p>}
      <div className="lt-foot">
        <span>Source: kenyahockeyunion.org</span>
        <ShareButton
          label="Share table"
          onShare={async () => {
            const title = `${league.name} ${season.label}`;
            const canvas = await renderTableCard({
              title,
              subtitle: saved.about || "Final table",
              rows: tables[0].standings.map((r) => ({ ...r, logo: teamLogoUrl(r.team_logo_url) })),
            });
            return shareCanvas(canvas, `${slug(title)}-table.png`, shareText(`${title}: ${saved.about ? "league table" : "final table"}`));
          }}
        />
      </div>
    </>
  );
}

/**
 * The Table page for a season that is over: its leagues, who won, the table and every result we hold.
 * season: one entry of useSeasons(); league: one of its leagues.
 */
export default function PastSeason({ season, league, onLeague, onOpenTeam, onOpenPlayer, onOpenMatch, isFavorite }) {
  const [detail, setDetail] = useState(() => peekSeason(season.label));
  const [wanted, setWanted] = useState("table"); // "table" | "results" | "moves"
  const hasTables = season.leagues.some((l) => l.table);

  useEffect(() => {
    if (!hasTables) return undefined;
    let alive = true;
    setDetail(peekSeason(season.label));
    getSeason(season.label)
      .then((d) => alive && setDetail(d))
      .catch(() => alive && setDetail((d) => d || { error: true }));
    return () => { alive = false; };
  }, [season.label, hasTables]);

  if (!league) return <EmptyState title={`No ${season.label} season`} message={`${season.note}.`} />;
  const views = [league.table && ["table", "Table"], league.results > 0 && ["results", `Results (${league.results})`], league.moves > 0 && ["moves", "Transfers"]].filter(Boolean);
  const view = (views.find(([k]) => k === wanted) || views[0] || [])[0];
  const { won } = league;
  return (
    <>
      <LeaguePills leagues={season.leagues.map((l) => ({ id: l.short, name: l.name, short: l.short }))} value={league.short} onChange={onLeague} />
      {won && <Champion won={won} part={/Zone|Pool/.test(league.name)} />}
      {views.length > 1 && (
        <div className="tour-tabs sn-tabs">
          {views.map(([k, label]) => <button key={k} type="button" className={view === k ? "on" : ""} aria-pressed={view === k} onClick={() => setWanted(k)}>{label}</button>)}
        </div>
      )}
      {view === "table" && <Tables key={`${season.label}|${league.short}`} season={season} league={league} detail={detail} onOpenTeam={onOpenTeam} isFavorite={isFavorite} />}
      {view === "results" && (
        <HistoryList key={`${season.label}|${league.short}`} season={season.label} league={league.short} count={false} onOpenMatch={onOpenMatch} isFavorite={isFavorite}
          empty="No results saved for this league." />
      )}
      {view === "moves" && <Transfers season={season.label} leagueShort={league.short} leagueName={league.name} onOpenPlayer={onOpenPlayer} />}
      {!view && <p className="sn-note">KHU&apos;s website kept no table or results for this league.</p>}
      {won?.url && (
        <p className="sn-note">Champions named by <a href={won.url} target="_blank" rel="noopener noreferrer">{won.by === "KHU" ? "KHU's old website" : won.by}</a>.</p>
      )}
    </>
  );
}
