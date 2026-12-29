import { useEffect, useRef, useState } from "react";
import { getAllStandings, getMatchHistory, getResults, getSeason, peekAllStandings, peekResults, fullLogoUrl, teamLogoUrl } from "../api";
import { poster } from "../utils/poster";
import { clubCards, leagueCards } from "../utils/reviewCards";
import { clubReview, leagueReview } from "../utils/seasonReview";
import { sharePictures, shareText, slug } from "../utils/shareCard";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LoadingState from "./LoadingState";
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

/**
 * A season in numbers, as pictures to share: a club's, or the league's when no club is given. They are drawn on this
 * phone, one after the other, and what is shown is what gets shared.
 */
export default function SeasonReview({ club = "", league, season = "", onBack, onOpen }) {
  const [data, setData] = useState(null); // {…seasonOf(), cards: [{alt}]} or {none: true}
  const [pictures, setPictures] = useState([]); // [{url, blob}], as far as they are drawn
  const [failed, setFailed] = useState(false);
  const [at, setAt] = useState(0);
  const [note, setNote] = useState("");
  const rail = useRef(null);

  useEffect(() => {
    let alive = true;
    const urls = [];
    setData(null); setPictures([]); setFailed(false); setAt(0); setNote("");
    (async () => {
      const d = await seasonOf(league, season);
      const r = club ? clubReview(d.games, club, d.table, d.past) : leagueReview(d.games, d.table, d.past);
      if (!alive) return;
      if (!r) { setData({ none: true }); return; }
      const crests = Object.fromEntries(d.table.map((t) => [t.team, t.team_logo_url])), logo = (name, full) => (full ? [fullLogoUrl(crests[name]), teamLogoUrl(crests[name])] : teamLogoUrl(crests[name]));
      const cards = club ? clubCards(r, d, logo) : leagueCards(r, d, logo, r.over ? d.champion : "");
      setData({ ...d, cards });
      for (let i = 0; i < cards.length && alive; i += 1) {
        const blob = await poster({ ...cards[i], at: i, of: cards.length });
        if (!alive) return;
        urls.push(URL.createObjectURL(blob));
        setPictures((p) => [...p, { url: urls[i], blob }]);
      }
    })().catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; urls.forEach((u) => URL.revokeObjectURL(u)); };
  }, [club, league, season]);

  const cards = data?.cards || [], ready = cards.length > 0 && pictures.length === cards.length;
  const name = club || data?.league || "";
  const share = async (which) => {
    setNote("");
    const list = which.map((i) => ({ blob: pictures[i].blob, name: `${slug(`${name} ${data.season}`)}-${i + 1}.png` }));
    try {
      const how = await sharePictures(list, shareText(`${name}: season ${data.season} in numbers`));
      if (how === "downloaded") setNote(list.length > 1 ? "The pictures are in your downloads." : "The picture is in your downloads.");
    } catch { setNote("Could not share. Try again."); }
  };
  const seen = () => { const el = rail.current; if (el?.children[0]) setAt(Math.min(cards.length - 1, Math.round(el.scrollLeft / (el.children[0].offsetWidth + 12)))); };
  const others = (data?.table || []).filter((t) => Number(t.played) >= 5);

  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h2 className="sec-title">{data?.season ? `Season ${data.season} in numbers` : "Season in numbers"}</h2></div>
      {failed ? <ErrorState title="Could not load the season" message="Check your connection and try again." />
        : data?.none ? <EmptyState title="Not enough games" message="We don't have all games of this season, so the numbers would be wrong." />
          : !data ? <LoadingState message="Adding up the season..." /> : (
            <>
              <p className="rv-who">{[club, data.league].filter(Boolean).join(", ")}</p>
              <ul className="rv-rail" ref={rail} onScroll={seen}>
                {cards.map((c, i) => <li key={c.alt}>{pictures[i] ? <img src={pictures[i].url} alt={c.alt} width="1080" height="1920" /> : <span className="rv-wait" />}</li>)}
              </ul>
              <p className="rv-at" aria-live="polite">{at + 1} of {cards.length}</p>
              <button type="button" className="btn-main" disabled={!ready} onClick={() => share(cards.map((_, i) => i))}>{ready ? `Share all ${cards.length} pictures` : "Drawing the pictures…"}</button>
              <button type="button" className="btn-quiet rv-one" disabled={!pictures[at]} onClick={() => share([at])}>Share this one</button>
              {note && <p className="rv-note" role="status">{note}</p>}
              <h3 className="rv-more">More of the {data.league}</h3>
              <div className="rv-clubs">
                {club && <button type="button" onClick={() => onOpen({ club: "", league, season })}><b>The league</b></button>}
                {others.filter((t) => t.team !== club).map((t) => (
                  <button type="button" key={t.team} onClick={() => onOpen({ club: t.team, league, season })}><TeamLogo src={t.team_logo_url} name={t.team} className="tp-crest" />{t.team}</button>
                ))}
              </div>
            </>
          )}
    </div>
  );
}
