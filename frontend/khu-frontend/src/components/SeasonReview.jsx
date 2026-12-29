import { useEffect, useState } from "react";
import { getAllStandings, getMatchHistory, getResults, getSeason, peekAllStandings, peekResults, fullLogoUrl, teamLogoUrl } from "../api";
import { clubCards, leagueCards } from "../utils/reviewCards";
import { clubReview, leagueReview } from "../utils/seasonReview";
import { slug } from "../utils/shareCard";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LoadingState from "./LoadingState";
import PictureSet from "./PictureSet";
import TeamLogo from "./TeamLogo";

const PAGE = 100; // games the archive gives at a time

/** {games, table, league, season, past, champion} of a league's season; season "": the one it is playing. */
async function seasonOf(short, season) {
  const tables = peekAllStandings() || (await getAllStandings());
  const now = Object.values(tables.standings).find((b) => b.short === short);
  if (now && (!season || String(now.season) === season)) {
    const seen = peekResults(), all = seen && !seen.partial ? seen : await getResults();
    return { games: all.results.filter((m) => m.league_short === short), table: now.standings, league: now.league, season: String(now.season), past: false, champion: now.champion?.club || "" };
  }
  const page = (offset) => getMatchHistory({ season, league: short, kind: "results", limit: PAGE, offset });
  const [first, saved] = await Promise.all([page(0), getSeason(season)]);
  const more = await Promise.all(Array.from({ length: Math.ceil(first.total / PAGE) - 1 }, (_, i) => page((i + 1) * PAGE)));
  const lg = (saved.data?.leagues || []).find((l) => l.short === short), table = lg?.standings || [];
  return { games: [first, ...more].flatMap((p) => p.matches), table, league: lg?.league || "", season, past: true, champion: table[0]?.team || "" };
}

/** A season in numbers, as pictures to share: a club's, or the league's when no club is given. */
export default function SeasonReview({ club = "", league, season = "", onBack, onOpen }) {
  const [data, setData] = useState(null); // {…seasonOf(), cards} or {none: true}
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    setData(null); setFailed(false);
    seasonOf(league, season).then((d) => {
      if (!alive) return;
      const r = club ? clubReview(d.games, club, d.table, d.past) : leagueReview(d.games, d.table, d.past);
      if (!r) { setData({ none: true }); return; }
      const crests = Object.fromEntries(d.table.map((t) => [t.team, t.team_logo_url])), logo = (name, full) => (full ? [fullLogoUrl(crests[name]), teamLogoUrl(crests[name])] : teamLogoUrl(crests[name]));
      setData({ ...d, cards: club ? clubCards(r, d, logo) : leagueCards(r, d, logo, r.over ? d.champion : "") });
    }).catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; };
  }, [club, league, season]);

  const name = club || data?.league || "";
  const others = (data?.table || []).filter((t) => t.team !== club && Number(t.played) >= 5);
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h2 className="sec-title">{data?.season ? `Season ${data.season} in numbers` : "Season in numbers"}</h2></div>
      {failed ? <ErrorState title="Could not load the season" message="Check your connection and try again." />
        : data?.none ? <EmptyState title="Not enough games" message="We don't have all games of this season, so the numbers would be wrong." />
          : !data ? <LoadingState message="Adding up the season..." /> : (
            <>
              <p className="rv-who">{[club, data.league].filter(Boolean).join(", ")}</p>
              <PictureSet cards={data.cards} file={slug(`${name} ${data.season}`)} text={`${name}: season ${data.season} in numbers`} />
              <h3 className="rv-more">More of the {data.league}</h3>
              <div className="rv-clubs">
                {club && <button type="button" onClick={() => onOpen({ club: "", league, season })}><b>The league</b></button>}
                {others.map((t) => (
                  <button type="button" key={t.team} onClick={() => onOpen({ club: t.team, league, season })}><TeamLogo src={t.team_logo_url} name={t.team} className="tp-crest" />{t.team}</button>
                ))}
              </div>
            </>
          )}
    </div>
  );
}
