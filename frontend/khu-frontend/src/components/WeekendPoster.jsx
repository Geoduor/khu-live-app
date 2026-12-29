import { useEffect, useMemo, useState } from "react";
import { getFixtures, getResults, peekFixtures, peekResults, teamLogoUrl } from "../api";
import { slug } from "../utils/shareCard";
import { weekendCards, weekends } from "../utils/weekendCards";
import EmptyState from "./EmptyState";
import LeaguePills from "./LeaguePills";
import LoadingState from "./LoadingState";
import PictureSet from "./PictureSet";

const LISTS = { results: [getResults, peekResults, "results"], fixtures: [getFixtures, peekFixtures, "fixtures"] };
const KEPT = 12; // weekends to choose from

/** Every game or result of a weekend in one picture for each league, to share. what: "results" or "fixtures". */
export default function WeekendPoster({ what, league = "", leagues, onChange, onBack }) {
  const [get, peek, key] = LISTS[what] || LISTS.results;
  const [data, setData] = useState(() => { const d = peek(); return d && !d.partial ? d : null; });
  const [picked, setPicked] = useState("");
  useEffect(() => {
    let alive = true;
    get().then((d) => alive && setData(d)).catch(() => alive && setData((d) => d || { [key]: [] }));
    return () => { alive = false; };
  }, [get, key]);

  const all = useMemo(() => weekends((data?.[key] || []).filter((m) => !league || m.league_short === league), what === "results").slice(0, KEPT), [data, key, league, what]);
  const weekend = all.find((w) => w.key === picked) || all[0];
  const shown = JSON.stringify([what, weekend, leagues]); // the fresh lists mostly say the same: no reason to draw it all again
  const cards = useMemo(() => {
    if (!weekend) return [];
    const more = [...new Map(weekend.games.filter((m) => !leagues.some((l) => l.short === m.league_short)).map((m) => [m.league_short, m.league]))].map(([short, name]) => ({ short, name })); // the play-offs
    return weekendCards({ what, weekend, leagues: [...leagues, ...more], logo: teamLogoUrl });
  }, [shown]); // eslint-disable-line react-hooks/exhaustive-deps
  const name = leagues.find((l) => l.short === league)?.name || "Kenya hockey";

  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h2 className="sec-title">{what === "results" ? "Weekend results" : "Weekend fixtures"}</h2></div>
      <LeaguePills all leagues={leagues.map((l) => ({ id: l.short, name: l.name, short: l.short }))} value={league} onChange={(l) => { setPicked(""); onChange({ what, league: l }); }} />
      {!data ? <LoadingState message="Loading the games..." /> : !cards.length ? (
        <EmptyState title={what === "results" ? "No results yet" : "No games to come"} message={what === "results" ? "They appear here after the first weekend." : "KHU has not published the next games yet."} />
      ) : (
        <>
          <select className="league-filter-select wk-pick" aria-label="Weekend" value={weekend.key} onChange={(e) => setPicked(e.target.value)}>
            {all.map((w) => <option key={w.key} value={w.key}>{w.label}</option>)}
          </select>
          <PictureSet cards={cards} file={slug(`${name} ${what} ${weekend.key}`)} text={`${name}: ${what}, ${weekend.label}`} />
        </>
      )}
    </div>
  );
}
