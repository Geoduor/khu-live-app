import { useSeasons } from "../hooks/useSeasons";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LoadingState from "./LoadingState";
import TeamLogo from "./TeamLogo";

const Club = ({ won }) => (won
  ? <span className="ch-club"><TeamLogo src={won.badge} name={won.club} className="ch-badge" /><span>{won.club}</span></span>
  : <span className="ch-none">Not known</span>);

/** Premier League winners, men and women, year by year. A year opens that season on the Table page. */
export default function Champions({ onOpenSeason }) {
  const { seasons, failed } = useSeasons();
  if (failed) return <ErrorState title="Could not load the champions" message="Check your internet connection and try again." />;
  if (!seasons) return <LoadingState message="Loading the champions..." />;
  if (!seasons.length) return <EmptyState title="No past seasons yet" message="Finished seasons appear here with their champions and tables." />;
  const won = (s, gender) => s.leagues.find((l) => l.gender === gender && l.tier === 1 && l.won)?.won;
  return (
    <>
      <p className="ch-lead">Premier League winners, year by year. Tap a year for its tables and results.</p>
      <div className="lt-card">
        <table className="ch">
          <thead><tr><th scope="col">Year</th><th scope="col">Men</th><th scope="col">Women</th></tr></thead>
          <tbody>
            {seasons.map((s) => (s.leagues.length ? (
              <tr key={s.label} className="ch-tap" onClick={() => onOpenSeason(s.label)}>
                <td><button type="button" className="ch-year" aria-label={`${s.label} season: tables and results`}
                  onClick={(e) => { e.stopPropagation(); onOpenSeason(s.label); }}>{s.label}</button></td>
                <td><Club won={won(s, "men")} /></td>
                <td><Club won={won(s, "women")} /></td>
              </tr>
            ) : (
              <tr key={s.label}><td><span className="ch-year">{s.label}</span></td><td colSpan={2} className="ch-none">{s.note}</td></tr>
            )))}
          </tbody>
        </table>
      </div>
    </>
  );
}
