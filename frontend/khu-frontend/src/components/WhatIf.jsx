import { useEffect, useMemo, useRef, useState } from "react";
import { getWhatIf, peekWhatIf, teamLogoUrl } from "../api";
import { teamKey } from "../hooks/useFavorites";
import { dayHeading, kickoff, parseKhuDate } from "../utils/khuDate";
import { renderTableCard, shareCanvas, shareText, slug } from "../utils/shareCard";
import { buildHash } from "../utils/tabHash";
import { fillRest, gameKey, keepPicks, keptPicks, tableWith } from "../utils/whatif";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LeagueTable, { ZoneKey } from "./LeagueTable";
import LoadingState from "./LoadingState";
import ShareButton from "./ShareButton";
import TeamLogo from "./TeamLogo";

const MANY = 14; // games: from here on they can be shown for one club

/** [{name, games}]: the days with games, then those without a day yet. */
function byDay(games) {
  const out = [];
  for (const g of games) {
    const name = g.date ? dayHeading(parseKhuDate(g.date)) : "No day yet";
    if (out.at(-1)?.name !== name) out.push({ name, games: [] });
    out.at(-1).games.push(g);
  }
  return out;
}

/** Pick who wins the games that are left in a league, and see the table it would make. The picks stay on this phone. */
export default function WhatIf({ league, leagues = [], isFavorite, onLeague, onBack }) {
  const [data, setData] = useState(() => peekWhatIf(league)), [failed, setFailed] = useState(false);
  const [picks, setPicks] = useState({}), [club, setClub] = useState("");
  const table = useRef(null), [seen, setSeen] = useState(true);
  const name = data && `${data.short} ${data.season}`, rows = data?.standings, left = data?.left;

  useEffect(() => {
    let alive = true;
    getWhatIf(league).then((d) => { if (alive) setData(d); }).catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; };
  }, [league]);
  useEffect(() => { if (name) setPicks(keptPicks(name)); }, [name]);
  useEffect(() => { // a long list opens on the club one follows
    if (left?.length > MANY) setClub(rows.find((r) => isFavorite?.(teamKey(r.team_url, r.team)))?.team || "");
  }, [name]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!table.current || typeof IntersectionObserver === "undefined") return undefined;
    // several signals can come at once: the last one is how it is now
    const look = new IntersectionObserver((signals) => setSeen(signals.at(-1).isIntersecting), { rootMargin: "-80px 0px -120px" });
    look.observe(table.current);
    return () => look.disconnect();
  }, [name]);

  const now = useMemo(() => (rows ? tableWith(rows, left, picks) : []), [rows, left, picks]);
  const change = (next) => { setPicks(next); keepPicks(name, next); };
  const back = <button className="back-btn" onClick={onBack}>← Back</button>;
  const head = (
    <>
      {back}
      <div className="sec-head"><h2 className="sec-title">What if?</h2></div>
      {leagues.length > 1 && (
        <select className="league-filter-select wk-pick" aria-label="League" value={league} onChange={(e) => onLeague(e.target.value)}>
          {leagues.map((l) => <option key={l.key} value={l.key}>{l.name}</option>)}
        </select>
      )}
    </>
  );
  if (!data) return <div className="section">{head}{failed ? <ErrorState title="Could not load the table" message="Check your internet connection and try again." /> : <LoadingState message="Loading the games that are left..." />}</div>;

  const picked = left.filter((g) => picks[gameKey(rows, g)]).length;
  const shown = club ? left.filter((g) => rows[g.home].team === club || rows[g.away].team === club) : left;
  const pick = (g, p) => { const key = gameKey(rows, g), { [key]: old, ...others } = picks; change(old === p ? others : { ...others, [key]: p }); };
  const top = Math.min(4, Math.max(2, ...data.zones.filter((z) => z.kind === "up").map((z) => z.to)) + 1); // the places that lead up, and the first that does not
  const word = (n) => `${n} ${n === 1 ? "game" : "games"}`;
  return (
    <div className="section">
      {head}
      {left.length > 0 && <p className="ch-lead">{word(left.length)} left. Tap who wins, and see the table it makes.</p>}
      <div className="lt-card wi-table" ref={table}>
        <LeagueTable data={now} view="short" isFavorite={isFavorite} zones={data.zones} />
      </div>
      <ZoneKey zones={data.zones} />
      {!left.length ? <EmptyState title="Every game has been played" message="This is the final table." /> : (
        <>
          <div className="wi-acts">
            {picked < left.length && <button type="button" className="btn-quiet" aria-label="The higher club wins every game that is not picked yet" onClick={() => change(fillRest(rows, left, picks))}>Higher club wins</button>}
            {picked > 0 && <button type="button" className="btn-quiet" onClick={() => change({})}>Start again</button>}
          </div>
          {left.length > MANY && (
            <label className="el-title wi-club">Games of
              <select className="league-filter-select" value={club} onChange={(e) => setClub(e.target.value)}>
                <option value="">All clubs</option>
                {[...rows].sort((a, b) => a.team.localeCompare(b.team)).map((r) => <option key={r.team}>{r.team}</option>)}
              </select>
            </label>
          )}
          {byDay(shown).map((d) => (
            <section key={d.name} aria-label={d.name}>
              <div className="mr-day"><h3>{d.name}</h3><small>{word(d.games.length)}</small></div>
              {d.games.map((g) => {
                const h = rows[g.home], a = rows[g.away], p = picks[gameKey(rows, g)];
                const side = (r, k) => <button type="button" className={p === k ? "on" : ""} aria-label={r.team} aria-pressed={p === k} onClick={() => pick(g, k)}><TeamLogo src={r.team_logo_url} name={r.team} className="mr-logo" /><span>{r.team}</span></button>;
                return (
                  <div key={gameKey(rows, g)} className="mr-lg wi-game" role="group" aria-label={`${h.team} v ${a.team}`}>
                    {g.date && <p>{[kickoff(g.date), g.venue].filter(Boolean).join(" · ")}</p>}
                    <div>{side(h, "h")}<button type="button" className={`wi-draw${p === "d" ? " on" : ""}`} aria-pressed={p === "d"} onClick={() => pick(g, "d")}>Draw</button>{side(a, "a")}</div>
                  </div>
                );
              })}
            </section>
          ))}
          <p className="pd-note">A win counts as 1–0 and a draw as 0–0. Level on points, the goal difference decides. Your picks stay on this phone.</p>
          {picked > 0 && (
            <div className="mh-share">
              <ShareButton label="Share this table" onShare={async () => shareCanvas(
                await renderTableCard({ title: "What if?", subtitle: `${data.league}, with ${word(picked)} picked by a fan`, rows: now.map((r) => ({ ...r, logo: teamLogoUrl(r.team_logo_url) })) }),
                `${slug(`what if ${data.league}`)}.png`, shareText(`What if? ${data.league}`, ["Pick yours", buildHash({ overlay: { type: "whatif", league } })]))} />
            </div>
          )}
          {!seen && picked > 0 && (
            <button type="button" className="wi-bar" aria-label="Back to the table" onClick={() => table.current.scrollIntoView({ behavior: "smooth", block: "center" })}>
              {now.slice(0, top).map((r) => <span key={r.team}><i>{r.position}</i><b>{r.team}</b><i>{r.points}</i></span>)}
            </button>
          )}
        </>
      )}
    </div>
  );
}
