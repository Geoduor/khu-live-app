import { useEffect, useState } from "react";
import { getSeasons, peekSeasons } from "../api";

/**
 * Every past season (backend: past_data.index), newest first: [{label, title, note, leagues: [{short, name, gender,
 * tier, table, results, won}]}]. A league is not in the season it is still playing. null until the first answer; opens
 * with this phone's last copy. `decided`: in the same form, the season being played with the titles already won.
 * `failed` only when there is nothing to show.
 */
export function useSeasons() {
  const [data, setData] = useState(() => peekSeasons());
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    getSeasons().then((d) => alive && setData(d)).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, []);
  const seasons = data ? (data.seasons || []).filter((s) => s.leagues) : null;
  return { seasons, decided: data?.decided || [], failed: failed && !seasons };
}

/** The same league in another season: by its code, else the same gender and level (the women's top league was once
 *  the National League), else the first one. */
export function sameLeague(leagues, want) {
  return leagues.find((l) => l.short === want?.short)
    || leagues.find((l) => l.gender === want?.gender && l.tier === want?.tier)
    || leagues[0] || null;
}
