import { useState } from "react";
import { useSeasons } from "../hooks/useSeasons";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LoadingState from "./LoadingState";
import TeamLogo from "./TeamLogo";

const Club = ({ won }) => (won
  ? <span className="ch-club"><TeamLogo src={won.badge} name={won.club} className="ch-badge" /><span>{won.club}</span></span>
  : <span className="ch-none">Not known</span>);

const titleOf = (s, gender) => s.leagues.find((l) => l.gender === gender && l.tier === 1 && l.won)?.won;

/** [{club, badge, years, before: {former name: how many of them}}], most titles first, then the latest. */
function byClub(seasons, gender) {
  const clubs = new Map();
  for (const s of seasons) {
    const won = titleOf(s, gender);
    if (!won) continue;
    const name = won.now || won.club;
    const c = clubs.get(name) || { club: name, badge: "", years: [], before: {} };
    c.badge = c.badge || (won.now ? "" : won.badge);
    c.years.push(s.label);
    if (won.now) c.before[won.club] = (c.before[won.club] || 0) + 1;
    clubs.set(name, c);
  }
  return [...clubs.values()].sort((a, b) => b.years.length - a.years.length || b.years[0] - a.years[0]);
}

function ClubTitles({ seasons, gender, title }) {
  return (
    <section className="mr-lg st-card" aria-label={title}>
      <div className="mr-lgh st-head"><b>{title}</b></div>
      <ol className="st-list">
        {byClub(seasons, gender).map((c) => (
          <li key={c.club}>
            <div className="st-row">
              <TeamLogo src={c.badge} name={c.club} className="st-logo" />
              <span className="st-who"><b>{c.club}</b><small>{c.years.join(", ")}</small>{Object.entries(c.before).map(([name, n]) => <small key={name}>{n} of them as {name}</small>)}</span>
              <span className="st-value"><b>{c.years.length}</b><small>{c.years.length === 1 ? "title" : "titles"}</small></span>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Premier League winners, men and women, year by year or club by club. A year opens that season on the Table page. */
export default function Champions({ onOpenSeason }) {
  const { seasons: past, decided, failed } = useSeasons();
  const [by, setBy] = useState("year");
  if (failed) return <ErrorState title="Could not load the champions" message="Check your internet connection and try again." />;
  if (!past) return <LoadingState message="Loading the champions..." />;
  const seasons = [...decided.filter((s) => titleOf(s, "men") || titleOf(s, "women")), ...past];
  if (!seasons.length) return <EmptyState title="No past seasons yet" message="Finished seasons appear here with their champions and tables." />;
  return (
    <>
      <p className="ch-lead">Premier League winners since {seasons[seasons.length - 1].label}.{by === "year" && " Tap a year for its tables and results."}</p>
      <div className="st-kinds nw-kinds">
        {[["year", "By year"], ["club", "By club"]].map(([k, label]) => <button key={k} type="button" className={k === by ? "on" : ""} aria-pressed={k === by} onClick={() => setBy(k)}>{label}</button>)}
      </div>
      {by === "club" ? (
        <>
          <ClubTitles seasons={seasons} gender="men" title="Men" />
          <ClubTitles seasons={seasons} gender="women" title="Women" />
        </>
      ) : (
        <div className="lt-card">
          <table className="ch">
            <thead><tr><th scope="col">Year</th><th scope="col">Men</th><th scope="col">Women</th></tr></thead>
            <tbody>
              {seasons.map((s) => {
                const open = () => onOpenSeason(past.includes(s) ? s.label : ""); // the season being played is the Table page itself
                return s.leagues.length ? (
                  <tr key={s.label} className="ch-tap" onClick={open}>
                    <td><button type="button" className="ch-year" aria-label={`${s.label} season: tables and results`} onClick={(e) => { e.stopPropagation(); open(); }}>{s.label}</button></td>
                    <td><Club won={titleOf(s, "men")} /></td>
                    <td><Club won={titleOf(s, "women")} /></td>
                  </tr>
                ) : (
                  <tr key={s.label}><td><span className="ch-year">{s.label}</span></td><td colSpan={2} className="ch-none">{s.note}</td></tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
