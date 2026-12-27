import { useEffect, useState } from "react";
import HistoryList from "./HistoryList";
import { useSeasons } from "../hooks/useSeasons";

/** The team typed in, once typing has paused. */
function useTyped() {
  const [text, setText] = useState("");
  const [team, setTeam] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTeam(text.trim()), 400);
    return () => clearTimeout(t);
  }, [text]);
  return { text, setText, team };
}

function TeamSearch({ value, onChange }) {
  return <input className="wide" type="search" aria-label="Team" placeholder="Search a team, e.g. Strathmore" value={value} maxLength={60} onChange={(e) => onChange(e.target.value)} />;
}

/** Results page -> Past seasons: old results by season, league and team. Opens on the last finished season. */
export function PastResults({ onOpenMatch, isFavorite }) {
  const { seasons } = useSeasons();
  const played = (seasons || []).filter((s) => s.leagues.some((l) => l.results > 0));
  const [season, setSeason] = useState(null); // null: not chosen yet, so the newest one; "": all seasons
  const [league, setLeague] = useState("");
  const { text, setText, team } = useTyped();
  const year = season ?? (played[0]?.label || "");
  const leagues = new Map();
  played.filter((s) => !year || s.label === year).forEach((s) => s.leagues.forEach((l) => l.results > 0 && !leagues.has(l.short) && leagues.set(l.short, l.name)));
  return (
    <div>
      <div className="archive-filters">
        <select aria-label="Season" value={year} onChange={(e) => { setSeason(e.target.value); setLeague(""); }}>
          {played.map((s) => <option key={s.label} value={s.label}>{s.title}</option>)}
          <option value="">All seasons</option>
        </select>
        <select aria-label="League" value={league} onChange={(e) => setLeague(e.target.value)}>
          <option value="">All leagues</option>
          {[...leagues].map(([short, name]) => <option key={short} value={short}>{name}</option>)}
        </select>
        <TeamSearch value={text} onChange={setText} />
      </div>
      {seasons && <HistoryList season={year} league={league} team={team} onOpenMatch={onOpenMatch} isFavorite={isFavorite}
        empty="Try another season, league or team name." />}
    </div>
  );
}

/** Fixtures page -> No score yet: this season's games whose date has passed without a score on KHU's website. */
export function UnplayedGames({ leagues, onOpenMatch, isFavorite }) {
  const { current, failed } = useSeasons();
  const [league, setLeague] = useState("");
  const { text, setText, team } = useTyped();
  return (
    <div>
      <p className="ch-lead">Games whose date has passed, but KHU has not published a score.</p>
      <div className="archive-filters">
        <select className="wide" aria-label="League" value={league} onChange={(e) => setLeague(e.target.value)}>
          <option value="">All leagues</option>
          {(leagues || []).map((l) => <option key={l.short} value={l.short}>{l.name}</option>)}
        </select>
        <TeamSearch value={text} onChange={setText} />
      </div>
      {(current || failed) && <HistoryList kind="fixtures" season={current} league={league} team={team} unit="games" onOpenMatch={onOpenMatch} isFavorite={isFavorite}
        empty="Every game that was due has a score." />}
    </div>
  );
}
