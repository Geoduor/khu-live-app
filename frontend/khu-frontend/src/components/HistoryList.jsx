import MatchRows from "./MatchRows";
import LoadingState from "./LoadingState";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import { useMatchHistory } from "../hooks/useMatchHistory";

/** Old games from the archive, newest first, a page at a time. count: say how many there are over the list. */
export default function HistoryList({ kind = "results", season = "", league = "", team = "", count = true, unit = "results", empty, onOpenMatch, isFavorite }) {
  const { rows, total, loading, failed, more, retry } = useMatchHistory({ kind, season, league, team });
  if (!rows.length) {
    if (failed) {
      return (
        <>
          <ErrorState title="Could not load the games" message="Check your internet connection and try again." compact />
          <button type="button" className="archive-more" onClick={retry}>Try again</button>
        </>
      );
    }
    return loading ? <LoadingState message="Loading games..." /> : <EmptyState title="No games found" message={empty} />;
  }
  return (
    <>
      {count && <div className="archive-count">{total} {total === 1 ? unit.replace(/s$/, "") : unit}</div>}
      <MatchRows matches={rows} onOpenMatch={onOpenMatch} isFavorite={isFavorite} newestFirst unit={unit} oneLeague={Boolean(league)} withYear />
      {rows.length < total && (
        <button type="button" className="archive-more" disabled={loading} onClick={more}>{loading ? "Loading..." : "Show more"}</button>
      )}
      {failed && <p className="archive-count">Could not load more. Check your internet connection and try again.</p>}
    </>
  );
}
